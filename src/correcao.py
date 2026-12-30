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
    """Parecença 0–1 entre o nome lido e um nome oficial do catálogo."""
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
    return max(sequencia, tokens, prefixo) * (0.92 ** diferenca_palavras)


def consultas_candidato(candidato):
    """Consultas úteis ao catálogo a partir de um nome lido, sem repetir.

    Nome inteiro, começo do nome e prefixo da primeira palavra: se o OCR
    errou o fim, o começo ainda encontra a carta no autocomplete/busca.
    """
    texto = re.sub(r"\s+", " ", str(candidato or "")).strip()
    if not texto:
        return []
    palavras = texto.split()
    consultas = [texto]
    if len(palavras) > 2:
        consultas.append(" ".join(palavras[:2]))
    if len(palavras) > 1 and len(palavras[0]) >= 3:
        consultas.append(palavras[0])
    primeira = re.sub(r"[^A-Za-zÀ-ÖØ-öø-ÿ]", "", palavras[0])
    if len(primeira) >= 5:
        consultas.append(primeira[:4])
    resultado = []
    for consulta in consultas:
        if consulta and normalizar(consulta) not in map(normalizar, resultado):
            resultado.append(consulta)
    return resultado


def ordenar_sugestoes(candidatos, nomes_oficiais, limite=5, minimo=0.52):
    """Nomes oficiais mais parecidos com qualquer candidato, melhores antes."""
    pontuados = {}
    for nome in nomes_oficiais or []:
        nome = str(nome or "").strip()
        if not nome:
            continue
        qualidade = max(
            (similaridade(candidato, nome) for candidato in candidatos or []),
            default=0.0,
        )
        if qualidade < minimo:
            continue
        chave = normalizar(nome)
        if chave not in pontuados or qualidade > pontuados[chave][0]:
            pontuados[chave] = (qualidade, nome)
    ordenados = sorted(
        pontuados.values(), key=lambda item: (-item[0], item[1].lower())
    )
    return [nome for _qualidade, nome in ordenados[:limite]]
