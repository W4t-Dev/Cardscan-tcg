"""OCR: limpeza/extração do nome a partir de texto simulado + degradação."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import ocr


def test_magic_nome_com_custo_de_mana():
    texto = "Sol Ring {1}\nArtifact\n{T}: Add {C}{C}."
    assert ocr.candidatos_nome(texto)[0] == "Sol Ring"


def test_magic_nome_com_numero_solto():
    assert ocr.candidatos_nome("Lightning Bolt 1\nInstant")[0] == "Lightning Bolt"


def test_pokemon_nome_com_hp():
    texto = "Pikachu HP 70\nBásico\nChoque do Trovão 30"
    assert ocr.candidatos_nome(texto)[0] == "Pikachu"


def test_ignora_linha_de_tipo_e_lixo():
    texto = "|||\nCreature — Dragon\nCounterspell\nInstant"
    candidatos = ocr.candidatos_nome(texto)
    assert "Counterspell" in candidatos
    assert all("Creature" not in c for c in candidatos)


def test_texto_vazio_sem_candidatos():
    assert ocr.candidatos_nome("") == []
    assert ocr.candidatos_nome("123 456\n///") == []


def test_limpar_linha_simbolos():
    assert ocr.limpar_linha("  Counterspell {U}{U} ") == "Counterspell"


def test_ler_nome_sem_foto_degrada():
    resultado = ocr.ler_nome(b"")
    assert resultado["disponivel"] is False
    assert resultado["candidatos"] == []
    assert resultado["mensagem"]


def test_ler_nome_foto_invalida_nao_levanta():
    # Sem pytesseract no ambiente ou com foto ilegível: mensagem, sem erro.
    resultado = ocr.ler_nome(b"isto nao e uma imagem")
    assert resultado["disponivel"] is False
    assert resultado["mensagem"]


def test_pontuacao_rejeita_lixo_do_teste_real():
    # Leituras reais do teste de Igor no celular: nenhuma pode virar nome.
    for lixo in (
        "E. É a ES Pos à",
        "Bi es eae",
        "eee oe e e",
        "q RR MR a O Se ee Oe",
    ):
        assert ocr.pontuar_candidato(lixo) < ocr.QUALIDADE_MINIMA
        assert ocr.candidatos_nome(lixo) == []


def test_pontuacao_aceita_nomes_e_leitura_com_letra_trocada():
    for nome in (
        "Sol Ring", "Lightning Bolt", "Counterspell", "Pikachu",
        "Charizard", "Jace the Mind Sculptor", "Lightnng Bolt", "Pikachv",
    ):
        assert ocr.pontuar_candidato(nome) >= ocr.QUALIDADE_MINIMA


def test_candidatos_ordenam_por_qualidade_e_consenso():
    textos = [
        "E. É a ES Pos à\nSol Rlng",
        "Lightning Bolt",
        "Lightning Bolt",
    ]
    candidatos = ocr.candidatos_nome(textos)
    assert candidatos[0] == "Lightning Bolt"
    assert all("ES Pos" not in c for c in candidatos)


def _foto_png(largura=500, altura=700):
    import io

    from PIL import Image, ImageDraw

    imagem = Image.new("RGB", (largura, altura), "white")
    desenho = ImageDraw.Draw(imagem)
    desenho.rectangle((20, 20, largura - 20, 90), outline="black", width=4)
    desenho.text((40, 45), "Lightning Bolt", fill="black")
    saida = io.BytesIO()
    imagem.save(saida, format="PNG")
    return saida.getvalue()


def test_variantes_recortes_binarizacao_e_psms():
    variantes = ocr._preparar_variantes(_foto_png())
    rotulos = [rotulo for _img, _psms, rotulo in variantes]
    psms = {psm for _img, lista, _rotulo in variantes for psm in lista}
    assert psms == {6, 7, 11}
    assert any("Otsu" in rotulo for rotulo in rotulos)
    assert any("invertido" in rotulo for rotulo in rotulos)
    assert any("foto inteira" in rotulo for rotulo in rotulos)
    # Foto pequena é ampliada para a faixa de largura alvo do OCR.
    assert max(img.width for img, _psms, _rotulo in variantes) >= 1000
    binarizada = next(
        img for img, _psms, rotulo in variantes if rotulo.endswith("Otsu")
    )
    assert set(binarizada.getdata()) <= {0, 255}


def test_ler_nome_tenta_psms_e_escolhe_leitura_boa():
    import types

    chamadas = []

    def image_to_string(imagem, lang=None, config=""):
        chamadas.append(config)
        if "--psm 7" in config:
            return "Lightning Bolt"
        return "E. É a ES Pos à"

    falso = types.SimpleNamespace(image_to_string=image_to_string)
    anterior = sys.modules.get("pytesseract")
    sys.modules["pytesseract"] = falso
    try:
        resultado = ocr.ler_nome(_foto_png(), jogo="Magic")
    finally:
        if anterior is None:
            sys.modules.pop("pytesseract", None)
        else:
            sys.modules["pytesseract"] = anterior
    assert resultado["candidatos"][0] == "Lightning Bolt"
    assert any("--psm 6" in c for c in chamadas)
    assert any("--psm 7" in c for c in chamadas)


def test_ler_nome_so_lixo_pede_outra_foto():
    import types

    falso = types.SimpleNamespace(
        image_to_string=lambda *a, **k: "E. É a ES Pos à\nBi es eae"
    )
    anterior = sys.modules.get("pytesseract")
    sys.modules["pytesseract"] = falso
    try:
        resultado = ocr.ler_nome(_foto_png(), jogo="Magic")
    finally:
        if anterior is None:
            sys.modules.pop("pytesseract", None)
        else:
            sys.modules["pytesseract"] = anterior
    assert resultado["disponivel"] is True
    assert resultado["candidatos"] == []
    assert "carta reta" in resultado["mensagem"]
