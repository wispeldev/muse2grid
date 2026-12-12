/* ================= Optional Local Tools Visibility ================= */
window.LOCAL_TOOLS = { harvester: false, manual_session: false };
function applyLocalToolsVisibility(lt){
  const nextH = !!(lt && lt.harvester);
  const nextM = !!(lt && lt.manual_session);
  const changed = (nextH !== window.LOCAL_TOOLS.harvester) || (nextM !== window.LOCAL_TOOLS.manual_session);
  window.LOCAL_TOOLS = { harvester: nextH, manual_session: nextM };
  const hb = $('harvestBar');
  if (hb) hb.style.display = nextH ? '' : 'none';
  if (!nextH && $('harvestProgress')) $('harvestProgress').style.display = 'none';
  if (changed && typeof renderPoolTable === 'function') renderPoolTable();
}

/* ================= Quota Display ================= */
function quotaBadge(a){
  const q = a.quota;
  if (!q || !q.found){
    return '<span class="badge mute" title="Not checked yet. Click Quota to read live usage.">Unchecked</span>';
  }
  const pct = (q.weekly_used_pct != null) ? q.weekly_used_pct : null;
  const cls = pct == null ? 'info' : pct < 50 ? 'ok' : pct < 80 ? 'warn' : 'bad';
  const plan = (q.plan || '').replace(/\s*plan\s*$/i, '') || '—';
  let title = `Plan: ${q.plan || '?'}`;
  if (q.weekly_reset) title += `\nWeekly reset: ${q.weekly_reset}`;
  if (pct != null) title += `\nWeekly used: ${pct}%`;
  if (q.extra_left) title += `\nBonus tokens: ${q.extra_left} (${q.extra_used_pct ?? '?'}% used)`;
  if (q.checked_at) title += `\nChecked: ${fmtTime(q.checked_at)}`;
  const main = pct != null ? `${plan} · ${pct}% used` : plan;
  const resetPill = q.weekly_reset
    ? `<span class="badge mute" style="font-size:10.5px;padding:2px 6px" title="${esc(t('Weekly reset') + ': ' + q.weekly_reset)}">↻ ${esc(q.weekly_reset)}</span>`
    : '';
  const age = q.checked_at ? `<div class="mono" style="font-size:10px;color:var(--muted);margin-top:2px">Checked ${ago(q.checked_at)}</div>` : '';
  const sub = (q.extra_left ? `<div class="mono" style="font-size:11px;color:var(--muted);margin-top:2px">+${esc(q.extra_left)}</div>` : '') + age;
  return `<div style="display:flex;flex-wrap:wrap;gap:4px;align-items:center"><span class="badge ${cls}" title="${esc(title)}">${esc(main)}</span>${resetPill}</div>${sub}`;
}

async function queryQuota(aid, btn){
  if (btn){ btn.disabled = true; btn.textContent = 'Checking…'; }
  try{
    const q = await api(`/admin/accounts/${aid}/quota`, {method:'POST'});
    if (q.found){
      const extra = q.extra_left ? `, bonus: ${q.extra_left}` : '';
      const rst = q.weekly_reset ? `, resets ${q.weekly_reset}` : '';
      toast(`Quota: ${q.plan || '?'}, weekly ${q.weekly_used_pct ?? '?'}% used${rst}${extra}`, 'ok');
    }else{
      toast('Could not read quota from Settings panel', 'warn');
    }
    loadPool();
  }catch(e){
    toast('Quota check failed: ' + e.message, 'bad');
    if (btn){ btn.disabled = false; btn.textContent = 'Quota'; }
  }
}

/* ================= Session Expiry ================= */
function expiryBadge(a){
  const ts = a && a.expires_at;
  if (!ts) return '<span class="badge mute" title="No expiry recorded">Unknown</span>';
  const est = a.expires_estimated ? ' (estimated ~48h session TTL)' : ' (exact cookie expiry)';
  const left = ts - Math.floor(Date.now() / 1000);
  if (left <= 0) return `<span class="badge bad" title="Expired at ${fmtTime(ts)}${est}">Expired</span>`;
  const days = left / 86400;
  const txt = days >= 1
    ? `${days >= 10 ? Math.round(days) : days.toFixed(1)}d left`
    : `${Math.max(1, Math.floor(left / 3600))}h left`;
  const cls = days < 1 ? 'bad' : days < 3 ? 'warn' : 'ok';
  return `<span class="badge ${cls}" title="Expires: ${fmtTime(ts)}${est}">${txt}</span>`;
}

/* ================= Account Pool + Cooldown + 30/30 VIP + Detail Drawer ================= */
let accounts = [];
let currentPoolView = 'active';
let poolSearchQuery = '';
let poolPolicy = { weekly_limit_pct: 80, auto_check_every: 10 };
const expandedAccIds = new Set();
const revealedPwIds = new Set();
const selectedAccIds = new Set();
let lastRenderedIds = [];
let harvestPollTimer = null;
let lastHarvestDone = -1;

function updateSelectionUI(){
  const cnt = $('hSelCount');
  if (cnt) cnt.textContent = selectedAccIds.size;
  const hdr = $('chkAllHeader');
  if (hdr){
    const selectable = lastRenderedIds.filter(id => {
      const a = accounts.find(x => x.id === id);
      return a && a.tier !== 'vip30';
    });
    hdr.checked = selectable.length > 0 && selectable.every(id => selectedAccIds.has(id));
  }
}

function toggleSelectOne(id, checked, ev){
  if (ev) ev.stopPropagation();
  if (checked) selectedAccIds.add(id);
  else selectedAccIds.delete(id);
  updateSelectionUI();
}

function toggleSelectAllHeader(checked){
  for (const id of lastRenderedIds){
    const a = accounts.find(x => x.id === id);
    if (!a || a.tier === 'vip30') continue;
    if (checked) selectedAccIds.add(id);
    else selectedAccIds.delete(id);
  }
  renderPoolTable();
}

function selectAllVisible(){
  let added = 0;
  for (const id of lastRenderedIds){
    const a = accounts.find(x => x.id === id);
    if (!a || a.tier === 'vip30') continue;
    selectedAccIds.add(id);
    added++;
  }
  renderPoolTable();
  toast(`Selected ${added} accounts`, 'ok');
}

function clearSelection(){
  selectedAccIds.clear();
  renderPoolTable();
}

function selectByRange(){
  const s = parseInt(($('hRangeStart')?.value || '').trim(), 10);
  const e = parseInt(($('hRangeEnd')?.value || '').trim(), 10);
  if (isNaN(s) || isNaN(e)) return toast('Enter start and end # tag numbers (e.g. 140 - 158)', 'warn');
  const lo = Math.min(s, e), hi = Math.max(s, e);
  let count = 0;
  for (const a of accounts){
    if (a.tier === 'vip30') continue;
    const sira = Number(a.details?.sira || 0);
    if (sira >= lo && sira <= hi){
      selectedAccIds.add(a.id);
      count++;
    }
  }
  renderPoolTable();
  toast(`Selected ${count} accounts from #${lo}–#${hi}`, count ? 'ok' : 'warn');
}

