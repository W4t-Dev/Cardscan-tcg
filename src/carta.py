"""Modelo único de carta do CardScan.

Cada API (TCGdex e Scryfall) responde num formato diferente. Os adaptadores
de cada jogo convertem a resposta para esta dataclass, e o resto do sistema
(interface, decks, coleção, testes) só conhece este formato.
"""
from dataclasses import dataclass, field


@dataclass
class Carta:
    nome: str
    jogo: str               # "pokemon" ou "magic"
    edicao: str
    raridade: str
    imagem_url: str | None = None
    preco_usd: float | None = None
    numero: str | None = None        # número do colecionador, ex.: "4/102"
    tipo: str | None = None          # ex.: "Creature — Elf" / "Pokémon"
    custo_mana: float | None = None  # valor de mana (Magic), p/ curva de mana
    cores: list[str] = field(default_factory=list)
    legalidades: dict = field(default_factory=dict)  # formato -> status (Magic)
    fonte: str | None = None  # API de origem, ex.: "Scryfall" / "magicthegathering.io"

    def __str__(self) -> str:
        preco = f"US$ {self.preco_usd:.2f}" if self.preco_usd else "preço indisponível"
        return f"{self.nome} ({self.jogo}) — {self.edicao}, {self.raridade}, {preco}"
