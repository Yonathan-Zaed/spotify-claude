FROM python:3.12-slim-bookworm

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    DATA_DIR=/tmp/data \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

# 1) Python dependencies
COPY requirements.txt requirements-cloud.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt -r requirements-cloud.txt

# 2) Chromium and its system dependencies (to render the Wrapped as PDF).
#    Playwright bundles its own Node.js, which needs libatomic1: the "slim" image doesn't ship it.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libatomic1 libstdc++6 \
 && python -m playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/*

# 3) Application code
COPY *.py ./
COPY static ./static

ENTRYPOINT ["python", "job.py"]
CMD ["history"]
