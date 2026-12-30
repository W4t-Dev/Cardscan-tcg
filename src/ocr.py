"""Identificação da carta pela foto: OCR do nome (Tesseract, opcional).

Quando o OpenCV está disponível, a carta é detectada na foto (quadrilátero
das bordas) e endireitada por correção de perspectiva; a faixa do nome é
então recortada em coordenadas relativas da carta, com variantes de canais
de cor (HSV/LAB) e equalização — o que separa texto dourado sobre fundo
dourado em cartas full-art/holográficas. Sem OpenCV ou sem detecção, cai
para os recortes proporcionais da foto inteira. Cada linha recebe uma
pontuação de qualidade: leituras sem cara de nome são descartadas em vez
de preencher a busca com lixo. A correção para o nome oficial fica nos
adaptadores de cada jogo.

A lógica de limpeza/pontuação é pura e testável sem OCR instalado. Se
pytesseract, o binário tesseract ou Pillow faltarem, ``ler_nome`` devolve
indisponível com mensagem amigável — nunca levanta para a interface.

Também lê o rodapé da carta endireitada para tentar identificar a
edição exata: número de coleção "NNN/NNN" e código da coleção no
Pokémon; número do coletor e código do set no Magic. Número pequeno e
dourado pode não ler — nesse caso o campo editável permite corrigir e
a busca cai para o nome, sem inventar edição.

Limitação honesta: lê melhor com boa luz, carta reta, sem brilho e
ocupando a maior parte da foto. Nome e número continuam editáveis.
"""
import hashlib
import io
import re
import unicodedata

# Incremente a cada mudança no pipeline de leitura/correção. A versão faz
# parte da marca guardada na sessão e da chave das sugestões: assim, após
# um deploy, reenviar exatamente a mesma foto relê com o código novo em
# vez de reaproveitar o resultado produzido pela versão anterior.
VERSAO_OCR = 8
QUALIDADE_MINIMA = 55
_MENSAGEM_FOTO_RUIM = (
    "Não consegui ler um nome confiável nessa foto. Tente de novo com a "
    "carta reta, bem iluminada, sem brilho e ocupando quase toda a tela — "
    "ou digite o nome."
)

def marca_foto(conteudo, jogo, versao=VERSAO_OCR):
    """Identidade do resultado guardado: foto + jogo + versão do OCR."""
    resumo = hashlib.sha256(conteudo or b"").hexdigest()
    return f"ocr-v{versao}:{jogo}:{resumo}"


def dimensoes_foto(conteudo):
    """(largura, altura) da foto recebida, ou None — p/ diagnóstico."""
    try:
        from PIL import Image, ImageOps

        imagem = ImageOps.exif_transpose(
            Image.open(io.BytesIO(conteudo or b""))
        )
        return imagem.size
    except Exception:
        return None


def versao_tesseract():
    """Versão do binário Tesseract, ou None — p/ diagnóstico na nuvem."""
    try:
        import pytesseract

        return str(pytesseract.get_tesseract_version())
    except Exception:
        return None


def obter_resultado_foto(estado, conteudo, jogo, ler, versao=VERSAO_OCR):
    """Reaproveita a leitura só se foto, jogo e versão forem os mesmos.

    ``estado`` é um dict-like (o session_state no app). Devolve
    ``(resultado, relido)``; ``relido`` indica que ``ler`` foi chamado
    agora, inclusive quando a mesma foto volta após uma nova versão.
    """
    marca = marca_foto(conteudo, jogo, versao)
    if estado.get("ocr_marca") != marca:
        resultado = ler(conteudo, jogo)
        estado["ocr_marca"] = marca
        estado["ocr_resultado"] = resultado
        return resultado, True
    return estado.get("ocr_resultado") or {}, False


# Linhas que nunca são o nome da carta (tipo, estágio, raridade etc.).
_IGNORAR = {
    "basic", "basico", "stage", "estagio", "evolucao", "evolution",
    "pokemon", "trainer", "treinador", "energy", "energia",
    "artifact", "artefato", "creature", "criatura", "instant",
    "sorcery", "enchantment", "encantamento", "land", "terreno",
    "planeswalker", "legendary", "lendario", "hp", "ps",
}
_PALAVRAS_CURTAS_OK = {
    "a", "an", "and", "da", "das", "de", "do", "dos", "e", "em", "in",
    "mr", "no", "o", "of", "on", "os", "the", "to", "um", "uma",
    # Sufixos de cartas Pokémon que fazem parte do nome.
    "ex", "gx", "v", "vmax", "vstar",
}
# Rótulos de estágio que o OCR lê colados antes do nome ("BÁSICO Mega ...").
_PREFIXOS_ESTAGIO = {"basic", "basico", "stage", "estagio"}
_VOGAIS = set("aeiou")


def _sem_acento(texto):
    return "".join(
        c for c in unicodedata.normalize("NFKD", texto)
        if not unicodedata.combining(c)
    )


def _normalizar(texto):
    return re.sub(r"\s+", " ", _sem_acento(str(texto or "")).lower()).strip()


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
    # "BÁSICO Mega Darkrai ex": o estágio vem antes do nome, não é o nome.
    palavras = texto.split()
    while len(palavras) > 1 and _normalizar(palavras[0]) in _PREFIXOS_ESTAGIO:
        palavras = palavras[1:]
    return " ".join(palavras)


