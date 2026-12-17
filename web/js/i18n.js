/* ================= UI Language (EN / TR / ZH / JA / KO / ES) ================= */
const LANG_KEY = 'muse2api_lang';
const SUPPORTED_LANGS = ['en', 'tr', 'zh', 'ja', 'ko', 'es'];
const LANG = (() => {
  try {
    const v = localStorage.getItem(LANG_KEY);
    if (SUPPORTED_LANGS.includes(v)) return v;
  } catch (e) {}
  return 'en';
})();

function setLang(lang) {
  const target = SUPPORTED_LANGS.includes(lang) ? lang : 'en';
  try { localStorage.setItem(LANG_KEY, target); } catch (e) {}
  location.reload();
}

function _activeDict() {
  if (LANG === 'tr' && typeof I18N_TR !== 'undefined') {
    return {
      dict: I18N_TR,
      patterns: typeof I18N_TR_PATTERNS !== 'undefined' ? I18N_TR_PATTERNS : null,
      html: typeof I18N_TR_HTML !== 'undefined' ? I18N_TR_HTML : null,
    };
  }
  if (LANG === 'zh' && typeof I18N_ZH !== 'undefined') {
    return {
      dict: I18N_ZH,
      patterns: typeof I18N_ZH_PATTERNS !== 'undefined' ? I18N_ZH_PATTERNS : null,
      html: typeof I18N_ZH_HTML !== 'undefined' ? I18N_ZH_HTML : null,
    };
  }
  if (LANG === 'ja' && typeof I18N_JA !== 'undefined') {
    return {
      dict: I18N_JA,
      patterns: typeof I18N_JA_PATTERNS !== 'undefined' ? I18N_JA_PATTERNS : null,
      html: typeof I18N_JA_HTML !== 'undefined' ? I18N_JA_HTML : null,
    };
  }
  if (LANG === 'ko' && typeof I18N_KO !== 'undefined') {
    return {
      dict: I18N_KO,
      patterns: typeof I18N_KO_PATTERNS !== 'undefined' ? I18N_KO_PATTERNS : null,
      html: typeof I18N_KO_HTML !== 'undefined' ? I18N_KO_HTML : null,
    };
  }
  if (LANG === 'es' && typeof I18N_ES !== 'undefined') {
    return {
      dict: I18N_ES,
      patterns: typeof I18N_ES_PATTERNS !== 'undefined' ? I18N_ES_PATTERNS : null,
      html: typeof I18N_ES_HTML !== 'undefined' ? I18N_ES_HTML : null,
    };
  }
  return null;
}

function t(s) {
  if (typeof s !== 'string' || !s) return s;
  const pack = _activeDict();
  if (pack) {
    if (Object.prototype.hasOwnProperty.call(pack.dict, s)) return pack.dict[s];
    if (pack.patterns) {
      for (const [re, rep] of pack.patterns) {
        if (re.test(s)) return s.replace(re, rep);
      }
    }
  }
  return s;
}

function translateNode(root) {
  const pack = _activeDict();
  if (!root || !pack) return;
  if (root.nodeType === 3) {
    const raw = root.nodeValue;
    if (!raw || !raw.trim()) return;
    const trimmed = raw.trim();
    const rep = t(trimmed);
    if (rep !== trimmed) root.nodeValue = raw.replace(trimmed, rep);
    return;
  }
  if (root.nodeType !== 1) return;
  const tag = root.tagName;
  if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'CODE' || tag === 'PRE') return;
  if (root.hasAttribute && root.hasAttribute('data-no-i18n')) return;
  if (root.dataset && root.dataset.i18n && pack.html && pack.html[root.dataset.i18n]) {
    if (!root.dataset.i18nApplied) {
      root.innerHTML = pack.html[root.dataset.i18n];
      root.dataset.i18nApplied = '1';
      return;
    }
  }
  for (const attr of ['placeholder', 'title', 'aria-label']) {
    const v = root.getAttribute(attr);
    if (v) {
      const nv = t(v.trim());
      if (nv !== v.trim()) root.setAttribute(attr, nv);
    }
  }
  for (const ch of root.childNodes) translateNode(ch);
}

function initI18n() {
  document.documentElement.lang = LANG === 'zh' ? 'zh-CN' : LANG;
  const sel = document.getElementById('langSel');
  if (sel) {
    sel.value = LANG;
    sel.addEventListener('change', (e) => setLang(e.target.value));
  }
  if (_activeDict()) {
    document.title = t(document.title);
    translateNode(document.body);
    const mo = new MutationObserver((muts) => {
      for (const m of muts) {
        for (const n of m.addedNodes) translateNode(n);
      }
    });
    mo.observe(document.body, { childList: true, subtree: true });
  }
}

window.addEventListener('DOMContentLoaded', initI18n);
