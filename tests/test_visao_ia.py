"""Leitura com IA de visão (Groq principal, HF alternativa) — mock, sem rede.

Com chave, a IA é a leitura principal (nome, jogo, número da edição e
código da coleção) e o OCR clássico só entra de reserva. Casos: sem
chave (só OCR), IA lê nome+número e confirma edição exata, IA falha e
OCR assume, resposta sem casamento não inventa, uma chamada por foto
com reler pelo botão, erro HTTP/limite, timeout e erro de rede.
"""
import io
import sys
from pathlib import Path

import requests
from PIL import Image

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from src import correcao, visao_ia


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
    assert visao_ia.obter_chave_groq({"GROQ_API_KEY": " abc "}, {}) == "abc"
    assert visao_ia.obter_chave_groq({}, {"GROQ_API_KEY": "xyz"}) == "xyz"
    assert visao_ia.obter_modelo_groq({}, {}) == "qwen/qwen3.8-27b"
    assert visao_ia.obter_modelo_groq(
        {"GROQ_MODEL": "outro/modelo"}, {}) == "outro/modelo"
    assert visao_ia.obter_modelo_groq(
        {}, {"GROQ_MODEL": "ambiente/modelo"}) == "ambiente/modelo"
    assert visao_ia.obter_token({"HF_TOKEN": " abc "}, {}) == "abc"
    assert visao_ia.obter_token({}, {"HF_TOKEN": "xyz"}) == "xyz"
    assert visao_ia.obter_token(None, {}) == ""
    assert visao_ia.obter_modelo({}, {}) == visao_ia.MODELO_PADRAO_HF
    assert visao_ia.obter_modelo({"HF_MODEL": "Outro/Modelo"}, {}) == "Outro/Modelo"


def test_configuracao_groq_tem_prioridade_e_hf_e_alternativa():
    config = visao_ia.obter_configuracao(
        {"GROQ_API_KEY": "groq", "HF_TOKEN": "hf"}, {})
    assert config == {
        "provedor": "groq", "token": "groq",
        "modelo": "qwen/qwen3.8-27b",
    }
    config = visao_ia.obter_configuracao({"HF_TOKEN": "hf"}, {})
    assert config["provedor"] == "huggingface"
    assert config["modelo"] == visao_ia.MODELO_PADRAO_HF
    config = visao_ia.obter_configuracao(None, {})
    assert config["provedor"] == "" and config["token"] == ""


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
    assert capturado["url"] == visao_ia.ENDPOINT_GROQ
    assert capturado["json"]["model"] == "qwen/qwen3.8-27b"
    assert resultado["provedor"] == "groq"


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

    resultado = visao_ia.ler_carta_ia(
        _foto(), token="t", post=post, provedor="huggingface")
    assert resultado["status"] == "erro"
    assert "sem créditos" in resultado["mensagem"]


def test_limite_gratuito_groq_429_mensagem_amigavel():
    def post(*args, **kwargs):
        return RespostaFalsa(429, {"error": "rate limit"})

    resultado = visao_ia.ler_carta_ia(_foto(), token="t", post=post)
    assert resultado["status"] == "erro"
    assert "limite gratuito da Groq" in resultado["mensagem"]
    assert "leitor comum de reserva" in resultado["mensagem"]


def test_hugging_face_continua_como_alternativa():
    capturado = {}

    def post(url, headers=None, json=None, timeout=None):
        capturado.update(url=url, json=json)
        return _resposta_texto(
            '{"nome": "Mew ex", "numero_edicao": "152/128", "jogo": "Pokémon"}'
        )

    resultado = visao_ia.ler_carta_ia(
        _foto(), token="t", post=post, provedor="huggingface")
    assert resultado["status"] == "ok"
    assert capturado["url"] == visao_ia.ENDPOINT_HF
    assert capturado["json"]["model"] == visao_ia.MODELO_PADRAO_HF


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


def test_prompt_pede_nome_jogo_numero_e_codigo():
    prompt = visao_ia.PROMPT
    for trecho in ("nome exato", "jogo", "número da edição",
                   "código curto da coleção", "152/128", "108/084",
                   "codigo_colecao", "Não chute"):
        assert trecho in prompt


def test_ia_le_nome_numero_codigo_e_confirma_edicao_exata():
    def post(*args, **kwargs):
        return _resposta_texto(
            '{"nome": "Gladion\'s Final Battle", "jogo": "Pokémon", '
            '"numero_edicao": "108/084", "codigo_colecao": "PBL"}'
        )

    resultado = visao_ia.ler_carta_ia(_foto(), token="t", post=post)
    assert resultado["status"] == "ok"
    assert resultado["jogo"] == "Pokémon"
    assert resultado["codigo_colecao"] == "PBL"
    leitura = visao_ia.confirmar_leitura(
        resultado, ["Gladion's Final Battle"], correcao.normalizar)
    assert leitura["confirmado"] is True
    assert leitura["nome"] == "Gladion's Final Battle"
    # Número + código viram o texto do campo da edição exata.
    assert leitura["numero_edicao"] == "PBL 108/084"
    # Confirmou: OCR de reserva nem entra.
    assert visao_ia.deve_usar_ocr_reserva(True, True) is False


