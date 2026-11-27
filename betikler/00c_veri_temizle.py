import csv
import re
import sys
from collections import defaultdict
from pathlib import Path
import requests

PROJE_KOKU = Path(__file__).resolve().parent.parent
CSV_YOLU = PROJE_KOKU / "veri" / "turkiye_il_ilce.csv"
WIKIDATA_API = "https://www.wikidata.org/w/api.php"
USER_AGENT = "TurkiyeGeziRehberiBot/1.0 (yerel-arastirma-projesi; python-requests)"

RESMI_SAYILAR = {
    "01": 15, "02": 9,  "03": 18, "04": 8,  "05": 7,  "06": 25, "07": 19, "08": 9,  "09": 17, "10": 20,
    "11": 8,  "12": 8,  "13": 7,  "14": 9,  "15": 11, "16": 17, "17": 12, "18": 12, "19": 14, "20": 19,
    "21": 17, "22": 9,  "23": 11, "24": 9,  "25": 20, "26": 14, "27": 9,  "28": 16, "29": 6,  "30": 5,
    "31": 15, "32": 13, "33": 13, "34": 39, "35": 30, "36": 8,  "37": 20, "38": 16, "39": 8,  "40": 7,
    "41": 12, "42": 31, "43": 13, "44": 13, "45": 17, "46": 11, "47": 10, "48": 13, "49": 6,  "50": 8,
    "51": 6,  "52": 19, "53": 12, "54": 16, "55": 17, "56": 7,  "57": 9,  "58": 17, "59": 11, "60": 12,
    "61": 18, "62": 8,  "63": 13, "64": 6,  "65": 13, "66": 14, "67": 8,  "68": 8,  "69": 3,  "70": 6,
    "71": 9,  "72": 6,  "73": 7,  "74": 4,  "75": 6,  "76": 4,  "77": 6,  "78": 6,  "79": 4,  "80": 7,
    "81": 8,
}

YASAKLI_QID = {
    "Q49100785",   # Adıyaman - hatalı eşleşen kayıt
    "Q49105637",   # Konya - Wikimedia yineleme sayfası
    "Q116788474",  # Tunceli - Burmageçit köyü
}

AD_DUZELTMELERI = {
    ("25", "ilica"): "Aziziye",
    ("34", "eyup"): "Eyüpsultan",
    ("42", "selcuklular"): "Selçuklu",
}

# Eksik gelme ihtimali olan ilçeler: (plaka, ilce_adi)
EKSIK_KONTROL = [
    ("34", "Gaziosmanpaşa"),
    ("34", "Şile"),
    ("52", "Altınordu"),
    ("76", "Aralık"),
]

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


def slugify_tr(metin: str) -> str:
    temiz = metin.translate(TR_HARITA).lower()
    temiz = re.sub(r"[^a-z0-9]+", "_", temiz)
    return temiz.strip("_")


def qid_etiket_cek(qidler: list[str]) -> dict[str, str]:
    sonuc: dict[str, str] = {}
    benzersiz = sorted(set(qidler))
    for i in range(0, len(benzersiz), 50):
        parca = benzersiz[i:i + 50]
        yanit = requests.get(
            WIKIDATA_API,
            params={
                "action": "wbgetentities",
                "ids": "|".join(parca),
                "props": "labels|sitelinks",
                "format": "json",
            },
            headers={"User-Agent": USER_AGENT},
            timeout=30,
        )
        yanit.raise_for_status()
        entities = yanit.json().get("entities", {})
        for qid, veri in entities.items():
            sitelinks = veri.get("sitelinks", {})
            labels = veri.get("labels", {})
            ad = None
            if "trwiki" in sitelinks:
                ad = sitelinks["trwiki"]["title"]
            elif "tr" in labels:
                ad = labels["tr"]["value"]
            elif "enwiki" in sitelinks:
                ad = sitelinks["enwiki"]["title"]
            elif "en" in labels:
                ad = labels["en"]["value"]
            elif labels:
                ad = next(iter(labels.values()))["value"]
            if ad:
                sonuc[qid] = ad
    return sonuc


