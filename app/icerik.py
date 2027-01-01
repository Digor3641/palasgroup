"""Sitenin kurumsal metinleri. Hizmet listesi ve başlıkları buradan düzeltilir."""

# Veritabanındaki kısa adlar (adres, galeri klasörü ve CRM bunlara bağlı) değişmez; sitede bu başlıklar görünür.
ETIKET = {
    "Boya Badana": "İç Mekân Boya ve Yüzey Uygulamaları",
    "Alçı Sıva": "Alçı Sıva ve Yüzey Düzenleme",
    "Dekoratif Boya": "Dekoratif Boya ve Özel Yüzey Uygulamaları",
    "Tadilat ve Yenileme": "Yapısal Yenileme ve Renovasyon",
    "İç Dekorasyon": "Mimari İç Mekân Dekorasyonu",
    "Klasik ve Neoklasik Dekorasyon": "Klasik ve Neoklasik Mimari Uygulamalar",
    "Mutfak ve Banyo Yenileme": "Mutfak ve Banyo Renovasyonu",
    "Kırım Söküm": "Kontrollü Kırım ve Söküm Uygulamaları",
    "Duvar İşleri": "Duvar ve Bölme Sistemleri",
    "Hazır Sıva": "Hazır Sıva Uygulamaları",
    "Şap": "Zemin Şap ve Tesviye Uygulamaları",
    "Isı Yalıtımı": "Isı Yalıtım Sistemleri",
    "Dış Cephe Mantolama ve Boyama": "Dış Cephe Mantolama ve Yenileme",
    "Seramik": "Seramik ve Fayans Kaplama Sistemleri",
    "Alçıpan Asma Tavan ve LED": "Alçıpan, Asma Tavan ve Aydınlatma Sistemleri",
    "Merdiven Boşluğu Boyama": "Merdiven ve Ortak Alan Boya Uygulamaları",
    "Kaynak İşleri": "Metal İmalat ve Kaynak Uygulamaları",
    "Genel Taahhüt": "Genel Taahhüt ve Proje Yönetimi",
}


def etiket(name):
    return ETIKET.get(name, name)


def _bolum(kisa, baslik, aciklama, items, foto):
    return {"tagline": kisa, "title": baslik, "lead": aciklama, "items": [i[0] for i in items], "links": items, "photo": foto}


# items: (görünen ad, hizmet sayfası adresi ya da None)
DIV_INFO = {
    "living": _bolum(
        "Konut, Villa ve İç Mekân Çözümleri", "Yaşam Alanlarınıza Değer Katıyoruz.",
        "PALAS LIVING olarak villa, konut ve ticari yaşam alanlarında estetik, fonksiyonellik ve nitelikli işçiliği bir araya "
        "getiriyoruz. İç dekorasyondan anahtar teslim yenilemeye kadar her projeyi ihtiyaçlarınıza özel, planlı ve kalite odaklı "
        "bir yaklaşımla ele alıyoruz.",
        [("İç Dekorasyon ve Mimari Uygulamalar", "ic-dekorasyon"), ("Boya ve Yüzey Uygulamaları", "boya-badana"),
         ("Sıva, Şap ve Zemin Hazırlığı", "alci-siva"), ("Seramik ve Kaplama Sistemleri", "seramik"),
         ("Alçıpan ve Asma Tavan Sistemleri", "alcipan-asma-tavan-ve-led"),
         ("Mutfak ve Banyo Renovasyonu", "mutfak-ve-banyo-yenileme"),
         ("Tadilat ve Anahtar Teslim Yenileme", "tadilat-ve-yenileme")], "villa-konut"),
    "industrial": _bolum(
        "Endüstriyel Yapılar ve Sanayi Çözümleri", "Endüstriyel Yapılar ve Sanayi Çözümleri",
        "Sanayi tesisleri ve kurumsal işletmeler için çelik yapı, bakım, onarım, imalat ve montaj çözümleri.",
        [("Çelik Konstrüksiyon Sistemleri", "celik-konstruksiyon"), ("Endüstriyel Bakım ve Onarım", "fabrika-bakim-ve-cati"),
         ("Depo ve Hangar Yapıları", "depo-ve-hangar"), ("Endüstriyel Çatı Sistemleri", "fabrika-cati-sistemleri"),
         ("Sandviç Panel ve Cephe Kaplama", "sandvic-panel-uygulamalari"), ("Fabrika Revizyon ve Yenileme", None)], "celik"),
    "metal": _bolum(
        "Metal İmalat ve Yapı Sistemleri", "Metal İmalat ve Yapı Sistemleri",
        "Endüstriyel ve mimari ihtiyaçlara özel metal imalat, kaynak ve montaj uygulamaları.",
        [("Metal Çit ve Kapı Sistemleri", "cit-ve-kapi-sistemleri"), ("Yatay Lamelli Panjur Çit Sistemleri", "cit-ve-kapi-sistemleri"),
         ("Çelik Platform ve Asma Kat", "celik-platform-ve-montaj"), ("Metal İmalat ve Kaynak", "kaynak-isleri"),
         ("Merdiven ve Korkuluk Sistemleri", None)], "platform"),
    "engineering": _bolum(
        "Mühendislik, Projelendirme ve Danışmanlık", "Teknik Planlama ve Proje Çözümleri",
        "Proje ihtiyaçlarının belirlenmesi, teknik değerlendirme, maliyet analizi ve uygulama koordinasyonu.",
        [("Mühendislik ve Projelendirme", "muhendislik-ve-proje"), ("Teknik Proje Danışmanlığı", "proje-danismanligi"),
         ("Saha Keşfi ve Ölçülendirme", None), ("Metraj ve Maliyet Analizi", None), ("Proje ve Uygulama Yönetimi", None)],
        "muhendislik"),
    "taahhut": _bolum(
        "Anahtar Teslim Projeler ve Proje Yönetimi", "Planlamadan Teslime, Tek Çatı Altında Profesyonel Çözümler.",
        "Endüstriyel yapılardan yaşam alanlarına kadar projelerinizi teknik planlama, uzmanlık, nitelikli işçilik ve koordineli "
        "uygulama anlayışıyla ele alıyoruz. Keşiften teslimata kadar bütün süreçlerde kaliteyi, şeffaflığı ve güveni esas alıyoruz.",
        [("Anahtar Teslim Projeler", "genel-taahhut"), ("Endüstriyel Taahhüt", None), ("Konut ve Villa Yenileme", None),
         ("Kurumsal Tadilat Projeleri", None), ("Malzeme ve İşçilik Organizasyonu", None),
         ("Proje ve Uygulama Yönetimi", None)], "taahhut"),
}

