# Entegrasyon hazırlık listesi (Aşama 7)

Bu sürümde hiçbir dış servise otomatik bağlantı YOK. Veriler elle ya da CSV ile girilir.
Aşağıdakiler, ileride bağlamak istersek gereken hesap ve izinlerdir. Araştırma tarihi: Aralık 2026.
Kurallar sık değişir, bağlamadan önce resmî sayfadan yeniden kontrol edilmeli.

## WhatsApp
- Şimdilik mevcut `wa.me` bağlantıları yeterli: ücretsiz, onay gerektirmez.
- Resmî WhatsApp Business API (Cloud API) mesaj başına ücretlidir. Müşteriyi ilk sen yazacaksan,
  Meta'nın önceden onayladığı şablon gerekir. Müşteri sana yazınca 24 saatlik pencere açılır.
- 1 Ekim 2026'dan itibaren müşteri mesajlarına yanıtlar aylık ilk 1.000 mesaj için ücretsiz, sonrası ücretli;
  hizmet (utility) şablonları da ücretli. Kampanya (marketing) şablonları her zaman ücretlidir.
- "WhatsApp'a tıkla" reklamından gelen konuşmalarda ilk günler ücretsiz pencere var.
- KURAL: Kampanya mesajı için İYS kaydı ve izin gerekir. Sistem kendiliğinden toplu mesaj atmayacak.

## Instagram
- Hesap "profesyonel" (işletme veya içerik üreticisi) olmalı.
- Sadece kendi hesabın için bir uygulama yapıyorsan Standard Access yeterli, Meta uygulama incelemesi gerekmez.
- Paylaşım API'si (instagram_content_publish izni) var, ama plan: önce elle paylaşım, bağlantıyı içerik planına yaz.

## Meta (Facebook/Instagram) reklam raporu
- Reklam istatistiklerini okumak için ads_read izni gerekir. Reklamı otomatik değiştirmek (ads_management) YAPMAYACAĞIZ.
- Başlangıç: Reklam Yöneticisi'nden CSV dışa aktar, harcamayı "Reklam harcaması" sayfasına gir.

## Google Ads
- API erişimi Cloud projesi bazında seviyelendiriliyor. Sadece rapor okuma kullanımı ayrı tanımlı.
- Başlangıç: Google Ads'ten aylık harcamayı elle gir. Reklam linkine `?utm_source=google` eklemene gerek yok,
  Google'ın otomatik etiketi (gclid) zaten tanınıyor (reklamda "otomatik etiketleme" açık olmalı).

## Kendi sitemizde kaynak takibi (çalışıyor)
- Reklam bağlantılarının sonuna ekle:
  - Google: `?utm_source=google&utm_medium=cpc&utm_campaign=gebze-boya`
  - Meta/Instagram: `?utm_source=meta&utm_medium=paid&utm_campaign=istanbul-tadilat`
- Ziyaretçi sonra form doldurursa talep kaynağı ve kampanya adı otomatik kaydedilir.
- Çerez notu: Bu bilgi, oturum çerezinde saklanır. Yayına almadan önce çerez bilgilendirmesini avukatla netleştir.

## Henüz araştırılmayanlar
- Google Analytics 4 / Search Console bağlantısı, Google İşletme Profili (yerel arama için ücretsiz).
