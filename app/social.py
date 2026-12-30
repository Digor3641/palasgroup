"""Ayrı dil modelleri ve sosyal medya bağlayıcıları.

ÖNEMLİ: Kullanıcı adı + şifre ile giriş YAPILMAZ. Instagram, Facebook, TikTok, X ve YouTube'un resmî API'leri
şifreyle bot girişine izin vermez (2 adımlı doğrulama, hesap kilitlenmesi). Bunun yerine her platformun resmî
API anahtarı/token'ı .env dosyasına yazılır. Bkz. docs/sosyal-yayin-rehberi.md
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import date
from http.client import HTTPException
from pathlib import Path


def env(k, d=""):
    """.env'de "ANAHTAR=" diye boş bırakılmış değer de varsayılana düşer (os.getenv boşu olduğu gibi döndürür)."""
    return (os.getenv(k) or "").strip() or d


class ApiError(Exception):
    pass


def scrub(s):
    """Hata metninden gizli değerleri (token, anahtar) siler."""
    s = str(s)
    for k, v in os.environ.items():
        if v and len(v) >= 8 and any(w in k for w in ("TOKEN", "SECRET", "API_KEY", "PASSWORD", "REFRESH")):
            s = s.replace(v, "***")
    return s


def http(method, url, *, headers=None, data=None, form=None, json_body=None, timeout=60, want_headers=False):
    h = dict(headers or {})
    body = data
    if form is not None:
        body = urllib.parse.urlencode(form).encode("utf-8")
        h.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif json_body is not None:
        body = json.dumps(json_body).encode("utf-8")
        h.setdefault("Content-Type", "application/json; charset=UTF-8")
    h.setdefault("User-Agent", "palas-site/1.0")
    req = urllib.request.Request(url, data=body, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            hdrs = {k.lower(): v for k, v in r.headers.items()}
    except urllib.error.HTTPError as e:
        raise ApiError(scrub(f"HTTP {e.code}: {e.read()[:400].decode('utf-8', 'replace')}")) from None
    except urllib.error.URLError as e:
        raise ApiError(scrub(f"Bağlantı hatası: {e.reason}")) from None
    except (TimeoutError, HTTPException, OSError) as e:      # okuma sırasında zaman aşımı / bağlantı kopması
        raise ApiError(scrub(f"Bağlantı hatası: {type(e).__name__}: {e}")) from None
    try:
        parsed = json.loads(raw) if raw else {}
    except ValueError:
        parsed = {"raw": raw[:300].decode("utf-8", "replace")}
    return (parsed, hdrs) if want_headers else parsed


def multipart(fields, files):
    """fields: {ad: metin}, files: {ad: (dosyaadı, bytes, tür)} -> (gövde, content-type)"""
    b = uuid.uuid4().hex
    out = b""
    for k, v in fields.items():
        out += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode("utf-8")
    for k, (fn, data, ct) in files.items():
        out += (f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{fn}"\r\n'
                f"Content-Type: {ct}\r\n\r\n").encode("utf-8") + data + b"\r\n"
    out += f"--{b}--\r\n".encode()
    return out, f"multipart/form-data; boundary={b}"


# ---------- anahtar/değer deposu (TikTok refresh token döner; studio.py veritabanına bağlar) ----------
_mem: dict = {}
KV_GET = lambda k: _mem.get(k)          # noqa: E731
KV_SET = lambda k, v: _mem.__setitem__(k, v)  # noqa: E731


# ---------- dil modelleri (editör ve cevap botu AYRI anahtar/model kullanır) ----------
MODEL_RE = re.compile(r"^[A-Za-z0-9._:-]{2,80}$")
PII_RE = re.compile(r"(\d{3}[\s\-]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2}|[\w.+-]+@[\w-]+\.\w+|https?://)", re.I)
_used: dict = {}
LAST_LLM_ERROR = {"editor": "", "reply": ""}


def llm_conf(role):
    if role == "editor":
        return dict(provider=env("LLM_PROVIDER").lower(), key=env("GEMINI_API_KEY"), model=env("GEMINI_MODEL"),
                    ollama_url=env("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/"), ollama_model=env("OLLAMA_MODEL"),
                    cap=_int(env("LLM_DAILY_CAP", "30"), 30))
    return dict(provider=env("REPLY_LLM_PROVIDER").lower(), key=env("REPLY_GEMINI_API_KEY"), model=env("REPLY_GEMINI_MODEL"),
                ollama_url=env("REPLY_OLLAMA_URL", env("OLLAMA_URL", "http://127.0.0.1:11434")).rstrip("/"),
                ollama_model=env("REPLY_OLLAMA_MODEL"), cap=_int(env("REPLY_LLM_DAILY_CAP", "60"), 60))


def _int(s, d):
    try:
        return max(0, int(s))
    except ValueError:
        return d


def llm_ready(role):
    c = llm_conf(role)
    if c["provider"] == "gemini":
        return bool(c["key"]) and bool(MODEL_RE.match(c["model"]))
    if c["provider"] == "ollama":
        return c["ollama_url"].startswith(("http://", "https://")) and bool(MODEL_RE.match(c["ollama_model"]))
    return False


def llm_used(role):
    return _used.get((role, date.today().isoformat()), 0)


def llm(role, system, prompt, max_chars=1500):
    """Kişisel veri içermeyen metinle çalışır. Kapalı, limit dolu, hata varsa None döner."""
    if not llm_ready(role) or PII_RE.search(prompt):
        return None
    c = llm_conf(role)
    key = (role, date.today().isoformat())
    if _used.get(key, 0) >= c["cap"]:
        return None
    _used[key] = _used.get(key, 0) + 1
    try:
        if c["provider"] == "gemini":
            d = http("POST", f"https://generativelanguage.googleapis.com/v1beta/models/{c['model']}:generateContent",
                     json_body={"systemInstruction": {"parts": [{"text": system}]},
                                "contents": [{"role": "user", "parts": [{"text": prompt}]}]},
                     headers={"x-goog-api-key": c["key"]}, timeout=30)
            out = d["candidates"][0]["content"]["parts"][0]["text"]
        else:
            d = http("POST", f"{c['ollama_url']}/api/generate",
                     json_body={"model": c["ollama_model"], "system": system, "prompt": prompt, "stream": False}, timeout=120)
            out = d["response"]
        LAST_LLM_ERROR[role] = ""
        return (out or "").strip()[:max_chars] or None
    except (ApiError, KeyError, IndexError, TypeError) as e:
        LAST_LLM_ERROR[role] = scrub(f"{type(e).__name__}: {e}")[:160]
        return None


# ---------- OAuth 1.0a (X) ----------
def pct(s):
    return urllib.parse.quote(str(s), safe="~")


def oauth1_header(method, url, params, ck, cs, tk, ts, nonce=None, timestamp=None):
    oauth = {"oauth_consumer_key": ck, "oauth_nonce": nonce or secrets.token_hex(16), "oauth_signature_method": "HMAC-SHA1",
             "oauth_timestamp": str(timestamp or int(time.time())), "oauth_token": tk, "oauth_version": "1.0"}
    allp = sorted((pct(k), pct(v)) for k, v in {**params, **oauth}.items())
    base = "&".join([method.upper(), pct(url), pct("&".join(f"{k}={v}" for k, v in allp))])
    sig = base64.b64encode(hmac.new(f"{pct(cs)}&{pct(ts)}".encode(), base.encode(), hashlib.sha1).digest()).decode()
    oauth["oauth_signature"] = sig
    return "OAuth " + ", ".join(f'{pct(k)}="{pct(v)}"' for k, v in sorted(oauth.items())), sig


# ---------- YouTube ----------
_yt = {"tok": "", "exp": 0.0}


def yt_token():
    if _yt["tok"] and time.time() < _yt["exp"] - 60:
        return _yt["tok"]
    d = http("POST", "https://oauth2.googleapis.com/token",
             form={"client_id": env("YT_CLIENT_ID"), "client_secret": env("YT_CLIENT_SECRET"),
                   "refresh_token": env("YT_REFRESH_TOKEN"), "grant_type": "refresh_token"})
    _yt.update(tok=d["access_token"], exp=time.time() + int(d.get("expires_in", 3000)))
    return _yt["tok"]


def yt_publish(ctx):
    vp = Path(ctx["video_path"])
    size = vp.stat().st_size
    desc = ctx["caption"].replace("<", "").replace(">", "")      # YouTube < > karakterlerini reddeder
    if "#shorts" not in desc.lower():
        desc += "\n\n#Shorts"
    meta = {"snippet": {"title": (ctx["title"].replace("<", "").replace(">", "").strip() or "Önce / sonra")[:95], "description": desc[:4900], "tags": ctx.get("tags", [])[:15], "categoryId": "26"},
            "status": {"privacyStatus": env("YT_PRIVACY", "public").lower(), "selfDeclaredMadeForKids": False}}
    tok = yt_token()
    _, hd = http("POST", "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                 json_body=meta, headers={"Authorization": f"Bearer {tok}", "X-Upload-Content-Type": "video/mp4",
                                          "X-Upload-Content-Length": str(size)}, want_headers=True)
    loc = hd.get("location")
    if not loc:
        raise ApiError("YouTube yükleme adresi alınamadı")
    d = http("PUT", loc, data=vp.read_bytes(), headers={"Content-Type": "video/mp4"}, timeout=900)
    vid = d.get("id")
    if not vid:
        raise ApiError("YouTube video kimliği dönmedi")
    return {"link": f"https://youtube.com/shorts/{vid}", "remote_id": vid}


