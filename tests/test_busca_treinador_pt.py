"""Treinador em português na busca manual (bug real 01/01/2027).

Igor buscou "Radar Tecnológico" (e sem acento) e o app respondeu
"Carta não encontrada": o catálogo pt-br da TCGdex é só o TCG
Pocket e não tem a carta; o português das cartas físicas fica em
/pt. Além disso, a busca da TCGdex é sensível a acento.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import pokemon


class RespostaFalsa:
    def __init__(self, dados, status=200):
        self._dados, self.status_code, self.headers = dados, status, {}

    def json(self):
        return self._dados

    def raise_for_status(self):
        if self.status_code >= 400:
            raise Exception(f"HTTP {self.status_code}")


_IMPRESSOES = [
    {"id": "sv08.5-130", "localId": "130", "name": "Radar Tecnológico"},
    {"id": "sv04-180", "localId": "180", "name": "Radar Tecnológico"},
]


def _fake_tcgdex(monkeypatch):
    """Imita a TCGdex real: pt-br sem a carta, /pt com, acento importa."""
    def fake_get(url, **kwargs):
        nome = kwargs.get("params", {}).get("name")
        if "/cards/" in url:  # detalhes
            assert "/pt/cards/" in url
            local = url.rsplit("-", 1)[-1]
            return RespostaFalsa({
                "name": "Radar Tecnológico",
                "set": {"name": "Evoluções Prismáticas",
                        "cardCount": {"official": 131, "total": 180}},
                "rarity": "Incomum",
                "localId": local,
                "image": f"https://assets.tcgdex.net/pt/sv/sv08.5/{local}",
                "category": "Trainer",
                "types": [],
            })
        if "/pt/cards" in url:
            if nome == "Radar Tecnológico":
                return RespostaFalsa(_IMPRESSOES)
            if nome == "Radar":
                return RespostaFalsa(_IMPRESSOES + [
                    {"id": "sm10-169", "localId": "169",
                     "name": "Radar Eletromagnético"},
                ])
            return RespostaFalsa([])  # "Tecnologico" sem acento: vazio
        return RespostaFalsa([])  # pt-br (Pocket) e inglês sem o nome pt

    monkeypatch.setattr(pokemon.http, "get", fake_get)


def test_radar_tecnologico_com_acento(monkeypatch):
    _fake_tcgdex(monkeypatch)
    carta = pokemon.buscar_carta("Radar Tecnológico")
    assert carta is not None
    assert carta.nome == "Radar Tecnológico"
    assert carta.tipo == "Trainer"


def test_radar_tecnologico_sem_acento(monkeypatch):
    _fake_tcgdex(monkeypatch)
    carta = pokemon.buscar_carta("Radar Tecnologico")
    assert carta is not None
    assert carta.nome == "Radar Tecnológico"


def test_radar_tecnologico_edicao_exata(monkeypatch):
    _fake_tcgdex(monkeypatch)
    carta = pokemon.buscar_carta("Radar Tecnologico", numero="180")
    assert carta is not None
    assert carta.numero.startswith("180")


def test_nome_inexistente_continua_none(monkeypatch):
    _fake_tcgdex(monkeypatch)
    assert pokemon.buscar_carta("Carta Que Nao Existe") is None
