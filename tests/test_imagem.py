"""Testes do download server-side da imagem da carta (mocks, sem rede).

A URL externa nem sempre carrega no navegador de quem abre o app publicado;
baixamos os bytes no servidor, tentando as URLs candidatas em ordem.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import requests

from src import imagem, magic, pokemon
from src.carta import Carta

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
WEBP = b"RIFF\x24\x00\x00\x00WEBP" + b"\x00" * 16


class RespostaImagem:
    def __init__(self, conteudo=b"", status=200, content_type="image/jpeg"):
        self.content, self.status_code = conteudo, status
        self.headers = {"Content-Type": content_type}


def test_download_ok_usa_headers_e_timeout(monkeypatch):
    capturado = {}

    def fake_get(url, **kwargs):
        capturado.update(url=url, **kwargs)
        return RespostaImagem(JPEG)

    monkeypatch.setattr(imagem.http, "get", fake_get)
    assert imagem.baixar_imagem(["https://cards.scryfall.io/normal/bolt.jpg"]) == JPEG
    assert capturado["headers"]["User-Agent"].startswith("CardScanTCG/")
    assert capturado["headers"]["Accept"].startswith("image/")
    assert capturado["timeout"] == imagem.TIMEOUT


def test_ordem_das_tentativas_ate_funcionar(monkeypatch):
    tentativas = []
    respostas = {
        "https://img/normal.jpg": RespostaImagem(b"", 403, "text/html"),
        "https://img/large.jpg": RespostaImagem(b"<html>erro</html>", 200, "text/html"),
        "https://img/bolt.png": RespostaImagem(PNG, 200, "image/png"),
        "https://img/small.jpg": RespostaImagem(JPEG),
    }

    def fake_get(url, **kwargs):
        tentativas.append(url)
        return respostas[url]

    monkeypatch.setattr(imagem.http, "get", fake_get)
    urls = list(respostas)
    assert imagem.baixar_imagem(urls) == PNG
    # Tentou em ordem e parou na primeira imagem válida.
    assert tentativas == urls[:3]


def test_erro_de_rede_tenta_proxima_e_depois_desiste(monkeypatch):
    chamadas = []

    def fake_get(url, **kwargs):
        chamadas.append(url)
        if "quebrada" in url:
            raise requests.ConnectionError("sem rede")
        return RespostaImagem(WEBP, 200, "application/octet-stream")

    monkeypatch.setattr(imagem.http, "get", fake_get)
    assert imagem.baixar_imagem(["https://img/quebrada.webp", "https://img/ok.webp"]) == WEBP

    monkeypatch.setattr(
        imagem.http, "get",
        lambda *a, **k: (_ for _ in ()).throw(requests.Timeout("lento")),
    )
    assert imagem.baixar_imagem(["https://img/a.jpg", "https://img/b.jpg"]) is None


def test_sem_urls_ou_conteudo_invalido(monkeypatch):
    assert imagem.baixar_imagem(None) is None
    assert imagem.baixar_imagem([]) is None
    monkeypatch.setattr(
        imagem.http, "get",
        lambda *a, **k: RespostaImagem(b"nao e imagem", 200, "text/plain"),
    )
    assert imagem.baixar_imagem("https://img/x.jpg") is None


def test_carta_urls_imagem_sem_duplicatas():
    carta = Carta(
        "Lightning Bolt", "magic", "M11", "common",
        imagem_url="https://img/normal.jpg",
        imagem_urls=["https://img/normal.jpg", "https://img/large.jpg"],
    )
    assert carta.urls_imagem == ["https://img/normal.jpg", "https://img/large.jpg"]


def test_magic_candidatas_todos_os_tamanhos(monkeypatch):
    dados = {
        "name": "Lightning Bolt", "set_name": "Magic 2011", "rarity": "common",
        "image_status": "highres_scan",
        "image_uris": {
            "small": "https://img/small.jpg", "png": "https://img/bolt.png",
            "normal": "https://img/normal.jpg", "large": "https://img/large.jpg",
        },
        "prices": {"usd": "0.83"},
    }

    class R:
        status_code, headers = 200, {}
        def json(self): return dados
        def raise_for_status(self): pass

    monkeypatch.setattr(magic.http, "get", lambda *a, **k: R())
    carta = magic.buscar_carta("Lightning Bolt")
    assert carta.urls_imagem == [
        "https://img/normal.jpg", "https://img/large.jpg",
        "https://img/bolt.png", "https://img/small.jpg",
    ]


def test_pokemon_candidatas_high_low(monkeypatch):
    busca = [{"id": "base1-58", "name": "Pikachu"}]
    detalhe = {"name": "Pikachu", "set": {"name": "Base"}, "rarity": "Common",
               "image": "https://assets.tcgdex.net/pt/base/base1/58",
               "localId": "58", "category": "Pokémon", "types": ["Lightning"]}

    class R:
        status_code, headers = 200, {}
        def __init__(self, dados): self._dados = dados
        def json(self): return self._dados
        def raise_for_status(self): pass

    respostas = iter([R(busca), R(detalhe)])
    monkeypatch.setattr(pokemon.http, "get", lambda *a, **k: next(respostas))
    carta = pokemon.buscar_carta("Pikachu")
    assert carta.urls_imagem[0].endswith("/high.webp")
    assert carta.urls_imagem[1].endswith("/low.webp")


class CartaAntiga:
    """Objeto como o cache antigo devolvia: sem imagem_urls/urls_imagem/fonte."""

    def __init__(self):
        self.nome = "Counterspell"
        self.imagem_url = "https://exemplo.test/counterspell.jpg"


class CartaAntigaSemNada:
    nome = "Sem Imagem"


def test_urls_da_carta_tolera_objeto_antigo():
    assert imagem.urls_da_carta(CartaAntiga()) == ["https://exemplo.test/counterspell.jpg"]
    assert imagem.urls_da_carta(CartaAntigaSemNada()) == []
    assert imagem.urls_da_carta(None) == []
