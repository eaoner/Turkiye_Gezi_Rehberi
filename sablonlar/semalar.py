import re
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

BOLGE_TIPI = Literal[
    "Akdeniz",
    "Doğu Anadolu",
    "Ege",
    "Güneydoğu Anadolu",
    "Karadeniz",
    "Marmara",
    "İç Anadolu",
]

MEKAN_KATEGORI = Literal[
    "Tarihi Yapı",
    "Antik Kent",
    "Doğal Alan",
    "Müze ve Kültür",
    "Seyir ve Rota",
    "Kentsel Doku",
]

# Kesin yasaklı uçucu bilgi desenleri (Doğrulamayı REDDEDER)
YASAKLI_DESENLER: list[tuple[str, str]] = [
    (
        r"(?<![a-zçğıöşü])(?:\d+[\.,]?\d*\s*(?:tl|₺|türk\s+lirası|lira|euro|€|dolar|\$|usd|eur)|giriş\s+ücreti|bilet\s+(?:fiyatı|ücreti)|müze\s*kart)(?![a-zçğıöşü])",
        "Ücret / fiyat / bilet bilgisi yasaktır",
    ),
    (
        r"\b(?:[01]?\d|2[0-3]):[0-5]\d\b",
        "Saat bilgisi (HH:MM) yasaktır",
    ),
    (
        r"(?<![a-zçğıöşü])(?:açılış\s+saat|kapanış\s+saat|çalışma\s+saat|ziyaret\s+saat|pazartesi\s+günleri\s+kapalı)",
        "Çalışma/ziyaret saati bilgisi yasaktır",
    ),
    (
        r"(?:https?://|www\.|[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}|\b0\s*\(?[2-5]\d{2}\)?[\s.-]*\d{3}[\s.-]*\d{2}[\s.-]*\d{2}\b)",
        "URL, e-posta veya telefon numarası yasaktır",
    ),
    (
        r"(?<![a-zçğıöşü])(?:bu\s+yıl|geçen\s+yıl|yeni\s+açıldı|güncel\s+fiyat|202[4-9]\s+itibarıyla)(?![a-zçğıöşü])",
        "Tarihe bağlı uçucu ifade yasaktır",
    ),
    (
        r"(?<![a-zçğıöşü])(?:restoran(?:ı|da|lar|ları|ında)?|restaurant|kafe(?:si|de|ler|leri|yi|nin)?|cafe|lokanta(?:sı|da|lar|ları|sında)?|otel(?:i|de|ler|leri|inde|inin)?|hotel|pansiyon(?:u|da|lar|ları|unda)?|bungalov(?:u|lar)?|rezervasyon)(?![a-zçğıöşü])",
        "Özel işletme (kafe/restoran/otel/pansiyon) veya rezervasyon ifadesi yasaktır",
    ),
]

# Klişe dolgu ifadeleri (Uyarı verir, editoryal kalite kontrolü için kullanılır)
KLISE_DESENLER: list[str] = [
    r"eşsiz\s+güzellik",
    r"saklı\s+cennet",
    r"adeta\s+bir\s+cennet",
    r"ziyaretçilerini\s+bekliyor",
    r"büyüleyici\s+atmosfer",
    r"görmeden\s+dönmeyin",
    r"mutlaka\s+görmelisiniz",
    r"unutulmaz\s+anılar",
]


def _metinleri_topla(deger: object, yol: str = "") -> list[tuple[str, str]]:
    sonuc: list[tuple[str, str]] = []
    if isinstance(deger, str):
        sonuc.append((yol, deger))
    elif isinstance(deger, list):
        for i, eleman in enumerate(deger):
            sonuc.extend(_metinleri_topla(eleman, f"{yol}[{i}]"))
    elif isinstance(deger, dict):
        for k, v in deger.items():
            yeni_yol = f"{yol}.{k}" if yol else k
            sonuc.extend(_metinleri_topla(v, yeni_yol))
    return sonuc


def uculuk_denetle(veri: dict) -> list[str]:
    hatalar: list[str] = []
    for yol, metin in _metinleri_topla(veri):
        for desen, mesaj in YASAKLI_DESENLER:
            eslesme = re.search(desen, metin, flags=re.IGNORECASE)
            if eslesme:
                hatalar.append(f"Alan '{yol}': {mesaj} -> '{eslesme.group(0)}'")
    return hatalar


def klise_tara(veri: dict) -> list[str]:
    uyarilar: list[str] = []
    for yol, metin in _metinleri_topla(veri):
        for desen in KLISE_DESENLER:
            eslesme = re.search(desen, metin, flags=re.IGNORECASE)
            if eslesme:
                uyarilar.append(f"Klişe uyarısı ('{yol}'): '{eslesme.group(0)}'")
    return uyarilar


