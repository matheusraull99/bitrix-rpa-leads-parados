"""Relatorio de terca-feira: o que esta parado e quem foi cobrado."""

from __future__ import annotations

from datetime import datetime

from .acoes import Resultado
from .regras import ATENCAO, CRITICO, MONITORAR, Fila, NegocioParado, total_em_risco
from .saida import reais, tabela

ROTULO_NIVEL = {CRITICO: "Critico", ATENCAO: "Atencao", MONITORAR: "Monitorar"}


def _linha(parado: NegocioParado) -> list:
    return [
        ROTULO_NIVEL.get(parado.nivel, parado.nivel),
        parado.titulo,
        reais(parado.valor),
        f"{parado.dias_parado} dias",
        parado.responsavel,
        parado.ultima_interacao.strftime("%d/%m") if parado.ultima_interacao else "-",
    ]


def montar(
    parados: list[NegocioParado],
    fila: Fila,
    resultados: list[Resultado],
    por_responsavel: list[dict],
    *,
    limite_dias: int,
    aplicar: bool,
    modo: str,
    gerado_em: datetime,
) -> str:
    criticos = [p for p in parados if p.nivel == CRITICO]
    criadas = [r for r in resultados if r.criada]
    falhas = [r for r in resultados if r.erro]

    linhas = [
        f"# Negocios parados - {gerado_em.strftime('%d/%m/%Y')}",
        "",
        f"{len(parados)} negocios abertos sem contato ha {limite_dias} dias ou mais, "
        f"somando **{reais(total_em_risco(parados))}** em pipeline esquecido.",
        "",
    ]

    if criticos:
        linhas += [
            f"> {len(criticos)} em nivel critico, "
            f"{reais(total_em_risco(criticos))} em risco. Esses vao primeiro.",
            "",
        ]

    linhas += [
        "## Prioridade da semana",
        "",
        tabela(
            ["Nivel", "Negocio", "Valor", "Parado ha", "Responsavel", "Ultimo contato"],
            [_linha(parado) for parado in fila.cobrar],
        ),
        "",
        "## Concentracao por responsavel",
        "",
        tabela(
            ["Responsavel", "Parados", "Valor parado", "Pior caso"],
            [
                [
                    linha["responsavel"],
                    linha["quantidade"],
                    reais(linha["valor"]),
                    f"{linha['pior_caso'].titulo} ({linha['pior_caso'].dias_parado} dias)",
                ]
                for linha in por_responsavel
            ],
        ),
        "",
    ]

    if aplicar:
        linhas += [
            "## Tarefas criadas no Bitrix",
            "",
            f"{len(criadas)} tarefas abertas nesta execucao.",
            "",
            tabela(
                ["Tarefa", "Responsavel", "ID no Bitrix"],
                [
                    [r.titulo_tarefa, r.negocio.responsavel, r.id_tarefa or "-"]
                    for r in criadas
                ],
            ),
        ]
        if falhas:
            linhas += [
                "",
                f"**{len(falhas)} falharam** e serao tentadas na proxima execucao:",
                "",
                *[f"- {r.titulo_tarefa}: {r.erro}" for r in falhas],
            ]
    else:
        linhas += [
            "## Simulacao",
            "",
            f"Nenhuma tarefa foi criada. Com `--aplicar`, {len(fila.cobrar)} tarefas "
            "seriam abertas no Bitrix, uma por negocio da tabela acima.",
        ]

    if fila.adiados:
        linhas += [
            "",
            "## Fora do limite desta rodada",
            "",
            f"{len(fila.adiados)} negocios ficaram de fora para nao encher a caixa de "
            "ninguem. Entram na proxima execucao, por ordem de criticidade.",
            "",
            tabela(
                ["Negocio", "Valor", "Parado ha", "Responsavel"],
                [
                    [p.titulo, reais(p.valor), f"{p.dias_parado} dias", p.responsavel]
                    for p in fila.adiados[:10]
                ],
            ),
        ]

    linhas += [
        "",
        "---",
        "",
        f"Gerado em {gerado_em.strftime('%d/%m/%Y %H:%M')} (Brasilia) | modo: `{modo}` | "
        f"escrita no CRM: `{'sim' if aplicar else 'nao (simulacao)'}`",
    ]
    return "\n".join(linhas) + "\n"
