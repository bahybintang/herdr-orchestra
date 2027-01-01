# syntax=docker/dockerfile:1
# Targets: demo (small, invented alerts), test (the test suite), agent (the default, with the tools of an investigator).
# Base images are pinned by digest and downloads by checksum. docs/operations.md tells how to raise them.
# The page is the same for every platform, so it is built once, on the machine that builds.
FROM --platform=$BUILDPLATFORM node:24-trixie-slim@sha256:fc3d17e5f2086c620cceb5410af6a7b1e44e6e3079865fbd991101784c896fe6 AS ui
WORKDIR /src/ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY ui/ ./
RUN npm run build                                   # writes /src/oncall_agent/static

FROM python:3.15-slim-trixie@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a AS base
ARG UID=1000
RUN apt-get update && apt-get install -y --no-install-recommends tini && rm -rf /var/lib/apt/lists/* \
 && useradd --uid "$UID" --user-group --create-home --shell /usr/sbin/nologin oncall \
 && install -d -m 700 -o oncall -g oncall /var/lib/oncall-agent /home/oncall/.aws /home/oncall/.kube /home/oncall/.kube/configs
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 LANG=C.UTF-8 HOME=/home/oncall \
    ONCALL_HOME=/var/lib/oncall-agent ONCALL_BIND=0.0.0.0
WORKDIR /app
COPY bin/oncall /usr/local/bin/oncall
COPY oncall_agent/ oncall_agent/
COPY --from=ui /src/oncall_agent/static/ oncall_agent/static/
USER oncall
ENTRYPOINT ["tini", "--", "python3", "-m", "oncall_agent"]

FROM base AS demo
EXPOSE 8801
HEALTHCHECK --interval=30s --timeout=6s --start-period=15s CMD ["python3", "-m", "oncall_agent", "health", "8801"]
CMD ["demo", "busy", "8801"]

FROM base AS test
USER root
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml ./
COPY config/ config/
COPY tests/ tests/
COPY mods/ mods/
COPY ui/src/ ui/src/
USER oncall
ENTRYPOINT ["python3", "-m", "tests"]

# The build platform downloads for the target platform, so nothing here runs under emulation.
FROM --platform=$BUILDPLATFORM debian:trixie-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979 AS tools
ARG TARGETARCH
ARG AWS_VERSION=2.44.8 KUBECTL_VERSION=1.38.0 CLAUDE_VERSION=2.1.354
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl unzip && rm -rf /var/lib/apt/lists/*
RUN set -eu; \
    case "$TARGETARCH" in \
      amd64) aws=x86_64;  claude=linux-x64; \
             aws_sha=26bcf80dd4a42ea441b4d0e6a993bc517814e4aa2af56d9b943996148cbeae32; \
             kubectl_sha=1926169e7cc6b4db41157ea544fb523ef2bf610602d2685839e5628fea9c6cdd; \
             claude_sha=90de4f327e39b750d9592f5c5254b398f43b5dbc6faa91dc688b7006966ed7e5 ;; \
      arm64) aws=aarch64; claude=linux-arm64; \
             aws_sha=6310548fa94e90bfa2a789495d841076a5997ae484ede67dca89c7e649a8e348; \
             kubectl_sha=221b7e17e75568a6b65f8c73e8c2db5392784c0083328b83e9c80e603817eee0; \
             claude_sha=55193c39ec51dd1c4629b69717761f1ce4ff2fa1f119f8d9d99e5a23c27546ef ;; \
      *) echo "no tools for $TARGETARCH" >&2; exit 1 ;; \
    esac; \
    get() { curl -fsSL --retry 3 -o "$2" "$1"; echo "$3  $2" | sha256sum -c -; }; \
    mkdir -p /out/bin; cd /tmp; \
    get "https://awscli.amazonaws.com/awscli-exe-linux-$aws-$AWS_VERSION.zip" aws.zip "$aws_sha"; \
    get "https://dl.k8s.io/release/v$KUBECTL_VERSION/bin/linux/$TARGETARCH/kubectl" /out/bin/kubectl "$kubectl_sha"; \
    get "https://downloads.claude.ai/claude-code-releases/$CLAUDE_VERSION/$claude/claude" /out/bin/claude "$claude_sha"; \
    unzip -q aws.zip; mv aws/dist /out/aws-cli; ln -s ../aws-cli/aws /out/bin/aws; \
    chmod 755 /out/bin/kubectl /out/bin/claude; chmod -R go+rX /out

FROM base AS agent
USER root
RUN apt-get update && apt-get install -y --no-install-recommends git jq openssh-client && rm -rf /var/lib/apt/lists/*
COPY --from=tools /out/ /usr/local/
USER oncall
ENV ONCALL_LEAVE_ON_STOP=1 DISABLE_AUTOUPDATER=1
EXPOSE 8787
HEALTHCHECK --interval=30s --timeout=6s --start-period=60s CMD ["python3", "-m", "oncall_agent", "health"]
