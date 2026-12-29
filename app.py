"""CardScan TCG — identificação de cartas e análise de decks (Streamlit).

Rode com: streamlit run app.py
"""
import streamlit as st

from src import deck, magic, pokemon

st.set_page_config(page_title="CardScan TCG", layout="wide")
st.title("CardScan TCG")
st.caption("Identifique cartas de Pokémon e Magic e analise seus decks.")

aba_busca, aba_decks = st.tabs(["🔎 Buscar carta", "🃏 Decks"])

with aba_busca:
    jogo = st.selectbox("Jogo", ["Magic", "Pokémon"], key="jogo_busca")
    nome = st.text_input("Nome da carta", placeholder="Ex.: Sol Ring ou Pikachu")
    if st.button("Buscar") and nome:
        buscar = magic.buscar_carta if jogo == "Magic" else pokemon.buscar_carta
        with st.spinner("Consultando a API..."):
            carta = buscar(nome)
        if carta is None:
            st.error("Carta não encontrada. Confira o nome e tente de novo.")
        else:
            col_img, col_dados = st.columns([1, 2])
            if carta.imagem_url:
                col_img.image(carta.imagem_url, caption=carta.nome)
            col_dados.subheader(carta.nome)
            col_dados.write(f"**Edição:** {carta.edicao}")
            col_dados.write(f"**Raridade:** {carta.raridade}")
            if carta.tipo:
                col_dados.write(f"**Tipo:** {carta.tipo}")
            if carta.numero:
                col_dados.write(f"**Número:** {carta.numero}")
            if carta.preco_usd:
                col_dados.metric("Preço de mercado", f"US$ {carta.preco_usd:.2f}")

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
        buscar_varias = magic.buscar_varias if jogo_deck == "Magic" else pokemon.buscar_varias
        with st.spinner(f"Identificando {len(nomes)} cartas..."):
            cartas = buscar_varias(nomes)
        resumo = deck.analisar(itens, cartas)

        col1, col2, col3 = st.columns(3)
        col1.metric("Total de cartas", resumo["total_cartas"])
        col2.metric("Preço total do deck", f"US$ {resumo['preco_total_usd']:.2f}")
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
                "Preço (US$)": carta.preco_usd if carta else None,
            })
        st.dataframe(linhas, use_container_width=True)
