/* Muse2Grid Cookie Importer (by wispel)
 * Reads HttpOnly muse.ai session cookies via chrome.cookies and POSTs them to your local muse2grid server.
 */

const $ = (id) => document.getElementById(id);
const STORE = 'muse2api_ext_cfg';
const ESSENTIAL = ['hatch_sess'];

const I18N = {
  en: {
    sub: 'Sync your muse.ai login session from this browser to your local Muse2Grid service in one click.',
    base: 'Service URL (BASE URL)',
    key: 'API Key',
    label: 'Account label (optional)',
    labelPh: 'e.g. muse-main',
    go: 'Read and import',
    steps: '<b>Before you start, check two things:</b><br>1. You are logged in to <a href="https://muse.ai/" target="_blank" style="color:#10b981">muse.ai</a> in <b>this browser</b>.<br>2. Your service URL and API Key above are filled in (available in the Settings tab).',
    foot: 'This extension uses <code>chrome.cookies</code> to read muse.ai session cookies (including <code>HttpOnly</code>) and POSTs them directly to your local Muse2Grid service. Nothing is sent to any third party.',
    needBase: 'Please enter the service URL first.',
    needKey: 'Please enter the API Key first.',
    reading: 'Reading muse.ai cookies...',
    readingWin: (w) => `Reading muse.ai cookies from the current ${w} window...`,
    noStore: 'Cannot identify the current window cookie store. Open this extension in the window signed in to Muse (allow Incognito/InPrivate if needed).',
    noCookies: 'No muse.ai cookies found.\nOpen and log in to https://muse.ai/ in this browser first, then try again.',
    missingCore: (n, m) => `Read ${n} cookies, but missing core cookie(s): ${m}\nCheck your muse.ai login status and extension permissions.`,
    uploading: (n, b) => `Read ${n} cookies, uploading to ${b} ...`,
    badKey: 'Invalid API Key (HTTP 401).\nCopy the correct API Key from the top of the Account Pool tab.',
    failHttp: (s, b) => `Import failed: HTTP ${s}\n${b}`,
    ok: (lbl, id, cnt, exp, w, warn) =>
      `✓ Imported successfully\nAccount label: ${lbl}\nAccount ID: ${id}\nCookie count: ${cnt}\nValid until: ${exp}\n\nCookie source: current ${w} window. Test the account in the admin panel.${warn ? `\nNote: ${warn}` : ''}`,
    err: (m) => `Error: ${m}\n\nCommon causes:\n- Wrong service URL or server is not running\n- Untrusted HTTPS certificate\n- Browser blocked cross-origin request`,
    incognito: 'Incognito/InPrivate',
    regular: 'regular',
    auto: '(auto)',
    unknown: 'unknown',
  },
  tr: {
    sub: 'Bu tarayıcıdaki muse.ai oturumunu tek tıkla yerel Muse2Grid sunucuna aktar.',
    base: 'Sunucu Adresi (BASE URL)',
    key: 'API Key',
    label: 'Hesap etiketi (isteğe bağlı)',
    labelPh: 'ör. muse-ana',
    go: 'Oku ve içe aktar',
    steps: '<b>Başlamadan önce 2 şeyi kontrol et:</b><br>1. <b>Bu tarayıcıda</b> <a href="https://muse.ai/" target="_blank" style="color:#10b981">muse.ai</a> hesabına giriş yapmış ol.<br>2. Yukarıdaki Sunucu Adresi ve API Key dolu olsun (Ayarlar sekmesinde bulunur).',
    foot: 'Bu eklenti <code>chrome.cookies</code> ile muse.ai oturum çerezlerini (<code>HttpOnly</code> dahil) okur ve doğrudan yerel Muse2Grid sunucuna gönderir. Üçüncü taraflara hiçbir veri gitmez.',
    needBase: 'Lütfen önce sunucu adresini gir.',
    needKey: 'Lütfen önce API Key gir.',
    reading: 'muse.ai çerezleri okunuyor...',
    readingWin: (w) => `Mevcut ${w} pencereden muse.ai çerezleri okunuyor...`,
    noStore: 'Mevcut pencerenin çerez deposu bulunamadı. Eklentiyi Muse oturumunun açık olduğu pencerede aç (gerekirse Gizli Pencere izni ver).',
    noCookies: 'muse.ai çerezi bulunamadı.\nÖnce bu tarayıcıda https://muse.ai/ adresine giriş yapıp tekrar dene.',
    missingCore: (n, m) => `${n} çerez okundu ancak temel çerez eksik: ${m}\nmuse.ai giriş durumunu ve eklenti izinlerini kontrol et.`,
    uploading: (n, b) => `${n} çerez okundu, ${b} adresine gönderiliyor...`,
    badKey: 'Geçersiz API Key (HTTP 401).\nDoğru API Key\'i Hesap Havuzu sekmesinin üstünden kopyala.',
    failHttp: (s, b) => `İçe aktarma başarısız: HTTP ${s}\n${b}`,
    ok: (lbl, id, cnt, exp, w, warn) =>
      `✓ Başarıyla içe aktarıldı\nHesap etiketi: ${lbl}\nHesap ID: ${id}\nÇerez sayısı: ${cnt}\nGeçerlilik: ${exp}\n\nKaynak: mevcut ${w} pencere. Yönetim panelinden hesabı test edebilirsin.${warn ? `\nNot: ${warn}` : ''}`,
    err: (m) => `Hata: ${m}\n\nOlası nedenler:\n- Sunucu adresi yanlış veya sunucu çalışmıyor\n- Güvenilmeyen HTTPS sertifikası\n- Tarayıcı isteği engelledi`,
    incognito: 'Gizli',
    regular: 'normal',
    auto: '(otomatik)',
    unknown: 'bilinmiyor',
  },
  zh: {
    sub: '一键将当前浏览器的 muse.ai 登录会话同步到本地 Muse2Grid 服务。',
    base: '服务地址 (BASE URL)',
    key: 'API Key',
    label: '账号标签（可选）',
    labelPh: '例如 muse-main',
    go: '读取并导入',
    steps: '<b>开始前请确认两件事：</b><br>1. 你已在<b>当前浏览器</b>中登录 <a href="https://muse.ai/" target="_blank" style="color:#10b981">muse.ai</a>。<br>2. 已填写上方的服务地址与 API Key（可在“系统设置”中查看）。',
    foot: '本扩展使用 <code>chrome.cookies</code> 读取 muse.ai 会话 Cookie（含 <code>HttpOnly</code>），并直接 POST 到你的本地 Muse2Grid 服务，不会发送给任何第三方。',
    needBase: '请先输入服务地址。',
    needKey: '请先输入 API Key。',
    reading: '正在读取 muse.ai Cookie...',
    readingWin: (w) => `正在从当前${w}窗口读取 muse.ai Cookie...`,
    noStore: '无法识别当前窗口的 Cookie 存储。请在已登录 Muse 的窗口打开扩展（如使用无痕窗口请先在扩展设置中启用无痕模式权限）。',
    noCookies: '未找到 muse.ai Cookie。\n请先在本浏览器打开并登录 https://muse.ai/ 后再试。',
    missingCore: (n, m) => `已读取 ${n} 条 Cookie，但缺少核心 Cookie：${m}\n请检查 muse.ai 登录状态和扩展权限。`,
    uploading: (n, b) => `已读取 ${n} 条 Cookie，正在上传至 ${b} ...`,
    badKey: 'API Key 无效（HTTP 401）。\n请从账号池页面顶部复制正确的 API Key。',
    failHttp: (s, b) => `导入失败：HTTP ${s}\n${b}`,
    ok: (lbl, id, cnt, exp, w, warn) =>
      `✓ 导入成功\n账号标签：${lbl}\n账号 ID：${id}\nCookie 数量：${cnt}\n有效期至：${exp}\n\n来源：当前${w}窗口。请在管理面板中测试该账号。${warn ? `\n提示：${warn}` : ''}`,
    err: (m) => `错误：${m}\n\n常见原因：\n- 服务地址错误或本地服务未启动\n- HTTPS 证书不受信任\n- 浏览器拦截了跨域请求`,
    incognito: '无痕',
    regular: '常规',
    auto: '（自动）',
    unknown: '未知',
  },
};

