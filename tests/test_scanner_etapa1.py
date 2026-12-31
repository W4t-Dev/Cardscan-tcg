"""Etapa 1 do scanner: rodapé, layouts especiais e full-art/dourada."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import correcao, ocr


# --- Rodapé: formatos que antes se perdiam ---

def test_magic_barra_quatro_digitos():
    info = ocr.extrair_numero_colecao("0123/0456", "Magic")
    assert info["numero"] == "123" and info["total"] == "456"


def test_pokemon_galeria_com_letra():
    info = ocr.extrair_numero_colecao("TG12/TG30", "Pokémon")
    assert info["numero"] == "TG12" and info["total"] == "TG30"
    info = ocr.extrair_numero_colecao(["GG45"], "Pokémon")
    assert info["numero"] == "GG45"


def test_magic_coletor_face_dupla_com_letra():
    info = ocr.extrair_numero_colecao(["123a\nXYZ • EN"], "Magic")
    assert info["numero"] == "123a" and info["codigo"] == "XYZ"
    assert ocr.parse_numero_edicao("123a", "Magic")["numero"] == "123a"
    assert ocr.parse_numero_edicao("TG12", "Pokémon")["numero"] == "TG12"


def test_poder_resistencia_nao_vira_numero():
    # Recorte do canto direito lê o P/T de Magic; não é edição.
    assert ocr.extrair_numero_colecao("3/4", "Magic") is None
    assert ocr.extrair_numero_colecao(["2/2", "x2"], "Pokémon") is None
    # Mas o "120/004" torto da foto real continua valendo pelo número.
    info = ocr.extrair_numero_colecao("120/004", "Pokémon")
    assert info["numero"] == "120"


def test_total_e_codigo_por_voto_entre_variantes():
    textos = ["PBL 120/094", "CCE 120/084", "PBL 120/094", "120/094"]
    info = ocr.extrair_numero_colecao(textos, "Pokémon")
    assert info["numero"] == "120"
    assert info["total"] == "94"      # voto 3x1 contra o total torto
    assert info["codigo"] == "PBL"    # voto contra o código torto


def test_magic_raridade_separada_por_espaco():
    info = ocr.extrair_numero_colecao(["R 0698\nCMM • EN"], "Magic")
    assert info["numero"] == "698" and info["codigo"] == "CMM"


# --- Nome composto: split/transform vale pela face fotografada ---

def test_similaridade_face_de_split_e_transform():
    assert correcao.similaridade("Fire", "Fire // Ice") == 1.0
    assert correcao.similaridade(
        "Delver of Secrets",
        "Delver of Secrets // Insectile Aberration") == 1.0
    sugestoes = correcao.ordenar_sugestoes(
        ["Insectile Aberration"],
        ["Delver of Secrets // Insectile Aberration", "Aberration"],
    )
    assert sugestoes[0].startswith("Delver of Secrets")
    assert "Fire" in correcao.consultas_candidato("Fire // Ice")


# --- Variantes de imagem dos layouts especiais ---

def _carta_pil():
    from PIL import Image, ImageDraw

    carta = Image.new("RGB", (750, 1050), (230, 220, 200))
    desenho = ImageDraw.Draw(carta)
    desenho.rectangle((5, 5, 745, 1045), outline="black", width=6)
    desenho.text((60, 40), "Nome da Carta", fill="black")
    return carta


def test_variantes_especiais_cobrem_layouts():
    try:
        import cv2  # noqa: F401
    except Exception:
        return
    rotulos = [r for _i, _p, r in ocr._variantes_nome_especiais(_carta_pil())]
    assert any("girada 90" in r for r in rotulos)      # split/battle
    assert any("girada -90" in r for r in rotulos)
    assert any("girada 180" in r for r in rotulos)     # flip
    assert any("nome esquerda" in r for r in rotulos)  # saga/frame antigo
    assert any("metade esquerda" in r for r in rotulos)
    assert any("metade direita" in r for r in rotulos)
    assert any("nome embaixo" in r for r in rotulos)   # full-art treinador


def test_variantes_rodape_cobrem_direita_e_faixa():
    try:
        import cv2  # noqa: F401
    except Exception:
        return
    rotulos_pk = [r for _i, _p, r in
                  ocr._variantes_rodape_carta(_carta_pil(), "Pokémon")]
    assert any("direita" in r for r in rotulos_pk)   # Pokémon antigo
    assert any("faixa" in r for r in rotulos_pk)
    assert any("top-hat" in r or "black-hat" in r for r in rotulos_pk)
    rotulos_mg = [r for _i, _p, r in
                  ocr._variantes_rodape_carta(_carta_pil(), "Magic")]
    assert any("girado" in r for r in rotulos_mg)    # battle/split
    assert any("faixa" in r for r in rotulos_mg)


def test_realce_texto_devolve_duas_variantes():
    try:
        import cv2
        import numpy as np
    except Exception:
        return
    canal = np.full((80, 200), 180, dtype="uint8")
    cv2.putText(canal, "120/094", (10, 50),
                cv2.FONT_HERSHEY_SIMPLEX, 1.2, 40, 3)
    realces = ocr._realce_texto(canal)
    assert [r for r, _img in realces] == ["top-hat", "black-hat"]
    assert all(img.shape == canal.shape for _r, img in realces)
