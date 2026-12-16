"""Internal helper."""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field

_DEFAULT_BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _load_dotenv():
    """Internal helper."""
    base = os.environ.get("MUSE2API_HOME") or _DEFAULT_BASE_DIR
    env_path = os.path.join(base, ".env")
    if not os.path.isfile(env_path):
        return
    try:
        with open(env_path, encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                k, v = s.split("=", 1)
                k = k.strip()
                v = v.strip().strip("'\"")
                if k and k not in os.environ:
                    os.environ[k] = v
    except OSError:
        pass


_load_dotenv()

# Windows PC VPN'leri sistem proxy'si ayarladiginda yerel CDP (127.0.0.1) baglantisinin
# proxy'ye takilmasini onle (dis muse.ai istekleri VPN proxy'sinden gecmeye devam eder).
for _np_key in ("NO_PROXY", "no_proxy"):
    _cur = os.environ.get(_np_key, "")
    _parts = [p.strip() for p in _cur.split(",") if p.strip()]
    for _host in ("127.0.0.1", "localhost", "::1"):
        if _host not in _parts:
            _parts.append(_host)
    os.environ[_np_key] = ",".join(_parts)


def _env(key: str, default: str) -> str:
    return os.environ.get(key, default)


def _detect_chromium() -> str:
    """Internal helper."""
    configured = os.environ.get("MUSE2API_CHROMIUM", "").strip()
    if configured and (os.path.isfile(configured) or shutil.which(configured)):
        return configured
    candidates = [
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/snap/bin/chromium",
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable",
        "chromium",
        "chromium-browser",
        "google-chrome",
        "chrome",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for c in candidates:
        if os.path.isfile(c) or shutil.which(c):
            return c
    return configured or "chromium"


def _default_profile_root() -> str:
    home = os.path.expanduser("~")
    legacy = os.path.join(home, "muse2api-profiles")
    if os.path.isdir(legacy):
        return legacy
    return os.path.join(home, "muse2grid-profiles")


@dataclass
class Config:
    base_dir: str = field(default_factory=lambda: _env("MUSE2API_HOME", _DEFAULT_BASE_DIR))
    host: str = field(default_factory=lambda: _env("MUSE2API_HOST", "0.0.0.0"))
    port: int = field(default_factory=lambda: int(_env("MUSE2API_PORT", "18610")))

    
    chromium: str = field(default_factory=_detect_chromium)
    cdp_port: int = field(default_factory=lambda: int(_env("MUSE2API_CDP_PORT", "19210")))
    home_dir: str = field(default_factory=lambda: _env("MUSE2API_HOME_DIR", os.path.expanduser("~")))
    extra_path: str = field(default_factory=lambda: _env("MUSE2API_EXTRA_PATH", "/snap/bin"))
    site_url: str = field(default_factory=lambda: _env("MUSE2API_SITE", "https://muse.ai/"))
    login_wait: int = field(default_factory=lambda: int(_env("MUSE2API_LOGIN_WAIT", "60")))

    # profile
    # snap chromium AppArmor $HOME
    # --user-data-dir=/opt/... /tmp/...
    # ~/snap/chromium/common/chromium
    # $HOME snap home
    profile_root: str = field(
        default_factory=lambda: _env("MUSE2API_PROFILE_ROOT", _default_profile_root()))

    
    api_key: str = field(default_factory=lambda: _env("MUSE2API_KEY", ""))

    
    public_base: str = field(
        default_factory=lambda: _env("MUSE2API_PUBLIC_BASE", ""))

    # Cookie muse.ai
    cors_origins: str = field(
        default_factory=lambda: _env("MUSE2API_CORS_ORIGINS",
                                     "https://muse.ai,https://www.muse.ai"))

    
    image_timeout: int = field(default_factory=lambda: int(_env("MUSE2API_IMAGE_TIMEOUT", "240")))
    video_timeout: int = field(default_factory=lambda: int(_env("MUSE2API_VIDEO_TIMEOUT", "600")))
    chat_timeout: int = field(default_factory=lambda: int(_env("MUSE2API_CHAT_TIMEOUT", "300")))
    max_concurrency: int = field(default_factory=lambda: max(1, int(_env("MUSE2API_CONCURRENCY", "8"))))

    # URL
    # 1
    ref_image_local_files: bool = field(
        default_factory=lambda: _env("MUSE2API_REF_IMAGE_LOCAL_FILES", "0").strip() == "1")
    ref_image_private_fetch: bool = field(
        default_factory=lambda: _env("MUSE2API_REF_IMAGE_PRIVATE_FETCH", "0").strip() == "1")

    # function calling****
    # muse.ai "" JSON
    # ''
    # tools 422
    # MUSE2API_TOOL_PROTOCOL=1
    tool_protocol: bool = field(
        default_factory=lambda: _env("MUSE2API_TOOL_PROTOCOL", "0").strip() != "0")

    # muse.ai token usage 0
    # MUSE2API_ESTIMATE_USAGE=1 /v1/chat/completions/v1/responses/v1/messages
    # tokenCJK 1 4 reference files allowed 1
    # X-Muse2api-Usage: estimated
    estimate_usage: bool = field(
        default_factory=lambda: _env("MUSE2API_ESTIMATE_USAGE", "0").strip() == "1")

    # ****
    # VM
    
    keepalive_disabled_accounts: bool = field(
        default_factory=lambda: _env("MUSE2API_KEEPALIVE_DISABLED_ACCOUNTS", "0").strip() != "0")

    # Haftalık ücretsiz kota koruma eşiği (%): bu eşiğe ulaşan hesaplar 1B bonusu
    # korumak için otomatik soğumaya alınır (panelden değiştirilebilir).
    weekly_limit_pct: int = field(
        default_factory=lambda: max(1, min(100, int(_env("MUSE2API_WEEKLY_LIMIT_PCT", "80")))))

    output_dir: str = field(default_factory=lambda: _env("MUSE2API_OUTPUT_DIR", "").strip())

    def __post_init__(self):
        if not self.output_dir:
            pref = os.path.join(self.data_dir, "output_dir.txt")
            if os.path.isfile(pref):
                try:
                    val = open(pref, encoding="utf-8").read().strip()
                    if val:
                        self.output_dir = val
                except OSError:
                    pass

    @property
    def data_dir(self) -> str:
        return os.path.join(self.base_dir, "data")

    @property
    def pool_policy_file(self) -> str:
        return os.path.join(self.data_dir, "pool_policy.json")

    @property
    def default_media_dir(self) -> str:
        return os.path.join(self.data_dir, "media")

    @property
    def media_dir(self) -> str:
        if self.output_dir:
            return os.path.abspath(os.path.expanduser(self.output_dir))
        return self.default_media_dir

    @property
    def download_dir(self) -> str:
        return os.path.join(self.data_dir, "downloads")

    @property
    def profile_dir(self) -> str:
        """Internal helper."""
        return os.path.join(self.profile_root, "generate")

    @property
    def accounts_file(self) -> str:
        return os.path.join(self.data_dir, "accounts.json")

    @property
    def tasks_file(self) -> str:
        return os.path.join(self.data_dir, "tasks.json")

    def ensure_dirs(self):
        for d in (self.base_dir, self.data_dir, self.media_dir, self.download_dir,
                  self.profile_dir):
            os.makedirs(d, exist_ok=True)


CFG = Config()