def _strip_html(s):
    import html
    return html.unescape(re.sub(r"<[^>]+>", " ", s or "")).strip()


def yt_comments(vid):
    tok = yt_token()
    d = http("GET", "https://www.googleapis.com/youtube/v3/commentThreads?" + urllib.parse.urlencode(
        {"part": "snippet", "videoId": vid, "maxResults": 50, "order": "time", "textFormat": "plainText"}),
        headers={"Authorization": f"Bearer {tok}"})
    own = env("YT_CHANNEL_ID")
    out = []
    for it in d.get("items", []):
        top = it["snippet"]["topLevelComment"]
        s = top["snippet"]
        if own and s.get("authorChannelId", {}).get("value") == own:
            continue
        out.append({"id": top["id"], "author": s.get("authorDisplayName", ""), "text": _strip_html(s.get("textDisplay", ""))})
    return out


def yt_reply(remote_id, comment_id, text):
    tok = yt_token()
    http("POST", "https://www.googleapis.com/youtube/v3/comments?part=snippet",
         json_body={"snippet": {"parentId": comment_id, "textOriginal": text[:9000]}}, headers={"Authorization": f"Bearer {tok}"})


def yt_check():
    d = http("GET", "https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true",
             headers={"Authorization": f"Bearer {yt_token()}"})
    items = d.get("items", [])
    return "Bağlı: " + (items[0]["snippet"]["title"] if items else "kanal bulunamadı")


