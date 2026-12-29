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
    # URLs candidatas em ordem de preferência (normal, large, png, small,
    # outra impressão...). A interface baixa os bytes da primeira que
    # funcionar em vez de exibir a URL externa direto no navegador.
    imagem_urls: list[str] = field(default_factory=list)
    preco_usd: float | None = None
    numero: str | None = None        # número do colecionador, ex.: "4/102"
    tipo: str | None = None          # ex.: "Creature — Elf" / "Pokémon"
    custo_mana: float | None = None  # valor de mana (Magic), p/ curva de mana
    cores: list[str] = field(default_factory=list)
    legalidades: dict = field(default_factory=dict)  # formato -> status (Magic)
    fonte: str | None = None  # API de origem, ex.: "Scryfall" / "magicthegathering.io"

    @property
    def urls_imagem(self) -> list[str]:
        """Candidatas de imagem sem duplicatas, imagem_url primeiro."""
        urls = []
        # getattr: objetos antigos vindos do cache podem não ter imagem_urls.
        for url in [getattr(self, "imagem_url", None),
                    *(getattr(self, "imagem_urls", None) or [])]:
            if url and url not in urls:
                urls.append(url)
        return urls

    def __str__(self) -> str:
        preco = f"US$ {self.preco_usd:.2f}" if self.preco_usd else "preço indisponível"
        return f"{self.nome} ({self.jogo}) — {self.edicao}, {self.raridade}, {preco}"
