import csv
import re
import sys
from pathlib import Path
import requests

PROJE_KOKU = Path(__file__).resolve().parent.parent
CIKTI_CSV = PROJE_KOKU / "veri" / "turkiye_il_ilce.csv"
SPARQL_URL = "https://query.wikidata.org/sparql"
USER_AGENT = "TurkiyeGeziRehberiBot/1.0 (yerel-arastirma-projesi; python-requests)"

# 30 Büyükşehir Plaka Kodları (Bu illerde "Merkez" ilçe bulunmaz)
BUYUKSEHIRLER = {
    "01", "06", "07", "09", "10", "16", "20", "21", "25", "26",
    "27", "31", "33", "34", "35", "38", "41", "42", "44", "45",
    "46", "47", "48", "52", "54", "55", "59", "61", "63", "65",
}

# 81 İl -> 7 Coğrafi Bölge Eşleştirmesi
BOLGELER = {
    "01": "Akdeniz", "02": "Güneydoğu Anadolu", "03": "Ege", "04": "Doğu Anadolu",
    "05": "Karadeniz", "06": "İç Anadolu", "07": "Akdeniz", "08": "Karadeniz",
    "09": "Ege", "10": "Marmara", "11": "Marmara", "12": "Doğu Anadolu",
    "13": "Doğu Anadolu", "14": "Karadeniz", "15": "Akdeniz", "16": "Marmara",
    "17": "Marmara", "18": "İç Anadolu", "19": "Karadeniz", "20": "Ege",
    "21": "Güneydoğu Anadolu", "22": "Marmara", "23": "Doğu Anadolu", "24": "Doğu Anadolu",
    "25": "Doğu Anadolu", "26": "İç Anadolu", "27": "Güneydoğu Anadolu", "28": "Karadeniz",
    "29": "Karadeniz", "30": "Doğu Anadolu", "31": "Akdeniz", "32": "Akdeniz",
    "33": "Akdeniz", "34": "Marmara", "35": "Ege", "36": "Doğu Anadolu",
    "37": "Karadeniz", "38": "İç Anadolu", "39": "Marmara", "40": "İç Anadolu",
    "41": "Marmara", "42": "İç Anadolu", "43": "Ege", "44": "Doğu Anadolu",
    "45": "Ege", "46": "Akdeniz", "47": "Güneydoğu Anadolu", "48": "Ege",
    "49": "Doğu Anadolu", "50": "İç Anadolu", "51": "İç Anadolu", "52": "Karadeniz",
    "53": "Karadeniz", "54": "Marmara", "55": "Karadeniz", "56": "Güneydoğu Anadolu",
    "57": "Karadeniz", "58": "İç Anadolu", "59": "Marmara", "60": "Karadeniz",
    "61": "Karadeniz", "62": "Doğu Anadolu", "63": "Güneydoğu Anadolu", "64": "Ege",
    "65": "Doğu Anadolu", "66": "İç Anadolu", "67": "Karadeniz", "68": "İç Anadolu",
    "69": "Karadeniz", "70": "İç Anadolu", "71": "İç Anadolu", "72": "Güneydoğu Anadolu",
    "73": "Güneydoğu Anadolu", "74": "Karadeniz", "75": "Doğu Anadolu", "76": "Doğu Anadolu",
    "77": "Marmara", "78": "Karadeniz", "79": "Güneydoğu Anadolu", "80": "Akdeniz",
    "81": "Karadeniz",
}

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


def qid_cikar(uri: str) -> str:
    return uri.rsplit("/", 1)[-1]


def il_adi_temizle(ad: str) -> str:
    ad = re.sub(r"\s+(ili|İli|province)$", "", ad.strip(), flags=re.IGNORECASE)
    return ad.strip()


def ilce_adi_temizle(ad: str) -> str:
    ad = re.sub(r"\s+(ilçesi|İlçesi|\(ilçe\))$", "", ad.strip(), flags=re.IGNORECASE)
    return ad.strip()


def sparql_sorgula(sorgu: str) -> list[dict]:
    headers = {
        "Accept": "application/sparql-results+json",
        "User-Agent": USER_AGENT,
    }
    yanit = requests.get(
        SPARQL_URL,
        params={"query": sorgu},
        headers=headers,
        timeout=60,
    )
    yanit.raise_for_status()
    return yanit.json()["results"]["bindings"]


