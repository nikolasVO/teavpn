# The digest is also recorded and checked in release-lock.json.
FROM debian:bookworm-slim@sha256:c67e92c8099ba22853ab4cfda7cfb494d253d6012ca82dee98ba8976772af018
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       build-essential ca-certificates file gawk gettext git libncurses-dev \
       python3 python3-distutils rsync unzip wget zlib1g-dev zstd \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 builder
RUN mkdir -p /work && chown builder:builder /work
USER builder
WORKDIR /work