function selectFirstN(){
  const n = parseInt(($('hFirstN')?.value || '10').trim(), 10);
  if (isNaN(n) || n < 1) return toast('Enter a valid number', 'warn');
  const candidates = accounts
    .filter(a => a.tier !== 'vip30' && !(a.cookie_count > 0 && a.ok === true))
    .sort((a, b) => (b.details?.sira || 0) - (a.details?.sira || 0));
  let count = 0;
  for (const a of candidates.slice(0, n)){
    selectedAccIds.add(a.id);
    count++;
  }
  renderPoolTable();
  toast(`Selected ${count} accounts without cookies`, count ? 'ok' : 'warn');
}

function hideHarvestBox(){
  const box = $('harvestProgress');
  if (box) box.classList.remove('active');
}

function renderHarvestStatus(st){
  const box = $('harvestProgress');
  if (!box) return;
  if (!st || (!st.running && !st.total)){
    box.classList.remove('active');
    return;
  }
  box.classList.add('active');
  const pct = st.total ? Math.round((st.done / st.total) * 100) : 0;
  if ($('hProgFill')) $('hProgFill').style.width = `${pct}%`;
  const tag = st.current_sira ? `#${st.current_sira} ` : '';
  const title = st.running
    ? `🍪 Harvesting: ${tag}${st.current_label || '...'} — ${st.current_stage || ''}`
    : (st.stop_requested ? '⏹ Cookie harvest stopped' : '✅ Cookie harvest completed');
  if ($('hProgTitle')) $('hProgTitle').textContent = title;
  if ($('hProgStats')){
    $('hProgStats').textContent = `${st.done}/${st.total} · ✓ ${st.succeeded} · ✗ ${st.failed} · ↷ ${st.skipped}`;
  }
  if ($('btnHarvestStop')) $('btnHarvestStop').style.display = st.running ? '' : 'none';
  if ($('btnHarvestClose')) $('btnHarvestClose').style.display = st.running ? 'none' : '';
  if ($('btnHarvestSelected')) $('btnHarvestSelected').disabled = !!st.running;
  if ($('btnHarvestAll')) $('btnHarvestAll').disabled = !!st.running;

  const chips = $('hProgChips');
  if (chips){
    chips.innerHTML = (st.results || []).slice(-12).reverse().map(r => {
      const cls = r.status === 'ok' ? 'ok' : r.status === 'skipped' ? 'mute' : 'bad';
      const sira = r.sira ? `#${r.sira} ` : '';
      return `<span class="badge ${cls}" title="${esc(r.message || '')}">${esc(sira + r.label)}: ${esc(r.message || r.status)}</span>`;
    }).join('');
  }
}

async function pollHarvestStatus(){
  try{
    const st = await api('/admin/harvest/status');
    renderHarvestStatus(st);
    if (st.done !== lastHarvestDone){
      lastHarvestDone = st.done;
      if (st.done > 0) loadPool();
    }
    if (st.running){
      clearTimeout(harvestPollTimer);
      harvestPollTimer = setTimeout(pollHarvestStatus, 2200);
    } else {
      clearTimeout(harvestPollTimer);
      harvestPollTimer = null;
    }
  }catch(e){}
}

async function startHarvest(ids, skipLiveOverride){
  if (!ids || !ids.length) return toast('Select at least 1 account first', 'warn');
  const skipLive = skipLiveOverride !== undefined ? skipLiveOverride : !!($('hSkipLive')?.checked);
  try{
    const st = await api('/admin/harvest/start', {
      method: 'POST',
      body: JSON.stringify({ account_ids: ids, skip_live: skipLive })
    });
    lastHarvestDone = -1;
    renderHarvestStatus(st);
    toast(`🍪 Started automatic cookie harvest for ${ids.length} account(s)`, 'ok');
    pollHarvestStatus();
  }catch(e){ toast('Could not start harvest: ' + e.message, 'bad'); }
}

function startHarvestSelected(){
  const ids = [...selectedAccIds];
  if (!ids.length) return toast('Select accounts using checkboxes or # tag range first', 'warn');
  startHarvest(ids);
}

function startHarvestAllPool(){
  const ids = accounts.filter(a => a.tier !== 'vip30').map(a => a.id);
  if (!ids.length) return toast('No accounts in Active Pool', 'warn');
  if (!confirm(`Start cookie harvest for all ${ids.length} pool accounts? (30/30 VIP accounts are excluded)`)) return;
  startHarvest(ids);
}

function harvestSingle(id, ev){
  if (ev) ev.stopPropagation();
  startHarvest([id], false);
}

async function stopHarvest(){
  try{
    const st = await api('/admin/harvest/stop', { method: 'POST' });
    renderHarvestStatus(st);
    toast('Stop signal sent', 'warn');
  }catch(e){ toast('Failed to stop: ' + e.message, 'bad'); }
}

function fmtRemaining(sec){
  if (sec == null) return 'Reset time unknown';
  if (sec <= 60) return 'Resetting soon';
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  if (d > 0) return `${d}d ${h}h left`;
  if (h > 0) return `${h}h ${m}m left`;
  return `${m}m left`;
}

function setPoolView(view){
  currentPoolView = view;
  document.querySelectorAll('#poolSubtabs .subtab').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.view === view);
  });
  const hints = {
    active: 'Accounts currently eligible for API rotation. Click any row to expand credentials, recovery email, and details.',
    cooldown: 'Accounts paused because weekly usage reached your cap (non-expiring 1B bonus tokens are protected). Soonest resets appear at the top and return automatically once reset.',
    vip30: '30/30 invite reserve accounts (30B+ bonus). Excluded from API rotation and tracked separately here.'
  };
  const h = $('poolViewHint');
  if (h) h.textContent = hints[view] || '';
  renderPoolTable();
}

function onPoolSearch(q){
  poolSearchQuery = (q || '').trim().toLowerCase();
  renderPoolTable();
}

function toggleAccDetail(id, ev){
  if (ev && ev.target.closest('button, input, label, a, .more-wrap')) return;
  if (expandedAccIds.has(id)) expandedAccIds.delete(id);
  else expandedAccIds.add(id);
  renderPoolTable();
}

function togglePwReveal(id, ev){
  if (ev) ev.stopPropagation();
  if (revealedPwIds.has(id)) revealedPwIds.delete(id);
  else revealedPwIds.add(id);
  renderPoolTable();
}

function copyTextVal(val, label, ev){
  if (ev) ev.stopPropagation();
  if (!val) return toast('Nothing to copy', 'warn');
  navigator.clipboard.writeText(val).then(
    () => toast(`${label} copied`, 'ok'),
    () => toast('Copy failed', 'bad')
  );
}

