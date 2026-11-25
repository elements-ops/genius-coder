# 天才程序员逆向沙箱
# 作者：山泽野修
# 运行时必须加 --network none。镜像体积大约 1.5–2.5 GB，主要来自 JDK 和 Ghidra。
# 若 GHIDRA_URL 返回 404，到 https://github.com/NationalSecurityAgency/ghidra/releases
# 复制最新 PUBLIC zip 链接后重新构建。

FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive \
    GHIDRA_HOME=/opt/ghidra

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl unzip \
        openjdk-17-jre-headless \
        radare2 \
        binwalk \
        yara \
        python3 python3-pip \
    && (apt-get install -y --no-install-recommends rizin || echo "当前 Debian 源没有 rizin，已保留 radare2") \
    && rm -rf /var/lib/apt/lists/* \
    && pip3 install --break-system-packages --no-cache-dir lief capstone pefile

ARG GHIDRA_URL=https://github.com/NationalSecurityAgency/ghidra/releases/download/Ghidra_11.2.1_build/ghidra_11.2.1_PUBLIC_20241105.zip
RUN curl -fsSL "$GHIDRA_URL" -o /tmp/ghidra.zip \
    && unzip -q /tmp/ghidra.zip -d /opt \
    && mv /opt/ghidra_* "$GHIDRA_HOME" \
    && ln -sf "$GHIDRA_HOME/support/analyzeHeadless" /usr/local/bin/analyzeHeadless \
    && rm /tmp/ghidra.zip

WORKDIR /work
CMD ["r2", "-v"]
