#!/usr/bin/env bash
set -euo pipefail

if [[ "$#" -eq 0 ]]; then
  printf 'Usage: bash run_kubric_docker.sh <command> [args...]\n' >&2
  exit 2
fi

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMAGE="${KUBRIC_IMAGE:-kubricdockerhub/kubruntu:latest}"

DOCKER_TTY=()
if [[ -t 0 && -t 1 ]]; then
  DOCKER_TTY=(-it)
fi

DOCKER_ENV=(
  --env "PYTHONPATH=/kubric"
  --env "HOST_UID=$(id -u)"
  --env "HOST_GID=$(id -g)"
)
for proxy_var in http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY; do
  if [[ -n "${!proxy_var:-}" ]]; then
    DOCKER_ENV+=(--env "${proxy_var}=${!proxy_var}")
  fi
done

docker run --rm "${DOCKER_TTY[@]}" \
  --user root \
  --network host \
  --volume "${ROOT_DIR}:/kubric" \
  "${DOCKER_ENV[@]}" \
  --workdir /kubric \
  "${IMAGE}" \
  bash -lc 'python3 -c "import yaml" 2>/dev/null || python3 -m pip install pyyaml; "$@"; status=$?; chown -R "${HOST_UID}:${HOST_GID}" /kubric/project/output 2>/dev/null || true; exit "$status"' \
  bash "$@"
