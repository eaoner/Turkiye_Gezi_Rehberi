import argparse
import io
import json
import sys
from pathlib import Path
from PIL import Image, ImageCms, ImageOps

PROJE_KOKU = Path(__file__).resolve().parent.parent
ILLER_KLASORU = PROJE_KOKU / "iller"

# Dergi standart ölçüleri (3:2 oran — sıfır düzen kayması)
KAPAK_BOYUT = (1800, 1200)
ILCE_BOYUT = (1200, 800)
JPEG_KALITE = 84


def srgb_donustur(img: Image.Image) -> Image.Image:
    """EXIF yönünü düzeltir, ICC profilini sRGB'ye çevirir ve temiz RGB döner."""
    img = ImageOps.exif_transpose(img)

    # Şeffaflık (RGBA/LA/P) varsa beyaz zemin üzerine birleştir
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        zemin = Image.new("RGB", rgba.size, (255, 255, 255))
        zemin.paste(rgba, mask=rgba.split()[-1])
        img = zemin
    else:
        icc_profil = img.info.get("icc_profile")
        if icc_profil and img.mode in ("RGB", "CMYK"):
            try:
                kaynak_profil = ImageCms.ImageCmsProfile(io.BytesIO(icc_profil))
                hedef_profil = ImageCms.createProfile("sRGB")
                img = ImageCms.profileToProfile(img, kaynak_profil, hedef_profil, outputMode="RGB")
            except Exception:
                img = img.convert("RGB")
        elif img.mode != "RGB":
            img = img.convert("RGB")

    return img


def il_gorsellerini_isle(il_klasor: Path, yenile: bool) -> None:
    ham_klasor = il_klasor / "gorseller" / "ham"
    islenmis_klasor = il_klasor / "gorseller" / "islenmis"
    islenmis_klasor.mkdir(parents=True, exist_ok=True)

    ham_dosyalar = sorted(
        p for p in ham_klasor.iterdir()
        if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png")
    )
    if not ham_dosyalar:
        print(f"[UYARI] {il_klasor.name}: İşlenecek ham görsel bulunamadı.")
        return

    print(f"\n=== {il_klasor.name} GÖRSEL OPTİMİZASYONU ===")
    toplam_ham_kb = 0.0
    toplam_islenmis_kb = 0.0
    kunye_listesi: list[dict] = []

    for ham_yol in ham_dosyalar:
        hedef_boyut = KAPAK_BOYUT if ham_yol.stem == "kapak" else ILCE_BOYUT
        cikti_yol = islenmis_klasor / f"{ham_yol.stem}.jpg"
        ham_meta_yol = ham_yol.with_suffix(".meta.json")
        islenmis_meta_yol = islenmis_klasor / f"{ham_yol.stem}.meta.json"

        ham_kb = ham_yol.stat().st_size / 1024
        toplam_ham_kb += ham_kb

        if not yenile and cikti_yol.exists() and islenmis_meta_yol.exists():
            islenmis_kb = cikti_yol.stat().st_size / 1024
            toplam_islenmis_kb += islenmis_kb
            try:
                kunye_listesi.append(json.loads(islenmis_meta_yol.read_text(encoding="utf-8")))
            except Exception:
                pass
            print(f"  [ATLA] {cikti_yol.name:<22} ({islenmis_kb:.1f} KB)")
            continue

        try:
            with Image.open(ham_yol) as img:
                temiz = srgb_donustur(img)
                # Merkezden orantılı kırpma (3:2) + LANCZOS yeniden örnekleme
                son = ImageOps.fit(
                    temiz,
                    hedef_boyut,
                    method=Image.Resampling.LANCZOS,
                    centering=(0.5, 0.5),
                )
                son.save(
                    cikti_yol,
                    format="JPEG",
                    quality=JPEG_KALITE,
                    optimize=True,
                    progressive=True,
                )
        except Exception as e:
            print(f"  [HATA] {ham_yol.name} işlenemedi: {e}")
            continue

        islenmis_kb = cikti_yol.stat().st_size / 1024
        toplam_islenmis_kb += islenmis_kb

        # Lisans künyesini güncelleyip islenmis/ klasörüne kopyala
        meta = {}
        if ham_meta_yol.exists():
            try:
                meta = json.loads(ham_meta_yol.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
        else:
            print(f"  [UYARI] {ham_yol.name} için .meta.json lisans künyesi eksik!")

        meta.update({
            "islenmis_dosya": cikti_yol.name,
            "hedef_anahtar": ham_yol.stem,
            "islenmis_genislik": hedef_boyut[0],
            "islenmis_yukseklik": hedef_boyut[1],
            "islenmis_boyut_kb": round(islenmis_kb, 1),
        })
        islenmis_meta_yol.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        kunye_listesi.append(meta)

        tasarruf = (1 - islenmis_kb / ham_kb) * 100 if ham_kb > 0 else 0
        print(
            f"  [OK]   {cikti_yol.name:<22} | {hedef_boyut[0]}x{hedef_boyut[1]} | "
            f"{ham_kb:7.1f} KB -> {islenmis_kb:6.1f} KB ({tasarruf:+.1f}%)"
        )

    # Faz 4 dergi şablonunun doğrudan okuyacağı toplu künye dosyası
    (islenmis_klasor / "kunye_listesi.json").write_text(
        json.dumps(kunye_listesi, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(
        f"--- ÖZET: {len(kunye_listesi)} görsel | "
        f"Ham: {toplam_ham_kb / 1024:.2f} MB -> İşlenmiş: {toplam_islenmis_kb / 1024:.2f} MB ---"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Ham görselleri dergi formatına (sRGB, 3:2, optimize JPEG) dönüştürür.")
    parser.add_argument("--plaka", help="Tek bir ilin görsellerini işle (ör: 74)")
    parser.add_argument("--tumu", action="store_true", help="Ham görseli bulunan tüm illeri işle")
    parser.add_argument("--yenile", action="store_true", help="Mevcut işlenmiş görselleri baştan üret")
    args = parser.parse_args()

    hedefler: list[Path] = []
    if args.plaka:
        hedefler = sorted(ILLER_KLASORU.glob(f"{args.plaka.zfill(2)}_*"))
    elif args.tumu:
        hedefler = sorted(p for p in ILLER_KLASORU.iterdir() if p.is_dir())
    else:
        parser.print_help()
        return

    for klasor in hedefler:
        il_gorsellerini_isle(klasor, args.yenile)


if __name__ == "__main__":
    main()