"""Kalıcı galeri.

Admin panelinden eklenen görseller (ve önce/sonra setleri) sunucuda geçici bir yerde değil, KOD KLASÖRÜNDE
(app/static/gallery/<bölüm>/<sekme>/...) durur. Sıra ve başlıklar app/static/gallery/manifest.json içinde tutulur.
Uygulama her açılışta bu klasörü ve manifesti okuyup görselleri kendi kategorilerinde sırayla yerine koyar
(bkz. studio.sync_gallery). Veritabanı sıfırlansa bile galeri geri gelir.

İsteğe bağlı: GITHUB_TOKEN + GITHUB_REPO tanımlıysa her değişiklik GitHub'a TEK commit olarak da gönderilir
(Render gibi diski geçici olan sunucularda kalıcılık için).
"""
import base64
import json
import logging
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = Path(__file__).parent
GALLERY = BASE / "static" / "gallery"
MANIFEST = GALLERY / "manifest.json"
URL_PREFIX = "/static/gallery/"
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}
log = logging.getLogger("palas.gallery")
_lock = threading.RLock()


# ---------- manifest ----------
def _empty():
    return {"version": 1, "items": [], "showcases": []}


def load():
    with _lock:
        try:
            d = json.loads(MANIFEST.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return _empty()
        if not isinstance(d, dict):
            return _empty()
        d.setdefault("items", [])
        d.setdefault("showcases", [])
        return d


def save(d):
    with _lock:
        GALLERY.mkdir(parents=True, exist_ok=True)
        tmp = MANIFEST.with_name("manifest.tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, MANIFEST)
    gh_queue("manifest.json")


# ---------- dosyalar ----------
def safe_part(s):
    s = re.sub(r"[^a-z0-9-]", "", (s or "").lower())
    return s or "genel"


def new_name(ext, tag=""):
    return f"{int(time.time() * 1000)}-{secrets.token_hex(2)}{('-' + tag) if tag else ''}{ext}"


def dest_path(division, slug, name):
    """(Path, rel) döner. rel = 'living/boya-badana/xxx.jpg' (galeri köküne göre)."""
    rel = f"{safe_part(division)}/{safe_part(slug)}/{name}"
    p = (GALLERY / rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p, rel


def save_bytes(division, slug, data, ext, tag=""):
    p, rel = dest_path(division, slug, new_name(ext, tag))
    p.write_bytes(data)
    gh_queue(rel)
    return rel


def url_of(rel):
    return URL_PREFIX + rel


def rel_of(url):
    return url[len(URL_PREFIX):] if (url or "").startswith(URL_PREFIX) else None


def remove_file(rel):
    if not rel:
        return
    p = (GALLERY / rel).resolve()
    try:
        p.relative_to(GALLERY.resolve())
    except ValueError:
        return
    p.unlink(missing_ok=True)
    gh_queue(rel, delete=True)


# ---------- manifest düzenleme kısayolları ----------
def add_item(division, slug, cat_name, kind, file=None, yt=None, title="", description=""):
    with _lock:
        d = load()
        d["items"].append({"division": division, "slug": slug, "cat": cat_name, "kind": kind,
                           "file": file, "yt": yt, "title": title, "description": description})
        save(d)


def remove_item(file=None, yt=None, slug=None):
    with _lock:
        d = load()
        d["items"] = [i for i in d["items"]
                      if not ((file and i.get("file") == file) or (yt and i.get("yt") == yt and i.get("slug") == slug))]
        save(d)


def add_showcase(entry):
    with _lock:
        d = load()
        d["showcases"].append(entry)
        save(d)


def remove_showcase(uid):
    with _lock:
        d = load()
        d["showcases"] = [s for s in d["showcases"] if s.get("uid") != uid]
        save(d)


def remove_category(slug):
    """Bir sekmenin manifest kayıtlarını ve dosyalarını siler. Silinen dosya sayısını döner."""
    with _lock:
        return _remove_category(slug)


def _remove_category(slug):
    d = load()
    files = []
    keep_items = []
    for i in d["items"]:
        if i.get("slug") == slug:
            if i.get("file"):
                files.append(i["file"])
        else:
            keep_items.append(i)
    keep_sc = []
    for s in d["showcases"]:
        if s.get("slug") == slug:
            files += s.get("before", []) + s.get("after", []) + s.get("videos", [])
        else:
            keep_sc.append(s)
    d["items"], d["showcases"] = keep_items, keep_sc
    save(d)
    for f in files:
        remove_file(f)
    return len(files)


# ---------- GitHub (isteğe bağlı, tek commit, gecikmeli) ----------
GH_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()
GH_REPO = os.getenv("GITHUB_REPO", "").strip()
GH_BRANCH = os.getenv("GITHUB_BRANCH", "main").strip() or "main"
GH_PREFIX = os.getenv("GITHUB_PATH_PREFIX", "").strip().strip("/")
GH_SKIP_DEPLOY = os.getenv("GITHUB_SKIP_DEPLOY", "1") != "0"
try:
    GH_DEBOUNCE = max(5, int(os.getenv("GITHUB_DEBOUNCE_SECONDS", "30")))
except ValueError:
    GH_DEBOUNCE = 30
GH_MAX_FILE = 20 * 1024 * 1024
GH_STATUS = {"last": "", "error": ""}
_gh_pending: dict = {}
_gh_last_change = 0.0
_gh_thread = None


def gh_enabled():
    return bool(GH_TOKEN and re.fullmatch(r"[\w.-]+/[\w.-]+", GH_REPO))


def _repo_path(rel):
    return "/".join(x for x in (GH_PREFIX, "app/static/gallery", rel) if x)


def gh_queue(rel, delete=False):
    global _gh_last_change
    if not gh_enabled():
        return
    with _lock:
        _gh_pending[_repo_path(rel)] = None if delete else (GALLERY / rel)
        _gh_last_change = time.time()
    _gh_start()


def _gh(method, path, body=None):
    req = urllib.request.Request(
        f"https://api.github.com/repos/{GH_REPO}{path}",
        data=json.dumps(body).encode("utf-8") if body is not None else None, method=method,
        headers={"Authorization": f"Bearer {GH_TOKEN}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "palas-site", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


def _gh_exists(repo_path):
    try:
        _gh("GET", f"/contents/{repo_path}?ref={GH_BRANCH}")
        return True
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False
        raise


def _gh_flush(batch):
    head = _gh("GET", f"/git/ref/heads/{GH_BRANCH}")["object"]["sha"]
    base_tree = _gh("GET", f"/git/commits/{head}")["tree"]["sha"]
    tree = []
    for repo_path, local in batch.items():
        if local is None:
            if _gh_exists(repo_path):
                tree.append({"path": repo_path, "mode": "100644", "type": "blob", "sha": None})
            continue
        if not local.is_file() or local.stat().st_size > GH_MAX_FILE:
            continue
        blob = _gh("POST", "/git/blobs", {"content": base64.b64encode(local.read_bytes()).decode(), "encoding": "base64"})
        tree.append({"path": repo_path, "mode": "100644", "type": "blob", "sha": blob["sha"]})
    if not tree:
        return 0
    t = _gh("POST", "/git/trees", {"base_tree": base_tree, "tree": tree})
    msg = "Galeri güncellendi (otomatik)" + (" [skip render]" if GH_SKIP_DEPLOY else "")
    cm = _gh("POST", "/git/commits", {"message": msg, "tree": t["sha"], "parents": [head]})
    _gh("PATCH", f"/git/refs/heads/{GH_BRANCH}", {"sha": cm["sha"]})
    return len(tree)


def _gh_loop():
    global _gh_last_change
    while True:
        time.sleep(5)
        with _lock:
            if not _gh_pending or time.time() - _gh_last_change < GH_DEBOUNCE:
                continue
            batch = dict(_gh_pending)
            _gh_pending.clear()
        try:
            n = _gh_flush(batch)
            GH_STATUS.update(last=time.strftime("%Y-%m-%d %H:%M") + f" ({n} dosya)", error="")
        except Exception as e:  # ağ, yetki, dal adı: sonra yeniden dene
            msg = str(e)
            if GH_TOKEN:
                msg = msg.replace(GH_TOKEN, "***")
            GH_STATUS["error"] = f"{type(e).__name__}: {msg}"[:200]
            log.warning("GitHub senkron hatası: %s", GH_STATUS["error"])
            with _lock:
                for k, v in batch.items():
                    _gh_pending.setdefault(k, v)
                _gh_last_change = time.time() + 60


def _gh_start():
    global _gh_thread
    with _lock:
        if _gh_thread and _gh_thread.is_alive():
            return
        _gh_thread = threading.Thread(target=_gh_loop, daemon=True, name="gallery-github")
        _gh_thread.start()
