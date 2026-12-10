
async function runChat(){
  const btn = $('chatBtn'), box = $('chatRes');
  const prompt = ($('chatPrompt')?.value || '').trim();
  const sys = ($('chatSystem')?.value || '').trim();
  const saveFiles = !!$('chatSaveFiles')?.checked;
  if (!prompt) return toast(t('Please enter a message'), 'warn');

  const messages = [];
  if (sys) messages.push({role: 'system', content: sys});
  messages.push({role: 'user', content: prompt});

  btn.disabled = true;
  btn.innerHTML = '<span class="spin"></span>' + esc(t('Sending...'));
  box.className = 'result show';
  const t0 = Date.now();
  box.innerHTML = `<span class="spin"></span>${esc(t('Waiting for Muse response...'))}`;
  const ticker = setInterval(() => {
    const el = Math.floor((Date.now() - t0) / 1000);
    if (btn.disabled) {
      box.innerHTML = `<span class="spin"></span>${esc(t('Waiting for Muse response...'))} (${el}s)`;
    }
  }, 1000);

  try {
    const r = await api('/v1/chat/completions', {
      method: 'POST',
      headers: {'X-Muse-No-Pace': '1'},
      body: JSON.stringify({
        model: 'muse-spark',
        messages,
        stream: false,
        download_attachments: saveFiles
      })
    });
    clearInterval(ticker);
    const el = ((Date.now() - t0) / 1000).toFixed(1);
    const content = (r.choices && r.choices[0] && r.choices[0].message && r.choices[0].message.content) || '';
    const files = Array.isArray(r.muse_files) ? r.muse_files : [];
    let filesHtml = '';
    if (files.length) {
      filesHtml = '<div class="chat-files-row">' + files.map(f => {
        const nm = esc(f.name || 'file');
        const sz = f.size_bytes ? ` · ${fmtBytes(f.size_bytes)}` : '';
        if (f.url) {
          return `<a class="file-chip" href="${esc(f.url)}" target="_blank" download="${nm}">${nm}${sz} ↗</a>`;
        }
        return `<span class="file-chip">${nm}${sz}</span>`;
      }).join('') + '</div>';
      loadMedia();
    }
    box.innerHTML = `<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
        <span><b style="color:var(--ok)">✓ ${esc(t('Response received'))}</b>
        <span class="mono" style="color:var(--muted);margin-left:8px">${el}s · ${content.length} chars</span></span>
        <button type="button" class="ghost mini" onclick="copyText(this.dataset.txt)" data-txt="${esc(content)}">${esc(t('Copy'))}</button>
      </div>
      <div class="chat-answer">${esc(content || '(Empty response)')}</div>${filesHtml}`;
  } catch (e) {
    clearInterval(ticker);
    box.innerHTML = `<b style="color:var(--bad)">✗ ${esc(t('Chat request failed'))}</b><pre class="out">${esc(e.message)}</pre>`;
  } finally {
    btn.disabled = false;
    btn.textContent = t('Send message');
  }
}

function clearChatPlayground(){
  if ($('chatPrompt')) $('chatPrompt').value = '';
  if ($('chatRes')) { $('chatRes').className = 'result'; $('chatRes').innerHTML = ''; }
}

