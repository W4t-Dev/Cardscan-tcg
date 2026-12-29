"""Adaptador de Magic: The Gathering — Scryfall, com fallback.

Fonte principal: API pública da Scryfall (https://scryfall.com/docs/api),
que traz imagem e preço de mercado.

Fallback: o filtro de tráfego da Scryfall pode responder HTTP 403 para IPs
compartilhados (ex.: Streamlit Cloud), mesmo com User-Agent e Accept
corretos — ver https://scryfall.com/docs/faqs/i-m-having-trouble-accessing-the-scryfall-api-or-i-m-blocked-17
Nesse caso (403/429 persistente, após os retries do cliente HTTP), buscamos
na API pública magicthegathering.io, que identifica a carta (nome, edição,
raridade, tipo, número, imagem), mas NÃO tem preço — preco_usd fica None e
a interface avisa. Nenhum preço é inventado.
"""
import time

from src import http
from src.carta import Carta

BASE = "https://api.scryfall.com"
BASE_ALT = "https://api.magicthegathering.io/v1"
HEADERS = http.HEADERS

STATUS_FALLBACK = {403, 429}  # bloqueio/rate limit persistente da Scryfall
LIMITE_FALLBACK_DECK = 100    # teto de buscas individuais no fallback de deck

_CORES_ALT = {"White": "W", "Blue": "U", "Black": "B", "Red": "R", "Green": "G"}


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
        fonte="Scryfall",
    )


def _para_carta_alt(dados: dict) -> Carta:
    """Converte uma carta da magicthegathering.io (sem preço) p/ o modelo único."""
    imagem = dados.get("imageUrl")
    if imagem and imagem.startswith("http://"):
        imagem = "https://" + imagem[len("http://"):]
    legalidades = {
        item.get("format", "").lower(): item.get("legality", "").lower()
        for item in dados.get("legalities", [])
        if item.get("format")
    }
    return Carta(
        nome=dados["name"],
        jogo="magic",
        edicao=dados.get("setName") or dados.get("set", ""),
        raridade=(dados.get("rarity") or "").lower(),
        imagem_url=imagem,
        preco_usd=None,  # a fonte alternativa não publica preços
        numero=str(dados["number"]) if dados.get("number") is not None else None,
        tipo=dados.get("type"),
        custo_mana=dados.get("cmc"),
        cores=[_CORES_ALT.get(cor, cor) for cor in dados.get("colors", [])],
        legalidades=legalidades,
        fonte="magicthegathering.io",
    )


def _buscar_alt(nome: str) -> Carta | None:
    """Busca uma carta na magicthegathering.io, preferindo o nome exato."""
    resposta = http.get(
        f"{BASE_ALT}/cards", params={"name": nome, "pageSize": 20}, timeout=15
    )
    resposta.raise_for_status()
    cartas = resposta.json().get("cards", [])
    if not cartas:
        return None
    alvo = nome.strip().lower()
    escolhida = next(
        (c for c in cartas if c.get("name", "").lower() == alvo),
        next(
            (c for c in cartas if c.get("name", "").lower().startswith(alvo)),
            cartas[0],
        ),
    )
    return _para_carta_alt(escolhida)


def buscar_carta(nome: str) -> Carta | None:
    """Busca uma carta de Magic pelo nome (aceita nome aproximado).

    Se a Scryfall bloquear (403/429), cai para a magicthegathering.io.
    """
    resposta = http.get(f"{BASE}/cards/named", params={"fuzzy": nome}, timeout=10)
    if resposta.status_code == 404:
        return None
    if resposta.status_code in STATUS_FALLBACK:
        return _buscar_alt(nome)
    resposta.raise_for_status()
    return _para_carta(resposta.json())


def _buscar_varias_alt(nomes: list[str]) -> dict[str, Carta]:
    """Fallback de deck: uma busca por carta na fonte alternativa (com teto)."""
    resultado: dict[str, Carta] = {}
    for nome in nomes[:LIMITE_FALLBACK_DECK]:
        try:
            carta = _buscar_alt(nome)
        except Exception:
            carta = None  # uma falha isolada não derruba a análise do deck
        if carta:
            resultado[nome] = carta
        time.sleep(0.1)  # gentileza com o rate limit da API alternativa
    return resultado


def buscar_varias(nomes: list[str]) -> dict[str, Carta]:
    """Busca várias cartas de uma vez (endpoint de coleção da Scryfall).

    Devolve um dicionário nome-buscado -> Carta, só com as encontradas.
    Se a Scryfall bloquear (403/429), usa a fonte alternativa carta a carta.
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
        if resposta.status_code in STATUS_FALLBACK:
            return _buscar_varias_alt(nomes)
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
