FROM python:3.12-slim-bookworm

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    DATA_DIR=/tmp/datos \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

# 1) Librerías de Python
COPY requirements.txt requirements-cloud.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt -r requirements-cloud.txt

# 2) Chromium y lo que necesita del sistema (para convertir el Wrapped a PDF).
#    Playwright trae su propio Node.js, que necesita libatomic1: la imagen "slim" no la incluye.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libatomic1 libstdc++6 \
 && python -m playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/*

# 3) El código
COPY *.py ./

ENTRYPOINT ["python", "job.py"]
CMD ["historial"]
