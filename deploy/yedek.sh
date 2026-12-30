#!/bin/sh
# Her gece çalışır: veritabanının tutarlı kopyası + görseller. Son 14 yedeği tutar.
set -eu
APP=/opt/palas
DEST=/var/backups/palas
mkdir -p "$DEST"
STAMP=$(date +%F)
"$APP/.venv/bin/python" - <<PY
import sqlite3
src = sqlite3.connect("$APP/palas.db"); dst = sqlite3.connect("$DEST/palas-$STAMP.db")
with dst: src.backup(dst)
PY
tar -czf "$DEST/uploads-$STAMP.tgz" -C "$APP/app/static" uploads
find "$DEST" -type f -mtime +14 -delete
# ÖNEMLİ: Bu klasörü başka bir yere de kopyala (kendi bilgisayarın, ikinci sunucu). Aynı disk = tek hata noktası.
