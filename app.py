"""CardScan TCG — identificação de cartas e análise de decks (Streamlit).

Rode com: streamlit run app.py
"""
import hashlib
import html
import os
import tempfile
import uuid

import requests
import streamlit as st
import streamlit.components.v1 as components

from src import busca, colecao, correcao, cotacao, deck, decks_salvos, imagem, lista_scan, magic, ocr, pokemon, preco_br, visao_ia
from src import recarregar as _recarregar

# O Streamlit Cloud reexecuta este app.py a cada deploy, mas mantém os
# módulos src.* antigos na memória do processo. Sem recarregar, o app
# novo roda com o pipeline velho: foi assim que o marcador "OCR v3"
# apareceu continuando a ler "Vlege Oates" após a correção publicada.
# Dependências primeiro; só recarrega quem mudou no disco.
try:
    import sys as _sys

    _recarregar.recarregar_todos([
        _sys.modules[nome]
        for nome in (
            "src.carta", "src.correcao", "src.http", "src.ocr", "src.busca",
            "src.cotacao", "src.imagem", "src.magic", "src.pokemon",
            "src.deck", "src.decks_salvos", "src.lista_scan", "src.colecao",
            "src.preco_br", "src.visao_ia",
        )
        if nome in _sys.modules
    ])
except Exception:
    pass

VERSAO_APP = "1.8.0"
# Versão real do módulo carregado (após o reload acima). Se mesmo assim
# vier um src.ocr antigo sem a constante, o marcador mostra v0 em vez
# de fingir a versão nova.
VERSAO_OCR_ATUAL = getattr(ocr, "VERSAO_OCR", 0)

st.set_page_config(page_title="CardScan TCG", page_icon="🃏", layout="wide")

st.markdown(
    """
    <style>
    .stApp { background: radial-gradient(1200px 600px at 50% -10%, #1c2440 0%, #0e1117 55%); }
    .hero { text-align:center; padding: 1.6rem 1rem 0.6rem; }
    .hero h1 { font-size: 3rem; margin:0; letter-spacing:.5px;
               background: linear-gradient(90deg,#f6e27a,#d4af37,#b8860b);
               -webkit-background-clip:text; -webkit-text-fill-color:transparent; }
    .hero p { color:#b8bdd0; font-size:1.05rem; margin-top:.35rem; }
    .hero .linha { width:120px; height:3px; margin:.8rem auto 0; border-radius:2px;
                   background: linear-gradient(90deg,transparent,#d4af37,transparent); }
    div[data-testid="stMetric"] { background:#1a1f2e; border:1px solid #2c3350;
        border-radius:14px; padding:.8rem 1rem; box-shadow:0 4px 18px rgba(0,0,0,.35); }
    div[data-testid="stMetricValue"] { color:#f6e27a; }
    button[data-baseweb="tab"] { font-size:1.05rem; font-weight:600; }
    .stButton > button { border-radius:999px; border:1px solid #d4af37; font-weight:600;
        min-height:2.9rem; font-size:1.05rem; }
    .carta-card { background:linear-gradient(160deg,#1a1f2e,#12172a); border:1px solid #d4af3755;
        border-radius:18px; padding:1.2rem 1.4rem; box-shadow:0 10px 30px rgba(0,0,0,.45); }
    .carta-card h2 { color:#f6e27a; margin:.1rem 0 .4rem; }
    .selo { display:inline-block; padding:.15rem .6rem; border-radius:999px; font-size:.8rem;
            background:#d4af3722; border:1px solid #d4af3766; color:#f6e27a; margin-right:.35rem; }
    /* Exemplos em linha horizontal, sem empilhar no celular */
    .st-key-exemplos [data-testid="stHorizontalBlock"] { flex-wrap: nowrap; gap: .45rem; }
    .st-key-exemplos [data-testid="stColumn"] { min-width: 0; flex: 1 1 0; }
    .st-key-exemplos .stButton > button { width: 100%; padding: .35rem .25rem;
        font-size: .85rem; white-space: normal; line-height: 1.15; }
    .carta-placeholder { aspect-ratio: 63/88; display:flex; flex-direction:column;
        align-items:center; justify-content:center; gap:.6rem; text-align:center;
        background:linear-gradient(160deg,#232a45,#141a2e); border:1px solid #d4af3766;
        border-radius:16px; padding:1.2rem; box-shadow:0 10px 30px rgba(0,0,0,.45); }
    .carta-placeholder .icone { font-size:2.6rem; }
    .carta-placeholder .nome { color:#f6e27a; font-weight:700; font-size:1.15rem; }
    .carta-placeholder .aviso { color:#b8bdd0; font-size:.85rem; }
    </style>
    <div class="hero">
      <h1>🃏 CardScan TCG</h1>
      <p>Identifique cartas de <b>Pokémon</b> e <b>Magic: The Gathering</b> e analise seus decks</p>
      <div class="linha"></div>
    </div>
    """,
    unsafe_allow_html=True,
)

class CartaNaoEncontrada(Exception):
    """Nome não existe em nenhum jogo. Levantar (em vez de devolver
    None) impede o st.cache_data de guardar o "não encontrada" por
    1h: falha transitória ou seletor no jogo errado não pode
    bloquear a próxima tentativa."""


@st.cache_data(ttl=3600, show_spinner=False)
def buscar_carta_cache(jogo: str, nome: str, numero_edicao: str = "",
                       _versao: int = 8):
    """Busca com cache de 1h — evita repetir chamadas às APIs públicas.

    Devolve (carta, usou_outro_jogo). Com número de edição (lido no
    rodapé ou digitado), pede a impressão exata; se ela não bater,
    mostra a carta pelo nome; se o nome não existir no jogo
    selecionado, tenta o outro jogo antes de dizer que não achou —
    foi o que aconteceu com "Mega Darkrai ex" + 120 buscado com o
    seletor ainda em Magic.
    """
    principal = magic if jogo == "Magic" else pokemon
    reserva = pokemon if jogo == "Magic" else magic
    parse = getattr(ocr, "parse_numero_edicao", None)
    info = parse(numero_edicao, jogo) if parse and numero_edicao else None
    numero = info.get("numero") if info else None
    total = info.get("total") if info else None
    codigo = info.get("codigo") if info else None
    buscar = getattr(busca, "buscar_com_fallback", None)
    if buscar is not None:
        carta, usou_reserva = buscar(
            principal, reserva, nome.strip(),
            numero=numero, total=total, codigo=codigo,
        )
    else:  # módulo src.busca antigo/ausente em memória
        carta, usou_reserva = principal.buscar_carta(nome.strip()), False
    if carta is None:
        raise CartaNaoEncontrada(nome)
    return carta, usou_reserva


@st.cache_data(ttl=3600, show_spinner=False)
def buscar_varias_cache(jogo: str, nomes: tuple, _versao: int = 5):
    modulo = magic if jogo == "Magic" else pokemon
    return modulo.buscar_varias(list(nomes))


@st.cache_data(ttl=3600, show_spinner=False)
def sugerir_nomes_cache(jogo: str, candidatos: tuple, _versao: int = 3):
    """Correção do nome lido no catálogo do jogo (cache de 1h).

    Módulo antigo em cache na nuvem, sem sugerir_nomes, devolve [] e a
    interface segue só com a leitura do OCR — nunca AttributeError.
    """
    modulo = magic if jogo == "Magic" else pokemon
    sugerir = getattr(modulo, "sugerir_nomes", None)
    if sugerir is None:
        return []
    return list(sugerir(list(candidatos)) or [])


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def baixar_imagem_cache(urls: tuple, _versao: int = 5):
    """Bytes da imagem baixados no servidor (cache de 24h só do sucesso).

    Falha levanta ImagemIndisponivel: o st.cache_data não guarda
    exceções, então um None transitório não fica cacheado por 24h
    bloqueando novas tentativas depois de um deploy/correção.
    """
    baixar = getattr(imagem, "baixar_ou_levantar", None)
    if baixar is not None:
        return baixar(list(urls))
    # Módulo src.imagem antigo em cache no Streamlit Cloud: usa a API velha.
    conteudo = imagem.baixar_imagem(list(urls))
    if conteudo:
        return conteudo
    raise RuntimeError("Imagem indisponível em todas as URLs candidatas")


def _resumir_url_seguro(url):
    """resumir_url com fallback local (módulo antigo em cache na nuvem)."""
    resumir = getattr(imagem, "resumir_url", None)
    if resumir is not None:
        try:
            return resumir(url)
        except Exception:
            pass
    texto = str(url)
    return texto if len(texto) <= 110 else texto[:109] + "…"