def kelime_sayisi(metin: str) -> int:
    return len(re.findall(r"\S+", metin.strip()))


class YoreselLezzet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ad: str = Field(..., min_length=2, max_length=80)
    aciklama: str = Field(..., min_length=20, max_length=280)


class RotaGunu(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gun: int = Field(..., ge=1, le=3)
    baslik: str = Field(..., min_length=5, max_length=90)
    duraklar: list[str] = Field(..., min_length=2, max_length=6)
    aciklama: str = Field(..., min_length=40, max_length=420)


class KimlikKarti(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cografya_ve_iklim: str = Field(..., min_length=25, max_length=280)
    en_iyi_mevsim: str = Field(..., min_length=15, max_length=180)
    ulasim_mantigi: str = Field(..., min_length=25, max_length=280)
    one_cikan_kimlik: list[str] = Field(..., min_length=3, max_length=5)


class IlOzeti(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plaka: str = Field(..., pattern=r"^\d{2}$")
    il_adi: str = Field(..., min_length=2, max_length=50)
    il_slug: str = Field(..., pattern=r"^[a-z0-9_]+$")
    il_qid: str = Field(..., pattern=r"^Q\d+$")
    bolge: BOLGE_TIPI
    kapak_baslik: str = Field(..., min_length=5, max_length=70)
    kapak_alt_baslik: str = Field(..., min_length=15, max_length=160)
    kapak_gorsel_sorgulari: list[str] = Field(..., min_length=2, max_length=4)
    editoryal_giris: str = Field(..., min_length=250, max_length=2200)
    kimlik_karti: KimlikKarti
    onerilen_rota: list[RotaGunu] = Field(..., min_length=2, max_length=3)
    mutfak_ozeti: list[YoreselLezzet] = Field(..., min_length=3, max_length=6)
    editoryal_not: str = Field(..., min_length=30, max_length=360)

    @field_validator("editoryal_giris")
    @classmethod
    def giris_kelime_siniri(cls, v: str) -> str:
        k = kelime_sayisi(v)
        if not (55 <= k <= 300):
            raise ValueError(f"editoryal_giris 55-300 kelime arasında olmalıdır (mevcut: {k})")
        return v

    @model_validator(mode="after")
    def tum_modeli_denetle(self) -> "IlOzeti":
        gunler = [r.gun for r in self.onerilen_rota]
        if gunler != list(range(1, len(gunler) + 1)):
            raise ValueError("onerilen_rota gün numaraları 1'den başlayarak ardışık olmalıdır")

        hatalar = uculuk_denetle(self.model_dump())
        if hatalar:
            raise ValueError(" | ".join(hatalar))
        return self


class Mekan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ad: str = Field(..., min_length=2, max_length=90)
    kategori: MEKAN_KATEGORI
    aciklama: str = Field(..., min_length=40, max_length=450)
    gorsel_arama_terimi: str = Field(..., min_length=3, max_length=120)
    wikidata_qid: Optional[str] = Field(default=None, pattern=r"^Q\d+$")


class ZiyaretNotlari(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ideal_mevsim: str = Field(..., min_length=15, max_length=220)
    ulasim_notu: str = Field(..., min_length=20, max_length=260)
    kulturel_ipucu: str = Field(..., min_length=20, max_length=260)


class IlceRaporu(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plaka: str = Field(..., pattern=r"^\d{2}$")
    il_adi: str = Field(..., min_length=2, max_length=50)
    ilce_adi: str = Field(..., min_length=2, max_length=60)
    ilce_slug: str = Field(..., pattern=r"^[a-z0-9_]+$")
    ilce_qid: str = Field(..., pattern=r"^Q\d+$")
    spot: str = Field(..., min_length=30, max_length=240)
    genel_bakis: str = Field(..., min_length=220, max_length=2000)
    gorulecek_yerler: list[Mekan] = Field(..., min_length=2, max_length=6)
    yoresel_lezzetler: list[YoreselLezzet] = Field(..., min_length=1, max_length=4)
    ziyaret_notlari: ZiyaretNotlari
    gorsel_arama_terimleri: list[str] = Field(..., min_length=2, max_length=4)

    @field_validator("genel_bakis")
    @classmethod
    def bakis_kelime_siniri(cls, v: str) -> str:
        k = kelime_sayisi(v)
        if not (45 <= k <= 260):
            raise ValueError(f"genel_bakis 45-260 kelime arasında olmalıdır (mevcut: {k})")
        return v

    @model_validator(mode="after")
    def tum_modeli_denetle(self) -> "IlceRaporu":
        hatalar = uculuk_denetle(self.model_dump())
        if hatalar:
            raise ValueError(" | ".join(hatalar))
        return self