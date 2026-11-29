<!-- translated-from: QUICKSTART.en.md sha256:338011fb77ad -->
# Javis OS - Hızlı başlangıç

*[English](../../../QUICKSTART.en.md) · [Tiếng Việt](../../../QUICKSTART.md) · [简体中文](../zh/QUICKSTART.md) · [Español](../es/QUICKSTART.md) · [日本語](../ja/QUICKSTART.md) · [हिन्दी](../hi/QUICKSTART.md) · [Português](../pt-BR/QUICKSTART.md) · [한국어](../ko/QUICKSTART.md) · [Русский](../ru/QUICKSTART.md) · [Deutsch](../de/QUICKSTART.md) · [Français](../fr/QUICKSTART.md) · [Bahasa Indonesia](../id/QUICKSTART.md) · **Türkçe***

Javis OS'u birkaç dakikada çalıştırın. Ayrıntılı kılavuzlar: [docs/en/](../../../docs/en/README.md).

## Kişisel bilgisayar (Windows, macOS) - yükleyiciyi indirin

Javis'i diğer uygulamalar gibi kurun: tek bir dosya indirin, açın ve her gün tıklayacağınız bir JAVIS OS simgesi edinin. Yükleyici bilgisayarda neyin eksik olduğunu (Git, Python, Node, yapay zekâ beyinleri) kontrol eder ve yalnızca onları kurar.

