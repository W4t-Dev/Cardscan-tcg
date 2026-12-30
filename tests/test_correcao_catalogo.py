"""Correção do nome lido por OCR contra o catálogo (mocks, sem rede)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import correcao, magic, pokemon


class RespostaFalsa:
    def __init__(self, dados, status=200):
        self._dados, self.status_code, self.headers = dados, status, {}

    def json(self):
        return self._dados

    def raise_for_status(self):
        if self.status_code >= 400:
            raise Exception(f"HTTP {self.status_code}")


def test_similaridade_e_ordenacao():
    assert correcao.similaridade("Lightnng Bolt", "Lightning Bolt") > 0.9
    assert correcao.similaridade("E. É a ES Pos à", "Sol Ring") < 0.52
    sugestoes = correcao.ordenar_sugestoes(
        ["Pikachv"], ["Charizard", "Pikachu", "Pikachu V"]
    )
    assert sugestoes[0] == "Pikachu"


def test_exato_do_candidato_principal_vence_exato_posterior():
    # Teste com 100 cartas: leitura principal exata e variante posterior
    # "rat" faziam "Rat" empatar em 1.0 e vencer no alfabético.
    sugestoes = correcao.ordenar_sugestoes(
        ["The Revelations of Ezio", "Saga enters", "rat"],
        ["Rat", "The Revelations of Ezio", "Solstice Revelations"],
    )
    assert sugestoes[0] == "The Revelations of Ezio"


def test_consultas_candidato_prefixos():
    consultas = correcao.consultas_candidato("Lightnng Bolt")
    assert consultas[0] == "Lightnng Bolt"
    assert "Lightnng" in consultas
    assert "Ligh" in consultas


def test_consultas_incluem_palavra_certa_quando_comeco_erra():
    # Teste com cartas aleatórias: Magnetic Web (Tempest) foi lida
    # "ignetic Web" — a palavra "Web" sozinha acha a carta.
    consultas = correcao.consultas_candidato("ignetic Web. Fer")
    assert "Web" in consultas


def test_nome_oficial_dentro_da_leitura_com_ruido_vence():
    # Teste com cartas aleatórias: Jolteon foi lida "foice" numa
    # variante e "Kap Jolteon N07" em outra; a sugestão certa tem
    # que vencer a parecida com a leitura errada.
    sugestoes = correcao.ordenar_sugestoes(
        ["foice", "Kap Jolteon N07", "Pm iotcon — gol"],
        ["Froakie", "Dark Jolteon", "Jolteon", "Jolteon V"],
    )
    assert sugestoes[0] == "Jolteon"


def test_magic_sugere_por_autocomplete_e_fuzzy(monkeypatch):
    monkeypatch.setattr(magic.time, "sleep", lambda *_: None)
    chamadas = []

    def fake_get(url, **kwargs):
        chamadas.append((url, kwargs.get("params", {})))
        if url.endswith("/cards/autocomplete"):
            q = kwargs["params"]["q"]
            if q == "Ligh":
                return RespostaFalsa({"data": ["Lightning Bolt", "Lightning Helix"]})
            return RespostaFalsa({"data": []})
        if url.endswith("/cards/search"):
            return RespostaFalsa({"data": []})
        assert url.endswith("/cards/named")
        assert kwargs["params"] == {"fuzzy": "Lightnng Bolt"}
        return RespostaFalsa({"name": "Lightning Bolt"})

    monkeypatch.setattr(magic.http, "get", fake_get)
    sugestoes = magic.sugerir_nomes(["Lightnng Bolt"])
    assert sugestoes[0] == "Lightning Bolt"
    assert any("/cards/autocomplete" in url for url, _p in chamadas)


def test_magic_sugere_na_fonte_alternativa_se_scryfall_bloquear(monkeypatch):
    monkeypatch.setattr(magic.time, "sleep", lambda *_: None)

    def fake_get(url, **kwargs):
        if "scryfall" in url:
            return RespostaFalsa({}, 403)
        return RespostaFalsa({"cards": [{"name": "Sol Ring"},
                                         {"name": "Sol Talisman"}]})

    monkeypatch.setattr(magic.http, "get", fake_get)
    assert magic.sugerir_nomes(["Sol Rlng"])[0] == "Sol Ring"


def test_pokemon_sugere_por_prefixo_na_tcgdex(monkeypatch):
    monkeypatch.setattr(pokemon.time, "sleep", lambda *_: None)
    monkeypatch.setattr(pokemon, "_nomes_en_cache", [])

    def fake_get(url, **kwargs):
        assert "api.tcgdex.net" in url
        if kwargs.get("params", {}).get("name") == "Pika":
            return RespostaFalsa([
                {"id": "x-1", "name": "Pikachu"},
                {"id": "x-2", "name": "Pikachu V"},
                {"id": "x-3", "name": "Charizard"},
            ])
        return RespostaFalsa([])

    monkeypatch.setattr(pokemon.http, "get", fake_get)
    sugestoes = pokemon.sugerir_nomes(["Pikachv"])
    assert sugestoes[0] == "Pikachu"
    assert "Charizard" not in sugestoes


def test_pokemon_leitura_torta_de_carta_dourada(monkeypatch):
    # Foto real da Mega Darkrai ex dourada: o OCR lê perto, nunca exato,
    # e a carta nem existe no catálogo pt-br. A comparação com o
    # catálogo completo em inglês é o que acerta o nome oficial.
    monkeypatch.setattr(pokemon.time, "sleep", lambda *_: None)
    monkeypatch.setattr(pokemon, "_nomes_en_cache", None)
    catalogo = [
        {"id": "me05-120", "name": "Mega Darkrai ex"},
        {"id": "x-2", "name": "Mega Dragonite ex"},
        {"id": "x-3", "name": "Darkrai VSTAR"},
        {"id": "x-4", "name": "Charizard"},
    ]

    def fake_get(url, **kwargs):
        if url.endswith("/en/cards") and "params" not in kwargs:
            return RespostaFalsa(catalogo)
        return RespostaFalsa([])  # pt-br não tem a carta

    monkeypatch.setattr(pokemon.http, "get", fake_get)
    sugestoes = pokemon.sugerir_nomes(
        ["fega Darkeral 0", "depa Darkrai EX gro", "Mega Darkralo 4 et"]
    )
    assert sugestoes[0] == "Mega Darkrai ex"


def test_pokemon_busca_cai_para_catalogo_em_ingles(monkeypatch):
    chamadas = []

    def fake_get(url, **kwargs):
        chamadas.append(url)
        if "/pt-br/cards" in url:
            return RespostaFalsa([])
        if url.endswith("/en/cards"):
            return RespostaFalsa([
                {"id": "me05-048", "name": "Mega Darkrai ex"},
                {"id": "me05-120", "name": "Mega Darkrai ex"},
            ])
        assert url.endswith("/en/cards/me05-048")
        return RespostaFalsa({
            "name": "Mega Darkrai ex",
            "set": {"name": "Pitch Black"},
            "rarity": "Double rare",
            "localId": "048",
            "category": "Pokemon",
            "types": ["Darkness"],
        })

    monkeypatch.setattr(pokemon.http, "get", fake_get)
    carta = pokemon.buscar_carta("Mega Darkrai ex")
    assert carta.nome == "Mega Darkrai ex"
    assert carta.edicao == "Pitch Black"
    assert any("/pt-br/" in url for url in chamadas)


def test_sugestao_sem_candidatos_nao_chama_api(monkeypatch):
    def explode(*a, **k):
        raise AssertionError("não deveria chamar a API")

    monkeypatch.setattr(magic.http, "get", explode)
    monkeypatch.setattr(pokemon.http, "get", explode)
    assert magic.sugerir_nomes([]) == []
    assert pokemon.sugerir_nomes([]) == []


def test_nome_sem_sufixo_ex_sugere_nome_oficial_completo():
    # Print real: OCR leu "Mega Darkrai" sem o "ex".
    from src import correcao

    sugestoes = correcao.ordenar_sugestoes(
        ["Mega Darkrai"],
        ["Darkrai", "Mega Darkrai ex", "Mega Gyarados ex", "Darkrai V"],
    )
    assert sugestoes[0] == "Mega Darkrai ex"


def test_magic_sugere_por_busca_de_palavra(monkeypatch):
    # Leitura "Icher Ghoul": o autocomplete de "Ghoul" corta em 20
    # nomes e não traz "Sepulcher Ghoul"; a busca name:ghoul traz.
    monkeypatch.setattr(magic.time, "sleep", lambda *_: None)

    def fake_get(url, **kwargs):
        if url.endswith("/cards/autocomplete"):
            return RespostaFalsa({"data": ["Ashen Ghoul", "Barrow Ghoul"]})
        if url.endswith("/cards/search"):
            assert "name:ghoul" in kwargs["params"]["q"]
            return RespostaFalsa({"data": [
                {"name": "Ashen Ghoul"}, {"name": "Sepulcher Ghoul"},
                {"name": "Barrow Ghoul"}]})
        return RespostaFalsa({}, 404)

    monkeypatch.setattr(magic.http, "get", fake_get)
    assert magic.sugerir_nomes(["Icher Ghoul"])[0] == "Sepulcher Ghoul"