let curLang = 'en';
function L() { return I18N[curLang] || I18N.en; }

function applyLang(lang) {
  curLang = (lang === 'tr' || lang === 'zh') ? lang : 'en';
  document.documentElement.lang = curLang === 'zh' ? 'zh-CN' : curLang;
  const sel = $('extLang');
  if (sel) sel.value = curLang;
  const s = L();
  $('tSub').textContent = s.sub;
  $('tBase').textContent = s.base;
  $('tKey').textContent = s.key;
  $('tLabel').textContent = s.label;
  $('label').placeholder = s.labelPh;
  $('go').textContent = s.go;
  $('tSteps').innerHTML = s.steps;
  $('tFoot').innerHTML = s.foot;
}

function log(html, cls) {
  const el = $('log');
  el.className = 'show';
  el.innerHTML = cls ? `<span class="${cls}">${html}</span>` : html;
}

function normBase(v) {
  let s = (v || '').trim();
  if (!s) return '';
  if (!/^https?:\/\//i.test(s)) s = 'http://' + s;
  s = s.replace(/\/+$/, '');
  s = s.replace(/\/v1$/i, '');
  return s;
}

async function loadCfg() {
  const o = await chrome.storage.local.get(STORE);
  const c = o[STORE] || {};
  applyLang(c.lang || 'en');
  if (c.base) $('base').value = c.base;
  if (c.key) $('key').value = c.key;
  if (c.label) $('label').value = c.label;
  if (!c.base) {
    try {
      const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
      const u = tab && tab.url ? new URL(tab.url) : null;
      if (u && /\/admin/.test(u.pathname)) {
        $('base').value = u.origin;
        const k = new URLSearchParams(u.search).get('key');
        if (k) $('key').value = k;
      }
    } catch (e) {}
  }
}

async function saveCfg() {
  await chrome.storage.local.set({
    [STORE]: {
      base: normBase($('base').value),
      key: $('key').value.trim(),
      label: $('label').value.trim(),
      lang: curLang,
    },
  });
}

async function grabCookies() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const stores = await chrome.cookies.getAllCookieStores();
  const store = tab && stores.find((s) => s.tabIds.includes(tab.id));
  if (!store) {
    throw new Error(L().noStore);
  }
  const windowKind = tab.incognito ? L().incognito : L().regular;
  log(L().readingWin(windowKind));
  const all = await chrome.cookies.getAll({ url: 'https://muse.ai/api/session', storeId: store.id });
  const out = Object.create(null);
  const exp = Object.create(null);
  for (const c of all) {
    if (Object.prototype.hasOwnProperty.call(out, c.name)) continue;
    out[c.name] = c.value;
    if (c.expirationDate) exp[c.name] = Math.floor(c.expirationDate);
  }
  return { cookies: out, expires: exp, windowKind };
}

