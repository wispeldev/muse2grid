/* ================= PC Bridge (Two-Way Remote Muse Connector) ================= */
let _bridgeStatus = null;
let _bridgeLastPlainToken = '';
let _bridgePollTimer = null;

function _bridgeSetBadge(count) {
  const el = $('navBridgeBadge');
  if (!el) return;
  const n = Number(count) || 0;
  el.textContent = String(n);
  el.style.display = n > 0 ? 'inline-block' : 'none';
  el.classList.toggle('show', n > 0);
  el.classList.toggle('bridge-alert', n > 0);
}

function _bridgeIsTabActive() {
  const sec = $('tab-bridge');
  return !!(sec && sec.classList.contains('active'));
}

function _bridgeFormatTime(ts) {
  if (!ts) return '—';
  const n = Number(ts);
  if (!Number.isFinite(n)) return String(ts);
  return fmtTime(n > 1e12 ? Math.floor(n / 1000) : n);
}

function _bridgeRenderStatus(s) {
  _bridgeStatus = s;
  if (!s) return;

  const en = !!s.enabled;
  if ($('bridgeEnabledToggle')) $('bridgeEnabledToggle').checked = en;
  if ($('bridgeEnabledLbl')) $('bridgeEnabledLbl').textContent = t(en ? 'Bridge Enabled' : 'Bridge Disabled');

  const tun = s.tunnel || {};
  const tState = tun.status || 'stopped';
  const pill = $('bridgeTunnelPill');
  if (pill) {
    pill.className = 'pill ' + (tState === 'running' ? 'on' : (tState === 'error' ? 'off' : ''));
    const labelMap = {
      running: t('Running'),
      starting: t('Starting…'),
      stopped: t('Stopped'),
      error: t('Error'),
    };
    pill.innerHTML = `<span class="led"></span>${esc(t('Tunnel'))} <b>${esc(labelMap[tState] || tState)}</b>`;
  }

  const mcpUrl = tun.mcp_url || s.local_mcp_url || (location.origin + '/mcp/bridge');
  if ($('bridgeEndpointUrl')) $('bridgeEndpointUrl').value = mcpUrl;

  const note = $('bridgeTunnelNote');
  if (note) {
    if (tun.error) {
      note.textContent = tun.error;
      note.style.color = 'var(--bad)';
    } else if (tState === 'running' && tun.mcp_url) {
      note.style.color = 'var(--ok)';
      const grantPart = (s.timed_grant_remaining_s > 0)
        ? ` · ${Math.ceil(s.timed_grant_remaining_s / 60)}m auto-approve active`
        : '';
      note.textContent = `HTTPS Quick Tunnel active${grantPart}`;
    } else {
      note.style.color = '';
      note.textContent = t('Start the Cloudflare Quick Tunnel to expose a temporary HTTPS endpoint for Muse Custom Connector.');
    }
  }

  if ($('btnBridgeTunnelStart')) $('btnBridgeTunnelStart').disabled = (tState === 'running' || tState === 'starting');
  if ($('btnBridgeTunnelStop')) $('btnBridgeTunnelStop').disabled = (tState === 'stopped');
  if ($('btnBridgeInstallCf')) {
    $('btnBridgeInstallCf').style.display = tun.cloudflared_available ? 'none' : 'inline-flex';
  }

  // Remote approval section
  const remOn = !!s.remote_approval_enabled;
  const hasPin = !!s.has_approval_pin;
  if ($('bridgeRemoteApprovalToggle')) $('bridgeRemoteApprovalToggle').checked = remOn;
  if ($('bridgeRemoteApprovalLbl')) $('bridgeRemoteApprovalLbl').textContent = t(remOn ? 'Enabled' : 'Disabled');
  const pinBadge = $('bridgePinBadge');
  if (pinBadge) {
    pinBadge.className = 'badge ' + (hasPin ? 'ok' : 'mute');
    pinBadge.textContent = t(hasPin ? 'PIN set' : 'Not set');
  }
  const approvalUrl = tun.approval_url || (remOn ? (location.origin + '/approval') : '');
  if ($('bridgeApprovalUrl')) $('bridgeApprovalUrl').value = approvalUrl;
  const openBtn = $('bridgeApprovalOpen');
  if (openBtn) {
    if (approvalUrl && remOn && hasPin) {
      openBtn.href = approvalUrl;
      openBtn.style.display = 'inline-flex';
    } else {
      openBtn.style.display = 'none';
    }
  }

  // Permissions
  const p = s.permissions || {};
  if ($('bridgePermRead')) $('bridgePermRead').checked = !!p.read_files;
  if ($('bridgePermWrite')) $('bridgePermWrite').checked = !!p.write_files;
  if ($('bridgePermExec')) $('bridgePermExec').checked = !!p.run_commands;
  if ($('bridgePermInbox')) $('bridgePermInbox').checked = !!p.agent_inbox;

  // Allowed folders
  _bridgeRenderFolders(s.allowed_dirs || []);

  // Tokens
  _bridgeRenderTokens(s.tokens || []);

  // Pending badge
  _bridgeSetBadge(s.pending_approvals_count || 0);
}