def test_ia_magic_numero_com_codigo_da_colecao():
    resultado = {
        "status": "ok", "nome": "Sol Ring", "jogo": "Magic",
        "numero_edicao": "270", "codigo_colecao": "M21",
    }
    leitura = visao_ia.confirmar_leitura(
        resultado, ["Sol Ring"], correcao.normalizar)
    assert leitura["confirmado"] is True
    assert leitura["numero_edicao"] == "M21 270"
    # Código já dentro do número não duplica.
    assert visao_ia.texto_numero_edicao(
        {"numero_edicao": "M21 270", "codigo_colecao": "M21"}) == "M21 270"
    assert visao_ia.texto_numero_edicao(
        {"numero_edicao": None, "codigo_colecao": "PBL"}) == ""


def test_ia_sem_casamento_nao_inventa_e_ocr_reserva_assume():
    resultado = {
        "status": "ok", "nome": "Carta Inventada", "jogo": "Pokémon",
        "numero_edicao": "001/001", "codigo_colecao": "XXX",
    }
    leitura = visao_ia.confirmar_leitura(
        resultado, ["Pikachu", "Mew ex"], correcao.normalizar)
    assert leitura["confirmado"] is False
    assert leitura["nome"] is None
    assert leitura["numero_edicao"] == ""
    assert visao_ia.deve_usar_ocr_reserva(True, False) is True


def test_ia_falha_ou_limite_ocr_reserva_assume():
    def post_limite(*args, **kwargs):
        return RespostaFalsa(429, {"error": "rate limit"})

    resultado = visao_ia.ler_carta_ia(_foto(), token="t", post=post_limite)
    assert resultado["status"] == "erro"
    leitura = visao_ia.confirmar_leitura(
        resultado, ["Mew ex"], correcao.normalizar)
    assert leitura["confirmado"] is False
    assert visao_ia.deve_usar_ocr_reserva(
        True, leitura["confirmado"]) is True


def test_sem_chave_so_ocr_como_antes():
    config = visao_ia.obter_configuracao(None, {})
    assert config["token"] == ""
    # Sem chave, OCR é a leitura; com chave e confirmação, ele não entra.
    assert visao_ia.deve_usar_ocr_reserva(False, False) is True
    assert visao_ia.deve_usar_ocr_reserva(False, True) is True
    assert visao_ia.deve_usar_ocr_reserva(True, True) is False
    assert visao_ia.deve_usar_ocr_reserva(True, False) is True


def test_uma_chamada_por_foto_e_botao_rele():
    estado = {}
    chamadas = []

    def ler():
        chamadas.append(len(chamadas) + 1)
        return {"status": "ok", "nome": "Mew ex"}

    resultado, nova = visao_ia.obter_leitura_uma_vez(estado, "hash1", ler)
    assert nova is True and resultado["nome"] == "Mew ex"
    # Recarregar a página com a mesma foto não gasta outra chamada.
    resultado, nova = visao_ia.obter_leitura_uma_vez(estado, "hash1", ler)
    assert nova is False
    assert chamadas == [1]
    # Botão "Reler com IA" força leitura nova da mesma foto.
    resultado, nova = visao_ia.obter_leitura_uma_vez(
        estado, "hash1", ler, pedido=True)
    assert nova is True
    assert chamadas == [1, 2]
    # Foto diferente lê de novo, uma vez.
    visao_ia.obter_leitura_uma_vez(estado, "hash2", ler)
    visao_ia.obter_leitura_uma_vez(estado, "hash2", ler)
    assert chamadas == [1, 2, 3]


def test_jogo_e_codigo_sao_normalizados():
    leitura = visao_ia.interpretar_resposta(
        '{"nome": "Mew ex", "jogo": "pokemon", '
        '"numero_edicao": "152/128", "codigo_colecao": "30c"}'
    )
    assert leitura["jogo"] == "Pokémon"
    assert leitura["codigo_colecao"] == "30C"
    leitura = visao_ia.interpretar_resposta(
        '{"nome": "Sol Ring", "jogo": "Magic: The Gathering", '
        '"numero_edicao": "270", "codigo_colecao": "m21"}'
    )
    assert leitura["jogo"] == "Magic"
    assert leitura["codigo_colecao"] == "M21"
