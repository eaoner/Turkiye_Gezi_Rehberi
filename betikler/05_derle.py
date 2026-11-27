import argparse
import functools
import json
import sqlite3
import sys
import threading
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests
from jinja2 import Environment, FileSystemLoader, select_autoescape
from playwright.sync_api import sync_playwright

PROJE_KOKU = Path(__file__).resolve().parent.parent
DB_YOLU = PROJE_KOKU / "proje.db"
ILLER_KLASORU = PROJE_KOKU / "iller"
SABLONLAR_KLASORU = PROJE_KOKU / "sablonlar"
PAGEDJS_YOLU = SABLONLAR_KLASORU / "paged.polyfill.js"
PAGEDJS_URL = "https://unpkg.com/pagedjs@0.4.3/dist/paged.polyfill.js"
USER_AGENT = "TurkiyeGeziRehberiBot/1.0 (yerel-dergi-derleyici)"


class SessizHTTPHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        pass


def db_baglan() -> sqlite3.Connection:
    if not DB_YOLU.exists():
        print("HATA: proje.db bulunamadı.", file=sys.stderr)
        sys.exit(1)
    conn = sqlite3.connect(DB_YOLU, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 10000;")
    return conn


def pagedjs_hazirla() -> None:
    if PAGEDJS_YOLU.exists() and PAGEDJS_YOLU.stat().st_size > 100_000:
        return
    print("Paged.js (0.4.3) yerel kütüphanesi indiriliyor (tek seferlik)...")
    r = requests.get(PAGEDJS_URL, headers={"User-Agent": USER_AGENT}, timeout=45)
    r.raise_for_status()
    if len(r.content) < 100_000:
        raise RuntimeError("Paged.js indirmesi beklenenden küçük, indirme başarısız.")
    PAGEDJS_YOLU.write_bytes(r.content)
    print(f"Paged.js kaydedildi: {PAGEDJS_YOLU} ({len(r.content) / 1024:.1f} KB)")


def yerel_sunucu_baslat() -> tuple[ThreadingHTTPServer, int]:
    handler = functools.partial(SessizHTTPHandler, directory=str(PROJE_KOKU))
    sunucu = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = sunucu.server_address[1]
    t = threading.Thread(target=sunucu.serve_forever, daemon=True)
    t.start()
    return sunucu, port


def il_verisini_yukle(conn: sqlite3.Connection, plaka: str) -> tuple[Path, dict, list[dict], dict | None, list[dict]]:
    il_db = conn.execute("SELECT * FROM iller WHERE plaka = ?", (plaka,)).fetchone()
    if not il_db:
        raise FileNotFoundError(f"{plaka} plakalı il proje.db'de yok.")

    il_klasor = ILLER_KLASORU / f"{plaka}_{il_db['il_slug']}"
    ozet_yolu = il_klasor / "il_ozeti.json"
    if not ozet_yolu.exists():
        raise FileNotFoundError(f"İl özeti eksik: {ozet_yolu}")

    il_ozeti = json.loads(ozet_yolu.read_text(encoding="utf-8"))

    # İşlenmiş görseller ve künyeler
    islenmis_klasor = il_klasor / "gorseller" / "islenmis"
    kunye_dosyasi = islenmis_klasor / "kunye_listesi.json"
    tum_kunyeler: list[dict] = []
    if kunye_dosyasi.exists():
        tum_kunyeler = json.loads(kunye_dosyasi.read_text(encoding="utf-8"))

    kapak_gorsel = next((k for k in tum_kunyeler if k.get("hedef_anahtar") == "kapak"), None)

    ilce_kayitlari = conn.execute(
        "SELECT * FROM ilceler WHERE plaka = ? ORDER BY merkez_mi DESC, ilce_slug ASC",
        (plaka,),
    ).fetchall()

    ilceler_paket: list[dict] = []
    eksik_ilceler: list[str] = []
    ad_haritasi: dict[str, str] = {"kapak": f"{il_ozeti['il_adi']} Kapak"}

    for c in ilce_kayitlari:
        slug = c["ilce_slug"]
        ad_haritasi[slug] = c["ilce_adi"]
        ilce_yolu = il_klasor / "ilceler" / f"{slug}.json"
        if not ilce_yolu.exists():
            eksik_ilceler.append(c["ilce_adi"])
            continue
        ilce_veri = json.loads(ilce_yolu.read_text(encoding="utf-8"))
        ilce_gorselleri = sorted(
            [
                k for k in tum_kunyeler
                if k.get("hedef_anahtar") == slug or k.get("hedef_anahtar", "").startswith(f"{slug}_")
            ],
            key=lambda x: x.get("hedef_anahtar", ""),
        )
        ilceler_paket.append({"veri": ilce_veri, "gorseller": ilce_gorselleri})

    if eksik_ilceler:
        raise FileNotFoundError(
            f"{il_ozeti['il_adi']} için eksik ilçe JSON dosyaları var ({len(eksik_ilceler)}): "
            + ", ".join(eksik_ilceler[:8])
        )

    # Künye listesine okunabilir bölüm etiketi ekle
    kunye_etiketli: list[dict] = []
    for k in tum_kunyeler:
        anahtar = k.get("hedef_anahtar", "")
        kok = anahtar.rsplit("_", 1)[0] if "_" in anahtar and anahtar.rsplit("_", 1)[1].isdigit() else anahtar
        etiket = ad_haritasi.get(kok, anahtar)
        kunye_etiketli.append({**k, "hedef_etiket": etiket})

    return il_klasor, il_ozeti, ilceler_paket, kapak_gorsel, kunye_etiketli


def il_derle(
    conn: sqlite3.Connection,
    jinja_env: Environment,
    dergi_css: str,
    plaka: str,
    port: int,
    browser,
    guncelle: bool,
) -> bool:
    try:
        il_klasor, il_ozeti, ilceler_paket, kapak_gorsel, kunyeler = il_verisini_yukle(conn, plaka)
    except FileNotFoundError as e:
        print(f"[ATLA] {plaka}: {e}")
        return False

    cikti_klasor = il_klasor / "cikti"
    cikti_klasor.mkdir(parents=True, exist_ok=True)

    sablon = jinja_env.get_template("dergi.html")
    ortak_baglam = {
        "il": il_ozeti,
        "ilceler": ilceler_paket,
        "kapak_gorsel": kapak_gorsel,
        "kunyeler": kunyeler,
        "dergi_css": dergi_css,
        "uretme_yili": datetime.now().year,
    }

    # 1) Bağımsız HTML/CSS Dergi Çıktısı (çift tıkla tarayıcıda açılır)
    html_yol = cikti_klasor / f"{il_klasor.name}.html"
    html_icerik = sablon.render(
        **ortak_baglam,
        baski_modu=False,
        gorsel_on_ek="../gorseller/islenmis",
    )
    html_yol.write_text(html_icerik, encoding="utf-8")

    # 2) Paged.js + Playwright A4 PDF Çıktısı
    gecici_baski_html = cikti_klasor / "_gecici_baski.html"
    pdf_yol = cikti_klasor / f"{il_klasor.name}.pdf"
    baski_icerik = sablon.render(
        **ortak_baglam,
        baski_modu=True,
        gorsel_on_ek=f"/iller/{il_klasor.name}/gorseller/islenmis",
    )
    gecici_baski_html.write_text(baski_icerik, encoding="utf-8")

    url = f"http://127.0.0.1:{port}/iller/{il_klasor.name}/cikti/_gecici_baski.html"
    sayfa_hatalari: list[str] = []

    context = browser.new_context(viewport={"width": 1240, "height": 1754})
    page = context.new_page()
    page.on("pageerror", lambda err: sayfa_hatalari.append(str(err)))

    try:
        page.goto(url, wait_until="networkidle", timeout=60_000)
        page.wait_for_function(
            "() => window.__PAGED_DONE__ === true || window.__PAGED_ERROR__ !== null",
            timeout=120_000,
        )
        js_hata = page.evaluate("() => window.__PAGED_ERROR__")
        if js_hata:
            raise RuntimeError(f"Paged.js hatası: {js_hata}")

        # Kırık görsel kontrolü
        kirik_gorseller = page.evaluate(
            """() => Array.from(document.images)
                .filter(img => !img.complete || img.naturalWidth === 0)
                .map(img => img.getAttribute('src'))"""
        )
        if kirik_gorseller:
            raise RuntimeError(f"Yüklenemeyen görseller var: {kirik_gorseller}")

        page.emulate_media(media="print")
        page.pdf(
            path=str(pdf_yol),
            format="A4",
            print_background=True,
            prefer_css_page_size=True,
        )
    finally:
        context.close()
        if gecici_baski_html.exists():
            gecici_baski_html.unlink()

    if sayfa_hatalari:
        print(f"  [UYARI] Tarayıcı JS uyarıları: {sayfa_hatalari}")

    pdf_mb = pdf_yol.stat().st_size / (1024 * 1024)
    html_kb = html_yol.stat().st_size / 1024
    print(f"[DERLENDİ] {il_klasor.name} -> HTML: {html_kb:.1f} KB | PDF: {pdf_mb:.2f} MB")

    if guncelle:
        with conn:
            conn.execute(
                "UPDATE iller SET durum = 'derlendi', guncelleme_zamani = datetime('now', 'localtime') WHERE plaka = ?",
                (plaka,),
            )
            conn.execute(
                "UPDATE ilceler SET durum = 'derlendi', guncelleme_zamani = datetime('now', 'localtime') WHERE plaka = ? AND durum IN ('dogrulandi', 'gorsel_onayli', 'gorsel_manuel')",
                (plaka,),
            )
            conn.execute(
                """
                INSERT INTO islem_log (hedef_tip, plaka, eski_durum, yeni_durum, aciklama)
                VALUES ('il', ?, 'ozet_dogrulandi', 'derlendi', '05_derle.py HTML+PDF üretildi')
                """,
                (plaka,),
            )
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="İl ve ilçe JSON verilerinden dergi formatında HTML ve A4 PDF üretir.")
    parser.add_argument("--plaka", help="Tek bir ili derle (ör: 74)")
    parser.add_argument("--tumu", action="store_true", help="il_ozeti.json dosyası hazır tüm illeri derle")
    parser.add_argument("--guncelle", action="store_true", help="Derlenen illerin proje.db durumunu 'derlendi' yap")
    parser.add_argument("--pagedjs-indir", action="store_true", help="Yalnızca Paged.js kütüphanesini indir ve test et")
    args = parser.parse_args()

    pagedjs_hazirla()
    if args.pagedjs_indir and not (args.plaka or args.tumu):
        print("Paged.js hazır.")
        return

    plakalar: list[str] = []
    if args.plaka:
        plakalar = [args.plaka.zfill(2)]
    elif args.tumu:
        for klasor in sorted(ILLER_KLASORU.iterdir()):
            if klasor.is_dir() and (klasor / "il_ozeti.json").exists():
                plakalar.append(klasor.name.split("_", 1)[0])
    else:
        parser.print_help()
        return

    dergi_css = (SABLONLAR_KLASORU / "dergi.css").read_text(encoding="utf-8")
    jinja_env = Environment(
        loader=FileSystemLoader(str(SABLONLAR_KLASORU)),
        autoescape=select_autoescape(["html"]),
    )

    conn = db_baglan()
    sunucu, port = yerel_sunucu_baslat()
    basarili = 0
    hatali = 0

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                for plaka in plakalar:
                    try:
                        ok = il_derle(conn, jinja_env, dergi_css, plaka, port, browser, args.guncelle)
                        if ok:
                            basarili += 1
                        else:
                            hatali += 1
                    except Exception as e:
                        print(f"[HATA] {plaka} derlenemedi: {e}", file=sys.stderr)
                        hatali += 1
            finally:
                browser.close()
    finally:
        sunucu.shutdown()
        conn.close()

    print(f"\n=== DERLEME ÖZETİ: {basarili} başarılı, {hatali} atlandı/hatalı ===")
    if hatali > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()