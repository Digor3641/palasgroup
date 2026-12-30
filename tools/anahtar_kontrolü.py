#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PALAS API anahtarı denetleyicisi: .env içindeki anahtarların SAĞLAM olup olmadığına bakar.

Neye bakar (her biri, uygulamanın kendi kullandığı değişken adlarıyla):
  llm       Gemini anahtarı + model adı (editör ve cevap yapay zekâsı AYRI), Ollama
  youtube   Client ID/Secret/Refresh token, yükleme ve yorum izinleri
  meta      Instagram + Facebook token'ı, hesap/sayfa kimliği, süre sonu, izinler
  tiktok    Access token (yenileme token'ı varsayılan olarak DENENMEZ, aşağıya bak)
  x         X (Twitter) 4 anahtarı ve "okuma + yazma" izni
  github    Kalıcı galeri için token, depo, dal, yazma izni
  uygulama  ADMIN_PASSWORD, SECRET_KEY, SITE_URL (örnek/zayıf değer var mı)
Ayrıca .env dosyasının kendisini denetler: BOM, aynı anahtarın iki kez yazılması, yazım hatası olan anahtar adları.

Kullanım (proje klasöründe):
  python tools/anahtar_kontrolü.py                    hepsini dener
  python tools/anahtar_kontrolü.py --sadece llm,x     sadece seçilenleri dener
  python tools/anahtar_kontrolü.py --cevrimdisi       internete çıkmaz, sadece biçim ve örnek değer kontrolü
  python tools/anahtar_kontrolü.py --env C:/yol/.env  başka bir .env dosyası
  python tools/anahtar_kontrolü.py --json             makine okunur çıktı

Güvenlik:
  - Hiçbir anahtar ekrana yazılmaz (hata metinlerinden de silinir). Anahtarlar sadece kendi resmî servisine gider.
  - Hiçbir şey paylaşılmaz, mesaj gönderilmez, veri değiştirilmez; sadece "ben kimim?" türü okuma istekleri yapılır.
  - TikTok "refresh token" kullanıyorsa ona DOKUNULMAZ: TikTok yenilemede eskisini geçersiz kılabilir.
    Yine de denemek istersen --tiktok-yenile ver (yeni token ekrana yazılır, .env'e elle koyman gerekebilir).

Çıkış kodu: 0 = hata yok (uyarı olabilir), 1 = en az bir anahtar hatalı, 2 = kullanım hatası.
Sadece standart kütüphane kullanır; ek kurulum gerekmez.
"""
import argparse
import base64
import calendar
import difflib
import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from http.client import HTTPException
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent

OK, HATA, UYARI, ATLA, BICIM = "ok", "hata", "uyarı", "atla", "biçim"


@dataclass
class Sonuc:
    grup: str
    ad: str
    durum: str
    mesaj: str


# ---------------------------------------------------------------------------------------------
# Gizli değerlerin ekrana sızmasını engelleme
# ---------------------------------------------------------------------------------------------
_GIZLI = set()
HASSAS_AD = re.compile(r"(TOKEN|SECRET|API_KEY|PASSWORD|REFRESH)", re.I)


def gizli_kaydet(ayar):
    for k, v in ayar.items():
        if v and len(v) >= 6 and HASSAS_AD.search(k):
            _GIZLI.add(v)
            _GIZLI.add(urllib.parse.quote(v, safe=""))
            _GIZLI.add(urllib.parse.quote(v))


def gizle(s):
    s = str(s)
    for v in sorted(_GIZLI, key=len, reverse=True):
        s = s.replace(v, "***")
    return s


def kisalt(s, n=170):
    s = re.sub(r"\s+", " ", gizle(s)).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


# ---------------------------------------------------------------------------------------------
# .env okuma (uygulamayla aynı kural: gerçek ortam değişkeni .env'den önceliklidir; boş değer = tanımsız)
# ---------------------------------------------------------------------------------------------
class Ayar:
    def __init__(self, d):
        self.d = d

    def get(self, k, varsayilan=""):
        v = (self.d.get(k) or "").strip()
        return v if v else varsayilan

    def var(self, k):
        return bool(self.get(k))


def env_oku(yol):
    """-> (değerler, dosya_sonuçları). Dosya yoksa değerler boş gelir."""
    degerler, notlar = {}, []
    if not yol.is_file():
        return degerler, notlar, False
    ham = yol.read_bytes()
    if ham.startswith(b"\xef\xbb\xbf"):
        notlar.append(Sonuc(".env dosyası", "BOM", UYARI,
                            "Dosya 'BOM'lu UTF-8' kaydedilmiş. İlk satırdaki anahtar adı bozulup okunmayabilir. "
                            "Not Defteri'nde 'Farklı kaydet > UTF-8' (BOM'suz) seç."))
    metin = ham.decode("utf-8-sig", "replace")
    try:
        from dotenv import dotenv_values  # uygulamayla birebir aynı ayrıştırma
        from io import StringIO
        degerler = {k: v for k, v in dotenv_values(stream=StringIO(metin)).items() if v is not None}
    except ImportError:
        for satir in metin.splitlines():
            s = satir.strip()
            if not s or s.startswith("#"):
                continue
            if s.startswith("export "):
                s = s[7:]
            if "=" not in s:
                continue
            k, v = s.split("=", 1)
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            else:
                v = re.sub(r"\s+#.*$", "", v)
            degerler[k.strip()] = v
    # aynı anahtar iki kez: sonuncusu geçerli olur (sık yapılan hata)
    gorulen = {}
    for satir in metin.splitlines():
        m = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$", satir)
        if m:
            gorulen.setdefault(m.group(1), []).append(m.group(2).strip())
    for k, vs in gorulen.items():
        if len(vs) > 1 and len(set(vs)) > 1:
            notlar.append(Sonuc(".env dosyası", k, UYARI,
                                f"{len(vs)} kez yazılmış ve değerleri farklı. Sadece SONUNCUSU geçerli olur; fazlasını sil."))
    return degerler, notlar, True


def bilinen_adlar():
    ad = {"TRUST_PROXY", "DB_PATH", "OLLAMA_URL", "OLLAMA_MODEL", "REPLY_OLLAMA_URL", "REPLY_OLLAMA_MODEL",
          "GITHUB_DEBOUNCE_SECONDS", "PORT"}
    ornek = KOK / ".env.example"
    if ornek.is_file():
        for s in ornek.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"\s*#?\s*([A-Z][A-Z0-9_]{2,})\s*=", s)
            if m:
                ad.add(m.group(1))
    return ad


def dosya_denetle(degerler):
    out = []
    bilinen = bilinen_adlar()
    if len(bilinen) < 20:      # .env.example yoksa yazım denetimi yapma
        return out
    for k in degerler:
        if k not in bilinen:
            yakin = difflib.get_close_matches(k, bilinen, n=1, cutoff=0.75)
            if yakin:
                out.append(Sonuc(".env dosyası", k, UYARI, f"Tanınmayan ad, kullanılmaz. Yazım hatası mı? Doğrusu: {yakin[0]}"))
    return out


# ---------------------------------------------------------------------------------------------
# HTTP (hata kodlarında istisna fırlatmaz, durum kodunu döndürür; ağ yoksa AgHatasi)
# ---------------------------------------------------------------------------------------------
class AgHatasi(Exception):
    pass


ZAMAN_ASIMI = 15


def http(method, url, *, headers=None, form=None, json_body=None):
    h = {"User-Agent": "palas-anahtar-kontrol/1.0", "Accept": "application/json", **(headers or {})}
    body = None
    if form is not None:
        body = urllib.parse.urlencode(form).encode("utf-8")
        h.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif json_body is not None:
        body = json.dumps(json_body).encode("utf-8")
        h.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=body, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=ZAMAN_ASIMI) as r:
            durum, ham, ust = r.status, r.read(), {k.lower(): v for k, v in r.headers.items()}
    except urllib.error.HTTPError as e:
        durum, ham, ust = e.code, e.read(), {k.lower(): v for k, v in e.headers.items()}
    except (urllib.error.URLError, TimeoutError, socket.timeout, HTTPException, OSError) as e:
        sebep = getattr(e, "reason", None) or e
        raise AgHatasi(kisalt(f"{type(sebep).__name__}: {sebep}")) from None
    try:
        veri = json.loads(ham) if ham else {}
    except ValueError:
        veri = {"raw": ham[:300].decode("utf-8", "replace")}
    if not isinstance(veri, dict):
        veri = {"liste": veri}
    return durum, veri, ust


def ag_sonucu(grup, ad, e, hata_say=False):
    """Ağ hatası anahtarın bozuk olduğu anlamına gelmez: varsayılan UYARI."""
    return Sonuc(grup, ad, HATA if hata_say else UYARI, f"Doğrulanamadı, sunucuya ulaşılamadı ({e}). İnternetini/güvenlik duvarını kontrol et.")


# ---------------------------------------------------------------------------------------------
# Ortak biçim kontrolleri
# ---------------------------------------------------------------------------------------------
YER_TUTUCU = re.compile(r"(buraya|xxx|değiştir|degistir|örnek|ornek|your[-_ ]|kullanici/depo-adi|alanadiniz|<[^>]*>|\.\.\.|"
                        r"EN-AZ-10|BASKA-UZUN|token_hex|^(none|null|todo|changeme)$)", re.I)


def deger_sorunu(deger, ascii_olmali=True):
    """Token benzeri bir değerde kopyalama hatası var mı? Sorun metni ya da None."""
    if YER_TUTUCU.search(deger):
        return "örnek/yer tutucu metin gibi görünüyor (gerçek değeri yazmamışsın)"
    if re.search(r"\s", deger):
        return "içinde boşluk veya satır sonu var (kopyalarken karışmış)"
    if deger[0] in "\"'“”‘’`" or deger[-1] in "\"'“”‘’`":
        return "başında/sonunda tırnak işareti var"
    if ascii_olmali and not deger.isascii():
        return "Türkçe/özel karakter içeriyor (kopyalarken bozulmuş)"
    return None


def eksikler(a, adlar):
    return [n for n in adlar if not a.var(n)]


def grup_sonuc(grup, ad):
    return lambda durum, mesaj: Sonuc(grup, ad, durum, mesaj)


# ---------------------------------------------------------------------------------------------
# 1) Yapay zekâ: Gemini / Ollama (editör ve cevap ayrı)
# ---------------------------------------------------------------------------------------------
MODEL_RE = re.compile(r"^[A-Za-z0-9._:-]{2,80}$")
GEMINI = "https://generativelanguage.googleapis.com/v1beta"


def llm_rol(a, rol, cevrimdisi, editor_anahtari=""):
    if rol == "editor":
        ad, prov_k, key_k, model_k = "Editör yapay zekâ", "LLM_PROVIDER", "GEMINI_API_KEY", "GEMINI_MODEL"
        o_url, o_model = a.get("OLLAMA_URL", "http://127.0.0.1:11434"), a.get("OLLAMA_MODEL")
    else:
        ad, prov_k, key_k, model_k = "Cevap yapay zekâsı", "REPLY_LLM_PROVIDER", "REPLY_GEMINI_API_KEY", "REPLY_GEMINI_MODEL"
        o_url = a.get("REPLY_OLLAMA_URL", a.get("OLLAMA_URL", "http://127.0.0.1:11434"))
        o_model = a.get("REPLY_OLLAMA_MODEL")
    s = grup_sonuc("Yapay zekâ", ad)
    prov, key, model = a.get(prov_k).lower(), a.get(key_k), a.get(model_k)

    if not prov:
        if key:
            return [s(UYARI, f"{key_k} dolu ama {prov_k} boş: yapay zekâ KAPALI, anahtar kullanılmıyor. Açmak için {prov_k}=gemini yaz.")]
        return [s(ATLA, "Kapalı (şablon metin kullanılır). Sorun değil.")]
    if prov not in ("gemini", "ollama"):
        return [s(HATA, f"{prov_k}='{prov}' tanınmıyor. 'gemini', 'ollama' veya boş olmalı (uygulama bunu kapalı sayar).")]

    if prov == "ollama":
        if not o_url.startswith(("http://", "https://")):
            return [s(HATA, "OLLAMA_URL http:// veya https:// ile başlamalı.")]
        if not MODEL_RE.match(o_model):
            return [s(HATA, "OLLAMA_MODEL boş ya da geçersiz (örn. llama3.2:3b). Uygulama yapay zekâyı sessizce kapatır.")]
        if cevrimdisi:
            return [s(BICIM, "Ayar biçimi uygun (canlı doğrulama yapılmadı).")]
        try:
            durum, veri, _ = http("GET", o_url.rstrip("/") + "/api/tags")
        except AgHatasi as e:
            return [s(HATA, f"Ollama'ya ulaşılamadı ({e}). Ollama çalışıyor mu? ('ollama serve')")]
        if durum != 200:
            return [s(HATA, f"Ollama beklenmedik cevap verdi (HTTP {durum}).")]
        adlar = [m.get("name", "") for m in veri.get("models", []) if isinstance(m, dict)]
        if o_model in adlar or f"{o_model}:latest" in adlar or any(n.split(":")[0] == o_model for n in adlar):
            return [s(OK, f"Ollama çalışıyor, '{o_model}' modeli kurulu.")]
        return [s(HATA, f"Ollama çalışıyor ama '{o_model}' modeli kurulu değil. Kurulu: {', '.join(adlar[:5]) or 'hiç model yok'}. "
                        f"Kurmak için: ollama pull {o_model}")]

    # gemini
    if not key:
        return [s(HATA, f"{prov_k}=gemini ama {key_k} boş. Uygulama yapay zekâyı sessizce kapatır, şablon metin kullanır.")]
    sorun = deger_sorunu(key)
    if sorun:
        return [s(HATA, f"{key_k} {sorun}.")]
    if not model:
        return [s(HATA, f"{model_k} boş (örn. gemini-2.5-flash). Uygulama yapay zekâyı sessizce kapatır.")]
    if not MODEL_RE.match(model):
        return [s(HATA, f"{model_k}='{model}' geçersiz: boşluk/özel karakter olmayan MODEL KİMLİĞİ yazılmalı (örn. gemini-2.5-flash). "
                        "Uygulama bu durumda yapay zekâyı sessizce kapatır.")]
    ek = []
    if rol == "reply" and editor_anahtari and key == editor_anahtari:
        ek.append(UYARI)
    paylasim = " Not: editörle AYNI anahtar, günlük kota ortak harcanır." if ek else ""
    if cevrimdisi:
        return [s(BICIM, "Ayar biçimi uygun (canlı doğrulama yapılmadı)." + paylasim)]
    try:
        durum, veri, _ = http("GET", f"{GEMINI}/models/{urllib.parse.quote(model, safe='')}", headers={"x-goog-api-key": key})
    except AgHatasi as e:
        return [ag_sonucu("Yapay zekâ", ad, e)]
    hata_metni = (veri.get("error") or {}).get("message", "") if isinstance(veri.get("error"), dict) else ""
    if durum == 200:
        yontem = veri.get("supportedGenerationMethods")
        if yontem and "generateContent" not in yontem:
            return [s(HATA, f"Anahtar geçerli ama '{model}' metin üretemiyor (generateContent desteklemiyor). Başka model seç.")]
        return [s(UYARI if ek else OK, f"Anahtar geçerli, model bulundu ({veri.get('displayName') or model})." + paylasim)]
    if durum == 400 and ("API_KEY_INVALID" in json.dumps(veri) or "API key not valid" in hata_metni):
        ipucu = "" if key.startswith("AIza") else " (anahtar normalde 'AIza' ile başlar, yanlış şey kopyalanmış olabilir)"
        return [s(HATA, "Anahtar GEÇERSİZ, Google reddetti." + ipucu + " aistudio.google.com/apikey adresinden yenisini üret.")]
    if durum in (400, 403):
        return [s(HATA, f"Google anahtarı kabul etmedi: {kisalt(hata_metni or veri)} (API kapalı, anahtar kısıtlı veya bölge engeli olabilir).")]
    if durum == 404:
        return [s(HATA, f"Anahtar geçerli ama '{model}' adlı model yok. aistudio.google.com model listesinden doğru kimliği yaz.")]
    if durum == 429:
        return [s(UYARI, "Anahtar geçerli görünüyor ama kota/hız sınırı doldu, sonra tekrar dene.")]
    return [s(UYARI, f"Beklenmedik cevap (HTTP {durum}): {kisalt(hata_metni or veri)}")]


def kontrol_llm(a, cevrimdisi, **_):
    return llm_rol(a, "editor", cevrimdisi) + llm_rol(a, "reply", cevrimdisi, a.get("GEMINI_API_KEY"))


# ---------------------------------------------------------------------------------------------
# 3) YouTube
# ---------------------------------------------------------------------------------------------
def kontrol_youtube(a, cevrimdisi, **_):
    s = grup_sonuc("YouTube", "YouTube (Shorts)")
    adlar = ["YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"]
    dolu = [n for n in adlar if a.var(n)]
    if not dolu:
        return [s(ATLA, "Boş, YouTube paylaşımı kapalı.")]
    if len(dolu) < 3:
        return [s(HATA, "Eksik: " + ", ".join(eksikler(a, adlar)) + ". Üçü birlikte doldurulmalı.")]
    for n in adlar:
        sorun = deger_sorunu(a.get(n))
        if sorun:
            return [s(HATA, f"{n} {sorun}.")]
    out = []
    gizlilik = a.get("YT_PRIVACY", "public").lower()
    if gizlilik not in ("public", "unlisted", "private"):
        out.append(Sonuc("YouTube", "YT_PRIVACY", HATA, f"'{gizlilik}' geçersiz: public, unlisted veya private yazmalı (yoksa YouTube yüklemeyi reddeder)."))
    if cevrimdisi:
        return [s(BICIM, "Biçim uygun (canlı doğrulama yapılmadı).")] + out
    try:
        d, v, _ = http("POST", "https://oauth2.googleapis.com/token",
                       form={"client_id": a.get("YT_CLIENT_ID"), "client_secret": a.get("YT_CLIENT_SECRET"),
                             "refresh_token": a.get("YT_REFRESH_TOKEN"), "grant_type": "refresh_token"})
        if d != 200 or not v.get("access_token"):
            hata = str(v.get("error", ""))
            if hata == "invalid_grant":
                return [s(HATA, "Yenileme token'ı (YT_REFRESH_TOKEN) GEÇERSİZ, iptal edilmiş veya süresi dolmuş. Google Cloud'da OAuth uygulaması "
                                "'Testing' modundaysa token 7 günde biter: 'In production' yapıp yeniden yetkilendir.")] + out
            if hata == "invalid_client":
                return [s(HATA, "YT_CLIENT_ID veya YT_CLIENT_SECRET YANLIŞ (Google istemciyi tanımadı).")] + out
            if hata == "unauthorized_client":
                return [s(HATA, "Bu istemci bu token'ı yenilemeye yetkili değil (token başka bir Client ID ile alınmış).")] + out
            return [s(HATA, f"Token yenilenemedi: {kisalt(v.get('error_description') or hata or v)}")] + out
        erisim = v["access_token"]
        izin_kisim = ""
        try:
            di, vi, _ = http("POST", "https://oauth2.googleapis.com/tokeninfo", form={"access_token": erisim})
            if di == 200:
                kapsamlar = str(vi.get("scope", "")).split()
                # tam "youtube" izni de yükleme ve yorumu kapsar
                tam = any(x.endswith("/auth/youtube") for x in kapsamlar)
                yukleme_ok = tam or any(x.endswith("/youtube.upload") for x in kapsamlar)
                yorum_ok = tam or any(x.endswith("/youtube.force-ssl") for x in kapsamlar)
                if not yukleme_ok:
                    out.append(Sonuc("YouTube", "İzin", HATA, "Token'da video YÜKLEME izni (youtube.upload) yok. Yetkilendirmeyi bu izinle yeniden yap."))
                if not yorum_ok:
                    out.append(Sonuc("YouTube", "İzin", UYARI, "Yorum okuma/cevaplama izni (youtube.force-ssl) yok: yorum botu YouTube'da çalışmaz."))
                izin_kisim = f" Yorum izni {'var' if yorum_ok else 'YOK'}."
        except AgHatasi:
            pass
        dc, vc, _ = http("GET", "https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true",
                         headers={"Authorization": f"Bearer {erisim}"})
    except AgHatasi as e:
        return [ag_sonucu("YouTube", "YouTube (Shorts)", e)] + out
    if dc == 200:
        items = vc.get("items") or []
        if items:
            return [s(OK, f"Bağlı kanal: {kisalt(items[0]['snippet']['title'], 50)}.{izin_kisim}")] + out
        return [s(UYARI, "Token geçerli ama bu hesapta kanal bulunamadı (marka hesabı mı? Yetkilendirmede doğru kanalı seç).")] + out
    hata = (vc.get("error") or {}) if isinstance(vc.get("error"), dict) else {}
    return [s(HATA, f"Token geçerli ama kanal okunamadı (HTTP {dc}): {kisalt(hata.get('message') or vc)}. "
                    "'YouTube Data API v3' projede etkin mi?")] + out


# ---------------------------------------------------------------------------------------------
# 4) Meta: Instagram + Facebook
# ---------------------------------------------------------------------------------------------
def meta_hata(v):
    e = v.get("error") if isinstance(v.get("error"), dict) else {}
    return e.get("code"), e.get("error_subcode"), str(e.get("message", ""))


def meta_cevir(grup, ad, durum, v, kimlik_adi):
    """Graph API hatasını Türkçe bir HATA/UYARI sonucuna çevirir."""
    kod, alt, msg = meta_hata(v)
    s = grup_sonuc(grup, ad)
    if kod == 190:
        neden = "süresi DOLMUŞ" if alt == 463 else "geçersiz kılınmış (şifre değişmiş/izin geri alınmış)" if alt in (460, 464, 467) else "geçersiz"
        return s(HATA, f"Access token {neden}. Yeni uzun ömürlü token üret.")
    if kod in (4, 17, 32, 613):
        return s(UYARI, "Hız sınırına takıldı, token büyük olasılıkla geçerli. Sonra tekrar dene.")
    if kod == 100:
        return s(HATA, f"{kimlik_adi} yanlış ya da bu token o kayda erişemiyor: {kisalt(msg, 110)}")
    if kod in (10, 200, 299):
        return s(HATA, f"Token'ın gerekli izni yok: {kisalt(msg, 110)}")
    return s(HATA, f"Graph API hatası (HTTP {durum}, kod {kod}): {kisalt(msg or v, 120)}")


def meta_token_bilgisi(graph, tok):
    """En iyi çaba: süre sonu ve izinler. Alınamazsa None (sessizce)."""
    try:
        d, v, _ = http("GET", f"{graph}/debug_token?" + urllib.parse.urlencode({"input_token": tok, "access_token": tok}))
    except AgHatasi:
        return None
    x = v.get("data")
    return x if d == 200 and isinstance(x, dict) and "is_valid" in x else None


def meta_sure_notu(bilgi):
    """(durum, metin) süre sonu için."""
    exp = bilgi.get("expires_at") or 0
    if not exp:
        return OK, "süresiz"
    gun = (exp - time.time()) / 86400
    if gun < 0:
        return HATA, "SÜRESİ DOLMUŞ"
    if gun < 14:
        return UYARI, f"{gun:.0f} gün sonra BİTİYOR, yenile"
    return OK, f"{gun:.0f} gün geçerli"


def kontrol_meta(a, cevrimdisi, **_):
    out = []
    ver = a.get("META_GRAPH_VERSION", "v23.0")
    if not re.fullmatch(r"v\d+\.\d+", ver):
        out.append(Sonuc("Meta", "META_GRAPH_VERSION", HATA, f"'{ver}' geçersiz: 'v23.0' gibi yazılmalı."))
        ver = "v23.0"
    graph = f"https://graph.facebook.com/{ver}"
    tok, ig_id, page_id, page_tok = a.get("META_ACCESS_TOKEN"), a.get("IG_USER_ID"), a.get("FB_PAGE_ID"), a.get("FB_PAGE_TOKEN")
    fb_tok = page_tok or tok

    # ----- Instagram
    s = grup_sonuc("Meta", "Instagram (Reels)")
    if not tok and not ig_id:
        out.append(s(ATLA, "Boş, Instagram paylaşımı kapalı."))
    elif not (tok and ig_id):
        out.append(s(HATA, "Eksik: " + ", ".join(eksikler(a, ["META_ACCESS_TOKEN", "IG_USER_ID"])) + ". İkisi birlikte doldurulmalı."))
    elif deger_sorunu(tok):
        out.append(s(HATA, f"META_ACCESS_TOKEN {deger_sorunu(tok)}."))
    elif not ig_id.isdigit():
        out.append(s(HATA, "IG_USER_ID sadece rakamlardan oluşmalı (kullanıcı adı DEĞİL, Instagram işletme hesabı sayısal kimliği)."))
    elif cevrimdisi:
        out.append(s(BICIM, "Biçim uygun (canlı doğrulama yapılmadı)."))
    else:
        try:
            d, v, _ = http("GET", f"{graph}/{ig_id}?" + urllib.parse.urlencode({"fields": "username", "access_token": tok}))
            bilgi = meta_token_bilgisi(graph, tok) if d == 200 else None
        except AgHatasi as e:
            out.append(ag_sonucu("Meta", "Instagram (Reels)", e))
        else:
            if d == 200:
                durum, msg = OK, f"Bağlı: @{v.get('username', '?')}."
                if bilgi:
                    sd, st = meta_sure_notu(bilgi)
                    durum = sd
                    msg += f" Token {st}."
                    izinler = set(bilgi.get("scopes") or [])
                    eksik = [p for p in ("instagram_content_publish",) if izinler and p not in izinler]
                    if eksik:
                        durum, msg = HATA, msg + f" EKSİK İZİN: {', '.join(eksik)} (paylaşım yapamaz)."
                    if izinler and "instagram_manage_comments" not in izinler:
                        durum = durum if durum == HATA else UYARI
                        msg += " Yorum izni (instagram_manage_comments) yok: yorum botu çalışmaz."
                out.append(s(durum, msg))
            else:
                out.append(meta_cevir("Meta", "Instagram (Reels)", d, v, "IG_USER_ID"))

    # ----- Facebook
    s = grup_sonuc("Meta", "Facebook sayfası")
    if not page_id and not page_tok:
        out.append(s(ATLA, "Boş, Facebook paylaşımı kapalı."))
    elif not (page_id and fb_tok):
        out.append(s(HATA, "Eksik: " + ("FB_PAGE_ID" if not page_id else "FB_PAGE_TOKEN veya META_ACCESS_TOKEN") + "."))
    elif deger_sorunu(fb_tok):
        out.append(s(HATA, f"Token {deger_sorunu(fb_tok)}."))
    elif not page_id.isdigit():
        out.append(s(HATA, "FB_PAGE_ID sadece rakamlardan oluşmalı (sayfa adı DEĞİL, sayısal sayfa kimliği)."))
    elif cevrimdisi:
        out.append(s(BICIM, "Biçim uygun (canlı doğrulama yapılmadı)."))
    else:
        try:
            d, v, _ = http("GET", f"{graph}/{page_id}?" + urllib.parse.urlencode({"fields": "name", "access_token": fb_tok}))
            bilgi = meta_token_bilgisi(graph, fb_tok) if d == 200 else None
        except AgHatasi as e:
            out.append(ag_sonucu("Meta", "Facebook sayfası", e))
        else:
            if d == 200:
                durum, msg = OK, f"Bağlı: {kisalt(v.get('name', '?'), 50)}."
                if bilgi:
                    sd, st = meta_sure_notu(bilgi)
                    durum = sd
                    msg += f" Token {st}."
                    izinler = set(bilgi.get("scopes") or [])
                    if izinler and "pages_manage_posts" not in izinler:
                        durum, msg = HATA, msg + " EKSİK İZİN: pages_manage_posts (video paylaşamaz)."
                out.append(s(durum, msg))
            else:
                out.append(meta_cevir("Meta", "Facebook sayfası", d, v, "FB_PAGE_ID"))
    return out


# ---------------------------------------------------------------------------------------------
# 5) TikTok
# ---------------------------------------------------------------------------------------------
TT_GIZLILIK = ("PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "SELF_ONLY")


def kontrol_tiktok(a, cevrimdisi, tiktok_yenile=False, **_):
    s = grup_sonuc("TikTok", "TikTok")
    acc, ck, cs, rt = (a.get(n) for n in ("TIKTOK_ACCESS_TOKEN", "TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_TOKEN"))
    if not any((acc, ck, cs, rt)):
        return [s(ATLA, "Boş, TikTok paylaşımı kapalı.")]
    out = []
    gizlilik = a.get("TIKTOK_PRIVACY", "SELF_ONLY").upper()
    if gizlilik not in TT_GIZLILIK:
        out.append(Sonuc("TikTok", "TIKTOK_PRIVACY", HATA, f"'{gizlilik}' geçersiz. Şunlardan biri olmalı: {', '.join(TT_GIZLILIK)}."))
    for n, v in (("TIKTOK_ACCESS_TOKEN", acc), ("TIKTOK_CLIENT_KEY", ck), ("TIKTOK_CLIENT_SECRET", cs), ("TIKTOK_REFRESH_TOKEN", rt)):
        if v and deger_sorunu(v):
            return [s(HATA, f"{n} {deger_sorunu(v)}.")] + out
    yenileme_tam = bool(ck and cs and rt)
    if not yenileme_tam and not acc:
        return [s(HATA, "Eksik. Ya TIKTOK_ACCESS_TOKEN, ya da TIKTOK_CLIENT_KEY + TIKTOK_CLIENT_SECRET + TIKTOK_REFRESH_TOKEN doldurulmalı. "
                        "Şu an dolu olanlar: " + ", ".join(n for n, v in (("ACCESS_TOKEN", acc), ("CLIENT_KEY", ck), ("CLIENT_SECRET", cs), ("REFRESH_TOKEN", rt)) if v))] + out
    if cevrimdisi:
        return [s(BICIM, "Biçim uygun (canlı doğrulama yapılmadı).")] + out

    if yenileme_tam:
        if not tiktok_yenile:
            return [s(UYARI, "Yenileme token'ıyla çalışıyor ama DOĞRULANMADI: TikTok yenilemede eski token'ı geçersiz kılabilir, canlı sistemini "
                             "bozmamak için dokunmadım. Yine de denemek için --tiktok-yenile ver.")] + out
        try:
            d, v, _ = http("POST", "https://open.tiktokapis.com/v2/oauth/token/",
                           form={"client_key": ck, "client_secret": cs, "grant_type": "refresh_token", "refresh_token": rt})
        except AgHatasi as e:
            return [ag_sonucu("TikTok", "TikTok", e)] + out
        if v.get("access_token"):
            yeni = v.get("refresh_token")
            mesaj = f"Yenileme token'ı çalışıyor (erişim token'ı {v.get('expires_in', '?')} sn geçerli)."
            if yeni and yeni != rt:
                return [s(UYARI, mesaj + " DİKKAT: TikTok YENİ bir yenileme token'ı verdi, eskisi artık geçersiz olabilir. "
                                 f".env'e şunu yaz: TIKTOK_REFRESH_TOKEN={yeni}")] + out
            return [s(OK, mesaj)] + out
        hata = str(v.get("error") or "")
        if hata in ("invalid_grant", "invalid_request") or "refresh" in str(v.get("error_description", "")).lower():
            return [s(HATA, "Yenileme token'ı GEÇERSİZ/süresi dolmuş (TikTok'ta yaklaşık 365 gün). Yeniden yetkilendir.")] + out
        if hata in ("invalid_client", "invalid_client_key"):
            return [s(HATA, "TIKTOK_CLIENT_KEY veya TIKTOK_CLIENT_SECRET YANLIŞ.")] + out
        return [s(HATA, f"Token yenilenemedi: {kisalt(v.get('error_description') or v)}")] + out

    try:
        d, v, _ = http("GET", "https://open.tiktokapis.com/v2/user/info/?fields=open_id,display_name",
                       headers={"Authorization": f"Bearer {acc}"})
    except AgHatasi as e:
        return [ag_sonucu("TikTok", "TikTok", e)] + out
    kod = str((v.get("error") or {}).get("code", "")) if isinstance(v.get("error"), dict) else ""
    if d == 200 and kod in ("", "ok"):
        isim = ((v.get("data") or {}).get("user") or {}).get("display_name", "")
        return [s(OK, f"Access token geçerli{(' (' + kisalt(isim, 30) + ')') if isim else ''}. TikTok erişim token'ları kısa ömürlüdür (yaklaşık 24 saat); "
                      "kalıcı çözüm için CLIENT_KEY/SECRET/REFRESH_TOKEN kullan.")] + out
    if kod == "scope_not_authorized":
        return [s(UYARI, "Token GEÇERLİ ama profil okuma izni yok (sorun değil). Video yükleme izni (video.publish/video.upload) ayrıca gerekir; "
                         "burada doğrulanamadı.")] + out
    if kod in ("access_token_invalid", "token_expired") or d == 401:
        return [s(HATA, "Access token GEÇERSİZ veya SÜRESİ DOLMUŞ (TikTok token'ları ~24 saat yaşar). Yenile ya da yenileme token'ına geç.")] + out
    return [s(HATA, f"TikTok hatası (HTTP {d}, {kod or '?'}): {kisalt((v.get('error') or {}).get('message') or v)}")] + out


# ---------------------------------------------------------------------------------------------
# 6) X (Twitter): OAuth 1.0a
# ---------------------------------------------------------------------------------------------
def pct(x):
    return urllib.parse.quote(str(x), safe="~")


def oauth1_baslik(method, url, params, ck, cs, tk, ts, nonce=None, zaman=None):
    oauth = {"oauth_consumer_key": ck, "oauth_nonce": nonce or secrets.token_hex(16), "oauth_signature_method": "HMAC-SHA1",
             "oauth_timestamp": str(zaman or int(time.time())), "oauth_token": tk, "oauth_version": "1.0"}
    tum = sorted((pct(k), pct(v)) for k, v in {**params, **oauth}.items())
    taban = "&".join([method.upper(), pct(url), pct("&".join(f"{k}={v}" for k, v in tum))])
    imza = base64.b64encode(hmac.new(f"{pct(cs)}&{pct(ts)}".encode(), taban.encode(), hashlib.sha1).digest()).decode()
    oauth["oauth_signature"] = imza
    return "OAuth " + ", ".join(f'{pct(k)}="{pct(v)}"' for k, v in sorted(oauth.items()))


def kontrol_x(a, cevrimdisi, **_):
    s = grup_sonuc("X", "X (Twitter)")
    adlar = ["X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_SECRET"]
    dolu = [n for n in adlar if a.var(n)]
    if not dolu:
        return [s(ATLA, "Boş, X paylaşımı kapalı.")]
    if len(dolu) < 4:
        return [s(HATA, "Eksik: " + ", ".join(eksikler(a, adlar)) + ". Dördü birlikte doldurulmalı.")]
    for n in adlar:
        if deger_sorunu(a.get(n)):
            return [s(HATA, f"{n} {deger_sorunu(a.get(n))}.")]
    if a.get("X_API_KEY") == a.get("X_ACCESS_TOKEN") or a.get("X_API_SECRET") == a.get("X_ACCESS_SECRET"):
        return [s(HATA, "API Key/Secret ile Access Token/Secret AYNI değer: ikisi ayrı çiftlerdir, yanlış kopyalanmış.")]
    if cevrimdisi:
        return [s(BICIM, "Biçim uygun (canlı doğrulama yapılmadı).")]
    url = "https://api.x.com/2/users/me"
    baslik = oauth1_baslik("GET", url, {}, a.get("X_API_KEY"), a.get("X_API_SECRET"), a.get("X_ACCESS_TOKEN"), a.get("X_ACCESS_SECRET"))
    try:
        d, v, ust = http("GET", url, headers={"Authorization": baslik})
    except AgHatasi as e:
        return [ag_sonucu("X", "X (Twitter)", e)]
    if d == 200:
        kullanici = (v.get("data") or {}).get("username", "?")
        seviye = ust.get("x-access-level", "")
        if seviye and "write" not in seviye:
            return [s(HATA, f"@{kullanici} bağlı ama izin yalnızca OKUMA ('{seviye}'): gönderi paylaşamaz. Uygulama izinlerini "
                            "'Read and write' yap, sonra Access Token'ı YENİDEN üret.")]
        return [s(OK, f"Bağlı: @{kullanici}." + (f" İzin: {seviye}." if seviye else ""))]
    ayrinti = kisalt(v.get("detail") or v.get("title") or v.get("raw") or v, 120)
    if d == 401:
        return [s(HATA, "Anahtarlar GEÇERSİZ (X reddetti). API Key/Secret ve Access Token/Secret aynı uygulamadan olmalı; "
                        "token yenilendiyse eskisi çalışmaz.")]
    if d == 403:
        return [s(HATA, f"Anahtarlar tanındı ama erişim yok: {ayrinti} (uygulama bir Project içinde değil, plan yetersiz veya izin eksik olabilir).")]
    if d == 402:
        return [s(UYARI, f"Anahtarlar geçerli görünüyor ama hesapta X API kredisi/planı yok: {ayrinti}")]
    if d == 429:
        return [s(UYARI, "Anahtarlar geçerli görünüyor ama hız sınırı doldu (ücretsiz planda çok düşük). Sonra tekrar dene.")]
    return [s(HATA, f"Beklenmedik cevap (HTTP {d}): {ayrinti}")]


# ---------------------------------------------------------------------------------------------
# 7) GitHub (kalıcı galeri)
# ---------------------------------------------------------------------------------------------
def kontrol_github(a, cevrimdisi, **_):
    s = grup_sonuc("GitHub", "Kalıcı galeri")
    tok, repo, dal = a.get("GITHUB_TOKEN"), a.get("GITHUB_REPO"), a.get("GITHUB_BRANCH", "main")
    if not tok:
        return [s(ATLA, "GITHUB_TOKEN boş, kalıcı galeri kapalı (görseller sadece sunucu diskinde kalır).")]
    sorun = deger_sorunu(tok)
    if sorun:
        return [s(HATA, f"GITHUB_TOKEN {sorun}.")]
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or YER_TUTUCU.search(repo):
        return [s(HATA, f"GITHUB_REPO='{repo}' geçersiz: 'kullanici/depo' biçiminde GERÇEK depo adı olmalı. "
                        "Uygulama bu durumda galeriyi GitHub'a göndermez.")]
    if cevrimdisi:
        return [s(BICIM, "Biçim uygun (canlı doğrulama yapılmadı).")]
    bas = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    try:
        d, v, ust = http("GET", "https://api.github.com/user", headers=bas)
        if d == 401:
            return [s(HATA, "Token GEÇERSİZ, süresi dolmuş veya silinmiş (GitHub 'Bad credentials' dedi).")]
        if d != 200:
            return [s(HATA, f"Token doğrulanamadı (HTTP {d}): {kisalt(v.get('message') or v)}")]
        kullanici = v.get("login", "?")
        bitis = ust.get("github-authentication-token-expiration", "")
        dr, vr, _ = http("GET", f"https://api.github.com/repos/{repo}", headers=bas)
        if dr == 404:
            return [s(HATA, f"Token geçerli ({kullanici}) ama '{repo}' deposu yok ya da token bu depoya erişemiyor "
                            "(ince ayarlı token'da bu depo 'Repository access' listesinde olmalı).")]
        if dr != 200:
            return [s(HATA, f"Depo okunamadı (HTTP {dr}): {kisalt(vr.get('message') or vr)}")]
        izin = vr.get("permissions") or {}
        if vr.get("archived"):
            return [s(HATA, f"'{repo}' deposu ARŞİVLENMİŞ (salt okunur), commit atılamaz.")]
        if izin and not (izin.get("push") or izin.get("admin")):
            return [s(HATA, f"Token geçerli ({kullanici}) ama '{repo}' için YAZMA izni yok. 'Contents: Read and write' izni ver.")]
        db, vb, _ = http("GET", f"https://api.github.com/repos/{repo}/branches/{urllib.parse.quote(dal, safe='')}", headers=bas)
    except AgHatasi as e:
        return [ag_sonucu("GitHub", "Kalıcı galeri", e)]
    if db == 404:
        return [s(HATA, f"Token ve depo tamam ama '{dal}' adlı dal yok (varsayılan dal: {vr.get('default_branch', '?')}). GITHUB_BRANCH'i düzelt.")]
    if db != 200:
        return [s(UYARI, f"Dal doğrulanamadı (HTTP {db}): {kisalt(vb.get('message') or vb)}")]
    durum, mesaj = OK, f"Bağlı: {kullanici} > {repo} ({dal})."
    if vb.get("protected"):
        durum, mesaj = UYARI, mesaj + " Dal KORUMALI: doğrudan commit reddedilebilir (PR zorunluysa galeri gönderimi hata verir)."
    if bitis:
        mesaj += f" Token bitiş tarihi: {bitis}."
        try:
            gun = (calendar.timegm(time.strptime(bitis[:19], "%Y-%m-%d %H:%M:%S")) - time.time()) / 86400
        except ValueError:
            gun = None
        if gun is not None and gun < 0:
            durum, mesaj = HATA, mesaj + " SÜRESİ DOLMUŞ."
        elif gun is not None and gun < 14:
            durum, mesaj = (UYARI if durum == OK else durum), mesaj + f" {gun:.0f} gün kaldı, yenile."
    return [s(durum, mesaj + (" (Yazma izni commit atılmadan kesin kanıtlanamaz; görünürde uygun.)" if durum == OK else ""))]


# ---------------------------------------------------------------------------------------------
# 8) Uygulama ayarları (çevrimdışı) + site adresi
# ---------------------------------------------------------------------------------------------
def kontrol_uygulama(a, cevrimdisi, **_):
    out = []
    canli = a.get("HTTPS_ONLY") == "1"
    siddet = HATA if canli else UYARI
    ek = "" if canli else " (yerelde sorun değil, canlıda uygulama açılmaz)"

    def ekle(ad, durum, mesaj):
        out.append(Sonuc("Uygulama", ad, durum, mesaj))

    parola = a.get("ADMIN_PASSWORD")
    if not parola:
        ekle("ADMIN_PASSWORD", siddet, "Boş: yönetici girişi çalışmaz" + ek + ".")
    elif YER_TUTUCU.search(parola):
        ekle("ADMIN_PASSWORD", siddet, "Örnek dosyadaki yer tutucu duruyor, gerçek bir şifre yaz" + ek + ".")
    elif len(parola) < 10:
        ekle("ADMIN_PASSWORD", siddet, "10 karakterden kısa" + ek + ".")
    else:
        ekle("ADMIN_PASSWORD", OK, "Uzunluk yeterli.")
    sk = a.get("SECRET_KEY")
    if not sk:
        ekle("SECRET_KEY", siddet, "Boş: her yeniden başlatmada oturumlar düşer" + ek + ". Üret: python -c \"import secrets;print(secrets.token_hex(32))\"")
    elif YER_TUTUCU.search(sk) or len(sk) < 32:
        ekle("SECRET_KEY", siddet, "Yer tutucu veya 32 karakterden kısa" + ek + ". Üret: python -c \"import secrets;print(secrets.token_hex(32))\"")
    else:
        ekle("SECRET_KEY", OK, "Uzunluk yeterli.")
    st = a.get("STAFF_PASSWORD")
    if st:
        if st == parola:
            ekle("STAFF_PASSWORD", siddet, "ADMIN_PASSWORD ile AYNI olamaz" + ek + ".")
        elif YER_TUTUCU.search(st) or len(st) < 10:
            ekle("STAFF_PASSWORD", siddet, "Yer tutucu veya 10 karakterden kısa" + ek + ".")
        else:
            ekle("STAFF_PASSWORD", OK, "Uzunluk yeterli.")

    site = a.get("SITE_URL").rstrip("/")
    meta_acik = (a.var("META_ACCESS_TOKEN") and a.var("IG_USER_ID")) or (a.var("FB_PAGE_ID") and (a.var("FB_PAGE_TOKEN") or a.var("META_ACCESS_TOKEN")))
    if site and (YER_TUTUCU.search(site) or not site.startswith(("http://", "https://"))):
        ekle("SITE_URL", HATA if meta_acik else UYARI, f"'{site}' geçersiz ya da örnek adres: 'https://gercekalanadi.com' gibi yazılmalı.")
    elif meta_acik and not site.startswith("https://"):
        ekle("SITE_URL", HATA, "Instagram/Facebook videoyu bu adresten çeker: boş ya da https olmayan SITE_URL ile paylaşım BAŞARISIZ olur.")
    elif site and meta_acik and not cevrimdisi:
        try:
            d, _, _ = http("GET", site + "/saglik")
            ekle("SITE_URL", OK if d == 200 else UYARI,
                 "Site internetten erişilebilir." if d == 200 else f"Site cevap verdi ama /saglik HTTP {d} döndü: Instagram videoyu çekemeyebilir.")
        except AgHatasi as e:
            ekle("SITE_URL", UYARI, f"Siteye internetten ulaşılamadı ({e}). Instagram/Facebook videoyu çekemez; site canlıda değilse normaldir.")
    elif site:
        ekle("SITE_URL", OK, "Biçim uygun.")
    return out


GRUPLAR = {"llm": kontrol_llm, "youtube": kontrol_youtube, "meta": kontrol_meta,
           "tiktok": kontrol_tiktok, "x": kontrol_x, "github": kontrol_github, "uygulama": kontrol_uygulama}
TAKMA = {"gemini": "llm", "ai": "llm", "yapayzeka": "llm", "instagram": "meta", "facebook": "meta", "twitter": "x", "app": "uygulama"}


# ---------------------------------------------------------------------------------------------
# Çıktı
# ---------------------------------------------------------------------------------------------
def simgeler():
    try:
        "✔✘".encode(sys.stdout.encoding or "ascii")
        return {OK: "✔", HATA: "✘", UYARI: "!", ATLA: "·", BICIM: "~"}
    except (UnicodeEncodeError, LookupError):
        return {OK: "OK", HATA: "X", UYARI: "!", ATLA: "-", BICIM: "~"}


def renkli_mi(renksiz):
    if renksiz or os.getenv("NO_COLOR") or not sys.stdout.isatty():
        return False
    if os.name == "nt":
        os.system("")       # Windows konsolunda ANSI renklerini açar
    return True


def yazdir(sonuclar, renk):
    sim = simgeler()
    kod = {OK: "32", HATA: "31;1", UYARI: "33", ATLA: "90", BICIM: "36"}

    def boya(durum, metin):
        return f"\033[{kod[durum]}m{metin}\033[0m" if renk else metin

    son = None
    for r in sonuclar:
        if r.grup != son:
            print(f"\n{r.grup}")
            son = r.grup
        print(f"  {boya(r.durum, sim[r.durum])} {r.ad}: {boya(r.durum, r.mesaj) if r.durum in (HATA, UYARI) else r.mesaj}")
    say = {d: sum(1 for r in sonuclar if r.durum == d) for d in (OK, BICIM, UYARI, HATA, ATLA)}
    print("\n" + "-" * 60)
    print(f"Çalışıyor: {say[OK]}   Biçim uygun: {say[BICIM]}   Uyarı: {say[UYARI]}   HATALI: {say[HATA]}   Boş/kapalı: {say[ATLA]}")
    if say[HATA]:
        print(boya(HATA, "Hatalı olanları düzeltmeden o özellik çalışmaz. Düzelttikten sonra bu aracı tekrar çalıştır."))
    elif say[UYARI]:
        print(boya(UYARI, "Hata yok ama uyarılara göz at."))
    elif say[OK] or say[BICIM]:
        print(boya(OK, "Dolu olan her şey sağlam görünüyor."))
    else:
        print("Hiçbir anahtar dolu değil (.env doğru yerde mi?).")


def calistir(ayar_sozlugu, secilen, cevrimdisi=False, tiktok_yenile=False, dosya_notlari=()):
    """Test edilebilir çekirdek: sonuç listesi döndürür."""
    a = Ayar(ayar_sozlugu)
    gizli_kaydet(ayar_sozlugu)
    with ThreadPoolExecutor(max_workers=8) as ex:
        isler = [ex.submit(GRUPLAR[g], a, cevrimdisi, tiktok_yenile=tiktok_yenile) for g in secilen]
        sonuclar = list(dosya_notlari)
        for j in isler:
            try:
                sonuclar += j.result()
            except Exception as e:  # bir kontrol çökerse diğerleri yine de gösterilsin
                sonuclar.append(Sonuc("Araç", "iç hata", UYARI, f"Bir kontrol çalışırken beklenmedik hata: {type(e).__name__}: {kisalt(e)}"))
    return sonuclar


def main(argv=None):
    global ZAMAN_ASIMI
    for akim in (sys.stdout, sys.stderr):
        try:
            akim.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="PALAS: .env içindeki API anahtarlarının sağlamlığını denetler.")
    ap.add_argument("--env", help="kullanılacak .env dosyası (varsayılan: proje klasöründeki .env)")
    ap.add_argument("--sadece", help="virgülle ayır: " + ", ".join(GRUPLAR))
    ap.add_argument("--cevrimdisi", action="store_true", help="internete çıkma, sadece biçim kontrolü yap")
    ap.add_argument("--tiktok-yenile", action="store_true", help="TikTok yenileme token'ını da dene (eskisini geçersiz kılabilir!)")
    ap.add_argument("--zaman-asimi", type=int, default=15, help="her istek için saniye (varsayılan 15)")
    ap.add_argument("--json", action="store_true", help="sonucu JSON olarak yaz")
    ap.add_argument("--renksiz", action="store_true")
    arg = ap.parse_args(argv)
    ZAMAN_ASIMI = max(3, arg.zaman_asimi)

    secilen = list(GRUPLAR)
    if arg.sadece:
        secilen = []
        for g in (x.strip().lower() for x in arg.sadece.split(",") if x.strip()):
            g = TAKMA.get(g, g)
            if g not in GRUPLAR:
                print(f"Bilinmeyen grup: {g}. Seçenekler: {', '.join(GRUPLAR)}", file=sys.stderr)
                return 2
            if g not in secilen:
                secilen.append(g)

    yol = Path(arg.env).expanduser() if arg.env else KOK / ".env"
    degerler, notlar, bulundu = env_oku(yol)
    if arg.env and not bulundu:
        print(f".env dosyası bulunamadı: {yol}", file=sys.stderr)
        return 2
    ayar = dict(degerler)
    bilinen = bilinen_adlar()
    for k, v in os.environ.items():       # uygulamayla aynı kural: gerçek ortam değişkeni .env'i ezer
        if k in degerler or k in bilinen:
            if k in degerler and v != degerler[k]:
                notlar.append(Sonuc(".env dosyası", k, UYARI, "Bilgisayarda/sunucuda AYNI ADLI bir ortam değişkeni var ve .env'deki değeri eziyor: "
                                    "uygulama .env'dekini değil onu kullanır. (Windows'ta 'Ortam Değişkenleri'ni kontrol et.) Aşağıdaki sonuçlar o değere göre."))
            ayar[k] = v
    if not arg.json:
        print(f".env dosyası: {yol if bulundu else str(yol) + ' (BULUNAMADI, sadece ortam değişkenleri kullanılıyor)'}")
        if arg.cevrimdisi:
            print("Çevrimdışı mod: internete çıkılmıyor, sadece biçim kontrolü yapılıyor.")
    dosya_notlari = notlar + dosya_denetle(degerler)
    sonuclar = calistir(ayar, secilen, arg.cevrimdisi, arg.tiktok_yenile, dosya_notlari)
    if arg.json:
        print(json.dumps([asdict(r) for r in sonuclar], ensure_ascii=False, indent=2))
    else:
        yazdir(sonuclar, renkli_mi(arg.renksiz))
    return 1 if any(r.durum == HATA for r in sonuclar) else 0


if __name__ == "__main__":
    sys.exit(main())
