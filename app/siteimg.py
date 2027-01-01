"""Site görselleri: ön yüzdeki fotoğraf alanları ("slot") ve bunların admin panelinden yönetimi.

Her alan (ana sayfa girişi, PALAS LIVING kapağı, Hakkımızda ...) için admin panelinden fotoğraf yüklenir, silinir,
sıralanır ve açıklaması (alt metin) yazılır. Ön yüz bu fotoğrafları kendisi bulur; fotoğraf yoksa alan boş/sade kalır.

Dosyalar galerinin yanında, KOD KLASÖRÜNDE durur: app/static/gallery/_site/<alan>/<dosya>.jpg
Sıra ve açıklamalar app/static/gallery/_site/manifest.json içindedir. GITHUB_TOKEN tanımlıysa galeri gibi
GitHub'a da yedeklenir (gallery.gh_queue). Klasöre elle atılan görseller de otomatik görünür.

Pillow kuruluysa yüklenen fotoğraf otomatik küçültülür (en uzun kenar 2000 px), telefonun yanlış çevirdiği fotoğraflar
düzeltilir ve konum/telefon bilgisi (EXIF) silinir. Kurulu değilse dosya olduğu gibi saklanır (en fazla 5 MB).
"""
import io
import json
import os
import re
import secrets
import threading
import time

from . import gallery

try:
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = 80_000_000
    HAS_PIL = True
except ImportError:                      # Pillow yoksa dosya olduğu gibi saklanır
    HAS_PIL = False

ROOT = gallery.GALLERY / "_site"
MANIFEST = ROOT / "manifest.json"
MAX_BYTES = 15 * 1024 * 1024 if HAS_PIL else 5 * 1024 * 1024
MAX_SIDE = 2000
EXTS = {".jpg", ".jpeg", ".png", ".webp"}
_lock = threading.RLock()

# anahtar: (başlık, nerede görünür, en fazla kaç fotoğraf)
SLOTS = {
    "industrial": ("PALAS INDUSTRIAL kapağı", "Ana sayfadaki Industrial kartı, kaydırınca çıkan çelik sahnesi ve /industrial sayfasının üstü.", 1),
    "living": ("PALAS LIVING kapağı", "Ana sayfadaki Living kartı, kaydırınca çıkan boya sahnesi ve /living sayfasının üstü.", 1),
    "metal": ("PALAS METAL kapağı", "Ana sayfadaki Metal kartı ve /metal sayfasının üstü.", 1),
    "engineering": ("PALAS ENGINEERING kapağı", "Ana sayfadaki Engineering kartı ve /engineering sayfasının üstü.", 1),
    "taahhut": ("Genel Taahhüt kapağı", "Ana sayfadaki Genel Taahhüt kartı ve /taahhut sayfasının üstü.", 1),
    "process": ("Çalışma şeklimiz arka planı", "Ana sayfada \"Ne zaman ne olacağını baştan bilirsiniz\" bölümünün arkasında, soluk olarak görünür.", 1),
    "about": ("Hakkımızda sayfası", "Hakkımızda sayfasında metnin yanında görünür. Ekip ya da şantiye fotoğrafı en iyisidir.", 1),
    "contact": ("İletişim sayfası", "İletişim sayfasında görünür. Ofis, ekip ya da yaptığınız bir iş olabilir.", 1),
}


