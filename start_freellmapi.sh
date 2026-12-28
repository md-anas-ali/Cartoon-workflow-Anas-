#!/usr/bin/env bash
# Builds and starts FreeLLMAPI on the runner, then adds the Gemini key to it.
set -euo pipefail
REF=e65ac0d63dc6708d39fee44993f2f36b0ee4d76f
DIR="${RUNNER_TEMP:-/tmp}/freellmapi"
git init -q "$DIR" && cd "$DIR"
git fetch -q --depth 1 https://github.com/tashfeenahmed/freellmapi.git "$REF"
git checkout -q FETCH_HEAD
npm ci --no-audit --no-fund
npm run build -w shared --if-present
npm run build:server

export ENCRYPTION_KEY=$(openssl rand -hex 32) PORT=3001 HOST_BIND=127.0.0.1
nohup node server/dist/index.js > server.log 2>&1 &
B=http://127.0.0.1:3001
for i in $(seq 60); do curl -sf $B/api/ping >/dev/null && break; sleep 1; done

TOKEN=$(curl -sf $B/api/auth/setup -H 'Content-Type: application/json' \
  -d "{\"email\":\"ci@example.com\",\"password\":\"$(openssl rand -hex 16)\"}" | node -pe 'JSON.parse(require("fs").readFileSync(0)).token')
node -p 'JSON.stringify({platform:"google",key:process.env.GEMINI_API_KEY})' | curl -sf $B/api/keys \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d @- >/dev/null
KEY=$(curl -sf $B/api/settings/api-key -H "Authorization: Bearer $TOKEN" | node -pe 'JSON.parse(require("fs").readFileSync(0)).apiKey')
if [ -n "${GITHUB_ENV:-}" ]; then
  echo "::add-mask::$KEY"
  echo "FREELLMAPI_KEY=$KEY" >> "$GITHUB_ENV"
else
  echo "$KEY" > "$DIR/unified_key"
fi
echo "FreeLLMAPI is ready"
