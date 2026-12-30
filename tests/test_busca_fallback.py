"""Fallback de busca: edição -> nome -> outro jogo.

Regressão do print real: "Mega Darkrai ex" + número 120 digitados à
mão responderam "Carta não encontrada" com o seletor ainda em Magic.
Nome que existe em algum jogo nunca pode virar "não encontrada".
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import busca


class ModuloFake:
    """Adaptador falso: {(nome, numero): carta} e erro opcional."""

    def __init__(self, cartas=None, erro=None):
        self.cartas = cartas or {}
        self.erro = erro
        self.chamadas = []

    def buscar_carta(self, nome, numero=None, total=None, codigo=None):
        self.chamadas.append((nome, numero))
        if self.erro is not None:
            raise self.erro
        return self.cartas.get((nome, numero))


def test_edicao_exata_no_jogo_selecionado():
    pokemon = ModuloFake({("Mega Darkrai ex", "120"): "dourada"})
    magic = ModuloFake()
    carta, reserva = busca.buscar_com_fallback(
        pokemon, magic, "Mega Darkrai ex", numero="120")
    assert (carta, reserva) == ("dourada", False)


def test_edicao_que_nao_bate_mostra_carta_pelo_nome():
    pokemon = ModuloFake({("Mega Darkrai ex", None): "comum"})
    carta, reserva = busca.buscar_com_fallback(
        pokemon, ModuloFake(), "Mega Darkrai ex", numero="999")
    assert (carta, reserva) == ("comum", False)


def test_nome_no_outro_jogo_com_numero_manual():
    # O caso do print: seletor em Magic, carta de Pokémon + 120.
    magic = ModuloFake()
    pokemon = ModuloFake({("Mega Darkrai ex", "120"): "dourada"})
    carta, reserva = busca.buscar_com_fallback(
        magic, pokemon, "Mega Darkrai ex", numero="120")
    assert (carta, reserva) == ("dourada", True)


def test_outro_jogo_sem_edicao_cai_para_nome():
    magic = ModuloFake()
    pokemon = ModuloFake({("Mega Darkrai ex", None): "comum"})
    carta, reserva = busca.buscar_com_fallback(
        magic, pokemon, "Mega Darkrai ex", numero="820")
    assert (carta, reserva) == ("comum", True)


def test_erro_de_api_no_selecionado_nao_esconde_outro_jogo():
    magic = ModuloFake(erro=ConnectionError("Scryfall fora do ar"))
    pokemon = ModuloFake({("Mega Darkrai ex", "120"): "dourada"})
    carta, reserva = busca.buscar_com_fallback(
        magic, pokemon, "Mega Darkrai ex", numero="120")
    assert (carta, reserva) == ("dourada", True)


def test_nao_existe_em_nenhum_jogo():
    carta, reserva = busca.buscar_com_fallback(
        ModuloFake(), ModuloFake(), "Carta Inventada", numero="1")
    assert (carta, reserva) == (None, False)


def test_erro_de_api_sobe_se_ninguem_encontrar():
    magic = ModuloFake(erro=ConnectionError("fora do ar"))
    with pytest.raises(ConnectionError):
        busca.buscar_com_fallback(magic, ModuloFake(), "Sol Ring")
