#!/bin/sh
# Alle Tests ohne echte .spp und ohne TextureCraft
set -e
cd "$(dirname "$0")/.."
python -m spp_zu_tcraft --pruefen
python tests/test_grundlagen.py
python tests/test_abgleich.py
python -m spp_zu_tcraft --fenster-probe
echo "alle Tests ok"
