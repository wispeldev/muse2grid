<div align="center">

<img src="docs/muse2grid-logo.jpg" alt="Muse2Grid Logo" width="112" />

<h1>Muse2Grid</h1>

<p><strong><a href="https://muse.ai/">muse.ai</a> 向けの双方向マルチアカウント MCP サーバー・OpenAI 互換ローカル API・リモート PC Bridge</strong></p>

<p>
  <strong>アウトバウンド:</strong> Antigravity・Cursor・Claude Code からの重いコーディング・調査・画像編集・動画・ファイル生成タスクを、最大 <strong>6 並列の Muse ワーカー</strong>へオフロード。<br />
  <strong>インバウンド:</strong> Web やモバイルの <code>muse.ai</code> を、フォルダサンドボックスとライブ PIN 保護承認付きのワンクリック Cloudflare Quick Tunnel 経由でローカル PC に接続。
</p>

<p>
  🌐 <a href="README.md">English</a> · <a href="README.tr.md">Türkçe</a> · <a href="README.zh-CN.md">简体中文</a> · <strong>日本語</strong> · <a href="README.ko.md">한국어</a> · <a href="README.es.md">Español</a>
</p>

<p>
  <a href="https://github.com/wispeldev/muse2grid/releases/latest">最新リリース</a> ·
  <a href="#quick-installation">クイックスタート</a> ·
  <a href="#pc-bridge">PC Bridge</a> ·
  <a href="#faq">FAQ</a> ·
  <a href="CHANGELOG.md">変更履歴</a>
</p>

<p>
  <a href="https://github.com/wispeldev/muse2grid/releases"><img src="https://img.shields.io/github/v/release/wispeldev/muse2grid?style=flat-square&color=6366f1" alt="Latest Release" /></a>
  <a href="https://github.com/wispeldev/muse2grid/stargazers"><img src="https://img.shields.io/github/stars/wispeldev/muse2grid?style=flat-square&color=f59e0b" alt="GitHub Stars" /></a>
  <a href="https://github.com/wispeldev/muse2grid/releases"><img src="https://img.shields.io/github/downloads/wispeldev/muse2grid/total?style=flat-square&color=10b981" alt="Total Downloads" /></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" /></a>
  <a href="tray_rs/"><img src="https://img.shields.io/badge/Rust-Tray%20App-dea584?style=flat-square&logo=rust&logoColor=black" alt="Rust Tray App" /></a>
  <a href="https://modelcontextprotocol.io/"><img src="https://img.shields.io/badge/MCP-6x%20Parallel-10b981?style=flat-square" alt="MCP 6x Parallel" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-f59e0b?style=flat-square" alt="MIT License" /></a>
</p>

</div>

![Muse2Grid Banner](docs/muse2grid-banner.jpg)

## セキュリティとプライバシー境界

- **100% ローカル / リレーなし:** あなた自身のマシン（`127.0.0.1:18610`）とあなた自身の Muse アカウントのみで完全に動作します。第三者の SaaS バックエンド、テレメトリ、認証情報の中継は一切ありません。
- **機密ファイルのハードブロック & フォルダサンドボックス:** PC Bridge がアクセスできるのは明示的に許可リスト登録したフォルダ（`allowed_dirs`）のみ。パストラバーサル（`../`）や機密ファイル（`.env`、`accounts.json`、`pc_bridge.json`、`bridge_handoffs.json`、SSH キー、`.pem`/`.key`、`*cookie*`）はエンジンレベルで完全にブロックされます。
- **ライブ & モバイル PIN `/approval` + L1 緊急停止スイッチ:** すべての `write_file`、`run_command`、`dispatch_agent_task` 呼び出しは、Web コンソールまたは独立した PIN 保護モバイル `/approval` ページでリアルタイムの人手承認があるまで一時停止し、ワンクリックの **L1 緊急停止** スイッチで即座に遮断できます。
- **オープンソース MIT + GitHub Actions SHA-256 & VirusTotal:** `muse2grid_tray.exe` は [`tray_rs/`](tray_rs/) から GitHub Actions 上で透明にビルドされ、すべてのリリースに `SHA256SUMS.txt` と VirusTotal スキャン結果リンクが公開されます。

