"""Leitura com IA de visão (Hugging Face) — tudo com mock, sem rede.

Casos: sem chave (app segue como hoje), resposta boa, resposta que não
casa / sem nome, erro HTTP, timeout e erro de rede. A validação contra
o catálogo mora na tela; aqui garantimos que a IA nunca inventa nome
nem derruba o app.
"""
import io
import sys
from pathlib import Path

import requests
from PIL import Image

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from src import visao_ia


def _foto():
    buffer = io.BytesIO()
    Image.new("RGB", (800, 1100), (30, 30, 60)).save(buffer, format="JPEG")
    return buffer.getvalue()


class RespostaFalsa:
    def __init__(self, status_code=200, dados=None):
        self.status_code = status_code
        self._dados = dados or {}

    def json(self):
        return self._dados


def _resposta_texto(texto):
    return RespostaFalsa(200, {
        "choices": [{"message": {"content": texto}}],
    })


def test_sem_chave_nao_chama_api_e_nao_quebra():
    chamou = []

    def post(*args, **kwargs):
        chamou.append(True)
        raise AssertionError("não devia chamar a API sem chave")

    resultado = visao_ia.ler_carta_ia(_foto(), token="", post=post)
    assert resultado["status"] == "nao_configurado"
    assert resultado["nome"] is None
    assert not chamou


def test_token_vem_de_secrets_ou_ambiente():
    assert visao_ia.obter_token({"HF_TOKEN": " abc "}, {}) == "abc"
    assert visao_ia.obter_token({}, {"HF_TOKEN": "xyz"}) == "xyz"
    assert visao_ia.obter_token(None, {}) == ""
    assert visao_ia.obter_modelo({}, {}) == visao_ia.MODELO_PADRAO
    assert visao_ia.obter_modelo({"HF_MODEL": "Outro/Modelo"}, {}) == "Outro/Modelo"


def test_resposta_boa_le_nome_e_numero():
    capturado = {}

    def post(url, headers=None, json=None, timeout=None):
        capturado.update(url=url, headers=headers, json=json, timeout=timeout)
        return _resposta_texto(
            '{"nome": "Mew ex", "numero_edicao": "152/128", "jogo": "Pokémon"}'
        )

    resultado = visao_ia.ler_carta_ia(_foto(), token="token-teste", post=post)
    assert resultado["status"] == "ok"
    assert resultado["nome"] == "Mew ex"
    assert resultado["numero_edicao"] == "152/128"
    # Chave só no cabeçalho da chamada; imagem vai como data URI.
    assert capturado["headers"]["Authorization"] == "Bearer token-teste"
    conteudo = capturado["json"]["messages"][0]["content"]
    assert conteudo[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert capturado["json"]["model"] == visao_ia.MODELO_PADRAO


def test_resposta_sem_nome_vira_sem_leitura():
    def post(*args, **kwargs):
        return _resposta_texto(
            '```json\n{"nome": null, "numero_edicao": null, "jogo": null}\n```'
        )

    resultado = visao_ia.ler_carta_ia(_foto(), token="t", post=post)
    assert resultado["status"] == "sem_leitura"
    assert resultado["nome"] is None
    assert "não conseguiu ler" in resultado["mensagem"]


def test_resposta_fora_do_json_nao_inventa_carta():
    def post(*args, **kwargs):
        return _resposta_texto("Acho que é um Pikachu, talvez.")

    resultado = visao_ia.ler_carta_ia(_foto(), token="t", post=post)
    assert resultado["status"] == "sem_leitura"
    assert resultado["nome"] is None


def test_erro_http_sem_creditos_mensagem_honesta():
    def post(*args, **kwargs):
        return RespostaFalsa(402, {"error": "no credits"})

    resultado = visao_ia.ler_carta_ia(_foto(), token="t", post=post)
    assert resultado["status"] == "erro"
    assert "sem créditos" in resultado["mensagem"]


def test_timeout_degrada_sem_traceback():
    def post(*args, **kwargs):
        raise requests.Timeout()

    resultado = visao_ia.ler_carta_ia(_foto(), token="t", post=post)
    assert resultado["status"] == "erro"
    assert "demorou demais" in resultado["mensagem"]


def test_erro_de_rede_degrada_sem_traceback():
    def post(*args, **kwargs):
        raise requests.ConnectionError("sem rede")

    resultado = visao_ia.ler_carta_ia(_foto(), token="t", post=post)
    assert resultado["status"] == "erro"
    assert resultado["nome"] is None


def test_foto_invalida_nao_chama_api():
    resultado = visao_ia.ler_carta_ia(
        b"isto nao e uma foto", token="t",
        post=lambda *a, **k: (_ for _ in ()).throw(AssertionError()),
    )
    assert resultado["status"] == "erro"
