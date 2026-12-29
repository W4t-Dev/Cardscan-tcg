"""Download server-side da imagem da carta.

A URL externa (cards.scryfall.io, TCGdex etc.) nem sempre carrega direto no
navegador de quem abre o app publicado. Baixando os bytes aqui e exibindo com
``st.image(bytes)``, a imagem passa pelo próprio servidor do Streamlit e não
depende de hotlink. Se uma URL candidata falhar, tentamos a próxima.
"""
from src import http

# Accept próprio para imagem; o User-Agent identificável vem de src.http.
HEADERS_IMAGEM = {**http.HEADERS, "Accept": "image/avif,image/webp,image/png,image/jpeg,*/*;q=0.8"}
TIMEOUT = 10
TAMANHO_MAXIMO = 12 * 1024 * 1024  # 12 MiB: scan de carta fica bem abaixo disso

# Assinaturas dos formatos que o navegador/Streamlit exibem sem problema.
_ASSINATURAS = (
    b"\xff\xd8\xff",          # JPEG
    b"\x89PNG\r\n\x1a\n",     # PNG
    b"GIF87a", b"GIF89a",     # GIF
)


def _parece_imagem(conteudo: bytes, content_type: str) -> bool:
    if not conteudo or len(conteudo) > TAMANHO_MAXIMO:
        return False
    if content_type.lower().startswith("image/"):
        return True
    if conteudo.startswith(_ASSINATURAS):
        return True
    # WEBP: "RIFF" + tamanho (4 bytes) + "WEBP"
    return len(conteudo) >= 12 and conteudo[:4] == b"RIFF" and conteudo[8:12] == b"WEBP"


def urls_da_carta(carta) -> list[str]:
    """URLs candidatas de imagem, tolerando objetos antigos em cache.

    O st.cache_data pode devolver objetos Carta serializados por uma versão
    anterior do código, sem imagem_urls/urls_imagem/fonte. getattr com
    padrão evita AttributeError e aproveita o que o objeto antigo tiver
    (imagem_url), sem derrubar a página.
    """
    urls = []
    candidatas = []
    try:
        candidatas = list(getattr(carta, "urls_imagem", None) or [])
    except Exception:
        candidatas = []
    for url in [getattr(carta, "imagem_url", None),
                *(getattr(carta, "imagem_urls", None) or []),
                *candidatas]:
        if url and url not in urls:
            urls.append(url)
    return urls


def baixar_imagem(urls) -> bytes | None:
    """Baixa a primeira URL candidata que responder com uma imagem válida.

    ``urls`` pode ser uma URL única, uma sequência de URLs (na ordem de
    preferência: normal, large, png, small, outra impressão...) ou None.
    Devolve os bytes da imagem, ou None se nenhuma candidata funcionar —
    nesse caso a interface mostra um placeholder, nunca um ícone quebrado.
    """
    if not urls:
        return None
    if isinstance(urls, str):
        urls = [urls]
    tentadas = set()
    for url in urls:
        if not url or url in tentadas:
            continue
        tentadas.add(url)
        try:
            resposta = http.get(url, headers=HEADERS_IMAGEM, timeout=TIMEOUT)
        except Exception:
            continue  # erro de rede nesta candidata: tenta a próxima
        if resposta.status_code != 200:
            continue
        conteudo = resposta.content or b""
        if _parece_imagem(conteudo, resposta.headers.get("Content-Type", "")):
            return conteudo
    return None
