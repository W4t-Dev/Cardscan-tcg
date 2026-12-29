"""Diagnóstico da imagem e falha fora do cache.

Contexto: no app publicado a imagem Magic ficava no placeholder mesmo
após as fontes alternativas. Suspeita principal: baixar_imagem_cache
guardava o None da falha por 24h (st.cache_data cacheia retorno, mas
NÃO cacheia exceção). Agora a falha levanta ImagemIndisponivel com o
diagnóstico de cada URL tentada, exibido num expander para print.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
import requests

from src import imagem, magic

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
GATHERER = (
    "https://gatherer.wizards.com/Handlers/Image.ashx"
    "?multiverseid=466898&type=card"
)


class RespostaImagem:
    def __init__(self, conteudo=b"", status=200, content_type="image/jpeg"):
        self.content, self.status_code = conteudo, status
        self.headers = {"Content-Type": content_type}


def test_falha_levanta_e_nao_vira_retorno_cacheavel(monkeypatch):
    # O app usa baixar_ou_levantar dentro do st.cache_data: como exceção
    # não é cacheada, a próxima visita tenta de novo em vez de reusar None.
    monkeypatch.setattr(
        imagem.http, "get",
        lambda *a, **k: RespostaImagem(b"bloqueado", 403, "text/html"),
    )
    with pytest.raises(imagem.ImagemIndisponivel) as exc:
        imagem.baixar_ou_levantar(["https://cards.scryfall.io/normal/sol.jpg"])
    assert exc.value.tentativas[0]["resultado"].startswith("HTTP 403")


def test_detalhado_registra_cada_tentativa_em_ordem(monkeypatch):
    respostas = {
        "https://cards.scryfall.io/normal/sol.jpg": RespostaImagem(b"x", 403, "text/html"),
        "https://api.scryfall.com/cards/abc?format=image&version=normal":
            RespostaImagem(b"<html>", 200, "text/html"),
        GATHERER: RespostaImagem(JPEG),
    }
    monkeypatch.setattr(imagem.http, "get", lambda url, **k: respostas[url])
    conteudo, tentativas = imagem.baixar_imagem_detalhado(list(respostas))
    assert conteudo == JPEG
    assert [t["url"] for t in tentativas] == list(respostas)  # ordem final
    assert tentativas[0]["resultado"].startswith("HTTP 403")
    assert "conteúdo inválido" in tentativas[1]["resultado"]
    assert tentativas[2]["resultado"].startswith("OK")


def test_detalhado_erro_de_rede(monkeypatch):
    def explode(*a, **k):
        raise requests.ConnectionError("sem rede")

    monkeypatch.setattr(imagem.http, "get", explode)
    conteudo, tentativas = imagem.baixar_imagem_detalhado([GATHERER])
    assert conteudo is None
    assert "ConnectionError" in tentativas[0]["resultado"]


def test_resumir_url_e_url_gatherer():
    resumo = imagem.resumir_url(GATHERER)
    assert resumo.startswith("gatherer.wizards.com/Handlers/Image.ashx?multiverseid=")
    assert imagem.url_gatherer(["https://cards.scryfall.io/a.jpg", GATHERER]) == GATHERER
    # http (sem s) não serve para o navegador em página https (mixed content).
    assert imagem.url_gatherer([GATHERER.replace("https://", "http://")]) is None
    assert imagem.url_gatherer([]) is None


def test_gatherer_detalhado_monta_url_e_informa(monkeypatch):
    class R:
        status_code, headers = 200, {}

        def json(self):
            return {"cards": [
                {"name": "Sol Ring", "imageUrl": None},
                {"name": "Sol Ring", "multiverseid": 466898},
            ]}

    capturado = {}

    def fake_get(url, **kwargs):
        capturado.update(url=url, **kwargs)
        return R()

    monkeypatch.setattr(magic.http, "get", fake_get)
    urls, info = magic.buscar_imagens_gatherer_detalhado("Sol Ring")
    assert urls == [GATHERER]  # multiverseid correto na URL montada
    assert "multiverseid=466898" in info
    assert capturado["params"] == {"name": "Sol Ring", "pageSize": 20}


def test_gatherer_detalhado_falhas(monkeypatch):
    class R:
        status_code, headers = 503, {}

        def json(self):
            return {}

    monkeypatch.setattr(magic.http, "get", lambda *a, **k: R())
    urls, info = magic.buscar_imagens_gatherer_detalhado("Sol Ring")
    assert urls == [] and "HTTP 503" in info

    monkeypatch.setattr(
        magic.http, "get",
        lambda *a, **k: (_ for _ in ()).throw(ConnectionError("sem rede")),
    )
    urls, info = magic.buscar_imagens_gatherer_detalhado("Sol Ring")
    assert urls == [] and "ConnectionError" in info
