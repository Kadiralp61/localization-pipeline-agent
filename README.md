# Oyun Türkçeleştirici

Oyunu seç, **Türkçeleştir**'e bas: diyaloglar, ara sahne altyazıları ve arayüz Türkçe olur.
Kaynak dil otomatik bulunur. İstediğin an **Orijinaline döndür** ile geri alınır.

## Kullanım

1. [Python](https://www.python.org/downloads/) kurulu olsun.
2. `start-ui.bat` dosyasına çift tıkla. İlk açılışta gerekenler kendiliğinden kurulur.
3. Açılan sayfada oyununu seç (Steam ve Epic oyunları listelenir; diğerleri için klasör seç).
4. **Türkçeleştir**'e bas.

## Hangi oyunlar?

| Motor | Nasıl çalışır | Oyun dosyaları |
| --- | --- | --- |
| Unreal Engine 4/5 | `.locres` metinlerinden `~mods` içine ek paket üretir | Değişmez |
| Unity | BepInEx + XUnity.AutoTranslator kurar; yazılar oyun açıkken çevrilir | Değişmez, dosya eklenir |
| Ren'Py | Betiklerden metin çıkarır, çeviri dosyası ekler | Değişmez, dosya eklenir |
| RPG Maker MV/MZ | `data/*.json` metinlerini çevirir | Yedeklenip değiştirilir |
| Diğer | Klasördeki `.srt`, `.vtt`, `.ass`, `.ssa` altyazıları çevirir | Yedeklenip değiştirilir |

Çalışmayan durumlar: şifreli Unreal paketleri, videoya gömülü yazılar, resim içindeki yazılar,
seslendirme, Godot / GameMaker / Source oyunları. Hile korumalı (EAC, BattlEye...) oyunlar,
hesap yasaklanma riski nedeniyle bilerek reddedilir. Unity IL2CPP desteği deneyseldir.

Çeviri seçenekleri: Google Çeviri (varsayılan; anahtarsız ama resmî olmayan uç nokta, çok yoğun
kullanımda geçici olarak engelleyebilir), Groq (`.env` içinde anahtar ister) ve Ollama (yerel).
Google ve Groq seçildiğinde oyun metinleri bu servislere gönderilir.

Komut satırı:

```powershell
python -m lpa.auto turkcelestir --oyun "D:\Oyunlar\Oyun"
python -m lpa.auto geri-al      --oyun "D:\Oyunlar\Oyun"
```

Kod: `lpa/games/` (motor bağdaştırıcıları ve geri alınabilir kurulum), `lpa/mt.py` (çeviri, yer tutucu
koruması, bellek), `lpa/auto.py` (tek komutluk akış). Test: `python tests/test_games.py`.

---

# Gelişmiş: Unreal için adım adım panel ve CLI

`http://127.0.0.1:8765/gelismis` adresindeki 9 adımlı panel ve `lpa.cli` komutları.
Aşağıdaki kurallar bu akış içindir.

## Kapsam

Her çalıştırmada şu kapsam yazdırılır:

- **Dahil:** UI string'leri, diyalog altyazıları.
- **Hariç:** seslendirme, video içi altyazılar, canlı sunucu metinleri, kodla üretilen/dinamik metinler,
  küfür filtresi listeleri, uzun EULA/yasal belgeler.

Pilot veride bu filtre sonucu: **1273 dahil**, **775 hariç**
(770 `ProfanityFilterList`, 4 uzunluk dışı, 1 yasal metin).

## Güvenlik kuralları

1. Orijinal oyun dosyaları **hiçbir zaman** değiştirilmez. Çıktı yalnızca `~mods` içine konan
   `_P.pak` override katmanıdır.
2. Oyun `Locale: en_US` olarak kalır. `tr.locres` eklenmez, locale değiştirilmez; mevcut
   `en/Game.locres` üzerine yazılır.
3. `apply` ve `launch` komutları **açık `--approve` bayrağı olmadan reddedilir**.
4. Geri alma: `~mods\ZZZ_LPA_TR_P.pak` dosyasını silin (varsa `.bak` geri kopyalanabilir).
5. `.env`, API anahtarları, `.pak`, `.locres`, çeviri JSONL'leri ve oyun dosyaları repoya **girmez**
   (bkz. `.gitignore`).
6. Groq kullanılırsa çevrilecek metinler makineden çıkar; provider bunu istek öncesi açıkça uyarır.
   Ollama seçilirse her şey yerel kalır.

## Mimari

| Modül | Görev |
| --- | --- |
| `lpa/locres.py` | `.locres` v0–3 ayrıştırıcı/yazıcı. Değiştirilmemiş alanlar ham byte'larıyla yazılır; byte-exact roundtrip. |
| `lpa/strings.py` | JSONL şeması, namespace/key bağlamı, placeholder tespiti, kararlı id. |
| `lpa/scope.py` | Kapsam filtresi ve dışlama gerekçeleri. |
| `lpa/reference.py` | İsteğe bağlı `--reference-locale` ile mevcut çevirileri yeniden kullanma. |
| `lpa/translate.py` | Groq / Ollama provider'ları; 30–50'lik batch, parse gate, backoff, idempotent retry, checkpoint/resume. |
| `lpa/validate.py` | Kayıt ve binary doğrulama kapıları. |
| `lpa/resolve.py` | Paylaşımlı slot çakışmalarını çoğunluk kararıyla, loglayarak çözer. |
| `lpa/pak.py` | pyuepak okuma adaptörü; Oodle stub'ı ve pak I/O sırasında ağ bloğu. |
| `lpa/package.py` | Tek dosyalı `_P.pak` override üreticisi ve geri okuma doğrulaması. |
| `lpa/cli.py` | `inspect`, `translate`, `resolve`, `build`, `apply`, `launch`, `verify`. |
| `lpa/ui/server.py` | Yerel web paneli; sabit komut şablonları, arka plan job'ı, secret maskeleme, onay kapıları. |
| `lpa/ui/steam.py` | Salt-okunur Steam kütüphane/appmanifest taraması; oyun-agnostik pak/exe adayları. |

### `.locres` biçimi

Pilot dosyalarda imza `0E147475674A03FC4A15909DC3377F1B`, sürüm `3`
(`Optimized_CityHash64_UTF16`) doğrulandı. Header şeması: 16 byte magic, 1 byte sürüm,
`int64` string-table ofseti, `int32` girdi sayısı, `int32` namespace sayısı. Serializer,
string tablosunun ofsetini sonra patch'ler; böylece girdi sayısı ile tablo eleman sayısı karışmaz.

### Paylaşımlı string slot politikası

Optimized `.locres` dosyalarında birçok anahtar aynı string-table slot'una işaret eder.
Aynı slot için farklı çeviri önerisi gelirse `validate_records` **hata** verir ve `build` durur;
"son yazan kazansın" davranışı yoktur. Bu, sessiz çeviri kaybını önler.

Kullanıcı kararıyla çakışmalar **ayrı bir `resolve` adımında** çözülür: her slot için en sık
gele çeviri seçilir; eşitlikte oyunun kendi referans çevirisi, sonra ilk kayıt kazanır. Kararlar
`--log` dosyasına yazılır, `build` yalnızca çözülmüş JSONL üzerinde çalışır. Pilot Groq
çalıştırmasında **52 çakışma** çözüldü, **60 satır** güncellendi. Doğrulama kapısı kaldırılmadı.

## Kurulum

Yalnızca izole bir sanal ortam kullanın:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`pyuepak` yalnızca bu izole ortamda kurulur. Pak okunurken Oodle DLL'i indirilmez
ve ağ erişimi geçici olarak bloke edilir; pak okuması bitince ağ geri açılır (yerel Ollama için).

Groq anahtarı alma ve Ollama kurulumunun adım adım anlatımı: `docs/SETUP_PROVIDERS.md`.

## Yerel web arayüzü

Komutları ezberlemek istemeyen kullanıcılar için 9 adımlı sihirbaz vari bir panel var:

```powershell
.\start-ui.ps1     # veya start-ui.bat dosyasına çift tık
```

Panel `http://127.0.0.1:8765` adresinde açılır. Sunucu ayrı, gizli bir süreçte çalışır; açılış penceresini kapatmak paneli kapatmaz. Durdurmak için `.\stop-ui.ps1` veya `stop-ui.bat` kullan. CLI hâlâ tek doğru kaynaktır; arayüz sabit komut şablonlarıyla `lpa.cli`'ı arka planda çalıştırır. API anahtarı tarayıcıya gönderilmez, `.env` sunucu tarafında okunur ve loglarda maskelenir. `apply`/`launch`/`rollback` için onay kutusu ve `APPROVE` yazısı gerekir; oyun dosyalarına açık onay olmadan dokunulmaz.

Ayrıntılar: `docs/UI_QUICKSTART.md`.

## Kullanım

```powershell
# 1) Pak'tan locres oku, kapsamı filtrele, referans locale ile doldur, JSONL üret
python -m lpa.cli inspect --pak <game.pak> --locale en --reference-locale tr --out strings.jsonl

# 2) Eksik çevirileri doldur (önce .env içine GROQ_API_KEY koyun)
python -m lpa.cli translate --input strings.jsonl --out strings.tr.jsonl --provider groq

#    veya tamamen yerel:
python -m lpa.cli translate --input strings.jsonl --out strings.tr.jsonl --provider ollama

# 3) Paylaşımlı slot çakışmalarını çoğunluk kararıyla çöz (karar logu yazılır)
python -m lpa.cli resolve --input strings.tr.jsonl --out strings.tr.resolved.jsonl --log resolve.log

# 4) Doğrula ve override pak oluştur (oyun dizinine yazmaz)
python -m lpa.cli build --input strings.tr.resolved.jsonl --source-pak <game.pak> --out-pak ZZZ_LPA_TR_P.pak

# 5) Pak içeriğini doğrula
python -m lpa.cli verify --pak ZZZ_LPA_TR_P.pak --internal-path <pak/içi/Game.locres> --expected-locres expected.locres

# 6) YALNIZCA açık onayla uygula / başlat
python -m lpa.cli apply  --pak ZZZ_LPA_TR_P.pak --dest-dir <game/Content/Paks> --approve
python -m lpa.cli launch --exe <game.exe> --approve
```

Groq için `.env.example` dosyasını `.env` olarak kopyalayıp anahtarı oraya yazın; `.env`
gitignore listesindedir ve asla commit edilmez.

`translate` her başarılı batch'ten sonra ilerlemeyi diske yazar; aynı `--out` dosyasıyla
yeniden çalıştırılırsa kaldığı yerden devam eder. Groq için batch'ler arasında 30 saniye
tempo vardır (bkz. Bilinen sınırlar).

`--dest-dir` dizininin içine `~mods` klasörü açılır; pak oraya kopyalanır. Onay olmadan
komut `REDDİLDİ` mesajı verir ve **hiçbir dizin/dosya oluşturmaz**.

## Test durumu

- `tests/check_roundtrip.py`: en/tr pilot locres dosyaları için byte-exact parse/serialize.
- `tests/synthetic_locres.py`: v0–v3 için küçük yapay dosyalar, çeviri yazma ve bozuk girdi
  reddi testleri. Oyun dosyası kullanmaz.
- `tests/smoke_pipeline.py`: kapsam + referans + slot çakışma kapısı + placeholder negatif testi
  + binary doğrulama. Gerçek çeviri kullanmaz, ağa çıkmaz, oyuna yazmaz.
- `tests/test_provider_once.py`: Groq/Ollama için tek isteklik bağlantı testi; anahtar yazdırmaz.
- `tests/test_ui.py`: yerel panelin onay kapısı, secret maskeleme, rollback sınırı ve job yürütme testleri; oyuna dokunmaz, ağa çıkmaz.
- `tests/test_steam_detect.py`: Steam VDF/appmanifest ayrıştırma ve pak/exe aday taraması; sentetik dizinler kullanır, gerçek Steam'e dokunmaz.
- `tests/report_conflicts.py`, `tests/analyze_shared.py`: paylaşımlı slot çakışmalarını raporlar.
- `tests/extract_expected.py`: `verify --expected-locres` için pak'tan tek dosya çıkarır.

Pilot fixture'ları yerel geçici dizinde tutulur; repoya oyun dosyası konmaz. Testler için:

```powershell
$env:LPA_FIXTURES = "C:\Users\LENOVO\AppData\Local\Temp\opencode\lpa-work\extracted"
```

**Gerçek çalıştırma sonuçları:**

- Groq tek istek testi geçti. Python'un varsayılan `User-Agent` başlığı Groq kenar katmanı
  tarafından `HTTP 403 / error code 1010` ile reddediliyordu; tarayıcı benzeri başlıkla düzeltildi.
- Referans locale ile doldurulamayan **163 çeviri** Groq ile tamamlandı (40'lık batch, 30 sn tempo).
- İlk denemede hesaba özel **OTPM: Limit 1000** nedeniyle 429 alındı; `retry-after` desteği,
  tempo ve checkpoint/resume eklendi. Sonraki çalıştırma hatasız tamamlandı.
- 52 çakışma `resolve` ile çoğunluk kararına bağlandı; `build` doğrulaması **GEÇTİ**.
- `ZZZ_LPA_TR_P.pak` üretildi ve `verify --expected-locres` ile byte karşılaştırması **GEÇTİ**.
- Ollama kurulumu ve `qwen2.5:7b-instruct-q4_K_M` indirmesi tamamlandı (`OLLAMA_NO_CLOUD=1`);
  yerel tek istek testi ve 163 çevirinin tamamı makineden çıkmadan yapıldı.
- Ollama ilk denemesinde `format: json` nedeniyle dizi yerine nesne döndürdü; JSON modu kaldırıldı,
  nesne yanıtı da kabul edilecek şekilde sağlamlaştırıldı ve sıcaklık `0`’a çekildi.
- Yerel model 5 kayıtta placeholder’ları bozdu (`{GameName}` kaybolması, `{Current} → {Mevcut}` gibi);
  doğrulama kapası bunları durdurdu. Placeholder’lar mekanik olarak geri yazıldı, 51 çakışma
  çözüldü, Ollama pakı da `build` + `verify` doğrulamasından **GEÇTİ**.
- İki modelin 163 çevirisi karşılaştırıldı: **90 aynı**, **73 farklı**. Groq özel adları ve
  kısaltmaları (`BLITZEN WANDERER`, `CO-OP`) daha iyi koruduğu için önerilen pak Groq çıktısıdır.
- Çıktılar: `ZZZ_LPA_TR_P.pak` (Groq, önerilen) ve `ZZZ_LPA_TR_OLLAMA_P.pak` (yerel yedek),
  ikisi de geçici çalışma dizinindedir; oyun dizinine kopyalanmadı.
- Oyun dizini değiştirilmedi, oyun başlatılmadı, apply/launch onayı alınmadı.

## Bilinen sınırlar / sonraki adımlar

- Bu Groq hesabının gerçek çıktı limiti **1000 output token/dakika**; genel docs'taki daha yüksek
  rakamlar bu hesap için geçerli değil. 30 sn batch temposu bu nedenle var.
- Yerel 7B model UI terimlerinde daha değişken (`Controller → Kontrolör`, `Co-op → Ko-op`);
  üretim pakı için Groq çıktısı önerilir. Ollama yedek/çevrimdışı seçenektir.
- IoStore (`.utoc`/`.ucas`) içeriği okunmaz; `.locres` dosyaları bu oyunlarda da `.pak` içinde bulunur.
- Oodle sıkıştırması açık kaynaklı `pyooz` ile açılır; Oodle DLL'i indirilmez.
- Diğer Unreal oyunları için yeni fixture'lar ve gerekirse oyun özelinde scope/kategori adaptörleri eklenir.
- Uzun EULA metinleri ve küfür filtresi listeleri bilinçli olarak kapsam dışıdır.