def pontuar_candidato(linha):
    """Qualidade (0–100) de uma linha parecer nome de carta.

    Premia proporção de letras, palavras com tamanho plausível, vogais e
    capitalização de título. Penaliza o padrão típico do OCR perdido:
    muitas palavras de 1–2 letras, letras repetidas e acentos isolados,
    como em "E. É a ES Pos à" ou "eee oe e e".
    """
    texto = limpar_linha(linha)
    if len(texto) < 3 or len(texto) > 45:
        return 0
    palavras_brutas = texto.split()
    palavras = [re.sub(r"[^A-Za-zÀ-ÖØ-öø-ÿ'-]", "", p) for p in palavras_brutas]
    palavras = [p.strip("-'") for p in palavras if p.strip("-'")]
    if not palavras:
        return 0
    normalizadas = [_normalizar(p) for p in palavras]
    if all(p in _IGNORAR for p in normalizadas):
        return 0
    if normalizadas[0] in _IGNORAR and len(palavras) > 1:
        return 0

    letras = [c for c in texto if c.isalpha()]
    if len(letras) < 3:
        return 0
    proporcao_letras = len(letras) / max(len(texto), 1)
    if proporcao_letras < 0.55:
        return 0

    tamanhos = [len(re.sub(r"[^A-Za-zÀ-ÖØ-öø-ÿ]", "", p)) for p in palavras]
    tamanho_medio = sum(tamanhos) / len(tamanhos)
    longas = sum(1 for t in tamanhos if t >= 3) / len(tamanhos)
    curtas = [
        p for p, t in zip(normalizadas, tamanhos)
        if t <= 2 and p not in _PALAVRAS_CURTAS_OK
    ]
    proporcao_curtas = len(curtas) / len(palavras)
    vogais = sum(1 for c in letras if _sem_acento(c.lower()) in _VOGAIS)
    proporcao_vogais = vogais / len(letras)

    pontos = 0.0
    pontos += proporcao_letras * 22
    pontos += min(tamanho_medio / 5, 1) * 25
    pontos += longas * 20
    if 0.22 <= proporcao_vogais <= 0.58:
        pontos += 14
    elif 0.12 <= proporcao_vogais <= 0.72:
        pontos += 7
    # Nomes costumam vir em Title Case, maiúsculas ou uma palavra só.
    if len(palavras) == 1 or all(
        p[:1].isupper() or _normalizar(p) in _PALAVRAS_CURTAS_OK
        for p in palavras
    ):
        pontos += 10
    pontos += min(len(letras) / 12, 1) * 9

    pontos -= proporcao_curtas * 34
    if len(palavras) >= 4 and longas < 0.5:
        pontos -= 16
    # "eee", "oo", palavras feitas de uma letra repetida: ruído clássico.
    for palavra in normalizadas:
        if len(palavra) >= 2 and len(set(palavra.replace("-", ""))) == 1:
            pontos -= 12
    if re.search(r"(.)\1{2,}", _normalizar(texto)):
        pontos -= 8
    # Acento em palavra isolada de 1 letra costuma ser símbolo mal lido.
    if any(len(p) == 1 and _sem_acento(p) != p for p in palavras):
        pontos -= 10
    return max(0, min(100, round(pontos)))


def _parece_nome(linha):
    return pontuar_candidato(linha) >= QUALIDADE_MINIMA


def candidatos_nome(texto_ocr, limite=4):
    """Melhores candidatos a nome, pontuados e sem lixo.

    Aceita um texto ou uma lista de textos (uma por variante/PSM). Linhas
    repetidas em leituras diferentes ganham um pequeno bônus: consenso
    entre variantes é sinal forte de leitura certa.
    """
    textos = [texto_ocr] if isinstance(texto_ocr, str) else list(texto_ocr or [])
    por_chave = {}
    ordem = 0
    for texto in textos:
        for linha in str(texto or "").splitlines():
            limpa = limpar_linha(linha)
            if not limpa:
                continue
            qualidade = pontuar_candidato(limpa)
            if qualidade < QUALIDADE_MINIMA:
                continue
            chave = _normalizar(limpa)
            if chave in por_chave:
                por_chave[chave]["qualidade"] = min(
                    100, por_chave[chave]["qualidade"] + 3
                )
            else:
                por_chave[chave] = {
                    "nome": limpa, "qualidade": qualidade, "ordem": ordem,
                }
                ordem += 1
    ordenados = sorted(
        por_chave.values(), key=lambda item: (-item["qualidade"], item["ordem"])
    )
    return [item["nome"] for item in ordenados[:limite]]

# --- Número/edição no rodapé ---

_IDIOMAS_RODAPE = {"EN", "PT", "ES", "FR", "DE", "IT", "JP", "JA", "KO", "ZH"}
_CODIGOS_IGNORAR = _IDIOMAS_RODAPE | {
    "HP", "PS", "EX", "GX", "VMAX", "VSTAR", "TM", "ILLUS", "GRAPHICS",
}