def _url_gatherer_segura(urls):
    """url_gatherer com fallback local — foi o AttributeError do print:
    o Streamlit Cloud recarregou app.py novo com src.imagem antigo em
    memória, sem a função nova."""
    buscar = getattr(imagem, "url_gatherer", None)
    if buscar is not None:
        try:
            return buscar(urls)
        except Exception:
            pass
    for url in urls or []:
        if url and str(url).startswith("https://gatherer.wizards.com/"):
            return url
    return None


def _urls_da_carta_seguro(carta):
    buscar = getattr(imagem, "urls_da_carta", None)
    if buscar is not None:
        return buscar(carta)
    urls = []
    for url in [getattr(carta, "imagem_url", None),
                *(getattr(carta, "imagem_urls", None) or [])]:
        if url and url not in urls:
            urls.append(url)
    return urls


def _buscar_gatherer_seguro(nome):
    detalhado = getattr(magic, "buscar_imagens_gatherer_detalhado", None)
    if detalhado is not None:
        return detalhado(nome)
    simples = getattr(magic, "buscar_imagens_gatherer", None)
    if simples is not None:
        return simples(nome), "consulta Gatherer (módulo antigo em cache)"
    return [], "consulta Gatherer indisponível (módulo antigo em cache)"


def _placeholder_carta(coluna, nome):
    try:
        coluna.markdown(
            '<div class="carta-placeholder"><div class="icone">🃏</div>'
            f'<div class="nome">{html.escape(str(nome))}</div>'
            '<div class="aviso">Imagem indisponível no momento</div></div>',
            unsafe_allow_html=True,
        )
    except Exception:
        pass


def _tentar_baixar(urls, tentativas):
    """Baixa via cache; em falha, acumula o diagnóstico e devolve None."""
    if not urls:
        return None
    try:
        return baixar_imagem_cache(tuple(urls))
    except Exception as erro:  # ImagemIndisponivel ou módulo antigo em cache
        if getattr(erro, "tentativas", None):
            tentativas.extend(erro.tentativas)
        else:
            tentativas.append({"url": urls[0], "resultado": f"erro {type(erro).__name__}: {erro}"[:160]})
    return None


def _diagnostico_imagem(coluna, tentativas, notas):
    """Expander discreto com cada URL tentada e o resultado (p/ print)."""
    try:
        _diagnostico_imagem_interno(coluna, tentativas, notas)
    except Exception:
        pass


def _diagnostico_imagem_interno(coluna, tentativas, notas):
    with coluna.expander("Detalhes da imagem"):
        for nota in notas:
            st.caption(nota)
        if tentativas:
            for t in tentativas:
                st.caption(f"• {_resumir_url_seguro(t.get('url', ''))} → {t.get('resultado', '?')}")
        else:
            st.caption("• Nenhuma URL de imagem foi tentada (carta sem candidatas).")


def _mostrar_imagem_carta(coluna, carta):
    """Imagem da carta: bytes do servidor, Gatherer no navegador, placeholder.

    Ordem final de tentativas:
    1. download server-side das candidatas (Scryfall CDN -> endpoint da
       API -> Gatherer já presente na carta), exibido como bytes;
    2. consulta Gatherer via magicthegathering.io e download server-side;
    3. st.image/HTML direto no navegador com a URL Gatherer https (o
       navegador do usuário pode carregar mesmo se a nuvem não baixa),
       com placeholder elegante se o navegador também falhar;
    4. placeholder + expander "Detalhes da imagem" com o diagnóstico.
    Nunca derruba a página nem mostra traceback ao visitante.
    """
    nome = getattr(carta, "nome", "Carta")
    tentativas, notas = [], []
    urls_gatherer = []
    try:
        urls = _urls_da_carta_seguro(carta)
        conteudo = _tentar_baixar(urls, tentativas)
        if conteudo:
            coluna.image(conteudo, caption=nome)
            return
        if getattr(carta, "jogo", None) == "magic":
            urls_gatherer, info = _buscar_gatherer_seguro(str(nome))
            notas.append(info)
            novas = [u for u in urls_gatherer if u not in urls]
            conteudo = _tentar_baixar(novas, tentativas)
            if conteudo:
                coluna.image(conteudo, caption=nome)
                return
            urls_gatherer = urls_gatherer or [u for u in urls if "gatherer.wizards.com" in u]
    except Exception as erro:
        notas.append(f"erro inesperado: {type(erro).__name__}: {erro}"[:160])

    # 3) Direto no navegador (Gatherer https), com fallback visual próprio.
    url_navegador = _url_gatherer_segura(urls_gatherer)
    if url_navegador:
        notas.append(f"tentando no navegador: {_resumir_url_seguro(url_navegador)}")
        nome_html = html.escape(str(nome))
        url_html = html.escape(url_navegador, quote=True)
        with coluna:
            components.html(
                f"""
                <div style="font-family:sans-serif;text-align:center">
                  <img src="{url_html}" alt="{nome_html}"
                       style="width:100%;border-radius:16px;display:block"
                       onerror="this.style.display='none';
                                document.getElementById('ph').style.display='flex'">
                  <div id="ph" style="display:none;aspect-ratio:63/88;flex-direction:column;
                       align-items:center;justify-content:center;gap:.6rem;
                       background:linear-gradient(160deg,#232a45,#141a2e);
                       border:1px solid #d4af3766;border-radius:16px;padding:1.2rem">
                    <div style="font-size:2.6rem">🃏</div>
                    <div style="color:#f6e27a;font-weight:700;font-size:1.15rem">{nome_html}</div>
                    <div style="color:#b8bdd0;font-size:.85rem">Imagem indisponível no momento</div>
                  </div>
                  <div style="color:#b8bdd0;font-size:.85rem;margin-top:.35rem">{nome_html}</div>
                </div>
                """,
                height=520,
            )
        _diagnostico_imagem(coluna, tentativas, notas)
        return

    # 4) Placeholder + diagnóstico.
    _placeholder_carta(coluna, nome)
    _diagnostico_imagem(coluna, tentativas, notas)


def mostrar_imagem_carta(coluna, carta):
    """Wrapper à prova de traceback: qualquer erro vira placeholder."""
    try:
        _mostrar_imagem_carta(coluna, carta)
    except Exception:
        _placeholder_carta(coluna, getattr(carta, "nome", "Carta"))


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def cotacao_cache():
    """Cotação USD→BRL com cache de 6h; None se a API falhar (fallback US$)."""
    return cotacao.buscar_cotacao()


COTACAO = cotacao_cache()
if COTACAO:
    data = f" · {COTACAO['data']}" if COTACAO.get("data") else ""
    st.caption(f"💱 Cotação: US$ 1 = {cotacao.formatar_brl(COTACAO['valor'])}{data} (Frankfurter)")
else:
    st.caption("💱 Cotação indisponível no momento — preços exibidos em US$.")


def preco_principal(preco_usd):
    """R$ como principal; US$ se não houver cotação."""
    em_reais = cotacao.converter(preco_usd, COTACAO)
    return cotacao.formatar_brl(em_reais) if em_reais is not None else cotacao.formatar_usd(preco_usd)


class PrecoBRIndisponivel(Exception):
    """Sem preço BR agora: levantar impede o cache de guardar a falha."""


def _token_mypcards():
    """Token opcional da MYP Cards (secrets/ambiente); sem ele funciona igual."""
    try:
        token = st.secrets.get("MYPCARDS_API_TOKEN")
    except Exception:
        token = None
    return token or os.environ.get("MYPCARDS_API_TOKEN") or ""


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def preco_br_cache(jogo: str, nome: str, edicao: str, numero: str,
                   _versao: int = 1):
    """Preço no Brasil com cache de 6h só do sucesso (limite da API:
    sem token, 10/min e 300/dia por IP — o IP da nuvem é compartilhado).
    Sem oferta/falha levanta e não fica cacheado; quem chama guarda o
    resultado na sessão da carta para não repetir a chamada a cada
    recarregamento da página."""
    buscar = getattr(preco_br, "buscar_preco_br", None)
    if buscar is None:  # módulo antigo em memória na nuvem
        raise PrecoBRIndisponivel("modulo_antigo")
    resultado = buscar(
        jogo, nome, edicao=edicao or None, numero=numero or None,
        token=_token_mypcards(),
    )
    if resultado.get("status") != "ok":
        raise PrecoBRIndisponivel(resultado.get("status") or "indisponivel")
    return resultado["preco"]


def _preco_br_da_ultima(ultima, carta):
    """Resultado do preço BR desta carta, consultado uma vez por busca."""
    if "preco_br_resultado" not in ultima:
        try:
            preco = preco_br_cache(
                carta.jogo, carta.nome, carta.edicao or "",
                carta.numero or "", _versao=1,
            )
            ultima["preco_br_resultado"] = ("ok", preco)
        except PrecoBRIndisponivel as erro:
            ultima["preco_br_resultado"] = (str(erro) or "indisponivel", None)
        except Exception:
            ultima["preco_br_resultado"] = ("indisponivel", None)
    return ultima["preco_br_resultado"]


