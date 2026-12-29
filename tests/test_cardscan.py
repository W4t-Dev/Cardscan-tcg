"""Testes da lógica pura do CardScan (sem rede: respostas simuladas)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import cotacao, deck, magic, pokemon
from src.carta import Carta


class RespostaFalsa:
    def __init__(self, dados, status=200):
        self._dados, self.status_code = dados, status
    def json(self):
        return self._dados
    def raise_for_status(self):
        if self.status_code >= 400:
            raise Exception(f"HTTP {self.status_code}")


def test_parser_deck():
    itens = deck.ler_lista("Deck\n4 Lightning Bolt (M21) 199\n2x Sol Ring\n# comentário\nMountain\nSideboard\n3 Negate")
    assert itens == [(4, "Lightning Bolt"), (2, "Sol Ring"), (1, "Mountain")]


def test_analisar_deck():
    cartas = {"Lightning Bolt": Carta("Lightning Bolt", "magic", "M21", "common",
                                      preco_usd=1.5, custo_mana=1, cores=["R"], tipo="Instant")}
    r = deck.analisar([(4, "Lightning Bolt"), (2, "Inexistente")], cartas)
    assert r["total_cartas"] == 6 and r["preco_total_usd"] == 6.0
    assert r["curva_mana"] == {1: 4} and r["nao_encontradas"] == ["Inexistente"]


def test_magic_adaptador(monkeypatch):
    dados = {"name": "Sol Ring", "set_name": "Commander", "rarity": "uncommon",
             "image_uris": {"normal": "http://img"}, "prices": {"usd": "1.20"},
             "collector_number": "240", "type_line": "Artifact", "cmc": 1,
             "colors": [], "legalities": {"commander": "legal"}}
    monkeypatch.setattr(magic.requests, "get", lambda *a, **k: RespostaFalsa(dados))
    carta = magic.buscar_carta("Sol Ring")
    assert carta.nome == "Sol Ring" and carta.preco_usd == 1.20 and carta.jogo == "magic"


def test_magic_nao_encontrada(monkeypatch):
    monkeypatch.setattr(magic.requests, "get", lambda *a, **k: RespostaFalsa({}, 404))
    assert magic.buscar_carta("xyz") is None


def test_pokemon_adaptador(monkeypatch):
    busca = [{"id": "base1-58", "name": "Pikachu"}]
    detalhe = {"name": "Pikachu", "set": {"name": "Base"}, "rarity": "Common",
               "image": "http://img/pikachu", "localId": "58", "category": "Pokémon",
               "types": ["Lightning"],
               "pricing": {"tcgplayer": {"normal": {"marketPrice": 2.5}}}}
    respostas = iter([RespostaFalsa(busca), RespostaFalsa(detalhe)])
    monkeypatch.setattr(pokemon.requests, "get", lambda *a, **k: next(respostas))
    carta = pokemon.buscar_carta("Pikachu")
    assert carta.nome == "Pikachu" and carta.imagem_url.endswith("/high.webp")
    assert carta.preco_usd == 2.5 and carta.cores == ["Lightning"]


def test_pokemon_sem_resultado(monkeypatch):
    monkeypatch.setattr(pokemon.requests, "get", lambda *a, **k: RespostaFalsa([]))
    assert pokemon.buscar_carta("xyz") is None


def test_cotacao_conversao_e_formatacao():
    c = {"valor": 5.25, "data": "2026-12-29"}
    assert cotacao.converter(10.0, c) == 52.50
    assert cotacao.formatar_brl(1234.5) == "R$ 1.234,50"
    assert cotacao.formatar_brl(52.5) == "R$ 52,50"
    assert cotacao.formatar_usd(10.0) == "US$ 10,00"
    assert cotacao.formatar_brl(None) == "—"


def test_cotacao_fallback_sem_cotacao():
    # Sem cotação (API fora do ar), conversão devolve None e a UI mostra US$.
    assert cotacao.converter(10.0, None) is None
    assert cotacao.converter(None, {"valor": 5.25}) is None


def test_buscar_cotacao_ok_e_falha(monkeypatch):
    dados = {"amount": 1, "base": "USD", "date": "2026-12-29", "rates": {"BRL": 5.4321}}
    monkeypatch.setattr(cotacao.requests, "get", lambda *a, **k: RespostaFalsa(dados))
    assert cotacao.buscar_cotacao() == {"valor": 5.4321, "data": "2026-12-29"}

    def falha(*a, **k):
        raise cotacao.requests.ConnectionError("sem rede")
    monkeypatch.setattr(cotacao.requests, "get", falha)
    assert cotacao.buscar_cotacao() is None
