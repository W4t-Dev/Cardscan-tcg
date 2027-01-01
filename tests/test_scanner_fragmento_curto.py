"""Fragmento curto não preenche o nome (bug real 01/01/2027).

Igor fotografou o Mew ex 152/128 (arte especial, faixa com
"BÁSICO" e "PS 160") e o app preencheu o campo Nome da carta com
"TES": três letras maiúsculas pontuam alto no OCR e o fragmento
virou leitura principal. Correção: fragmento de até 3 letras só
preenche se casar exatamente com carta real no catálogo; sem
leitura confiável, campo vazio + aviso gentil + sugestões.
"Mew ex" (5 letras) continua leitura válida.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import correcao, ocr


def test_tes_e_fragmento_curto_mew_ex_nao():
    assert ocr.eh_fragmento_curto("TES")
    assert correcao.eh_fragmento_curto("TES")
    assert ocr.eh_fragmento_curto("Mew")
    assert not ocr.eh_fragmento_curto("Mew ex")
    assert not correcao.eh_fragmento_curto("Mew ex")
    assert not ocr.eh_fragmento_curto("Mega Darkrai ex")
    assert not ocr.eh_fragmento_curto("")


def test_fragmento_curto_nao_vence_leitura_completa():
    # Mesmo pontuando mais alto sozinho, "TES" vai para o fim.
    assert ocr.pontuar_candidato("TES") > ocr.pontuar_candidato("Mew ex")
    candidatos = ocr.candidatos_nome(["TES", "Mew ex"])
    assert candidatos[0] == "Mew ex"


def test_faixa_do_mew_ex_le_o_nome():
    assert ocr.candidatos_nome("BÁSICO Mew ex PS 160")[0] == "Mew ex"
    # Pedaços da faixa sozinhos não são nome.
    assert ocr.candidatos_nome("BÁSICO") == []
    assert ocr.candidatos_nome("PS 160") == []


def test_fragmento_sem_casamento_exato_e_descartado():
    assert correcao.filtrar_candidatos_confiaveis(
        ["TES"], ["Mew ex", "Mewtwo ex"]) == []
    assert correcao.filtrar_candidatos_confiaveis(["TES"], []) == []
    # Com leitura de verdade junto, só ela fica.
    assert correcao.filtrar_candidatos_confiaveis(
        ["TES", "Mew ex"], ["Mew ex"]) == ["Mew ex"]


def test_nome_curto_real_com_casamento_exato_e_aceito():
    # "Mew" é carta real: casando exata com o catálogo, preenche.
    assert correcao.filtrar_candidatos_confiaveis(
        ["Mew"], ["Mew ex", "Mew"]) == ["Mew"]


def test_mew_ex_e_leitura_valida_sem_sugestao():
    assert correcao.filtrar_candidatos_confiaveis(["Mew ex"], []) == ["Mew ex"]


def test_sem_leitura_valida_nao_preenche_lixo():
    # Nada confiável: lista vazia -> campo vazio + aviso na tela.
    assert correcao.filtrar_candidatos_confiaveis(
        ["TES", "PS", "160"], ["Mew ex"]) == []


def test_acertos_anteriores_continuam_confiaveis():
    for nome in ("Mega Darkrai ex", "Radar Tecnológico",
                 "Gladion's Final Battle"):
        assert correcao.filtrar_candidatos_confiaveis([nome], []) == [nome]
    # E o OCR continua lendo os três como candidato principal.
    assert ocr.candidatos_nome(
        "BÁSICO Mega Darkrai ex PS 280")[0] == "Mega Darkrai ex"
    assert ocr.candidatos_nome(
        ["Supporter", "Gladion's Final Battle"]
    )[0] == "Gladion's Final Battle"
    assert ocr.candidatos_nome("Item Radar Tecnológico")[0] == \
        "Radar Tecnológico"
