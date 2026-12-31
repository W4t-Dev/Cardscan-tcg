"""Coleção salva em SQLite (lógica pura, sem Streamlit).

Diferença para a lista do scan em lote (src/lista_scan.py): a lista é
o lote da vez, mora na sessão e some ao fechar a página. A coleção é
o que a pessoa quer guardar: fica num banco SQLite local, com
quantidade, edição/número/raridade/jogo e o preço em R$ do momento
em que a carta foi salva (o total não muda sozinho quando a cotação
muda). Item sem preço entra igual, mas fica fora do total.

Persistência honesta: no Streamlit Cloud esse SQLite é o disco
temporário da instância — pode resetar num redeploy/reinício e é
compartilhado pela demonstração, sem conta, login ou sincronização
entre aparelhos. O jeito durável de guardar é exportar o JSON e
importar de volta (inclusive em outro aparelho); a importação valida
o arquivo inteiro antes de gravar e mescla quantidades, sem apagar a
coleção atual se o arquivo for inválido.

Um item tem o mesmo formato do item da lista, mais "salvo_em"
(data ISO de quando entrou na coleção, ou None em item antigo).
"""
import json
import sqlite3
import threading
from datetime import date
from pathlib import Path

from src import lista_scan

VERSAO = 1
TIPOS_ACEITOS = ("colecao", "lista-scan")


class ColecaoInvalida(ValueError):
    """Erro de validação com mensagem pronta para mostrar ao usuário."""


def item_de_carta(carta, preco_brl=None, quantidade=1, origem="busca",
                  salvo_em=None) -> dict:
    """Item da coleção a partir de uma Carta, com o preço de agora."""
    item = lista_scan.item_de_carta(
        carta, preco_brl=preco_brl, quantidade=quantidade, origem=origem
    )
    item["salvo_em"] = salvo_em or date.today().isoformat()
    return item


def validar_item(item) -> dict:
    """Valida como item da lista e preserva a data em que foi salvo."""
    try:
        validado = lista_scan.validar_item(item)
    except lista_scan.ListaInvalida as erro:
        raise ColecaoInvalida(str(erro)) from erro
    salvo_em = item.get("salvo_em") if isinstance(item, dict) else None
    validado["salvo_em"] = str(salvo_em).strip() if salvo_em else None
    # Foto é assunto da lista (não duplicar o mesmo toque); na coleção
    # quem evita o toque duplo é a tela, então o hash não é guardado.
    validado.pop("foto_hash", None)
    return validado


def _quantidade(valor) -> int:
    try:
        qtd = int(valor)
    except (TypeError, ValueError):
        qtd = 1
    return max(1, min(lista_scan.QUANTIDADE_MAXIMA, qtd))


def _chave(item: dict) -> str:
    """Mesma carta = mesmo nome, jogo, edição e número (sem caixa)."""
    return json.dumps(
        [
            item["nome"].casefold(),
            item["jogo"].casefold(),
            item["edicao"].casefold(),
            (item["numero"] or "").casefold(),
        ],
        ensure_ascii=False,
    )


def totais(itens: list[dict]) -> dict:
    """Total só dos itens com preço; os sem preço são contados à parte."""
    return lista_scan.totais(itens)


def filtrar(itens: list[dict], busca: str = "", jogo: str = "Todos") -> list[dict]:
    """Filtro simples da aba Coleção: texto no nome/edição e jogo."""
    termo = (busca or "").strip().casefold()
    resultado = []
    for item in itens:
        if jogo and jogo != "Todos" and item["jogo"] != jogo:
            continue
        if termo and termo not in item["nome"].casefold() \
                and termo not in item["edicao"].casefold():
            continue
        resultado.append(item)
    return resultado


def exportar_json(itens: list[dict]) -> str:
    """JSON estruturado da coleção (reimportável por importar_json)."""
    exportados = []
    for item in itens:
        validado = validar_item(item)
        exportados.append({
            "nome": validado["nome"],
            "jogo": validado["jogo"],
            "edicao": validado["edicao"],
            "raridade": validado["raridade"],
            "numero": validado["numero"],
            "quantidade": validado["quantidade"],
            "preco_usd": validado["preco_usd"],
            "preco_brl": validado["preco_brl"],
            "fonte": validado["fonte"],
            "origem": validado["origem"],
            "salvo_em": validado["salvo_em"],
        })
    return json.dumps(
        {
            "app": "cardscan-tcg",
            "tipo": "colecao",
            "versao": VERSAO,
            "totais": totais(itens),
            "itens": exportados,
        },
        ensure_ascii=False,
        indent=2,
    )