def mostrar_preco_br(coluna, ultima, carta):
    """Preço brasileiro ao lado do convertido, com fonte e data.

    Não substitui o convertido nem entra no total da lista/coleção:
    é o menor preço à venda no Brasil (MYP Cards), com a condição da
    cópia mais barata. Sem casamento seguro, uma linha honesta.
    """
    status, preco = _preco_br_da_ultima(ultima, carta)
    if status == "ok" and preco is not None:
        coluna.metric(
            "🇧🇷 Preço no Brasil",
            cotacao.formatar_brl(preco.valor_brl),
        )
        partes = ["menor preço à venda"]
        if preco.condicao:
            partes.append(f"condição {preco.condicao}")
        menor_nm = preco.menor_nm
        if menor_nm:
            partes.append(
                f"NM a partir de {cotacao.formatar_brl(menor_nm[0])}"
            )
        data = preco_br.formatar_data(preco.data_consulta)
        if data:
            partes.append(f"consultado em {data}")
        coluna.caption(
            " · ".join(partes)
            + f" · fonte: [MYP Cards]({preco.link or preco_br.LINK_FONTE})"
        )
    elif status == "sem_oferta":
        coluna.caption(
            "🇧🇷 Preço no Brasil: ninguém vendendo esta edição agora na "
            f"[MYP Cards]({preco_br.LINK_FONTE}). O preço acima é o "
            "convertido do dólar."
        )
    elif status == "nao_encontrado":
        coluna.caption(
            "🇧🇷 Preço no Brasil: não achei esta edição na "
            f"[MYP Cards]({preco_br.LINK_FONTE}) para casar o preço "
            "com segurança. O preço acima é o convertido do dólar."
        )
    else:
        coluna.caption(
            "🇧🇷 Preço no Brasil indisponível no momento "
            f"([MYP Cards]({preco_br.LINK_FONTE})). O preço acima é o "
            "convertido do dólar."
        )



def mostrar_erro_api(erro):
    """Mensagem amigável + detalhe técnico discreto para diagnóstico."""
    st.warning("A API do jogo está indisponível no momento. Tente de novo em alguns minutos.")
    status = getattr(getattr(erro, "response", None), "status_code", None)
    detalhe = f"HTTP {status}" if status else type(erro).__name__
    with st.expander("Detalhes"):
        st.caption(f"Erro ao consultar a API: {detalhe}")


aba_busca, aba_colecao, aba_decks = st.tabs(
    ["🔎 Buscar carta", "📚 Coleção", "🃏 Decks"]
)

def clicar_exemplo(exemplo: str):
    """Tocar num exemplo já busca a carta, sem precisar do botão Buscar."""
    st.session_state["nome_carta"] = exemplo
    st.session_state["numero_edicao"] = ""
    st.session_state["buscar_agora"] = True


def _ler_foto_carta(conteudo, jogo=None):
    """OCR com fallback: módulo antigo em cache ou falha vira mensagem."""
    ler = getattr(ocr, "ler_nome", None)
    if ler is None:
        return {"disponivel": False, "texto": "", "candidatos": [],
                "mensagem": "OCR indisponível no momento — digite o nome da carta."}
    try:
        try:
            return ler(conteudo, jogo)
        except TypeError:  # módulo antigo em cache, sem o parâmetro jogo
            return ler(conteudo)
    except Exception:
        return {"disponivel": False, "texto": "", "candidatos": [],
                "mensagem": "Não consegui ler essa foto — digite o nome da carta."}


def _obter_resultado_foto(conteudo, jogo):
    """Lê a foto ou reaproveita a sessão, sempre respeitando a versão.

    Se src.ocr antigo estiver em memória, o fallback local monta a mesma
    marca versionada; resultado de versão anterior nunca é reaproveitado.
    """
    obter = getattr(ocr, "obter_resultado_foto", None)
    if obter is not None:
        return obter(
            st.session_state,
            conteudo,
            jogo,
            _ler_foto_carta,
            versao=VERSAO_OCR_ATUAL,
        )
    marca = (
        f"ocr-v{VERSAO_OCR_ATUAL}:{jogo}:"
        f"{hashlib.sha256(conteudo).hexdigest()}"
    )
    if st.session_state.get("ocr_marca") != marca:
        resultado = _ler_foto_carta(conteudo, jogo)
        st.session_state["ocr_marca"] = marca
        st.session_state["ocr_resultado"] = resultado
        return resultado, True
    return st.session_state.get("ocr_resultado") or {}, False


def _usar_sugestao(nome_sugerido: str):
    """Tocar numa sugestão preenche o campo e já busca a carta."""
    st.session_state["nome_carta"] = nome_sugerido
    st.session_state["buscar_agora"] = True


# --- Scan em lote: lista de cartas na sessão (src/lista_scan.py) ---

def _lista_scan_atual():
    if "lista_scan" not in st.session_state:
        st.session_state["lista_scan"] = []
    return st.session_state["lista_scan"]


def _adicionar_ultima_a_lista():
    """Botão "Adicionar à lista": guarda a carta e prepara a próxima foto."""
    ultima = st.session_state.get("ultima_carta")
    if not ultima:
        return
    carta = ultima["carta"]
    item = lista_scan.item_de_carta(
        carta,
        preco_brl=ultima.get("preco_brl"),
        quantidade=st.session_state.get("qtd_adicionar", 1),
        foto_hash=ultima.get("foto_hash"),
        origem=ultima.get("origem", "busca"),
    )
    nova_lista, resultado = lista_scan.adicionar(_lista_scan_atual(), item)
    st.session_state["lista_scan"] = nova_lista
    if resultado == "foto_duplicada":
        st.session_state["mensagem_lista"] = (
            "aviso",
            f"Essa foto de “{carta.nome}” já tinha entrado na lista, "
            "então não adicionei de novo. Se você tem outra cópia, "
            "fotografe ela ou toque no + da lista abaixo.",
        )
        return
    if resultado == "quantidade_aumentada":
        texto = f"“{carta.nome}” já estava na lista — somei na quantidade."
    else:
        texto = f"“{carta.nome}” entrou na lista."
    st.session_state["mensagem_lista"] = (
        "sucesso",
        texto + " Fotografe a próxima carta ou busque pelo nome.",
    )
    # Prepara a próxima: limpa a busca e troca a chave da câmera/upload
    # para o widget voltar vazio, pronto para a próxima foto.
    st.session_state.pop("ultima_carta", None)
    st.session_state["nome_carta"] = ""
    st.session_state["numero_edicao"] = ""
    st.session_state["qtd_adicionar"] = 1
    st.session_state["scan_contador"] = (
        st.session_state.get("scan_contador", 0) + 1
    )


def _ajustar_quantidade_lista(item_id, delta):
    st.session_state["lista_scan"] = lista_scan.ajustar_quantidade(
        _lista_scan_atual(), item_id, delta
    )


def _remover_item_lista(item_id, nome):
    st.session_state["lista_scan"] = lista_scan.remover(
        _lista_scan_atual(), item_id
    )
    st.session_state["mensagem_lista"] = (
        "sucesso", f"“{nome}” saiu da lista."
    )


def _limpar_lista():
    st.session_state["lista_scan"] = lista_scan.limpar()
    st.session_state["confirmar_limpar_lista"] = False
    st.session_state["mensagem_lista"] = ("sucesso", "Lista limpa.")


# --- Coleção salva em SQLite (src/colecao.py) ---
# No Streamlit Cloud o banco é um arquivo temporário da instância:
# pode resetar num redeploy/reinício e não tem conta/login nem
# sincronização. O JSON exportado é o jeito durável de guardar.
CAMINHO_COLECAO = os.environ.get(
    "CARDSCAN_COLECAO_DB",
    os.path.join(tempfile.gettempdir(), "cardscan-colecao.db"),
)


@st.cache_resource(show_spinner=False)
def _colecao_salva(caminho):
    return colecao.Colecao(caminho)


def _colecao_atual():
    return _colecao_salva(CAMINHO_COLECAO)


