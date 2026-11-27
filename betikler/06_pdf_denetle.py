import argparse
import re
import sqlite3
import sys
from pathlib import Path
import pymupdf

PROJE_KOKU = Path(__file__).resolve().parent.parent
DB_YOLU = PROJE_KOKU / "proje.db"
ILLER_KLASORU = PROJE_KOKU / "iller"

MAKS_PDF_MB = 35.0
MIN_PDF_KB = 40.0
SIZINTI_DESENI = re.compile(r"\{\{|\}\}|(?<!\w)None(?!\w)|(?<!\w)undefined(?!\w)")
SAYFA_NO_DESENI = re.compile(r"\b\d+\s*/\s*\d+\b")


def db_baglan() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_YOLU, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 10000;")
    return conn


def pdf_denetle(
    conn: sqlite3.Connection,
    plaka: str,
    onizleme: bool,
    guncelle: bool,
) -> bool:
    il = conn.execute("SELECT * FROM iller WHERE plaka = ?", (plaka,)).fetchone()
    if not il:
        print(f"[HATA] {plaka} plakalı il proje.db'de yok.")
        return False

    ilce_sayisi = conn.execute(
        "SELECT COUNT(*) FROM ilceler WHERE plaka = ?", (plaka,)
    ).fetchone()[0]

    il_klasor = ILLER_KLASORU / f"{plaka}_{il['il_slug']}"
    pdf_yol = il_klasor / "cikti" / f"{il_klasor.name}.pdf"
    html_yol = il_klasor / "cikti" / f"{il_klasor.name}.html"
    kapak_dosyasi_var = (il_klasor / "gorseller" / "islenmis" / "kapak.jpg").exists()

    hatalar: list[str] = []
    uyarilar: list[str] = []

    if not html_yol.exists():
        hatalar.append(f"HTML çıktısı eksik: {html_yol.name}")
    else:
        html_icerik = html_yol.read_text(encoding="utf-8", errors="ignore")
        stil_eslesme = re.search(r"<style[^>]*>(.*?)</style>", html_icerik, flags=re.DOTALL | re.IGNORECASE)
        if stil_eslesme and ("&#34;" in stil_eslesme.group(1) or "&quot;" in stil_eslesme.group(1)):
            hatalar.append("HTML <style> bloğunda kaçırılmış CSS tırnağı ('&#34;' / '&quot;') tespit edildi (dergi.html'de '| safe' eksik)")

    if not pdf_yol.exists():
        print(f"[HATA] {il_klasor.name}: PDF dosyası bulunamadı.")
        return False

    boyut_kb = pdf_yol.stat().st_size / 1024
    boyut_mb = boyut_kb / 1024
    if boyut_kb < MIN_PDF_KB:
        hatalar.append(f"PDF boyutu çok düşük ({boyut_kb:.1f} KB)")
    if boyut_mb > MAKS_PDF_MB:
        hatalar.append(f"PDF boyutu tavanı aştı ({boyut_mb:.2f} MB > {MAKS_PDF_MB} MB)")

    cift_il_deseni = re.compile(
        rf"{re.escape(il['il_adi'])}\s*:\s*{re.escape(il['il_adi'])}\s*:",
        flags=re.IGNORECASE,
    )

    doc = pymupdf.open(pdf_yol)
    try:
        sayfa_sayisi = len(doc)
        min_beklenen_sayfa = 3 + ilce_sayisi  # Kapak + İçindekiler + İl Giriş + her ilçe
        if sayfa_sayisi < min_beklenen_sayfa:
            hatalar.append(f"Sayfa sayısı beklenenden az ({sayfa_sayisi} < {min_beklenen_sayfa})")

        bos_sayfalar: list[int] = []
        sizinti_sayfalar: list[str] = []
        cift_baslik_sayfalari: list[int] = []
        altbilgi_sayisi = 0
        toplam_gorsel = 0

        for idx, sayfa in enumerate(doc, start=1):
            metin = sayfa.get_text("text").strip()
            gorseller = sayfa.get_images(full=True)
            toplam_gorsel += len(gorseller)

            # 1. Sayfa gerçek kapak mı kontrolü (boş/kaymış ilk sayfa hatasını yakalar)
            if idx == 1:
                if "PLAKA" not in metin.upper() or il["il_adi"].lower() not in metin.lower():
                    hatalar.append("Sayfa 1 gerçek kapak değil (boş veya kaymış ilk sayfa hatası)")
                if kapak_dosyasi_var and len(gorseller) == 0:
                    hatalar.append("Kapak sayfasında (S.1) gömülü kapak görseli bulunamadı")
            else:
                if SAYFA_NO_DESENI.search(metin) and "GEZİ REHBERİ" in metin.upper():
                    altbilgi_sayisi += 1

            if len(metin) < 25 and len(gorseller) == 0:
                bos_sayfalar.append(idx)

            m = SIZINTI_DESENI.search(metin)
            if m:
                sizinti_sayfalar.append(f"S.{idx}: '{m.group(0)}'")

            if cift_il_deseni.search(metin):
                cift_baslik_sayfalari.append(idx)

        ic_sayfa_sayisi = max(1, sayfa_sayisi - 1)
        if altbilgi_sayisi < ic_sayfa_sayisi * 0.6:
            hatalar.append(
                f"İç sayfalarda alt bilgi / sayfa numarası (X / Y) eksik ({altbilgi_sayisi}/{ic_sayfa_sayisi} sayfada bulundu)"
            )

        if bos_sayfalar:
            hatalar.append(f"Boş veya neredeyse boş sayfalar tespit edildi: {bos_sayfalar}")
        if sizinti_sayfalar:
            hatalar.append(f"Şablon/None sızıntısı tespit edildi: {', '.join(sizinti_sayfalar)}")
        if cift_baslik_sayfalari:
            hatalar.append(f"Başlıkta il adı çift yazılmış (S.{cift_baslik_sayfalari})")
        if toplam_gorsel == 0:
            hatalar.append("PDF içinde hiç gömülü görsel yok")

        # Görsel QA için kapak, içindekiler, il girişi, ilk ilçe ve künye sayfalarını dışa aktar
        if onizleme:
            onizleme_klasor = il_klasor / "cikti" / "qa_onizleme"
            onizleme_klasor.mkdir(parents=True, exist_ok=True)
            for eski_png in onizleme_klasor.glob("*.png"):
                eski_png.unlink()
            hedef_sayfalar = sorted({1, 2, 3, min(5, sayfa_sayisi), sayfa_sayisi})
            for s_no in hedef_sayfalar:
                if 1 <= s_no <= sayfa_sayisi:
                    pix = doc[s_no - 1].get_pixmap(dpi=130)
                    pix.save(str(onizleme_klasor / f"sayfa_{s_no:02d}.png"))
    finally:
        doc.close()

    print(f"\n=== QA RAPORU: {il_klasor.name} ===")
    print(f"  Dosya Boyutu : {boyut_mb:.2f} MB ({boyut_kb:.0f} KB)")
    print(f"  Sayfa Sayısı : {sayfa_sayisi} (İlçe: {ilce_sayisi})")
    print(f"  Alt Bilgi/No : {altbilgi_sayisi}/{max(0, sayfa_sayisi - 1)} iç sayfa")
    print(f"  Gömülü Görsel: {toplam_gorsel}")

    for u in uyarilar:
        print(f"  [UYARI] {u}")
    for h in hatalar:
        print(f"  [HATA]  {h}")

    if hatalar:
        print("  SONUÇ: QA BAŞARISIZ")
        return False

    print("  SONUÇ: QA GEÇTİ ✓")
    if guncelle:
        with conn:
            conn.execute(
                "UPDATE iller SET durum = 'qa_gecti', guncelleme_zamani = datetime('now', 'localtime') WHERE plaka = ?",
                (plaka,),
            )
            conn.execute(
                "UPDATE ilceler SET durum = 'qa_gecti', guncelleme_zamani = datetime('now', 'localtime') WHERE plaka = ? AND durum = 'derlendi'",
                (plaka,),
            )
            conn.execute(
                """
                INSERT INTO islem_log (hedef_tip, plaka, eski_durum, yeni_durum, aciklama)
                VALUES ('il', ?, 'derlendi', 'qa_gecti', '06_pdf_denetle.py otomatik onay')
                """,
                (plaka,),
            )
        print(f"  [DB] {plaka} ve ilçeleri 'qa_gecti' olarak işaretlendi.")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Derlenen il PDF'lerini boş sayfa, kapak, CSS, sayfa no ve boyut açısından denetler.")
    parser.add_argument("--plaka", help="Tek bir ili denetle (ör: 74)")
    parser.add_argument("--tumu", action="store_true", help="PDF'i bulunan tüm illeri denetle")
    parser.add_argument("--onizleme", action="store_true", help="Kapak, İçindekiler ve örnek sayfaları PNG olarak kaydet")
    parser.add_argument("--guncelle", action="store_true", help="QA geçen illeri proje.db'de 'qa_gecti' yap")
    args = parser.parse_args()

    plakalar: list[str] = []
    if args.plaka:
        plakalar = [args.plaka.zfill(2)]
    elif args.tumu:
        for klasor in sorted(ILLER_KLASORU.iterdir()):
            if klasor.is_dir() and (klasor / "cikti" / f"{klasor.name}.pdf").exists():
                plakalar.append(klasor.name.split("_", 1)[0])
    else:
        parser.print_help()
        return

    conn = db_baglan()
    basarili = 0
    hatali = 0
    try:
        for plaka in plakalar:
            if pdf_denetle(conn, plaka, args.onizleme, args.guncelle):
                basarili += 1
            else:
                hatali += 1
    finally:
        conn.close()

    print(f"\n=== QA ÖZETİ: {basarili} geçti, {hatali} başarısız ===")
    if hatali > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()