- **Windows 10/11:** [JavisOS-Setup.exe](https://github.com/blogminhquy/javis-os/releases/download/desktop/JavisOS-Setup.exe) dosyasını indirin, çift tıklayın ve sonuna kadar İleri'ye basın. Kurulum ilerlemesi adım adım Setup penceresinin içinde görünür (birkaç dakika), ayrı bir siyah pencere açılmaz. Bittiğinde Masaüstünde ve Başlat menüsünde bir JAVIS OS simgesi olur.
- **macOS 11 veya üzeri:** **Terminal**'i açın (Launchpad, Terminal yazın), bu satırı yapıştırın ve Enter'a basın. Bu şekilde kurulduğunda macOS uyarı göstermez:
  ```
  curl -fsSL https://raw.githubusercontent.com/blogminhquy/javis-os/main/packaging/macos/get-javis.sh | bash
  ```
  Javis'i indirir, **JAVIS OS**'u **Uygulamalar** klasörüne kopyalar ve doğrudan Terminal penceresinde kurar (bir Javis yönetici hesabı belirlemenizi ve Mac parolanızı bir kez sorabilir). Ardından JAVIS OS'u Launchpad'den açın.

  Dosya mı tercih edersiniz? [JavisOS-macOS.dmg](https://github.com/blogminhquy/javis-os/releases/download/desktop/JavisOS-macOS.dmg) dosyasını indirin, açın, **JAVIS OS**'u **Uygulamalar** klasörüne sürükleyin ve Launchpad'den açın. Henüz bir Apple Developer ID ile imzalanmadığı için macOS ilk açılışı engeller: nasıl izin verileceği aşağıdaki "engellendi" bölümünde.

Simgeye tıklamak Javis'i kendi penceresinde açar (adres çubuğu yok), Javis bilgisayarla birlikte başlar ve uygulama içindeki **Güncelle** düğmesi her zamanki gibi çalışır. Verileriniz kullanıcı klasörünüzdeki `JavisOS` klasöründe durur; uygulamayı kaldırmak bu klasörü silmez.

**Windows: uyarı ekranı olmadan kurun (önerilir).** Windows yükleyicisi henüz kod imzalı değil, bu yüzden tarayıcıdan indirme ilk seferde engellenir. Bunun yerine tek bir satır yapıştırın, aynı yükleyiciyi Javis logosuyla ve engelsiz alırsınız: Başlat'a basın, `PowerShell` yazın, açın, bu satırı yapıştırın ve Enter'a basın:
```
irm https://raw.githubusercontent.com/blogminhquy/javis-os/main/packaging/windows/get-javis.ps1 | iex
```

Yükleyicilerin bilgisayarınızda neyi değiştirdiği, onları kimin imzaladığı ve Javis'in neyi nereye gönderdiği: [Kod imzalama politikası](../../../docs/code-signing-policy.md) · [Gizlilik politikası](../../../PRIVACY.md).

Dosyayı tarayıcıyla zaten indirdiyseniz ve engellendiyse:
- Edge veya Chrome "JavisOS-Setup.exe yaygın olarak indirilmiyor" der ve dosyayı kaydetmez: İndirilenler kutusunda o satırın üzerine gelin, üç noktaya tıklayın, **Sakla**'yı, ardından **Daha fazla göster** ve **Yine de sakla**'yı seçin.
- Windows "Windows bilgisayarınızı korudu" gösterir: **Daha fazla bilgi**'ye, ardından **Yine de çalıştır**'a tıklayın.
- Antivirüsünüz dosyayı siler veya Windows onu **Yine de çalıştır** düğmesi olmadan engeller (Akıllı Uygulama Denetimi açık): .exe olmadan kurun. [Git](https://git-scm.com/download/win)'i kurun, PowerShell'i açın, bu satırı yapıştırın ve Enter'a basın. Bittiğinde Javis http://localhost:7777 adresinde açılır ve bilgisayarla birlikte başlar:
  ```
  git clone https://github.com/blogminhquy/javis-os.git "$env:USERPROFILE\JavisOS"; cd "$env:USERPROFILE\JavisOS"; powershell -ExecutionPolicy Bypass -File install.ps1
  ```
- macOS uygulamayı açamadığını söyler: **Sistem Ayarları → Gizlilik ve Güvenlik**'e gidin, aşağı kaydırın, **Yine de Aç**'a tıklayın, ardından JAVIS OS'u yeniden açın.

## Seçenek 1 - Hostinger VPS (Docker Manager, tek tıkla)

> 🛒 **Henüz VPS'iniz yok mu?** [Buradan bir Hostinger VPS alın](https://www.hostinger.com?REFERRALCODE=JAVISOS). Docker Manager yerleşik gelir, böylece Javis tek tıkla kurulur. Hazır olduğunda aşağıdaki adımlara dönün.

1. hPanel → VPS → **Docker Manager** → **Compose** → **Compose from URL**.
2. Bu URL'yi yapıştırın:
   ```
   https://raw.githubusercontent.com/blogminhquy/javis-os/main/docker-compose.hostinger.yml
   ```
3. (İsteğe bağlı, HTTPS ve bir alan adı için) **Environment** kutusuna şunu yazın:
   ```
   DOMAIN_NAME=javis.<vps-hostname>.hstgr.cloud
   ```
   (Ana makine adını hPanel → VPS altında bulun, ör. `javis.srv1782015.hstgr.cloud`.)
4. **Deploy**. 1-3 dakika bekleyin. Uygulamayı **Open** düğmesiyle (veya `https://<DOMAIN_NAME>`) açın.
5. İlk çalıştırmada ekran bir yönetici hesabı oluşturmanızı ister. Ardından container terminalinde Claude Code'a bir kez giriş yapın: `claude auth login --claudeai`.

**Ubuntu 26** üzerinde veya Hostinger'ın Traefik'i olmayan sade bir işletim sistemindeki VPS: aynı bağlantıyı yapıştırın, `DOMAIN_NAME` boş kalabilir: **Open** sizi `https://javis.srvXXXX.hstgr.cloud` veya `https://srvXXXX.hstgr.cloud` adresine götürür (0.302.0'dan beri). **Ayarlar → Alan adı** bağlantının çalışıp çalışmadığını söyler. Birlikte gelen `javis-gateway` container'ı, 80/443 portları boşken `DOMAIN_NAME` için HTTPS sertifikası alır (0.300.0'dan beri); güvenlik duvarında 80 ve 443 portlarını açın.

Güncellemek için: uygulamada **⬆ Şimdi güncelle**'ye (Güncellemeler sayfası) veya Docker Manager'da **Redeploy**'a basın (imaj `:latest`, `pull_policy: always`). Beyin verileri volume'da kalır.

## Seçenek 2 - Herhangi bir makinede veya VPS'te Docker

> 🛒 **VPS mi lazım?** Bir [Hostinger VPS](https://www.hostinger.com?REFERRALCODE=JAVISOS) bu seçeneği de çalıştırır.

```
docker compose -f docker-compose.yml up -d
```
http://localhost:7777 adresini açın. Caddy üzerinden HTTPS için `-f docker-compose.https.yml` ekleyin.

## Seçenek 3 - Doğrudan çalıştırma (Windows, Docker olmadan)

1. Python 3.12 ve Node 22 kurun.
2. Proje klasöründe `setup.bat`'ı bir kez çalıştırın: .venv oluşturur, bağımlılıkları kurar ve iki CLI motorunu (Claude Code, Codex) sizin için kurar.
3. Arka planda çalıştırmak için `start-javis.bat` (durdurmak için `stop-javis.bat`).
4. http://localhost:7777 adresini açın.

## Çalıştıktan sonra

- **Bir motor/model seçin**: **Modeller** sayfası (Claude Code, ChatGPT/Codex, Antigravity CLI, OpenRouter, OpenAI, Google Gemini, Anthropic API, Groq, DeepSeek, Ollama).
- **Bağlantıları kurun** (POS, reklamlar, takvim, Zalo...) ki raporlar gerçek rakamlarla çalışsın: **Bağlantılar** sayfası, bkz. [docs/09](../../../docs/en/09-connections-and-business-data.md).
- **Veri kaybetmemek için beyni GitHub'a yedekleyin**: **Kendi kendine öğrenme** sayfası, bkz. [docs/18](../../../docs/en/18-github-backup.md).
- **Token harcamasını izleyin**: **Kullanım** sayfası, bkz. [docs/23](../../../docs/en/23-usage-and-cost.md).

## Tam belgeler

Bkz. [docs/en/README.md](../../../docs/en/README.md): her özellik için bir kılavuz (sohbet/ses, bilgi grafiği, beceriler, ajanlar, iş akışları, yinelenen işler, Kanban, kendi kendine öğrenme, bağlantılar, Telegram, Zalo, eklentiler, güvenlik, yedekleme...). Aynı kılavuzların Vietnamca hali: [docs/README.md](../../../docs/README.md).

## Sık karşılaşılan sorunlar

- **Uygulama içi güncelleme düğmesi Hostinger'da çalışmıyor**: birlikte gelen `javis-watchtower` container'ına ihtiyaç duyar (0.55.56'dan beri dahil). Yığın "Partially running" gösteriyorsa o container'ın günlüğünü açın; düzeltilemiyorsa Docker Manager'da **Redeploy** ile güncelleyin.
- **ChatGPT/Codex "model not supported" diyor**: Modeller sayfasında geçerli bir Codex modeli seçin (ör. `gpt-5.5`). `gpt-5-mini` veya `gpt-4o` kullanmayın: bunlar API modelleridir ve bir Codex hesabı onları çalıştıramaz.
- Daha fazlası: [docs/17 - Sorun giderme](../../../docs/en/17-troubleshooting.md).