def _salvar_ultima_na_colecao():
    """Botão "Salvar na coleção": guarda com o preço de agora."""
    ultima = st.session_state.get("ultima_carta")
    if not ultima:
        return
    carta = ultima["carta"]
    if st.session_state.get("colecao_ultimo_token") == ultima.get("token"):
        st.session_state["mensagem_colecao"] = (
            "aviso",
            f"Essa leitura de “{carta.nome}” já foi salva na coleção. "
            "Para outra cópia, ajuste a quantidade na aba Coleção.",
        )
        return
    item = colecao.item_de_carta(
        carta,
        preco_brl=ultima.get("preco_brl"),
        quantidade=st.session_state.get("qtd_adicionar", 1),
        origem=ultima.get("origem", "busca"),
    )
    try:
        _, resultado = _colecao_atual().adicionar(item)
    except Exception:
        st.session_state["mensagem_colecao"] = (
            "aviso",
            "Não consegui salvar na coleção agora. Tente de novo; "
            "a carta continua na tela.",
        )
        return
    st.session_state["colecao_ultimo_token"] = ultima.get("token")
    if resultado == "quantidade_aumentada":
        texto = f"“{carta.nome}” já estava na coleção — somei na quantidade."
    else:
        texto = f"“{carta.nome}” entrou na coleção."
    st.session_state["mensagem_colecao"] = (
        "sucesso", texto + " Veja na aba Coleção e exporte o JSON para guardar."
    )


def _salvar_lista_na_colecao():
    lista = _lista_scan_atual()
    if not lista:
        return
    try:
        _, salvos = _colecao_atual().adicionar_varios(lista)
    except Exception:
        st.session_state["mensagem_lista"] = (
            "aviso", "Não consegui salvar a lista na coleção agora. Tente de novo."
        )
        return
    st.session_state["mensagem_lista"] = (
        "sucesso",
        f"{salvos} item(ns) da lista salvo(s) na coleção. "
        "A lista continua aqui; veja o total na aba Coleção.",
    )


def _ajustar_quantidade_colecao(item_id, delta):
    _colecao_atual().ajustar_quantidade(item_id, delta)


def _remover_item_colecao(item_id, nome):
    _colecao_atual().remover(item_id)
    st.session_state["mensagem_colecao_aba"] = (
        "sucesso", f"“{nome}” saiu da coleção."
    )


def _limpar_colecao():
    _colecao_atual().limpar()
    st.session_state["confirmar_limpar_colecao"] = False
    st.session_state["mensagem_colecao_aba"] = ("sucesso", "Coleção limpa.")



def _config_ia():
    """Provedor/token/modelo da IA (secrets ou ambiente), sem expor valor.

    Groq é o provedor principal gratuito; Hugging Face fica como
    alternativa se só houver HF_TOKEN. Módulo antigo em memória na
    nuvem (sem obter_configuracao) cai no comportamento anterior.
    """
    try:
        secrets = st.secrets
    except Exception:
        secrets = None
    obter_configuracao = getattr(visao_ia, "obter_configuracao", None)
    if obter_configuracao is not None:
        config = obter_configuracao(secrets) or {}
        return (
            config.get("token") or "",
            config.get("modelo") or "",
            config.get("provedor") or "",
        )
    obter_token = getattr(visao_ia, "obter_token", None)
    obter_modelo = getattr(visao_ia, "obter_modelo", None)
    token = obter_token(secrets) if obter_token else ""
    modelo = obter_modelo(secrets) if obter_modelo else ""
    return token, modelo, "huggingface" if token else ""


def _pedir_leitura_ia(foto_hash):
    """Botão "Reler com IA": pede uma leitura nova desta foto."""
    st.session_state["ia_pedido_hash"] = foto_hash
    st.session_state.pop("ia_resultado", None)
    st.session_state.pop("ia_resultado_hash", None)
    st.session_state.pop("ia_aplicado_hash", None)
    # Não deixa nome/número da leitura anterior fingindo ser a nova.
    st.session_state["nome_carta"] = ""
    st.session_state["numero_edicao"] = ""


def _usar_sugestao_ia(nome_sugerido, numero_edicao, jogo):
    """Sugestão da IA: preenche nome e número lido, e já busca."""
    st.session_state["nome_carta"] = nome_sugerido
    parse = getattr(ocr, "parse_numero_edicao", None)
    st.session_state["numero_edicao"] = (
        numero_edicao if numero_edicao and parse
        and parse(numero_edicao, jogo) else ""
    )
    st.session_state["buscar_agora"] = True


def _obter_leitura_ia(conteudo_foto, foto_hash, token, modelo, provedor):
    """Leitura principal por IA: uma chamada por foto, reler pelo botão.

    Recarregar a página com a mesma foto reaproveita o resultado, sem
    gastar outra chamada do limite gratuito.
    """
    pedido = st.session_state.get("ia_pedido_hash") == foto_hash
    ler = getattr(visao_ia, "ler_carta_ia", None)

    def chamar_ia():
        if ler is None:  # módulo antigo em memória na nuvem
            return {
                "status": "erro", "nome": None, "numero_edicao": None,
                "jogo": None, "codigo_colecao": None,
                "mensagem": "Leitura com IA indisponível nesta versão do app.",
            }
        with st.spinner("Lendo a carta com IA de visão..."):
            try:
                return ler(
                    conteudo_foto, token=token, modelo=modelo,
                    provedor=provedor,
                )
            except TypeError:  # módulo antigo em memória na nuvem
                return ler(conteudo_foto, token=token, modelo=modelo)

    obter = getattr(visao_ia, "obter_leitura_uma_vez", None)
    if obter is not None:
        resultado, _nova = obter(
            st.session_state, foto_hash, chamar_ia, pedido=pedido
        )
        return resultado
    # Módulo antigo em memória: mesma regra, montada aqui.
    if pedido:
        st.session_state.pop("ia_resultado", None)
        st.session_state.pop("ia_resultado_hash", None)
        st.session_state.pop("ia_aplicado_hash", None)
    if st.session_state.get("ia_resultado_hash") != foto_hash:
        st.session_state["ia_resultado"] = chamar_ia()
        st.session_state["ia_resultado_hash"] = foto_hash
        st.session_state.pop("ia_pedido_hash", None)
    return st.session_state.get("ia_resultado") or {}


def _mostrar_resultado_ia(jogo, foto_hash, resultado):
    """Confere a leitura da IA no catálogo; devolve True se confirmou.

    Confirmado = nome casa exatamente com carta real: preenche nome e
    número da edição (com código da coleção) e o OCR nem entra. Sem
    casamento, nada é preenchido: sugestão clicável ou aviso honesto,
    e quem chama roda o OCR de reserva. IA não inventa carta.
    """
    resultado = resultado or {}
    if resultado.get("status") != "ok" or not resultado.get("nome"):
        if resultado.get("mensagem"):
            st.warning("🤖 " + resultado["mensagem"])
        return False
    nome_ia = resultado["nome"]
    jogo_ia = resultado.get("jogo")
    jogo_consulta = jogo_ia if jogo_ia in ("Magic", "Pokémon") else jogo
    sugestoes = _sugestoes_ocr(jogo_consulta, [nome_ia])
    confirmar = getattr(visao_ia, "confirmar_leitura", None)
    if confirmar is not None:
        leitura = confirmar(resultado, sugestoes, correcao.normalizar)
    else:  # módulo antigo em memória na nuvem
        exata = next(
            (s for s in sugestoes
             if correcao.normalizar(s) == correcao.normalizar(nome_ia)),
            None,
        )
        leitura = {
            "confirmado": bool(exata), "nome": exata, "jogo": jogo_ia,
            "numero_edicao": (
                resultado.get("numero_edicao") or "" if exata else ""
            ),
        }
    if leitura["confirmado"]:
        numero_ia = leitura.get("numero_edicao") or ""
        parse = getattr(ocr, "parse_numero_edicao", None)
        numero_valido = bool(
            numero_ia and parse and parse(numero_ia, jogo_consulta)
        )
        if st.session_state.get("ia_aplicado_hash") != foto_hash:
            st.session_state["nome_carta"] = leitura["nome"]
            st.session_state["numero_edicao"] = (
                numero_ia if numero_valido else ""
            )
            st.session_state["ia_aplicado_hash"] = foto_hash
        detalhe_numero = (
            f" e o número {numero_ia}" if numero_valido else ""
        )
        st.success(
            f"🤖 A IA leu “{leitura['nome']}”{detalhe_numero} e "
            "confirmei no catálogo — confira nos campos abaixo e "
            "toque em Buscar."
        )
        if not numero_valido:
            st.caption(
                "Não li o número no rodapé com segurança — se quiser "
                "a edição exata, digite no campo Número da edição."
            )
        return True
    # Sem casamento: sugestão (com o número lido) ou aviso honesto.
    texto_numero = getattr(visao_ia, "texto_numero_edicao", None)
    numero_ia = (
        texto_numero(resultado) if texto_numero
        else resultado.get("numero_edicao") or ""
    )
    if sugestoes:
        st.warning(
            f"🤖 A IA leu “{nome_ia}”, mas não confirmei esse nome no "
            "catálogo. Toque numa sugestão se for a sua carta, ou "
            "confira a leitura de reserva abaixo:"
        )
        for sugestao in sugestoes:
            st.button(
                sugestao,
                key=f"sugestao_ia_{jogo}_{sugestao}",
                on_click=_usar_sugestao_ia,
                args=(sugestao, numero_ia, jogo_consulta),
            )
    else:
        st.warning(
            f"🤖 A IA leu “{nome_ia}”, mas não achei essa carta no "
            "catálogo — não vou preencher com nome sem confirmação. "
            "Vou tentar o leitor comum de reserva."
        )
    return False


