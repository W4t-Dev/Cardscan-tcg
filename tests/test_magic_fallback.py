"""Testes do fallback de Magic: Scryfall 403/429 -> magicthegathering.io."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import http, magic


class RespostaFalsa:
    def __init__(self, dados, status=200):
        self._dados, self.status_code, self.headers = dados, status, {}

    def json(self):
        return self._dados

    def raise_for_status(self):
        if self.status_code >= 400:
            raise Exception(f"HTTP {self.status_code}")


SOL_RING_ALT = {
    "cards": [
        {"name": "Sol Ring", "setName": "Commander 2014", "set": "C14",
         "rarity": "Uncommon", "type": "Artifact", "number": "270",
         "cmc": 1.0, "colors": [],
         "imageUrl": "http://gatherer.wizards.com/Handlers/Image.ashx?multiverseid=1&type=card",
         "legalities": [{"format": "Commander", "legality": "Legal"}]},
        {"name": "Sol Ring (outra edição)", "setName": "Outra", "rarity": "Rare"},
    ]
}


def test_accept_recomendado_pela_scryfall():
    assert http.HEADERS["Accept"] == "application/json;q=0.9,*/*;q=0.8"


def test_fallback_403_busca_carta(monkeypatch):
    chamadas = []

    def fake_get(url, **kwargs):
        chamadas.append(url)
        if "scryfall" in url:
            return RespostaFalsa({}, 403)
        assert "magicthegathering.io" in url
        assert kwargs["params"]["name"] == "Sol Ring"
        return RespostaFalsa(SOL_RING_ALT)

    monkeypatch.setattr(magic.http, "get", fake_get)
    carta = magic.buscar_carta("Sol Ring")
    assert carta.nome == "Sol Ring"  # nome exato, não a outra edição
    assert carta.edicao == "Commander 2014" and carta.raridade == "uncommon"
    assert carta.tipo == "Artifact" and carta.numero == "270"
    assert carta.imagem_url.startswith("https://")
    assert carta.preco_usd is None  # fonte alternativa não tem preço
    assert carta.fonte == "magicthegathering.io"
    assert carta.legalidades == {"commander": "legal"}
    assert len(chamadas) == 2


def test_fallback_429_e_cores(monkeypatch):
    alt = {"cards": [{"name": "Lightning Bolt", "setName": "Magic 2011",
                      "rarity": "Common", "type": "Instant", "number": "149",
                      "cmc": 1.0, "colors": ["Red"]}]}
    monkeypatch.setattr(
        magic.http, "get",
        lambda url, **k: RespostaFalsa({}, 429) if "scryfall" in url else RespostaFalsa(alt),
    )
    carta = magic.buscar_carta("Lightning Bolt")
    assert carta.cores == ["R"] and carta.custo_mana == 1.0
    assert carta.imagem_url is None and carta.preco_usd is None


def test_sem_fallback_em_404(monkeypatch):
    chamadas = []
    monkeypatch.setattr(
        magic.http, "get",
        lambda url, **k: chamadas.append(url) or RespostaFalsa({}, 404),
    )
    assert magic.buscar_carta("carta-inexistente-xyz") is None
    assert len(chamadas) == 1  # não consultou a fonte alternativa


def test_fallback_deck_403(monkeypatch):
    monkeypatch.setattr(magic.time, "sleep", lambda *_: None)
    monkeypatch.setattr(magic.http, "post", lambda *a, **k: RespostaFalsa({}, 403))

    def fake_get(url, **kwargs):
        nome = kwargs["params"]["name"]
        if nome == "Sol Ring":
            return RespostaFalsa(SOL_RING_ALT)
        return RespostaFalsa({"cards": []})

    monkeypatch.setattr(magic.http, "get", fake_get)
    cartas = magic.buscar_varias(["Sol Ring", "Inexistente"])
    assert list(cartas) == ["Sol Ring"]
    assert cartas["Sol Ring"].fonte == "magicthegathering.io"
    assert cartas["Sol Ring"].preco_usd is None
