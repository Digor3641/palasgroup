# PALAS GROUP web sitesi (FastAPI) - v0.1

Site + admin paneli tek uygulamada. Yönetim paneli müşteri menüsünde görünmez; adresi /admin.

## Windows'ta çalıştırma
1. Python 3.11+ kurulu olmalı (python.org, kurarken "Add to PATH" kutusunu işaretle).
2. Bu klasörde PowerShell aç:
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
3. `.env.example` dosyasını `.env` adıyla kopyala, ADMIN_PASSWORD ve SECRET_KEY'i doldur.
4. Çalıştır (PyCharm: run.py dosyasına sağ tık > Run; terminal: aşağıdaki komut):
   uvicorn app.main:app --reload
5. Tarayıcıda http://127.0.0.1:8000 aç. Admin: http://127.0.0.1:8000/admin

## Önemli
- Şifre `.env` dosyasında durur, kodda yazmaz. `.env` GitHub'a yüklenmez (.gitignore).
- Bu sürüm yerelde SQLite kullanır. Ücretsiz sunucuda dosyalar kalıcı olmadığından yayına
  almadan önce PostgreSQL + Cloudinary'e geçeceğiz (sonraki adım).
- KVKK metni taslaktır, avukata onaylat.

## v0.2 (Aşama 3 + 4)
- Bölümler: PALAS LIVING ve PALAS INDUSTRIAL (/living, /industrial), Projelerimiz, Hakkımızda, İletişim.
- SEO: robots.txt, sitemap.xml, sayfa başlıkları, işletme etiketi. Canlıya alınca .env içine SITE_URL yaz.
- CRM: müşteri kaydı (aynı telefon = aynı müşteri), talep durumu, takip tarihi, iletişim notları,
  Living/Industrial ayrımı, telefondan gelen talepleri elle ekleme.
- Yetki: ADMIN_PASSWORD = her şey, STAFF_PASSWORD = sadece CRM (satış).
- Eski palas.db dosyan varsa silme, uygulama otomatik yükseltir.

## v0.3 (Aşama 5: Command Center)
- Giriş sonrası yönetici "Genel durum" paneline düşer (/admin/panel). Satış kullanıcısı talepler sayfasına düşer.
- Üst menü: Genel durum, Talepler, Müşteriler, Teklifler, Projeler, Finans, Reklam, İçerik.
- Teklif: satış taslak hazırlar, müşteriye göndermek (fiyat onayı) sadece yönetici.
- Kabul edilen teklif tek tıkla projeye çevrilir; proje sayfasında gelir/gider ve kâr görünür.
- Finans: aylık gelir, gider, net; reklam harcaması reklam sayfasından girilir.
- Mobil menü (☰) kaydırılabilir, kaydırma çubuğu sol tarafta, Admin bağlantısı altta sabit.

## v0.4 (Aşama 5 tasarım güncellemesi)
- Yönetim paneli koyu temaya ve sol menülü yeni düzene geçti (referans görsele göre).
- Genel bakış: gerçek verilerle KPI kartları, 6 aylık talep trendi, hizmet dağılımı, reklam tablosu,
  son talepler, devam eden projeler (ilerleme %) ve kural tabanlı günlük öneriler.
- KVKK: aydınlatma bilgisi ile kampanya izni ayrıldı. Teklif için onay kutusu zorunlu değil,
  kampanya izni isteğe bağlı ve tarihle kaydediliyor. Metinleri avukata onaylat.
- Proje sayfasından ilerleme yüzdesi girilir.

## v0.5 (Aşama 7: Büyüme Motoru)
- Kaynak takibi: reklam linklerindeki gclid, fbclid ve utm_* etiketleri talebe otomatik işlenir.
- Büyüme analizi (/admin/buyume): kanal bazında talep, teklif, kazanılan, harcama, talep başı maliyet,
  kazanç başı maliyet, getiri. Bölge ve kampanya dökümü.
- Potansiyel müşteri listesi (/admin/potansiyel): firma ekleme, CSV ile toplu yükleme, takip tarihi,
  talebe çevirme. Sistem otomatik mesaj göndermez.
