"""Regras para decidir o que esta parado e o que merece cobranca.

Funcoes puras: recebem listas e `agora` de fora, nao tocam em rede.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable

from .bitrix import dinheiro, parse_data

EM_ANDAMENTO = "P"

# Niveis de criticidade, do mais grave para o mais brando.
CRITICO = "critico"
ATENCAO = "atencao"
MONITORAR = "monitorar"

ORDEM_NIVEL = {CRITICO: 0, ATENCAO: 1, MONITORAR: 2}


@dataclass
class NegocioParado:
    """Um negocio aberto que ninguem tocou ha tempo demais."""

    id: str
    titulo: str
    valor: float
    estagio: str
    responsavel_id: str
    responsavel: str
    dias_parado: int
    ultima_interacao: datetime | None
    nivel: str = MONITORAR
    motivo: str = ""

    @property
    def score(self) -> float:
        """Valor em risco por dia de silencio.

        Multiplicar em vez de somar e proposital: R$ 50 mil parados ha 3 dias
        e R$ 3 mil parados ha 50 dias sao problemas diferentes, e o produto
        separa os dois melhor do que qualquer soma ponderada.
        """
        return round(self.valor * self.dias_parado, 2)


def ultima_interacao(
    negocio: dict, atividades_por_negocio: dict[str, datetime], padrao: datetime | None = None
) -> datetime | None:
    """A data mais recente entre atividade registrada, LAST_ACTIVITY_TIME e edicao.

    O Bitrix guarda "ultima atividade" em lugares diferentes conforme o portal:
    ligacao e e-mail viram registro em `crm.activity`, mas mudanca de etapa so
    aparece em DATE_MODIFY. Consideramos qualquer sinal de vida.
    """
    candidatas = [
        atividades_por_negocio.get(str(negocio.get("ID"))),
        parse_data(negocio.get("LAST_ACTIVITY_TIME")),
        parse_data(negocio.get("DATE_MODIFY")),
        parse_data(negocio.get("DATE_CREATE")),
    ]
    validas = [data for data in candidatas if data is not None]
    return max(validas) if validas else padrao


def classificar(valor: float, dias: int, *, limite_dias: int, valor_alto: float) -> tuple[str, str]:
    """Cruza dinheiro parado com tempo parado e devolve (nivel, motivo)."""
    if valor >= valor_alto and dias >= limite_dias * 2:
        return CRITICO, f"{_reais(valor)} sem contato ha {dias} dias"
    if valor >= valor_alto:
        return ATENCAO, f"valor alto ({_reais(valor)}) sem contato ha {dias} dias"
    if dias >= limite_dias * 3:
        return CRITICO, f"abandonado ha {dias} dias"
    if dias >= limite_dias * 2:
        return ATENCAO, f"sem contato ha {dias} dias"
    return MONITORAR, f"sem contato ha {dias} dias"


def _reais(valor: float) -> str:
    inteiro, _, centavos = f"{valor:,.2f}".partition(".")
    return f"R$ {inteiro.replace(',', '.')},{centavos}"


def avaliar(
    negocios: Iterable[dict],
    atividades_por_negocio: dict[str, datetime],
    agora: datetime,
    *,
    limite_dias: int = 5,
    valor_alto: float = 10_000.0,
    nomes: dict[str, str] | None = None,
) -> list[NegocioParado]:
    """Devolve os negocios abertos parados ha pelo menos `limite_dias`."""
    nomes = nomes or {}
    parados: list[NegocioParado] = []

    for negocio in negocios:
        if negocio.get("STAGE_SEMANTIC_ID", EM_ANDAMENTO) != EM_ANDAMENTO:
            continue

        vista_em = ultima_interacao(negocio, atividades_por_negocio)
        if vista_em is None:
            continue

        dias = (agora - vista_em).days
        if dias < limite_dias:
            continue

        valor = dinheiro(negocio.get("OPPORTUNITY"))
        nivel, motivo = classificar(
            valor, dias, limite_dias=limite_dias, valor_alto=valor_alto
        )
        responsavel_id = str(negocio.get("ASSIGNED_BY_ID", "0"))
        parados.append(
            NegocioParado(
                id=str(negocio.get("ID")),
                titulo=str(negocio.get("TITLE", "(sem titulo)")),
                valor=valor,
                estagio=str(negocio.get("STAGE_ID", "")),
                responsavel_id=responsavel_id,
                responsavel=nomes.get(responsavel_id, f"Usuario {responsavel_id}"),
                dias_parado=dias,
                ultima_interacao=vista_em,
                nivel=nivel,
                motivo=motivo,
            )
        )

    return sorted(parados, key=lambda p: (ORDEM_NIVEL[p.nivel], -p.score))


@dataclass
class Fila:
    """O que vira tarefa agora e o que fica para a proxima rodada."""

    cobrar: list[NegocioParado] = field(default_factory=list)
    adiados: list[NegocioParado] = field(default_factory=list)


def priorizar(parados: list[NegocioParado], max_por_responsavel: int = 3) -> Fila:
    """Limita quantas tarefas cada pessoa recebe por execucao.

    Um robo que cria quinze tarefas para o mesmo vendedor numa terca de manha
    nao e cobranca, e ruido -- e ruido treina todo mundo a ignorar o robo.
    """
    if max_por_responsavel <= 0:
        return Fila(cobrar=list(parados))

    contagem: dict[str, int] = {}
    fila = Fila()
    for parado in parados:
        usados = contagem.get(parado.responsavel_id, 0)
        if usados < max_por_responsavel:
            contagem[parado.responsavel_id] = usados + 1
            fila.cobrar.append(parado)
        else:
            fila.adiados.append(parado)
    return fila


def resumo_por_responsavel(parados: Iterable[NegocioParado]) -> list[dict]:
    """Agrega por vendedor: quantos, quanto e o pior caso."""
    agregado: dict[str, dict] = {}
    for parado in parados:
        linha = agregado.setdefault(
            parado.responsavel_id,
            {
                "responsavel": parado.responsavel,
                "quantidade": 0,
                "valor": 0.0,
                "pior_caso": parado,
            },
        )
        linha["quantidade"] += 1
        linha["valor"] = round(linha["valor"] + parado.valor, 2)
        if parado.score > linha["pior_caso"].score:
            linha["pior_caso"] = parado
    return sorted(agregado.values(), key=lambda l: -l["valor"])


def total_em_risco(parados: Iterable[NegocioParado]) -> float:
    return round(sum(parado.valor for parado in parados), 2)
