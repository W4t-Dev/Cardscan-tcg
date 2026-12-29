"""Cliente HTTP compartilhado: headers válidos e retry com backoff.

A Scryfall exige um User-Agent identificável (ASCII), recomenda o Accept
abaixo (o filtro de tráfego dela barra alguns clientes sem ele) e pede no
máximo ~10 requisições/segundo. Em 429/5xx ou erro de conexão, tentamos de novo
com pausa curta antes de desistir.
"""
import time

import requests

HEADERS = {
    "User-Agent": "CardScanTCG/1.0 (+https://github.com/W4t-Dev/Cardscan-tcg)",
    "Accept": "application/json;q=0.9,*/*;q=0.8",
}

TENTATIVAS = 3
STATUS_RETRY = {429, 500, 502, 503, 504}


def _pausa(resposta, tentativa: int) -> float:
    """Backoff curto; respeita Retry-After (limitado a 5s) quando presente."""
    if resposta is not None:
        retry_after = resposta.headers.get("Retry-After")
        if retry_after:
            try:
                return min(float(retry_after), 5.0)
            except ValueError:
                pass
    return 0.5 * (2 ** tentativa)  # 0.5s, 1s, 2s


def requisitar(metodo: str, url: str, **kwargs) -> requests.Response:
    """GET/POST com headers padrão e retry em 429/5xx/erro de conexão."""
    kwargs.setdefault("headers", HEADERS)
    kwargs.setdefault("timeout", 10)
    ultimo_erro = None
    for tentativa in range(TENTATIVAS):
        try:
            resposta = requests.request(metodo, url, **kwargs)
        except requests.RequestException as erro:
            ultimo_erro = erro
            if tentativa < TENTATIVAS - 1:
                time.sleep(_pausa(None, tentativa))
                continue
            raise
        if resposta.status_code in STATUS_RETRY and tentativa < TENTATIVAS - 1:
            time.sleep(_pausa(resposta, tentativa))
            continue
        return resposta
    raise ultimo_erro  # inalcançável, mas mantém o fluxo explícito


def get(url: str, **kwargs) -> requests.Response:
    return requisitar("GET", url, **kwargs)


def post(url: str, **kwargs) -> requests.Response:
    return requisitar("POST", url, **kwargs)
