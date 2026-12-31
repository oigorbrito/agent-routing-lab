#!/usr/bin/env sh
# Run the offline agentic MVP tests locally, the way .github/workflows/agentic-mvp.yml does:
# pinned pydantic-ai source, its locked dependencies, a disposable Docker image, no network.
# Needs Docker and git. The real BoxLite gate (KVM) is not run here.
#
#   sh scripts/run_agentic_tests.sh            # from the repository root
#
# Behind a TLS-intercepting proxy, put its CA in $ARL_EXTRA_CA (a PEM file path);
# it is copied into the image only for the dependency download.
set -eu
PIN=ba7d24e967df589123fbcdd696ae341addc197a9
ROOT=$(cd "$(dirname "$0")/.." && pwd)
WORK=${ARL_AGENTIC_WORKDIR:-"$ROOT/runs/agentic-source"}
IMAGE=arl-mvp:local

if [ ! -d "$WORK/.git" ]; then
  git init -q "$WORK"
  git -C "$WORK" fetch -q --depth=1 https://github.com/pydantic/pydantic-ai.git "$PIN"
  git -C "$WORK" checkout -q --detach FETCH_HEAD
fi
test "$(git -C "$WORK" rev-parse HEAD)" = "$PIN"

CA_LINE=""
if [ -n "${ARL_EXTRA_CA:-}" ]; then
  cp "$ARL_EXTRA_CA" "$WORK/extra-ca.crt"
  CA_LINE="COPY extra-ca.crt /usr/local/share/ca-certificates/extra-ca.crt
RUN update-ca-certificates
ENV SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt UV_NATIVE_TLS=true"
fi
cat > "$WORK/Dockerfile.arl" <<DOCKER
FROM python:3.12
$CA_LINE
WORKDIR /src
COPY . .
RUN pip install --no-cache-dir uv && uv sync --locked --package pydantic-ai-slim --package pydantic-ai-harness --package pydantic-ai-pax --extra boxlite
DOCKER
docker build --network host ${HTTPS_PROXY:+--build-arg HTTPS_PROXY="$HTTPS_PROXY"} -q -f "$WORK/Dockerfile.arl" -t "$IMAGE" "$WORK" >/dev/null

status=0
for t in agentic_mvp_smoke agentic_workspace_smoke agentic_budget_smoke agentic_budget_model_smoke \
         agentic_policy_smoke agentic_pax_interactive agentic_e2e agentic_budget_transport_smoke agentic_local_mode; do
  if out=$(docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges -e TERM=xterm-256color \
      -v "$ROOT":/arl:ro "$IMAGE" sh -c "
        mkdir -p /src/arl && cd /arl &&
        cp -r harness adapter_lab adapters cascade deployment benchmark memory observability simulation /src/arl/ &&
        cp tests/$t.py /src/arl/ && cd /src && PYTHONPATH=/src:/src/arl .venv/bin/python arl/$t.py" 2>&1); then
    printf '%s\n' "$out" | tail -1
  else
    printf '%s\n' "$out" | tail -5
    echo "FAILED $t"; status=1
  fi
done
exit $status