function _bridgeRenderFolders(dirs) {
  const el = $('bridgeFoldersList');
  if (!el) return;
  if (!dirs.length) {
    el.innerHTML = `<div class="empty">${esc(t('No allowed folders configured.'))}</div>`;
    return;
  }
  el.innerHTML = dirs.map((d, idx) => `
    <div class="bridge-list-item">
      <div class="bridge-list-meta">
        <span class="bridge-list-title mono" data-no-i18n>${esc(d)}</span>
      </div>
      <button type="button" class="danger mini" onclick="bridgeRemoveFolderByIdx(${idx})">${esc(t('Remove'))}</button>
    </div>
  `).join('');
}

function _bridgeRenderTokens(tokens) {
  const el = $('bridgeTokensList');
  if (!el) return;
  const active = (tokens || []).filter((tk) => !tk.revoked);
  if (!active.length) {
    el.innerHTML = `<div class="empty">${esc(t('No active bridge tokens yet.'))}</div>`;
    return;
  }
  el.innerHTML = active.map((tk) => {
    const used = tk.last_used_at ? ago(tk.last_used_at) : 'Never';
    return `
      <div class="bridge-list-item">
        <div class="bridge-list-meta">
          <span class="bridge-list-title">${esc(tk.name || 'Bridge Token')} <code data-no-i18n>${esc(tk.prefix || '')}…</code></span>
          <span class="bridge-list-sub" data-no-i18n>Created ${_bridgeFormatTime(tk.created_at)} · Last used: ${esc(used)}</span>
        </div>
        <button type="button" class="danger mini" onclick="bridgeRevokeToken('${esc(tk.id)}')">${esc(t('Revoke'))}</button>
      </div>
    `;
  }).join('');
}

