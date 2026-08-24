"""Cliente minimo para a REST do Bitrix24 via webhook de entrada.

Usa apenas a biblioteca padrao de proposito: `python -m rpa_leads_parados` roda em
qualquer maquina com Python 3.11+ sem `pip install` nenhum.

Dois clientes com a mesma interface:

* `ClienteBitrix` fala com o Bitrix24 de verdade (precisa do webhook).
* `ClienteMock` le os JSON de `exemplos/mock/` e resolve datas relativas,
  entao a demonstracao nunca envelhece.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

FUSO_BR = timezone(timedelta(hours=-3))

# O Bitrix24 responde 503 / QUERY_LIMIT_EXCEEDED acima de ~2 requisicoes por
# segundo por webhook. Espacamos as chamadas na origem em vez de so tratar o erro.
INTERVALO_MINIMO_S = 0.55

# Paginas da REST do Bitrix sempre voltam de 50 em 50.
TAMANHO_PAGINA = 50

_RELATIVO = re.compile(r"^@(dias|horas|minutos):(-?\d+)$")


class ErroBitrix(RuntimeError):
    """Falha ao conversar com a REST do Bitrix24."""


def _resolver_relativos(valor: Any, agora: datetime) -> Any:
    """Troca marcadores tipo `@dias:-3` pela data correspondente.

    Os mocks guardam deslocamentos em vez de datas fixas para que o relatorio
    da demonstracao continue fazendo sentido daqui a um ano.
    """
    if isinstance(valor, dict):
        return {c: _resolver_relativos(v, agora) for c, v in valor.items()}
    if isinstance(valor, list):
        return [_resolver_relativos(v, agora) for v in valor]
    if isinstance(valor, str):
        casou = _RELATIVO.match(valor)
        if casou:
            unidade, quantidade = casou.group(1), int(casou.group(2))
            campo = {"dias": "days", "horas": "hours", "minutos": "minutes"}[unidade]
            return (agora + timedelta(**{campo: quantidade})).isoformat(timespec="seconds")
    return valor


class ClienteBitrix:
    """Chamadas REST autenticadas pelo webhook de entrada do Bitrix24."""

    def __init__(
        self,
        webhook: str,
        *,
        timeout: int = 30,
        tentativas: int = 3,
        intervalo: float = INTERVALO_MINIMO_S,
    ) -> None:
        if not webhook:
            raise ErroBitrix(
                "Webhook vazio. Preencha BITRIX_WEBHOOK no .env ou rode com --modo mock."
            )
        self.webhook = webhook.rstrip("/") + "/"
        self.timeout = timeout
        self.tentativas = tentativas
        self.intervalo = intervalo
        self._ultima_chamada = 0.0
        self.chamadas = 0

    def _respeitar_limite(self) -> None:
        espera = self.intervalo - (time.monotonic() - self._ultima_chamada)
        if espera > 0:
            time.sleep(espera)
        self._ultima_chamada = time.monotonic()

    def chamar(self, metodo: str, **params: Any) -> Any:
        """Executa um metodo da REST e devolve o campo `result`."""
        corpo = json.dumps(params).encode("utf-8")
        url = f"{self.webhook}{metodo}.json"
        ultimo_erro: Exception | None = None

        for tentativa in range(1, self.tentativas + 1):
            self._respeitar_limite()
            requisicao = urllib.request.Request(
                url,
                data=corpo,
                headers={
                    "Content-Type": "application/json",
                    "User-Agent": "bitrix-rpa-leads-parados/1.0",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(requisicao, timeout=self.timeout) as resposta:
                    dados = json.loads(resposta.read().decode("utf-8"))
                self.chamadas += 1
                if "error" in dados:
                    raise ErroBitrix(
                        f"{metodo}: {dados.get('error')} - {dados.get('error_description', '')}"
                    )
                return dados.get("result")
            except urllib.error.HTTPError as erro:
                detalhe = erro.read().decode("utf-8", "replace")[:300]
                ultimo_erro = ErroBitrix(f"{metodo}: HTTP {erro.code} - {detalhe}")
                # 429/5xx costumam ser limite de taxa: vale esperar mais e repetir.
                if erro.code not in (429, 500, 502, 503, 504):
                    raise ultimo_erro from erro
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as erro:
                ultimo_erro = ErroBitrix(f"{metodo}: {erro}")

            if tentativa < self.tentativas:
                time.sleep(2**tentativa)

        raise ultimo_erro or ErroBitrix(f"{metodo}: falhou sem detalhe")

    def listar(self, metodo: str, **params: Any) -> Iterator[dict]:
        """Percorre todas as paginas de um metodo `.list` do Bitrix."""
        inicio = 0
        while True:
            resposta = self.chamar(metodo, start=inicio, **params)
            if isinstance(resposta, dict):
                itens = resposta.get("tasks") or resposta.get("items") or []
            else:
                itens = resposta or []
            yield from itens
            if len(itens) < TAMANHO_PAGINA:
                return
            inicio += TAMANHO_PAGINA


class ClienteMock:
    """Serve os JSON de `exemplos/mock/` com a mesma interface do cliente real."""

    def __init__(self, pasta: Path, agora: datetime | None = None) -> None:
        self.pasta = Path(pasta)
        self.agora = agora or datetime.now(FUSO_BR)
        self.chamadas = 0

    def _carregar(self, metodo: str) -> Any:
        arquivo = self.pasta / f"{metodo}.json"
        if not arquivo.exists():
            raise ErroBitrix(f"Mock ausente para '{metodo}'. Esperado em {arquivo}.")
        with arquivo.open(encoding="utf-8") as fonte:
            return _resolver_relativos(json.load(fonte), self.agora)

    def chamar(self, metodo: str, **params: Any) -> Any:
        self.chamadas += 1
        dados = self._carregar(metodo)
        if isinstance(dados, list):
            return _filtrar(dados, params.get("filter") or {})
        return dados

    def listar(self, metodo: str, **params: Any) -> Iterator[dict]:
        self.chamadas += 1
        dados = self._carregar(metodo)
        if isinstance(dados, dict):
            dados = dados.get("tasks") or dados.get("items") or []
        yield from _filtrar(dados, params.get("filter") or {})


def _filtrar(itens: list[dict], filtro: dict) -> list[dict]:
    """Aplica no mock o subconjunto de filtros do Bitrix que estes RPAs usam.

    Suporta igualdade simples e os prefixos `>=`, `<=`, `>`, `<` e `!`.
    Filtro desconhecido e ignorado de proposito: o mock existe para demonstrar
    a regra de negocio, nao para reimplementar a query do Bitrix.
    """
    return [
        item
        for item in itens
        if all(_bate(item, chave, esperado) for chave, esperado in filtro.items())
    ]


def _obter(item: dict, chave: str) -> Any:
    """Busca um campo tolerando a troca de caixa da propria API do Bitrix.

    `tasks.task.list` aceita o filtro em `STATUS` e devolve o registro em
    `status`; `RESPONSIBLE_ID` volta como `responsibleId`. O mock precisa
    casar os dois lados para nao filtrar tudo fora silenciosamente.
    """
    if chave in item:
        return item[chave]
    alvo = chave.replace("_", "").lower()
    for existente, valor in item.items():
        if existente.replace("_", "").lower() == alvo:
            return valor
    return None


def _bate(item: dict, chave: str, esperado: Any) -> bool:
    operador = ""
    for prefixo in (">=", "<=", "!=", ">", "<", "!"):
        if chave.startswith(prefixo):
            operador, chave = prefixo, chave[len(prefixo):]
            break

    atual = _obter(item, chave)
    if atual is None:
        return False
    if isinstance(esperado, list):
        return atual in esperado

    atual_txt, esperado_txt = str(atual), str(esperado)
    if operador == ">=":
        return atual_txt >= esperado_txt
    if operador == "<=":
        return atual_txt <= esperado_txt
    if operador == ">":
        return atual_txt > esperado_txt
    if operador == "<":
        return atual_txt < esperado_txt
    if operador in ("!", "!="):
        return atual_txt != esperado_txt
    return atual_txt == esperado_txt


def parse_data(valor: Any, padrao: datetime | None = None) -> datetime | None:
    """Converte data do Bitrix (ISO 8601 com fuso) para datetime no fuso BR.

    O Bitrix devolve datas no fuso do portal, as vezes sem offset e as vezes
    com o sufixo `Z`. Normalizamos tudo para America/Sao_Paulo para que as
    contas de "quantos dias parado" nao errem por causa de fuso.
    """
    if not valor:
        return padrao
    if isinstance(valor, datetime):
        bruta = valor
    else:
        texto = str(valor).strip().replace("Z", "+00:00")
        try:
            bruta = datetime.fromisoformat(texto)
        except ValueError:
            for formato in ("%d.%m.%Y %H:%M:%S", "%d.%m.%Y", "%Y-%m-%d"):
                try:
                    bruta = datetime.strptime(texto, formato)
                    break
                except ValueError:
                    continue
            else:
                return padrao
    if bruta.tzinfo is None:
        bruta = bruta.replace(tzinfo=FUSO_BR)
    return bruta.astimezone(FUSO_BR)


def dinheiro(valor: Any) -> float:
    """O Bitrix manda valores como string ('1500.00') ou vazio."""
    try:
        return float(valor or 0)
    except (TypeError, ValueError):
        return 0.0
