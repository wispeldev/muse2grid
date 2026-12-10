
let _notifiedSha = localStorage.getItem('muse2api_notified_sha') || '';
let _dismissedSha = localStorage.getItem('muse2api_dismissed_sha') || '';
let _lastRepoStatus = null;

function toggleRepoPanel(){
  const el = $('repoPanel');
  if (!el) return;
  const show = el.style.display === 'none';
  el.style.display = show ? 'block' : 'none';
  if (show) loadRepoStatus(false);
}

function dismissUpdateBanner(){
  if (_lastRepoStatus && _lastRepoStatus.remote_sha){
    _dismissedSha = _lastRepoStatus.remote_sha;
    localStorage.setItem('muse2api_dismissed_sha', _dismissedSha);
  }
  $('updateBanner').classList.remove('show');
}

async function loadRepoStatus(force){
  try{
    let s = await api('/admin/update/check' + (force ? '?force=true' : ''));
    _lastRepoStatus = s;
    for (const id of ['repoHomeLink','repoPanelLink']) {
      const link=$(id); if(link){link.href=s.repo_url;link.title=s.repo_url;}
    }
    if($('repoPanelLink')) $('repoPanelLink').textContent=s.repo_url.replace('https://github.com/','')+' ↗';
    if($('repoCommitsLink')) $('repoCommitsLink').href=s.repo_url+'/commits/'+encodeURIComponent(s.repo_ref||'main');
    const badge = $('repoBadge');
    const topBtn = $('btnRepoTop');
    const desc = $('repoStatusDesc');
    const box = $('repoCommitsBox');
    const banner = $('updateBanner');
    const lVer = 'v' + (s.local_version || '1.5.0');
    const rVer = 'v' + (s.remote_version || s.local_version || '1.5.0');

    const state = s.has_update
      ? t('Update available')
      : s.up_to_date === true
        ? t('Up to date')
        : t('Version status unconfirmed');
    badge.className = 'badge ' + (s.has_update ? 'warn' : s.up_to_date === true ? 'ok' : 'mute');
    badge.textContent = `${state} · ${lVer} (${s.local_sha || 'unknown'})`;
    topBtn.classList.toggle('updpill-alert', !!s.has_update);
    topBtn.innerHTML = `<span id="repoTopTxt">${esc(lVer)} · ${esc(state)}</span>`;
    if ($('setUpdBadge')) {
      $('setUpdBadge').className = 'badge ' + (s.has_update ? 'warn' : s.up_to_date === true ? 'ok' : 'mute');
      $('setUpdBadge').textContent = `${lVer} · ${state}`;
    }
    if ($('setUpdMeta')) {
      const remTxt = s.remote_version ? `v${s.remote_version}` : (s.remote_sha || '—');
      $('setUpdMeta').innerHTML = `${esc(t('Installed:'))} <code>${esc(lVer)}</code> · ${esc(t('Latest on GitHub:'))} <code>${esc(remTxt)}</code>` +
        (s.remote_msg ? `<br><span style="color:var(--text)">${esc(s.remote_msg)}</span>` : '');
    }
    if ($('btnSetUpgrade')) {
      $('btnSetUpgrade').disabled = !!s.managed_deployment;
    }
    if ($('sideAppVer')) $('sideAppVer').textContent = lVer;
    if ($('sideUpdStatus')) $('sideUpdStatus').textContent = state;
    if ($('sideAppUpd')) $('sideAppUpd').classList.toggle('has-update', !!s.has_update);
    if ($('btnSideUpgrade')) $('btnSideUpgrade').disabled = !!s.managed_deployment;
    const bannerHighlights = LANG === 'en' ? (s.highlights_en || s.highlights) : s.highlights;
    $('updBannerVer').textContent = rVer + ' (' + (s.remote_sha || 'unknown') + ')';
    $('updBannerMsg').textContent = s.managed_deployment
      ? (LANG === 'en' ? 'Rebuild and switch the configured image to update.' : 'Rebuild and switch the configured image to update.')
      : ((bannerHighlights || [])[0] || s.remote_msg || state);
    banner.classList.toggle('show', !!s.has_update && !!s.remote_sha && s.remote_sha !== _dismissedSha);
    desc.innerHTML = `${LANG === 'en' ? 'Installed version: ' : 'Installed version: '}<code>${esc(lVer)}</code>(Commit: <code>${esc(s.local_sha || '—')}</code>) · ` +
      `${'Update source: '}<a href="${esc(s.repo_url)}" target="_blank">${esc(s.repo_url)}</a> / <code>${esc(s.repo_ref || 'main')}</code><br>` +
      `${'Remote version: '}<code>${esc(s.remote_version || 'Unknown')}</code>(Commit: <code>${esc(s.remote_sha || '—')}</code>)` +
      (s.check_error ? `<br>${esc(s.check_error)}` : '') +
      (s.managed_deployment ? '<br>Container deployment: rebuild from the configured branch to update.' : '');
    for (const id of ['btnRepoPull', 'btnBannerUpgrade']) {
      const btn = $(id); if (btn) btn.disabled = !!s.managed_deployment;
    }

    let html = '';
    const highlights = (LANG === 'en' && Array.isArray(s.highlights_en) && s.highlights_en.length) ? s.highlights_en : s.highlights;
    if (Array.isArray(highlights) && highlights.length){
      html += `<div style="margin-bottom:8px"><b style="color:var(--text)">✨ Release highlights (${esc(rVer)}): </b><ul style="margin:4px 0 0 18px;padding:0;color:var(--muted)">` +
        highlights.map(h => `<li>${esc(h)}</li>`).join('') + `</ul></div>`;
    }
    if (Array.isArray(s.recent_commits) && s.recent_commits.length){
      html += `<div><b style="color:var(--text)">📜 Recent commits in the official repository:</b><div style="margin-top:5px;display:flex;flex-direction:column;gap:4px">` +
        s.recent_commits.slice(0, 5).map(c =>
          `<div style="display:flex;gap:8px;align-items:center"><a href="${esc(c.url)}" target="_blank" class="mono" style="color:var(--accent)">[${esc(c.sha)}]</a><span>${esc(c.message)}</span><span class="mono" style="margin-left:auto">${esc((c.date||'').replace('T',' ').replace('Z',''))}</span></div>`
        ).join('') + `</div></div>`;
    }
    if (box) box.innerHTML = html || '<span style="color:var(--muted)">No commits yet</span>';
    if (force) toast(state, s.up_to_date === true ? 'ok' : 'warn');
  }catch(e){
    if ($('repoBadge')) { $('repoBadge').className = 'badge mute'; $('repoBadge').textContent = 'Awaiting auth'; }
  }
}

