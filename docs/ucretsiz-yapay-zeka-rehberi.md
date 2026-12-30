# Ücretsiz yapay zekâ kurulum rehberi

## Önce kural: neye ne gider
| İş | Kişisel veri var mı? | Nasıl çözülür |
|---|---|---|
| Gönderi metni fikri | Hayır (sadece hizmet adı) | Ücretsiz bulut modeli olur |
| Haftalık özet cümleleri | Hayır (sadece toplam sayılar) | Ücretsiz bulut modeli olur |
| Müşteriye cevap, teklif takibi, tahsilat hatırlatma | EVET (ad, telefon, tutar) | Şablon (şu an böyle) ya da kendi bilgisayarındaki yerel model |
Kodda bir koruma var: telefon, e-posta ve bağlantı benzeri içerik dil modeline gönderilmez, müşteri adı ve mesajı zaten hiç gönderilmez.

## Seçenek A: Google Gemini ücretsiz API (kolay, bulutta)
1. aistudio.google.com adresine Google hesabınla gir.
2. "Get API key" ile bir anahtar oluştur. Anahtarı kimseyle paylaşma, GitHub'a yükleme.
3. AI Studio'da hangi modellerin ücretsiz katmanda olduğuna bak, birinin adını kopyala (örn. "flash" sınıfı küçük model yeterli).
4. `.env` dosyasına ekle:
   LLM_PROVIDER=gemini
   GEMINI_API_KEY=anahtarın
   GEMINI_MODEL=kopyaladığın-model-adı
   LLM_DAILY_CAP=30
5. `run.py`'ı yeniden başlat, admin > AI Core > "Bağlantıyı dene". "Bağlantı çalışıyor" yazmalı.
Hata çıkarsa: 403 = anahtar yanlış/izin yok, 404 = model adı yanlış, 429 = ücretsiz kota doldu (ertesi gün tekrar dener, sistem şablona düşer).
Uyarı: Ücretsiz katmanda gönderdiğin metinler Google tarafından ürün geliştirmede kullanılabilir ve insanlar okuyabilir.

## Seçenek B: Ollama, kendi bilgisayarında yerel model (veri dışarı çıkmaz)
1. ollama.com adresinden Ollama'yı kur.
2. Bilgisayarının RAM'ine göre model seç: 8 GB RAM = küçük (yaklaşık 3-4 milyar parametre), 16 GB RAM = 7-9 milyar parametre.
   Terminalde: `ollama pull MODEL_ADI` (adı ollama.com/library sayfasından seç), `ollama list` ile kontrol et.
3. `.env`: LLM_PROVIDER=ollama ve OLLAMA_MODEL=MODEL_ADI
4. Önemli sınır: Ollama ile uygulama AYNI bilgisayarda olmalı (yerel çalıştırma). Uygulama internetteki küçük bir sunucudaysa oraya model kuramazsın.
5. Türkçe kalite model ve boyuta göre değişir, mutlaka denemeden güvenme.

## Hangisini kullanalım
Başlangıç: şablon ajanlar + Seçenek A (sadece kişisel olmayan metinler).
Müşteri verisine dokunan işlerde dil modeli kullanmak istersen: Seçenek B (16 GB RAM ile) ya da ücretli bir sağlayıcı ve avukat onayı.
