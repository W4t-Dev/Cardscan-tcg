# CardScan TCG

[![CI](https://github.com/W4t-Dev/Cardscan-tcg/actions/workflows/ci.yml/badge.svg)](https://github.com/W4t-Dev/Cardscan-tcg/actions/workflows/ci.yml)

[Ver o app](https://w4t-dev-cardscan-tcg-app-bihhke.streamlit.app/)

Jogo Pokémon e Magic, e fiz esse app para identificar carta sem ficar
procurando na mão. Você busca pelo nome ou fotografa a carta com a câmera
do celular, e ele mostra edição, raridade, imagem e preço — em reais,
convertido pela cotação do dia, e também o menor preço à venda no
Brasil, quando tem.

## Identificar pela foto

Essa foi a parte que mais deu trabalho. A primeira leitura de uma carta
minha, uma Mega Darkrai ex dourada, saiu assim: "Vlege Oates". Texto
dourado sobre fundo dourado, carta inclinada na mão — para o leitor de
texto, quase invisível.

Fui ajustando aos poucos. Hoje o app detecta a carta na foto e
endireita com OpenCV, recorta a faixa do nome e testa jeitos diferentes
de ler: canais de cor, contraste, recorte apertado só no nome, uma
variante que apaga o brilho do sleeve. Depois ele confere o que leu no
catálogo oficial do jogo e mostra "Você quis dizer...?" com os nomes
certos para tocar. Se o reflexo apagar o começo do nome e sobrar só
"gico", ele ainda sugere "Radar Tecnológico".

Ele também lê o número no rodapé da carta e usa isso para achar a
edição exata — a Darkrai dourada número 120, não a comum 048. O número
fica num campo editável: se ler errado, você corrige antes de buscar.
Sem número, a busca continua pelo nome. E se a foto não render leitura
confiável, o app pede outra foto em vez de preencher com lixo.

Para ler bem: boa luz, sem brilho de sleeve e carta ocupando boa parte
da tela. Pode estar um pouco inclinada, ele endireita.

### Leitura com IA de visão (opcional, vira a principal)

Com a chave ligada, quem lê a foto primeiro é um modelo de visão da
Groq (qwen/qwen3.8-27b): nome, jogo, número da edição no rodapé e
código da coleção, tudo de uma vez — é o que mais ajuda a acertar a
edição exata, principalmente em arte cheia, dourado e reflexo, onde o
leitor comum sofre. É uma chamada por foto; o botão "Reler com IA"
lê a mesma foto de novo se eu quiser. A resposta passa pela mesma
conferência no catálogo: só preenche nome e número se casar com carta
de verdade; se não casar, vira sugestão para tocar ou aviso honesto,
e o leitor comum entra como reserva. IA não inventa carta aqui.

Essa parte é opcional e vem desligada. Para ligar, a chave gratuita da
Groq vai nos Secrets do Streamlit Cloud como `GROQ_API_KEY` — nunca no
código. O plano gratuito tem limite: cerca de 100 leituras por dia
neste uso. Se bater no limite, ou a IA falhar, o app avisa e usa o
leitor comum de reserva. Sem chave, funciona como antes, só com o
leitor comum. Quem já tiver chave do Hugging Face (`HF_TOKEN`) também
pode usar: ela fica como alternativa, e a Groq tem prioridade quando
as duas existem.

### Quanto acerta, medido

Testei com 100 cartas em fotos simuladas, 50 de Magic e 50 de Pokémon,
incluindo os layouts difíceis: transform, split, battle, saga, frame
antigo, full-art. Na última rodada, nome aproveitável em 73 de 100,
número do rodapé certo em 37 e edição exata em 26. Battle continua o
layout mais fraco e o código do set de Magic lê torto na maioria das
fotos — por isso o campo do número é editável. Prefiro mostrar o número
real do que fingir que acerta tudo.

## Preço

O preço convertido vem da cotação do dólar do dia (Frankfurter), com o
valor em US$ do lado como referência.

O preço no Brasil é o menor preço à venda daquela edição na
[MYP Cards](https://mypcards.com), pela API pública deles, com a
condição da cópia mais barata e a data da consulta. Ele só aparece se a
edição bater — nunca empresto preço de outra edição. LigaMagic e
LigaPokémon ficaram de fora porque não têm API pública para terceiros,
e raspar os sites esbarraria nos termos deles.

## Lista, coleção e decks

- **Scan em lote:** fotografa várias cartas seguidas e monta uma lista
  com preço e total. Dá para exportar em CSV (abre no Excel brasileiro)
  e JSON, e importar de volta.
- **Coleção:** salva as cartas com o preço do dia em que salvou e mostra
  o valor total. Sendo honesto: na demonstração publicada, a coleção
  pode resetar quando o app reinicia, porque não tem login. O jeito de
  guardar de verdade é exportar o JSON.
- **Decks:** cola a lista do deck e vê preço total em reais, curva de
  mana e cores. Dá para salvar decks com nome e exportar/importar em
  JSON.

## Como funciona por dentro

Cada jogo tem sua API pública: [TCGdex](https://tcgdex.dev) para
Pokémon e [Scryfall](https://scryfall.com/docs/api) para Magic. O app
converte as duas para um formato único, então a tela não precisa saber
de qual jogo a carta é. Se a Scryfall bloquear a consulta, o que
acontece em IP de nuvem, ele cai para outra API pública que identifica
a carta mas não tem preço — aí o preço aparece como indisponível, sem
inventar valor.

Também comecei uma API em FastAPI com a mesma busca, devolvendo JSON sem
tela. É o próximo passo do projeto, junto com uma frente em React.

## Como rodar

```bash
pip install -r requirements.txt
streamlit run app.py
```

Testes: `pip install -r requirements-dev.txt` e depois
`python -m pytest tests/`. A cada push, o GitHub Actions roda a mesma
suíte sozinho — o selo no topo mostra se está verde.

Com Docker, sem instalar nada na máquina:

```bash
docker build -t cardscan-tcg .
docker run --rm -p 8501:8501 cardscan-tcg
```

Depois abra http://localhost:8501. A imagem já traz o Tesseract com
português, que o scanner usa para ler a carta.

API:

```bash
pip install -r requirements-api.txt
uvicorn api.main:app --reload
```

- `GET /saude` — confere se a API subiu
- `GET /cartas/buscar?nome=Sol+Ring&jogo=magic` — busca uma carta
  (`jogo` aceita `magic`, `pokemon` ou `auto`; `numero`, `total` e
  `codigo` são opcionais, para pedir a edição exata)
- `GET /docs` — página para testar no navegador

## O que já fiz e o que falta

- [x] Busca por nome nos dois jogos, com preço em reais
- [x] Identificar pela foto, com OCR e correção pelo catálogo
- [x] Leitura opcional com IA de visão (nome + edição), validada no catálogo, com OCR de reserva
- [x] Leitura do número do rodapé e edição exata
- [x] OpenCV para detectar e endireitar a carta
- [x] Scan em lote, com lista, total e exportação
- [x] Coleção salva, com valor total
- [x] Preço no Brasil pela MYP Cards
- [x] Decks salvos, com análise de preço e curva de mana
- [x] CI no GitHub Actions e Dockerfile
- [x] Publicado no Streamlit Cloud
- [ ] API FastAPI publicada com link público
- [ ] Frente em React
- [ ] Login para a coleção não resetar

## Tecnologias

Python, Streamlit, FastAPI, SQLite, OpenCV, Tesseract OCR, Groq
(opcional, leitura da foto com IA), Docker e GitHub Actions.

Projeto meu, Igor Costa ([@W4t-Dev](https://github.com/W4t-Dev)). Os
dados e imagens das cartas são dos donos deles; aqui eu só consulto as
APIs públicas.