---

## インターフェースプレビュー

<table>
  <tr>
    <td align="center" width="33%">
      <a href="docs/preview-pool.png"><img src="docs/preview-pool.png" alt="Account Pool" width="100%" /></a><br />
      <sub><strong>アカウントプール</strong> — ライブセッション、セーフクォータガード、クールダウン、30/30 VIP リザーブ</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-bridge.png"><img src="docs/preview-bridge.png" alt="PC Bridge" width="100%" /></a><br />
      <sub><strong>PC Bridge</strong> — Cloudflare Quick Tunnel、分離トークン、ライブ承認キュー</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-playground.png"><img src="docs/preview-playground.png" alt="API Playground" width="100%" /></a><br />
      <sub><strong>API プレイグラウンド</strong> — プールに対してチャット・画像・動画エンドポイントを直接テスト</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="33%">
      <a href="docs/preview-tasks.png"><img src="docs/preview-tasks.png" alt="Queue &amp; Tasks" width="100%" /></a><br />
      <sub><strong>キュー・タスク</strong> — リアルタイム並列キュー表示と検索可能なタスク履歴</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-media.png"><img src="docs/preview-media.png" alt="Media &amp; Files" width="100%" /></a><br />
      <sub><strong>メディア・ファイル</strong> — 保存された画像・動画・生成済みワークスペースファイルのギャラリー</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-approval-mobile.png"><img src="docs/preview-approval-mobile.png" alt="Mobile /approval" height="240" /></a><br />
      <sub><strong>モバイル <code>/approval</code></strong> — PIN 保護されたスマートフォン承認と L1 緊急停止スイッチ</sub>
    </td>
  </tr>
</table>

> *上記のスクリーンショットはすべて 100% 匿名化されたデモデータ（`example.com` アカウント、サンプルプロジェクトパス、モックトンネル URL）を使用しています。*

---

### なぜ Muse2Grid なのか？
- **IDE / エージェントのトークンを節約:** 大量のコード生成、リサーチ、画像・動画制作、ファイル合成を自分の Muse アカウントプールへオフロード。出力はディスクに直接書き込まれるため、メインエージェントのコンテキストを軽く保てます。
- **真の 6 並列実行 & セーフクォータガード:** 自動クールダウンローテーション、**5%〜100% セーフクォータガード**（デフォルト 80%）、ランダム化された **25〜30 分** キープアライブにより、最大 6 つの Muse アカウントを同時稼働できます。
- **洗練されたネイティブ操作:** Obsidian テーマの Web コンソール（English / Türkçe / 简体中文 / 日本語 / 한국어 / Español の 6 言語対応）と、約 300 KB のネイティブ **Rust** 製 Windows システムトレイコントローラー（停止時の Chrome RAM 使用量 0 MB）を同梱しています。

```mermaid
flowchart LR
    A["AI エディタ<br/>(Antigravity / Cursor / Claude Code)"] -->|"MCP (stdio) / OpenAI API"| B["Muse2Grid<br/>(6x 並列ルーター)"]
    B -->|"セーフクォータガード &<br/>25-30分キープアライブ"| C["アカウントプール<br/>(Headless Chrome CDP)"]
    C --> D["muse.ai<br/>(Chat · Image · Video · Files)"]
    B -->|"ディスク直接書き込み +<br/>syntax_ok メタデータ"| E["プロジェクトフォルダ"]
```

---

## パート 1 — MCP サーバー（Antigravity / Cursor / Claude Code）

Muse2Grid には、**並列実行とトークン効率**のために設計されたネイティブ Python MCP サーバー（`mcp_server.py`）が付属しています。長大なコード出力やワークスペースファイルはディスクへ直接書き込まれて自動検証（`syntax_ok`、`defs`、JSON/ZIP チェック）されるため、メインのコーディングエージェントは何千トークンも消費せずにコンパクトなメタデータだけを受け取れます。

### MCP ツールリファレンス