def _mostrar_leitura_ocr(jogo, conteudo_foto):
    """OCR clássico de reserva (ou leitura, sem chave de IA).

    Mesmo comportamento de antes: só evidência preenche o campo,
    sugestões com evidência de verdade e aviso gentil sem leitura
    confiável. Devolve True se preencheu um nome confiável.
    """
    _dim = getattr(ocr, "dimensoes_foto", lambda _c: None)(conteudo_foto)
    with st.spinner("Lendo o nome da carta na foto..."):
        resultado_ocr, relido = _obter_resultado_foto(conteudo_foto, jogo)
    if relido:
        candidatos_novos = resultado_ocr.get("candidatos") or []
        # Não deixa nos campos nome/número da leitura antiga.
        st.session_state["nome_carta"] = (
            candidatos_novos[0] if candidatos_novos else ""
        )
        formatar = getattr(ocr, "formatar_numero_edicao", None)
        st.session_state["numero_edicao"] = (
            formatar(resultado_ocr.get("numero_colecao"))
            if formatar else ""
        )
    candidatos_ocr = resultado_ocr.get("candidatos") or []
    ocr_confiavel = False
    if candidatos_ocr:
        sugestoes = _sugestoes_ocr(jogo, candidatos_ocr)
        # Alternativa que casa exata com carta real vence a
        # leitura principal genérica (categoria/tipo lido).
        promover = getattr(correcao, "promover_candidato_exato", None)
        if promover is not None:
            candidatos_ocr = promover(candidatos_ocr, sugestoes)
        # Só evidência preenche o campo: fragmento curto ("TES") e
        # ruído de arte/texto ("ralusartcadg") ficam fora; campo
        # vazio + aviso gentil + só sugestões com evidência.
        filtrar = getattr(correcao, "filtrar_candidatos_confiaveis", None)
        confiaveis = (
            filtrar(candidatos_ocr, sugestoes)
            if filtrar is not None else candidatos_ocr
        )
        if confiaveis:
            ocr_confiavel = True
            candidatos_ocr = confiaveis
            if relido:
                st.session_state["nome_carta"] = candidatos_ocr[0]
            st.success(
                f"Li “{candidatos_ocr[0]}” na foto — confira no "
                "campo Nome da carta e toque em Buscar."
            )
        else:
            candidatos_ocr = []
            if relido:
                st.session_state["nome_carta"] = ""
            st.warning(
                "Não consegui ler um nome confiável nessa foto. "
                "Tente outra foto: mais perto, com a carta "
                "ocupando quase toda a tela, sem reflexo e fora "
                "do sleeve se possível"
                + (" — ou toque numa sugestão abaixo, "
                   if sugestoes else " — ")
                + "ou digite o nome."
            )
        if sugestoes:
            st.write("**Você quis dizer...?** Toque para buscar:")
            for sugestao in sugestoes:
                st.button(
                    sugestao,
                    key=f"sugestao_ocr_{jogo}_{sugestao}",
                    on_click=_usar_sugestao,
                    args=(sugestao,),
                )
        outros = candidatos_ocr[1:]
        if outros:
            st.caption("Outras leituras possíveis: " + " · ".join(outros))
    elif resultado_ocr.get("mensagem"):
        st.warning(resultado_ocr["mensagem"])
    # Foto pequena ou leitura fragmentada (reflexo no sleeve leu só
    # "gico"): avisa como melhorar a próxima foto, sem esconder a
    # sugestão que a leitura parcial gerou.
    _aviso_foto = getattr(ocr, "aviso_qualidade_foto", None)
    if _aviso_foto is not None:
        aviso = _aviso_foto(
            _dim, candidatos_ocr, resultado_ocr.get("numero_colecao")
        )
        if aviso:
            st.info("📷 " + aviso)
    numero_lido = resultado_ocr.get("numero_colecao")
    if numero_lido:
        st.caption(
            "🔢 Número lido no rodapé: "
            + st.session_state.get("numero_edicao", "")
            + " — confira no campo abaixo; com ele, busco a "
            "edição exata."
        )
    elif candidatos_ocr:
        st.caption(
            "Não li o número no rodapé — se quiser a edição "
            "exata, digite no campo Número da edição abaixo."
        )
    if resultado_ocr.get("texto") or resultado_ocr.get("texto_rodape"):
        with st.expander("Texto lido na foto"):
            if resultado_ocr.get("texto"):
                st.caption(resultado_ocr["texto"])
            if resultado_ocr.get("texto_rodape"):
                st.caption("Rodapé: " + resultado_ocr["texto_rodape"])
    return ocr_confiavel


def _sugestoes_ocr(jogo, candidatos):
    """Correção no catálogo; falha de rede só significa sem sugestões.

    Tenta o jogo do seletor e também o outro: fotografar Pokémon
    com o seletor em Magic ainda oferece "Mega Darkrai ex" a partir
    de "Mega Darkrai", e tocar na sugestão preserva o número lido
    no rodapé. O outro jogo só vence com casamento exato ou
    similaridade claramente maior — sugestão fraca do jogo errado
    ("Supporter" -> "Suppress" no Magic, foto real da Gladion's
    Final Battle) não pode esconder a carta certa do outro jogo.
    """
    if not candidatos:
        return []
    outro = "Pokémon" if jogo == "Magic" else "Magic"
    conjuntos = []
    for jogo_tentativa in (jogo, outro):
        try:
            # A versão entra explicitamente na chave: sugestões derivadas
            # de uma leitura antiga não sobrevivem a nova versão do OCR.
            sugestoes = sugerir_nomes_cache(
                jogo_tentativa, tuple(candidatos),
                _versao=VERSAO_OCR_ATUAL,
            )
        except Exception:
            sugestoes = []
        conjuntos.append(list(sugestoes or []))
        # Casamento exato no jogo selecionado dispensa o outro jogo.
        if conjuntos[0] and any(
                correcao.normalizar(s) == correcao.normalizar(c)
                for s in conjuntos[0] for c in candidatos):
            return conjuntos[0]
    escolher = getattr(correcao, "escolher_conjunto_sugestoes", None)
    if escolher is not None:
        return escolher(candidatos, conjuntos)
    return conjuntos[0] or conjuntos[1]


