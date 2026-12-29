"""Recarrega módulos locais quando o arquivo muda no disco.

O Streamlit Cloud reexecuta o app.py a cada deploy, mas mantém os
módulos importados (src.ocr, src.pokemon...) na memória do processo.
Sem recarregar, o app novo roda com o código antigo dos módulos: foi
assim que o CardScan mostrou o marcador "OCR v3" (constante do app.py)
continuando a ler "Vlege Oates" com o pipeline anterior à correção,
mesmo com o código novo já publicado no repositório.

A checagem é por hash do arquivo: módulo sem a marca (carregado antes
desta correção) ou com hash diferente do disco é recarregado uma vez;
depois disso a marca bate e nada é recarregado nas reexecuções.
"""
import hashlib
import importlib
from pathlib import Path

_MARCA = "_cardscan_hash_arquivo"


def _hash_arquivo(modulo):
    caminho = getattr(modulo, "__file__", None)
    if not caminho:
        return None
    try:
        return hashlib.sha256(Path(caminho).read_bytes()).hexdigest()
    except OSError:
        return None


def recarregar_se_mudou(modulo):
    """Recarrega ``modulo`` se o arquivo em disco difere do carregado.

    Devolve True se recarregou. Nunca levanta: se algo falhar, mantém o
    módulo como está (o app segue com os fallbacks defensivos).
    """
    try:
        atual = _hash_arquivo(modulo)
        if atual is None:
            return False
        if getattr(modulo, _MARCA, None) == atual:
            return False
        try:
            importlib.reload(modulo)
        except Exception:
            # find_spec pode não achar o módulo (fora do sys.path):
            # executa o arquivo novo direto no namespace do módulo.
            codigo = Path(modulo.__file__).read_text(encoding="utf-8")
            exec(compile(codigo, modulo.__file__, "exec"), modulo.__dict__)
        setattr(modulo, _MARCA, _hash_arquivo(modulo) or atual)
        return True
    except Exception:
        return False


def recarregar_todos(modulos):
    """Recarrega, na ordem dada, os módulos cujo arquivo mudou.

    A ordem importa: dependências (src.carta, src.correcao, src.http)
    antes de quem as importa (src.magic, src.pokemon...), para o
    reload de quem importa já enxergar a dependência nova.
    """
    return [m.__name__ for m in modulos if recarregar_se_mudou(m)]