def qid_ara(ilce_adi: str, il_adi: str) -> tuple[str, str]:
    """Eksik ilçe için Wikidata'dan doğru ilçe Q-ID'sini bulur."""
    for sorgu in (f"{ilce_adi}, {il_adi}", f"{ilce_adi} {il_adi}", ilce_adi):
        yanit = requests.get(
            WIKIDATA_API,
            params={
                "action": "wbsearchentities",
                "search": sorgu,
                "language": "tr",
                "limit": 10,
                "format": "json",
            },
            headers={"User-Agent": USER_AGENT},
            timeout=30,
        )
        yanit.raise_for_status()
        sonuclar = yanit.json().get("search", [])
        il_kucuk = il_adi.lower()
        for item in sonuclar:
            aciklama = (item.get("description") or "").lower()
            if il_kucuk in aciklama and ("ilçe" in aciklama or "district" in aciklama or "belediye" in aciklama):
                return item["id"], item.get("description", "")
        for item in sonuclar:
            aciklama = (item.get("description") or "").lower()
            if il_kucuk in aciklama:
                return item["id"], item.get("description", "")
    return "", ""


def ad_temizle(ham_ad: str) -> str:
    ad = ham_ad.strip()
    # Başındaki yabancı idari ön ekleri sil: "Distretto di Kepez", "District of ..."
    ad = re.sub(
        r"^(distretto\s+di|district\s+of|arrondissement\s+de|ilçesi)\s+",
        "",
        ad,
        flags=re.IGNORECASE,
    ).strip()
    # Parantez içi açıklamaları sil
    ad = re.sub(r"\s*\([^)]*\)", "", ad).strip()
    # Virgülden sonraki il adını sil
    if "," in ad:
        ad = ad.split(",", 1)[0].strip()
    # Sonundaki idari ekleri sil
    ad = re.sub(
        r"\s+(ilçesi|ilçe|district|bölgesi|rayon|municipality|province)$",
        "",
        ad,
        flags=re.IGNORECASE,
    ).strip()
    return ad


def qid_numara(qid: str) -> int:
    m = re.search(r"\d+", qid)
    return int(m.group()) if m else 10**12


