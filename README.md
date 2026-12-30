# CardScan TCG

Identificador de cartas de **Pokémon** e **Magic: The Gathering**: busque pelo
nome ou **fotografe a carta com a câmera do celular** e veja edição, raridade,
imagem oficial e preço de mercado em **reais (R$)**, convertido pela cotação
do dia (Frankfurter), com o valor em US$ como referência.

## 🚀 Demonstração ao vivo

**👉 [Abrir o CardScan TCG ao vivo](https://w4t-dev-cardscan-tcg-app-bihhke.streamlit.app/)**

Busque uma carta de Magic ou Pokémon, veja o preço em reais e monte e salve
seus decks — direto do navegador, inclusive no celular.

## Identificar pela câmera

Na aba de busca, abra **“Identificar pela câmera”** e fotografe a carta (ou
envie uma foto). O app primeiro tenta detectar a carta na foto e
endireitá-la (OpenCV, correção de perspectiva), recorta a faixa do nome já
na carta reta e testa canais de cor e equalização — isso ajuda em carta
dourada/holográfica, onde o texto some no contraste comum. Também testa
recortes bem apertados só no nome, sem o estágio e o PS do lado — foi o
que fez uma Mega Darkrai ex dourada sair de uma leitura sem sentido para
“depa Darkrai EX”, perto o bastante. Sem detecção, usa recortes
proporcionais da foto. Ele pontua o que leu e descarta leitura sem cara
de nome. Depois confere no catálogo do jogo — autocomplete e busca
aproximada da Scryfall para Magic; para Pokémon, busca por trecho na
TCGdex e comparação com o catálogo completo em inglês (o catálogo em
português é parcial e não tem várias cartas físicas recentes; a busca
também cai para o inglês quando não acha em português) — e mostra
**“Você quis dizer...?”** com nomes oficiais clicáveis. O campo de busca
continua editável.

Ele também lê o **número no rodapé** da carta (120/094 no Pokémon;
número do coletor e código do set no Magic) e usa esse número para
buscar a **edição exata** — a Mega Darkrai ex dourada 120, não a comum
048. Na foto real dessa carta dourada, o número 120 leu certo e o total
saiu torto, então o app fica só com o número quando o total não faz
sentido. O número vai para um campo editável: se não ler ou ler errado,
dá para corrigir/digitar antes de buscar, e sem número a busca continua
pelo nome. Leitura de 1 dígito solto é tratada como ruído, não como
número — e se a edição pedida não existir, ou o seletor de jogo estiver
no jogo errado, a busca mostra a carta pelo nome (ou no outro jogo, com
aviso) em vez de dizer que não encontrou.

Para ler bem: boa luz, sem brilho de sleeve e carta ocupando boa parte da
tela (pode estar um pouco inclinada, o app endireita). Se a foto não render uma leitura confiável, o app pede outra
foto em vez de preencher a busca com lixo; o campo manual continua ali.
No rodapé aparece a versão do app e do OCR, e ao enviar uma foto o app
mostra tamanho/dimensões dela e a versão do Tesseract — útil para
diagnosticar leitura estranha por print.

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
- [x] V2 — Foto da carta com OCR do nome (câmera do celular ou upload, campo editável)
- [x] V2.1 — OCR também do número da coleção, com busca da edição exata
- [x] V3 — OpenCV: detectar e endireitar a carta na foto (perspectiva + canais de cor p/ carta dourada)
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

Python · Streamlit · Requests · Pillow · OpenCV · Tesseract OCR · (em breve) SQLite, FastAPI

## Sobre

Projeto de portfólio de Igor Costa ([@W4t-Dev](https://github.com/W4t-Dev)),
unindo experiência em operação industrial, visão computacional e
desenvolvimento. Dados e imagens das cartas pertencem aos seus respectivos
detentores; este projeto apenas consulta APIs públicas.
