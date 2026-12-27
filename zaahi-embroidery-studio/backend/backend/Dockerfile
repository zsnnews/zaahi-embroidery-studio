# Zaahi Embroidery Studio backend: FastAPI + Ink/Stitch (headless) + pyembroidery
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends \
        git libcairo2 libglib2.0-0 ca-certificates && \
    rm -rf /var/lib/apt/lists/*

# --- Ink/Stitch v3.3.0 (GPLv3), run as a separate command-line process ---
ARG INKSTITCH_TAG=v3.3.0
RUN git clone --depth 1 --branch ${INKSTITCH_TAG} https://github.com/inkstitch/inkstitch /opt/inkstitch && \
    rm -rf /opt/inkstitch/.git
COPY inkstitch/requirements-inkstitch.txt /tmp/req-ink.txt
RUN python -m venv /opt/iks && \
    /opt/iks/bin/pip install -r /tmp/req-ink.txt && \
    /opt/iks/bin/pip install --no-deps inkex==1.4.1
# Lets Ink/Stitch's CLI import its (unused) wxPython GUI modules on a server.
COPY inkstitch/sitecustomize.py /opt/wxstub/sitecustomize.py

# --- API ---
WORKDIR /srv
COPY requirements.txt .
RUN python -m venv /opt/venv && /opt/venv/bin/pip install -r requirements.txt
COPY app ./app

RUN useradd --create-home --uid 10001 zes && mkdir -p /data/zes && chown -R zes /data /srv /opt/inkstitch
USER zes

ENV PATH="/opt/venv/bin:$PATH" \
    ZES_DATA_DIR=/data/zes \
    ZES_ENGINE=auto \
    ZES_INKSTITCH_CMD="/opt/iks/bin/python /opt/inkstitch/inkstitch.py" \
    ZES_INKSTITCH_CWD=/opt/inkstitch \
    ZES_INKSTITCH_PYTHONPATH=/opt/wxstub \
    PORT=8000

EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=10s CMD python -c "import urllib.request,os;urllib.request.urlopen('http://127.0.0.1:%s/api/v1/health'%os.environ.get('PORT','8000'))" || exit 1
# One worker: rate limits live in memory; heavy jobs run in a thread pool.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
