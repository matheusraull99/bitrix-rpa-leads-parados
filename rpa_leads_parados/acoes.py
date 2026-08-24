"""Escrita no Bitrix: cria a tarefa de cobranca.

Tudo aqui e simulado por padrao. Escrever no CRM de alguem so acontece com
`--aplicar` explicito -- um robo de leitura que vira robo de escrita sem aviso
e a forma mais rapida de perder a confianca do time comercial.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .bitrix import ErroBitrix
from .regras import CRITICO, NegocioParado
from .saida import reais

PRAZO_POR_NIVEL = {CRITICO: 1, "atencao": 2, "monitorar": 3}


@dataclass
class Resultado:
    """O que aconteceu com uma cobranca."""

    negocio: NegocioParado
    titulo_tarefa: str
    criada: bool
    id_tarefa: str | None = None
    erro: str | None = None


def montar_titulo(parado: NegocioParado) -> str:
    return f"Retomar contato: {parado.titulo}"


def montar_descricao(parado: NegocioParado, url_portal: str = "") -> str:
    link = f"{url_portal.rstrip('/')}/crm/deal/details/{parado.id}/" if url_portal else ""
    linhas = [
        f"Negocio parado ha {parado.dias_parado} dias ({parado.motivo}).",
        "",
        f"Valor: {reais(parado.valor)}",
        f"Etapa atual: {parado.estagio}",
    ]
    if parado.ultima_interacao:
        linhas.append(f"Ultima interacao: {parado.ultima_interacao:%d/%m/%Y}")
    if link:
        linhas += ["", f"Abrir negocio: {link}"]
    linhas += ["", "Tarefa aberta automaticamente pelo robo de negocios parados."]
    return "\n".join(linhas)


def cobrar(
    cliente: Any,
    parados: list[NegocioParado],
    *,
    aplicar: bool = False,
    url_portal: str = "",
) -> list[Resultado]:
    """Cria (ou apenas simula) uma tarefa por negocio parado."""
    resultados: list[Resultado] = []

    for parado in parados:
        titulo = montar_titulo(parado)
        if not aplicar:
            resultados.append(Resultado(negocio=parado, titulo_tarefa=titulo, criada=False))
            continue

        campos = {
            "TITLE": titulo,
            "DESCRIPTION": montar_descricao(parado, url_portal),
            "RESPONSIBLE_ID": parado.responsavel_id,
            "PRIORITY": "2" if parado.nivel == CRITICO else "1",
            "UF_CRM_TASK": [f"D_{parado.id}"],
        }
        try:
            criada = cliente.chamar("tasks.task.add", fields=campos)
            id_tarefa = str((criada or {}).get("task", {}).get("id", "")) or None
            resultados.append(
                Resultado(negocio=parado, titulo_tarefa=titulo, criada=True, id_tarefa=id_tarefa)
            )
        except ErroBitrix as erro:
            # Uma tarefa que falha nao pode derrubar as outras dezenove.
            resultados.append(
                Resultado(negocio=parado, titulo_tarefa=titulo, criada=False, erro=str(erro))
            )

    return resultados
