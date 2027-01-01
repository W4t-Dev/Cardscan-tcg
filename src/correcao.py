"""Correção de nomes lidos por OCR contra o catálogo de cada jogo.

O OCR pode trocar uma letra ("Lightnng Bolt", "Pikachv"). Os adaptadores
consultam autocomplete/busca aproximada e usam estas funções puras para
ordenar os nomes oficiais mais parecidos com o que foi lido.
"""
import difflib
import re
import unicodedata


def normalizar(texto):
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFKD", str(texto or ""))
        if not unicodedata.combining(c)
    )
    return re.sub(r"[^a-z0-9]+", " ", sem_acento.lower()).strip()


def similaridade(lido, oficial):
    """Parecença 0–1 entre o nome lido e um nome oficial do catálogo.

    Carta split/transform tem nome composto ("Fire // Ice",
    "Delver of Secrets // Insectile Aberration"): a foto mostra uma
    face de cada vez, então a leitura de uma face só vale pelo nome
    inteiro — sem isso, "Fire" perdia para qualquer carta parecida.
    """
    if "//" in str(oficial or ""):
        faces = [face.strip() for face in str(oficial).split("//")]
        return max(
            [similaridade(lido, face) for face in faces if face]
            + [_similaridade_simples(lido, oficial)]
        )
    return _similaridade_simples(lido, oficial)


# Terminações genéricas demais para, sozinhas, apontarem uma carta:
# "ning"/"tion" casam com centenas de nomes. Fragmento curto com
# essas terminações só conta se for maior (cobertura de verdade).
_TERMINACOES_GENERICAS = (
    "ing", "tion", "sion", "ness", "ment", "able", "ible", "ally",
    "mente", "idade", "acao", "coes",
)


def _pontos_fragmento(lido, oficial):
    """Leitura que é pedaço de uma palavra do nome oficial.

    Foto pequena/com reflexo no sleeve leu só "gico" de "Radar
    Tecnológico": o começo da palavra se perdeu no brilho, mas o
    sufixo ainda identifica a carta. Fragmento de 4+ letras dentro
    de uma palavra oficial (sufixo vale mais que miolo) gera
    pontuação de sugestão, sem fingir leitura exata. Fragmento
    curto e genérico ("ning", "tion") não sugere lixo.
    """
    palavras_lidas = [p for p in normalizar(lido).split() if len(p) >= 4]
    palavras_oficiais = normalizar(oficial).split()
    if not palavras_lidas or not palavras_oficiais:
        return 0.0
    melhor_por_lida = []
    for lida in palavras_lidas:
        if not any(c in "aeiou" for c in lida):
            continue
        melhor = 0.0
        for oficial_palavra in palavras_oficiais:
            if lida == oficial_palavra or lida not in oficial_palavra:
                continue
            cobertura = len(lida) / len(oficial_palavra)
            if cobertura < 0.30:
                continue
            if len(lida) < 6 and lida.endswith(_TERMINACOES_GENERICAS):
                continue
            pontos = 0.58 + 0.30 * cobertura
            if oficial_palavra.endswith(lida):
                pontos += 0.04  # sufixo: o começo some no reflexo
            melhor = max(melhor, min(pontos, 0.88))
        if melhor:
            melhor_por_lida.append(melhor)
    if not melhor_por_lida:
        return 0.0
    # Todas as palavras lidas casando vale mais que uma só no meio
    # de leitura maior ("radar gico" > "xyz gico").
    proporcao = len(melhor_por_lida) / len(palavras_lidas)
    return max(melhor_por_lida) * (0.75 + 0.25 * proporcao)


