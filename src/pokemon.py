"""Adaptador de Pokémon — API pública da TCGdex (gratuita, sem chave).

Documentação: https://tcgdex.dev
"""
import time

from src import http
from src.carta import Carta

BASE = "https://api.tcgdex.net/v2/pt-br"


def _preco(dados: dict) -> float | None:
    try:
        return dados["pricing"]["tcgplayer"]["normal"]["marketPrice"]
    except (KeyError, TypeError):
        return None


def _detalhes(card_id: str) -> Carta | None:
    resposta = http.get(f"{BASE}/cards/{card_id}", timeout=10)
    if resposta.status_code == 404:
        return None
    resposta.raise_for_status()
    dados = resposta.json()
    imagem = dados.get("image")
    # Candidatas em ordem de preferência: se o download de uma falhar, a
    # interface tenta a próxima antes de mostrar o placeholder.
    candidatas = (
        [f"{imagem}/high.webp", f"{imagem}/low.webp",
         f"{imagem}/high.png", f"{imagem}/low.png"]
        if imagem else []
    )
    return Carta(
        nome=dados["name"],
        jogo="pokemon",
        edicao=dados.get("set", {}).get("name", ""),
        raridade=dados.get("rarity", ""),
        imagem_url=candidatas[0] if candidatas else None,
        imagem_urls=candidatas,
        preco_usd=_preco(dados),
        numero=str(dados.get("localId", "")) or None,
        tipo=dados.get("category"),
        cores=dados.get("types", []),
    )


def buscar_carta(nome: str) -> Carta | None:
    """Busca uma carta de Pokémon pelo nome (primeiro resultado)."""
    resposta = http.get(f"{BASE}/cards", params={"name": nome}, timeout=10)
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
        time.sleep(0.1)  # pausa curta entre chamadas à TCGdex
        if carta:
            resultado[nome] = carta
    return resultado
