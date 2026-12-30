# Sosyal medya yayın rehberi (v1.0)

Araştırma/yazım tarihi: Aralık 2026. Platformlar kuralları ve ekranları sık değiştirir; adımlar takıldığında
her bölümün sonundaki resmî sayfa adına bak. Bu kodun platform bağlantıları, bu ortamda canlı hesaplara karşı
DENENEMEDİ. İlk kullanımda "Yayın merkezi > Bağlantıyı dene" ve önce ONAYLI mod ile başla.

## Neden kullanıcı adı + şifre yok?
Instagram, Facebook, TikTok, X ve YouTube botların şifreyle girişine izin vermez: 2 adımlı doğrulama, "şüpheli giriş"
kilidi ve hesap kapatma riski. Bunun yerine her platformun resmî API'si ve kendi verdiği anahtar (token) kullanılır.
Anahtarlar sadece `.env` dosyasında durur. Panelde sadece "hesap adı" (gösterim için) yazılır.

## Genel akış
1. Admin > Önce / sonra: sekmeyi seç, ÖNCE fotoğraflarını (1 veya daha fazla), SONRA fotoğraflarını (1 veya daha fazla)
   yükle. "Video var mı?" sorusuna Evet dersen video(lar) da yüklenir.
2. Set sitedeki sekmede görünür ve `app/static/gallery/` klasörüne + `manifest.json` dosyasına yazılır (kalıcı).
3. "Sosyal medya" seçimine göre: arka planda dikey video hazırlanır (ÖNCE kareleri, SONRA kareleri, varsa videolar,
   kapanışta firma + telefon), açıklama yazılır.
   - Onaylı mod: video hazır olunca Admin > Bildirimler'e düşer, panelde "Onayla ve paylaş" dersin.
   - Otomatik mod: doğrudan paylaşılır.
4. Her platformun bağlantısı ve açıklama Admin > Bildirimler'e düşer, ayrıca İçerik planına "paylaşıldı" olarak işlenir.
5. Yorum botu: gönderilerin altında fiyat/teklif soranlara senin şablonunla cevap verir, ciddi alıcı çıkarsa Admin > Bildirimler'e haber düşer.

## YouTube (Shorts)
1. console.cloud.google.com: proje aç > "YouTube Data API v3" etkinleştir.
2. OAuth onay ekranını ayarla. Yayın durumunu "Production" yap; "Testing" kalırsa yenileme anahtarı 7 günde ölür.
3. OAuth istemcisi oluştur (Web veya Desktop). Client ID ve Secret'ı `.env`'e yaz.
4. developers.google.com/oauthplayground: sağ üst dişli > "Use your own OAuth credentials" ile kendi ID/Secret'ını gir.
   Kapsamlar: `https://www.googleapis.com/auth/youtube.upload` ve `https://www.googleapis.com/auth/youtube.force-ssl`.
   Yetkilendir, "Exchange authorization code" ile REFRESH TOKEN'ı al > YT_REFRESH_TOKEN.
5. DİKKAT: Google, denetimden geçmemiş API projelerinden yüklenen videoları zorla GİZLİ yapabilir. Herkese açık
   yayın için YouTube API Services "audit" başvurusu gerekir (resmî YouTube API belgelerinde "Compliance Audits").
   Denetim bitene kadar videoyu YouTube Studio'dan elle herkese açık yapabilirsin.
6. Yorum cevabı için kapsam `youtube.force-ssl` yeterlidir.

## Instagram + Facebook (Meta)
1. Instagram hesabın "Profesyonel" (işletme) olmalı ve bir Facebook Sayfasına bağlı olmalı.
2. developers.facebook.com: uygulama oluştur (Business türü). Kendi hesabın için Standard Access yeterli, uygulama incelemesi gerekmez
   (bkz. docs/entegrasyon-hazirlik.md).
3. İzinler: `instagram_basic`, `instagram_content_publish`, `instagram_manage_comments`, `pages_show_list`,
   `pages_read_engagement`, `pages_manage_posts`, `pages_manage_engagement`.
4. Uzun ömürlü token üret (en rahatı Business Manager'da "Sistem kullanıcısı" token'ı; süresi dolmaz). META_ACCESS_TOKEN.
5. IG_USER_ID: Graph API Explorer'da `me/accounts?fields=instagram_business_account` sonucundaki Instagram hesap kimliği.
   FB_PAGE_ID: aynı listedeki sayfa kimliği.
6. ŞART: Instagram ve Facebook videoyu kendi sunucularından çekmez; SENİN sitenin herkese açık https adresinden indirir.
   Bu yüzden SITE_URL canlı adres olmalı (yerelde test için ngrok gibi bir tünel kullan).
7. Instagram Reels için video 9:16, en çok 90 sn olmalı. Kod 58 sn'yi geçmez.

## TikTok
developers.tiktok.com'da uygulama aç, "Content Posting API" ürününü ekle. Denetimden geçmemiş uygulamalar yalnızca
"SELF_ONLY" (sadece sen görürsün) paylaşabilir; herkese açık için TikTok'un uygulama denetimi gerekir. Token'ı
TIKTOK_ACCESS_TOKEN'a yaz (24 saat geçerli) ya da kalıcı çözüm olarak CLIENT_KEY + CLIENT_SECRET + REFRESH_TOKEN yaz;
kod token'ı kendisi yeniler. TikTok'ta yorum okuma/cevap bu sürümde YOK.

