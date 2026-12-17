#!/usr/bin/env bash
set -euo pipefail

# 发布 ragstudio-offline 到 PyPI。
# 用法：
#   ./scripts/publish.sh --dry-run
#   ./scripts/publish.sh --test --token pypi-...
#   ./scripts/publish.sh --token pypi-...
#
# 环境变量：
#   UV_PUBLISH_TOKEN / PYPI_API_TOKEN   PyPI token（二选一）
#   PYPI_PUBLISH_URL                    默认 https://upload.pypi.org/legacy/

DRY_RUN=0
TEST_PYPI=0
TOKEN="${UV_PUBLISH_TOKEN:-${PYPI_API_TOKEN:-}}"
PUBLISH_URL="${PYPI_PUBLISH_URL:-https://upload.pypi.org/legacy/}"

usage() {
  cat <<'USAGE'
Publish ragstudio-offline to PyPI.

Usage:
  ./scripts/publish.sh --dry-run
  ./scripts/publish.sh --token pypi-...
  ./scripts/publish.sh --test --token pypi-...

Options:
  --dry-run    Build and inspect dist/ only
  --test       Publish to TestPyPI
  --token T    PyPI API token (or UV_PUBLISH_TOKEN / PYPI_API_TOKEN)
  -h, --help   Show this help
USAGE
}

while (($#)); do
  case "$1" in
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --test)
      TEST_PYPI=1
      shift
      ;;
    --token)
      TOKEN="${2:-}"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "unknown argument: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PACKAGE_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PACKAGE_DIR"

# 本地凭据文件（已在 .gitignore）：UV_PUBLISH_TOKEN=... / PYPI_PUBLISH_URL=...
if [[ -f "$PACKAGE_DIR/.env.publish" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$PACKAGE_DIR/.env.publish"
  set +a
fi
if [[ -z "$TOKEN" ]]; then
  TOKEN="${UV_PUBLISH_TOKEN:-${PYPI_API_TOKEN:-}}"
fi
if [[ -n "${PYPI_PUBLISH_URL:-}" ]]; then
  PUBLISH_URL="$PYPI_PUBLISH_URL"
fi

if [[ ! -f pyproject.toml ]]; then
  echo "pyproject.toml not found in $PACKAGE_DIR" >&2
  exit 1
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "uv is required: https://docs.astral.sh/uv/" >&2
  exit 1
fi

LABEL="$(uv run --with tomli python - <<'PY'
import pathlib, tomllib
data = tomllib.loads(pathlib.Path("pyproject.toml").read_text())
print(f"{data['project']['name']}@{data['project']['version']}")
PY
)"

echo "[release] package: $LABEL"
echo "[release] dir: $PACKAGE_DIR"

echo "[release] running local tests"
uv run --with pytest pytest tests/test_local_kb.py tests/test_plan.py -q

echo "[release] building sdist + wheel"
rm -rf dist
uv build

if command -v uvx >/dev/null 2>&1; then
  echo "[release] checking metadata"
  uvx twine check dist/* || {
    echo "[release] twine check failed" >&2
    exit 1
  }
fi

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "[release] dry-run complete:"
  ls -lh dist
  exit 0
fi

if [[ "$TEST_PYPI" -eq 1 ]]; then
  PUBLISH_URL="https://test.pypi.org/legacy/"
  echo "[release] target: TestPyPI"
else
  echo "[release] target: PyPI"
fi

if [[ -z "$TOKEN" ]]; then
  echo "[release] PyPI token required." >&2
  echo "  export UV_PUBLISH_TOKEN=pypi-..." >&2
  echo "  or ./scripts/publish.sh --token pypi-..." >&2
  exit 1
fi

echo "[release] publishing to $PUBLISH_URL"
uv publish dist/* --publish-url "$PUBLISH_URL" --token "$TOKEN"
echo "[release] done: $LABEL"