def _digitos_ocr(token):
    """Converte confusões clássicas do OCR num token que deveria ser número."""
    mapa = str.maketrans({
        "O": "0", "Q": "0", "D": "0", "o": "0",
        "I": "1", "l": "1", "|": "1", "i": "1",
        "S": "5", "s": "5", "B": "8", "Z": "2",
    })
    return str(token or "").translate(mapa)


def _codigo_plausivel(token):
    codigo = re.sub(r"[^A-Za-z0-9]", "", str(token or "")).upper()
    if not 2 <= len(codigo) <= 6:
        return None
    if codigo in _CODIGOS_IGNORAR or codigo.isdigit():
        return None
    if not any(c.isalpha() for c in codigo):
        return None
    return codigo


def _melhor_numero_colecao(textos, jogo=None):
    """Melhor candidato do rodapé com pontos/consenso, ou None.

    Pokémon: "120/094" (código da coleção costuma vir antes, ex. PBL).
    Magic: número do coletor e código do set ("270" + "M21 • EN", ou
    "M21 270"). Leituras repetidas entre variantes ganham consenso.
    Só deve receber texto do rodapé: no corpo da carta, "110+" e
    poder/resistência virariam número falso.
    """
    lista = [textos] if isinstance(textos, str) else list(textos or [])
    jogo_norm = _normalizar(jogo)
    achados = {}

    def registrar(numero, total, codigo, texto, com_barra=False):
        numero_bruto = str(numero or "")
        numero = numero_bruto.lstrip("0") or "0"
        total_bruto = str(total or "")
        total = (total_bruto.lstrip("0") or "0") if total else None
        if not numero.isdigit() or int(numero) == 0:
            return
        if total and (not total.isdigit() or int(total) == 0):
            total = None
        # Total muito menor que o número é leitura torta do rodapé
        # dourado ("120/004" na foto real; o certo era 120/094).
        # Carta secreta passa do total, mas não por 30x: fica só o
        # número, que é o que identifica a edição. O bônus da barra
        # fica: "120/004" continua valendo muito mais que "1" solto.
        if total and int(numero) > int(total) * 2:
            total = None
        # Pontuação da leitura: barra e 2-3 dígitos valem muito;
        # 1 dígito solto sem código é quase sempre ruído do rodapé
        # (fraqueza, ilustrador, símbolo) — foi o "1" que a nuvem
        # leu no lugar do 120. Só aceita 1 dígito com código do set
        # junto (coletor 1 de verdade vem acompanhado) ou com barra.
        digitos = len(numero)
        if com_barra:
            pontos = 55 + digitos * 10 + len(total_bruto) * 4
        elif digitos >= 3:
            pontos = 38
        elif digitos == 2:
            pontos = 28
        elif codigo:
            pontos = 22
        else:
            return
        if codigo:
            pontos += 14
        if total:
            pontos += 8
        # Consenso por número+total: o código da coleção lido torto
        # ("CCE", "OTE", "ELB" para o mesmo PBL) não pode fragmentar
        # as leituras do mesmo 120 em candidatos separados.
        chave = (numero, total)
        item = achados.setdefault(chave, {
            "numero": numero, "total": total, "codigo": codigo,
            "texto": texto, "consenso": 0, "pontos": 0, "codigos": {},
        })
        item["consenso"] += 1
        if codigo:
            item["codigos"][codigo] = item["codigos"].get(codigo, 0) + 1
        if pontos > item["pontos"]:
            item["pontos"] = pontos
            item["codigo"] = codigo
            item["texto"] = texto

    for texto in lista:
        # Magic: set e coletor podem vir em linhas vizinhas, em qualquer ordem.
        codigo_visto = None
        m_set = re.search(
            r"\b([A-Za-z][A-Za-z0-9]{2,4})\s*[•·.\-]\s*"
            r"(EN|PT|ES|FR|DE|IT|JP|JA)\b", str(texto or ""), flags=re.I,
        )
        if m_set:
            codigo_visto = _codigo_plausivel(m_set.group(1))
        for linha in str(texto or "").splitlines():
            limpa = linha.strip()
            if not limpa:
                continue
            # Pokémon: NNN/NNN, tolerando O no lugar de 0 etc.
            for m in re.finditer(
                r"([0-9OQDlISB]{1,3})\s*/\s*([0-9OQDlISB]{1,3})", limpa
            ):
                numero = _digitos_ocr(m.group(1))
                total = _digitos_ocr(m.group(2))
                if not (numero.isdigit() and total.isdigit()):
                    continue
                # Código da coleção: token maiúsculo antes do número.
                antes = limpa[:m.start()]
                codigo = None
                # Só código separado do número ("PBL 120/094"): token
                # colado ("ELB120/004") é ruído do rodapé dourado.
                for token_match in reversed(list(re.finditer(
                        r"[A-Za-z][A-Za-z0-9]{1,5}", antes))):
                    if antes[token_match.end():].strip():
                        continue
                    codigo = _codigo_plausivel(token_match.group(0))
                    if codigo:
                        break
                registrar(numero, total, codigo,
                          f"{numero.zfill(3)}/{total.zfill(3)}",
                          com_barra=True)
            if jogo_norm.startswith("pokemon"):
                # Reserva: número solto de 2-3 dígitos quando a barra
                # não leu, mas só com código da coleção junto
                # ("PBL 120"). Número Pokémon impresso quase sempre
                # vem "NNN/NNN"; solto sem código é ruído do rodapé
                # (teste aleatório: "148" e "64" de cartas antigas
                # viraram edição errada em silêncio). Sem número, a
                # busca pelo nome mostra a carta — melhor que a
                # edição errada.
                for m in re.finditer(
                    r"\b([A-Za-z][A-Za-z0-9]{1,5})\s+([0-9]{2,3})"
                    r"(?![0-9/])", limpa
                ):
                    codigo = _codigo_plausivel(m.group(1))
                    if codigo:
                        registrar(m.group(2), None, codigo, m.group(2))
            if jogo_norm == "magic":
                # "M21 • EN" na mesma linha ou "270/274" já tratado acima;
                # número do coletor sozinho (3-4 dígitos) + set na linha.
                set_match = re.search(
                    r"\b([A-Za-z][A-Za-z0-9]{2,4})\s*[•·.\-]\s*"
                    r"(EN|PT|ES|FR|DE|IT|JP|JA)\b", limpa, flags=re.I,
                )
                codigo_set = _codigo_plausivel(set_match.group(1)) if set_match else None
                if codigo_set:
                    codigo_visto = codigo_set
                for m in re.finditer(
                    r"(?<![0-9A-Za-z/])([0-9]{1,4})(?![0-9/])", limpa
                ):
                    ano = int(m.group(1))
                    if 1990 <= ano <= 2099:  # copyright, não é coletor
                        continue
                    registrar(m.group(1), None, codigo_set or codigo_visto, m.group(1))
                # "M21 270" digitado/lido junto.
                m = re.search(r"\b([A-Za-z][A-Za-z0-9]{2,4})\s+([0-9]{1,4})\b", limpa)
                if m and _codigo_plausivel(m.group(1)):
                    registrar(m.group(2), None, _codigo_plausivel(m.group(1)),
                              m.group(2))
                # Raridade colada no coletor ("R0698" da Deflecting
                # Swat full-art, teste aleatório): a letra é a
                # raridade (C/U/R/M) e o número vem com zero à
                # esquerda. Sem isso a edição exata se perdia mesmo
                # com o rodapé lido certo.
                for m in re.finditer(r"\b[CURM](0[0-9]{3})\b", limpa):
                    registrar(m.group(1), None, codigo_visto, m.group(1))
    if not achados:
        return None
    # Pontuação da forma da leitura + consenso entre variantes.
    # "120/004" repetido vence "12" e "1" com folga; leituras
    # parciais do mesmo número não derrubam a leitura completa.
    melhor = max(
        achados.values(),
        key=lambda i: (
            i["pontos"] + min(i["consenso"], 6) * 4,
            i["consenso"], len(i["numero"]),
        ),
    )
    # Leituras do mesmo número somando totais diferentes ("120/000",
    # "120/086", "120/084"): é o consenso que importa p/ parar cedo.
    melhor = dict(melhor)
    melhor["leituras_numero"] = sum(
        i["consenso"] for i in achados.values()
        if i["numero"] == melhor["numero"]
    )
    return melhor