function _bridgeRenderApprovals(data) {
  const list = (data && Array.isArray(data.pending)) ? data.pending : [];
  _bridgeSetBadge(list.length);

  const badge = $('bridgePendingCountBadge');
  if (badge) {
    badge.className = 'badge ' + (list.length > 0 ? 'warn' : 'mute');
    badge.textContent = list.length > 0 ? `${list.length} ${t('Pending')}` : t('0 pending');
  }

  const el = $('bridgeApprovalsList');
  if (!el) return;
  if (!list.length) {
    el.innerHTML = `<div class="empty">${esc(t('No pending approval requests.'))}</div>`;
    return;
  }

  el.innerHTML = list.map((req) => {
    const tool = req.tool || 'tool';
    const isHigh = tool === 'run_command';
    const isMed = tool === 'write_file';
    const riskCls = isHigh ? 'bad' : (isMed ? 'warn' : 'info');
    const riskLbl = isHigh ? t('High Risk') : (isMed ? t('Medium Risk') : t('Low Risk'));
    const rem = req.remaining_s != null ? `${Math.max(0, Math.ceil(req.remaining_s))}s` : '';
    let preview = '';
    if (req.details && typeof req.details === 'object') {
      if (req.details.command) {
        preview = (req.details.cwd ? `[cwd: ${req.details.cwd}]\n` : '') + req.details.command;
      } else if (req.details.path) {
        preview = req.details.path + (req.details.preview ? `\n\n${req.details.preview}` : '');
      } else {
        try { preview = JSON.stringify(req.details, null, 2); } catch (_) { preview = String(req.details); }
      }
    } else if (req.details) {
      preview = String(req.details);
    }

    return `
      <div class="bridge-approval-card ${isHigh ? 'risk-high' : ''}">
        <div class="bridge-approval-head">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
            <code data-no-i18n>${esc(tool)}</code>
            <span class="badge ${riskCls}">${esc(riskLbl)}</span>
            ${req.actor ? `<span class="tag" data-no-i18n>${esc(req.actor)}</span>` : ''}
          </div>
          <span class="mono" data-no-i18n>${esc(rem)}</span>
        </div>
        ${req.summary ? `<div style="font-size:13px;color:var(--text)">${esc(req.summary)}</div>` : ''}
        ${preview ? `<pre class="bridge-code-preview" data-no-i18n>${esc(preview)}</pre>` : ''}
        <div class="bridge-approval-acts">
          <button type="button" class="mini" onclick="bridgeDecideApproval('${esc(req.id)}','approve',0)">${esc(t('Approve'))}</button>
          <button type="button" class="ghost mini" onclick="bridgeDecideApproval('${esc(req.id)}','approve',15)">${esc(t('Approve + 15m'))}</button>
          <button type="button" class="danger mini" onclick="bridgeDecideApproval('${esc(req.id)}','reject',0)">${esc(t('Reject'))}</button>
        </div>
      </div>
    `;
  }).join('');
}

function _bridgeRenderTasks(data) {
  const tasks = (data && Array.isArray(data.tasks)) ? data.tasks : [];
  const badge = $('bridgeTasksCountBadge');
  if (badge) {
    const pendingCnt = tasks.filter((x) => x.status === 'pending' || x.status === 'in_progress').length;
    badge.className = 'badge ' + (pendingCnt > 0 ? 'info' : 'mute');
    badge.textContent = tasks.length > 0 ? `${tasks.length} (${pendingCnt} ${t('Pending')})` : t('0 tasks');
  }

  const el = $('bridgeTasksList');
  if (!el) return;
  if (!tasks.length) {
    el.innerHTML = `<div class="empty">${esc(t('No agent tasks in inbox.'))}</div>`;
    return;
  }

  el.innerHTML = tasks.slice(0, 20).map((tk) => {
    const st = tk.status || 'pending';
    const stCls = st === 'done' ? 'ok' : (st === 'failed' || st === 'cancelled' ? 'bad' : 'warn');
    const stLbl = st === 'done' ? t('Done') : (st === 'failed' ? t('Failed') : t('Pending'));
    const noteId = 'btNote_' + esc(tk.id);
    const actionable = (st === 'pending' || st === 'in_progress');
    return `
      <div class="bridge-task-card">
        <div class="bridge-approval-head">
          <span class="bridge-list-title">${esc(tk.title || tk.id)}</span>
          <span class="badge ${stCls}">${esc(stLbl)}</span>
        </div>
        ${tk.instructions ? `<div style="font-size:12.5px;color:var(--muted);white-space:pre-wrap">${esc(tk.instructions)}</div>` : ''}
        <div class="bridge-list-sub" data-no-i18n>
          ${tk.target_agent ? `Agent: ${esc(tk.target_agent)} · ` : ''}${tk.workspace_dir ? `${esc(tk.workspace_dir)} · ` : ''}${_bridgeFormatTime(tk.created_at)}
        </div>
        ${tk.result ? `<pre class="bridge-code-preview" data-no-i18n>${esc(tk.result)}</pre>` : ''}
        ${actionable ? `
          <div class="bridge-task-foot">
            <input type="text" id="${noteId}" placeholder="${esc(t('Result note (optional)'))}" autocomplete="off">
            <button type="button" class="mini" onclick="bridgeUpdateTask('${esc(tk.id)}','done','${noteId}')">${esc(t('Mark Done'))}</button>
            <button type="button" class="danger mini" onclick="bridgeUpdateTask('${esc(tk.id)}','failed','${noteId}')">${esc(t('Mark Failed'))}</button>
          </div>
        ` : ''}
      </div>
    `;
  }).join('');
}

