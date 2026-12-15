#!/usr/bin/env bash
# Populate a user-owned Tesseract runtime from Ubuntu's authenticated apt index.
set -euo pipefail
cache="${XDG_CACHE_HOME:-$HOME/.cache}/anpm/ocr"
mkdir -p "$cache/packages" "$cache/root"
cd "$cache/packages"
apt-get download libgif7 libopenjp2-7 libwebpmux3 liblept5 libtesseract4 tesseract-ocr-eng tesseract-ocr
for package in ./*.deb; do
    dpkg-deb -x "$package" "$cache/root"
done
