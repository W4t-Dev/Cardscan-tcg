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


def _tokens_distintivos(texto):
    return {
        palavra for palavra in normalizar(texto).split()
        if len(palavra) >= 4
    }


def _evidencia_sugestao(candidato, oficial):
    """Evidência mínima para sugerir uma carta, não só parecença solta.

    Reteste real do Mew ex (01/01/2027): leituras de arte/texto como
    "lelétrans" e "Vocépode Roy" geravam Meltan/Eelektross/Heatran/
    Roy/Good Rod com similaridade 0,60–0,67. Isso é ruído casando por
    acaso com um catálogo enorme. Sugestão clicável precisa de
    casamento exato, similaridade alta, fragmento de verdade
    ("gico" dentro de "Tecnológico") ou palavra distintiva em comum
    com similaridade razoável ("Icher Ghoul" -> "Sepulcher Ghoul").
    """
    if normalizar(candidato) == normalizar(oficial):
        return True
    if "//" in str(oficial or "") and any(
            normalizar(candidato) == normalizar(face)
            for face in str(oficial).split("//")):
        return True
    qualidade = similaridade(candidato, oficial)
    if qualidade >= 0.72:
        return True
    if _pontos_fragmento(candidato, oficial) >= 0.62:
        return True
    tokens_candidato = set(normalizar(candidato).split())
    tokens_oficial = set(normalizar(oficial).split())
    if tokens_oficial and tokens_oficial <= tokens_candidato and \
            _tokens_distintivos(oficial):
        return True
    return bool(
        _tokens_distintivos(candidato) & _tokens_distintivos(oficial)
    ) and qualidade >= 0.65