function _bridgeRenderAudit(data) {
  const entries = (data && Array.isArray(data.entries)) ? data.entries : [];
  const tbody = $('bridgeAuditBody');
  if (!tbody) return;
  if (!entries.length) {
    tbody.innerHTML = `<tr><td colspan="4" class="empty">${esc(t('No audit events yet.'))}</td></tr>`;
    return;
  }

  tbody.innerHTML = entries.slice(0, 60).map((e) => {
    const st = String(e.status || '');
    const stCls = (st === 'ok' || st === 'approved') ? 'ok'
      : (st === 'rejected' || st === 'blocked' || st === 'error' || st === 'denied' ? 'bad' : 'mute');
    let target = '';
    if (e.detail && typeof e.detail === 'object') {
      target = e.detail.path || e.detail.command || e.detail.dir || e.detail.title || e.detail.reason || '';
    } else if (e.detail) {
      target = String(e.detail);
    }
    return `
      <tr>
        <td class="mono" style="white-space:nowrap" data-no-i18n>${esc(_bridgeFormatTime(e.ts))}</td>
        <td><code data-no-i18n>${esc(e.tool || e.event || '—')}</code></td>
        <td class="mono ellip" title="${esc(target)}" data-no-i18n>${esc(target || '—')}</td>
        <td><span class="badge ${stCls}" data-no-i18n>${esc(st || '—')}</span></td>
      </tr>
    `;
  }).join('');
}

async function loadBridgeStatus() {
  try {
    const s = await api('/admin/bridge/status');
    _bridgeRenderStatus(s);
    return s;
  } catch (e) {
    return null;
  }
}

async function loadBridgeApprovals() {
  try {
    const d = await api('/admin/bridge/approvals');
    _bridgeRenderApprovals(d);
  } catch (e) {}
}

async function loadBridgeTasks() {
  try {
    const d = await api('/admin/bridge/tasks');
    _bridgeRenderTasks(d);
  } catch (e) {}
}

async function loadBridgeAudit() {
  try {
    const d = await api('/admin/bridge/audit?limit=80');
    _bridgeRenderAudit(d);
  } catch (e) {}
}

async function loadBridgeAll(manual) {
  await Promise.all([
    loadBridgeStatus(),
    loadBridgeApprovals(),
    loadBridgeTasks(),
    loadBridgeAudit(),
  ]);
  if (manual) toast('Refreshed', 'ok');
}

async function bridgeSaveConfig(patch, okMsg) {
  try {
    const res = await api('/admin/bridge/config', {
      method: 'PATCH',
      body: JSON.stringify(patch),
    });
    _bridgeRenderStatus(res);
    if (okMsg !== false) toast(t(okMsg || 'Bridge settings saved'), 'ok');
    return res;
  } catch (e) {
    toast(e.message, 'bad');
    await loadBridgeStatus();
    return null;
  }
}

async function bridgeToggleEnabled(enabled) {
  await bridgeSaveConfig({ enabled: !!enabled });
}

