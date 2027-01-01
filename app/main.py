"""PALAS GROUP - web sitesi + admin paneli (FastAPI). v0.1 iskelet."""
import csv
import io
import json
import logging
import os
import re
import secrets
import sqlite3
import tempfile
import zipfile
import time
from contextlib import asynccontextmanager, closing
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from urllib.parse import quote as url_quote

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

import sys

# main.py doğrudan çalıştırılırsa (PyCharm'da sağ tık > Run 'main') Python, yol listesinin başına
# "app" klasörünün kendisini koyar ve "app" adı .venv içindeki başka bir pakete gidebilir.
# Bu yüzden proje klasörünü en başa alıp, "app" klasörünü yol listesinden çıkarıyoruz.
_APP_DIR = Path(__file__).resolve().parent
_ROOT_DIR = _APP_DIR.parent
sys.path[:] = [p for p in sys.path if p and Path(p).resolve() != _APP_DIR]
if str(_ROOT_DIR) in sys.path:
    sys.path.remove(str(_ROOT_DIR))
sys.path.insert(0, str(_ROOT_DIR))

from app import gallery, portal, siteimg, studio  # noqa: E402
from app.icons import ico  # noqa: E402
from app.icerik import DIV_INFO, LIVING_KARTLAR, NEDEN, SUREC, etiket  # noqa: E402

BASE = Path(__file__).parent
UPLOADS = BASE / "static" / "uploads"
DB_PATH = os.getenv("DB_PATH", str(BASE.parent / "palas.db"))
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)
MAX_UPLOAD = 5 * 1024 * 1024
# Müşterinin forma eklediği dosyalar: static dışında durur, yalnızca panelden indirilir.
ATTACH_DIR = Path(DB_PATH).resolve().parent / "talep_dosyalari"
STAFF_PASSWORD = os.getenv("STAFF_PASSWORD", "")
SITE_URL = os.getenv("SITE_URL", "").rstrip("/")
STATUSES = ["yeni", "arandı", "teklif verildi", "kazanıldı", "kaybedildi"]
SOURCES = ["web formu", "telefon", "whatsapp", "instagram", "google reklam", "meta reklam", "dış arama", "tavsiye", "diğer"]
AD_CHANNELS = ["google reklam", "meta reklam", "instagram"]
QUOTE_STATUSES = ["taslak", "gönderildi", "kabul edildi", "reddedildi"]
PROJECT_STATUSES = ["planlandı", "devam ediyor", "tamamlandı", "iptal"]
PROSPECT_STATUSES = ["yeni", "arandı", "görüşme planlandı", "talebe çevrildi", "uygun değil"]
PROSPECT_SECTORS = ["fabrika", "OSB firması", "depo / lojistik", "inşaat firması", "site / apartman yönetimi", "otel / restoran", "diğer"]
ITEM_KINDS = ["malzeme", "işçilik", "diğer"]
POST_STATUSES = ["fikir", "hazır", "paylaşıldı"]
PLATFORMS = ["instagram", "facebook", "youtube", "google işletme"]
DRAFT_KINDS = {"onceki-sonraki": "Önce / sonra", "tanitim": "Hizmet tanıtımı", "video": "Çalışma videosu", "kesif": "Ücretsiz keşif daveti"}
TX_CATS = ["tahsilat", "avans", "malzeme", "işçilik", "ulaşım", "ekipman", "reklam", "vergi/sigorta", "diğer"]
ROLE_LABELS = {"admin": "Yönetici", "staff": "Satış"}
TALEP_TURLERI = {"teklif": "Teklif talebi", "proje": "Proje talebi", "kesif": "Keşif randevusu"}
HOME_FOR = {"admin": "/admin/panel", "staff": "/admin/talepler"}
DIVISIONS = {"living": "PALAS LIVING", "industrial": "PALAS INDUSTRIAL", "metal": "PALAS METAL",
             "engineering": "PALAS ENGINEERING", "taahhut": "Genel Taahhüt"}
_CAT_ICONS = [("celik", "🏗️"), ("cati", "🏭"), ("sandvic", "🧱"), ("boya", "🎨"), ("alci", "🧱"), ("dekor", "🛋️"),
              ("mutfak", "🍳"), ("banyo", "🛁"), ("cit", "🚪"), ("kapi", "🚪"), ("muhendis", "📐"), ("proje", "📐"),
              ("tadilat", "🔨"), ("depo", "🏭"), ("fabrika", "🏭"), ("taahhut", "🤝")]


def cat_icon(cat):
    slug = cat["slug"]
    return next((i for k, i in _CAT_ICONS if k in slug), DIV_ICON.get(cat["division"], "🔧"))


# Menüde görünen kısa adlar ve ikonlar (ana sayfadaki "Hizmet Kategorileri" paneli)
DIV_ICON = {"living": "🏠", "industrial": "🏭", "metal": "🔩", "engineering": "📐", "taahhut": "🤝"}
SEED = {
    "living": ["Boya Badana", "Alçı Sıva", "Dekoratif Boya", "Tadilat ve Yenileme", "İç Dekorasyon"],
    "industrial": ["Çelik Konstrüksiyon", "Fabrika Bakım ve Çatı", "Depo ve Hangar"],
    "metal": ["Çit ve Kapı Sistemleri", "Çelik Platform ve Montaj"],
    "engineering": ["Mühendislik ve Proje", "Proje Danışmanlığı"],
    "taahhut": ["Genel Taahhüt"],
}
# Var olan sitelere BİR KEZ eklenen yeni çalışma bölümleri (silersen geri gelmez): (bölüm, ad)
EXTRA = [("industrial", "Fabrika Çatı Sistemleri"), ("industrial", "Sandviç Panel Uygulamaları"),
         ("living", "Klasik ve Neoklasik Dekorasyon"), ("living", "Mutfak ve Banyo Yenileme")]


# Ana sayfadaki "işler hangi sırayla yürür" listesi: (aşama, açıklama, [(bölüm, kalem adı)])
IS_SIRASI = [
    ("Saha Hazırlığı ve Yapısal Uygulamalar", "Uygulama öncesi hazırlık, kontrollü söküm ve yapısal düzenleme çalışmaları.",
     [("living", "Kırım Söküm"), ("living", "Duvar İşleri"), ("metal", "Kaynak İşleri")]),
    ("Yüzey Hazırlığı ve Altyapı", "Duvar ve zemin yüzeylerinin uygulamaya uygun şekilde hazırlanması.",
     [("living", "Alçı Sıva"), ("living", "Hazır Sıva"), ("living", "Şap")]),
    ("Yalıtım ve Cephe Sistemleri", "Enerji verimliliği, yapı konforu ve dış cephe korumasına yönelik çözümler.",
     [("living", "Isı Yalıtımı"), ("living", "Dış Cephe Mantolama ve Boyama")]),
    ("İç Mekân ve Kaplama Sistemleri", "Estetik, işlevsellik ve uygulama kalitesini bir araya getiren iç mekân çözümleri.",
     [("living", "Seramik"), ("living", "Alçıpan Asma Tavan ve LED")]),
    ("Son Kat Uygulamaları ve Teslim", "Yüzey bitirme, son kontroller ve teslim süreçlerinin koordineli yürütülmesi.",
     [("living", "Boya Badana"), ("living", "Merdiven Boşluğu Boyama"), ("living", "Tadilat ve Yenileme")]),
]


# ---------- veritabanı ----------
def db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def _cols(c, table):
    return {r[1] for r in c.execute(f"PRAGMA table_info({table})")}