def _similaridade_simples(lido, oficial):
    a, b = normalizar(lido), normalizar(oficial)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    sequencia = difflib.SequenceMatcher(None, a, b).ratio()
    palavras_a, palavras_b = set(a.split()), set(b.split())
    tokens = (
        2 * len(palavras_a & palavras_b) / (len(palavras_a) + len(palavras_b))
        if palavras_a and palavras_b else 0.0
    )
    prefixo = 0.0
    if b.startswith(a + " ") or a.startswith(b + " "):
        # "Mega Darkrai" lido sem o "ex": o nome oficial é o lido
        # mais um sufixo de carta. É quase exato e tem que vencer
        # nomes parecidos sem o prefixo inteiro ("Darkrai").
        resto = b[len(a):].strip() if b.startswith(a) else a[len(b):].strip()
        if resto in {"ex", "gx", "v", "vmax", "vstar", "break", "prime"}:
            prefixo = 0.97
        else:
            prefixo = min(len(a), len(b)) / max(len(a), len(b))
    elif b.startswith(a) or a.startswith(b):
        prefixo = min(len(a), len(b)) / max(len(a), len(b))
    # Palavra a mais no nome oficial ("Pikachu V" para leitura "Pikachv")
    # é sinal de outra carta: penaliza para o nome exato aproximado vencer.
    diferenca_palavras = abs(len(palavras_a) - len(palavras_b))
    if prefixo >= 0.97:
        return prefixo
    base = max(sequencia, tokens, prefixo, _pontos_fragmento(lido, oficial)) \
        * (0.92 ** diferenca_palavras)
    if palavras_b and palavras_b <= palavras_a and \
            any(len(palavra) >= 4 for palavra in palavras_b):
        # Nome oficial inteiro dentro da leitura, cercado de ruído
        # ("Kap Jolteon N07" para Jolteon): é a carta, mesmo com
        # palavras a mais. Sem isso, leitura curta errada de outra
        # variante ("foice" -> Froakie) vencia a leitura certa.
        base = max(base, 0.85)
    return base


def consultas_candidato(candidato):
    """Consultas úteis ao catálogo a partir de um nome lido, sem repetir.

    Nome inteiro, começo do nome e prefixo da primeira palavra: se o OCR
    errou o fim, o começo ainda encontra a carta no autocomplete/busca.
    """
    texto = re.sub(r"\s+", " ", str(candidato or "")).strip()
    if not texto:
        return []
    if "//" in texto:  # split lida inteira: consulta cada metade
        consultas = []
        for metade in texto.split("//"):
            consultas.extend(consultas_candidato(metade))
        return list(dict.fromkeys(consultas))
    palavras = texto.split()
    consultas = [texto]
    if len(palavras) > 2:
        consultas.append(" ".join(palavras[:2]))
    if len(palavras) > 1 and len(palavras[0]) >= 3:
        consultas.append(palavras[0])
    primeira = re.sub(r"[^A-Za-zÀ-ÖØ-öø-ÿ]", "", palavras[0])
    if len(primeira) >= 5:
        consultas.append(primeira[:4])
    # Cada palavra aproveitável sozinha: se o OCR errou o começo do
    # nome ("ignetic Web"), a palavra certa ("Web") ainda encontra a
    # carta no autocomplete, que casa por trecho.
    for palavra in palavras[1:]:
        limpa = re.sub(r"[^A-Za-zÀ-ÖØ-öø-ÿ]", "", palavra)
        if len(limpa) >= 3:
            consultas.append(limpa)
    resultado = []
    for consulta in consultas:
        if consulta and normalizar(consulta) not in map(normalizar, resultado):
            resultado.append(consulta)
    return resultado


def ordenar_sugestoes(candidatos, nomes_oficiais, limite=5, minimo=0.52):
    """Nomes oficiais mais parecidos com qualquer candidato, melhores antes.

    Os candidatos já vêm ordenados por qualidade/consenso do OCR. Se
    dois nomes oficiais casam exatamente com candidatos diferentes, o
    do candidato mais bem colocado vence: no teste com 100 cartas, a
    leitura principal era "The Revelations of Ezio" e uma variante
    posterior lia só "rat"; sem isso, "Rat" empatava em 1.0 e ganhava
    no desempate alfabético.
    """
    candidatos = list(candidatos or [])
    pontuados = {}
    for nome in nomes_oficiais or []:
        nome = str(nome or "").strip()
        if not nome:
            continue
        qualidade = max(
            (similaridade(candidato, nome) for candidato in candidatos),
            default=0.0,
        )
        if qualidade < minimo:
            continue
        exato_em = next(
            (i for i, candidato in enumerate(candidatos)
             if normalizar(candidato) == normalizar(nome)),
            len(candidatos),
        )
        chave = normalizar(nome)
        item = (qualidade, exato_em, nome)
        if chave not in pontuados or qualidade > pontuados[chave][0] or (
                qualidade == pontuados[chave][0]
                and exato_em < pontuados[chave][1]):
            pontuados[chave] = item
    ordenados = sorted(
        pontuados.values(),
        key=lambda item: (-item[0], item[1], item[2].lower()),
    )
    return [nome for _qualidade, _exato_em, nome in ordenados[:limite]]


