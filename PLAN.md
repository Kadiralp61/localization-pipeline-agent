# Plan ve durum

## Amaç

Farklı Unreal Engine oyunları için yeniden kullanılabilir bir yerelleştirme pipeline'ı:
UI string'leri + diyalog altyazılarını Türkçeye çevirmek, orijinal dosyalara dokunmadan
`_P.pak` override paketi üretmek. *Escape the Backrooms* yalnızca pilot/test fixture'ıdır.

## Tamamlanan

- [x] Pak keşfi: pilot pak raw sürüm 11 → pyuepak `PakVersion.V10`; 75.524 girdi; şifresiz;
      locres girdileri Zlib, Oodle gerekmedi.
- [x] `.locres` biçimi kaynak koddan doğrulandı: magic 16 byte, sürüm 3 =
      `Optimized_CityHash64_UTF16`, header alanları (string-table ofseti, girdi sayısı,
      namespace sayısı) iki dosyada da teyit edildi.
- [x] `lpa/locres.py`: v0–3 parser/writer (v0 Legacy magic'siz ve satır içi metinlerle doğru okunuyor);
      en/tr fixture'ları için **byte-exact roundtrip** ve v0–v3 sentetik testleri geçti.
- [x] JSONL şeması, namespace/key bağlamı, placeholder tespiti, kararlı id.
- [x] Kapsam filtresi: 1273 dahil / 775 hariç; dışlama nedenleri her çalıştırmada yazılır.
- [x] Referans locale desteği: 1110 eşleşme, 163 eksik, 0 kaynak çakışması.
- [x] Doğrulama kapıları: placeholder, uzunluk, yapısal binary karşılaştırma.
- [x] Paylaşımlı slot politikası: **farklı çeviri = HATA**, `build` durur (kuru veride 56 çakışma yakalandı).
- [x] Kullanıcı kararıyla `resolve` adımı: en sık çeviri, eşitlikte referans/ilk kayıt;
      ayrı karar logu. Gerçek Groq verisinde 52 çakışma, 60 güncellenmiş satır.
- [x] Groq tek istek testi; varsayılan `User-Agent` kaynaklı `403 / 1010` düzeltildi.
- [x] 163 eksik çeviri Groq ile tamamlandı. Hesaba özel OTPM 1000 limitine karşı `retry-after`,
      30 sn batch temposu ve checkpoint/resume eklendi.
- [x] Groq çevirileriyle `build` doğrulaması **GEÇTİ**; `ZZZ_LPA_TR_P.pak` oluşturuldu.
- [x] `verify --expected-locres` gerçek pak için byte karşılaştırması **GEÇTİ**.
- [x] Ollama kurulumu, model indirme (4.7 GB) ve yerel tek istek testi tamamlandı.
- [x] Ollama JSON-nesne yanıtı ve placeholder bozulması düzeltildi; 163 çeviri yerel olarak tamamlandı.
- [x] Yerel çıktıda 5 placeholder hatası doğrulama kapasıyla yakalandı, mekanik onarım sonrası
      51 çakışma çözüldü; `ZZZ_LPA_TR_OLLAMA_P.pak` `build` + `verify` doğrulamasından **GEÇTİ**.
- [x] İki provider karşılaştırması: 90 aynı / 73 farklı; Groq pakı önerilen çıktı.
- [x] `_P.pak` üretimi ve geri okuma doğrulaması; tek dosyalı override pak.
- [x] `apply` / `launch` için `--approve` kapısı; onaysız `apply` hiçbir dizin oluşturmadı.
- [x] README, PLAN, requirements, .gitignore, .env.example, `docs/SETUP_PROVIDERS.md`.
- [x] Son test sweep'i: `check_roundtrip`, `synthetic_locres`, `smoke_pipeline` geçti.

## Bekleyen

- [ ] Oyun dizinine uygulama ve oyunu başlatma **yalnızca açık kullanıcı onayıyla**
      (kullanıcı şimdilik oyuna dokunmak istemiyor; gerek görülmedi).
- [ ] GitHub deposu: scripts/docs only; commit/push yine onay isteyecek.
- [ ] Diğer Unreal oyunları için fixture'lar, IoStore (`.utoc`/`.ucas`) ve ek pak sürümleri.

## Kısıtlar

- 0 TL bütçe; ücretli API yok; varsayılan Groq ücretsiz, yerel Ollama yedek.
- Metin makineden çıkarsa kullanıcı uyarılır; anahtar yalnızca `.env` içinde.
- Orijinal oyun dosyalarına yazılmaz; `Locale: en_US` korunur; `tr.locres` eklenmez.
- Ücretli Anonymous Çeviri patch'i kopyalanmaz.
- Harici araç kullanımı: pyuepak ve Ollama kullanıcı onayıyla; Ollama için `OLLAMA_NO_CLOUD=1`.