def ordenar_sugestoes(candidatos, nomes_oficiais, limite=5, minimo=0.52):
    """Nomes oficiais mais parecidos com qualquer candidato, melhores antes.

    Os candidatos já vêm ordenados por qualidade/consenso do OCR. Se
    dois nomes oficiais casam exatamente com candidatos diferentes, o
    do candidato mais bem colocado vence: no teste com 100 cartas, a
    leitura principal era "The Revelations of Ezio" e uma variante
    posterior lia só "rat"; sem isso, "Rat" empatava em 1.0 e ganhava
    no desempate alfabético. Parecença fraca sem evidência (ver
    ``_evidencia_sugestao``) não vira sugestão aleatória.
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
        if not any(_evidencia_sugestao(candidato, nome)
                   for candidato in candidatos):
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


_CONECTORES_NOME = {
    "a", "an", "and", "da", "das", "de", "do", "dos", "e", "em", "in",
    "no", "o", "of", "on", "os", "the", "to", "um", "uma",
}
_SUFIXOS_NOME = {"ex", "gx", "v", "vmax", "vstar", "break", "prime"}
# Começo/pedaço de frase do texto da carta, não nome. "Vocépode Roy"
# veio do texto do Mew ex ("Você pode trocar este Pokémon...").
_PALAVRAS_TEXTO_CARTA = {
    "voce", "pode", "durante", "quando", "este", "esta", "esse",
    "essa", "seu", "sua", "seus", "suas", "trocar", "banco",
    "turno", "ataque", "ataques", "habilidade",
}


def _palavras_originais(nome):
    return [
        palavra.strip(".,;:!?()[]{}\"'“”‘’")
        for palavra in str(nome or "").split()
        if any(c.isalpha() for c in palavra)
    ]


def parece_ruido_nome(nome):
    """Leitura com cara de arte/texto da carta, não de nome.

    Casos reais do Mew ex: "ralusartcadg" (palavra longa toda em
    minúsculas), "lelétrans", "Vocépode Roy" (frase colada) e
    "SPokento" (caixa misturada). Nome impresso vem em título,
    maiúsculas ou com sufixo conhecido ("Mew ex"); leitura toda em
    minúsculas só se salva casando com o catálogo.
    """
    palavras = _palavras_originais(nome)
    if not palavras:
        return True
    normalizadas = [normalizar(p) for p in palavras]
    junto = "".join(normalizadas)
    if "vocepode" in junto or "vocêpode" in str(nome).lower():
        return True
    if len(palavras) >= 2 and sum(
            p in _PALAVRAS_TEXTO_CARTA for p in normalizadas) >= 2:
        return True
    if normalizadas[0] in {"durante", "quando", "voce"}:
        return True
    for palavra in palavras:
        letras = [c for c in palavra if c.isalpha()]
        if len(letras) >= 3 and letras[0].isupper() \
                and letras[1].isupper() and any(c.islower() for c in letras[2:]):
            return True  # "SPokento": duas maiúsculas e depois minúsculas
        # Maiúscula no meio sem ser Mc/Mac/apóstrofo: caixa de ruído.
        if re.search(r"[a-zà-öø-ÿ][A-ZÀ-ÖØ-Þ]", palavra) and not re.match(
                r"(?:Mc|Mac)[A-Z]", palavra):
            return True
    conteudo = [
        (original, normalizada)
        for original, normalizada in zip(palavras, normalizadas)
        if normalizada not in _CONECTORES_NOME
        and normalizada not in _SUFIXOS_NOME
    ]
    if not conteudo:
        return True
    # Sufixo conhecido salva nome curto ("mew ex"); sem ele, conteúdo
    # todo em minúsculas é leitura de texto/arte até prova do catálogo.
    tem_sufixo = any(p in _SUFIXOS_NOME for p in normalizadas)
    if all(original == original.lower() for original, _ in conteudo) \
            and not tem_sufixo:
        return True
    # Palavra de conteúdo em minúsculas no meio de nome em título
    # ("depa Darkrai EX") só vale com similaridade alta no catálogo.
    if any(original == original.lower() and len(normalizada) >= 3
           for original, normalizada in conteudo) and not tem_sufixo:
        return True
    letras = [c for c in normalizar(nome) if c.isalpha()]
    if letras:
        vogais = sum(c in "aeiou" for c in letras)
        if vogais / len(letras) < 0.16 or vogais / len(letras) > 0.78:
            return True
    if re.search(r"[^aeiou\s]{5,}", normalizar(nome)):
        return True
    return False


def estrutura_plausivel_nome(nome):
    """Estrutura de nome impresso: título/maiúsculas/sufixo conhecido."""
    if parece_ruido_nome(nome):
        return False
    palavras = _palavras_originais(nome)
    if not 1 <= len(palavras) <= 6:
        return False
    for palavra in palavras:
        normalizada = normalizar(palavra)
        if normalizada in _CONECTORES_NOME or normalizada in _SUFIXOS_NOME:
            continue
        letras = [c for c in palavra if c.isalpha()]
        if not letras:
            continue
        if len(letras) == 1 and letras[0].isupper():
            continue
        if all(c.isupper() for c in letras):
            continue
        # Título, incluindo Gladion's, Ho-Oh, Mc/Mac e Mew.
        if letras[0].isupper() and all(
                c.islower() or (i > 0 and letras[i - 1] in "'-")
                for i, c in enumerate(letras[1:], start=1)):
            continue
        if re.match(r"(?:Mc|Mac)[A-Z][a-zà-öø-ÿ]+$", palavra):
            continue
        return False
    return any(len(normalizar(p)) >= 3 for p in palavras)


def filtrar_candidatos_confiaveis(candidatos, sugestoes):
    """Quem pode preencher o campo Nome da carta.

    Dois bugs reais do Mew ex 152/128 (01/01/2027): primeiro "TES"
    (fragmento curto), depois "ralusartcadg" (leitura longa da
    arte/texto) preencheram o campo, com sugestões aleatórias.
    Regra agora é por evidência: casamento exato ou similaridade
    alta com o catálogo sempre preenche; sem isso, só preenche
    estrutura plausível de nome e, quando o catálogo respondeu,
    com palavra conhecida/parecença razoável. Ruído não preenche:
    devolve [] e a interface deixa o campo vazio com aviso gentil
    e só sugestões com evidência de verdade.
    """
    sugestoes = [s for s in (sugestoes or []) if str(s).strip()]
    oficiais = {normalizar(s) for s in sugestoes}
    palavras_oficiais = set()
    for sugestao in sugestoes:
        palavras_oficiais.update(normalizar(sugestao).split())
    confiaveis = []
    for candidato in candidatos or []:
        if not any(c.isalpha() for c in normalizar(candidato)):
            continue
        exato = normalizar(candidato) in oficiais
        if eh_fragmento_curto(candidato):
            if exato:
                confiaveis.append(candidato)
            continue
        melhor = max(
            (similaridade(candidato, sugestao) for sugestao in sugestoes),
            default=0.0,
        )
        if exato or melhor >= 0.78:
            confiaveis.append(candidato)
            continue
        if not estrutura_plausivel_nome(candidato):
            continue
        if not sugestoes:
            # Catálogo indisponível: título/sufixo plausível ainda
            # ajuda quem fotografou, sem aceitar ruído em minúsculas.
            confiaveis.append(candidato)
            continue
        tem_evidencia = any(
            _evidencia_sugestao(candidato, sugestao)
            for sugestao in sugestoes
        )
        distintivas = _tokens_distintivos(candidato)
        palavras_conhecidas = bool(distintivas) and \
            distintivas <= palavras_oficiais
        if (melhor >= 0.68 and tem_evidencia) or \
                (palavras_conhecidas and melhor >= 0.60):
            confiaveis.append(candidato)
    return confiaveis
