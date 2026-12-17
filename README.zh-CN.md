<div align="center">

<img src="docs/muse2grid-logo.jpg" alt="Muse2Grid Logo" width="112" />

<h1>Muse2Grid</h1>

<p><strong>面向 <a href="https://muse.ai/">muse.ai</a> 的双向多账号 MCP 服务器、OpenAI 兼容本地 API 与远程 PC Bridge</strong></p>

<p>
  <strong>出站：</strong>将 Antigravity、Cursor、Claude Code 中的繁重编码、联网研究、图像编辑、视频与文件任务分流到最多 <strong>6 个并发 Muse 工作节点</strong>。<br />
  <strong>入站：</strong>通过一键 Cloudflare Quick Tunnel、目录沙箱与 PIN 实时审批，将网页端或手机端 <code>muse.ai</code> 反向安全连接到你的本地电脑。
</p>

<p>
  🌐 <a href="README.md">English</a> · <a href="README.tr.md">Türkçe</a> · <strong>简体中文</strong> · <a href="README.ja.md">日本語</a> · <a href="README.ko.md">한국어</a> · <a href="README.es.md">Español</a>
</p>

<p>
  <a href="https://github.com/wispeldev/muse2grid/releases/latest">最新版本</a> ·
  <a href="#快速安装">快速开始</a> ·
  <a href="#pc-bridge--双向远程-muse-连接器">PC Bridge</a> ·
  <a href="#faq-常见问答">常见问答</a> ·
  <a href="CHANGELOG.md">更新日志</a>
</p>

<p>
  <a href="https://github.com/wispeldev/muse2grid/releases"><img src="https://img.shields.io/github/v/release/wispeldev/muse2grid?style=flat-square&color=6366f1" alt="最新版本" /></a>
  <a href="https://github.com/wispeldev/muse2grid/stargazers"><img src="https://img.shields.io/github/stars/wispeldev/muse2grid?style=flat-square&color=f59e0b" alt="GitHub Stars" /></a>
  <a href="https://github.com/wispeldev/muse2grid/releases"><img src="https://img.shields.io/github/downloads/wispeldev/muse2grid/total?style=flat-square&color=10b981" alt="总下载量" /></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" /></a>
  <a href="tray_rs/"><img src="https://img.shields.io/badge/Rust-Tray%20App-dea584?style=flat-square&logo=rust&logoColor=black" alt="Rust 托盘应用" /></a>
  <a href="https://modelcontextprotocol.io/"><img src="https://img.shields.io/badge/MCP-6x%20Parallel-10b981?style=flat-square" alt="MCP 6x 并发" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-f59e0b?style=flat-square" alt="MIT 许可证" /></a>
</p>

</div>

![Muse2Grid Banner](docs/muse2grid-banner.jpg)

## 安全与隐私边界

- **100% 本地运行 / 零中转：** 完全运行在你的本地设备（`127.0.0.1:18610`），仅使用你自己的 Muse 账号 —— 无第三方 SaaS 后端、无遥测、无凭证中转。
- **敏感文件硬拦截与目录沙箱：** PC Bridge 仅允许访问白名单目录（`allowed_dirs`）；路径穿越（`../`）及敏感文件（`.env`、`accounts.json`、`pc_bridge.json`、`bridge_handoffs.json`、SSH 密钥、`.pem`/`.key`、`*cookie*`）在引擎层永久硬拦截。
- **实时与手机 PIN `/approval` + L1 熔断开关：** 所有 `write_file`、`run_command` 与 `dispatch_agent_task` 请求都会暂停等待控制台或独立 PIN 保护的移动端 `/approval` 页面审批，并配备一键 **L1 Emergency Stop** 紧急熔断。
- **开源 MIT + GitHub Actions SHA-256 与 VirusTotal：** `muse2grid_tray.exe` 每次发布均由 GitHub Actions 从 [`tray_rs/`](tray_rs/) 透明构建，并附带 `SHA256SUMS.txt` 与 VirusTotal 扫描链接。

---

## 界面预览

