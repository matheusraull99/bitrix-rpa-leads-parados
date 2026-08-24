"""Testes das regras de negocios parados."""

from datetime import datetime, timedelta

import pytest

from rpa_leads_parados.acoes import cobrar, montar_descricao
from rpa_leads_parados.bitrix import FUSO_BR, ErroBitrix
from rpa_leads_parados.regras import (
    ATENCAO,
    CRITICO,
    MONITORAR,
    NegocioParado,
    avaliar,
    classificar,
    priorizar,
    resumo_por_responsavel,
    total_em_risco,
    ultima_interacao,
)

AGORA = datetime(2026, 8, 19, 9, 20, tzinfo=FUSO_BR)


def dias_atras(dias: int) -> str:
    return (AGORA - timedelta(days=dias)).isoformat()


def negocio(**campos):
    base = {
        "ID": "10",
        "TITLE": "Proposta - Empresa Teste",
        "OPPORTUNITY": "5000.00",
        "STAGE_ID": "C1:NEW",
        "STAGE_SEMANTIC_ID": "P",
        "ASSIGNED_BY_ID": "1",
        "DATE_CREATE": dias_atras(60),
        "DATE_MODIFY": dias_atras(30),
        "LAST_ACTIVITY_TIME": dias_atras(30),
    }
    return {**base, **campos}


def parado(**campos) -> NegocioParado:
    base = dict(
        id="1",
        titulo="Negocio",
        valor=1000.0,
        estagio="C1:NEW",
        responsavel_id="1",
        responsavel="Ana",
        dias_parado=10,
        ultima_interacao=AGORA - timedelta(days=10),
    )
    return NegocioParado(**{**base, **campos})


class TestUltimaInteracao:
    def test_atividade_recente_ganha_de_date_modify_antigo(self):
        vista = ultima_interacao(
            negocio(DATE_MODIFY=dias_atras(40), LAST_ACTIVITY_TIME=dias_atras(40)),
            {"10": AGORA - timedelta(days=2)},
        )
        assert (AGORA - vista).days == 2

    def test_sem_atividade_cai_para_o_campo_do_negocio(self):
        vista = ultima_interacao(negocio(DATE_MODIFY=dias_atras(18)), {})
        assert (AGORA - vista).days == 18

    def test_negocio_sem_nenhuma_data_devolve_padrao(self):
        vazio = {"ID": "99", "DATE_CREATE": "", "DATE_MODIFY": "", "LAST_ACTIVITY_TIME": ""}
        assert ultima_interacao(vazio, {}) is None
        assert ultima_interacao(vazio, {}, padrao=AGORA) == AGORA


class TestClassificar:
    @pytest.mark.parametrize(
        "valor,dias,nivel",
        [
            (50_000, 12, CRITICO),   # muito dinheiro parado ha muito tempo
            (50_000, 6, ATENCAO),    # muito dinheiro, pouco tempo
            (2_000, 20, CRITICO),    # pouco dinheiro, abandonado
            (2_000, 12, ATENCAO),
            (2_000, 6, MONITORAR),
        ],
    )
    def test_cruza_valor_com_tempo(self, valor, dias, nivel):
        obtido, motivo = classificar(valor, dias, limite_dias=5, valor_alto=10_000)
        assert obtido == nivel
        assert str(dias) in motivo


class TestAvaliar:
    def test_ignora_quem_foi_tocado_dentro_do_limite(self):
        parados = avaliar([negocio(DATE_MODIFY=dias_atras(2), LAST_ACTIVITY_TIME=dias_atras(2))], {}, AGORA)
        assert parados == []

    def test_ignora_negocio_ja_fechado(self):
        parados = avaliar([negocio(STAGE_SEMANTIC_ID="S")], {}, AGORA)
        assert parados == []

    def test_atividade_recente_salva_o_negocio_da_lista(self):
        antigo = negocio(DATE_MODIFY=dias_atras(45), LAST_ACTIVITY_TIME=dias_atras(45))
        assert avaliar([antigo], {}, AGORA) != []
        assert avaliar([antigo], {"10": AGORA - timedelta(days=1)}, AGORA) == []

    def test_resolve_nome_do_responsavel(self):
        parados = avaliar([negocio()], {}, AGORA, nomes={"1": "Ana Ferraz"})
        assert parados[0].responsavel == "Ana Ferraz"

    def test_sem_nome_usa_rotulo_com_id(self):
        parados = avaliar([negocio(ASSIGNED_BY_ID="77")], {}, AGORA)
        assert parados[0].responsavel == "Usuario 77"

    def test_ordena_critico_antes_e_por_score_dentro_do_nivel(self):
        parados = avaliar(
            [
                negocio(ID="a", OPPORTUNITY="1000", DATE_MODIFY=dias_atras(7), LAST_ACTIVITY_TIME=dias_atras(7)),
                negocio(ID="b", OPPORTUNITY="90000", DATE_MODIFY=dias_atras(40), LAST_ACTIVITY_TIME=dias_atras(40)),
                negocio(ID="c", OPPORTUNITY="80000", DATE_MODIFY=dias_atras(40), LAST_ACTIVITY_TIME=dias_atras(40)),
            ],
            {},
            AGORA,
        )
        assert [p.id for p in parados] == ["b", "c", "a"]