async function savePoolPolicy(inputId){
  const el = $(inputId);
  const val = parseInt(el ? el.value : '80', 10);
  if (isNaN(val) || val < 1 || val > 100){
    return toast('Threshold must be between 1 and 100', 'warn');
  }
  try{
    const r = await api('/admin/pool-policy', {
      method: 'PUT',
      body: JSON.stringify({ weekly_limit_pct: val })
    });
    poolPolicy = r;
    if ($('poolWeeklyLimit')) $('poolWeeklyLimit').value = r.weekly_limit_pct;
    if ($('settingsWeeklyLimit')) $('settingsWeeklyLimit').value = r.weekly_limit_pct;
    toast(`Weekly cooldown threshold saved: ${r.weekly_limit_pct}%`, 'ok');
    loadPool();
  }catch(e){ toast('Failed to save threshold: ' + e.message, 'bad'); }
}

async function setAccTier(id, tier, ev){
  if (ev) ev.stopPropagation();
  try{
    await api(`/admin/accounts/${id}`, { method: 'PATCH', body: JSON.stringify({ tier }) });
    toast(tier === 'vip30' ? 'Moved to 30/30 VIP Reserve (excluded from rotation)' : 'Moved to Active Pool', 'ok');
    loadPool();
  }catch(e){ toast('Action failed: ' + e.message, 'bad'); }
}

async function setAccCooldown(id, action, ev){
  if (ev) ev.stopPropagation();
  try{
    await api(`/admin/accounts/${id}/cooldown`, {
      method: 'POST',
      body: JSON.stringify({ action })
    });
    toast(action === 'release' ? 'Returned account to Active Pool' : 'Moved account to Cooldown', 'ok');
    loadPool();
  }catch(e){ toast('Cooldown action failed: ' + e.message, 'bad'); }
}

function proxyStatus(account){
  if (!account.proxy) return '';
  const status = account.proxy_status;
  const label = !status?.checked_at ? 'Proxy untested'
    : status.proxy_reachable === true ? 'Proxy reachable'
    : status.proxy_reachable === false ? 'Proxy failed' : 'Proxy unconfirmed';
  const title = status?.checked_at ? fmtTime(status.checked_at) : '';
  return '<div class="proxy-summary" title="' + esc(title) + '">' + esc(label) + '</div>';
}

function renderAccDetailRow(a){
  const d = a.details || {};
  const q = a.quota || {};
  const email = d.email || a.label || '—';
  const pw = d.password || '';
  const pwShown = revealedPwIds.has(a.id);
  const rec = d.recovery_email || '';
  const bonus = d.bonus_info || q.extra_left || '—';
  const note = a.note || d.source_note || '—';
  const isVip = a.tier === 'vip30';
  const hasCk = (a.cookie_count || 0) > 0;
  const cdText = a.in_cooldown
    ? `${fmtRemaining(a.cooldown_remaining_sec)}${a.cooldown_until ? ' (' + fmtTime(a.cooldown_until) + ')' : ''}`
    : (q.weekly_reset ? `Resets on ${q.weekly_reset}` : 'Active');

  return `<tr class="acc-detail-row"><td colspan="6"><div class="acc-detail-card">
    <div class="acc-detail-grid">
      <div class="acc-detail-item">
        <div class="acc-detail-k">Email</div>
        <div class="acc-detail-v"><span>${esc(email)}</span><button type="button" class="ghost mini" onclick="copyTextVal('${esc(email)}','Email',event)">Copy</button></div>
      </div>
      <div class="acc-detail-item">
        <div class="acc-detail-k">Password</div>
        <div class="acc-detail-v">
          <span>${pw ? (pwShown ? esc(pw) : '••••••••••••') : '—'}</span>
          ${pw ? `<span style="display:flex;gap:4px"><button type="button" class="ghost mini" onclick="togglePwReveal('${a.id}',event)">${pwShown ? 'Hide' : 'Show'}</button><button type="button" class="ghost mini" onclick="copyTextVal('${esc(pw)}','Password',event)">Copy</button></span>` : ''}
        </div>
      </div>
      <div class="acc-detail-item">
        <div class="acc-detail-k">Recovery Email</div>
        <div class="acc-detail-v"><span>${esc(rec || '—')}</span>${rec ? `<button type="button" class="ghost mini" onclick="copyTextVal('${esc(rec)}','Recovery email',event)">Copy</button>` : ''}</div>
      </div>
      <div class="acc-detail-item">
        <div class="acc-detail-k">Bonus / Invite Info</div>
        <div class="acc-detail-v"><span>${esc(bonus)}</span></div>
      </div>
      <div class="acc-detail-item">
        <div class="acc-detail-k">Account ID &amp; Cookies</div>
        <div class="acc-detail-v"><span>${esc(a.id)} · ${a.cookie_count || 0} cookies</span></div>
      </div>
      <div class="acc-detail-item">
        <div class="acc-detail-k">Session Expiry / Last Used</div>
        <div class="acc-detail-v"><span>${a.expires_at ? fmtTime(a.expires_at) : 'No cookies'} · ${a.last_used ? ago(a.last_used) : 'Never'}</span></div>
      </div>
      <div class="acc-detail-item">
        <div class="acc-detail-k">Weekly Quota / Cooldown</div>
        <div class="acc-detail-v"><span>${q.found ? (q.weekly_used_pct + '% · ') : ''}${esc(cdText)}</span></div>
      </div>
      <div class="acc-detail-item">
        <div class="acc-detail-k">Proxy &amp; Notes</div>
        <div class="acc-detail-v"><span>${esc(a.proxy?.server || 'Default network')} · ${esc(note)}</span></div>
      </div>
    </div>
    <div class="acc-detail-actions">
      <div class="acc-detail-actions-left">
        ${hasCk ? `<button type="button" class="secondary mini" onclick="openInChrome('${a.id}', this)">Open in Chrome</button>` : ''}
        ${window.LOCAL_TOOLS?.harvester ? `<button type="button" class="secondary mini" onclick="harvestSingle('${a.id}', event)">Auto-Harvest Cookies</button>` : ''}
        <button type="button" class="ghost mini" onclick="updateCookies('${a.id}')">Paste Cookies</button>
        <button type="button" class="ghost mini" onclick="openProxy('${a.id}')">Proxy</button>
        <button type="button" class="ghost mini" onclick="renameAcc('${a.id}','${esc(a.label)}')">Rename</button>
        ${!isVip ? (a.in_cooldown
          ? `<button type="button" class="secondary mini" onclick="setAccCooldown('${a.id}','release',event)">♻️ Return to Active Pool</button>`
          : `<button type="button" class="ghost mini" onclick="setAccCooldown('${a.id}','enter',event)">❄️ Move to Cooldown</button>`
        ) : ''}
        <button type="button" class="ghost mini" onclick="setAccTier('${a.id}','${isVip ? 'pool' : 'vip30'}',event)">
          ${isVip ? 'Move to Active Pool' : '⭐ Move to 30/30 VIP'}
        </button>
      </div>
      <div class="acc-detail-actions-right">
        <button type="button" class="danger mini" onclick="delAcc('${a.id}','${esc(a.label)}')">Delete</button>
      </div>
    </div>
  </div></td></tr>`;
}