def main() -> None:
    print("Wikidata'dan 81 il ve ilçeler çekiliyor...")

    il_sorgu = """
    SELECT DISTINCT ?il ?ilLabel ?iso WHERE {
      ?il wdt:P31 wd:Q48336 ;
          wdt:P300 ?iso .
      FILTER(REGEX(?iso, "^TR-[0-9]{2}$"))
      SERVICE wikibase:label { bd:serviceParam wikibase:language "tr,en". }
    }
    """

    ilce_sorgu = """
    SELECT DISTINCT ?ilce ?ilceLabel ?il ?iso WHERE {
      ?il wdt:P31 wd:Q48336 ;
          wdt:P300 ?iso .
      FILTER(REGEX(?iso, "^TR-[0-9]{2}$"))
      ?ilce p:P31 ?p31stmt .
      ?p31stmt ps:P31 wd:Q1147395 .
      FILTER NOT EXISTS { ?p31stmt pq:P582 ?p31end }
      ?ilce p:P131 ?p131stmt .
      ?p131stmt ps:P131 ?il .
      FILTER NOT EXISTS { ?p131stmt pq:P582 ?p131end }
      FILTER NOT EXISTS { ?ilce wdt:P576 ?dissolved }
      SERVICE wikibase:label { bd:serviceParam wikibase:language "tr,en". }
    }
    """

    il_sonuclari = sparql_sorgula(il_sorgu)
    iller: dict[str, dict] = {}
    for satir in il_sonuclari:
        plaka = satir["iso"]["value"].split("-")[1]
        if plaka not in iller:
            il_adi = il_adi_temizle(satir["ilLabel"]["value"])
            iller[plaka] = {
                "plaka": plaka,
                "il_adi": il_adi,
                "il_slug": slugify_tr(il_adi),
                "il_qid": qid_cikar(satir["il"]["value"]),
                "bolge": BOLGELER.get(plaka, "Bilinmiyor"),
                "buyuksehir": 1 if plaka in BUYUKSEHIRLER else 0,
            }

    ilce_sonuclari = sparql_sorgula(ilce_sorgu)
    kayitlar: dict[tuple[str, str], dict] = {}

    for satir in ilce_sonuclari:
        plaka = satir["iso"]["value"].split("-")[1]
        if plaka not in iller:
            continue
        il_bilgi = iller[plaka]
        ham_ilce = ilce_adi_temizle(satir["ilceLabel"]["value"])
        ilce_qid = qid_cikar(satir["ilce"]["value"])

        # Büyükşehir olmayan illerde il adıyla aynı olan merkez ilçeyi normalize et
        ham_slug = slugify_tr(ham_ilce)
        if il_bilgi["buyuksehir"] == 0 and (
            ham_slug == il_bilgi["il_slug"]
            or ham_slug == f"{il_bilgi['il_slug']}_merkez"
            or ham_slug == "merkez"
        ):
            ilce_adi = f"{il_bilgi['il_adi']} (Merkez)"
            ilce_slug = "merkez"
            merkez_mi = 1
        else:
            ilce_adi = ham_ilce
            ilce_slug = ham_slug
            merkez_mi = 0

        anahtar = (plaka, ilce_slug)
        if anahtar not in kayitlar:
            kayitlar[anahtar] = {
                "plaka": plaka,
                "il_adi": il_bilgi["il_adi"],
                "il_slug": il_bilgi["il_slug"],
                "il_qid": il_bilgi["il_qid"],
                "bolge": il_bilgi["bolge"],
                "buyuksehir": il_bilgi["buyuksehir"],
                "ilce_adi": ilce_adi,
                "ilce_slug": ilce_slug,
                "ilce_qid": ilce_qid,
                "merkez_mi": merkez_mi,
            }

    # Büyükşehir olmayan 51 ilde Merkez ilçe eksikse ilin kendi Q-ID'si ile ekle
    eksik_merkezler = []
    for plaka, il_bilgi in sorted(iller.items()):
        if il_bilgi["buyuksehir"] == 0 and (plaka, "merkez") not in kayitlar:
            eksik_merkezler.append(f"{plaka} {il_bilgi['il_adi']}")
            kayitlar[(plaka, "merkez")] = {
                "plaka": plaka,
                "il_adi": il_bilgi["il_adi"],
                "il_slug": il_bilgi["il_slug"],
                "il_qid": il_bilgi["il_qid"],
                "bolge": il_bilgi["bolge"],
                "buyuksehir": 0,
                "ilce_adi": f"{il_bilgi['il_adi']} (Merkez)",
                "ilce_slug": "merkez",
                "ilce_qid": il_bilgi["il_qid"],
                "merkez_mi": 1,
            }

    sirali = sorted(
        kayitlar.values(),
        key=lambda x: (x["plaka"], 0 if x["merkez_mi"] == 1 else 1, x["ilce_slug"]),
    )

    CIKTI_CSV.parent.mkdir(parents=True, exist_ok=True)
    alanlar = [
        "plaka", "il_adi", "il_slug", "il_qid", "bolge",
        "buyuksehir", "ilce_adi", "ilce_slug", "ilce_qid", "merkez_mi",
    ]
    with CIKTI_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        yazici = csv.DictWriter(f, fieldnames=alanlar)
        yazici.writeheader()
        yazici.writerows(sirali)

    print("\n--- VERİ DOĞRULAMA RAPORU ---")
    print(f"Çekilen İl Sayısı   : {len(iller)} (Hedef: 81)")
    print(f"Çekilen İlçe Sayısı : {len(sirali)} (Resmi Hedef: 973)")
    if eksik_merkezler:
        print(f"Merkez ilçesi otomatik tamamlanan iller ({len(eksik_merkezler)}): {', '.join(eksik_merkezler[:10])}...")

    if len(iller) != 81 or len(sirali) != 973:
        print("UYARI: İl veya ilçe sayısı resmi hedeften farklı! Çıktıyı inceleyip doğrulamadan üretime geçmeyin.")
    else:
        print("BAŞARILI: 81 il ve 973 ilçe birebir tuttu!")

    print("\n--- PİLOT İL ÖRNEĞİ (74 - BARTIN) ---")
    for r in sirali:
        if r["plaka"] == "74":
            print(f"  {r['plaka']}_{r['il_slug']}/{r['ilce_slug']}.json  |  {r['ilce_adi']}  |  Q-ID: {r['ilce_qid']}")


if __name__ == "__main__":
    try:
        main()
    except Exception as hata:
        print(f"HATA: {hata}", file=sys.stderr)
        sys.exit(1)