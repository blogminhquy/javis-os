<!-- translated-from: README.md sha256:99109aa6e1cd -->
<div align="center">

<a href="https://javisos.com"><img src="../../assets/social-preview.png" width="100%" alt="Javis OS: Yapay Zekâ İş Gücünüz. En iyi yapay zekâyı asla kaçırmayın. Açık kaynaklı, kendi sunucunuzda barındırılan, javisos.com"></a>

# Javis OS

### Yapay zekâ iş gücünüz. En iyi yapay zekâyı asla kaçırmayın.

Javis OS; **Claude, ChatGPT, Gemini, Grok** ve seçtiğiniz modelleri kendi makinenizde veya sunucunuzda 7/24 çalışan tek bir iş gücüne dönüştürür. Her iş arkadaşı bir role sahiptir, aynı belleği ve araçları paylaşır ve arka planda çalışmaya devam eder. Daha iyi bir model çıktığında geçiş yapın ve öğrendikleri her şeyi koruyun.

**🌐 Web Sitesi: [javisos.com](https://javisos.com)** · Açık kaynaklı · Kendi sunucunuzda · 14 yapay zekâ sağlayıcısı

[![GitHub stars](https://img.shields.io/github/stars/blogminhquy/javis-os?style=flat&logo=github&label=stars)](https://github.com/blogminhquy/javis-os/stargazers)
[![License: MIT](https://img.shields.io/badge/license-MIT-22c55e)](../../../LICENSE)
[![Last commit](https://img.shields.io/github/last-commit/blogminhquy/javis-os?color=f97316)](https://github.com/blogminhquy/javis-os/commits/main)
[![Python 3.12](https://img.shields.io/badge/python-3.12-3776ab?logo=python&logoColor=white)](../../../requirements.txt)
[![Docker](https://img.shields.io/badge/docker-ghcr.io-2496ed?logo=docker&logoColor=white)](https://github.com/blogminhquy/javis-os/pkgs/container/javis-os)
[![MCP](https://img.shields.io/badge/tools-Model%20Context%20Protocol-8b5cf6)](https://modelcontextprotocol.io)

<!-- flags:start -->
<p align="center">
<b>🌐 13 dilde mevcut</b><br><br>
<a href="../../../README.md"><img src="../../assets/flags/gb.svg" width="30" alt="English" title="English"></a>
<a href="../vi/README.md"><img src="../../assets/flags/vn.svg" width="30" alt="Tiếng Việt" title="Tiếng Việt"></a>
<a href="../zh/README.md"><img src="../../assets/flags/cn.svg" width="30" alt="简体中文" title="简体中文"></a>
<a href="../es/README.md"><img src="../../assets/flags/es.svg" width="30" alt="Español" title="Español"></a>
<a href="../ja/README.md"><img src="../../assets/flags/jp.svg" width="30" alt="日本語" title="日本語"></a>
<a href="../hi/README.md"><img src="../../assets/flags/in.svg" width="30" alt="हिन्दी" title="हिन्दी"></a>
<a href="../pt-BR/README.md"><img src="../../assets/flags/br.svg" width="30" alt="Português" title="Português"></a>
<a href="../ko/README.md"><img src="../../assets/flags/kr.svg" width="30" alt="한국어" title="한국어"></a>
<a href="../ru/README.md"><img src="../../assets/flags/ru.svg" width="30" alt="Русский" title="Русский"></a>
<a href="../de/README.md"><img src="../../assets/flags/de.svg" width="30" alt="Deutsch" title="Deutsch"></a>
<a href="../fr/README.md"><img src="../../assets/flags/fr.svg" width="30" alt="Français" title="Français"></a>
<a href="../id/README.md"><img src="../../assets/flags/id.svg" width="30" alt="Bahasa Indonesia" title="Bahasa Indonesia"></a>
<img src="../../assets/flags/tr.svg" width="30" alt="Türkçe" title="Türkçe">
</p>
<!-- flags:end -->

[🇬🇧 English](../../../README.md) · [🇻🇳 Tiếng Việt](../vi/README.md) · [🇨🇳 简体中文](../zh/README.md) · [🇪🇸 Español](../es/README.md) · [🇯🇵 日本語](../ja/README.md) · [🇮🇳 हिन्दी](../hi/README.md) · [🇧🇷 Português](../pt-BR/README.md) · [🇰🇷 한국어](../ko/README.md) · [🇷🇺 Русский](../ru/README.md) · [🇩🇪 Deutsch](../de/README.md) · [🇫🇷 Français](../fr/README.md) · [🇮🇩 Bahasa Indonesia](../id/README.md) · 🇹🇷 **Türkçe** · [🌍 Çeviriye yardım edin](../../../CONTRIBUTING.md#translations)

[Web Sitesi](https://javisos.com) · [Hızlı Başlangıç](#-hızlı-başlangıç) · [Neden Javis?](#-neden-javis) · [Beyinler](#-15-beyin-tek-araç-kutusu) · [Özellikler](#-özellikler) · [Kurulum](#-kurulum) · [Belgeler](../../../docs/en/README.md) · [Destek](#-javis-osu-destekleyin)

<br>

<img src="../../../docs/assets/screenshots/graph.jpg" alt="1.633 not ve 2.413 bağlantıya sahip gerçek bir beyin üzerinde Javis OS panosu: solda dosya ağacı, ortada bilgi grafiği ve altta sohbet çubuğu" width="100%">

</div>

---

## ⚡ Hızlı Başlangıç

**Kolay yol: kendi yapay zekânızın kurmasına izin verin.** Makinenizdeki Claude Code veya Codex'e bu depo bağlantısını verin ve *"install Javis OS for me"* deyin. Yalnızca tek bir komut çalıştırması gerekir:

| Makine | Tek komut her şeyi kurar |
|---|---|
| **Linux / macOS** | `git clone https://github.com/blogminhquy/javis-os.git javis && cd javis && chmod +x install.sh && ./install.sh` |
| **Windows** | `git clone https://github.com/blogminhquy/javis-os.git javis; cd javis; powershell -ExecutionPolicy Bypass -File install.ps1` |
| **Docker** | `curl -fsSLO https://raw.githubusercontent.com/blogminhquy/javis-os/main/docker-compose.yml && docker compose up -d` |

Ardından **http://localhost:7777** adresini açın. Kurucu; Python'ı, dört abonelik CLI beynini (`claude`, `codex`, `agy`, `grok`) ve bir `.env` dosyasını kurar, ardından sunucuyu başlatır. Her beyine **panonun Models sayfasından** giriş yaparsınız; artık komut yazmanız gerekmez.

> [!NOTE]
> Javis zaten çalışıyorken ek bir CLI **kurduysanız**, **Javis'i yeniden başlatın.** Çalışan bir süreç başlatıldığı andaki PATH değerini korur, bu nedenle sonradan kurulan bir CLI'ı göremez.

<p align="center">
<img src="../../../docs/assets/diagrams/install-terminal.svg" width="100%" alt="Animasyonlu terminal: tek satırlık kurucu Python'ı, dört abonelik CLI beynini ve bir .env dosyasını kurar, ardından Javis'in http://localhost:7777 adresinde çalıştığını bildirir">
</p>

---

## 🤔 Neden Javis?

Javis OS bir sohbet botu **değildir**. Kendi makinenizde veya VPS'inizde çalışan **kendi sunucunuzda barındırılan bir ajan yapay zekâsıdır**: dosyaları okur ve yazar, MCP üzerinden araçları çağırır, becerileri çalıştırır, arka plan işlerini kuyruğa alır ve kendini zamanlar. Tüm bunlar, zamanla bilgi biriktiren bir **İkinci Beyin** (bellek + wiki) ile **sesle kontrol edilen bir panonun** arkasında yer alır.

### Kimsenin sizi uyarmadığı satıcı kilitlenmesi

Bir yapay zekâ uygulaması seçin ve bir yıl boyunca her gün kullanın. Sonra içinde birikenlere bakın:

- Yol boyunca aldığınız kararları ve bağlamı tutan **yüzlerce sohbet**.
- Kim olduğunuz, nasıl çalıştığınız ve işletmenizin ne sattığıyla ilgili **bellek**.
- **Özel talimatlar, asistanlar ve projeler**: ayarlamak için saatler harcadığınız bilgi birikimi.
- Yalnızca o tek platformda çalışan **otomasyonlar ve ajanlar**.

Bunların hepsi satıcının sunucularında, satıcının biçiminde durur. Sonra başka bir yerde daha iyi bir model çıkar. Deneyebilirsiniz ama işinizi yanınızda götüremezsiniz: yeni uygulama hakkınızda hiçbir şey bilmez, talimatlarınız taşınmaz ve geçmişiniz geride kalır. Dışa aktarmalar, mevcut olduklarında bile, genellikle başka bir aracın kullanabileceği bir bellek değil, sohbet günlüklerinin bir dökümüdür.

Bu yüzden kalırsınız. Eski model hâlâ en iyisi olduğu için değil, ayrılmak sıfırdan başlamak anlamına geldiği için. Ve satıcı fiyatları artırdığında, limitleri daralttığında, bir modeli emekliye ayırdığında veya hesabınızı kilitlediğinde bir B planınız yoktur.

### Javis bunu tersine çevirir: modeli kiralayın, beyne sahip olun

Javis'te model, değiştirebileceğiniz bir parçadır. Oluşturduğunuz her şey açabileceğiniz dosyalar olarak sizinle birlikte yaşar:

| Oluşturduğunuz şey | Nerede yaşar | Biçim |
|---|---|---|
| **Sohbetler** | Kendi makinenizde veya VPS'inizde `conversations.db`, hangi beyin yanıt verirse versin tek depo | SQLite, tam metin aranabilir |
| **Hakkınızdaki bellek** | Beyninizde `memory/`: `MEMORY.md` ve olgu başına bir dosya | Markdown |
| **Bilgi** | Beyninizin Wiki ve Sources klasörleri | Markdown, Obsidian uyumlu |
| **Beceriler** | `skills/<name>/SKILL.md` | Markdown |
| **Ajanlar ve iş akışları** | `agents/*.md`, `workflows/*.md` | Ön meta verili (front matter) Markdown |
| **Döngüler ve hatırlatıcılar** | `Javis/loops/*.md`, `Javis/reminders.json` | Markdown, JSON |

Bunun size kazandırdıkları:

- **Yeni bir model mi çıktı? Models sayfasından geçin ve devam edin.** Aynı belleği okur, aynı becerileri, ajanları ve iş akışlarını çalıştırır ve MCP Hub üzerinden aynı bağlantıları çağırır. Taşınacak veya yeniden kurulacak hiçbir şey yok.
- **Aynı anda birden fazla beyin kullanın.** Sohbet için güçlü bir model, arka plan işleri için daha ucuz bir model, gizli notlar için yerel bir Ollama modeli: hepsi aynı beyin üzerinde çalışır.
- **Javis olmadan da okunabilir.** Beyniniz bir markdown klasörüdür. Obsidian'da veya herhangi bir düzenleyicide açın. Javis yarın ortadan kaybolsa bile bilginiz düz metin olarak hâlâ orada olur.
- **Sürümlenmiş ve taşınabilir.** Her öğrenme adımı tek dokunuşla geri alabileceğiniz bir git commit'idir ve tüm beyin dizüstü bilgisayarınız ile VPS'iniz arasında paylaşılan kendi özel GitHub deponuza eşitlenebilir.
- **Verileriniz kendi donanımınızda kalır.** Arada bir Javis bulutu yoktur. Bir istek yalnızca onun için seçtiğiniz model sağlayıcısına gider ve yerel bir Ollama modeliyle makinenizden asla çıkmaz.

### Sıradan bir sohbet botunun yanında Javis

| | Sıradan bir sohbet botu | **Javis OS** |
|---|---|---|
| **Beyin** | Tek bir modele kilitli, ileti başına durumsuz bir API çağrısı | **Değiştirilebilir**: Her biri tam araç setine, MCP'ye, becerilere ve oturumlara sahip 15 sağlayıcı; Ollama üzerinden kendi makinenizde çalışan modeller dahil |
| **Bellek** | Her oturumdan sonra unutur | Sizi hatırlayan ve her sohbette derinleşen **yaşayan bir İkinci Beyin** |
| **Veri** | Uydurma veya yok | Bağladığınız bağlantılardan gelen **gerçek sayılar** (satışlar, reklamlar, takvim, e-posta, mesajlaşma) |
| **İş** | Yanıtlar, sonra bekler | Size geri bildirimde bulunan **arka plan döngüleri, hatırlatıcılar ve yapay zekâ tarafından yürütülen bir görev kuyruğu** |
| **Arayüz** | Bir sohbet kutusu | Pano + bilgi grafiği + **eller serbest ses** + Telegram, Slack, WhatsApp, Zalo + bir CLI |
| **İşiniz** | Satıcının sunucularında, satıcının biçiminde kalır | **Makinenizde düz dosyalar**: geçmiş, bellek, beceriler, ajanlar ve iş akışları herhangi bir yeni modele taşınır |
| **Dağıtım** | Başka birinin bulutu | **Kendi sunucunuzda**: tek tıkla [Hostinger](https://www.hostinger.com?REFERRALCODE=JAVISOS), Docker veya herhangi bir VPS |

> 💡 **Felsefe: yetenek modelde değil, Javis'te yaşar.** Her beyin tek bir paylaşılan bağlantı merkezi (MCP Hub) aracılığıyla aynı araç kutusunu alır. Claude'dan Gemini'ye geçmek size yalnızca CLI motorlarının sahip olduğu kabuk erişimi dışında hiçbir şey kaybettirmez.

<p align="center">
<img src="../../../docs/assets/diagrams/chat-to-action.svg" width="100%" alt="Animasyonlu diyagram: Javis'e bir sohbet iletisi gelir; Javis doğrudan yanıtlamaktan bir görevi kuyruğa almaya, bir ajan, iş akışı, hatırlatıcı veya döngü oluşturmaya kadar işi bitiren en küçük aracı seçer">
</p>

---

## 🧠 15 beyin, tek araç kutusu

**Models** sayfasından beyni seçin ve istediğiniz zaman değiştirin. Javis bugün **15 sağlayıcıyı** desteklemektedir.

<p align="center">
<img src="../../../docs/assets/diagrams/swappable-brain.svg" width="100%" alt="Animasyonlu diyagram: ortada araç kutusuyla (MCP Hub, Beceriler, İkinci Beyin, Görevler, Zamanlamalar, Eklentiler) Javis çekirdeği yer alırken, beyinler sırayla takılır ve her araç yanmaya devam eder">
</p>

| Beyin | Ödeme şekli | Kabuk, web, alt ajanlar |
|---|---|---|
| **Claude Code** | Claude planınız veya bir Anthropic API anahtarı | ✅ |
| **ChatGPT** (Codex üzerinden) | ChatGPT planınız | ✅ |
| **Grok Build** | SuperGrok veya X Premium+ planınız | ✅ |
| **Antigravity CLI** | Google planınız (Antigravity IDE ile aynı ürün yelpazesi, Claude dahil) | Kabuk ✅ |
| **OpenRouter** | API anahtarı (tek anahtarın arkasında yüzlerce model) | Javis araçları üzerinden |
| **OpenAI API** · **Anthropic API** · **Google Gemini** · **Groq** · **DeepSeek** | API anahtarı | Javis araçları üzerinden |
| **Ollama Cloud** · **Bu makinede Ollama** | API anahtarı veya kendi donanımınızda ücretsiz | Javis araçları üzerinden |
| **Herhangi bir OpenAI uyumlu veya Anthropic uyumlu uç nokta** | O uç noktanın veya satıcının gerektirdiği şekilde | Javis araçları üzerinden |
| **Muse** (Meta, Muse Gateway üzerinden) | Yapıştırılmış bir çerezle bağlanan Muse hesaplarınız (resmi değil) | Javis araçları üzerinden |

Her beyin bağlı MCP sunucularınızı çağırabilir, beyni okuyup yazabilir, becerileri çalıştırabilir, Kanban işlerini kuyruğa alabilir ve ajanlar, iş akışları, döngüler ve hatırlatıcılar oluşturabilir. CLI motorları ek olarak **kabuk komutları** çalıştırır, **web'i getirip arar** ve **paralel alt ajanlar başlatır**.

> [!WARNING]
> **Bir aboneliğin arka plan işi yürütmesine izin vermeden önce bir not.** Anthropic, Claude Pro/Ultra planlarını Claude Code'un **olağan kişisel kullanımı** ile sınırlandırır. Sürekli arka plan yürütme (döngüler, hatırlatıcılar, Kanban işleri, sohbet botları), bir VPS üzerinde çalıştırma veya birden fazla kişinin tek bir hesabı paylaşması bu kapsamın dışındadır; bu nedenle Javis'te şu ana kadar bildirilmiş bir vaka olmasa da hesabın **kilitlenmesi** riski vardır. Başınıza gelirse lütfen [Issues](https://github.com/blogminhquy/javis-os/issues/new/choose) üzerinden geliştiriciye bildirin. Javis giriş token'ınızı asla okumaz: gerçek `claude` ikili dosyasını çalıştırır, ancak bu 7/24 arka plan kullanımını meşru kılmaz. Güvende kalmak için Models sayfasında Claude Code'u bir **API anahtarı** üzerinde çalışacak şekilde ayarlayın veya **arka plan işi modelini** başka bir sağlayıcıya yönlendirin. Aynı uyarı xAI planı için de geçerlidir. Bkz. `server/claude_auth.py`.

---

## ✨ Özellikler

<p align="center">
<img src="../../../docs/assets/diagrams/second-brain-grows.svg" width="100%" alt="Animasyonlu bilgi grafiği: İkinci Beyin bir avuç nottan binden fazla nota büyüdükçe notlar ve bağlantılar tek tek belirir">
</p>

<table>
<tr>
<td width="50%" valign="top">

### 🗣️ Onunla konuşun
- **Eller serbest ses**: konuşun, Javis dinler ve sesli yanıt verir (varsayılan olarak ücretsiz Edge TTS veya OpenAI ve ElevenLabs).
- Kaydedebileceğiniz, yeniden açabileceğiniz ve tam metin arayabileceğiniz **sohbet oturumları**. Uzun oturumlar kesilmek yerine özetlere sıkıştırılır.
- **Telegram, Slack, WhatsApp, Zalo, bir CLI ve bir web panosu**, hepsi aynı Javis ile konuşur ([Slack ve WhatsApp kurulumu](../../../docs/en/29-slack-whatsapp.md)).
- **Herhangi bir dil**: Javis yazdığınız dilde yanıt verir. Arayüz İngilizce ve Vietnamca olarak gelir.

### 🧠 Her şeyi hatırlayın
- **İkinci Beyin**: uzun süreli bellek, bir Wiki ve ham Kaynaklar (Sources) içeren bir markdown kasası (Obsidian uyumlu).
- Çevrimdışı çalışan hafif bir tuval üzerinde `[[wikilink]]` ile birleştirilmiş notlarınızın **bilgi grafiği**.
- **Kendi kendine öğrenme**: her sohbetten sonra Javis anıları, wiki bilgisini ve becerileri damıtır. Her öğrenme adımı bir git commit'idir, bu nedenle **tek dokunuşla geri alınabilir**.
- **GitHub'a yedekleme**: dizüstü bilgisayarınız ve VPS'iniz arasında paylaşılan özel bir depoya her beynin çift yönlü eşitlenmesi.

</td>
<td width="50%" valign="top">

### ⚙️ Siz uyurken çalışın
- **Görevler (Kanban)**: düz sözcüklerle bir hedef verin. Yapay zekâ şartnameyi yazar, bir çalışan seçer, arka planda çalıştırır ve yalnızca istisnalarda sizi çağırır.
- **Döngüler ve hatırlatıcılar**: bir aralıkta, saat zamanında veya cron ifadesinde çalışan ve her biri kendi işini kontrol eden arka plan işleri.
- **İş Arkadaşları** (Partners sayfası): her yapay zekâ iş arkadaşına bir rol, kendi modeli, istemi ve becerileri verin ve siz olmadan çalışmaya devam etmesi için **Auto** seçeneğini açın.
- **Ekipler**: birden fazla iş arkadaşını tek bir ekip sohbetine koyun. Bir lider işi dağıtır, üyeler birbirine yanıt verir ve tüm bir ekibi tek bir dosya olarak paylaşabilirsiniz.
- **Ajanlar ve iş akışları**: doğrulamalı çok adımlı iş akışlarına zincirlenmiş, kendi belleğine sahip uzman asistanlar.
- **Çok kanallı sohbet botları**: devralabileceğiniz tek bir paylaşılan gelen kutusuyla WhatsApp, Messenger, Instagram, Telegram, Slack, Lark, Threads, WeChat, Zalo ve Zalo OA üzerinde müşterilerinizin karşısına bir iş arkadaşı koyun.

### 🔌 Her şeyi bağlayın
- Hizmet başına birden fazla hesap ve Javis'in **kesin olarak uyguladığı** üç izin düzeyiyle **MCP bağlantı deposu**.
- **Beceriler ve eklentiler**: her motor için bilgi birikimi (beceri) veya yerel bir Python aracı (eklenti) eklemek üzere bir klasöre bırakın.
- Zaten oturum açmış olduğunuz ChatGPT planında **görsel üretimi**.
- **Kullanım takibi**: yazdıklarınız ile kendi kendine çalışanlar arasında ayrılmış olarak günlük, sağlayıcı başına token'lar ve maliyet.

</td>
</tr>
</table>

<p align="center">
<img src="../../../docs/assets/diagrams/background-work.svg" width="100%" alt="Gece animasyonlu Kanban panosu: görevler kendi kendine Kuyrukta'dan Çalışıyor'a, İnceleme'ye ve Tamamlandı'ya geçer ve sabah Telegram'a bir rapor düşer">
</p>

<div align="center">
<img src="../../../docs/assets/screenshots/tasks.jpg" alt="Görevler sayfası: dağıtıcı durumu, çalışan sayıları, dağıtıcı modu ve görev kuyruğu" width="49%">
<img src="../../../docs/assets/screenshots/skills.jpg" alt="Beceriler sayfası: konuya göre gruplanmış beceriler, her biri bir anahtar, açıklama ve klasörüyle" width="49%">
</div>

---

## 🏗️ Nasıl çalışır?

```mermaid
flowchart LR
    subgraph You
        W[Web panosu<br>ses + grafik]
        T[Telegram]
        C[Javis CLI]
        Z[Zalo / bot kanalları]
    end
    subgraph Javis["Javis OS (FastAPI, kendi sunucunuzda)"]
        R[Motor yönlendirici]
        H[MCP Hub<br>paylaşılan araç kutusu]
        B[(İkinci Beyin<br>Bellek + Wiki + Kaynaklar)]
        Q[Arka plan işi<br>Görevler, döngüler, hatırlatıcılar]
    end
    subgraph Brains
        S[Abonelik CLI'ları<br>Claude Code, Codex, Grok, Antigravity]
        A[API motorları<br>OpenRouter, OpenAI, Anthropic, Gemini, Groq, DeepSeek, Ollama]
    end
    W & T & C & Z --> R
    R --> S & A
    S & A --> H
    H --> B
    H --> M[MCP sunucularınız<br>satış, reklamlar, takvim, e-posta...]
    Q --> R
```

- **Arka uç:** `server/` içinde Python FastAPI: motorlar (`claude_sdk_engine.py`, `claude_cli.py`, `antigravity_cli.py`, `engine.py`, `aux_engine.py`), araçlar (`mcp_hub.py`, `mcp_store.py`, `plugins_host.py`), arka plan işi (`tasks.py`, `self_improve.py`, `reminders.py`, `learn.py`), dil ve yerel ayar (`lang.py`, `lang_registry.py`, `localefmt.py`).
- **Ön yüz:** `dashboard/` içinde düz HTML/CSS/JS. Çatı yok ve derleme adımı yok, bu nedenle küçük bir VPS'te hafif kalır. Arayüz dizeleri `dashboard/i18n/` içindedir.
- **İkinci Beyin:** `brains/<brain name>/` içinde bir markdown kasası.

---

## 🚀 Kurulum

> [!IMPORTANT]
> Javis, makinede **tam haklara** sahip bir yapay zekâ beyni çalıştırır. Herkese açık çalıştığında (Docker, VPS, Hostinger), Javis **otomatik olarak oturum açmayı zorunlu kılar**: uygulamayı açmak bir hesap oluşturma veya oturum açma ekranı gösterir ve parola olmadan kimse onu yönetemez.

> 💻 **Kendi Windows veya Mac bilgisayarınızda mı?** Javis herhangi bir uygulama gibi kurulur: eksik olanları (Git, Python, Node, yapay zekâ beyinleri) kontrol eder, kurar ve tıklanacak bir JAVIS OS simgesi bırakır.
>
> - **Windows 10/11:** [JavisOS-Setup.exe](https://github.com/blogminhquy/javis-os/releases/download/desktop/JavisOS-Setup.exe) dosyasını indirin ve açın.
> - **macOS 11+:** **Terminal**'i açın (Launchpad, Terminal yazın), bu satırı yapıştırın ve Enter'a basın. Bu şekilde kurulduğunda macOS hiçbir uyarı göstermez:
>   ```
>   curl -fsSL https://raw.githubusercontent.com/blogminhquy/javis-os/main/packaging/macos/get-javis.sh | bash
>   ```
>   Bir dosya mı tercih ediyorsunuz? [JavisOS-macOS.dmg](https://github.com/blogminhquy/javis-os/releases/download/desktop/JavisOS-macOS.dmg) aynı uygulamayı kurar. Henüz bir Apple Geliştirici Kimliği ile imzalanmamıştır, bu nedenle macOS **Sistem Ayarları → Gizlilik ve Güvenlik → Yine de Aç** altından izin verene kadar ilk açılışı engeller.
>
> Adımlar: [QUICKSTART.en.md](../../../QUICKSTART.en.md).

<details open>
<summary><b>Seçenek 1: Hostinger Docker Manager (alan adı + HTTPS, tek tık)</b></summary>

> 🛒 **Henüz VPS'iniz yok mu?** [Buradan bir Hostinger VPS edinin](https://www.hostinger.com?REFERRALCODE=JAVISOS). Docker Manager yerleşik olarak gelir, böylece Javis tek tıkla kurulur. Hazır olduğunda aşağıdaki adımlara geri dönün.

Hostinger VPS → **Docker Manager → Compose → URL** → Hostinger dosyasını yapıştırın ve **Deploy** düğmesine basın:

```
https://raw.githubusercontent.com/blogminhquy/javis-os/main/docker-compose.hostinger.yml
```

**Environment** kutusu yalnızca üç alan gerektirir: `DOMAIN_NAME`, `JAVIS_ADMIN_USER`, `JAVIS_ADMIN_PASSWORD`, ayrıca isteğe bağlı bir `JAVIS_AUTO_UPDATE` (`true` olarak ayarlayın, Javis kendini günlük olarak güncellesin).

Hostinger'ın Traefik'inin HTTPS vermesi için `DOMAIN_NAME` değerini ayarlayın:
- **Ücretsiz bağlantı** (alan adı satın almadan): `DOMAIN_NAME=javis.<vps-hostname>.hstgr.cloud` (hPanel → VPS altındaki ana makine adı, ör. `javis.srv1562015.hstgr.cloud`).
- **Kendi alan adınız:** `DOMAIN_NAME=example.com` ve VPS IP'sine bir A kaydı yönlendirin.

Sertifika için 1-3 dakika bekleyin, ardından `https://<DOMAIN_NAME>` adresini açın. VPS'te Traefik yok mu (düz bir Ubuntu 26 imajı)? Aynı bağlantıyı kullanın: paketlenmiş `javis-gateway` (Caddy), 80/443 portları boş olduğunda sertifikayı kendi kendine verir.

**Tek seferlik üç adım:**
1. **GHCR imajını Public yapın:** GitHub → depo → **Packages** → `javis-os` → *Package settings* → Visibility = **Public**.
2. **Yönetici hesabını oluşturun:** `JAVIS_ADMIN_USER` + `JAVIS_ADMIN_PASSWORD` alanlarını doldurun (önerilir) veya dağıtımdan hemen sonra uygulamayı açıp kendiniz belirleyin. Henüz yönetici yokken bağlantıyı ilk açan kişi oluşturabilir. Ardından **2FA'yı açın** ([Güvenlik ve hesaplar](../../../docs/en/14-security-and-accounts.md)).
3. **Models** sayfasından **bir beyne oturum açın**.

Ayrıntılar ve sorun giderme: [DEPLOY.en.md](../../../DEPLOY.en.md).

</details>

<details>
<summary><b>Seçenek 2: Herhangi bir VPS üzerinde Docker (klonlama gerekmez)</b></summary>

> 🛒 **Bir VPS'e mi ihtiyacınız var?** Bir [Hostinger VPS](https://www.hostinger.com?REFERRALCODE=JAVISOS) bu seçeneği de çalıştırır.

```bash
# Docker gerekir (yok mu?  curl -fsSL https://get.docker.com | sh)
mkdir javis && cd javis
curl -fsSLO https://raw.githubusercontent.com/blogminhquy/javis-os/main/docker-compose.yml

docker compose run --rm javis claude auth login --claudeai   # Claude'a bir kez giriş yapın (isteğe bağlı)
docker compose up -d                                          # imajı çekin ve çalıştırın
```

`http://<vps-ip>:7777` adresini açın ve hemen yönetici kullanıcı adını ve parolasını (en az 8 karakter) belirleyin veya ortamda `JAVIS_ADMIN_USER` + `JAVIS_ADMIN_PASSWORD` değerlerini önceden ayarlayın. Ardından 2FA'yı açın.

Alan adı olmadan uzaktan erişim: `docker compose --profile tunnel up -d`, ardından `docker compose logs tunnel | grep trycloudflare` bir HTTPS bağlantısı yazdırır.

</details>

<details>
<summary><b>Seçenek 3: Linux veya macOS, Docker yok</b></summary>

```bash
git clone https://github.com/blogminhquy/javis-os.git javis && cd javis
chmod +x install.sh && ./install.sh
```

Betik Python'ı, Node'u ve CLI beyinlerini kurar, bir venv oluşturur, açılışta başlayan bir servis kaydeder ve adresi yazdırır.

🍎 **macOS, bir uygulama gibi açın:** `JAVIS OS.app` (veya `Start JAVIS OS.command`) dosyasına çift tıklayın. 0.306.0 sürümünden beri `./install.sh` Javis'in oturum açmada başlamasını ve panoyu açmasını sağlar (kapatmak için: `./bin/javis-autostart.sh uninstall`). Ayrıntılar: [bin/README.md](../../../bin/README.md).

</details>

<details>
<summary><b>Seçenek 4: Windows (kişisel makine)</b></summary>

```powershell
git clone https://github.com/blogminhquy/javis-os.git javis; cd javis
powershell -ExecutionPolicy Bypass -File install.ps1
```

`install.ps1` her şeyi tek seferde yapar: Python, venv ve kütüphaneler, dört abonelik CLI beyni (`claude`, `codex`, `agy`, `grok`), `.env`, 7777 portunu boşaltma ve sunucuyu başlatma. Hangi beyinlerin hazır olduğunu gösteren bir tablo ile biter. `winget` yoksa, önce Python 3.12'yi ("Add python.exe to PATH" kutusunu işaretleyin) ve Node.js LTS'yi elle kurun, ardından yeniden çalıştırın.

```
Görünür bir pencereyle çalıştır (canlı günlük):  setup.bat
Ondan sonra sessizce çalıştır:                 start-javis.vbs   (günlük: server\javis.log)
Durdur:                                        stop-javis.bat
Pano:                                          http://localhost:7777
```

🪟 **Bir uygulama gibi açın:** ilk çalıştırmadan sonra **`JAVIS OS.bat`** dosyasına çift tıklayın. Sunucu arka planda başlar ve pano görev çubuğunda kendi girişiyle **kendi penceresinde** açılır. 0.306.0 sürümünden beri kurucu Javis'in oturum açmada başlamasını ve panoyu açmasını sağlar (kapatmak için: `javis-autostart.bat uninstall` veya Ayarlar'daki düğme).

</details>

<details>
<summary><b>Tek bir VPS üzerinde birden fazla Javis örneği</b></summary>

Beyinler, ayarlar ve hesaplar örnek başına tamamen ayrı kalır. Aralarında yalnızca üç değer farklılık gösterir: `JAVIS_NAME`, `JAVIS_HOST_PORT`, `DOMAIN_NAME`.

- **Hostinger:** `docker-compose.hostinger.yml` dosyasını ikinci bir yığın olarak yeniden dağıtın ve bu üç alanı doldurun.
- **Kendi yönettiğiniz VPS:** paylaşılan vekil sunucu `docker-compose.proxy.yml` dosyasını tüm makine için bir kez çalıştırın, ardından her örneğe `docker-compose.multi.yml` ile kendi klasörünü verin. Vekil sunucu yeni örnekleri keşfeder ve SSL'i kendi kendine ister.
- **Yerel:** `JAVIS_NAME=javis-shop JAVIS_PORT=7778 ./install.sh`.

Adım adım: [DEPLOY.en.md](../../../DEPLOY.en.md).

</details>

### 🎬 İlk çalıştırma

Javis'i açın; kurulum sihirbazı tarayıcınızın dilinde size rehberlik edecektir:

1. **Yönetici hesabı**: yabancıları dışarıda tutmak için herkese açık çalıştırıldığında gereklidir.
2. **Bir beyin seçin**: bir abonelikle bir kez oturum açın veya bir API anahtarı yapıştırın. Claude Code kartında oturum açılmış planınız ile bir Anthropic API anahtarı arasında **"Runs on"** anahtarı bulunur.
3. **Bir model seçin**: daha sonra sağlayıcı değiştirmek hiçbir özelliği kaybettirmez (yalnızca CLI motorlarının sahip olduğu kabuk komutları hariç).
4. **Bağlantıları bağlayın** (isteğe bağlı): **Connections** bölümünü açın, bir servis seçin ve bir anahtar yapıştırın veya QR kodu tarayın. Javis ardından ondan gelen gerçek sayılarla rapor verir.

---

## 📖 Javis'i Kullanma

Sol şerit sayfaları **5 grupta** toplar. Her sayfanın [docs/en/](../../../docs/en/README.md) içinde bir kılavuzu vardır.

| Grup | Sayfalar | Kılavuzlar |
|---|---|---|
| **Brain** | Graph, Chat, Files, Self-learning | [Sohbet ve ses](../../../docs/en/02-chat-and-voice.md) · [Bilgi grafiği](../../../docs/en/03-knowledge-graph.md) · [Oturumlar](../../../docs/en/04-sessions.md) · [Dosya yöneticisi](../../../docs/en/05-file-manager.md) · [Kendi kendine öğrenme](../../../docs/en/22-self-learning.md) |
| **Capabilities** | Partners (ajanlar ve iş akışları), Chatbot, Skills, Plugins, Terminal | [Ajanlar ve iş akışları](../../../docs/en/07-agents-and-workflows.md) · [Sohbet botları](../../../docs/en/25-chatbots.md) · [Müşteri sohbetleri](../../../docs/en/28-customer-conversations.md) · [Beceriler](../../../docs/en/06-skills.md) · [Eklentiler](../../../docs/en/20-plugins.md) · [Terminal](../../../docs/en/27-code-terminal.md) |
| **Work** | Tasks, Scheduled | [Görevler (Kanban)](../../../docs/en/21-kanban-work.md) · [Yinelenen işler ve hatırlatıcılar](../../../docs/en/08-recurring-jobs.md) |
| **Connections** | Connections, Javis Store, Channels, Models | [Bağlantılar ve iş verileri](../../../docs/en/09-connections-and-business-data.md) · [Telegram](../../../docs/en/11-telegram.md) · [Zalo](../../../docs/en/12-zalo-agent-mcp.md) · [Modeller ve motorlar](../../../docs/en/10-models-and-engines.md) |
| **System** | Settings, Share links, Account | [Başlarken](../../../docs/en/01-getting-started.md) · [Güvenlik ve hesaplar](../../../docs/en/14-security-and-accounts.md) · [Kullanım ve maliyet](../../../docs/en/23-usage-and-cost.md) · [Javis CLI](../../../docs/en/24-cli.md) |

Daha fazlası: [İkinci Beyin: bellek, Wiki ve INGEST](../../../docs/en/13-second-brain.md) · [GitHub yedekleme](../../../docs/en/18-github-backup.md) · [Notlarda görevler ve Dataview](../../../docs/en/19-tasks-and-dataview.md) · [Markalama ve özel alan adları](../../../docs/en/15-branding-and-domains.md) · [Sorun giderme](../../../docs/en/17-troubleshooting.md)

### Denenecek birkaç şey

- **Sayıları sorun:** *"Bugünkü gelir dünle karşılaştırıldığında nasıl?"* Javis doğru bağlantıyı çağırır ve gerçek rakamlarla birlikte öneriler sunar.
- **Bilgiyi özümseyin:** bir dosya veya not bırakın. Javis özetler, içgörü çıkarır, Wiki'ye yazar ve görevler önerir.
- **Arka plan işini devredin:** **Tasks** → **+ Assign goal** → *"bu haftanın satışlarını özetle, yavaş giden stokları bul, bunu öne çıkarmak için üç başlık taslağı hazırla"*. Yapay zekâ şartnameyi yazar, çalıştırır ve geri bildirir.
- **Bir şey zamanlayın:** sohbette veya **Scheduled** sayfasında *"her hafta içi saat 8:30'da reklam bütçesini kontrol etmemi hatırlat"*.
- **Sesinizi kullanın:** mikrofona basın (veya eller serbest modunu açın), konuşun ve Javis sesli yanıt versin.

<div align="center">
<img src="../../../docs/assets/screenshots/mobile.jpg" alt="Telefonda Javis OS: üstte bilgi grafiği, altta sohbet ve en altta sohbet çubuğu" width="300">
<br><sub>Telefonunuzda da çalışır: ana ekrana ekleyin, bir uygulama gibi açılsın.</sub>
</div>

---

## ⚙️ Yapılandırma (`.env`)

Her satır boş kalabilir ve Javis yine de çalışır. `env.example` → `.env` kopyalayın ve ihtiyacınız olanı ekleyin. Değişken başına açıklamalı tam liste [docs/en/16-env-configuration.md](../../../docs/en/16-env-configuration.md) dosyasındadır.

| Değişken | Anlamı | Varsayılan |
|---|---|---|
| `JAVIS_HOST` | Dinleme adresi. `127.0.0.1` = yalnızca bu makine, `0.0.0.0` = herkese açık | `127.0.0.1` |
| `JAVIS_PORT` | Port | `7777` |
| `JAVIS_REQUIRE_LOGIN` | Oturum açmayı zorunlu kılmak veya kapatmak için `1`/`0` (varsayılan: herkese açık bağlandığında açık) | *(otomatik)* |
| `JAVIS_ADMIN_USER` / `JAVIS_ADMIN_PASSWORD` | Dağıtım sırasında yöneticiyi oluştur | - |
| `JAVIS_ALLOWED_HOSTS` | İzin listesinde ekstra ana makine adları (CSRF ve DNS-rebinding koruması) | localhost + alan adınız |
| `JAVIS_STATE_DIR` | Ayarların, oturumların ve şifreleme anahtarının bulunduğu yer | `server/` (Docker: `/data/state`) |
| `BRAINS_DIR` | Her beyni tutan üst klasör | `brains/` (Docker: `/brains`) |
| `JAVIS_ENABLE_USER_PLUGINS` | `false` kendi eklentilerinizi kapatır (sunucu içinde gerçek Python çalıştırırlar) | *(açık)* |
| `TTS_VOICE` / `TTS_RATE` | Edge TTS için ses ve hız | `en-US-EmmaMultilingualNeural` / `+5%` |

---

## 🔐 Güvenlik

- Beyin makinede tam haklarla çalıştığı için, herhangi bir özellik çalışmadan önce herkese açık bir sunucuda **oturum açma zorunludur**.
- **2FA (TOTP)**, oturum açma hız sınırlaması, en az 8 karakterli parolalar, HTTPS altında `Secure` çerezler, 30 gün sonra süresi dolan oturumlar.
- **CSRF ve DNS-rebinding koruması**: bilinmeyen bir kaynaktan gelen her yazma isteği reddedilir.
- **Sırlar** `settings.json` içinde makineye özel bir anahtarla **şifrelenir** (API anahtarları, OAuth token'ları, bot token'ları).
- **Kendi eklentileriniz varsayılan olarak yüklenir ancak siz uygulamada etkinleştirene kadar her biri kapalı kalır**; hepsini kapatmak için `JAVIS_ENABLE_USER_PLUGINS=false` ayarlayın.
- **Bağlantı izinleri** model tarafından değil merkez tarafından **uygulanır**: salt okunur bir hesap gönderim, ödeme veya yayımlama için kullanılamaz.

Bir güvenlik açığı mı buldunuz? Lütfen herkese açık bir konu açmak yerine [SECURITY.md](../../../SECURITY.md) dosyasını izleyin.

[Kod imzalama politikası](../../../docs/code-signing-policy.md) · [Gizlilik politikası](../../../PRIVACY.md)

---

## 🔄 Güncelleme

Uygulamada: yeni derleme bozulursa bir ilerleme çubuğu ve geri alma düğmesiyle **Settings → Updates → Update now**. Bir VPS üzerinde: `cd javis && ./update.sh` (yeni imajı çeker ve yeniden başlatır; hacimlerdeki verileriniz korunur).

---

## 🩺 Sorun Giderme

| Belirti | Ne yapmalı |
|---|---|
| Models sayfası bir CLI'ın kurulu olmadığını söylüyor ama kurulu | **Javis'i yeniden başlatın**: çalışan süreç başlatıldığı zamanki PATH değerini korur. |
| 7777 portu dolu ve yeni derleme başlamıyor | Önce eski süreci durdurun (`stop-javis.bat` veya PID'yi sonlandırın), ardından yeniden başlatın. |
| Hostinger imajı çekemiyor | GHCR paketini **Public** olarak ayarlayın ve GitHub Action derlemesinin bitmesini bekleyin. |
| Bir beyin oturum açılmadığını söylüyor | **Models** → o sağlayıcının kartı → oturum açın. |

Daha fazlası [docs/en/17-troubleshooting.md](../../../docs/en/17-troubleshooting.md) dosyasında.

---

## 📂 Depo Düzeni

```
javis-os/
├── server/          # FastAPI arka ucu: motorlar, bağlantılar, arka plan işi, kanallar, bellek
├── dashboard/       # Ön yüz (düz JS, derleme adımı yok)
│   └── i18n/        # Arayüz dizeleri, dil başına bir JSON dosyası
├── brains/          # Her İkinci Beyin (varsayılan: brains/Brain Default)
├── system/          # Uygulamayla birlikte gelir: paketlenmiş eklentiler, sistem becerileri, bağlantı kataloğu
├── docs/            # Kullanıcı kılavuzları (İngilizce docs/en/) ve çeviriler (docs/i18n/)
├── tests/           # Python + JS test paketi (python tests/run.py)
├── install.sh · install.ps1 · update.sh
├── Dockerfile · docker-compose*.yml
└── CLAUDE.md        # Javis'in üzerinde çalıştığı sistem istemi
```

---

## 🌍 Diller

| Ne | Bugünkü diller |
|---|---|
| **Javis'in yanıtları** | Herhangi bir dil: Claude veya ChatGPT gibi yazdığınız dilde yanıt verir. Bir kez her zaman bir dili kullanmasını söyleyin, hatırlar |
| **Pano ve sunucu iletileri** | 🇬🇧 English · 🇻🇳 Tiếng Việt, cihaz başına: siz birini seçinceye kadar her tarayıcı kendi dilini alır |
| **Bağlantı deposu, eklentiler, yeni bir beynin başlangıç dosyaları** | 🇬🇧 English · 🇻🇳 Tiếng Việt |
| **README ve hızlı başlangıç** | 🇬🇧 English · 🇻🇳 Tiếng Việt · 🇨🇳 简体中文 · 🇪🇸 Español · 🇯🇵 日本語 · 🇮🇳 हिन्दी · 🇧🇷 Português · 🇰🇷 한국어 · 🇷🇺 Русский · 🇩🇪 Deutsch · 🇫🇷 Français · 🇮🇩 Bahasa Indonesia · 🇹🇷 Türkçe |
| **Tam dokümantasyon** | 🇬🇧 English · 🇻🇳 Tiếng Việt |

Bir dil eklemek bir kod değişikliği değil, bir veri değişikliğidir: `server/lang_registry.py` içinde bir girdi, ayrıca bir `dashboard/i18n/<code>.json` ve isteğe bağlı olarak `system/mcp-catalog.<code>.json`. Henüz çevrilmemiş her şey İngilizce görünür. Yardım etmek isterseniz bkz. [CONTRIBUTING.md](../../../CONTRIBUTING.md#translations).

---

## 🤝 Katkıda Bulunma

Hata bildirimleri, fikirler, çeviriler ve pull request'lerin tümü İngilizce veya Vietnamca olarak memnuniyetle karşılanır.

| Buradan başlayın | Size ne sağlar |
|---|---|
| [CONTRIBUTING.md](../../../CONTRIBUTING.md) | Kurulum, testleri çalıştırma (`python tests/run.py`), kod kuralları |
| [ARCHITECTURE.md](../../../ARCHITECTURE.md) | Parçaların nasıl bir araya geldiği ve sunucu modüllerinin haritası |
| [docs/dev/GLOSSARY.md](../../../docs/dev/GLOSSARY.md) | Kod tabanı Vietnamca yazılmıştır: `nhac_hen` (hatırlatıcı) gibi adları çözer |
| [docs/dev/adding-a-language.md](../../../docs/dev/adding-a-language.md) | Adım adım Javis'i kendi dilinize çevirme |
| [Issue templates](https://github.com/blogminhquy/javis-os/issues/new/choose) | Hata bildirimi, özellik isteği, çeviri teklifi |

Lütfen [Davranış Kurallarına](../../../CODE_OF_CONDUCT.md) uyun ve güvenlik sorunlarını [SECURITY.md](../../../SECURITY.md) dosyasında açıklandığı şekilde gizli olarak bildirin.

Javis işinize yarıyorsa depoya verilen bir ⭐ başkalarının da onu bulmasına yardımcı olur.

[![Star History Chart](https://api.star-history.com/svg?repos=blogminhquy/javis-os&type=Date)](https://star-history.com/#blogminhquy/javis-os&Date)

---

## 🙏 Teşekkürler

- **Beyinler:** [Claude Code](https://claude.com/claude-code) ve [Claude Agent SDK](https://docs.claude.com/en/api/agent-sdk/overview) (Anthropic), [Codex CLI](https://developers.openai.com/codex/cli) (OpenAI), [Grok Build](https://x.ai) (xAI), [Antigravity](https://antigravity.google) (Google), ayrıca [OpenRouter](https://openrouter.ai), OpenAI, [Google Gemini](https://ai.google.dev), Anthropic, [Groq](https://groq.com) ve [Ollama](https://ollama.com) API'ları.
- **Araç standardı:** [Model Context Protocol](https://modelcontextprotocol.io). Tüm Javis bağlantı deposu bunun üzerinde çalışır.
- İkinci Beyin ve dijital Bullet Journal kalıpları.

## 📄 Lisans

**MIT Lisansı** altında açık kaynaklıdır: yalnızca telif hakkı bildirimini koruyarak özgürce kullanın, değiştirin ve dağıtın. Bkz. [LICENSE](../../../LICENSE).

---

<div align="center">

## ☕ Javis OS'u Destekleyin

Javis OS ücretsiz ve açık kaynaklıdır ve kodu yazan ile test sunucularının ücretini ödeyen hâlâ tek bir kişidir. Javis işinize veya hayatınıza yardımcı oluyorsa, küçük bir bağış hata düzeltmeleri ve yeni özellikler için daha fazla zaman kazandırır.

- 🌍 **PayPal**: [paypal.me/quy01](https://paypal.me/quy01)
- 🏦 **MB Bank** (Vietnam): `6636966369`
- 📱 **MoMo wallet** (Vietnam): `0372752740`

Bağış yapamıyor musunuz? Javis'i kullanmak, geri bildirim göndermek veya bir pull request açmak da destek sayılır.

<div align="center">
<br>
<a href="https://nguyenminhquy.com"><img src="../../assets/author.webp" width="96" height="96" alt="Minh Quý"></a><br>
<b><a href="https://javisos.com">javisos.com</a></b><br>
Vietnam'da ☕ ile <b><a href="https://nguyenminhquy.com">Minh Quý</a></b> tarafından yapıldı
</div>
