/* Muse2Grid Cookie Importer (by wispel)
 * Reads HttpOnly muse.ai session cookies via chrome.cookies and POSTs them to your local muse2grid server.
 */

const $ = (id) => document.getElementById(id);
const STORE = 'muse2api_ext_cfg';
const ESSENTIAL = ['hatch_sess'];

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
    },
  });
}

async function grabCookies() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const stores = await chrome.cookies.getAllCookieStores();
  const store = tab && stores.find((s) => s.tabIds.includes(tab.id));
  if (!store) {
    throw new Error('Cannot identify the current window cookie store. Open this extension in the window signed in to Muse (allow Incognito/InPrivate if needed).');
  }
  const windowKind = tab.incognito ? 'Incognito/InPrivate' : 'regular';
  log(`Reading muse.ai cookies from the current ${windowKind} window...`);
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

  if (!base) return log('Please enter the service URL first.', 'bad');
  if (!key) return log('Please enter the API Key first.', 'bad');

  $('go').disabled = true;
  log('Reading muse.ai cookies...');

  try {
    const { cookies, expires, windowKind } = await grabCookies();
    const names = Object.keys(cookies);
    if (!names.length) {
      return log('No muse.ai cookies found.\nOpen and log in to https://muse.ai/ in this browser first, then try again.', 'bad');
    }
    const missing = ESSENTIAL.filter((n) => !cookies[n]);
    if (missing.length) {
      log(`Read ${names.length} cookies, but missing core cookie(s): ${missing.join(', ')}\nCheck your muse.ai login status and extension permissions.`, 'warn');
      return;
    }

    log(`Read ${names.length} cookies, uploading to ${base} ...`);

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
      return log('Invalid API Key (HTTP 401).\nCopy the correct API Key from the top of the Account Pool tab.', 'bad');
    }
    if (!r.ok) {
      const body = typeof data.detail === 'string' ? data.detail : text.slice(0, 300);
      return log(`Import failed: HTTP ${r.status}\n${body}`, 'bad');
    }

    const a = (data.added && data.added[0]) || {};
    await saveCfg();
    log(
      `✓ Imported successfully\nAccount label: ${a.label || label || '(auto)'}\nAccount ID: ${a.id || '?'}\nCookie count: ${a.cookie_count || names.length}\nValid until: ${a.expires_at ? new Date(a.expires_at * 1000).toLocaleString() : 'unknown'}\n`
      + `\nCookie source: current ${windowKind} window. Test the account in the admin panel.`
      + (data.warning ? `\nNote: ${data.warning}` : ''),
      'ok',
    );
  } catch (e) {
    log(
      `Error: ${e && e.message ? e.message : String(e)}\n\nCommon causes:\n- Wrong service URL or server is not running\n- Untrusted HTTPS certificate\n- Browser blocked cross-origin request`,
      'bad',
    );
  } finally {
    $('go').disabled = false;
  }
}

$('go').addEventListener('click', run);
loadCfg();
