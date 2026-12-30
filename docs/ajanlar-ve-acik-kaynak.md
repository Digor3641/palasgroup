# Ajanlar: görev tanımı durumu ve açık kaynak değerlendirmesi

Bu belge, PALAS "Sosyal medya ve reklam ajanı" görev tanımındaki her maddenin şu an nerede durduğunu söyler.
Sistemdeki 7 ajan (AI Core sayfası) şu an SABİT KURALLARLA çalışır. Henüz dil modeli (yapay zekâ API'si) bağlı değildir.

## Görev tanımı maddeleri ve durum
| Madde | Durum |
|---|---|
| Gerçek olmayan referans/yorum/başarı üretme | VAR: Reklam taslağında "uydurmayın, sadece gerçek iş" uyarısı. Şablonlar sahte yorum içermez. |
| Platform bağlantıları (Instagram, Facebook, LinkedIn, TikTok, YouTube, Meta/Google Ads, Analytics) | YOK. Hiçbir dış hesaba bağlı değil. Gereken izinler docs/entegrasyon-hazirlik.md içinde. |
| Şifre isteme yasağı | VAR: Sistem hiçbir platform şifresi istemez. Bağlantılar ileride resmî yetkilendirmeyle yapılacak. |
| İçerik üretimi: metin, hashtag, hedef kitle | KISMEN: Şablonla metin ve etiket. Görsel üretimi yok. |
| İçerik üretimi: video | KISMEN: tools/video_hazirla.py (kırpma, birleştirme, yazı, ses dengesi). Yaratıcı kurgu yok. |
| Reklam planı: hedef bölge, kitle, metin, bütçe, hedef | KISMEN: Reklam Ajanı "durdurulmuş kurulum" taslağı hazırlar. Bütçe, sadece AD_DAILY_CAP_TL tanımlıysa ve üst sınır olarak yazılır. |
| "Reklam bütçesini kendiliğinden değiştirme" | VAR: Ajanın bütçeyi değiştirecek hiçbir kodu yok. |
| Müşteri talebi sınıflandırma ve CRM | VAR: Talep durumları, müşteri kaydı, Living/Industrial ayrımı. |
| Haftalık/aylık performans raporu | KISMEN: Büyüme analizi, raporlar, haftalık özet. Erişim/etkileşim/izlenme verisi yok (API gerekir). |
| Günlük yönetici raporu | KISMEN: Genel bakış paneli ve "bugünün önerileri". Ayrı günlük e-posta raporu yok. |
| Onay kuralı: paylaşım yayını | VAR: Ajan paylaşmaz, sadece "paylaşım günü geldi" hatırlatır. |
| Onay kuralı: kampanya başlatma | VAR: Ajan kampanya başlatmaz. |
| Onay kuralı: bütçe değişikliği | VAR: Ajan bütçe değiştirmez. |
| Onay kuralı: bağlayıcı teklif | VAR: Satış kullanıcısı teklifi gönderemez, sadece yönetici gönderebilir. Ajanlar fiyat/indirim sözü vermez. |
| Onay kuralı: müşteri verisini üçüncü tarafla paylaşma | VAR: Hiçbir üçüncü tarafla veri paylaşımı yok. |
| n8n / Postiz / Chatwoot | Aşağıda. |

## Açık kaynak projeler (dört sınıf)
| Proje | Sınıf | Neden |
|---|---|---|
| Meta Business SDK (Python, `facebook_business`) | DAHA SONRA, uyarlayarak kullan | Resmî Meta kütüphanesi. Önce Meta uygulaması, işletme doğrulaması ve izinler lazım. Lisansı standart açık kaynak değil, kendi platform lisansı: okunmalı. Önce sadece okuma (ads_read) ile başla. |
| n8n | DAHA SONRA | Lisans "Sustainable Use": kendi şirketin iç işleri için serbest, ama OSI açık kaynağı değil. PALAS DIGITAL ENGINE'i ileride başka işletmelere satarsan n8n'i ürünün içine koyamazsın. Şu an gerek yok: sistemin kendi iş akışı var. |
| Postiz (paylaşım planlama) | DAHA SONRA | AGPL-3.0: değiştirirsen ve ağ üzerinden sunarsan kaynak kodu paylaşma yükümlülüğü doğar. Kendi sunucuna kurarsan her platform için kendi geliştirici uygulamanı yapıp onay almalısın (Meta, YouTube, TikTok haftalar sürebilir). Ağır yığın (Node, PostgreSQL, iş akışı motoru): küçük sunucuya uymaz. Postiz Cloud ücretli seçenek. |
| Chatwoot (mesaj merkezi) | DAHA SONRA | Lisans ve güncel durumu burada doğrulanmadı. Kullanmadan önce kontrol edilmeli. |
| Resmî olmayan Instagram kütüphaneleri (parola ile giren, tarayıcı taklit eden) | KULLANMA | Hesap kapanma ve platform kuralı ihlali riski. Sadece resmî API. |
