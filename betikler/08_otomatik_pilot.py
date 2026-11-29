import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
import requests

PROJE_KOKU = Path(__file__).resolve().parent.parent
DB_YOLU = PROJE_KOKU / "proje.db"
ILLER_KLASORU = PROJE_KOKU / "iller"
SABLONLAR_KLASORU = PROJE_KOKU / "sablonlar"
KAYNAKLAR_BOLGE = PROJE_KOKU / "kaynaklar" / "bolgeler"
BETIKLER = PROJE_KOKU / "betikler"
LOG_YOLU = PROJE_KOKU / "otomatik_pilot.log"

TR_HARITA = str.maketrans({
    "İ": "i", "I": "i", "ı": "i",
    "Ğ": "g", "ğ": "g",
    "Ü": "u", "ü": "u",
    "Ş": "s", "ş": "s",
    "Ö": "o", "ö": "o",
    "Ç": "c", "ç": "c",
})

KOTA_DESENI = re.compile(
    r"quota|rate.?limit|http\s*429|status\s*(?:code)?\s*:?\s*429|error\s*429|"
    r"limit.?exceeded|too many requests|resource.?exhausted|try again later",
    flags=re.IGNORECASE,
)


class KotaHatasi(Exception):
    def __init__(self, mesaj: str, bekleme_sn: int = 900):
        super().__init__(mesaj)
        self.bekleme_sn = bekleme_sn


def logla(mesaj: str) -> None:
    zaman = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    satir = f"[{zaman}] {mesaj}"
    print(satir, flush=True)
    with LOG_YOLU.open("a", encoding="utf-8") as f:
        f.write(satir + "\n")


