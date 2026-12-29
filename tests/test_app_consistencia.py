"""Consistência app.py x src/: toda função chamada existe de verdade.

Contexto: no app publicado deu AttributeError em
``imagem.url_gatherer(...)`` — o Streamlit Cloud recarregou o app.py
novo com o módulo src.imagem antigo ainda em memória. O app agora usa
getattr com fallback local e envolve a exibição da imagem em
try/except, mas este teste garante que, no código versionado, nenhum
nome chamado em app.py esteja divergente do módulo correspondente.
"""
import ast
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from src import cotacao, deck, decks_salvos, imagem, magic, ocr, pokemon

MODULOS = {
    "cotacao": cotacao,
    "deck": deck,
    "decks_salvos": decks_salvos,
    "imagem": imagem,
    "magic": magic,
    "ocr": ocr,
    "pokemon": pokemon,
}


def _arvore_app():
    return ast.parse((RAIZ / "app.py").read_text(encoding="utf-8"))


def test_todo_atributo_de_modulo_chamado_no_app_existe():
    faltando = []
    for no in ast.walk(_arvore_app()):
        # acesso direto: imagem.alguma_coisa
        if isinstance(no, ast.Attribute) and isinstance(no.value, ast.Name):
            modulo = MODULOS.get(no.value.id)
            if modulo is not None and not hasattr(modulo, no.attr):
                faltando.append(f"{no.value.id}.{no.attr} (linha {no.lineno})")
        # acesso defensivo: getattr(imagem, "alguma_coisa", ...)
        if (
            isinstance(no, ast.Call)
            and isinstance(no.func, ast.Name)
            and no.func.id == "getattr"
            and len(no.args) >= 2
            and isinstance(no.args[0], ast.Name)
            and isinstance(no.args[1], ast.Constant)
            and isinstance(no.args[1].value, str)
        ):
            modulo = MODULOS.get(no.args[0].id)
            if modulo is not None and not hasattr(modulo, no.args[1].value):
                faltando.append(
                    f'getattr({no.args[0].id}, "{no.args[1].value}") '
                    f"(linha {no.lineno})"
                )
    assert not faltando, "Nomes divergentes entre app.py e src/: " + ", ".join(faltando)


def test_mostrar_imagem_carta_envolvida_em_try_except():
    for no in ast.walk(_arvore_app()):
        if isinstance(no, ast.FunctionDef) and no.name == "mostrar_imagem_carta":
            assert any(isinstance(item, ast.Try) for item in no.body), (
                "mostrar_imagem_carta precisa envolver o corpo em "
                "try/except caindo no placeholder"
            )
            return
    raise AssertionError("mostrar_imagem_carta não encontrada em app.py")