# ---------- Meta: Instagram + Facebook ----------
def graph():
    return "https://graph.facebook.com/" + env("META_GRAPH_VERSION", "v23.0")


def _q(**kw):
    return urllib.parse.urlencode(kw)


def ig_publish(ctx):
    if not ctx["video_url"].startswith("https://"):
        raise ApiError("Instagram videoyu herkese açık https adresinden çeker: .env içinde SITE_URL canlı site adresi olmalı.")
    tok, uid = env("META_ACCESS_TOKEN"), env("IG_USER_ID")
    cid = http("POST", f"{graph()}/{uid}/media", form={"media_type": "REELS", "video_url": ctx["video_url"],
                                                       "caption": ctx["caption"][:2200], "share_to_feed": "true", "access_token": tok})["id"]
    for _ in range(45):
        st = http("GET", f"{graph()}/{cid}?" + _q(fields="status_code", access_token=tok)).get("status_code")
        if st == "FINISHED":
            break
        if st in ("ERROR", "EXPIRED"):
            raise ApiError(f"Instagram video işleme hatası ({st})")
        time.sleep(8)
    else:
        raise ApiError("Instagram video işleme zaman aşımı")
    mid = http("POST", f"{graph()}/{uid}/media_publish", form={"creation_id": cid, "access_token": tok})["id"]
    link = http("GET", f"{graph()}/{mid}?" + _q(fields="permalink", access_token=tok)).get("permalink", "")
    return {"link": link, "remote_id": mid}