def slug_tr(metin: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", metin.translate(TR_HARITA).lower()).strip("_")


def db_baglan() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_YOLU, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 10000;")
    return conn


def bolge_notu_oku(bolge_adi: str) -> str:
    dosya = KAYNAKLAR_BOLGE / f"{slug_tr(bolge_adi)}.md"
    if dosya.exists():
        return dosya.read_text(encoding="utf-8", errors="ignore").strip()[:12000]
    return ""


def json_ayikla(ham_metin: str) -> dict:
    metin = ham_metin.strip()
    blok = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", metin, flags=re.DOTALL | re.IGNORECASE)
    if blok:
        return json.loads(blok.group(1))
    ilk = metin.find("{")
    son = metin.rfind("}")
    if ilk == -1 or son == -1 or son <= ilk:
        raise ValueError("Yanıtta geçerli JSON nesnesi bulunamadı.")
    return json.loads(metin[ilk : son + 1])


def gemini_api_cagir(istem: str, model: str, api_key: str) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    govde = {
        "contents": [{"parts": [{"text": istem}]}],
        "generationConfig": {
            "temperature": 0.35,
            "responseMimeType": "application/json",
        },
    }
    try:
        r = requests.post(url, params={"key": api_key}, json=govde, timeout=120)
    except requests.RequestException as e:
        raise KotaHatasi(f"Ağ hatası: {e}", bekleme_sn=45)

    if r.status_code == 429:
        raise KotaHatasi(f"Gemini API hız/kota sınırı (HTTP 429): {r.text[:200]}", bekleme_sn=75)
    if r.status_code in (500, 502, 503, 504):
        raise KotaHatasi(f"Gemini API geçici sunucu hatası (HTTP {r.status_code})", bekleme_sn=45)
    if r.status_code >= 400:
        raise RuntimeError(f"Gemini API hatası (HTTP {r.status_code}): {r.text[:400]}")

    veri = r.json()
    try:
        return veri["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError) as e:
        raise RuntimeError(f"Beklenmeyen API yanıtı: {json.dumps(veri, ensure_ascii=False)[:400]}") from e


def agy_komutu_calistir(
    agy_yolu: str,
    hedef_yol: Path,
    istem: str,
    sema_yolu: Path | None,
    model: str | None,
    effort: str,
    timeout_sn: int,
    kota_bekleme_sn: int,
) -> tuple[bool, str]:
    """
    agy.exe'yi etkileşimsiz ve onaysız (--dangerously-skip-permissions -p) çalıştırır.
    Uzun istemi dosya üzerinden verir (Windows komut satırı limitini aşmamak için).
    """
    gecici_istem = PROJE_KOKU / "_gecici_pilot_istem.txt"
    goreli_hedef = hedef_yol.relative_to(PROJE_KOKU).as_posix()

    tam_istem = (
        f"GÖREV: Aşağıdaki kurallara göre geçerli JSON üret ve hem `{goreli_hedef}` dosyasına UTF-8 olarak kaydet "
        f"hem de yanıt olarak yalnızca bu JSON nesnesini yaz. Başka hiçbir dosyayı değiştirme ve terminal komutu çalıştırma.\n\n"
        + istem
    )
    gecici_istem.write_text(tam_istem, encoding="utf-8")

    onceki_mtime = hedef_yol.stat().st_mtime if hedef_yol.exists() else 0.0

    komut = [
        agy_yolu,
        "--dangerously-skip-permissions",
        "--disable-slash-commands",
        "--mode", "auto",
        "--effort", effort,
        "--output-format", "text",
        "--print-timeout", f"{timeout_sn}s",
    ]
    if model:
        komut.extend(["--model", model])
    if sema_yolu and sema_yolu.exists():
        komut.extend(["--json-schema", str(sema_yolu)])

    kisa_komut = (
        f"_gecici_pilot_istem.txt dosyasini oku, kurallara gore JSON uret, "
        f"{goreli_hedef} dosyasina yaz ve cikti olarak sadece saf JSON ver."
    )
    komut.extend(["-p", kisa_komut])

    try:
        try:
            sonuc = subprocess.run(
                komut,
                cwd=str(PROJE_KOKU),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sn + 45,
            )
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"agy.exe zaman aşımına uğradı ({timeout_sn} sn).")

        stdout_metin = (sonuc.stdout or "").strip()
        stderr_metin = (sonuc.stderr or "").strip()
        birlesik = f"{stdout_metin}\n{stderr_metin}".strip()

        if sonuc.returncode == 0:
            # 1) Ajan dosyayı doğrudan yazdıysa ve dosya güncellendiyse kabul et
            if hedef_yol.exists() and hedef_yol.stat().st_mtime > onceki_mtime:
                return True, stdout_metin

            # 2) Dosyaya yazmayıp sadece stdout'a JSON bastıysa biz kaydedelim
            if stdout_metin and "{" in stdout_metin:
                try:
                    veri = json_ayikla(stdout_metin)
                    hedef_yol.parent.mkdir(parents=True, exist_ok=True)
                    hedef_yol.write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")
                    return True, stdout_metin
                except ValueError:
                    pass

        # Yalnızca işlem başarısız olduysa veya geçerli JSON çıkmadıysa kota hatası ara
        if KOTA_DESENI.search(stderr_metin) or KOTA_DESENI.search(birlesik):
            hata_ozeti = (stderr_metin or birlesik)[:220]
            raise KotaHatasi(f"Antigravity kota/hız sınırı: {hata_ozeti}", bekleme_sn=kota_bekleme_sn)

        if sonuc.returncode != 0:
            raise RuntimeError(f"agy.exe hata kodu {sonuc.returncode}: {birlesik[:450]}")

        raise RuntimeError(f"agy.exe dosyayı yazmadı ve JSON döndürmedi. Çıktı: {birlesik[:350]}")
    finally:
        if gecici_istem.exists():
            gecici_istem.unlink()


def dogrula_dosya(dosya: Path) -> tuple[bool, str]:
    sonuc = subprocess.run(
        [sys.executable, str(BETIKLER / "02_dogrula.py"), "--dosya", str(dosya), "--guncelle", "--kati"],
        cwd=str(PROJE_KOKU),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    cikti = ((sonuc.stdout or "") + "\n" + (sonuc.stderr or "")).strip()
    return sonuc.returncode == 0, cikti


def il_ozeti_istemi_hazirla(il: sqlite3.Row, ilceler: list[sqlite3.Row], sema_metni: str, bolge_notu: str, onceki_hata: str) -> str:
    ilce_listesi = ", ".join(c["ilce_adi"] for c in ilceler)
    ek_kaynak = f"\nBÖLGE REFERANS NOTLARI:\n{bolge_notu}\n" if bolge_notu else ""
    hata_blogu = f"\nÖNCEKİ DENEMEDE ALINAN DOĞRULAMA HATASI (BUNU KESİN DÜZELT):\n{onceki_hata}\n" if onceki_hata else ""

    return f"""Türkiye 81 İl Gezi Rehberi projesi için SADECE geçerli bir JSON nesnesi üret.

SABİT METADATA (DEĞİŞTİRME, AYNEN KULLAN):
- plaka: "{il['plaka']}"
- il_adi: "{il['il_adi']}"
- il_slug: "{il['il_slug']}"
- il_qid: "{il['il_qid']}"
- bolge: "{il['bolge']}"
- İlin ilçeleri: {ilce_listesi}

KESİN KURALLAR:
1. Yalnızca doğrulanmış, gerçek mekan ve yöresel yemek adlarını yaz.
2. YASAK: Giriş ücreti, TL/fiyat, çalışma/açılış saati (HH:MM), telefon, URL, e-posta, kafe/restoran/lokanta/otel/pansiyon/rezervasyon kelimeleri, "bu yıl/yeni açıldı" ifadeleri.
3. KLİŞE YASAĞI: "eşsiz güzellik", "saklı cennet", "ziyaretçilerini bekliyor", "görmeden dönmeyin", "büyüleyici atmosfer", "mutlaka görmelisiniz", "unutulmaz anılar" ifadelerini ASLA kullanma.
4. `kapak_baslik` alanının başına il adını tekrar yazma (ör: "Irmakların ve Ahşabın Kenti").
5. `editoryal_giris` 90-220 kelime arası, iki paragraf (arada \\n\\n) olsun.
6. `kapak_gorsel_sorgulari` içine Wikimedia Commons'ta bulunabilir somut simge yapı/doğa adları yaz.
7. Yalnızca aşağıdaki JSON şemasında tanımlı alanları kullan (fazla alan ekleme).
{ek_kaynak}{hata_blogu}
JSON ŞEMASI:
{sema_metni}
"""


def ilce_istemi_hazirla(il: sqlite3.Row, ilce: sqlite3.Row, sema_metni: str, bolge_notu: str, onceki_hata: str) -> str:
    ek_kaynak = f"\nBÖLGE REFERANS NOTLARI:\n{bolge_notu}\n" if bolge_notu else ""
    hata_blogu = f"\nÖNCEKİ DENEMEDE ALINAN DOĞRULAMA HATASI (BUNU KESİN DÜZELT):\n{onceki_hata}\n" if onceki_hata else ""

    return f"""Türkiye 81 İl Gezi Rehberi projesi için SADECE geçerli bir JSON nesnesi üret.

SABİT METADATA (DEĞİŞTİRME, AYNEN KULLAN):
- plaka: "{il['plaka']}"
- il_adi: "{il['il_adi']}"
- ilce_adi: "{ilce['ilce_adi']}"
- ilce_slug: "{ilce['ilce_slug']}"
- ilce_qid: "{ilce['ilce_qid']}"

KESİN KURALLAR:
1. Yalnızca {il['il_adi']} / {ilce['ilce_adi']} sınırlarındaki doğrulanmış, gerçek mekanları ve yöresel yemekleri yaz.
2. YASAK: Giriş ücreti, TL/fiyat, saat (HH:MM), telefon, URL, e-posta, kafe/restoran/lokanta/otel/pansiyon/rezervasyon kelimeleri, tarihe bağlı ifadeler.
3. KLİŞE YASAĞI: "eşsiz güzellik", "saklı cennet", "ziyaretçilerini bekliyor", "görmeden dönmeyin", "büyüleyici atmosfer", "mutlaka görmelisiniz", "unutulmaz anılar" ifadelerini ASLA kullanma.
4. `genel_bakis` 80-190 kelime arası, iki paragraf (arada \\n\\n) olsun.
5. `gorulecek_yerler` 3 ile 5 arası somut durak içersin; `kategori` yalnızca izinli enum değerlerinden biri olsun. `wikidata_qid` alanından %100 emin değilsen `null` bırak (uydurma Q-ID yazma).
6. `gorsel_arama_terimleri` ve mekanların `gorsel_arama_terimi` alanlarına Wikimedia Commons'ta bulunabilir somut mekan/doğa adları yaz (genel apartman/sokak yerine kale, antik kent, cami, köprü, şelale, kanyon, göl vb.).
7. Yalnızca aşağıdaki JSON şemasında tanımlı alanları kullan (fazla alan ekleme).
{ek_kaynak}{hata_blogu}
JSON ŞEMASI:
{sema_metni}
"""


def dosya_uret_ve_dogrula(
    hedef_yol: Path,
    sema_yolu: Path,
    istem_fonk,
    motor: str,
    model: str | None,
    effort: str,
    api_key: str,
    agy_yolu: str,
    sema_zorla: bool,
    timeout_sn: int,
    kota_bekleme_sn: int,
    maks_deneme: int = 3,
    kota_maks_bekleme: int = 40,
) -> bool:
    onceki_hata = ""
    kota_denemesi = 0
    deneme = 0
    aktif_sema_zorla = sema_zorla

    while deneme < maks_deneme:
        istem = istem_fonk(onceki_hata)
        try:
            if motor == "api":
                ham_yanit = gemini_api_cagir(istem, model or "gemini-2.5-flash", api_key)
                veri = json_ayikla(ham_yanit)
                hedef_yol.parent.mkdir(parents=True, exist_ok=True)
                hedef_yol.write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")
            else:
                try:
                    agy_komutu_calistir(
                        agy_yolu=agy_yolu,
                        hedef_yol=hedef_yol,
                        istem=istem,
                        sema_yolu=sema_yolu if aktif_sema_zorla else None,
                        model=model,
                        effort=effort,
                        timeout_sn=timeout_sn,
                        kota_bekleme_sn=kota_bekleme_sn,
                    )
                except RuntimeError as err:
                    if aktif_sema_zorla and "schema" in str(err).lower():
                        logla("  [BİLGİ] agy --json-schema uyumsuzluğu algılandı, şemasız moda geçilip tekrar deneniyor...")
                        aktif_sema_zorla = False
                        continue
                    raise

            ok, rapor = dogrula_dosya(hedef_yol)
            if ok:
                logla(f"  [OK] {hedef_yol.relative_to(PROJE_KOKU)} doğrulandı.")
                return True

            deneme += 1
            onceki_hata = rapor
            logla(f"  [DÜZELTME {deneme}/{maks_deneme}] {hedef_yol.name} şemadan geçmedi, kendi kendini düzeltiyor...")

        except KotaHatasi as kh:
            kota_denemesi += 1
            if kota_denemesi > kota_maks_bekleme:
                logla(f"  [KOTA AŞIMI] Maksimum bekleme sayısı aşıldı: {kh}")
                return False
            dakika = round(kh.bekleme_sn / 60, 1)
            logla(f"  [KOTA BEKLEME #{kota_denemesi}] {kh} -> {dakika} dk ({kh.bekleme_sn} sn) bekleniyor...")
            time.sleep(kh.bekleme_sn)

        except Exception as e:
            deneme += 1
            onceki_hata = str(e)
            logla(f"  [HATA {deneme}/{maks_deneme}] {hedef_yol.name}: {e}")
            time.sleep(4)

    logla(f"  [BAŞARISIZ] {hedef_yol.relative_to(PROJE_KOKU)} {maks_deneme} denemede geçemedi.")
    return False


def git_yedekle(plaka: str, il_adi: str, il_slug: str) -> None:
    il_klasor = f"iller/{plaka}_{il_slug}/"
    subprocess.run(["git", "add", il_klasor], cwd=str(PROJE_KOKU), capture_output=True)
    sonuc = subprocess.run(
        ["git", "commit", "-m", f"Otomatik Pilot: {plaka} {il_adi} tamamlandi (QA gecti)"],
        cwd=str(PROJE_KOKU),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if sonuc.returncode == 0:
        logla(f"  [GIT] {plaka} {il_adi} commit'lendi.")


def siradaki_illeri_getir(conn: sqlite3.Connection, plaka: str | None, bolge: str | None, sira: str) -> list[sqlite3.Row]:
    sorgu = """
        SELECT i.*, COUNT(c.id) AS ilce_sayisi
        FROM iller i
        JOIN ilceler c ON i.plaka = c.plaka
        WHERE i.durum != 'qa_gecti'
    """
    params: list = []
    if plaka:
        sorgu += " AND i.plaka = ?"
        params.append(plaka.zfill(2))
    if bolge:
        sorgu += " AND lower(i.bolge) = lower(?)"
        params.append(bolge)

    sorgu += " GROUP BY i.plaka "
    if sira == "kucukten":
        sorgu += " ORDER BY ilce_sayisi ASC, i.plaka ASC"
    else:
        sorgu += " ORDER BY i.plaka ASC"

    return conn.execute(sorgu, params).fetchall()


def main() -> None:
    parser = argparse.ArgumentParser(description="81 ili kendi kendine adım adım tamamlayan otonom üretim pilotu.")
    parser.add_argument("--motor", choices=["agy", "api"], default="agy", help="Yapay zeka motoru: agy (Google AI Pro CLI) veya api (Gemini API)")
    parser.add_argument("--model", default=None, help="Kullanılacak model adı (agy için 'agy models' listesinden; boşsa varsayılan)")
    parser.add_argument("--effort", choices=["low", "medium", "high"], default="low", help="Antigravity akıl yürütme seviyesi (varsayılan: low — hızlı ve kota dostu)")
    parser.add_argument("--sema-zorla", action="store_true", help="agy --json-schema bayrağını aktif et")
    parser.add_argument("--timeout", type=int, default=300, help="Tek bir ilçe/il üretimi için zaman aşımı (saniye, varsayılan: 300)")
    parser.add_argument("--kota-bekleme-dk", type=int, default=15, help="Kota dolduğunda bekleme süresi (dakika, varsayılan: 15)")
    parser.add_argument("--plaka", help="Yalnızca tek bir il çalıştır (ör: 69)")
    parser.add_argument("--bolge", help="Yalnızca belirli bir bölgeyi çalıştır (ör: Karadeniz)")
    parser.add_argument("--sira", choices=["plaka", "kucukten"], default="kucukten", help="İşleme sırası: kucukten (en az ilçeliden) veya plaka (01->81)")
    parser.add_argument("--limit-il", type=int, default=0, help="En fazla kaç il işlenip durulsun (0 = kalan tüm iller)")
    parser.add_argument("--aralik-sn", type=float, default=3.0, help="İstekler arası bekleme (saniye)")
    parser.add_argument("--git-atla", action="store_true", help="Tamamlanan illeri otomatik git commit yapma")
    parser.add_argument("--kuru-calistir", action="store_true", help="Ajan çağırmadan yalnızca sıradaki iş planını göster")
    args = parser.parse_args()

    agy_yolu = shutil.which("agy") or shutil.which("agy.exe") or "agy"
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()

    if not args.kuru_calistir:
        if args.motor == "agy" and not (shutil.which("agy") or shutil.which("agy.exe")):
            print("HATA: 'agy.exe' PATH içinde bulunamadı.", file=sys.stderr)
            sys.exit(1)
        if args.motor == "api" and not api_key:
            print('HATA: GEMINI_API_KEY tanımlı değil. PowerShell: $env:GEMINI_API_KEY="AIza..."', file=sys.stderr)
            sys.exit(1)

    il_sema_yolu = SABLONLAR_KLASORU / "il_ozeti.schema.json"
    ilce_sema_yolu = SABLONLAR_KLASORU / "ilce.schema.json"
    il_sema_metni = il_sema_yolu.read_text(encoding="utf-8")
    ilce_sema_metni = ilce_sema_yolu.read_text(encoding="utf-8")

    conn = db_baglan()
    try:
        bekleyen_iller = siradaki_illeri_getir(conn, args.plaka, args.bolge, args.sira)
        if not bekleyen_iller:
            logla("TÜM HEDEF İLLER ZATEN 'qa_gecti' DURUMUNDA! Proje tamamlandı.")
            return

        if args.limit_il > 0:
            bekleyen_iller = bekleyen_iller[: args.limit_il]

        logla(
            f"=== OTOMATİK PİLOT BAŞLADI | Motor: {args.motor} | Model: {args.model or 'varsayılan'} "
            f"| Effort: {args.effort} | Hedef İl: {len(bekleyen_iller)} ==="
        )

        if args.kuru_calistir:
            for idx, il in enumerate(bekleyen_iller, start=1):
                print(f"  {idx:02d}. [{il['plaka']}] {il['il_adi']:<16} ({il['bolge']:<17}) — {il['ilce_sayisi']:>2} ilçe | durum: {il['durum']}")
            return

        tamamlanan = 0
        atlanan: list[str] = []

        for idx, il in enumerate(bekleyen_iller, start=1):
            plaka = il["plaka"]
            il_adi = il["il_adi"]
            il_slug = il["il_slug"]
            il_klasor = ILLER_KLASORU / f"{plaka}_{il_slug}"
            bolge_notu = bolge_notu_oku(il["bolge"])

            logla(f"\n[{idx}/{len(bekleyen_iller)}] >>> {plaka} - {il_adi} ({il['ilce_sayisi']} ilçe) işleniyor...")

            ilceler = conn.execute(
                "SELECT * FROM ilceler WHERE plaka = ? ORDER BY merkez_mi DESC, ilce_slug ASC",
                (plaka,),
            ).fetchall()

            # 1) il_ozeti.json üret / doğrula
            ozet_yol = il_klasor / "il_ozeti.json"
            il_guncel = conn.execute("SELECT durum FROM iller WHERE plaka = ?", (plaka,)).fetchone()
            if il_guncel["durum"] in ("bekliyor", "ozet_hazir") or not ozet_yol.exists():
                ok = dosya_uret_ve_dogrula(
                    hedef_yol=ozet_yol,
                    sema_yolu=il_sema_yolu,
                    istem_fonk=lambda hata: il_ozeti_istemi_hazirla(il, ilceler, il_sema_metni, bolge_notu, hata),
                    motor=args.motor,
                    model=args.model,
                    effort=args.effort,
                    api_key=api_key,
                    agy_yolu=agy_yolu,
                    sema_zorla=args.sema_zorla,
                    timeout_sn=args.timeout,
                    kota_bekleme_sn=args.kota_bekleme_dk * 60,
                )
                if not ok:
                    logla(f"[ATLANDI] {plaka} {il_adi}: il_ozeti.json üretilemedi, sıradaki ile geçiliyor.")
                    atlanan.append(f"{plaka} {il_adi}")
                    continue
                time.sleep(args.aralik_sn)

            # 2) Eksik / doğrulanmamış ilçeleri tek tek üret ve doğrula
            ilce_hatasi = False
            for c_idx, c in enumerate(ilceler, start=1):
                ilce_yol = il_klasor / "ilceler" / f"{c['ilce_slug']}.json"
                if c["durum"] in ("dogrulandi", "gorsel_onayli", "gorsel_manuel", "derlendi", "qa_gecti") and ilce_yol.exists():
                    continue

                logla(f"  ({c_idx}/{len(ilceler)}) İlçe üretiliyor: {c['ilce_adi']}")
                ok = dosya_uret_ve_dogrula(
                    hedef_yol=ilce_yol,
                    sema_yolu=ilce_sema_yolu,
                    istem_fonk=lambda hata, ilce_kayit=c: ilce_istemi_hazirla(il, ilce_kayit, ilce_sema_metni, bolge_notu, hata),
                    motor=args.motor,
                    model=args.model,
                    effort=args.effort,
                    api_key=api_key,
                    agy_yolu=agy_yolu,
                    sema_zorla=args.sema_zorla,
                    timeout_sn=args.timeout,
                    kota_bekleme_sn=args.kota_bekleme_dk * 60,
                )
                if not ok:
                    ilce_hatasi = True
                    break
                time.sleep(args.aralik_sn)

            if ilce_hatasi:
                logla(f"[ATLANDI] {plaka} {il_adi}: İlçe doğrulaması başarısız, sıradaki ile geçiliyor.")
                atlanan.append(f"{plaka} {il_adi}")
                continue

            # 3) Tüm ilçeler doğrulandı -> 07_il_hatti.py (Görsel -> Pillow -> HTML/PDF -> QA)
            logla(f"  [HAT] {plaka} {il_adi} için 07_il_hatti.py başlatılıyor (Görsel + HTML/PDF + QA)...")
            hat = subprocess.run(
                [sys.executable, str(BETIKLER / "07_il_hatti.py"), "--plaka", plaka],
                cwd=str(PROJE_KOKU),
            )
            if hat.returncode != 0:
                logla(f"[ATLANDI] {plaka} {il_adi}: 07_il_hatti.py başarısız oldu.")
                atlanan.append(f"{plaka} {il_adi}")
                continue

            tamamlanan += 1
            if not args.git_atla:
                git_yedekle(plaka, il_adi, il_slug)

        logla(f"\n=== OTOMATİK PİLOT BİTTİ | Tamamlanan: {tamamlanan} | Atlanan: {len(atlanan)} ===")
        if atlanan:
            logla("Atlanan / manuel kontrol gereken iller: " + ", ".join(atlanan))
    finally:
        conn.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        logla("\nKullanıcı tarafından durduruldu (Ctrl+C). Kaldığınız yer proje.db'de kayıtlıdır.")
        sys.exit(0)