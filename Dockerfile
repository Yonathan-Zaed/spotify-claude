FROM python:3.12-slim-bookworm

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    DATA_DIR=/tmp/datos \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

# 1) Librerías de Python
COPY requirements.txt requirements-cloud.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt -r requirements-cloud.txt

# 2) Chromium y lo que necesita del sistema (para convertir el Wrapped a PDF)
RUN python -m playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/*

# 3) El código
COPY *.py ./

ENTRYPOINT ["python", "job.py"]
CMD ["historial"]
