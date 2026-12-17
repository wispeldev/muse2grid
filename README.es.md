<div align="center">

<img src="docs/muse2grid-logo.jpg" alt="Muse2Grid Logo" width="112" />

<h1>Muse2Grid</h1>

<p><strong>Servidor MCP Multi-Cuenta Bidireccional, API Local Compatible con OpenAI y PC Bridge Remoto para <a href="https://muse.ai/">muse.ai</a></strong></p>

<p>
  <strong>Salida (Outbound):</strong> Delega tareas pesadas de programación, investigación, edición de imágenes, video y archivos desde Antigravity, Cursor o Claude Code hasta en <strong>6 workers paralelos de Muse</strong>.<br />
  <strong>Entrada (Inbound):</strong> Conecta <code>muse.ai</code> web o móvil de vuelta a tu PC local mediante un Cloudflare Quick Tunnel en 1 clic con aislamiento de carpetas y aprobación en vivo protegida por PIN.
</p>

<p>
  🌐 <a href="README.md">English</a> · <a href="README.tr.md">Türkçe</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a> · <a href="README.ko.md">한국어</a> · <strong>Español</strong>
</p>

<p>
  <a href="https://github.com/wispeldev/muse2grid/releases/latest">Última versión</a> ·
  <a href="#instalación-rápida">Inicio rápido</a> ·
  <a href="#pc-bridge--conector-remoto-bidireccional-para-muse">PC Bridge</a> ·
  <a href="#faq">FAQ</a> ·
  <a href="CHANGELOG.md">Changelog</a>
</p>

<p>
  <a href="https://github.com/wispeldev/muse2grid/releases"><img src="https://img.shields.io/github/v/release/wispeldev/muse2grid?style=flat-square&color=6366f1" alt="Última versión" /></a>
  <a href="https://github.com/wispeldev/muse2grid/stargazers"><img src="https://img.shields.io/github/stars/wispeldev/muse2grid?style=flat-square&color=f59e0b" alt="GitHub Stars" /></a>
  <a href="https://github.com/wispeldev/muse2grid/releases"><img src="https://img.shields.io/github/downloads/wispeldev/muse2grid/total?style=flat-square&color=10b981" alt="Descargas totales" /></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" /></a>
  <a href="tray_rs/"><img src="https://img.shields.io/badge/Rust-Tray%20App-dea584?style=flat-square&logo=rust&logoColor=black" alt="Rust Tray App" /></a>
  <a href="https://modelcontextprotocol.io/"><img src="https://img.shields.io/badge/MCP-6x%20Parallel-10b981?style=flat-square" alt="MCP 6x Parallel" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-f59e0b?style=flat-square" alt="Licencia MIT" /></a>
</p>

</div>

![Muse2Grid Banner](docs/muse2grid-banner.jpg)

## Límites de Seguridad y Privacidad

- **100% Local / Cero Intermediarios:** Se ejecuta íntegramente en tu propia máquina (`127.0.0.1:18610`) con tus propias cuentas de Muse — sin backend SaaS de terceros, telemetría ni retransmisión de credenciales.
- **Secretos Bloqueados y Sandbox de Carpetas:** PC Bridge solo accede a las carpetas explícitamente permitidas (`allowed_dirs`); el recorrido de rutas (`../`) y los archivos sensibles (`.env`, `accounts.json`, `pc_bridge.json`, `bridge_handoffs.json`, claves SSH, `.pem`/`.key`, `*cookie*`) están bloqueados de forma estricta a nivel de motor.
- **Aprobación en Vivo y Móvil `/approval` con PIN + Interruptor L1:** Cada llamada a `write_file`, `run_command` y `dispatch_agent_task` se pausa para aprobación en tiempo real en la Consola Web o en la página móvil independiente `/approval` protegida por PIN, respaldada por una **Parada de emergencia L1** en 1 clic.
- **Código Abierto MIT + SHA-256 en GitHub Actions y VirusTotal:** `muse2grid_tray.exe` se compila de forma transparente en GitHub Actions desde [`tray_rs/`](tray_rs/) con `SHA256SUMS.txt` publicados y enlaces de análisis de VirusTotal en cada lanzamiento.

