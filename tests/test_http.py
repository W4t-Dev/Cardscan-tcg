"""Testes do cliente HTTP: headers ASCII e retry com backoff (mocks)."""
import requests

from src import http


class RespostaFalsa:
    def __init__(self, status_code, headers=None):
        self.status_code = status_code
        self.headers = headers or {}


def _sem_pausa(monkeypatch):
    pausas = []
    monkeypatch.setattr(http.time, "sleep", pausas.append)
    return pausas


def test_user_agent_ascii_identificavel():
    ua = http.HEADERS["User-Agent"]
    ua.encode("ascii")  # não pode ter caractere não-ASCII
    assert "CardScanTCG" in ua
    assert "github.com/W4t-Dev/Cardscan-tcg" in ua


def test_headers_enviados(monkeypatch):
    capturado = {}

    def fake_request(metodo, url, **kwargs):
        capturado.update(kwargs)
        return RespostaFalsa(200)

    monkeypatch.setattr(http.requests, "request", fake_request)
    http.get("https://api.scryfall.com/cards/named", params={"fuzzy": "Sol Ring"})
    assert capturado["headers"]["User-Agent"].startswith("CardScanTCG/")


def test_retry_em_429_depois_sucesso(monkeypatch):
    pausas = _sem_pausa(monkeypatch)
    respostas = [RespostaFalsa(429), RespostaFalsa(200)]
    monkeypatch.setattr(http.requests, "request", lambda *a, **k: respostas.pop(0))
    resp = http.get("https://api.scryfall.com/cards/named")
    assert resp.status_code == 200
    assert len(pausas) == 1


def test_retry_respeita_retry_after(monkeypatch):
    pausas = _sem_pausa(monkeypatch)
    respostas = [RespostaFalsa(503, {"Retry-After": "2"}), RespostaFalsa(200)]
    monkeypatch.setattr(http.requests, "request", lambda *a, **k: respostas.pop(0))
    http.get("https://api.scryfall.com/cards/named")
    assert pausas == [2.0]


def test_sem_retry_em_404(monkeypatch):
    pausas = _sem_pausa(monkeypatch)
    chamadas = []

    def fake_request(*a, **k):
        chamadas.append(1)
        return RespostaFalsa(404)

    monkeypatch.setattr(http.requests, "request", fake_request)
    resp = http.get("https://api.scryfall.com/cards/named")
    assert resp.status_code == 404
    assert len(chamadas) == 1 and pausas == []


def test_retry_erro_conexao_e_desiste(monkeypatch):
    pausas = _sem_pausa(monkeypatch)

    def fake_request(*a, **k):
        raise requests.ConnectionError("sem rede")

    monkeypatch.setattr(http.requests, "request", fake_request)
    try:
        http.get("https://api.scryfall.com/cards/named")
        assert False, "deveria levantar ConnectionError"
    except requests.ConnectionError:
        pass
    assert len(pausas) == http.TENTATIVAS - 1
