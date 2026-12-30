# API anahtarları rehberi (hangi anahtar nereden, nereye)

Hepsi proje klasöründeki `.env` dosyasına yazılır (`.env.example` dosyasını kopyalayıp adını `.env` yap).
Satır biçimi: `ADI=değer` (tırnak ve boşluk yok). Canlı sunucuda aynı satırları host'un "Environment" ayarlarına gir.
Her adımdan sonra kontrol et: `python tools/anahtar_kontrolü.py` (anahtarları ekrana yazmaz).

Anahtarları kimseyle, bu sohbette bile paylaşma. Yanlışlıkla paylaştıysan sağlayıcının sayfasından iptal edip yenisini üret.

## Hangisini nereye?
| `.env` satırı | Ne yapar | Nereden |
|---|---|---|
| ADMIN_PASSWORD, SECRET_KEY | Panel şifresi, oturum anahtarı | Sen belirlersin. SECRET_KEY: `python -c "import secrets;print(secrets.token_hex(32))"` |
| PHONE, WA_NUMBER | Sitedeki telefon ve WhatsApp | Sen yazarsın (WA_NUMBER: 905320000000 biçiminde, + ve boşluk yok) |
| GEMINI_API_KEY | Editör yapay zekâ: video açıklaması, paylaşım metni | Aşağıda 1 |
| REPLY_GEMINI_API_KEY | Yorum botunun yapay zekâsı (editörden AYRI anahtar) | Aşağıda 1, ikinci anahtar |
| YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN | YouTube Shorts yükleme ve yorum cevabı | Aşağıda 2 |
| META_ACCESS_TOKEN, IG_USER_ID, FB_PAGE_ID | Instagram Reels, Facebook | Aşağıda 3 (zor) |
| TIKTOK_*, X_* | TikTok, X | docs/sosyal-yayin-rehberi.md (zor, onay ister) |
| GITHUB_TOKEN, GITHUB_REPO | Yüklenen fotoğrafları GitHub'a yedekler | Aşağıda 4 |

Düzenleyen (editör) ve cevap yazan yapay zekâ AYNI Google hesabından alınır ama İKİ ayrı anahtar olur; böylece biri limitine takılırsa diğeri etkilenmez.
Bildirimler artık Telegram'a değil, panelde **Admin > Bildirimler** sayfasına düşer. Telegram kaldırıldı.

## 1) Gemini anahtarı (yapay zekâ) , 5 dakika, ücretsiz katman var
1. aistudio.google.com adresine Google hesabınla gir.
2. Sol altta "Get API key" > "Create API key" (bir proje seç ya da yeni oluştur).
3. Anahtarı kopyala, `.env` içine `GEMINI_API_KEY=` satırına yapıştır.
4. İkinci bir anahtar daha oluştur, `REPLY_GEMINI_API_KEY=` satırına yaz (cevap yapay zekâsı kapalı kalsın istersen boş bırak).
5. Kontrol: `python tools/anahtar_kontrolü.py --sadece llm`

## 2) YouTube , 20-30 dakika, bir kez yapılır
1. console.cloud.google.com > üstten "Proje seç" > "Yeni proje" (ad: palas-site).
2. Sol menü "APIs & Services" > "Library" > **YouTube Data API v3** > "Enable".
3. "OAuth consent screen" (Google Auth Platform): Kullanıcı türü "External", uygulama adı yaz, e-postanı gir. Sonra "Publish app" ile durumu **Production** yap
   (Testing'de kalırsa token 7 günde ölür). Test kullanıcısı olarak kendi Gmail'ini de ekle.
4. "Credentials" > "Create credentials" > "OAuth client ID" > Application type: **Desktop app** > Create.
   Çıkan Client ID ve Client Secret'ı `.env` içinde `YT_CLIENT_ID=` ve `YT_CLIENT_SECRET=` satırlarına yaz.
5. Terminalde proje klasöründe: `python tools/youtube_token_al.py --env-yaz`
   Tarayıcı açılır; YouTube kanalının olduğu hesapla gir, "Doğrulanmamış uygulama" uyarısında "Gelişmiş > devam" de, izinleri onayla.
   Araç YT_REFRESH_TOKEN satırını `.env` içine kendisi yazar.
6. Kontrol: `python tools/anahtar_kontrolü.py --sadece youtube`
7. Not: Google, denetlenmemiş API projelerinden yüklenen videoları GİZLİ yapabilir. Videoyu YouTube Studio'dan elle "Herkese açık" yaparsın; kalıcı çözüm için YouTube API denetimi başvurusu gerekir.

## 3) Instagram + Facebook (Meta) , zor, en sona bırak
1. Instagram hesabın "Profesyonel" olmalı ve bir Facebook Sayfasına bağlı olmalı.
2. developers.facebook.com > uygulama oluştur (Business). İzinler: instagram_basic, instagram_content_publish, instagram_manage_comments, pages_show_list, pages_read_engagement, pages_manage_posts, pages_manage_engagement.
3. Uzun ömürlü token: Business Manager > Sistem kullanıcısı > token üret > `META_ACCESS_TOKEN`.
4. Graph API Explorer'da `me/accounts?fields=instagram_business_account` ile `IG_USER_ID` ve `FB_PAGE_ID` bulunur.
5. Ayrıntı: docs/sosyal-yayin-rehberi.md ve docs/entegrasyon-hazirlik.md.

## 4) GitHub (isteğe bağlı yedek)
github.com > Settings > Developer settings > Fine-grained tokens > yalnız bu depo, "Contents: Read and write". `GITHUB_TOKEN=` ve `GITHUB_REPO=kullanici/depo`.

## Önerilen sıra
1. ADMIN_PASSWORD, SECRET_KEY, PHONE, WA_NUMBER (site bununla çalışır)
2. Gemini (1 ve gerekirse 2. anahtar)
3. YouTube
4. Meta, TikTok, X: gerekirse, en son