with aba_busca:
    jogo = st.selectbox("Jogo", ["Magic", "Pokémon"], key="jogo_busca")
    foto_hash_atual = None

    # --- Identificar pela câmera/foto (IA principal, OCR de reserva) ---
    with st.expander("📷 Identificar pela câmera"):
        st.caption(
            "Fotografe a carta reta, com boa luz, sem brilho e ocupando "
            "quase toda a tela. Com a IA ligada, ela lê nome, jogo, "
            "número no rodapé e código da coleção; eu confiro no "
            "catálogo e preencho os campos abaixo — dá para corrigir "
            "antes de buscar. Com o número, procuro a edição exata "
            "(a dourada, não a comum). Se a IA falhar ou não "
            "confirmar, o leitor comum entra como reserva. Sem chave "
            "de IA, a leitura é só pelo leitor comum, como antes."
        )
        st.caption(f"CardScan v{VERSAO_APP} · OCR v{VERSAO_OCR_ATUAL}")
        # A chave muda a cada carta adicionada à lista: o widget volta
        # vazio e a câmera fica pronta para a próxima carta do lote.
        _scan = st.session_state.get("scan_contador", 0)
        foto_camera = st.camera_input(
            "Fotografar a carta", key=f"foto_camera_{_scan}"
        )
        foto_upload = st.file_uploader(
            "Ou envie uma foto da carta", type=["jpg", "jpeg", "png", "webp"],
            key=f"foto_upload_{_scan}",
        )
        foto = foto_camera or foto_upload
        if foto is not None:
            conteudo_foto = foto.getvalue()
            foto_hash_atual = lista_scan.hash_foto(conteudo_foto)
            # Foto nova: não deixa nome/número da carta anterior nos
            # campos enquanto a leitura nova não confirma nada.
            if st.session_state.get("scan_foto_hash") != foto_hash_atual:
                st.session_state["scan_foto_hash"] = foto_hash_atual
                st.session_state["nome_carta"] = ""
                st.session_state["numero_edicao"] = ""
            # Diagnóstico discreto (print ajuda a separar cache, módulo
            # antigo, foto reduzida e versão do Tesseract na nuvem).
            _dim = getattr(ocr, "dimensoes_foto", lambda _c: None)(conteudo_foto)
            _tess = getattr(ocr, "versao_tesseract", lambda: None)()
            st.caption(
                "Foto recebida: "
                + (f"{_dim[0]}×{_dim[1]} · " if _dim else "")
                + f"{len(conteudo_foto) / 1024:.0f} KB"
                + (f" · Tesseract {_tess}" if _tess else "")
            )
            token_ia, modelo_ia, provedor_ia = _config_ia()
            confirmado_ia = False
            if token_ia:
                # IA é a leitura principal: uma chamada por foto, e o
                # botão permite reler a mesma foto se quiser.
                st.button(
                    "🤖 Reler com IA",
                    key=f"ler_com_ia_{foto_hash_atual}",
                    on_click=_pedir_leitura_ia,
                    args=(foto_hash_atual,),
                    help="Manda a foto de novo para o modelo de visão "
                         "(Groq gratuita, ou Hugging Face se for a "
                         "chave configurada), que lê nome, jogo, "
                         "número da edição e código da coleção. O "
                         "resultado é conferido no catálogo antes de "
                         "preencher.",
                )
                resultado_ia = _obter_leitura_ia(
                    conteudo_foto, foto_hash_atual,
                    token_ia, modelo_ia, provedor_ia,
                )
                confirmado_ia = _mostrar_resultado_ia(
                    jogo, foto_hash_atual, resultado_ia
                )
            else:
                st.caption(
                    "🤖 Leitura com IA não configurada — usando só o "
                    "leitor comum. Para ligar a IA como leitura "
                    "principal, coloque GROQ_API_KEY nos Secrets do "
                    "Streamlit Cloud (chave opcional, nunca no código)."
                )
            # OCR clássico só de reserva: sem chave, ou quando a IA
            # falhou / deu erro ou limite / não confirmou no catálogo.
            deve_reserva = getattr(visao_ia, "deve_usar_ocr_reserva", None)
            usar_ocr = (
                deve_reserva(bool(token_ia), confirmado_ia)
                if deve_reserva is not None
                else not confirmado_ia
            )
            if usar_ocr:
                if token_ia:
                    st.caption("Leitor comum de reserva:")
                _mostrar_leitura_ocr(jogo, conteudo_foto)

    exemplos = ["Sol Ring", "Lightning Bolt", "Counterspell"] if jogo == "Magic" else ["Pikachu", "Charizard", "Gengar"]
    st.caption("Sem ideia do que testar? Toque em um exemplo para buscar direto:")
    with st.container(key="exemplos"):
        cols_ex = st.columns(len(exemplos))
        for col, ex in zip(cols_ex, exemplos):
            col.button(ex, key=f"ex_{jogo}_{ex}", on_click=clicar_exemplo, args=(ex,))
    nome = st.text_input("Nome da carta", placeholder="Ex.: Sol Ring ou Pikachu", key="nome_carta")
    numero_edicao = st.text_input(
        "Número da edição (opcional)",
        placeholder="Ex.: 120/094 no Pokémon ou M21 270 no Magic",
        key="numero_edicao",
        help="Número no rodapé da carta. Com ele, a busca tenta a "
             "impressão exata em vez da versão mais comum.",
    )
    buscar = st.button("Buscar", use_container_width=True) or st.session_state.pop("buscar_agora", False)
    if buscar and nome:
        usou_outro_jogo = False
        try:
            with st.spinner("Consultando a API..."):
                carta, usou_outro_jogo = buscar_carta_cache(
                    jogo, nome, numero_edicao or "",
                    _versao=VERSAO_OCR_ATUAL,
                )
        except CartaNaoEncontrada:
            carta = None
        except requests.RequestException as erro:
            carta = "erro"
            mostrar_erro_api(erro)
        if carta is None:
            st.session_state.pop("ultima_carta", None)
            st.error("Carta não encontrada. Confira o nome e tente de novo.")
        elif carta == "erro":
            st.session_state.pop("ultima_carta", None)
        else:
            # Guarda o resultado na sessão: ele continua na tela para
            # conferir e adicionar à lista (o clique no botão recarrega
            # a página e, sem isso, a carta sumiria).
            st.session_state["ultima_carta"] = {
                "token": uuid.uuid4().hex,
                "carta": carta,
                "usou_outro_jogo": usou_outro_jogo,
                "jogo_buscado": jogo,
                "nome_buscado": nome,
                "numero_pedido": numero_edicao or "",
                "preco_brl": cotacao.converter(carta.preco_usd, COTACAO),
                "foto_hash": foto_hash_atual,
                "origem": "foto" if foto_hash_atual else "busca",
            }

    ultima = st.session_state.get("ultima_carta")
    if ultima:
        carta = ultima["carta"]
        if ultima.get("usou_outro_jogo"):
            outro_jogo = "Pokémon" if ultima["jogo_buscado"] == "Magic" else "Magic"
            st.info(
                f"Não achei “{ultima['nome_buscado']}” em "
                f"{ultima['jogo_buscado']}, mas achei em "
                f"{outro_jogo} — confira o seletor de jogo acima."
            )
        st.markdown('<div class="carta-card">', unsafe_allow_html=True)
        col_img, col_dados = st.columns([1, 2])
        mostrar_imagem_carta(col_img, carta)
        selos = f'<span class="selo">{carta.edicao}</span><span class="selo">{carta.raridade}</span>'
        if carta.tipo:
            selos += f'<span class="selo">{carta.tipo}</span>'
        col_dados.markdown(f"<h2>{carta.nome}</h2>{selos}", unsafe_allow_html=True)
        m1, m2 = col_dados.columns(2)
        if carta.preco_usd:
            m1.metric("💰 Preço convertido", preco_principal(carta.preco_usd))
            if COTACAO:
                m1.caption(
                    f"≈ {cotacao.formatar_usd(carta.preco_usd)} "
                    "convertido pela cotação do dia"
                )
        else:
            m1.metric("💰 Preço convertido", "Indisponível")
            fonte = getattr(carta, "fonte", None) or "a fonte consultada"
            m1.caption(f"Sem preço nesta fonte ({fonte}).")
        if carta.numero:
            m2.metric("🔢 Número", carta.numero)
        mostrar_preco_br(col_dados, ultima, carta)
        # Aviso discreto se a edição pedida não foi a encontrada.
        parse = getattr(ocr, "parse_numero_edicao", None)
        info_pedida = parse(ultima["numero_pedido"], ultima["jogo_buscado"]) if parse else None
        if info_pedida and carta.numero:
            numero_carta = str(carta.numero).split("/")[0]
            if numero_carta.lstrip("0") != \
                    str(info_pedida.get("numero", "")).lstrip("0"):
                col_dados.caption(
                    "ℹ️ Não achei a edição "
                    f"{ultima['numero_pedido']} no catálogo; mostrei a versão "
                    "encontrada pelo nome."
                )
        st.markdown("</div>", unsafe_allow_html=True)

        # Scan em lote: confirma a carta e ela entra na lista; a câmera
        # volta vazia para fotografar a próxima.
        col_qtd, col_add, col_colecao = st.columns([1, 2, 2])
        col_qtd.number_input(
            "Quantidade", min_value=1, max_value=99, step=1,
            key="qtd_adicionar",
        )
        col_add.button(
            "➕ Adicionar à lista",
            key="adicionar_a_lista",
            use_container_width=True,
            on_click=_adicionar_ultima_a_lista,
        )
        col_colecao.button(
            "💾 Salvar na coleção",
            key="salvar_na_colecao",
            use_container_width=True,
            on_click=_salvar_ultima_na_colecao,
        )
        mensagem_colecao = st.session_state.pop("mensagem_colecao", None)
        if mensagem_colecao:
            tipo_msg, texto_msg = mensagem_colecao
            if tipo_msg == "aviso":
                st.warning(texto_msg)
            else:
                st.success(texto_msg)
        if not carta.preco_usd or ultima.get("preco_brl") is None:
            st.caption(
                "Sem preço em R$ agora — ela entra na lista e na coleção mesmo assim, "
                "mas fica fora do total."
            )

    # --- Minha lista (scan em lote) ---
    st.divider()
    lista_atual = _lista_scan_atual()
    resumo_lista = lista_scan.totais(lista_atual)
    st.subheader(
        f"🧺 Minha lista — scan em lote "
        f"({resumo_lista['total_cartas']} carta(s))"
    )
    st.caption(
        "Fotografe ou busque uma carta, confira e toque em "
        "“Adicionar à lista”. Repita com a próxima. "
        "⚠️ A lista fica só nesta sessão: se fechar ou recarregar a "
        "página sem exportar, ela some. Exporte em CSV (planilha) ou "
        "JSON (para importar de volta aqui) para guardar."
    )
    mensagem = st.session_state.pop("mensagem_lista", None)
    if mensagem:
        tipo_msg, texto_msg = mensagem
        if tipo_msg == "aviso":
            st.warning(texto_msg)
        else:
            st.success(texto_msg)

    if not lista_atual:
        st.info("A lista está vazia. Fotografe a primeira carta acima.")
    else:
        for item in lista_atual:
            preco_txt = (
                lista_scan.formatar_brl(item["preco_brl"])
                if item["preco_brl"] is not None else "sem preço"
            )
            subtotal_txt = ""
            if item["preco_brl"] is not None and item["quantidade"] > 1:
                subtotal_txt = (
                    " · subtotal "
                    + lista_scan.formatar_brl(
                        item["preco_brl"] * item["quantidade"]
                    )
                )
            detalhes = " · ".join(
                parte for parte in (
                    item["jogo"], item["edicao"],
                    f"nº {item['numero']}" if item["numero"] else "",
                    item["raridade"],
                ) if parte
            )
            st.markdown(
                f"**{item['quantidade']}× {item['nome']}** — {preco_txt}"
                f"{subtotal_txt}  \n{detalhes}"
            )
            col_menos, col_mais, col_remover = st.columns(3)
            col_menos.button(
                "➖", key=f"qtd_menos_{item['id']}",
                use_container_width=True,
                on_click=_ajustar_quantidade_lista,
                args=(item["id"], -1),
            )
            col_mais.button(
                "➕", key=f"qtd_mais_{item['id']}",
                use_container_width=True,
                on_click=_ajustar_quantidade_lista,
                args=(item["id"], 1),
            )
            col_remover.button(
                "🗑️ Remover", key=f"remover_{item['id']}",
                use_container_width=True,
                on_click=_remover_item_lista,
                args=(item["id"], item["nome"]),
            )

        st.metric(
            "💰 Total da lista",
            lista_scan.formatar_brl(resumo_lista["total_brl"]),
        )
        if resumo_lista["total_usd"]:
            st.caption(
                f"≈ {cotacao.formatar_usd(resumo_lista['total_usd'])} "
                "pelos preços em dólar das cartas."
            )
        if resumo_lista["cartas_sem_preco"]:
            st.warning(
                f"{resumo_lista['cartas_sem_preco']} carta(s) sem preço "
                "em R$ ficaram fora do total."
            )

        col_csv, col_json = st.columns(2)
        col_csv.download_button(
            "⬇️ Exportar CSV (Excel)",
            data=lista_scan.exportar_csv(lista_atual),
            file_name="minha-lista-cardscan.csv",
            mime="text/csv",
            use_container_width=True,
        )
        col_json.download_button(
            "⬇️ Exportar JSON",
            data=lista_scan.exportar_json(lista_atual),
            file_name="minha-lista-cardscan.json",
            mime="application/json",
            use_container_width=True,
        )

        st.button(
            "💾 Salvar lista inteira na coleção",
            key="salvar_lista_na_colecao",
            use_container_width=True,
            on_click=_salvar_lista_na_colecao,
        )

        if st.session_state.get("confirmar_limpar_lista"):
            st.warning("Limpar a lista inteira? Isso não tem volta.")
            col_confirma, col_cancela = st.columns(2)
            col_confirma.button(
                "Sim, limpar tudo", key="confirmar_limpar",
                use_container_width=True, on_click=_limpar_lista,
            )
            if col_cancela.button(
                "Cancelar", key="cancelar_limpar",
                use_container_width=True,
            ):
                st.session_state["confirmar_limpar_lista"] = False
                st.rerun()
        elif st.button(
            "🗑️ Limpar lista", key="limpar_lista",
            use_container_width=True,
        ):
            st.session_state["confirmar_limpar_lista"] = True
            st.rerun()

    arquivo_lista = st.file_uploader(
        "Importar uma lista exportada em JSON",
        type=["json"], key="importar_lista_json",
    )
    if arquivo_lista is not None and st.button(
        "📥 Importar lista do arquivo", key="importar_lista",
        use_container_width=True,
    ):
        try:
            importados = lista_scan.importar_json(arquivo_lista.getvalue())
        except lista_scan.ListaInvalida as erro:
            st.error(str(erro))
        else:
            st.session_state["lista_scan"] = lista_scan.mesclar(
                lista_atual, importados
            )
            st.session_state["mensagem_lista"] = (
                "sucesso",
                f"{len(importados)} item(ns) importado(s) para a lista.",
            )
            st.rerun()

