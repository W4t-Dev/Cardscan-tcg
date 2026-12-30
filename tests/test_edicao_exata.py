"""Edição exata: número do rodapé (OCR) + seleção da impressão."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import magic, ocr, pokemon


class RespostaFalsa:
    def __init__(self, dados, status=200):
        self._dados, self.status_code, self.headers = dados, status, {}

    def json(self):
        return self._dados

    def raise_for_status(self):
        if self.status_code >= 400:
            raise Exception(f"HTTP {self.status_code}")


# --- Parsing do rodapé ---

def test_pokemon_numero_com_codigo_da_colecao():
    info = ocr.extrair_numero_colecao("PBL 120/094", "Pokémon")
    assert info == {"numero": "120", "total": "94", "codigo": "PBL",
                    "texto": "120/094"}


def test_pokemon_numero_com_confusao_de_ocr():
    # O no lugar de 0 é a confusão clássica no rodapé dourado.
    info = ocr.extrair_numero_colecao("12O/O94", "Pokémon")
    assert info["numero"] == "120" and info["total"] == "94"


def test_total_implausivel_e_descartado_mas_numero_fica():
    # Leitura real do rodapé dourado da Mega Darkrai ex: "120/004".
    info = ocr.extrair_numero_colecao("E 120/004 Agrsmsrta", "Pokémon")
    assert info["numero"] == "120" and info["total"] is None


def test_rodape_sem_numero_nao_inventa():
    assert ocr.extrair_numero_colecao("©2026 Pokémon/Nintendo", "Pokémon") is None
    assert ocr.extrair_numero_colecao("", "Magic") is None
    assert ocr.extrair_numero_colecao("Fraqueza x2", "Pokémon") is None


def test_magic_coletor_e_set_em_linhas_vizinhas():
    for texto in ("270\nM21 • EN", "M21 • EN\n270", "M21 270"):
        info = ocr.extrair_numero_colecao(texto, "Magic")
        assert info["numero"] == "270" and info["codigo"] == "M21", texto


def test_parse_campo_editavel():
    assert ocr.parse_numero_edicao("PBL 120/094") == {
        "numero": "120", "total": "94", "codigo": "PBL"}
    assert ocr.parse_numero_edicao("M21 270", "Magic") == {
        "numero": "270", "total": None, "codigo": "M21"}
    assert ocr.parse_numero_edicao("120")["numero"] == "120"
    assert ocr.parse_numero_edicao("") is None
    assert ocr.formatar_numero_edicao(
        {"numero": "120", "total": "94", "codigo": "PBL"}) == "PBL 120/094"


# --- Pokémon: impressão pelo localId ---

_IMPRESSOES_DARKRAI = [
    {"id": "me05-048", "localId": "048", "name": "Mega Darkrai ex"},
    {"id": "me05-101", "localId": "101", "name": "Mega Darkrai ex"},
    {"id": "me05-120", "localId": "120", "name": "Mega Darkrai ex"},
]


def _fake_tcgdex(monkeypatch, impressoes=_IMPRESSOES_DARKRAI):
    def fake_get(url, **kwargs):
        if "/pt-br/cards" in url and url.endswith("/cards"):
            return RespostaFalsa([])
        if url.endswith("/en/cards"):
            return RespostaFalsa(impressoes)
        local = url.rsplit("-", 1)[-1]
        raridade = "Mega Hyper Rare" if local == "120" else "Double rare"
        return RespostaFalsa({
            "name": "Mega Darkrai ex",
            "set": {"name": "Pitch Black",
                    "cardCount": {"official": 84, "total": 120}},
            "rarity": raridade,
            "localId": local,
            "image": f"https://assets.tcgdex.net/en/me/me05/{local}",
            "category": "Pokemon",
            "types": ["Darkness"],
        })

    monkeypatch.setattr(pokemon.http, "get", fake_get)


def test_pokemon_edicao_exata_pelo_numero(monkeypatch):
    # Caso real: a dourada 120/094, não a comum 048.
    _fake_tcgdex(monkeypatch)
    carta = pokemon.buscar_carta(
        "Mega Darkrai ex", numero="120", total="94", codigo="PBL")
    assert carta.numero == "120/084"
    assert carta.raridade == "Mega Hyper Rare"
    assert carta.imagem_url.endswith("/120/high.webp")


def test_pokemon_numero_que_nao_bate_cai_para_nome(monkeypatch):
    _fake_tcgdex(monkeypatch)
    carta = pokemon.buscar_carta("Mega Darkrai ex", numero="999")
    assert carta is not None
    assert carta.numero.startswith("048")


def test_escolher_impressao_zeros_a_esquerda():
    escolhidas = pokemon.escolher_impressao(
        _IMPRESSOES_DARKRAI, "Mega Darkrai ex", numero="48")
    assert [i["id"] for i in escolhidas] == ["me05-048"]


# --- Magic: impressão por set + coletor ---

def test_magic_edicao_exata_por_set_e_numero(monkeypatch):
    chamadas = []

    def fake_get(url, **kwargs):
        chamadas.append(url)
        assert url.endswith("/cards/sta/42")
        return RespostaFalsa({
            "name": "Lightning Bolt", "set_name": "Strixhaven Mystical Archive",
            "rarity": "rare", "collector_number": "42",
            "image_status": "highres_scan",
            "image_uris": {"normal": "https://cards.scryfall.io/x.jpg"},
            "prices": {"usd": "10.00"}, "type_line": "Instant", "cmc": 1,
            "colors": ["R"], "legalities": {},
        })

    monkeypatch.setattr(magic.http, "get", fake_get)
    carta = magic.buscar_carta("Lightning Bolt", numero="42", codigo="STA")
    assert carta.edicao == "Strixhaven Mystical Archive"
    assert carta.numero == "42"


def test_magic_codigo_errado_nao_troca_a_carta(monkeypatch):
    # Set+número de outra carta: confere o nome e cai para busca pelo nome.
    def fake_get(url, **kwargs):
        if url.endswith("/cards/sta/42"):
            return RespostaFalsa({"name": "Counterspell",
                                  "collector_number": "42"})
        assert url.endswith("/cards/named")
        return RespostaFalsa({
            "name": "Lightning Bolt", "set_name": "Bloomburrow",
            "rarity": "common", "collector_number": "192",
            "image_status": "highres_scan",
            "image_uris": {"normal": "https://cards.scryfall.io/y.jpg"},
            "prices": {}, "type_line": "Instant", "cmc": 1,
            "colors": ["R"], "legalities": {},
        })

    monkeypatch.setattr(magic.http, "get", fake_get)
    carta = magic.buscar_carta("Lightning Bolt", numero="42", codigo="STA")
    assert carta.nome == "Lightning Bolt"
    assert carta.edicao == "Bloomburrow"


# --- Regressão: número "1" da nuvem e busca manual que falhava ---

def test_um_digito_solto_e_ruido_nao_numero():
    # Print real: rodapé da Mega Darkrai ex leu "1" no lugar de 120.
    assert ocr.extrair_numero_colecao(["1"], "Pokémon") is None
    assert ocr.extrair_numero_colecao(["1", "x2", "Fraqueza 1"], "Magic") is None
    # Digitado à mão continua valendo (campo editável é do usuário).
    assert ocr.parse_numero_edicao("1", "Magic")["numero"] == "1"


def test_leituras_parciais_nao_derrubam_numero_completo():
    textos = ["1", "12", "CCE120/000o", "CCH 120/086", "ote 120/0asY"]
    info = ocr.extrair_numero_colecao(textos, "Pokémon")
    assert info["numero"] == "120"
    # Código lido uma vez só é ruído e não polui o campo.
    assert info["codigo"] is None


def test_barra_vence_numero_solto_repetido():
    textos = ["27", "27", "27", "120/004"]
    assert ocr.extrair_numero_colecao(textos, "Pokémon")["numero"] == "120"


def test_pokemon_numero_solto_sem_barra_como_reserva():
    info = ocr.extrair_numero_colecao(["PBL 120"], "Pokémon")
    assert info["numero"] == "120"


def test_magic_coletor_um_com_codigo_do_set_vale():
    info = ocr.extrair_numero_colecao(["1\nM21 • EN"], "Magic")
    assert info["numero"] == "1" and info["codigo"] == "M21"


# --- Regressão: 2ª rodada de cartas aleatórias (29/12/2026) ---

def test_pokemon_numero_solto_sem_codigo_e_ruido():
    # Hitmonlee/Crustle antigos: rodapé leu "148"/"64" de ruído e a
    # busca foi para a edição errada em silêncio. Sem barra e sem
    # código, não é número de coleção.
    assert ocr.extrair_numero_colecao(["148"], "Pokémon") is None
    assert ocr.extrair_numero_colecao(
        ["retreat", "en 64 Sado", "B2012Poktmon"], "Pokémon") is None
    # Com código junto continua valendo como reserva.
    assert ocr.extrair_numero_colecao(
        ["PBL 120"], "Pokémon")["numero"] == "120"
    # Digitado à mão continua valendo.
    assert ocr.parse_numero_edicao("120", "Pokémon")["numero"] == "120"


def test_magic_raridade_colada_no_coletor():
    # Deflecting Swat full-art: rodapé leu "R0698" certinho, mas o
    # coletor colado na raridade era rejeitado e a edição se perdia.
    info = ocr.extrair_numero_colecao(
        ["R0698", "CMMENGREGSTAPLES", "R0698"], "Magic")
    assert info["numero"] == "698"
