"""Önce/sonra stüdyosu (v1.0): kalıcı galeri, video üretimi, sosyal medya yayını, panel bildirimleri, yorum botu.

main.py bu modülü en altta yükler: studio.setup(app, main_module).
Kural: sosyal medyada yayın ve yorum cevabı, ayrı ayrı açılıp kapatılabilir; cevap botu ASLA fiyat uydurmaz,
sadece yönetici panelinde yazdığın şablonu gönderir.
"""
import logging
import os
import re
import secrets
import threading
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import List

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse

from . import gallery, social, videomaker

log = logging.getLogger("palas.studio")
M = None                      # main modülü (setup içinde atanır)
router = APIRouter()
BASE = Path(__file__).parent
RENDERS = BASE / "static" / "renders"
MAX_SET = 10                  # bir sette en fazla görsel / video
try:
    VIDEO_MAX = max(1, int(os.getenv("VIDEO_MAX_MB", "150") or 150)) * 1024 * 1024
except ValueError:
    VIDEO_MAX = 150 * 1024 * 1024
AUTO_PUBLISH_DEFAULT = os.getenv("AUTO_PUBLISH", "0") == "1"
AUTO_REPLY = os.getenv("AUTO_REPLY", "1") != "0"
try:
    REPLY_DAILY_CAP = max(0, int(os.getenv("REPLY_DAILY_CAP", "30")))
except ValueError:
    REPLY_DAILY_CAP = 30
try:
    POLL_SECONDS = max(60, int(os.getenv("COMMENT_POLL_SECONDS", "300")))
except ValueError:
    POLL_SECONDS = 300

JOB_LABELS = {"hazırlanıyor": "sırada", "işleniyor": "video hazırlanıyor", "onay bekliyor": "onay bekliyor",
              "yayınlanıyor": "paylaşım sırada", "paylaşılıyor": "paylaşılıyor", "tamamlandı": "tamamlandı",
              "kısmen": "kısmen paylaşıldı", "hata": "hata", "iptal": "iptal"}
DEFAULT_REPLY = ("Merhaba {isim}, ilginiz için teşekkürler. Fiyat işin ölçüsüne ve malzemeye göre değiştiği için "
                 "ücretsiz keşifle net fiyat veriyoruz. WhatsApp'tan yazabilirsiniz: {whatsapp} Telefon: {telefon}")
BUYER_STRONG = re.compile(r"(fiyat|kaç\s*(para|tl|lira)|kaça\b|ne\s*kadar|ücret|bedel|maliyet|teklif|keşif|metrekare|\bm2\b|m²|"
                          r"kaç\s*paraya|hesapla)", re.U)
BUYER_WEAK = re.compile(r"(iletişim|numara|whatsapp|\bdm\b|özel\s*mesaj|ulaş|arayın|arar\s*mısın|bilgi\s*(al|ver)|yapıyor\s*mus|"
                        r"geliyor\s*mus)", re.U)


