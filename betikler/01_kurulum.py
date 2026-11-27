import argparse
import csv
import sqlite3
import sys
from pathlib import Path

PROJE_KOKU = Path(__file__).resolve().parent.parent
CSV_YOLU = PROJE_KOKU / "veri" / "turkiye_il_ilce.csv"
DB_YOLU = PROJE_KOKU / "proje.db"
ILLER_KLASORU = PROJE_KOKU / "iller"

SEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 10000;

CREATE TABLE IF NOT EXISTS iller (
    plaka TEXT PRIMARY KEY,
    il_adi TEXT NOT NULL,
    il_slug TEXT NOT NULL UNIQUE,
    il_qid TEXT NOT NULL,
    bolge TEXT NOT NULL,
    buyuksehir INTEGER NOT NULL CHECK (buyuksehir IN (0, 1)),
    durum TEXT NOT NULL DEFAULT 'bekliyor'
        CHECK (durum IN ('bekliyor', 'ozet_hazir', 'ozet_dogrulandi', 'derlendi', 'qa_gecti')),
    guncelleme_zamani TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS ilceler (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plaka TEXT NOT NULL REFERENCES iller(plaka) ON DELETE CASCADE,
    ilce_adi TEXT NOT NULL,
    ilce_slug TEXT NOT NULL,
    ilce_qid TEXT NOT NULL,
    merkez_mi INTEGER NOT NULL CHECK (merkez_mi IN (0, 1)),
    durum TEXT NOT NULL DEFAULT 'bekliyor'
        CHECK (durum IN ('bekliyor', 'veri_hazir', 'dogrulandi', 'gorsel_onayli', 'gorsel_manuel', 'derlendi', 'qa_gecti')),
    notlar TEXT DEFAULT '',
    guncelleme_zamani TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (plaka, ilce_slug)
);

CREATE TABLE IF NOT EXISTS islem_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    zaman TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    hedef_tip TEXT NOT NULL CHECK (hedef_tip IN ('il', 'ilce')),
    plaka TEXT NOT NULL,
    ilce_slug TEXT,
    eski_durum TEXT,
    yeni_durum TEXT NOT NULL,
    aciklama TEXT DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_ilceler_durum ON ilceler(durum);
CREATE INDEX IF NOT EXISTS idx_ilceler_plaka ON ilceler(plaka);
"""


def klasor_olustur(plaka: str, il_slug: str) -> None:
    kok = ILLER_KLASORU / f"{plaka}_{il_slug}"
    for alt in ("ilceler", "gorseller/ham", "gorseller/islenmis", "cikti"):
        (kok / alt).mkdir(parents=True, exist_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="81 il klasör iskeletini ve proje.db veritabanını kurar.")
    parser.add_argument("--pilot", type=str, help="Yalnızca belirtilen plaka için klasör açar (ör: 74). Veritabanına tüm CSV yüklenir.")
    args = parser.parse_args()

    if not CSV_YOLU.exists():
        print(f"HATA: {CSV_YOLU} bulunamadı. Önce 'python betikler/00_veri_cek.py' çalıştırın.", file=sys.stderr)
        sys.exit(1)

    with CSV_YOLU.open("r", encoding="utf-8-sig", newline="") as f:
        satirlar = list(csv.DictReader(f))

    conn = sqlite3.connect(DB_YOLU, timeout=10.0)
    try:
        conn.executescript(SEMA_SQL)
        eklenen_il = 0
        eklenen_ilce = 0
        acilan_klasor = set()

        with conn:
            for r in satirlar:
                plaka = r["plaka"].zfill(2)
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO iller (plaka, il_adi, il_slug, il_qid, bolge, buyuksehir)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (plaka, r["il_adi"], r["il_slug"], r["il_qid"], r["bolge"], int(r["buyuksehir"])),
                )
                eklenen_il += cur.rowcount

                cur2 = conn.execute(
                    """
                    INSERT OR IGNORE INTO ilceler (plaka, ilce_adi, ilce_slug, ilce_qid, merkez_mi)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (plaka, r["ilce_adi"], r["ilce_slug"], r["ilce_qid"], int(r["merkez_mi"])),
                )
                eklenen_ilce += cur2.rowcount

                if not args.pilot or args.pilot.zfill(2) == plaka:
                    if plaka not in acilan_klasor:
                        klasor_olustur(plaka, r["il_slug"])
                        acilan_klasor.add(plaka)

        toplam_il = conn.execute("SELECT COUNT(*) FROM iller").fetchone()[0]
        toplam_ilce = conn.execute("SELECT COUNT(*) FROM ilceler").fetchone()[0]
    finally:
        conn.close()

    print("--- KURULUM TAMAMLANDI ---")
    print(f"Veritabanı       : {DB_YOLU}")
    print(f"Toplam İl / Yeni : {toplam_il} / +{eklenen_il}")
    print(f"Toplam İlçe/Yeni : {toplam_ilce} / +{eklenen_ilce}")
    print(f"Açılan İl Klasörü: {len(acilan_klasor)}")


if __name__ == "__main__":
    main()