async function runImage(){
  const btn = $('imgBtn'), box = $('imgRes');
  const prompt = $('imgPrompt').value.trim();
  if (!prompt) return toast(t('Please enter a prompt'), 'warn');
  btn.disabled = true; btn.innerHTML = '<span class="spin"></span>' + esc(t('Generating...'));
  box.className = 'result show';
  box.innerHTML = '<span class="spin"></span>' + esc(t('Submitting image task; polling status while generating...'));
  const t0 = Date.now();
  try{
    let r = await api('/v1/images/tasks', {method:'POST',
      body: JSON.stringify({prompt, size: $('imgSize').value, timeout:600})});
    const taskId = r.id;
    const deadline = Date.now() + 15 * 60 * 1000;
    let failures = 0;
    while (r.status !== 'completed') {
      if (Date.now() >= deadline) throw new Error('Waited more than 15 minutes; check the result in Queue & Tasks and do not resubmit');
      if (r.status === 'failed') throw new Error(r.error || 'Image generation failed');
      box.textContent = `Task ${taskId} · ${r.status} · waited ${Math.floor((Date.now()-t0)/1000)}s`;
      await new Promise(resolve => setTimeout(resolve, 3000));
      try {
        r = await api('/v1/images/tasks/' + encodeURIComponent(taskId));
        failures = 0;
      } catch (e) {
        if (++failures >= 6) throw new Error('Status polling is temporarily failing; check Queue & Tasks and do not resubmit');
      }
    }
    const it = r.data[0];
    box.innerHTML = `<b style="color:var(--ok)">✓ ${esc(t('Generated successfully'))}</b>
      <span class="mono" style="color:var(--muted);margin-left:10px">${((Date.now()-t0)/1000).toFixed(1)}s · ${fmtBytes(it.bytes)}</span>
      <img src="${esc(it.url)}" alt="">
      <pre class="out">${esc(JSON.stringify(r, null, 2))}</pre>`;
    loadMedia(); loadTasks();
  }catch(e){
    box.innerHTML = `<b style="color:var(--bad)">✗ ${esc(t('Generation failed'))}</b><pre class="out">${esc(e.message)}</pre>`;
  }finally{ btn.disabled = false; btn.textContent = t('Generate image'); }
}

async function runVideo(){
  const btn = $('vidBtn'), box = $('vidRes');
  const prompt = $('vidPrompt').value.trim();
  if (!prompt) return toast(t('Please enter a prompt'), 'warn');
  btn.disabled = true; btn.innerHTML = '<span class="spin"></span>' + esc(t('Generating...'));
  box.className = 'result show';
  box.innerHTML = '<span class="spin"></span>' + esc(t('Creating video task…'));
  const t0 = Date.now();
  try{
    const task = await api('/v1/videos', {method:'POST', body: JSON.stringify({
      prompt, duration: parseInt($('vidDur').value) || 5, size: $('vidSize').value})});
    loadTasks();
    const tick = async () => {
      try {
        const s = await api('/v1/videos/' + task.id);
        const el = ((Date.now()-t0)/1000).toFixed(0);
        if (s.status === 'succeeded' || s.status === 'completed'){
          const vurl = (s.result && s.result.url) || s.url || '';
          const vbytes = (s.result && s.result.bytes) || 0;
          box.innerHTML = `<b style="color:var(--ok)">✓ ${esc(t('Generated successfully'))}</b>
            <span class="mono" style="color:var(--muted);margin-left:10px">${el}s · ${fmtBytes(vbytes)}</span>
            <video src="${esc(vurl)}" controls playsinline></video>
            <pre class="out">${esc(JSON.stringify(s, null, 2))}</pre>`;
          btn.disabled = false; btn.textContent = t('Generate video');
          loadMedia(); loadTasks();
        }else if (s.status === 'failed'){
          box.innerHTML = `<b style="color:var(--bad)">✗ ${esc(t('Generation failed'))}</b><pre class="out">${esc(s.error||'')}</pre>`;
          btn.disabled = false; btn.textContent = t('Generate video');
          loadTasks();
        }else{
          box.innerHTML = `<span class="spin"></span>Task ${esc(s.status)} · waited ${el}s (video usually takes 60-120s)...`;
          setTimeout(tick, 4000);
        }
      } catch (pollErr) {
        box.innerHTML = `<b style="color:var(--bad)">✗ ${esc(t('Generation failed'))}</b><pre class="out">${esc(pollErr.message || String(pollErr))}</pre>`;
        btn.disabled = false; btn.textContent = t('Generate video');
      }
    };
    tick();
  }catch(e){
    box.innerHTML = `<b style="color:var(--bad)">✗ ${esc(t('Failed to create task'))}</b><pre class="out">${esc(e.message)}</pre>`;
    btn.disabled = false; btn.textContent = t('Generate video');
  }
}