def ler_json(conteudo) -> list[dict]:
    """Valida o arquivo inteiro e devolve os itens, sem gravar nada.

    Aceita o JSON da coleção e também o da lista do scan em lote
    (mesmo formato de item), para aproveitar um lote já exportado.
    Levanta ColecaoInvalida com mensagem amigável para arquivo
    inválido — quem chama só grava depois que isto passa.
    """
    if isinstance(conteudo, (bytes, bytearray)):
        try:
            conteudo = conteudo.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ColecaoInvalida(
                "O arquivo não parece ser um JSON da coleção do CardScan."
            )
    try:
        dados = json.loads(conteudo)
    except (json.JSONDecodeError, TypeError):
        raise ColecaoInvalida(
            "Arquivo inválido: não consegui ler o JSON. "
            "Use um arquivo exportado pelo CardScan TCG."
        )
    if isinstance(dados, dict):
        tipo = dados.get("tipo")
        if tipo is not None and tipo not in TIPOS_ACEITOS:
            raise ColecaoInvalida(
                "Arquivo inválido: esse JSON não é de coleção nem de "
                "lista do CardScan."
            )
        itens = dados.get("itens")
        if not isinstance(itens, list):
            raise ColecaoInvalida(
                'Arquivo inválido: falta a lista "itens". '
                "Use um arquivo exportado pelo CardScan TCG."
            )
    elif isinstance(dados, list):
        itens = dados
    else:
        raise ColecaoInvalida("Arquivo inválido: formato da coleção não reconhecido.")
    if not itens:
        raise ColecaoInvalida("O arquivo não contém nenhuma carta.")
    validados = []
    for i, item in enumerate(itens, start=1):
        try:
            validados.append(validar_item(item))
        except ColecaoInvalida as erro:
            raise ColecaoInvalida(f"Item nº {i} do arquivo está inválido: {erro}")
    return validados


_SCHEMA = """
CREATE TABLE IF NOT EXISTS colecao (
    id TEXT PRIMARY KEY,
    chave TEXT NOT NULL UNIQUE,
    nome TEXT NOT NULL,
    jogo TEXT NOT NULL,
    edicao TEXT NOT NULL DEFAULT '',
    raridade TEXT NOT NULL DEFAULT '',
    numero TEXT,
    quantidade INTEGER NOT NULL DEFAULT 1,
    preco_usd REAL,
    preco_brl REAL,
    fonte TEXT,
    origem TEXT NOT NULL DEFAULT 'busca',
    salvo_em TEXT
)
"""

_COLUNAS = (
    "id", "nome", "jogo", "edicao", "raridade", "numero", "quantidade",
    "preco_usd", "preco_brl", "fonte", "origem", "salvo_em",
)