function renderPoolTable(){
  const now = Math.floor(Date.now() / 1000);
  const activeList = accounts.filter(a => a.tier !== 'vip30' && !a.in_cooldown);
  const cooldownList = accounts.filter(a => a.tier !== 'vip30' && a.in_cooldown);
  const vipList = accounts.filter(a => a.tier === 'vip30');

  if ($('cntActive')) $('cntActive').textContent = activeList.length;
  if ($('cntCooldown')) $('cntCooldown').textContent = cooldownList.length;
  if ($('cntVip')) $('cntVip').textContent = vipList.length;

  let list = currentPoolView === 'cooldown' ? [...cooldownList]
           : currentPoolView === 'vip30' ? [...vipList]
           : [...activeList];

  if (currentPoolView === 'cooldown'){
    list.sort((a, b) => (a.cooldown_until || 9e12) - (b.cooldown_until || 9e12));
  } else if (currentPoolView === 'active'){
    list.sort((a, b) => {
      const ca = (a.cookie_count > 0 && a.ok !== false) ? 0 : (a.cookie_count > 0 ? 1 : 2);
      const cb = (b.cookie_count > 0 && b.ok !== false) ? 0 : (b.cookie_count > 0 ? 1 : 2);
      if (ca !== cb) return ca - cb;
      return (a.details?.sira || 9999) - (b.details?.sira || 9999);
    });
  }

  if (poolSearchQuery){
    const q = poolSearchQuery;
    list = list.filter(a => {
      const d = a.details || {};
      const hay = `${a.label} #${d.sira || ''} ${a.id} ${a.note || ''} ${d.email || ''} ${d.recovery_email || ''} ${d.bonus_info || ''} ${d.source_note || ''}`.toLowerCase();
      return hay.includes(q);
    });
  }

  lastRenderedIds = list.map(a => a.id);
  updateSelectionUI();

  if (!list.length){
    const emptyMsg = poolSearchQuery
      ? 'No accounts match your search.'
      : currentPoolView === 'cooldown'
        ? `No accounts in Cooldown. Accounts reaching ${poolPolicy.weekly_limit_pct}% weekly usage appear here automatically.`
        : currentPoolView === 'vip30'
          ? 'No accounts in 30/30 VIP Reserve.'
          : 'No accounts in Active Pool.';
    $('poolBody').innerHTML = `<tr><td colspan="6" class="empty">${emptyMsg}</td></tr>`;
    return;
  }

  $('poolBody').innerHTML = list.map(a => {
    const isExp = expandedAccIds.has(a.id);
    const hasCk = (a.cookie_count || 0) > 0;
    const isVip = a.tier === 'vip30';
    let statusHtml = '';
    if (isVip){
      statusHtml = '<span class="vip-pill">⭐ 30/30 VIP</span>';
    } else if (a.in_cooldown){
      statusHtml = '<span class="badge warn">❄️ Cooldown</span>';
    } else if (!a.enabled){
      statusHtml = '<span class="badge mute">Paused</span>';
    } else if (!hasCk){
      statusHtml = '<span class="badge mute" title="Harvest or paste cookies to activate">Needs Cookies</span>';
    } else if (a.ok === true){
      statusHtml = '<span class="badge ok">● Live</span>';
    } else if (a.ok === false){
      statusHtml = '<span class="badge bad">● Error</span>';
    } else {
      statusHtml = '<span class="badge warn">○ Unverified</span>';
    }

    let quotaHtml = quotaBadge(a);
    if (a.in_cooldown){
      const rem = a.cooldown_until ? Math.max(0, a.cooldown_until - now) : a.cooldown_remaining_sec;
      const dtTxt = a.cooldown_until ? fmtTime(a.cooldown_until) : (a.quota?.weekly_reset || '');
      quotaHtml = `<div style="display:flex;flex-direction:column;gap:4px;align-items:flex-start">
        <span class="cd-pill" title="${esc(dtTxt)}">⏳ ${esc(fmtRemaining(rem))}</span>
        ${quotaBadge(a)}
      </div>`;
    }

    const isSel = selectedAccIds.has(a.id);
    const rowMain = `<tr class="acc-row-main ${isExp ? 'expanded' : ''}" onclick="toggleAccDetail('${a.id}', event)">
      <td onclick="event.stopPropagation()">
        ${isVip
          ? '<span title="30/30 VIP accounts are excluded from batch selection">⭐</span>'
          : `<input type="checkbox" class="acc-chk" ${isSel ? 'checked' : ''} onchange="toggleSelectOne('${a.id}', this.checked, event)">`}
      </td>
      <td>
        <div class="acc-title-wrap">
          <span class="acc-chev">▸</span>
          <div>
            <b>${esc(a.label)}</b>
            ${a.details?.sira ? `<span class="mono" style="font-size:11px;color:var(--muted);margin-left:6px">#${a.details.sira}</span>` : ''}
            ${a.proxy?.server ? `<div class="mono ellip proxy-summary" title="${esc(a.proxy.server)}">${esc(a.proxy.server)}</div>` : ''}
          </div>
        </div>
      </td>
      <td>${statusHtml}</td>
      <td>${quotaHtml}</td>
      <td onclick="event.stopPropagation()">
        ${isVip
          ? '<span class="mono" style="font-size:11px;color:var(--muted)">Excluded</span>'
          : `<label class="switch" title="${a.enabled ? 'Disable' : 'Enable'}"><input type="checkbox" ${a.enabled ? 'checked' : ''} onchange="toggleAcc('${a.id}', this.checked)"><span class="slider"></span></label>`}
      </td>
      <td onclick="event.stopPropagation()"><div class="acts">
        ${window.LOCAL_TOOLS?.harvester ? `<button class="ghost mini act-btn" onclick="harvestSingle('${a.id}', event)" title="Auto-login & harvest cookies"><span>Harvest</span></button>` : ''}
        ${window.LOCAL_TOOLS?.manual_session ? `<button class="ghost mini act-btn" onclick="openManualOutlook('${a.id}', this)" title="Open manual Outlook + Muse browser"><span>Manuel Outlook</span></button>` : ''}
        ${(window.LOCAL_TOOLS?.manual_session && _manualState?.active && _manualState.account_id === a.id) ? `<button class="primary mini act-btn" onclick="captureManualCookies('${a.id}', this)" title="Capture Muse cookies from open manual browser"><span>Manuel Çerez</span></button>` : ''}
        ${hasCk ? `<button class="ghost mini act-btn" onclick="openInChrome('${a.id}', this)" title="Open account in isolated Chrome"><span>Open ↗</span></button>` : ''}
        ${hasCk ? `<button class="ghost mini act-btn" onclick="testAcc('${a.id}', this)"><span>Test</span></button>` : ''}
        ${hasCk ? `<button class="ghost mini act-btn" onclick="queryQuota('${a.id}', this)"><span>Quota</span></button>` : ''}
        ${a.in_cooldown ? `<button class="secondary mini act-btn" onclick="setAccCooldown('${a.id}','release',event)"><span>Restore</span></button>` : ''}
      </div></td>
    </tr>`;
    return isExp ? (rowMain + renderAccDetailRow(a)) : rowMain;
  }).join('');
}

async function openInChrome(id, btn){
  if (btn) { btn.disabled = true; btn.classList.add('busy'); }
  try {
    const r = await api('/admin/accounts/' + encodeURIComponent(id) + '/open-browser', {method: 'POST'});
    toast(t('Opened in Chrome') + ': ' + (r.label || id));
  } catch (e) {
    toast(t('Failed to open Chrome: ') + (e.message || e), 'bad');
  } finally {
    if (btn) { btn.disabled = false; btn.classList.remove('busy'); }
  }
}

function togglePoolDrawer(id, focusId){
  const target = $(id);
  if (!target) return;
  const opening = target.style.display === 'none';
  for (const other of ['poolSettingsDrawer', 'addAccDrawer']) {
    if (other !== id && $(other)) $(other).style.display = 'none';
  }
  target.style.display = opening ? 'block' : 'none';
  if (opening && focusId && $(focusId)) setTimeout(() => $(focusId).focus(), 80);
}

function openAddAccDrawer(){
  togglePoolDrawer('addAccDrawer', 'newCookie');
}

function onSafeQuotaSliderInput(val){
  const v = Math.max(5, Math.min(100, parseInt(val, 10) || 80));
  if ($('safeQuotaVal')) $('safeQuotaVal').textContent = v + '%';
}

function onSafeQuotaToggleChange(){
  const on = !!$('safeQuotaToggle')?.checked;
  if ($('safeQuotaControls')) $('safeQuotaControls').classList.toggle('is-disabled', !on);
  saveSafeQuota();
}

async function saveSafeQuota(){
  const enabled = $('safeQuotaToggle') ? !!$('safeQuotaToggle').checked : true;
  const pct = Math.max(5, Math.min(100, parseInt($('safeQuotaSlider')?.value || '80', 10) || 80));
  try{
    const res = await api('/admin/pool-policy', {
      method: 'PUT',
      body: JSON.stringify({ weekly_guard_enabled: enabled, weekly_limit_pct: pct }),
    });
    poolPolicy = res;
    if ($('settingsWeeklyLimit')) $('settingsWeeklyLimit').value = res.weekly_limit_pct ?? pct;
    toast(enabled ? `${t('Safe Quota Guard')}: ${res.weekly_limit_pct}%` : t('Safe Quota Guard disabled'), 'ok');
    loadPool();
  }catch(e){
    toast(t('Save failed: ') + e.message, 'bad');
  }
}

async function loadPool(){
  try{
    const d = await api('/admin/accounts');
    accounts = d.accounts || [];
    const st = d.stats || {};
    if (d.pool_policy) poolPolicy = d.pool_policy;
    const guardOn = poolPolicy.weekly_guard_enabled !== false;
    const pctVal = Math.max(5, Math.min(100, poolPolicy.weekly_limit_pct ?? 80));
    if ($('safeQuotaToggle')) $('safeQuotaToggle').checked = guardOn;
    if ($('safeQuotaSlider')) $('safeQuotaSlider').value = pctVal;
    if ($('safeQuotaVal')) $('safeQuotaVal').textContent = pctVal + '%';
    if ($('safeQuotaControls')) $('safeQuotaControls').classList.toggle('is-disabled', !guardOn);
    if ($('settingsWeeklyLimit')) $('settingsWeeklyLimit').value = pctVal;

    const vipCnt = st.vip30 ?? 0;
    $('sTotal').textContent = st.active_pool ?? 0;
    $('sOk').textContent    = st.healthy ?? 0;
    if ($('sCooldown')) $('sCooldown').textContent = st.cooldown ?? 0;
    if ($('sVip')) $('sVip').textContent = vipCnt;
    if ($('kpiVipCell')) $('kpiVipCell').style.display = vipCnt > 0 ? '' : 'none';
    if ($('subtabVip')) $('subtabVip').style.display = vipCnt > 0 ? '' : 'none';
    $('sBad').textContent   = (st.error ?? 0) + (st.disabled ?? 0);
    if ($('sDis')) $('sDis').textContent = st.disabled ?? 0;
    $('poolCount').textContent = accounts.length;
    $('pAcc').className = 'pill ' + (accounts.length ? 'on' : 'off');
    $('pAcc').innerHTML = `<span class="led"></span>Accounts <b>${accounts.length}</b>`;

    const isEmpty = accounts.length === 0;
    if ($('poolEmptyOnboard')) $('poolEmptyOnboard').style.display = isEmpty ? '' : 'none';
    if ($('poolMainCard')) $('poolMainCard').style.display = isEmpty ? 'none' : '';

    const now = Math.floor(Date.now() / 1000);
    const soon = accounts.filter(a => a.enabled && a.cookie_count > 0 && a.expires_at &&
                                      a.expires_at - now < 12 * 3600);
    const bar = $('expWarn');
    if (soon.length){
      const dead = soon.filter(a => a.expires_at <= now).length;
      const names = soon.slice(0, 4).map(a => esc(a.label)).join(', ') +
                    (soon.length > 4 ? ` and ${soon.length - 4} more` : '');
      $('expWarnText').innerHTML = dead
        ? `⚠️ <b>${dead} session(s) expired</b> (${names}). Harvest fresh cookies to reactivate.`
        : `⏳ <b>${names}</b> will expire in under 12 hours.`;
      bar.style.display = '';
    }else{
      bar.style.display = 'none';
    }

    renderPoolTable();
    if (window.LOCAL_TOOLS?.harvester && !harvestPollTimer) pollHarvestStatus();
  }catch(e){
    $('poolBody').innerHTML = authOK === false
      ? '<tr><td colspan="6" class="empty">🔑 Enter your API Key at the top right and click Save</td></tr>'
      : `<tr><td colspan="6" class="empty">Failed to load: ${esc(e.message)}</td></tr>`;
  }
}

setInterval(() => {
  if (currentPoolView === 'cooldown' && accounts.length) renderPoolTable();
}, 60000);

function closeRowMenus(){
  document.querySelectorAll('.more-menu.open').forEach(m => m.classList.remove('open'));
  document.querySelectorAll('.more-trigger[aria-expanded="true"]').forEach(b => b.setAttribute('aria-expanded', 'false'));
}
function toggleRowMenu(ev, btn){
  ev.stopPropagation();
  const menu = btn.nextElementSibling;
  const wasOpen = menu.classList.contains('open');
  closeRowMenus();
  if (wasOpen) return;
  menu.classList.add('open');
  btn.setAttribute('aria-expanded', 'true');
  const r = btn.getBoundingClientRect();
  const mw = menu.offsetWidth || 142;
  const mh = menu.offsetHeight || 160;
  let left = r.right - mw;
  if (left < 8) left = 8;
  let top = r.bottom + 6;
  if (top + mh > window.innerHeight - 8) top = Math.max(8, r.top - mh - 6);
  menu.style.left = left + 'px';
  menu.style.top = top + 'px';
}
document.addEventListener('click', closeRowMenus);
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeRowMenus(); });
window.addEventListener('scroll', closeRowMenus, true);

async function addAccount(fromManual){
  const labelEl = $(fromManual ? 'mLabel' : 'newLabel');
  const ckEl    = $(fromManual ? 'mCookie' : 'newCookie');
  const label = labelEl.value.trim();
  const raw = ckEl.value.trim();
  if (!raw) return toast('Please paste cookies first', 'warn');
  const lines = raw.split('\n').map(s => s.trim()).filter(Boolean);
  const body = (lines.length > 1) ? {batch: raw} : {label: label, cookie_header: raw};
  try{
    const r = await api('/admin/accounts', {method:'POST', body: JSON.stringify(body)});
    if (r.warning) toast(r.warning, 'warn');
    else toast(`Imported ${r.count} account(s)`, 'ok');
    ckEl.value = ''; labelEl.value = '';
    loadPool();
  }catch(e){ toast('Import failed: ' + e.message, 'bad'); }
}

let _liveLogSeen = new Set();
let _liveLogCollapsed = false;
let _manualState = { active: false, account_id: null, label: '', recovery_email: '', last_otp: null, message: '' };
let _manualPollTimer = null;
let _manualLastOtpLogged = null;

function _renderManualBar(){
  const bar = $('manualSessionBar');
  if (!bar) return;
  if (!_manualState || !_manualState.active) {
    bar.style.display = 'none';
    return;
  }
  bar.style.display = 'block';
  const lbl = $('mSessLabel');
  const msg = $('mSessMsg');
  const recBtn = $('btnManualCopyRec');
  if (lbl) lbl.textContent = _manualState.label || _manualState.account_id || '';
  if (msg) {
    const otpBadge = _manualState.last_otp ? ` | Son Recovery OTP: ${_manualState.last_otp}` : '';
    msg.textContent = (_manualState.message || 'Tarayıcı açık.') + otpBadge;
  }
  if (recBtn) {
    if (_manualState.recovery_email) {
      recBtn.style.display = 'inline-flex';
      recBtn.title = _manualState.recovery_email;
    } else {
      recBtn.style.display = 'none';
    }
  }
}

function copyManualRecovery(){
  if (_manualState?.recovery_email) {
    navigator.clipboard?.writeText(_manualState.recovery_email).then(() => {
      toast('Recovery kopyalandı: ' + _manualState.recovery_email, 'ok');
    }).catch(() => toast(_manualState.recovery_email, 'ok'));
  }
}

function _startManualPoll(){
  if (_manualPollTimer) clearInterval(_manualPollTimer);
  _manualPollTimer = setInterval(async () => {
    try {
      const st = await api('/admin/manual/status');
      const wasActive = !!_manualState.active;
      _manualState = st || { active: false };
      _renderManualBar();
      if (st.last_otp && st.last_otp !== _manualLastOtpLogged) {
        _manualLastOtpLogged = st.last_otp;
        addLiveLog(`🔑 Recovery OTP geldi (${st.label}): ${st.last_otp}${st.otp_filled ? ' — Outlook kutusuna otomatik girildi!' : ''}`, 'ok');
        toast(`Recovery OTP: ${st.last_otp}`, 'ok');
      }
      if (!st.active) {
        clearInterval(_manualPollTimer);
        _manualPollTimer = null;
        if (wasActive) {
          addLiveLog('Manuel Outlook tarayıcısı kapandı.', 'srv');
          renderPoolTable();
        }
      }
    } catch(_) {}
  }, 2500);
}

async function openManualOutlook(id, btn){
  const acc = accounts.find(a => a.id === id);
  const label = acc?.label || id;
  const orig = btn ? btn.innerHTML : '';
  if (btn) { btn.disabled = true; btn.innerHTML = '<span>⏳ Açılıyor...</span>'; }
  _manualLastOtpLogged = null;
  addLiveLog(`🧭 Manuel Outlook açılıyor: ${label} (1. Sekme: Outlook, 2. Sekme: Muse AI)...`, 'run');
  try {
    const st = await api(`/admin/accounts/${id}/manual/open`, { method: 'POST' });
    _manualState = st;
    _renderManualBar();
    renderPoolTable();
    _startManualPoll();
    addLiveLog(`✓ Tarayıcı açıldı (${label}). ${st.message || ''}`, 'ok');
    toast(`Manuel tarayıcı açıldı: ${label}`, 'ok');
  } catch (e) {
    addLiveLog(`✗ Manuel tarayıcı açılamadı (${label}): ${e.message}`, 'bad');
    toast('Manuel tarayıcı hatası: ' + e.message, 'bad');
  } finally {
    if (btn) { btn.disabled = false; btn.innerHTML = orig; }
  }
}

async function captureManualCookies(id, btn){
  const targetId = id || _manualState?.account_id;
  if (!targetId) return toast('Önce bir hesap için «Manuel Outlook» açın.', 'warn');
  const orig = btn ? btn.innerHTML : '';
  if (btn) { btn.disabled = true; btn.innerHTML = '<span>⏳ Çekiliyor...</span>'; }
  addLiveLog(`🍪 Manuel çerez çekiliyor (${_manualState?.label || targetId})...`, 'run');
  try {
    const r = await api(`/admin/accounts/${targetId}/manual/cookies`, { method: 'POST' });
    if (r.ok) {
      addLiveLog(`✓ ${r.message}`, 'ok');
      toast(`✓ ${r.cookie_count} çerez kaydedildi!`, 'ok');
      _manualState = { active: false, account_id: null };
      if (_manualPollTimer) { clearInterval(_manualPollTimer); _manualPollTimer = null; }
      _renderManualBar();
      loadPool();
    } else {
      addLiveLog(`⚠ ${r.error || 'Çerez bulunamadı'}`, 'warn');
      toast(r.error || 'Çerez bulunamadı', 'warn');
    }
  } catch (e) {
    addLiveLog(`✗ Manuel çerez hatası: ${e.message}`, 'bad');
    toast('Manuel çerez hatası: ' + e.message, 'bad');
  } finally {
    if (btn) { btn.disabled = false; btn.innerHTML = orig; }
  }
}

async function closeManualSession(){
  try {
    await api('/admin/manual/close', { method: 'POST' });
    _manualState = { active: false, account_id: null };
    if (_manualPollTimer) { clearInterval(_manualPollTimer); _manualPollTimer = null; }
    _renderManualBar();
    renderPoolTable();
    addLiveLog('Manuel Outlook tarayıcısı kapatıldı.', 'srv');
  } catch (e) {
    toast('Kapatma hatası: ' + e.message, 'bad');
  }
}

function _nowClock(){
  const d = new Date();
  return d.toTimeString().slice(0, 8);
}

function addLiveLog(msg, kind='info'){
  const body = $('liveLogBody');
  if (!body) return;
  if (_liveLogCollapsed) {
    _liveLogCollapsed = false;
    body.style.display = 'block';
    const tb = $('btnToggleLiveLog');
    if (tb) tb.textContent = 'Gizle';
  }
  if (body.children.length === 1 && body.firstElementChild?.textContent?.includes('canlı adımlar burada akacak')) {
    body.innerHTML = '';
  }
  const colors = { info: '#c9d1d9', run: '#58a6ff', ok: '#3fb950', warn: '#d29922', bad: '#f85149', srv: '#8b949e' };
  const div = document.createElement('div');
  div.style.color = colors[kind] || '#c9d1d9';
  div.textContent = `[${_nowClock()}] ${msg}`;
  body.appendChild(div);
  while (body.children.length > 120) body.removeChild(body.firstChild);
  body.scrollTop = body.scrollHeight;
}

function setLiveLogState(text, busy=false){
  const st = $('liveLogState');
  const dot = $('liveLogDot');
  if (st) st.textContent = text;
  if (dot) dot.style.background = busy ? '#58a6ff' : '#3fb950';
}

function clearLiveLog(){
  const body = $('liveLogBody');
  if (body) body.innerHTML = `<div style="color:var(--muted)">${esc(t('Log cleared.'))}</div>`;
  _liveLogSeen.clear();
}

function toggleLiveLog(){
  const box = $('liveLogBox');
  if (!box) return;
  const hidden = box.style.display === 'none';
  _liveLogCollapsed = !hidden;
  box.style.display = hidden ? 'block' : 'none';
}

async function refreshServerLogs(onlyNew=false){
  try{
    const r = await api('/admin/logs?lines=25');
    const lines = r.lines || [];
    if (!onlyNew) {
      if (!lines.length) addLiveLog('Sunucu logunda kayıt bulunamadı.', 'srv');
      for (const ln of lines) {
        if (!_liveLogSeen.has(ln)) {
          _liveLogSeen.add(ln);
          addLiveLog(ln, 'srv');
        }
      }
      return;
    }
    for (const ln of lines) {
      if (!_liveLogSeen.has(ln)) {
        _liveLogSeen.add(ln);
        addLiveLog(ln, 'srv');
      }
    }
  }catch(e){
    if (!onlyNew) addLiveLog('Sunucu logu okunamadı: ' + e.message, 'warn');
  }
}

async function testAcc(id, btn){
  const acc = accounts.find(a => a.id === id);
  const label = acc?.label || id;
  const origHtml = btn ? btn.innerHTML : '';
  const startedAt = Date.now();
  let sec = 0;

  // Prime seen server log lines so only NEW log lines stream during this test
  try {
    const initLogs = await api('/admin/logs?lines=25');
    for (const ln of (initLogs.lines || [])) _liveLogSeen.add(ln);
  } catch(_) {}

  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<span>⏳ Test (0s)</span>';
  }
  setLiveLogState(`Test ediliyor: ${label} (0s)`, true);
  addLiveLog(`▶ Test başlatıldı: ${label} — muse.ai oturumu açılıyor ve çerez doğrulanıyor...`, 'run');
  toast(`Test başlatıldı: ${label}`);

  const tickTimer = setInterval(() => {
    sec = Math.floor((Date.now() - startedAt) / 1000);
    if (btn) btn.innerHTML = `<span>⏳ Test (${sec}s)</span>`;
    setLiveLogState(`Test ediliyor: ${label} (${sec}s)`, true);
  }, 1000);

  const logTimer = setInterval(() => {
    refreshServerLogs(true);
  }, 2000);

  try{
    const r = await api(`/admin/accounts/${id}/test`, {method:'POST'});
    const elapsed = ((Date.now() - startedAt) / 1000).toFixed(1);
    await refreshServerLogs(true);
    const weekly = r.quota?.weekly_used_pct ?? '?';
    const extra = r.quota?.extra_text ? ` | Ek: ${r.quota.extra_text}` : '';
    const quotaStatus = r.quota_error
      ? ` | Kota okunamadı: ${r.quota_error}`
      : r.quota
        ? ` | Haftalık Kota: %${weekly}${extra}`
        : '';
    if (r.ok && !r.quota_error) {
      addLiveLog(`✓ ${label} (${elapsed}s) — Oturum geçerli${quotaStatus}`, 'ok');
      toast(`✓ ${label} geçerli (Haftalık %${weekly})`, 'ok');
    } else if (r.ok) {
      addLiveLog(`⚠ ${label} (${elapsed}s) — Oturum geçerli${quotaStatus}`, 'warn');
      toast(`⚠ ${label}: ${r.quota_error}`, 'warn');
    } else {
      addLiveLog(`✗ ${label} (${elapsed}s) — Başarısız: ${r.message}`, 'bad');
      toast(`✗ ${label}: ${r.message}`, 'bad');
    }
    loadPool();
  }catch(e){
    const elapsed = ((Date.now() - startedAt) / 1000).toFixed(1);
    addLiveLog(`✗ ${label} (${elapsed}s) — İstek hatası: ${e.message}`, 'bad');
    toast('Test hatası: ' + e.message, 'bad');
  }finally{
    clearInterval(tickTimer);
    clearInterval(logTimer);
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = origHtml || '<span>Test Et</span>';
    }
    setLiveLogState('Hazır', false);
  }
}

let proxyAccountId = null;
let proxyBusy = false;
function updateProxyMode(){
  const enabled = $('proxyMode').value === 'proxy';
  $('proxyFields').hidden = !enabled;
  for (const id of ['proxyServer', 'proxyUsername', 'proxyPassword']) $(id).disabled = !enabled || proxyBusy;
  $('proxyServer').required = enabled;
  $('proxyMode').disabled = proxyBusy;
  $('proxySave').disabled = proxyBusy;
  const saved = accounts.find(a => a.id === proxyAccountId)?.proxy;
  $('proxyRemove').disabled = proxyBusy || !saved;
  $('proxyTest').disabled = proxyBusy || !enabled || !$('proxyServer').value.trim();
}
function proxyHasChanges(){
  const saved = accounts.find(a => a.id === proxyAccountId)?.proxy;
  if ($('proxyMode').value !== (saved ? 'proxy' : 'default')) return true;
  return !!saved && ($('proxyServer').value.trim() !== saved.server
    || $('proxyUsername').value !== (saved.username || '') || !!$('proxyPassword').value);
}
function openProxy(id){
  const account = accounts.find(a => a.id === id);
  if (!account) return;
  proxyAccountId = id;
  proxyBusy = false;
  $('proxyForm').reset();
  $('proxyMode').value = account.proxy ? 'proxy' : 'default';
  $('proxyServer').value = account.proxy?.server || '';
  $('proxyUsername').value = account.proxy?.username || '';
  $('proxyError').textContent = '';
  $('proxyResult').textContent = '';
  updateProxyMode();
  $('proxyDialog').showModal();
  $(account.proxy ? 'proxyServer' : 'proxyMode').focus();
}
$('proxyDialog').addEventListener('close', () => {
  $('proxyForm').reset();
  proxyAccountId = null;
  proxyBusy = false;
});
$('proxyMode').addEventListener('change', updateProxyMode);
$('proxyForm').addEventListener('input', () => {
  $('proxyResult').textContent = '';
  $('proxyError').textContent = '';
  updateProxyMode();
});
async function saveProxy(remove){
  const id = proxyAccountId;
  if (!id || proxyBusy) return;
  let proxy = null;
  if (!remove && $('proxyMode').value === 'proxy'){
    proxy = {server: $('proxyServer').value.trim(), username: $('proxyUsername').value};
    if ($('proxyPassword').value) proxy.password = $('proxyPassword').value;
  }
  proxyBusy = true;
  updateProxyMode();
  $('proxyError').textContent = '';
  $('proxyResult').textContent = '';
  try{
    await api('/admin/accounts/' + encodeURIComponent(id), {method:'PATCH', body:JSON.stringify({proxy})});
    if (proxyAccountId === id) $('proxyDialog').close();
    toast(proxy ? 'Proxy saved; takes effect on next request' : 'Proxy removed; using default network', 'ok');
    await loadPool();
  }catch(e){
    if (proxyAccountId === id) $('proxyError').textContent = e.message;
  }finally{
    if (proxyAccountId === id) { proxyBusy = false; updateProxyMode(); }
  }
}
async function testProxy(){
  const id = proxyAccountId;
  if (!id || proxyBusy) return;
  $('proxyError').textContent = '';
  if (!$('proxyServer').value.trim()) {
    $('proxyError').textContent = 'Enter a proxy URL';
    return;
  }
  const proxy = {server: $('proxyServer').value.trim(), username: $('proxyUsername').value};
  if ($('proxyPassword').value) proxy.password = $('proxyPassword').value;
  proxyBusy = true;
  updateProxyMode();
  $('proxyResult').textContent = 'Checking egress and Muse session through the entered proxy…';
  try{
    const r = await api('/admin/accounts/' + encodeURIComponent(id) + '/proxy/test', {method:'POST', body:JSON.stringify({proxy})});
    const label = value => value === true ? 'OK' : value === false ? 'Failed' : 'Unconfirmed';
    const lines = ['Proxy: ' + label(r.proxy_reachable)];
    if (r.exit_ip) lines.push('Exit IP: ' + r.exit_ip);
    if ('session_ok' in r) lines.push('Muse session: ' + label(r.session_ok));
    if (r.workspace_status) lines.push('Workspace: ' + r.workspace_status);
    if (r.message) lines.push(r.message);
    if (proxyAccountId === id) {
      $('proxyResult').textContent = lines.join('\n');
      $('proxyResult').style.color = r.ok ? 'var(--ok)' : 'var(--warn)';
    }
    await loadPool();
  }catch(e){
    if (proxyAccountId === id) {
      $('proxyResult').textContent = '';
      $('proxyError').textContent = e.message;
    }
  }finally{
    if (proxyAccountId === id) { proxyBusy = false; updateProxyMode(); }
  }
}
$('proxyForm').addEventListener('submit', event => { event.preventDefault(); saveProxy(false); });
$('proxyRemove').addEventListener('click', () => saveProxy(true));
$('proxyTest').addEventListener('click', testProxy);

async function keepaliveOne(id){
  toast('Silently renewing the session for this account…');
  try{
    const r = await api(`/admin/accounts/${id}/keepalive`, {method:'POST'});
    toast(r.ok ? `✓ Keep-alive succeeded; new expiry updated` : `✗ Keep aliveFailed: ${r.error||'unknown error'}`, r.ok ? 'ok' : 'bad');
    loadPool();
  }catch(e){ toast('Keep-alive failed: ' + e.message, 'bad'); }
}

async function keepaliveAll(){
  const btn = $('btnKeepaliveAll');
  if (btn) { btn.disabled = true; btn.innerText = 'Keeping alive…'; }
  toast('Waking the headless browser to silently renew and keep the account pool alive…', 'warn');
  try{
    const r = await api('/admin/accounts/keepalive?force=true', {method:'POST'});
    if (r.status === 'busy') {
      toast('A keep-alive job is already running in the background; check back shortly', 'warn');
    } else {
      toast(`✓ Refreshed ${r.refreshed_count || 0} account(s), skipped ${r.skipped_count || 0}`, 'ok');
    }
    loadPool();
  }catch(e){ toast('Keepalive failed: ' + e.message, 'bad'); }
  finally{
    if (btn) { btn.disabled = false; btn.innerText = '⚡ Keep all accounts alive now'; }
  }
}

async function toggleAcc(id, enabled){
  try{
    await api(`/admin/accounts/${id}`, {method:'PATCH', body: JSON.stringify({enabled})});
    toast(enabled ? 'Enabled' : 'Disabled', 'ok'); loadPool();
  }catch(e){ toast('Action failed: ' + e.message, 'bad'); }
}

async function renameAcc(id, old){
  const label = prompt('New account label:', old);
  if (label === null || !label.trim()) return;
  try{
    await api(`/admin/accounts/${id}`, {method:'PATCH', body: JSON.stringify({label: label.trim()})});
    toast('Label updated', 'ok'); loadPool();
  }catch(e){ toast('Rename failed: ' + e.message, 'bad'); }
}

async function updateCookies(id){
  const v = prompt('Paste the latest cookie string for this account:');
  if (!v || !v.trim()) return;
  try{
    const r = await api(`/admin/accounts/${id}/cookies`, {method:'POST', body: JSON.stringify({cookie_header: v.trim()})});
    toast(`Cookies updated (${r.cookie_count})`, 'ok'); loadPool();
  }catch(e){ toast('Update failed: ' + e.message, 'bad'); }
}

async function delAcc(id, label){
  if (!confirm(`Delete account "${label}"? This cannot be undone.`)) return;
  try{
    await api(`/admin/accounts/${id}`, {method:'DELETE'});
    toast('Deleted', 'ok'); loadPool();
  }catch(e){ toast('Delete failed: ' + e.message, 'bad'); }
}

