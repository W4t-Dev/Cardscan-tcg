"""Cotação USD→BRL e formatação de preços.

As APIs dos jogos devolvem preços em dólar. Para exibir em reais, buscamos a
cotação do dia na Frankfurter (gratuita, sem chave). Se a cotação falhar,
retornamos None e a interface mostra só o US$, sem quebrar.
"""
import requests

from src import http

URL_COTACAO = "https://api.frankfurter.app/latest?from=USD&to=BRL"


def buscar_cotacao(timeout: int = 8) -> dict | None:
    """Retorna {"valor": float, "data": "AAAA-MM-DD"} ou None se indisponível."""
    try:
        resp = http.get(URL_COTACAO, timeout=timeout)
        resp.raise_for_status()
        dados = resp.json()
        valor = float(dados["rates"]["BRL"])
        if valor <= 0:
            return None
        return {"valor": valor, "data": dados.get("date")}
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return None


def converter(preco_usd: float | None, cotacao: dict | None) -> float | None:
    """Converte US$ para R$; None se faltar preço ou cotação (fallback)."""
    if preco_usd is None or not cotacao:
        return None
    return round(preco_usd * cotacao["valor"], 2)


def _formatar(valor: float) -> str:
    """1234.5 -> '1.234,50' (padrão brasileiro)."""
    texto = f"{valor:,.2f}"  # 1,234.50
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def formatar_brl(valor: float | None) -> str:
    return f"R$ {_formatar(valor)}" if valor is not None else "—"


def formatar_usd(valor: float | None) -> str:
    return f"US$ {_formatar(valor)}" if valor is not None else "—"