def init_db():
    with closing(db()) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS categories(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            slug TEXT NOT NULL UNIQUE);
        CREATE TABLE IF NOT EXISTS media(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK(kind IN ('image','video')),
            title TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            url TEXT NOT NULL,
            created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS customers(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            phone_key TEXT NOT NULL UNIQUE,
            created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS leads(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            service TEXT NOT NULL DEFAULT '',
            district TEXT NOT NULL DEFAULT '',
            message TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'yeni',
            created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS lead_notes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER NOT NULL,
            author TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL,
            created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS quotes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER, customer_id INTEGER,
            title TEXT NOT NULL, amount INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'taslak', note TEXT NOT NULL DEFAULT '',
            created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS projects(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER, quote_id INTEGER,
            name TEXT NOT NULL, division TEXT NOT NULL DEFAULT 'living',
            status TEXT NOT NULL DEFAULT 'planlandı', note TEXT NOT NULL DEFAULT '',
            created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS transactions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER, kind TEXT NOT NULL CHECK(kind IN ('gelir','gider')),
            category TEXT NOT NULL, channel TEXT NOT NULL DEFAULT '',
            amount INTEGER NOT NULL, tx_date TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
            created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS prospects(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company TEXT NOT NULL, sector TEXT NOT NULL DEFAULT '', district TEXT NOT NULL DEFAULT '',
            phone TEXT NOT NULL DEFAULT '', website TEXT NOT NULL DEFAULT '', contact TEXT NOT NULL DEFAULT '',
            info_source TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'yeni',
            next_contact TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', lead_id INTEGER,
            created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS content_posts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_date TEXT NOT NULL, platform TEXT NOT NULL DEFAULT 'instagram', kind TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL DEFAULT '', caption TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'fikir',
            link TEXT NOT NULL DEFAULT '', created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS ai_tasks(
            id INTEGER PRIMARY KEY AUTOINCREMENT, agent TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
            payload TEXT NOT NULL DEFAULT '{}', risk TEXT NOT NULL DEFAULT 'düşük',
            status TEXT NOT NULL DEFAULT 'onay bekliyor', dedupe TEXT NOT NULL UNIQUE,
            created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, decided_by TEXT NOT NULL DEFAULT '', decided_at TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS ai_log(
            id INTEGER PRIMARY KEY AUTOINCREMENT, agent TEXT NOT NULL, action TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '', created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS agent_settings(
            key TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 1, last_run TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS quote_items(
            id INTEGER PRIMARY KEY AUTOINCREMENT, quote_id INTEGER NOT NULL,
            kind TEXT NOT NULL DEFAULT 'malzeme', description TEXT NOT NULL,
            qty REAL NOT NULL DEFAULT 1, unit TEXT NOT NULL DEFAULT 'adet',
            unit_price INTEGER NOT NULL, unit_cost INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS installments(
            id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER NOT NULL,
            title TEXT NOT NULL, due_date TEXT NOT NULL, amount INTEGER NOT NULL,
            paid_tx_id INTEGER, paid_date TEXT NOT NULL DEFAULT '');
        """)
        # eski sürümden yükseltme (var olan veriyi bozmaz)
        if "division" not in _cols(c, "categories"):
            c.execute("ALTER TABLE categories ADD COLUMN division TEXT NOT NULL DEFAULT 'living'")
        for col, ddl in [("customer_id", "INTEGER"), ("division", "TEXT NOT NULL DEFAULT 'living'"),
                         ("source", "TEXT NOT NULL DEFAULT 'web formu'"), ("followup", "TEXT NOT NULL DEFAULT ''"),
                         ("marketing_ok", "INTEGER NOT NULL DEFAULT 0"), ("consent_at", "TEXT NOT NULL DEFAULT ''"),
                         ("utm_medium", "TEXT NOT NULL DEFAULT ''"), ("utm_campaign", "TEXT NOT NULL DEFAULT ''"),
                         ("landing", "TEXT NOT NULL DEFAULT ''"),
                         ("customer_type", "TEXT NOT NULL DEFAULT ''"), ("company", "TEXT NOT NULL DEFAULT ''"),
                         ("email", "TEXT NOT NULL DEFAULT ''"), ("attachment", "TEXT NOT NULL DEFAULT ''")]:
            if col not in _cols(c, "leads"):
                c.execute(f"ALTER TABLE leads ADD COLUMN {col} {ddl}")
        if "media_id" not in _cols(c, "content_posts"):
            c.execute("ALTER TABLE content_posts ADD COLUMN media_id INTEGER")
        if "vat_rate" not in _cols(c, "quotes"):
            c.execute("ALTER TABLE quotes ADD COLUMN vat_rate INTEGER NOT NULL DEFAULT 0")
        if "progress" not in _cols(c, "projects"):
            c.execute("ALTER TABLE projects ADD COLUMN progress INTEGER NOT NULL DEFAULT 0")
        for div, names in SEED.items():
            if c.execute("SELECT COUNT(*) FROM categories WHERE division=?", (div,)).fetchone()[0] == 0:
                for n in names:
                    c.execute("INSERT OR IGNORE INTO categories(name,slug,division) VALUES(?,?,?)",
                              (n, slugify(n), div))
        if not c.execute("SELECT 1 FROM agent_settings WHERE key='seed:portal1'").fetchone():
            for div, n in EXTRA:
                c.execute("INSERT OR IGNORE INTO categories(name,slug,division) VALUES(?,?,?)", (n, slugify(n), div))
            c.execute("INSERT INTO agent_settings(key,enabled) VALUES('seed:portal1',0)")
        if not c.execute("SELECT 1 FROM agent_settings WHERE key='seed:kalem1'").fetchone():
            # eski "Alçı ve Sıva" sekmesi yeni adını alır (fotoğrafları korunur)
            c.execute("UPDATE OR IGNORE categories SET name=?, slug=? WHERE slug=?",
                      ("Alçı Sıva", slugify("Alçı Sıva"), slugify("Alçı ve Sıva")))
            for _, _, kalemler in IS_SIRASI:
                for div, n in kalemler:
                    c.execute("INSERT OR IGNORE INTO categories(name,slug,division) VALUES(?,?,?)", (n, slugify(n), div))
            c.execute("INSERT INTO agent_settings(key,enabled) VALUES('seed:kalem1',0)")
        for r in c.execute("SELECT id,name,phone FROM leads WHERE customer_id IS NULL").fetchall():
            c.execute("UPDATE leads SET customer_id=? WHERE id=?",
                      (get_or_create_customer(c, r["name"], r["phone"]), r["id"]))
        c.commit()


def get_or_create_customer(c, name, phone):
    key = re.sub(r"\D", "", phone)[-10:] or phone
    row = c.execute("SELECT id FROM customers WHERE phone_key=?", (key,)).fetchone()
    if row:
        return row["id"]
    return c.execute("INSERT INTO customers(name,phone,phone_key) VALUES(?,?,?)",
                     (name, phone, key)).lastrowid


def create_lead(name, phone, service, district, message, source="web formu", marketing=False, attr=None, extra=None):
    attr = attr or {}
    with closing(db()) as c:
        cat = c.execute("SELECT division FROM categories WHERE name=?", (service,)).fetchone()
        division = cat["division"] if cat else "living"
        cid = get_or_create_customer(c, name, phone)
        lid = c.execute(
            "INSERT INTO leads(customer_id,name,phone,service,district,message,division,source,marketing_ok,consent_at,"
            "utm_medium,utm_campaign,landing) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid, name, phone, service, district, message, division, source,
             1 if marketing else 0, datetime.now().strftime("%Y-%m-%d %H:%M") if marketing else "",
             attr.get("medium", ""), attr.get("campaign", ""), attr.get("landing", ""))).lastrowid
        if extra:      # yalnızca sunucunun belirlediği sütun adları
            c.execute(f"UPDATE leads SET {','.join(k + '=?' for k in extra)} WHERE id=?", (*extra.values(), lid))
        c.commit()
        return lid


def save_attachment(upload):
    """Fotoğraf ya da PDF (en fazla 5 MB). (dosya adı, geçerli_mi)."""
    if not upload or not upload.filename:
        return "", True
    data = upload.file.read(MAX_UPLOAD + 1)
    ext = ".pdf" if data[:5] == b"%PDF-" else sniff_image(data)
    if not ext or len(data) > MAX_UPLOAD:
        return "", False
    ATTACH_DIR.mkdir(parents=True, exist_ok=True)
    name = secrets.token_hex(16) + ext
    (ATTACH_DIR / name).write_bytes(data)
    return name, True


# ---------- yardımcılar ----------
_TR = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.translate(_TR).lower()).strip("-")
    return s or "kategori"


def youtube_id(url: str):
    try:
        u = urlparse(url.strip())
    except ValueError:
        return None
    host = (u.hostname or "").lower().removeprefix("www.")
    vid = ""
    if host == "youtu.be":
        vid = u.path.lstrip("/")
    elif host in ("youtube.com", "m.youtube.com"):
        parts = u.path.split("/")
        if u.path == "/watch":
            vid = parse_qs(u.query).get("v", [""])[0]
        elif len(parts) > 2 and parts[1] in ("shorts", "embed"):
            vid = parts[2]
    return vid if re.fullmatch(r"[\w-]{11}", vid) else None


def sniff_image(data: bytes):
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


FAILS: dict = {}


def too_many_attempts(ip: str) -> bool:
    now = time.time()
    FAILS[ip] = [t for t in FAILS.get(ip, []) if now - t < 900]
    return len(FAILS[ip]) >= 5


def today():
    return date.today().isoformat()


def valid_date(s):
    return s if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s or "") else today()


def valid_month(s):
    return s if re.fullmatch(r"\d{4}-\d{2}", s or "") else today()[:7]


def parse_amount(s):
    """'1.250,50' / '1250' / '1250,5' -> kuruş (tam sayı). Geçersizse None."""
    s = (s or "").strip().replace(" ", "").replace("₺", "")
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif s.count(".") > 1 or (s.count(".") == 1 and len(s.split(".")[1]) == 3):
        s = s.replace(".", "")
    try:
        v = round(float(s) * 100)
    except ValueError:
        return None
    return v if 0 < v < 10**12 else None


def tl(k):
    k = int(k or 0)
    txt = f"{abs(k) / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("-" if k < 0 else "") + txt + " ₺"


def back_ok(p, default):
    return p if re.fullmatch(r"/admin/(finans|reklam|projeler/\d+)", p or "") else default


def track(request):
    """Ziyaretçi reklamdan geldiyse (gclid, fbclid, utm_*) ilk temasını oturumda sakla."""
    if request.session.get("attr"):
        return
    qp = request.query_params
    src = (qp.get("utm_source") or "").lower()[:40]
    if qp.get("gclid") or src in ("google", "adwords"):
        s = "google reklam"
    elif qp.get("fbclid") or src in ("facebook", "fb", "meta"):
        s = "meta reklam"
    elif src in ("instagram", "ig"):
        s = "instagram"
    elif src:
        s = "diğer"
    else:
        return
    request.session["attr"] = {"source": s, "medium": (qp.get("utm_medium") or "")[:40],
                               "campaign": (qp.get("utm_campaign") or "")[:80], "landing": request.url.path}


def role(request: Request):
    return request.session.get("role")


def need(request: Request, admin_only: bool = False):
    """Giriş/yetki kontrolü. Sorun varsa yönlendirme döner, yoksa None."""
    r = role(request)
    if not r:
        return RedirectResponse("/admin/giris", status_code=303)
    if admin_only and r != "admin":
        return RedirectResponse("/admin/talepler", status_code=303)
    return None


def flash(request: Request, msg: str):
    request.session["flash"] = msg


def categories(division=None):
    with closing(db()) as c:
        if division:
            rows = c.execute("SELECT * FROM categories WHERE division=? ORDER BY id", (division,))
        else:
            rows = c.execute("SELECT * FROM categories ORDER BY id")
        return [dict(r) for r in rows]


def menu():
    groups = {d: [] for d in DIVISIONS}
    for cat in categories():
        groups.setdefault(cat["division"], []).append(cat)
    return groups


def recent_media(division=None, limit=6):
    q = ("SELECT m.*, c.name AS cat FROM media m JOIN categories c ON c.id=m.category_id")
    params = ()
    if division:
        q += " WHERE c.division=?"
        params = (division,)
    with closing(db()) as c:
        return [dict(r) for r in c.execute(q + " ORDER BY m.id DESC LIMIT ?", params + (limit,))]


# ---------- uygulama ----------
@asynccontextmanager
async def lifespan(app):
    check_config()
    UPLOADS.mkdir(parents=True, exist_ok=True)
    init_db()
    studio.startup()   # kalıcı galeri eşitleme + yayın işçisi (app/studio.py)
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    SessionMiddleware,
    secret_key=SECRET_KEY,
    same_site="lax",
    https_only=os.getenv("HTTPS_ONLY") == "1",
    max_age=60 * 60 * 8,
)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "templates")
templates.env.filters["tl"] = tl
templates.env.filters["ad"] = etiket
templates.env.globals.update(
    site_img=siteimg.first, site_imgs=siteimg.items, portal_items=portal.items, has_campaigns=portal.has_campaigns,
    DIV_ICON=DIV_ICON, cat_icon=cat_icon, ico=ico, IS_SIRASI=IS_SIRASI, slugify=slugify, ADDRESS=os.getenv("ADDRESS", "").strip(),
    CALLBACK=os.getenv("GERI_DONUS_SOZU", "En kısa sürede").strip() or "En kısa sürede", today=today,
    SUREC=SUREC, NEDEN=NEDEN, LIVING_KARTLAR=LIVING_KARTLAR, GOOGLE_VERIFY=os.getenv("GOOGLE_SITE_VERIFICATION", "").strip(),
    menu=menu, DIVISIONS=DIVISIONS, DIV_INFO=DIV_INFO, ROLE_LABELS=ROLE_LABELS,
    PHONE=os.getenv("PHONE", "0500 000 00 00"),
    WA=os.getenv("WA_NUMBER", "905000000000"),
    SITE=SITE_URL,
)


def page(request, name, ctx=None, status_code=200):
    return templates.TemplateResponse(request, name, ctx or {}, status_code=status_code)


def apage(request, name, ctx=None, status_code=200):
    c = dict(ctx or {})
    c["role"] = role(request)
    c.setdefault("msg", request.session.pop("flash", None))
    return page(request, name, c, status_code)


# ---------- herkese açık sayfalar ----------
@app.get("/")
def home(request: Request):
    track(request)
    return page(request, "index.html", {"recent": recent_media(limit=6), "slides": portal.items("slides"),
                                       "cards": portal.items("cards")})


def division_page(request, div):
    track(request)
    cats = categories(div)
    with closing(db()) as c:            # her çalışma bölümünün kapağı: o bölümdeki ilk fotoğraf
        for cat in cats:
            row = c.execute("SELECT url FROM media WHERE category_id=? AND kind='image' ORDER BY id LIMIT 1", (cat["id"],)).fetchone()
            cat["cover"] = row["url"] if row else ""
    return page(request, "division.html", {
        "div": div, "cats": cats, "recent": recent_media(div, 6)})


def _division_route(div):
    def view(request: Request):
        return division_page(request, div)
    return view


def _register_divisions():
    for _d in DIVISIONS:
        app.add_api_route(f"/{_d}", _division_route(_d), methods=["GET"], name=f"div_{_d}")


_register_divisions()


REGIONS = {"istanbul": "İstanbul", "kocaeli": "Kocaeli"}


@app.get("/bolge/{slug}")
def region_page(request: Request, slug: str):
    if slug not in REGIONS:
        return page(request, "not_found.html", {}, status_code=404)
    track(request)
    return page(request, "region.html", {"region": REGIONS[slug], "slug": slug, "groups": menu()})


@app.get("/hizmetler")
def all_services(request: Request):
    track(request)
    return page(request, "services.html", {"groups": menu()})


@app.get("/kampanyalar")
def campaigns_page(request: Request):
    track(request)
    return page(request, "campaigns.html", {"rows": portal.items("campaigns")})


@app.get("/ara")
def search(request: Request, q: str = ""):
    track(request)
    q = " ".join(q.split())[:80]
    cats, media_rows = [], []
    if q:
        like = "%" + q.replace("\\", "").replace("%", "").replace("_", "") + "%"
        with closing(db()) as c:
            cats = [dict(r) for r in c.execute(
                "SELECT * FROM categories WHERE name LIKE ? ORDER BY id", (like,))]
            media_rows = [dict(r) for r in c.execute(
                "SELECT m.*, c.name AS cat FROM media m JOIN categories c ON c.id=m.category_id "
                "WHERE m.title LIKE ? OR m.description LIKE ? OR c.name LIKE ? ORDER BY m.id DESC LIMIT 24",
                (like, like, like))]
        low = q.casefold()
        for d, info in DIV_INFO.items():       # bölüm adı ve maddeleri de aranır
            if low in DIVISIONS[d].casefold() or low in info["tagline"].casefold() or any(low in it.casefold() for it in info["items"]):
                cats += [x for x in categories(d) if x not in cats]
    return page(request, "search.html", {"q": q, "cats": cats, "media_rows": media_rows})


@app.get("/hizmet/{slug}")
def service(request: Request, slug: str):
    track(request)
    with closing(db()) as c:
        cat = c.execute("SELECT * FROM categories WHERE slug=?", (slug,)).fetchone()
        if not cat:
            return page(request, "not_found.html", {}, status_code=404)
        items = [dict(r) for r in c.execute(
            "SELECT * FROM media WHERE category_id=? ORDER BY id DESC", (cat["id"],))]
        showcases = studio.showcases_for_category(c, cat["id"])
    return page(request, "category.html", {"cat": dict(cat), "items": items, "showcases": showcases})


@app.get("/projelerimiz")
def projects(request: Request):
    track(request)
    return page(request, "projects.html", {"items": recent_media(limit=60)})


@app.get("/hakkimizda")
def about(request: Request):
    track(request)
    return page(request, "about.html")


@app.get("/iletisim")
def contact(request: Request):
    track(request)
    return page(request, "contact.html")


@app.get("/kvkk")
def kvkk(request: Request):
    return page(request, "kvkk.html")


@app.get("/terms")
def terms(request: Request):
    return page(request, "terms.html")


@app.get("/privacy")
def privacy(request: Request):
    return page(request, "privacy.html")


@app.get("/callback/")
def tiktok_callback(request: Request, code: str = ""):
    r = page(request, "callback.html", {"code": code})
    r.headers["Cache-Control"] = "no-store"
    return r


@app.get("/tiktok{name}.txt")
def tiktok_verify(name: str):
    """TikTok URL doğrulama dosyası: app/static/verify/ içine koy."""
    f = BASE / "static" / "verify" / f"tiktok{Path(name).name}.txt"
    if not f.is_file():
        return PlainTextResponse("yok", status_code=404)
    return PlainTextResponse(f.read_text(encoding="utf-8"))


@app.get("/robots.txt")
def robots(request: Request):
    base = SITE_URL or str(request.base_url).rstrip("/")
    return PlainTextResponse(f"User-agent: *\nDisallow: /admin\nSitemap: {base}/sitemap.xml\n")


@app.get("/sitemap.xml")
def sitemap(request: Request):
    base = SITE_URL or str(request.base_url).rstrip("/")
    paths = ["/", *[f"/{d}" for d in DIVISIONS], "/hizmetler", *[f"/bolge/{r}" for r in REGIONS], "/projelerimiz", "/hakkimizda", "/iletisim"]
    if portal.has_campaigns():
        paths.append("/kampanyalar")
    paths += [f"/hizmet/{c['slug']}" for c in categories()]
    body = "".join(f"<url><loc>{base}{p}</loc></url>" for p in paths)
    xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</urlset>'
    return Response(xml, media_type="application/xml")


@app.post("/teklif")
def quote(request: Request, name: str = Form(""), phone: str = Form(""),
          service: str = Form(""), district: str = Form(""),
          message: str = Form(""), marketing: str = Form(""), next: str = Form("/"),
          tur: str = Form(""), tarih: str = Form(""), customer_type: str = Form(""),
          company: str = Form(""), email: str = Form(""), attachment: UploadFile = File(None)):
    ok_next = next in ("/", "/iletisim", *[f"/{d}" for d in DIVISIONS]) or re.fullmatch(r"/hizmet/[a-z0-9-]+", next)
    back = next if ok_next else "/"
    name, phone = name.strip()[:100], phone.strip()[:30]
    tur = tur if tur in TALEP_TURLERI else ""
    if not name or len(re.sub(r"\D", "", phone)) < 10:
        return RedirectResponse(f"{back}?hata=1{'&tur=' + tur if tur else ''}#teklif", status_code=303)
    file_name, file_ok = save_attachment(attachment)
    if not file_ok:
        return RedirectResponse(f"{back}?hata=dosya{'&tur=' + tur if tur else ''}#teklif", status_code=303)
    kind = customer_type if customer_type in ("Bireysel", "Kurumsal") else ""
    extra = {"customer_type": kind, "company": company.strip()[:120] if kind == "Kurumsal" else "",
             "email": email.strip()[:120], "attachment": file_name}
    attr = request.session.get("attr") or {}
    msg = message.strip()[:1000]
    if tur:                      # talep türü (teklif / proje / keşif) mesajın başına yazılır, satış ekibi görsün
        extra = f" · tercih edilen gün: {tarih.strip()[:20]}" if tur == "kesif" and tarih.strip() else ""
        msg = f"[{TALEP_TURLERI[tur]}{extra}] {msg}".strip()
    create_lead(name, phone, service.strip()[:100], district.strip()[:100], msg,
                source=attr.get("source", "web formu"), marketing=marketing == "on", attr=attr, extra=extra)
    return RedirectResponse(f"{back}?gonderildi=1#teklif", status_code=303)


@app.get("/admin/talepler/{lid}/dosya")
def lead_file(request: Request, lid: int):
    if (r := need(request)):
        return r
    with closing(db()) as c:
        row = c.execute("SELECT attachment FROM leads WHERE id=?", (lid,)).fetchone()
    f = ATTACH_DIR / Path(row["attachment"]).name if row and row["attachment"] else None
    if not f or not f.is_file():
        return PlainTextResponse("Dosya bulunamadı.", status_code=404)
    return FileResponse(f, filename=f"talep-{lid}{f.suffix}")


# ---------- giriş ----------
@app.get("/admin/giris")
def login_page(request: Request):
    if role(request):
        return RedirectResponse(HOME_FOR[role(request)], status_code=303)
    return page(request, "admin_login.html", {"error": None})


@app.post("/admin/giris")
def login(request: Request, password: str = Form("")):
    ip = client_ip(request)
    err = None
    if not ADMIN_PASSWORD:
        err = "Admin şifresi sunucuda ayarlanmamış (.env dosyasına bak)."
    elif too_many_attempts(ip):
        err = "Çok fazla yanlış deneme. 15 dakika sonra tekrar dene."
    else:
        pw = password.encode()
        is_admin_pw = secrets.compare_digest(pw, ADMIN_PASSWORD.encode())
        is_staff_pw = bool(STAFF_PASSWORD) and secrets.compare_digest(pw, STAFF_PASSWORD.encode())
        if is_admin_pw or is_staff_pw:
            request.session.clear()
            request.session["role"] = "admin" if is_admin_pw else "staff"
            return RedirectResponse(HOME_FOR[request.session["role"]], status_code=303)
        FAILS.setdefault(ip, []).append(time.time())
        err = "Şifre yanlış."
    return page(request, "admin_login.html", {"error": err}, status_code=401)


@app.post("/admin/cikis")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/", status_code=303)


# ---------- içerik yönetimi (yalnızca yönetici) ----------
@app.get("/admin")
def dashboard(request: Request):
    if (r := need(request, admin_only=True)):
        return r
    cats = categories()
    with closing(db()) as c:
        for cat in cats:
            cat["media"] = [dict(x) for x in c.execute(
                "SELECT * FROM media WHERE category_id=? ORDER BY id DESC", (cat["id"],))]
        new_leads = c.execute("SELECT COUNT(*) FROM leads WHERE status='yeni'").fetchone()[0]
    return apage(request, "admin.html", {
        "cats": cats, "new_leads": new_leads, "msg": request.session.pop("flash", None),
        "role": role(request)})


@app.post("/admin/kategori")
def add_category(request: Request, name: str = Form(""), division: str = Form("living")):
    if (r := need(request, admin_only=True)):
        return r
    name = name.strip()[:60]
    if name and division in DIVISIONS:
        slug = slugify(name)
        with closing(db()) as c:
            if c.execute("SELECT 1 FROM categories WHERE slug=?", (slug,)).fetchone():
                slug += "-" + secrets.token_hex(2)
            c.execute("INSERT INTO categories(name,slug,division) VALUES(?,?,?)", (name, slug, division))
            c.commit()
        flash(request, f"“{name}” sekmesi eklendi.")
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/kategori/{cat_id}/sil")
def delete_category(request: Request, cat_id: int):
    if (r := need(request, admin_only=True)):
        return r
    with closing(db()) as c:
        for row in c.execute("SELECT url FROM media WHERE category_id=? AND kind='image'", (cat_id,)).fetchall():
            if not gallery.rel_of(row["url"]):
                (UPLOADS / Path(row["url"]).name).unlink(missing_ok=True)
        studio.delete_category_assets(c, cat_id)   # galeri dosyaları, manifest, önce/sonra setleri
        c.execute("DELETE FROM media WHERE category_id=?", (cat_id,))
        c.execute("DELETE FROM categories WHERE id=?", (cat_id,))
        c.commit()
    flash(request, "Sekme ve içindekiler silindi.")
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/medya")
async def add_media(request: Request, category_id: int = Form(...), title: str = Form(""),
                    description: str = Form(""), youtube_url: str = Form(""),
                    file: UploadFile = File(None)):
    if (r := need(request, admin_only=True)):
        return r
    with closing(db()) as c:
        cat = c.execute("SELECT * FROM categories WHERE id=?", (category_id,)).fetchone()
    if not cat:
        flash(request, "Sekme bulunamadı.")
        return RedirectResponse("/admin", status_code=303)
    title, description = title.strip()[:120], description.strip()[:500]
    kind, url, rel, yt = None, None, None, None
    if file is not None and file.filename:
        data = await file.read(MAX_UPLOAD + 1)
        ext = sniff_image(data)
        if len(data) > MAX_UPLOAD:
            flash(request, "Görsel 5 MB'tan büyük olamaz.")
        elif not ext:
            flash(request, "Sadece JPG, PNG veya WEBP görsel yüklenebilir.")
        else:
            # kalıcı: kod klasörüne (app/static/gallery/<bölüm>/<sekme>/) yazılır, manifest güncellenir
            rel = gallery.save_bytes(cat["division"], cat["slug"], data, ext)
            kind, url = "image", gallery.url_of(rel)
    elif youtube_url.strip():
        vid = youtube_id(youtube_url)
        if vid:
            kind, url, yt = "video", vid, vid
        else:
            flash(request, "Geçerli bir YouTube bağlantısı değil.")
    else:
        flash(request, "Bir görsel seç ya da YouTube bağlantısı yapıştır.")
    if kind:
        with closing(db()) as c:
            c.execute("INSERT INTO media(category_id,kind,title,description,url) VALUES(?,?,?,?,?)",
                      (category_id, kind, title, description, url))
            c.commit()
        gallery.add_item(cat["division"], cat["slug"], cat["name"], kind, file=rel, yt=yt, title=title, description=description)
        flash(request, "Eklendi ve kodda kalıcı galeriye yazıldı." if rel else "Eklendi.")
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/medya/{media_id}/sil")
def delete_media(request: Request, media_id: int):
    if (r := need(request, admin_only=True)):
        return r
    with closing(db()) as c:
        row = c.execute("SELECT * FROM media WHERE id=?", (media_id,)).fetchone()
        if row:
            if row["kind"] == "image":
                rel = gallery.rel_of(row["url"])
                if rel:
                    gallery.remove_file(rel)
                    gallery.remove_item(file=rel)
                else:
                    (UPLOADS / Path(row["url"]).name).unlink(missing_ok=True)
            else:
                cat = c.execute("SELECT slug FROM categories WHERE id=?", (row["category_id"],)).fetchone()
                gallery.remove_item(yt=row["url"], slug=cat["slug"] if cat else None)
            c.execute("DELETE FROM media WHERE id=?", (media_id,))
            c.commit()
    return RedirectResponse("/admin", status_code=303)


# ---------- ana sayfa yönetimi: slayt, popüler hizmet kartları, kampanyalar ----------
async def _read_photo(f):
    if f and f.filename:
        return await f.read(siteimg.MAX_BYTES + 1)
    return None


@app.get("/admin/ana-sayfa")
def portal_admin(request: Request):
    if (r := need(request, admin_only=True)):
        return r
    return apage(request, "portal_admin.html", {"groups": portal.summary(), "has_pil": siteimg.HAS_PIL,
                                               "max_mb": siteimg.MAX_BYTES // (1024 * 1024)})


@app.post("/admin/ana-sayfa/{kind}/ekle")
async def portal_add(request: Request, kind: str, title: str = Form(""), subtitle: str = Form(""),
                     badge: str = Form(""), button: str = Form(""), link: str = Form(""),
                     photo: UploadFile = File(default=None)):
    if (r := need(request, admin_only=True)):
        return r
    if kind not in portal.KINDS:
        return RedirectResponse("/admin/ana-sayfa", status_code=303)
    ok, msg = portal.add(kind, {"title": title, "subtitle": subtitle, "badge": badge, "button": button, "link": link},
                         await _read_photo(photo))
    flash(request, msg)
    return RedirectResponse(f"/admin/ana-sayfa#{kind}", status_code=303)


@app.post("/admin/ana-sayfa/{kind}/{rid}/kaydet")
async def portal_save(request: Request, kind: str, rid: str, title: str = Form(""), subtitle: str = Form(""),
                      badge: str = Form(""), button: str = Form(""), link: str = Form(""),
                      photo: UploadFile = File(default=None)):
    if (r := need(request, admin_only=True)):
        return r
    ok, msg = portal.update(kind, rid, {"title": title, "subtitle": subtitle, "badge": badge, "button": button,
                                       "link": link}, await _read_photo(photo))
    flash(request, msg)
    return RedirectResponse(f"/admin/ana-sayfa#{kind}", status_code=303)


@app.post("/admin/ana-sayfa/{kind}/{rid}/{islem}")
def portal_action(request: Request, kind: str, rid: str, islem: str):
    if (r := need(request, admin_only=True)):
        return r
    done = {"sil": lambda: portal.remove(kind, rid), "foto-sil": lambda: portal.remove_photo(kind, rid),
            "ac-kapat": lambda: portal.toggle(kind, rid), "yukari": lambda: portal.move(kind, rid, -1),
            "asagi": lambda: portal.move(kind, rid, 1)}.get(islem)
    if done and not done():
        flash(request, "Kayıt bulunamadı.")
    return RedirectResponse(f"/admin/ana-sayfa#{kind}", status_code=303)


# ---------- site görselleri (ön yüzdeki fotoğraflar) ----------
@app.get("/admin/site-gorselleri")
def site_images_page(request: Request):
    if (r := need(request, admin_only=True)):
        return r
    return apage(request, "site_images.html", {"slots": siteimg.summary(), "has_pil": siteimg.HAS_PIL,
                                              "max_mb": siteimg.MAX_BYTES // (1024 * 1024)})


@app.post("/admin/site-gorselleri/{slot}/yukle")
async def site_images_upload(request: Request, slot: str, alt: str = Form(""), files: list[UploadFile] = File(default=[])):
    if (r := need(request, admin_only=True)):
        return r
    if slot not in siteimg.SLOTS:
        return RedirectResponse("/admin/site-gorselleri", status_code=303)
    ok, msgs = 0, []
    for f in files:
        if not f or not f.filename:
            continue
        good, msg = siteimg.add(slot, await f.read(siteimg.MAX_BYTES + 1), alt)
        ok += good
        if not good:
            msgs.append(f"{f.filename}: {msg}")
    if not ok and not msgs:
        msgs.append("Bir fotoğraf seçmedin.")
    flash(request, (f"{ok} fotoğraf eklendi. " if ok else "") + " ".join(msgs))
    return RedirectResponse(f"/admin/site-gorselleri#{slot}", status_code=303)


@app.post("/admin/site-gorselleri/{slot}/sil")
def site_images_delete(request: Request, slot: str, file: str = Form("")):
    if (r := need(request, admin_only=True)):
        return r
    flash(request, "Fotoğraf silindi." if siteimg.remove(slot, file) else "Fotoğraf bulunamadı.")
    return RedirectResponse(f"/admin/site-gorselleri#{slot}", status_code=303)


@app.post("/admin/site-gorselleri/{slot}/tasi")
def site_images_move(request: Request, slot: str, file: str = Form(""), yon: str = Form("yukari")):
    if (r := need(request, admin_only=True)):
        return r
    siteimg.move(slot, file, -1 if yon == "yukari" else 1)
    return RedirectResponse(f"/admin/site-gorselleri#{slot}", status_code=303)


@app.post("/admin/site-gorselleri/{slot}/aciklama")
def site_images_alt(request: Request, slot: str, file: str = Form(""), alt: str = Form("")):
    if (r := need(request, admin_only=True)):
        return r
    flash(request, "Açıklama kaydedildi." if siteimg.set_alt(slot, file, alt) else "Fotoğraf bulunamadı.")
    return RedirectResponse(f"/admin/site-gorselleri#{slot}", status_code=303)


# ---------- CRM (yönetici + satış) ----------
@app.get("/admin/talepler")
def leads(request: Request, division: str = "", status: str = ""):
    if (r := need(request)):
        return r
    q, params = "SELECT * FROM leads WHERE 1=1", []
    if division in DIVISIONS:
        q += " AND division=?"; params.append(division)
    if status in STATUSES:
        q += " AND status=?"; params.append(status)
    with closing(db()) as c:
        rows = [dict(x) for x in c.execute(q + " ORDER BY id DESC LIMIT 300", params)]
    return apage(request, "leads.html", {
        "leads": rows, "statuses": STATUSES, "sources": SOURCES, "cats": categories(),
        "f_div": division, "f_status": status, "role": role(request),
        "msg": request.session.pop("flash", None)})


@app.post("/admin/talepler/yeni")
def lead_new(request: Request, name: str = Form(""), phone: str = Form(""), service: str = Form(""),
             district: str = Form(""), message: str = Form(""), source: str = Form("telefon")):
    if (r := need(request)):
        return r
    name, phone = name.strip()[:100], phone.strip()[:30]
    if not name or len(re.sub(r"\D", "", phone)) < 10:
        flash(request, "Ad ve geçerli bir telefon numarası gerekli.")
        return RedirectResponse("/admin/talepler", status_code=303)
    lid = create_lead(name, phone, service.strip()[:100], district.strip()[:100],
                      message.strip()[:1000], source if source in SOURCES else "diğer")
    return RedirectResponse(f"/admin/talepler/{lid}", status_code=303)


@app.get("/admin/talepler/{lead_id}")
def lead_detail(request: Request, lead_id: int):
    if (r := need(request)):
        return r
    with closing(db()) as c:
        lead = c.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()
        if not lead:
            return RedirectResponse("/admin/talepler", status_code=303)
        notes = [dict(x) for x in c.execute(
            "SELECT * FROM lead_notes WHERE lead_id=? ORDER BY id DESC", (lead_id,))]
        quotes = [dict(x) for x in c.execute("SELECT * FROM quotes WHERE lead_id=? ORDER BY id DESC", (lead_id,))]
        others = [dict(x) for x in c.execute(
            "SELECT * FROM leads WHERE customer_id=? AND id<>? ORDER BY id DESC", (lead["customer_id"], lead_id))]
    return apage(request, "lead_detail.html", {
        "lead": dict(lead), "quotes": quotes, "notes": notes, "others": others, "statuses": STATUSES,
        "role": role(request), "msg": request.session.pop("flash", None)})


@app.post("/admin/talepler/{lead_id}/durum")
def lead_status(request: Request, lead_id: int, status: str = Form(""), followup: str = Form("")):
    if (r := need(request)):
        return r
    followup = followup if re.fullmatch(r"\d{4}-\d{2}-\d{2}", followup) else ""
    if status in STATUSES:
        with closing(db()) as c:
            old = c.execute("SELECT status FROM leads WHERE id=?", (lead_id,)).fetchone()
            if old:
                c.execute("UPDATE leads SET status=?, followup=? WHERE id=?", (status, followup, lead_id))
                if old["status"] != status:
                    c.execute("INSERT INTO lead_notes(lead_id,author,note) VALUES(?,?,?)",
                              (lead_id, ROLE_LABELS[role(request)], f"Durum: {old['status']} → {status}"))
                c.commit()
    return RedirectResponse(f"/admin/talepler/{lead_id}", status_code=303)


@app.post("/admin/talepler/{lead_id}/not")
def lead_note(request: Request, lead_id: int, note: str = Form("")):
    if (r := need(request)):
        return r
    note = note.strip()[:1000]
    if note:
        with closing(db()) as c:
            if c.execute("SELECT 1 FROM leads WHERE id=?", (lead_id,)).fetchone():
                c.execute("INSERT INTO lead_notes(lead_id,author,note) VALUES(?,?,?)",
                          (lead_id, ROLE_LABELS[role(request)], note))
                c.commit()
    return RedirectResponse(f"/admin/talepler/{lead_id}", status_code=303)


# ---------- COMMAND CENTER (Aşama 5) ----------
CHART_COLORS = ["#f2b705", "#3b82f6", "#22c55e", "#a855f7", "#ef4444", "#94a3b8"]


def prev_month(m):
    y, mo = int(m[:4]), int(m[5:7]) - 1
    if mo == 0:
        y, mo = y - 1, 12
    return f"{y:04d}-{mo:02d}"


def pct_change(cur, prev):
    return None if not prev else round(100 * (cur - prev) / prev)


@app.get("/admin/panel")
def panel(request: Request):
    if (r := need(request, admin_only=True)):
        return r
    t = today()
    mon = t[:7]
    pm = prev_month(mon)
    months = [mon]
    for _ in range(5):
        months.insert(0, prev_month(months[0]))
    with closing(db()) as c:
        def q(sql, p=()):
            return c.execute(sql, p).fetchone()[0]

        def leads_in(m):
            return q("SELECT COUNT(*) FROM leads WHERE substr(created,1,7)=?", (m,))

        def tx_sum(kind, m):
            return q("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE kind=? AND substr(tx_date,1,7)=?", (kind, m))

        counts = [leads_in(m) for m in months]
        mx = max(counts + [1])
        trend = [{"x": 20 + i * 52, "y": 100 - round(n / mx * 80), "n": n, "label": m[5:] + "/" + m[2:4]}
                 for i, (m, n) in enumerate(zip(months, counts))]
        rows = [dict(x) for x in c.execute(
            "SELECT service, COUNT(*) AS n FROM leads WHERE substr(created,1,7)=? GROUP BY service ORDER BY n DESC", (mon,))]
        total_m = sum(x["n"] for x in rows)
        parts = rows[:5] + ([{"service": "Diğer", "n": sum(x["n"] for x in rows[5:])}] if len(rows) > 5 else [])
        segs, acc = [], 0.0
        for i, x in enumerate(parts):
            share = x["n"] / total_m * 100
            segs.append({"name": x["service"] or "Belirtilmemiş", "n": x["n"], "pct": round(share),
                         "color": CHART_COLORS[i], "a": acc, "b": acc + share})
            acc += share
        gradient = ", ".join(f"{s['color']} {s['a']:.2f}% {s['b']:.2f}%" for s in segs)

        ads_rows, ad_total = [], 0
        for ch in AD_CHANNELS:
            sp = q("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE category='reklam' AND channel=? AND substr(tx_date,1,7)=?", (ch, mon))
            n = q("SELECT COUNT(*) FROM leads WHERE source=? AND substr(created,1,7)=?", (ch, mon))
            ads_rows.append({"channel": ch, "spend": sp, "leads": n})
            ad_total += sp

        inc, exp = tx_sum("gelir", mon), tx_sum("gider", mon)
        due = [dict(x) for x in c.execute(
            "SELECT * FROM leads WHERE followup<>'' AND followup<=? AND status NOT IN ('kazanıldı','kaybedildi') "
            "ORDER BY followup LIMIT 20", (t,))]
        stale_new = q("SELECT COUNT(*) FROM leads WHERE status='yeni' AND created < datetime('now','-1 day')")
        drafts = q("SELECT COUNT(*) FROM quotes WHERE status='taslak'")
        stale_quotes = q("SELECT COUNT(*) FROM quotes WHERE status='gönderildi' AND created < datetime('now','-7 day')")
        over = [dict(x) for x in c.execute(
            "SELECT p.id, p.name, "
            "COALESCE((SELECT amount FROM quotes WHERE id=p.quote_id),0) AS quoted, "
            "COALESCE((SELECT SUM(amount) FROM transactions t WHERE t.project_id=p.id AND t.kind='gider'),0) AS exp "
            "FROM projects p WHERE p.status IN ('planlandı','devam ediyor')")]
        over = [x for x in over if x["quoted"] and x["exp"] > x["quoted"]]

        suggestions = []
        pa = q("SELECT COUNT(*) FROM ai_tasks WHERE status='onay bekliyor'")
        if pa:
            suggestions.append({"text": f"{pa} ajan önerisi onayını bekliyor.", "href": "/admin/ai"})
        if stale_new:
            suggestions.append({"text": f"{stale_new} yeni talep 24 saatten uzun süredir cevap bekliyor.", "href": "/admin/talepler?status=yeni"})
        if due:
            suggestions.append({"text": f"{len(due)} talebin takip günü geldi ya da geçti.", "href": "/admin/talepler"})
        if drafts:
            suggestions.append({"text": f"{drafts} taslak teklif onayını bekliyor.", "href": "/admin/teklifler?status=taslak"})
        if stale_quotes:
            suggestions.append({"text": f"{stale_quotes} teklif 7 gündür yanıt almadı, müşteriyi arayın.", "href": "/admin/teklifler?status=gönderildi"})
        p_due = q("SELECT COUNT(*) FROM prospects WHERE next_contact<>'' AND next_contact<=? AND status NOT IN ('talebe çevrildi','uygun değil')", (t,))
        od = c.execute("SELECT COUNT(*), COALESCE(SUM(amount),0) FROM installments WHERE paid_tx_id IS NULL AND due_date<?", (t,)).fetchone()
        if od[0]:
            suggestions.append({"text": f"{od[0]} taksidin vadesi geçti (toplam {tl(od[1])}).", "href": "/admin/tahsilat"})
        if p_due:
            suggestions.append({"text": f"{p_due} potansiyel müşteriyi arama günü geldi.", "href": "/admin/potansiyel"})
        if q("SELECT COUNT(*) FROM content_posts") and not q("SELECT COUNT(*) FROM content_posts WHERE post_date BETWEEN ? AND date(?, '+7 day')", (t, t)):
            suggestions.append({"text": "Önümüzdeki 7 gün için planlanmış paylaşım yok.", "href": "/admin/icerik-plani"})
        for x in over:
            suggestions.append({"text": f"“{x['name']}” projesinin gideri teklif tutarını aştı.", "href": f"/admin/projeler/{x['id']}"})
        for a in ads_rows:
            if a["spend"] and not a["leads"]:
                suggestions.append({"text": f"{a['channel']} kanalına bu ay harcama var ama talep gelmedi.", "href": "/admin/reklam"})

        d = {
            "customers": q("SELECT COUNT(*) FROM customers"),
            "month_leads": counts[-1], "leads_delta": pct_change(counts[-1], counts[-2]),
            "quotes_month": q("SELECT COUNT(*) FROM quotes WHERE substr(created,1,7)=?", (mon,)),
            "active_projects": q("SELECT COUNT(*) FROM projects WHERE status='devam ediyor'"),
            "inc": inc, "inc_delta": pct_change(inc, tx_sum("gelir", pm)), "exp": exp,
            "trend": trend, "trend_points": " ".join(f"{p['x']},{p['y']}" for p in trend),
            "segs": segs, "gradient": gradient, "total_m": total_m,
            "ads": ads_rows, "ad_total": ad_total,
            "latest": [dict(x) for x in c.execute("SELECT * FROM leads ORDER BY id DESC LIMIT 5")],
            "projects": [dict(x) for x in c.execute(
                "SELECT p.*, cu.name AS customer FROM projects p LEFT JOIN customers cu ON cu.id=p.customer_id "
                "WHERE p.status IN ('devam ediyor','planlandı') ORDER BY p.id DESC LIMIT 3")],
            "suggestions": suggestions,
        }
    return apage(request, "panel.html", {"d": d, "today": t, "month": mon})


# ----- müşteriler -----
@app.get("/admin/musteriler")
def customers(request: Request, q: str = ""):
    if (r := need(request)):
        return r
    sql = ("SELECT cu.*, COUNT(l.id) AS n, MAX(l.created) AS last FROM customers cu "
           "LEFT JOIN leads l ON l.customer_id=cu.id")
    params = []
    if q.strip():
        sql += " WHERE cu.name LIKE ? OR cu.phone LIKE ?"
        params = [f"%{q.strip()}%"] * 2
    with closing(db()) as c:
        rows = [dict(x) for x in c.execute(sql + " GROUP BY cu.id ORDER BY last DESC LIMIT 300", params)]
    return apage(request, "customers.html", {"rows": rows, "q": q})


@app.get("/admin/musteriler/{cid}")
def customer_detail(request: Request, cid: int):
    if (r := need(request)):
        return r
    with closing(db()) as c:
        cu = c.execute("SELECT * FROM customers WHERE id=?", (cid,)).fetchone()
        if not cu:
            return RedirectResponse("/admin/musteriler", status_code=303)
        ctx = {"cu": dict(cu),
               "leads": [dict(x) for x in c.execute("SELECT * FROM leads WHERE customer_id=? ORDER BY id DESC", (cid,))],
               "quotes": [dict(x) for x in c.execute("SELECT * FROM quotes WHERE customer_id=? ORDER BY id DESC", (cid,))],
               "projects": [dict(x) for x in c.execute("SELECT * FROM projects WHERE customer_id=? ORDER BY id DESC", (cid,))]}
    return apage(request, "customer_detail.html", ctx)


# ----- teklifler (fiyatı müşteriye göndermek yönetici onayına bağlı) -----
@app.get("/admin/teklifler")
def quotes_list(request: Request, status: str = ""):
    if (r := need(request)):
        return r
    sql, params = ("SELECT qt.*, cu.name AS customer, "
                   "(SELECT id FROM projects p WHERE p.quote_id=qt.id) AS project_id "
                   "FROM quotes qt LEFT JOIN customers cu ON cu.id=qt.customer_id"), []
    if status in QUOTE_STATUSES:
        sql += " WHERE qt.status=?"
        params.append(status)
    with closing(db()) as c:
        rows = [dict(x) for x in c.execute(sql + " ORDER BY qt.id DESC LIMIT 300", params)]
    return apage(request, "quotes.html", {"rows": rows, "statuses": QUOTE_STATUSES, "f_status": status})


@app.post("/admin/teklifler/yeni")
def quote_new(request: Request, lead_id: int = Form(...), title: str = Form(""),
              amount: str = Form(""), note: str = Form("")):
    if (r := need(request)):
        return r
    amt, title = parse_amount(amount), title.strip()[:120]
    with closing(db()) as c:
        lead = c.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()
        if not lead:
            return RedirectResponse("/admin/talepler", status_code=303)
        if not title or not amt:
            flash(request, "Teklif için başlık ve geçerli bir tutar gerekli.")
        else:
            c.execute("INSERT INTO quotes(lead_id,customer_id,title,amount,note) VALUES(?,?,?,?,?)",
                      (lead_id, lead["customer_id"], title, amt, note.strip()[:500]))
            c.execute("INSERT INTO lead_notes(lead_id,author,note) VALUES(?,?,?)",
                      (lead_id, ROLE_LABELS[role(request)], f"Taslak teklif: {title} ({tl(amt)})"))
            c.commit()
            flash(request, "Taslak teklif kaydedildi. Müşteriye göndermek için yönetici onayı gerekir.")
    return RedirectResponse(f"/admin/talepler/{lead_id}", status_code=303)


@app.post("/admin/teklifler/{qid}/durum")
def quote_status(request: Request, qid: int, status: str = Form("")):
    if (r := need(request)):
        return r
    if status in QUOTE_STATUSES:
        if status == "gönderildi" and role(request) != "admin":
            flash(request, "Teklifi müşteriye göndermek (fiyat onayı) sadece yönetici tarafından yapılabilir.")
        else:
            with closing(db()) as c:
                qt = c.execute("SELECT * FROM quotes WHERE id=?", (qid,)).fetchone()
                if qt:
                    c.execute("UPDATE quotes SET status=? WHERE id=?", (status, qid))
                    if qt["lead_id"]:
                        c.execute("INSERT INTO lead_notes(lead_id,author,note) VALUES(?,?,?)",
                                  (qt["lead_id"], ROLE_LABELS[role(request)], f"Teklif durumu: {qt['status']} → {status}"))
                        if status == "gönderildi":
                            c.execute("UPDATE leads SET status='teklif verildi' WHERE id=? AND status IN ('yeni','arandı')", (qt["lead_id"],))
                    c.commit()
    return RedirectResponse("/admin/teklifler", status_code=303)


@app.post("/admin/teklifler/{qid}/proje")
def quote_to_project(request: Request, qid: int):
    if (r := need(request, admin_only=True)):
        return r
    with closing(db()) as c:
        qt = c.execute("SELECT * FROM quotes WHERE id=?", (qid,)).fetchone()
        if not qt or qt["status"] != "kabul edildi":
            flash(request, "Sadece 'kabul edildi' durumundaki teklif projeye çevrilebilir.")
            return RedirectResponse("/admin/teklifler", status_code=303)
        ex = c.execute("SELECT id FROM projects WHERE quote_id=?", (qid,)).fetchone()
        if ex:
            return RedirectResponse(f"/admin/projeler/{ex['id']}", status_code=303)
        div = "living"
        if qt["lead_id"]:
            lead = c.execute("SELECT division FROM leads WHERE id=?", (qt["lead_id"],)).fetchone()
            div = lead["division"] if lead else div
            c.execute("UPDATE leads SET status='kazanıldı' WHERE id=?", (qt["lead_id"],))
            c.execute("INSERT INTO lead_notes(lead_id,author,note) VALUES(?,?,?)",
                      (qt["lead_id"], ROLE_LABELS["admin"], "Teklif kabul edildi, proje açıldı."))
        pid = c.execute("INSERT INTO projects(customer_id,quote_id,name,division) VALUES(?,?,?,?)",
                        (qt["customer_id"], qid, qt["title"], div)).lastrowid
        c.commit()
    return RedirectResponse(f"/admin/projeler/{pid}", status_code=303)


# ----- projeler -----
@app.get("/admin/projeler")
def projects_admin(request: Request):
    if (r := need(request, admin_only=True)):
        return r
    sql = ("SELECT p.*, cu.name AS customer, "
           "COALESCE((SELECT SUM(amount) FROM transactions t WHERE t.project_id=p.id AND t.kind='gelir'),0) AS inc, "
           "COALESCE((SELECT SUM(amount) FROM transactions t WHERE t.project_id=p.id AND t.kind='gider'),0) AS exp, "
           "COALESCE((SELECT amount FROM quotes WHERE id=p.quote_id),0) AS quoted "
           "FROM projects p LEFT JOIN customers cu ON cu.id=p.customer_id ORDER BY p.id DESC")
    with closing(db()) as c:
        rows = [dict(x) for x in c.execute(sql)]
    return apage(request, "admin_projects.html", {"rows": rows})


@app.post("/admin/projeler/yeni")
def project_new(request: Request, name: str = Form(""), division: str = Form("living")):
    if (r := need(request, admin_only=True)):
        return r
    name = name.strip()[:120]
    if not name or division not in DIVISIONS:
        flash(request, "Proje adı gerekli.")
        return RedirectResponse("/admin/projeler", status_code=303)
    with closing(db()) as c:
        pid = c.execute("INSERT INTO projects(name,division) VALUES(?,?)", (name, division)).lastrowid
        c.commit()
    return RedirectResponse(f"/admin/projeler/{pid}", status_code=303)


@app.get("/admin/projeler/{pid}")
def project_detail(request: Request, pid: int):
    if (r := need(request, admin_only=True)):
        return r
    with closing(db()) as c:
        p = c.execute("SELECT p.*, cu.name AS customer, "
                      "COALESCE((SELECT amount FROM quotes WHERE id=p.quote_id),0) AS quoted "
                      "FROM projects p LEFT JOIN customers cu ON cu.id=p.customer_id WHERE p.id=?", (pid,)).fetchone()
        if not p:
            return RedirectResponse("/admin/projeler", status_code=303)
        tx = [dict(x) for x in c.execute("SELECT * FROM transactions WHERE project_id=? ORDER BY tx_date DESC, id DESC", (pid,))]
        inst = [dict(x) for x in c.execute("SELECT * FROM installments WHERE project_id=? ORDER BY due_date, id", (pid,))]
        items = quote_totals(c, p["quote_id"]) if p["quote_id"] else []
    inc = sum(x["amount"] for x in tx if x["kind"] == "gelir")
    exp = sum(x["amount"] for x in tx if x["kind"] == "gider")
    plan = {k: sum(i["cost_total"] for i in items if i["kind"] == k) for k in ITEM_KINDS}
    actual = {k: 0 for k in ITEM_KINDS}
    for x in tx:
        if x["kind"] == "gider":
            actual[x["category"] if x["category"] in ("malzeme", "işçilik") else "diğer"] += x["amount"]
    compare = [{"kind": k, "plan": plan[k], "actual": actual[k], "diff": actual[k] - plan[k]} for k in ITEM_KINDS]
    return apage(request, "project_detail.html", {
        "p": dict(p), "tx": tx, "inc": inc, "exp": exp, "p_statuses": PROJECT_STATUSES,
        "cats": TX_CATS, "today": today(), "inst": inst, "compare": compare,
        "plan_total": sum(plan.values()), "has_plan": bool(items) and sum(plan.values()) > 0,
        "paid": sum(i["amount"] for i in inst if i["paid_tx_id"]), "pending": sum(i["amount"] for i in inst if not i["paid_tx_id"])})


@app.post("/admin/projeler/{pid}/durum")
def project_status(request: Request, pid: int, status: str = Form(""), progress: str = Form("")):
    if (r := need(request, admin_only=True)):
        return r
    if status in PROJECT_STATUSES:
        pr = int(progress) if progress.isdigit() and 0 <= int(progress) <= 100 else None
        with closing(db()) as c:
            c.execute("UPDATE projects SET status=? WHERE id=?", (status, pid))
            if pr is not None:
                c.execute("UPDATE projects SET progress=? WHERE id=?", (pr, pid))
            c.commit()
    return RedirectResponse(f"/admin/projeler/{pid}", status_code=303)


# ----- finans -----
@app.get("/admin/finans")
def finance(request: Request, ay: str = ""):
    if (r := need(request, admin_only=True)):
        return r
    month = valid_month(ay)
    with closing(db()) as c:
        tx = [dict(x) for x in c.execute(
            "SELECT t.*, p.name AS project FROM transactions t LEFT JOIN projects p ON p.id=t.project_id "
            "WHERE substr(t.tx_date,1,7)=? ORDER BY t.tx_date DESC, t.id DESC", (month,))]
        projects = [dict(x) for x in c.execute("SELECT id,name FROM projects WHERE status<>'iptal' ORDER BY id DESC")]
    inc = sum(x["amount"] for x in tx if x["kind"] == "gelir")
    exp = sum(x["amount"] for x in tx if x["kind"] == "gider")
    by_cat = {}
    for x in tx:
        if x["kind"] == "gider":
            by_cat[x["category"]] = by_cat.get(x["category"], 0) + x["amount"]
    return apage(request, "finance.html", {
        "tx": tx, "month": month, "inc": inc, "exp": exp, "by_cat": sorted(by_cat.items(), key=lambda kv: -kv[1]),
        "cats": TX_CATS, "projects": projects, "channels": AD_CHANNELS, "today": today()})


@app.post("/admin/finans/yeni")
def tx_new(request: Request, kind: str = Form(""), category: str = Form(""), amount: str = Form(""),
           tx_date: str = Form(""), project_id: str = Form(""), channel: str = Form(""), note: str = Form("")):
    if (r := need(request, admin_only=True)):
        return r
    amt = parse_amount(amount)
    with closing(db()) as c:
        pid = int(project_id) if project_id.isdigit() and c.execute(
            "SELECT 1 FROM projects WHERE id=?", (int(project_id),)).fetchone() else None
        ch = channel if category == "reklam" and channel in AD_CHANNELS else ""
        back = f"/admin/projeler/{pid}" if pid else ("/admin/reklam" if ch else "/admin/finans")
        if kind not in ("gelir", "gider") or category not in TX_CATS or not amt:
            flash(request, "Tür, kategori ve geçerli bir tutar gerekli.")
            return RedirectResponse(back, status_code=303)
        c.execute("INSERT INTO transactions(project_id,kind,category,channel,amount,tx_date,note) VALUES(?,?,?,?,?,?,?)",
                  (pid, kind, category, ch, amt, valid_date(tx_date), note.strip()[:300]))
        c.commit()
    flash(request, "Kayıt eklendi.")
    return RedirectResponse(back, status_code=303)


@app.post("/admin/finans/{tid}/sil")
def tx_delete(request: Request, tid: int, back: str = Form("")):
    if (r := need(request, admin_only=True)):
        return r
    with closing(db()) as c:
        c.execute("DELETE FROM transactions WHERE id=?", (tid,))
        c.commit()
    return RedirectResponse(back_ok(back, "/admin/finans"), status_code=303)


# ----- reklam performansı (şimdilik elle girilen harcama; API entegrasyonu Aşama 7'de) -----
@app.get("/admin/reklam")
def ads(request: Request, ay: str = ""):
    if (r := need(request, admin_only=True)):
        return r
    month = valid_month(ay)
    rows = []
    with closing(db()) as c:
        for ch in AD_CHANNELS:
            spend = c.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE category='reklam' AND channel=? "
                              "AND substr(tx_date,1,7)=?", (ch, month)).fetchone()[0]
            n = c.execute("SELECT COUNT(*) FROM leads WHERE source=? AND substr(created,1,7)=?", (ch, month)).fetchone()[0]
            won = c.execute("SELECT COUNT(*) FROM leads WHERE source=? AND status='kazanıldı' AND substr(created,1,7)=?",
                            (ch, month)).fetchone()[0]
            rows.append({"channel": ch, "spend": spend, "leads": n, "won": won,
                         "cpl": spend // n if n else None, "cpa": spend // won if won else None})
        entries = [dict(x) for x in c.execute(
            "SELECT * FROM transactions WHERE category='reklam' AND substr(tx_date,1,7)=? ORDER BY tx_date DESC, id DESC", (month,))]
    return apage(request, "ads.html", {"rows": rows, "entries": entries, "month": month,
                                       "channels": AD_CHANNELS, "today": today()})


# ---------- BÜYÜME MOTORU (Aşama 7) ----------
def hashtags(*words):
    tags = []
    for w in words:
        s = slugify(w).replace("-", "")
        if s and s != "kategori":
            tags.append("#" + s)
    return " ".join(dict.fromkeys(tags))


def make_draft(kind, service, district):
    """Hazır şablon (yapay zekâ değil). Köşeli parantezleri kendi cümlenle doldur."""
    place = district or "Kocaeli ve İstanbul"
    tags = hashtags("kocaeli", "istanbul", service, district, "palasgroup")
    cta = f"Ücretsiz keşif için mesaj atın veya arayın: {os.getenv('PHONE', '')}".strip()
    texts = {
        "onceki-sonraki": f"{service} işimizi {place} bölgesinde tamamladık. Önce ve sonra farkı fotoğrafta.\n[Ne yapıldığını 1-2 cümleyle yaz]\n\n{cta}\n\n{tags}",
        "tanitim": f"{service} işlerinde {place} ve çevresinde hizmet veriyoruz. Temiz işçilik, net fiyat, zamanında teslim.\n\n{cta}\n\n{tags}",
        "video": f"Bugün {place}'de {service} çalışmasındayız. [Videoda ne gösterildiğini yaz]\n\n{cta}\n\n{tags}",
        "kesif": f"{service} düşünüyorsanız önce ücretsiz keşifle başlayalım. {place} bölgesine geliyoruz.\n\n{cta}\n\n{tags}",
    }
    return texts.get(kind, "")


def norm_key(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").translate(_TR).lower())


@app.get("/admin/buyume")
def growth(request: Request, ay: str = ""):
    if (r := need(request, admin_only=True)):
        return r
    month = valid_month(ay)
    with closing(db()) as c:
        leads_m = [dict(x) for x in c.execute(
            "SELECT id,source,status,district,utm_campaign FROM leads WHERE substr(created,1,7)=?", (month,))]
        quoted = {x[0] for x in c.execute("SELECT DISTINCT lead_id FROM quotes WHERE lead_id IS NOT NULL")}
        rev = {x[0]: x[1] for x in c.execute(
            "SELECT qt.lead_id, COALESCE(SUM(t.amount),0) FROM quotes qt "
            "JOIN projects p ON p.quote_id=qt.id JOIN transactions t ON t.project_id=p.id AND t.kind='gelir' "
            "WHERE qt.lead_id IS NOT NULL GROUP BY qt.lead_id")}
        spend = {x[0]: x[1] for x in c.execute(
            "SELECT channel, SUM(amount) FROM transactions WHERE category='reklam' AND channel<>'' "
            "AND substr(tx_date,1,7)=? GROUP BY channel", (month,))}
    by = {}
    blank = lambda s: {"source": s, "leads": 0, "quotes": 0, "won": 0, "revenue": 0}
    for l in leads_m:
        s = by.setdefault(l["source"], blank(l["source"]))
        s["leads"] += 1
        s["quotes"] += 1 if l["id"] in quoted else 0
        s["won"] += 1 if l["status"] == "kazanıldı" else 0
        s["revenue"] += rev.get(l["id"], 0)
    for ch in spend:
        by.setdefault(ch, blank(ch))
    rows = []
    for s in sorted(by.values(), key=lambda x: -x["leads"]):
        sp = spend.get(s["source"], 0)
        s.update(spend=sp, cpl=sp // s["leads"] if sp and s["leads"] else None,
                 cac=sp // s["won"] if sp and s["won"] else None,
                 roas=round(s["revenue"] / sp, 1) if sp and s["revenue"] else None)
        rows.append(s)
    total = len(leads_m)
    f_quotes = sum(s["quotes"] for s in rows)
    f_won = sum(s["won"] for s in rows)
    funnel = {"leads": total, "quotes": f_quotes, "won": f_won,
              "q_pct": round(100 * f_quotes / total) if total else 0,
              "w_pct": round(100 * f_won / total) if total else 0}
    dist, camp = {}, {}
    for l in leads_m:
        k = (l["district"] or "").strip().casefold() or "belirtilmemiş"
        d = dist.setdefault(k, {"name": (l["district"] or "").strip() or "Belirtilmemiş", "n": 0, "won": 0})
        d["n"] += 1
        d["won"] += 1 if l["status"] == "kazanıldı" else 0
        if l["utm_campaign"]:
            camp[l["utm_campaign"]] = camp.get(l["utm_campaign"], 0) + 1
    return apage(request, "growth.html", {
        "rows": rows, "funnel": funnel, "month": month,
        "districts": sorted(dist.values(), key=lambda x: -x["n"])[:10],
        "campaigns": sorted(camp.items(), key=lambda kv: -kv[1])[:10]})


# ----- potansiyel müşteriler (Pazar araştırması + müşteri bulma) -----
@app.get("/admin/potansiyel")
def prospects(request: Request, status: str = "", q: str = ""):
    if (r := need(request)):
        return r
    sql, params = "SELECT * FROM prospects WHERE 1=1", []
    if status in PROSPECT_STATUSES:
        sql += " AND status=?"; params.append(status)
    if q.strip():
        sql += " AND (company LIKE ? OR district LIKE ? OR sector LIKE ?)"; params += [f"%{q.strip()}%"] * 3
    with closing(db()) as c:
        rows = [dict(x) for x in c.execute(sql + " ORDER BY (next_contact='') , next_contact, id DESC LIMIT 300", params)]
    return apage(request, "prospects.html", {
        "rows": rows, "statuses": PROSPECT_STATUSES, "f_status": status, "q": q,
        "cats": categories(), "today": today(), "sectors": PROSPECT_SECTORS})


@app.post("/admin/potansiyel/yeni")
def prospect_new(request: Request, company: str = Form(""), sector: str = Form(""), district: str = Form(""),
                 phone: str = Form(""), website: str = Form(""), contact: str = Form(""),
                 info_source: str = Form(""), note: str = Form("")):
    if (r := need(request)):
        return r
    company = company.strip()[:150]
    if not company:
        flash(request, "Firma adı gerekli.")
    else:
        with closing(db()) as c:
            c.execute("INSERT INTO prospects(company,sector,district,phone,website,contact,info_source,note) VALUES(?,?,?,?,?,?,?,?)",
                      (company, sector.strip()[:60], district.strip()[:80], phone.strip()[:30], website.strip()[:150],
                       contact.strip()[:80], info_source.strip()[:150], note.strip()[:500]))
            c.commit()
        flash(request, "Potansiyel müşteri eklendi.")
    return RedirectResponse("/admin/potansiyel", status_code=303)


CSV_KEYS = {"firma": "company", "sirket": "company", "unvan": "company", "sektor": "sector",
            "ilce": "district", "bolge": "district", "semt": "district", "telefon": "phone", "tel": "phone",
            "web": "website", "website": "website", "site": "website", "not": "note", "kaynak": "info_source"}


@app.post("/admin/potansiyel/yukle")
async def prospect_import(request: Request, file: UploadFile = File(None)):
    if (r := need(request)):
        return r
    if file is None or not file.filename:
        flash(request, "Bir CSV dosyası seç.")
        return RedirectResponse("/admin/potansiyel", status_code=303)
    data = await file.read(512 * 1024 + 1)
    if len(data) > 512 * 1024:
        flash(request, "CSV dosyası 512 KB'tan büyük olamaz.")
        return RedirectResponse("/admin/potansiyel", status_code=303)
    text = data.decode("utf-8-sig", errors="replace")
    first = text.split("\n", 1)[0]
    delim = ";" if first.count(";") > first.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    added = skipped = 0
    with closing(db()) as c:
        existing = {(norm_key(x["company"]), re.sub(r"\D", "", x["phone"])[-10:]) for x in c.execute("SELECT company, phone FROM prospects")}
        for i, raw in enumerate(reader):
            if i >= 500:
                break
            row = {}
            for k, v in raw.items():
                key = CSV_KEYS.get(norm_key(k))
                if key and v:
                    row[key] = v.strip()
            company = row.get("company", "")[:150]
            ident = (norm_key(company), re.sub(r"\D", "", row.get("phone", ""))[-10:])
            if not company or ident in existing:
                skipped += 1
                continue
            existing.add(ident)
            c.execute("INSERT INTO prospects(company,sector,district,phone,website,info_source,note) VALUES(?,?,?,?,?,?,?)",
                      (company, row.get("sector", "")[:60], row.get("district", "")[:80], row.get("phone", "")[:30],
                       row.get("website", "")[:150], row.get("info_source", "")[:150] or "CSV içe aktarma", row.get("note", "")[:500]))
            added += 1
        c.commit()
    flash(request, f"{added} firma eklendi, {skipped} satır atlandı (boş ya da zaten kayıtlı).")
    return RedirectResponse("/admin/potansiyel", status_code=303)


@app.post("/admin/potansiyel/{pid}/durum")
def prospect_status(request: Request, pid: int, status: str = Form(""), next_contact: str = Form(""), note: str = Form("")):
    if (r := need(request)):
        return r
    nc = next_contact if re.fullmatch(r"\d{4}-\d{2}-\d{2}", next_contact or "") else ""
    if status in PROSPECT_STATUSES:
        with closing(db()) as c:
            row = c.execute("SELECT note FROM prospects WHERE id=?", (pid,)).fetchone()
            if row:
                newnote = row["note"]
                if note.strip():
                    newnote = (newnote + "\n" if newnote else "") + f"[{today()}] {note.strip()[:300]}"
                c.execute("UPDATE prospects SET status=?, next_contact=?, note=? WHERE id=?", (status, nc, newnote[:2000], pid))
                c.commit()
    return RedirectResponse("/admin/potansiyel", status_code=303)


@app.post("/admin/potansiyel/{pid}/talebe-cevir")
def prospect_to_lead(request: Request, pid: int, service: str = Form("")):
    if (r := need(request)):
        return r
    with closing(db()) as c:
        p = c.execute("SELECT * FROM prospects WHERE id=?", (pid,)).fetchone()
    if not p:
        return RedirectResponse("/admin/potansiyel", status_code=303)
    if len(re.sub(r"\D", "", p["phone"])) < 10:
        flash(request, "Talebe çevirmek için geçerli bir telefon numarası gerekli.")
        return RedirectResponse("/admin/potansiyel", status_code=303)
    lid = create_lead(p["company"], p["phone"], service.strip()[:100], p["district"],
                      ("Potansiyel müşteri listesinden. " + p["note"])[:1000], source="dış arama")
    with closing(db()) as c:
        c.execute("UPDATE prospects SET status='talebe çevrildi', lead_id=? WHERE id=?", (lid, pid))
        c.commit()
    return RedirectResponse(f"/admin/talepler/{lid}", status_code=303)


@app.post("/admin/potansiyel/{pid}/sil")
def prospect_delete(request: Request, pid: int):
    if (r := need(request, admin_only=True)):
        return r
    with closing(db()) as c:
        c.execute("DELETE FROM prospects WHERE id=?", (pid,))
        c.commit()
    return RedirectResponse("/admin/potansiyel", status_code=303)


# ----- içerik planı (sosyal medya) -----
@app.get("/admin/icerik-plani")
def content_plan(request: Request, kind: str = "", service: str = "", district: str = ""):
    if (r := need(request, admin_only=True)):
        return r
    draft = make_draft(kind, service, district.strip()) if kind in DRAFT_KINDS and service else ""
    with closing(db()) as c:
        posts = [dict(x) for x in c.execute("SELECT cp.*, m.url AS m_url, m.kind AS m_kind FROM content_posts cp LEFT JOIN media m ON m.id=cp.media_id "
            "ORDER BY (cp.status='paylaşıldı'), cp.post_date, cp.id")]
        ready = [dict(x) for x in c.execute(
            "SELECT p.id, p.name FROM projects p WHERE p.status='tamamlandı' AND "
            "NOT EXISTS (SELECT 1 FROM content_posts cp WHERE cp.title LIKE '%' || p.name || '%')")]
    return apage(request, "content.html", {
        "posts": posts, "ready": ready, "draft": draft, "f_kind": kind, "f_service": service, "f_district": district,
        "kinds": DRAFT_KINDS, "cats": categories(), "platforms": PLATFORMS, "post_statuses": POST_STATUSES, "today": today()})


@app.post("/admin/icerik-plani/yeni")
def content_new(request: Request, post_date: str = Form(""), platform: str = Form("instagram"), kind: str = Form(""),
                title: str = Form(""), caption: str = Form("")):
    if (r := need(request, admin_only=True)):
        return r
    title = title.strip()[:150]
    if not title:
        flash(request, "Gönderi için bir başlık yaz.")
    else:
        with closing(db()) as c:
            c.execute("INSERT INTO content_posts(post_date,platform,kind,title,caption) VALUES(?,?,?,?,?)",
                      (valid_date(post_date), platform if platform in PLATFORMS else "instagram",
                       DRAFT_KINDS.get(kind, kind)[:40], title, caption.strip()[:2000]))
            c.commit()
        flash(request, "Plana eklendi.")
    return RedirectResponse("/admin/icerik-plani", status_code=303)


@app.post("/admin/icerik-plani/{cid}/durum")
def content_status(request: Request, cid: int, status: str = Form(""), link: str = Form("")):
    if (r := need(request, admin_only=True)):
        return r
    if status in POST_STATUSES:
        link = link.strip()[:300] if link.strip().startswith(("http://", "https://")) else ""
        with closing(db()) as c:
            c.execute("UPDATE content_posts SET status=?, link=? WHERE id=?", (status, link, cid))
            c.commit()
    return RedirectResponse("/admin/icerik-plani", status_code=303)


@app.post("/admin/icerik-plani/{cid}/sil")
def content_delete(request: Request, cid: int):
    if (r := need(request, admin_only=True)):
        return r
    with closing(db()) as c:
        c.execute("DELETE FROM content_posts WHERE id=?", (cid,))
        c.commit()
    return RedirectResponse("/admin/icerik-plani", status_code=303)


# ---------- PROJE VE FİNANS (Aşama 8) ----------
def parse_qty(s):
    s = (s or "").strip().replace(" ", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        v = round(float(s), 3)
    except ValueError:
        return None
    return v if 0 < v < 10**7 else None


def parse_cost(s):
    """Boşsa 0 (maliyet bilinmiyor), geçerli sayıysa kuruş."""
    return 0 if not (s or "").strip() else parse_amount(s)


def line_total(qty, unit_price):
    return int(round(qty * unit_price))


def csv_safe(v):
    v = str(v if v is not None else "")
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def quote_totals(c, qid):
    items = [dict(x) for x in c.execute("SELECT * FROM quote_items WHERE quote_id=? ORDER BY id", (qid,))]
    for it in items:
        it["total"] = line_total(it["qty"], it["unit_price"])
        it["cost_total"] = line_total(it["qty"], it["unit_cost"])
    return items


def recalc_quote(c, qid):
    items = quote_totals(c, qid)
    if not items:
        return
    vat = c.execute("SELECT vat_rate FROM quotes WHERE id=?", (qid,)).fetchone()["vat_rate"]
    sub = sum(i["total"] for i in items)
    c.execute("UPDATE quotes SET amount=? WHERE id=?", (sub + round(sub * vat / 100), qid))


@app.get("/admin/teklifler/{qid}")
def quote_detail(request: Request, qid: int):
    if (r := need(request)):
        return r
    with closing(db()) as c:
        qt = c.execute("SELECT qt.*, cu.name AS customer FROM quotes qt LEFT JOIN customers cu ON cu.id=qt.customer_id "
                       "WHERE qt.id=?", (qid,)).fetchone()
        if not qt:
            return RedirectResponse("/admin/teklifler", status_code=303)
        items = quote_totals(c, qid)
        proj = c.execute("SELECT id FROM projects WHERE quote_id=?", (qid,)).fetchone()
    sub = sum(i["total"] for i in items)
    vat_amt = round(sub * qt["vat_rate"] / 100)
    est_cost = sum(i["cost_total"] for i in items)
    return apage(request, "quote_detail.html", {
        "q": dict(qt), "items": items, "sub": sub, "vat_amt": vat_amt, "est_cost": est_cost,
        "margin": round(100 * (sub - est_cost) / sub) if sub and est_cost else None,
        "editable": qt["status"] == "taslak", "kinds": ITEM_KINDS, "project_id": proj["id"] if proj else None})


@app.post("/admin/teklifler/{qid}/kalem")
def quote_item_add(request: Request, qid: int, kind: str = Form("malzeme"), description: str = Form(""),
                   qty: str = Form("1"), unit: str = Form("adet"), unit_price: str = Form(""), unit_cost: str = Form("")):
    if (r := need(request)):
        return r
    price, q = parse_amount(unit_price), parse_qty(qty)
    cost = parse_cost(unit_cost) if role(request) == "admin" else 0
    with closing(db()) as c:
        qt = c.execute("SELECT status FROM quotes WHERE id=?", (qid,)).fetchone()
        if not qt:
            return RedirectResponse("/admin/teklifler", status_code=303)
        if qt["status"] != "taslak":
            flash(request, "Gönderilmiş teklifin kalemleri değiştirilemez.")
        elif not description.strip() or not price or not q or cost is None or kind not in ITEM_KINDS:
            flash(request, "Açıklama, miktar ve geçerli bir birim fiyat gerekli.")
        else:
            c.execute("INSERT INTO quote_items(quote_id,kind,description,qty,unit,unit_price,unit_cost) VALUES(?,?,?,?,?,?,?)",
                      (qid, kind, description.strip()[:200], q, unit.strip()[:20] or "adet", price, cost))
            recalc_quote(c, qid)
            c.commit()
    return RedirectResponse(f"/admin/teklifler/{qid}", status_code=303)


@app.post("/admin/teklifler/{qid}/kalem/{iid}/sil")
def quote_item_delete(request: Request, qid: int, iid: int):
    if (r := need(request)):
        return r
    with closing(db()) as c:
        qt = c.execute("SELECT status FROM quotes WHERE id=?", (qid,)).fetchone()
        if qt and qt["status"] == "taslak":
            c.execute("DELETE FROM quote_items WHERE id=? AND quote_id=?", (iid, qid))
            recalc_quote(c, qid)
            c.commit()
        else:
            flash(request, "Gönderilmiş teklifin kalemleri değiştirilemez.")
    return RedirectResponse(f"/admin/teklifler/{qid}", status_code=303)


@app.post("/admin/teklifler/{qid}/kdv")
def quote_vat(request: Request, qid: int, vat_rate: str = Form("0")):
    if (r := need(request)):
        return r
    if vat_rate.isdigit() and 0 <= int(vat_rate) <= 30:
        with closing(db()) as c:
            qt = c.execute("SELECT status FROM quotes WHERE id=?", (qid,)).fetchone()
            if qt and qt["status"] == "taslak":
                c.execute("UPDATE quotes SET vat_rate=? WHERE id=?", (int(vat_rate), qid))
                recalc_quote(c, qid)
                c.commit()
    return RedirectResponse(f"/admin/teklifler/{qid}", status_code=303)


@app.get("/admin/teklifler/{qid}/yazdir")
def quote_print(request: Request, qid: int):
    if (r := need(request)):
        return r
    with closing(db()) as c:
        qt = c.execute("SELECT qt.*, cu.name AS customer, cu.phone AS cphone FROM quotes qt "
                       "LEFT JOIN customers cu ON cu.id=qt.customer_id WHERE qt.id=?", (qid,)).fetchone()
        if not qt:
            return RedirectResponse("/admin/teklifler", status_code=303)
        if qt["status"] == "taslak" and role(request) != "admin":
            flash(request, "Taslak teklifi yazdırmak için yönetici onayı gerekir.")
            return RedirectResponse(f"/admin/teklifler/{qid}", status_code=303)
        items = quote_totals(c, qid)
    sub = sum(i["total"] for i in items)
    return page(request, "quote_print.html", {
        "q": dict(qt), "items": items, "sub": sub, "vat_amt": round(sub * qt["vat_rate"] / 100), "today": today()})


# ----- ödeme planı / tahsilat -----
@app.post("/admin/projeler/{pid}/taksit")
def installment_add(request: Request, pid: int, title: str = Form(""), due_date: str = Form(""), amount: str = Form(""),
                    count: str = Form(""), first_due: str = Form("")):
    if (r := need(request, admin_only=True)):
        return r
    with closing(db()) as c:
        proj = c.execute("SELECT p.*, COALESCE((SELECT amount FROM quotes WHERE id=p.quote_id),0) AS quoted "
                         "FROM projects p WHERE p.id=?", (pid,)).fetchone()
        if not proj:
            return RedirectResponse("/admin/projeler", status_code=303)
        if count.strip():  # teklif tutarını eşit taksitlere böl
            n = int(count) if count.isdigit() and 1 <= int(count) <= 24 else 0
            if not n or not proj["quoted"] or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", first_due or ""):
                flash(request, "Taksit sayısı (1-24), ilk vade tarihi ve tutarlı bir teklif gerekli.")
            else:
                y, mo, d = (int(x) for x in first_due.split("-"))
                base = proj["quoted"] // n
                for i in range(n):
                    mm = (mo - 1 + i) % 12 + 1
                    yy = y + (mo - 1 + i) // 12
                    dd = min(d, 28)
                    amt = base + (proj["quoted"] - base * n if i == n - 1 else 0)
                    c.execute("INSERT INTO installments(project_id,title,due_date,amount) VALUES(?,?,?,?)",
                              (pid, f"{i + 1}. taksit", f"{yy:04d}-{mm:02d}-{dd:02d}", amt))
                c.commit()
        else:
            amt = parse_amount(amount)
            if not title.strip() or not amt or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due_date or ""):
                flash(request, "Başlık, vade tarihi ve geçerli bir tutar gerekli.")
            else:
                c.execute("INSERT INTO installments(project_id,title,due_date,amount) VALUES(?,?,?,?)",
                          (pid, title.strip()[:100], due_date, amt))
                c.commit()
    return RedirectResponse(f"/admin/projeler/{pid}", status_code=303)


@app.post("/admin/taksit/{iid}/ode")
def installment_pay(request: Request, iid: int):
    if (r := need(request, admin_only=True)):
        return r
    with closing(db()) as c:
        it = c.execute("SELECT * FROM installments WHERE id=?", (iid,)).fetchone()
        if it and not it["paid_tx_id"]:
            tid = c.execute("INSERT INTO transactions(project_id,kind,category,amount,tx_date,note) VALUES(?,?,?,?,?,?)",
                            (it["project_id"], "gelir", "tahsilat", it["amount"], today(), it["title"])).lastrowid
            c.execute("UPDATE installments SET paid_tx_id=?, paid_date=? WHERE id=?", (tid, today(), iid))
            c.commit()
        pid = it["project_id"] if it else 0
    return RedirectResponse(f"/admin/projeler/{pid}" if pid else "/admin/tahsilat", status_code=303)


@app.post("/admin/taksit/{iid}/sil")
def installment_delete(request: Request, iid: int):
    if (r := need(request, admin_only=True)):
        return r
    with closing(db()) as c:
        it = c.execute("SELECT * FROM installments WHERE id=?", (iid,)).fetchone()
        if it and not it["paid_tx_id"]:
            c.execute("DELETE FROM installments WHERE id=?", (iid,))
            c.commit()
        else:
            flash(request, "Tahsil edilmiş taksit silinemez. Gerekirse finans kaydını silin.")
        pid = it["project_id"] if it else 0
    return RedirectResponse(f"/admin/projeler/{pid}" if pid else "/admin/tahsilat", status_code=303)


@app.get("/admin/tahsilat")
def collections(request: Request):
    if (r := need(request, admin_only=True)):
        return r
    t = today()
    with closing(db()) as c:
        rows = [dict(x) for x in c.execute(
            "SELECT i.*, p.name AS project, cu.name AS customer FROM installments i JOIN projects p ON p.id=i.project_id "
            "LEFT JOIN customers cu ON cu.id=p.customer_id WHERE i.paid_tx_id IS NULL ORDER BY i.due_date, i.id")]
    over = [x for x in rows if x["due_date"] < t]
    return apage(request, "collections.html", {
        "rows": rows, "today": t, "total": sum(x["amount"] for x in rows),
        "over_total": sum(x["amount"] for x in over), "over_n": len(over)})


# ----- yönetim raporları -----
@app.get("/admin/raporlar")
def reports(request: Request, yil: str = ""):
    if (r := need(request, admin_only=True)):
        return r
    year = yil if re.fullmatch(r"\d{4}", yil or "") else today()[:4]
    t = today()
    with closing(db()) as c:
        monthly = {f"{year}-{m:02d}": {"inc": 0, "exp": 0} for m in range(1, 13)}
        for m, kind, s in c.execute("SELECT substr(tx_date,1,7), kind, SUM(amount) FROM transactions "
                                    "WHERE substr(tx_date,1,4)=? GROUP BY 1,2", (year,)):
            monthly[m]["inc" if kind == "gelir" else "exp"] = s
        cats = [dict(x) for x in c.execute(
            "SELECT category, SUM(amount) AS s FROM transactions WHERE kind='gider' AND substr(tx_date,1,4)=? "
            "GROUP BY category ORDER BY s DESC", (year,))]
        div = {k: {"name": v, "inc": 0, "exp": 0} for k, v in DIVISIONS.items()}
        div["none"] = {"name": "Projesiz (genel)", "inc": 0, "exp": 0}
        for d, kind, s in c.execute("SELECT p.division, t.kind, SUM(t.amount) FROM transactions t "
                                    "LEFT JOIN projects p ON p.id=t.project_id WHERE substr(t.tx_date,1,4)=? GROUP BY 1,2", (year,)):
            div[d if d in div else "none"]["inc" if kind == "gelir" else "exp"] += s
        projs = [dict(x) for x in c.execute(
            "SELECT p.id, p.name, p.status, p.division, "
            "COALESCE((SELECT amount FROM quotes WHERE id=p.quote_id),0) AS quoted, "
            "COALESCE((SELECT SUM(amount) FROM transactions t WHERE t.project_id=p.id AND t.kind='gelir'),0) AS inc, "
            "COALESCE((SELECT SUM(amount) FROM transactions t WHERE t.project_id=p.id AND t.kind='gider'),0) AS exp, "
            "COALESCE((SELECT SUM(amount) FROM installments i WHERE i.project_id=p.id AND i.paid_tx_id IS NULL),0) AS pending "
            "FROM projects p ORDER BY p.id DESC")]
        overdue = c.execute("SELECT COUNT(*), COALESCE(SUM(amount),0) FROM installments WHERE paid_tx_id IS NULL AND due_date<?", (t,)).fetchone()
    tot_inc = sum(m["inc"] for m in monthly.values())
    tot_exp = sum(m["exp"] for m in monthly.values())
    for p_ in projs:
        p_["profit"] = p_["inc"] - p_["exp"]
        p_["margin"] = round(100 * p_["profit"] / p_["inc"]) if p_["inc"] else None
    return apage(request, "reports.html", {
        "year": year, "monthly": monthly, "tot_inc": tot_inc, "tot_exp": tot_exp, "cats": cats,
        "div": list(div.values()), "projs": projs, "over_n": overdue[0], "over_sum": overdue[1]})


@app.get("/admin/raporlar/hareketler.csv")
def reports_csv(request: Request, yil: str = ""):
    if (r := need(request, admin_only=True)):
        return r
    year = yil if re.fullmatch(r"\d{4}", yil or "") else today()[:4]
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(["Tarih", "Tür", "Kategori", "Kanal", "Proje", "Tutar (TL)", "Not"])
    with closing(db()) as c:
        for x in c.execute("SELECT t.*, p.name AS project FROM transactions t LEFT JOIN projects p ON p.id=t.project_id "
                           "WHERE substr(t.tx_date,1,4)=? ORDER BY t.tx_date, t.id", (year,)):
            w.writerow([x["tx_date"], x["kind"], csv_safe(x["category"]), csv_safe(x["channel"]), csv_safe(x["project"] or ""),
                        f"{x['amount'] / 100:.2f}".replace(".", ","), csv_safe(x["note"])])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="palas-hareketler-{year}.csv"'})


# ---------- GÜVENLİK, YEDEK, SAĞLIK (Aşama 9) ----------
log = logging.getLogger("palas")
PROD = os.getenv("HTTPS_ONLY") == "1"
TRUST_PROXY = os.getenv("TRUST_PROXY") == "1"


# .env.production.example içindeki örnek metinler uzun olduğu için uzunluk kontrolünden geçerdi; yer tutucu olarak yakalanır.
_YER_TUTUCU = re.compile(r"(buraya|EN-AZ-10|BASKA-UZUN|token_hex|değiştir|degistir|ornek-sifre|örnek)", re.I)


def check_config(prod=None, admin_pw=None, staff_pw=None, secret=None):
    """Canlıda zayıf ayarla açılmayı reddeder, yerelde sadece uyarır."""
    prod = PROD if prod is None else prod
    admin_pw = ADMIN_PASSWORD if admin_pw is None else admin_pw
    staff_pw = STAFF_PASSWORD if staff_pw is None else staff_pw
    secret = os.getenv("SECRET_KEY", "") if secret is None else secret
    problems = []
    if len(secret) < 32 or _YER_TUTUCU.search(secret):
        problems.append("SECRET_KEY en az 32 karakter olmalı ve örnek metin olmamalı.")
    if len(admin_pw) < 10 or _YER_TUTUCU.search(admin_pw):
        problems.append("ADMIN_PASSWORD en az 10 karakter olmalı ve örnek metin olmamalı.")
    if staff_pw and (len(staff_pw) < 10 or _YER_TUTUCU.search(staff_pw)):
        problems.append("STAFF_PASSWORD en az 10 karakter olmalı ve örnek metin olmamalı.")
    if staff_pw and staff_pw == admin_pw:
        problems.append("STAFF_PASSWORD ile ADMIN_PASSWORD aynı olamaz.")
    if prod and problems:
        raise RuntimeError("Güvenli olmayan ayar, uygulama başlatılmadı: " + " ".join(problems))
    for p in problems:
        log.warning("Uyarı (yerelde sorun değil, canlıda hata verir): %s", p)
    return problems


def client_ip(request):
    if TRUST_PROXY:
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd:
            return fwd.split(",")[0].strip()[:45]
    return request.client.host if request.client else "?"


def origin_ok(headers):
    """Başka siteden gelen POST isteklerini reddeder (CSRF'e ek koruma)."""
    origin = headers.get("origin") or headers.get("referer")
    if not origin:
        return True
    netloc = urlparse(origin).netloc
    return netloc in (headers.get("host", ""), headers.get("x-forwarded-host", "")) and netloc != ""


SEC_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "SAMEORIGIN",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


@app.middleware("http")
async def security_layer(request, call_next):
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and not origin_ok(request.headers):
        return PlainTextResponse("İstek reddedildi (kaynak doğrulanamadı).", status_code=403)
    resp = await call_next(request)
    for k, v in SEC_HEADERS.items():
        resp.headers.setdefault(k, v)
    if PROD:
        resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    if request.url.path.startswith("/admin"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.exception_handler(404)
async def not_found(request, exc):
    return page(request, "not_found.html", {}, status_code=404)


@app.get("/saglik")
def health():
    try:
        with closing(db()) as c:
            c.execute("SELECT 1").fetchone()
    except Exception:
        log.exception("saglik kontrolu basarisiz")
        return PlainTextResponse("db-hata", status_code=503)
    return PlainTextResponse("ok")


def make_backup_zip():
    """Veritabanının tutarlı kopyası + yüklenen görseller, tek zip."""
    buf = io.BytesIO()
    with tempfile.TemporaryDirectory() as tmp:
        snap = os.path.join(tmp, "palas.db")
        src = sqlite3.connect(DB_PATH)
        dst = sqlite3.connect(snap)
        with dst:
            src.backup(dst)
        src.close()
        dst.close()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(snap, "palas.db")
            for f in sorted(UPLOADS.glob("*")):
                if f.is_file() and f.name != ".gitkeep":
                    z.write(f, f"uploads/{f.name}")
            for f in sorted(ATTACH_DIR.glob("*")):       # müşterilerin forma eklediği dosyalar
                z.write(f, f"talep_dosyalari/{f.name}")
            for f in sorted(gallery.GALLERY.rglob("*")):   # kalıcı galeri + manifest
                if f.is_file():
                    z.write(f, "gallery/" + f.relative_to(gallery.GALLERY).as_posix())
    return buf.getvalue()


@app.get("/admin/yedek")
def backup_page(request: Request):
    if (r := need(request, admin_only=True)):
        return r
    n = len([f for f in UPLOADS.glob("*") if f.is_file() and f.name != ".gitkeep"]) if UPLOADS.exists() else 0
    return apage(request, "backup.html", {"n_uploads": n, "db_path": DB_PATH})


@app.post("/admin/yedek/indir")
def backup_download(request: Request):
    if (r := need(request, admin_only=True)):
        return r
    data = make_backup_zip()
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="palas-yedek-{today()}.zip"'})


# ----- site medyasından paylaşım taslağı -----
@app.post("/admin/medya/{mid}/taslak")
def media_to_draft(request: Request, mid: int):
    if (r := need(request, admin_only=True)):
        return r
    with closing(db()) as c:
        pid = create_draft_from_media(c, mid)
        c.commit()
    if pid:
        flash(request, "Paylaşım taslağı içerik planına eklendi. Metni kontrol edip düzenle.")
    return RedirectResponse("/admin/icerik-plani" if pid else "/admin", status_code=303)


# ---------- AI CORE: AJANLAR, ONAY KUYRUĞU, İŞLEM KAYDI (Aşama 6) ----------
# KURAL: Ajanlar sadece ÖNERİ üretir. Para harcamaz, mesaj göndermez, paylaşım yapmaz, fiyat vermez.
# Dış etkisi olan işleri (MANUAL_KINDS) yönetici kendisi yapar ve "Yaptım" der.
AGENTS = {
    "icerik": ("İçerik Ajanı", "Yüklenen fotoğraf ve videolardan paylaşım taslağı hazırlar."),
    "yayin": ("Yayın Ajanı", "Paylaşım günü gelen hazır gönderileri hatırlatır (paylaşımı sen yaparsın)."),
    "reklam": ("Reklam Ajanı", "Reklam verisini okur, öneri ve reklam taslağı çıkarır. Para harcamaz, kampanya başlatmaz."),
    "cevap": ("Cevap Ajanı", "Cevap bekleyen yeni taleplere geri dönüş mesajı taslağı hazırlar. Mesaj göndermez."),
    "satis": ("Satış Ajanı", "Yanıtsız kalan teklifler için takip önerisi hazırlar. Fiyat veya indirim sözü vermez."),
    "finans": ("Finans Ajanı", "Vadesi geçen tahsilatlar için hatırlatma taslağı hazırlar."),
    "analiz": ("Analiz Ajanı", "Haftalık özet raporu çıkarır."),
}
MANUAL_KINDS = {"geri_donus", "takip", "tahsilat", "reklam_oneri", "bugun_paylas"}
try:
    AD_DAILY_CAP_TL = max(0, int(os.getenv("AD_DAILY_CAP_TL", "0") or 0))
except ValueError:
    AD_DAILY_CAP_TL = 0


def ai_clean(s, n=60):
    """Müşteriden gelen metni ajan çıktısına koymadan önce temizler (kontrol karakteri, < >)."""
    return re.sub(r"[\x00-\x1f\x7f<>]", "", s or "").strip()[:n]


# ----- isteğe bağlı dil modeli (ücretsiz seçenekler). Kapalıysa ajanlar şablonla çalışır. -----
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "").strip().lower()      # "gemini" veya "ollama" veya boş
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "").strip()
OLLAMA_URL = (os.getenv("OLLAMA_URL") or "http://127.0.0.1:11434").strip().rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "").strip()
try:
    LLM_DAILY_CAP = max(0, int(os.getenv("LLM_DAILY_CAP", "30") or 30))
except ValueError:
    LLM_DAILY_CAP = 30
MODEL_RE = re.compile(r"^[A-Za-z0-9._:-]{2,80}$")
# Telefon, e-posta ve bağlantı benzeri içerik dil modeline ASLA gitmez (ücretsiz katmanlarda veri incelenebilir).
PII_RE = re.compile(r"(\d{3}[\s\-]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2}|[\w.+-]+@[\w-]+\.\w+|https?://)", re.I)
LLM_SYSTEM = ("Sen PALAS GROUP için kısa Türkçe pazarlama metni yazarsın. Müşteri yorumu, referans, fiyat, indirim, "
              "tarih sözü veya başarı iddiası UYDURMA. Abartma, profesyonel ve sade yaz. En fazla 100 kelime.")


def llm_ready():
    if LLM_PROVIDER == "gemini":
        return bool(GEMINI_API_KEY) and bool(MODEL_RE.match(GEMINI_MODEL))
    if LLM_PROVIDER == "ollama":
        return OLLAMA_URL.startswith(("http://", "https://")) and bool(MODEL_RE.match(OLLAMA_MODEL))
    return False


def _post_json(url, body, headers, timeout=25):
    import urllib.request
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _llm_http(system, prompt):
    if LLM_PROVIDER == "gemini":
        data = _post_json(f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent",
                          {"systemInstruction": {"parts": [{"text": system}]},
                           "contents": [{"role": "user", "parts": [{"text": prompt}]}]},
                          {"Content-Type": "application/json", "x-goog-api-key": GEMINI_API_KEY})
        return data["candidates"][0]["content"]["parts"][0]["text"]
    data = _post_json(f"{OLLAMA_URL}/api/generate",
                      {"model": OLLAMA_MODEL, "system": system, "prompt": prompt, "stream": False},
                      {"Content-Type": "application/json"}, timeout=120)
    return data["response"]


def llm_text(c, purpose, prompt):
    """Kişisel veri içermeyen kısa metin üretir. Kapalı, limit dolu, hata veya şüpheli içerikte None döner."""
    if not llm_ready():
        return None
    if PII_RE.search(prompt):
        ai_log(c, "koordinatör", "llm engellendi", f"{purpose}: kişisel veri benzeri içerik")
        return None
    used = c.execute("SELECT COUNT(*) FROM ai_log WHERE action='llm çağrısı' AND substr(created,1,10)=date('now')").fetchone()[0]
    if used >= LLM_DAILY_CAP:
        return None
    ai_log(c, "koordinatör", "llm çağrısı", f"{purpose} ({LLM_PROVIDER})")
    try:
        out = (_llm_http(LLM_SYSTEM, prompt) or "").strip()[:1500]
    except Exception as e:  # ağ, kota, anahtar hatası: şablona düşülür
        ai_log(c, "koordinatör", "llm hatası", f"{purpose}: {type(e).__name__}")
        return None
    return out or None


def wa_link(phone, text):
    d = re.sub(r"\D", "", phone or "")
    if d.startswith("90") and len(d) == 12:
        pass
    elif d.startswith("0") and len(d) == 11:
        d = "90" + d[1:]
    elif len(d) == 10:
        d = "90" + d
    else:
        return ""
    return f"https://wa.me/{d}?text={url_quote(text)}"


def ai_log(c, agent, action, detail=""):
    c.execute("INSERT INTO ai_log(agent,action,detail) VALUES(?,?,?)", (agent, action, (detail or "")[:300]))


def ai_task(c, agent, kind, title, payload, risk, dedupe):
    cur = c.execute("INSERT OR IGNORE INTO ai_tasks(agent,kind,title,payload,risk,dedupe) VALUES(?,?,?,?,?,?)",
                    (agent, kind, title[:200], json.dumps(payload, ensure_ascii=False), risk, dedupe))
    if cur.rowcount:
        ai_log(c, agent, "öneri oluşturdu", title)
        return 1
    return 0


def iso_week():
    y, w, _ = date.today().isocalendar()
    return f"{y}-W{w:02d}"


def ad_draft(name, division):
    cap = (f"Günlük bütçe üst sınırı: {AD_DAILY_CAP_TL} ₺. Bunun üstüne çıkmayın." if AD_DAILY_CAP_TL else
           "Günlük bütçe üst sınırı tanımlı değil. Önce .env içinde AD_DAILY_CAP_TL belirleyin. O zamana kadar bütçe önerilmez.")
    aud = ("Hedef kitle: evini yenilemek isteyen ev ve villa sahipleri." if division == "living"
           else "Hedef kitle: fabrika, depo ve OSB firmalarının yöneticileri.")
    return (f"Kampanya taslağı (reklamı DURDURULMUŞ kurun, başlatmayı siz yapın)\n"
            f"Amaç: Potansiyel müşteri veya WhatsApp mesajı\nBölge: İstanbul Anadolu Yakası, Kocaeli\n{aud}\n"
            f"Görsel: '{name}' işinin gerçek fotoğrafı (sadece gerçekten yaptığınız iş)\n"
            f"Başlık önerileri: 1) {name}: önce ve sonra  2) Ücretsiz keşif, net fiyat  3) Kocaeli ve İstanbul'da hizmet\n"
            f"Metin: {name} işimizi tamamladık. Ücretsiz keşif için mesaj atın.\n{cap}\n"
            f"Uyarı: Müşteri yorumu, referans veya sonuç uydurmayın.")


def run_icerik(c):
    n = 0
    for r in c.execute("SELECT m.id, m.title, c.name AS cat FROM media m JOIN categories c ON c.id=m.category_id "
                       "WHERE NOT EXISTS (SELECT 1 FROM content_posts cp WHERE cp.media_id=m.id) ORDER BY m.id DESC LIMIT 5").fetchall():
        ai = llm_text(c, "içerik", f"Hizmet: {r['cat']}. Bölge: Kocaeli ve İstanbul. Bu hizmeti tanıtan 2-3 cümlelik "
                                   "bir Instagram gönderi metni yaz. Hashtag ve telefon yazma.")
        payload = {"media_id": r["id"]}
        if ai:
            payload.update(ai_text=ai, text="Yapay zekâ metin önerisi (kontrol edip onayla):\n" + ai)
        n += ai_task(c, "icerik", "yazi_taslagi", f"Paylaşım taslağı hazırla: {ai_clean(r['title'] or r['cat'], 80)}",
                     payload, "düşük", f"media:{r['id']}")
    return n


def run_yayin(c):
    n, t = 0, today()
    for r in c.execute("SELECT id, title FROM content_posts WHERE status='hazır' AND post_date<=?", (t,)).fetchall():
        n += ai_task(c, "yayin", "bugun_paylas", f"Paylaşım günü geldi: {ai_clean(r['title'], 80)}",
                     {"post_id": r["id"], "text": "Gönderiyi kendin paylaş. Sonra içerik planında 'paylaşıldı' yapıp bağlantıyı yaz."},
                     "orta", f"post:{r['id']}:{t}")
    return n


def run_reklam(c):
    n, mon = 0, today()[:7]
    for ch in AD_CHANNELS:
        sp = c.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE category='reklam' AND channel=? AND substr(tx_date,1,7)=?", (ch, mon)).fetchone()[0]
        got = c.execute("SELECT COUNT(*) FROM leads WHERE source=? AND substr(created,1,7)=?", (ch, mon)).fetchone()[0]
        if sp and not got:
            n += ai_task(c, "reklam", "reklam_oneri", f"{ch}: bu ay harcama var, talep yok",
                         {"text": f"{ch} kanalına bu ay {tl(sp)} harcandı ama bu kaynaktan talep kaydedilmedi. Hedeflemeyi ve reklam linklerindeki "
                                  "utm_source etiketini kontrol edin. Düzelmezse harcamayı azaltmayı düşünün. Bütçeyi sistem değiştirmez, karar sizindir."},
                         "yüksek", f"adzero:{ch}:{mon}")
    for p in c.execute("SELECT id, name, division FROM projects WHERE status='tamamlandı' ORDER BY id DESC LIMIT 3").fetchall():
        n += ai_task(c, "reklam", "reklam_oneri", f"Reklam taslağı: {ai_clean(p['name'], 80)}",
                     {"text": ad_draft(ai_clean(p["name"], 80), p["division"])}, "yüksek", f"adproj:{p['id']}")
    return n


def run_cevap(c):
    n = 0
    for l in c.execute("SELECT id, name, phone, service FROM leads WHERE status='yeni' AND created < datetime('now','-2 hours') "
                       "ORDER BY id LIMIT 10").fetchall():
        name, svc = ai_clean(l["name"]), ai_clean(l["service"])
        text = (f"Merhaba {name}, PALAS GROUP'tan yazıyorum. {svc + ' ' if svc else ''}talebiniz için teşekkür ederiz. "
                "Ücretsiz keşif için size uygun gün ve saat nedir?")
        n += ai_task(c, "cevap", "geri_donus", f"Geri dönüş: {name}",
                     {"lead_id": l["id"], "text": text, "wa": wa_link(l["phone"], text)}, "orta", f"lead:{l['id']}")
    return n


def run_satis(c):
    n = 0
    for q in c.execute("SELECT qt.id, qt.lead_id, qt.title, l.name FROM quotes qt JOIN leads l ON l.id=qt.lead_id "
                       "WHERE qt.status='gönderildi' AND qt.created < datetime('now','-5 day') LIMIT 10").fetchall():
        n += ai_task(c, "satis", "takip", f"Teklif takibi: {ai_clean(q['name'])} ({ai_clean(q['title'], 60)})",
                     {"lead_id": q["lead_id"], "text": "Teklif 5 günden uzun süredir yanıtsız. Arayıp teklifin anlaşılıp anlaşılmadığını ve "
                      "ek bilgi ihtiyacını sorun. Yeni fiyat veya indirim sözü vermeyin, bunlar yönetici onayı ister."},
                     "orta", f"q:{q['id']}:{iso_week()}")
    return n


def run_finans(c):
    n = 0
    for i in c.execute("SELECT i.id, i.title, i.due_date, i.amount, p.name AS project, cu.name AS customer, cu.phone "
                       "FROM installments i JOIN projects p ON p.id=i.project_id LEFT JOIN customers cu ON cu.id=p.customer_id "
                       "WHERE i.paid_tx_id IS NULL AND i.due_date<? ORDER BY i.due_date LIMIT 10", (today(),)).fetchall():
        who = ai_clean(i["customer"]) or "Merhaba"
        text = (f"Merhaba {who}, {ai_clean(i['project'], 80)} işinin {ai_clean(i['title'], 40)} ödemesinin ({tl(i['amount'])}) "
                f"vadesi {i['due_date']} tarihinde dolmuştur. Bilgilerinize sunarız.")
        n += ai_task(c, "finans", "tahsilat", f"Tahsilat hatırlatma: {ai_clean(i['project'], 60)}",
                     {"text": text, "wa": wa_link(i["phone"] or "", text)}, "orta", f"inst:{i['id']}:{iso_week()}")
    return n


def run_analiz(c):
    def cnt(a, b):
        return c.execute("SELECT COUNT(*) FROM leads WHERE created >= datetime('now',?) AND created < datetime('now',?)", (a, b)).fetchone()[0]
    now7, prev7 = cnt("-7 day", "+1 day"), cnt("-14 day", "-7 day")
    top = c.execute("SELECT source, COUNT(*) n FROM leads WHERE created >= datetime('now','-7 day') GROUP BY source ORDER BY n DESC LIMIT 1").fetchone()
    q7 = c.execute("SELECT COUNT(*) FROM quotes WHERE created >= datetime('now','-7 day')").fetchone()[0]
    text = (f"Son 7 günde {now7} talep geldi (önceki 7 gün: {prev7}). "
            f"En çok talep getiren kaynak: {top['source'] if top else 'veri yok'}. Hazırlanan teklif: {q7}. "
            "Küçük sayılarla kesin sonuç çıkarmayın.")
    ai = llm_text(c, "analiz", f"Şu sayıları yöneticiye 3 kısa cümleyle özetle, yeni sayı uydurma: {text}")
    if ai:
        text = text + "\n\nYapay zekâ özeti: " + ai
    return ai_task(c, "analiz", "haftalik_ozet", f"Haftalık özet {iso_week()}", {"text": text}, "düşük", f"week:{iso_week()}")


RUNNERS = {"icerik": run_icerik, "yayin": run_yayin, "reklam": run_reklam, "cevap": run_cevap,
           "satis": run_satis, "finans": run_finans, "analiz": run_analiz}


def run_agents():
    out = {}
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    with closing(db()) as c:
        for key, fn in RUNNERS.items():
            row = c.execute("SELECT enabled FROM agent_settings WHERE key=?", (key,)).fetchone()
            if row and not row["enabled"]:
                out[key] = None
                continue
            out[key] = fn(c)
            c.execute("INSERT INTO agent_settings(key,enabled,last_run) VALUES(?,1,?) "
                      "ON CONFLICT(key) DO UPDATE SET last_run=excluded.last_run", (key, stamp))
        ai_log(c, "koordinatör", "ajanlar çalıştırıldı", ", ".join(f"{k}:{v}" for k, v in out.items()))
        c.commit()
    return out


def create_draft_from_media(c, mid, ai_text=None):
    m = c.execute("SELECT m.*, c.name AS cat FROM media m JOIN categories c ON c.id=m.category_id WHERE m.id=?", (mid,)).fetchone()
    if not m:
        return None
    kind = "video" if m["kind"] == "video" else "tanitim"
    caption = make_draft(kind, m["cat"], "")
    if ai_text:
        caption = ai_text.strip() + "\n\n" + "\n\n".join(caption.split("\n\n")[-2:])
    if m["description"]:
        caption = m["description"] + "\n\n" + caption
    return c.execute("INSERT INTO content_posts(post_date,platform,kind,title,caption,media_id) VALUES(?,?,?,?,?,?)",
                     (today(), "instagram", DRAFT_KINDS[kind], (m["title"] or m["cat"])[:150], caption[:2000], mid)).lastrowid


def apply_task(c, t, actor):
    """Sadece içeride güvenli işlemler yapar. Dış dünyaya hiçbir şey göndermez."""
    try:
        p = json.loads(t["payload"] or "{}")
    except ValueError:
        p = {}
    kind = t["kind"]
    lid = p.get("lead_id") if isinstance(p.get("lead_id"), int) else None
    if kind == "yazi_taslagi" and isinstance(p.get("media_id"), int):
        create_draft_from_media(c, p["media_id"], p.get("ai_text") if isinstance(p.get("ai_text"), str) else None)
    elif kind == "geri_donus" and lid:
        c.execute("UPDATE leads SET status='arandı' WHERE id=? AND status='yeni'", (lid,))
        c.execute("INSERT INTO lead_notes(lead_id,author,note) VALUES(?,?,?)", (lid, actor, "Geri dönüş mesajı gönderildi (asistan taslağı)."))
    elif kind == "takip" and lid:
        c.execute("UPDATE leads SET followup=? WHERE id=?", ((date.today() + timedelta(days=3)).isoformat(), lid))
        c.execute("INSERT INTO lead_notes(lead_id,author,note) VALUES(?,?,?)", (lid, actor, "Teklif takibi yapıldı, 3 gün sonra tekrar hatırlat."))


def llm_used():
    with closing(db()) as c:
        return c.execute("SELECT COUNT(*) FROM ai_log WHERE action='llm çağrısı' AND substr(created,1,10)=date('now')").fetchone()[0]


@app.post("/admin/ai/llm-test")
def ai_llm_test(request: Request):
    if (r := need(request, admin_only=True)):
        return r
    if not llm_ready():
        flash(request, "Dil modeli kapalı veya eksik ayarlı. Rehberdeki adımları (.env) kontrol edin.")
    else:
        with closing(db()) as c:
            out = llm_text(c, "bağlantı testi", "Tek cümleyle 'PALAS GROUP için bağlantı çalışıyor' de.")
            c.commit()
        flash(request, ("Bağlantı çalışıyor: " + out[:120]) if out else "Bağlantı kurulamadı. İşlem kaydında hata türüne bakın (anahtar, model adı veya kota).")
    return RedirectResponse("/admin/ai", status_code=303)


@app.get("/admin/ai")
def ai_page(request: Request):
    if (r := need(request, admin_only=True)):
        return r
    with closing(db()) as c:
        sett = {x["key"]: dict(x) for x in c.execute("SELECT * FROM agent_settings")}
        pend = [dict(x) for x in c.execute("SELECT * FROM ai_tasks WHERE status='onay bekliyor' ORDER BY (risk='yüksek') DESC, id DESC LIMIT 100")]
        done = [dict(x) for x in c.execute("SELECT * FROM ai_tasks WHERE status<>'onay bekliyor' ORDER BY id DESC LIMIT 15")]
        logs = [dict(x) for x in c.execute("SELECT * FROM ai_log ORDER BY id DESC LIMIT 30")]
    for t in pend + done:
        try:
            t["p"] = json.loads(t["payload"])
        except ValueError:
            t["p"] = {}
    agents = [{"key": k, "name": v[0], "role": v[1], "enabled": sett.get(k, {}).get("enabled", 1),
               "last_run": sett.get(k, {}).get("last_run", ""),
               "pending": sum(1 for t in pend if t["agent"] == k)} for k, v in AGENTS.items()]
    return apage(request, "ai.html", {"agents": agents, "pend": pend, "done": done, "logs": logs,
                                      "manual": MANUAL_KINDS, "cap": AD_DAILY_CAP_TL,
                                      "llm": {"provider": LLM_PROVIDER or "kapalı", "ready": llm_ready(), "cap": LLM_DAILY_CAP, "used": llm_used()}, "names": {k: v[0] for k, v in AGENTS.items()}})


@app.post("/admin/ai/calistir")
def ai_run(request: Request):
    if (r := need(request, admin_only=True)):
        return r
    res = run_agents()
    flash(request, f"Ajanlar çalıştı: {sum(v for v in res.values() if v)} yeni öneri.")
    return RedirectResponse("/admin/ai", status_code=303)


@app.post("/admin/ai/ajan/{key}/degistir")
def ai_toggle(request: Request, key: str):
    if (r := need(request, admin_only=True)):
        return r
    if key in AGENTS:
        with closing(db()) as c:
            row = c.execute("SELECT enabled FROM agent_settings WHERE key=?", (key,)).fetchone()
            new = 0 if (row is None or row["enabled"]) else 1
            c.execute("INSERT INTO agent_settings(key,enabled) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET enabled=excluded.enabled", (key, new))
            ai_log(c, key, "açıldı" if new else "kapatıldı", ROLE_LABELS["admin"])
            c.commit()
    return RedirectResponse("/admin/ai", status_code=303)


@app.post("/admin/ai/gorev/{tid}/onayla")
def ai_approve(request: Request, tid: int):
    if (r := need(request, admin_only=True)):
        return r
    with closing(db()) as c:
        t = c.execute("SELECT * FROM ai_tasks WHERE id=? AND status='onay bekliyor'", (tid,)).fetchone()
        if t:
            apply_task(c, t, ROLE_LABELS["admin"])
            c.execute("UPDATE ai_tasks SET status='uygulandı', decided_by=?, decided_at=? WHERE id=?",
                      (ROLE_LABELS["admin"], datetime.now().strftime("%Y-%m-%d %H:%M"), tid))
            ai_log(c, t["agent"], "yönetici onayladı" if t["kind"] not in MANUAL_KINDS else "yönetici yaptığını bildirdi", t["title"])
            c.commit()
    return RedirectResponse("/admin/ai", status_code=303)


@app.post("/admin/ai/gorev/{tid}/reddet")
def ai_reject(request: Request, tid: int):
    if (r := need(request, admin_only=True)):
        return r
    with closing(db()) as c:
        t = c.execute("SELECT * FROM ai_tasks WHERE id=? AND status='onay bekliyor'", (tid,)).fetchone()
        if t:
            c.execute("UPDATE ai_tasks SET status='reddedildi', decided_by=?, decided_at=? WHERE id=?",
                      (ROLE_LABELS["admin"], datetime.now().strftime("%Y-%m-%d %H:%M"), tid))
            ai_log(c, t["agent"], "yönetici reddetti", t["title"])
            c.commit()
    return RedirectResponse("/admin/ai", status_code=303)


studio.setup(app, __import__("sys").modules[__name__])   # önce/sonra, yayın merkezi, yorum botu


if __name__ == "__main__":
    # PyCharm'da bu dosyayı doğrudan çalıştırınca sunucu başlasın diye
    import uvicorn
    # Port doluysa .env içine PORT=8001 yaz (veya başka bir boş port)
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("PORT", "8000") or 8000))
