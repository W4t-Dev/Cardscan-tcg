"""Adaptador de Magic: The Gathering — Scryfall, com fallback.

Fonte principal: API pública da Scryfall (https://scryfall.com/docs/api),
que traz imagem e preço de mercado.

Fallback: o filtro de tráfego da Scryfall pode responder HTTP 403 para IPs
compartilhados (ex.: Streamlit Cloud), mesmo com User-Agent e Accept
corretos — ver https://scryfall.com/docs/faqs/i-m-having-trouble-accessing-the-scryfall-api-or-i-m-blocked-17
Nesse caso (403/429 persistente, após os retries do cliente HTTP), buscamos
na API pública magicthegathering.io, que identifica a carta (nome, edição,
raridade, tipo, número, imagem), mas NÃO tem preço — preco_usd fica None e
a interface avisa. Nenhum preço é inventado.
"""
import re
import time

from src import correcao, http
from src.carta import Carta

BASE = "https://api.scryfall.com"
BASE_ALT = "https://api.magicthegathering.io/v1"
HEADERS = http.HEADERS

STATUS_FALLBACK = {403, 429}  # bloqueio/rate limit persistente da Scryfall
LIMITE_FALLBACK_DECK = 100    # teto de buscas individuais no fallback de deck

_CORES_ALT = {"White": "W", "Blue": "U", "Black": "B", "Red": "R", "Green": "G"}


# Status de imagem utilizáveis da Scryfall. "placeholder"/"missing" (comum em
# edições futuras ainda sem scan) apontam para imagem genérica/quebrada.
_STATUS_IMAGEM_OK = {"highres_scan", "lowres"}
_ORDEM_IMAGEM = ("normal", "large", "png", "small", "border_crop")


def _imagens_de_uris(uris: dict | None) -> list[str]:
    """URLs candidatas de um image_uris, na ordem normal/large/png/small..."""
    urls = []
    for chave in _ORDEM_IMAGEM:
        url = (uris or {}).get(chave)
        if url and isinstance(url, str) and url.startswith(("https://", "http://")):
            if url not in urls:
                urls.append(url)
    return urls


def _imagem_de_uris(uris: dict | None) -> str | None:
    urls = _imagens_de_uris(uris)
    return urls[0] if urls else None


def _imagens_validas(dados: dict) -> list[str]:
    """URLs candidatas utilizáveis da impressão ([] se placeholder/ausente).

    Inclui todos os tamanhos e, em cartas de duas faces, as faces seguintes:
    se o download de uma URL falhar, a interface tenta a próxima candidata.
    """
    status = dados.get("image_status")
    if status and status not in _STATUS_IMAGEM_OK:
        return []
    urls = _imagens_de_uris(dados.get("image_uris"))
    for face in dados.get("card_faces") or []:  # cartas de duas faces
        for url in _imagens_de_uris(face.get("image_uris")):
            if url not in urls:
                urls.append(url)
    return urls


def _imagem_valida(dados: dict) -> str | None:
    """URL de imagem utilizável da impressão, ou None se placeholder/ausente."""
    urls = _imagens_validas(dados)
    return urls[0] if urls else None


def _urls_endpoint_imagem(dados: dict) -> list[str]:
    """Endpoint de imagem da API Scryfall (reserva após cards.scryfall.io).

    O domínio de imagens pode responder 403 para IPs compartilhados da
    nuvem; o endpoint api.scryfall.com/cards/{id}?format=image é outra rota.
    Em impressão placeholder/missing ele devolveria a imagem genérica, então
    só entra quando o status é utilizável ou desconhecido.
    """
    status = dados.get("image_status")
    if status and status not in _STATUS_IMAGEM_OK:
        return []
    carta_id = dados.get("id")
    if not carta_id:
        return []
    return [
        f"{BASE}/cards/{carta_id}?format=image&version=normal",
        f"{BASE}/cards/{carta_id}?format=image&version=large",
    ]


