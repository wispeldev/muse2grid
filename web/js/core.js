
const $ = id => document.getElementById(id);
const KEY_STORE = 'muse2api_key';
let KEY = localStorage.getItem(KEY_STORE) || new URLSearchParams(location.search).get('key') || '';
$('key').value = KEY;
$('dBase').textContent = location.origin + '/v1';


let authOK = null;
function setAuth(ok){
  if (authOK === ok) return;
  authOK = ok;
  $('authBanner').classList.toggle('show', !ok);
  $('keyBox').classList.toggle('ok', ok);
  $('keyBox').classList.toggle('miss', !ok);
  $('keyLbl').textContent = ok ? '✓ Logged in' : 'API Key required';
}

function saveKey(){
  KEY = $('key').value.trim();
  localStorage.setItem(KEY_STORE, KEY);
  if (!KEY){ setAuth(false); toast('API Key cleared', 'warn'); return; }
  toast('API Key saved in this browser; it will be used automatically next time', 'ok');
  authOK = null;
  refreshAll();
}

function toast(msg, kind){
  const d = document.createElement('div');
  d.className = 'toast ' + (kind || '');
  d.textContent = msg;
  $('toasts').appendChild(d);
  setTimeout(() => { d.style.opacity = '0'; d.style.transition = '.3s'; }, 3600);
  setTimeout(() => d.remove(), 4000);
}

async function api(path, opts){
  opts = opts || {};
  opts.headers = Object.assign({'Content-Type':'application/json'}, opts.headers || {});
  if (KEY) opts.headers['Authorization'] = 'Bearer ' + KEY;
  const r = await fetch(path, opts);
  const txt = await r.text();
  let data; try { data = JSON.parse(txt); } catch(e){ data = null; }
  if (r.status === 401){
    setAuth(false);
    throw new Error('API Key is missing or incorrect');
  }
  setAuth(true);
  if (!r.ok) {
    let msg = '';
    if (data) {
      if (typeof data.detail === 'string') msg = data.detail;
      else if (Array.isArray(data.detail)) msg = data.detail.map(e => e.msg || 'Invalid value').join('; ');
      else if (typeof data.message === 'string') msg = data.message;
      else if (data.error) msg = typeof data.error === 'string' ? data.error : (data.error.message || JSON.stringify(data.error));
    }
    if (!msg && txt) {
      const statusHints = {
        400: 'Invalid request parameters (HTTP 400); please check your input',
        403: 'The server rejected the request (HTTP 403); please check your login state and permissions',
        404: 'Endpoint not found (HTTP 404); possibly a version mismatch — refresh the page or update the server',
        409: 'The account or task is busy; retry later (HTTP 409)',
        405: 'Request method not supported by the server (HTTP 405); refresh the page or update the server',
        413: 'Payload too large (HTTP 413); reduce the amount of data submitted and try again',
        429: 'Too many requests (HTTP 429); please wait a moment and try again',
        500: 'Internal server error (HTTP 500); try again later or check the server logs',
        502: 'The service returned a gateway error (HTTP 502); try again later, and check the server logs if it keeps failing',
        503: 'Service temporarily unavailable (HTTP 503); it may be restarting or overloaded — try again later',
        504: 'Gateway timeout (HTTP 504); the upstream took too long — try again later or adjust the reverse-proxy timeout',
      };
      msg = statusHints[r.status] || ('Unparseable response from server (HTTP ' + r.status + '); check server logs');
    }
    throw new Error(msg || ('HTTP ' + r.status));
  }
  return data;
}

