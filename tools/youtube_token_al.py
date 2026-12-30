#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""YouTube YT_REFRESH_TOKEN alma aracı (tarayıcıda bir kez "İzin ver" demen yeter).

Önce Google Cloud'da "Masaüstü uygulaması" (Desktop app) türünde OAuth istemcisi oluştur ve
.env dosyasına YT_CLIENT_ID ile YT_CLIENT_SECRET yaz (rehber: docs/api-anahtarlari-rehberi.md).

Kullanım (proje klasöründe):
  python tools/youtube_token_al.py              token'ı ekrana yazar
  python tools/youtube_token_al.py --env-yaz    token'ı .env içindeki YT_REFRESH_TOKEN satırına da yazar

Sadece standart kütüphane kullanır. Token'ı kimseyle paylaşma.
"""
import argparse
import base64
import hashlib
import http.server
import json
import os
import re
import secrets
import sys
import threading
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = os.getenv("YT_TOKEN_URL", "https://oauth2.googleapis.com/token")
SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.force-ssl"


def env_oku(yol):
    out = {}
    try:
        for ln in Path(yol).read_text(encoding="utf-8-sig").splitlines():
            if "=" in ln and not ln.lstrip().startswith("#"):
                k, v = ln.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env", default=".env", help=".env dosyasının yolu")
    ap.add_argument("--env-yaz", action="store_true", help="YT_REFRESH_TOKEN satırını .env içine yaz")
    ap.add_argument("--port", type=int, default=0, help="yerel dinleme portu (0 = otomatik)")
    ap.add_argument("--tarayici-acma", action="store_true", help="adresi açma, sadece yazdır")
    a = ap.parse_args(argv)

    cfg = env_oku(a.env)
    cid = os.getenv("YT_CLIENT_ID") or cfg.get("YT_CLIENT_ID", "")
    sec = os.getenv("YT_CLIENT_SECRET") or cfg.get("YT_CLIENT_SECRET", "")
    if not cid or not sec:
        print("HATA: .env içinde YT_CLIENT_ID ve YT_CLIENT_SECRET dolu olmalı (docs/api-anahtarlari-rehberi.md, YouTube bölümü).")
        return 2

    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    got = {}
    done = threading.Event()

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if "code" in q or "error" in q:
                got.update({k: v[0] for k, v in q.items()})
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write("<h2>Tamam, bu pencereyi kapatıp terminale dönebilirsin.</h2>".encode())
                done.set()
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *_):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", a.port), H)
    redirect = f"http://127.0.0.1:{srv.server_address[1]}"
    url = AUTH + "?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": redirect, "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print("Tarayıcıda şu adresi aç (kendiliğinden açılmazsa kopyala yapıştır), YouTube kanalının olduğu Google hesabıyla giriş yap ve izin ver:\n")
    print(url + "\n")
    if not a.tarayici_acma:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    if not done.wait(300):
        print("HATA: 5 dakika içinde izin verilmedi.")
        srv.shutdown()
        return 1
    srv.shutdown()
    if got.get("error"):
        print("HATA: Google şunu döndürdü:", got["error"])
        return 1
    if got.get("state") != state:
        print("HATA: Güvenlik kodu (state) uyuşmadı, işlem iptal edildi.")
        return 1
    body = urllib.parse.urlencode({"code": got["code"], "client_id": cid, "client_secret": sec, "redirect_uri": redirect,
                                   "grant_type": "authorization_code", "code_verifier": verifier}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(TOKEN, data=body), timeout=30) as r:
            data = json.loads(r.read().decode())
    except Exception as e:
        print("HATA: Token alınamadı:", str(e)[:200])
        return 1
    rt = data.get("refresh_token")
    if not rt:
        print("HATA: Google yenileme anahtarı vermedi. https://myaccount.google.com/permissions adresinden bu uygulamanın iznini kaldırıp aracı tekrar çalıştır.")
        return 1
    print("\nYT_REFRESH_TOKEN=" + rt)
    if a.env_yaz:
        p = Path(a.env)
        txt = p.read_text(encoding="utf-8-sig") if p.exists() else ""
        if re.search(r"(?m)^YT_REFRESH_TOKEN=.*$", txt):
            txt = re.sub(r"(?m)^YT_REFRESH_TOKEN=.*$", lambda m: "YT_REFRESH_TOKEN=" + rt, txt)
        else:
            txt = txt.rstrip("\n") + "\nYT_REFRESH_TOKEN=" + rt + "\n"
        p.write_text(txt, encoding="utf-8")
        print(f"{a.env} dosyasına yazıldı.")
    else:
        print("Bu satırı .env dosyasına yapıştır (ya da aracı --env-yaz ile çalıştır). Sonra: python tools/anahtar_kontrolü.py --sadece youtube")
    return 0


if __name__ == "__main__":
    sys.exit(main())
