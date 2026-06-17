#!/usr/bin/env sh
set -eu

rm -rf docs
mkdir -p docs/data
cp public/index.html public/app.js public/styles.css docs/
cp data/camp-data.json docs/data/camp-data.json
