"""CardScan TCG — identificação de cartas e análise de decks (Streamlit).

Rode com: streamlit run app.py
"""
import requests
import streamlit as st

from src import cotacao, deck, magic, pokemon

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
    .stButton > button { border-radius:999px; border:1px solid #d4af37; font-weight:600; }
    .carta-card { background:linear-gradient(160deg,#1a1f2e,#12172a); border:1px solid #d4af3755;
        border-radius:18px; padding:1.2rem 1.4rem; box-shadow:0 10px 30px rgba(0,0,0,.45); }
    .carta-card h2 { color:#f6e27a; margin:.1rem 0 .4rem; }
    .selo { display:inline-block; padding:.15rem .6rem; border-radius:999px; font-size:.8rem;
            background:#d4af3722; border:1px solid #d4af3766; color:#f6e27a; margin-right:.35rem; }
    </style>
    <div class="hero">
      <h1>🃏 CardScan TCG</h1>
      <p>Identifique cartas de <b>Pokémon</b> e <b>Magic: The Gathering</b> e analise seus decks</p>
      <div class="linha"></div>
    </div>
    """,
    unsafe_allow_html=True,
)

@st.cache_data(ttl=3600, show_spinner=False)
def buscar_carta_cache(jogo: str, nome: str):
    """Busca com cache de 1h — evita repetir chamadas às APIs públicas."""
    modulo = magic if jogo == "Magic" else pokemon
    return modulo.buscar_carta(nome.strip())


@st.cache_data(ttl=3600, show_spinner=False)
def buscar_varias_cache(jogo: str, nomes: tuple):
    modulo = magic if jogo == "Magic" else pokemon
    return modulo.buscar_varias(list(nomes))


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


aba_busca, aba_decks = st.tabs(["🔎 Buscar carta", "🃏 Decks"])

with aba_busca:
    jogo = st.selectbox("Jogo", ["Magic", "Pokémon"], key="jogo_busca")
    exemplos = ["Sol Ring", "Lightning Bolt", "Counterspell"] if jogo == "Magic" else ["Pikachu", "Charizard", "Gengar"]
    st.caption("Sem ideia do que testar? Toque em um exemplo:")
    cols_ex = st.columns(len(exemplos))
    for col, ex in zip(cols_ex, exemplos):
        if col.button(ex, key=f"ex_{jogo}_{ex}"):
            st.session_state["nome_carta"] = ex
    nome = st.text_input("Nome da carta", placeholder="Ex.: Sol Ring ou Pikachu", key="nome_carta")
    if st.button("Buscar") and nome:
        try:
            with st.spinner("Consultando a API..."):
                carta = buscar_carta_cache(jogo, nome)
        except requests.RequestException:
            carta = "erro"
            st.warning("A API do jogo está indisponível no momento. Tente de novo em alguns minutos.")
        if carta is None:
            st.error("Carta não encontrada. Confira o nome e tente de novo.")
        elif carta != "erro":
            st.markdown('<div class="carta-card">', unsafe_allow_html=True)
            col_img, col_dados = st.columns([1, 2])
            if carta.imagem_url:
                col_img.image(carta.imagem_url, caption=carta.nome)
            selos = f'<span class="selo">{carta.edicao}</span><span class="selo">{carta.raridade}</span>'
            if carta.tipo:
                selos += f'<span class="selo">{carta.tipo}</span>'
            col_dados.markdown(f"<h2>{carta.nome}</h2>{selos}", unsafe_allow_html=True)
            m1, m2 = col_dados.columns(2)
            if carta.preco_usd:
                m1.metric("💰 Preço de mercado", preco_principal(carta.preco_usd))
                if COTACAO:
                    m1.caption(f"≈ {cotacao.formatar_usd(carta.preco_usd)}")
            if carta.numero:
                m2.metric("🔢 Número", carta.numero)
            st.markdown("</div>", unsafe_allow_html=True)

with aba_decks:
    jogo_deck = st.selectbox("Jogo do deck", ["Magic", "Pokémon"], key="jogo_deck")
    exemplo = (
        "4 Lightning Bolt\n4 Monastery Swiftspear\n20 Mountain"
        if jogo_deck == "Magic"
        else "4 Pikachu\n2 Charizard\n20 Energia de Fogo"
    )
    lista = st.text_area(
        "Cole a lista do deck (uma carta por linha, ex.: 4 Lightning Bolt)",
        value=exemplo,
        height=220,
    )
    if st.button("Analisar deck") and lista.strip():
        itens = deck.ler_lista(lista)
        nomes = [nome for _, nome in itens]
        try:
            with st.spinner(f"Identificando {len(nomes)} cartas..."):
                cartas = buscar_varias_cache(jogo_deck, tuple(nomes))
        except requests.RequestException:
            cartas = {}
            st.warning("A API do jogo está indisponível no momento. Tente de novo em alguns minutos.")
        resumo = deck.analisar(itens, cartas)

        col1, col2, col3 = st.columns(3)
        col1.metric("Total de cartas", resumo["total_cartas"])
        col2.metric("Preço total do deck", preco_principal(resumo["preco_total_usd"]))
        if COTACAO:
            col2.caption(f"≈ {cotacao.formatar_usd(resumo['preco_total_usd'])}")
        col3.metric("Cartas identificadas", f"{len(cartas)}/{len(nomes)}")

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
