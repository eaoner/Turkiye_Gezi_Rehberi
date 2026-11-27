import argparse
import subprocess
import sys
from pathlib import Path

PROJE_KOKU = Path(__file__).resolve().parent.parent
BETIKLER = PROJE_KOKU / "betikler"
ILLER_KLASORU = PROJE_KOKU / "iller"


def adim_calistir(adim_adi: str, komut: list[str]) -> bool:
    print(f"\n{'=' * 60}")
    print(f">>> {adim_adi}")
    print(f"{'=' * 60}")
    sonuc = subprocess.run(komut, cwd=str(PROJE_KOKU))
    if sonuc.returncode != 0:
        print(f"\n[DURDURULDU] '{adim_adi}' başarısız oldu (çıkış kodu: {sonuc.returncode}).")
        return False
    return True


def tek_il_calistir(plaka: str, yenile_gorsel: bool, atla_gorsel: bool) -> bool:
    py = sys.executable
    p = plaka.zfill(2)

    adimlar: list[tuple[str, list[str]]] = [
        (
            f"[{p}] 1/5 Şema ve Uçuculuk Doğrulaması",
            [py, str(BETIKLER / "02_dogrula.py"), "--plaka", p, "--guncelle", "--kati"],
        ),
    ]

    if not atla_gorsel:
        cek_komut = [py, str(BETIKLER / "03_gorsel_cek.py"), "--plaka", p, "--guncelle"]
        isle_komut = [py, str(BETIKLER / "04_gorsel_isle.py"), "--plaka", p]
        if yenile_gorsel:
            cek_komut.append("--yenile")
            isle_komut.append("--yenile")
        adimlar.append((f"[{p}] 2/5 Telifsiz Görsel Çekimi", cek_komut))
        adimlar.append((f"[{p}] 3/5 Görsel Optimizasyonu (Pillow)", isle_komut))

    adimlar.extend([
        (
            f"[{p}] 4/5 Dergi Derleme (HTML + A4 PDF)",
            [py, str(BETIKLER / "05_derle.py"), "--plaka", p, "--guncelle"],
        ),
        (
            f"[{p}] 5/5 Otomatik PDF QA ve Önizleme",
            [py, str(BETIKLER / "06_pdf_denetle.py"), "--plaka", p, "--onizleme", "--guncelle"],
        ),
    ])

    for adim_adi, komut in adimlar:
        if not adim_calistir(adim_adi, komut):
            return False

    print(f"\n[TAMAMLANDI] Plaka {p} tüm hattan başarıyla geçti!")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Bir ilin tüm üretim hattını (02 -> 06) tek komutla çalıştırır.")
    parser.add_argument("--plaka", help="İşlenecek ilin plaka kodu (ör: 78)")
    parser.add_argument("--yenile-gorsel", action="store_true", help="Görselleri baştan indirip yeniden işle")
    parser.add_argument("--atla-gorsel", action="store_true", help="Görsel adımlarını atla (sadece metin/CSS güncellemesinde)")
    parser.add_argument("--tumu-yeniden-derle", action="store_true", help="il_ozeti.json hazır tüm illeri görsel indirmeden yeniden derle ve QA yap")
    args = parser.parse_args()

    if args.tumu_yeniden_derle:
        hazir_plakalar = [
            k.name.split("_", 1)[0]
            for k in sorted(ILLER_KLASORU.iterdir())
            if k.is_dir() and (k / "il_ozeti.json").exists()
        ]
        if not hazir_plakalar:
            print("Derlenecek hazır il bulunamadı.")
            return
        basarili, hatali = 0, 0
        for p in hazir_plakalar:
            if tek_il_calistir(p, yenile_gorsel=False, atla_gorsel=True):
                basarili += 1
            else:
                hatali += 1
        print(f"\n=== TOPLU YENİDEN DERLEME: {basarili} başarılı, {hatali} hatalı ===")
        if hatali > 0:
            sys.exit(1)
        return

    if not args.plaka:
        parser.print_help()
        return

    if not tek_il_calistir(args.plaka, args.yenile_gorsel, args.atla_gorsel):
        sys.exit(1)


if __name__ == "__main__":
    main()