<table>
  <tr>
    <td align="center" width="33%">
      <a href="docs/preview-pool.png"><img src="docs/preview-pool.png" alt="账号池" width="100%" /></a><br />
      <sub><strong>账号池</strong> — 在线会话、安全配额保护、冷却池与 30/30 VIP 储备</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-bridge.png"><img src="docs/preview-bridge.png" alt="PC Bridge" width="100%" /></a><br />
      <sub><strong>PC Bridge</strong> — Cloudflare Quick Tunnel、独立令牌与实时审批队列</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-playground.png"><img src="docs/preview-playground.png" alt="API 演练场" width="100%" /></a><br />
      <sub><strong>API 演练场</strong> — 直接调用本地账号池测试对话、图像与视频接口</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="33%">
      <a href="docs/preview-tasks.png"><img src="docs/preview-tasks.png" alt="队列与任务" width="100%" /></a><br />
      <sub><strong>队列与任务</strong> — 实时并发队列栏与可检索任务历史</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-media.png"><img src="docs/preview-media.png" alt="媒体与文件" width="100%" /></a><br />
      <sub><strong>媒体与文件</strong> — 生成图像、视频与工作区文件本地画廊</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-approval-mobile.png"><img src="docs/preview-approval-mobile.png" alt="手机端 /approval" height="240" /></a><br />
      <sub><strong>手机端 <code>/approval</code></strong> — PIN 保护的远程审批与 L1 熔断开关</sub>
    </td>
  </tr>
</table>

> *以上所有界面截图均使用 100% 匿名化演示数据（`example.com` 示例账号、示例目录路径与模拟隧道地址）。*

---

### 为什么选择 Muse2Grid？
- **大幅节省 IDE / Agent Token：** 将批量代码、研究、生图、生视频与文件生成卸载到你的 Muse 账号池；产物直接写入本地磁盘并自动校验，避免撑爆主 Agent 上下文。
- **真正 6 路并发与安全配额保护：** 支持 6 个账号同时并发执行，内置冷却轮换、**5%–100% 安全配额保护**（默认 80%）以及每账号独立 **25–30 分钟随机保活**。
- **极简原生控制：** 附带暗黑 Obsidian 风格 6 语言 Web 控制台（支持 **English, Türkçe, 简体中文, 日本語, 한국어 & Español**）以及约 300 KB 的原生 **Rust** Windows 托盘控制器（停止时 **0 MB Chrome 内存占用**）。

```mermaid
flowchart LR
    A["AI 编辑器<br/>(Antigravity / Cursor / Claude Code)"] -->|"MCP (stdio) / OpenAI API"| B["Muse2Grid<br/>(6x 并发路由)"]
    B -->|"安全配额保护 &<br/>25-30m 随机保活"| C["账号池<br/>(无头 Chrome CDP)"]
    C --> D["muse.ai<br/>(对话 · 图像 · 视频 · 文件)"]
    B -->|"直写磁盘 +<br/>syntax_ok 摘要"| E["本地项目目录"]
```

---

## 第一部分 — MCP 服务器（Antigravity / Cursor / Claude Code）

Muse2Grid 内置专为**并发执行与省 Token** 设计的 Python MCP 服务器（`mcp_server.py`）：长代码与产物文件会直接写入磁盘并自动校验（`syntax_ok`、`defs`、JSON/ZIP 检查），主 Agent 仅接收精简元数据。

### MCP 工具一览

| 工具 | 用途 | 核心能力 |
|---|---|---|
| `muse_chat` | 对话、代码、联网搜索、识图与文件生成 | 单任务或 **最多 6 路并发**（`prompts=[...]`），智能 `input_paths`（支持行切片 `file.py:10-50`、图片/PDF/代码原生上传），零拷贝 `download_dir` + 安全 `extract_zip`，`save_path` 自动执行 Python `compile()` / JSON 校验 |
| `muse_image` | 图像生成与编辑 | 单次生成 1–4 张或最多 8 路并发（`prompts=[...]`）；支持 `reference_paths` 参考图编辑（如抠图、换风格）；直写 `save_path` |
| `muse_video` | 带原生音频的视频生成 | 异步生成 `16:9` / `9:16` 视频，支持 `reference_paths` 参考图；通过 `muse_task` 非阻塞轮询 |
| `muse_status` | 账号池与队列健康检查 | 返回可用/冷却/VIP 数量、并发上限（6）、安全配额阈值与最近媒体 |
| `muse_task` | 长任务轮询 | 在 MCP 超时限制内安全轮询对话/图像/视频任务，完成后自动落盘 |

### 支持的文件上传与下载（`muse_chat`）

