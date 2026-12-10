// ==UserScript==
// @name         Muse2Grid Cookie Importer
// @namespace    https://github.com/wispeldev/muse2grid
// @version      2.0.0
// @description  One-click muse.ai cookie export and push to your local Muse2Grid server
// @author       wispel
// @match        https://muse.ai/*
// @match        https://*.muse.ai/*
// @updateURL    https://raw.githubusercontent.com/wispeldev/muse2grid/main/tools/muse2grid_cookie_importer.user.js
// @downloadURL  https://raw.githubusercontent.com/wispeldev/muse2grid/main/tools/muse2grid_cookie_importer.user.js
// @grant        GM_cookie
// @grant        GM_setClipboard
// @grant        GM_xmlhttpRequest
// @grant        GM_getValue
// @grant        GM_setValue
// @grant        GM_registerMenuCommand
// @connect      *
// @run-at       document-end
// ==/UserScript==

(function () {
  'use strict';

  const STORE_KEY = 'muse2grid_userscript_cfg';
  const ESSENTIAL = ['hatch_sess'];

  function loadCfg() {
    const fallback = { base: 'http://127.0.0.1:18610', key: '', label: '' };
    if (typeof GM_getValue === 'function') {
      return Object.assign(fallback, GM_getValue(STORE_KEY, {}) || {});
    }
    try { return Object.assign(fallback, JSON.parse(localStorage.getItem(STORE_KEY) || '{}')); }
    catch (_) { return fallback; }
  }

  function saveCfg(cfg) {
    if (typeof GM_setValue === 'function') { GM_setValue(STORE_KEY, cfg); return; }
    try { localStorage.setItem(STORE_KEY, JSON.stringify(cfg)); } catch (_) {}
  }

  function normBase(raw) {
    let s = (raw || '').trim();
    if (!s) return '';
    if (!/^https?:\/\//i.test(s)) s = 'http://' + s;
    return s.replace(/\/+$/, '').replace(/\/v1$/i, '');
  }

  function readCookies() {
    return new Promise((resolve, reject) => {
      if (typeof GM_cookie !== 'function' && !(GM_cookie && typeof GM_cookie.list === 'function')) {
        return reject(new Error('GM_cookie API unavailable. Use Tampermonkey Beta or the bundled Muse2Grid Chrome extension.'));
      }
      const listFn = typeof GM_cookie.list === 'function' ? GM_cookie.list.bind(GM_cookie) : GM_cookie;
      listFn({ domain: 'muse.ai' }, (cookies, err) => {
        if (err) return reject(new Error(String(err)));
        resolve(Array.isArray(cookies) ? cookies : []);
      });
    });
  }

  function postCookies(base, key, label, cookies) {
    return new Promise((resolve, reject) => {
      const url = normBase(base) + '/admin/accounts';
      GM_xmlhttpRequest({
        method: 'POST',
        url,
        headers: {
          'Content-Type': 'application/json',
          'Authorization': 'Bearer ' + key,
        },
        data: JSON.stringify({
          label: label || 'muse-userscript',
          cookies: cookies.map(c => ({
            name: c.name, value: c.value, domain: c.domain || '.muse.ai',
            path: c.path || '/', secure: !!c.secure, httpOnly: !!c.httpOnly,
            expires: c.expirationDate || 0,
          })),
        }),
        onload(r) {
          if (r.status >= 200 && r.status < 300) resolve(r.responseText);
          else reject(new Error(`HTTP ${r.status}: ${(r.responseText || '').slice(0, 160)}`));
        },
        onerror() { reject(new Error('Network error reaching ' + url)); },
      });
    });
  }

  async function runImport() {
    const cfg = loadCfg();
    const base = prompt('Muse2Grid Server URL:', cfg.base || 'http://127.0.0.1:18610');
    if (!base) return;
    const key = prompt('Muse2Grid API Key (m2a_...):', cfg.key || '');
    if (!key) return;
    const label = prompt('Account label (optional):', cfg.label || 'muse-main') || '';
    saveCfg({ base, key, label });
    try {
      const cookies = await readCookies();
      const names = new Set(cookies.map(c => c.name));
      const missing = ESSENTIAL.filter(n => !names.has(n));
      if (missing.length) {
        alert('Missing required cookie(s): ' + missing.join(', ') + '. Sign in to muse.ai first.');
        return;
      }
      await postCookies(base, key, label, cookies);
      alert('Muse2Grid: Imported ' + cookies.length + ' cookies successfully.');
    } catch (e) {
      alert('Muse2Grid import failed: ' + (e && e.message ? e.message : String(e)));
    }
  }

  if (typeof GM_registerMenuCommand === 'function') {
    GM_registerMenuCommand('Import cookies to Muse2Grid', runImport);
  }
})();
