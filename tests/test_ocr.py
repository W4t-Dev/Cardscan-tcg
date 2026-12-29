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


def test_ordenar_cantos_geometria():
    # Cantos embaralhados de uma carta inclinada (foto real de referência).
    embaralhados = [(1107, 1369), (529, 116), (300, 1217), (1291, 262)]
    ordenados = ocr.ordenar_cantos(embaralhados)
    assert ordenados == [
        (529.0, 116.0), (1291.0, 262.0),
        (1107.0, 1369.0), (300.0, 1217.0),
    ]
    assert ocr._quadrilatero_plausivel(ordenados, 1600 * 1452)
    # Quadrado pequeno no canto não é carta.
    pequeno = [(0, 0), (50, 0), (50, 50), (0, 50)]
    assert not ocr._quadrilatero_plausivel(pequeno, 1600 * 1452)


def test_nome_pokemon_dourado_com_estagio_e_ps():
    # Carta full-art dourada: estágio antes, PS depois, sufixo ex no nome.
    assert ocr.candidatos_nome("BÁSICO Mega Darkrai ex PS 280")[0] == \
        "Mega Darkrai ex"
    assert ocr.pontuar_candidato("Mega Darkrai ex") >= ocr.QUALIDADE_MINIMA


def test_detectar_carta_inclinada_e_variantes_de_canal():
    try:
        import cv2  # noqa: F401
    except Exception:
        return  # sem OpenCV no ambiente: fallback cobre o fluxo
    import io

    from PIL import Image, ImageDraw

    # Carta inclinada sobre fundo escuro, como foto segurada na mão.
    foto = Image.new("RGB", (900, 1100), (30, 40, 90))
    carta = Image.new("RGB", (500, 700), (240, 210, 90))
    desenho = ImageDraw.Draw(carta)
    desenho.rectangle((5, 5, 495, 695), outline="black", width=8)
    desenho.text((120, 40), "Mega Darkrai ex", fill="black")
    inclinada = carta.rotate(12, expand=True, fillcolor=(30, 40, 90))
    foto.paste(inclinada, (150, 150))
    detectada = ocr.detectar_carta(foto)
    assert detectada is not None
    assert detectada.size == (750, 1050)
    variantes = ocr._variantes_carta_endireitada(detectada)
    rotulos = [rotulo for _img, _psms, rotulo in variantes]
    assert any("V CLAHE" in r for r in rotulos)
    assert any("L CLAHE" in r for r in rotulos)
    assert any("adaptativo" in r for r in rotulos)
    # Recortes apertados só no nome vêm primeiro: foram os que leram a
    # Mega Darkrai ex dourada da foto real ("depa Darkrai EX").
    assert rotulos[0].startswith("carta apertado")
    assert any("apertado" in r and "Otsu invertido" in r for r in rotulos)
    # Variantes da carta vêm antes dos recortes da foto inteira.
    saida = io.BytesIO()
    foto.save(saida, format="PNG")
    todas = ocr._preparar_variantes(saida.getvalue())
    assert todas[0][2].startswith("carta ")


def test_mesma_foto_com_versao_nova_rele_em_vez_de_usar_cache():
    foto = b"mesmos-bytes-da-mega-darkrai"
    estado = {}
    chamadas = []

    def ler_antigo(conteudo, jogo):
        chamadas.append(("antigo", conteudo, jogo))
        return {"candidatos": ["Vlege Oates"]}

    def ler_novo(conteudo, jogo):
        chamadas.append(("novo", conteudo, jogo))
        return {"candidatos": ["depa Darkrai EX"]}

    resultado, relido = ocr.obter_resultado_foto(
        estado, foto, "Pokémon", ler_antigo, versao=2
    )
    assert relido is True
    assert resultado["candidatos"] == ["Vlege Oates"]

    # Mesma foto e mesma versão: reaproveita, sem chamar o OCR de novo.
    resultado, relido = ocr.obter_resultado_foto(
        estado, foto, "Pokémon", ler_novo, versao=2
    )
    assert relido is False
    assert resultado["candidatos"] == ["Vlege Oates"]
    assert len(chamadas) == 1

    # Regressão do caso real: após deploy, a mesma foto com versão nova
    # precisa reler; a marca antiga (só hash+jogo) prendia "Vlege Oates".
    resultado, relido = ocr.obter_resultado_foto(
        estado, foto, "Pokémon", ler_novo, versao=3
    )
    assert relido is True
    assert resultado["candidatos"] == ["depa Darkrai EX"]
    assert chamadas[-1] == ("novo", foto, "Pokémon")
    assert estado["ocr_marca"] == ocr.marca_foto(foto, "Pokémon", versao=3)
    assert ocr.marca_foto(foto, "Pokémon", versao=2) != estado["ocr_marca"]
