import argparse
import json
import sqlite3
import sys
from pathlib import Path

DB_YOLU = Path(__file__).resolve().parent.parent / "proje.db"

ILCE_DURUMLARI = (
    "bekliyor", "veri_hazir", "dogrulandi",
    "gorsel_onayli", "gorsel_manuel", "derlendi", "qa_gecti",
)
IL_DURUMLARI = (
    "bekliyor", "ozet_hazir", "ozet_dogrulandi", "derlendi", "qa_gecti",
)


def baglan() -> sqlite3.Connection:
    if not DB_YOLU.exists():
        print("HATA: proje.db bulunamadı. Önce 'python betikler/01_kurulum.py' çalıştırın.", file=sys.stderr)
        sys.exit(1)
    conn = sqlite3.connect(DB_YOLU, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 10000;")
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def komut_ozet(args: argparse.Namespace) -> None:
    conn = baglan()
    try:
        il_durum = conn.execute(
            "SELECT durum, COUNT(*) AS sayi FROM iller GROUP BY durum"
        ).fetchall()
        ilce_durum = conn.execute(
            "SELECT durum, COUNT(*) AS sayi FROM ilceler GROUP BY durum"
        ).fetchall()
        bolge_ozet = conn.execute(
            """
            SELECT i.bolge,
                   COUNT(DISTINCT i.plaka) AS il_sayisi,
                   COUNT(c.id) AS ilce_sayisi,
                   SUM(CASE WHEN c.durum = 'qa_gecti' THEN 1 ELSE 0 END) AS biten_ilce
            FROM iller i
            LEFT JOIN ilceler c ON i.plaka = c.plaka
            GROUP BY i.bolge
            ORDER BY i.bolge
            """
        ).fetchall()
    finally:
        conn.close()

    if args.json:
        print(json.dumps({
            "iller": [dict(r) for r in il_durum],
            "ilceler": [dict(r) for r in ilce_durum],
            "bolgeler": [dict(r) for r in bolge_ozet],
        }, ensure_ascii=False, indent=2))
        return

    print("\n=== İL DURUMLARI ===")
    for r in il_durum:
        print(f"  {r['durum']:<16}: {r['sayi']}")

    print("\n=== İLÇE DURUMLARI ===")
    for r in ilce_durum:
        print(f"  {r['durum']:<16}: {r['sayi']}")

    print("\n=== BÖLGE BAZLI ÖZET ===")
    print(f"  {'Bölge':<20} {'İl':>4} {'İlçe':>6} {'Tamamlanan':>11}")
    print("  " + "-" * 45)
    for r in bolge_ozet:
        print(f"  {r['bolge']:<20} {r['il_sayisi']:>4} {r['ilce_sayisi']:>6} {r['biten_ilce']:>11}")


def komut_il(args: argparse.Namespace) -> None:
    plaka = args.plaka.zfill(2)
    conn = baglan()
    try:
        il = conn.execute("SELECT * FROM iller WHERE plaka = ?", (plaka,)).fetchone()
        if not il:
            print(f"HATA: {plaka} plakalı il bulunamadı.", file=sys.stderr)
            sys.exit(1)
        ilceler = conn.execute(
            "SELECT * FROM ilceler WHERE plaka = ? ORDER BY merkez_mi DESC, ilce_slug ASC",
            (plaka,),
        ).fetchall()
    finally:
        conn.close()

    if args.json:
        print(json.dumps({
            "il": dict(il),
            "ilceler": [dict(c) for c in ilceler],
        }, ensure_ascii=False, indent=2))
        return

    print(f"\n=== {il['plaka']} - {il['il_adi']} ({il['bolge']}) ===")
    print(f"Klasör: iller/{il['plaka']}_{il['il_slug']}/  |  Durum: {il['durum']}  |  Q-ID: {il['il_qid']}")
    print(f"\n  {'Slug':<20} {'İlçe Adı':<24} {'Durum':<15} {'Q-ID'}")
    print("  " + "-" * 72)
    for c in ilceler:
        print(f"  {c['ilce_slug']:<20} {c['ilce_adi']:<24} {c['durum']:<15} {c['ilce_qid']}")


def komut_siradaki(args: argparse.Namespace) -> None:
    conn = baglan()
    try:
        sorgu = """
            SELECT c.plaka, i.il_adi, i.il_slug, c.ilce_adi, c.ilce_slug, c.ilce_qid, c.durum
            FROM ilceler c
            JOIN iller i ON c.plaka = i.plaka
            WHERE c.durum = ?
        """
        parametreler = [args.durum]
        if args.plaka:
            sorgu += " AND c.plaka = ?"
            parametreler.append(args.plaka.zfill(2))
        sorgu += " ORDER BY c.plaka ASC, c.merkez_mi DESC, c.ilce_slug ASC LIMIT ?"
        parametreler.append(args.adet)
        satirlar = conn.execute(sorgu, parametreler).fetchall()
    finally:
        conn.close()

    if args.json:
        print(json.dumps([dict(r) for r in satirlar], ensure_ascii=False, indent=2))
        return

    if not satirlar:
        print(f"'{args.durum}' durumunda bekleyen ilçe bulunamadı.")
        return

    print(f"\n=== SIRADAKİ {len(satirlar)} İLÇE (durum: {args.durum}) ===")
    for r in satirlar:
        hedef = f"iller/{r['plaka']}_{r['il_slug']}/ilceler/{r['ilce_slug']}.json"
        print(f"  [{r['plaka']}] {r['il_adi']} / {r['ilce_adi']:<22} -> {hedef} ({r['ilce_qid']})")


def komut_guncelle(args: argparse.Namespace) -> None:
    plaka = args.plaka.zfill(2)
    conn = baglan()
    try:
        with conn:
            mevcut = conn.execute(
                "SELECT id, durum FROM ilceler WHERE plaka = ? AND ilce_slug = ?",
                (plaka, args.slug),
            ).fetchone()
            if not mevcut:
                print(f"HATA: {plaka} / {args.slug} ilçesi bulunamadı.", file=sys.stderr)
                sys.exit(1)

            conn.execute(
                """
                UPDATE ilceler
                SET durum = ?, notlar = COALESCE(?, notlar), guncelleme_zamani = datetime('now', 'localtime')
                WHERE id = ?
                """,
                (args.durum, args.notlar, mevcut["id"]),
            )
            conn.execute(
                """
                INSERT INTO islem_log (hedef_tip, plaka, ilce_slug, eski_durum, yeni_durum, aciklama)
                VALUES ('ilce', ?, ?, ?, ?, ?)
                """,
                (plaka, args.slug, mevcut["durum"], args.durum, args.notlar or ""),
            )
        print(f"GÜNCELLENDİ: {plaka}/{args.slug} ({mevcut['durum']} -> {args.durum})")
    finally:
        conn.close()


def komut_il_guncelle(args: argparse.Namespace) -> None:
    plaka = args.plaka.zfill(2)
    conn = baglan()
    try:
        with conn:
            mevcut = conn.execute(
                "SELECT durum FROM iller WHERE plaka = ?", (plaka,)
            ).fetchone()
            if not mevcut:
                print(f"HATA: {plaka} plakalı il bulunamadı.", file=sys.stderr)
                sys.exit(1)
            conn.execute(
                """
                UPDATE iller
                SET durum = ?, guncelleme_zamani = datetime('now', 'localtime')
                WHERE plaka = ?
                """,
                (args.durum, plaka),
            )
            conn.execute(
                """
                INSERT INTO islem_log (hedef_tip, plaka, eski_durum, yeni_durum, aciklama)
                VALUES ('il', ?, ?, ?, ?)
                """,
                (plaka, mevcut["durum"], args.durum, args.notlar or ""),
            )
        print(f"İL GÜNCELLENDİ: {plaka} ({mevcut['durum']} -> {args.durum})")
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="proje.db atomik durum yönetim aracı")
    parser.add_argument("--json", action="store_true", help="Çıktıyı JSON formatında ver")
    sub = parser.add_subparsers(dest="komut", required=True)

    p_ozet = sub.add_parser("ozet", help="Genel ve bölge bazlı ilerleme özeti")
    p_ozet.set_defaults(func=komut_ozet)

    p_il = sub.add_parser("il", help="Tek bir ilin ve ilçelerinin durumu")
    p_il.add_argument("plaka", help="İl plaka kodu (ör: 74)")
    p_il.set_defaults(func=komut_il)

    p_sira = sub.add_parser("siradaki", help="İşlenecek sıradaki ilçeleri listele")
    p_sira.add_argument("--plaka", help="Belirli bir ile filtrele (ör: 74)")
    p_sira.add_argument("--durum", default="bekliyor", choices=ILCE_DURUMLARI)
    p_sira.add_argument("--adet", type=int, default=5)
    p_sira.set_defaults(func=komut_siradaki)

    p_gun = sub.add_parser("guncelle", help="İlçe durumunu atomik olarak güncelle")
    p_gun.add_argument("--plaka", required=True)
    p_gun.add_argument("--slug", required=True)
    p_gun.add_argument("--durum", required=True, choices=ILCE_DURUMLARI)
    p_gun.add_argument("--notlar", default=None)
    p_gun.set_defaults(func=komut_guncelle)

    p_ilg = sub.add_parser("il-guncelle", help="İl özet/derleme durumunu güncelle")
    p_ilg.add_argument("--plaka", required=True)
    p_ilg.add_argument("--durum", required=True, choices=IL_DURUMLARI)
    p_ilg.add_argument("--notlar", default=None)
    p_ilg.set_defaults(func=komut_il_guncelle)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()