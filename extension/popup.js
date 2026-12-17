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
  ja: {
    sub: 'このブラウザーの muse.ai ログインセッションをワンクリックでローカル Muse2Grid サービスに同期します。',
    base: 'サービス URL (BASE URL)',
    key: 'API Key',
    label: 'アカウントラベル（任意）',
    labelPh: '例: muse-main',
    go: '読み取ってインポート',
    steps: '<b>開始前に2点確認してください：</b><br>1. <b>このブラウザー</b>で <a href="https://muse.ai/" target="_blank" style="color:#10b981">muse.ai</a> にログイン済みであること。<br>2. 上記のサービス URL と API Key が入力されていること（設定タブで確認できます）。',
    foot: 'この拡張機能は <code>chrome.cookies</code> を使用して muse.ai のセッション Cookie（<code>HttpOnly</code> を含む）を読み取り、ローカルの Muse2Grid サービスに直接 POST します。第三者には一切送信されません。',
    needBase: '先にサービス URL を入力してください。',
    needKey: '先に API Key を入力してください。',
    reading: 'muse.ai の Cookie を読み取り中...',
    readingWin: (w) => `現在の${w}ウィンドウから muse.ai の Cookie を読み取り中...`,
    noStore: '現在のウィンドウの Cookie ストアを特定できません。Muse にログイン済みのウィンドウでこの拡張機能を開いてください（必要に応じてシークレットモード権限を許可してください）。',
    noCookies: 'muse.ai の Cookie が見つかりません。\n先にこのブラウザーで https://muse.ai/ にログインしてから再試行してください。',
    missingCore: (n, m) => `${n} 件の Cookie を読み取りましたが、必須 Cookie が不足しています: ${m}\nmuse.ai のログイン状態と拡張機能の権限を確認してください。`,
    uploading: (n, b) => `${n} 件の Cookie を読み取りました。${b} に送信中...`,
    badKey: 'API Key が無効です（HTTP 401）。\nアカウントプールタブの上部から正しい API Key をコピーしてください。',
    failHttp: (s, b) => `インポートに失敗しました: HTTP ${s}\n${b}`,
    ok: (lbl, id, cnt, exp, w, warn) =>
      `✓ インポートに成功しました\nアカウントラベル: ${lbl}\nアカウント ID: ${id}\nCookie 数: ${cnt}\n有効期限: ${exp}\n\n取得元: 現在の${w}ウィンドウ。管理パネルでアカウントをテストしてください。${warn ? `\n注記: ${warn}` : ''}`,
    err: (m) => `エラー: ${m}\n\n主な原因:\n- サービス URL が誤っているか、サーバーが起動していません\n- 信頼されていない HTTPS 証明書\n- ブラウザーがクロスオリジンリクエストをブロックしました`,
    incognito: 'シークレット',
    regular: '通常',
    auto: '（自動）',
    unknown: '不明',
  },
  ko: {
    sub: '이 브라우저의 muse.ai 로그인 세션을 원클릭으로 로컬 Muse2Grid 서비스에 동기화합니다.',
    base: '서비스 URL (BASE URL)',
    key: 'API Key',
    label: '계정 라벨 (선택 사항)',
    labelPh: '예: muse-main',
    go: '읽기 및 가져오기',
    steps: '<b>시작하기 전에 두 가지를 확인하세요:</b><br>1. <b>이 브라우저</b>에서 <a href="https://muse.ai/" target="_blank" style="color:#10b981">muse.ai</a>에 로그인되어 있어야 합니다.<br>2. 위의 서비스 URL과 API Key가 입력되어 있어야 합니다 (설정 탭에서 확인 가능).',
    foot: '이 확장 프로그램은 <code>chrome.cookies</code>로 muse.ai 세션 쿠키(<code>HttpOnly</code> 포함)를 읽어 로컬 Muse2Grid 서비스로 직접 POST합니다. 제3자에게는 어떤 데이터도 전송되지 않습니다.',
    needBase: '먼저 서비스 URL을 입력하세요.',
    needKey: '먼저 API Key를 입력하세요.',
    reading: 'muse.ai 쿠키 읽는 중...',
    readingWin: (w) => `현재 ${w} 창에서 muse.ai 쿠키를 읽는 중...`,
    noStore: '현재 창의 쿠키 저장소를 식별할 수 없습니다. Muse에 로그인된 창에서 이 확장 프로그램을 열어 주세요 (필요 시 시크릿 모드 권한 허용).',
    noCookies: 'muse.ai 쿠키를 찾을 수 없습니다.\n먼저 이 브라우저에서 https://muse.ai/에 로그인한 후 다시 시도하세요.',
    missingCore: (n, m) => `쿠키 ${n}개를 읽었으나 핵심 쿠키가 누락되었습니다: ${m}\nmuse.ai 로그인 상태와 확장 프로그램 권한을 확인하세요.`,
    uploading: (n, b) => `쿠키 ${n}개를 읽었습니다. ${b}로 업로드 중...`,
    badKey: '잘못된 API Key입니다 (HTTP 401).\n계정 풀 탭 상단에서 올바른 API Key를 복사하세요.',
    failHttp: (s, b) => `가져오기 실패: HTTP ${s}\n${b}`,
    ok: (lbl, id, cnt, exp, w, warn) =>
      `✓ 가져오기 완료\n계정 라벨: ${lbl}\n계정 ID: ${id}\n쿠키 수: ${cnt}\n유효 기간: ${exp}\n\n출처: 현재 ${w} 창. 관리 패널에서 계정을 테스트해 보세요.${warn ? `\n참고: ${warn}` : ''}`,
    err: (m) => `오류: ${m}\n\n주요 원인:\n- 서비스 URL이 잘못되었거나 서버가 실행 중이 아님\n- 신뢰할 수 없는 HTTPS 인증서\n- 브라우저가 교차 출처 요청을 차단함`,
    incognito: '시크릿',
    regular: '일반',
    auto: '(자동)',
    unknown: '알 수 없음',
  },
  es: {
    sub: 'Sincroniza tu sesión de muse.ai desde este navegador hacia tu servicio local Muse2Grid con un clic.',
    base: 'URL del servicio (BASE URL)',
    key: 'API Key',
    label: 'Etiqueta de cuenta (opcional)',
    labelPh: 'p. ej. muse-main',
    go: 'Leer e importar',
    steps: '<b>Antes de empezar, comprueba dos cosas:</b><br>1. Has iniciado sesión en <a href="https://muse.ai/" target="_blank" style="color:#10b981">muse.ai</a> en <b>este navegador</b>.<br>2. La URL del servicio y la API Key de arriba están rellenas (disponibles en la pestaña Ajustes).',
    foot: 'Esta extensión usa <code>chrome.cookies</code> para leer las cookies de sesión de muse.ai (incluyendo <code>HttpOnly</code>) y las envía por POST directamente a tu servicio local Muse2Grid. No se envía nada a terceros.',
    needBase: 'Introduce primero la URL del servicio.',
    needKey: 'Introduce primero la API Key.',
    reading: 'Leyendo cookies de muse.ai...',
    readingWin: (w) => `Leyendo cookies de muse.ai desde la ventana ${w} actual...`,
    noStore: 'No se pudo identificar el almacén de cookies de la ventana actual. Abre esta extensión en la ventana con sesión iniciada en Muse (permite el modo Incógnito si es necesario).',
    noCookies: 'No se encontraron cookies de muse.ai.\nAbre e inicia sesión en https://muse.ai/ en este navegador primero y vuelve a intentarlo.',
    missingCore: (n, m) => `Se leyeron ${n} cookies, pero faltan cookies esenciales: ${m}\nComprueba tu sesión en muse.ai y los permisos de la extensión.`,
    uploading: (n, b) => `Se leyeron ${n} cookies, enviando a ${b} ...`,
    badKey: 'API Key no válida (HTTP 401).\nCopia la API Key correcta desde la parte superior de la pestaña Pool de cuentas.',
    failHttp: (s, b) => `Error al importar: HTTP ${s}\n${b}`,
    ok: (lbl, id, cnt, exp, w, warn) =>
      `✓ Importado correctamente\nEtiqueta de cuenta: ${lbl}\nID de cuenta: ${id}\nCookies: ${cnt}\nVálida hasta: ${exp}\n\nOrigen: ventana ${w} actual. Prueba la cuenta en el panel de administración.${warn ? `\nNota: ${warn}` : ''}`,
    err: (m) => `Error: ${m}\n\nCausas frecuentes:\n- URL del servicio incorrecta o el servidor no está en ejecución\n- Certificado HTTPS no confiable\n- El navegador bloqueó la solicitud cross-origin`,
    incognito: 'de incógnito',
    regular: 'normal',
    auto: '(automático)',
    unknown: 'desconocido',
  },
};

let curLang = 'en';
function L() { return I18N[curLang] || I18N.en; }

function applyLang(lang) {
  curLang = Object.prototype.hasOwnProperty.call(I18N, lang) ? lang : 'en';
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
