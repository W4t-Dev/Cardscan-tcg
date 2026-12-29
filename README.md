# CardScan TCG

Identificador de cartas de **Pokémon** e **Magic: The Gathering**: busque pelo
nome (e, nas próximas versões, pela foto) e veja edição, raridade, imagem
oficial e preço de mercado.

## Como funciona

Cada jogo tem uma API pública com formato próprio — [TCGdex](https://tcgdex.dev)
para Pokémon e [Scryfall](https://scryfall.com/docs/api) para Magic. O projeto
converte as respostas das duas para um formato único (`src/carta.py`), com um
adaptador por jogo. Assim, a interface não precisa saber de qual jogo a carta é.

## Roadmap

- [x] Estrutura do projeto e modelo `Carta`
- [x] V1 — Busca por nome nos dois jogos + tela Streamlit
- [ ] V2 — Foto da carta com OCR (nome e número da coleção)
- [ ] V3 — OpenCV: detectar e endireitar a carta na foto
- [ ] V4 — Coleção pessoal em SQL com valor total
- [x] V5 (parcial) — Aba de decks: importar lista, curva de mana, cores/tipos e preço total
- [ ] V6 — API em FastAPI + frente em React

## Como rodar

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Tecnologias

Python · Streamlit · Requests · (em breve) OpenCV, OCR, SQLite, FastAPI

## Sobre

Projeto de portfólio de Igor Costa ([@W4t-Dev](https://github.com/W4t-Dev)),
unindo experiência em operação industrial, visão computacional e
desenvolvimento. Dados e imagens das cartas pertencem aos seus respectivos
detentores; este projeto apenas consulta APIs públicas.
