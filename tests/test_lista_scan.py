"""Scan em lote (etapa 2): lista, total, CSV brasileiro e JSON."""
import csv
import io
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import pytest

from src import lista_scan
from src.carta import Carta


def _item(nome="Sol Ring", preco_brl=50.0, preco_usd=10.0, **extra):
    base = {
        "nome": nome, "jogo": "Magic", "edicao": "Commander Masters",
        "raridade": "Uncommon", "numero": "396", "quantidade": 1,
        "preco_brl": preco_brl, "preco_usd": preco_usd,
    }
    base.update(extra)
    return lista_scan.validar_item(base)


def test_adicionar_carta_nova_e_nao_mexe_na_original():
    lista, resultado = lista_scan.adicionar([], _item())
    assert resultado == "adicionado"
    assert len(lista) == 1 and lista[0]["nome"] == "Sol Ring"
    lista2, resultado2 = lista_scan.adicionar(
        lista, _item(nome="Pikachu", jogo="Pokémon", edicao="Base", numero="58")
    )
    assert resultado2 == "adicionado" and len(lista2) == 2
    assert len(lista) == 1  # original intacta


def test_mesma_carta_outra_foto_soma_quantidade():
    lista, _ = lista_scan.adicionar([], _item(foto_hash="foto-1"))
    lista, resultado = lista_scan.adicionar(
        lista, _item(foto_hash="foto-2", quantidade=2)
    )
    assert resultado == "quantidade_aumentada"
    assert len(lista) == 1 and lista[0]["quantidade"] == 3


def test_mesma_foto_nao_entra_duas_vezes():
    lista, _ = lista_scan.adicionar([], _item(foto_hash="mesma-foto"))
    lista2, resultado = lista_scan.adicionar(
        lista, _item(foto_hash="mesma-foto")
    )
    assert resultado == "foto_duplicada"
    assert len(lista2) == 1 and lista2[0]["quantidade"] == 1


def test_mesma_foto_carta_diferente_entra():
    # Foto antiga ainda na tela + busca manual de outra carta: não bloqueia.
    lista, _ = lista_scan.adicionar([], _item(foto_hash="foto"))
    lista, resultado = lista_scan.adicionar(
        lista, _item(nome="Lightning Bolt", numero="161", foto_hash="foto")
    )
    assert resultado == "adicionado" and len(lista) == 2


def test_edicao_diferente_e_linha_separada():
    lista, _ = lista_scan.adicionar([], _item())
    lista, resultado = lista_scan.adicionar(
        lista, _item(edicao="Secret Lair", numero="999")
    )
    assert resultado == "adicionado" and len(lista) == 2


def test_item_sem_preco_ganha_preco_na_nova_leitura():
    lista, _ = lista_scan.adicionar([], _item(preco_brl=None, preco_usd=None))
    lista, _ = lista_scan.adicionar(lista, _item())
    assert lista[0]["preco_brl"] == 50.0 and lista[0]["quantidade"] == 2


def test_remover_quantidade_e_limpar():
    lista, _ = lista_scan.adicionar([], _item())
    lista, _ = lista_scan.adicionar(lista, _item(nome="Counterspell", numero="2"))
    alvo = lista[0]["id"]
    lista = lista_scan.ajustar_quantidade(lista, alvo, +1)
    assert lista[0]["quantidade"] == 2
    lista = lista_scan.ajustar_quantidade(lista, alvo, -5)
    assert lista[0]["quantidade"] == 1  # mínimo 1, remover é outro botão
    lista = lista_scan.definir_quantidade(lista, alvo, 4)
    assert lista[0]["quantidade"] == 4
    lista = lista_scan.remover(lista, alvo)
    assert [i["nome"] for i in lista] == ["Counterspell"]
    assert lista_scan.limpar() == []


def test_totais_so_com_preco_e_aviso_sem_preco():
    lista, _ = lista_scan.adicionar([], _item(quantidade=2))          # 2 x 50
    lista, _ = lista_scan.adicionar(
        lista, _item(nome="Sem Preço", numero="1",
                     preco_brl=None, preco_usd=None, quantidade=3)
    )
    totais = lista_scan.totais(lista)
    assert totais["total_brl"] == 100.0
    assert totais["total_usd"] == 20.0
    assert totais["total_cartas"] == 5
    assert totais["cartas_com_preco"] == 2
    assert totais["cartas_sem_preco"] == 3


def test_formatar_brl_brasileiro():
    assert lista_scan.formatar_brl(1234.5) == "R$ 1.234,50"
    assert lista_scan.formatar_brl(0) == "R$ 0,00"
    assert lista_scan.formatar_brl(None) == "—"