| ツール | 用途 | 主な機能 |
|---|---|---|
| `muse_chat` | テキスト、コード、Web 検索、ビジョン、ファイル生成 | 単発または **最大 6 並列ワーカー**（`prompts=[...]`）、スマートな `input_paths`（行スライス `file.py:10-50`、インラインテキスト、画像/PDF/コードのネイティブアップロード）、ゼロコピー `download_dir` + 安全な `extract_zip`、自動 Python `compile()` / JSON 検証付きの `save_path` |
| `muse_image` | 画像生成・編集 | 1〜4 枚の画像生成または最大 8 並列プロンプト（`prompts=[...]`）。`reference_paths` で既存画像を編集（背景除去、スタイル変更など）し、`save_path` へ直接保存 |
| `muse_video` | 音声付き動画生成 | `reference_paths` 指定可能な非同期 `16:9` / `9:16` 動画生成。`muse_task` によるノンブロッキングなタスク ID ポーリング |
| `muse_status` | プール・キューのヘルスチェック | アクティブ/実行可能/クールダウン/VIP 件数、並列上限（6）、週間ガードしきい値、最新メディア一覧を返却 |
| `muse_task` | 長時間タスクのポーリング | MCP ホストのタイムアウト内で 1 つ以上のチャット/画像/動画タスクを安全にポーリングし、完了した出力をディスクへ保存 |

### 対応ファイルアップロード・ダウンロード（`muse_chat`）

| 方向 | 対応フォーマット | 制限・備考 |
|---|---|---|
| **アップロード (`input_paths`)** | 画像（`.png`, `.jpg`, `.webp`, `.gif`, `.heic`, `.avif`）、ドキュメント（`.pdf`, `.doc`, `.docx`）、動画（`.mp4`, `.mov`, `.webm`）、80 種類以上のコード/テキスト拡張子 | 最大 **10 ファイル**、**40 MiB/ファイル**、**PDF ≤ 9 ページ**、**動画 ≤ 120 秒**。行スライス指定に対応（`path/to/file.py:10-80`） |
| **ダウンロード (`download_dir`)** | Muse が生成したあらゆるワークスペースファイルカード（`.zip`, `.pdf`, `.docx`, `.xlsx`, `.pptx`, `.py`, `.json`, `.csv`、音声、画像） | プロジェクトフォルダへゼロコピー移動 + 安全な `extract_zip=true`（Zip Slip & Zip Bomb 対策済み） |

### 実測ライブテスト結果

実機のローカル Windows 11 ホストで計測（ヘッドレス Chrome、8 アカウントプール、`muse2grid v2.0.0`）:

| テストシナリオ | ツール | 結果 | 計測時間 | 検証済み出力 |
|---|---|---|---|---|
| **4 ワーカー並列バッチ**（コードスライス + ビジョン + ZIP ダウンロード/展開 + 159 行 Python モジュールのディスク保存） | `muse_chat` (`max_parallel=4`) | **4 / 4 PASS** | **1分 35秒** | `calc.py` (`fib(10)=55`), `meta.json`, `rate_limiter.py` (`syntax_ok: true`, セルフテスト `EXIT=0`) |
| **ライブ Web 検索**（最新の安定版 Rust & Python バージョンと公式リンク） | `muse_chat` | **PASS** | **39秒** | 正確な最新バージョンと公式リリースリンク |
| **画像ビジョンアップロード**（`input_paths`） | `muse_chat` | **PASS** | **35秒** | アイコン形状・配色・ラベルを正確に読み取り |
| **テキストから画像生成**（1600×1600 PNG） | `muse_image` | **PASS** | **42秒** | 1600×1600 フォトリアル PNG（1.1 MB）をディスクへ保存 |
| **参照画像編集**（コールドタブでの背景除去） | `muse_image` (`reference_paths`) | **PASS** | **46秒** | クリーンな 1600×1600 切り抜き PNG（112 KB） |
| **システムフットプリント**（Rust トレイ待機 / 停止時） | `muse2grid_tray.exe` | **PASS** | 即時 | 約 300 KB バイナリ、トレイ RAM 約 12 MB、停止時 **Chrome RAM 0 MB** |

### エディタへの MCP 接続

[mcp_config.example.json](mcp_config.example.json) をエディタの `mcp_config.json` にコピーします:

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
*（Windows では `C:\\PATH\\TO\\muse2grid\\.venv\\Scripts\\python.exe` を指定してください。）*

