"""Adaptador de Pokémon — API pública da TCGdex (gratuita, sem chave).

Documentação: https://tcgdex.dev
"""
import time

from src import correcao, http
from src.carta import Carta

BASE = "https://api.tcgdex.net/v2/pt-br"
# O catálogo pt-br da TCGdex é parcial (basicamente o TCG Pocket): cartas
# físicas recentes, como a Mega Darkrai ex, só existem no catálogo em
# inglês. Os nomes de Pokémon são os mesmos nos dois idiomas, então o
# inglês entra como reserva na busca e na correção do OCR.
BASE_EN = "https://api.tcgdex.net/v2/en"

_nomes_en_cache: list[str] | None = None
_nomes_pt_cache: list[str] | None = None


def _preco(dados: dict) -> float | None:
    try:
        return dados["pricing"]["tcgplayer"]["normal"]["marketPrice"]
    except (KeyError, TypeError):
        return None


def _detalhes(card_id: str, base: str = BASE) -> Carta | None:
    resposta = http.get(f"{base}/cards/{card_id}", timeout=10)
    if resposta.status_code == 404:
        return None
    resposta.raise_for_status()
    dados = resposta.json()
    imagem = dados.get("image")
    # Candidatas em ordem de preferência: se o download de uma falhar, a
    # interface tenta a próxima antes de mostrar o placeholder.
    candidatas = (
        [f"{imagem}/high.webp", f"{imagem}/low.webp",
         f"{imagem}/high.png", f"{imagem}/low.png"]
        if imagem else []
    )
    local_id = str(dados.get("localId", "")) or None
    oficial = (dados.get("set", {}).get("cardCount", {}) or {}).get("official")
    numero = (
        f"{local_id}/{str(oficial).zfill(3)}"
        if local_id and oficial else local_id
    )
    return Carta(
        nome=dados["name"],
        jogo="pokemon",
        edicao=dados.get("set", {}).get("name", ""),
        raridade=dados.get("rarity", ""),
        imagem_url=candidatas[0] if candidatas else None,
        imagem_urls=candidatas,
        preco_usd=_preco(dados),
        numero=numero,
        tipo=dados.get("category"),
        cores=dados.get("types", []),
    )


def _nomes_catalogo(base: str) -> list[str]:
    try:
        resposta = http.get(f"{base}/cards", timeout=20)
        if resposta.status_code != 200:
            return []
        nomes = {
            item["name"] for item in resposta.json() or []
            if isinstance(item, dict) and item.get("name")
        }
    except Exception:
        return []
    return sorted(nomes)


def _nomes_catalogo_en() -> list[str]:
    """Todos os nomes oficiais em inglês, uma vez por processo.

    São ~4,6 mil nomes únicos; comparar a leitura do OCR com a lista
    inteira acerta mesmo quando a leitura vem bem torta ("depa Darkrai
    EX" -> "Mega Darkrai ex"), coisa que a busca por trecho não faz.
    Falha de rede devolve [] e a correção segue só com as consultas.
    """
    global _nomes_en_cache
    if _nomes_en_cache is None:
        _nomes_en_cache = _nomes_catalogo(BASE_EN) or None
    return _nomes_en_cache or []


def _nomes_catalogo_pt() -> list[str]:
    """Nomes oficiais em pt-BR, uma vez por processo.

    Carta de treinador traduzida ("Radar Tecnológico") não existe com
    esse nome no catálogo em inglês ("Techno Radar"), e a busca por
    trecho não acha fragmento do fim da palavra ("gico", leitura de
    foto com reflexo no sleeve). Com a lista pt-BR inteira, a
    correção por fragmento encontra a carta.
    """
    global _nomes_pt_cache
    if _nomes_pt_cache is None:
        _nomes_pt_cache = _nomes_catalogo(BASE) or None
    return _nomes_pt_cache or []


def sugerir_nomes(candidatos: list[str], limite: int = 5) -> list[str]:
    """Nomes oficiais próximos do que o OCR leu ("Você quis dizer...?").

    Consultamos a TCGdex por trecho do nome (pt-br e inglês) e comparamos
    a leitura com o catálogo completo em inglês por similaridade — é o
    que salva carta dourada, cuja leitura sai perto, mas nunca exata.
    Qualquer falha devolve o que já tiver sido encontrado.
    """
    candidatos = [c for c in (candidatos or []) if str(c).strip()][:3]
    if not candidatos:
        return []
    consultas: list[str] = []
    for candidato in candidatos:
        for consulta in correcao.consultas_candidato(candidato):
            if consulta not in consultas:
                consultas.append(consulta)
    oficiais: list[str] = []
    # Trecho só no pt-br (nomes traduzidos de treinador/energia); o
    # inglês já entra inteiro pelo catálogo completo abaixo.
    for consulta in consultas[:6]:
        try:
            resposta = http.get(f"{BASE}/cards",
                                params={"name": consulta}, timeout=10)
        except Exception:
            break
        if resposta.status_code == 200:
            for item in resposta.json() or []:
                if isinstance(item, dict) and item.get("name"):
                    oficiais.append(item["name"])
        time.sleep(0.05)  # pausa curta entre chamadas à TCGdex
    oficiais.extend(_nomes_catalogo_pt())
    oficiais.extend(_nomes_catalogo_en())
    return correcao.ordenar_sugestoes(candidatos, oficiais, limite=limite)


