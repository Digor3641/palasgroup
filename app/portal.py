"""Ana sayfa portalı: slayt, "Popüler Hizmetlerimiz" kartları ve kampanyalar. Hepsi admin panelinden yönetilir.

Her kayıt: id, başlık, alt başlık, rozet (üst küçük yazı), düğme yazısı, bağlantı, fotoğraf, açık/kapalı.
Fotoğraflar siteimg ile aynı şekilde işlenir (küçültme, EXIF silme) ve galeri klasöründe durur:
app/static/gallery/_site/<slides|cards|campaigns>/...   Kayıtlar app/static/gallery/_site/portal.json içindedir.
İlk açılışta, daha önce yüklenmiş Living/Industrial fotoğraflarından örnek slaytlar ve kartlar kurulur; hepsi silinebilir.
"""
import json
import os
import re
import secrets
import shutil
import threading
import time

from . import gallery, siteimg

STORE = siteimg.ROOT / "portal.json"
_lock = threading.RLock()

# tür: (başlık, açıklama, en fazla kayıt)
KINDS = {
    "slides": ("Ana sayfa slaytı", "Ana sayfanın ortasındaki büyük fotoğraf kaydırıcısı. Yatay (geniş) fotoğraf kullan.", 8),
    "cards": ("Popüler hizmetler", "Slaytın altındaki \"Popüler Hizmetlerimiz\" kartları.", 12),
    "stats": ("Güven rakamları", "Ana sayfada rozetlerin altında görünür. Başlık alanına rakamı (örn. 120+), alt yazıya ne olduğunu (örn. Tamamlanan proje) yaz. SADECE gerçek rakamları gir; boşsa bu şerit hiç görünmez.", 6),
    "refs": ("Referans logoları", "Çalıştığın firmaların logoları. Başlığa firma adını yaz, fotoğraf olarak logosunu yükle (izin almış ol). Boşsa görünmez.", 12),
    "campaigns": ("Kampanyalar", "Sadece sen kampanya eklersen \"Kampanyalar\" sayfası ve menü bağlantısı görünür. Yalnızca gerçek, geçerli kampanyaları ekle.", 12),
}
FIELDS = ("title", "subtitle", "badge", "button", "link")


