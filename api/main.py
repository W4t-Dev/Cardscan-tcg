"""API do CardScan TCG em FastAPI (começo da V6).

A ideia é a mesma do app Streamlit, só que sem tela: quem chama recebe
JSON. A busca reaproveita os adaptadores que já existem em ``src/``
(Scryfall para Magic, TCGdex para Pokémon) e a mesma busca com
fallback do app — edição exata, depois nome, depois o outro jogo.
Nada aqui muda o app atual; a API é um caminho a mais.

Como rodar (na raiz do projeto):

    pip install -r requirements-api.txt
    uvicorn api.main:app --reload

Depois abra http://localhost:8000/docs para testar no navegador.

Endpoints:
    GET /                -> apresentação curta e lista de endpoints
    GET /saude           -> {"status": "ok", ...} para conferir se subiu
    GET /cartas/buscar   -> busca uma carta pelo nome
        ?nome=Sol+Ring&jogo=magic
        ?nome=Mega+Darkrai+ex&jogo=pokemon&numero=120
        jogo aceita magic, pokemon ou auto (padrão: tenta Magic e
        cai para Pokémon se não achar). numero/total/codigo são
        opcionais e servem para pedir a edição exata, igual ao app.

Respostas da busca: 200 com a carta, 404 se não existe em nenhum
jogo, 502 se a API do jogo estiver fora do ar. Preço continua sendo
o que a fonte publica (US$); a API não inventa valor.
"""
from dataclasses import asdict
from enum import Enum

from fastapi import FastAPI, HTTPException, Query

from src import busca, magic, pokemon

VERSAO_API = "0.1.0"

app = FastAPI(
    title="CardScan TCG API",
    description="Busca de cartas de Pokémon e Magic reaproveitando o "
                "mesmo núcleo do app Streamlit.",
    version=VERSAO_API,
)


class Jogo(str, Enum):
    magic = "magic"
    pokemon = "pokemon"
    auto = "auto"


@app.get("/")
def raiz():
    return {
        "nome": "CardScan TCG API",
        "versao": VERSAO_API,
        "endpoints": {
            "saude": "GET /saude",
            "buscar_carta": "GET /cartas/buscar?nome=Sol+Ring&jogo=magic",
            "documentacao": "GET /docs",
        },
    }


@app.get("/saude")
def saude():
    return {"status": "ok", "versao_api": VERSAO_API}


@app.get("/cartas/buscar")
def buscar_carta(
    nome: str = Query(..., min_length=1, description="Nome da carta"),
    jogo: Jogo = Query(Jogo.auto, description="magic, pokemon ou auto"),
    numero: str | None = Query(
        None, description="Número do colecionador, ex.: 120"),
    total: str | None = Query(
        None, description="Total da edição, ex.: 094 em 120/094"),
    codigo: str | None = Query(
        None, description="Código do set de Magic, ex.: mh2"),
):
    # Mesmo par principal/reserva do app: o jogo escolhido manda, e o
    # outro entra como reserva para nome que existe só nele não virar
    # "não encontrada" por causa do seletor.
    if jogo is Jogo.pokemon:
        principal, reserva = pokemon, magic
    else:
        principal, reserva = magic, pokemon
    try:
        carta, usou_reserva = busca.buscar_com_fallback(
            principal, reserva, nome.strip(),
            numero=numero, total=total, codigo=codigo,
        )
    except Exception:
        # API do jogo fora do ar/timeout: erro de quem está atrás da
        # gente, não "carta não encontrada".
        raise HTTPException(
            status_code=502,
            detail="A API do jogo não respondeu agora. Tente de novo.",
        )
    if carta is None:
        raise HTTPException(
            status_code=404,
            detail=f"Carta não encontrada: {nome.strip()}",
        )
    dados = asdict(carta)
    dados["imagem_urls"] = carta.urls_imagem
    dados["usou_outro_jogo"] = usou_reserva
    return dados
