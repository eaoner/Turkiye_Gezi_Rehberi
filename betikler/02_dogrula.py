import argparse
import json
import sqlite3
import sys
from pathlib import Path
from pydantic import ValidationError

PROJE_KOKU = Path(__file__).resolve().parent.parent
if str(PROJE_KOKU) not in sys.path:
    sys.path.insert(0, str(PROJE_KOKU))

from sablonlar.semalar import IlOzeti, IlceRaporu, klise_tara

DB_YOLU = PROJE_KOKU / "proje.db"
ILLER_KLASORU = PROJE_KOKU / "iller"
SABLONLAR_KLASORU = PROJE_KOKU / "sablonlar"


def db_baglan() -> sqlite3.Connection:
    if not DB_YOLU.exists():
        print("HATA: proje.db bulunamadı.", file=sys.stderr)
        sys.exit(1)
    conn = sqlite3.connect(DB_YOLU, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 10000;")
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def semalari_uret() -> None:
    il_sema = SABLONLAR_KLASORU / "il_ozeti.schema.json"
    ilce_sema = SABLONLAR_KLASORU / "ilce.schema.json"

    il_sema.write_text(
        json.dumps(IlOzeti.model_json_schema(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    ilce_sema.write_text(
        json.dumps(IlceRaporu.model_json_schema(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"JSON şemaları üretildi:\n  - {il_sema}\n  - {ilce_sema}")


def il_ozeti_dogrula(
    dosya: Path, conn: sqlite3.Connection, guncelle: bool, kati_klise: bool
) -> bool:
    try:
        ham = json.loads(dosya.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"[HATA] {dosya}: JSON okunamadı -> {e}")
        return False

    try:
        model = IlOzeti.model_validate(ham)
    except ValidationError as e:
        print(f"[HATA] {dosya}: Şema doğrulama başarısız:")
        for err in e.errors():
            konum = ".".join(str(x) for x in err["loc"])
            print(f"   - {konum}: {err['msg']}")
        return False

    # proje.db ile çapraz kontrol
    kayit = conn.execute(
        "SELECT plaka, il_adi, il_slug, il_qid, bolge, durum FROM iller WHERE plaka = ?",
        (model.plaka,),
    ).fetchone()
    if not kayit:
        print(f"[HATA] {dosya}: '{model.plaka}' plakalı il proje.db'de yok.")
        return False

    uyusmazliklar = []
    for alan in ("il_adi", "il_slug", "il_qid", "bolge"):
        if getattr(model, alan) != kayit[alan]:
            uyusmazliklar.append(
                f"{alan}: dosyada='{getattr(model, alan)}', db='{kayit[alan]}'"
            )
    if uyusmazliklar:
        print(f"[HATA] {dosya}: Veritabanı eşleşmedi -> {'; '.join(uyusmazliklar)}")
        return False

    uyarilar = klise_tara(ham)
    for u in uyarilar:
        print(f"[UYARI] {dosya}: {u}")
    if kati_klise and uyarilar:
        print(f"[HATA] {dosya}: --kati modu klişe içerdiği için reddetti.")
        return False

    if guncelle and kayit["durum"] in ("bekliyor", "ozet_hazir"):
        with conn:
            conn.execute(
                "UPDATE iller SET durum = 'ozet_dogrulandi', guncelleme_zamani = datetime('now', 'localtime') WHERE plaka = ?",
                (model.plaka,),
            )
            conn.execute(
                """
                INSERT INTO islem_log (hedef_tip, plaka, eski_durum, yeni_durum, aciklama)
                VALUES ('il', ?, ?, 'ozet_dogrulandi', '02_dogrula.py otomatik onay')
                """,
                (model.plaka, kayit["durum"]),
            )
        print(f"[OK + DB] {dosya.relative_to(PROJE_KOKU)} -> ozet_dogrulandi")
    else:
        print(f"[OK] {dosya.relative_to(PROJE_KOKU)}")
    return True


def ilce_dogrula(
    dosya: Path, conn: sqlite3.Connection, guncelle: bool, kati_klise: bool
) -> bool:
    try:
        ham = json.loads(dosya.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"[HATA] {dosya}: JSON okunamadı -> {e}")
        return False

    try:
        model = IlceRaporu.model_validate(ham)
    except ValidationError as e:
        print(f"[HATA] {dosya}: Şema doğrulama başarısız:")
        for err in e.errors():
            konum = ".".join(str(x) for x in err["loc"])
            print(f"   - {konum}: {err['msg']}")
        return False

    # Dosya adı ile slug eşleşmesi
    if dosya.stem != model.ilce_slug:
        print(f"[HATA] {dosya}: Dosya adı ('{dosya.stem}') ile ilce_slug ('{model.ilce_slug}') uyuşmuyor.")
        return False

    # proje.db ile çapraz kontrol
    kayit = conn.execute(
        """
        SELECT c.id, c.plaka, i.il_adi, c.ilce_adi, c.ilce_slug, c.ilce_qid, c.durum
        FROM ilceler c
        JOIN iller i ON c.plaka = i.plaka
        WHERE c.plaka = ? AND c.ilce_slug = ?
        """,
        (model.plaka, model.ilce_slug),
    ).fetchone()
    if not kayit:
        print(f"[HATA] {dosya}: {model.plaka}/{model.ilce_slug} kaydı proje.db'de bulunamadı.")
        return False

    uyusmazliklar = []
    for alan in ("il_adi", "ilce_adi", "ilce_qid"):
        if getattr(model, alan) != kayit[alan]:
            uyusmazliklar.append(
                f"{alan}: dosyada='{getattr(model, alan)}', db='{kayit[alan]}'"
            )
    if uyusmazliklar:
        print(f"[HATA] {dosya}: Veritabanı eşleşmedi -> {'; '.join(uyusmazliklar)}")
        return False

    uyarilar = klise_tara(ham)
    for u in uyarilar:
        print(f"[UYARI] {dosya}: {u}")
    if kati_klise and uyarilar:
        print(f"[HATA] {dosya}: --kati modu klişe içerdiği için reddetti.")
        return False

    if guncelle and kayit["durum"] in ("bekliyor", "veri_hazir"):
        with conn:
            conn.execute(
                "UPDATE ilceler SET durum = 'dogrulandi', guncelleme_zamani = datetime('now', 'localtime') WHERE id = ?",
                (kayit["id"],),
            )
            conn.execute(
                """
                INSERT INTO islem_log (hedef_tip, plaka, ilce_slug, eski_durum, yeni_durum, aciklama)
                VALUES ('ilce', ?, ?, ?, 'dogrulandi', '02_dogrula.py otomatik onay')
                """,
                (model.plaka, model.ilce_slug, kayit["durum"]),
            )
        print(f"[OK + DB] {dosya.relative_to(PROJE_KOKU)} -> dogrulandi")
    else:
        print(f"[OK] {dosya.relative_to(PROJE_KOKU)}")
    return True


def kendi_testini_calistir() -> None:
    """Doğrulayıcının hem geçerli hem uçucu/hatalı veriyi doğru yakaladığını test eder."""
    ornek_gecerli = {
        "plaka": "74",
        "il_adi": "Bartın",
        "ilce_adi": "Amasra",
        "ilce_slug": "amasra",
        "ilce_qid": "Q15960770",
        "spot": "Karadeniz'in korunaklı iki koyuna yaslanan Amasra, Ceneviz surları ve taş işçiliğiyle üç bin yıllık kıyı mirasını taşır.",
        "genel_bakis": (
            "Batı Karadeniz kıyısında küçük bir yarımada ve ona köprüyle bağlanan Boztepe Adası üzerine kurulu olan Amasra, "
            "antik dönemden bu yana doğal liman niteliğiyle öne çıkar. Sesamos adıyla başlayan yerleşim tarihi Roma, Bizans, "
            "Ceneviz ve Osmanlı katmanlarını aynı silüette birleştirir. Dar taş sokaklar, ahşap oymacılığı geleneği ve denize "
            "inen dik yamaçlar ilçeye kendine özgü bir kıyı karakteri kazandırır. Karadeniz'in hırçın dalgalarından iki ayrı "
            "limanla korunan yerleşim, hem kıyı yürüyüşleri hem de tarihsel kent dokusunu gözlemlemek için sakin bir duraktır."
        ),
        "gorulecek_yerler": [
            {
                "ad": "Amasra Kalesi ve Kemere Köprüsü",
                "kategori": "Tarihi Yapı",
                "aciklama": "Bizans döneminde inşa edilip Cenevizlilerce onarılan kale, Sormagir ve Zindan adındaki iki ana bölümden oluşur; iki yakayı tek kemerli taş köprü bağlar.",
                "gorsel_arama_terimi": "Amasra Castle Kemere Bridge",
                "wikidata_qid": "Q6077558",
            },
            {
                "ad": "Kuşkayası Yol Anıtı",
                "kategori": "Antik Kent",
                "aciklama": "Roma İmparatoru Claudius döneminde ana kayaya oyulmuş kartal ve insan figürlü anıt, antik dönem Karadeniz yol ağının nadir örneklerindendir.",
                "gorsel_arama_terimi": "Kuşkayası Yol Anıtı Amasra",
            },
        ],
        "yoresel_lezzetler": [
            {
                "ad": "Amasra Salatası",
                "aciklama": "Mevsimine göre yirmiden fazla taze ot ve sebzenin ince doğranıp katmanlar halinde dizilmesiyle hazırlanan kıyı mutfağının simge tabağıdır.",
            }
        ],
        "ziyaret_notlari": {
            "ideal_mevsim": "İlkbahar sonu ve sonbahar başı, hem serin yürüyüş havası hem de berrak kıyı manzarası sunar.",
            "ulasim_notu": "Bartın il merkezinden kıyı tünelleriyle kısa bir kara yolculuğuyla ulaşılır; ilçe içi yürüyerek gezilebilir.",
            "kulturel_ipucu": "Çekiciler Çarşısı'nda şimşir ve ıhlamur ağacından yapılan geleneksel ahşap oymacılığı geleneği incelenebilir.",
        },
        "gorsel_arama_terimleri": ["Amasra panorama Turkey", "Amasra Castle Kemere Bridge"],
    }

    # 1) Geçerli veri testi
    IlceRaporu.model_validate(ornek_gecerli)
    print("[TEST 1 GEÇTİ] Geçerli Amasra örneği şemadan sorunsuz geçti.")

    # 2) Uçucu bilgi yakalama testi (fiyat + işletme adı + saat)
    bozuk = json.loads(json.dumps(ornek_gecerli))
    bozuk["ziyaret_notlari"]["ulasim_notu"] = "Müze giriş ücreti 150 TL olup 09:00 sonrası açıktır, sahil kafesinde mola verilebilir."
    try:
        IlceRaporu.model_validate(bozuk)
        print("[TEST 2 BAŞARISIZ] Uçucu veri yakalanamadı!")
        sys.exit(1)
    except ValidationError as e:
        print("[TEST 2 GEÇTİ] Uçucu veri (ücret/saat/kafe) başarıyla reddedildi:")
        print(f"   -> {e.errors()[0]['msg']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="İl ve ilçe JSON dosyalarını Pydantic + proje.db ile doğrular.")
    parser.add_argument("--plaka", help="Belirli bir ilin tüm JSON dosyalarını doğrula (ör: 74)")
    parser.add_argument("--dosya", help="Tek bir JSON dosyasını doğrula")
    parser.add_argument("--tumu", action="store_true", help="Tüm 81 ildeki mevcut JSON dosyalarını doğrula")
    parser.add_argument("--guncelle", action="store_true", help="Doğrulanan kayıtların proje.db durumunu güncelle")
    parser.add_argument("--kati", action="store_true", help="Klişe ifadeleri de hata olarak reddet")
    parser.add_argument("--sema-uret", action="store_true", help="Ajanlar için JSON Schema dosyalarını üret")
    parser.add_argument("--test", action="store_true", help="Doğrulayıcı iç testlerini çalıştır")
    args = parser.parse_args()

    if args.sema_uret:
        semalari_uret()
    if args.test:
        kendi_testini_calistir()
    if (args.sema_uret or args.test) and not (args.plaka or args.dosya or args.tumu):
        return

    hedef_dosyalar: list[Path] = []
    if args.dosya:
        hedef_dosyalar.append(Path(args.dosya).resolve())
    elif args.plaka:
        plaka = args.plaka.zfill(2)
        for klasor in sorted(ILLER_KLASORU.glob(f"{plaka}_*")):
            ozet = klasor / "il_ozeti.json"
            if ozet.exists():
                hedef_dosyalar.append(ozet)
            hedef_dosyalar.extend(sorted((klasor / "ilceler").glob("*.json")))
    elif args.tumu:
        for klasor in sorted(ILLER_KLASORU.iterdir()):
            if not klasor.is_dir():
                continue
            ozet = klasor / "il_ozeti.json"
            if ozet.exists():
                hedef_dosyalar.append(ozet)
            hedef_dosyalar.extend(sorted((klasor / "ilceler").glob("*.json")))
    else:
        parser.print_help()
        return

    if not hedef_dosyalar:
        print("Doğrulanacak JSON dosyası bulunamadı.")
        return

    conn = db_baglan()
    basarili = 0
    hatali = 0
    try:
        for dosya in hedef_dosyalar:
            if dosya.name == "il_ozeti.json":
                ok = il_ozeti_dogrula(dosya, conn, args.guncelle, args.kati)
            else:
                ok = ilce_dogrula(dosya, conn, args.guncelle, args.kati)
            if ok:
                basarili += 1
            else:
                hatali += 1
    finally:
        conn.close()

    print(f"\n=== DOĞRULAMA ÖZETİ: {basarili} başarılı, {hatali} hatalı ===")
    if hatali > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()