def test_csv_excel_brasileiro_bom_ponto_e_virgula_decimal_virgula():
    lista, _ = lista_scan.adicionar([], _item(
        nome="Mega Darkrai ex", jogo="Pokémon", edicao="Mega Evolução",
        numero="120/094", quantidade=2, preco_brl=1234.5, preco_usd=200.0,
    ))
    lista, _ = lista_scan.adicionar(
        lista, _item(nome="Sem Preço", numero="1",
                     preco_brl=None, preco_usd=None)
    )
    dados = lista_scan.exportar_csv(lista)
    assert dados.startswith(b"\xef\xbb\xbf")  # BOM p/ Excel abrir acentos
    texto = dados.decode("utf-8-sig")
    linhas = list(csv.reader(io.StringIO(texto), delimiter=";"))
    assert linhas[0] == [
        "Carta", "Jogo", "Edição", "Número", "Raridade", "Quantidade",
        "Preço unitário (R$)", "Subtotal (R$)", "Preço unitário (US$)",
    ]
    assert linhas[1] == [
        "Mega Darkrai ex", "Pokémon", "Mega Evolução", "120/094",
        "Uncommon", "2", "1234,50", "2469,00", "200,00",
    ]
    assert linhas[2][6] == "" and linhas[2][7] == ""  # sem preço: vazio
    assert "1234.50" not in texto  # nada de decimal com ponto


def test_json_exporta_e_reimporta_igual():
    lista, _ = lista_scan.adicionar([], _item(foto_hash="interno"))
    lista, _ = lista_scan.adicionar(
        lista, _item(nome="Pikachu", jogo="Pokémon", edicao="Base",
                     numero="58", quantidade=3, preco_brl=None, preco_usd=None)
    )
    texto = lista_scan.exportar_json(lista)
    dados = json.loads(texto)
    assert dados["app"] == "cardscan-tcg" and dados["tipo"] == "lista-scan"
    assert dados["totais"]["total_brl"] == 50.0
    assert "foto_hash" not in texto and '"id"' not in texto  # interno fora
    importados = lista_scan.importar_json(texto.encode("utf-8"))
    assert [(i["nome"], i["quantidade"], i["preco_brl"]) for i in importados] == [
        ("Sol Ring", 1, 50.0), ("Pikachu", 3, None),
    ]


def test_importar_json_invalido_mensagem_amigavel():
    for conteudo in (b"nao e json", '{"sem": "itens"}', '{"itens": []}',
                     '{"itens": [{"jogo": "Magic"}]}'):
        with pytest.raises(lista_scan.ListaInvalida):
            lista_scan.importar_json(conteudo)


def test_mesclar_importados_soma_quantidade():
    lista, _ = lista_scan.adicionar([], _item())
    importados = lista_scan.importar_json(lista_scan.exportar_json(lista))
    lista = lista_scan.mesclar(lista, importados)
    assert len(lista) == 1 and lista[0]["quantidade"] == 2


def test_item_de_carta_converte_jogo_interno():
    carta = Carta(nome="Pikachu", jogo="pokemon", edicao="Base",
                  raridade="Common", preco_usd=5.0, numero="58",
                  fonte="TCGdex")
    item = lista_scan.item_de_carta(carta, preco_brl=27.5, origem="foto")
    assert item["jogo"] == "Pokémon" and item["preco_brl"] == 27.5
    assert item["origem"] == "foto" and item["quantidade"] == 1


def test_validacao_nome_e_jogo():
    with pytest.raises(lista_scan.ListaInvalida):
        lista_scan.validar_item({"nome": " ", "jogo": "Magic"})
    with pytest.raises(lista_scan.ListaInvalida):
        lista_scan.validar_item({"nome": "X", "jogo": "Yu-Gi-Oh"})
    # Preço zero/negativo/texto vira "sem preço", nunca entra no total.
    assert _item(preco_brl=0)["preco_brl"] is None
    assert _item(preco_brl="abc")["preco_brl"] is None


def test_hash_foto():
    assert lista_scan.hash_foto(None) is None
    assert lista_scan.hash_foto(b"") is None
    assert lista_scan.hash_foto(b"foto") == lista_scan.hash_foto(b"foto")
    assert lista_scan.hash_foto(b"foto") != lista_scan.hash_foto(b"outra")


def test_app_tem_scan_em_lote_ligado():
    codigo = (RAIZ / "app.py").read_text(encoding="utf-8")
    assert "Adicionar à lista" in codigo
    assert "lista_scan.exportar_csv" in codigo
    assert "lista_scan.exportar_json" in codigo
    assert "lista_scan.importar_json" in codigo
    assert "se fechar ou recarregar" in codigo  # aviso honesto da sessão
    assert 'f"foto_camera_{_scan}"' in codigo  # câmera reseta p/ próxima
    assert '"src.lista_scan"' in codigo  # reload no Streamlit Cloud