**自然言語プロンプトの例** *（MCP を接続すればエージェントがすべてのツールスキーマを認識するため、技術的なフラグ指定は不要です）*:
- *「Muse2Grid MCP を使って、ミニマルな製品ヒーロー画像を 16:9 で 4 枚生成し、`assets/` に保存して。」*
- *「Muse2Grid MCP を使って、パーサー、バリデーター、ユニットテストを並列でディスクに直接書き出して。」*
- *「Muse2Grid MCP を使って、`logo.png` の背景を除去し、`logo_clean.png` として保存して。」*

---

<a id="pc-bridge"></a>
## PC Bridge — 双方向リモート Muse コネクタ

Muse2Grid は **双方向** で動作します:
- **アウトバウンド（ローカルエージェント → Muse プール）:** ローカルの IDE/エージェント（Antigravity、Cursor、Claude Code）が重いタスクを最大 6 並列の Muse ワーカーへオフロードします。
- **インバウンド（リモート / モバイル Muse → ローカル PC）:** Web やモバイルの `muse.ai` を Streamable HTTP MCP エンドポイント（`/mcp/bridge`、分離された `m2g_br_...` Bearer トークン）経由でローカル PC に接続し、デスクから離れていてもファイルの閲覧、編集提案、コマンド実行、ローカルコーディングエージェントへのタスク登録が行えます。

### 主なセキュリティとワークフロー制御
- **ワンクリック Cloudflare Quick Tunnel:** Web コンソール（**PC Bridge** タブ）から一時的な `*.trycloudflare.com` HTTPS トンネルを直接インストール・起動・停止できます。ポート開放や固定 IP は不要です。
- **厳格なフォルダ & 機密ファイルサンドボックス:** 明示的に許可リスト登録したディレクトリ（`allowed_dirs`）のみアクセス可能。パストラバーサル（`../`）および機密ファイル（`.env`、`accounts.json`、`pc_bridge.json`、`bridge_handoffs.json`、SSH キー、`.pem`/`.key`、`*cookie*`）はエンジンレベルで完全にブロックされます。
- **ライブ承認 & モバイル PIN `/approval` ページ:** 影響の大きいツール（`write_file`、`run_command`、`dispatch_agent_task`）はリアルタイムの人手承認があるまで一時停止します（連続編集・コマンド用の時限許可も選択可能）。独立した PIN 保護モバイル `/approval` ページ（無効時または PIN 未設定時は `404`）を有効にすると、スマートフォンから承認・拒否できます。
- **L1 緊急停止スイッチ:** Web コンソールまたはモバイル `/approval` ページでワンクリックするだけで、Cloudflare トンネルの即時停止、PC Bridge の無効化、有効な許可・セッションのクリア、承認待ちリクエストの全拒否を即座に実行します。
- **エージェントタスク受信箱（`dispatch_agent_task` / `get_agent_task`）:** リモートの Muse から構造化タスクを `data/bridge_tasks.json` へ直接キュー登録し、ローカルエージェント（Antigravity / Cursor など）が受け取って実行結果や差分サマリーを報告できます。
- **クロスアカウント・セッションハンドオフ（`save_handoff` / `load_handoff`）:** 構造化された進捗スナップショット（`project_key`、`summary`、`next_steps`、`active_files`）を対話プロンプトなしで内部ブリッジメタデータ（`data/bridge_handoffs.json`）へ保存し、前のアカウントがクォータ上限に達しても新しい Muse アカウントで即座に作業を再開できます。

---

## パート 2 — インストール、Web コンソール & Windows トレイ

### 動作要件

- **Python 3.10+**
- ローカルにインストールされた **Chrome、Chromium、または Edge**（CDP 経由で使用。必要に応じて `.env` の `MUSE2API_CHROMIUM` でパスを指定可能）
- **任意:** 動画サムネイル生成用の `ffmpeg`（PATH に登録）
- **ネットワーク:** お住まいの地域で `muse.ai` が制限されている場合は、VPN で接続するか **アカウントプール** でアカウントごとに HTTP/SOCKS5 Proxy を設定してください。

<a id="quick-installation"></a>
### クイックインストール

