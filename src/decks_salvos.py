"""Decks salvos: validação, serialização JSON e mesclagem (lógica pura).

Um deck salvo é um dict {"nome": str, "jogo": "Magic"|"Pokémon", "lista": str},
onde "lista" é o texto colado pelo usuário (uma carta por linha).
O arquivo exportado é JSON: {"app": "cardscan-tcg", "versao": 1, "decks": [...]}.
"""
import json

JOGOS = ("Magic", "Pokémon")
VERSAO = 1


class DeckInvalido(ValueError):
    """Erro de validação com mensagem pronta para mostrar ao usuário."""


def validar_deck(deck) -> dict:
    """Valida e normaliza um deck; levanta DeckInvalido se algo estiver errado."""
    if not isinstance(deck, dict):
        raise DeckInvalido("Cada deck precisa ser um objeto com nome, jogo e lista.")
    nome = str(deck.get("nome") or "").strip()
    jogo = str(deck.get("jogo") or "").strip()
    lista = str(deck.get("lista") or "").strip()
    if not nome:
        raise DeckInvalido("Dê um nome ao deck antes de salvar.")
    if jogo not in JOGOS:
        raise DeckInvalido(f"Jogo inválido: {jogo or '(vazio)'}. Use Magic ou Pokémon.")
    if not lista:
        raise DeckInvalido("A lista do deck está vazia — cole as cartas antes de salvar.")
    return {"nome": nome, "jogo": jogo, "lista": lista}


def _chave(nome: str) -> str:
    return nome.strip().casefold()


def encontrar(decks: list[dict], nome: str):
    """Retorna o deck com esse nome (sem diferenciar maiúsculas) ou None."""
    for d in decks:
        if _chave(d["nome"]) == _chave(nome):
            return d
    return None


def adicionar(decks: list[dict], novo: dict, sobrescrever: bool = False) -> list[dict]:
    """Retorna nova lista com o deck adicionado.

    Se já existir deck com o mesmo nome e sobrescrever=False, levanta
    DeckInvalido para a interface pedir confirmação.
    """
    novo = validar_deck(novo)
    existente = encontrar(decks, novo["nome"])
    if existente is not None:
        if not sobrescrever:
            raise DeckInvalido(
                f'Já existe um deck chamado "{existente["nome"]}". '
                "Confirme para sobrescrever ou escolha outro nome."
            )
        return [novo if _chave(d["nome"]) == _chave(novo["nome"]) else d for d in decks]
    return [*decks, novo]


def remover(decks: list[dict], nome: str) -> list[dict]:
    return [d for d in decks if _chave(d["nome"]) != _chave(nome)]


def exportar_json(decks: list[dict]) -> str:
    """Serializa os decks salvos para o arquivo JSON de exportação."""
    validados = [validar_deck(d) for d in decks]
    return json.dumps(
        {"app": "cardscan-tcg", "versao": VERSAO, "decks": validados},
        ensure_ascii=False,
        indent=2,
    )


def importar_json(conteudo) -> list[dict]:
    """Lê o JSON exportado (str ou bytes) e retorna os decks validados.

    Levanta DeckInvalido com mensagem amigável para arquivo inválido.
    Aceita também uma lista pura de decks, por tolerância.
    """
    if isinstance(conteudo, (bytes, bytearray)):
        try:
            conteudo = conteudo.decode("utf-8")
        except UnicodeDecodeError:
            raise DeckInvalido("O arquivo não parece ser um JSON de decks do CardScan.")
    try:
        dados = json.loads(conteudo)
    except (json.JSONDecodeError, TypeError):
        raise DeckInvalido(
            "Arquivo inválido: não consegui ler o JSON. "
            "Use um arquivo exportado pelo CardScan TCG."
        )
    if isinstance(dados, dict):
        decks = dados.get("decks")
        if not isinstance(decks, list):
            raise DeckInvalido(
                'Arquivo inválido: falta a lista "decks". '
                "Use um arquivo exportado pelo CardScan TCG."
            )
    elif isinstance(dados, list):
        decks = dados
    else:
        raise DeckInvalido("Arquivo inválido: formato de decks não reconhecido.")
    if not decks:
        raise DeckInvalido("O arquivo não contém nenhum deck.")
    validados = []
    for i, d in enumerate(decks, start=1):
        try:
            validados.append(validar_deck(d))
        except DeckInvalido as e:
            raise DeckInvalido(f"Deck nº {i} do arquivo está inválido: {e}")
    return validados


def mesclar(atuais: list[dict], importados: list[dict]) -> tuple[list[dict], list[str], list[str]]:
    """Junta importados aos atuais sem duplicar nomes.

    Retorna (decks_resultantes, nomes_adicionados, nomes_ignorados_por_duplicidade).
    """
    resultado = list(atuais)
    adicionados, ignorados = [], []
    for d in importados:
        if encontrar(resultado, d["nome"]) is not None:
            ignorados.append(d["nome"])
        else:
            resultado.append(d)
            adicionados.append(d["nome"])
    return resultado, adicionados, ignorados
