#!/usr/bin/env bash
# publish.sh — kör hela uppdateringskedjan lokalt och pushar till GitHub.
#
# Användning:
#   ./publish.sh              # år 2025 vs 2024
#   ./publish.sh --year 2026  # nästa år
#
# Kräver: python3, requests (pip install requests), git-credentials redan
# konfigurerade för github.com (samma som du normalt pushar med).

set -euo pipefail
cd "$(dirname "$0")"

python3 update_kolada_data.py "$@"

echo
echo "== git diff (sammanfattning) =="
git diff --stat

echo
read -p "Committa och pusha ovanstående ändringar till GitHub? [y/N] " ans
if [[ "$ans" != "y" && "$ans" != "Y" ]]; then
  echo "Avbrutet. Filerna är ändrade lokalt men inget committat."
  exit 0
fi

YEAR_ARG=$(echo "$@" | grep -oE '\-\-year [0-9]+' | grep -oE '[0-9]+' || echo 2025)
git add -A
git commit -m "Uppdatera dimension C och E till Kolada ${YEAR_ARG}-data + delta-vy; arkivera föregående version"
git push
echo "Klart — pushat till origin/main."