function esc(s){
  return String(s == null ? '' : s).replace(/[&<>"']/g, c =>
    ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function fmtBytes(n){
  if (!n && n !== 0) return '—';
  if (n < 1024) return n + ' B';
  if (n < 1048576) return (n/1024).toFixed(1) + ' KB';
  return (n/1048576).toFixed(2) + ' MB';
}
function fmtTime(ts){
  if (!ts) return '—';
  const d = new Date(ts * 1000);
  const p = n => String(n).padStart(2,'0');
  return `${d.getFullYear()}-${p(d.getMonth()+1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}
function ago(ts){
  if (!ts) return 'Never';
  const s = Math.max(0, Math.floor(Date.now()/1000) - ts);
  if (s < 60) return s + 's ago';
  if (s < 3600) return Math.floor(s/60) + 'm ago';
  if (s < 86400) return Math.floor(s/3600) + 'h ago';
  return Math.floor(s/86400) + 'd ago';
}
function cp(el){
  const t = el.parentElement.innerText.replace(/^(Copy|Copy)\n?/, '');
  navigator.clipboard.writeText(t).then(() => toast('Copied', 'ok'));
}


function goTab(name){
  const b = document.querySelector(`nav.tabs button[data-t="${name}"]`);
  if (b) b.click();
}
window.addEventListener('DOMContentLoaded', () => {
  const h = (location.hash || '').replace(/^#/, '');
  if (h && document.querySelector(`nav.tabs button[data-t="${h}"]`)) goTab(h);
});
function setCookieOpt(opt){
  document.querySelectorAll('.subtab[data-copt]').forEach(b => {
    const on = b.dataset.copt === opt;
    b.classList.toggle('active', on);
    b.setAttribute('aria-selected', on ? 'true' : 'false');
  });
  document.querySelectorAll('.copt-panel[data-copt-panel]').forEach(p => {
    p.classList.toggle('active', p.dataset.coptPanel === opt);
  });
  document.querySelectorAll('.copt-meta[data-copt-meta]').forEach(m => {
    m.classList.toggle('active', m.dataset.coptMeta === opt);
  });
  if (opt === 'cli' && $('inBase')) $('cmdText').textContent = buildCmd($('inBase').value);
}
document.querySelectorAll('nav.tabs button').forEach(b => {
  b.onclick = () => {
    closeMediaPreview();
    document.querySelectorAll('nav.tabs button').forEach(x => x.classList.remove('active'));
    document.querySelectorAll('.tab').forEach(x => x.classList.remove('active'));
    b.classList.add('active');
    $('tab-' + b.dataset.t).classList.add('active');
    if (b.dataset.t === 'tasks') loadTasks();
    if (b.dataset.t === 'media') { loadOutputDir(); loadMedia(); }
    if (b.dataset.t === 'play') loadOutputDir();
    if (b.dataset.t === 'settings') loadOutputDir();
    if (b.dataset.t === 'cookie') $('cmdText').textContent = buildCmd($('inBase').value);
  };
});
(() => {
  const hdr = document.querySelector('body > header');
  if (!hdr) return;
  const sync = () => document.documentElement.style.setProperty('--header-h', Math.ceil(hdr.getBoundingClientRect().height) + 'px');
  sync();
  if (typeof ResizeObserver !== 'undefined') new ResizeObserver(sync).observe(hdr);
  window.addEventListener('resize', sync);
})();


let realKey = '';
let keyShown = false;

async function loadApikey(){
  try{
    const d = await api('/admin/apikey');
    realKey = d.api_key || '';
    $('inBase').value = d.base_url || (location.origin + '/v1');
    renderKey();
    fillExtFields(d.base_url);
    $('cmdText').textContent = buildCmd(d.base_url);
  }catch(e){
    $('inBase').value = location.origin + '/v1';
    fillExtFields(location.origin);
    $('cmdText').textContent = '(Enter the API Key in the top-right corner first; the full command will be generated here)';
  }
  loadOutputDir();
}

function _syncOutputDirInputs(val){
  for (const id of ['playOutputDir', 'mediaOutputDir', 'settingsOutputDir']) {
    const el = $(id);
    if (el) el.value = val || '';
  }
}

async function loadOutputDir(){
  try{
    const d = await api('/admin/output-dir');
    _syncOutputDirInputs(d.output_dir || '');
  }catch(e){}
}

async function saveOutputDir(inputId){
  const el = $(inputId);
  const val = (el ? el.value : '').trim();
  try{
    const d = await api('/admin/output-dir', {method:'PUT', body: JSON.stringify({output_dir: val})});
    _syncOutputDirInputs(d.output_dir || '');
    toast(t('Output folder saved'), 'ok');
    if (typeof loadMedia === 'function') loadMedia();
  }catch(e){
    toast(t('Failed to save folder: ') + e.message, 'bad');
  }
}

async function resetOutputDir(){
  try{
    const d = await api('/admin/output-dir', {method:'PUT', body: JSON.stringify({output_dir: ''})});
    _syncOutputDirInputs(d.output_dir || '');
    toast(t('Reset to default folder'), 'ok');
    if (typeof loadMedia === 'function') loadMedia();
  }catch(e){
    toast(e.message, 'bad');
  }
}

async function browseOutputDir(inputId){
  try{
    const d = await api('/admin/output-dir/browse', {method:'POST'});
    if (!d.cancelled && d.selected) {
      _syncOutputDirInputs(d.selected);
      await saveOutputDir(inputId);
    }
  }catch(e){
    toast(e.message, 'warn');
  }
}

async function openOutputDir(){
  try{
    await api('/admin/output-dir/open', {method:'POST'});
  }catch(e){
    toast(e.message, 'bad');
  }
}

function maskKey(k){
  if (!k) return '';
  return k.length <= 14 ? k : k.slice(0, 8) + '••••••••••••••' + k.slice(-4);
}
function renderKey(){
  $('inKey').value = keyShown ? realKey : maskKey(realKey);
  $('keyEye').textContent = keyShown ? 'Hide' : 'Show';
}
function toggleKey(){ keyShown = !keyShown; renderKey(); }

function buildCmd(baseUrl){
  const root = (baseUrl || location.origin).replace(/\/v1\/?$/, '').replace(/\/+$/, '');
  return `python get_muse_cookie.py --base ${root} --key ${realKey || 'YOUR_API_KEY'} --label muse-01`;
}

async function copyText(v){
  if (!v) return toast('Nothing to copy', 'warn');
  try{
    await navigator.clipboard.writeText(v);
    toast('Copied to clipboard', 'ok');
  }catch(e){
    const ta = document.createElement('textarea');
    ta.value = v; ta.style.position = 'fixed'; ta.style.opacity = '0';
    document.body.appendChild(ta); ta.select();
    try { document.execCommand('copy'); toast('Copied to clipboard', 'ok'); }
    catch(_){ toast('Copy failed; please select and copy manually', 'warn'); }
    ta.remove();
  }
}
async function copyEl(id){ await copyText($(id).value); }
async function copyKey(){ await copyText(realKey); }
async function copyCmd(){ await copyText($('cmdText').textContent); }
async function copyExKey(){ await copyText($('exKey').value); }


function fillExtFields(baseUrl){
  const root = (baseUrl || location.origin)
    .replace(/\/v1\/?$/i, '').replace(/\/+$/, '');
  if ($('exBase')) $('exBase').value = root;
  if ($('exKey')) $('exKey').value = realKey || '';
}
async function loadExtFiles(){
  const el = $('extFiles');
  if (!el) return;
  el.textContent = 'Loading…';
  try{
    const d = await api('/admin/extension/files');
    const files = d.files || [];
    el.innerHTML = files.length
      ? `Contains ${files.length} files: ` + files.map(f => `<code>${esc(f)}</code>`).join(', ')
      : '(Extension folder is empty; please check the deployment)';
  }catch(e){
    el.textContent = 'Read failed: ' + e.message;
  }
}

async function rotateKey(){
  if (!confirm('Regenerate API Key?\n\nThe old key will stop working immediately; update connected clients.')) return;
  try{
    const d = await api('/admin/apikey/rotate', {method:'POST'});
    realKey = d.api_key;
    KEY = d.api_key;
    localStorage.setItem(KEY_STORE, KEY);
    $('key').value = KEY;
    keyShown = true; renderKey();
    $('cmdText').textContent = buildCmd($('inBase').value);
    toast('New key generated and active immediately; this page has been updated', 'ok');
  }catch(e){ toast('Generate failed: ' + e.message, 'bad'); }
}

