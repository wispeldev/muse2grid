<div align="center">

<img src="docs/muse2grid-logo.jpg" alt="Muse2Grid Logo" width="112" />

<h1>Muse2Grid</h1>

<p><strong><a href="https://muse.ai/">muse.ai</a> için Çift Yönlü Çoklu Hesap MCP Sunucusu, OpenAI Uyumlu Yerel API ve Uzak PC Bridge</strong></p>

<p>
  <strong>Giden Yön:</strong> Antigravity, Cursor veya Claude Code'daki ağır kod, araştırma, görsel düzenleme, video ve dosya işlerini aynı anda <strong>6 paralel Muse işçisine</strong> devret.<br />
  <strong>Gelen Yön:</strong> Web veya mobil <code>muse.ai</code> oturumunu tek tık Cloudflare Quick Tunnel, klasör koruması ve PIN'li canlı onay ile kendi bilgisayarına bağla.
</p>

<p>
  🌐 <a href="README.md">English</a> · <strong>Türkçe</strong> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a> · <a href="README.ko.md">한국어</a> · <a href="README.es.md">Español</a>
</p>

<p>
  <a href="https://github.com/wispeldev/muse2grid/releases/latest">Son Sürüm</a> ·
  <a href="#hızlı-kurulum">Hızlı Başlangıç</a> ·
  <a href="#pc-bridge--çift-yönlü-uzak-muse-bağlayıcısı">PC Bridge</a> ·
  <a href="#sss">SSS</a> ·
  <a href="CHANGELOG.md">Değişiklik Geçmişi</a>
</p>

<p>
  <a href="https://github.com/wispeldev/muse2grid/releases"><img src="https://img.shields.io/github/v/release/wispeldev/muse2grid?style=flat-square&color=6366f1" alt="Son Sürüm" /></a>
  <a href="https://github.com/wispeldev/muse2grid/stargazers"><img src="https://img.shields.io/github/stars/wispeldev/muse2grid?style=flat-square&color=f59e0b" alt="GitHub Yıldızları" /></a>
  <a href="https://github.com/wispeldev/muse2grid/releases"><img src="https://img.shields.io/github/downloads/wispeldev/muse2grid/total?style=flat-square&color=10b981" alt="Toplam İndirme" /></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" /></a>
  <a href="tray_rs/"><img src="https://img.shields.io/badge/Rust-Tray%20App-dea584?style=flat-square&logo=rust&logoColor=black" alt="Rust Tepsi Uygulaması" /></a>
  <a href="https://modelcontextprotocol.io/"><img src="https://img.shields.io/badge/MCP-6x%20Parallel-10b981?style=flat-square" alt="MCP 6x Paralel" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-f59e0b?style=flat-square" alt="MIT Lisansı" /></a>
</p>

</div>

![Muse2Grid Banner](docs/muse2grid-banner.jpg)

## Güvenlik ve Gizlilik Sınırları

- **%100 Yerel / Sıfır Aracı Sunucu:** Tamamen kendi bilgisayarında (`127.0.0.1:18610`) kendi Muse hesaplarınla çalışır — üçüncü parti SaaS sunucusu, telemetri veya oturum aktarımı yoktur.
- **Katı Gizli Dosya ve Klasör Koruması (Sandbox):** PC Bridge yalnızca açıkça izin verdiğin klasörlere (`allowed_dirs`) erişir; üst dizin kaçışı (`../`) ve hassas dosyalar (`.env`, `accounts.json`, `pc_bridge.json`, `bridge_handoffs.json`, SSH anahtarları, `.pem`/`.key`, `*cookie*`) çekirdek seviyesinde engellenir.
- **Canlı ve Mobil PIN'li `/approval` + L1 Acil Durdurma:** Her `write_file`, `run_command` ve `dispatch_agent_task` isteği Web Panelinde veya PIN korumalı mobil `/approval` sayfasında gerçek zamanlı onay bekler; tek tık **L1 Emergency Stop** ile tüm bağlantılar anında kesilir.
- **Açık Kaynak MIT + GitHub Actions SHA-256 & VirusTotal:** `muse2grid_tray.exe` her sürümde [`tray_rs/`](tray_rs/) kaynak kodundan GitHub Actions üzerinde şeffaf biçimde derlenir; `SHA256SUMS.txt` ve VirusTotal tarama bağlantısı sürüm notlarında paylaşılır.

---

## Arayüz Önizlemesi

