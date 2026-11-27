# Türkiye 81 İl Gezi Rehberi — Ajan Çalışma Kuralları

Bu çalışma alanında çalışan tüm yapay zeka ajanları aşağıdaki kurallara kesin olarak uymak zorundadır.

## 1. Durum Takibi ve Veritabanı Disiplini
- `proje.db` dosyasına ASLA doğrudan SQL yazma veya dosyayı elle düzenleme.
- Tüm durum sorgulama ve güncelleme işlemlerini yalnızca `python betikler/durum.py` CLI aracı üzerinden yap.
- Bir oturumda en fazla **5 ilçe** işle. Her ilçe tamamlandığında önce doğrulayıcıyı çalıştır, ardından durumu güncelle.

## 2. İçerik ve Doğruluk Kuralları (Zamansız / Evergreen İlkesi)
- ASLA uydurma mekan, antik kent, doğal alan veya yöresel yemek adı üretme. Emin olmadığın hiçbir bilgiyi yazma.
- **Yasaklanan uçucu bilgiler:** Giriş ücretleri, müze kart fiyatları, çalışma saatleri, telefon numaraları, web adresleri, özel işletme (kafe, restoran, otel) tavsiyeleri ve "yeni açıldı / bu yıl" gibi tarihe bağlı ifadeler.
- **İzin verilen zamansız başlıklar:** Tarihçe, coğrafya, anıtsal yapılar, doğal alanlar, somut olmayan kültürel miras, yöresel mutfak (yemek adı ve özelliği, işletme adı olmadan), ideal ziyaret mevsimi ve genel ulaşım mantığı.
- Dil: Akıcı, editoryal dergi kalitesinde Türkçe. Klişe dolgu cümlelerinden ("eşsiz güzellikleriyle ziyaretçilerini bekliyor" vb.) kaçın.

## 3. Dosya Adlandırma ve Veri Formatı
- Klasör ve dosya adları yalnızca küçük harf ASCII slug formatındadır (`74_bartin`, `kurucasile.json`).
- JSON içeriklerinde tam UTF-8 Türkçe karakterler kullanılır (`Bartın`, `Kurucaşile`).
- Serbest Markdown raporu üretme; il ve ilçe verilerini yalnızca `sablonlar/semalar.py` içindeki Pydantic şemasına uygun JSON olarak yaz.

## 4. Zorunlu Aşama Sırası (State Machine)
Her ilçe şu sırayı atlamadan takip eder:
`bekliyor` -> `veri_hazir` -> `dogrulandi` -> `gorsel_onayli` (veya `gorsel_manuel`) -> `derlendi` -> `qa_gecti`

- `02_dogrula.py` onayı almayan hiçbir ilçe `dogrulandi` durumuna geçirilemez.
- Görsel lisans künyesi (`.meta.json`) bulunmayan hiçbir fotoğraf dergiye eklenemez.