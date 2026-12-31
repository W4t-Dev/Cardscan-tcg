"""Scan em lote: lista de cartas escaneadas (lógica pura, sem Streamlit).

Um item da lista é um dict:
    {"id": str, "nome": str, "jogo": "Magic"|"Pokémon", "edicao": str,
     "raridade": str, "numero": str|None, "quantidade": int,
     "preco_usd": float|None, "preco_brl": float|None,
     "fonte": str|None, "foto_hash": str|None, "origem": "foto"|"busca"}

O preço em R$ é o valor convertido no momento em que a carta entrou na
lista (a cotação do dia pode mudar depois; a lista não muda sozinha).
Item sem preço entra na lista igual, mas fica fora do total — a
interface avisa quantos estão sem preço.

Exportações:
- CSV para Excel brasileiro: separador ";", decimal com vírgula e BOM
  UTF-8 (sem o BOM o Excel abre "Pokémon" e "Edição" com caracteres
  quebrados).
- JSON estruturado e reimportável (importar_json lê o que
  exportar_json escreveu).
"""
import csv
import hashlib
import io
import json
import uuid

JOGOS = ("Magic", "Pokémon")
VERSAO = 1
QUANTIDADE_MAXIMA = 999


class ListaInvalida(ValueError):
    """Erro de validação com mensagem pronta para mostrar ao usuário."""


def hash_foto(conteudo: bytes | None) -> str | None:
    """Identidade da foto para não adicionar a mesma foto duas vezes."""
    if not conteudo:
        return None
    return hashlib.sha256(conteudo).hexdigest()


def _preco(valor):
    if valor is None:
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return round(numero, 2) if numero > 0 else None


def _quantidade(valor) -> int:
    try:
        qtd = int(valor)
    except (TypeError, ValueError):
        qtd = 1
    return max(1, min(QUANTIDADE_MAXIMA, qtd))


def validar_item(item) -> dict:
    """Valida e normaliza um item; levanta ListaInvalida se inválido."""
    if not isinstance(item, dict):
        raise ListaInvalida("Cada item da lista precisa ser um objeto com o nome da carta.")
    nome = str(item.get("nome") or "").strip()
    if not nome:
        raise ListaInvalida("Item sem nome de carta não entra na lista.")
    jogo = str(item.get("jogo") or "").strip()
    # Aceita o valor interno da Carta ("magic"/"pokemon") e o de tela.
    jogo = {"magic": "Magic", "pokemon": "Pokémon", "pokémon": "Pokémon"}.get(
        jogo.casefold(), jogo
    )
    if jogo not in JOGOS:
        raise ListaInvalida(f"Jogo inválido: {jogo or '(vazio)'}. Use Magic ou Pokémon.")
    numero = item.get("numero")
    return {
        "id": str(item.get("id") or uuid.uuid4().hex),
        "nome": nome,
        "jogo": jogo,
        "edicao": str(item.get("edicao") or "").strip(),
        "raridade": str(item.get("raridade") or "").strip(),
        "numero": str(numero).strip() if numero not in (None, "") else None,
        "quantidade": _quantidade(item.get("quantidade", 1)),
        "preco_usd": _preco(item.get("preco_usd")),
        "preco_brl": _preco(item.get("preco_brl")),
        "fonte": (str(item["fonte"]).strip() if item.get("fonte") else None),
        "foto_hash": (str(item["foto_hash"]) if item.get("foto_hash") else None),
        "origem": item.get("origem") if item.get("origem") in ("foto", "busca") else "busca",
    }


def item_de_carta(carta, preco_brl=None, quantidade=1, foto_hash=None,
                  origem="busca") -> dict:
    """Monta o item da lista a partir de uma Carta (src/carta.py)."""
    return validar_item({
        "nome": getattr(carta, "nome", ""),
        "jogo": getattr(carta, "jogo", ""),
        "edicao": getattr(carta, "edicao", ""),
        "raridade": getattr(carta, "raridade", ""),
        "numero": getattr(carta, "numero", None),
        "quantidade": quantidade,
        "preco_usd": getattr(carta, "preco_usd", None),
        "preco_brl": preco_brl,
        "fonte": getattr(carta, "fonte", None),
        "foto_hash": foto_hash,
        "origem": origem,
    })


def _chave_carta(item: dict) -> tuple:
    """Mesma carta = mesmo nome, jogo, edição e número (sem caixa)."""
    return (
        item["nome"].casefold(),
        item["jogo"].casefold(),
        item["edicao"].casefold(),
        (item["numero"] or "").casefold(),
    )


def adicionar(lista: list[dict], novo: dict) -> tuple[list[dict], str]:
    """Adiciona um item sem mexer na lista original.

    Retorna (nova_lista, resultado), onde resultado é:
    - "adicionado": carta nova na lista;
    - "quantidade_aumentada": a mesma carta já estava (outra foto ou
      busca manual) — soma na quantidade em vez de repetir a linha;
    - "foto_duplicada": a MESMA foto já tinha entrado para essa carta
      (toque duplo / reenvio acidental) — nada muda; quem tem duas
      cópias fotografa a segunda ou usa o botão + da lista.
    """
    novo = validar_item(novo)
    resultado = [dict(item) for item in lista]
    for item in resultado:
        if _chave_carta(item) != _chave_carta(novo):
            continue
        if novo["foto_hash"] and item.get("foto_hash") == novo["foto_hash"]:
            return resultado, "foto_duplicada"
        item["quantidade"] = _quantidade(item["quantidade"] + novo["quantidade"])
        # Se a linha antiga estava sem preço e a nova leitura tem, usa o novo.
        if item["preco_brl"] is None and novo["preco_brl"] is not None:
            item["preco_brl"] = novo["preco_brl"]
            item["preco_usd"] = novo["preco_usd"]
        if novo["foto_hash"]:
            item["foto_hash"] = novo["foto_hash"]
        return resultado, "quantidade_aumentada"
    resultado.append(novo)
    return resultado, "adicionado"