<table>
  <tr>
    <td align="center" width="33%">
      <a href="docs/preview-pool.png"><img src="docs/preview-pool.png" alt="Hesap Havuzu" width="100%" /></a><br />
      <sub><strong>Hesap Havuzu</strong> — Canlı oturumlar, Güvenli Kota Koruması, Soğuma ve 30/30 VIP rezervi</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-bridge.png"><img src="docs/preview-bridge.png" alt="PC Bridge" width="100%" /></a><br />
      <sub><strong>PC Bridge</strong> — Cloudflare Quick Tunnel, izole tokenlar ve canlı onay kuyruğu</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-playground.png"><img src="docs/preview-playground.png" alt="API Test Alanı" width="100%" /></a><br />
      <sub><strong>API Test Alanı</strong> — Sohbet, Görsel ve Video uç noktalarını havuzun üzerinden canlı dene</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="33%">
      <a href="docs/preview-tasks.png"><img src="docs/preview-tasks.png" alt="Kuyruk ve Görevler" width="100%" /></a><br />
      <sub><strong>Kuyruk ve Görevler</strong> — Canlı paralel kuyruk şeridi ve aranabilir görev geçmişi</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-media.png"><img src="docs/preview-media.png" alt="Medya ve Dosyalar" width="100%" /></a><br />
      <sub><strong>Medya ve Dosyalar</strong> — Kaydedilen görsel, video ve Muse çalışma dosyaları galerisi</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-approval-mobile.png"><img src="docs/preview-approval-mobile.png" alt="Mobil /approval" height="240" /></a><br />
      <sub><strong>Mobil <code>/approval</code></strong> — PIN korumalı telefon onayı ve L1 Acil Durdurma</sub>
    </td>
  </tr>
</table>

> *Yukarıdaki tüm ekran görüntüleri %100 anonimleştirilmiş demo verileriyle (`example.com` hesapları, örnek klasör yolları ve sahte tünel adresleri) alınmıştır.*

---

### Neden Muse2Grid?
- **IDE / Ajan Token Tasarrufu:** Toplu kod üretimi, araştırma, görsel/video ve belge üretimini kendi Muse hesap havuzuna devreder — çıktılar doğrudan diske yazıldığı için ana ajanın bağlamı (context) şişmez.
- **Gerçek 6x Paralellik & Güvenli Kota Koruması:** Otomatik soğuma (cooldown) rotasyonu, **%5–%100 Güvenli Kota Koruması** (varsayılan %80) ve her hesap için bağımsız **rastgele 25–30 dk** oturum koruma (keep-alive) ile 6 hesabı eşzamanlı çalıştırır.
- **Sıfır Kalabalık, Yerel Kontrol:** Obsidian temalı 6 dilli Web Paneli (**English, Türkçe, 简体中文, 日本語, 한국어 & Español**) ve ~300 KB native **Rust** Windows sistem tepsisi (kapatıldığında **0 MB Chrome RAM**).

```mermaid
flowchart LR
    A["AI Editör<br/>(Antigravity / Cursor / Claude Code)"] -->|"MCP (stdio) / OpenAI API"| B["Muse2Grid<br/>(6x Paralel Yönlendirici)"]
    B -->|"Güvenli Kota &<br/>25-30dk Keep-Alive"| C["Hesap Havuzu<br/>(Gizli Chrome CDP)"]
    C --> D["muse.ai<br/>(Sohbet · Görsel · Video · Dosya)"]
    B -->|"Doğrudan Diske Yazım +<br/>syntax_ok Özeti"| E["Proje Klasörün"]
```

---

## Bölüm 1 — MCP Sunucusu (Antigravity / Cursor / Claude Code)

Muse2Grid, **paralel çalışma ve token verimliliği** için tasarlanmış yerel bir Python MCP sunucusu (`mcp_server.py`) ile gelir: uzun kodlar ve dosyalar doğrudan diske yazılır ve otomatik doğrulanır (`syntax_ok`, `defs`, JSON/ZIP kontrolü), böylece ana ajan binlerce token yakmak yerine sadece kısa özet alır.

### MCP Araçları