---

## Vista Previa de la Interfaz

<table>
  <tr>
    <td align="center" width="33%">
      <a href="docs/preview-pool.png"><img src="docs/preview-pool.png" alt="Pool de Cuentas" width="100%" /></a><br />
      <sub><strong>Pool de Cuentas</strong> — Sesiones activas, Protección de cuota, Enfriamiento y reserva 30/30 VIP</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-bridge.png"><img src="docs/preview-bridge.png" alt="PC Bridge" width="100%" /></a><br />
      <sub><strong>PC Bridge</strong> — Cloudflare Quick Tunnel, tokens aislados y cola de aprobaciones en vivo</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-playground.png"><img src="docs/preview-playground.png" alt="API Playground" width="100%" /></a><br />
      <sub><strong>API Playground</strong> — Prueba endpoints de Chat, Imagen y Video directamente contra tu pool</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="33%">
      <a href="docs/preview-tasks.png"><img src="docs/preview-tasks.png" alt="Cola y Tareas" width="100%" /></a><br />
      <sub><strong>Cola y Tareas</strong> — Barra de cola paralela en tiempo real e historial buscable de tareas</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-media.png"><img src="docs/preview-media.png" alt="Medios y Archivos" width="100%" /></a><br />
      <sub><strong>Medios y Archivos</strong> — Galería de imágenes, videos y archivos generados en el espacio de trabajo</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-approval-mobile.png"><img src="docs/preview-approval-mobile.png" alt="Móvil /approval" height="240" /></a><br />
      <sub><strong>Móvil <code>/approval</code></strong> — Aprobación desde el teléfono con PIN e Interruptor de Emergencia L1</sub>
    </td>
  </tr>
</table>

> *Todas las capturas anteriores usan datos de demostración 100% anonimizados (cuentas `example.com`, rutas de proyecto de ejemplo y URLs de túnel simuladas).*

---

### ¿Por qué Muse2Grid?
- **Ahorra Tokens en tu IDE / Agente:** Delega generación masiva de código, investigación, creación de imágenes/video y síntesis de archivos a tu propio pool de cuentas de Muse — los resultados se escriben directamente en disco para que tu agente principal consuma el mínimo contexto.
- **Paralelismo Real 6x y Protección Segura de Cuota:** Ejecuta hasta 6 cuentas de Muse simultáneamente con rotación automática a enfriamiento, **Protección segura de cuota del 5%–100%** (80% por defecto) y keep-alive aleatorio cada **25–30 min**.
- **Control Nativo Sin Ruido:** Incluye una Consola Web con tema Obsidian (English, Türkçe, 简体中文, 日本語, 한국어 y Español) y un controlador nativo en **Rust** para la bandeja de Windows de ~300 KB (0 MB de RAM en Chrome cuando está detenido).

```mermaid
flowchart LR
    A["Editor IA<br/>(Antigravity / Cursor / Claude Code)"] -->|"MCP (stdio) / API OpenAI"| B["Muse2Grid<br/>(Enrutador Paralelo 6x)"]
    B -->|"Protección de Cuota y<br/>Keep-Alive 25-30m"| C["Pool de Cuentas<br/>(Headless Chrome CDP)"]
    C --> D["muse.ai<br/>(Chat · Imagen · Video · Archivos)"]
    B -->|"Escritura Directa en Disco +<br/>Metadatos syntax_ok"| E["Tu Carpeta de Proyecto"]
```

---

## Parte 1 — Servidor MCP (Antigravity / Cursor / Claude Code)

Muse2Grid incluye un servidor MCP nativo en Python (`mcp_server.py`) diseñado para **ejecución paralela y eficiencia de tokens**: las salidas extensas de código y archivos del espacio de trabajo se escriben directamente en disco y se verifican automáticamente (`syntax_ok`, `defs`, comprobaciones JSON/ZIP) para que tu agente principal reciba metadatos compactos en lugar de gastar miles de tokens de contexto.

### Referencia de Herramientas MCP

