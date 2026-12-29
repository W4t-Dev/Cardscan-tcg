"""Testes das fontes alternativas de imagem de Magic.

Na nuvem, cards.scryfall.io pode responder 403 para o IP compartilhado.
Ordem das candidatas: URLs da Scryfall -> endpoint de imagem da API
(api.scryfall.com/cards/{id}?format=image) -> Gatherer/Wizards via
magicthegathering.io (consultado só se as anteriores falharem).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import magic


class RespostaFalsa:
    def __init__(self, dados, status=200):
        self._dados, self.status_code, self.headers = dados, status, {}

    def json(self):
        return self._dados

    def raise_for_status(self):
        if self.status_code >= 400:
            raise Exception(f"HTTP {self.status_code}")


def _dados_scryfall(**extra):
    dados = {
        "id": "8ee443cc-e17a-493b-9c93-1f9e141a30e4",
        "name": "Sol Ring",
        "set_name": "Commander Masters",
        "rarity": "uncommon",
        "prices": {"usd": "1.89"},
        "collector_number": "396",
        "type_line": "Artifact",
        "cmc": 1,
        "colors": [],
        "legalities": {"commander": "legal"},
        "image_status": "highres_scan",
        "image_uris": {
            "normal": "https://cards.scryfall.io/normal/sol.jpg",
            "large": "https://cards.scryfall.io/large/sol.jpg",
        },
    }
    dados.update(extra)
    return dados


def test_endpoint_apos_urls_scryfall(monkeypatch):
    monkeypatch.setattr(
        magic.http, "get", lambda *a, **k: RespostaFalsa(_dados_scryfall())
    )
    carta = magic.buscar_carta("Sol Ring")
    assert carta.imagem_urls == [
        "https://cards.scryfall.io/normal/sol.jpg",
        "https://cards.scryfall.io/large/sol.jpg",
        "https://api.scryfall.com/cards/8ee443cc-e17a-493b-9c93-1f9e141a30e4"
        "?format=image&version=normal",
        "https://api.scryfall.com/cards/8ee443cc-e17a-493b-9c93-1f9e141a30e4"
        "?format=image&version=large",
    ]
    assert carta.preco_usd == 1.89  # preço em reais continua vindo da Scryfall


def test_endpoint_fora_em_placeholder():
    # Endpoint de impressão placeholder devolveria imagem genérica: fora.
    dados = _dados_scryfall(image_status="placeholder")
    assert magic._urls_endpoint_imagem(dados) == []
    assert magic._urls_endpoint_imagem({"image_status": "missing"}) == []
    assert magic._urls_endpoint_imagem({}) == []  # sem id, sem endpoint


def test_gatherer_prefere_exato_com_multiverseid(monkeypatch):
    resposta = {
        "cards": [
            {"name": "Sol Ring", "imageUrl": None},
            {
                "name": "Sol Ring",
                "multiverseid": 466898,
                "imageUrl": "http://gatherer.wizards.com/Handlers/Image.ashx"
                            "?multiverseid=466898&type=card",
            },
            {"name": "Sol Talisman", "multiverseid": 111},
        ]
    }
    monkeypatch.setattr(magic.http, "get", lambda *a, **k: RespostaFalsa(resposta))
    assert magic.buscar_imagens_gatherer("Sol Ring") == [
        "https://gatherer.wizards.com/Handlers/Image.ashx"
        "?multiverseid=466898&type=card"
    ]


def test_gatherer_extrai_multiverseid_da_imageurl(monkeypatch):
    resposta = {
        "cards": [{
            "name": "Counterspell",
            "imageUrl": "http://gatherer.wizards.com/Handlers/Image.ashx"
                        "?multiverseid=425841&type=card",
        }]
    }
    monkeypatch.setattr(magic.http, "get", lambda *a, **k: RespostaFalsa(resposta))
    assert magic.buscar_imagens_gatherer("Counterspell") == [
        "https://gatherer.wizards.com/Handlers/Image.ashx"
        "?multiverseid=425841&type=card"
    ]


def test_gatherer_falha_devolve_vazio(monkeypatch):
    monkeypatch.setattr(
        magic.http, "get", lambda *a, **k: RespostaFalsa({}, 503)
    )
    assert magic.buscar_imagens_gatherer("Sol Ring") == []

    def explode(*a, **k):
        raise ConnectionError("sem rede")

    monkeypatch.setattr(magic.http, "get", explode)
    assert magic.buscar_imagens_gatherer("Sol Ring") == []


def test_carta_alt_usa_gatherer_https():
    carta = magic._para_carta_alt({
        "name": "Sol Ring",
        "setName": "Commander 2019",
        "rarity": "Uncommon",
        "multiverseid": 466898,
        "imageUrl": "http://gatherer.wizards.com/Handlers/Image.ashx"
                    "?multiverseid=466898&type=card",
    })
    assert carta.imagem_url == (
        "https://gatherer.wizards.com/Handlers/Image.ashx"
        "?multiverseid=466898&type=card"
    )
    assert carta.imagem_urls == [carta.imagem_url]
