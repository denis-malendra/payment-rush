#!/usr/bin/env bash
# Run only the Python suite with a disposable Redis Unix socket.
set -euo pipefail
unset REDIS_URL REDIS_HOST REDIS_PORT REDIS_PASSWORD REDIS_TEST_SOCKET
if [[ ${GITHUB_ACTIONS:-} != true || ${RUNNER_OS:-} != Linux ]]; then
  exec "$@"
fi
dir=$(mktemp -d)
helper=$(mktemp -d)
printf '%s\n' 'import os' 'socket_path = os.environ["REDIS_TEST_SOCKET"]' > "$helper/ci_redis.py"
export PYTHONPATH="$helper${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1
container=
cleanup() {
  if [[ -n "$container" ]]; then docker rm -f "$container" >/dev/null; fi
  unlink "$helper/ci_redis.py"
  rmdir "$helper"
  rmdir "$dir" 2>/dev/null || true
}
trap cleanup EXIT
container=$(docker run -d --network none --read-only --tmpfs /data \
  --user "$(id -u):$(id -g)" -v "$dir:/socket" redis:7.4-alpine \
  redis-server --port 0 --unixsocket /socket/test.sock --unixsocketperm 700 \
  --save '' --appendonly no)
for attempt in {1..30}; do
  if [[ -S "$dir/test.sock" ]]; then break; fi
  sleep 1
done
[[ $(docker exec "$container" redis-cli -s /socket/test.sock ping) == PONG ]]
export REDIS_TEST_SOCKET="$dir/test.sock"
"$@"
