"""Identificação da carta pela foto: OCR do nome (Tesseract, opcional).

A lógica de limpeza/extração do nome é pura e testável sem OCR instalado.
O OCR em si usa pytesseract + binário tesseract (packages.txt no Streamlit
Cloud); se qualquer peça faltar, ``ler_nome`` devolve indisponível com
mensagem amigável — nunca levanta exceção para a interface.

Limitação honesta: lê melhor com boa luz, carta reta e ocupando a maior
parte da foto. O nome fica num campo editável para corrigir antes de buscar.
"""
import io
import re
import unicodedata

# Linhas que nunca são o nome da carta (tipo, estágio, raridade etc.).
_IGNORAR = {
    "basic", "basico", "stage", "estagio", "evolucao", "evolution",
    "pokemon", "trainer", "treinador", "energy", "energia",
    "artifact", "artefato", "creature", "criatura", "instant",
    "sorcery", "enchantment", "encantamento", "land", "terreno",
    "planeswalker", "legendary", "lendario", "hp", "ps",
}


def _sem_acento(texto):
    return "".join(
        c for c in unicodedata.normalize("NFKD", texto)
        if not unicodedata.combining(c)
    )


def limpar_linha(linha):
    """Limpa uma linha de OCR: símbolos de mana, HP, pontuação das bordas."""
    texto = str(linha or "")
    texto = re.sub(r"\{[^}]*\}", " ", texto)          # custo de mana {1}{R}
    texto = re.sub(r"\b(?:HP|PS)\s*\d+\b", " ", texto, flags=re.I)
    texto = re.sub(r"\b\d+\s*/\s*\d+\b", " ", texto)  # poder/resistência
    texto = re.sub(r"[|_~^<>\[\]()=+*\\/#@]", " ", texto)
    texto = re.sub(r"\s+", " ", texto).strip(" .-—–:;,'\"")
    # Número solto no fim costuma ser custo/HP lido junto do nome.
    texto = re.sub(r"\s+\d{1,3}$", "", texto).strip()
    return texto


def _parece_nome(linha):
    if len(linha) < 3 or len(linha) > 45:
        return False
    letras = sum(c.isalpha() for c in linha)
    if letras < 3 or letras / max(len(linha), 1) < 0.55:
        return False
    palavras = _sem_acento(linha.lower()).split()
    if palavras and all(p in _IGNORAR for p in palavras):
        return False
    if palavras and palavras[0] in _IGNORAR and len(palavras) > 1:
        return False
    return True


def candidatos_nome(texto_ocr, limite=4):
    """Primeiras linhas plausíveis do OCR = candidatos a nome da carta.

    O nome fica no topo da carta (Magic e Pokémon), então as primeiras
    linhas limpas são os melhores candidatos, na ordem lida.
    """
    candidatos = []
    for linha in str(texto_ocr or "").splitlines():
        limpa = limpar_linha(linha)
        if limpa and _parece_nome(limpa) and limpa not in candidatos:
            candidatos.append(limpa)
        if len(candidatos) >= limite:
            break
    return candidatos


def _preparar_variantes(conteudo):
    """Variantes da foto para o OCR: faixa superior e imagem inteira.

    Recorta o topo (onde fica o nome), escala de cinza, contraste e
    ampliação de imagens pequenas — só com Pillow, sem OpenCV.
    """
    from PIL import Image, ImageEnhance, ImageOps

    imagem = Image.open(io.BytesIO(conteudo))
    imagem = ImageOps.exif_transpose(imagem).convert("RGB")
    largura, altura = imagem.size
    topo = imagem.crop((0, 0, largura, max(int(altura * 0.22), 1)))
    variantes = []
    for base in (topo, imagem):
        cinza = ImageOps.autocontrast(base.convert("L"))
        if cinza.width < 1200:
            escala = min(1200 / max(cinza.width, 1), 3)
            cinza = cinza.resize(
                (int(cinza.width * escala), int(cinza.height * escala))
            )
        variantes.append(ImageEnhance.Sharpness(cinza).enhance(1.6))
    return variantes


def ler_nome(conteudo):
    """OCR da foto -> {disponivel, texto, candidatos, mensagem}.

    Nunca levanta: sem pytesseract/tesseract/Pillow ou foto ilegível,
    devolve disponivel=False e a interface cai para o campo manual.
    """
    resultado = {"disponivel": False, "texto": "", "candidatos": [],
                 "mensagem": ""}
    if not conteudo:
        resultado["mensagem"] = "Nenhuma foto recebida."
        return resultado
    try:
        import pytesseract
    except Exception:
        resultado["mensagem"] = (
            "OCR indisponível neste ambiente — digite o nome da carta."
        )
        return resultado
    try:
        variantes = _preparar_variantes(conteudo)
    except Exception:
        resultado["mensagem"] = (
            "Não consegui abrir essa foto. Tente outra ou digite o nome."
        )
        return resultado

    textos = []
    for variante in variantes:
        for lang in ("eng+por", "eng"):
            try:
                texto = pytesseract.image_to_string(
                    variante, lang=lang, config="--psm 6"
                )
                break
            except Exception:
                texto = ""
        if texto.strip():
            textos.append(texto.strip())
    if not textos:
        resultado["mensagem"] = (
            "Não consegui ler o nome nessa foto. Tente com mais luz, "
            "carta reta e ocupando a tela — ou digite o nome."
        )
        return resultado

    texto = "\n".join(textos)
    resultado.update(
        disponivel=True,
        texto=texto,
        candidatos=candidatos_nome(texto),
    )
    if not resultado["candidatos"]:
        resultado["mensagem"] = (
            "Li texto na foto, mas nada que pareça o nome da carta. "
            "Confira abaixo ou digite o nome."
        )
    return resultado
