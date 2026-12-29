"""Teste rápido no terminal, antes da tela: python teste_manual.py"""
from src import magic, pokemon

print(magic.buscar_carta("Sol Ring"))
print(pokemon.buscar_carta("Pikachu"))
print(magic.buscar_carta("carta que nao existe xyz"))