async function bridgeSavePermissions() {
  const permissions = {
    read_files: !!($('bridgePermRead') && $('bridgePermRead').checked),
    write_files: !!($('bridgePermWrite') && $('bridgePermWrite').checked),
    run_commands: !!($('bridgePermExec') && $('bridgePermExec').checked),
    agent_inbox: !!($('bridgePermInbox') && $('bridgePermInbox').checked),
  };
  await bridgeSaveConfig({ permissions });
}

async function bridgeAddFolder() {
  const inp = $('bridgeFolderInput');
  const dir = (inp ? inp.value : '').trim();
  if (!dir) return;
  const res = await bridgeSaveConfig({ add_dir: dir }, 'Folder added');
  if (res && inp) inp.value = '';
}

async function bridgeRemoveFolder(dir) {
  await bridgeSaveConfig({ remove_dir: dir }, 'Folder removed');
}

async function bridgeRemoveFolderByIdx(idx) {
  const dirs = (_bridgeStatus && Array.isArray(_bridgeStatus.allowed_dirs)) ? _bridgeStatus.allowed_dirs : [];
  if (idx < 0 || idx >= dirs.length) return;
  await bridgeRemoveFolder(dirs[idx]);
}

async function bridgeSetPin() {
  const inp = $('bridgeApprovalPin');
  const pin = (inp ? inp.value : '').trim();
  if (pin.length < 4) {
    toast('PIN must be at least 4 characters', 'warn');
    return;
  }
  const res = await bridgeSaveConfig({ approval_pin: pin }, 'Approval PIN updated');
  if (res && inp) inp.value = '';
}

async function bridgeCreateToken() {
  const inp = $('bridgeTokenName');
  const name = (inp ? inp.value : '').trim() || 'Muse Connector';
  const btn = $('btnBridgeGenToken');
  if (btn) btn.disabled = true;
  try {
    const res = await api('/admin/bridge/tokens', {
      method: 'POST',
      body: JSON.stringify({ name }),
    });
    _bridgeLastPlainToken = res.token || '';
    if ($('bridgeNewTokenVal')) $('bridgeNewTokenVal').value = _bridgeLastPlainToken;
    if ($('bridgeNewTokenBox')) $('bridgeNewTokenBox').style.display = 'block';
    if (inp) inp.value = '';
    toast(t('Bridge token created'), 'ok');
    await loadBridgeStatus();
  } catch (e) {
    toast(e.message, 'bad');
  } finally {
    if (btn) btn.disabled = false;
  }
}

function bridgeDismissNewToken() {
  _bridgeLastPlainToken = '';
  if ($('bridgeNewTokenVal')) $('bridgeNewTokenVal').value = '';
  if ($('bridgeNewTokenBox')) $('bridgeNewTokenBox').style.display = 'none';
}

async function bridgeCopyConnectorPrompt() {
  const url = ($('bridgeEndpointUrl') ? $('bridgeEndpointUrl').value.trim() : '') || (location.origin + '/mcp/bridge');
  const tok = _bridgeLastPlainToken || ($('bridgeNewTokenVal') ? $('bridgeNewTokenVal').value.trim() : '');
  const promptText = [
    'Connect to my local PC Bridge MCP server with these Custom Connector details:',
    `- Server URL: ${url}`,
    `- Auth Header: Authorization: Bearer ${tok || '<YOUR_BRIDGE_TOKEN>'}`,
    '- Transport: Streamable HTTP (JSON-RPC 2.0)',
    '',
    'Once connected, call `list_allowed_dirs` first to inspect the folders I have shared with you.',
  ].join('\n');
  try {
    await navigator.clipboard.writeText(promptText);
    toast(t('Muse Custom Connector prompt copied'), 'ok');
  } catch (_) {
    await copyText(promptText);
  }
}

async function bridgeRevokeToken(tokenId) {
  try {
    await api('/admin/bridge/tokens/' + encodeURIComponent(tokenId), { method: 'DELETE' });
    toast(t('Bridge token revoked'), 'ok');
    await loadBridgeStatus();
  } catch (e) {
    toast(e.message, 'bad');
  }
}

