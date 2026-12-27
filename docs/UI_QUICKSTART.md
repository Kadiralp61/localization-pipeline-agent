# Gelişmiş Unreal Paneli

> Basit kullanım için README yeterli. Bu belge `http://127.0.0.1:8765/gelismis` adresindeki paneli anlatır.

Kod yazmadan, tarayıcı üzerinden 9 adımlı sihirbazla çeviri hattını çalıştırır.

## Başlatma

Repo kökünde:

```powershell
.\start-ui.ps1
```

veya `start-ui.bat` dosyasına çift tıkla. Script ortamı bulur, sunucuyu `127.0.0.1:8765` üzerinde açar ve varsayılan tarayıcıda paneli başlatır.

Sunucu ayrı, gizli bir süreçte çalışır; açılış penceresini kapatmak paneli kapatmaz. Durdurmak için:

```powershell
.\stop-ui.ps1
```

veya `stop-ui.bat` dosyasına çift tıkla.

Panel yalnızca yerel makinede dinler; uzak erişim yoktur.

## Dosya yollarını nereden bulurum?

Adım 1'deki **Steam'den otomatik bul** kartı, Steam'de kurulu oyunları tarar:

1. `Steam oyunu` listesinden oyunu seç.
2. `Pak adaylarını getir` → çıkan listeden ilgili `.pak` dosyasına **Kullan** de.
3. `Paks klasörünü kullan` → pakın bulunduğu dizini doldurur.
4. `Exe adaylarını getir` → `Binaries\Win64` içindeki `-Win64-Shipping.exe` adaylarını listeler.

Hiçbir alan sen **Kullan** demeden değişmez. Tarayıcının dosya seçme penceresi güvenlik nedeniyle tam yolu JavaScript'e vermediği için bu aday listesi sunucu tarafında üretilir.

Elle bulmak istersen:

- **Oyun pakı:** Steam → Kütüphane → oyuna sağ tık → *Yönet* → *Yerel dosyaları gözat* → `Content\Paks` klasöründeki `.pak`.
- **Paks dizini:** pak dosyasının içinde bulunduğu klasör.
- **Oyun exe'si:** `Binaries\Win64\Oyun-Win64-Shipping.exe`.
- **Referans locale:** oyunun kendi Türkçe dil dosyası varsa `tr`, yoksa alanı boş bırak.

Steam dışı bir dağıtıcı kullanıyorsan yukarıdaki alanları elle girmen gerekir.

## Sihirbaz

| Adım | Ne olur? |
|---|---|
| 1 · Kurulum | Pak yolu, locale, referans locale ve provider seçilir. Groq anahtarı `.env` dosyasından sunucu tarafında okunur; tarayıcıya gönderilmez. |
| 2 · İncele | `inspect` çalışır; kapsam raporu ve `strings.jsonl` oluşur. |
| 3 · Çeviri | `translate` çalışır; ilerleme altta canlı görünür. Kesilirse aynı düğme kaldığı yerden devam eder. |
| 4 · Çakışma | `resolve` karar log'u yazılır; gerekirse `tr.resolved.jsonl` metin alanından elle düzenlenir. |
| 5 · Paketle | Pak içi locres yolu bulunur; çıkar → `build` → `verify` zinciri tek iş olarak çalışır. |
| 6 · Uygula | İsteğe bağlı. Onay kutusu + `APPROVE` yazısı olmadan butonlar açılmaz. Geri alma butonu `~mods` içindeki pakı siler. |
| 7 · Geçmiş | `work/ui` dosyaları ve son işler listelenir. |

Tüm çıktılar `work/ui` klasöründedir ve `.gitignore` tarafından dışlanır. Oyun dosyalarına yalnızca adım 6'da açık onay verilirse dokunulur.

## Güvenlik notları

- API anahtarı hiçbir HTTP yanıtına, HTML/JS dosyasına veya log satırına yazılmaz; loglarda `gsk_...` ve `GROQ_API_KEY=...` değerleri `[REDACTED]` ile maskelenir.
- Tarayıcıdan keyfi komut gönderilemez; sunucu yalnızca bilinen iş türleri için sabit argv listeleri üretir.
- `apply`, `launch` ve `rollback` için hem kutu hem de tam `APPROVE` yazısı gerekir; kapı sunucu tarafında da doğrulanır.
- CSP, `nosniff` ve `no-referrer` başlıkları ayarlıdır; harici CDN kullanılmaz.
- Şifreli paklar desteklenmez. Pak okuma ayrı süreçte yapılır.

## Sorun giderme

- **`502` / "Sunucu kapalı":** Sunucu kapanmıştır. `start-ui.bat` dosyasını yeniden çalıştır; panel bağlantıyı kendiliğinden yeniden dener, gerekirse sekmeyi `Ctrl+F5` ile yenile.
- **Port dolu:** Başka bir uvicorn açıksa `stop-ui.bat` ile kapat veya portu değiştirip launcher'daki `--port` değerini güncelle.
- **`pyuepak kurulu değil`:** İzole ortamı kur: `python -m venv .venv` ardından `.venv\Scripts\python.exe -m pip install -r requirements.txt`.
- **Groq anahtarı yok:** Panel üstünde uyarı görünür; provider olarak `Ollama` seç.
- **`locres yolu bulunamadı`:** Pakın doğru oyun pakı olduğundan ve klasik `.pak` içerdiğinden emin ol.
