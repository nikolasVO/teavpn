# Browsers/system libraries match the exact Python Playwright runtime.
FROM mcr.microsoft.com/playwright/python:v1.64.1-noble@sha256:330d401ae23c905896a0c26c66c36fc971b621519e7b11b435a8328d7bf6e031
RUN apt-get update && apt-get install -y --no-install-recommends iproute2 util-linux openssl \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir playwright==1.64.1 pyee==13.0.1 greenlet==3.5.6 typing-extensions==4.16.0 \
    && useradd --system --no-create-home teavpn-proxy \
    && useradd --system --no-create-home teavpn-browser
ENV PYTHONPATH=/opt/worker PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
ENTRYPOINT ["python", "/opt/tests/integration_service_probe_browser.py"]