| 方向 | 支持格式 | 限制与说明 |
|---|---|---|
| **上传（`input_paths`）** | 图像（`.png`, `.jpg`, `.webp`, `.gif`, `.heic`, `.avif`）、文档（`.pdf`, `.doc`, `.docx`）、视频（`.mp4`, `.mov`, `.webm`）、80+ 代码/文本后缀 | 最多 **10 个文件**，单文件 **≤ 40 MiB**，**PDF ≤ 9 页**，**视频 ≤ 120 秒**；支持行切片（`path/to/file.py:10-80`） |
| **下载（`download_dir`）** | Muse 生成的任意工作区文件（`.zip`, `.pdf`, `.docx`, `.xlsx`, `.pptx`, `.py`, `.json`, `.csv`, 音频、图片） | 零拷贝直接移入项目目录 + 安全 `extract_zip=true`（防 Zip Slip 与 Zip Bomb） |

### 实测基准结果

在本地 Windows 11 主机实测（无头 Chrome、8 账号池、`muse2grid v2.0.0`）：

| 测试场景 | 工具 | 结果 | 实测耗时 | 验证产物 |
|---|---|---|---|---|
| **4 路并发批量任务**（代码行切片 + 识图 + ZIP 下载解压 + 159 行 Python 模块直写磁盘） | `muse_chat` (`max_parallel=4`) | **4 / 4 通过** | **1 分 35 秒** | `calc.py` (`fib(10)=55`)、`meta.json`、`rate_limiter.py` (`syntax_ok: true`, 自测 `EXIT=0`) |
| **实时联网搜索**（最新稳定版 Rust 与 Python 及官方来源） | `muse_chat` | **通过** | **39 秒** | 准确版本号 + 官方发布链接 |
| **图像视觉识别**（`input_paths`） | `muse_chat` | **通过** | **35 秒** | 精准识别图标、配色与文字 |
| **文生图**（1600×1600 PNG） | `muse_image` | **通过** | **42 秒** | 1600×1600 高清 PNG（1.1 MB）落盘 |
| **参考图编辑**（冷标签页去背景） | `muse_image` (`reference_paths`) | **通过** | **46 秒** | 干净的 1600×1600 抠图 PNG（112 KB） |
| **系统资源占用**（Rust 托盘空闲 / 已停止） | `muse2grid_tray.exe` | **通过** | 即时 | 约 300 KB 可执行文件，托盘 ~12 MB，停止时 **0 MB Chrome 内存** |

### 将 MCP 接入你的编辑器

将 [mcp_config.example.json](mcp_config.example.json) 复制到编辑器的 `mcp_config.json`：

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
*（Windows 请将路径改为 `C:\\PATH\\TO\\muse2grid\\.venv\\Scripts\\python.exe`。）*

**自然语言调用示例** *（接入 MCP 后，你的 Agent 已自动了解所有工具参数，无需手写技术参数）*：
- *“使用 Muse2Grid MCP 并发生成 4 张 16:9 极简产品主图，并保存到 `assets/` 目录。”*
- *“使用 Muse2Grid MCP 并发编写 parser、validator 和单元测试文件，直接写入磁盘。”*
- *“使用 Muse2Grid MCP 去除 `logo.png` 的背景，并保存为 `logo_clean.png`。”*

---

## PC Bridge — 双向远程 Muse 连接器

Muse2Grid 现已支持**双向工作流**：
- **出站（本地 Agent → Muse 账号池）：** 将 Antigravity、Cursor、Claude Code 中的繁重任务分发给最多 6 个并发 Muse 节点。
- **入站（远程 / 移动端 Muse → 本地电脑）：** 通过 Streamable HTTP MCP 端点（`/mcp/bridge`，独立 `m2g_br_...` Bearer 令牌）将网页端或手机端的 `muse.ai` 反向连接到你的本地电脑 —— 即使不在电脑前，也能查看文件、发起修改、执行命令或向本地 Agent 派发任务。