with aba_colecao:
    st.subheader("📚 Minha coleção")
    st.warning(
        "⚠️ Persistência limitada nesta demonstração: a coleção fica num "
        "banco SQLite local da instância do Streamlit Cloud, que pode "
        "resetar num redeploy ou reinício — sem conta/login e sem "
        "sincronização entre aparelhos. Para guardar de forma durável, "
        "exporte o JSON abaixo e importe de volta quando precisar, "
        "inclusive em outro aparelho."
    )
    mensagem_aba = st.session_state.pop("mensagem_colecao_aba", None)
    if mensagem_aba:
        tipo_msg, texto_msg = mensagem_aba
        if tipo_msg == "aviso":
            st.warning(texto_msg)
        else:
            st.success(texto_msg)

    try:
        itens_colecao = _colecao_atual().listar()
    except Exception:
        itens_colecao = []
        st.error(
            "Não consegui abrir o banco da coleção agora. "
            "Recarregue a página e tente de novo."
        )
    resumo_colecao = colecao.totais(itens_colecao)

    if not itens_colecao:
        st.info(
            "A coleção está vazia. Busque ou fotografe uma carta na aba "
            "de busca e toque em “Salvar na coleção” — ou salve a lista "
            "do scan em lote inteira de uma vez."
        )
    else:
        col_busca_col, col_jogo_col = st.columns([2, 1])
        busca_colecao = col_busca_col.text_input(
            "Buscar na coleção", placeholder="Nome ou edição",
            key="busca_colecao",
        )
        jogo_colecao = col_jogo_col.selectbox(
            "Jogo", ["Todos", "Magic", "Pokémon"], key="jogo_colecao"
        )
        visiveis = colecao.filtrar(itens_colecao, busca_colecao, jogo_colecao)
        if not visiveis:
            st.info("Nenhuma carta da coleção bate com esse filtro.")
        for item in visiveis:
            preco_txt = (
                lista_scan.formatar_brl(item["preco_brl"])
                if item["preco_brl"] is not None else "sem preço"
            )
            subtotal_txt = ""
            if item["preco_brl"] is not None and item["quantidade"] > 1:
                subtotal_txt = (
                    " · subtotal "
                    + lista_scan.formatar_brl(
                        item["preco_brl"] * item["quantidade"]
                    )
                )
            detalhes = " · ".join(
                parte for parte in (
                    item["jogo"], item["edicao"],
                    f"nº {item['numero']}" if item["numero"] else "",
                    item["raridade"],
                    f"salva em {item['salvo_em']}" if item.get("salvo_em") else "",
                ) if parte
            )
            st.markdown(
                f"**{item['quantidade']}× {item['nome']}** — {preco_txt}"
                f"{subtotal_txt}  \n{detalhes}"
            )
            col_menos, col_mais, col_remover = st.columns(3)
            col_menos.button(
                "➖", key=f"colecao_menos_{item['id']}",
                use_container_width=True,
                on_click=_ajustar_quantidade_colecao,
                args=(item["id"], -1),
            )
            col_mais.button(
                "➕", key=f"colecao_mais_{item['id']}",
                use_container_width=True,
                on_click=_ajustar_quantidade_colecao,
                args=(item["id"], 1),
            )
            col_remover.button(
                "🗑️ Remover", key=f"colecao_remover_{item['id']}",
                use_container_width=True,
                on_click=_remover_item_colecao,
                args=(item["id"], item["nome"]),
            )

        st.metric(
            "💰 Valor total da coleção",
            lista_scan.formatar_brl(resumo_colecao["total_brl"]),
        )
        st.caption(
            f"{resumo_colecao['total_cartas']} carta(s) em "
            f"{resumo_colecao['total_itens']} item(ns), pelo preço em R$ "
            "do dia em que cada carta foi salva."
        )
        if resumo_colecao["total_usd"]:
            st.caption(
                f"≈ {cotacao.formatar_usd(resumo_colecao['total_usd'])} "
                "pelos preços em dólar guardados."
            )
        if resumo_colecao["cartas_sem_preco"]:
            st.warning(
                f"{resumo_colecao['cartas_sem_preco']} carta(s) sem preço "
                "em R$ ficaram fora do total."
            )

        st.download_button(
            "⬇️ Exportar coleção (JSON)",
            data=_colecao_atual().exportar_json(),
            file_name="minha-colecao-cardscan.json",
            mime="application/json",
            use_container_width=True,
        )

        if st.session_state.get("confirmar_limpar_colecao"):
            st.warning("Limpar a coleção inteira? Isso não tem volta.")
            col_confirma, col_cancela = st.columns(2)
            col_confirma.button(
                "Sim, limpar tudo", key="confirmar_limpar_colecao_btn",
                use_container_width=True, on_click=_limpar_colecao,
            )
            if col_cancela.button(
                "Cancelar", key="cancelar_limpar_colecao",
                use_container_width=True,
            ):
                st.session_state["confirmar_limpar_colecao"] = False
                st.rerun()
        elif st.button(
            "🗑️ Limpar coleção", key="limpar_colecao",
            use_container_width=True,
        ):
            st.session_state["confirmar_limpar_colecao"] = True
            st.rerun()

    arquivo_colecao = st.file_uploader(
        "Importar uma coleção exportada em JSON",
        type=["json"], key="importar_colecao_json",
    )
    if arquivo_colecao is not None and st.button(
        "📥 Importar coleção do arquivo", key="importar_colecao",
        use_container_width=True,
    ):
        try:
            _, importados = _colecao_atual().importar_json(
                arquivo_colecao.getvalue()
            )
        except colecao.ColecaoInvalida as erro:
            st.error(
                str(erro) + " Sua coleção atual não foi alterada."
            )
        except Exception:
            st.error(
                "Não consegui importar agora. Sua coleção atual não foi alterada."
            )
        else:
            st.session_state["mensagem_colecao_aba"] = (
                "sucesso",
                f"{importados} item(ns) importado(s) para a coleção, "
                "somando nas quantidades que já existiam.",
            )
            st.rerun()