- İçerik planı (/admin/icerik-plani): hazır şablonlardan taslak, paylaşım takvimi.
- Dış servis bağlantıları için bkz. docs/entegrasyon-hazirlik.md

## v0.7 (Aşama 8 + 9 + açılış hikâyesi)
- Ana sayfa: kaydırdıkça gelişen sinematik açılış (çelik iskelet çizilir, duvar boyanır, süreç adımları). Animasyonları
  kapatma düğmesi ve "hareketi azalt" ayarına saygı var. (Bu açılış sahneleri kurumsal yenilemede kaldırıldı.)
- Aşama 8: kalem kalem teklif (KDV, tahmini maliyet, kâr marjı), müşteriye yazdırılabilir teklif, tahmini/gerçekleşen
  maliyet karşılaştırması, ödeme planı ve tahsilat takibi, yönetim raporları, Excel için CSV.
- Aşama 9: canlıda zayıf şifreyle açılmama, başka siteden POST engeli, güvenlik başlıkları, /saglik, 404 sayfası,
  yedek indirme (veritabanı + görseller). Bkz. docs/yayin-rehberi.md ve deploy/ klasörü.
- Medya: yüklenen fotoğraf/videodan tek tıkla paylaşım taslağı.
- tools/video_hazirla.py: klipleri dikey Reels formatına getirir (ffmpeg gerekir).

## v0.8 (AI Core)
- /admin/ai: 7 ajan (içerik, yayın, reklam, cevap, satış, finans, analiz) + onay kuyruğu + işlem kaydı.
- Ajanlar sadece öneri üretir: para harcamaz, mesaj göndermez, paylaşım yapmaz, fiyat vermez.
  Dış etkili işleri yönetici yapar ve "Yaptım" der. Ajanlar tek tek açılıp kapatılabilir.
- Reklam taslağı bütçe önermez; .env içinde AD_DAILY_CAP_TL tanımlıysa onu üst sınır olarak yazar.
- Henüz dil modeli yok (sabit kurallar). Durum tablosu: docs/ajanlar-ve-acik-kaynak.md

## v0.9 (ücretsiz dil modeli katmanı)
- Isteğe bağlı: Gemini ücretsiz API veya yerel Ollama. Kapalıysa her şey şablonla çalışır.
- Koruma: kişisel veri içeren metin gönderilmez, günlük çağrı sınırı (LLM_DAILY_CAP), hata olursa şablona düşer.
- Kurulum: docs/ucretsiz-yapay-zeka-rehberi.md. Test: admin > AI Core > "Bağlantıyı dene".

## v1.0 (Önce/sonra stüdyosu, sosyal yayın, panel bildirimleri, yorum botu)
- Kalıcı galeri: panelden eklenen görseller `app/static/gallery/<bölüm>/<sekme>/` klasörüne ve `manifest.json`'a yazılır;
  uygulama açılışta bunları kategorilerine sırayla geri yükler. İsteğe bağlı GitHub'a otomatik tek commit (bkz. rehber).
- Admin > Önce / sonra: bir iş için 1'den fazla ÖNCE ve SONRA fotoğrafı, "video var mı?" sorusu ve 1'den fazla video. Sitede sekmede görünür.
- Video: ffmpeg ile dikey (1080x1920) önce/sonra videosu, açıklamayı "editör" yapay zekâsı yazar (kapalıysa şablon).
- Admin > Yayın merkezi: YouTube Shorts, Instagram Reels, Facebook, TikTok, X; onaylı veya otomatik paylaşım; bağlantılar Telegram'a (Yayın botu) gelir.
  Şifre yerine resmî API anahtarları kullanılır. Kurulum: docs/sosyal-yayin-rehberi.md
- Admin > Yorum botu: fiyat/teklif soran yorumculara kategoriye özel, senin yazdığın şablonla cevap; ciddi alıcı uyarısı ayrı Telegram botuna (Cevap botu).
  Editör ve cevap yapay zekâları ayrı anahtar/model kullanır.
- Yeni .env anahtarları için `.env.example` dosyasına bak. Yeni bağımlılık yok.