def fb_token():
    return env("FB_PAGE_TOKEN") or env("META_ACCESS_TOKEN")


def fb_publish(ctx):
    if not ctx["video_url"].startswith("https://"):
        raise ApiError("Facebook videoyu herkese açık https adresinden çeker: .env içinde SITE_URL canlı site adresi olmalı.")
    page = env("FB_PAGE_ID")
    d = http("POST", f"{graph()}/{page}/videos", form={"file_url": ctx["video_url"], "description": ctx["caption"][:5000],
                                                       "title": ctx["title"][:100], "access_token": fb_token()}, timeout=180)
    vid = d.get("id")
    if not vid:
        raise ApiError("Facebook video kimliği dönmedi")
    return {"link": f"https://www.facebook.com/{page}/videos/{vid}", "remote_id": vid}


def meta_comments_ig(mid):
    d = http("GET", f"{graph()}/{mid}/comments?" + _q(fields="id,text,username", limit=50, access_token=env("META_ACCESS_TOKEN")))
    return [{"id": x["id"], "author": x.get("username", ""), "text": x.get("text", "")} for x in d.get("data", [])]


def meta_reply_ig(mid, cid, text):
    http("POST", f"{graph()}/{cid}/replies", form={"message": text[:2000], "access_token": env("META_ACCESS_TOKEN")})


def meta_comments_fb(vid):
    d = http("GET", f"{graph()}/{vid}/comments?" + _q(fields="id,message,from", limit=50, access_token=fb_token()))
    page = env("FB_PAGE_ID")
    return [{"id": x["id"], "author": (x.get("from") or {}).get("name", ""), "text": x.get("message", "")}
            for x in d.get("data", []) if (x.get("from") or {}).get("id") != page]


def meta_reply_fb(vid, cid, text):
    http("POST", f"{graph()}/{cid}/comments", form={"message": text[:7000], "access_token": fb_token()})


def ig_check():
    d = http("GET", f"{graph()}/{env('IG_USER_ID')}?" + _q(fields="username", access_token=env("META_ACCESS_TOKEN")))
    return "Bağlı: @" + d.get("username", "?")


def fb_check():
    d = http("GET", f"{graph()}/{env('FB_PAGE_ID')}?" + _q(fields="name", access_token=fb_token()))
    return "Bağlı: " + d.get("name", "?")


# ---------- TikTok (Content Posting API) ----------
def tt_token():
    rt = KV_GET("tiktok_refresh") or env("TIKTOK_REFRESH_TOKEN")
    if rt and env("TIKTOK_CLIENT_KEY") and env("TIKTOK_CLIENT_SECRET"):
        d = http("POST", "https://open.tiktokapis.com/v2/oauth/token/",
                 form={"client_key": env("TIKTOK_CLIENT_KEY"), "client_secret": env("TIKTOK_CLIENT_SECRET"),
                       "grant_type": "refresh_token", "refresh_token": rt})
        if d.get("access_token"):
            if d.get("refresh_token"):
                KV_SET("tiktok_refresh", d["refresh_token"])   # TikTok yenileme anahtarını her seferinde değiştirir
            return d["access_token"]
        raise ApiError("TikTok token yenilenemedi: " + scrub(json.dumps(d)[:150]))
    if env("TIKTOK_ACCESS_TOKEN"):
        return env("TIKTOK_ACCESS_TOKEN")
    raise ApiError("TikTok token bilgisi eksik")


