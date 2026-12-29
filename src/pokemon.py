"""Adaptador de Pokémon — API pública da TCGdex (gratuita, sem chave).

Documentação: https://tcgdex.dev
"""
import requests

from src.carta import Carta

BASE = "https://api.tcgdex.net/v2/pt-br"


def _preco(dados: dict) -> float | None:
    try:
        return dados["pricing"]["tcgplayer"]["normal"]["marketPrice"]
    except (KeyError, TypeError):
        return None


def _detalhes(card_id: str) -> Carta | None:
    resposta = requests.get(f"{BASE}/cards/{card_id}", timeout=10)
    if resposta.status_code == 404:
        return None
    resposta.raise_for_status()
    dados = resposta.json()
    imagem = dados.get("image")
    return Carta(
        nome=dados["name"],
        jogo="pokemon",
        edicao=dados.get("set", {}).get("name", ""),
        raridade=dados.get("rarity", ""),
        imagem_url=f"{imagem}/high.webp" if imagem else None,
        preco_usd=_preco(dados),
        numero=str(dados.get("localId", "")) or None,
        tipo=dados.get("category"),
        cores=dados.get("types", []),
    )


def buscar_carta(nome: str) -> Carta | None:
    """Busca uma carta de Pokémon pelo nome (primeiro resultado)."""
    resposta = requests.get(f"{BASE}/cards", params={"name": nome}, timeout=10)
    resposta.raise_for_status()
    resultados = resposta.json()
    if not resultados:
        return None
    return _detalhes(resultados[0]["id"])


def buscar_varias(nomes: list[str]) -> dict[str, Carta]:
    """Busca várias cartas, uma a uma. Devolve nome-buscado -> Carta."""
    resultado = {}
    for nome in nomes:
        carta = buscar_carta(nome)
        if carta:
            resultado[nome] = carta
    return resultado