def _urls_gatherer(dados: dict) -> list[str]:
    """URLs Gatherer/Wizards de uma carta da magicthegathering.io.

    Prefere a URL https montada do multiverseid; a imageUrl original (http)
    entra convertida para https como candidata seguinte.
    """
    urls = []
    multiverseid = dados.get("multiverseid")
    imagem = dados.get("imageUrl") or ""
    if not multiverseid and imagem:
        achado = re.search(r"multiverseid=(\d+)", imagem)
        multiverseid = achado.group(1) if achado else None
    if multiverseid:
        urls.append(
            "https://gatherer.wizards.com/Handlers/Image.ashx"
            f"?multiverseid={multiverseid}&type=card"
        )
    if imagem:
        if imagem.startswith("http://"):
            imagem = "https://" + imagem[len("http://"):]
        if imagem not in urls:
            urls.append(imagem)
    return urls


def buscar_imagens_gatherer_detalhado(nome: str):
    """URLs Gatherer + diagnóstico da consulta (para a tela de detalhes).

    Consulta a magicthegathering.io pelo nome, preferindo nome exato com
    imagem. Devolve (urls, info): info descreve HTTP/erro/quantidade de
    cartas e a URL montada, para sabermos a causa real se a imagem não
    aparecer no app publicado.
    """
    try:
        resposta = http.get(
            f"{BASE_ALT}/cards", params={"name": nome, "pageSize": 20}, timeout=15
        )
        if resposta.status_code != 200:
            return [], f"consulta Gatherer: HTTP {resposta.status_code}"
        cartas = resposta.json().get("cards", [])
    except Exception as erro:
        return [], f"consulta Gatherer: erro {type(erro).__name__}: {erro}"[:160]
    alvo = nome.strip().lower()
    ordenadas = sorted(
        cartas,
        key=lambda c: (
            0 if c.get("name", "").lower() == alvo else 1,
            0 if _urls_gatherer(c) else 1,
        ),
    )
    for carta in ordenadas:
        if carta.get("name", "").lower() == alvo:
            urls = _urls_gatherer(carta)
            if urls:
                return urls, (
                    f"consulta Gatherer: {len(cartas)} cartas, nome exato "
                    f"com imagem -> {urls[0]}"
                )
    for carta in ordenadas:
        urls = _urls_gatherer(carta)
        if urls:
            return urls, (
                f"consulta Gatherer: {len(cartas)} cartas, sem nome exato "
                f"com imagem; usando {carta.get('name')!r} -> {urls[0]}"
            )
    return [], f"consulta Gatherer: {len(cartas)} cartas, nenhuma com multiverseid/imageUrl"


def buscar_imagens_gatherer(nome: str) -> list[str]:
    """URLs Gatherer da carta (última reserva de imagem de Magic).

    Chamado só quando as URLs da Scryfall e o endpoint de imagem falham,
    para não gastar uma chamada extra em toda busca. Qualquer falha
    devolve []: a interface mostra o placeholder.
    """
    urls, _ = buscar_imagens_gatherer_detalhado(nome)
    return urls


def _buscar_imagens_alternativas(dados: dict) -> list[str]:
    """URLs de imagem de outras impressões da mesma carta (highres primeiro).

    Usado quando a impressão principal é futura/placeholder. Qualquer falha
    aqui devolve []: a carta continua válida, só sem imagem.
    """
    url = dados.get("prints_search_uri")
    params = None
    if not url and dados.get("oracle_id"):
        url = f"{BASE}/cards/search"
        params = {"q": f"oracleid:{dados['oracle_id']}", "unique": "prints"}
    if not url:
        return []
    candidatas: list[tuple[int, int, list[str]]] = []  # (prioridade, ordem, urls)
    ordem = 0
    try:
        for _ in range(2):  # no máximo 2 páginas de impressões
            resposta = http.get(url, params=params, timeout=10)
            if resposta.status_code != 200:
                break
            corpo = resposta.json()
            for impressao in corpo.get("data", []):
                urls = _imagens_validas(impressao)
                if urls:
                    prioridade = 0 if impressao.get("image_status") == "highres_scan" else 1
                    candidatas.append((prioridade, ordem, urls))
                    ordem += 1
            if candidatas and candidatas[0][0] == 0:
                break
            url, params = corpo.get("next_page"), None
            if not corpo.get("has_more") or not url:
                break
            time.sleep(0.1)  # respeita o rate limit de busca da Scryfall
    except Exception:
        return []
    candidatas.sort(key=lambda item: (item[0], item[1]))
    resultado: list[str] = []
    for _, _, urls in candidatas:
        for url_imagem in urls:
            if url_imagem not in resultado:
                resultado.append(url_imagem)
    return resultado


