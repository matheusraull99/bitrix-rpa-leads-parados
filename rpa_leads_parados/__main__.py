"""Ponto de entrada: `python -m rpa_leads_parados`."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from .acoes import cobrar
from .bitrix import FUSO_BR, ClienteBitrix, ClienteMock, ErroBitrix
from .coleta import buscar_abertos, buscar_nomes, mapear_atividades
from .config import Config
from .regras import avaliar, priorizar, resumo_por_responsavel
from .relatorio import montar
from .saida import escrever_csv, escrever_json, escrever_markdown

COLUNAS_CSV = [
    "id",
    "titulo",
    "valor",
    "dias_parado",
    "nivel",
    "responsavel",
    "estagio",
    "motivo",
]


def _console_utf8() -> None:
    """No Windows o console ainda abre em cp1252 e engasga com acento."""
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def montar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rpa_leads_parados",
        description="Encontra negocios abertos sem contato e abre tarefa para o responsavel.",
    )
    parser.add_argument("--modo", choices=("mock", "real"), help="padrao: mock (dados de exemplo)")
    parser.add_argument("--saida", type=Path, help="pasta dos arquivos gerados (padrao: ./saida)")
    parser.add_argument(
        "--dias",
        type=int,
        default=5,
        help="dias sem contato para considerar parado (padrao: 5)",
    )
    parser.add_argument(
        "--valor-alto",
        type=float,
        default=10_000.0,
        help="a partir deste valor o negocio sobe de criticidade (padrao: 10000)",
    )
    parser.add_argument(
        "--max-por-responsavel",
        type=int,
        default=3,
        help="teto de tarefas por pessoa em cada execucao; 0 remove o teto (padrao: 3)",
    )
    parser.add_argument(
        "--aplicar",
        action="store_true",
        help="cria as tarefas no Bitrix de verdade. Sem esta flag, so simula.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    _console_utf8()
    args = montar_parser().parse_args(argv)
    config = Config.do_ambiente(modo=args.modo, pasta_saida=args.saida)

    if args.aplicar and config.modo != "real":
        print("--aplicar so faz sentido com --modo real. Nada foi escrito.", file=sys.stderr)
        return 2

    agora = datetime.now(FUSO_BR)
    cliente = (
        ClienteBitrix(config.webhook)
        if config.modo == "real"
        else ClienteMock(config.pasta_mock, agora=agora)
    )

    print(f"Procurando negocios parados ha {args.dias}+ dias | modo: {config.modo}")

    try:
        abertos = buscar_abertos(cliente)
        atividades = mapear_atividades(cliente, agora)
    except ErroBitrix as erro:
        print(f"Erro ao consultar o Bitrix: {erro}", file=sys.stderr)
        return 1

    nomes = buscar_nomes(cliente, {str(n.get("ASSIGNED_BY_ID")) for n in abertos})
    parados = avaliar(
        abertos,
        atividades,
        agora,
        limite_dias=args.dias,
        valor_alto=args.valor_alto,
        nomes=nomes,
    )
    fila = priorizar(parados, args.max_por_responsavel)
    resultados = cobrar(
        cliente,
        fila.cobrar,
        aplicar=args.aplicar,
        url_portal=os.environ.get("BITRIX_PORTAL", ""),
    )

    texto = montar(
        parados,
        fila,
        resultados,
        resumo_por_responsavel(parados),
        limite_dias=args.dias,
        aplicar=args.aplicar,
        modo=config.modo,
        gerado_em=agora,
    )

    pasta = config.pasta_saida
    escrever_markdown(pasta, "relatorio.md", texto)
    escrever_csv(pasta, "parados.csv", COLUNAS_CSV, [p.__dict__ for p in parados])
    escrever_json(
        pasta,
        "parados.json",
        {
            "gerado_em": agora,
            "limite_dias": args.dias,
            "total": len(parados),
            "cobrados": len(fila.cobrar),
            "negocios": [p.__dict__ | {"score": p.score} for p in parados],
        },
    )

    print(texto)
    print(f"Arquivos em: {pasta.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
