"""Ruído de arte/texto não preenche nem sugere aleatório.

Reteste real de Igor em 01/01/2027, após a v1.6.4, fotografando o
Mew ex 152/128 (arte especial cheia, nome curto): o app leu
"ralusartcadg" como nome principal e sugeriu Meltan, Eelektross,
Heatran, Roy e Good Rod — nenhuma certa. Outras leituras também
eram lixo: "lelétrans", "Vocépode Roy" e "SPokento".
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import correcao, ocr

RUIDO = ["ralusartcadg", "lelétrans", "Vocépode Roy", "SPokento"]
ALEATORIAS = ["Meltan", "Eelektross", "Heatran", "Roy", "Good Rod"]


def test_ruido_real_nao_preenche_campo():
    assert correcao.filtrar_candidatos_confiaveis(RUIDO, ALEATORIAS) == []
    # Nem sem catálogo: estrutura de ruído não é nome plausível.
    assert correcao.filtrar_candidatos_confiaveis(RUIDO, []) == []
    for leitura in RUIDO:
        assert correcao.parece_ruido_nome(leitura), leitura
        assert not correcao.estrutura_plausivel_nome(leitura), leitura


def test_sugestao_aleatoria_e_suprimida():
    oficiais = ALEATORIAS + ["Mew ex", "Pikachu", "Charizard"]
    assert correcao.ordenar_sugestoes(RUIDO, oficiais) == []


def test_ruido_nao_vence_mew_ex_no_ocr():
    assert ocr.pontuar_candidato("ralusartcadg") < ocr.QUALIDADE_MINIMA
    assert ocr.pontuar_candidato("Vocépode Roy") < ocr.QUALIDADE_MINIMA
    assert ocr.pontuar_candidato("SPokento") < ocr.QUALIDADE_MINIMA
    candidatos = ocr.candidatos_nome(RUIDO + ["Mew ex"])
    assert candidatos[0] == "Mew ex"
    assert "ralusartcadg" not in candidatos


def test_mew_ex_aceito_com_e_sem_catalogo():
    assert correcao.filtrar_candidatos_confiaveis(
        ["Mew ex"], ["Mew ex"]) == ["Mew ex"]
    assert correcao.filtrar_candidatos_confiaveis(["Mew ex"], []) == ["Mew ex"]
    assert correcao.estrutura_plausivel_nome("Mew ex")
    assert not correcao.parece_ruido_nome("Mew ex")


def test_sufixo_colado_no_ruido_recupera_nome_curto():
    # Variantes reais da foto da página do fichário.
    assert "Mew ex" in ocr.candidatos_nome(["aMewex jog"])
    assert "Mew ex" in ocr.candidatos_nome(["SseMewEx"])


def test_fragmento_util_continua_sugerindo_sem_preencher():
    # "gico" (Radar Tecnológico no sleeve) é evidência de fragmento:
    # sugere a carta, mas não preenche o campo com o pedaço.
    sugestoes = correcao.ordenar_sugestoes(
        ["gico"], ["Pikachu", "Radar Tecnológico", "Charizard"])
    assert sugestoes[0] == "Radar Tecnológico"
    assert correcao.filtrar_candidatos_confiaveis(
        ["gico"], sugestoes) == []


def test_acertos_anteriores_continuam():
    for nome in ("Mega Darkrai ex", "Radar Tecnológico",
                 "Gladion's Final Battle"):
        assert correcao.filtrar_candidatos_confiaveis([nome], []) == [nome]
        assert correcao.filtrar_candidatos_confiaveis(
            [nome], [nome]) == [nome]
    # Leitura torta com similaridade alta/palavra conhecida preenche.
    assert correcao.filtrar_candidatos_confiaveis(
        ["Pikachv"], ["Pikachu"]) == ["Pikachv"]
    assert correcao.filtrar_candidatos_confiaveis(
        ["depa Darkrai EX"], ["Mega Darkrai ex"]) == ["depa Darkrai EX"]
    assert correcao.filtrar_candidatos_confiaveis(
        ["Mega Darkralo"], ["Mega Darkrai ex"]) == ["Mega Darkralo"]
    # Fragmento curto da v1.6.4 continua fora sem casamento exato.
    assert correcao.filtrar_candidatos_confiaveis(["TES"], ["Mew ex"]) == []
    assert correcao.filtrar_candidatos_confiaveis(["Mew"], ["Mew"]) == ["Mew"]


def test_titulo_sem_evidencia_no_catalogo_nao_preenche():
    # Estrutura bonita não basta quando o catálogo respondeu e nada
    # casa: "Prine Pine" era leitura da arte na foto do fichário.
    assert correcao.filtrar_candidatos_confiaveis(
        ["Prine Pine"], ["Mew ex", "Pikachu"]) == []
    # Sem catálogo (rede fora), título plausível ainda ajuda.
    assert correcao.filtrar_candidatos_confiaveis(
        ["Prine Pine"], []) == ["Prine Pine"]
