"""Preço no Brasil (menor preço à venda em R$) via API pública da MYP Cards.

Fonte escolhida depois de pesquisar as opções brasileiras (31/12/2026):

- LigaMagic/LigaPokémon: não publicam API oficial para terceiros. Os
  serviços que vendem esses dados (ex.: ReefAPI) raspam os sites da Liga
  e exigem chave paga; raspar por conta própria esbarra nos termos da
  Liga. Fica como caminho futuro só com parceria/autorização.
- MYP Cards: tem API pública documentada
  (https://mypcards.github.io/mypcards-api/ e o swagger.yaml no GitHub
  MYPCards/mypcards-api). Sem token ela já devolve ``min_price`` (menor
  preço à venda em BRL, com a condição dessa cópia); o detalhe por
  idioma/impressão em condição NM (``prices``) e limites maiores pedem
  token, obtido com conta + solicitação aprovada em
  https://mypcards.com/acesso-api. Se um dia houver token, basta pôr
  ``MYPCARDS_API_TOKEN`` no ambiente/secrets — nenhum código muda.
- Termos da API: atribuição visível à MYP Cards com link onde o preço
  aparece; sem token, 10 requisições/minuto e 300/dia por IP. Por isso
  aqui é 1 chamada por carta, sem retry (429 não se repete) e a tela
  guarda o resultado na sessão/cache de sucesso.

Honestidade do casamento: o preço só aparece se a impressão casar
(número do colecionador e/ou edição). Impressão exata sem oferta devolve
"sem_oferta" — nunca empresta o preço de outra edição. Ambiguidade
também devolve sem preço, em vez de chutar.
"""
import os
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import quote

import requests

from src import http

BASE = "https://mypcards.com/api/v1"
FONTE = "MYP Cards"
LINK_FONTE = "https://mypcards.com"
SLUGS = {"magic": "magic", "pokemon": "pokemon", "pokémon": "pokemon"}

# Status possíveis do resultado: "ok", "sem_oferta" (impressão achada,
# ninguém vendendo), "nao_encontrado" (sem casamento seguro) e
# "indisponivel" (rede/429/erro — tentar de novo numa próxima busca).


@dataclass
class PrecoBR:
    """Preço brasileiro de uma impressão, sempre com fonte e data."""

    valor_brl: float
    fonte: str = FONTE
    moeda: str = "BRL"
    condicao: str | None = None       # condição da cópia mais barata (NM/SP/MP/HP/DM)
    edicao: str | None = None         # edição como a fonte nomeia
    link: str | None = None           # página do produto na fonte
    data_consulta: str | None = None  # ISO AAAA-MM-DD do dia da consulta
    # Menor preço NM por idioma/impressão (só vem com token na API).
    precos_nm: list = field(default_factory=list)

    @property
    def menor_nm(self):
        """(valor, idioma, impressão) do NM mais barato, se a fonte mandou."""
        if not self.precos_nm:
            return None
        return min(self.precos_nm, key=lambda item: item[0])


