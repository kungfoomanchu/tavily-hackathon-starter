#!/usr/bin/env bash
# Build the site from data/ and publish web/dist to the gh-pages branch (GitHub Pages serves it).
# Usage: bash web/deploy.sh          (from the repo root; needs push access to origin)
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
uv run python run.py --from 6
uv run python -m agent.check
tmp=$(mktemp -d)
cp -R web/dist/. "$tmp/"
touch "$tmp/.nojekyll"            # serve files as-is (no Jekyll processing)
src=$(git rev-parse --short HEAD)
cd "$tmp"
git init -q -b gh-pages
git add -A
git -c user.name="$(git -C "$OLDPWD" config user.name)" -c user.email="$(git -C "$OLDPWD" config user.email)" \
  commit -q -m "Deploy site from main@$src"
git push -q -f "$(git -C "$OLDPWD" remote get-url origin)" gh-pages
echo "Deployed main@$src -> gh-pages. Live in about a minute at $(cd "$OLDPWD" && uv run python -c 'import config; print(config.SITE_URL)')/"