async function upgradeNow(){
  if (_lastRepoStatus?.managed_deployment) return toast('Container deployment: rebuild image from repo branch to update', 'warn');
  const upgradePrompt = LANG === 'tr'
    ? 'Güncelleme indirildikten sonra sunucu ve panel kapatılacaktır.\n\nDevam etmek istiyor musunuz?'
    : 'After the update is downloaded, the server and dashboard will close.\n\nDo you want to continue?';
  if (!confirm(upgradePrompt)) return;
  const btn1 = $('btnRepoPull'), btn2 = $('btnBannerUpgrade'), btn3 = $('btnSetUpgrade');
  if (btn1) { btn1.disabled = true; btn1.innerHTML = '<span class="spin"></span>' + esc(t('Updating…')); }
  if (btn2) { btn2.disabled = true; btn2.innerHTML = '<span class="spin"></span>' + esc(t('Updating…')); }
  if (btn3) { btn3.disabled = true; btn3.innerHTML = '<span class="spin"></span>' + esc(t('Updating…')); }
  try{
    const r = await api('/admin/update/upgrade', {method: 'POST', body: JSON.stringify({restart: true})});
    toast('✓ ' + (r.message || 'Update complete') + ' — restarting service, page will auto-refresh...', 'ok');
    $('updateBanner').classList.remove('show');
    let tries = 0;
    const waitReady = async () => {
      tries++;
      try{
        const hr = await fetch('/healthz?t=' + Date.now(), {cache: 'no-store'});
        if (hr.ok) { location.reload(); return; }
      }catch(_){}
      if (tries < 20) setTimeout(waitReady, 1000);
      else location.reload();
    };
    setTimeout(waitReady, 2500);
  }catch(e){
    toast(t('Online update failed: ') + e.message, 'bad');
    if (btn1) { btn1.disabled = false; btn1.textContent = t('Update from GitHub and restart'); }
    if (btn2) { btn2.disabled = false; btn2.textContent = t('Upgrade and restart'); }
    if (btn3) { btn3.disabled = false; btn3.textContent = t('Update Now'); }
  }
}

