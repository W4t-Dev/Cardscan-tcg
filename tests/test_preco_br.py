"""Preço no Brasil (src/preco_br.py): MYP Cards com mocks, sem rede.

Os produtos de exemplo seguem o formato real da API pública da MYP
Cards conferido em 31/12/2026 (min_price em BRL como string,
min_price_condition, card_code com o número, prices vazio sem token).
"""
import sys
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from src import cotacao, preco_br


def _produto(**mudancas):
    base = {
        "internal_code": 21004,
        "card_code": "magic_m10_0146",
        "name_pt": "Raio",
        "name_en": "Lightning Bolt",
        "edition_pt": "Magic 2010",
        "edition_en": "Magic 2010",
        "edition_code": "M10",
        "min_price": "9.99",
        "min_price_condition": "MP",
        "prices": [],
        "link": "https://mypcards.com/magic/produto/21004/raio",
    }
    base.update(mudancas)
    return base


class _Resposta:
    def __init__(self, status=200, dados=None):
        self.status_code = status
        self._dados = dados if dados is not None else {"cards": []}

    def json(self):
        return self._dados


def _get_falso(respostas, chamadas):
    """get mockado: consome a fila de respostas e registra as chamadas."""
    fila = list(respostas)

    def get(url, headers=None, timeout=None):
        chamadas.append({"url": url, "headers": headers or {}})
        resposta = fila.pop(0)
        if isinstance(resposta, Exception):
            raise resposta
        return resposta

    return get


def test_magic_impressao_exata_por_numero_e_edicao():
    chamadas = []
    produtos = [
        _produto(),
        _produto(card_code="magic_m11_0149", edition_pt="Magic 2011",
                 edition_en="Magic 2011", min_price="8.50",
                 min_price_condition="SP"),
    ]
    resultado = preco_br.buscar_preco_br(
        "magic", "Lightning Bolt", edicao="Magic 2010", numero="146",
        token="", get=_get_falso([_Resposta(dados={"cards": produtos})], chamadas),
        hoje="2026-12-31",
    )
    assert resultado["status"] == "ok"
    preco = resultado["preco"]
    assert preco.valor_brl == 9.99
    assert preco.moeda == "BRL"
    assert preco.fonte == "MYP Cards"
    assert preco.condicao == "MP"
    assert preco.data_consulta == "2026-12-31"
    assert preco.link.startswith("https://mypcards.com/")
    assert cotacao.formatar_brl(preco.valor_brl) == "R$ 9,99"
    assert len(chamadas) == 1
    assert "/magic/carta/Lightning%20Bolt" in chamadas[0]["url"]
    assert "X-Api-Token" not in chamadas[0]["headers"]


def test_pokemon_numero_com_total_e_edicao_contida():
    produtos = [
        _produto(card_code="pokemon_obf_125/197", name_pt="Charizard ex",
                 name_en="Charizard ex",
                 edition_pt="Escarlate e Violeta: Obsidiana em Chamas",
                 edition_en="Scarlet & Violet: Obsidian Flames",
                 min_price="2.50", min_price_condition="DM"),
        _produto(card_code="pokemon_obf_215/197", name_pt="Charizard ex",
                 name_en="Charizard ex",
                 edition_pt="Escarlate e Violeta: Obsidiana em Chamas",
                 edition_en="Scarlet & Violet: Obsidian Flames",
                 min_price="50.00", min_price_condition="HP"),
    ]
    resultado = preco_br.buscar_preco_br(
        "pokemon", "Charizard ex", edicao="Obsidian Flames",
        numero="215/197", token="",
        get=_get_falso([_Resposta(dados={"cards": produtos})], []),
    )
    assert resultado["status"] == "ok"
    assert resultado["preco"].valor_brl == 50.00
    assert resultado["preco"].condicao == "HP"


def test_impressao_exata_sem_oferta_nao_empresta_outra_edicao():
    produtos = [
        _produto(min_price=None, min_price_condition=None),
        _produto(card_code="magic_m11_0149", edition_en="Magic 2011",
                 edition_pt="Magic 2011", min_price="8.50"),
    ]
    resultado = preco_br.buscar_preco_br(
        "magic", "Lightning Bolt", edicao="Magic 2010", numero="146",
        token="", get=_get_falso([_Resposta(dados={"cards": produtos})], []),
    )
    assert resultado == {"status": "sem_oferta", "preco": None}


def test_ambiguo_sem_numero_nao_chuta():
    produtos = [_produto(), _produto(card_code="magic_m11_0149",
                                     edition_en="Magic 2011",
                                     edition_pt="Magic 2011")]
    resultado = preco_br.buscar_preco_br(
        "magic", "Lightning Bolt", token="",
        get=_get_falso([_Resposta(dados={"cards": produtos})], []),
    )
    assert resultado["status"] == "nao_encontrado"
    assert resultado["preco"] is None


def test_numero_que_nao_existe_na_fonte_nao_casa_pela_edicao():
    resultado = preco_br.buscar_preco_br(
        "magic", "Lightning Bolt", edicao="Magic 2010", numero="999",
        token="", get=_get_falso([_Resposta(dados={"cards": [_produto()]})], []),
    )
    assert resultado["status"] == "nao_encontrado"


def test_429_e_erro_de_rede_viram_indisponivel_sem_retry():
    for resposta in (_Resposta(status=429),
                     requests.ConnectionError("sem rede")):
        chamadas = []
        resultado = preco_br.buscar_preco_br(
            "magic", "Lightning Bolt", numero="146", token="",
            get=_get_falso([resposta], chamadas),
        )
        assert resultado == {"status": "indisponivel", "preco": None}
        assert len(chamadas) == 1  # limite da API: não repetir


def test_token_vai_no_header_e_detalhe_nm_e_lido():
    chamadas = []
    produto = _produto(prices=[
        {"language": "Portuguese", "printing": "Normal", "min_price": "19.90"},
        {"language": "English", "printing": "Foil", "min_price": "49.90"},
    ])
    resultado = preco_br.buscar_preco_br(
        "magic", "Lightning Bolt", numero="146", token="chave-de-teste",
        get=_get_falso([_Resposta(dados={"cards": [produto]})], chamadas),
    )
    assert chamadas[0]["headers"]["X-Api-Token"] == "chave-de-teste"
    assert resultado["preco"].menor_nm == (19.90, "Portuguese", "Normal")


def test_carta_dupla_tenta_primeira_face():
    chamadas = []
    resultado = preco_br.buscar_preco_br(
        "magic", "Fire // Ice", numero="146", token="",
        get=_get_falso([
            _Resposta(dados={"cards": []}),
            _Resposta(dados={"cards": [_produto(name_en="Fire")]}),
        ], chamadas),
    )
    assert resultado["status"] == "ok"
    assert "/carta/Fire" in chamadas[1]["url"]


def test_resposta_estranha_e_jogo_desconhecido_nao_quebram():
    resultado = preco_br.buscar_preco_br(
        "magic", "Lightning Bolt", token="",
        get=_get_falso([_Resposta(dados={"outra": "coisa"})], []),
    )
    assert resultado["status"] == "indisponivel"
    assert preco_br.buscar_preco_br("yugioh", "Dark Magician")["status"] \
        == "nao_encontrado"


def test_formatar_data_brasileira():
    assert preco_br.formatar_data("2026-12-31") == "31/12/2026"
    assert preco_br.formatar_data(None) == ""
    assert cotacao.formatar_brl(1234.5) == "R$ 1.234,50"