class Colecao:
    """Coleção em SQLite: arquivo local ou ":memory:" (testes/demonstração).

    Cada operação abre a própria conexão (com espera se outra escrita
    estiver em andamento) e grava numa transação só; um cadeado por
    instância evita duas escritas ao mesmo tempo dentro do processo.
    Em ":memory:" a conexão fica aberta, senão o banco sumiria entre
    uma operação e outra.
    """

    def __init__(self, caminho):
        self.caminho = str(caminho)
        self._cadeado = threading.Lock()
        self._memoria = None
        if self.caminho != ":memory:":
            Path(self.caminho).parent.mkdir(parents=True, exist_ok=True)
        with self._cadeado, self._conexao() as conexao:
            conexao.execute(_SCHEMA)

    def _conexao(self):
        if self.caminho == ":memory:":
            if self._memoria is None:
                self._memoria = sqlite3.connect(
                    ":memory:", check_same_thread=False
                )
                self._memoria.row_factory = sqlite3.Row
            return _Conexao(self._memoria, fechar=False)
        conexao = sqlite3.connect(self.caminho, timeout=5)
        conexao.row_factory = sqlite3.Row
        conexao.execute("PRAGMA busy_timeout = 5000")
        return _Conexao(conexao, fechar=True)

    def listar(self) -> list[dict]:
        with self._cadeado, self._conexao() as conexao:
            linhas = conexao.execute(
                f"SELECT {', '.join(_COLUNAS)} FROM colecao "
                "ORDER BY nome COLLATE NOCASE, edicao, numero"
            ).fetchall()
        return [dict(linha) for linha in linhas]

    def _adicionar_na_transacao(self, conexao, novo: dict) -> str:
        linha = conexao.execute(
            "SELECT id, quantidade, preco_brl FROM colecao WHERE chave = ?",
            (_chave(novo),),
        ).fetchone()
        if linha is None:
            conexao.execute(
                f"INSERT INTO colecao (chave, {', '.join(_COLUNAS)}) "
                f"VALUES ({', '.join('?' * (len(_COLUNAS) + 1))})",
                [_chave(novo)] + [novo[coluna] for coluna in _COLUNAS],
            )
            return "adicionado"
        quantidade = _quantidade(
            linha["quantidade"] + novo["quantidade"]
        )
        if linha["preco_brl"] is None and novo["preco_brl"] is not None:
            # Linha antiga sem preço ganha o preço de agora; com preço,
            # fica o do dia em que a carta entrou na coleção.
            conexao.execute(
                "UPDATE colecao SET quantidade = ?, preco_brl = ?, "
                "preco_usd = ? WHERE id = ?",
                (quantidade, novo["preco_brl"], novo["preco_usd"], linha["id"]),
            )
        else:
            conexao.execute(
                "UPDATE colecao SET quantidade = ? WHERE id = ?",
                (quantidade, linha["id"]),
            )
        return "quantidade_aumentada"

    def adicionar(self, item: dict) -> tuple[list[dict], str]:
        """Salva uma carta; a mesma carta de novo soma na quantidade.

        Retorna (coleção atualizada, "adicionado"|"quantidade_aumentada").
        """
        novo = validar_item(item)
        with self._cadeado, self._conexao() as conexao:
            with conexao:
                resultado = self._adicionar_na_transacao(conexao, novo)
        return self.listar(), resultado

    def adicionar_varios(self, itens: list[dict]) -> tuple[list[dict], int]:
        """Salva vários de uma vez (lista em lote/importação), numa transação.

        Valida tudo antes de gravar: um item inválido não grava nenhum.
        Retorna (coleção atualizada, quantos itens entraram).
        """
        validados = [validar_item(item) for item in itens]
        with self._cadeado, self._conexao() as conexao:
            with conexao:
                for item in validados:
                    self._adicionar_na_transacao(conexao, item)
        return self.listar(), len(validados)

    def importar_json(self, conteudo) -> tuple[list[dict], int]:
        """Importa o JSON mesclando quantidades, sem apagar o que já tem.

        Arquivo inválido levanta ColecaoInvalida antes de qualquer
        escrita: a coleção atual fica intacta.
        """
        return self.adicionar_varios(ler_json(conteudo))

    def exportar_json(self) -> str:
        return exportar_json(self.listar())

    def remover(self, item_id: str) -> list[dict]:
        with self._cadeado, self._conexao() as conexao:
            with conexao:
                conexao.execute("DELETE FROM colecao WHERE id = ?", (item_id,))
        return self.listar()

    def definir_quantidade(self, item_id: str, quantidade) -> list[dict]:
        """Muda a quantidade (mínimo 1; remover é outra ação)."""
        with self._cadeado, self._conexao() as conexao:
            with conexao:
                conexao.execute(
                    "UPDATE colecao SET quantidade = ? WHERE id = ?",
                    (_quantidade(quantidade), item_id),
                )
        return self.listar()

    def ajustar_quantidade(self, item_id: str, delta: int) -> list[dict]:
        with self._cadeado, self._conexao() as conexao:
            with conexao:
                linha = conexao.execute(
                    "SELECT quantidade FROM colecao WHERE id = ?", (item_id,)
                ).fetchone()
                if linha is not None:
                    conexao.execute(
                        "UPDATE colecao SET quantidade = ? WHERE id = ?",
                        (
                            _quantidade(linha["quantidade"] + delta),
                            item_id,
                        ),
                    )
        return self.listar()

    def limpar(self) -> list[dict]:
        with self._cadeado, self._conexao() as conexao:
            with conexao:
                conexao.execute("DELETE FROM colecao")
        return []

    def totais(self) -> dict:
        return totais(self.listar())


class _Conexao:
    """Fecha a conexão de arquivo ao sair; a ":memory:" fica aberta.

    (O ``with`` de uma conexão sqlite3 só confirma/reverte a
    transação, não fecha a conexão.)
    """

    def __init__(self, conexao, fechar: bool):
        self._conexao = conexao
        self._fechar = fechar

    def __enter__(self):
        return self._conexao

    def __exit__(self, *excecao):
        if self._fechar:
            self._conexao.close()
        return False