function downloadExtensionAndGuide(){
  const a = document.createElement('a');
  a.href = '/admin/extension';
  a.download = 'muse2grid-extension.zip';
  document.body.appendChild(a);
  a.click();
  a.remove();
  const dlg = $('extReloadDialog');
  if (dlg && typeof dlg.showModal === 'function') {
    dlg.showModal();
  }
  const box = $('extReloadSteps');
  if (box) {
    box.classList.add('is-highlighted');
    setTimeout(() => box.classList.remove('is-highlighted'), 2800);
  }
  toast(t('Extension ZIP downloaded — follow the 3 reload steps below'), 'ok');
}

let generationQueueLoaded = false;
function renderGenerationQueue(settings, config) {
  if (!settings) return;
  if (!generationQueueLoaded) { $('generationQueueTimeout').value = settings.queue_timeout; generationQueueLoaded = true; }
  $('generationQueueSummary').textContent = `Execution budget: video ${config.video_timeout}s · image ${config.image_timeout}s`;
}
async function saveGenerationQueue() {
  if (!$('generationQueueForm').reportValidity()) return;
  const button=$('generationQueueSave');button.disabled=true;
  try { await api('/admin/generation-queue',{method:'PUT',body:JSON.stringify({queue_timeout:Number($('generationQueueTimeout').value)})}); generationQueueLoaded=false;await loadStatus();toast('Queue settings saved','ok'); }
  catch(e){toast(e.message,'bad');}finally{button.disabled=false;}
}
function taskDuration(task) {
  if (task.total_elapsed == null && task.queue_elapsed == null) return task.elapsed ? `${task.elapsed}s` : '—';
  const total = task.total_elapsed ?? Math.max(0, Date.now()/1000 - task.created_at);
  const queue = task.status === 'queued' ? total : task.queue_elapsed || 0;
  const generation = task.elapsed ?? (task.status === 'processing' ? Math.max(0, total - queue) : 0);
  return `${'Queue'} ${queue.toFixed(1)}s<br>${'Generate'} ${generation.toFixed(1)}s<br>${'Total'} ${total.toFixed(1)}s`;
}



async function loadStatus(){
  try{
    const d = await api('/admin/status');
    if (typeof applyLocalToolsVisibility === 'function') applyLocalToolsVisibility(d.local_tools);
    renderGenerationQueue(d.generation_queue, d.config);
    $('pSvc').className = 'pill on';
    $('pSvc').innerHTML = '<span class="led"></span>Service <b>OK</b>';
    $('pBr').className = 'pill ' + (d.browser_running ? 'on' : 'off');
    $('pBr').innerHTML = `<span class="led"></span>Browser <b>${d.browser_running ? 'Running' : 'Idle'}</b>`;
    $('sMedia').textContent = d.media_count ?? 0;
    if (d.base_url){ $('dBase').textContent = d.base_url; $('inBase').value = d.base_url; }
  }catch(e){
    if (authOK === false){
      $('pSvc').className = 'pill';
      $('pSvc').innerHTML = '<span class="led"></span>Service <b>Login required</b>';
    } else {
      $('pSvc').className = 'pill off';
      $('pSvc').innerHTML = '<span class="led"></span>Service <b>' + esc(e.message).slice(0,28) + '</b>';
    }
  }
}

function refreshAll(){ loadStatus(); loadPool(); loadApikey(); loadRepoStatus(false); }

refreshAll();
setInterval(() => {
  loadStatus(); loadPool();
  if ($('tab-tasks').classList.contains('active')) loadTasks();
}, 8000);
setInterval(() => {
  loadRepoStatus(false);
}, 60000);
