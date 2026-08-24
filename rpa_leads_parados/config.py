"""Configuracao lida de variaveis de ambiente (com .env opcional)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def carregar_env(arquivo: Path | None = None) -> None:
    """Le um .env simples para o ambiente, sem depender de python-dotenv.

    Ignora comentarios, linhas vazias e nao sobrescreve o que ja veio do
    ambiente -- o que estiver exportado no shell ou no CI sempre ganha.
    """
    caminho = arquivo or RAIZ / ".env"
    if not caminho.exists():
        return
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, _, valor = linha.partition("=")
        os.environ.setdefault(chave.strip(), valor.strip().strip("\"'"))


@dataclass(frozen=True)
class Config:
    """Parametros do robo. Tudo tem padrao para a demo rodar sem configuracao."""

    webhook: str = ""
    modo: str = "mock"
    pasta_mock: Path = RAIZ / "exemplos" / "mock"
    pasta_saida: Path = RAIZ / "saida"

    @classmethod
    def do_ambiente(cls, **sobrescritas: object) -> "Config":
        carregar_env()
        base = cls(
            webhook=os.environ.get("BITRIX_WEBHOOK", ""),
            modo=os.environ.get("BITRIX_MODO", "mock").lower(),
        )
        limpas = {c: v for c, v in sobrescritas.items() if v is not None}
        return cls(**{**base.__dict__, **limpas}) if limpas else base
