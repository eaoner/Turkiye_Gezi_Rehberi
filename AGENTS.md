# Türkiye 81 İl Gezi Rehberi — Ajan Çalışma Anayasası

Bu çalışma alanında çalışan tüm yapay zeka ajanları aşağıdaki kurallara kesin olarak uymak zorundadır.

## 1. Python Ortamı ve Veritabanı Disiplini
- Terminaldeki TÜM Python komutlarını mutlaka `.\.venv\Scripts\python.exe` ile çalıştır (sistem Python'unu kullanma).
- `proje.db` dosyasına ASLA doğrudan SQL yazma veya dosyayı elle düzenleme.
- Tüm durum okuma ve güncelleme işlemlerini yalnızca `.\.venv\Scripts\python.exe betikler/durum.py` aracı üzerinden yap.
- Bir oturumda en fazla **5 ilçe** üret. Büyük illerde (11+ ilçe) 5'erli partiler halinde ilerle.

## 2. İçerik ve Doğruluk Kuralları (Zamansız / Evergreen İlkesi)
- ASLA uydurma mekan, antik kent, doğal alan veya yöresel yemek adı üretme. Emin olmadığın hiçbir bilgiyi yazma.
- **Kesin yasaklar:** Giriş ücretleri, bilet/müze kart fiyatları, çalışma saatleri, telefon numaraları, web adresleri, özel işletme (kafe, restoran, lokanta, otel, pansiyon) tavsiyeleri ve "yeni açıldı / bu yıl" gibi tarihe bağlı ifadeler.
- **Klişe yasağı:** "Eşsiz güzellik", "saklı cennet", "görmeden dönmeyin", "ziyaretçilerini bekliyor" gibi dolgu cümleleri kullanma.
- **İzin verilen başlıklar:** Tarihçe, coğrafya, anıtsal yapılar, doğal alanlar, kültürel miras, yöresel yemekler (yalnızca yemeğin adı ve özelliği; işletme adı olmadan), ideal mevsim ve genel ulaşım mantığı.
- **Dil:** Akıcı, sade ve editoryal dergi kalitesinde Türkçe.

## 3. Dosya Adlandırma ve Veri Formatı
- Klasör ve dosya adları yalnızca küçük harf ASCII slug formatındadır (`74_bartin`, `kurucasile.json`).
- JSON içeriklerinde tam UTF-8 Türkçe karakterler kullanılır (`Bartın`, `Kurucaşile`).
- Serbest Markdown raporu yazma; yalnızca `sablonlar/il_ozeti.schema.json` ve `sablonlar/ilce.schema.json` şemalarına birebir uyan JSON dosyaları üret.
- `kapak_baslik` alanının başına il adını tekrar ekleme (şablon gerekirse il adını otomatik ekler).
- Görsel arama alanlarına (`kapak_gorsel_sorgulari`, `gorsel_arama_terimleri`, mekanların `gorsel_arama_terimi`) genel ilçe adı yerine Wikimedia Commons'ta bulunabilir **somut mekan adları** yaz (ör. `"Safranbolu tarihi evler"`, `"Tokatlı Kanyonu"`).

## 4. Zorunlu Aşama Sırası (State Machine)
- **İlçeler:** `bekliyor` -> `veri_hazir` -> `dogrulandi` -> `gorsel_onayli` (veya `gorsel_manuel`) -> `derlendi` -> `qa_gecti`
- **İller:** `bekliyor` -> `ozet_hazir` -> `ozet_dogrulandi` -> `derlendi` -> `qa_gecti`
- `02_dogrula.py` onayı almayan hiçbir dosya sonraki aşamaya geçemez.
- Lisans künyesi (`.meta.json`) bulunmayan hiçbir görsel dergiye eklenemez.

## 5. Standart İl Üretim Protokolü (Adım Adım)
Bir ile başlamadan önce şu kaynakları mutlaka oku:
1. `.\.venv\Scripts\python.exe betikler/durum.py --json il <PLAKA>` (resmi ad, slug ve Q-ID'ler)
2. `sablonlar/il_ozeti.schema.json` ve `sablonlar/ilce.schema.json`
3. Varsa `kaynaklar/bolgeler/` klasöründeki ilgili bölge özet dosyası (`.md`)

Üretim sırası sabittir:
1. **JSON Üretimi:** `iller/<PLAKA>_<slug>/il_ozeti.json` ve ilçe dosyalarını (`ilceler/<ilce_slug>.json`) yaz. Büyük illerde yalnızca sıradaki 5 ilçeyi yazıp `02_dogrula.py --plaka <PLAKA> --guncelle --kati` ile doğrula ve oturumu temiz bitir.
2. **Tek Komutlu Üretim Hattı:** İlin tüm ilçe JSON'ları tamamlandığında aşağıdaki tek komutu çalıştır (sırayla doğrulama, görsel çekme, sıkıştırma, HTML/PDF derleme ve otomatik QA yapar):
   `.\.venv\Scripts\python.exe betikler/07_il_hatti.py --plaka <PLAKA>`
   Hata çıkarsa ilgili JSON dosyasını düzeltip komutu 0 hata alana kadar tekrar çalıştır.
3. **Görsel Kalite Denetimi:** `iller/<PLAKA>_<slug>/gorseller/islenmis/*.jpg` fotoğraflarını tek tek incele. Sıradan apartman, elektrik direği, kamyon, dikenli tel, harita, filigran veya başka şehir fotoğrafı varsa ilgili ilçe JSON'undaki görsel sorgularını daha özgül mekan adlarıyla güncelle ve şu komutla yenile:
   `.\.venv\Scripts\python.exe betikler/07_il_hatti.py --plaka <PLAKA> --yenile-gorsel`
   Uygun görsel bulunamayan ilçeyi `durum.py guncelle` ile `gorsel_manuel` olarak işaretle.
4. **Sayfa Önizleme Kontrolü:** `iller/<PLAKA>_<slug>/cikti/qa_onizleme/*.png` görsellerini incele; kapak, sayfa numarası, taşma veya kesilen başlık sorunu olmadığını doğrula.
5. **Raporlama:** İşlem sonunda `.\.venv\Scripts\python.exe betikler/durum.py il <PLAKA>` çıktısını kullanıcıya sun.