## API anahtarı denetimi (tools/anahtar_kontrolü.py)
`.env` içindeki anahtarların (nasıl alınacağı: docs/api-anahtarlari-rehberi.md) gerçekten çalışıp çalışmadığını (Gemini, YouTube, Instagram/Facebook, TikTok, X, GitHub) ve
şifre/SECRET_KEY gibi ayarların örnek ya da zayıf olup olmadığını denetler. Hiçbir anahtarı ekrana yazmaz, hiçbir şey paylaşmaz.
- Hepsini dene: `python tools/anahtar_kontrolü.py`
- Sadece bazılarını: `python tools/anahtar_kontrolü.py --sadece llm,youtube`
- İnternete çıkmadan sadece biçim kontrolü: `python tools/anahtar_kontrolü.py --cevrimdisi`
- Hata varsa çıkış kodu 1 olur. Ek kurulum gerekmez (sadece Python).
- TikTok yenileme token'ı varsayılan olarak denenmez (TikTok eskisini geçersiz kılabilir); gerekirse `--tiktok-yenile`.

## Site görselleri (admin > Site görselleri)
Ön yüzdeki fotoğraflar admin panelinden yönetilir: ana sayfa girişi (5'e kadar, geçişli), PALAS LIVING ve INDUSTRIAL kapakları
(ana sayfa kartı, kaydırma sahnesi, bölüm sayfası), çalışma şekli arka planı, Hakkımızda ve İletişim. Fotoğraf yüklemek, silmek,
sıralamak ve açıklama yazmak mümkündür. Fotoğraf yoksa o alan sade kalır. Çalışma bölümlerinin kapakları, o bölüme yüklenen
ilk fotoğraftan otomatik alınır. Dosyalar `app/static/gallery/_site/` altında durur ve galeri gibi GitHub'a yedeklenir.
Pillow kuruluysa fotoğraflar otomatik küçültülür ve konum bilgisi silinir (requirements.txt içinde).


## Ana sayfa portalı (Ana sayfa yönetimi)

Ana sayfa portal düzenindedir: üstte iki satırlı başlık + ikonlu menü, ortada slayt, solda "Hizmet Kategorileri", sağda "Hızlı Bağlantılar", altında güven rozetleri ve "Popüler Hizmetlerimiz". Kaydırma sahneleri (çelik, boya, çalışma şekli) bunun altında devam eder.

- **Admin > Ana sayfa yönetimi**: slayt, popüler hizmet kartları ve kampanyalar; ekle, düzenle (başlık, alt yazı, düğme, bağlantı, fotoğraf), sırala, gizle, sil. Kampanya yoksa "Kampanyalar" menüsü görünmez.
- Veriler `app/static/gallery/_site/portal.json` içindedir (GITHUB_TOKEN varsa yedeklenir).
- Yeni bölümler: PALAS METAL (`/metal`), PALAS ENGINEERING (`/engineering`), Genel Taahhüt (`/taahhut`). Metinleri `app/main.py` içindeki `DIV_INFO` bölümünde **taslaktır**, kendi işine göre düzelt.
- Yeni sayfalar: `/hizmetler`, `/kampanyalar`, `/ara?q=`; talep formu `/iletisim?tur=teklif|proje|kesif`.

### Tasarımcı geri bildirimi düzeltmeleri
- Tek ana çağrı: "Ücretsiz Keşif Talebi" (üst başlık, ince çubuk, mobil alt çubuk). Mobilde sabit alt çubuk: Ara / WhatsApp / Ücretsiz Keşif. Mobilde ikon menüsü gizlendi (menü ☰ içinde).
- Form kısaldı: ad, telefon, iş türü (keşifte gün). Semt ve mesaj "ayrıntı ekleyin" altında isteğe bağlı.
- Admin > Ana sayfa yönetimi: "Güven rakamları" ve "Referans logoları" alanları (boşsa görünmez; yalnızca gerçek bilgi gir).
- Bölge sayfaları: `/bolge/istanbul`, `/bolge/kocaeli`. `.env`: `ADDRESS` (adres, JSON-LD ve altbilgi), `GERI_DONUS_SOZU` (örn. "Bugün içinde").