def _mesmo_numero(local_id, numero) -> bool:
    """localId "120"/"048" casa com número lido 120/48 (zeros à esquerda)."""
    def norm(valor):
        texto = str(valor or "").strip().upper()
        digitos = "".join(c for c in texto if c.isdigit()).lstrip("0")
        letras = "".join(c for c in texto if c.isalpha())
        return (digitos or "0", letras)
    return bool(numero) and norm(local_id) == norm(numero)


def escolher_impressao(resultados, nome, numero=None):
    """Entre impressões do nome, a do número de coleção lido, se houver."""
    alvo = correcao.normalizar(nome)
    exatos = [
        item for item in (resultados or [])
        if correcao.normalizar(item.get("name")) == alvo
    ] or list(resultados or [])
    if numero:
        com_numero = [
            item for item in exatos
            if _mesmo_numero(item.get("localId"), numero)
        ]
        if com_numero:
            return com_numero
    return exatos[:1]


def buscar_carta(nome: str, numero=None, total=None, codigo=None) -> Carta | None:
    """Busca uma carta de Pokémon pelo nome e, se houver, pela edição.

    Com número de coleção (lido no rodapé ou digitado), procura entre
    as impressões do nome aquela cujo localId bate — é o que separa a
    Mega Darkrai ex dourada 120 da comum 048. Total/código desempatam
    quando há mais de uma com o mesmo número; se nada bater, cai para
    a busca só pelo nome. Primeiro o catálogo pt-br, depois o inglês
    (o pt-br é parcial e não tem várias cartas físicas recentes).
    """
    if numero:
        candidatas = []  # (base, item)
        for base in (BASE, BASE_EN):
            try:
                resposta = http.get(f"{base}/cards",
                                    params={"name": nome}, timeout=10)
                if resposta.status_code != 200:
                    continue
                resultados = resposta.json() or []
            except Exception:
                continue
            for item in escolher_impressao(resultados, nome, numero):
                if _mesmo_numero(item.get("localId"), numero):
                    candidatas.append((base, item))
        if candidatas:
            if len(candidatas) == 1:
                base, item = candidatas[0]
                try:
                    carta = _detalhes(item["id"], base=base)
                except Exception:
                    carta = None
                if carta is not None:
                    return carta
                candidatas = []  # cai para a busca pelo nome abaixo
            # Desempate por total da coleção e código do set nos detalhes.
            melhor, melhor_pontos = None, -1
            for base, item in candidatas:
                try:
                    carta = _detalhes(item["id"], base=base)
                except Exception:
                    continue
                if carta is None:
                    continue
                pontos = 0
                if total and carta.numero and "/" in carta.numero:
                    if _mesmo_numero(carta.numero.split("/")[1], total):
                        pontos += 2
                if codigo and str(item.get("id", "")).split("-")[0].upper() \
                        == str(codigo).upper():
                    pontos += 1
                if pontos > melhor_pontos:
                    melhor, melhor_pontos = carta, pontos
            if melhor is not None:
                return melhor
    ultimo_erro = None
    for base in (BASE, BASE_EN):
        try:
            resposta = http.get(f"{base}/cards", params={"name": nome},
                                timeout=10)
            resposta.raise_for_status()
            resultados = resposta.json() or []
        except Exception as erro:
            # Uma base fora do ar não pode esconder a carta da outra:
            # o pt-br falhando não impede o inglês de responder.
            ultimo_erro = erro
            continue
        if not resultados:
            continue
        escolhido = escolher_impressao(resultados, nome)[0]
        try:
            carta = _detalhes(escolhido["id"], base=base)
        except Exception as erro:
            ultimo_erro = erro
            continue
        if carta is not None:
            return carta
    if ultimo_erro is not None:
        raise ultimo_erro
    return None


def buscar_varias(nomes: list[str]) -> dict[str, Carta]:
    """Busca várias cartas, uma a uma. Devolve nome-buscado -> Carta."""
    resultado = {}
    for nome in nomes:
        carta = buscar_carta(nome)
        time.sleep(0.1)  # pausa curta entre chamadas à TCGdex
        if carta:
            resultado[nome] = carta
    return resultado
