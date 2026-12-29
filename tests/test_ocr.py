"""OCR: limpeza/extração do nome a partir de texto simulado + degradação."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import ocr


def test_magic_nome_com_custo_de_mana():
    texto = "Sol Ring {1}\nArtifact\n{T}: Add {C}{C}."
    assert ocr.candidatos_nome(texto)[0] == "Sol Ring"


def test_magic_nome_com_numero_solto():
    assert ocr.candidatos_nome("Lightning Bolt 1\nInstant")[0] == "Lightning Bolt"


def test_pokemon_nome_com_hp():
    texto = "Pikachu HP 70\nBásico\nChoque do Trovão 30"
    assert ocr.candidatos_nome(texto)[0] == "Pikachu"


def test_ignora_linha_de_tipo_e_lixo():
    texto = "|||\nCreature — Dragon\nCounterspell\nInstant"
    candidatos = ocr.candidatos_nome(texto)
    assert "Counterspell" in candidatos
    assert all("Creature" not in c for c in candidatos)


def test_texto_vazio_sem_candidatos():
    assert ocr.candidatos_nome("") == []
    assert ocr.candidatos_nome("123 456\n///") == []


def test_limpar_linha_simbolos():
    assert ocr.limpar_linha("  Counterspell {U}{U} ") == "Counterspell"


def test_ler_nome_sem_foto_degrada():
    resultado = ocr.ler_nome(b"")
    assert resultado["disponivel"] is False
    assert resultado["candidatos"] == []
    assert resultado["mensagem"]


def test_ler_nome_foto_invalida_nao_levanta():
    # Sem pytesseract no ambiente ou com foto ilegível: mensagem, sem erro.
    resultado = ocr.ler_nome(b"isto nao e uma imagem")
    assert resultado["disponivel"] is False
    assert resultado["mensagem"]