def _normalizar(texto) -> str:
    texto = unicodedata.normalize("NFKD", str(texto or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", texto.casefold()).strip()


def _numero_norm(valor) -> str | None:
    """'006/165' -> '6'; 'TG12' -> 'tg12'; '0146' -> '146'."""
    texto = str(valor or "").split("/")[0].strip().casefold()
    texto = re.sub(r"[^a-z0-9]", "", texto)
    if not texto:
        return None
    digitos = re.sub(r"\D", "", texto).lstrip("0") or "0"
    letras = re.sub(r"\d", "", texto)
    return f"{letras}{digitos}"


def _numero_do_produto(produto: dict) -> str | None:
    """Número do colecionador a partir do card_code da MYP Cards.

    Ex.: 'magic_m10_0146' -> '146'; 'pokemon_obf_125/197' -> '125';
    'pokemon_svp_056' -> '56'.
    """
    codigo = str(produto.get("card_code") or "")
    if "_" not in codigo:
        return None
    return _numero_norm(codigo.rsplit("_", 1)[-1])


def _edicao_casa(produto: dict, edicao) -> bool:
    alvo = _normalizar(edicao)
    if not alvo:
        return False
    for campo in ("edition_pt", "edition_en"):
        nome = _normalizar(produto.get(campo))
        if nome and (nome == alvo or alvo in nome or nome in alvo):
            return True
    return False


def escolher_produto(produtos, edicao=None, numero=None):
    """A impressão certa entre as de mesmo nome, ou None se ambíguo.

    Regras (nunca chutar preço de outra impressão):
    - com número: só entram as do mesmo número; entre elas, a edição
      desempata. Número único casa mesmo se o nome da edição diferir
      entre as fontes (ex.: TCGdex '151' x MYP 'Escarlate e Violeta: 151'
      casa por conter; já um nome totalmente diferente não bloqueia um
      número que só existe numa impressão).
    - sem número: só casa se a edição deixar uma única candidata, ou se
      houver uma única impressão no total.
    """
    produtos = [p for p in (produtos or []) if isinstance(p, dict)]
    if not produtos:
        return None
    numero_alvo = _numero_norm(numero)
    if numero_alvo:
        com_numero = [
            p for p in produtos if _numero_do_produto(p) == numero_alvo
        ]
        if not com_numero:
            return None
        if len(com_numero) == 1:
            return com_numero[0]
        com_edicao = [p for p in com_numero if _edicao_casa(p, edicao)]
        return com_edicao[0] if len(com_edicao) == 1 else None
    if edicao:
        com_edicao = [p for p in produtos if _edicao_casa(p, edicao)]
        if len(com_edicao) == 1:
            return com_edicao[0]
        if com_edicao:
            return None  # mesma edição, vários números: ambíguo
    return produtos[0] if len(produtos) == 1 else None


def _preco_float(valor) -> float | None:
    try:
        preco = float(valor)
    except (TypeError, ValueError):
        return None
    return preco if preco > 0 else None


def _para_preco_br(produto: dict, hoje: str) -> PrecoBR | None:
    valor = _preco_float(produto.get("min_price"))
    if valor is None:
        return None
    precos_nm = []
    for item in produto.get("prices") or []:
        if not isinstance(item, dict):
            continue
        preco_nm = _preco_float(item.get("min_price"))
        if preco_nm is not None:
            precos_nm.append((
                preco_nm,
                item.get("language") or "",
                item.get("printing") or "",
            ))
    return PrecoBR(
        valor_brl=valor,
        condicao=produto.get("min_price_condition") or None,
        edicao=produto.get("edition_pt") or produto.get("edition_en") or None,
        link=produto.get("link") or LINK_FONTE,
        data_consulta=hoje,
        precos_nm=precos_nm,
    )


class MypCardsFonte:
    """Adaptador da API pública da MYP Cards (interface de fonte de preço BR).

    Outra fonte futura (parceria com a Liga, loja com API/afiliado) só
    precisa devolver o mesmo formato: {"status": ..., "preco": PrecoBR|None}.
    """

    nome = FONTE

    def __init__(self, token=None, get=None, timeout=8):
        # Token é opcional: sem ele a API devolve o menor preço igual,
        # com limite menor e sem o detalhe NM. Nunca pedir/guardar a
        # chave no código — ambiente/secrets, se um dia existir.
        self.token = token if token is not None else os.environ.get(
            "MYPCARDS_API_TOKEN"
        )
        self._get = get or requests.get
        self.timeout = timeout

    def _consultar(self, slug: str, nome: str):
        """Lista de produtos do nome exato, ou None se a fonte falhar.

        Uma chamada só, sem retry: o limite sem token é 10/min e
        300/dia por IP, e repetir 429 só piora.
        """
        headers = dict(http.HEADERS)
        if self.token:
            headers["X-Api-Token"] = self.token
        url = f"{BASE}/{slug}/carta/{quote(nome.strip(), safe='')}"
        try:
            resposta = self._get(url, headers=headers, timeout=self.timeout)
        except requests.RequestException:
            return None
        if resposta.status_code != 200:
            return None
        try:
            dados = resposta.json()
        except ValueError:
            return None
        cartas = dados.get("cards") if isinstance(dados, dict) else None
        return cartas if isinstance(cartas, list) else None

    def buscar(self, jogo, nome, edicao=None, numero=None, hoje=None) -> dict:
        slug = SLUGS.get(_normalizar(jogo).replace(" ", ""))
        if not slug or not str(nome or "").strip():
            return {"status": "nao_encontrado", "preco": None}
        produtos = self._consultar(slug, nome)
        if produtos is None:
            return {"status": "indisponivel", "preco": None}
        if not produtos and " // " in nome:
            # Carta dupla do Magic: a Scryfall nomeia "A // B"; a MYP
            # pode cadastrar só pela primeira face.
            produtos = self._consultar(slug, nome.split(" // ")[0])
            if produtos is None:
                return {"status": "indisponivel", "preco": None}
        produto = escolher_produto(produtos, edicao=edicao, numero=numero)
        if produto is None:
            return {"status": "nao_encontrado", "preco": None}
        preco = _para_preco_br(produto, hoje or date.today().isoformat())
        if preco is None:
            return {"status": "sem_oferta", "preco": None}
        return {"status": "ok", "preco": preco}


def buscar_preco_br(jogo, nome, edicao=None, numero=None, token=None,
                    get=None, hoje=None) -> dict:
    """Preço no Brasil da carta; nunca levanta exceção para a tela."""
    try:
        return MypCardsFonte(token=token, get=get).buscar(
            jogo, nome, edicao=edicao, numero=numero, hoje=hoje
        )
    except Exception:
        return {"status": "indisponivel", "preco": None}


def formatar_data(iso) -> str:
    """'2026-12-31' -> '31/12/2026'; entrada estranha volta como veio."""
    texto = str(iso or "")
    partes = texto.split("-")
    if len(partes) == 3 and all(p.isdigit() for p in partes):
        return f"{partes[2]}/{partes[1]}/{partes[0]}"
    return texto