def remover(lista: list[dict], item_id: str) -> list[dict]:
    return [dict(item) for item in lista if item["id"] != item_id]


def definir_quantidade(lista: list[dict], item_id: str, quantidade) -> list[dict]:
    """Muda a quantidade de um item (mínimo 1; remover é outro botão)."""
    nova = []
    for item in lista:
        item = dict(item)
        if item["id"] == item_id:
            item["quantidade"] = _quantidade(quantidade)
        nova.append(item)
    return nova


def ajustar_quantidade(lista: list[dict], item_id: str, delta: int) -> list[dict]:
    for item in lista:
        if item["id"] == item_id:
            return definir_quantidade(
                lista, item_id, item["quantidade"] + delta
            )
    return [dict(item) for item in lista]


def limpar() -> list[dict]:
    return []


def totais(lista: list[dict]) -> dict:
    """Total só dos itens com preço; os sem preço são contados à parte."""
    total_brl = 0.0
    total_usd = 0.0
    cartas = 0
    com_preco = 0
    sem_preco = 0
    for item in lista:
        qtd = item["quantidade"]
        cartas += qtd
        if item["preco_brl"] is not None:
            total_brl += item["preco_brl"] * qtd
            com_preco += qtd
        else:
            sem_preco += qtd
        if item["preco_usd"] is not None:
            total_usd += item["preco_usd"] * qtd
    return {
        "total_brl": round(total_brl, 2),
        "total_usd": round(total_usd, 2),
        "total_cartas": cartas,
        "total_itens": len(lista),
        "cartas_com_preco": com_preco,
        "cartas_sem_preco": sem_preco,
    }


def formatar_brl(valor) -> str:
    """1234.5 -> 'R$ 1.234,50' (padrão brasileiro)."""
    if valor is None:
        return "—"
    texto = f"{float(valor):,.2f}"
    return "R$ " + texto.replace(",", "X").replace(".", ",").replace("X", ".")


def _decimal_csv(valor) -> str:
    """1234.5 -> '1234,50': decimal com vírgula, sem separador de milhar,
    para o Excel brasileiro ler como número."""
    if valor is None:
        return ""
    return f"{float(valor):.2f}".replace(".", ",")


def exportar_csv(lista: list[dict]) -> bytes:
    """CSV p/ Excel brasileiro: ';', decimal com vírgula, BOM UTF-8."""
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";", lineterminator="\r\n")
    escritor.writerow([
        "Carta", "Jogo", "Edição", "Número", "Raridade", "Quantidade",
        "Preço unitário (R$)", "Subtotal (R$)", "Preço unitário (US$)",
    ])
    for item in lista:
        preco = item["preco_brl"]
        escritor.writerow([
            item["nome"],
            item["jogo"],
            item["edicao"],
            item["numero"] or "",
            item["raridade"],
            item["quantidade"],
            _decimal_csv(preco),
            _decimal_csv(preco * item["quantidade"] if preco is not None else None),
            _decimal_csv(item["preco_usd"]),
        ])
    # utf-8-sig grava o BOM que o Excel precisa p/ abrir os acentos.
    return saida.getvalue().encode("utf-8-sig")


def exportar_json(lista: list[dict]) -> str:
    """JSON estruturado da lista (reimportável por importar_json)."""
    itens = []
    for item in lista:
        validado = validar_item(item)
        itens.append({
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
        })
    return json.dumps(
        {
            "app": "cardscan-tcg",
            "tipo": "lista-scan",
            "versao": VERSAO,
            "totais": totais(lista),
            "itens": itens,
        },
        ensure_ascii=False,
        indent=2,
    )


def importar_json(conteudo) -> list[dict]:
    """Lê o JSON exportado (str ou bytes) e devolve os itens validados.

    Levanta ListaInvalida com mensagem amigável para arquivo inválido.
    Aceita também uma lista pura de itens, por tolerância.
    """
    if isinstance(conteudo, (bytes, bytearray)):
        try:
            conteudo = conteudo.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ListaInvalida("O arquivo não parece ser um JSON da lista do CardScan.")
    try:
        dados = json.loads(conteudo)
    except (json.JSONDecodeError, TypeError):
        raise ListaInvalida(
            "Arquivo inválido: não consegui ler o JSON. "
            "Use um arquivo exportado pelo CardScan TCG."
        )
    if isinstance(dados, dict):
        itens = dados.get("itens")
        if not isinstance(itens, list):
            raise ListaInvalida(
                'Arquivo inválido: falta a lista "itens". '
                "Use um arquivo exportado pelo CardScan TCG."
            )
    elif isinstance(dados, list):
        itens = dados
    else:
        raise ListaInvalida("Arquivo inválido: formato da lista não reconhecido.")
    if not itens:
        raise ListaInvalida("O arquivo não contém nenhuma carta.")
    validados = []
    for i, item in enumerate(itens, start=1):
        try:
            validados.append(validar_item(item))
        except ListaInvalida as e:
            raise ListaInvalida(f"Item nº {i} do arquivo está inválido: {e}")
    return validados


def mesclar(atuais: list[dict], importados: list[dict]) -> list[dict]:
    """Junta itens importados à lista atual somando quantidades."""
    resultado = [dict(item) for item in atuais]
    for item in importados:
        # Importado não traz foto: nunca cai em "foto_duplicada".
        resultado, _ = adicionar(resultado, {**item, "foto_hash": None})
    return resultado
