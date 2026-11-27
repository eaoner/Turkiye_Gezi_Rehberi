import argparse
import html
import io
import json
import re
import sqlite3
import sys
import time
from pathlib import Path
import requests
from PIL import Image

PROJE_KOKU = Path(__file__).resolve().parent.parent
DB_YOLU = PROJE_KOKU / "proje.db"
ILLER_KLASORU = PROJE_KOKU / "iller"

WIKIDATA_API = "https://www.wikidata.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "TurkiyeGeziRehberiBot/1.0 (https://github.com/yerel-proje; python-requests)"

# Harita, bayrak, logo, grafik, tabela gibi istenmeyen dosya adlarını eler
YASAKLI_DOSYA_DESENI = re.compile(
    r"(?:map|harita|locator|location|flag|bayrak|logo|coat[_ -]?of[_ -]?arms|arma|"
    r"seal|emblem|amblem|diagram|chart|grafik|blank|outline|districts|provinces|"
    r"ilceleri|nufus|population|sign|tabela|wikivoyage|banner|icon|symbol|svg|pdf|"
    r"plan[ _-]of|floor[ _-]?plan|blueprint|portrait|bust|statue[_ -]?head)",
    flags=re.IGNORECASE,
)

# Dosya başındaki 5 haneli Türk posta kodunu yakalar (ör: "File:28950 Hisarköy-...")
POSTA_KODU_DESENI = re.compile(r"^File:\s*(0[1-9]|[1-7]\d|8[01])\d{3}[\s_-]", flags=re.IGNORECASE)

# Kısa veya günlük kelimelerle karışabilecek il adları (sadece büyük harfle eşleştirilir)
BELIRSIZ_IL_SLUGLARI = {"van", "mus", "ordu", "aydin", "agri"}

IZINLI_MIME = {"image/jpeg", "image/png"}
YASAKLI_LISANS = ("fair use", "non-free", "copyrighted", "all rights reserved", "-nc", "-nd")
IZINLI_LISANS = ("cc-by", "cc by", "cc0", "public domain", "pd-", "pd ", "pd")

TR_HARITA = str.maketrans({
    "İ": "i", "I": "i", "ı": "i",
    "Ğ": "g", "ğ": "g",
    "Ü": "u", "ü": "u",
    "Ş": "s", "ş": "s",
    "Ö": "o", "ö": "o",
    "Ç": "c", "ç": "c",
    "Â": "a", "â": "a",
})


def ascii_kucuk(metin: str) -> str:
    return metin.translate(TR_HARITA).lower()


def db_baglan() -> sqlite3.Connection:
    if not DB_YOLU.exists():
        print("HATA: proje.db bulunamadı.", file=sys.stderr)
        sys.exit(1)
    conn = sqlite3.connect(DB_YOLU, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 10000;")
    return conn


def diger_il_desenleri_hazirla(conn: sqlite3.Connection, hedef_plaka: str) -> list[re.Pattern]:
    """Hedef il dışındaki 80 ilin adını yakalayan güvenli regex listesi üretir."""
    satirlar = conn.execute(
        "SELECT plaka, il_adi, il_slug FROM iller WHERE plaka != ?", (hedef_plaka,)
    ).fetchall()
    desenler: list[re.Pattern] = []
    for r in satirlar:
        ad = r["il_adi"]
        slug = r["il_slug"]
        if slug in BELIRSIZ_IL_SLUGLARI:
            # Sadece baş harfi büyük özel isim olarak geçerse yakala (ör. "Van", "Ordu")
            desenler.append(re.compile(rf"(?<![A-Za-zÇĞİÖŞÜçğıöşü]){re.escape(ad)}(?![A-Za-zÇĞİÖŞÜçğıöşü])"))
        else:
            desenler.append(
                re.compile(
                    rf"(?<![a-zçğıöşü])(?:{re.escape(ad)}|{re.escape(slug)})(?![a-zçğıöşü])",
                    flags=re.IGNORECASE,
                )
            )
    return desenler


def html_temizle(metin: str) -> str:
    if not metin:
        return ""
    temiz = re.sub(r"<[^>]+>", " ", metin)
    temiz = html.unescape(temiz)
    return re.sub(r"\s+", " ", temiz).strip()


def lisans_uygun_mu(lisans_kisa: str) -> bool:
    if not lisans_kisa:
        return False
    kucuk = lisans_kisa.strip().lower()
    if any(y in kucuk for y in YASAKLI_LISANS):
        return False
    return any(i in kucuk for i in IZINLI_LISANS)


def wikidata_medya_cek(session: requests.Session, qid: str) -> tuple[list[str], str | None]:
    if not qid:
        return [], None
    try:
        r = session.get(
            WIKIDATA_API,
            params={
                "action": "wbgetentities",
                "ids": qid,
                "props": "claims",
                "format": "json",
            },
            timeout=25,
        )
        r.raise_for_status()
        claims = r.json().get("entities", {}).get(qid, {}).get("claims", {})
    except Exception:
        return [], None

    dosyalar: list[str] = []
    for claim in claims.get("P18", []):
        val = claim.get("mainsnak", {}).get("datavalue", {}).get("value")
        if isinstance(val, str):
            dosyalar.append(f"File:{val}")

    kategori = None
    for claim in claims.get("P373", []):
        val = claim.get("mainsnak", {}).get("datavalue", {}).get("value")
        if isinstance(val, str) and val.strip():
            kategori = f"Category:{val.strip()}"
            break

    return dosyalar, kategori


def commons_kategori_dosyalari(session: requests.Session, kategori: str, limit: int = 25) -> list[str]:
    if not kategori:
        return []
    try:
        r = session.get(
            COMMONS_API,
            params={
                "action": "query",
                "list": "categorymembers",
                "cmtitle": kategori,
                "cmtype": "file",
                "cmlimit": limit,
                "format": "json",
            },
            timeout=25,
        )
        r.raise_for_status()
        uyeler = r.json().get("query", {}).get("categorymembers", [])
        return [u["title"] for u in uyeler if "title" in u]
    except Exception:
        return []


def commons_ara(session: requests.Session, sorgu: str, limit: int = 12) -> list[str]:
    if not sorgu.strip():
        return []
    try:
        r = session.get(
            COMMONS_API,
            params={
                "action": "query",
                "list": "search",
                "srsearch": f"filetype:bitmap {sorgu}",
                "srnamespace": 6,
                "srlimit": limit,
                "format": "json",
            },
            timeout=25,
        )
        r.raise_for_status()
        sonuclar = r.json().get("query", {}).get("search", [])
        return [s["title"] for s in sonuclar if "title" in s]
    except Exception:
        return []


def commons_detay_getir(session: requests.Session, basliklar: list[str]) -> list[dict]:
    if not basliklar:
        return []
    sonuclar: list[dict] = []
    for i in range(0, len(basliklar), 20):
        parca = basliklar[i : i + 20]
        try:
            r = session.get(
                COMMONS_API,
                params={
                    "action": "query",
                    "titles": "|".join(parca),
                    "prop": "imageinfo",
                    "iiprop": "url|size|mime|extmetadata",
                    "iiurlwidth": 2000,
                    "format": "json",
                },
                timeout=30,
            )
            r.raise_for_status()
            pages = r.json().get("query", {}).get("pages", {})
        except Exception:
            continue

        harita = {}
        for page in pages.values():
            if "imageinfo" not in page or not page["imageinfo"]:
                continue
            info = page["imageinfo"][0]
            meta = info.get("extmetadata", {})
            baslik = page.get("title", "")
            harita[baslik] = {
                "baslik": baslik,
                "mime": info.get("mime", ""),
                "genislik": int(info.get("width") or 0),
                "yukseklik": int(info.get("height") or 0),
                "orijinal_url": info.get("url", ""),
                "indir_url": info.get("thumburl") or info.get("url", ""),
                "sayfa_url": info.get("descriptionurl", ""),
                "yazar": html_temizle(meta.get("Artist", {}).get("value", "")) or "Wikimedia Commons Katkıcısı",
                "lisans": html_temizle(meta.get("LicenseShortName", {}).get("value", "")),
                "lisans_url": meta.get("LicenseUrl", {}).get("value", ""),
                "aciklama": html_temizle(meta.get("ImageDescription", {}).get("value", ""))[:240],
            }

        for b in parca:
            if b in harita:
                sonuclar.append(harita[b])
    return sonuclar


def baska_il_sizintisi_mi(
    aday: dict,
    hedef_plaka: str,
    hedef_il_adi: str,
    hedef_il_slug: str,
    diger_il_desenleri: list[re.Pattern],
) -> bool:
    baslik = aday["baslik"]
    aciklama = aday["aciklama"]

    # 1) Dosya başındaki 5 haneli Türk posta kodu plaka ile uyuşmalı
    m = POSTA_KODU_DESENI.search(baslik)
    if m and m.group(1) != hedef_plaka:
        return True

    # 2) Başlıkta veya açıklamada hedef il geçmiyorsa başka il adı sızıntısını reddet
    birlesik_ascii = ascii_kucuk(f"{baslik} {aciklama}")
    hedef_il_var = hedef_il_slug in birlesik_ascii or ascii_kucuk(hedef_il_adi) in birlesik_ascii
    if not hedef_il_var:
        metin = f"{baslik} {aciklama}"
        for desen in diger_il_desenleri:
            if desen.search(metin):
                return True
    return False


def aday_uygun_mu(
    aday: dict,
    min_genislik: int,
    min_oran: float,
    hedef_plaka: str,
    hedef_il_adi: str,
    hedef_il_slug: str,
    diger_il_desenleri: list[re.Pattern],
) -> bool:
    if aday["mime"] not in IZINLI_MIME:
        return False
    if YASAKLI_DOSYA_DESENI.search(aday["baslik"]):
        return False
    if not lisans_uygun_mu(aday["lisans"]):
        return False
    if baska_il_sizintisi_mi(aday, hedef_plaka, hedef_il_adi, hedef_il_slug, diger_il_desenleri):
        return False
    w, h = aday["genislik"], aday["yukseklik"]
    if w < min_genislik or h < 600:
        return False
    oran = w / h
    if not (min_oran <= oran <= 2.65):
        return False
    return True


def aday_puani(aday: dict, kaynak_tipi: str, anahtar_terimler: list[str]) -> int:
    """Alaka ve görsel kalitesine göre adayları sıralar (yüksek puan öne çıkar)."""
    puan = 0
    baslik_ascii = ascii_kucuk(aday["baslik"])
    aciklama_ascii = ascii_kucuk(aday["aciklama"])

    if kaynak_tipi == "wikidata_p18":
        puan += 45
    elif kaynak_tipi == "commons_kategori":
        puan += 25

    for terim in anahtar_terimler:
        t = ascii_kucuk(terim)
        if len(t) >= 3:
            if t in baslik_ascii:
                puan += 30
            elif t in aciklama_ascii:
                puan += 12

    # Eski Panoramio köy yığınlarını güncel Commons karelerinin arkasına at
    if "panoramio" in baslik_ascii:
        puan -= 35

    # 3:2 dergi oranına yakın ve yüksek çözünürlüklü kareleri ödüllendir
    oran = aday["genislik"] / aday["yukseklik"]
    if 1.3 <= oran <= 1.8:
        puan += 10
    if aday["genislik"] >= 2000:
        puan += 8
    return puan


def aday_topla(
    session: requests.Session,
    qidler: list[str],
    sorgular: list[str],
    kullanilanlar: set[str],
) -> list[tuple[str, str]]:
    adaylar: list[tuple[str, str]] = []
    gorulen: set[str] = set(kullanilanlar)

    def ekle(basliklar: list[str], kaynak_tipi: str) -> None:
        for b in basliklar:
            if b not in gorulen and not YASAKLI_DOSYA_DESENI.search(b):
                gorulen.add(b)
                adaylar.append((b, kaynak_tipi))

    kategoriler: list[str] = []
    for q in qidler:
        p18, kat = wikidata_medya_cek(session, q)
        ekle(p18, "wikidata_p18")
        if kat and kat not in kategoriler:
            kategoriler.append(kat)
        time.sleep(0.2)

    for kat in kategoriler:
        ekle(commons_kategori_dosyalari(session, kat, limit=25), "commons_kategori")
        time.sleep(0.2)

    for sorgu in sorgular:
        ekle(commons_ara(session, sorgu, limit=12), f"commons_arama:{sorgu}")
        time.sleep(0.25)

    return adaylar


def gorsel_indir(
    session: requests.Session, aday: dict, hedef_taban: Path, kaynak_tipi: str
) -> Path | None:
    uzanti = ".png" if aday["mime"] == "image/png" else ".jpg"
    hedef_dosya = hedef_taban.with_suffix(uzanti)
    meta_dosya = hedef_taban.with_suffix(".meta.json")

    for url in (aday["indir_url"], aday["orijinal_url"]):
        if not url:
            continue
        try:
            r = session.get(url, timeout=45)
            if r.status_code == 429:
                time.sleep(2.5)
                r = session.get(url, timeout=45)
            r.raise_for_status()
            icerik = r.content
            with Image.open(io.BytesIO(icerik)) as img:
                img.verify()
            hedef_dosya.write_bytes(icerik)
            meta = {
                "dosya_adi": hedef_dosya.name,
                "kaynak_dosya": aday["baslik"],
                "kaynak_tipi": kaynak_tipi,
                "yazar": aday["yazar"],
                "lisans": aday["lisans"],
                "lisans_url": aday["lisans_url"],
                "sayfa_url": aday["sayfa_url"],
                "orijinal_url": aday["orijinal_url"],
                "orijinal_genislik": aday["genislik"],
                "orijinal_yukseklik": aday["yukseklik"],
                "aciklama": aday["aciklama"],
                "boyut_kb": round(len(icerik) / 1024, 1),
            }
            meta_dosya.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            return hedef_dosya
        except Exception:
            continue
    return None


def hedef_icin_sec_ve_indir(
    session: requests.Session,
    ham_klasor: Path,
    on_ek: str,
    hedef_adet: int,
    qidler: list[str],
    sorgular: list[str],
    anahtar_terimler: list[str],
    kullanilanlar: set[str],
    min_genislik: int,
    yenile: bool,
    hedef_plaka: str,
    hedef_il_adi: str,
    hedef_il_slug: str,
    diger_il_desenleri: list[re.Pattern],
) -> int:
    mevcutlar = sorted(
        p for p in ham_klasor.glob(f"{on_ek}*")
        if p.suffix.lower() in (".jpg", ".jpeg", ".png")
    )
    if yenile:
        for eski in ham_klasor.glob(f"{on_ek}*"):
            if eski.is_file():
                eski.unlink()
    elif len(mevcutlar) >= hedef_adet:
        for m in mevcutlar:
            meta_yolu = m.with_suffix(".meta.json")
            if meta_yolu.exists():
                try:
                    kullanilanlar.add(json.loads(meta_yolu.read_text(encoding="utf-8")).get("kaynak_dosya", ""))
                except Exception:
                    pass
        print(f"  [ATLA] {on_ek}: Zaten {len(mevcutlar)} ham görsel var (--yenile ile güncellenebilir).")
        return len(mevcutlar)

    aday_ciftler = aday_topla(session, qidler, sorgular, kullanilanlar)
    if not aday_ciftler:
        print(f"  [UYARI] {on_ek}: Hiç aday görsel bulunamadı.")
        return 0

    kaynak_haritasi = {b: t for b, t in aday_ciftler}
    detaylar = commons_detay_getir(session, [b for b, _ in aday_ciftler[:60]])

    secilenler = [
        d for d in detaylar
        if aday_uygun_mu(d, min_genislik, 1.15, hedef_plaka, hedef_il_adi, hedef_il_slug, diger_il_desenleri)
    ]
    if len(secilenler) < hedef_adet:
        secilen_basliklar = {s["baslik"] for s in secilenler}
        ekler = [
            d for d in detaylar
            if d["baslik"] not in secilen_basliklar
            and aday_uygun_mu(d, max(1000, min_genislik - 200), 1.0, hedef_plaka, hedef_il_adi, hedef_il_slug, diger_il_desenleri)
        ]
        secilenler.extend(ekler)

    # En alakalı, yüksek kaliteli ve güncel (Panoramio dışı) adayları öne sırala
    secilenler.sort(
        key=lambda d: aday_puani(d, kaynak_haritasi.get(d["baslik"], ""), anahtar_terimler),
        reverse=True,
    )

    inen_sayisi = 0
    for aday in secilenler:
        if inen_sayisi >= hedef_adet:
            break
        if aday["baslik"] in kullanilanlar:
            continue
        dosya_tabani = ham_klasor / (on_ek if hedef_adet == 1 else f"{on_ek}_{inen_sayisi + 1:02d}")
        kaynak_tipi = kaynak_haritasi.get(aday["baslik"], "commons")
        sonuc = gorsel_indir(session, aday, dosya_tabani, kaynak_tipi)
        if sonuc:
            kullanilanlar.add(aday["baslik"])
            inen_sayisi += 1
            print(
                f"  [İNDİ] {sonuc.name:<22} | {aday['genislik']}x{aday['yukseklik']} | "
                f"{aday['lisans']} | {aday['baslik'][:52]}"
            )
            time.sleep(0.35)

    if inen_sayisi == 0:
        print(f"  [EKSİK] {on_ek}: Kriterlere uygun telifsiz görsel bulunamadı (gorsel_manuel adayı).")
    return inen_sayisi


def il_isle(
    conn: sqlite3.Connection,
    session: requests.Session,
    plaka: str,
    ilce_basi: int,
    min_genislik: int,
    yenile: bool,
    guncelle: bool,
) -> None:
    il = conn.execute("SELECT * FROM iller WHERE plaka = ?", (plaka,)).fetchone()
    if not il:
        print(f"HATA: {plaka} plakalı il bulunamadı.", file=sys.stderr)
        sys.exit(1)

    diger_il_desenleri = diger_il_desenleri_hazirla(conn, plaka)

    ilceler = conn.execute(
        "SELECT * FROM ilceler WHERE plaka = ? ORDER BY merkez_mi DESC, ilce_slug ASC",
        (plaka,),
    ).fetchall()

    il_klasor = ILLER_KLASORU / f"{plaka}_{il['il_slug']}"
    ham_klasor = il_klasor / "gorseller" / "ham"
    ham_klasor.mkdir(parents=True, exist_ok=True)

    print(f"\n=== {plaka} - {il['il_adi']} GÖRSEL ÇEKİMİ (Çapraz İl Filtresi Aktif) ===")
    kullanilanlar: set[str] = set()

    # 1) İl Kapak Görseli
    kapak_sorgular = [f"{il['il_adi']} Turkey panorama", f"{il['il_adi']} Turkey"]
    il_ozeti_yolu = il_klasor / "il_ozeti.json"
    if il_ozeti_yolu.exists():
        try:
            ozet_veri = json.loads(il_ozeti_yolu.read_text(encoding="utf-8"))
            kapak_sorgular = ozet_veri.get("kapak_gorsel_sorgulari", []) + kapak_sorgular
        except Exception:
            pass

    hedef_icin_sec_ve_indir(
        session=session,
        ham_klasor=ham_klasor,
        on_ek="kapak",
        hedef_adet=1,
        qidler=[il["il_qid"]],
        sorgular=kapak_sorgular,
        anahtar_terimler=[il["il_adi"], il["il_slug"]],
        kullanilanlar=kullanilanlar,
        min_genislik=min_genislik,
        yenile=yenile,
        hedef_plaka=plaka,
        hedef_il_adi=il["il_adi"],
        hedef_il_slug=il["il_slug"],
        diger_il_desenleri=diger_il_desenleri,
    )

    # 2) İlçe Görselleri
    eksik_ilceler: list[str] = []
    for c in ilceler:
        slug = c["ilce_slug"]
        temiz_ad = c["ilce_adi"].replace(" (Merkez)", "")
        qidler = [c["ilce_qid"]]
        sorgular = [f"{temiz_ad} {il['il_adi']}", f"{temiz_ad} Turkey"]

        ilce_json_yolu = il_klasor / "ilceler" / f"{slug}.json"
        if ilce_json_yolu.exists():
            try:
                veri = json.loads(ilce_json_yolu.read_text(encoding="utf-8"))
                json_sorgular = list(veri.get("gorsel_arama_terimleri", []))
                for mekan in veri.get("gorulecek_yerler", []):
                    if mekan.get("wikidata_qid"):
                        qidler.append(mekan["wikidata_qid"])
                    if mekan.get("gorsel_arama_terimi"):
                        json_sorgular.append(mekan["gorsel_arama_terimi"])
                sorgular = json_sorgular + sorgular
            except Exception:
                pass

        inen = hedef_icin_sec_ve_indir(
            session=session,
            ham_klasor=ham_klasor,
            on_ek=slug,
            hedef_adet=ilce_basi,
            qidler=qidler,
            sorgular=sorgular,
            anahtar_terimler=[temiz_ad, slug, il["il_adi"], il["il_slug"]],
            kullanilanlar=kullanilanlar,
            min_genislik=min_genislik,
            yenile=yenile,
            hedef_plaka=plaka,
            hedef_il_adi=il["il_adi"],
            hedef_il_slug=il["il_slug"],
            diger_il_desenleri=diger_il_desenleri,
        )

        if inen == 0:
            eksik_ilceler.append(c["ilce_adi"])
            if guncelle and c["durum"] == "dogrulandi":
                with conn:
                    conn.execute(
                        "UPDATE ilceler SET durum = 'gorsel_manuel', notlar = 'Wikimedia otomatik bulamadı', guncelleme_zamani = datetime('now', 'localtime') WHERE id = ?",
                        (c["id"],),
                    )
                    conn.execute(
                        """
                        INSERT INTO islem_log (hedef_tip, plaka, ilce_slug, eski_durum, yeni_durum, aciklama)
                        VALUES ('ilce', ?, ?, 'dogrulandi', 'gorsel_manuel', '03_gorsel_cek.py uygun görsel bulamadı')
                        """,
                        (plaka, slug),
                    )

    print(f"\n--- {plaka} {il['il_adi']} ÇEKİM ÖZETİ ---")
    print(f"İndirilen benzersiz görsel: {len(kullanilanlar)}")
    if eksik_ilceler:
        print(f"Manuel görsel gereken ilçeler ({len(eksik_ilceler)}): {', '.join(eksik_ilceler)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Wikidata + Wikimedia Commons'tan telifsiz yüksek çözünürlüklü görseller çeker.")
    parser.add_argument("--plaka", help="Tek bir ilin görsellerini çek (ör: 74)")
    parser.add_argument("--ilce-basi", type=int, default=2, help="Her ilçe için hedef görsel sayısı (varsayılan: 2)")
    parser.add_argument("--min-genislik", type=int, default=1200, help="Minimum görsel genişliği px (varsayılan: 1200)")
    parser.add_argument("--yenile", action="store_true", help="Mevcut ham görselleri temizleyip yeniden indir")
    parser.add_argument("--guncelle", action="store_true", help="Bulunamayan doğrulanmış ilçeleri DB'de gorsel_manuel işaretle")
    args = parser.parse_args()

    if not args.plaka:
        parser.print_help()
        return

    conn = db_baglan()
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    try:
        il_isle(
            conn=conn,
            session=session,
            plaka=args.plaka.zfill(2),
            ilce_basi=args.ilce_basi,
            min_genislik=args.min_genislik,
            yenile=args.yenile,
            guncelle=args.guncelle,
        )
    finally:
        session.close()
        conn.close()


if __name__ == "__main__":
    main()