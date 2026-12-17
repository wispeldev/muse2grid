<div align="center">

<img src="docs/muse2grid-logo.jpg" alt="Muse2Grid Logo" width="112" />

<h1>Muse2Grid</h1>

<p><strong><a href="https://muse.ai/">muse.ai</a>를 위한 양방향 멀티 계정 MCP 서버, OpenAI 호환 로컬 API 및 원격 PC Bridge</strong></p>

<p>
  <strong>아웃바운드:</strong> Antigravity, Cursor, Claude Code에서 무거운 코딩, 리서치, 이미지 편집, 동영상 및 파일 작업을 최대 <strong>6개의 병렬 Muse 워커</strong>로 오프로드하세요.<br />
  <strong>인바운드:</strong> 원클릭 Cloudflare Quick Tunnel, 폴더 샌드박스, PIN 보호 실시간 승인을 통해 웹 또는 모바일 <code>muse.ai</code>를 로컬 PC에 안전하게 연결하세요.
</p>

<p>
  🌐 <a href="README.md">English</a> · <a href="README.tr.md">Türkçe</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a> · <strong>한국어</strong> · <a href="README.es.md">Español</a>
</p>

<p>
  <a href="https://github.com/wispeldev/muse2grid/releases/latest">최신 릴리스</a> ·
  <a href="#빠른-설치">빠른 시작</a> ·
  <a href="#pc-bridge--양방향-원격-muse-커넥터">PC Bridge</a> ·
  <a href="#faq">FAQ</a> ·
  <a href="CHANGELOG.md">변경 기록</a>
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

## 보안 및 프라이버시 경계

- **100% 로컬 실행 / 중계 서버 없음:** 본인의 Muse 계정으로 로컬 머신(`127.0.0.1:18610`)에서만 완전히 실행됩니다. 외부 SaaS 백엔드, 텔레메트리 또는 자격 증명 중계가 전혀 없습니다.
- **민감 파일 강제 차단 및 폴더 샌드박스:** PC Bridge는 명시적으로 허용된 폴더(`allowed_dirs`)만 접근할 수 있으며, 경로 탐색(`../`) 및 민감 파일(`.env`, `accounts.json`, `pc_bridge.json`, `bridge_handoffs.json`, SSH 키, `.pem`/`.key`, `*cookie*`)은 엔진 수준에서 강제 차단됩니다.
- **실시간 및 모바일 PIN `/approval` + L1 킬 스위치:** 모든 `write_file`, `run_command`, `dispatch_agent_task` 호출은 웹 콘솔 또는 PIN으로 보호되는 독립 모바일 `/approval` 페이지에서 사용자의 실시간 승인을 기다리며, 원클릭 **L1 비상 중지(Emergency Stop)** 킬 스위치를 지원합니다.
- **오픈소스 MIT + GitHub Actions SHA-256 및 VirusTotal 검증:** `muse2grid_tray.exe`는 [`tray_rs/`](tray_rs/) 소스에서 GitHub Actions로 투명하게 빌드되며, 매 릴리스마다 `SHA256SUMS.txt`와 VirusTotal 검사 링크가 함께 공개됩니다.

---

## 인터페이스 미리보기

<table>
  <tr>
    <td align="center" width="33%">
      <a href="docs/preview-pool.png"><img src="docs/preview-pool.png" alt="계정 풀" width="100%" /></a><br />
      <sub><strong>계정 풀</strong> — 활성 세션, 안전 할당량 보호, 쿨다운 및 30/30 VIP 예비 풀</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-bridge.png"><img src="docs/preview-bridge.png" alt="PC Bridge" width="100%" /></a><br />
      <sub><strong>PC Bridge</strong> — Cloudflare Quick Tunnel, 격리된 토큰 및 실시간 승인 대기열</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-playground.png"><img src="docs/preview-playground.png" alt="API 플레이그라운드" width="100%" /></a><br />
      <sub><strong>API 플레이그라운드</strong> — 계정 풀을 대상으로 채팅, 이미지 및 동영상 엔드포인트 즉시 테스트</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="33%">
      <a href="docs/preview-tasks.png"><img src="docs/preview-tasks.png" alt="대기열 및 작업" width="100%" /></a><br />
      <sub><strong>대기열 및 작업</strong> — 실시간 병렬 대기열 스트립 및 검색 가능한 작업 기록</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-media.png"><img src="docs/preview-media.png" alt="미디어 및 파일" width="100%" /></a><br />
      <sub><strong>미디어 및 파일</strong> — 저장된 이미지, 동영상 및 생성된 워크스페이스 파일 갤러리</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-approval-mobile.png"><img src="docs/preview-approval-mobile.png" alt="모바일 /approval" height="240" /></a><br />
      <sub><strong>모바일 <code>/approval</code></strong> — PIN 보호 모바일 승인 및 L1 킬 스위치</sub>
    </td>
  </tr>
