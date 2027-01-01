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
VERSAO_OCR = 14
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


def aviso_qualidade_foto(dimensoes, candidatos=None, numero_colecao=None):
    """Aviso gentil quando a foto é pequena ou a leitura veio fraca.

    Teste real: carta no sleeve, com reflexo, foto de 324×396 — o OCR
    leu só "gico". Em vez de só devolver o fragmento, a tela pede
    foto mais perto, sem reflexo e fora do sleeve se possível. Foto
    grande com leitura completa não recebe aviso nenhum.
    """
    pequena = False
    if dimensoes:
        largura, altura = dimensoes
        pequena = min(largura, altura) < 500 or largura * altura < 500_000
    candidatos = list(candidatos or [])
    principal = candidatos[0] if candidatos else ""
    # Leitura de uma palavra curta e sem número do rodapé costuma ser
    # fragmento do nome ("gico"), não o nome inteiro da carta.
    fraca = bool(principal) and len(principal.split()) == 1 \
        and len(principal) <= 5 and not numero_colecao
    if not pequena and not fraca:
        return None
    if pequena and fraca:
        comeco = "A foto veio pequena e a leitura ficou fraca"
    elif pequena:
        comeco = "A foto veio pequena"
    else:
        comeco = "A leitura ficou fraca, pode ser reflexo na carta"
    return (
        f"{comeco}. Se não for a carta certa, tente outra foto: "
        "mais perto, com a carta ocupando quase toda a tela, sem "
        "reflexo e fora do sleeve se possível."
    )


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
# Carta de treinador traz a categoria na faixa do nome ("Supporter" /
# "TRAINER" acima de "Gladion's Final Battle", foto real de Igor):
# sem "supporter" aqui, a categoria pontuava como nome principal e o
# nome certo caía para "outras leituras".
_IGNORAR = {
    "basic", "basico", "stage", "estagio", "evolucao", "evolution",
    "pokemon", "trainer", "treinador", "energy", "energia",
    "supporter", "apoiador", "item", "estadio", "stadium",
    "ferramenta", "tool", "habilidade", "ability",
    "poke-body", "poke-power", "pokebody", "pokepower",
    "artifact", "artefato", "creature", "criatura", "instant",
    "instantanea", "sorcery", "feitico", "enchantment",
    "encantamento", "land", "terreno",
    "planeswalker", "legendary", "lendario", "hp", "ps",
}
_PALAVRAS_CURTAS_OK = {
    "a", "an", "and", "da", "das", "de", "do", "dos", "e", "em", "in",
    "mr", "no", "o", "of", "on", "os", "the", "to", "um", "uma",
    # Sufixos de cartas Pokémon que fazem parte do nome.
    "ex", "gx", "v", "vmax", "vstar",
}
# Rótulos que o OCR lê colados antes do nome ("BÁSICO Mega ...",
# "Supporter Gladion's Final Battle", "Item Radar Tecnológico"):
# a categoria vem na mesma faixa, mas não faz parte do nome.
_PREFIXOS_ESTAGIO = {
    "basic", "basico", "stage", "estagio",
    "supporter", "apoiador", "trainer", "treinador",
    "item", "estadio", "stadium",
}
# Categorias de duas palavras ("Ferramenta Pokémon", "Pokémon Tool").
_PREFIXOS_DUPLAS = {
    ("ferramenta", "pokemon"), ("pokemon", "tool"),
    ("poke", "body"), ("poke", "power"),
}
# Categoria lida colada depois do nome ("... Final Battle Supporter").
_SUFIXOS_CATEGORIA = {
    "supporter", "apoiador", "trainer", "treinador",
    "item", "estadio", "stadium",
}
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
    # "BÁSICO Mega Darkrai ex": o estágio vem antes do nome, não é o
    # nome. Idem categoria de treinador colada antes/depois do nome.
    palavras = texto.split()
    while len(palavras) > 2 and (
            _normalizar(palavras[0]), _normalizar(palavras[1])
    ) in _PREFIXOS_DUPLAS:
        palavras = palavras[2:]
    while len(palavras) > 1 and _normalizar(palavras[0]) in _PREFIXOS_ESTAGIO:
        palavras = palavras[1:]
    while len(palavras) > 1 and _normalizar(palavras[-1]) in _SUFIXOS_CATEGORIA:
        palavras = palavras[:-1]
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
    # Ruído de arte/texto da carta pontuava como nome perfeito no
    # reteste do Mew ex: "ralusartcadg" fez 100, "lelétrans" 98,
    # "Vocépode Roy" e "SPokento" 97 — vencendo "Mew ex" (69) e
    # podendo parar a leitura antes das variantes boas. Nome
    # impresso vem em título/maiúsculas/sufixo; minúsculas de
    # conteúdo, frase colada e caixa misturada são penalizadas.
    junto = "".join(normalizadas)
    if "vocepode" in junto or normalizadas[0] in {
            "durante", "quando", "voce"}:
        pontos -= 55
    if sum(p in {"voce", "pode", "durante", "quando", "este", "esta",
                 "seu", "sua", "trocar", "banco", "turno"}
           for p in normalizadas) >= 2:
        pontos -= 45
    for palavra in palavras:
        letras_palavra = [c for c in palavra if c.isalpha()]
        if len(letras_palavra) >= 3 and letras_palavra[0].isupper() \
                and letras_palavra[1].isupper() \
                and any(c.islower() for c in letras_palavra[2:]):
            pontos -= 50  # "SPokento"
        if re.search(r"[a-zà-öø-ÿ][A-ZÀ-ÖØ-Þ]", palavra) and not re.match(
                r"(?:Mc|Mac)[A-Z]", palavra):
            pontos -= 35
    conteudo = [
        (original, normalizada)
        for original, normalizada in zip(palavras, normalizadas)
        if normalizada not in _PALAVRAS_CURTAS_OK
    ]
    tem_sufixo = any(p in {"ex", "gx", "v", "vmax", "vstar"}
                     for p in normalizadas)
    if conteudo and all(
            original == original.lower() for original, _ in conteudo) \
            and not tem_sufixo:
        # Não exclui de vez: fragmento útil ("gico") e nome que o
        # OCR baixou a caixa ("pikachu") ainda chegam ao catálogo,
        # que decide pelo casamento. Só não vencem nome em título
        # nem param a leitura cedo. Palavra longa colada da arte
        # ("ralusartcadg") cai abaixo do mínimo.
        pontos -= 24
        if len(palavras) == 1 and len(normalizadas[0]) >= 10:
            pontos -= 36
    elif not tem_sufixo:
        # "depa Darkrai EX": continua candidato pela correção no
        # catálogo, mas não vence leitura em título de verdade.
        pontos -= 16 * sum(
            1 for original, normalizada in conteudo
            if original == original.lower() and len(normalizada) >= 3
        )
    return max(0, min(100, round(pontos)))


