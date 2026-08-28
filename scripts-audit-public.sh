#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

fail=0
for f in config.json board.db snapshot.json; do
  if [[ -e "$f" ]]; then echo "[FAIL] runtime/private file present: $f"; fail=1; fi
done

if grep -RInE --exclude-dir=.git --exclude='scripts-audit-public.sh' \
  '([0-9]{1,3}\.){3}[0-9]{1,3}' . | grep -vE '127\.0\.0\.1|0\.0\.0\.0' ; then
  echo "[WARN] IP-like strings found above. Review before publishing."
fi

if grep -RInE --exclude-dir=.git \
  '"api_token"[[:space:]]*:[[:space:]]*"[^"[:space:]]+' .; then
  echo "[FAIL] non-empty api_token appears to be present"; fail=1
fi

if find . -maxdepth 3 -type f \( -name '*.key' -o -name '*.p12' -o -name '*.pfx' -o -name '*.db' \) | grep -q .; then
  echo "[FAIL] key/database artifact found"; fail=1
fi

if [[ "$fail" -eq 0 ]]; then
  echo "[PASS] no obvious private runtime files detected"
else
  exit 1
fi