def _buscar_imagem_alternativa(dados: dict) -> str | None:
    urls = _buscar_imagens_alternativas(dados)
    return urls[0] if urls else None


def _para_carta(dados: dict, imagem_urls: list[str] | None = None) -> Carta:
    # imagem_urls explícitas (de outra impressão) têm prioridade; senão, as
    # candidatas da própria impressão, se utilizáveis.
    urls = list(imagem_urls if imagem_urls is not None else _imagens_validas(dados))
    # Reservas após cards.scryfall.io: endpoint de imagem da própria API.
    for url in _urls_endpoint_imagem(dados):
        if url not in urls:
            urls.append(url)
    imagem = urls[0] if urls else None

    preco = dados.get("prices", {}).get("usd")
    return Carta(
        nome=dados["name"],
        jogo="magic",
        edicao=dados.get("set_name", ""),
        raridade=dados.get("rarity", ""),
        imagem_url=imagem,
        imagem_urls=urls,
        preco_usd=float(preco) if preco else None,
        numero=dados.get("collector_number"),
        tipo=dados.get("type_line"),
        custo_mana=dados.get("cmc"),
        cores=dados.get("colors", []),
        legalidades=dados.get("legalities", {}),
        fonte="Scryfall",
    )


def _para_carta_alt(dados: dict) -> Carta:
    """Converte uma carta da magicthegathering.io (sem preço) p/ o modelo único."""
    urls_imagem = _urls_gatherer(dados)
    imagem = urls_imagem[0] if urls_imagem else None
    legalidades = {
        item.get("format", "").lower(): item.get("legality", "").lower()
        for item in dados.get("legalities", [])
        if item.get("format")
    }
    return Carta(
        nome=dados["name"],
        jogo="magic",
        edicao=dados.get("setName") or dados.get("set", ""),
        raridade=(dados.get("rarity") or "").lower(),
        imagem_url=imagem,
        imagem_urls=urls_imagem,
        preco_usd=None,  # a fonte alternativa não publica preços
        numero=str(dados["number"]) if dados.get("number") is not None else None,
        tipo=dados.get("type"),
        custo_mana=dados.get("cmc"),
        cores=[_CORES_ALT.get(cor, cor) for cor in dados.get("colors", [])],
        legalidades=legalidades,
        fonte="magicthegathering.io",
    )


def _buscar_alt(nome: str, numero=None, codigo=None) -> Carta | None:
    """Busca uma carta na magicthegathering.io, preferindo o nome exato.

    Com código do set e número do coletor, filtra pela edição exata;
    se o filtro não trouxer nada, repete só pelo nome.
    """
    params = {"name": nome, "pageSize": 20}
    if codigo:
        params["set"] = str(codigo).lower()
    if numero:
        params["number"] = str(numero)
    resposta = http.get(f"{BASE_ALT}/cards", params=params, timeout=15)
    if (codigo or numero) and resposta.status_code == 200 \
            and not resposta.json().get("cards"):
        resposta = http.get(
            f"{BASE_ALT}/cards",
            params={"name": nome, "pageSize": 20}, timeout=15,
        )
    resposta.raise_for_status()
    cartas = resposta.json().get("cards", [])
    if not cartas:
        return None
    alvo = nome.strip().lower()
    exatas = [c for c in cartas if c.get("name", "").lower() == alvo]
    if numero:
        com_numero = [
            c for c in (exatas or cartas)
            if str(c.get("number", "")).lstrip("0")
            == str(numero).lstrip("0")
        ]
        if com_numero:
            exatas = com_numero
    escolhida = exatas[0] if exatas else next(
        (c for c in cartas if c.get("name", "").lower().startswith(alvo)),
        cartas[0],
    )
    return _para_carta_alt(escolhida)