def extrair_numero_colecao(textos, jogo=None):
    melhor = _melhor_numero_colecao(textos, jogo)
    if melhor is None:
        return None
    resultado = {k: melhor[k] for k in ("numero", "total", "codigo", "texto")}
    # Código de coleção Pokémon lido uma vez só costuma ser ruído
    # ("CCH" no lugar de PBL) e polui o campo editável; o número é
    # quem identifica a edição. No Magic o código é essencial.
    if _normalizar(jogo).startswith("pokemon") and resultado["codigo"] \
            and melhor.get("codigos", {}).get(resultado["codigo"], 0) < 2 \
            and isinstance(textos, (list, tuple)) and len(textos) > 1:
        resultado["codigo"] = None
    return resultado


def parse_numero_edicao(texto, jogo=None):
    """Interpreta o campo editável: "120/094", "PBL 120/094", "M21 270".

    Devolve dict {numero, total, codigo} (valores podem ser None) ou
    None se o campo estiver vazio/sem número aproveitável.
    """
    texto = str(texto or "").strip()
    if not texto:
        return None
    achado = extrair_numero_colecao(texto, jogo=jogo or "magic")
    if achado:
        return {k: achado[k] for k in ("numero", "total", "codigo")}
    # Número solto digitado à mão ("120").
    m = re.fullmatch(r"([A-Za-z][A-Za-z0-9]{1,5})?\s*([0-9]{1,4})", texto)
    if m:
        return {
            "numero": m.group(2).lstrip("0") or "0",
            "total": None,
            "codigo": _codigo_plausivel(m.group(1)) if m.group(1) else None,
        }
    return None


def formatar_numero_edicao(info):
    """Texto do campo editável a partir do que o OCR leu no rodapé."""
    if not info:
        return ""
    numero = str(info.get("numero") or "")
    total = info.get("total")
    codigo = info.get("codigo")
    base = f"{numero.zfill(3)}/{str(total).zfill(3)}" if total else numero
    return f"{codigo} {base}" if codigo else base


