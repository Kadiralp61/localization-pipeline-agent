# Sağlayıcı kurulumu (Groq ve Ollama)

Bu dosyada **anahtar değerleri yoktur**. API anahtarını asla sohbete, repoya veya
kod dosyalarına yazmayın.

## A. Groq API anahtarı alma (ücretsiz plan)

1. Tarayıcıda `https://console.groq.com/keys` adresine gidin.
2. E-posta / Google / GitHub ile giriş yapın veya hesap oluşturun. **Free** planı seçin.
   Kayıt ekranında kart bilgisi istenirse işlemi durdurun ve bana söyleyin.
3. **Create API Key** (veya **API Keys > Create Key**) düğmesine tıklayın.
4. Anahtara bir ad verin (ör. `lpa-local`). Anahtar `gsk_...` ile başlar.
5. Anahtarı **bir kez** gösterilir; kopyalayın. Kaybederseniz silip yenisini üretin.
6. Bu hesapta ölçülen gerçek limit **OTPM: Limit 1000** (output token/dakika). Genel
   dokümanlardaki daha yüksek rakamlar bu hesap için geçerli değildir. Kod bu nedenle
   40'lık batch ve batch'ler arası 30 saniye tempo kullanır; 429 gelirse `retry-after`
   değerini bekler ve kaldığı yerden devam eder.

> Not: Python `urllib` varsayılan `User-Agent` başlığı Groq kenar katmanı tarafından
> `HTTP 403 / error code 1010` ile reddediliyordu. Provider artık tarayıcı benzeri bir
> başlık gönderiyor; anahtarın kendisiyle ilgili bir sorun değildi.

## B. Anahtarı `.env` dosyasına koyma

PowerShell'de proje klasörüne gidin:

```powershell
cd "C:\Users\LENOVO\OneDrive\Belgeler\Varsayılan Proje\localization-pipeline-agent"
Copy-Item .env.example .env
notepad .env
```

Notepad'de şu satırı düzenleyin (anahtarınızı yapıştırın):

```
GROQ_API_KEY=gsk_........................
```

Kaydedip kapatın. Anahtarın var olduğunu **kendini göstermeden** doğrulayın:

```powershell
if ((Get-Content .env | Where-Object { $_ -match '^GROQ_API_KEY=.+' }).Count -eq 1) { 'OK: anahtar var' } else { 'Eksik: .env dosyasını kontrol edin' }
```

`.env` dosyası `.gitignore` içindedir; `git add .` ile bile eklenmez.
Anahtarı yanlışlıkla paylaşırsanız console'dan hemen **revoke/sil** edin.

## C. Ollama kurulumu (açık onay alındı)

Kurulum şunları yapar:

- Windows arka plan uygulaması kurulur, oturum açıldığında başlar.
- `127.0.0.1:11434` adresinde yerel API sunucusu çalışır; uzak sunucuya istek gitmez.
- Modeller `C:\Users\<kullanıcı>\.ollama\models` altına indirilir.
- Bulut özellikleri kapatıldı: kullanıcı ortamında `OLLAMA_NO_CLOUD=1` ayarlandı.

Kurulum komutu (resmi PowerShell installer; kullanıcı onayıyla tamamlandı):

```powershell
irm https://ollama.com/install.ps1 | iex
```

Model indirme (tamamlandı; sha256 doğrulaması geçti):

```powershell
ollama pull qwen2.5:7b-instruct-q4_K_M
```

**İndirme boyutu:** model dosyası resmi model sayfasına göre **4.7 GB**
(7.62B parametre, Q4_K_M quantization). Kurulum dosyasının boyutu sürüme göre
değişir; indirme sayfasında görünür. Çalışma anında model yaklaşık 5–6 GB RAM/VRAM
kullanır. Bu makinede ~32 GB RAM ve RTX 5060 Laptop var; GPU'ya tam sığmazsa
kısmi CPU'ya düşer ve yavaşlar, ama çalışır. `ollama ps` ile gerçek dağılımı görün.

Yerel test (geçti):

```powershell
.\.venv\Scripts\python.exe tests\test_provider_once.py ollama
```

Bu yolda hiçbir metin makineden çıkmaz; "uzak sunucu uyarısı" yazılmaz.

> İlk denemede Ollama `format: json` modu modeli dizi yerine kaynak metinlerle anahtarlanmış
> bir nesne üretti. Provider artık bu modu kullanmıyor; nesne yanıtını da kaynak sırasına göre
> geri diziye çevirebiliyor. Yerel modelin İngilizce kelime karıştırmaması için sıcaklık `0`
> ve "çıktı yalnızca Türkçe" prompt kuralı eklendi.

Geri alma:

```powershell
ollama stop qwen2.5:7b-instruct-q4_K_M   # belleği boşaltır
# Ayarlar > Uygulamalar > Ollama > Kaldır
# Gerekirse C:\Users\<kullanıcı>\.ollama\models klasörünü silin
# Başlangıçta açılmasını istemezseniz: Görev Yöneticisi > Başlangıç uygulamaları > ollama > Devre dışı
```

## D. Bu oturumda tamamlanan test sırası

1. Groq `.env` anahtarı sağlandı; **tek istek** bağlantı testi geçti. Çağrı öncesinde
   "metinler Groq sunucularına gönderilecek" uyarısı yazdırıldı.
2. Referans locale ile eşleşmeyen **163 çeviri** 40'lık batch'lerde tamamlandı.
3. İlk çalıştırmada hesaba özel OTPM 1000 limiti nedeniyle 429 alındı; `retry-after`,
   30 sn tempo ve checkpoint/resume eklendikten sonra ikinci çalıştırma hatasız bitti.
4. Ollama kurulumu ve 4.7 GB model indirmesi tamamlandı; yerel tek istek testi geçti.
5. Groq çıktısında **52**, Ollama çıktısında **51 paylaşımlı-slot çakışması** oluştu;
   kullanıcı kararıyla `resolve --policy majority` uygulandı (karar logları yazıldı).
6. Yerel model 5 kayıtta placeholder’ları bozdu; doğrulama kapası `build`’i durdurdu.
   Placeholder’lar mekanik olarak geri yazıldıktan sonra Ollama pakı da doğrulamadan geçti.
7. Her iki pak için `build` ve `verify --expected-locres` byte karşılaştırması **GEÇTİ**.
   163 çevirinin karşılaştırması: **90 aynı**, **73 farklı**; Groq pakı önerilen çıktı.
8. Oyun dizinine yazılmadı, oyun başlatılmadı; kullanıcı şimdilik oyuna dokunmak istemiyor.

## E. Yeni bir oyun için tekrar

```powershell
python -m lpa.cli inspect --pak <game.pak> --locale en --reference-locale tr --out strings.jsonl
python -m lpa.cli translate --input strings.jsonl --out strings.tr.jsonl --provider groq
python -m lpa.cli resolve --input strings.tr.jsonl --out strings.tr.resolved.jsonl --log resolve.log
python -m lpa.cli build --input strings.tr.resolved.jsonl --source-pak <game.pak> --out-pak ZZZ_LPA_TR_P.pak
```
