FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    ZAPRET_STRATEGY="general (ALT11).nfqws2" \
    ZAPRET_STRATEGY_REF="main" \
    ZAPRET2_VERSION="v1.0.8" \
    ZAPRET_UPDATE_INTERVAL="21600" \
    SOCKS_HOST=0.0.0.0 \
    SOCKS_PORT=1080

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bash \
        ca-certificates \
        curl \
        gawk \
        git \
        iproute2 \
        nftables \
        procps \
        python3 \
    && rm -rf /var/lib/apt/lists/*

# Yinkahah implementation: zapret2/nfqws2 + Flowseal strategies.
RUN git clone --depth 1 https://github.com/Yinkahah/zapret-discord-youtube-linux2 /opt/zapret \
    && cd /opt/zapret \
    && chmod +x service.sh \
    && ( ./service.sh download-deps -z2 v1.0.8 -s main > /tmp/download-deps.log 2>&1 \
         || { tail -n 80 /tmp/download-deps.log; exit 1; } )

# download-deps validates strategies via "nfqws2 --dry-run", which fails in an
# unprivileged docker build (running as root it tries droproot/dropcaps, but
# CAP_NET_ADMIN/CAP_NET_RAW are not available during build). Convert explicitly
# without dry-run validation; the runtime container has the required caps.
RUN cd /opt/zapret \
    && python3 convert_zapret1_to_zapret2.py --all --force --no-validate \
        --input-dir zapret-latest \
        --output-dir generated-strategies \
        --runtime-dir zapret-latest \
        --nfqws2 zapret2-latest/nfqws2 \
        --lua-dir zapret2-latest/lua \
    && ls generated-strategies/*.nfqws2 >/dev/null \
    && cp zapret-latest/.service/ipset-service.txt zapret-latest/lists/ipset-all.txt \
    && test "$(wc -l < zapret-latest/lists/ipset-all.txt)" -gt 1000 \
    && mkdir -p .state \
    && git ls-remote https://github.com/Flowseal/zapret-discord-youtube refs/heads/main | cut -f1 | head -n1 > .state/flowseal.sha \
    && test -s .state/flowseal.sha

COPY socks5.py /usr/local/bin/socks5.py
COPY entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/socks5.py /usr/local/bin/entrypoint.sh

EXPOSE 1080/tcp

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
