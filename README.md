# CardScan TCG

[![CI](https://github.com/W4t-Dev/Cardscan-tcg/actions/workflows/ci.yml/badge.svg)](https://github.com/W4t-Dev/Cardscan-tcg/actions/workflows/ci.yml)

Identificador de cartas de **Pokémon** e **Magic: The Gathering**: busque pelo
nome ou **fotografe a carta com a câmera do celular** e veja edição, raridade,
imagem oficial, o preço em **reais (R$)** convertido pela cotação do dia
(Frankfurter), com o valor em US$ como referência, e o **preço no Brasil**
(menor preço à venda na [MYP Cards](https://mypcards.com)), um do lado do
outro, cada um com a fonte.

## 🚀 Demonstração ao vivo

**👉 [Abrir o CardScan TCG ao vivo](https://w4t-dev-cardscan-tcg-app-bihhke.streamlit.app/)**

Busque uma carta de Magic ou Pokémon, veja o preço em reais, salve na sua
coleção e monte seus decks — direto do navegador, inclusive no celular.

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

Na v1.3.0 (OCR v10) o scanner ganhou uma segunda fase para os layouts
que fogem do comum: carta split/battle/flip é lida girada, saga e frame
antigo têm recorte de nome menor colado à esquerda, full-art de
treinador tem recorte de nome embaixo, e carta dourada/holográfica
ganha realce morfológico que apaga a arte atrás da letra. O rodapé
ganhou recortes dos dois cantos e da faixa inteira (Pokémon antigo traz
o número à direita), canais de cor novos e voto entre as leituras: o
total e o código que mais variantes leram vencem a leitura torta.
Também lê número com letra (coletor 123a de face dupla, TG12 de galeria)
e barra de 4 dígitos (0123/0456). Poder/resistência (3/4) não vira
número de coleção.

Teste com 100 cartas em fotos simuladas (50 Magic + 50 Pokémon,
amostra estratificada com transform, split, battle, saga, frame
antigo, full-art, GX/V/ex e cartas antigas; carta inclinada sobre
fundo escuro, brilho variado e JPEG), mesma amostra antes/depois:
nome aproveitável para a correção pelo catálogo foi de 60 para 73,
número do rodapé certo de 32 para 37 e edição exata de 20 para 26.
Por categoria: Magic transform 4/4 no nome, saga 1/1, split 1/2,
battle 0/1 (continua o layout mais fraco), frame antigo 3/7 no nome
(o número não existia impresso nessas cartas), full-art Magic 7/10,
Pokémon GX/V/ex/full-art 6/10 no nome e 4/10 no número, Pokémon
antiga 4/10 no número (antes 0/10, o número fica à direita).
O código do set de Magic continua lendo torto na maioria das fotos
simuladas — a edição exata de Magic foi só 1/50; o campo do número
continua editável para corrigir. A leitura ficou mais lenta na
carta difícil, porque testa mais variantes antes de desistir.

Para ler bem: boa luz, sem brilho de sleeve e carta ocupando boa parte da
tela (pode estar um pouco inclinada, o app endireita). Se a foto não render uma leitura confiável, o app pede outra
foto em vez de preencher a busca com lixo; o campo manual continua ali.
Na v1.6.1 (OCR v11), foto pequena ou leitura fragmentada gera um aviso
na tela pedindo foto mais perto e sem reflexo — e mesmo o fragmento é
aproveitado: se o reflexo do sleeve apagar o começo do nome e sobrar só
"gico", o app sugere "Radar Tecnológico" no "Você quis dizer...?",
consultando o catálogo em português e o trecho do nome no Magic. Uma
variante anti-reflexo tenta apagar o brilho do sleeve antes de ler.
No rodapé aparece a versão do app e do OCR, e ao enviar uma foto o app
mostra tamanho/dimensões dela e a versão do Tesseract — útil para
diagnosticar leitura estranha por print.

## Scan em lote

Na v1.4.0 entrou o scan em lote, para passar várias cartas seguidas sem
anotar nada na mão. O caminho é o mesmo de sempre: fotografe a carta (ou
busque pelo nome), confira se é ela mesmo e toque em **“Adicionar à
lista”**. A câmera volta vazia, pronta para a próxima carta. A mesma
carta fotografada de novo soma na quantidade em vez de repetir a linha,
e a mesma foto enviada duas vezes sem querer não entra em dobro.

A lista fica logo abaixo da busca, com carta, edição, número, preço em
R$ e o total. Dá para aumentar ou diminuir a quantidade, remover um
item e limpar a lista toda. Carta sem preço entra na lista igual, mas
fica fora do total, e o app avisa quantas estão sem preço.

Para guardar, exporte: **CSV** abre direto no Excel brasileiro
(separador `;`, decimal com vírgula e acento certo) e **JSON** dá para
importar de volta no próprio app, inclusive em outro aparelho. A lista
mora só na sessão do navegador — se fechar ou recarregar a página sem
exportar, ela some. O app avisa isso na tela.

## Minha coleção

Na v1.5.0 entrou a coleção salva. Depois de fotografar ou buscar uma
carta e conferir se é ela mesmo, toque em **“Salvar na coleção”** — ela
entra com quantidade, edição, número, raridade, jogo e o **preço em R$
do momento em que foi salva**, então o total não muda sozinho quando a
cotação muda. Também dá para salvar a **lista do scan em lote inteira**
de uma vez. A mesma carta salva de novo soma na quantidade, sem repetir
a linha, e tocar duas vezes na mesma leitura não salva em dobro.

Na aba **Coleção** dá para buscar pelo nome ou edição, filtrar por jogo,
ajustar a quantidade, remover um item, limpar tudo (com confirmação) e
ver o **valor total** em R$. Carta sem preço entra na coleção igual, mas
fica fora do total, e o app avisa quantas estão sem preço.

A coleção mora num banco **SQLite** (`src/colecao.py`). Sendo honesto
sobre o limite: nesta demonstração no Streamlit Cloud, esse banco é um
arquivo temporário da instância — **pode resetar** num redeploy ou
reinício, sem conta/login e sem sincronização entre aparelhos. O jeito
durável de guardar é **exportar o JSON** da coleção e **importar** de
volta quando precisar, inclusive em outro aparelho. A importação confere
o arquivo inteiro antes de gravar, soma nas quantidades que já existem
e, se o arquivo for inválido, não apaga nem altera a coleção atual.

## Preço no Brasil

Na v1.6.0 entrou o **preço brasileiro de verdade**, do lado do preço
convertido — um não substitui o outro. O convertido continua sendo o que
entra na lista e na coleção; o brasileiro é referência de mercado aqui:
o **menor preço à venda** daquela edição na
[MYP Cards](https://mypcards.com), com a condição da cópia mais barata
(NM, SP, MP...) e a data da consulta.

A fonte foi escolhida pesquisando as opções daqui. A LigaMagic e a
LigaPokémon não têm API pública oficial para terceiros — quem vende esses
dados raspa os sites da Liga, e raspar por conta própria esbarra nos
termos deles, então ficou de fora (só com parceria/autorização um dia).
A MYP Cards tem [API pública documentada](https://mypcards.github.io/mypcards-api/):
sem cadastro nem chave ela já devolve o menor preço em R$, com o limite de
10 consultas por minuto e 300 por dia por IP — por isso o app consulta uma
vez por carta e guarda o resultado em cache. O detalhe por idioma/impressão
em condição NM e limites maiores pedem um token (conta + solicitação
aprovada em [mypcards.com/acesso-api](https://mypcards.com/acesso-api));
se um dia houver token, é só pôr `MYPCARDS_API_TOKEN` nos secrets do app,
sem mudar código.

O casamento é exigente de propósito: o preço só aparece se a impressão
bater (número do colecionador e/ou edição). Se ninguém estiver vendendo
aquela edição, ou se não der para casar com segurança, o app avisa numa
linha e mostra só o convertido — nunca empresta o preço de outra edição
nem inventa valor.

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
- [x] Scan em lote: fotografar várias cartas seguidas, lista com total em R$, exportar CSV/JSON e importar de volta
- [x] V4 — Coleção pessoal em SQLite com valor total, exportar/importar JSON
  (persistência limitada na demonstração, sem login; condição da carta e
  cruzamento com decks ficam para depois)
- [x] V5 (parcial) — Aba de decks: importar lista, curva de mana, cores/tipos e preço total
- [x] Meus decks: salvar com nome, abrir, excluir, exportar e importar em JSON
- [x] Preço no Brasil: menor preço à venda na MYP Cards (API pública
  oficial), do lado do convertido, com fonte/data/condição; LigaMagic/
  LigaPokémon só com parceria, pois não têm API pública para terceiros
- [x] CI no GitHub Actions (testes a cada push/PR) e Dockerfile do app
- [ ] V6 — API em FastAPI + frente em React (a API já começou: saúde e
  busca de carta reaproveitando o mesmo núcleo do app; falta a frente)
- [x] Preparação para publicação no Streamlit Cloud (cache, tratamento de erro de API, testes)
- [x] Publicação no Streamlit Cloud e link de demonstração

## Como rodar

```bash
pip install -r requirements.txt
streamlit run app.py
```

Testes (lógica pura, sem rede): `python -m pytest tests/`
(instale antes `pip install -r requirements-dev.txt`, que junta app,
API e ferramentas de teste). A cada push e pull request, o GitHub
Actions roda a mesma suíte sozinho — o selo no topo deste README
mostra se está verde.

Com Docker, sem instalar nada na máquina:

```bash
docker build -t cardscan-tcg .
docker run --rm -p 8501:8501 cardscan-tcg
```

Depois abra http://localhost:8501. A imagem já traz o Tesseract com
português, que o scanner usa para ler a carta.

## API (FastAPI)

Começo da V6: a mesma busca do app, devolvendo JSON, sem tela. Ela
reaproveita os adaptadores de `src/` e a busca com fallback (edição
exata, depois nome, depois o outro jogo). As dependências ficam em
`requirements-api.txt`, separadas, para a demonstração no Streamlit
Cloud não carregar peso à toa.

```bash
pip install -r requirements-api.txt
uvicorn api.main:app --reload
```

- `GET /saude` — confere se a API subiu
- `GET /cartas/buscar?nome=Sol+Ring&jogo=magic` — busca uma carta
  (`jogo` aceita `magic`, `pokemon` ou `auto`; `numero`, `total` e
  `codigo` são opcionais, para pedir a edição exata)
- `GET /docs` — documentação interativa para testar no navegador

Carta que não existe responde 404; API do jogo fora do ar responde
502, sem fingir que a carta não existe.

## Publicar no Streamlit Cloud

1. Acesse [share.streamlit.io](https://share.streamlit.io) e entre com o GitHub.
2. **Create app** → **Deploy a public app from GitHub**.
3. Repository: `W4t-Dev/Cardscan-tcg` · Branch: `main` · Main file path: `app.py`.
4. **Deploy** e aguarde a instalação; depois copie o link gerado para a seção de demonstração acima.

## Tecnologias

Python · Streamlit · FastAPI · SQLite · Requests · Pillow · OpenCV ·
Tesseract OCR · Docker · GitHub Actions

## Sobre

Projeto de portfólio de Igor Costa ([@W4t-Dev](https://github.com/W4t-Dev)),
unindo experiência em operação industrial, visão computacional e
desenvolvimento. Dados e imagens das cartas pertencem aos seus respectivos
detentores; este projeto apenas consulta APIs públicas.
