"""Testes da API FastAPI (api/main.py), sem rede.

Os adaptadores de Magic/Pokémon são trocados por funções falsas com
monkeypatch, igual ao resto da suíte. Se o FastAPI não estiver
instalado (ambiente só do Streamlit, por exemplo), o arquivo inteiro
é pulado em vez de quebrar a coleta dos outros testes — no CI ele
está instalado via requirements-dev.txt e os testes rodam.
"""
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from api import main as api_main
from src.carta import Carta

cliente = TestClient(api_main.app)


def _carta_magic(nome="Sol Ring"):
    return Carta(
        nome=nome, jogo="magic", edicao="Commander Masters",
        raridade="uncommon", imagem_url="https://exemplo/sol-ring.jpg",
        preco_usd=1.23, numero="396", tipo="Artifact", fonte="Scryfall",
    )


def _carta_pokemon(nome="Pikachu"):
    return Carta(
        nome=nome, jogo="pokemon", edicao="Base Set", raridade="Common",
        imagem_url="https://exemplo/pikachu.jpg", preco_usd=0.50,
        numero="58/102", fonte="TCGdex",
    )


def test_saude():
    resposta = cliente.get("/saude")
    assert resposta.status_code == 200
    assert resposta.json()["status"] == "ok"
    assert resposta.json()["versao_api"] == api_main.VERSAO_API


def test_raiz_lista_endpoints():
    resposta = cliente.get("/")
    assert resposta.status_code == 200
    assert "/cartas/buscar" in resposta.json()["endpoints"]["buscar_carta"]


def test_buscar_magic(monkeypatch):
    monkeypatch.setattr(api_main.magic, "buscar_carta",
                        lambda nome, **kw: _carta_magic(nome))
    monkeypatch.setattr(api_main.pokemon, "buscar_carta",
                        lambda nome, **kw: None)
    resposta = cliente.get("/cartas/buscar",
                           params={"nome": "Sol Ring", "jogo": "magic"})
    assert resposta.status_code == 200
    dados = resposta.json()
    assert dados["nome"] == "Sol Ring"
    assert dados["jogo"] == "magic"
    assert dados["preco_usd"] == 1.23
    assert dados["imagem_urls"] == ["https://exemplo/sol-ring.jpg"]
    assert dados["usou_outro_jogo"] is False


def test_buscar_pokemon_com_numero(monkeypatch):
    chamadas = []

    def falso(nome, numero=None, total=None, codigo=None):
        chamadas.append((nome, numero, total, codigo))
        return _carta_pokemon(nome)

    monkeypatch.setattr(api_main.pokemon, "buscar_carta", falso)
    monkeypatch.setattr(api_main.magic, "buscar_carta",
                        lambda nome, **kw: None)
    resposta = cliente.get(
        "/cartas/buscar",
        params={"nome": "Pikachu", "jogo": "pokemon", "numero": "58",
                "total": "102"},
    )
    assert resposta.status_code == 200
    assert resposta.json()["jogo"] == "pokemon"
    assert ("Pikachu", "58", "102", None) in chamadas


def test_auto_cai_para_o_outro_jogo(monkeypatch):
    # Nome que só existe em Pokémon, sem escolher jogo: acha igual e
    # avisa que veio do outro jogo, igual ao app.
    monkeypatch.setattr(api_main.magic, "buscar_carta",
                        lambda nome, **kw: None)
    monkeypatch.setattr(api_main.pokemon, "buscar_carta",
                        lambda nome, **kw: _carta_pokemon(nome))
    resposta = cliente.get("/cartas/buscar", params={"nome": "Pikachu"})
    assert resposta.status_code == 200
    assert resposta.json()["jogo"] == "pokemon"
    assert resposta.json()["usou_outro_jogo"] is True


def test_carta_inexistente_da_404(monkeypatch):
    monkeypatch.setattr(api_main.magic, "buscar_carta",
                        lambda nome, **kw: None)
    monkeypatch.setattr(api_main.pokemon, "buscar_carta",
                        lambda nome, **kw: None)
    resposta = cliente.get("/cartas/buscar",
                           params={"nome": "carta que nao existe xyz"})
    assert resposta.status_code == 404


def test_api_do_jogo_fora_do_ar_da_502(monkeypatch):
    def quebra(nome, **kw):
        raise RuntimeError("timeout")

    monkeypatch.setattr(api_main.magic, "buscar_carta", quebra)
    monkeypatch.setattr(api_main.pokemon, "buscar_carta", quebra)
    resposta = cliente.get("/cartas/buscar", params={"nome": "Sol Ring"})
    assert resposta.status_code == 502


def test_sem_nome_da_422():
    assert cliente.get("/cartas/buscar").status_code == 422
    assert cliente.get("/cartas/buscar",
                       params={"nome": ""}).status_code == 422


def test_jogo_invalido_da_422():
    resposta = cliente.get("/cartas/buscar",
                           params={"nome": "Pikachu", "jogo": "yugioh"})
    assert resposta.status_code == 422