def sugerir_nomes(candidatos: list[str], limite: int = 5) -> list[str]:
    """Nomes oficiais próximos do que o OCR leu ("Você quis dizer...?").

    Usa o autocomplete da Scryfall com o nome lido e seus prefixos, mais a
    busca fuzzy pelo nome inteiro (que tolera letra trocada). Se a Scryfall
    bloquear (403/429), consulta a magicthegathering.io. Qualquer falha
    devolve o que já tiver sido encontrado — sugestão é ajuda, não erro.
    """
    candidatos = [c for c in (candidatos or []) if str(c).strip()][:3]
    if not candidatos:
        return []
    oficiais: list[str] = []
    bloqueado = False
    consultas: list[str] = []
    for candidato in candidatos:
        for consulta in correcao.consultas_candidato(candidato):
            if consulta not in consultas:
                consultas.append(consulta)
    for consulta in consultas[:8]:
        try:
            resposta = http.get(
                f"{BASE}/cards/autocomplete",
                params={"q": consulta, "include_extras": "false"},
                timeout=10,
            )
        except Exception:
            break
        if resposta.status_code in STATUS_FALLBACK:
            bloqueado = True
            break
        if resposta.status_code == 200:
            oficiais.extend(resposta.json().get("data", []))
        time.sleep(0.05)  # gentileza com o rate limit da Scryfall
    if not bloqueado:
        # Busca por palavra do nome: o autocomplete só devolve 20
        # nomes e corta a lista antes da carta certa ("Ghoul" não
        # trazia "Sepulcher Ghoul" para a leitura "Icher Ghoul",
        # teste aleatório). A busca name: traz todas com a palavra.
        palavras_busca = []
        for candidato in candidatos[:2]:
            palavras = [p for p in correcao.normalizar(candidato).split()
                        if len(p) >= 4]
            # Última palavra primeiro: é a que costuma sobreviver
            # quando o OCR come o começo do nome ("Icher Ghoul").
            for palavra in (palavras[-1:] + [max(palavras, key=len)]
                            if palavras else []):
                if palavra not in palavras_busca:
                    palavras_busca.append(palavra)
        # Fragmento do nome (foto com reflexo lê só o fim da palavra,
        # ex. "ghtning" de Lightning): name:palavra casa palavra
        # inteira; a regex name:/trecho/ casa o trecho dentro do nome.
        consultas_busca = [f"name:{p}" for p in palavras_busca[:3]]
        for palavra in palavras_busca[:2]:
            if len(palavra) >= 4:
                consultas_busca.append(f"name:/{re.escape(palavra)}/")
        for consulta_busca in consultas_busca:
            try:
                resposta = http.get(
                    f"{BASE}/cards/search",
                    params={"q": f"{consulta_busca} unique:cards"},
                    timeout=10,
                )
            except Exception:
                break
            if resposta.status_code in STATUS_FALLBACK:
                bloqueado = True
                break
            if resposta.status_code == 200:
                oficiais.extend(
                    carta.get("name", "")
                    for carta in resposta.json().get("data", [])
                )
            time.sleep(0.05)
    if not bloqueado:
        for candidato in candidatos:
            try:
                resposta = http.get(
                    f"{BASE}/cards/named", params={"fuzzy": candidato},
                    timeout=10,
                )
            except Exception:
                break
            if resposta.status_code in STATUS_FALLBACK:
                bloqueado = True
                break
            if resposta.status_code == 200 and resposta.json().get("name"):
                oficiais.append(resposta.json()["name"])
            time.sleep(0.05)
    if bloqueado:
        for consulta in consultas[:4]:
            try:
                resposta = http.get(
                    f"{BASE_ALT}/cards",
                    params={"name": consulta, "pageSize": 20},
                    timeout=15,
                )
            except Exception:
                break
            if resposta.status_code == 200:
                oficiais.extend(
                    carta.get("name", "")
                    for carta in resposta.json().get("cards", [])
                )
    return correcao.ordenar_sugestoes(candidatos, oficiais, limite=limite)


def _carta_da_impressao(dados: dict) -> Carta:
    if _imagem_valida(dados):
        return _para_carta(dados)
    # Impressão sem imagem utilizável (ex.: edição futura): mantém nome/preço
    # desta impressão, mas pega a imagem de outra impressão da mesma carta.
    return _para_carta(dados, imagem_urls=_buscar_imagens_alternativas(dados))


