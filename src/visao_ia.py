"""Leitura de carta por IA de visão, como reforço do OCR.

O OCR clássico continua sendo o caminho principal. Este módulo só entra
quando a leitura vem fraca ou quando a pessoa toca em "Ler com IA".

Provedor principal: Groq, pela API OpenAI-compatível, com o modelo
qwen/qwen3.8-27b. O plano gratuito tem limite diário (cerca de 100
leituras por dia neste uso); ao bater nele, o app avisa e segue com o
OCR comum. O Hugging Face continua como alternativa para quem já tiver
HF_TOKEN configurado, mas só é usado se não houver chave da Groq.

As chaves nunca ficam no código: vêm dos secrets do Streamlit ou do
ambiente (GROQ_API_KEY / HF_TOKEN). Os modelos podem ser trocados sem
mexer no código com GROQ_MODEL / HF_MODEL (secrets/ambiente), caso um
provedor deixe de servir o padrão. Sem chave, o app funciona exatamente
como antes.
"""
import base64
import io
import json
import os
import re

import requests
from PIL import Image, ImageOps

PROVEDOR_GROQ = "groq"
PROVEDOR_HF = "huggingface"
ENDPOINT_GROQ = "https://api.groq.com/openai/v1/chat/completions"
ENDPOINT_HF = "https://router.huggingface.co/v1/chat/completions"
# Compatibilidade com código/testes antigos.
ENDPOINT = ENDPOINT_HF
MODELO_PADRAO_GROQ = "qwen/qwen3.8-27b"
MODELO_PADRAO_HF = "Qwen/Qwen2.5-VL-7B-Instruct"
MODELO_PADRAO = MODELO_PADRAO_GROQ
ENDPOINTS = {PROVEDOR_GROQ: ENDPOINT_GROQ, PROVEDOR_HF: ENDPOINT_HF}
MODELOS_PADRAO = {
    PROVEDOR_GROQ: MODELO_PADRAO_GROQ,
    PROVEDOR_HF: MODELO_PADRAO_HF,
}
TIMEOUT_PADRAO = 45
# Foto de celular vem com vários MB; reduzir mantém nome/rodapé legíveis
# e corta custo/latência da chamada.
LADO_MAXIMO = 1600

PROMPT = (
    "Você está vendo a foto de uma carta de Pokémon ou Magic: The Gathering. "
    "Leia somente o que está impresso na carta principal da foto. "
    "Responda APENAS com um JSON válido, sem markdown e sem explicação, "
    "neste formato: {\"nome\": \"nome exato impresso no topo da carta ou null\", "
    "\"numero_edicao\": \"número impresso no rodapé, como 152/128 ou "
    "M21 270, ou null\", \"jogo\": \"Pokémon, Magic ou null\"}. "
    "Não chute: se não conseguir ler o nome com segurança, use null. "
    "Não invente carta que não esteja na foto."
)


def _valor_config(secrets, ambiente, nome):
    valor = None
    if secrets is not None:
        try:
            valor = secrets.get(nome)
        except Exception:
            valor = None
    return str(valor or ambiente.get(nome) or "").strip()


def obter_chave_groq(secrets=None, ambiente=None):
    """GROQ_API_KEY dos secrets do Streamlit ou do ambiente."""
    ambiente = os.environ if ambiente is None else ambiente
    return _valor_config(secrets, ambiente, "GROQ_API_KEY")


def obter_modelo_groq(secrets=None, ambiente=None):
    """Modelo da Groq configurado (GROQ_MODEL) ou o padrão."""
    ambiente = os.environ if ambiente is None else ambiente
    return _valor_config(secrets, ambiente, "GROQ_MODEL") or MODELO_PADRAO_GROQ


def obter_token(secrets=None, ambiente=None):
    """HF_TOKEN dos secrets do Streamlit ou do ambiente; "" se não houver."""
    ambiente = os.environ if ambiente is None else ambiente
    return _valor_config(secrets, ambiente, "HF_TOKEN")


def obter_modelo(secrets=None, ambiente=None):
    """Modelo do Hugging Face configurado (HF_MODEL) ou o padrão dele."""
    ambiente = os.environ if ambiente is None else ambiente
    return _valor_config(secrets, ambiente, "HF_MODEL") or MODELO_PADRAO_HF