def _limiar_otsu(imagem_cinza):
    """Limiar de Otsu a partir do histograma (só Pillow, sem OpenCV)."""
    histograma = imagem_cinza.histogram()
    total = sum(histograma)
    if not total:
        return 128
    soma_total = sum(i * qtd for i, qtd in enumerate(histograma))
    soma_fundo = peso_fundo = 0
    melhor_limiar, melhor_variancia = 128, -1.0
    for limiar, qtd in enumerate(histograma):
        peso_fundo += qtd
        if not peso_fundo:
            continue
        peso_frente = total - peso_fundo
        if not peso_frente:
            break
        soma_fundo += limiar * qtd
        media_fundo = soma_fundo / peso_fundo
        media_frente = (soma_total - soma_fundo) / peso_frente
        variancia = peso_fundo * peso_frente * (media_fundo - media_frente) ** 2
        if variancia > melhor_variancia:
            melhor_variancia, melhor_limiar = variancia, limiar
    return melhor_limiar


def _binarizar(imagem_cinza, inverter=False):
    limiar = _limiar_otsu(imagem_cinza)
    if inverter:
        return imagem_cinza.point(lambda pixel: 0 if pixel > limiar else 255)
    return imagem_cinza.point(lambda pixel: 255 if pixel > limiar else 0)


def _redimensionar(imagem, alvo=1400, escala_maxima=3.0):
    """Largura alvo ~1400px: amplia foto pequena 2–3x, reduz foto enorme.

    O rodapé apertado pede alvo maior: o número dourado tem poucos
    pixels na carta endireitada e o Tesseract lê melhor ampliado.
    """
    from PIL import Image

    largura, altura = imagem.size
    if not largura or not altura:
        return imagem
    escala = alvo / largura
    escala = max(0.45, min(escala, escala_maxima))
    if abs(escala - 1) < 0.05:
        return imagem
    return imagem.resize(
        (max(int(largura * escala), 1), max(int(altura * escala), 1)),
        Image.LANCZOS,
    )


# --- Detecção da carta e correção de perspectiva (OpenCV, opcional) ---

def ordenar_cantos(pontos):
    """Ordena 4 pontos como [superior-esq, superior-dir, inferior-dir,
    inferior-esq]. Geometria pura, testável sem OpenCV."""
    pts = [(float(x), float(y)) for x, y in pontos]
    if len(pts) != 4:
        raise ValueError("são necessários exatamente 4 cantos")
    por_soma = sorted(pts, key=lambda p: p[0] + p[1])
    por_dif = sorted(pts, key=lambda p: p[1] - p[0])
    return [por_soma[0], por_dif[0], por_soma[-1], por_dif[-1]]


def _lados(cantos):
    import math

    def dist(a, b):
        return math.hypot(a[0] - b[0], a[1] - b[1])

    largura = (dist(cantos[0], cantos[1]) + dist(cantos[3], cantos[2])) / 2
    altura = (dist(cantos[0], cantos[3]) + dist(cantos[1], cantos[2])) / 2
    return largura, altura


def _quadrilatero_plausivel(cantos, area_foto):
    """Carta de TCG: ocupa boa parte da foto e proporção ~63x88mm."""
    largura, altura = _lados(cantos)
    if largura < 80 or altura < 80:
        return False
    proporcao = largura / altura
    if not 0.5 <= proporcao <= 0.95:
        return False
    # Área do quadrilátero (shoelace) entre 12% e 98% da foto.
    area = abs(sum(
        cantos[i][0] * cantos[(i + 1) % 4][1]
        - cantos[(i + 1) % 4][0] * cantos[i][1]
        for i in range(4)
    )) / 2
    return 0.12 * area_foto <= area <= 0.98 * area_foto


def detectar_carta(imagem_pil):
    """Detecta a carta e devolve a imagem endireitada (PIL) ou None.

    Bordas (Canny) -> maior contorno externo aproximado a quadrilátero
    plausível -> warp de perspectiva para 750x1050. Qualquer falha
    (sem OpenCV/numpy, sem quadrilátero) devolve None e o chamador usa
    os recortes proporcionais da foto.
    """
    try:
        import cv2
        import numpy as np
    except Exception:
        return None
    try:
        rgb = np.array(imagem_pil.convert("RGB"))
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        cinza = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        altura_foto, largura_foto = cinza.shape
        area_foto = largura_foto * altura_foto
        borrada = cv2.GaussianBlur(cinza, (5, 5), 0)
        for limiar_baixo, limiar_alto in ((50, 150), (30, 100), (75, 200)):
            bordas = cv2.Canny(borrada, limiar_baixo, limiar_alto)
            bordas = cv2.dilate(
                bordas, np.ones((3, 3), np.uint8), iterations=1
            )
            contornos, _ = cv2.findContours(
                bordas, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
            )
            contornos = sorted(
                contornos, key=cv2.contourArea, reverse=True
            )[:6]
            for contorno in contornos:
                perimetro = cv2.arcLength(contorno, True)
                for eps in (0.02, 0.015, 0.025, 0.03, 0.04):
                    aprox = cv2.approxPolyDP(
                        contorno, eps * perimetro, True
                    )
                    if len(aprox) != 4:
                        continue
                    cantos = ordenar_cantos(
                        [tuple(p) for p in aprox.reshape(4, 2)]
                    )
                    if not _quadrilatero_plausivel(cantos, area_foto):
                        continue
                    origem = np.array(cantos, dtype="float32")
                    destino = np.array(
                        [[0, 0], [749, 0], [749, 1049], [0, 1049]],
                        dtype="float32",
                    )
                    matriz = cv2.getPerspectiveTransform(origem, destino)
                    endireitada = cv2.warpPerspective(
                        bgr, matriz, (750, 1050)
                    )
                    from PIL import Image

                    return Image.fromarray(
                        cv2.cvtColor(endireitada, cv2.COLOR_BGR2RGB)
                    )
    except Exception:
        return None
    return None


