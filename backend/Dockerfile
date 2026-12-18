FROM python:3.12-slim
WORKDIR /app
# BLAST and Nextflow run on Ferrum's WES (deploy/compute/Dockerfile), not here.
RUN apt-get update && apt-get install -y \
    gcc g++ \
    curl && \
    rm -rf /var/lib/apt/lists/*

COPY requirements.lock .
RUN pip install --no-cache-dir --require-hashes --no-deps \
    --extra-index-url https://download.pytorch.org/whl/cpu \
    -r requirements.lock
# Pre-download embedding model (~420MB, multilingual DE/EN/50+)
RUN python -c "\
from sentence_transformers import SentenceTransformer; \
SentenceTransformer('sentence-transformers/paraphrase-multilingual-mpnet-base-v2'); \
print('Embedding model downloaded.')\
"
COPY . .
ARG APP_VERSION=0.2.19
ENV APP_VERSION=${APP_VERSION}
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/v1/health')" || exit 1

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