## X (Twitter)
developer.x.com: uygulama oluştur, izinleri "Read and Write" yap, ardından API Key/Secret ve Access Token/Secret üret
(izni değiştirdikten SONRA tekrar üret). Bu sürüm X'te video yüklemez; kısa metin + YouTube/Instagram bağlantısını
paylaşır (X video yükleme API'si ücretli katmana ve sık değişen kurallara bağlı). Ücretsiz katmanın aylık yazma sınırı düşüktür.
X'te yorum okuma/cevap YOK.

## Kalıcı galeri ve GitHub
- Görseller `app/static/gallery/<bölüm>/<sekme>/` içine yazılır, sıra ve başlıklar `manifest.json`'da durur.
  Uygulama her açılışta klasörü ve manifesti okuyup görselleri kendi sekmelerine sırayla koyar. Elle bir görseli
  doğru klasöre (örn. `app/static/gallery/living/boya-badana/foto.jpg`) atarsan o da sekmeye otomatik eklenir.
- Disk kalıcıysa (VPS, deploy/ klasörü) bu yeterlidir. Render ücretsiz gibi disk geçici ise: GITHUB_TOKEN
  (github.com > Settings > Developer settings > Fine-grained token, sadece bu depo, "Contents: Read and write"),
  GITHUB_REPO=kullanici/depo ve gerekirse GITHUB_PATH_PREFIX yaz. Her değişiklik 30 sn içinde TEK commit olarak
  GitHub'a gider; yeniden yayına alınınca dosyalar geri gelir. Videolar 20 MB'ı geçerse GitHub'a gönderilmez.
- Geçici diskte veritabanı da sıfırlanır (talepler, finans, yayın geçmişi). Gerçek kalıcılık için VPS veya PostgreSQL gerekir.
- Hazırlanan paylaşım videoları `app/static/renders/` içindedir ve 21 gün sonra otomatik silinir (GitHub'a gitmez).

## ffmpeg
Video üretimi için ffmpeg kurulu olmalı (Windows: ffmpeg.org > indir > bin klasörünü PATH'e ekle). Yazılar için Arial veya DejaVu
yazı tipi aranır; bulunamazsa FONT_PATH ver.

## Güvenlik notları
- `.env` dosyasını kimseyle paylaşma. Bir anahtarı yanlışlıkla paylaştıysan ilgili sitede hemen iptal edip yenisini üret.
- İlk denemede AUTO_PUBLISH=0 ve "onaylı" modla başla; test görsellerinin herkese açık paylaşılmasını önler.
- Cevap botu şablonu aynen gönderir. Şablona yazdığın fiyat bilgisini güncel tut.

## Sorun giderme (sık görülen hatalar)
| Belirti | Neden / çözüm |
|---|---|
| `Errno 10048 ... 127.0.0.1:8000` | 8000 portu dolu. PyCharm'da eski çalıştırmayı Stop et, ya da `.env`'ye `PORT=8001` yaz. |
| `No module named 'app.module_one'` | Python başka bir "app" paketini buluyor. Bu sürümde düzeltildi; `run.py` veya `app/main.py`'yi çalıştır. |
| "Video hazırlanamadı: ffmpeg kurulu değil" | ffmpeg kurulu değil ya da PATH'te değil. Kurup PyCharm'ı yeniden aç, ya da `.env`'ye FFMPEG_PATH ve FFPROBE_PATH yaz. |
| Videoda yazı yok | ffmpeg yazı filtresini (drawtext) desteklemiyor veya yazı tipi bulunamadı. "full" ya da "essentials" ffmpeg sürümünü indir, ya da FONT_PATH ver. Video yine de çıkar. |
| "görsel bozuk veya okunamıyor" | O fotoğraf yarım inmiş/bozuk. Atlanır, diğerleriyle video çıkar. Fotoğrafı yeniden yükle. |
| HEIC fotoğraf reddedildi | iPhone HEIC desteklenmiyor. JPG olarak dışa aktarıp yükle. |
| Instagram/Facebook "SITE_URL ... https" | Site canlı https adresinde değil. Yerelde bu iki platform çalışmaz. |
| YouTube video gizli kaldı | Denetimden geçmemiş API projeleri için Google bunu zorlar (YouTube bölümüne bak). |
| YouTube `invalid_grant` | Yenileme anahtarı süresi dolmuş (OAuth ekranı "Testing"deydi). "Production" yapıp yeniden al. |
| TikTok yalnızca sana görünüyor | Uygulama denetimi bitene kadar normal (SELF_ONLY). |
| X `403` / `Forbidden` | Uygulama izni "Read and Write" değil ya da izin değiştikten sonra anahtarlar yenilenmedi. |
| "database is locked" | Nadir; bekleme süresi 30 sn'ye çıkarıldı. Tekrar dene. |
| Panelde yeni menüler yok | Eski dosyalar karışmış olabilir; zip'in tamamını klasörün üstüne kopyalayıp sunucuyu yeniden başlat. |