def _read():
    try:
        d = json.loads(MANIFEST.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(d):
    ROOT.mkdir(parents=True, exist_ok=True)
    tmp = MANIFEST.with_name("manifest.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, MANIFEST)
    gallery.gh_queue("_site/manifest.json")


def _entries(d, slot):
    """Manifestteki sıra + klasöre elle atılan dosyalar. Silinmiş dosyaları atar."""
    out, seen = [], set()
    for e in d.get(slot, []):
        f = e.get("file", "")
        if f and (gallery.GALLERY / f).is_file() and f not in seen:
            out.append({"file": f, "alt": str(e.get("alt", ""))[:160]})
            seen.add(f)
    folder = ROOT / slot
    if folder.is_dir():
        for p in sorted(folder.iterdir()):
            rel = f"_site/{slot}/{p.name}"
            if p.is_file() and p.suffix.lower() in EXTS and rel not in seen:
                out.append({"file": rel, "alt": ""})
    return out


def items(slot):
    """Şablonlar için: [{file, url, alt}] (sıralı). Alan yoksa boş liste."""
    if slot not in SLOTS:
        return []
    with _lock:
        rows = _entries(_read(), slot)[: SLOTS[slot][2]]
    res = []
    for e in rows:
        try:
            v = int((gallery.GALLERY / e["file"]).stat().st_mtime)
        except OSError:
            continue
        res.append({**e, "url": f"{gallery.URL_PREFIX}{e['file']}?v={v}"})
    return res


def first(slot):
    lst = items(slot)
    return lst[0] if lst else None


def _process(data):
    """(bytes, uzantı) ya da hata metni. Pillow varsa küçültür, düzeltir, EXIF siler."""
    if len(data) > MAX_BYTES:
        return None, f"Fotoğraf {MAX_BYTES // (1024 * 1024)} MB'tan büyük olamaz."
    if not HAS_PIL:
        if data[:3] == b"\xff\xd8\xff":
            return (data, ".jpg"), None
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return (data, ".png"), None
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return (data, ".webp"), None
        return None, "Sadece JPG, PNG veya WEBP fotoğraf yüklenebilir."
    try:
        im = Image.open(io.BytesIO(data))
        if im.format not in ("JPEG", "PNG", "WEBP"):
            return None, "Sadece JPG, PNG veya WEBP fotoğraf yüklenebilir."
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, (255, 255, 255))
            bg.paste(im, mask=im.getchannel("A"))
            im = bg
        else:
            im = im.convert("RGB")
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=84, optimize=True, progressive=True)
        return (buf.getvalue(), ".jpg"), None
    except (OSError, ValueError, Image.DecompressionBombError):
        return None, "Bu dosya okunamadı ya da bozuk bir fotoğraf."


def add(slot, data, alt=""):
    """Fotoğraf ekler. (başarılı_mı, mesaj) döner. Tek fotoğraflık alanda eskisinin yerine geçer."""
    if slot not in SLOTS:
        return False, "Bilinmeyen alan."
    res, err = _process(data)
    if err:
        return False, err
    blob, ext = res
    with _lock:
        d = _read()
        cur = _entries(d, slot)
        limit = SLOTS[slot][2]
        if limit == 1:
            for e in cur:
                _remove_file(e["file"])
            cur = []
        elif len(cur) >= limit:
            return False, f"Bu alana en fazla {limit} fotoğraf konabilir. Önce birini sil."
        rel = f"_site/{slot}/{int(time.time() * 1000)}-{secrets.token_hex(2)}{ext}"
        p = gallery.GALLERY / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(blob)
        gallery.gh_queue(rel)
        cur.append({"file": rel, "alt": alt.strip()[:160]})
        d[slot] = cur
        _write(d)
    return True, "Eklendi."


def _remove_file(rel):
    if not re.fullmatch(r"_site/[a-z]+/[\w.-]+", rel or ""):
        return
    (gallery.GALLERY / rel).unlink(missing_ok=True)
    gallery.gh_queue(rel, delete=True)


def remove(slot, rel):
    if slot not in SLOTS:
        return False
    with _lock:
        d = _read()
        cur = _entries(d, slot)
        if not any(e["file"] == rel for e in cur):
            return False
        _remove_file(rel)
        d[slot] = [e for e in cur if e["file"] != rel]
        _write(d)
    return True


def move(slot, rel, delta):
    if slot not in SLOTS:
        return False
    with _lock:
        d = _read()
        cur = _entries(d, slot)
        idx = next((i for i, e in enumerate(cur) if e["file"] == rel), None)
        j = None if idx is None else idx + (-1 if delta < 0 else 1)
        if j is None or not 0 <= j < len(cur):
            return False
        cur[idx], cur[j] = cur[j], cur[idx]
        d[slot] = cur
        _write(d)
    return True


def set_alt(slot, rel, alt):
    if slot not in SLOTS:
        return False
    with _lock:
        d = _read()
        cur = _entries(d, slot)
        hit = False
        for e in cur:
            if e["file"] == rel:
                e["alt"], hit = alt.strip()[:160], True
        if hit:
            d[slot] = cur
            _write(d)
    return hit


def summary():
    """Admin sayfası için: her alan için başlık, açıklama, sınır ve mevcut fotoğraflar."""
    return [{"key": k, "title": t, "hint": h, "limit": n, "items": items(k)} for k, (t, h, n) in SLOTS.items()]