def _variantes_carta_endireitada(carta_pil):
    """Variantes da faixa do nome da carta já endireitada.

    Em cartas douradas/holográficas o texto some no cinza comum; os
    canais V (HSV) e L (LAB) com CLAHE e o canal S (saturação) separam
    melhor o contorno das letras. Dois recortes horizontais: faixa
    inteira e miolo do nome (sem estágio à esquerda nem HP à direita).
    """
    try:
        import cv2
        import numpy as np
        from PIL import Image
    except Exception:
        return []
    try:
        rgb = np.array(carta_pil.convert("RGB"))
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        altura, largura = bgr.shape[:2]
        faixa = bgr[int(altura * 0.015):int(altura * 0.125), :]
        recortes = [
            ("carta nome", faixa[:, int(largura * 0.04):int(largura * 0.96)]),
            ("carta miolo", faixa[:, int(largura * 0.15):int(largura * 0.78)]),
        ]
        clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
        variantes = []
        # Recortes apertados só no nome, testados na foto real de uma
        # Mega Darkrai ex dourada: sem o estágio à esquerda nem o PS à
        # direita, o Tesseract saiu de "Vlege Oates" para leituras como
        # "dega Darkrai" e "Mega Darcraio" — perto o bastante para a
        # correção pelo catálogo acertar o nome oficial. Otsu invertido
        # (texto claro sobre fundo escuro) foi o que melhor separou o
        # dourado; borda branca ao redor ajuda o PSM 7.
        apertados = [
            ("carta apertado", 0.18, 0.72, 0.03, 0.105),
            ("carta apertado largo", 0.20, 0.76, 0.03, 0.105),
            ("carta apertado baixo", 0.18, 0.72, 0.035, 0.10),
        ]
        for rotulo, x0, x1, y0, y1 in apertados:
            recorte = bgr[int(altura * y0):int(altura * y1),
                          int(largura * x0):int(largura * x1)]
            lab = cv2.cvtColor(recorte, cv2.COLOR_BGR2LAB)
            canais_apertados = [
                ("cinza", cv2.cvtColor(recorte, cv2.COLOR_BGR2GRAY)),
                ("L", lab[:, :, 0]),
            ]
            for nome_canal, canal in canais_apertados:
                equalizado = clahe.apply(canal)
                _limiar, invertido = cv2.threshold(
                    equalizado, 0, 255,
                    cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU,
                )
                com_borda = cv2.copyMakeBorder(
                    invertido, 12, 12, 12, 12,
                    cv2.BORDER_CONSTANT, value=255,
                )
                variantes.append((
                    _redimensionar(Image.fromarray(com_borda)),
                    (7,), f"{rotulo} {nome_canal} Otsu invertido",
                ))
            adaptativo = cv2.adaptiveThreshold(
                clahe.apply(lab[:, :, 1]), 255,
                cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 10,
            )
            com_borda = cv2.copyMakeBorder(
                adaptativo, 12, 12, 12, 12,
                cv2.BORDER_CONSTANT, value=255,
            )
            variantes.append((
                _redimensionar(Image.fromarray(com_borda)),
                (7,), f"{rotulo} A adaptativo",
            ))
        for rotulo, recorte in recortes:
            hsv = cv2.cvtColor(recorte, cv2.COLOR_BGR2HSV)
            lab = cv2.cvtColor(recorte, cv2.COLOR_BGR2LAB)
            canais = [
                ("V CLAHE", clahe.apply(hsv[:, :, 2])),
                ("L CLAHE", clahe.apply(lab[:, :, 0])),
                ("S CLAHE", clahe.apply(hsv[:, :, 1])),
            ]
            for nome_canal, canal in canais:
                variantes.append((
                    _redimensionar(Image.fromarray(canal)),
                    (7, 6), f"{rotulo} {nome_canal}",
                ))
                _limiar, otsu = cv2.threshold(
                    canal, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
                )
                variantes.append((
                    _redimensionar(Image.fromarray(otsu)),
                    (7, 6), f"{rotulo} {nome_canal} Otsu",
                ))
            adaptativo = cv2.adaptiveThreshold(
                canais[0][1], 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                cv2.THRESH_BINARY, 31, 10,
            )
            variantes.append((
                _redimensionar(Image.fromarray(adaptativo)),
                (7,), f"{rotulo} adaptativo",
            ))
        return variantes
    except Exception:
        return []

