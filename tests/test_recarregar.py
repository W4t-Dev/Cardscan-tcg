"""Regressão: módulo src.* antigo em memória após deploy.

Caso real: o Streamlit Cloud reexecutou o app.py novo (marcador
"CardScan v1.1.0 · OCR v3" visível), mas src.ocr continuou sendo o
pipeline anterior em memória, lendo "Vlege Oates" da mesma foto que o
código novo lia como "depa Darkrai EX". recarregar_se_mudou precisa
detectar o arquivo novo no disco e recarregar o módulo uma vez.
"""
import importlib
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from src import recarregar


def test_modulo_antigo_em_memoria_e_recarregado(tmp_path, monkeypatch):
    pacote = tmp_path / "pacote_teste"
    pacote.mkdir()
    (pacote / "__init__.py").write_text("", encoding="utf-8")
    arquivo = pacote / "ocr_falso.py"
    arquivo.write_text(
        'VERSAO_OCR = 2\n\n\ndef ler():\n    return "Vlege Oates"\n',
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    modulo = importlib.import_module("pacote_teste.ocr_falso")
    assert modulo.ler() == "Vlege Oates"

    # Deploy: arquivo novo no disco, módulo velho ainda em memória.
    arquivo.write_text(
        'VERSAO_OCR = 4\n\n\ndef ler():\n    return "depa Darkrai EX"\n',
        encoding="utf-8",
    )
    assert recarregar.recarregar_se_mudou(modulo) is True
    assert modulo.VERSAO_OCR == 4
    assert modulo.ler() == "depa Darkrai EX"

    # Sem nova mudança, não recarrega de novo a cada reexecução.
    assert recarregar.recarregar_se_mudou(modulo) is False
    sys.modules.pop("pacote_teste.ocr_falso", None)
    sys.modules.pop("pacote_teste", None)


def test_modulo_sem_arquivo_nao_levanta():
    import types

    assert recarregar.recarregar_se_mudou(types.ModuleType("x")) is False
