# Türkiye 81 İl Gezi Rehberi — Otonom Editoryal Üretim Hattı

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![SQLite](https://img.shields.io/badge/Durum_Motoru-SQLite_WAL-003B57?logo=sqlite&logoColor=white)
![Pydantic](https://img.shields.io/badge/Veri_Do%C4%9Frulama-Pydantic_v2-E92063)
![Playwright](https://img.shields.io/badge/PDF_Motoru-Playwright_%2B_Paged.js-2EAD33)
![Kapsam](https://img.shields.io/badge/Kapsam-81_%C4%B0l_%7C_973_%C4%B0l%C3%A7e-B44B2C)

**Türkiye 81 İl Gezi Rehberi**, Türkiye'nin **81 ili ve 973 ilçesi** için zamansız (evergreen) içerik standartlarında, telifsiz görsellerle zenginleştirilmiş, hem tarayıcıda okunabilir **HTML/CSS** hem de baskı kalitesinde **A4 PDF** dergiler üreten hibrit ve durum takipli (stateful) bir otomasyon sistemidir.

Bu proje, yapay zeka ajanlarını yalnızca araştırma ve editoryal metin üretimi için kullanırken; veri doğrulama, durum yönetimi, telifsiz görsel işleme, sayfa mizanpajı ve kalite kontrol (QA) süreçlerinin tamamını sıfır token harcayan deterministik Python betikleriyle yürütür.

---

## Temel Özellikler

* **Doğrulanmış Resmi İdari Veri (`81 İl / 973 İlçe`):** Büyükşehir/merkez ayrımı yapılmış, ASCII dosya slug'ları ve **Wikidata Q-ID** eşleşmeleri temizlenerek sabitlenmiş merkezi veri seti (`veri/turkiye_il_ilce.csv`).
* **Atomik Durum Takibi (`SQLite WAL`):** Paralel ve kesintili çalışmalara dayanıklı `proje.db` veritabanı ve `durum.py` CLI aracı. Süreç dursa bile tam kalınan ilçeden devam eder.
* **Sıfır Uçucu Bilgi & Halüsinasyon Filtresi (`Pydantic`):** Giriş ücreti, çalışma saati, telefon, URL, özel işletme (kafe/restoran/otel) adları ve editoryal klişeleri otomatik reddeden katı JSON şema doğrulaması.
* **Telif ve Konum Korumalı Görsel Hattı:** Wikidata Q-ID + Wikimedia Commons API üzerinden yalnızca yüksek çözünürlüklü, yatay ve **Creative Commons / Kamu Malı** lisanslı fotoğrafları çeker. Diğer 80 il ve ilçeye ait sızıntı fotoğrafları çapraz filtreyle eler, **Pillow** ile 3:2 dergi oranında optimize eder (`~%85` boyut tasarrufu) ve otomatik lisans künyesi oluşturur.
* **Tek Kaynaktan Çift Dergi Çıktısı:** `Jinja2 + Playwright (Headless Chromium) + Paged.js` ile dinamik içindekiler sayfa numaralı, iki sütunlu mizanpajlı, kapaklı ve fotoğraf künyeli **81 HTML/CSS** + **81 A4 PDF**.
* **Otomatik PDF Kalite Kontrolü (`PyMuPDF`):** Kırık görsel, boş sayfa, kapak kayması, CSS bozulması, şablon sızıntısı ve boyut tavanı denetimi ile görsel QA önizlemeleri.
* **Tam Otonom Pilot (`08_otomatik_pilot.py`):** Google Antigravity CLI (`agy`) veya Gemini API üzerinden illeri sırayla işler, doğrulama hatalarını kendi kendine düzeltir, kota sınırlarında bekleyip devam eder ve QA geçen illeri otomatik Git'e kaydeder.

---

## Sistem Mimarisi ve Üretim Akışı

Her il ve ilçe `proje.db` içinde tanımlı durum makinesini (`bekliyor → veri_hazir → dogrulandi → gorsel_onayli/gorsel_manuel → derlendi → qa_gecti`) atlamadan takip eder:

```text
[veri/turkiye_il_ilce.csv (81 İl / 973 İlçe / Q-ID)]
                         │
                         ▼
         01_kurulum.py ──► proje.db (SQLite) + 81 İl Klasörü
                         │
                         ▼
   [AGENTS.md + NotebookLM Bölge Notları + JSON Şemaları]
                         │
                         ▼
      08_otomatik_pilot.py (Antigravity CLI / Gemini API)
      ├─► il_ozeti.json + ilceler/<slug>.json üretimi
      └─► 02_dogrula.py (Pydantic + Uçucu Bilgi/Klişe Kontrolü)
                         │
                         ▼
             07_il_hatti.py (Tek Komutlu Hat)
             ├─► 03_gorsel_cek.py  (Wikidata/Commons + Çapraz İl/İlçe Filtresi)
             ├─► 04_gorsel_isle.py (Pillow sRGB, 3:2 Kırpma, JPEG Sıkıştırma)
             ├─► 05_derle.py       (Jinja2 + Playwright + Paged.js -> HTML & PDF)
             └─► 06_pdf_denetle.py (PyMuPDF Otomatik QA + PNG Önizleme)
                         │
                         ▼
        [iller/<plaka>_<slug>/cikti/ -> .html + .pdf]
```

---

## Klasör Yapısı

```text
Turkiye_Gezi_Rehberi/
├── AGENTS.md                   # Yapay zeka ajanları için zorunlu çalışma anayasası
├── proje.db                    # SQLite merkezi durum ve işlem geçmişi veritabanı
├── veri/
│   └── turkiye_il_ilce.csv     # Temizlenmiş resmi 81 il ve 973 ilçe tablosu (Q-ID'li)
├── kaynaklar/
│   └── bolgeler/               # NotebookLM'den dışa aktarılan 7 bölge özet notları (.md)
├── sablonlar/
│   ├── semalar.py              # Pydantic v2 il ve ilçe veri doğrulama modelleri
│   ├── il_ozeti.schema.json    # Ajanlar için otomatik üretilen il JSON şeması
│   ├── ilce.schema.json        # Ajanlar için otomatik üretilen ilçe JSON şeması
│   ├── dergi.html              # Jinja2 dergi şablonu (ekran + baskı modu)
│   ├── dergi.css               # A4 @page kuralları, kapak, 2 sütunlu dergi tasarımı
│   └── paged.polyfill.js       # Yerel Paged.js (0.4.3) sayfalama motoru
├── betikler/
│   ├── 00_veri_cek.py          # Wikidata SPARQL il/ilçe veri çekici
│   ├── 00b_veri_denetle.py     # Resmi 973 ilçe sayısı karşılaştırma aracı
│   ├── 00c_veri_temizle.py     # Etiket temizleme ve 81/973 doğrulama betiği
│   ├── 01_kurulum.py           # 81 il klasör iskeleti ve proje.db kurucusu
│   ├── durum.py                # Atomik durum sorgulama ve güncelleme CLI aracı
│   ├── 02_dogrula.py           # Pydantic + proje.db çapraz doğrulayıcı
│   ├── 03_gorsel_cek.py        # Wikidata/Wikimedia Commons telifsiz görsel çekici
│   ├── 04_gorsel_isle.py       # Pillow sRGB ve dergi oranı optimizasyon betiği
│   ├── 05_derle.py             # Playwright + Paged.js HTML ve A4 PDF derleyici
│   ├── 06_pdf_denetle.py       # PyMuPDF otomatik PDF kalite kontrol (QA) aracı
│   ├── 07_il_hatti.py          # Tek il için 02 -> 06 tam üretim hattı orkestratörü
│   └── 08_otomatik_pilot.py    # 81 ili kesintisiz tamamlayan otonom üretim pilotu
└── iller/
    └── <plaka>_<il_slug>/      # Örn: 74_bartin/
        ├── il_ozeti.json       # Kapak, kimlik kartı, 2-3 günlük rota, mutfak özeti
        ├── ilceler/            # Her ilçe için doğrulanmış JSON dosyası
        ├── gorseller/          # ham/ ve islenmis/ (Git'ten hariç tutulur)
        └── cikti/              # Nihai .html, .pdf ve qa_onizleme/ (Git'ten hariç)
```

---

## Kurulum

### Gereksinimler
* **Python 3.11+**
* **Git**
* **Google Antigravity CLI (`agy`)** *(Google AI Pro kotası için)* veya **Gemini API Anahtarı** (`GEMINI_API_KEY`)

### 1. Depoyu Klonlayın ve Sanal Ortamı Kurun (Windows PowerShell)

```powershell
git clone https://github.com/eaoner/Turkiye_Gezi_Rehberi.git
cd Turkiye_Gezi_Rehberi

python -m venv .venv
.\.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
pip install pydantic jinja2 pillow requests playwright pymupdf
playwright install chromium
```

### 2. İskeleti ve Veritabanını Hazırlayın

Klonlanan projede `veri/turkiye_il_ilce.csv` hazırdır. Eksik alt klasörleri (görsel/çıktı dizinleri) tamamlamak için kurulum betiğini çalıştırın:

```powershell
python betikler/01_kurulum.py
```

---

## Kullanım

### İlerleme Durumunu Görüntüleme

```powershell
# Genel ve 7 bölge bazlı özet
python betikler/durum.py ozet

# Tek bir ilin ve ilçelerinin ayrıntılı durumu
python betikler/durum.py il 74
```

### Tam Otonom Pilot ile Üretim (81 İl)

```powershell
# Kuru test: Kota harcamadan sıradaki iş listesini gör
python betikler/08_otomatik_pilot.py --kuru-calistir

# Antigravity CLI (Google AI Pro) ile tek il testi
python betikler/08_otomatik_pilot.py --model gemini-3.8-flash-low --limit-il 1

# Antigravity CLI ile kalan tüm illeri sırayla tamamla
python betikler/08_otomatik_pilot.py --model gemini-3.8-flash-low

# Alternatif: Yalnızca belirli bir bölgeyi çalıştır
python betikler/08_otomatik_pilot.py --model gemini-3.8-flash-low --bolge Karadeniz

# Alternatif: Gemini API ile çalıştır
$env:GEMINI_API_KEY="AIza..."
python betikler/08_otomatik_pilot.py --motor api --model gemini-2.5-flash
```

### Tek İl Derleme ve Tasarım Yenileme

```powershell
# JSON dosyaları hazır tek bir il için tüm hattı çalıştır (Doğrula -> Görsel -> PDF -> QA)
python betikler/07_il_hatti.py --plaka 74

# Görselleri sıfırdan yenileyerek tekrar çalıştır
python betikler/07_il_hatti.py --plaka 74 --yenile-gorsel

# dergi.css üzerinde tasarım değişikliği yaptıktan sonra tüm hazır illerin PDF'lerini saniyeler içinde yenile
python betikler/07_il_hatti.py --tumu-yeniden-derle
```

---

## Editoryal İlkeler ve Lisans Uyumu

* **Zamansız (Evergreen) İçerik:** Tüm metinler tarihçe, mimari, doğa, somut olmayan kültürel miras ve yöresel mutfak odağındadır. Hızla eskiyen bilet fiyatı, çalışma saati veya ticari işletme tavsiyesi içermez; `02_dogrula.py` bu tür ifadeleri otomatik reddeder.
* **Açık Fotoğraf Lisansları:** Kullanılan tüm görseller Wikimedia Commons üzerinden `CC BY`, `CC BY-SA`, `CC0` veya `Public Domain` lisanslarıyla alınır. Her görselin fotoğrafçı adı ve lisansı hem fotoğraf altına hem de her il dergisinin sonundaki **Fotoğraf Künyesi ve Lisanslar** sayfasına otomatik işlenir.
* **Depo Boyutu Politikası:** Ham/işlenmiş görseller ve derlenen PDF'ler `.gitignore` ile Git geçmişinin dışında tutulur; yalnızca kaynak kodlar, şablonlar ve doğrulanmış JSON verileri versiyonlanır. Üretilen PDF setleri **GitHub Releases** üzerinden paylaşılabilir.

---

## Yol Haritası ve İlerleme

- [x] **Faz 1:** 81 il / 973 ilçe resmi Wikidata veri seti, klasör iskeleti ve SQLite durum motoru
- [x] **Faz 2:** Pydantic v2 il/ilçe şemaları ve uçucu bilgi/klişe doğrulayıcısı
- [x] **Faz 3:** Çapraz il/ilçe filtreli Wikimedia görsel çekici ve Pillow optimizasyon hattı
- [x] **Faz 4:** Dergi HTML/CSS tasarımı, Playwright + Paged.js derleyici ve PyMuPDF QA motoru
- [x] **Faz 5:** Pilot il (**74 - Bartın**, 4 ilçe, 13 sayfa, 2.52 MB PDF — `QA GEÇTİ`)
- [ ] **Faz 6:** 7 coğrafi bölgenin tamamlanması ve 81 illik nihai koleksiyonun yayınlanması