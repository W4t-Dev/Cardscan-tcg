"""Coleção salva (src/colecao.py): SQLite, total em R$ e JSON durável."""
import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from src import colecao, lista_scan


def _item(**mudancas):
    base = {
        "nome": "Sol Ring", "jogo": "Magic", "edicao": "Commander Masters",
        "raridade": "Uncommon", "numero": "396", "quantidade": 2,
        "preco_usd": 2.0, "preco_brl": 10.50, "origem": "foto",
        "salvo_em": "2026-12-31",
    }
    base.update(mudancas)
    return base


def test_adicionar_e_mesma_carta_soma_quantidade_sem_repetir_linha():
    c = colecao.Colecao(":memory:")
    itens, resultado = c.adicionar(_item())
    assert resultado == "adicionado"
    itens, resultado = c.adicionar(
        _item(nome="sol ring", edicao="commander masters", quantidade=1,
              preco_brl=99.0)
    )
    assert resultado == "quantidade_aumentada"
    assert len(itens) == 1
    assert itens[0]["quantidade"] == 3
    # Preço guardado é o do momento em que entrou, não o da nova leitura.
    assert itens[0]["preco_brl"] == 10.50
    assert itens[0]["salvo_em"] == "2026-12-31"


def test_edicao_diferente_e_outra_linha_e_sem_preco_ganha_preco_depois():
    c = colecao.Colecao(":memory:")
    c.adicionar(_item(preco_brl=None, preco_usd=None))
    itens, resultado = c.adicionar(_item(quantidade=1))
    assert resultado == "quantidade_aumentada"
    assert itens[0]["preco_brl"] == 10.50
    itens, _ = c.adicionar(_item(edicao="Outra edição", quantidade=1))
    assert len(itens) == 2


def test_totais_subtotal_e_sem_preco_fora_do_total():
    c = colecao.Colecao(":memory:")
    c.adicionar(_item())  # 2 x R$ 10,50
    c.adicionar(_item(nome="Pikachu", jogo="Pokémon", edicao="151",
                      numero="025", quantidade=3, preco_brl=None,
                      preco_usd=None))
    totais = c.totais()
    assert totais["total_brl"] == 21.0
    assert totais["total_cartas"] == 5
    assert totais["cartas_sem_preco"] == 3
    assert lista_scan.formatar_brl(totais["total_brl"]) == "R$ 21,00"
    assert lista_scan.formatar_brl(1234.5) == "R$ 1.234,50"


def test_sqlite_em_arquivo_sobrevive_a_reabrir(tmp_path):
    caminho = tmp_path / "colecao.db"
    colecao.Colecao(caminho).adicionar(_item())
    itens = colecao.Colecao(caminho).listar()
    assert [i["nome"] for i in itens] == ["Sol Ring"]
    assert itens[0]["quantidade"] == 2


def test_remover_ajustar_definir_e_limpar():
    c = colecao.Colecao(":memory:")
    itens, _ = c.adicionar(_item())
    item_id = itens[0]["id"]
    assert c.ajustar_quantidade(item_id, 1)[0]["quantidade"] == 3
    assert c.ajustar_quantidade(item_id, -10)[0]["quantidade"] == 1
    assert c.definir_quantidade(item_id, 7)[0]["quantidade"] == 7
    assert c.remover(item_id) == []
    c.adicionar(_item())
    assert c.limpar() == []
    assert c.listar() == []


def test_exportar_importar_json_mescla_quantidades_em_outro_banco():
    origem = colecao.Colecao(":memory:")
    origem.adicionar(_item())
    arquivo = origem.exportar_json()
    dados = json.loads(arquivo)
    assert dados["tipo"] == "colecao"
    assert dados["itens"][0]["preco_brl"] == 10.50

    destino = colecao.Colecao(":memory:")
    destino.adicionar(_item(quantidade=1))
    itens, importados = destino.importar_json(arquivo)
    assert importados == 1
    assert len(itens) == 1
    assert itens[0]["quantidade"] == 3


def test_importar_json_da_lista_em_lote_tambem_funciona():
    arquivo = lista_scan.exportar_json([lista_scan.validar_item(_item())])
    c = colecao.Colecao(":memory:")
    itens, importados = c.importar_json(arquivo)
    assert importados == 1
    assert itens[0]["nome"] == "Sol Ring"


@pytest.mark.parametrize("arquivo", [
    "{não é json",
    json.dumps({"tipo": "decks", "itens": [_item()]}),
    json.dumps({"tipo": "colecao"}),
    json.dumps({"tipo": "colecao", "itens": []}),
    json.dumps({"tipo": "colecao", "itens": [_item(), {"nome": ""}]}),
    json.dumps({"tipo": "colecao", "itens": [_item(jogo="Yu-Gi-Oh")]}),
])
def test_importacao_invalida_nao_apaga_nem_altera_colecao(arquivo):
    c = colecao.Colecao(":memory:")
    c.adicionar(_item())
    antes = c.listar()
    with pytest.raises(colecao.ColecaoInvalida):
        c.importar_json(arquivo)
    assert c.listar() == antes


def test_item_de_carta_guarda_preco_do_momento_e_data():
    carta = SimpleNamespace(
        nome="Mega Darkrai ex", jogo="pokemon", edicao="Mega Evolution",
        raridade="Ultra Rare", numero="120", preco_usd=30.0, fonte="TCGdex",
    )
    item = colecao.item_de_carta(carta, preco_brl=162.0, quantidade=1,
                                 origem="foto", salvo_em="2026-12-31")
    assert item["jogo"] == "Pokémon"
    assert item["numero"] == "120"
    assert item["preco_brl"] == 162.0
    assert item["salvo_em"] == "2026-12-31"


def test_filtrar_por_texto_e_jogo():
    itens = [
        colecao.validar_item(_item()),
        colecao.validar_item(_item(nome="Pikachu", jogo="Pokémon",
                                   edicao="151", numero="025")),
    ]
    assert [i["nome"] for i in colecao.filtrar(itens, "sol")] == ["Sol Ring"]
    assert [i["nome"] for i in colecao.filtrar(itens, "151")] == ["Pikachu"]
    assert [i["nome"] for i in colecao.filtrar(itens, "", "Magic")] == ["Sol Ring"]
    assert len(colecao.filtrar(itens)) == 2


def test_escritas_simultaneas_no_mesmo_arquivo_nao_perdem_carta(tmp_path):
    caminho = tmp_path / "colecao.db"
    colecao.Colecao(caminho)  # cria o schema antes da corrida

    def salvar(n):
        colecao.Colecao(caminho).adicionar(
            _item(nome=f"Carta {n}", numero=str(n), quantidade=1)
        )

    threads = [threading.Thread(target=salvar, args=(n,)) for n in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(colecao.Colecao(caminho).listar()) == 10


def test_app_tem_aba_colecao_aviso_de_persistencia_e_botoes():
    codigo = (RAIZ / "app.py").read_text(encoding="utf-8")
    assert '"📚 Coleção"' in codigo
    assert "Salvar na coleção" in codigo
    assert "Salvar lista inteira na coleção" in codigo
    # Aviso honesto: banco local da instância pode resetar, sem login.
    assert "pode resetar" in codigo
    assert "sem conta/login" in codigo
    assert "Exportar coleção (JSON)" in codigo
    assert "src.colecao" in codigo  # recarregado junto dos outros módulos