def buscar_carta(nome: str, numero=None, total=None, codigo=None) -> Carta | None:
    """Busca uma carta de Magic pelo nome e, se houver, pela edição.

    Com código do set + número do coletor (rodapé da carta), pede a
    impressão exata à Scryfall (/cards/{set}/{número}); só com número,
    busca impressões do nome com esse coletor. Se a edição não bater,
    cai para a busca pelo nome. Bloqueio 403/429 cai para a
    magicthegathering.io, também filtrando set/número quando houver.
    """
    # Edição exata é tentativa: qualquer falha nela cai para o nome,
    # nunca esconde uma carta que existe.
    try:
        if codigo and numero:
            resposta = http.get(
                f"{BASE}/cards/{str(codigo).lower()}/{numero}", timeout=10
            )
            if resposta.status_code == 200:
                dados = resposta.json()
                # Confere o nome: código lido errado não pode trocar a carta.
                if correcao.normalizar(dados.get("name")) == \
                        correcao.normalizar(nome):
                    return _carta_da_impressao(dados)
            elif resposta.status_code in STATUS_FALLBACK:
                carta_alt = _buscar_alt(nome, numero=numero, codigo=codigo)
                if carta_alt is not None:
                    return carta_alt
        elif numero:
            resposta = http.get(
                f"{BASE}/cards/search",
                params={"q": f'!"{nome}" cn:{numero}', "unique": "prints"},
                timeout=10,
            )
            if resposta.status_code == 200:
                impressoes = resposta.json().get("data", [])
                if impressoes:
                    return _carta_da_impressao(impressoes[0])
            elif resposta.status_code in STATUS_FALLBACK:
                carta_alt = _buscar_alt(nome, numero=numero, codigo=codigo)
                if carta_alt is not None:
                    return carta_alt
    except Exception:
        pass
    resposta = http.get(f"{BASE}/cards/named", params={"fuzzy": nome}, timeout=10)
    if resposta.status_code == 404:
        return None
    if resposta.status_code in STATUS_FALLBACK:
        return _buscar_alt(nome, numero=numero, codigo=codigo)
    resposta.raise_for_status()
    return _carta_da_impressao(resposta.json())


def _buscar_varias_alt(nomes: list[str]) -> dict[str, Carta]:
    """Fallback de deck: uma busca por carta na fonte alternativa (com teto)."""
    resultado: dict[str, Carta] = {}
    for nome in nomes[:LIMITE_FALLBACK_DECK]:
        try:
            carta = _buscar_alt(nome)
        except Exception:
            carta = None  # uma falha isolada não derruba a análise do deck
        if carta:
            resultado[nome] = carta
        time.sleep(0.1)  # gentileza com o rate limit da API alternativa
    return resultado


def buscar_varias(nomes: list[str]) -> dict[str, Carta]:
    """Busca várias cartas de uma vez (endpoint de coleção da Scryfall).

    Devolve um dicionário nome-buscado -> Carta, só com as encontradas.
    Se a Scryfall bloquear (403/429), usa a fonte alternativa carta a carta.
    """
    encontradas: dict[str, Carta] = {}
    # A Scryfall aceita até 75 identificadores por chamada.
    for i in range(0, len(nomes), 75):
        lote = nomes[i:i + 75]
        resposta = http.post(
            f"{BASE}/cards/collection",
            json={"identifiers": [{"name": n} for n in lote]},
            timeout=15,
        )
        time.sleep(0.1)  # respeita o rate limit da Scryfall entre lotes
        if resposta.status_code in STATUS_FALLBACK:
            return _buscar_varias_alt(nomes)
        resposta.raise_for_status()
        for dados in resposta.json().get("data", []):
            if _imagem_valida(dados):
                carta = _para_carta(dados)
            else:  # impressão placeholder: imagem de outra impressão
                carta = _para_carta(
                    dados, imagem_urls=_buscar_imagens_alternativas(dados)
                )
                time.sleep(0.1)  # rate limit de busca da Scryfall
            encontradas[carta.nome.lower()] = carta
    # Reindexa pelo nome que foi pedido (a API pode devolver nome levemente diferente).
    resultado = {}
    for nome in nomes:
        carta = encontradas.get(nome.lower())
        if carta is None:  # tenta casar pelo início do nome (cartas de duas faces)
            for chave, valor in encontradas.items():
                if chave.startswith(nome.lower()):
                    carta = valor
                    break
        if carta:
            resultado[nome] = carta
    return resultado
