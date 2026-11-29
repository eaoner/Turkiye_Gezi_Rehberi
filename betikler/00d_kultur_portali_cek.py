import argparse
import re
import sqlite3
import sys
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

PROJE_KOKU = Path(__file__).resolve().parent.parent
DB_YOLU = PROJE_KOKU / "proje.db"
CIKTI_KLASOR = PROJE_KOKU / "kaynaklar" / "bolgeler"

TR_HARITA = str.maketrans({
    "İ": "i", "I": "i", "ı": "i",
    "Ğ": "g", "ğ": "g",
    "Ü": "u", "ü": "u",
    "Ş": "s", "ş": "s",
    "Ö": "o", "ö": "o",
    "Ç": "c", "ç": "c",
    "Â": "a", "â": "a",
    "Î": "i", "î": "i",
    "Û": "u", "û": "u",
})


def slugify(metin: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", metin.translate(TR_HARITA).lower()).strip("_")


def db_baglan() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_YOLU, timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


def sayfa_boyutunu_buyut(page, hedef_adet: str = "36") -> None:
    """#ddlGoster seçimini 36'ya çıkararak tek seferde daha fazla kart yükler."""
    try:
        ddl = page.locator("#ddlGoster")
        if ddl.count() > 0:
            mevcut = ddl.first.input_value()
            if mevcut != hedef_adet:
                ddl.first.select_option(hedef_adet)
                try:
                    page.wait_for_load_state("networkidle", timeout=15_000)
                except Exception:
                    pass
                page.wait_for_timeout(1800)
    except Exception:
        pass


def mevcut_kartlari_oku(page) -> list[dict]:
    """Sayfada görünür olan Kültür Portalı kartlarını başlık, özet ve URL olarak okur."""
    return page.evaluate(
        """() => {
            const sonuclar = [];
            const baglantilar = document.querySelectorAll('a[href*="/gezilecekyer/"], a[href*="/neyenir/"]');
            baglantilar.forEach(a => {
                const baslikEl = a.querySelector('h2, h3, h4, .title, strong');
                const baslik = (baslikEl ? baslikEl.innerText : a.innerText).replace(/\\s+/g, ' ').trim();
                const ust = a.closest('article, .card, .item, li, div') || a;
                const ozet = ust.innerText.replace(/\\s+/g, ' ').trim();
                if (baslik && baslik.length >= 3 && baslik.length <= 120) {
                    sonuclar.push({
                        baslik,
                        ozet: ozet.slice(0, 220),
                        url: a.href
                    });
                }
            });
            return sonuclar;
        }"""
    )


def toplam_sayfa_sayisini_oku(page) -> int:
    """#ulPaging veya #ddlAktifSayfa üzerinden toplam sayfa sayısını tahmin eder."""
    return page.evaluate(
        """() => {
            let maks = 1;
            const ddlSayfa = document.querySelector('#ddlAktifSayfa');
            if (ddlSayfa && ddlSayfa.options && ddlSayfa.options.length > 0) {
                for (const opt of ddlSayfa.options) {
                    const n = parseInt((opt.value || opt.text || '').trim(), 10);
                    if (!Number.isNaN(n) && n > maks) maks = n;
                }
            }
            document.querySelectorAll('#ulPaging a, #ulPaging li').forEach(el => {
                const href = el.getAttribute('href') || '';
                const m = href.match(/ddlSayfaSecDegistir\\((\\d+)\\)/);
                if (m) {
                    const n = parseInt(m[1], 10);
                    if (!Number.isNaN(n) && n > maks) maks = n;
                }
                const t = parseInt((el.innerText || '').trim(), 10);
                if (!Number.isNaN(t) && t > maks && t < 100) maks = t;
            });
            return maks;
        }"""
    )


def sayfaya_git(page, sayfa_no: int) -> bool:
    """Kültür Portalı'nın ASP.NET sayfalama fonksiyonuyla hedef sayfaya geçer."""
    return page.evaluate(
        """(no) => {
            if (typeof window.ddlSayfaSecDegistir === 'function') {
                window.ddlSayfaSecDegistir(no);
                return true;
            }
            const ddl = document.querySelector('#ddlAktifSayfa');
            if (ddl) {
                const opt = Array.from(ddl.options).find(o => String(o.value).trim() === String(no));
                if (opt) {
                    ddl.value = opt.value;
                    ddl.dispatchEvent(new Event('change', { bubbles: true }));
                    if (typeof window.SayfaDegistir === 'function') {
                        window.SayfaDegistir();
                    }
                    return true;
                }
            }
            return false;
        }""",
        sayfa_no,
    )


def sayfa_kartlarini_cek(page, url: str, maks_sayfa: int = 5, sayfa_boyutu: str = "36") -> list[dict]:
    kayitlar: list[dict] = []
    gorulen: set[str] = set()

    try:
        page.goto(url, wait_until="networkidle", timeout=45_000)
        page.wait_for_timeout(1500)
    except Exception:
        return kayitlar

    sayfa_boyutunu_buyut(page, sayfa_boyutu)
    toplam_sayfa = min(maks_sayfa, max(1, toplam_sayfa_sayisini_oku(page)))

    for sayfa_no in range(1, toplam_sayfa + 1):
        if sayfa_no > 1:
            gecti_mi = sayfaya_git(page, sayfa_no)
            if not gecti_mi:
                break
            try:
                page.wait_for_load_state("networkidle", timeout=15_000)
            except Exception:
                pass
            page.wait_for_timeout(1800)

        kartlar = mevcut_kartlari_oku(page)
        yeni_bulunan = 0
        for k in kartlar:
            anahtar = k["baslik"].lower()
            if anahtar not in gorulen:
                gorulen.add(anahtar)
                kayitlar.append(k)
                yeni_bulunan += 1

        if yeni_bulunan == 0 and sayfa_no > 1:
            break
        time.sleep(0.5)

    return kayitlar


def bolge_cek(
    page,
    iller: list[sqlite3.Row],
    baslik: str,
    cikti_yol: Path,
    maks_sayfa: int,
    sayfa_boyutu: str,
) -> None:
    satirlar = [
        f"# Türkiye Kültür Portalı Resmi Envanteri — {baslik}",
        "",
        "Kaynak: T.C. Kültür ve Turizm Bakanlığı — https://www.kulturportali.gov.tr/",
        "",
    ]

    toplam_yer = 0
    toplam_lezzet = 0

    for il in iller:
        slug = il["il_slug"].replace("_", "")
        print(f"  [{il['plaka']}] {il['il_adi']} çekiliyor...", flush=True)
        gezilecek = sayfa_kartlarini_cek(
            page,
            f"https://www.kulturportali.gov.tr/turkiye/{slug}/gezilecekyer",
            maks_sayfa,
            sayfa_boyutu,
        )
        neyenir = sayfa_kartlarini_cek(
            page,
            f"https://www.kulturportali.gov.tr/turkiye/{slug}/neyenir",
            3,
            sayfa_boyutu,
        )
        toplam_yer += len(gezilecek)
        toplam_lezzet += len(neyenir)
        print(f"      -> {len(gezilecek)} gezilecek yer, {len(neyenir)} yöresel lezzet.", flush=True)

        satirlar.append(f"## {il['plaka']} - {il['il_adi']}")
        satirlar.append("### Gezilecek Yerler")
        if gezilecek:
            for g in gezilecek:
                satirlar.append(f"- **{g['baslik']}** ({g['url']})")
        else:
            satirlar.append("- *(Otomatik kart okunamadı — manuel kontrol gerekir)*")

        satirlar.append("\n### Yöresel Mutfak (Ne Yenir)")
        if neyenir:
            for y in neyenir:
                satirlar.append(f"- **{y['baslik']}**")
        else:
            satirlar.append("- *(Otomatik kart okunamadı)*")
        satirlar.append("")
        time.sleep(0.7)

    cikti_yol.write_text("\n".join(satirlar), encoding="utf-8")
    print(f"\nKAYDEDİLDİ: {cikti_yol} (Toplam: {toplam_yer} yer, {toplam_lezzet} lezzet)\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Kültür Portalı resmi Gezilecek Yerler ve Ne Yenir verilerini Playwright ile çeker.")
    parser.add_argument("--plaka", help="Tek bir il için çek (ör: 78)")
    parser.add_argument("--bolge", help="Tek bir bölge için çek (ör: Karadeniz veya 'İç Anadolu')")
    parser.add_argument("--tum-bolgeler", action="store_true", help="7 coğrafi bölgenin tamamını ayrı dosyalar halinde çek")
    parser.add_argument("--maks-sayfa", type=int, default=5, help="Gezilecek yerler için taranacak sayfa sayısı (varsayılan: 5)")
    parser.add_argument("--sayfa-boyutu", default="36", choices=["4", "8", "12", "24", "36"], help="Sayfa başına kart adedi (varsayılan: 36)")
    args = parser.parse_args()

    if not (args.plaka or args.bolge or args.tum_bolgeler):
        parser.print_help()
        return

    conn = db_baglan()
    try:
        tum_iller = conn.execute(
            "SELECT plaka, il_adi, il_slug, bolge FROM iller ORDER BY plaka"
        ).fetchall()
    finally:
        conn.close()

    CIKTI_KLASOR.mkdir(parents=True, exist_ok=True)
    is_listesi: list[tuple[str, Path, list[sqlite3.Row]]] = []

    if args.plaka:
        p = args.plaka.zfill(2)
        secili = [il for il in tum_iller if il["plaka"] == p]
        if not secili:
            print(f"HATA: {p} plakalı il bulunamadı.", file=sys.stderr)
            sys.exit(1)
        is_listesi.append((secili[0]["il_adi"], CIKTI_KLASOR / f"{p}_{secili[0]['il_slug']}_kultur_portali.md", secili))
    elif args.bolge:
        hedef_slug = slugify(args.bolge)
        secili = [il for il in tum_iller if slugify(il["bolge"]) == hedef_slug]
        if not secili:
            print(f"HATA: '{args.bolge}' bölgesi bulunamadı.", file=sys.stderr)
            sys.exit(1)
        bolge_adi = secili[0]["bolge"]
        is_listesi.append((bolge_adi, CIKTI_KLASOR / f"{slugify(bolge_adi)}_kultur_portali.md", secili))
    elif args.tum_bolgeler:
        bolge_haritasi: dict[str, list[sqlite3.Row]] = {}
        for il in tum_iller:
            bolge_haritasi.setdefault(il["bolge"], []).append(il)
        for bolge_adi in sorted(bolge_haritasi):
            is_listesi.append((bolge_adi, CIKTI_KLASOR / f"{slugify(bolge_adi)}_kultur_portali.md", bolge_haritasi[bolge_adi]))

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
        )
        page = context.new_page()
        try:
            for baslik, cikti_yol, iller in is_listesi:
                print(f"=== {baslik} ({len(iller)} İl) ===")
                bolge_cek(page, iller, baslik, cikti_yol, args.maks_sayfa, args.sayfa_boyutu)
        finally:
            browser.close()


if __name__ == "__main__":
    main()