def tt_publish(ctx):
    vp = Path(ctx["video_path"])
    data = vp.read_bytes()
    size = len(data)
    if size > 64 * 1024 * 1024:
        raise ApiError("TikTok için video 64 MB'ı geçiyor")
    tok = tt_token()
    d = http("POST", "https://open.tiktokapis.com/v2/post/publish/video/init/",
             json_body={"post_info": {"title": ctx["caption"][:2000], "privacy_level": env("TIKTOK_PRIVACY", "SELF_ONLY").upper(),
                                      "disable_duet": False, "disable_comment": False, "disable_stitch": False},
                        "source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": size, "total_chunk_count": 1}},
             headers={"Authorization": f"Bearer {tok}"})
    data_d = d.get("data") or {}
    if not data_d.get("upload_url"):
        raise ApiError("TikTok başlatma hatası: " + scrub(json.dumps(d.get("error", d))[:200]))
    http("PUT", data_d["upload_url"], data=data, headers={"Content-Type": "video/mp4", "Content-Range": f"bytes 0-{size - 1}/{size}"},
         timeout=600)
    return {"link": "", "remote_id": "", "detail": f"TikTok'a gönderildi (işlem {data_d.get('publish_id', '?')}). "
            "Gizlilik: " + env("TIKTOK_PRIVACY", "SELF_ONLY").upper() + " (uygulama onayı alınmadan herkese açık olamaz)."}


def tt_check():
    tt_token()
    return "Token alındı (paylaşım izni TikTok uygulama onayına bağlıdır)"


# ---------- X (Twitter): bağlantılı metin gönderisi ----------
def x_publish(ctx):
    text = ctx["short"][:280]
    url = "https://api.x.com/2/tweets"
    hdr, _ = oauth1_header("POST", url, {}, env("X_API_KEY"), env("X_API_SECRET"), env("X_ACCESS_TOKEN"), env("X_ACCESS_SECRET"))
    d = http("POST", url, json_body={"text": text}, headers={"Authorization": hdr})
    tid = (d.get("data") or {}).get("id")
    if not tid:
        raise ApiError("X gönderi kimliği dönmedi")
    return {"link": f"https://x.com/i/status/{tid}", "remote_id": tid}


def x_check():
    url = "https://api.x.com/2/users/me"
    hdr, _ = oauth1_header("GET", url, {}, env("X_API_KEY"), env("X_API_SECRET"), env("X_ACCESS_TOKEN"), env("X_ACCESS_SECRET"))
    d = http("GET", url, headers={"Authorization": hdr})
    return "Bağlı: @" + (d.get("data") or {}).get("username", "?")


# ---------- platform kaydı ----------
PLATFORMS = {
    "youtube": dict(label="YouTube (Shorts)", need=["YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"],
                    publish=yt_publish, comments=yt_comments, reply=yt_reply, check=yt_check),
    "instagram": dict(label="Instagram (Reels)", need=["META_ACCESS_TOKEN", "IG_USER_ID"],
                      publish=ig_publish, comments=meta_comments_ig, reply=meta_reply_ig, check=ig_check),
    "facebook": dict(label="Facebook sayfası", need=["FB_PAGE_ID", "FB_PAGE_TOKEN veya META_ACCESS_TOKEN"],
                     publish=fb_publish, comments=meta_comments_fb, reply=meta_reply_fb, check=fb_check),
    "tiktok": dict(label="TikTok", need=["TIKTOK_ACCESS_TOKEN (veya TIKTOK_CLIENT_KEY + TIKTOK_CLIENT_SECRET + TIKTOK_REFRESH_TOKEN)"],
                   publish=tt_publish, comments=None, reply=None, check=tt_check),
    "x": dict(label="X (Twitter)", need=["X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_SECRET"],
              publish=x_publish, comments=None, reply=None, check=x_check),
}
ORDER = ["youtube", "instagram", "facebook", "tiktok", "x"]   # X sona: diğerlerinin bağlantılarını metne koyar


def configured(key):
    if key == "facebook":
        return bool(env("FB_PAGE_ID") and fb_token())
    if key == "tiktok":
        return bool(env("TIKTOK_ACCESS_TOKEN") or (env("TIKTOK_CLIENT_KEY") and env("TIKTOK_CLIENT_SECRET")
                                                    and (env("TIKTOK_REFRESH_TOKEN") or KV_GET("tiktok_refresh"))))
    return all(env(n) for n in PLATFORMS[key]["need"])


def missing(key):
    if configured(key):
        return []
    if key == "facebook":
        return ([] if env("FB_PAGE_ID") else ["FB_PAGE_ID"]) + ([] if fb_token() else ["FB_PAGE_TOKEN veya META_ACCESS_TOKEN"])
    if key == "tiktok":
        return PLATFORMS[key]["need"]
    return [n for n in PLATFORMS[key]["need"] if not env(n)]