</table>

> *위 스크린샷은 모두 100% 익명화된 데모 데이터(`example.com` 계정, 샘플 프로젝트 경로, 모의 터널 URL)를 사용합니다.*

---

### 왜 Muse2Grid인가요?
- **IDE / 에이전트 토큰 절약:** 대량 코드 생성, 리서치, 이미지/동영상 제작, 파일 합성을 보유한 Muse 계정 풀로 오프로드하세요. 결과물이 디스크에 직접 저장되므로 메인 에이전트의 컨텍스트를 가볍게 유지할 수 있습니다.
- **진짜 6배 병렬 처리 및 안전 할당량 보호:** 최대 6개의 Muse 계정을 동시에 실행하며, 자동 쿨다운 순환, **5%~100% 안전 할당량 보호(Safe Quota Guard)**(기본 80%), 무작위 **25~30분** 세션 유지(Keep-Alive)를 제공합니다.
- **깔끔한 네이티브 제어:** Obsidian 테마의 웹 콘솔(English, Türkçe, 简体中文, 日本語, 한국어 & Español)과 ~300 KB 네이티브 **Rust** Windows 시스템 트레이 컨트롤러(중지 시 Chrome RAM 0 MB)를 포함합니다.

```mermaid
flowchart LR
    A["AI Editor<br/>(Antigravity / Cursor / Claude Code)"] -->|"MCP (stdio) / OpenAI API"| B["Muse2Grid<br/>(6x Parallel Router)"]
    B -->|"Safe Quota Guard &<br/>25-30m Keep-Alive"| C["Account Pool<br/>(Headless Chrome CDP)"]
    C --> D["muse.ai<br/>(Chat · Image · Video · Files)"]
    B -->|"Direct Disk Write +<br/>syntax_ok Metadata"| E["Your Project Folder"]
```

---

## 파트 1 — MCP 서버 (Antigravity / Cursor / Claude Code)

Muse2Grid는 **병렬 실행과 토큰 효율성**을 위해 설계된 네이티브 Python MCP 서버(`mcp_server.py`)를 기본 제공합니다. 긴 코드 출력과 워크스페이스 파일은 디스크에 직접 저장되고 자동 검증(`syntax_ok`, `defs`, JSON/ZIP 검사)되므로, 메인 코딩 에이전트는 수천 개의 컨텍스트 토큰을 소모하는 대신 간결한 메타데이터만 전달받습니다.

### MCP 도구 레퍼런스

| 도구 | 용도 | 주요 기능 |
|---|---|---|
| `muse_chat` | 텍스트, 코드, 웹 검색, 비전 및 파일 생성 | 단일 또는 **최대 6개 병렬 워커**(`prompts=[...]`), 스마트 `input_paths`(줄 범위 슬라이싱 `file.py:10-50`, 인라인 텍스트, 네이티브 이미지/PDF/코드 업로드), 제로 카피 `download_dir` + 안전한 `extract_zip`, 자동 Python `compile()` / JSON 검증이 포함된 `save_path` |
| `muse_image` | 이미지 생성 및 편집 | 1~4장 이미지 또는 최대 8개 병렬 프롬프트(`prompts=[...]`) 생성; `reference_paths`로 기존 이미지 편집(배경 제거, 스타일 변환 등); `save_path`에 직접 저장 |
| `muse_video` | 오디오 포함 동영상 생성 | 선택적 `reference_paths`와 함께 비동기 `16:9` / `9:16` 동영상 생성; `muse_task`를 통한 논블로킹 작업 ID 폴링 |
| `muse_status` | 풀 및 대기열 상태 확인 | 활성/실행 가능/쿨다운/VIP 계정 수, 동시 실행 한도(6), 주간 보호 임계값 및 최근 미디어 반환 |
| `muse_task` | 장기 실행 작업 폴링 | MCP 호스트 타임아웃 내에서 하나 이상의 채팅/이미지/동영상 작업을 안전하게 폴링하고 완료된 결과물을 디스크에 저장 |