def _variantes_rodape_carta(carta_pil, jogo=None):
    """Variantes do rodapé da carta endireitada (número da coleção).

    Pokémon: número e código ficam no canto inferior esquerdo, acima do
    copyright. Magic: coletor e set também no canto inferior esquerdo.
    Recortes apertados + canais com CLAHE/Otsu dos dois lados: o número
    dourado pequeno é o texto mais difícil da carta.
    """
    try:
        import cv2
        import numpy as np
        from PIL import Image
    except Exception:
        return []
    try:
        rgb = np.array(carta_pil.convert("RGB"))
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        altura, largura = bgr.shape[:2]
        if _normalizar(jogo) == "magic":
            recortes = [
                ("rodape magic apertado", 0.01, 0.40, 0.92, 0.99),
                ("rodape magic", 0.00, 0.48, 0.90, 0.995),
            ]
        else:
            # Apertados primeiro e bem embaixo: na carta endireitada
            # o "120/094" fica em y~0,94-0,98 — recorte terminando em
            # 0,95 cortava o número e sobrava só ruído ("1", "27").
            recortes = [
                ("rodape pokemon apertado", 0.05, 0.38, 0.925, 0.985),
                ("rodape pokemon numero", 0.03, 0.45, 0.90, 0.99),
                ("rodape pokemon", 0.02, 0.58, 0.855, 0.99),
            ]
        clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
        variantes = []
        for rotulo, x0, x1, y0, y1 in recortes:
            recorte = bgr[int(altura * y0):int(altura * y1),
                          int(largura * x0):int(largura * x1)]
            lab = cv2.cvtColor(recorte, cv2.COLOR_BGR2LAB)
            canais = [
                ("L", lab[:, :, 0]),
                ("cinza", cv2.cvtColor(recorte, cv2.COLOR_BGR2GRAY)),
            ]
            for nome_canal, canal in canais:
                equalizado = clahe.apply(canal)
                # Otsu invertido primeiro: foi a variante que leu
                # "120/004" no rodapé dourado da foto real.
                for inverter in (True, False):
                    tipo = cv2.THRESH_BINARY_INV if inverter else cv2.THRESH_BINARY
                    _limiar, binarizado = cv2.threshold(
                        equalizado, 0, 255, tipo + cv2.THRESH_OTSU
                    )
                    com_borda = cv2.copyMakeBorder(
                        binarizado, 12, 12, 12, 12,
                        cv2.BORDER_CONSTANT, value=255,
                    )
                    variantes.append((
                        _redimensionar(Image.fromarray(com_borda),
                                       alvo=1400, escala_maxima=4.0),
                        (6, 7),
                        f"{rotulo} {nome_canal} Otsu"
                        + (" invertido" if inverter else ""),
                    ))
                variantes.append((
                    _redimensionar(Image.fromarray(equalizado),
                                   alvo=1400, escala_maxima=4.0),
                    (6, 7), f"{rotulo} {nome_canal} CLAHE",
                ))
        return variantes
    except Exception:
        return []


def _variantes_rodape_foto(imagem, jogo=None):
    """Rodapé proporcional da foto, quando a carta não foi detectada."""
    from PIL import ImageEnhance, ImageFilter, ImageOps

    largura, altura = imagem.size
    if _normalizar(jogo) == "magic":
        caixa = (0, int(altura * 0.88), int(largura * 0.55), altura)
    else:
        caixa = (0, int(altura * 0.84), int(largura * 0.65),
                 int(altura * 0.985))
    base = _redimensionar(imagem.crop(caixa))
    cinza = ImageOps.autocontrast(base.convert("L"))
    cinza = ImageEnhance.Sharpness(cinza).enhance(1.8)
    borrada = cinza.filter(ImageFilter.GaussianBlur(radius=1.2))
    return [
        (cinza, (6, 7), "rodape foto contraste"),
        (_binarizar(borrada), (6, 7), "rodape foto Otsu"),
        (_binarizar(borrada, inverter=True), (6, 7),
         "rodape foto Otsu invertido"),
    ]


def _preparar_tudo(conteudo, jogo=None):
    """Variantes da foto para o OCR: [(imagem, (psms...), rótulo), ...].

    Recortes da faixa do nome em alturas diferentes (com e sem borda),
    contraste, binarização de Otsu, inversão e imagem inteira. As mais
    promissoras vêm primeiro para permitir parada antecipada.
    """
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps

    imagem = Image.open(io.BytesIO(conteudo))
    imagem = ImageOps.exif_transpose(imagem).convert("RGB")
    largura, altura = imagem.size
    variantes_carta = []
    variantes_rodape = []
    carta = detectar_carta(imagem)
    if carta is not None:
        variantes_carta = _variantes_carta_endireitada(carta)
        variantes_rodape = _variantes_rodape_carta(carta, jogo)
    if not variantes_rodape:
        variantes_rodape = _variantes_rodape_foto(imagem, jogo)
    recortes = [
        ("nome 18%", (0, 0, largura, max(int(altura * 0.18), 1)), (7, 6)),
        ("nome 13%", (0, 0, largura, max(int(altura * 0.13), 1)), (7,)),
        ("nome sem borda", (
            int(largura * 0.03), int(altura * 0.02),
            int(largura * 0.97), max(int(altura * 0.20), 1),
        ), (7, 6)),
        ("nome 25%", (0, 0, largura, max(int(altura * 0.25), 1)), (6, 11)),
        ("topo 35%", (0, 0, largura, max(int(altura * 0.35), 1)), (11, 6)),
        ("foto inteira", (0, 0, largura, altura), (11,)),
    ]
    variantes = []
    for rotulo, caixa, psms in recortes:
        base = _redimensionar(imagem.crop(caixa))
        cinza = ImageOps.autocontrast(base.convert("L"))
        cinza = ImageEnhance.Sharpness(cinza).enhance(1.8)
        variantes.append((cinza, psms, f"{rotulo} contraste"))
        borrada = cinza.filter(ImageFilter.GaussianBlur(radius=1.2))
        variantes.append((_binarizar(borrada), psms, f"{rotulo} Otsu"))
        variantes.append((_binarizar(borrada, inverter=True), psms,
                          f"{rotulo} Otsu invertido"))
    # Carta endireitada primeiro: é a leitura mais confiável quando a
    # detecção acerta; os recortes da foto ficam como reserva.
    return variantes_carta + variantes, variantes_rodape


