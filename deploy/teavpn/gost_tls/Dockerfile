FROM debian:bookworm-slim@sha256:e67eeead736ff7bbe258ef088bff683635c561b1fcfefad0806c1df4ab49ce0e
RUN apt-get update && apt-get install -y --no-install-recommends build-essential perl cmake git python3 curl ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY openssl.tar.gz engine.tar.gz libprov.tar.gz release.json build.py ./
RUN python3 build.py
COPY provider_build.py ./
RUN python3 provider_build.py
ENV PATH="/opt/gost/bin:${PATH}" OPENSSL_CONF=/opt/gost/openssl.cnf LD_LIBRARY_PATH=/opt/gost/lib
COPY --chmod=0644 lab.py /opt/lab.py
COPY --chmod=0755 xray /opt/xray
USER 65534:65534
ENTRYPOINT ["python3", "/opt/lab.py"]