### 核心安全与协作机制
- **一键 Cloudflare Quick Tunnel：** 在 Web 控制台（**PC Bridge** 标签页）一键安装并启停临时 `*.trycloudflare.com` HTTPS 隧道，无需端口映射或公网 IP。
- **严格目录与敏感文件沙箱：** 仅允许访问白名单目录（`allowed_dirs`）；底层硬拦截路径穿越（`../`）及敏感文件（`.env`、`accounts.json`、`pc_bridge.json`、`bridge_handoffs.json`、SSH 密钥、`.pem`/`.key`、`*cookie*`）。
- **实时审批与手机 PIN `/approval` 页面：** 敏感工具（`write_file`、`run_command`、`dispatch_agent_task`）默认挂起等待实时审批（支持限时授权）。开启独立 PIN 保护的移动端 `/approval` 页面（关闭或未设 PIN 时严格返回 `404`），随时在手机端一键批准或拒绝。
- **L1 紧急熔断开关（Kill Switch）：** 在 Web 控制台或手机 `/approval` 页面一键触发，立即切断 Cloudflare 隧道、关闭 PC Bridge、清空活跃会话与限时授权，并拒绝所有待审批请求。
- **Agent 任务收件箱（`dispatch_agent_task` / `get_agent_task`）：** 从远程 Muse 向本地编程 Agent（如 Antigravity / Cursor）派发结构化任务（存储于 `data/bridge_tasks.json`），并随时查询执行结果与 diff 摘要。
- **跨账号会话交接（`save_handoff` / `load_handoff`）：** 无需交互审批即可将项目进度快照（`project_key`、`summary`、`next_steps`、`active_files`）保存在内部桥接元数据（`data/bridge_handoffs.json`）中，前一个 Muse 账号触达配额后，新账号可秒级无缝续接上下文。

---

## 第二部分 — 安装、Web 控制台与 Windows 托盘

### 运行前提

- **Python 3.10+**
- 本地已安装 **Chrome、Chromium 或 Edge**（通过 CDP 驱动；如需自定义路径可在 `.env` 中设置 `MUSE2API_CHROMIUM`）
- **可选：** `ffmpeg`（用于生成视频缩略图）
- **网络：** 若所在地区无法直连 `muse.ai`，请连接 VPN 或在**账号池**中为账号单独配置 HTTP/SOCKS5 代理。

### 快速安装

```bash
git clone https://github.com/wispeldev/muse2grid.git
cd muse2grid
```

- **Windows（PowerShell 一键安装）：**
  ```powershell
  .\setup.ps1
  ```
- **macOS / Linux（一键安装）：**
  ```bash
  chmod +x setup.sh && ./setup.sh
  ```

安装脚本会自动创建 `.venv`、安装 `requirements.txt` 与 `requirements-mcp.txt`，并生成含高强度随机 `m2a_...` API Key 的 `.env` 文件。

---

### Web 控制台与分步使用