| Araç | Amaç | Temel Yetenekler |
|---|---|---|
| `muse_chat` | Metin, kod, web araması, görsel analiz ve dosya üretimi | Tekli veya **6 paralel işçi** (`prompts=[...]`), akıllı `input_paths` (satır dilimi `file.py:10-50`, doğrudan görsel/PDF/kod yükleme), sıfır kopya `download_dir` + güvenli `extract_zip`, otomatik Python `compile()` / JSON doğrulamalı `save_path` |
| `muse_image` | Görsel üretme & düzenleme | 1–4 görsel veya 8 paralel prompt (`prompts=[...]`); `reference_paths` ile mevcut görseli düzenleme (arka plan silme, stil değiştirme); doğrudan `save_path` kaydı |
| `muse_video` | Sesli video üretimi | `16:9` / `9:16` asenkron video üretimi + isteğe bağlı `reference_paths`; `muse_task` ile bloklamadan takip |
| `muse_status` | Havuz & kuyruk sağlık kontrolü | Aktif/çalışabilir/soğuma/VIP sayıları, paralellik sınırı (6), haftalık kota eşiği ve son medyaları döner |
| `muse_task` | Uzun görev takibi | Devam eden sohbet/görsel/video görevlerini MCP süre sınırı içinde bekler ve tamamlanan çıktıları diske kaydeder |

### Desteklenen Dosya Yükleme & İndirme (`muse_chat`)

| Yön | Desteklenen Formatlar | Sınırlar & Notlar |
|---|---|---|
| **Yükleme (`input_paths`)** | Görseller (`.png`, `.jpg`, `.webp`, `.gif`, `.heic`, `.avif`), Belgeler (`.pdf`, `.doc`, `.docx`), Video (`.mp4`, `.mov`, `.webm`), 80+ kod/metin uzantısı | En fazla **10 dosya**, **40 MiB/dosya**, **PDF ≤ 9 sayfa**, **Video ≤ 120 sn**; satır dilimi destekli (`path/to/file.py:10-80`) |
| **İndirme (`download_dir`)** | Muse tarafından üretilen her türlü dosya (`.zip`, `.pdf`, `.docx`, `.xlsx`, `.pptx`, `.py`, `.json`, `.csv`, ses, görsel) | Doğrudan proje klasörüne taşıma + güvenli `extract_zip=true` (Zip Slip & Zip Bomb korumalı) |

### Doğrulanmış Canlı Test Sonuçları

Gerçek Windows 11 yerel makinede ölçüldü (gizli Chrome, 8 hesaplık havuz, `muse2grid v2.0.0`):

| Test Senaryosu | Araç | Sonuç | Süre | Doğrulanan Çıktı |
|---|---|---|---|---|
| **4 İşçili Paralel Batch** (kod dilimi + görsel okuma + ZIP indirme/açma + 159 satır Python modülü) | `muse_chat` (`max_parallel=4`) | **4 / 4 PASS** | **1 dk 35 sn** | `calc.py` (`fib(10)=55`), `meta.json`, `rate_limiter.py` (`syntax_ok: true`, self-test `EXIT=0`) |
| **Canlı Web Araması** (güncel Rust & Python sürümleri ve kaynakları) | `muse_chat` | **PASS** | **39 sn** | Güncel sürümler + resmi sürüm bağlantıları |
| **Görsel Okuma (Vision)** (`input_paths`) | `muse_chat` | **PASS** | **35 sn** | Simge, renkler ve metni birebir okudu |
| **Metinden Görsel Üretimi** (1600×1600 PNG) | `muse_image` | **PASS** | **42 sn** | 1600×1600 PNG (1.1 MB) diske kaydedildi |
| **Referans Görsel Düzenleme** (soğuk sekmede arka plan silme) | `muse_image` (`reference_paths`) | **PASS** | **46 sn** | Temiz 1600×1600 izole PNG (112 KB) |
| **Sistem Tüketimi** (Rust Sistem Tepsisi bekleme / kapalı) | `muse2grid_tray.exe` | **PASS** | Anında | ~300 KB ikili dosya, ~12 MB tepsi RAM, kapalıyken **0 MB Chrome RAM** |

### MCP'yi Editörüne Bağla

[mcp_config.example.json](mcp_config.example.json) dosyasını editörünün `mcp_config.json` dosyasına kopyala:

