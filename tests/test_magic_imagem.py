"""Testes da seleção de imagem de Magic (Scryfall).

Impressões de edições futuras vêm com image_status placeholder/missing e a
imagem quebra na interface; nesse caso buscamos outra impressão da mesma
carta com scan válido, mantendo nome e preço da impressão principal.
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


def _carta_base(**extra):
    dados = {
        "name": "Lightning Bolt",
        "set_name": "Marvel Super Heroes Commander",
        "rarity": "uncommon",
        "prices": {"usd": "0.83"},
        "collector_number": "1",
        "type_line": "Instant",
        "cmc": 1,
        "colors": ["R"],
        "legalities": {"modern": "legal"},
        "oracle_id": "abc-123",
        "prints_search_uri": "https://api.scryfall.com/cards/search?q=oracleid%3Aabc-123&unique=prints",
    }
    dados.update(extra)
    return dados


def test_imagem_valida_direta_sem_busca_extra(monkeypatch):
    chamadas = []
    dados = _carta_base(
        image_status="highres_scan",
        image_uris={"normal": "https://cards.scryfall.io/normal/bolt.jpg"},
    )
    monkeypatch.setattr(
        magic.http, "get",
        lambda url, **k: chamadas.append(url) or RespostaFalsa(dados),
    )
    carta = magic.buscar_carta("Lightning Bolt")
    assert carta.imagem_url == "https://cards.scryfall.io/normal/bolt.jpg"
    assert carta.preco_usd == 0.83
    assert len(chamadas) == 1  # não buscou outras impressões


def test_placeholder_busca_outra_impressao(monkeypatch):
    principal = _carta_base(
        image_status="placeholder",
        image_uris={"normal": "https://cards.scryfall.io/placeholder.jpg"},
    )
    impressoes = {
        "data": [
            _carta_base(image_status="missing", image_uris={}),
            _carta_base(
                set_name="Magic 2011",
                image_status="lowres",
                image_uris={"large": "https://cards.scryfall.io/large/bolt-m11.jpg"},
            ),
            _carta_base(
                set_name="Secret Lair",
                image_status="highres_scan",
                image_uris={"normal": "https://cards.scryfall.io/normal/bolt-sld.jpg"},
            ),
        ],
        "has_more": False,
    }

    def fake_get(url, **kwargs):
        if "named" in url:
            return RespostaFalsa(principal)
        assert "prints" in url or "search" in url
        return RespostaFalsa(impressoes)

    monkeypatch.setattr(magic.http, "get", fake_get)
    carta = magic.buscar_carta("Lightning Bolt")
    # Prefere o scan highres; nome, edição e preço continuam os da principal.
    assert carta.imagem_url == "https://cards.scryfall.io/normal/bolt-sld.jpg"
    assert carta.edicao == "Marvel Super Heroes Commander"
    assert carta.preco_usd == 0.83 and carta.fonte == "Scryfall"


def test_duas_faces_com_imagem_na_face(monkeypatch):
    dados = _carta_base(
        name="Delver of Secrets // Insectile Aberration",
        image_status="highres_scan",
        card_faces=[
            {"name": "Delver of Secrets",
             "image_uris": {"normal": "https://cards.scryfall.io/normal/delver.jpg"}},
            {"name": "Insectile Aberration",
             "image_uris": {"normal": "https://cards.scryfall.io/normal/insect.jpg"}},
        ],
    )
    monkeypatch.setattr(magic.http, "get", lambda *a, **k: RespostaFalsa(dados))
    carta = magic.buscar_carta("Delver of Secrets")
    assert carta.imagem_url == "https://cards.scryfall.io/normal/delver.jpg"


def test_nenhuma_imagem_disponivel(monkeypatch):
    principal = _carta_base(image_status="missing", image_uris={})
    impressoes = {
        "data": [_carta_base(image_status="placeholder", image_uris={})],
        "has_more": False,
    }
    monkeypatch.setattr(
        magic.http, "get",
        lambda url, **k: RespostaFalsa(principal if "named" in url else impressoes),
    )
    carta = magic.buscar_carta("Lightning Bolt")
    assert carta is not None and carta.imagem_url is None
    assert carta.preco_usd == 0.83  # carta continua válida, só sem imagem


def test_falha_na_busca_de_impressoes_nao_quebra(monkeypatch):
    principal = _carta_base(image_status="placeholder", image_uris={})

    def fake_get(url, **kwargs):
        if "named" in url:
            return RespostaFalsa(principal)
        return RespostaFalsa({}, 403)  # prints bloqueado: segue sem imagem

    monkeypatch.setattr(magic.http, "get", fake_get)
    carta = magic.buscar_carta("Lightning Bolt")
    assert carta is not None and carta.imagem_url is None