| Herramienta | Propósito | Capacidades Clave |
|---|---|---|
| `muse_chat` | Texto, código, búsqueda web, visión y generación de archivos | Individual o **hasta 6 workers paralelos** (`prompts=[...]`), `input_paths` inteligente (recorte de líneas `file.py:10-50`, texto en línea, subida nativa de imagen/PDF/código), `download_dir` sin copias + `extract_zip` seguro, `save_path` con verificación automática `compile()` de Python / JSON |
| `muse_image` | Generación y edición de imágenes | Genera 1–4 imágenes o hasta 8 prompts en paralelo (`prompts=[...]`); edita imágenes existentes mediante `reference_paths` (ej. eliminación de fondo, cambio de estilo); guarda directamente en `save_path` |
| `muse_video` | Generación de video con audio | Generación asíncrona de video `16:9` / `9:16` con `reference_paths` opcional; seguimiento no bloqueante por ID de tarea mediante `muse_task` |
| `muse_status` | Comprobación de salud del pool y la cola | Devuelve conteos de cuentas activas/ejecutables/en enfriamiento/VIP, límite de concurrencia (6), umbral semanal y medios recientes |
| `muse_task` | Seguimiento de tareas de larga duración | Consulta una o varias tareas de chat/imagen/video de forma segura bajo los límites de tiempo del host MCP y guarda los resultados completados en disco |

### Subidas y Descargas de Archivos Soportadas (`muse_chat`)

| Dirección | Formatos Soportados | Límites y Notas |
|---|---|---|
| **Subida (`input_paths`)** | Imágenes (`.png`, `.jpg`, `.webp`, `.gif`, `.heic`, `.avif`), Documentos (`.pdf`, `.doc`, `.docx`), Video (`.mp4`, `.mov`, `.webm`), más de 80 extensiones de código/texto | Hasta **10 archivos**, **40 MiB/archivo**, **PDF ≤ 9 páginas**, **Video ≤ 120s**; admite recorte por líneas (`path/to/file.py:10-80`) |
| **Descarga (`download_dir`)** | Cualquier tarjeta de archivo generada por Muse (`.zip`, `.pdf`, `.docx`, `.xlsx`, `.pptx`, `.py`, `.json`, `.csv`, audio, imágenes) | Movimiento directo sin copias a tu carpeta de proyecto + `extract_zip=true` seguro (protegido contra Zip Slip y Zip Bomb) |

### Resultados de Pruebas Reales Verificadas

Medido en un equipo local real con Windows 11 (Chrome headless, pool de 8 cuentas, `muse2grid v2.0.0`):

| Escenario de Prueba | Herramienta | Resultado | Tiempo Medido | Salida Verificada |
|---|---|---|---|---|
| **Lote Paralelo de 4 Workers** (recorte de código + visión + descarga/extracción ZIP + módulo Python de 159 líneas a disco) | `muse_chat` (`max_parallel=4`) | **4 / 4 PASS** | **1m 35s** | `calc.py` (`fib(10)=55`), `meta.json`, `rate_limiter.py` (`syntax_ok: true`, autoprueba `EXIT=0`) |
| **Búsqueda Web en Vivo** (últimas versiones estables de Rust y Python con fuentes) | `muse_chat` | **PASS** | **39s** | Versiones actuales precisas + enlaces oficiales de lanzamiento |
| **Subida de Imagen para Visión** (`input_paths`) | `muse_chat` | **PASS** | **35s** | Leyó el glifo del icono, colores y etiqueta textualmente |
| **Generación Texto-a-Imagen** (PNG 1600×1600) | `muse_image` | **PASS** | **42s** | PNG fotorrealista de 1600×1600 (1.1 MB) guardado en disco |
| **Edición de Imagen de Referencia** (eliminación de fondo en pestaña fría) | `muse_image` (`reference_paths`) | **PASS** | **46s** | PNG limpio aislado de 1600×1600 (112 KB) |
| **Huella del Sistema** (Rust Tray inactivo / detenido) | `muse2grid_tray.exe` | **PASS** | Instantáneo | Binario ~300 KB, ~12 MB RAM de bandeja, **0 MB RAM de Chrome** al detener |

### Conecta MCP a tu Editor

Copia [mcp_config.example.json](mcp_config.example.json) en el archivo `mcp_config.json` de tu editor:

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
*(En Windows, usa `C:\\PATH\\TO\\muse2grid\\.venv\\Scripts\\python.exe`.)*