class TestPriorizar:
    def test_respeita_o_teto_por_pessoa(self):
        fila = priorizar([parado(id=str(i), responsavel_id="1") for i in range(7)], 3)
        assert len(fila.cobrar) == 3
        assert len(fila.adiados) == 4

    def test_teto_e_por_pessoa_e_nao_global(self):
        entrada = [parado(id="1", responsavel_id="1"), parado(id="2", responsavel_id="2")]
        fila = priorizar(entrada, 1)
        assert len(fila.cobrar) == 2 and fila.adiados == []

    def test_teto_zero_libera_todos(self):
        fila = priorizar([parado(id=str(i), responsavel_id="1") for i in range(9)], 0)
        assert len(fila.cobrar) == 9 and fila.adiados == []


class TestAgregacoes:
    def test_score_multiplica_valor_por_dias(self):
        assert parado(valor=1000, dias_parado=30).score == 30_000

    def test_resumo_soma_e_aponta_o_pior_caso(self):
        linhas = resumo_por_responsavel(
            [
                parado(id="1", responsavel_id="1", responsavel="Ana", valor=1000, dias_parado=5),
                parado(id="2", responsavel_id="1", responsavel="Ana", valor=9000, dias_parado=40),
                parado(id="3", responsavel_id="2", responsavel="Bruno", valor=500, dias_parado=9),
            ]
        )
        assert linhas[0]["responsavel"] == "Ana"
        assert linhas[0]["quantidade"] == 2
        assert linhas[0]["valor"] == 10_000
        assert linhas[0]["pior_caso"].id == "2"

    def test_total_em_risco(self):
        assert total_em_risco([parado(valor=1500.5), parado(valor=2000)]) == 3500.5


class ClienteFake:
    """Cliente de teste que registra o que foi chamado."""

    def __init__(self, falhar=False):
        self.chamadas = []
        self.falhar = falhar

    def chamar(self, metodo, **params):
        self.chamadas.append((metodo, params))
        if self.falhar:
            raise ErroBitrix("permissao negada")
        return {"task": {"id": 4242}}


class TestCobrar:
    def test_sem_aplicar_nao_encosta_no_crm(self):
        cliente = ClienteFake()
        resultados = cobrar(cliente, [parado()], aplicar=False)
        assert cliente.chamadas == []
        assert resultados[0].criada is False

    def test_com_aplicar_cria_a_tarefa_vinculada_ao_negocio(self):
        cliente = ClienteFake()
        resultados = cobrar(cliente, [parado(id="77", responsavel_id="3")], aplicar=True)
        metodo, params = cliente.chamadas[0]
        assert metodo == "tasks.task.add"
        assert params["fields"]["RESPONSIBLE_ID"] == "3"
        assert params["fields"]["UF_CRM_TASK"] == ["D_77"]
        assert resultados[0].criada is True and resultados[0].id_tarefa == "4242"

    def test_falha_em_uma_tarefa_nao_derruba_o_lote(self):
        cliente = ClienteFake(falhar=True)
        resultados = cobrar(cliente, [parado(id="1"), parado(id="2")], aplicar=True)
        assert len(resultados) == 2
        assert all(r.criada is False and "permissao" in r.erro for r in resultados)

    def test_descricao_traz_link_quando_o_portal_e_conhecido(self):
        texto = montar_descricao(parado(id="55"), "https://empresa.bitrix24.com.br")
        assert "https://empresa.bitrix24.com.br/crm/deal/details/55/" in texto
        assert "R$ 1.000,00" in texto