### 지원되는 파일 업로드 및 다운로드 (`muse_chat`)

| 방향 | 지원 형식 | 제한 및 참고 사항 |
|---|---|---|
| **업로드 (`input_paths`)** | 이미지(`.png`, `.jpg`, `.webp`, `.gif`, `.heic`, `.avif`), 문서(`.pdf`, `.doc`, `.docx`), 동영상(`.mp4`, `.mov`, `.webm`), 80개 이상의 코드/텍스트 확장자 | 최대 **10개 파일**, **파일당 40 MiB**, **PDF ≤ 9페이지**, **동영상 ≤ 120초**; 줄 슬라이싱 지원(`path/to/file.py:10-80`) |
| **다운로드 (`download_dir`)** | Muse가 생성한 모든 워크스페이스 파일 카드(`.zip`, `.pdf`, `.docx`, `.xlsx`, `.pptx`, `.py`, `.json`, `.csv`, 오디오, 이미지) | 프로젝트 폴더로 제로 카피 이동 + 안전한 `extract_zip=true` (Zip Slip 및 Zip Bomb 방어) |

### 검증된 실측 테스트 결과

실제 로컬 Windows 11 호스트 환경에서 측정(헤드리스 Chrome, 8개 계정 풀, `muse2grid v2.0.0`):

| 테스트 시나리오 | 도구 | 결과 | 측정 시간 | 검증된 출력 |
|---|---|---|---|---|
| **4-워커 병렬 배치** (코드 슬라이스 + 비전 + ZIP 다운로드/압축 해제 + 159줄 Python 모듈 디스크 저장) | `muse_chat` (`max_parallel=4`) | **4 / 4 PASS** | **1m 35s** | `calc.py` (`fib(10)=55`), `meta.json`, `rate_limiter.py` (`syntax_ok: true`, 자체 테스트 `EXIT=0`) |
| **실시간 웹 검색** (최신 안정판 Rust 및 Python 버전 + 출처) | `muse_chat` | **PASS** | **39s** | 정확한 최신 버전 + 공식 릴리스 링크 |
| **이미지 비전 업로드** (`input_paths`) | `muse_chat` | **PASS** | **35s** | 아이콘 글리프, 색상 및 라벨을 정확히 판독 |
| **텍스트-이미지 생성** (1600×1600 PNG) | `muse_image` | **PASS** | **42s** | 1600×1600 실사풍 PNG (1.1 MB) 디스크 저장 |
| **참조 이미지 편집** (콜드 탭에서 배경 제거) | `muse_image` (`reference_paths`) | **PASS** | **46s** | 깔끔한 1600×1600 배경 제거 PNG (112 KB) |
| **시스템 리소스 점유** (Rust 트레이 유휴 / 중지) | `muse2grid_tray.exe` | **PASS** | 즉시 | ~300 KB 바이너리, 트레이 RAM ~12 MB, 중지 시 **Chrome RAM 0 MB** |

### 에디터에 MCP 연결하기

[mcp_config.example.json](mcp_config.example.json)을 에디터의 `mcp_config.json`에 복사하세요:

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
*(Windows에서는 `C:\\PATH\\TO\\muse2grid\\.venv\\Scripts\\python.exe`를 사용하세요.)*

**자연어 프롬프트 예시** *(MCP가 연결되면 에이전트가 모든 도구 스키마를 자동으로 인식하므로 별도의 기술 플래그가 필요 없습니다)*:
- *"Muse2Grid MCP를 사용해서 16:9 비율의 미니멀한 제품 히어로 이미지 4장을 생성하고 `assets/`에 저장해 줘."*
- *"Muse2Grid MCP로 파서, 검증기, 단위 테스트를 병렬로 작성해서 디스크에 바로 저장해 줘."*
- *"Muse2Grid MCP를 사용해서 `logo.png`의 배경을 제거하고 `logo_clean.png`로 저장해 줘."*

---

## PC Bridge — 양방향 원격 Muse 커넥터