with aba_decks:
    if "decks_salvos" not in st.session_state:
        st.session_state["decks_salvos"] = []
    salvos = st.session_state["decks_salvos"]

    st.caption(
        "💾 Os decks salvos ficam guardados nesta sessão/navegador. "
        "Exporte o arquivo JSON para guardar de forma permanente e importar "
        "em outro aparelho. Cadastro com login é uma evolução futura."
    )

    # --- Meus decks salvos: abrir, excluir, exportar e importar ---
    st.subheader("📚 Meus decks")
    if salvos:
        nomes_salvos = [d["nome"] for d in salvos]
        escolhido = st.selectbox("Deck salvo", nomes_salvos, key="deck_escolhido")
        col_abrir, col_excluir, col_exportar = st.columns(3)
        if col_abrir.button("📂 Abrir e analisar"):
            d = decks_salvos.encontrar(salvos, escolhido)
            st.session_state["jogo_deck"] = d["jogo"]
            st.session_state["lista_deck"] = d["lista"]
            st.session_state["analisar_ao_abrir"] = True
            st.rerun()
        if col_excluir.button("🗑️ Excluir deck"):
            st.session_state["decks_salvos"] = decks_salvos.remover(salvos, escolhido)
            st.success(f'Deck "{escolhido}" excluído.')
            st.rerun()
        col_exportar.download_button(
            "⬇️ Exportar decks (JSON)",
            data=decks_salvos.exportar_json(salvos),
            file_name="meus-decks-cardscan.json",
            mime="application/json",
        )
    else:
        st.info("Você ainda não salvou nenhum deck. Cole uma lista abaixo, dê um nome e salve.")

    arquivo = st.file_uploader("Importar decks de um arquivo JSON exportado", type=["json"])
    if arquivo is not None and st.button("📥 Importar decks do arquivo"):
        try:
            importados = decks_salvos.importar_json(arquivo.getvalue())
        except decks_salvos.DeckInvalido as e:
            st.error(str(e))
        else:
            resultado, adicionados, ignorados = decks_salvos.mesclar(salvos, importados)
            st.session_state["decks_salvos"] = resultado
            if adicionados:
                st.success("Decks importados: " + ", ".join(adicionados))
            if ignorados:
                st.warning(
                    "Ignorados por já existirem com esse nome: " + ", ".join(ignorados)
                )
            st.rerun()

    st.divider()

    # --- Editor e análise ---
    jogo_deck = st.selectbox("Jogo do deck", ["Magic", "Pokémon"], key="jogo_deck")
    if "lista_deck" not in st.session_state:
        st.session_state["lista_deck"] = "4 Lightning Bolt\n4 Monastery Swiftspear\n20 Mountain"
    lista = st.text_area(
        "Cole a lista do deck (uma carta por linha, ex.: 4 Lightning Bolt)",
        height=220,
        key="lista_deck",
    )

    col_nome, col_salvar = st.columns([2, 1])
    nome_deck = col_nome.text_input(
        "Nome para salvar este deck", placeholder="Ex.: Meu Commander", key="nome_deck"
    )
    if col_salvar.button("💾 Salvar deck"):
        try:
            st.session_state["decks_salvos"] = decks_salvos.adicionar(
                salvos, {"nome": nome_deck, "jogo": jogo_deck, "lista": lista}
            )
        except decks_salvos.DeckInvalido as e:
            st.warning(str(e))
            st.session_state["sobrescrever_pendente"] = nome_deck.strip()
        else:
            st.session_state.pop("sobrescrever_pendente", None)
            st.success(f'Deck "{nome_deck.strip()}" salvo! Exporte o JSON para guardar de vez.')
            st.rerun()
    pendente = st.session_state.get("sobrescrever_pendente")
    if pendente and decks_salvos.encontrar(salvos, pendente):
        if st.button(f'⚠️ Sobrescrever o deck "{pendente}"'):
            try:
                st.session_state["decks_salvos"] = decks_salvos.adicionar(
                    salvos,
                    {"nome": pendente, "jogo": jogo_deck, "lista": lista},
                    sobrescrever=True,
                )
            except decks_salvos.DeckInvalido as e:
                st.error(str(e))
            else:
                st.session_state.pop("sobrescrever_pendente", None)
                st.success(f'Deck "{pendente}" atualizado!')
                st.rerun()

    analisar_agora = st.button("Analisar deck") or st.session_state.pop("analisar_ao_abrir", False)
    if analisar_agora and lista.strip():
        itens = deck.ler_lista(lista)
        nomes = [nome for _, nome in itens]
        try:
            with st.spinner(f"Identificando {len(nomes)} cartas..."):
                cartas = buscar_varias_cache(jogo_deck, tuple(nomes))
        except requests.RequestException as erro:
            cartas = {}
            mostrar_erro_api(erro)
        resumo = deck.analisar(itens, cartas)

        col1, col2, col3 = st.columns(3)
        col1.metric("Total de cartas", resumo["total_cartas"])
        col2.metric("Preço total do deck", preco_principal(resumo["preco_total_usd"]))
        if COTACAO:
            col2.caption(f"≈ {cotacao.formatar_usd(resumo['preco_total_usd'])}")
        col3.metric("Cartas identificadas", f"{len(cartas)}/{len(nomes)}")

        if any(getattr(c, "fonte", None) == "magicthegathering.io" for c in cartas.values()):
            st.caption(
                "ℹ️ A Scryfall bloqueou a consulta, então as cartas vieram da "
                "magicthegathering.io, que não publica preços — o preço total "
                "pode estar incompleto."
            )
        if resumo["nao_encontradas"]:
            st.warning("Não encontradas: " + ", ".join(resumo["nao_encontradas"]))

        if resumo["curva_mana"]:
            st.subheader("Curva de mana")
            st.bar_chart(resumo["curva_mana"])
        if resumo["cores"]:
            st.subheader("Cores / tipos de energia")
            st.bar_chart(resumo["cores"])
        if resumo["tipos"]:
            st.subheader("Tipos de carta")
            st.bar_chart(resumo["tipos"])

        st.subheader("Cartas do deck")
        linhas = []
        for qtd, nome_carta in itens:
            carta = cartas.get(nome_carta)
            linhas.append({
                "Qtd": qtd,
                "Carta": nome_carta,
                "Edição": carta.edicao if carta else "—",
                "Raridade": carta.raridade if carta else "—",
                "Preço (R$)": preco_principal(carta.preco_usd) if carta and carta.preco_usd else "—",
                "Preço (US$)": cotacao.formatar_usd(carta.preco_usd) if carta and carta.preco_usd else "—",
            })
        st.dataframe(linhas, use_container_width=True)

st.caption(f"CardScan v{VERSAO_APP} · OCR v{VERSAO_OCR_ATUAL}")