**Ejemplos de prompts en lenguaje natural** *(una vez conectado MCP, tu agente ya conoce todos los esquemas de herramientas — sin banderas técnicas)*:
- *"Usando Muse2Grid MCP, genera 4 imágenes hero minimalistas de producto en 16:9 y guárdalas en `assets/`."*
- *"Usa Muse2Grid MCP para escribir el parser, el validador y las pruebas unitarias en paralelo directamente en disco."*
- *"Usa Muse2Grid MCP para quitar el fondo de `logo.png` y guarda el resultado como `logo_clean.png`."*

---

## PC Bridge — Conector Remoto Bidireccional para Muse

Muse2Grid funciona en **ambas direcciones**:
- **Salida (Agentes Locales → Pool de Muse):** Tu IDE/agente local (Antigravity, Cursor, Claude Code) delega tareas pesadas hasta a 6 workers paralelos de Muse.
- **Entrada (Muse Remoto / Móvil → PC Local):** Conecta `muse.ai` (en web o móvil) de vuelta a tu PC local mediante un endpoint MCP HTTP Streamable (`/mcp/bridge`, tokens Bearer aislados `m2g_br_...`) para inspeccionar archivos, proponer ediciones, ejecutar comandos o encolar tareas para tu agente local de programación — incluso lejos de tu escritorio.

### Controles Clave de Seguridad y Flujo de Trabajo
- **Cloudflare Quick Tunnel en 1 Clic:** Instala y activa un túnel HTTPS temporal `*.trycloudflare.com` directamente desde la Consola Web (pestaña **PC Bridge**) — sin abrir puertos ni IP estática.
- **Sandbox Estricto de Carpetas y Secretos:** Solo directorios explícitamente permitidos (`allowed_dirs`); el recorrido de rutas (`../`) y archivos sensibles (`.env`, `accounts.json`, `pc_bridge.json`, `bridge_handoffs.json`, claves SSH, `.pem`/`.key`, `*cookie*`) están bloqueados a nivel de motor.
- **Aprobación en Vivo y Página Móvil `/approval` con PIN:** Las herramientas sensibles (`write_file`, `run_command`, `dispatch_agent_task`) se pausan para aprobación humana en tiempo real (con concesiones temporales opcionales para ráfagas de archivos/comandos). Activa la página móvil independiente `/approval` protegida por PIN (`404` cuando está desactivada o sin PIN) para aprobar o rechazar desde tu teléfono.
- **Interruptor de Emergencia L1:** Un clic (en la Consola Web o en la página móvil `/approval`) detiene inmediatamente el túnel de Cloudflare, deshabilita PC Bridge, borra sesiones/concesiones activas y rechaza todas las solicitudes pendientes.
- **Bandeja de Tareas de Agentes (`dispatch_agent_task` / `get_agent_task`):** Encola tareas estructuradas desde Muse remoto directamente en `data/bridge_tasks.json` para que tu agente local (ej. Antigravity / Cursor) las recoja y devuelva resultados y resúmenes de cambios.
- **Traspaso de Sesión entre Cuentas (`save_handoff` / `load_handoff`):** Guarda instantáneas estructuradas de progreso (`project_key`, `summary`, `next_steps`, `active_files`) en metadatos internos del puente (`data/bridge_handoffs.json`) sin diálogos interactivos, para que una nueva cuenta de Muse retome el trabajo al instante cuando la cuenta anterior alcance su cuota.

---

## Parte 2 — Instalación, Consola Web y Bandeja de Windows

### Requisitos Previos

- **Python 3.10+**
- **Chrome, Chromium o Edge** instalado localmente (usado vía CDP; sobrescribe la ruta con `MUSE2API_CHROMIUM` en `.env` si es necesario)
- **Opcional:** `ffmpeg` en el PATH para miniaturas de video
- **Red:** Si `muse.ai` tiene restricción regional en tu país, conéctate mediante VPN o configura un proxy HTTP/SOCKS5 por cuenta en **Pool de Cuentas**.

### Instalación Rápida