# =====================================================================
# Veritabanı
# =====================================================================
def init_tables():
    with closing(M.db()) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS showcases(
            id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT NOT NULL UNIQUE,
            category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
            title TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '',
            created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS showcase_media(
            id INTEGER PRIMARY KEY AUTOINCREMENT, showcase_id INTEGER NOT NULL REFERENCES showcases(id) ON DELETE CASCADE,
            role TEXT NOT NULL CHECK(role IN ('before','after','video')), kind TEXT NOT NULL,
            url TEXT NOT NULL, file TEXT NOT NULL DEFAULT '', pos INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS publish_jobs(
            id INTEGER PRIMARY KEY AUTOINCREMENT, showcase_id INTEGER, mode TEXT NOT NULL DEFAULT 'onay',
            status TEXT NOT NULL DEFAULT 'hazırlanıyor', title TEXT NOT NULL DEFAULT '', caption TEXT NOT NULL DEFAULT '',
            video_file TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '',
            created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS publish_results(
            id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER NOT NULL, platform TEXT NOT NULL,
            status TEXT NOT NULL, link TEXT NOT NULL DEFAULT '', remote_id TEXT NOT NULL DEFAULT '',
            detail TEXT NOT NULL DEFAULT '', created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS social_accounts(
            platform TEXT PRIMARY KEY, handle TEXT NOT NULL DEFAULT '', enabled INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS reply_templates(key TEXT PRIMARY KEY, text TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS comments_seen(
            id INTEGER PRIMARY KEY AUTOINCREMENT, platform TEXT NOT NULL, comment_id TEXT NOT NULL,
            result_id INTEGER, author TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '',
            intent TEXT NOT NULL DEFAULT 'diğer', replied INTEGER NOT NULL DEFAULT 0,
            reply_text TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '',
            created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(platform, comment_id));
        CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS notifications(
            id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL DEFAULT 'bilgi', text TEXT NOT NULL,
            seen INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        """)
        c.commit()


def _kv_get(k):
    with closing(M.db()) as c:
        r = c.execute("SELECT value FROM kv WHERE key=?", (k,)).fetchone()
        return r["value"] if r else None


def _kv_set(k, v):
    with closing(M.db()) as c:
        c.execute("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, v))
        c.commit()


# =====================================================================
# Kalıcı galeri: klasör + manifest -> veritabanı (açılışta)
# =====================================================================
def sync_gallery():
    d = gallery.load()
    changed = False
    with closing(M.db()) as c:
        def ensure_cat(division, slug, name):
            row = c.execute("SELECT id FROM categories WHERE slug=?", (slug,)).fetchone()
            if row:
                return row["id"]
            division = division if division in M.DIVISIONS else "living"
            return c.execute("INSERT INTO categories(name,slug,division) VALUES(?,?,?)",
                             ((name or slug.replace("-", " ").title())[:60], slug, division)).lastrowid

        def add_media(cid, kind, url, title="", desc=""):
            if not c.execute("SELECT 1 FROM media WHERE url=? AND category_id=?", (url, cid)).fetchone():
                c.execute("INSERT INTO media(category_id,kind,title,description,url) VALUES(?,?,?,?,?)", (cid, kind, title, desc, url))

        known = set()
        for it in d["items"]:
            cid = ensure_cat(it.get("division"), gallery.safe_part(it.get("slug")), it.get("cat"))
            if it.get("file"):
                known.add(it["file"])
                if (gallery.GALLERY / it["file"]).is_file():
                    add_media(cid, "image", gallery.url_of(it["file"]), it.get("title", ""), it.get("description", ""))
            elif it.get("yt"):
                add_media(cid, "video", it["yt"], it.get("title", ""), it.get("description", ""))
        for s in d["showcases"]:
            known.update(s.get("before", []) + s.get("after", []) + s.get("videos", []))
            cid = ensure_cat(s.get("division"), gallery.safe_part(s.get("slug")), s.get("cat"))
            if c.execute("SELECT 1 FROM showcases WHERE uid=?", (s.get("uid"),)).fetchone():
                continue
            sid = c.execute("INSERT INTO showcases(uid,category_id,title,description) VALUES(?,?,?,?)",
                            (s["uid"], cid, s.get("title", ""), s.get("description", ""))).lastrowid
            for role, key, kind in (("before", "before", "image"), ("after", "after", "image"), ("video", "videos", "video")):
                for pos, rel in enumerate(s.get(key, [])):
                    if (gallery.GALLERY / rel).is_file():
                        c.execute("INSERT INTO showcase_media(showcase_id,role,kind,url,file,pos) VALUES(?,?,?,?,?,?)",
                                  (sid, role, kind, gallery.url_of(rel), rel, pos))
        # elle klasöre atılmış görseller: gallery/<bölüm>/<sekme-slug>/dosya.jpg -> o sekmeye sırayla
        if gallery.GALLERY.is_dir():
            for ddir in sorted(p for p in gallery.GALLERY.iterdir() if p.is_dir() and not p.name.startswith("_")):
                for sdir in sorted(p for p in ddir.iterdir() if p.is_dir()):
                    for f in sorted(sdir.iterdir()):
                        rel = f"{ddir.name}/{sdir.name}/{f.name}"
                        if f.is_file() and f.suffix.lower() in gallery.IMG_EXT and rel not in known:
                            cid = ensure_cat(ddir.name, sdir.name, "")
                            add_media(cid, "image", gallery.url_of(rel))
                            row = c.execute("SELECT name FROM categories WHERE id=?", (cid,)).fetchone()
                            d["items"].append({"division": ddir.name, "slug": sdir.name, "cat": row["name"], "kind": "image",
                                               "file": rel, "yt": None, "title": "", "description": ""})
                            known.add(rel)
                            changed = True
        c.commit()
    if changed:
        gallery.save(d)


def cleanup_renders(days=21):
    if not RENDERS.is_dir():
        return
    limit = time.time() - days * 86400
    for f in RENDERS.glob("*.mp4"):
        try:
            if f.stat().st_mtime < limit:
                f.unlink()
        except OSError:
            pass


# =====================================================================
# Görünüm yardımcıları
# =====================================================================
def _set_media(c, sid):
    rows = c.execute("SELECT * FROM showcase_media WHERE showcase_id=? ORDER BY pos, id", (sid,)).fetchall()
    return ([r["url"] for r in rows if r["role"] == "before"], [r["url"] for r in rows if r["role"] == "after"],
            [r["url"] for r in rows if r["role"] == "video"])


def showcases_for_category(c, cat_id):
    out = []
    for s in c.execute("SELECT * FROM showcases WHERE category_id=? ORDER BY id DESC", (cat_id,)).fetchall():
        b, a, v = _set_media(c, s["id"])
        out.append({"id": s["id"], "title": s["title"], "description": s["description"], "before": b, "after": a, "videos": v})
    return out


def delete_category_assets(c, cat_id):
    """Sekme silinirken: galeri dosyaları, manifest ve önce/sonra setleri temizlenir."""
    row = c.execute("SELECT slug FROM categories WHERE id=?", (cat_id,)).fetchone()
    if not row:
        return
    gallery.remove_category(row["slug"])
    for s in c.execute("SELECT id FROM showcases WHERE category_id=?", (cat_id,)).fetchall():
        c.execute("DELETE FROM showcase_media WHERE showcase_id=?", (s["id"],))
    c.execute("DELETE FROM showcases WHERE category_id=?", (cat_id,))


# =====================================================================
# Açıklama (caption) üretimi
# =====================================================================
def build_caption(cat_name, title, description):
    work = (title or cat_name).strip()
    ai = social.llm("editor", M.LLM_SYSTEM,
                    f"Hizmet: {cat_name}. İş başlığı: {work}. Bölge: Kocaeli ve İstanbul. Önce/sonra dönüşüm videosu için "
                    "2-3 cümlelik Türkçe paylaşım metni yaz. Hashtag, telefon, fiyat yazma.")
    lines = [ai or f"{work} işimizi tamamladık. Önce ve sonra farkı videoda."]
    if description.strip():
        lines.append(description.strip())
    phone, wa = os.getenv("PHONE", "").strip(), os.getenv("WA_NUMBER", "").strip()
    cta = "Ücretsiz keşif için mesaj atın veya arayın" + (f": {phone}" if phone else ".")
    lines.append(cta)
    if wa:
        lines.append(f"WhatsApp: https://wa.me/{wa}")
    lines.append(M.hashtags("kocaeli", "istanbul", cat_name, "palasgroup", "oncesonra"))
    return "\n\n".join(lines)[:2000], ai is not None


def tags_list(cat_name):
    return [t.lstrip("#") for t in M.hashtags("kocaeli", "istanbul", cat_name, "palasgroup").split()]


def build_short(cat_name, title, links):
    """X için kısa metin (en fazla 270 karakter; bağlantılar kesilmez)."""
    ls = [links[k] for k in ("youtube", "instagram", "facebook") if links.get(k)][:2]
    tag = "\n#palasgroup"
    budget = 270 - len(tag) - sum(len(x) + 1 for x in ls)
    head = f"{(title or cat_name).strip()}: önce ve sonra farkı."
    if len(head) > budget:
        head = head[:max(10, budget - 1)].rstrip() + "…"
    return head + "".join("\n" + x for x in ls) + tag


# =====================================================================
# İşler: video hazırlama -> (onay) -> yayın
# =====================================================================
def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def create_job(c, sid, mode):
    if c.execute("SELECT 1 FROM publish_jobs WHERE showcase_id=? AND status IN ('hazırlanıyor','işleniyor','onay bekliyor','yayınlanıyor','paylaşılıyor')",
                 (sid,)).fetchone():
        return None
    s = c.execute("SELECT title FROM showcases WHERE id=?", (sid,)).fetchone()
    return c.execute("INSERT INTO publish_jobs(showcase_id,mode,title) VALUES(?,?,?)",
                     (sid, "auto" if mode == "auto" else "onay", (s["title"] if s else "")[:150])).lastrowid


def _set_job(jid, **kw):
    sets = ", ".join(f"{k}=?" for k in kw) + ", updated=?"
    with closing(M.db()) as c:
        c.execute(f"UPDATE publish_jobs SET {sets} WHERE id=?", (*kw.values(), _now(), jid))
        c.commit()


def _claim(jid, old, new):
    with closing(M.db()) as c:
        n = c.execute("UPDATE publish_jobs SET status=?, updated=? WHERE id=? AND status=?", (new, _now(), jid, old)).rowcount
        c.commit()
    return n == 1


def notify(kind, text):
    """Panel bildirimi ekler (kind: yayın | cevap | uyarı). Telegram yerine: Admin > Bildirimler."""
    try:
        with closing(M.db()) as c:
            c.execute("INSERT INTO notifications(kind,text) VALUES(?,?)", (kind, text[:4000]))
            c.execute("DELETE FROM notifications WHERE id NOT IN (SELECT id FROM notifications ORDER BY id DESC LIMIT 300)")
            c.commit()
    except Exception:
        log.exception("bildirim yazılamadı")


def unread_count():
    try:
        with closing(M.db()) as c:
            return c.execute("SELECT COUNT(*) FROM notifications WHERE seen=0").fetchone()[0]
    except Exception:
        return 0


def _admin_url():
    return (M.SITE_URL + "/admin/yayin") if M.SITE_URL else "Admin panel > Yayın merkezi"


def prepare_job(jid):
    with closing(M.db()) as c:
        job = c.execute("SELECT * FROM publish_jobs WHERE id=?", (jid,)).fetchone()
        sc = c.execute("SELECT s.*, c.name AS cat FROM showcases s JOIN categories c ON c.id=s.category_id WHERE s.id=?",
                       (job["showcase_id"],)).fetchone()
        media = c.execute("SELECT * FROM showcase_media WHERE showcase_id=? ORDER BY pos,id", (job["showcase_id"],)).fetchall() if sc else []
    if not sc:
        return _fail(jid, "Önce/sonra seti silinmiş.")
    pick = lambda role: [gallery.GALLERY / m["file"] for m in media if m["role"] == role and m["file"]]  # noqa: E731
    out_name = f"{jid}-{secrets.token_hex(4)}.mp4"
    try:
        info = videomaker.render(pick("before"), pick("after"), pick("video"), RENDERS / out_name,
                                 brand=f"PALAS GROUP | {sc['cat']}"[:60], phone=os.getenv("PHONE", "").strip())
    except Exception as e:  # ffmpeg yok, dosya bozuk vb.
        return _fail(jid, "Video hazırlanamadı: " + social.scrub(str(e))[:300])
    caption, used_ai = build_caption(sc["cat"], sc["title"], sc["description"])
    nxt = "yayınlanıyor" if job["mode"] == "auto" else "onay bekliyor"
    _set_job(jid, caption=caption, video_file=out_name, status=nxt, error="", title=(sc["title"] or sc["cat"])[:150])
    if nxt == "onay bekliyor":
        notify("yayın", f"🎬 Video hazır, onay bekliyor: {sc['title'] or sc['cat']}\n"
                        f"({info['duration']:.0f} sn){' · metin: yapay zekâ' if used_ai else ''}\n\n{caption[:600]}\n\n"
                        "Videoyu izleyip paylaşmak için: Yayın merkezi.")


def _fail(jid, msg):
    _set_job(jid, status="hata", error=msg[:500])
    notify("uyarı", f"⚠️ Yayın işi #{jid} başarısız: {msg[:300]}")


def _account(c, key):
    r = c.execute("SELECT * FROM social_accounts WHERE platform=?", (key,)).fetchone()
    return {"handle": r["handle"] if r else "", "enabled": (r["enabled"] if r else 1)}


def publish_job(jid):
    with closing(M.db()) as c:
        job = c.execute("SELECT * FROM publish_jobs WHERE id=?", (jid,)).fetchone()
        sc = c.execute("SELECT s.*, c.name AS cat FROM showcases s JOIN categories c ON c.id=s.category_id WHERE s.id=?",
                       (job["showcase_id"],)).fetchone()
        done = {r["platform"]: r["link"] for r in c.execute("SELECT * FROM publish_results WHERE job_id=? AND status='ok'", (jid,))}
        c.execute("DELETE FROM publish_results WHERE job_id=? AND status<>'ok'", (jid,))
        accounts = {k: _account(c, k) for k in social.ORDER}
        c.commit()
    cat = sc["cat"] if sc else ""
    vp = RENDERS / job["video_file"]
    if not vp.is_file():
        return _fail(jid, "Video dosyası bulunamadı (süresi dolmuş olabilir). Seti yeniden hazırlayın.")
    ctx = {"video_path": vp, "video_url": (M.SITE_URL + "/static/renders/" + job["video_file"]) if M.SITE_URL else "",
           "title": (job["title"] or cat)[:95], "caption": job["caption"], "tags": tags_list(cat), "links": dict(done)}
    ok_n = err_n = 0
    errs = []
    for key in social.ORDER:
        label = social.PLATFORMS[key]["label"]
        if not accounts[key]["enabled"]:
            continue
        if key in done:
            ok_n += 1
            continue
        if not social.configured(key):
            _result(jid, key, "atlandı", detail="Ayar eksik: " + ", ".join(social.missing(key)))
            continue
        ctx["short"] = build_short(cat, job["title"], ctx["links"])
        try:
            r = social.PLATFORMS[key]["publish"](ctx)
        except Exception as e:
            err_n += 1
            msg = social.scrub(f"{type(e).__name__}: {e}")[:300]
            _result(jid, key, "hata", detail=msg)
            errs.append(f"{label}: {msg}")
            continue
        ok_n += 1
        link = r.get("link", "")
        done[key] = link
        ctx["links"][key] = link
        _result(jid, key, "ok", link=link, remote_id=r.get("remote_id", ""), detail=r.get("detail", ""))
        _plan_post(job, key, link)
    if ok_n and not err_n:
        status, error = "tamamlandı", ""
    elif ok_n:
        status, error = "kısmen", "; ".join(errs)[:500]
    else:
        status, error = "hata", ("; ".join(errs) or "Hiçbir platform bağlı/açık değil. Yayın merkezindeki hesap durumuna bak.")[:500]
    _set_job(jid, status=status, error=error)
    _report(job, status, errs)


def _result(jid, platform, status, link="", remote_id="", detail=""):
    with closing(M.db()) as c:
        c.execute("INSERT INTO publish_results(job_id,platform,status,link,remote_id,detail) VALUES(?,?,?,?,?,?)",
                  (jid, platform, status, link, remote_id, detail))
        c.commit()


def _plan_post(job, platform, link):
    """Paylaşılan her gönderi, içerik planına 'paylaşıldı' olarak da yazılır."""
    with closing(M.db()) as c:
        c.execute("INSERT INTO content_posts(post_date,platform,kind,title,caption,status,link) VALUES(?,?,?,?,?,?,?)",
                  (M.today(), platform, "Önce / sonra", (job["title"] or "Önce/sonra")[:150], (job["caption"] or "")[:2000],
                   "paylaşıldı", link if link.startswith("https://") else ""))
        c.commit()


def _report(job, status, errs):
    with closing(M.db()) as c:
        res = [dict(r) for r in c.execute("SELECT * FROM publish_results WHERE job_id=? ORDER BY id", (job["id"],))]
        acc = {k: _account(c, k)["handle"] for k in social.ORDER}
    head = {"tamamlandı": "✅ Paylaşıldı", "kısmen": "⚠️ Kısmen paylaşıldı", "hata": "❌ Paylaşılamadı"}[status]
    lines = [f"{head}: {job['title']}", ""]
    for r in res:
        label = social.PLATFORMS[r["platform"]]["label"]
        h = f" ({acc[r['platform']]})" if acc.get(r["platform"]) else ""
        if r["status"] == "ok":
            lines.append(f"✔ {label}{h}: {r['link'] or r['detail'] or 'gönderildi'}")
        elif r["status"] == "atlandı":
            lines.append(f"– {label}: atlandı ({r['detail']})")
        else:
            lines.append(f"✖ {label}: {r['detail']}")
    lines += ["", "Açıklama:", (job["caption"] or "")[:900]]
    notify("yayın", "\n".join(lines))
    if status != "tamamlandı":
        notify("uyarı", f"⚠️ Yayın işi #{job['id']} ({status}): " + ("; ".join(errs)[:300] or "platform ayarı eksik"))


# =====================================================================
# Yorum botu: ciddi alıcıyı bul, yönetici şablonuyla yanıtla, Telegram'dan haber ver
# =====================================================================
def _norm(s):
    return (s or "").replace("İ", "i").replace("I", "ı").lower()


def classify(text):
    t = _norm(text)
    if "http" in t:
        return "diğer"                      # bağlantılı yorumlar çoğunlukla spam
    if BUYER_STRONG.search(t) or BUYER_WEAK.search(t):
        return "alıcı"
    if len(t) >= 12 and social.llm_ready("reply"):
        a = social.llm("reply", "Sadece EVET veya HAYIR yaz.",
                       f"Yorum: {text[:300]}\nBu kişi hizmet satın almak, fiyat veya teklif almak istiyor mu?", max_chars=20)
        if a and a.strip().upper().startswith("EVET"):
            return "alıcı"
    return "diğer"


def render_reply(tpl, author, cat):
    name = re.sub(r"[\x00-\x1f<>@]", "", author or "").strip()[:30]
    wa = os.getenv("WA_NUMBER", "").strip()
    out = (tpl.replace("{isim}", name).replace("{kategori}", cat or "").replace("{telefon}", os.getenv("PHONE", "").strip())
              .replace("{whatsapp}", f"https://wa.me/{wa}" if wa else ""))
    out = re.sub(r"\s+([,!.])", r"\1", out)
    return re.sub(r"[ \t]{2,}", " ", out).strip()


def get_template(c, cat_id):
    for k in ((f"cat:{cat_id}",) if cat_id else ()) + ("default",):
        r = c.execute("SELECT text FROM reply_templates WHERE key=?", (k,)).fetchone()
        if r and r["text"].strip():
            return r["text"]
    return DEFAULT_REPLY


def poll_comments():
    """Paylaşılan gönderilerin yorumlarını tarar. Yeni ciddi alıcıya şablonla cevap verir ve panele bildirim düşer."""
    handled = 0
    with closing(M.db()) as c:
        posts = [dict(r) for r in c.execute(
            "SELECT pr.id, pr.platform, pr.remote_id, pr.link, s.category_id, cat.name AS cat FROM publish_results pr "
            "JOIN publish_jobs j ON j.id=pr.job_id LEFT JOIN showcases s ON s.id=j.showcase_id "
            "LEFT JOIN categories cat ON cat.id=s.category_id "
            "WHERE pr.status='ok' AND pr.remote_id<>'' AND pr.created > datetime('now','-30 day') ORDER BY pr.id DESC LIMIT 60")]
    for p in posts:
        spec = social.PLATFORMS.get(p["platform"])
        if not spec or not spec["comments"] or not social.configured(p["platform"]):
            continue
        try:
            comments = spec["comments"](p["remote_id"])
        except Exception as e:
            log.warning("yorum okuma hatası (%s): %s", p["platform"], social.scrub(e)[:120])
            continue
        for cm in comments:
            handled += _handle_comment(p, spec, cm)
    return handled


def _handle_comment(p, spec, cm):
    body = (cm.get("text") or "").strip()[:1000]
    intent = classify(body)
    with closing(M.db()) as c:
        n = c.execute("INSERT OR IGNORE INTO comments_seen(platform,comment_id,result_id,author,body,intent) VALUES(?,?,?,?,?,?)",
                      (p["platform"], cm["id"], p["id"], (cm.get("author") or "")[:60], body, intent)).rowcount
        c.commit()
        if not n or intent != "alıcı":
            return 0
        tpl = get_template(c, p["category_id"])
        used = c.execute("SELECT COUNT(*) FROM comments_seen WHERE replied=1 AND substr(created,1,10)=date('now')").fetchone()[0]
    reply_text, err, replied = render_reply(tpl, cm.get("author", ""), p["cat"]), "", 0
    if not AUTO_REPLY:
        err = "otomatik cevap kapalı (AUTO_REPLY=0)"
    elif not spec["reply"]:
        err = "bu platformda cevap desteklenmiyor"
    elif used >= REPLY_DAILY_CAP:
        err = f"günlük cevap sınırı doldu ({REPLY_DAILY_CAP})"
    else:
        try:
            spec["reply"](p["remote_id"], cm["id"], reply_text)
            replied = 1
        except Exception as e:
            err = social.scrub(f"{type(e).__name__}: {e}")[:200]
    with closing(M.db()) as c:
        c.execute("UPDATE comments_seen SET replied=?, reply_text=?, error=? WHERE platform=? AND comment_id=?",
                  (replied, reply_text if replied else "", err, p["platform"], cm["id"]))
        c.commit()
    label = spec["label"]
    notify("cevap", f"🔔 Ciddi alıcı olabilir ({label})\nKişi: {cm.get('author') or '?'}\nYorum: {body[:400]}\n"
                            f"Kategori: {p['cat'] or '-'}\nGönderi: {p['link'] or '-'}\n"
                            + ("Otomatik cevap gönderildi ✔" if replied else f"Cevap gönderilmedi: {err}"))
    return 1


# =====================================================================
# Arka plan işçisi
# =====================================================================
_started = False


def _loop():
    last_poll = 0.0
    while True:
        time.sleep(10)
        try:
            for old, new, fn in (("hazırlanıyor", "işleniyor", prepare_job), ("yayınlanıyor", "paylaşılıyor", publish_job)):
                with closing(M.db()) as c:
                    row = c.execute("SELECT id FROM publish_jobs WHERE status=? ORDER BY id LIMIT 1", (old,)).fetchone()
                if row and _claim(row["id"], old, new):
                    try:
                        fn(row["id"])
                    except Exception as e:      # beklenmedik hata: iş "işleniyor"da takılı kalmasın
                        log.exception("iş #%s hatası", row["id"])
                        _fail(row["id"], f"Beklenmedik hata: {type(e).__name__}: {social.scrub(e)[:250]}")
            if time.time() - last_poll >= POLL_SECONDS:
                last_poll = time.time()
                poll_comments()
        except Exception:
            log.exception("stüdyo işçisi hatası")


def startup():
    global _started
    social.KV_GET, social.KV_SET = _kv_get, _kv_set
    try:
        RENDERS.mkdir(parents=True, exist_ok=True)
        gallery.GALLERY.mkdir(parents=True, exist_ok=True)
    except OSError:
        log.exception("klasörler oluşturulamadı")
    for step in (init_tables, sync_gallery, cleanup_renders, _recover_jobs):
        try:
            step()
        except Exception:        # bir adım bozulsa bile site açılsın
            log.exception("stüdyo başlangıç adımı başarısız: %s", step.__name__)
    if os.getenv("STUDIO_WORKER", "1") != "0" and not _started:
        _started = True
        threading.Thread(target=_loop, daemon=True, name="studio-worker").start()


def _recover_jobs():
    with closing(M.db()) as c:    # yarıda kalan işleri kuyruğa geri al
        c.execute("UPDATE publish_jobs SET status='hazırlanıyor' WHERE status='işleniyor'")
        c.execute("UPDATE publish_jobs SET status='yayınlanıyor' WHERE status='paylaşılıyor'")
        c.commit()


# =====================================================================
# Yönetim sayfaları
# =====================================================================
def _flash_back(request, msg, to):
    M.flash(request, msg)
    return RedirectResponse(to, status_code=303)


async def _save_stream(up, path, limit):
    """Dosyayı parça parça diske yazar (bellek şişmez). Limit aşılırsa False döner."""
    size, ok = 0, True
    with open(path, "wb") as f:
        while True:
            chunk = await up.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > limit:
                ok = False
                break
            f.write(chunk)
    if not ok:
        path.unlink(missing_ok=True)
    return ok


def _video_ext(path):
    with open(path, "rb") as f:
        h = f.read(12)
    if h[4:8] == b"ftyp":
        return ".mp4"
    if h[:4] == b"\x1a\x45\xdf\xa3":
        return ".webm"
    return None


@router.get("/admin/onceki-sonraki")
def showcases_page(request: Request):
    if (r := M.need(request, admin_only=True)):
        return r
    with closing(M.db()) as c:
        items = []
        for s in c.execute("SELECT s.*, c.name AS cat, c.division FROM showcases s JOIN categories c ON c.id=s.category_id ORDER BY s.id DESC").fetchall():
            b, a, v = _set_media(c, s["id"])
            job = c.execute("SELECT id,status FROM publish_jobs WHERE showcase_id=? ORDER BY id DESC LIMIT 1", (s["id"],)).fetchone()
            items.append({**dict(s), "before": b, "after": a, "videos": v, "job": dict(job) if job else None})
    return M.apage(request, "showcases.html", {"items": items, "cats": M.categories(), "max_set": MAX_SET, "video_mb": VIDEO_MAX // (1024 * 1024),
                                               "auto_default": AUTO_PUBLISH_DEFAULT, "labels": JOB_LABELS})


@router.post("/admin/onceki-sonraki")
async def showcase_new(request: Request, category_id: int = Form(...), title: str = Form(""), description: str = Form(""),
                       has_video: str = Form("hayir"), mode: str = Form("onay"),
                       before: List[UploadFile] = File(default=[]), after: List[UploadFile] = File(default=[]),
                       videos: List[UploadFile] = File(default=[])):
    if (r := M.need(request, admin_only=True)):
        return r
    back = "/admin/onceki-sonraki"
    with closing(M.db()) as c:
        cat = c.execute("SELECT * FROM categories WHERE id=?", (category_id,)).fetchone()
    if not cat:
        return _flash_back(request, "Sekme bulunamadı.", back)
    bf, af, vf = [u for u in before if u.filename], [u for u in after if u.filename], [u for u in videos if u.filename]
    if not bf or not af:
        return _flash_back(request, "En az 1 ÖNCE ve 1 SONRA fotoğrafı seç.", back)
    if len(bf) > MAX_SET or len(af) > MAX_SET or len(vf) > MAX_SET:
        return _flash_back(request, f"Her grupta en fazla {MAX_SET} dosya olabilir.", back)
    if has_video == "evet" and not vf:
        return _flash_back(request, "“Video var” dedin ama video seçmedin. Video seç ya da “Video yok” işaretle.", back)
    if has_video != "evet":
        vf = []
    uid = secrets.token_hex(6)
    saved = {"before": [], "after": [], "videos": []}

    def cleanup():
        for rels in saved.values():
            for rel in rels:
                gallery.remove_file(rel)

    try:
        for group, ups, tag in (("before", bf, "b"), ("after", af, "a")):
            for i, up in enumerate(ups):
                data = await up.read(M.MAX_UPLOAD + 1)
                ext = M.sniff_image(data)
                if len(data) > M.MAX_UPLOAD or not ext:
                    cleanup()
                    hint = " iPhone HEIC fotoğrafını önce JPG yap (Fotoğraflar > Dışa aktar > JPEG)." if data[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1") else ""
                    return _flash_back(request, f"“{up.filename[:40]}”: sadece JPG, PNG, WEBP ve en fazla 5 MB olabilir.{hint}", back)
                saved[group].append(gallery.save_bytes(cat["division"], cat["slug"], data, ext, f"{uid}-{tag}{i}"))
        for i, up in enumerate(vf):
            p, rel = gallery.dest_path(cat["division"], cat["slug"], gallery.new_name(".tmp", f"{uid}-v{i}"))
            if not await _save_stream(up, p, VIDEO_MAX):
                cleanup()
                return _flash_back(request, f"“{up.filename[:40]}” {VIDEO_MAX // (1024 * 1024)} MB'tan büyük.", back)
            ext = _video_ext(p)
            if not ext:
                p.unlink(missing_ok=True)
                cleanup()
                return _flash_back(request, f"“{up.filename[:40]}” geçerli bir MP4/MOV/WEBM videosu değil.", back)
            final = p.with_suffix(ext)
            os.replace(p, final)
            rel = rel[:-len(".tmp")] + ext
            gallery.gh_queue(rel)
            saved["videos"].append(rel)
        with closing(M.db()) as c:
            sid = c.execute("INSERT INTO showcases(uid,category_id,title,description) VALUES(?,?,?,?)",
                            (uid, category_id, title.strip()[:120], description.strip()[:500])).lastrowid
            for role, key, kind in (("before", "before", "image"), ("after", "after", "image"), ("video", "videos", "video")):
                for pos, rel in enumerate(saved[key]):
                    c.execute("INSERT INTO showcase_media(showcase_id,role,kind,url,file,pos) VALUES(?,?,?,?,?,?)",
                              (sid, role, kind, gallery.url_of(rel), rel, pos))
            job = create_job(c, sid, mode) if mode in ("onay", "auto") else None
            c.commit()
        gallery.add_showcase({"uid": uid, "division": cat["division"], "slug": cat["slug"], "cat": cat["name"],
                              "title": title.strip()[:120], "description": description.strip()[:500],
                              "before": saved["before"], "after": saved["after"], "videos": saved["videos"]})
    except OSError as e:     # disk dolu, izin yok vb.
        cleanup()
        return _flash_back(request, f"Dosyalar kaydedilemedi: {e.strerror or e}", back)
    except Exception as e:
        cleanup()
        log.exception("set kaydı hatası")
        return _flash_back(request, f"Set kaydedilemedi: {type(e).__name__}", back)
    msg = f"Set kaydedildi ({len(saved['before'])} önce, {len(saved['after'])} sonra, {len(saved['videos'])} video) ve kodda kalıcı galeriye yazıldı."
    if job:
        msg += " Video hazırlanıyor; bitince Admin > Bildirimler'e haber düşecek."
    return _flash_back(request, msg, back)


@router.post("/admin/onceki-sonraki/{sid}/paylas")
def showcase_share(request: Request, sid: int, mode: str = Form("onay")):
    if (r := M.need(request, admin_only=True)):
        return r
    with closing(M.db()) as c:
        job = create_job(c, sid, mode)
        c.commit()
    return _flash_back(request, "Yayın işi sıraya alındı." if job else "Bu set için zaten devam eden bir iş var.", "/admin/yayin")


@router.post("/admin/onceki-sonraki/{sid}/sil")
def showcase_delete(request: Request, sid: int):
    if (r := M.need(request, admin_only=True)):
        return r
    with closing(M.db()) as c:
        s = c.execute("SELECT uid FROM showcases WHERE id=?", (sid,)).fetchone()
        if s:
            for m in c.execute("SELECT file FROM showcase_media WHERE showcase_id=?", (sid,)).fetchall():
                gallery.remove_file(m["file"])
            gallery.remove_showcase(s["uid"])
            c.execute("DELETE FROM showcase_media WHERE showcase_id=?", (sid,))
            c.execute("DELETE FROM showcases WHERE id=?", (sid,))
            c.commit()
    return _flash_back(request, "Set silindi.", "/admin/onceki-sonraki")


@router.get("/admin/yayin")
def publish_page(request: Request):
    if (r := M.need(request, admin_only=True)):
        return r
    with closing(M.db()) as c:
        jobs = [dict(j) for j in c.execute("SELECT * FROM publish_jobs ORDER BY id DESC LIMIT 25")]
        for j in jobs:
            j["results"] = [dict(x) for x in c.execute("SELECT * FROM publish_results WHERE job_id=? ORDER BY id", (j["id"],))]
        accounts = []
        for k in social.ORDER:
            a = _account(c, k)
            accounts.append({"key": k, "label": social.PLATFORMS[k]["label"], "ok": social.configured(k),
                             "missing": social.missing(k), "handle": a["handle"], "enabled": a["enabled"],
                             "comments": bool(social.PLATFORMS[k]["comments"])})
    flags = {"ffmpeg": videomaker.available(), "site": M.SITE_URL, "site_public": M.SITE_URL.startswith("https://"),
             "auto": AUTO_PUBLISH_DEFAULT, "editor_llm": social.llm_ready("editor"), "editor_err": social.LAST_LLM_ERROR["editor"],
             "gh": gallery.gh_enabled(), "gh_status": gallery.GH_STATUS, "worker": os.getenv("STUDIO_WORKER", "1") != "0"}
    return M.apage(request, "publish.html", {"jobs": jobs, "accounts": accounts, "flags": flags, "labels": JOB_LABELS,
                                             "plat": social.PLATFORMS})


@router.post("/admin/yayin/hesap/{key}")
def account_save(request: Request, key: str, handle: str = Form(""), enabled: str = Form("")):
    if (r := M.need(request, admin_only=True)):
        return r
    if key in social.PLATFORMS:
        h = re.sub(r"[\x00-\x1f<>]", "", handle).strip()[:80]
        with closing(M.db()) as c:
            c.execute("INSERT INTO social_accounts(platform,handle,enabled) VALUES(?,?,?) "
                      "ON CONFLICT(platform) DO UPDATE SET handle=excluded.handle, enabled=excluded.enabled",
                      (key, h, 1 if enabled else 0))
            c.commit()
    return _flash_back(request, "Hesap bilgisi kaydedildi.", "/admin/yayin")


@router.post("/admin/yayin/hesap/{key}/test")
def account_test(request: Request, key: str):
    if (r := M.need(request, admin_only=True)):
        return r
    if key not in social.PLATFORMS:
        return RedirectResponse("/admin/yayin", status_code=303)
    if not social.configured(key):
        return _flash_back(request, f"{social.PLATFORMS[key]['label']}: .env içinde eksik: " + ", ".join(social.missing(key)), "/admin/yayin")
    try:
        msg = social.PLATFORMS[key]["check"]()
    except Exception as e:
        msg = "Bağlantı hatası: " + social.scrub(f"{e}")[:200]
    return _flash_back(request, f"{social.PLATFORMS[key]['label']}: {msg}", "/admin/yayin")


@router.get("/admin/bildirimler")
def notifications_page(request: Request):
    if (r := M.need(request, admin_only=True)):
        return r
    with closing(M.db()) as c:
        rows = [dict(x) for x in c.execute("SELECT * FROM notifications ORDER BY id DESC LIMIT 100")]
        c.execute("UPDATE notifications SET seen=1 WHERE seen=0")
        c.commit()
    return M.apage(request, "notifications.html", {"rows": rows})


@router.post("/admin/bildirimler/temizle")
def notifications_clear(request: Request):
    if (r := M.need(request, admin_only=True)):
        return r
    with closing(M.db()) as c:
        c.execute("DELETE FROM notifications")
        c.commit()
    return RedirectResponse("/admin/bildirimler", status_code=303)


@router.post("/admin/yayin/is/{jid}/{action}")
def job_action(request: Request, jid: int, action: str):
    if (r := M.need(request, admin_only=True)):
        return r
    if action not in ("onayla", "tekrar", "iptal"):
        return RedirectResponse("/admin/yayin", status_code=303)
    with closing(M.db()) as c:
        job = c.execute("SELECT status, video_file FROM publish_jobs WHERE id=?", (jid,)).fetchone()
        if job:
            st = job["status"]
            if action == "onayla" and st == "onay bekliyor":
                c.execute("UPDATE publish_jobs SET status='yayınlanıyor', updated=? WHERE id=?", (_now(), jid))
            elif action == "tekrar" and st in ("hata", "kısmen"):
                c.execute("UPDATE publish_jobs SET status=?, error='', updated=? WHERE id=?",
                          ("yayınlanıyor" if job["video_file"] else "hazırlanıyor", _now(), jid))
            elif action == "iptal" and st in ("onay bekliyor", "hata", "hazırlanıyor", "yayınlanıyor"):
                c.execute("UPDATE publish_jobs SET status='iptal', updated=? WHERE id=?", (_now(), jid))
            c.commit()
    return RedirectResponse("/admin/yayin", status_code=303)


@router.get("/admin/yorumlar")
def replies_page(request: Request):
    if (r := M.need(request, admin_only=True)):
        return r
    with closing(M.db()) as c:
        tpl = {r["key"]: r["text"] for r in c.execute("SELECT * FROM reply_templates")}
        comments = [dict(r) for r in c.execute("SELECT * FROM comments_seen ORDER BY id DESC LIMIT 50")]
        used = c.execute("SELECT COUNT(*) FROM comments_seen WHERE replied=1 AND substr(created,1,10)=date('now')").fetchone()[0]
    return M.apage(request, "replies.html", {
        "default_tpl": tpl.get("default", DEFAULT_REPLY), "tpl": tpl, "cats": M.categories(), "comments": comments,
        "stat": {"auto": AUTO_REPLY, "used": used, "cap": REPLY_DAILY_CAP, "poll": POLL_SECONDS // 60,
                 "llm": social.llm_ready("reply"), "llm_err": social.LAST_LLM_ERROR["reply"], "llm_used": social.llm_used("reply")}})


@router.post("/admin/yorumlar/sablon")
async def replies_save(request: Request):
    if (r := M.need(request, admin_only=True)):
        return r
    form = await request.form()
    with closing(M.db()) as c:
        for key, val in form.items():
            if key == "t_default" or re.fullmatch(r"t_\d+", key):
                k = "default" if key == "t_default" else "cat:" + key[2:]
                text = str(val).strip()[:900]
                if text:
                    c.execute("INSERT INTO reply_templates(key,text) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET text=excluded.text", (k, text))
                else:
                    c.execute("DELETE FROM reply_templates WHERE key=?", (k,))
        c.commit()
    return _flash_back(request, "Cevap şablonları kaydedildi.", "/admin/yorumlar")


@router.post("/admin/yorumlar/tara")
def replies_scan(request: Request):
    if (r := M.need(request, admin_only=True)):
        return r
    threading.Thread(target=lambda: _safe(poll_comments), daemon=True).start()
    return _flash_back(request, "Yorumlar taranıyor. Birkaç saniye sonra sayfayı yenile.", "/admin/yorumlar")


def _safe(fn):
    try:
        fn()
    except Exception:
        log.exception("tarama hatası")


def setup(app, main_module):
    global M
    M = main_module
    app.include_router(router)
    main_module.templates.env.globals.update(unread_notes=unread_count)
