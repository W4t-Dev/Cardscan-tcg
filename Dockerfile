# Imagem do app Streamlit do CardScan TCG.
#
# Uso local:
#   docker build -t cardscan-tcg .
#   docker run --rm -p 8501:8501 cardscan-tcg
# Depois abra http://localhost:8501
#
# A demonstração pública continua no Streamlit Cloud; este Dockerfile é
# para rodar o mesmo app em qualquer máquina com Docker, sem depender
# do que está instalado nela. O Tesseract (com português) entra porque
# o scanner lê o nome e o número da carta por OCR.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# tesseract-ocr + por: leitura da carta em português e inglês.
# libglib2.0-0: biblioteca que o OpenCV (headless) pede ao importar.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        tesseract-ocr-por \
        libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dependências primeiro: mudando só o código, o Docker reaproveita
# esta camada e o build fica rápido.
COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY app.py ./
COPY src/ ./src/
COPY .streamlit/ ./.streamlit/

# Roda sem ser root.
RUN useradd --create-home appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health', timeout=4)" || exit 1

CMD ["streamlit", "run", "app.py", \
     "--server.port=8501", \
     "--server.address=0.0.0.0", \
     "--server.headless=true"]