def _preparar_variantes(conteudo, jogo=None):
    """Só as variantes do nome (compatível com testes/chamadas antigas)."""
    return _preparar_tudo(conteudo, jogo)[0]


def _idiomas(jogo):
    jogo = _normalizar(jogo)
    if jogo == "magic":
        return ("eng", "eng+por")
    if jogo.startswith("pokemon"):
        return ("por+eng", "eng")
    return ("eng+por", "eng")


def ler_nome(conteudo, jogo=None):
    """OCR da foto -> {disponivel, texto, candidatos, qualidade, mensagem}.

    Nunca levanta: sem pytesseract/tesseract/Pillow ou foto ilegível,
    devolve disponivel=False. Leitura só com lixo devolve candidatos=[]
    e mensagem pedindo outra foto — a interface não preenche a busca.
    """
    resultado = {"disponivel": False, "texto": "", "candidatos": [],
                 "qualidade": 0, "mensagem": "",
                 "numero_colecao": None, "texto_rodape": ""}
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
        variantes, variantes_rodape = _preparar_tudo(conteudo, jogo)
    except Exception:
        resultado["mensagem"] = (
            "Não consegui abrir essa foto. Tente outra ou digite o nome."
        )
        return resultado

    idiomas = _idiomas(jogo)
    textos = []

    def rodar(idioma):
        for imagem, psms, _rotulo in variantes:
            for psm in psms:
                try:
                    texto = pytesseract.image_to_string(
                        imagem, lang=idioma,
                        config=f"--oem 3 --psm {psm} "
                               "-c preserve_interword_spaces=1",
                    )
                except Exception:
                    return False  # idioma/binário indisponível: tenta o próximo
                if texto.strip():
                    textos.append(texto.strip())
            # Consenso excelente já nas primeiras variantes: não precisa
            # gastar OCR nas demais (foto de celular, rede da nuvem).
            candidatos = candidatos_nome(textos, limite=1)
            if candidatos and pontuar_candidato(candidatos[0]) >= 88 \
                    and len(textos) >= 3:
                break
        return True

    funcionou = False
    for idioma in idiomas:
        funcionou = rodar(idioma)
        if funcionou and candidatos_nome(textos, limite=1):
            break
        if funcionou and idioma == idiomas[-1]:
            break
    if not funcionou and not textos:
        resultado["mensagem"] = (
            "OCR indisponível neste ambiente — digite o nome da carta."
        )
        return resultado

    # Rodapé: número da coleção p/ edição exata. Whitelist de dígitos,
    # barra e letras do código; falha aqui não invalida a leitura do nome.
    textos_rodape = []
    for imagem_rodape, psms_rodape, _rotulo in variantes_rodape:
        for psm in psms_rodape:
            try:
                texto_rodape = pytesseract.image_to_string(
                    imagem_rodape, lang=idiomas[0],
                    config=f"--oem 3 --psm {psm} "
                           "-c preserve_interword_spaces=1 "
                           "-c tessedit_char_whitelist="
                           "0123456789/ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                           "abcdefghijklmnopqrstuvwxyz",
                )
            except Exception:
                texto_rodape = ""
            if texto_rodape.strip():
                textos_rodape.append(texto_rodape.strip())
        # Só para cedo com leitura forte e repetida. Parar no
        # primeiro número qualquer foi o que deixou um "1" de ruído
        # vencer o 120 na nuvem: variantes seguintes leem melhor.
        melhor_rodape = _melhor_numero_colecao(textos_rodape, jogo)
        if melhor_rodape and melhor_rodape["pontos"] >= 80 \
                and melhor_rodape.get("leituras_numero", 0) >= 3:
            break
    numero_colecao = extrair_numero_colecao(textos_rodape, jogo)

    candidatos = candidatos_nome(textos)
    resultado.update(
        numero_colecao=numero_colecao,
        texto_rodape="\n".join(dict.fromkeys(textos_rodape)),
        disponivel=True,
        texto="\n".join(dict.fromkeys(textos)),
        candidatos=candidatos,
        qualidade=pontuar_candidato(candidatos[0]) if candidatos else 0,
    )
    if not candidatos:
        resultado["mensagem"] = _MENSAGEM_FOTO_RUIM
    return resultado
