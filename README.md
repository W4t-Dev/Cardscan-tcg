# CardScan TCG

Identificador de cartas de **Pokémon** e **Magic: The Gathering**: busque pelo
nome (e, nas próximas versões, pela foto) e veja edição, raridade, imagem
oficial e preço de mercado em **reais (R$)**, convertido pela cotação do dia
(Frankfurter), com o valor em US$ como referência.

## 🚀 Demonstração ao vivo

**👉 [Abrir o CardScan TCG ao vivo](https://w4t-dev-cardscan-tcg-app-bihhke.streamlit.app/)**

Busque uma carta de Magic ou Pokémon, veja o preço em reais e monte e salve
seus decks — direto do navegador, inclusive no celular.

## Meus decks

Na aba **Decks** você pode **salvar seus decks com nome** (Magic ou Pokémon),
abrir um deck salvo para analisar preço em R$, curva de mana e cores/tipos, e
excluir quando quiser. Os decks ficam guardados na sessão/navegador; para
guardar de forma permanente, **exporte o arquivo JSON** (`meus-decks-cardscan.json`)
e **importe** depois, inclusive em outro aparelho. Cadastro com login e
sincronização na nuvem são evolução futura.

## Como funciona

Cada jogo tem uma API pública com formato próprio — [TCGdex](https://tcgdex.dev)
para Pokémon e [Scryfall](https://scryfall.com/docs/api) para Magic. O projeto
converte as respostas das duas para um formato único (`src/carta.py`), com um
adaptador por jogo. Assim, a interface não precisa saber de qual jogo a carta é.

Se a Scryfall bloquear a consulta (HTTP 403/429, comum em IPs compartilhados
de nuvem), o adaptador de Magic cai automaticamente para a API pública
[magicthegathering.io](https://docs.magicthegathering.io/), que identifica a
carta mas não publica preços — nesse caso a interface mostra o preço como
indisponível, sem inventar valor.

## Roadmap

- [x] Estrutura do projeto e modelo `Carta`
- [x] V1 — Busca por nome nos dois jogos + tela Streamlit
- [ ] V2 — Foto da carta com OCR (nome e número da coleção)
- [ ] V3 — OpenCV: detectar e endireitar a carta na foto
- [ ] V4 — Coleção pessoal em SQL com valor total
- [x] V5 (parcial) — Aba de decks: importar lista, curva de mana, cores/tipos e preço total
- [x] Meus decks: salvar com nome, abrir, excluir, exportar e importar em JSON
- [ ] V6 — API em FastAPI + frente em React
- [x] Preparação para publicação no Streamlit Cloud (cache, tratamento de erro de API, testes)
- [x] Publicação no Streamlit Cloud e link de demonstração

## Como rodar

```bash
pip install -r requirements.txt
streamlit run app.py
```

Testes (lógica pura, sem rede): `python -m pytest tests/`

## Publicar no Streamlit Cloud

1. Acesse [share.streamlit.io](https://share.streamlit.io) e entre com o GitHub.
2. **Create app** → **Deploy a public app from GitHub**.
3. Repository: `W4t-Dev/Cardscan-tcg` · Branch: `main` · Main file path: `app.py`.
4. **Deploy** e aguarde a instalação; depois copie o link gerado para a seção de demonstração acima.

## Tecnologias

Python · Streamlit · Requests · (em breve) OpenCV, OCR, SQLite, FastAPI

## Sobre

Projeto de portfólio de Igor Costa ([@W4t-Dev](https://github.com/W4t-Dev)),
unindo experiência em operação industrial, visão computacional e
desenvolvimento. Dados e imagens das cartas pertencem aos seus respectivos
detentores; este projeto apenas consulta APIs públicas.
