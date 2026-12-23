FROM debian:13-slim
# git, what mise's installer needs, and libatomic1, which mise's node needs on Linux
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl git libatomic1 \
    && rm -rf /var/lib/apt/lists/*
RUN curl -fsSL https://mise.run -o /tmp/mise-install.sh \
    && sh /tmp/mise-install.sh \
    && rm /tmp/mise-install.sh
ENV PATH="/root/.local/bin:/root/.local/share/mise/shims:${PATH}" NO_COLOR=1 COLUMNS=200
COPY . /work
WORKDIR /work/python-package