def obter_configuracao(secrets=None, ambiente=None):
    """Configuração ativa: Groq primeiro; Hugging Face como alternativa.

    Devolve dict com provedor/token/modelo. Sem nenhuma chave, provedor
    e token vêm vazios e o app segue só com o OCR comum.
    """
    ambiente = os.environ if ambiente is None else ambiente
    chave_groq = obter_chave_groq(secrets, ambiente)
    if chave_groq:
        return {
            "provedor": PROVEDOR_GROQ,
            "token": chave_groq,
            "modelo": obter_modelo_groq(secrets, ambiente),
        }
    token_hf = obter_token(secrets, ambiente)
    if token_hf:
        return {
            "provedor": PROVEDOR_HF,
            "token": token_hf,
            "modelo": obter_modelo(secrets, ambiente),
        }
    return {"provedor": "", "token": "", "modelo": MODELO_PADRAO_GROQ}


def preparar_imagem(conteudo):
    """JPEG reduzido em base64 (data URI); foto ilegível devolve None."""
    try:
        imagem = Image.open(io.BytesIO(conteudo))
        imagem = ImageOps.exif_transpose(imagem).convert("RGB")
        imagem.thumbnail((LADO_MAXIMO, LADO_MAXIMO))
        buffer = io.BytesIO()
        imagem.save(buffer, format="JPEG", quality=88)
    except Exception:
        return None
    codificado = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{codificado}"


def montar_payload(conteudo, modelo=MODELO_PADRAO):
    """Corpo da chamada chat/completions com imagem; None se foto inválida."""
    data_uri = preparar_imagem(conteudo)
    if not data_uri:
        return None
    return {
        "model": modelo,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": PROMPT},
                    {"type": "image_url", "image_url": {"url": data_uri}},
                ],
            }
        ],
        "temperature": 0,
        "max_tokens": 120,
    }


