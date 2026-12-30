# Yayına alma rehberi (Aşama 9)

DURUM: Bu rehberdeki sunucu adımlarını gerçek bir sunucuda deneyemedim. İlk kurulumda hata çıkarsa
çıktısını gönder, birlikte düzeltelim. Uygulama kodunun testleri ise geçiyor (126 kontrol).

## Barındırma seçimi
Uygulama SQLite kullanıyor, yani verinin kalıcı bir diskte durması gerekir.
- Render ücretsiz plan: dosya sistemi kalıcı DEĞİL. Veritabanı ve yüklenen görseller kaybolur. Uygun değil.
- Oracle Cloud "Always Free" sanal sunucu: gerçek, kalıcı diskli sunucu, ücretsiz. Kredi kartıyla doğrulama ister;
  2026'da ücretsiz kapasite düşürüldü, boşta kalan sunucular geri alınabiliyor. Yedeği başka yere de al.
- Küçük ücretli sunucu (aylık yaklaşık 3-6 dolar/euro): en az sürprizli seçenek. Kalıcı disk, hep açık.
Önerim: ilk 1-2 ay Oracle ile dene ya da ücretli küçük sunucu al, gece yedeğini her durumda kur.

## Kurulum (Ubuntu 22.04/24.04 sunucu)
1. Sunucuya SSH ile bağlan. Güvenlik duvarı: `sudo ufw allow OpenSSH && sudo ufw allow 80 && sudo ufw allow 443 && sudo ufw enable`
2. `sudo apt update && sudo apt install -y python3-venv caddy`
3. `sudo useradd -m -d /opt/palas -s /usr/sbin/nologin palas`
4. Proje dosyalarını `/opt/palas` içine kopyala (zip'i aç). `sudo chown -R palas:palas /opt/palas`
5. `sudo -u palas python3 -m venv /opt/palas/.venv && sudo -u palas /opt/palas/.venv/bin/pip install -r /opt/palas/requirements.txt`
6. `.env.production.example` dosyasını `/opt/palas/.env` olarak kopyala, doldur: `sudo chmod 600 /opt/palas/.env`
   Canlıda şifreler en az 10 karakter olmalı ve SECRET_KEY 32+ karakter olmalı, aksi halde uygulama bilerek açılmaz.
7. `sudo cp /opt/palas/deploy/palas.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now palas`
8. Kontrol: `curl http://127.0.0.1:8000/saglik` komutu `ok` yazmalı. Olmazsa: `sudo journalctl -u palas -n 50`
9. Alan adının A kaydını sunucu IP'sine yönlendir. `/opt/palas/deploy/Caddyfile` içindeki alan adını düzelt,
   `/etc/caddy/Caddyfile` olarak kopyala, `sudo systemctl reload caddy`. HTTPS otomatik gelir.
10. Gece yedeği: `sudo crontab -e` içine `0 3 * * * /opt/palas/deploy/yedek.sh` ekle. Admin panelindeki "Yedek" sayfasından da zip indirebilirsin.
11. Yedek geri yükleme testi: bir yedeği başka bir klasöre çıkarıp `python -c "import sqlite3;print(sqlite3.connect('palas.db').execute('select count(*) from leads').fetchone())"`
    Yedeği hiç denemediysen yedeğin yok demektir. İlk hafta mutlaka bir kez dene.

## Yayına almadan önce kontrol listesi
- [ ] Admin ve satış şifreleri benzersiz ve uzun (`cavit123` kullanma).
- [ ] KVKK aydınlatma metni ve çerez bilgilendirmesi avukat onaylı.
- [ ] Kendi telefonundan siteyi aç: ana sayfa kayıyor mu, teklif formu çalışıyor mu, admin girişi çalışıyor mu?
- [ ] Bir test talebi gir, CRM'de gör, teklif hazırla, projeye çevir, taksit oluştur, raporu aç.
- [ ] Yedeği indir ve aç.
- [ ] Animasyonlar yavaş bir telefonda takılıyorsa sayfadaki "Animasyonları kapat" düğmesi çalışıyor mu?
- [ ] Gerçek iş fotoğrafları yüklendi (konsept görsel, gerçek iş gibi gösterilmemeli).
- [ ] Hizmetler sayfasında sadece gerçekten verdiğin hizmetler var.
