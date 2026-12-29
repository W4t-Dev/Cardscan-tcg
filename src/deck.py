"""Leitura e análise de listas de deck.

Formato aceito, um por linha:
    4 Lightning Bolt
    2x Pikachu
    Sol Ring            (sem número = 1 cópia)
Linhas vazias, comentários (#) e cabeçalhos (Deck, Sideboard) são ignorados;
cartas após "Sideboard" ficam fora da análise principal.
"""
import re
from collections import Counter

from src.carta import Carta

_PADRAO = re.compile(r"^\s*(\d+)\s*x?\s+(.+?)\s*$")


def ler_lista(texto: str) -> list[tuple[int, str]]:
    """Converte o texto colado em [(quantidade, nome), ...]."""
    itens: list[tuple[int, str]] = []
    for linha in texto.splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        if linha.lower().rstrip(":") in ("deck", "mainboard", "main"):
            continue
        if linha.lower().rstrip(":") in ("sideboard", "side"):
            break
        # Remove código de edição no fim, ex.: "4 Lightning Bolt (M21) 199"
        linha = re.sub(r"\s*\([A-Za-z0-9]{2,5}\)\s*\d*\s*$", "", linha)
        m = _PADRAO.match(linha)
        if m:
            itens.append((int(m.group(1)), m.group(2)))
        else:
            itens.append((1, linha))
    return itens


def analisar(itens: list[tuple[int, str]], cartas: dict[str, Carta]) -> dict:
    """Resume o deck: total de cartas, preço, curva de mana, cores e tipos."""
    total_cartas = sum(qtd for qtd, _ in itens)
    preco_total = 0.0
    curva_mana: Counter = Counter()
    cores: Counter = Counter()
    tipos: Counter = Counter()
    nao_encontradas = []

    for qtd, nome in itens:
        carta = cartas.get(nome)
        if carta is None:
            nao_encontradas.append(nome)
            continue
        if carta.preco_usd:
            preco_total += qtd * carta.preco_usd
        if carta.custo_mana is not None:
            curva_mana[int(carta.custo_mana)] += qtd
        for cor in carta.cores:
            cores[cor] += qtd
        if carta.tipo:
            tipos[carta.tipo.split("—")[0].strip()] += qtd

    return {
        "total_cartas": total_cartas,
        "preco_total_usd": round(preco_total, 2),
        "curva_mana": dict(sorted(curva_mana.items())),
        "cores": dict(cores),
        "tipos": dict(tipos),
        "nao_encontradas": nao_encontradas,
    }
