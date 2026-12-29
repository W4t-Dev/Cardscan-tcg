"""Testes de salvar/exportar/importar decks (lógica pura, sem rede)."""
import pytest

from src import decks_salvos
from src.decks_salvos import DeckInvalido

DECK = {"nome": "Meu Commander", "jogo": "Magic", "lista": "4 Lightning Bolt\n20 Mountain"}
DECK2 = {"nome": "Deck Pokémon", "jogo": "Pokémon", "lista": "4 Pikachu"}


def test_adicionar_e_encontrar():
    decks = decks_salvos.adicionar([], DECK)
    assert decks == [DECK]
    assert decks_salvos.encontrar(decks, "meu commander") == DECK  # sem diferenciar caixa
    assert decks_salvos.encontrar(decks, "outro") is None


def test_adicionar_duplicado_bloqueia_e_sobrescreve():
    decks = decks_salvos.adicionar([], DECK)
    with pytest.raises(DeckInvalido):
        decks_salvos.adicionar(decks, {**DECK, "lista": "1 Sol Ring"})
    atualizado = decks_salvos.adicionar(
        decks, {**DECK, "lista": "1 Sol Ring"}, sobrescrever=True
    )
    assert len(atualizado) == 1
    assert atualizado[0]["lista"] == "1 Sol Ring"


def test_validacao_campos():
    with pytest.raises(DeckInvalido):
        decks_salvos.adicionar([], {"nome": "  ", "jogo": "Magic", "lista": "1 Sol Ring"})
    with pytest.raises(DeckInvalido):
        decks_salvos.adicionar([], {"nome": "X", "jogo": "Yu-Gi-Oh", "lista": "1 Carta"})
    with pytest.raises(DeckInvalido):
        decks_salvos.adicionar([], {"nome": "X", "jogo": "Magic", "lista": "   "})


def test_remover():
    decks = decks_salvos.adicionar(decks_salvos.adicionar([], DECK), DECK2)
    assert decks_salvos.remover(decks, "MEU COMMANDER") == [DECK2]


def test_exportar_e_importar_roundtrip():
    decks = [DECK, DECK2]
    texto = decks_salvos.exportar_json(decks)
    assert decks_salvos.importar_json(texto) == decks
    assert decks_salvos.importar_json(texto.encode("utf-8")) == decks


def test_importar_arquivo_invalido():
    for conteudo in ["não é json", "{}", '{"decks": []}', "42", b"\xff\xfe"]:
        with pytest.raises(DeckInvalido):
            decks_salvos.importar_json(conteudo)
    with pytest.raises(DeckInvalido):
        decks_salvos.importar_json('{"decks": [{"nome": "X"}]}')


def test_mesclar_sem_duplicar():
    resultado, adicionados, ignorados = decks_salvos.mesclar([DECK], [DECK, DECK2])
    assert resultado == [DECK, DECK2]
    assert adicionados == ["Deck Pokémon"]
    assert ignorados == ["Meu Commander"]