#### 1. 启动服务
- **Windows 系统托盘（无终端窗口）：** 从 [GitHub Releases](https://github.com/wispeldev/muse2grid/releases) 下载 `muse2grid_tray.exe`，放入 `muse2grid/` 目录并双击运行。点击右下角暗色 **M** 图标：
  - `1) Start in Background (Low RAM)` —— 静默启动无头 Chrome，内存占用最低。
  - `2) Open Panel + Start in Background` —— 无头模式启动并自动打开 Web 控制台。
  - `3) Visible Browser Mode (High RAM)` —— 打开可见浏览器窗口，便于调试或登录验证。
  - `4) Stop Panel and Server` —— 彻底关闭服务与 Chrome（0 MB 内存）。
  - `5) Session Logs` —— 查看当前会话日志。
  - `6) Quit` —— 关闭服务并退出托盘。
- **终端启动（Windows / macOS / Linux）：**
  ```bash
  # Windows
  .\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 18610

  # macOS / Linux
  .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 18610
  ```

#### 2. 登录并导入首个 Muse 账号
1. 打开 `http://127.0.0.1:18610/admin`，填入 `.env` 中的 `MUSE2API_KEY` 并保存。
2. 在浏览器中使用任意邮箱登录 [muse.ai](https://muse.ai/)。
3. 导入会话 Cookie：
   - **浏览器扩展（一键导入）：** 打开 `chrome://extensions`（或 `edge://extensions`），开启**开发者模式**，点击**加载已解压的扩展程序**并选择 `extension/` 目录。在 `muse.ai` 页面点击扩展图标，填入 `http://127.0.0.1:18610` 与 `m2a_...` API Key，点击**读取并导入**。
   - **手动粘贴：** 在**账号池 → + 添加账号**中粘贴 `hatch_sess=...`（支持批量每行 `标签 | hatch_sess=...`）并点击导入。

#### 3. 配置安全配额保护与自动保活
在**账号池 → 账号池设置**中：
- **安全配额保护：** 默认开启且阈值为 **80%**（支持 **5%–100%** 自由调节或关闭）。周配额达到阈值后自动移入**冷却中**，保护永久赠送 Token，周配额重置后自动恢复。
- **自动保活：** 每个活跃账号独立按 **25–30 分钟随机分钟与随机秒数**自动刷新，避免固定间隔特征。

#### 4. API 演练场、输出目录、队列与一键更新
- **API 演练场：** 展开**对话与文件**、**图像生成**或**视频生成**面板，点击**浏览**自定义全局输出目录（与媒体库、系统设置联动）。
- **队列与任务：** 在实时队列栏监控排队与运行中的任务。
- **左下角更新卡片：** 支持**应用更新**（打开面板自动检查 GitHub 新版本）与**浏览器扩展**（下载 `.zip` 并弹出 3 步重载指引）。

![Muse2Grid 使用指南](docs/preview-howto.png)

---

## 安全与透明（Windows 托盘程序）

- **透明 CI 构建：** `muse2grid_tray.exe` 从不手动提交，每个发布版本均由 GitHub Actions（`windows-latest`）通过 [`.github/workflows/release.yml`](.github/workflows/release.yml) 直接从 [`tray_rs/`](tray_rs/) 源码编译生成。
- **SHA-256 与 VirusTotal 校验：** 每次发布都会自动附带 `SHA256SUMS.txt` 并提交至 **VirusTotal** 扫描，报告链接直接展示在 Release 说明中：
  ```powershell
  Get-FileHash .\muse2grid_tray.exe -Algorithm SHA256
  ```
- **SmartScreen 提示：** 由于 `muse2grid_tray.exe` 是未签名的开源 Rust 二进制文件，Windows SmartScreen 首次运行可能弹窗提示。你可以核对 SHA-256，或本地运行 `cd tray_rs && cargo build --release --locked` 自行编译。

---

## FAQ 常见问答

- **安全配额保护如何保护我的 1B 永久赠送 Token？**
  Muse2Grid 实时读取每个账号的每周免费额度使用率；达到设定阈值（默认 **80%**，可在 5%–100% 间调节）时自动将其移入**冷却中**，避免消耗永久赠送 Token，待周配额重置后自动恢复。
- **是否支持 VPN 或按账号单独配置代理？**
  支持。既可直接配合系统 VPN 使用（`NO_PROXY` 会自动排除 `127.0.0.1` 确保本地 CDP 不受影响），也可以在**账号池 → 代理**中为每个账号单独配置 HTTP/SOCKS5 代理。
- **为什么 Windows Defender 或 VirusTotal 有时会提示 `muse2grid_tray.exe` 风险？**
  `muse2grid_tray.exe` 是未购买商业 EV 代码签名证书的开源 Rust 可执行文件，因此容易触发 SmartScreen 或部分杀毒引擎的启发式误报。每次发布均在 GitHub Actions 透明编译并提供 `SHA256SUMS.txt` 与 VirusTotal 报告，也可本地运行 `cargo build --release --locked` 自行构建。
- **PC Bridge 的跨账号会话交接如何使用？**
  当前远程 Muse 账号接近配额时，调用 `save_handoff` 即可将项目进度快照（`project_key`、`summary`、`next_steps`、`active_files`）写入本地桥接元数据（`data/bridge_handoffs.json`）；切换新 Muse 账号连接同一 Bridge 后调用 `load_handoff` 即可秒级恢复上下文。
- **Muse2Grid 是否支持 macOS 和 Linux？**
  支持。FastAPI 后端、Web 控制台、MCP 服务器与 PC Bridge 均可通过 `./setup.sh` 与 `uvicorn` 原生运行在 Windows、macOS 和 Linux 上；仅可选的系统托盘外壳（`muse2grid_tray.exe`）为 Windows 专用。

---

## 常见问题

- **`401 Invalid or missing API key`：** 确认控制台输入的 API Key 与 `.env` 中的 `MUSE2API_KEY` 一致。
- **浏览器无法启动：** 在 `.env` 中通过 `MUSE2API_CHROMIUM` 指定 Chrome/Chromium/Edge 路径。
- **地区限制 / 网络超时：** 请连接 VPN，或在**账号池 → 代理**中为账号配置 HTTP/SOCKS5 代理。
- **扩展下载后未生效：** Chrome 不会自动重载本地解压扩展，请打开 `chrome://extensions` 点击**刷新 (↻)**。

## 免责声明

Muse2Grid 为独立开源社区项目，与 Meta 或 `muse.ai` 无任何官方关联、背书或赞助关系。请在遵守目标服务条款的前提下合理使用。

## 许可证

MIT License — 详见 [LICENSE](LICENSE)。
