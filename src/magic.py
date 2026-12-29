"""Adaptador de Magic: The Gathering — API pública da Scryfall.

Documentação: https://scryfall.com/docs/api
"""
import time

from src import http
from src.carta import Carta

BASE = "https://api.scryfall.com"
HEADERS = http.HEADERS


def _para_carta(dados: dict) -> Carta:
    imagem = None
    if dados.get("image_uris"):
        imagem = dados["image_uris"].get("normal")
    elif dados.get("card_faces"):  # cartas de duas faces
        imagem = dados["card_faces"][0].get("image_uris", {}).get("normal")

    preco = dados.get("prices", {}).get("usd")
    return Carta(
        nome=dados["name"],
        jogo="magic",
        edicao=dados.get("set_name", ""),
        raridade=dados.get("rarity", ""),
        imagem_url=imagem,
        preco_usd=float(preco) if preco else None,
        numero=dados.get("collector_number"),
        tipo=dados.get("type_line"),
        custo_mana=dados.get("cmc"),
        cores=dados.get("colors", []),
        legalidades=dados.get("legalities", {}),
    )


def buscar_carta(nome: str) -> Carta | None:
    """Busca uma carta de Magic pelo nome (aceita nome aproximado)."""
    resposta = http.get(f"{BASE}/cards/named", params={"fuzzy": nome}, timeout=10)
    if resposta.status_code == 404:
        return None
    resposta.raise_for_status()
    return _para_carta(resposta.json())


def buscar_varias(nomes: list[str]) -> dict[str, Carta]:
    """Busca várias cartas de uma vez (endpoint de coleção da Scryfall).

    Devolve um dicionário nome-buscado -> Carta, só com as encontradas.
    """
    encontradas: dict[str, Carta] = {}
    # A Scryfall aceita até 75 identificadores por chamada.
    for i in range(0, len(nomes), 75):
        lote = nomes[i:i + 75]
        resposta = http.post(
            f"{BASE}/cards/collection",
            json={"identifiers": [{"name": n} for n in lote]},
            timeout=15,
        )
        time.sleep(0.1)  # respeita o rate limit da Scryfall entre lotes
        resposta.raise_for_status()
        for dados in resposta.json().get("data", []):
            carta = _para_carta(dados)
            encontradas[carta.nome.lower()] = carta
    # Reindexa pelo nome que foi pedido (a API pode devolver nome levemente diferente).
    resultado = {}
    for nome in nomes:
        carta = encontradas.get(nome.lower())
        if carta is None:  # tenta casar pelo início do nome (cartas de duas faces)
            for chave, valor in encontradas.items():
                if chave.startswith(nome.lower()):
                    carta = valor
                    break
        if carta:
            resultado[nome] = carta
    return resultado