```bash
git clone https://github.com/wispeldev/muse2grid.git
cd muse2grid
```

- **Windows（PowerShell — ワンクリック）:**
  ```powershell
  .\setup.ps1
  ```
- **macOS / Linux（ワンクリック）:**
  ```bash
  chmod +x setup.sh && ./setup.sh
  ```

セットアップスクリプトは `.venv` を作成し、`requirements.txt` と `requirements-mcp.txt` をインストールし、強力なランダム `m2a_...` API Key を含む `.env` を生成します。

---

### Web コンソールとステップバイステップの使い方

#### 1. サーバーを起動する
- **Windows トレイ（ターミナル不要）:** [GitHub Releases](https://github.com/wispeldev/muse2grid/releases) から `muse2grid_tray.exe` をダウンロードして `muse2grid/` フォルダに配置し、ダブルクリックします。タスクバートレイのダークな **M** アイコンをクリック:
  - `1) Start in Background (Low RAM)` — ヘッドレス Chrome を静かに起動します。
  - `2) Open Panel + Start in Background` — ヘッドレスモードで起動し、Web コンソールを開きます。
  - `3) Visible Browser Mode (High RAM)` — デバッグ用に実際のブラウザウィンドウを表示します。
  - `4) Stop Panel and Server` — サーバーと Chrome をクリーンに終了します（RAM 使用量 0 MB）。
  - `5) Session Logs` — セッションログビューアーを開きます。
  - `6) Quit` — サーバーを停止してトレイアイコンを終了します。
- **ターミナル（Windows / macOS / Linux）:**
  ```bash
  # Windows
  .\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 18610

  # macOS / Linux
  .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 18610
  ```

#### 2. サインインして最初の Muse アカウントを追加する
1. `http://127.0.0.1:18610/admin` を開き、`.env` の `MUSE2API_KEY` を入力して保存します。
2. 任意のメールプロバイダーを使用してブラウザで [muse.ai](https://muse.ai/) にサインインします。
3. セッション Cookie をインポートします:
   - **ブラウザ拡張機能（ワンクリック）:** `chrome://extensions`（または `edge://extensions`）を開き、**デベロッパー モード** をオンにして **パッケージ化されていない拡張機能を読み込む** をクリックし、`extension/` を選択します。`muse.ai` 上で拡張機能アイコンをクリックし、`http://127.0.0.1:18610` と `m2a_...` API Key を入力して **読み取ってインポート** を押します。
   - **手動貼り付け:** **アカウントプール** で **+ アカウント追加** をクリックし、`hatch_sess=...`（または 1 行 1 件で `ラベル | hatch_sess=...`）を貼り付けて **アカウントをインポート** をクリックします。

#### 3. セーフクォータガードとキープアライブを設定する
**アカウントプール** の **プール設定** をクリックします:
- **セーフクォータガード:** デフォルトで **80%** に設定されています（**5%〜100%** で変更可能、オフにも可能）。しきい値に達したアカウントを自動で **クールダウン** へ移動して無期限ボーナストークンを保護し、週間クォータのリセット後に自動で復帰させます。
- **自動キープアライブ:** 固定間隔のパターンを避けるため、各アクティブアカウントを **25〜30 分ごとのランダムな分・秒** で個別に更新します。

#### 4. プレイグラウンド、出力フォルダ、キュー & ワンクリック更新
- **API プレイグラウンド:** **チャット・ファイル**、**画像生成**、または **動画生成** を展開し、**参照** から任意の **出力フォルダ** を選択できます（プレイグラウンド・メディア & ファイル・設定で同期されます）。
- **キュー・タスク:** アクティブキューバーで待機中および実行中のジョブをリアルタイム監視できます。
- **サイドバー更新:** 左下の **アプリ更新** カード（起動時に GitHub を自動確認）と **拡張機能** カード（`.zip` をダウンロードし 3 ステップ再読み込みガイドを表示）を利用できます。

![Muse2Grid How To Guide](docs/preview-howto.png)

---

## セキュリティと透明性（Windows トレイバイナリ）

- **透明な CI ビルド:** `muse2grid_tray.exe` が手動でコミットされることはありません。すべてのリリースバイナリは [`.github/workflows/release.yml`](.github/workflows/release.yml) を通じて [`tray_rs/`](tray_rs/) から GitHub Actions（`windows-latest`）上で直接コンパイルされます。
- **SHA-256 & VirusTotal 検証:** すべての GitHub Release で `muse2grid_tray.exe` と同時に `SHA256SUMS.txt` が自動公開され、バイナリは **VirusTotal** に送信されてリリースノートへスキャン結果の直リンクが掲載されます。
  ```powershell
  Get-FileHash .\muse2grid_tray.exe -Algorithm SHA256
  ```
- **SmartScreen に関する注意:** `muse2grid_tray.exe` は未署名のオープンソース Rust バイナリであるため、初回起動時に Windows SmartScreen の「不明な発行元」警告が表示される場合があります。リリースの SHA-256 ハッシュと照合するか、`cd tray_rs && cargo build --release --locked` でローカルビルドしてご利用ください。

---

<a id="faq"></a>
## FAQ

- **セーフクォータガードはどのように 1B ボーナストークンを保護しますか？**
  Muse2Grid は各アカウントの週間無料枠使用率をリアルタイムで読み取り、しきい値（デフォルト **80%**、5%〜100% で調整可能）に達したアカウントを自動で **クールダウン** へ退避させます。これにより無期限のボーナストークン消費を防ぎ、週間リセット後に自動でアクティブプールへ戻します。
- **VPN やアカウントごとの Proxy は使えますか？**
  はい。システム VPN（ローカル CDP が壊れないよう `NO_PROXY` で `127.0.0.1` を自動除外）でも、**アカウントプール → Proxy** でアカウントごとに設定する HTTP/SOCKS5 Proxy でも動作します。
- **Windows Defender や VirusTotal が `muse2grid_tray.exe` を警告することがあるのはなぜですか？**
  `muse2grid_tray.exe` は有料の EV コード署名証明書を持たない未署名のオープンソース Rust 実行ファイルのため、SmartScreen や一部のウイルス対策エンジンでヒューリスティック警告が出ることがあります。すべてのリリースバイナリは GitHub Actions でクリーンビルドされ、`SHA256SUMS.txt` と VirusTotal リンクが付属しています。`cargo build --release --locked` でローカルからビルドすることも可能です。
- **PC Bridge のクロスアカウント・セッションハンドオフはどのように動作しますか？**
  リモートの Muse アカウントが上限に近づいたとき、`save_handoff` を呼び出して構造化スナップショット（`project_key`、`summary`、`next_steps`、`active_files`）をローカルのブリッジメタデータ（`data/bridge_handoffs.json`）に保存します。別の新しい Muse アカウントを開いて同じブリッジへ接続し、`load_handoff` を呼ぶだけで完全なコンテキストのまま即座に作業を再開できます。
- **Muse2Grid は macOS や Linux でも動作しますか？**
  はい。FastAPI バックエンド、Web コンソール、MCP サーバー、PC Bridge はすべて `./setup.sh` と `uvicorn` を通じて Windows、macOS、Linux でネイティブ動作します。Windows 専用なのは任意のシステムトレイラッパー（`muse2grid_tray.exe`）のみです。

---

## トラブルシューティング

- **`401 Invalid or missing API key`:** コンソールに入力したキーが `.env` の `MUSE2API_KEY` と一致しているか確認してください。
- **ブラウザが起動しない:** `.env` の `MUSE2API_CHROMIUM` に Chrome / Chromium / Edge の実行パスを設定してください。
- **地域制限 / ネットワークタイムアウト:** VPN に接続するか、**アカウントプール → Proxy** でアカウントごとに HTTP/SOCKS5 Proxy を設定してください。
- **ダウンロード後に拡張機能が更新されない:** Chrome は展開済み拡張機能を自動再読み込みしません。`chrome://extensions` を開いて **再読み込み (↻)** をクリックしてください。

## 免責事項

Muse2Grid は独立した非公式オープンソースプロジェクトであり、Meta や `muse.ai` とは一切関係がなく、承認・後援も受けていません。対象サービスの利用規約に従い、責任を持ってご利用ください。

## ライセンス

MIT License — 詳細は [LICENSE](LICENSE) をご覧ください。
