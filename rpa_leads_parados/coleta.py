"""Leitura do CRM: negocios abertos, ultimas atividades e nomes."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .bitrix import parse_data

CAMPOS_NEGOCIO = [
    "ID",
    "TITLE",
    "OPPORTUNITY",
    "CURRENCY_ID",
    "STAGE_ID",
    "STAGE_SEMANTIC_ID",
    "ASSIGNED_BY_ID",
    "DATE_CREATE",
    "DATE_MODIFY",
    "LAST_ACTIVITY_TIME",
    "CONTACT_ID",
]


def buscar_abertos(cliente: Any) -> list[dict]:
    """Todo negocio ainda em andamento -- fechado nao interessa aqui."""
    return list(
        cliente.listar(
            "crm.deal.list",
            filter={"STAGE_SEMANTIC_ID": "P"},
            select=CAMPOS_NEGOCIO,
            order={"DATE_MODIFY": "ASC"},
        )
    )


def mapear_atividades(cliente: Any, agora: datetime, janela_dias: int = 120) -> dict[str, datetime]:
    """Data da atividade mais recente de cada negocio.

    Buscamos numa janela larga porque o que interessa e o ultimo sinal de vida;
    negocio sem nenhuma atividade na janela simplesmente nao aparece no mapa e
    cai no DATE_MODIFY la em `regras.ultima_interacao`.
    """
    desde = (agora - timedelta(days=janela_dias)).strftime("%Y-%m-%dT%H:%M:%S")
    recentes: dict[str, datetime] = {}

    for atividade in cliente.listar(
        "crm.activity.list",
        filter={"OWNER_TYPE_ID": 2, ">=CREATED": desde},
        select=["ID", "OWNER_ID", "CREATED", "SUBJECT", "COMPLETED"],
        order={"CREATED": "ASC"},
    ):
        dono = str(atividade.get("OWNER_ID"))
        quando = parse_data(atividade.get("CREATED"))
        if quando is None:
            continue
        if dono not in recentes or quando > recentes[dono]:
            recentes[dono] = quando

    return recentes


def buscar_nomes(cliente: Any, ids: set[str]) -> dict[str, str]:
    """Mapa id -> nome. Se falhar, o relatorio sai com 'Usuario 12' mesmo."""
    if not ids:
        return {}
    try:
        usuarios = list(cliente.listar("user.get", FILTER={"ID": sorted(ids)}))
    except Exception:  # noqa: BLE001
        return {}

    nomes: dict[str, str] = {}
    for usuario in usuarios:
        nome = " ".join(
            parte for parte in (usuario.get("NAME"), usuario.get("LAST_NAME")) if parte
        ).strip()
        nomes[str(usuario.get("ID"))] = nome or f"Usuario {usuario.get('ID')}"
    return nomes
