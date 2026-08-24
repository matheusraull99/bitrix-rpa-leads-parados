"""Escrita dos artefatos: Markdown para gente ler, CSV e JSON para maquina."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Iterable, Sequence


def escrever_markdown(pasta: Path, nome: str, conteudo: str) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / nome
    destino.write_text(conteudo, encoding="utf-8")
    return destino


def escrever_csv(pasta: Path, nome: str, colunas: Sequence[str], linhas: Iterable[dict]) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / nome
    with destino.open("w", encoding="utf-8-sig", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=list(colunas), extrasaction="ignore")
        escritor.writeheader()
        escritor.writerows(linhas)
    return destino


def escrever_json(pasta: Path, nome: str, dados: Any) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / nome
    destino.write_text(
        json.dumps(dados, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    return destino


def reais(valor: float) -> str:
    """Formata em real brasileiro sem depender de locale instalado."""
    inteiro, _, centavos = f"{valor:,.2f}".partition(".")
    return f"R$ {inteiro.replace(',', '.')},{centavos}"


def tabela(cabecalho: Sequence[str], linhas: Iterable[Sequence[Any]]) -> str:
    """Monta uma tabela Markdown. Devolve aviso curto quando nao ha linhas."""
    corpo = [f"| {' | '.join(str(c) for c in linha)} |" for linha in linhas]
    if not corpo:
        return "_Nenhum registro nesta categoria._"
    return "\n".join(
        [
            f"| {' | '.join(cabecalho)} |",
            f"|{'|'.join(['---'] * len(cabecalho))}|",
            *corpo,
        ]
    )
