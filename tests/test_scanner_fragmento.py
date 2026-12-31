"""Fragmento de nome, foto pequena e reflexo (teste real 31/12/2026).

Carta Pokémon "Radar Tecnológico" no sleeve, com reflexo, foto de
324×396: o OCR leu só "gico" e nenhuma sugestão apareceu.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import correcao, magic, ocr, pokemon


class RespostaFalsa:
    def __init__(self, dados, status=200):
        self._dados, self.status_code, self.headers = dados, status, {}

    def json(self):
        return self._dados

    def raise_for_status(self):
        if self.status_code >= 400:
            raise Exception(f"HTTP {self.status_code}")


def test_fragmento_sufixo_sugere_nome_oficial_pt():
    sugestoes = correcao.ordenar_sugestoes(
        ["gico"],
        ["Pikachu", "Radar Tecnológico", "Techno Radar", "Charizard"],
    )
    assert sugestoes[0] == "Radar Tecnológico"


def test_fragmento_comeco_do_nome_tambem_sugere():
    sugestoes = correcao.ordenar_sugestoes(
        ["radar tecno"],
        ["Pikachu", "Radar Tecnológico"],
    )
    assert sugestoes[0] == "Radar Tecnológico"


def test_fragmento_generico_nao_sugere_lixo():
    # "ning"/"tion" casam com centenas de cartas: não é sugestão.
    assert correcao.ordenar_sugestoes(
        ["ning"], ["Lightning Bolt", "Morning Tide"]
    ) == []
    assert correcao.ordenar_sugestoes(
        ["xyzq"], ["Radar Tecnológico", "Pikachu"]
    ) == []


def test_pokemon_fragmento_acha_no_catalogo_pt(monkeypatch):
    monkeypatch.setattr(pokemon.time, "sleep", lambda *_: None)
    monkeypatch.setattr(pokemon, "_nomes_en_cache", [])
    monkeypatch.setattr(pokemon, "_nomes_pt_cache", None)

    def fake_get(url, **kwargs):
        if url.endswith("/pt-br/cards") and "params" not in kwargs:
            return RespostaFalsa([
                {"id": "sv8pt5-130", "name": "Radar Tecnológico"},
                {"id": "x-2", "name": "Pikachu"},
            ])
        return RespostaFalsa([])  # busca por trecho não acha "gico"

    monkeypatch.setattr(pokemon.http, "get", fake_get)
    assert pokemon.sugerir_nomes(["gico"])[0] == "Radar Tecnológico"


def test_magic_fragmento_busca_por_trecho(monkeypatch):
    monkeypatch.setattr(magic.time, "sleep", lambda *_: None)
    consultas = []

    def fake_get(url, **kwargs):
        if url.endswith("/cards/autocomplete"):
            return RespostaFalsa({"data": []})
        if url.endswith("/cards/search"):
            consultas.append(kwargs["params"]["q"])
            if "name:/ghtning/" in kwargs["params"]["q"]:
                return RespostaFalsa({"data": [
                    {"name": "Lightning Bolt"},
                    {"name": "Lightning Helix"},
                ]})
            return RespostaFalsa({"data": []})
        return RespostaFalsa({}, 404)

    monkeypatch.setattr(magic.http, "get", fake_get)
    sugestoes = magic.sugerir_nomes(["ghtning"])
    assert "Lightning Bolt" in sugestoes
    assert any("name:/ghtning/" in q for q in consultas)


def test_aviso_foto_pequena_e_leitura_fraca():
    aviso = ocr.aviso_qualidade_foto((324, 396), ["gico"], None)
    assert aviso and "sleeve" in aviso and "pequena" in aviso
    # Foto grande com leitura completa: sem aviso.
    assert ocr.aviso_qualidade_foto(
        (1600, 1452), ["Mega Darkrai ex"], {"numero": "120"}
    ) is None
    # Foto grande mas leitura fragmentada: avisa do reflexo.
    aviso = ocr.aviso_qualidade_foto((1600, 1200), ["gico"], None)
    assert aviso and "reflexo" in aviso
    # Sem dimensões nem candidatos: nada a avisar.
    assert ocr.aviso_qualidade_foto(None, [], None) is None


def test_sem_reflexo_preserva_carta_branca():
    # Sem OpenCV no ambiente de teste, só confere que a função existe
    # e é a usada nas variantes; com OpenCV, máscara em tudo = original.
    assert callable(ocr._sem_reflexo)
    try:
        import cv2  # noqa: F401
        import numpy as np
    except Exception:
        return
    branca = np.full((40, 40, 3), 255, dtype=np.uint8)
    assert (ocr._sem_reflexo(branca) == branca).all()
    com_brilho = np.full((40, 40, 3), 80, dtype=np.uint8)
    com_brilho[10:20, 10:20] = 255
    resultado = ocr._sem_reflexo(com_brilho)
    assert resultado[15, 15].max() < 255