def eh_fragmento_curto(nome):
    """Leitura de até 3 letras: sigla/fragmento, não nome confiável.

    Foto real do Mew ex 152/128 (01/01/2027): o OCR leu "TES" —
    três letras maiúsculas pontuam alto em ``pontuar_candidato``
    (proporção de letras perfeita, palavra única) e o fragmento
    preencheu o campo Nome da carta. Fragmento curto só vale se
    casar exatamente com carta real no catálogo (ex.: "Mew"), o
    que quem decide é a correção em ``src/correcao.py``; aqui ele
    apenas nunca vence uma leitura de verdade ("Mew ex" tem 5
    letras e não é fragmento).
    """
    letras = [c for c in _normalizar(nome) if c.isalpha()]
    return 0 < len(letras) <= 3


def _parece_nome(linha):
    return pontuar_candidato(linha) >= QUALIDADE_MINIMA


def _eh_ruido_caixa(linha):
    """Caixa de ruído: minúsculas de conteúdo/frase/caixa misturada.

    Vai para o fim da fila de candidatos (como o fragmento curto):
    pode até chegar ao catálogo, mas nunca vence nome em título
    como "Mew ex" — "lelétrans" pontuava 74 contra 69 dele.
    """
    palavras = limpar_linha(linha).split()
    if not palavras:
        return True
    normalizadas = [_normalizar(p) for p in palavras]
    if "vocepode" in "".join(normalizadas):
        return True
    if any(re.search(r"[a-zà-öø-ÿ][A-ZÀ-ÖØ-Þ]", p)
           and not re.match(r"(?:Mc|Mac)[A-Z]", p) for p in palavras):
        return True
    conteudo = [
        (original, normalizada)
        for original, normalizada in zip(palavras, normalizadas)
        if normalizada not in _PALAVRAS_CURTAS_OK
    ]
    tem_sufixo = any(p in {"ex", "gx", "v", "vmax", "vstar"}
                     for p in normalizadas)
    return bool(conteudo) and not tem_sufixo and all(
        original == original.lower() for original, _ in conteudo)