def _texto_resposta(dados):
    """Texto da resposta chat/completions (string ou lista de partes)."""
    try:
        conteudo = dados["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return ""
    if isinstance(conteudo, str):
        return conteudo
    if isinstance(conteudo, list):
        partes = []
        for parte in conteudo:
            if isinstance(parte, dict) and parte.get("type") == "text":
                partes.append(str(parte.get("text") or ""))
            elif isinstance(parte, str):
                partes.append(parte)
        return "".join(partes)
    return ""


def interpretar_resposta(texto):
    """Extrai {nome, numero_edicao, jogo} do texto da IA, com limpeza.

    Aceita JSON puro ou cercado de markdown/texto. Nome vazio/"null" vira
    None: a IA não pode inventar carta, e quem chama ainda valida o nome
    contra o catálogo antes de preencher qualquer campo.
    """
    bruto = str(texto or "").strip()
    if not bruto:
        return {"nome": None, "numero_edicao": None, "jogo": None}
    trecho = bruto
    inicio, fim = bruto.find("{"), bruto.rfind("}")
    if 0 <= inicio < fim:
        trecho = bruto[inicio:fim + 1]
    try:
        dados = json.loads(trecho)
    except (ValueError, TypeError):
        dados = {}
    if not isinstance(dados, dict):
        dados = {}

    def limpar(valor, limite=120):
        valor = re.sub(r"\s+", " ", str(valor or "")).strip(" \"'`")
        if not valor or valor.lower() in {"null", "none", "desconhecido"}:
            return None
        return valor[:limite]

    return {
        "nome": limpar(dados.get("nome")),
        "numero_edicao": limpar(dados.get("numero_edicao"), limite=30),
        "jogo": limpar(dados.get("jogo"), limite=30),
    }


def _mensagem_http(status, provedor=PROVEDOR_GROQ):
    if provedor == PROVEDOR_GROQ:
        if status in (401, 403):
            return (
                "A Groq recusou a chave. Confira se GROQ_API_KEY foi "
                "colada inteira nos Secrets do Streamlit Cloud."
            )
        if status == 429:
            return (
                "A leitura com IA bateu no limite gratuito da Groq "
                "(cerca de 100 leituras por dia). O scanner comum "
                "continua funcionando; tente a IA de novo mais tarde."
            )
        if status == 404:
            return (
                "O modelo de visão configurado não está disponível na "
                "Groq agora. Dá para trocar com GROQ_MODEL nos secrets."
            )
        return f"A Groq respondeu com erro (HTTP {status}). Tente de novo."
    if status in (401, 403):
        return (
            "A IA de visão recusou a chave (token inválido, sem permissão "
            "de inferência ou sem créditos). Confira o HF_TOKEN e os "
            "créditos no Hugging Face."
        )
    if status == 402:
        return (
            "A conta do Hugging Face está sem créditos de inferência. "
            "Conta gratuita não inclui créditos: é preciso comprar "
            "créditos ou assinar o PRO para usar a leitura com IA."
        )
    if status == 429:
        return "A IA de visão bateu no limite de chamadas. Tente de novo daqui a pouco."
    if status == 404:
        return (
            "O modelo de visão configurado não está disponível no "
            "Hugging Face agora. Dá para trocar com HF_MODEL nos secrets."
        )
    return f"A IA de visão respondeu com erro (HTTP {status}). Tente de novo."


def ler_carta_ia(conteudo, token="", modelo=None, post=None,
                 timeout=TIMEOUT_PADRAO, provedor=PROVEDOR_GROQ):
    """Lê nome/número da carta com IA. Nunca levanta exceção.

    Devolve dict com status:
    - "nao_configurado": sem token (o app segue só com OCR);
    - "ok": nome lido (ainda precisa validar no catálogo);
    - "sem_leitura": a IA respondeu, mas não leu um nome seguro;
    - "erro": rede, timeout ou HTTP — mensagem amigável em "mensagem".
    """
    provedor = provedor if provedor in ENDPOINTS else PROVEDOR_GROQ
    modelo = str(modelo or MODELOS_PADRAO[provedor]).strip()
    token = str(token or "").strip()
    if not token:
        return {
            "status": "nao_configurado", "nome": None,
            "numero_edicao": None, "jogo": None, "modelo": modelo,
            "provedor": provedor,
            "mensagem": "Leitura com IA não configurada (sem GROQ_API_KEY).",
        }
    payload = montar_payload(conteudo, modelo=modelo)
    if payload is None:
        return {
            "status": "erro", "nome": None, "numero_edicao": None,
            "jogo": None, "modelo": modelo, "provedor": provedor,
            "mensagem": "Não consegui preparar essa foto para a IA. Tente outra foto.",
        }
    chamar = post or requests.post
    try:
        resposta = chamar(
            ENDPOINTS[provedor],
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=timeout,
        )
    except requests.Timeout:
        return {
            "status": "erro", "nome": None, "numero_edicao": None,
            "jogo": None, "modelo": modelo, "provedor": provedor,
            "mensagem": "A IA de visão demorou demais e não respondeu. Tente de novo.",
        }
    except requests.RequestException:
        return {
            "status": "erro", "nome": None, "numero_edicao": None,
            "jogo": None, "modelo": modelo, "provedor": provedor,
            "mensagem": "Não consegui falar com a IA de visão agora. Tente de novo.",
        }
    except Exception:
        return {
            "status": "erro", "nome": None, "numero_edicao": None,
            "jogo": None, "modelo": modelo, "provedor": provedor,
            "mensagem": "A leitura com IA falhou agora. O scanner comum continua funcionando.",
        }
    status_http = getattr(resposta, "status_code", 0)
    if status_http != 200:
        return {
            "status": "erro", "nome": None, "numero_edicao": None,
            "jogo": None, "modelo": modelo, "provedor": provedor,
            "mensagem": _mensagem_http(status_http, provedor),
        }
    try:
        dados = resposta.json()
    except Exception:
        dados = {}
    leitura = interpretar_resposta(_texto_resposta(dados))
    if not leitura["nome"]:
        return {
            "status": "sem_leitura", "nome": None,
            "numero_edicao": leitura["numero_edicao"],
            "jogo": leitura["jogo"], "modelo": modelo, "provedor": provedor,
            "mensagem": (
                "A IA também não conseguiu ler o nome com segurança "
                "nessa foto. Tente mais perto, sem reflexo, ou digite o nome."
            ),
        }
    return {
        "status": "ok", "nome": leitura["nome"],
        "numero_edicao": leitura["numero_edicao"],
        "jogo": leitura["jogo"], "modelo": modelo, "provedor": provedor, "mensagem": "",
    }