Muse2Grid는 **양방향**으로 동작합니다:
- **아웃바운드 (로컬 에이전트 → Muse 풀):** 로컬 IDE/에이전트(Antigravity, Cursor, Claude Code)가 무거운 작업을 최대 6개의 병렬 Muse 워커로 오프로드합니다.
- **인바운드 (원격 / 모바일 Muse → 로컬 PC):** Streamable HTTP MCP 엔드포인트(`/mcp/bridge`, 격리된 `m2g_br_...` Bearer 토큰)를 통해 웹 또는 모바일 `muse.ai`를 로컬 PC에 연결하여, 자리를 비운 상태에서도 파일 조회, 수정 제안, 명령 실행 또는 로컬 코딩 에이전트 작업 예약을 수행할 수 있습니다.

### 주요 보안 및 워크플로 제어
- **원클릭 Cloudflare Quick Tunnel:** 웹 콘솔(**PC Bridge** 탭)에서 임시 `*.trycloudflare.com` HTTPS 터널을 직접 설치하고 켜고 끌 수 있습니다. 포트 포워딩이나 고정 IP가 필요 없습니다.
- **엄격한 폴더 및 시크릿 샌드박스:** 명시적으로 허용된 디렉터리(`allowed_dirs`)만 접근 가능하며, 경로 탐색(`../`) 및 민감 파일(`.env`, `accounts.json`, `pc_bridge.json`, `bridge_handoffs.json`, SSH 키, `.pem`/`.key`, `*cookie*`)은 엔진 수준에서 강제 차단됩니다.
- **실시간 승인 및 모바일 PIN `/approval` 페이지:** 민감한 도구(`write_file`, `run_command`, `dispatch_agent_task`)는 사용자의 실시간 승인을 기다립니다(파일/명령 연속 작업을 위한 시간 제한 승인 옵션 지원). 독립 모바일 `/approval` 페이지(비활성화 또는 PIN 미설정 시 `404`)를 켜면 휴대폰에서 바로 승인하거나 거부할 수 있습니다.
- **L1 비상 킬 스위치:** 웹 콘솔 또는 모바일 `/approval` 페이지에서 원클릭으로 Cloudflare 터널을 즉시 중지하고, PC Bridge를 비활성화하며, 활성 권한/세션을 초기화하고 대기 중인 모든 요청을 거부합니다.
- **에이전트 작업 받은편지함 (`dispatch_agent_task` / `get_agent_task`):** 원격 Muse에서 구조화된 작업을 `data/bridge_tasks.json`에 바로 등록하면, 로컬 에이전트(Antigravity / Cursor 등)가 작업을 가져가 처리한 뒤 결과와 diff 요약을 보고할 수 있습니다.
- **계정 간 세션 인계 (`save_handoff` / `load_handoff`):** 별도의 대화형 확인 없이 구조화된 진행 스냅샷(`project_key`, `summary`, `next_steps`, `active_files`)을 내부 브리지 메타데이터(`data/bridge_handoffs.json`)에 저장하여, 기존 계정이 할당량에 도달해도 새 Muse 계정으로 즉시 작업을 이어갈 수 있습니다.

---

## 파트 2 — 설치, 웹 콘솔 및 Windows 트레이

### 사전 요구 사항

- **Python 3.10+**
- 로컬에 설치된 **Chrome, Chromium 또는 Edge** (CDP로 연결; 필요 시 `.env`의 `MUSE2API_CHROMIUM`으로 경로 지정)
- **선택 사항:** 동영상 썸네일 생성을 위한 PATH 내 `ffmpeg`
- **네트워크:** 거주 지역에서 `muse.ai` 접속이 제한된 경우 VPN에 연결하거나 **계정 풀**에서 계정별 HTTP/SOCKS5 Proxy를 설정하세요.

### 빠른 설치

```bash
git clone https://github.com/wispeldev/muse2grid.git
cd muse2grid
```

- **Windows (PowerShell — 원클릭):**
  ```powershell
  .\setup.ps1
  ```
- **macOS / Linux (원클릭):**
  ```bash
  chmod +x setup.sh && ./setup.sh
  ```

설치 스크립트가 `.venv`를 생성하고 `requirements.txt` + `requirements-mcp.txt`를 설치하며, 강력한 무작위 `m2a_...` API Key가 담긴 `.env` 파일을 자동 생성합니다.

---

### 웹 콘솔 및 단계별 사용법