```bash
git clone https://github.com/wispeldev/muse2grid.git
cd muse2grid
```

- **Windows (PowerShell — Un clic):**
  ```powershell
  .\setup.ps1
  ```
- **macOS / Linux (Un clic):**
  ```bash
  chmod +x setup.sh && ./setup.sh
  ```

El script de instalación crea `.venv`, instala `requirements.txt` + `requirements-mcp.txt` y genera `.env` con una API Key aleatoria segura `m2a_...`.

---

### Consola Web y Uso Paso a Paso

#### 1. Inicia el Servidor
- **Bandeja de Windows (Sin Terminal):** Descarga `muse2grid_tray.exe` desde [GitHub Releases](https://github.com/wispeldev/muse2grid/releases), colócalo dentro de tu carpeta `muse2grid/` y haz doble clic. Haz clic en el icono oscuro **M** en la bandeja de la barra de tareas:
  - `1) Start in Background (Low RAM)` — inicia Chrome headless silenciosamente.
  - `2) Open Panel + Start in Background` — inicia modo headless y abre la consola web.
  - `3) Visible Browser Mode (High RAM)` — abre la ventana del navegador en vivo para depuración.
  - `4) Stop Panel and Server` — apaga limpiamente tanto el servidor como Chrome (0 MB RAM).
  - `5) Session Logs` — abre el visor de logs de sesión.
  - `6) Quit` — detiene el servidor y cierra el icono de la bandeja.
- **Terminal (Windows / macOS / Linux):**
  ```bash
  # Windows
  .\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 18610

  # macOS / Linux
  .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 18610
  ```

#### 2. Inicia Sesión y Añade tu Primera Cuenta de Muse
1. Abre `http://127.0.0.1:18610/admin` y guarda tu `MUSE2API_KEY` desde `.env`.
2. Inicia sesión en [muse.ai](https://muse.ai/) en tu navegador con cualquier proveedor de correo.
3. Importa tu cookie de sesión:
   - **Extensión del navegador (1 clic):** Abre `chrome://extensions` (o `edge://extensions`), activa el **Modo de desarrollador**, haz clic en **Cargar descomprimida** y selecciona `extension/`. Haz clic en el icono de la extensión en `muse.ai`, introduce `http://127.0.0.1:18610` y tu API Key `m2a_...`, y pulsa **Read and import**.
   - **Pegado manual:** Haz clic en **+ Añadir cuenta** en **Pool de Cuentas**, pega `hatch_sess=...` (o en lote `etiqueta | hatch_sess=...` una por línea) y haz clic en **Importar cuentas**.

#### 3. Configura la Protección Segura de Cuota y Keep-Alive
Haz clic en **Ajustes del Pool** en **Pool de Cuentas**:
- **Protección segura de cuota:** Activada por defecto al **80%** (configurable del **5% al 100%**, o desactivable). Mueve automáticamente las cuentas que alcancen el umbral a **Enfriamiento** para proteger los tokens de bonificación sin caducidad, y las restaura al reiniciarse la cuota semanal.
- **Keep-Alive automático:** Renueva cada cuenta activa de forma independiente en un **minuto y segundo aleatorios cada 25–30 minutos** para evitar patrones fijos.

#### 4. Playground, Carpeta de Salida, Cola y Actualizaciones en 1 Clic
- **API Playground:** Despliega **Chat y Archivos**, **Generación de imágenes** o **Generación de video** y elige cualquier **Carpeta de salida** con **Examinar** (sincronizada entre Playground, Medios y Archivos y Configuración).
- **Cola y Tareas:** Supervisa en vivo las tareas en cola y en ejecución desde la barra de Cola activa.
- **Actualizaciones en barra lateral:** Usa la tarjeta inferior izquierda **Actualizar app** (comprueba GitHub automáticamente al arrancar) y la tarjeta **Extensión** (descarga `.zip` y abre la guía de recarga en 3 pasos).

![Guía de uso de Muse2Grid](docs/preview-howto.png)

---

## Seguridad y Transparencia (Binario de Bandeja para Windows)

- **Compilaciones CI Transparentes:** `muse2grid_tray.exe` nunca se sube manualmente al repositorio. Cada binario de lanzamiento se compila directamente en GitHub Actions (`windows-latest`) desde [`tray_rs/`](tray_rs/) mediante [`.github/workflows/release.yml`](.github/workflows/release.yml).
- **Verificación SHA-256 y VirusTotal:** Cada GitHub Release publica automáticamente `SHA256SUMS.txt` junto a `muse2grid_tray.exe` y envía el binario a **VirusTotal**, incrustando el enlace directo al informe de análisis en las notas de la versión.
  ```powershell
  Get-FileHash .\muse2grid_tray.exe -Algorithm SHA256
  ```
- **Nota sobre SmartScreen:** Dado que `muse2grid_tray.exe` es un binario Rust de código abierto sin firma comercial, Windows SmartScreen puede mostrar un aviso de «Editor desconocido» la primera vez que lo ejecutes. Verifica el hash SHA-256 frente a la Release o compílalo localmente con `cd tray_rs && cargo build --release --locked`.

---

## FAQ

- **¿Cómo protege la Protección segura de cuota mis tokens de bonificación 1B?**
  Muse2Grid lee en vivo el porcentaje semanal de nivel gratuito de cada cuenta y la mueve automáticamente a **Enfriamiento** cuando alcanza tu umbral (por defecto **80%**, ajustable del 5% al 100%). Así evita consumir los tokens de bonificación sin caducidad y restaura la cuenta automáticamente tras el reinicio semanal.
- **¿Puedo usar una VPN o proxies individuales por cuenta?**
  Sí. Muse2Grid funciona con una VPN del sistema (con `NO_PROXY` excluyendo automáticamente `127.0.0.1` para que CDP local nunca falle) o con proxies HTTP/SOCKS5 individuales configurados por cuenta en **Pool de Cuentas → Proxy**.
- **¿Por qué Windows Defender o VirusTotal a veces marca `muse2grid_tray.exe`?**
  `muse2grid_tray.exe` es un ejecutable Rust de código abierto sin un certificado de firma de código EV de pago, lo que puede activar alertas heurísticas en SmartScreen o motores antivirus de nicho. Cada binario de lanzamiento se compila limpiamente en GitHub Actions con `SHA256SUMS.txt` y enlaces de VirusTotal, o puedes compilarlo tú mismo con `cargo build --release --locked`.
- **¿Cómo funciona el Traspaso de Sesión entre Cuentas en PC Bridge?**
  Cuando una cuenta remota de Muse se acerca a su límite, llama a `save_handoff` para guardar una instantánea estructurada (`project_key`, `summary`, `next_steps`, `active_files`) en los metadatos locales del puente (`data/bridge_handoffs.json`). Abre una cuenta nueva de Muse, conecta el mismo puente y llama a `load_handoff` para continuar inmediatamente con todo el contexto.
- **¿Muse2Grid funciona en macOS y Linux?**
  Sí. El backend FastAPI, la Consola Web, el servidor MCP y PC Bridge funcionan de forma nativa en Windows, macOS y Linux mediante `./setup.sh` y `uvicorn`. Solo el controlador opcional de bandeja del sistema (`muse2grid_tray.exe`) es exclusivo de Windows.

---

## Solución de Problemas

- **`401 Invalid or missing API key`:** Comprueba que la clave introducida en la consola coincide con `MUSE2API_KEY` en `.env`.
- **El navegador no se inicia:** Define `MUSE2API_CHROMIUM` en `.env` apuntando a la ruta de Chrome/Chromium/Edge.
- **Tiempos de espera regionales / de red:** Conéctate a una VPN o configura un proxy HTTP/SOCKS5 por cuenta en **Pool de Cuentas → Proxy**.
- **La extensión no se actualiza tras descargarla:** Chrome no recarga automáticamente extensiones descomprimidas; abre `chrome://extensions` y haz clic en **Recargar (↻)**.

## Aviso Legal

Muse2Grid es un proyecto independiente y no oficial de código abierto; no está afiliado, respaldado ni patrocinado por Meta ni por `muse.ai`. Úsalo de forma responsable respetando los términos del servicio de destino.

## Licencia

Licencia MIT — consulta [LICENSE](LICENSE).
