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
    return Carta(
        nome=dados["name"],
        jogo="pokemon",
        edicao=dados.get("set", {}).get("name", ""),
        raridade=dados.get("rarity", ""),
        imagem_url=candidatas[0] if candidatas else None,
        imagem_urls=candidatas,
        preco_usd=_preco(dados),
        numero=str(dados.get("localId", "")) or None,
        tipo=dados.get("category"),
        cores=dados.get("types", []),
    )


def _nomes_catalogo_en() -> list[str]:
    """Todos os nomes oficiais em inglês, uma vez por processo.

    São ~4,6 mil nomes únicos; comparar a leitura do OCR com a lista
    inteira acerta mesmo quando a leitura vem bem torta ("depa Darkrai
    EX" -> "Mega Darkrai ex"), coisa que a busca por trecho não faz.
    Falha de rede devolve [] e a correção segue só com as consultas.
    """
    global _nomes_en_cache
    if _nomes_en_cache is not None:
        return _nomes_en_cache
    try:
        resposta = http.get(f"{BASE_EN}/cards", timeout=20)
        if resposta.status_code != 200:
            return []
        nomes = {
            item["name"] for item in resposta.json() or []
            if isinstance(item, dict) and item.get("name")
        }
    except Exception:
        return []
    _nomes_en_cache = sorted(nomes)
    return _nomes_en_cache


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
    oficiais.extend(_nomes_catalogo_en())
    return correcao.ordenar_sugestoes(candidatos, oficiais, limite=limite)


def buscar_carta(nome: str) -> Carta | None:
    """Busca uma carta de Pokémon pelo nome.

    Primeiro o catálogo pt-br; se não achar (carta física recente pode
    não existir lá), tenta o catálogo em inglês. Entre os resultados,
    prefere o nome exatamente igual ao buscado.
    """
    for base in (BASE, BASE_EN):
        resposta = http.get(f"{base}/cards", params={"name": nome},
                            timeout=10)
        resposta.raise_for_status()
        resultados = resposta.json() or []
        if not resultados:
            continue
        alvo = correcao.normalizar(nome)
        escolhido = next(
            (item for item in resultados
             if correcao.normalizar(item.get("name")) == alvo),
            resultados[0],
        )
        return _detalhes(escolhido["id"], base=base)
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