```json
{
  "mcpServers": {
    "muse": {
      "command": "/path/to/muse2grid/.venv/bin/python",
      "args": ["-u", "/path/to/muse2grid/mcp_server.py"],
      "env": {
        "MUSE2API_URL": "http://127.0.0.1:18610",
        "MUSE2API_HOME": "/path/to/muse2grid",
        "PYTHONUTF8": "1",
        "PYTHONUNBUFFERED": "1",
        "NO_PROXY": "127.0.0.1,localhost,::1"
      }
    }
  }
}
```
*(Windows'ta `C:\\YOL\\muse2grid\\.venv\\Scripts\\python.exe` kullan.)*

**Örnek doğal dil komutları** *(MCP bağlandıktan sonra ajanın tüm araç şemalarını otomatik bilir — teknik parametre yazmana gerek yoktur)*:
- *"Muse2Grid MCP kullanarak 16:9 boyutunda 4 minimalist ürün görseli üret ve `assets/` klasörüne kaydet."*
- *"Muse2Grid MCP ile parser, validator ve birim testlerini paralel olarak doğrudan diske yaz."*
- *"Muse2Grid MCP ile `logo.png` görselinin arka planını sil ve `logo_clean.png` olarak kaydet."*

---

## PC Bridge — Çift Yönlü Uzak Muse Bağlayıcısı

Muse2Grid artık **çift yönlü** çalışır:
- **Giden Yön (Yerel Ajanlar → Muse Havuzu):** Antigravity, Cursor veya Claude Code'daki ağır işleri 6 paralel Muse işçisine devreder.
- **Gelen Yön (Uzak / Mobil Muse → Yerel PC):** Web veya telefondaki `muse.ai` oturumunu Streamable HTTP MCP uç noktası (`/mcp/bridge`, izole `m2g_br_...` Bearer token) üzerinden kendi bilgisayarına bağlar — masandan uzaktayken bile dosya okuyabilir, değişiklik önerebilir, komut çalıştırabilir veya yerel ajanına görev gönderebilirsin.

### Güvenlik & İş Akışı Özellikleri
- **Tek Tık Cloudflare Quick Tunnel:** Web Paneli (**PC Bridge** sekmesi) üzerinden port açmadan veya sabit IP gerekmeden anında geçici `*.trycloudflare.com` HTTPS tüneli kur ve başlat/durdur.
- **Katı Klasör & Gizli Dosya Koruması (Sandbox):** Yalnızca izin verilen klasörlere (`allowed_dirs`) erişim; üst dizin kaçışı (`../`) ve hassas dosyalar (`.env`, `accounts.json`, `pc_bridge.json`, `bridge_handoffs.json`, SSH anahtarları, `.pem`/`.key`, `*cookie*`) çekirdek seviyesinde kalıcı olarak engellenir.
- **Canlı Onay & Mobil PIN'li `/approval` Sayfası:** Hassas araçlar (`write_file`, `run_command`, `dispatch_agent_task`) gerçek zamanlı operatör onayı bekler (isteğe bağlı süreli onay ile). PIN korumalı bağımsız mobil `/approval` sayfasını açarak (kapalıyken veya PIN yokken `404` döner) telefonundan anında onay/red verebilirsin.
- **L1 Acil Durdurma Anahtarı (Kill Switch):** Web Paneli veya mobil `/approval` sayfasından tek tıkla Cloudflare tünelini kapatır, PC Bridge'i devre dışı bırakır, süreli izinleri/oturumları sıfırlar ve bekleyen tüm istekleri reddeder.
- **Ajan Görev Gelen Kutusu (`dispatch_agent_task` / `get_agent_task`):** Uzak Muse oturumundan yerel kodlama ajanına (Antigravity / Cursor vb.) yapılandırılmış görevler gönder (`data/bridge_tasks.json`) ve sonuç/diff özetlerini uzaktan takip et.
- **Hesaplar Arası Oturum Devri (`save_handoff` / `load_handoff`):** Mevcut Muse hesabı kotasına takıldığında, etkileşimli onay gerektirmeyen dahili köprü kaydıyla (`data/bridge_handoffs.json`) proje özeti, sonraki adımlar ve aktif dosyaları (`project_key`, `summary`, `next_steps`, `active_files`) kaydedip yeni bir Muse hesabıyla kaldığın yerden anında devam et.

---

## Bölüm 2 — Kurulum, Web Paneli & Windows Sistem Tepsisi

### Gereksinimler

- **Python 3.10+**
- Bilgisayarda kurulu **Chrome, Chromium veya Edge** (CDP üzerinden kullanılır; gerekirse `.env` içinde `MUSE2API_CHROMIUM` ile yol verilebilir)
- **İsteğe bağlı:** Video küçük resimleri için PATH'te `ffmpeg`
- **Ağ:** `muse.ai` bölgenden engelliyse VPN kullan veya **Hesap Havuzu** içinden hesap bazlı HTTP/SOCKS5 proxy tanımla.

### Hızlı Kurulum

```bash
git clone https://github.com/wispeldev/muse2grid.git
cd muse2grid
```

- **Windows (PowerShell — Tek Komut):**
  ```powershell
  .\setup.ps1
  ```
- **macOS / Linux (Tek Komut):**
  ```bash
  chmod +x setup.sh && ./setup.sh
  ```

Kurulum scripti `.venv` oluşturur, bağımlılıkları kurar ve güçlü rastgele `m2a_...` API Key içeren `.env` dosyasını otomatik üretir.

---

### Web Paneli & Adım Adım Kullanım

#### 1. Sunucuyu Başlat
- **Windows Sistem Tepsisi (Terminalsiz):** [GitHub Releases](https://github.com/wispeldev/muse2grid/releases) sayfasından `muse2grid_tray.exe` dosyasını indirip `muse2grid/` klasörüne koy ve çift tıkla. Görev çubuğundaki koyu **M** ikonuna tıkla:
  - `1) Start in Background (Low RAM)` — Chrome'u gizli modda sessizce başlatır.
  - `2) Open Panel + Start in Background` — gizli modda başlatır ve Web Panelini açar.
  - `3) Visible Browser Mode (High RAM)` — hata ayıklama için canlı tarayıcı penceresini açar.
  - `4) Stop Panel and Server` — sunucuyu ve Chrome'u temizce kapatır (0 MB RAM).
  - `5) Session Logs` — oturum loglarını açar.
  - `6) Quit` — sunucuyu kapatır ve tepsiden çıkar.
- **Terminal (Windows / macOS / Linux):**
  ```bash
  # Windows
  .\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 18610

  # macOS / Linux
  .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 18610
  ```

#### 2. Giriş Yap & İlk Muse Hesabını Ekle
1. `http://127.0.0.1:18610/admin` adresini aç ve `.env` içindeki `MUSE2API_KEY` değerini kaydet.
2. Tarayıcında herhangi bir e-posta sağlayıcısıyla [muse.ai](https://muse.ai/) hesabına giriş yap.
3. Oturum çerezini (cookie) aktar:
   - **Tarayıcı Eklentisi (Tek Tık):** `chrome://extensions` (veya `edge://extensions`) aç, **Geliştirici modu**nu aç, **Paketlenmemiş öğe yükle** ile `extension/` klasörünü seç. `muse.ai` üzerindeyken eklentiye tıkla, `http://127.0.0.1:18610` ve API Key'ini girip **Oku ve içe aktar** butonuna bas.
   - **Manuel Yapıştırma:** **Hesap Havuzu → + Hesap Ekle** aç, `hatch_sess=...` (veya toplu `etiket | hatch_sess=...`) yapıştırıp içe aktar.

#### 3. Güvenli Kota Koruması & Otomatik Canlı Tutma
**Hesap Havuzu → Havuz Ayarları** bölümünden:
- **Güvenli Kota Koruması:** Varsayılan **%80** aktif gelir (**%5–%100** arası ayarlanabilir veya kapatılabilir). Eşik dolunca hesabı otomatik **Soğumaya** alarak süresiz bonus tokenları korur, haftalık kota yenilenince geri açar.
- **Otomatik Canlı Tutma:** Her aktif hesabı birbirinden bağımsız olarak **her 25–30 dakikada bir rastgele dakika ve saniyede** yeniler.

#### 4. Playground, Çıktı Klasörü, Kuyruk & Tek Tık Güncelleme
- **API Test Alanı:** **Sohbet & Dosyalar**, **Görsel Üretimi** veya **Video Üretimi** panellerini aç; **Gözat** ile istediğin çıktı klasörünü seç.
- **Kuyruk & Görevler:** Aktif Kuyruk şeridinden sıradaki ve çalışan işleri canlı takip et.
- **Sol Alt Güncelleme Kartları:** **Uygulama Güncelle** (açılışta GitHub'ı otomatik kontrol eder) ve **Eklenti** (`.zip` indirir ve 3 adımlı yenileme rehberini açar).

![Muse2Grid Nasıl Kullanılır](docs/preview-howto.png)

---

## Güvenlik & Şeffaflık (Windows Tepsi Uygulaması)

- **Şeffaf CI Derlemesi:** `muse2grid_tray.exe` asla elle eklenmez. Her sürüm doğrudan GitHub Actions (`windows-latest`) üzerinde [`tray_rs/`](tray_rs/) kaynak kodundan [`.github/workflows/release.yml`](.github/workflows/release.yml) ile derlenir.
- **SHA-256 & VirusTotal Doğrulaması:** Her GitHub sürümü `SHA256SUMS.txt` dosyasını yayımlar ve ikili dosyayı **VirusTotal**'a göndererek tarama raporunu sürüm notlarına ekler.
  ```powershell
  Get-FileHash .\muse2grid_tray.exe -Algorithm SHA256
  ```
- **SmartScreen Notu:** `muse2grid_tray.exe` imzasız açık kaynak bir Rust uygulaması olduğu için Windows SmartScreen ilk açılışta uyarı gösterebilir. SHA-256 özetini sürüm notlarıyla karşılaştırabilir veya `cd tray_rs && cargo build --release --locked` ile kendin derleyebilirsin.

---

## SSS

- **Güvenli Kota Koruması 1B bonus tokenlarımı nasıl koruyor?**
  Muse2Grid her hesabın haftalık ücretsiz kullanım yüzdesini canlı okur ve eşiğe ulaşıldığında (varsayılan **%80**, %5–%100 arası ayarlanabilir) hesabı otomatik **Soğumaya** alır. Böylece süresiz 1B bonus tokenlar harcanmaz ve haftalık kota yenilendiğinde hesap tekrar aktif havuza döner.
- **VPN veya hesap bazlı proxy kullanabilir miyim?**
  Evet. Sistem genelinde VPN kullanabilir (`NO_PROXY` yerel `127.0.0.1` CDP bağlantısını otomatik korur) ya da **Hesap Havuzu → Proxy** üzerinden her hesaba ayrı HTTP/SOCKS5 proxy atayabilirsin.
- **Windows Defender veya VirusTotal neden bazen `muse2grid_tray.exe` için uyarı veriyor?**
  `muse2grid_tray.exe` ücretli EV kod imzalama sertifikası olmayan açık kaynak bir Rust ikili dosyasıdır; bu yüzden SmartScreen veya bazı antivirüsler sezgisel uyarı verebilir. Her sürüm GitHub Actions üzerinde şeffaf derlenir (`SHA256SUMS.txt` + VirusTotal raporu), dilersen `cargo build --release --locked` ile kendin derleyebilirsin.
- **PC Bridge'de Hesaplar Arası Oturum Devri nasıl çalışır?**
  Uzak Muse hesabı kotaya yaklaştığında `save_handoff` çağırarak proje özetini, sonraki adımları ve aktif dosyaları dahili yerel kayda (`data/bridge_handoffs.json`) kaydeder. Yeni Muse hesabından aynı köprüye bağlanıp `load_handoff` dediğinde çalışma kaldığı yerden anında devam eder.
- **Muse2Grid macOS ve Linux'ta çalışır mı?**
  Evet. FastAPI sunucusu, Web Paneli, MCP sunucusu ve PC Bridge `./setup.sh` ve `uvicorn` ile Windows, macOS ve Linux üzerinde doğrudan çalışır. Sadece isteğe bağlı sistem tepsisi sarmalayıcısı (`muse2grid_tray.exe`) Windows'a özeldir.

---

## Sorun Giderme

- **`401 Invalid or missing API key`:** Panelde kayıtlı anahtarın `.env` içindeki `MUSE2API_KEY` ile aynı olduğundan emin ol.
- **Tarayıcı başlamıyor:** `.env` içinde `MUSE2API_CHROMIUM` değerine Chrome/Chromium/Edge yolunu ver.
- **Bölge / ağ zaman aşımı:** VPN bağlan veya **Hesap Havuzu → Proxy** kısmından hesap bazlı HTTP/SOCKS5 proxy tanımla.
- **Eklenti güncellenmedi:** Chrome paketlenmemiş eklentileri otomatik yenilemez; `chrome://extensions` sayfasından **Yenile (↻)** butonuna bas.

## Yasal Uyarı

Muse2Grid bağımsız ve resmi olmayan açık kaynak bir projedir; Meta veya `muse.ai` ile herhangi bir bağlantısı yoktur. Hedef servisin kullanım koşullarına uygun şekilde sorumlu kullanın.

## Lisans

MIT Lisansı — bkz. [LICENSE](LICENSE).