def _read():
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(d):
    siteimg.ROOT.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_name("portal.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, STORE)
    gallery.gh_queue("_site/portal.json")


def _clean_link(s):
    s = (s or "").strip()[:300]
    if re.fullmatch(r"/(?!/)[\w\-./?=&#%]*", s) or re.fullmatch(r"https?://[^\s<>\"']+", s):
        return s
    return ""


def _clean(fields):
    out = {k: str(fields.get(k, "")).strip()[:160 if k != "subtitle" else 300] for k in FIELDS if k != "link"}
    out["link"] = _clean_link(fields.get("link", ""))
    return out


def _file_ok(rel):
    return bool(re.fullmatch(r"_site/[a-z]+/[\w.-]+", rel or "")) and (gallery.GALLERY / rel).is_file()


def _copy(rel, kind):
    """Var olan bir fotoğrafın kopyasını bu türün klasörüne alır."""
    src = gallery.GALLERY / rel
    if not src.is_file():
        return ""
    new = f"_site/{kind}/{int(time.time() * 1000)}-{secrets.token_hex(2)}{src.suffix.lower()}"
    dst = gallery.GALLERY / new
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    gallery.gh_queue(new)
    return new


def _seed(d):
    """Dosya hiç yokken: mevcut fotoğraflardan örnek kayıtlar. Bir kez çalışır."""
    ind, liv = siteimg.first("industrial"), siteimg.first("living")
    cp_i = _copy(ind["file"], "slides") if ind else ""
    cp_l = _copy(liv["file"], "slides") if liv else ""
    slides = []
    if cp_i:
        slides.append({"title": "Fabrika çatı, çelik konstrüksiyon ve bakım işlerinizi baştan sona biz yaparız", "badge": "PALAS INDUSTRIAL",
                       "subtitle": "Ücretsiz keşif, yazılı net fiyat. İstanbul ve Kocaeli.",
                       "button": "Detayları İncele", "link": "/industrial", "file": cp_i, "alt": ind["alt"]})
    if cp_l:
        slides.append({"title": "Ev ve iş yerinizi boya, tadilat ve dekorasyonla yeniliyoruz", "badge": "PALAS LIVING",
                       "subtitle": "Ücretsiz keşif, yazılı net fiyat. İstanbul ve Kocaeli.",
                       "button": "Detayları İncele", "link": "/living", "file": cp_l, "alt": liv["alt"]})
    cards = []
    if ind:
        for t, s, link in (("Çelik Konstrüksiyon", "Fabrika, depo ve hangar yapıları", "/hizmet/celik-konstruksiyon"),
                           ("Fabrika Çatı Sistemleri", "Çatı bakım, onarım ve montaj", "/hizmet/fabrika-cati-sistemleri")):
            cards.append({"title": t, "subtitle": s, "button": "Detaylı Bilgi", "link": link,
                          "file": _copy(ind["file"], "cards"), "alt": ind["alt"]})
    if liv:
        cards.append({"title": "Boya ve Dekorasyon", "subtitle": "İç ve dış cephe boya, dekoratif uygulamalar",
                      "button": "Detaylı Bilgi", "link": "/hizmet/boya-badana", "file": _copy(liv["file"], "cards"), "alt": liv["alt"]})
    for lst in (slides, cards):
        for e in lst:
            e.update(id=secrets.token_hex(4), on=True)
    d["slides"], d["cards"], d["campaigns"] = slides, cards, []
    d["seeded"] = 1


def _load():
    d = _read()
    if not d.get("seeded"):
        _seed(d)
        _write(d)
    for k in KINDS:
        d.setdefault(k, [])
    return d


def _prune(d, kind):
    """Dosyası silinmiş kayıtlardaki fotoğraf alanını boşaltır (kayıt kalır)."""
    for e in d[kind]:
        if e.get("file") and not _file_ok(e["file"]):
            e["file"] = ""


def _unref_file(d, rel):
    if not rel or not re.fullmatch(r"_site/[a-z]+/[\w.-]+", rel):
        return
    if any(e.get("file") == rel for k in KINDS for e in d.get(k, [])):
        return
    (gallery.GALLERY / rel).unlink(missing_ok=True)
    gallery.gh_queue(rel, delete=True)


def items(kind, only_on=True):
    """Şablonlar için sıralı liste; her kayıtta `url` (fotoğraf adresi ya da boş) bulunur."""
    if kind not in KINDS:
        return []
    with _lock:
        d = _load()
        _prune(d, kind)
        rows = [dict(e) for e in d[kind] if e.get("on", True) or not only_on]
    for e in rows:
        url = ""
        if e.get("file"):
            try:
                v = int((gallery.GALLERY / e["file"]).stat().st_mtime)
                url = f"{gallery.URL_PREFIX}{e['file']}?v={v}"
            except OSError:
                pass
        e["url"] = url
    return rows


def has_campaigns():
    return bool(items("campaigns"))


def _find(d, kind, rid):
    return next((e for e in d[kind] if e.get("id") == rid), None)


def add(kind, fields, data=None):
    """Kayıt ekler. (başarılı_mı, mesaj). Fotoğraf isteğe bağlıdır."""
    if kind not in KINDS:
        return False, "Bilinmeyen tür."
    f = _clean(fields)
    if not f["title"]:
        return False, "Başlık yazmalısın."
    blob = None
    if data:
        res, err = siteimg._process(data)
        if err:
            return False, err
        blob = res
    with _lock:
        d = _load()
        if len(d[kind]) >= KINDS[kind][2]:
            return False, f"Bu bölüme en fazla {KINDS[kind][2]} kayıt eklenebilir. Önce birini sil."
        rel = ""
        if blob:
            rel = f"_site/{kind}/{int(time.time() * 1000)}-{secrets.token_hex(2)}{blob[1]}"
            p = gallery.GALLERY / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(blob[0])
            gallery.gh_queue(rel)
        d[kind].append({**f, "id": secrets.token_hex(4), "file": rel, "alt": f["title"], "on": True})
        _write(d)
    return True, "Eklendi."


def update(kind, rid, fields, data=None):
    if kind not in KINDS:
        return False, "Bilinmeyen tür."
    f = _clean(fields)
    if not f["title"]:
        return False, "Başlık boş olamaz."
    blob = None
    if data:
        res, err = siteimg._process(data)
        if err:
            return False, err
        blob = res
    with _lock:
        d = _load()
        e = _find(d, kind, rid)
        if not e:
            return False, "Kayıt bulunamadı."
        e.update(f)
        e["alt"] = f["title"]
        if blob:
            old = e.get("file", "")
            rel = f"_site/{kind}/{int(time.time() * 1000)}-{secrets.token_hex(2)}{blob[1]}"
            p = gallery.GALLERY / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(blob[0])
            gallery.gh_queue(rel)
            e["file"] = rel
            _unref_file(d, old)
        _write(d)
    return True, "Kaydedildi."


def remove_photo(kind, rid):
    with _lock:
        d = _load()
        e = _find(d, kind, rid) if kind in KINDS else None
        if not e or not e.get("file"):
            return False
        old, e["file"] = e["file"], ""
        _unref_file(d, old)
        _write(d)
    return True


def remove(kind, rid):
    with _lock:
        d = _load()
        e = _find(d, kind, rid) if kind in KINDS else None
        if not e:
            return False
        d[kind] = [x for x in d[kind] if x is not e]
        _unref_file(d, e.get("file", ""))
        _write(d)
    return True


def toggle(kind, rid):
    with _lock:
        d = _load()
        e = _find(d, kind, rid) if kind in KINDS else None
        if not e:
            return False
        e["on"] = not e.get("on", True)
        _write(d)
    return True


def move(kind, rid, delta):
    with _lock:
        d = _load()
        if kind not in KINDS:
            return False
        lst = d[kind]
        i = next((n for n, e in enumerate(lst) if e.get("id") == rid), None)
        j = None if i is None else i + (-1 if delta < 0 else 1)
        if j is None or not 0 <= j < len(lst):
            return False
        lst[i], lst[j] = lst[j], lst[i]
        _write(d)
    return True


def summary():
    return [{"key": k, "title": t, "hint": h, "limit": n, "items": items(k, only_on=False)} for k, (t, h, n) in KINDS.items()]
