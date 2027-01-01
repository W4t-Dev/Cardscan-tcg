"""Scanner em carta de treinador (bug real 01/01/2027).

Igor fotografou "Gladion's Final Battle" (Supporter/Trainer
full-art, 108/084) com o seletor em Magic: o app leu "Supporter"
como nome principal, sugeriu cartas Magic erradas ("Suppress",
"Finale of...") e o nome certo ficou em "Outras leituras
possíveis". Três correções: categoria não é nome; leitura
alternativa exata vence a principal genérica; sugestões do outro
jogo vencem as fracas do jogo selecionado.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import correcao, ocr


def test_categoria_sozinha_nao_e_nome():
    for categoria in ("Supporter", "TRAINER", "Treinador", "Apoiador",
                      "Item", "Estádio", "Stadium", "Ferramenta",
                      "Poké-BODY", "Supporter TRAINER"):
        assert ocr.pontuar_candidato(categoria) < ocr.QUALIDADE_MINIMA, categoria
        assert ocr.candidatos_nome(categoria) == [], categoria


def test_gladion_vence_supporter_na_faixa_do_nome():
    textos = [
        "Supporter\nGladion's Final Battle",
        "TRAINER\nGladion's Final Battle",
        "Gladinn' Final Rattle",
    ]
    candidatos = ocr.candidatos_nome(textos)
    assert candidatos[0] == "Gladion's Final Battle"
    assert "Supporter" not in candidatos


def test_categoria_colada_antes_e_depois_do_nome():
    assert ocr.limpar_linha(
        "Supporter Gladion's Final Battle") == "Gladion's Final Battle"
    assert ocr.limpar_linha(
        "Item Radar Tecnológico") == "Radar Tecnológico"
    assert ocr.limpar_linha(
        "Ferramenta Pokémon Cinto de Escolha") == "Cinto de Escolha"
    assert ocr.limpar_linha(
        "Gladion's Final Battle Supporter") == "Gladion's Final Battle"
    # Estágio continua saindo sem comer o nome (acerto anterior).
    assert ocr.limpar_linha("BÁSICO Mega Darkrai ex") == "Mega Darkrai ex"


def test_alternativa_exata_promove_sobre_principal_generica():
    candidatos = ["Supporter", "Gladion's Final Battle",
                  "Gladinn' Final Rattle"]
    sugestoes = ["Gladion's Final Battle"]
    assert correcao.promover_candidato_exato(candidatos, sugestoes)[0] == \
        "Gladion's Final Battle"


def test_principal_exata_nao_e_rebaixada():
    candidatos = ["Mega Darkrai ex", "Rat"]
    sugestoes = ["Mega Darkrai ex", "Rat"]
    assert correcao.promover_candidato_exato(candidatos, sugestoes) == \
        candidatos


def test_sugestao_exata_do_outro_jogo_vence_fraca_do_selecionado():
    candidatos = ["Supporter", "Gladion's Final Battle"]
    magic_fracas = ["Suppress", "Finale of Eternity", "Finale of Glory"]
    pokemon_exata = ["Gladion's Final Battle"]
    assert correcao.escolher_conjunto_sugestoes(
        candidatos, [magic_fracas, pokemon_exata]) == pokemon_exata


def test_jogo_selecionado_vence_em_empate_ou_aperto():
    candidatos = ["Lightning Bolt"]
    magic = ["Lightning Bolt", "Chain Lightning"]
    pokemon = ["Lightning Bolt"]  # exata nos dois: vale o seletor
    assert correcao.escolher_conjunto_sugestoes(
        candidatos, [magic, pokemon]) == magic
    # Sem exata e forças próximas: continua o jogo selecionado.
    candidatos = ["Mega Darkrai"]
    pokemon = ["Mega Darkrai ex"]
    magic = ["Darkrai"]  # nome inventado p/ o teste, força menor
    assert correcao.escolher_conjunto_sugestoes(
        candidatos, [pokemon, magic]) == pokemon


def test_outro_jogo_vence_com_similaridade_claramente_maior():
    candidatos = ["Mega Darkrai"]
    magic_fracas = ["Dark Ritual"]
    pokemon_forte = ["Mega Darkrai ex"]
    assert correcao.escolher_conjunto_sugestoes(
        candidatos, [magic_fracas, pokemon_forte]) == pokemon_forte


def test_sem_sugestao_devolve_vazio():
    assert correcao.escolher_conjunto_sugestoes(["Pikachu"], [[], []]) == []
    assert correcao.escolher_conjunto_sugestoes(["Pikachu"], []) == []
