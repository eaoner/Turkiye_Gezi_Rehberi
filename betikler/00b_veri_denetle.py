import csv
from collections import defaultdict
from pathlib import Path

CSV_YOLU = Path(__file__).resolve().parent.parent / "veri" / "turkiye_il_ilce.csv"

# 81 ilin resmi ilçe sayıları (Toplam: 973)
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

with CSV_YOLU.open("r", encoding="utf-8-sig", newline="") as f:
    gruplar = defaultdict(list)
    for r in csv.DictReader(f):
        gruplar[r["plaka"].zfill(2)].append(r)

print(f"Resmi Toplam: {sum(RESMI_SAYILAR.values())} | CSV Toplam: {sum(len(v) for v in gruplar.values())}\n")

for plaka, resmi in sorted(RESMI_SAYILAR.items()):
    satirlar = gruplar.get(plaka, [])
    fark = len(satirlar) - resmi
    if fark != 0:
        il_adi = satirlar[0]["il_adi"] if satirlar else "BİLİNMİYOR"
        print(f"=== {plaka} {il_adi} | Resmi: {resmi}, CSV: {len(satirlar)} (Fark: {fark:+d}) ===")
        for s in satirlar:
            print(f"   - {s['ilce_slug']:<22} | {s['ilce_adi']:<26} | {s['ilce_qid']}")