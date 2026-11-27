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

## 5. Teknik Çalıştırma ve Standart İl Üretim Protokolü
- Terminaldeki TÜM Python komutlarını mutlaka `.\.venv\Scripts\python.exe` ile çalıştır (sistem Python'unu kullanma).
- Bir il üzerine çalışmaya başlamadan önce şu 3 kaynağı oku:
  1. `.\.venv\Scripts\python.exe betikler/durum.py --json il <PLAKA>` (resmi ad, slug ve Q-ID listesi)
  2. `sablonlar/il_ozeti.schema.json`
  3. `sablonlar/ilce.schema.json`
- Her il için üretim sırası sabittir:
  1. `il_ozeti.json` ve tüm ilçe `.json` dosyalarını üret (her oturumda en fazla 5 ilçe; büyük illerde partiler halinde ilerle).
  2. `.\.venv\Scripts\python.exe betikler/02_dogrula.py --plaka <PLAKA> --guncelle --kati` çalıştır; tek bir hata veya klişe kalmayana kadar düzelt.
  3. `.\.venv\Scripts\python.exe betikler/03_gorsel_cek.py --plaka <PLAKA> --yenile --guncelle` ve `.\.venv\Scripts\python.exe betikler/04_gorsel_isle.py --plaka <PLAKA> --yenile` çalıştır.
  4. `iller/<PLAKA>_<slug>/gorseller/islenmis/*.jpg` görsellerini incele; konu dışı, filigranlı, harita veya hatalı mekan görseli varsa raporla. Onaylı ilçeleri `durum.py guncelle` ile `gorsel_onayli` yap.
  5. `.\.venv\Scripts\python.exe betikler/05_derle.py --plaka <PLAKA> --guncelle` ile HTML ve PDF üret.
  6. `.\.venv\Scripts\python.exe betikler/06_pdf_denetle.py --plaka <PLAKA> --onizleme --guncelle` ile otomatik QA yap ve `cikti/qa_onizleme/*.png` sayfalarını görsel taşma/hizalama açısından kontrol et.