async function run() {
  const base = normBase($('base').value);
  const key = $('key').value.trim();
  const label = $('label').value.trim();

  if (!base) return log(L().needBase, 'bad');
  if (!key) return log(L().needKey, 'bad');

  $('go').disabled = true;
  log(L().reading);

  try {
    const { cookies, expires, windowKind } = await grabCookies();
    const names = Object.keys(cookies);
    if (!names.length) {
      return log(L().noCookies, 'bad');
    }
    const missing = ESSENTIAL.filter((n) => !cookies[n]);
    if (missing.length) {
      log(L().missingCore(names.length, missing.join(', ')), 'warn');
      return;
    }

    log(L().uploading(names.length, base));

    const r = await fetch(base + '/admin/accounts', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + key,
      },
      body: JSON.stringify({ label, cookies, expires }),
    });

    const text = await r.text();
    let data;
    try { data = JSON.parse(text); } catch (e) { data = { raw: text }; }

    if (r.status === 401) {
      return log(L().badKey, 'bad');
    }
    if (!r.ok) {
      const body = typeof data.detail === 'string' ? data.detail : text.slice(0, 300);
      return log(L().failHttp(r.status, body), 'bad');
    }

    const a = (data.added && data.added[0]) || {};
    await saveCfg();
    log(
      L().ok(
        a.label || label || L().auto,
        a.id || '?',
        a.cookie_count || names.length,
        a.expires_at ? new Date(a.expires_at * 1000).toLocaleString() : L().unknown,
        windowKind,
        data.warning || '',
      ),
      'ok',
    );
  } catch (e) {
    log(L().err(e && e.message ? e.message : String(e)), 'bad');
  } finally {
    $('go').disabled = false;
  }
}

$('extLang').addEventListener('change', async (e) => {
  applyLang(e.target.value);
  await saveCfg();
});
$('go').addEventListener('click', run);
loadCfg();
