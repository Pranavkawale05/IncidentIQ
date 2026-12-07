FROM python:3.11.14-slim AS common
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

FROM common AS lab
COPY lab/ lab/
USER 65534:65534

FROM common AS backend
COPY requirements-ml.txt requirements-ai.txt ./
RUN pip install --no-cache-dir -r requirements-ml.txt -r requirements-ai.txt \
    && mkdir /state && chown 65534:65534 /state
COPY backend/ backend/
COPY runbooks/ runbooks/
ENV OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false TOKENIZERS_PARALLELISM=false
USER 65534:65534