#### 1. 서버 시작
- **Windows 트레이 (터미널 불필요):** [GitHub Releases](https://github.com/wispeldev/muse2grid/releases)에서 `muse2grid_tray.exe`를 다운로드해 `muse2grid/` 폴더에 넣고 더블클릭하세요. 작업 표시줄 트레이의 어두운 **M** 아이콘을 클릭합니다:
  - `1) Start in Background (Low RAM)` — 헤드리스 Chrome을 백그라운드에서 조용히 시작합니다.
  - `2) Open Panel + Start in Background` — 헤드리스 모드로 시작하고 웹 콘솔을 엽니다.
  - `3) Visible Browser Mode (High RAM)` — 디버깅을 위해 실제 브라우저 창을 표시합니다.
  - `4) Stop Panel and Server` — 서버와 Chrome을 모두 깔끔하게 종료합니다 (0 MB RAM).
  - `5) Session Logs` — 세션 로그 뷰어를 엽니다.
  - `6) Quit` — 서버를 중지하고 트레이 아이콘을 종료합니다.
- **터미널 (Windows / macOS / Linux):**
  ```bash
  # Windows
  .\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 18610

  # macOS / Linux
  .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 18610
  ```

#### 2. 로그인 및 첫 Muse 계정 추가
1. `http://127.0.0.1:18610/admin`을 열고 `.env`에 있는 `MUSE2API_KEY`를 저장합니다.
2. 브라우저에서 원하는 이메일로 [muse.ai](https://muse.ai/)에 로그인합니다.
3. 세션 쿠키를 가져옵니다:
   - **브라우저 확장 프로그램 (원클릭):** `chrome://extensions`(또는 `edge://extensions`)를 열고 **개발자 모드**를 켠 뒤 **압축해제된 확장 프로그램을 로드합니다**를 클릭해 `extension/` 폴더를 선택합니다. `muse.ai`에서 확장 아이콘을 클릭하고 `http://127.0.0.1:18610`과 `m2a_...` API Key를 입력한 뒤 **Read and import**를 클릭합니다.
   - **수동 붙여넣기:** **계정 풀**에서 **+ 계정 추가**를 클릭하고 `hatch_sess=...`(또는 한 줄에 하나씩 `라벨 | hatch_sess=...`)을 붙여넣은 뒤 **계정 가져오기**를 클릭합니다.

#### 3. 안전 할당량 보호 및 자동 세션 유지 설정
**계정 풀**에서 **풀 설정**을 클릭하세요:
- **안전 할당량 보호(Safe Quota Guard):** 기본 **80%**로 활성화되어 있습니다(**5%~100%** 조절 또는 끄기 가능). 임계값에 도달한 계정을 자동으로 **쿨다운**으로 이동해 만료되지 않는 보너스 토큰을 보호하고, 주간 할당량이 초기화되면 자동 복구합니다.
- **자동 세션 유지(Auto Keep-Alive):** 고정 주기 패턴을 피하기 위해 **25~30분마다 무작위 분/초**에 각 활성 계정을 개별적으로 갱신합니다.

#### 4. 플레이그라운드, 출력 폴더, 대기열 및 원클릭 업데이트
- **API 플레이그라운드:** **채팅 및 파일**, **이미지 생성**, **동영상 생성** 섹션을 펼치고 **찾아보기**로 원하는 **출력 폴더**를 선택하세요(플레이그라운드, 미디어 및 파일, 설정 간에 동기화됨).
- **대기열 및 작업:** 활성 대기열 스트립에서 대기 중이거나 실행 중인 작업을 실시간으로 모니터링합니다.
- **사이드바 업데이트:** 좌측 하단의 **앱 업데이트** 카드(실행 시 GitHub 자동 확인)와 **확장 프로그램** 카드(`.zip` 다운로드 + 3단계 새로고침 가이드)를 사용하세요.

![Muse2Grid 사용 가이드](docs/preview-howto.png)

---

## 보안 및 투명성 (Windows 트레이 바이너리)

- **투명한 CI 빌드:** `muse2grid_tray.exe`는 수동으로 커밋되지 않습니다. 모든 릴리스 바이너리는 [`.github/workflows/release.yml`](.github/workflows/release.yml)을 통해 [`tray_rs/`](tray_rs/) 소스에서 GitHub Actions(`windows-latest`)로 직접 컴파일됩니다.
- **SHA-256 및 VirusTotal 검증:** 모든 GitHub 릴리스는 `muse2grid_tray.exe`와 함께 `SHA256SUMS.txt`를 자동 게시하고 바이너리를 **VirusTotal**에 제출하여 릴리스 노트에 검사 리포트 링크를 포함합니다.
  ```powershell
  Get-FileHash .\muse2grid_tray.exe -Algorithm SHA256
  ```
- **SmartScreen 안내:** `muse2grid_tray.exe`는 서명되지 않은 오픈소스 Rust 바이너리이므로 첫 실행 시 Windows SmartScreen에 "알 수 없는 게시자" 경고가 표시될 수 있습니다. 릴리스의 SHA-256 해시를 대조하거나 `cd tray_rs && cargo build --release --locked`로 로컬에서 직접 빌드할 수 있습니다.

---

## FAQ

- **안전 할당량 보호(Safe Quota Guard)는 1B 보너스 토큰을 어떻게 보호하나요?**
  Muse2Grid는 각 계정의 실시간 주간 무료 사용률(%)을 읽어 임계값(기본 **80%**, 5%~100% 설정 가능)에 도달하면 계정을 자동으로 **쿨다운**으로 이동합니다. 이를 통해 만료되지 않는 보너스 토큰 소모를 방지하며, 주간 초기화 후 계정을 자동으로 복귀시킵니다.
- **VPN이나 계정별 Proxy를 사용할 수 있나요?**
  네. 시스템 VPN(`NO_PROXY`에 `127.0.0.1`이 자동 제외되어 로컬 CDP가 끊어지지 않음)을 사용하거나, **계정 풀 → Proxy**에서 계정별로 개별 HTTP/SOCKS5 Proxy를 구성할 수 있습니다.
- **Windows Defender나 VirusTotal에서 `muse2grid_tray.exe`를 가끔 경고하는 이유는 무엇인가요?**
  `muse2grid_tray.exe`는 유료 EV 코드 서명 인증서가 없는 서명되지 않은 오픈소스 Rust 실행 파일이기 때문에 SmartScreen이나 일부 백신 엔진에서 휴리스틱 경고가 뜰 수 있습니다. 모든 릴리스 바이너리는 GitHub Actions에서 `SHA256SUMS.txt` 및 VirusTotal 링크와 함께 투명하게 빌드되며, `cargo build --release --locked`로 직접 컴파일할 수도 있습니다.
- **PC Bridge의 계정 간 세션 인계(Cross-Account Session Handoff)는 어떻게 동작하나요?**
  원격 Muse 계정이 한도에 가까워지면 `save_handoff`를 호출해 구조화된 스냅샷(`project_key`, `summary`, `next_steps`, `active_files`)을 로컬 브리지 메타데이터(`data/bridge_handoffs.json`)에 저장합니다. 이후 새 Muse 계정을 열어 동일한 브리지에 연결하고 `load_handoff`를 호출하면 전체 컨텍스트를 유지한 채 즉시 작업을 이어갈 수 있습니다.
- **macOS와 Linux에서도 Muse2Grid를 실행할 수 있나요?**
  네. FastAPI 백엔드, 웹 콘솔, MCP 서버, PC Bridge 모두 `./setup.sh`와 `uvicorn`을 통해 Windows, macOS, Linux에서 네이티브로 실행됩니다. 선택적 시스템 트레이 래퍼(`muse2grid_tray.exe`)만 Windows 전용입니다.

---

## 문제 해결

- **`401 Invalid or missing API key`:** 콘솔에 입력한 키가 `.env`의 `MUSE2API_KEY`와 일치하는지 확인하세요.
- **브라우저 실행 실패:** `.env`의 `MUSE2API_CHROMIUM`에 Chrome/Chromium/Edge 실행 파일 경로를 지정하세요.
- **지역 / 네트워크 타임아웃:** VPN에 연결하거나 **계정 풀 → Proxy**에서 계정별 HTTP/SOCKS5 Proxy를 설정하세요.
- **다운로드 후 확장 프로그램이 업데이트되지 않음:** Chrome은 압축 해제된 확장 프로그램을 자동 새로고침하지 않으므로 `chrome://extensions`를 열어 **새로고침 (↻)**을 클릭하세요.

## 면책 조항

Muse2Grid는 독립적인 비공식 오픈소스 프로젝트이며 Meta 또는 `muse.ai`와 제휴, 보증 또는 후원 관계가 없습니다. 대상 서비스의 이용 약관에 따라 책임감 있게 사용하세요.

## 라이선스

MIT License — 자세한 내용은 [LICENSE](LICENSE)를 참조하세요.