def _forca_conjunto(candidatos, sugestoes):
    """(tem_exata, melhor_similaridade) de um conjunto de sugestões."""
    candidatos = list(candidatos or [])
    sugestoes = [s for s in (sugestoes or []) if str(s).strip()]
    if not candidatos or not sugestoes:
        return False, 0.0
    exata = any(
        normalizar(sugestao) == normalizar(candidato)
        for sugestao in sugestoes for candidato in candidatos
    )
    melhor = max(
        similaridade(candidato, sugestao)
        for sugestao in sugestoes for candidato in candidatos
    )
    return exata, melhor


def escolher_conjunto_sugestoes(candidatos, conjuntos):
    """Escolhe entre sugestões de jogos diferentes (foto real 01/01/2027).

    ``conjuntos`` vem em ordem de prioridade: o jogo do seletor
    primeiro. Fotografar Pokémon com o seletor em Magic gerava
    sugestões Magic fracas a partir da categoria lida ("Supporter"
    -> "Suppress", "Finale of...") e o app nunca tentava o outro
    jogo, onde "Gladion's Final Battle" casava exata. Regra: o
    outro jogo só vence com casamento exato que o selecionado não
    tem, ou similaridade claramente maior (margem de 0,15) — em
    empate/aperto, vale o jogo que a pessoa selecionou.
    """
    conjuntos = [list(c or []) for c in (conjuntos or [])]
    if not conjuntos:
        return []
    escolhido = conjuntos[0]
    exata_escolhido, forca_escolhido = _forca_conjunto(
        candidatos, escolhido)
    for conjunto in conjuntos[1:]:
        if not conjunto:
            continue
        exata, forca = _forca_conjunto(candidatos, conjunto)
        if (exata and not exata_escolhido) or \
                forca > forca_escolhido + 0.15:
            escolhido = conjunto
            exata_escolhido, forca_escolhido = exata, forca
    return escolhido


def promover_candidato_exato(candidatos, sugestoes):
    """Leitura alternativa que casa exata com carta real vira principal.

    Se a leitura principal já casa exata com alguma sugestão, a
    ordem do OCR fica. Se só uma alternativa casa ("Gladion's
    Final Battle" atrás de uma leitura genérica), ela sobe para a
    frente — é ela que preenche o campo e aparece como lida.
    """
    candidatos = list(candidatos or [])
    if len(candidatos) < 2 or not sugestoes:
        return candidatos
    oficiais = {normalizar(s) for s in sugestoes if str(s).strip()}
    if normalizar(candidatos[0]) in oficiais:
        return candidatos
    for indice, candidato in enumerate(candidatos[1:], start=1):
        if normalizar(candidato) in oficiais:
            return [candidato] + candidatos[:indice] + candidatos[indice + 1:]
    return candidatos


def eh_fragmento_curto(nome):
    """Até 3 letras no total: sigla/fragmento, não nome confiável.

    Mesma régua de ``ocr.eh_fragmento_curto`` (módulos independentes
    de propósito, p/ recarregamento na nuvem). "Mew ex" tem 5 letras
    e passa; "TES" e "Mew" têm 3 e só valem com casamento exato.
    """
    letras = [c for c in normalizar(nome) if c.isalpha()]
    return 0 < len(letras) <= 3


def filtrar_candidatos_confiaveis(candidatos, sugestoes):
    """Quem pode preencher o campo Nome da carta (bug "TES", 01/01/2027).

    Fotografar o Mew ex 152/128 preencheu o campo com "TES":
    fragmento curto pontua alto no OCR, mas não é nome. Regra:
    leitura completa sempre pode preencher; fragmento de até 3
    letras só pode se casar exatamente com carta real sugerida
    pelo catálogo ("Mew" sim, "TES" não). Se nada passar, devolve
    [] e a interface deixa o campo vazio com aviso gentil e as
    sugestões clicáveis, em vez de preencher com lixo.
    """
    oficiais = {normalizar(s) for s in (sugestoes or []) if str(s).strip()}
    return [
        candidato for candidato in (candidatos or [])
        if any(c.isalpha() for c in normalizar(candidato))
        and (not eh_fragmento_curto(candidato)
             or normalizar(candidato) in oficiais)
    ]