# (kart başlığı, açıklama, fotoğraf, hizmet adresi)
LIVING_KARTLAR = [
    ("Villa ve Konut Renovasyonu", "Yaşam alanlarına özel kapsamlı yenileme çözümleri.", "villa-konut", "tadilat-ve-yenileme"),
    ("Mimari İç Dekorasyon", "Modern, klasik ve neoklasik uygulamalar.", "ic-dekorasyon", "ic-dekorasyon"),
    ("Mutfak ve Banyo Tasarımı", "Estetik ve fonksiyonel yaşam alanları.", "mutfak-banyo", "mutfak-ve-banyo-yenileme"),
    ("Dekoratif Mimari Uygulamalar", "Duvar panelleri, sütunlar, kemerler ve nişler.", "dekoratif", "klasik-ve-neoklasik-dekorasyon"),
    ("Mermer ve Doğal Taş", "Estetik yüzey ve kaplama uygulamaları.", "mermer", "seramik"),
    ("Elektrik ve Aydınlatma", "Mekâna özel aydınlatma çözümleri.", "aydinlatma", "alcipan-asma-tavan-ve-led"),
    ("Cephe ve Yalıtım Sistemleri", "Yapı konforu ve dış cephe yenileme.", "cephe", "dis-cephe-mantolama-ve-boyama"),
    ("Anahtar Teslim Projeler", "Planlamadan teslimata bütünleşik uygulama.", "anahtar-teslim", "tadilat-ve-yenileme"),
]

SUREC = [
    ("Keşif ve İhtiyaç Analizi", "Proje alanının incelenmesi, müşteri beklentilerinin ve iş kapsamının belirlenmesi."),
    ("Teknik Planlama ve Teklif", "Uygulama yöntemlerinin, malzeme seçeneklerinin, maliyetlerin ve iş programının belirlenmesi."),
    ("Saha Hazırlığı ve Altyapı", "Kontrollü söküm, duvar, sıva, şap ve gerekli altyapı çalışmalarının yürütülmesi."),
    ("Yapısal ve Mimari Uygulamalar", "Yalıtım, cephe, kaplama, tavan ve dekorasyon çalışmalarının gerçekleştirilmesi."),
    ("Kalite Kontrol ve Son Kat Uygulamaları", "İşçilik, yüzey ve uygulama detaylarının kontrol edilmesi."),
    ("Proje Teslimi", "Tamamlanan çalışmaların müşteriyle birlikte değerlendirilmesi ve teslim edilmesi."),
]

NEDEN = [
    ("Güven ve Şeffaflık", "Açık iletişim ve yazılı teklif anlayışı."),
    ("Deneyimli Saha Ekibi", "Uzmanlık odaklı uygulama disiplini."),
    ("Kalite Odaklı Uygulama", "Her aşamada kontrollü çalışma."),
    ("Planlı Proje Yönetimi", "İş programına uygun koordinasyon."),
    ("Teknik Yaklaşım", "İhtiyaca uygun çözüm geliştirme."),
    ("Sürdürülebilir İş Birliği", "Uzun vadeli güven anlayışı."),
]