def main() -> None:
    if not CSV_YOLU.exists():
        print(f"HATA: {CSV_YOLU} bulunamadı.", file=sys.stderr)
        sys.exit(1)

    with CSV_YOLU.open("r", encoding="utf-8-sig", newline="") as f:
        ham_satirlar = list(csv.DictReader(f))

    q_kodlular = [
        r["ilce_qid"]
        for r in ham_satirlar
        if re.fullmatch(r"Q\d+", r["ilce_adi"].strip(), flags=re.IGNORECASE)
    ]
    cozulenler = qid_etiket_cek(q_kodlular) if q_kodlular else {}

    temiz_harita: dict[tuple[str, str], dict] = {}
    il_bilgileri: dict[str, dict] = {}

    for r in ham_satirlar:
        plaka = r["plaka"].zfill(2)
        il_slug = r["il_slug"]
        buyuksehir = int(r["buyuksehir"])
        ilce_qid = r["ilce_qid"].strip()

        il_bilgileri[plaka] = {
            "plaka": plaka,
            "il_adi": r["il_adi"],
            "il_slug": il_slug,
            "il_qid": r["il_qid"],
            "bolge": r["bolge"],
            "buyuksehir": buyuksehir,
        }

        if ilce_qid in YASAKLI_QID:
            continue

        ham_ad = cozulenler.get(ilce_qid, r["ilce_adi"])
        temiz_ad = ad_temizle(ham_ad)
        slug = slugify_tr(temiz_ad)

        if (plaka, slug) in AD_DUZELTMELERI:
            temiz_ad = AD_DUZELTMELERI[(plaka, slug)]
            slug = slugify_tr(temiz_ad)

        merkez_adayi = (
            slug in ("merkez", il_slug, f"{il_slug}_merkez", "merkez_ilce")
            or int(r["merkez_mi"]) == 1
        )

        if buyuksehir == 1 and merkez_adayi:
            continue

        if buyuksehir == 0 and merkez_adayi:
            temiz_ad = f"{r['il_adi']} (Merkez)"
            slug = "merkez"
            merkez_mi = 1
        else:
            merkez_mi = 0

        yeni_kayit = {
            "plaka": plaka,
            "il_adi": r["il_adi"],
            "il_slug": il_slug,
            "il_qid": r["il_qid"],
            "bolge": r["bolge"],
            "buyuksehir": buyuksehir,
            "ilce_adi": temiz_ad,
            "ilce_slug": slug,
            "ilce_qid": ilce_qid,
            "merkez_mi": merkez_mi,
        }

        anahtar = (plaka, slug)
        if anahtar not in temiz_harita:
            temiz_harita[anahtar] = yeni_kayit
        else:
            mevcut = temiz_harita[anahtar]
            mevcut_sentetik = mevcut["ilce_qid"] == mevcut["il_qid"]
            yeni_sentetik = yeni_kayit["ilce_qid"] == yeni_kayit["il_qid"]
            if mevcut_sentetik and not yeni_sentetik:
                temiz_harita[anahtar] = yeni_kayit
            elif mevcut_sentetik == yeni_sentetik and qid_numara(yeni_kayit["ilce_qid"]) < qid_numara(mevcut["ilce_qid"]):
                temiz_harita[anahtar] = yeni_kayit

    for plaka, eksik_ad in EKSIK_KONTROL:
        eslug = slugify_tr(eksik_ad)
        if (plaka, eslug) not in temiz_harita and plaka in il_bilgileri:
            il_bilgi = il_bilgileri[plaka]
            qid, aciklama = qid_ara(eksik_ad, il_bilgi["il_adi"])
            print(f"Eksik ilçe eklendi: {plaka} {il_bilgi['il_adi']} / {eksik_ad} ({qid} — {aciklama})")
            temiz_harita[(plaka, eslug)] = {
                **il_bilgi,
                "ilce_adi": eksik_ad,
                "ilce_slug": eslug,
                "ilce_qid": qid,
                "merkez_mi": 0,
            }

    sirali = sorted(
        temiz_harita.values(),
        key=lambda x: (x["plaka"], 0 if x["merkez_mi"] == 1 else 1, x["ilce_slug"]),
    )

    alanlar = [
        "plaka", "il_adi", "il_slug", "il_qid", "bolge",
        "buyuksehir", "ilce_adi", "ilce_slug", "ilce_qid", "merkez_mi",
    ]
    with CSV_YOLU.open("w", encoding="utf-8-sig", newline="") as f:
        yazici = csv.DictWriter(f, fieldnames=alanlar)
        yazici.writeheader()
        yazici.writerows(sirali)

    gruplar = defaultdict(list)
    supheli_adlar = []
    for s in sirali:
        gruplar[s["plaka"]].append(s)
        ad = s["ilce_adi"]
        if re.search(
            r"^Q\d+$|distretto|district|arrondissement|rayon|bölgesi|ilçesi|county|municipality|,",
            ad,
            flags=re.IGNORECASE,
        ) or not s["ilce_qid"]:
            supheli_adlar.append(f"{s['plaka']} {s['il_adi']} -> {ad} ({s['ilce_qid']})")

    print("\n=== TEMİZLİK SONRASI DOĞRULAMA ===")
    print(f"Toplam İl   : {len(gruplar)} (Hedef: 81)")
    print(f"Toplam İlçe : {len(sirali)} (Resmi Hedef: 973)")

    uyusmayanlar = 0
    for plaka, resmi in sorted(RESMI_SAYILAR.items()):
        mevcut_liste = gruplar.get(plaka, [])
        fark = len(mevcut_liste) - resmi
        if fark != 0:
            uyusmayanlar += 1
            il_adi = mevcut_liste[0]["il_adi"] if mevcut_liste else "BİLİNMİYOR"
            print(f"  UYUŞMAZLIK -> {plaka} {il_adi} | Resmi: {resmi}, CSV: {len(mevcut_liste)} (Fark: {fark:+d})")

    if supheli_adlar:
        print(f"\nŞüpheli etiket kalanlar ({len(supheli_adlar)}):")
        for s in supheli_adlar:
            print("  -", s)

    if uyusmayanlar == 0 and len(sirali) == 973 and not supheli_adlar:
        print("\nMÜKEMMEL: 81 il ve 973 ilçe birebir tuttu, etiket kirliliği sıfırlandı!")


if __name__ == "__main__":
    main()