async function bridgeStartTunnel() {
  const btn = $('btnBridgeTunnelStart');
  if (btn) { btn.disabled = true; btn.textContent = t('Starting…'); }
  try {
    await api('/admin/bridge/tunnel/start', { method: 'POST' });
    toast(t('Tunnel started'), 'ok');
    await loadBridgeStatus();
  } catch (e) {
    toast(e.message, 'bad');
    await loadBridgeStatus();
  } finally {
    if (btn) btn.textContent = t('Start Tunnel');
  }
}

async function bridgeStopTunnel() {
  const btn = $('btnBridgeTunnelStop');
  if (btn) { btn.disabled = true; btn.textContent = t('Stopping…'); }
  try {
    await api('/admin/bridge/tunnel/stop', { method: 'POST' });
    toast(t('Tunnel stopped'), 'ok');
    await loadBridgeStatus();
  } catch (e) {
    toast(e.message, 'bad');
    await loadBridgeStatus();
  } finally {
    if (btn) btn.textContent = t('Stop Tunnel');
  }
}

async function bridgeInstallCloudflared() {
  const btn = $('btnBridgeInstallCf');
  if (btn) { btn.disabled = true; btn.textContent = t('Installing…'); }
  try {
    await api('/admin/bridge/tunnel/install', { method: 'POST' });
    toast(t('cloudflared installed'), 'ok');
    await loadBridgeStatus();
  } catch (e) {
    toast(e.message, 'bad');
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = t('Install cloudflared'); }
  }
}

async function bridgeKillSwitch() {
  try {
    await api('/admin/bridge/kill', { method: 'POST' });
    toast(t('L1 Emergency Stop triggered — Bridge disabled and pending requests rejected'), 'warn');
    await loadBridgeAll(false);
  } catch (e) {
    toast(e.message, 'bad');
  }
}

async function bridgeDecideApproval(reqId, decision, timedGrantMinutes) {
  try {
    await api('/admin/bridge/approvals/' + encodeURIComponent(reqId) + '/decide', {
      method: 'POST',
      body: JSON.stringify({
        decision,
        timed_grant_minutes: Number(timedGrantMinutes) || 0,
      }),
    });
    const msg = decision === 'reject'
      ? 'Request rejected'
      : (timedGrantMinutes > 0 ? 'Request approved (+15m session)' : 'Request approved');
    toast(t(msg), decision === 'reject' ? 'warn' : 'ok');
    await Promise.all([loadBridgeStatus(), loadBridgeApprovals(), loadBridgeAudit()]);
  } catch (e) {
    toast(e.message, 'bad');
  }
}

async function bridgeUpdateTask(taskId, status, noteInputId) {
  const inp = $(noteInputId);
  const result = inp ? inp.value.trim() : '';
  try {
    await api('/admin/bridge/tasks/' + encodeURIComponent(taskId), {
      method: 'PATCH',
      body: JSON.stringify({ status, result }),
    });
    toast(t('Task updated'), 'ok');
    await Promise.all([loadBridgeTasks(), loadBridgeAudit()]);
  } catch (e) {
    toast(e.message, 'bad');
  }
}

(function initBridgeTab() {
  const btn = document.querySelector('nav.tabs button[data-t="bridge"]');
  if (btn) {
    btn.addEventListener('click', () => {
      loadBridgeAll(false);
    });
  }
  if (_bridgeIsTabActive()) {
    loadBridgeAll(false);
  } else if (KEY) {
    loadBridgeStatus();
  }
  if (!_bridgePollTimer) {
    _bridgePollTimer = setInterval(() => {
      if (authOK === false) return;
      if (_bridgeIsTabActive()) {
        loadBridgeAll(false);
      } else if (KEY) {
        loadBridgeStatus();
      }
    }, 5000);
  }
})();