def _extrair_nome_sufixo_colado(linha):
    """Nome curto com sufixo colado no ruído ("aMewex jog" -> "Mew ex").

    Na foto da página do fichário com o Mew ex, variantes leram
    "aMewex" e "SseMewEx": o nome estava lá, enterrado em letras da
    arte/faixa. Extrai "Palavra + ex/gx/vmax/vstar" como candidato
    extra; o catálogo decide se é carta de verdade.
    """
    extras = []
    for achado in re.finditer(
            r"([A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ]{2,})"
            r"(ex|EX|Ex|gx|GX|Gx|vmax|VMAX|vstar|VSTAR)\b",
            str(linha or "")):
        nome = f"{achado.group(1)} {achado.group(2).lower()}"
        if nome not in extras:
            extras.append(nome)
    return extras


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
            for bruta in [linha] + _extrair_nome_sufixo_colado(linha):
                limpa = limpar_linha(bruta)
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
                        "nome": limpa, "qualidade": qualidade,
                        "ordem": ordem,
                    }
                    ordem += 1
    # Fragmento curto ("TES") e ruído de caixa ("lelétrans") vão
    # para o fim da fila mesmo pontuando alto: só viram nome se o
    # catálogo confirmar, nunca vencendo leitura em título
    # ("Mew ex").
    ordenados = sorted(
        por_chave.values(),
        key=lambda item: (
            eh_fragmento_curto(item["nome"]),
            _eh_ruido_caixa(item["nome"]),
            -item["qualidade"], item["ordem"],
        ),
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


def _codigo_set(texto):
    """Código do set na linha do rodapé ("DFT • EN" ou "DFT EN").

    Com separador, aceita qualquer caixa; sem separador, só código
    em maiúsculas seguido de idioma em maiúsculas — senão qualquer
    palavra do nome do artista antes de "en" vira código ("ONES",
    "ALLE" no teste de 100 cartas) e polui o voto.
    """
    texto = str(texto or "")
    m = re.search(
        r"\b([A-Za-z][A-Za-z0-9]{2,3})\s*[•·.\-]\s*"
        r"(EN|PT|ES|FR|DE|IT|JP|JA)\b", texto, flags=re.I,
    )
    if not m:
        m = re.search(
            r"\b([A-Z][A-Z0-9]{2,3})\s+(EN|PT|ES|FR|DE|IT|JP|JA)\b",
            texto,
        )
    return _codigo_plausivel(m.group(1)) if m else None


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
        # Número pode vir com letra: coletor de face dupla "123a",
        # galeria de treinador "TG12/TG30", promo "SVP 001". Separa a
        # parte numérica (p/ plausibilidade) e guarda o número inteiro.
        bruto = re.sub(r"\s+", "", str(numero or "")).upper()
        m_num = re.fullmatch(r"([A-Z]{0,3})([0-9]{1,4})([A-Z]?)", bruto)
        if not m_num:
            return
        prefixo, digitos_num, sufixo = m_num.groups()
        numero = (f"{prefixo}{digitos_num.lstrip('0') or '0'}"
                  f"{sufixo.lower()}")
        valor = int(digitos_num)
        total_bruto = str(total or "")
        m_total = re.fullmatch(
            r"([A-Z]{0,3})([0-9]{1,4})([A-Z]?)",
            re.sub(r"\s+", "", total_bruto).upper(),
        ) if total else None
        total = None
        if m_total:
            total = (f"{m_total.group(1)}"
                     f"{m_total.group(2).lstrip('0') or '0'}"
                     f"{m_total.group(3)}")
            if int(m_total.group(2)) == 0:
                total = None
        if valor == 0:
            return
        # Poder/resistência de Magic ("3/4") e fraqueza não são número
        # de coleção: total de coleção de verdade passa de 15. Sem
        # essa guarda, o recorte do canto direito do rodapé (cartas
        # antigas de Pokémon têm o número ali) inventava edição.
        if com_barra and total and not prefixo and valor <= 16 \
                and int(re.sub(r"\D", "", total) or 0) < 16:
            return
        # Total muito menor que o número é leitura torta do rodapé
        # dourado ("120/004" na foto real; o certo era 120/094).
        # Carta secreta passa do total, mas não por 30x: fica só o
        # número, que é o que identifica a edição. O bônus da barra
        # fica: "120/004" continua valendo muito mais que "1" solto.
        if total and valor > int(re.sub(r"\D", "", total) or 0) * 2:
            total = None
        # Total de colecao Pokemon nao passa de ~350; "120/0846" da
        # foto real dourada e leitura torta com digito a mais.
        if total and jogo_norm.startswith("pokemon") \
                and int(re.sub(r"\D", "", total) or 0) > 350:
            total = None
        # Pontuação da leitura: barra e 2-3 dígitos valem muito;
        # 1 dígito solto sem código é quase sempre ruído do rodapé
        # (fraqueza, ilustrador, símbolo) — foi o "1" que a nuvem
        # leu no lugar do 120. Só aceita 1 dígito com código do set
        # junto (coletor 1 de verdade vem acompanhado) ou com barra.
        digitos = len(digitos_num.lstrip("0") or "0")
        if com_barra:
            pontos = 55 + digitos * 10 + len(total_bruto) * 4
        elif digitos >= 3:
            pontos = 38
        elif digitos == 2:
            if jogo_norm == "magic" and not codigo and not prefixo:
                return
            pontos = 28
        elif codigo:
            pontos = 22
        else:
            return
        if codigo:
            pontos += 14
        if total:
            pontos += 8
        if prefixo or sufixo:
            pontos += 6  # formato específico ("TG12", "123a") é sinal forte
        # Consenso só pelo número: total e código lidos tortos de
        # jeitos diferentes ("120/094", "120/084", "CCE 120/000") são
        # leituras do MESMO número e votam juntas; total e código
        # finais saem pelo voto entre as leituras desse número.
        item = achados.setdefault(numero, {
            "numero": numero, "total": total, "codigo": codigo,
            "texto": texto, "consenso": 0, "pontos": 0, "codigos": {},
            "totais": {},
        })
        item["consenso"] += 1
        if codigo:
            item["codigos"][codigo] = item["codigos"].get(codigo, 0) + 1
        if total:
            item["totais"][total] = item["totais"].get(total, 0) + 1
        if pontos > item["pontos"]:
            item["pontos"] = pontos
            item["codigo"] = codigo
            item["texto"] = texto

    # Magic: set e coletor podem vir em linhas vizinhas, em qualquer
    # ordem — e até em variantes diferentes (uma lê o set, outra o
    # coletor). O código visto carrega entre textos; o voto final
    # descarta código de ruído lido uma vez só.
    codigo_visto = None
    for texto in lista:
        codigo_texto = _codigo_set(texto)
        if codigo_texto:
            codigo_visto = codigo_texto
        for linha in str(texto or "").splitlines():
            limpa = linha.strip()
            if not limpa:
                continue
            # NNN/NNN (Pokémon e Magic novo "0123/0456"), tolerando O
            # no lugar de 0 etc.; galeria/promo vem com letra colada
            # ("TG12/TG30", "GG45/GG70").
            for m in re.finditer(
                r"(?<![0-9A-Za-z])((?:TG|GG|SV|RC)?[0-9OQDlISB]{1,4}"
                r"[abAB]?)\s*/\s*((?:TG|GG|SV|RC)?[0-9OQDlISB]{1,4})",
                limpa
            ):
                def _com_prefixo(token):
                    # Só a parte numérica passa pela conversão de
                    # confusões; o prefixo de galeria ("TG", "GG")
                    # fica como letra.
                    mp = re.fullmatch(
                        r"((?:TG|GG|SV|RC)?)([0-9OQDlISB]+)([A-Za-z]?)",
                        token, flags=re.I,
                    )
                    if not mp:
                        return token.upper()
                    return (mp.group(1).upper()
                            + _digitos_ocr(mp.group(2))
                            + mp.group(3).lower())

                numero = _com_prefixo(m.group(1))
                total = _com_prefixo(m.group(2))
                if not (re.search(r"\d", numero) and re.search(r"\d", total)):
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
                registrar(numero, total, codigo or codigo_visto,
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
                # Galeria/promo sem barra lida ("TG12", "GG45"): o
                # prefixo de letras é formato específico, não ruído.
                for m in re.finditer(
                        r"\b(TG|GG|SV|RC)([0-9]{1,3})\b", limpa):
                    registrar(m.group(1) + m.group(2), None, None,
                              m.group(0))
            if jogo_norm == "magic":
                # "M21 • EN" na mesma linha ou "270/274" já tratado acima;
                # número do coletor sozinho (3-4 dígitos) + set na linha.
                codigo_set = _codigo_set(limpa)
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
                # Raridade separada por espaço ("R 0698") e coletor de
                # face dupla/transform com letra final ("123a"/"123b",
                # split também): sem a letra, a edição exata erra a face.
                for m in re.finditer(r"\b[CURM]\s+(0[0-9]{3})\b", limpa):
                    registrar(m.group(1), None, codigo_visto, m.group(1))
                for m in re.finditer(
                        r"(?<![0-9A-Za-z/])([0-9]{1,4})([abAB])(?![0-9A-Za-z/])",
                        limpa):
                    registrar(m.group(1) + m.group(2).lower(), None,
                              codigo_visto, m.group(0))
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
    melhor["leituras_numero"] = melhor["consenso"]
    # Total e código pelo voto: o total que mais variantes leram
    # ("120/094" x3, "120/084" x1) vence a leitura isolada torta.
    if melhor.get("totais"):
        melhor["total"] = max(
            melhor["totais"].items(), key=lambda par: par[1]
        )[0]
    if melhor.get("codigos"):
        # Voto; em empate, código de 3 letras (formato comum do set
        # de Magic e da coleção de Pokémon) vence ruído de 4-5.
        melhor["codigo"] = max(
            melhor["codigos"].items(),
            key=lambda par: (par[1], len(par[0]) == 3, -len(par[0])),
        )[0]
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
    # Número solto digitado à mão ("120", "123a", "TG12").
    m = re.fullmatch(
        r"([A-Za-z][A-Za-z0-9]{1,5})?\s*([A-Za-z]{0,3}[0-9]{1,4}[A-Za-z]?)",
        texto,
    )
    if m and re.search(r"\d", m.group(2)):
        bruto = m.group(2).upper()
        mp = re.fullmatch(r"([A-Z]{0,3})([0-9]{1,4})([A-Z]?)", bruto)
        numero = (f"{mp.group(1)}{mp.group(2).lstrip('0') or '0'}"
                  f"{mp.group(3).lower()}") if mp else bruto
        # "TG12" digitado sozinho: o TG é parte do número, não código.
        codigo = _codigo_plausivel(m.group(1)) if m.group(1) else None
        if codigo and mp and mp.group(1):
            codigo = None
        return {"numero": numero, "total": None, "codigo": codigo}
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


def _realce_texto(canal):
    """Top-hat/black-hat: isola traço de letra sobre arte texturizada.

    Em full-art/dourada o fundo varia mais que a letra; a morfologia
    (abertura/fechamento com núcleo maior que o traço) apaga o fundo
    lento e sobra o texto, claro (top-hat) ou escuro (black-hat).
    Devolve [(rótulo, imagem)] já invertidos p/ texto escuro no branco.
    """
    import cv2

    nucleo = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
    topo = cv2.morphologyEx(canal, cv2.MORPH_TOPHAT, nucleo)
    fundo = cv2.morphologyEx(canal, cv2.MORPH_BLACKHAT, nucleo)
    saida = []
    for rotulo, realce in (("top-hat", topo), ("black-hat", fundo)):
        normalizado = cv2.normalize(realce, None, 0, 255, cv2.NORM_MINMAX)
        saida.append((rotulo, 255 - normalizado))
    return saida


def _com_borda(imagem_cinza):
    import cv2

    return cv2.copyMakeBorder(
        imagem_cinza, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255
    )


def _sem_reflexo(bgr):
    """Apaga o brilho do sleeve/holográfico antes do OCR.

    Reflexo é área quase branca e sem cor (V alto, S baixo no HSV):
    mascara esses pixels e preenche com o entorno (inpaint), para a
    letra voltar a ter contraste. Carta branca de verdade (máscara
    em quase tudo) volta sem mexer — inpaint ali destruiria o texto.
    """
    import cv2
    import numpy as np

    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    mascara = cv2.inRange(
        hsv, np.array([0, 0, 238]), np.array([180, 42, 255])
    )
    proporcao = float((mascara > 0).mean()) if mascara.size else 0.0
    if proporcao < 0.005 or proporcao > 0.45:
        return bgr
    mascara = cv2.dilate(mascara, np.ones((3, 3), np.uint8), iterations=1)
    return cv2.inpaint(bgr, mascara, 3, cv2.INPAINT_TELEA)


def _variantes_carta_endireitada(carta_pil, jogo=None):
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
        # Magic: nome colado à esquerda (x~0,06); recorte começando
        # em 0,18 comia a primeira palavra ("of Keral Keep" sem o
        # Abbot, teste de 100 cartas). Pokémon: estágio à esquerda,
        # nome começa mais para o meio.
        x_nome = 0.04 if _normalizar(jogo) == "magic" else 0.18
        apertados = [
            ("carta apertado", x_nome, 0.72, 0.03, 0.105),
            ("carta apertado largo", x_nome + 0.02, 0.76, 0.03, 0.105),
            ("carta apertado baixo", x_nome, 0.72, 0.035, 0.10),
        ]
        if _normalizar(jogo).startswith("pokemon"):
            # Nome curto em arte especial ("Mew ex"): o recorte até
            # 0,72 traz arte/PS junto e o OCR lê o fundo. Recorte
            # curto, só na região onde o nome curto mora, dá uma
            # variante limpa sem tirar os recortes que já acertam
            # Mega Darkrai ex, Radar Tecnológico e Gladion.
            apertados.extend([
                ("carta nome curto", 0.20, 0.56, 0.03, 0.105),
                ("carta nome curto largo", 0.18, 0.62, 0.035, 0.10),
            ])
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
            if rotulo == "carta apertado":
                # Full-art/dourada: canal B (azul-amarelo do LAB)
                # separa letra dourada de fundo dourado, e o realce
                # morfológico apaga a arte atrás do nome.
                hsv = cv2.cvtColor(recorte, cv2.COLOR_BGR2HSV)
                # Sleeve com reflexo apaga o começo do nome ("gico"
                # de "Radar Tecnológico"): variante sem o brilho.
                sem_brilho = cv2.cvtColor(
                    _sem_reflexo(recorte), cv2.COLOR_BGR2LAB
                )
                extras = [("sem reflexo L CLAHE",
                           clahe.apply(sem_brilho[:, :, 0])),
                          ("B CLAHE", clahe.apply(lab[:, :, 2])),
                          ("S CLAHE", clahe.apply(hsv[:, :, 1]))]
                extras += _realce_texto(lab[:, :, 0])
                for nome_canal, canal in extras:
                    variantes.append((
                        _redimensionar(Image.fromarray(_com_borda(canal))),
                        (7, 6), f"{rotulo} {nome_canal}",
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

def _variantes_nome_especiais(carta_pil, jogo=None):
    """Layouts que fogem da faixa de nome comum (2ª fase do OCR).

    Só rodam quando a leitura comum não convence, para não poluir os
    candidatos nem gastar tempo na carta normal:
    - split/battle/flip: nome na lateral ou de cabeça para baixo —
      gira a carta 90°/180° e lê a faixa do topo da carta girada;
    - saga/frame antigo: nome menor, colado à esquerda, sem custo
      de mana à direita no recorte;
    - metades esquerda/direita: cada metade de uma split tem o seu
      nome; transform/modal também ganha com recorte sem o símbolo;
    - nome embaixo: full-art de treinador e algumas borderless
      trazem o nome perto do rodapé, não no topo.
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
        clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
        variantes = []

        def adicionar(rotulo, recorte, psms=(7,)):
            if recorte.size == 0:
                return
            lab = cv2.cvtColor(recorte, cv2.COLOR_BGR2LAB)
            for nome_canal, canal in (
                    ("L CLAHE", clahe.apply(lab[:, :, 0])),
                    ("cinza", cv2.cvtColor(recorte, cv2.COLOR_BGR2GRAY))):
                _limiar, otsu = cv2.threshold(
                    clahe.apply(canal), 0, 255,
                    cv2.THRESH_BINARY + cv2.THRESH_OTSU,
                )
                variantes.append((
                    _redimensionar(Image.fromarray(_com_borda(otsu))),
                    psms, f"{rotulo} {nome_canal} Otsu",
                ))
            for nome_canal, canal in _realce_texto(lab[:, :, 0])[:1]:
                variantes.append((
                    _redimensionar(Image.fromarray(_com_borda(canal))),
                    psms, f"{rotulo} {nome_canal}",
                ))

        # Giradas: split/battle são paisagem; flip tem a metade de
        # baixo invertida. Na carta girada o nome volta ao topo.
        # Pokémon não tem esses layouts: pula giradas/metades.
        giros = () if _normalizar(jogo).startswith("pokemon") else (
            ("carta girada 90", cv2.ROTATE_90_CLOCKWISE),
            ("carta girada -90", cv2.ROTATE_90_COUNTERCLOCKWISE),
            ("carta girada 180", cv2.ROTATE_180),
        )
        for rotulo, giro in giros:
            girada = cv2.rotate(bgr, giro)
            alt_g, larg_g = girada.shape[:2]
            adicionar(
                rotulo,
                girada[int(alt_g * 0.02):int(alt_g * 0.14),
                       int(larg_g * 0.03):int(larg_g * 0.97)],
            )
        # Nome menor à esquerda (saga, frame antigo 1997, transform).
        adicionar(
            "carta nome esquerda",
            bgr[int(altura * 0.025):int(altura * 0.095),
                int(largura * 0.04):int(largura * 0.72)],
        )
        # Metades: nome de cada metade de split / face sem símbolo.
        if not _normalizar(jogo).startswith("pokemon"):
            adicionar(
                "carta metade esquerda",
                bgr[int(altura * 0.02):int(altura * 0.11),
                    int(largura * 0.03):int(largura * 0.52)],
            )
            adicionar(
                "carta metade direita",
                bgr[int(altura * 0.02):int(altura * 0.11),
                    int(largura * 0.50):int(largura * 0.97)],
            )
        # Nome perto do rodapé (full-art de treinador/borderless).
        adicionar(
            "carta nome embaixo",
            bgr[int(altura * 0.845):int(altura * 0.93),
                int(largura * 0.05):int(largura * 0.95)],
            psms=(7, 6),
        )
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
                # Linha do set sozinha ("DFT • EN"), ampliada: no
                # recorte com as duas linhas o código de 3 letras
                # lia torto ("SEH", "VLA") e a edição exata se perdia
                # mesmo com o coletor certo (teste de 100 cartas).
                ("rodape magic set", 0.00, 0.34, 0.95, 0.99),
                ("rodape magic", 0.00, 0.48, 0.90, 0.995),
                # Frame antigo/full-art: coletor pode estar mais
                # acima ou espalhado na faixa inteira do rodapé.
                ("rodape magic faixa", 0.00, 1.00, 0.925, 0.995),
                ("rodape magic alto", 0.00, 0.55, 0.875, 0.99),
            ]
        else:
            # Apertados primeiro e bem embaixo: na carta endireitada
            # o "120/094" fica em y~0,94-0,98 — recorte terminando em
            # 0,95 cortava o número e sobrava só ruído ("1", "27").
            # Carta antiga (até ~XY) traz o número no canto inferior
            # DIREITO; a faixa inteira cobre os dois lados e o
            # consenso decide. A guarda anti poder/resistência no
            # parser impede o canto direito de inventar número.
            recortes = [
                ("rodape pokemon apertado", 0.05, 0.38, 0.925, 0.985),
                ("rodape pokemon numero", 0.03, 0.45, 0.90, 0.99),
                ("rodape pokemon direita", 0.55, 0.99, 0.90, 0.99),
                ("rodape pokemon faixa", 0.00, 1.00, 0.925, 0.995),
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
                        (7,) if "faixa" not in rotulo else (6,),
                        f"{rotulo} {nome_canal} Otsu"
                        + (" invertido" if inverter else ""),
                    ))
                variantes.append((
                    _redimensionar(Image.fromarray(equalizado),
                                   alvo=1400, escala_maxima=4.0),
                    (7,) if "faixa" not in rotulo else (6,),
                    f"{rotulo} {nome_canal} CLAHE",
                ))
            # Extras por recorte: saturação e realce morfológico
            # separam número dourado/holográfico do fundo; adaptativo
            # aguenta brilho desigual. PSM 11 (texto esparso) na faixa
            # inteira acha o número sem depender da linha inteira.
            if not rotulo.endswith(("apertado", "direita", "set")):
                continue  # extras só nos recortes focados (custo)
            hsv = cv2.cvtColor(recorte, cv2.COLOR_BGR2HSV)
            psms_extra = (11,) if rotulo.endswith("faixa") else (6,)
            extras = [("S CLAHE", clahe.apply(hsv[:, :, 1])),
                      ("B CLAHE", clahe.apply(lab[:, :, 2]))]
            extras += _realce_texto(lab[:, :, 0])
            adaptativo = cv2.adaptiveThreshold(
                clahe.apply(lab[:, :, 0]), 255,
                cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 10,
            )
            extras.append(("adaptativo", adaptativo))
            for nome_canal, canal in extras:
                variantes.append((
                    _redimensionar(
                        Image.fromarray(_com_borda(canal)),
                        alvo=1400, escala_maxima=4.0),
                    psms_extra, f"{rotulo} {nome_canal}",
                ))
        # Magic paisagem (battle/split): o coletor fica no rodapé da
        # carta girada, que na foto em pé é a lateral. Gira e recorta
        # o canto inferior esquerdo das duas orientações.
        if _normalizar(jogo) == "magic":
            for rotulo, giro in (
                    ("rodape magic girado 90", cv2.ROTATE_90_CLOCKWISE),
                    ("rodape magic girado -90",
                     cv2.ROTATE_90_COUNTERCLOCKWISE)):
                girada = cv2.rotate(bgr, giro)
                alt_g, larg_g = girada.shape[:2]
                recorte = girada[int(alt_g * 0.90):int(alt_g * 0.995),
                                 0:int(larg_g * 0.45)]
                lab = cv2.cvtColor(recorte, cv2.COLOR_BGR2LAB)
                equalizado = clahe.apply(lab[:, :, 0])
                for inverter in (True, False):
                    tipo = (cv2.THRESH_BINARY_INV if inverter
                            else cv2.THRESH_BINARY)
                    _limiar, binarizado = cv2.threshold(
                        equalizado, 0, 255, tipo + cv2.THRESH_OTSU
                    )
                    variantes.append((
                        _redimensionar(
                            Image.fromarray(_com_borda(binarizado)),
                            alvo=1400, escala_maxima=4.0),
                        (6,),
                        f"{rotulo} L Otsu"
                        + (" invertido" if inverter else ""),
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
    variantes_especiais = []
    variantes_rodape = []
    carta = detectar_carta(imagem)
    if carta is not None:
        variantes_carta = _variantes_carta_endireitada(carta, jogo)
        variantes_especiais = _variantes_nome_especiais(carta, jogo)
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
    # Fases do nome: carta endireitada (leitura mais confiável),
    # layouts especiais (split/battle/saga/full-art) e recortes da
    # foto como reserva. Fase seguinte só roda se a anterior não
    # convenceu — carta comum não paga o custo nem o ruído das demais.
    if variantes_carta:
        fases = [variantes_carta, variantes_especiais, variantes]
    else:
        fases = [variantes]
    return fases, variantes_rodape


def _preparar_variantes(conteudo, jogo=None):
    """Só as variantes do nome (compatível com testes/chamadas antigas)."""
    fases, _rodape = _preparar_tudo(conteudo, jogo)
    return [variante for fase in fases for variante in fase]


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
        fases, variantes_rodape = _preparar_tudo(conteudo, jogo)
    except Exception:
        resultado["mensagem"] = (
            "Não consegui abrir essa foto. Tente outra ou digite o nome."
        )
        return resultado

    idiomas = _idiomas(jogo)
    textos = []

    def _qualidade_atual():
        candidatos = candidatos_nome(textos, limite=1)
        if not candidatos or eh_fragmento_curto(candidatos[0]) \
                or _eh_ruido_caixa(candidatos[0]):
            # Só fragmento curto ("TES") ou ruído de caixa
            # ("ralusartcadg") até aqui: leitura ainda não convence
            # — segue para as outras variantes/idiomas em vez de
            # parar cedo com lixo pontuando alto.
            return 0
        return pontuar_candidato(candidatos[0])

    def rodar(idioma, so_primeira_fase=False):
        for indice_fase, variantes in enumerate(fases):
            if so_primeira_fase and indice_fase >= 1:
                continue
            # Fase seguinte só se a leitura ainda não convence:
            # layouts especiais e recortes da foto são reserva para
            # split/battle/saga/full-art e detecção torta, não custo
            # fixo de toda foto.
            if indice_fase == 1 and _qualidade_atual() >= 85:
                continue
            if indice_fase >= 2 and _qualidade_atual() >= 85:
                continue
            for imagem, psms, _rotulo in variantes:
                for psm in psms:
                    try:
                        texto = pytesseract.image_to_string(
                            imagem, lang=idioma,
                            config=f"--oem 3 --psm {psm} "
                                   "-c preserve_interword_spaces=1",
                        )
                    except Exception:
                        return False  # idioma indisponível: próximo
                    if texto.strip():
                        textos.append(texto.strip())
                # Parada só com consenso de verdade: o mesmo nome
                # lido 3+ vezes. Qualidade sozinha não basta — palavra
                # única torta ("fivticung" p/ Lickitung) pontua 98 e
                # parava a leitura antes das variantes que acertavam
                # (regressão medida no teste de 100 cartas).
                if _qualidade_atual() >= 80 and len(textos) >= 3:
                    topo = candidatos_nome(textos, limite=1)[0]
                    repeticoes = sum(
                        1 for texto in textos
                        if _normalizar(topo) in _normalizar(texto)
                    )
                    if repeticoes >= 3:
                        break
        return True

    funcionou = False
    for indice_idioma, idioma in enumerate(idiomas):
        funcionou = rodar(idioma, so_primeira_fase=indice_idioma > 0)
        if funcionou and _qualidade_atual() > 0:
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
                           "abcdefghijklmnopqrstuvwxyz•·",
                )
            except Exception:
                texto_rodape = ""
            if texto_rodape.strip():
                textos_rodape.append(texto_rodape.strip())
        # Só para cedo com leitura forte e repetida. Parar no
        # primeiro número qualquer foi o que deixou um "1" de ruído
        # vencer o 120 na nuvem: variantes seguintes leem melhor.
        melhor_rodape = _melhor_numero_colecao(textos_rodape, jogo)
        if melhor_rodape:
            pontos = melhor_rodape["pontos"]
            leituras = melhor_rodape.get("leituras_numero", 0)
            # Barra repetida (Pokémon) ou coletor+código repetido
            # (Magic, teto de pontos menor) já decidem; consenso
            # largo também para, mesmo sem código.
            if (pontos >= 80 and leituras >= 3) \
                    or (pontos >= 50 and leituras >= 5) \
                    or (pontos >= 38 and leituras >= 9):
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
