/* One batch total; the server owns file identity, numbering and completed work. */
(function (global) {
  const el = id => document.getElementById(id);
  let endpoint = null, opening = false, visible = false, epoch = 0, phase = 'starting';
  let state = null, available = false, loading = null, lastRefresh = 0, receipt = '';
  const choice = el('michaels-batch-choice');
  let choiceBatches = [], choiceBusy = false;
  const total = () => Number(el('michaels-weekly-total').value);

  function draw() {
    el('michaels-weekly').dataset.connection = phase;
    if (state?.total != null && !el('michaels-weekly-total').value) el('michaels-weekly-total').value = state.total;
    const target = Number.isSafeInteger(total()) && total() > 0 ? total() : null;
    const completed = state?.completed || 0;
    const hasWork = !!(state?.has_xml || state?.has_pdf || completed);
    const showCounts = target != null || completed > 0;
    el('michaels-weekly-summary').hidden = !showCounts;
    el('michaels-weekly-progress').hidden = !showCounts;
    el('michaels-weekly-remaining').hidden = !showCounts;
    el('michaels-new-batch').hidden = !hasWork && !['failed','ended'].includes(phase);
    el('michaels-new-batch').textContent = phase === 'failed' ? 'Try again' : 'Start new batch';
    el('michaels-weekly-summary').textContent = target ? `${completed.toLocaleString()} of ${target.toLocaleString()} orders completed` : `${completed.toLocaleString()} orders completed`;
    el('michaels-weekly-remaining').textContent = target
      ? completed > target ? `${(completed-target).toLocaleString()} orders above your batch total` : `${(target-completed).toLocaleString()} ${target-completed === 1 ? 'order' : 'orders'} left in this batch`
      : 'Enter the total orders expected in this batch.';
    el('michaels-weekly-remaining').dataset.complete = String(target != null && completed >= target);
    const bar = el('michaels-weekly-progress');
    bar.max = target || 1; bar.value = Math.min(completed, bar.max);
    const outputPanel = el('generation-progress-dialog');
    const outputShown = !outputPanel.hidden && ['complete','partial'].includes(outputPanel.dataset.state);
    el('michaels-weekly-download').hidden = !(state?.saved_result_id || state?.run?.output_path) || outputShown;
    if (!el('michaels-weekly').hidden && state?.report && typeof global.renderReport === 'function') {
      const xmlOrders = state.report.summary.xml_orders;
      const gap = target != null && xmlOrders != null ? Math.max(0,target-xmlOrders) : null;
      let rows = state.report.rows;
      if (xmlOrders != null) {
        rows = rows.filter(row => !row.xml_total_gap);
        if (gap) rows = [...rows, {status:'XML needed',xml_total_gap:true,order_number:'',tracking:'',
          details:`${gap} orders`,source:'Not supplied',
          note:`${gap} more unique orders are needed in XML to reach the batch total. See any unmatched shipping labels for known identifiers.`}];
      }
      global.renderReport({...state.report,rows,summary:{...state.report.summary,
        weekly_total:target ?? 'Not entered',
        ...(xmlOrders != null ? {xml_needed:gap ?? 'Enter batch total'} : {}),
        remaining:target != null ? Math.max(0,target-completed) : 'Enter batch total'}});
    }
    if (!el('michaels-weekly').hidden && !global.LabelKitGenerationProgress.isActive()) el('btn-label').textContent = phase === 'starting' ? 'Connecting…' : phase === 'choosing' ? 'Choose a batch' : phase !== 'ready' ? 'Connection required' : hasWork ? 'Continue batch' : 'Generate documents';
    if (typeof global.checkReady === 'function') global.checkReady();
  }

  function refresh(force = false) {
    if (!endpoint || !visible) return Promise.resolve();
    if (loading) return force ? loading.then(() => refresh()) : loading;
    const generation = epoch, url = endpoint;
    loading = (async () => {
      try {
        const next = await global.LabelKitAPI.json(url, {}, 0);
        if (generation !== epoch) return;
        state = next;
        available = true;
        phase = 'ready';
        status(el('generation-progress-dialog').hidden ? receipt : '');
      } catch (error) {
        if (generation !== epoch) return;
        available = false;
        phase = error.status === 410 ? 'ended' : 'failed';
        status('Could not start this batch: ' + error.message, true);
      }
      draw();
    })().finally(() => { if (generation === epoch) loading = null; });
    return loading;
  }

  function status(message, error = false) {
    const node = el('michaels-weekly-status');
    node.textContent = message;
    node.hidden = !message;
    node.dataset.error = String(error);
  }

  function leave({discard = true} = {}) {
    epoch++;
    const hadVisit = !!(endpoint || state);
    endpoint = null; opening = false; state = null; available = false; loading = null; receipt = '';
    if (discard) el('michaels-weekly-total').value = '';
    if (choice.open) choice.close();
    if (discard) global.LabelKitGenerationProgress.close();
    if (discard && hadVisit && typeof global.clearMichaelsBatchUploads === 'function') global.clearMichaelsBatchUploads();
  }

  async function openCurrentLocalPreview() {
    // Review servers share static files. An older process may serve this UI while
    // lacking its routes. The ignored launcher marker names the current preview.
    const loopback = hostname => ['localhost', '127.0.0.1', '[::1]'].includes(hostname);
    if (!loopback(global.location.hostname)) return false;
    try {
      const response = await fetch('/assets/local-preview.json', {cache:'no-store'});
      if (!response.ok) return false;
      const marker = await response.json();
      const target = new URL(marker.origin);
      if (marker.app_id !== 'merged-labelkit' || marker.capability !== 'michaels-temporary'
          || target.protocol !== 'http:' || !loopback(target.hostname)
          || target.username || target.password || target.origin === global.location.origin) return false;
      const api = await fetch('/openapi.json', {cache:'no-store'});
      if (!api.ok) return false;
      const schema = await api.json();
      if (schema.paths?.['/michaels/temporary/{visit_id}']) {
        if (!marker.version) return false;
        const health = await fetch('/health', {cache:'no-store'});
        if (!health.ok || (await health.json()).version === marker.version) return false;
      }
      global.location.replace(target.origin + '/#michaels');
      return true;
    } catch { return false; }
  }

  function drawChoice() {
    const saved = choiceBatches.find(batch => batch.visit_id === el('michaels-batch-select').value) || choiceBatches[0];
    const existing = !!saved;
    el('michaels-batch-clear-warning').querySelector('strong').textContent = choiceBatches.length > 1
      ? 'Clearing permanently removes all '+choiceBatches.length+' batches.' : 'Clearing permanently removes the previous batch.';
    el('michaels-batch-choice-summary').textContent = saved
      ? `${Number(saved.completed || 0).toLocaleString()}${saved.total ? ' of '+Number(saved.total).toLocaleString() : ''} orders completed · saved files and numbering will be reused`
      : 'No existing batch. Start a new batch and enter your total orders.';
    el('michaels-batch-continue').disabled = !existing || choiceBusy;
    el('michaels-batch-fresh').textContent = existing ? 'Clear and start fresh' : 'Start new batch';
    el('michaels-batch-fresh').disabled = choiceBusy || (existing && !el('michaels-batch-clear-confirm').checked);
    el('michaels-batch-clear-warning').hidden = !existing;
    el('michaels-batch-choice-cancel').disabled = choiceBusy;
    el('michaels-batch-select').disabled = choiceBusy;
    const download = el('michaels-batch-choice-download');
    download.hidden = !saved?.saved_result_id;
    if (saved?.saved_result_id) download.href = '/results/'+encodeURIComponent(saved.saved_result_id)+'/file';
  }

  async function openChoice(reset = false) {
    if (choiceBusy || choice.open) return;
    const generation = epoch;
    try {
      const response = await global.LabelKitAPI.json('/michaels/temporary', {}, 0);
      if (generation !== epoch || !visible) return;
      choiceBatches = response.batches || [];
      const select = el('michaels-batch-select');
      select.replaceChildren();
      choiceBatches.forEach((batch,index) => {
        const option = document.createElement('option'); option.value = batch.visit_id;
        option.textContent = `Batch ${index+1} · ${Number(batch.completed || 0).toLocaleString()} completed`;
        select.appendChild(option);
      });
      select.hidden = el('michaels-batch-select-label').hidden = choiceBatches.length < 2;
      el('michaels-batch-clear-confirm').checked = false;
      el('michaels-batch-choice-error').hidden = true;
      if (!choiceBatches.length) return await chooseBatch(true);
      if (!reset && choiceBatches.length === 1) return await chooseBatch(false);
      phase = 'choosing';
      draw();
      drawChoice();
      choice.showModal();
    } catch (error) {
      if (generation !== epoch) return;
      phase = 'failed'; status('Could not open saved batches: '+error.message,true); draw();
    }
  }

  async function chooseBatch(fresh) {
    if (choiceBusy || (fresh && choiceBatches.length && !el('michaels-batch-clear-confirm').checked)) return;
    choiceBusy = true; drawChoice();
    let generation = epoch;
    try {
      let id;
      if (fresh) {
        // An explicit acknowledgement is required before every destructive close.
        for (const batch of choiceBatches) {
          const form = new FormData(); form.set('confirmed','true');
          try { await global.LabelKitAPI.response('/michaels/temporary/'+encodeURIComponent(batch.visit_id)+'/close',{method:'POST',body:form},0); }
          catch (error) { if (error.status !== 410) throw error; }
        }
        if (generation !== epoch) return;
        choice.close();
        if (endpoint || choiceBatches.length) leave();
        generation = epoch;
        id = (await global.LabelKitAPI.json('/michaels/temporary/start',{method:'POST'},0)).visit_id;
      } else {
        id = el('michaels-batch-select').value || choiceBatches[0]?.visit_id;
        if (!id) return;
        choice.close();
        if (endpoint && endpoint !== '/michaels/temporary/'+encodeURIComponent(id)) leave();
        generation = epoch;
      }
      if (!visible || generation !== epoch) return;
      endpoint = '/michaels/temporary/'+encodeURIComponent(id);
      await refresh(true);
    } catch (error) {
      if (generation !== epoch) return;
      const message = 'Could not change batches: '+error.message;
      if (choice.open) { el('michaels-batch-choice-error').textContent=message; el('michaels-batch-choice-error').hidden=false; }
      else { phase='failed'; status(message,true); draw(); }
    } finally {
      choiceBusy = false;
      if (choice.open) drawChoice();
      if (generation !== epoch && visible && !endpoint) enter();
    }
  }

  async function enter() {
    if (endpoint || opening || choiceBusy || choice.open || !visible) return;
    opening=true; phase='starting'; status('Checking saved batches…'); draw();
    try { if (!await openCurrentLocalPreview()) await openChoice(); }
    finally { opening=false; }
  }

  el('michaels-batch-continue').addEventListener('click',()=>chooseBatch(false));
  el('michaels-batch-fresh').addEventListener('click',()=>chooseBatch(true));
  el('michaels-batch-clear-confirm').addEventListener('change',drawChoice);
  el('michaels-batch-select').addEventListener('change',drawChoice);
  function cancelChoice() {
    if (choiceBusy) return;
    choice.close();
    if (endpoint) { phase=available?'ready':'failed'; draw(); }
    else { leave(); global.location.hash='#home'; }
  }
  el('michaels-batch-choice-cancel').addEventListener('click',cancelChoice);
  choice.addEventListener('cancel',event=>{ event.preventDefault(); cancelChoice(); });
  el('michaels-new-batch').addEventListener('click',()=>{
    if (global.LabelKitGenerationProgress.isActive()) return;
    if (phase==='failed' && endpoint) { refresh(true); return; }
    openChoice(phase === 'ready');
  });
  global.addEventListener('pagehide', leave);
  global.addEventListener('pageshow', event => { if (event.persisted && visible) enter(); });
  global.setInterval(() => { if (visible && endpoint) refresh(); }, 15000);

  el('michaels-weekly-total').addEventListener('input', draw);
  el('michaels-weekly-download').addEventListener('click', () => global.generate({ viewResult: state.saved_result_id || state.run.result_id }));
  global.LabelKitMichaelsSessions = {
    show: isMichaels => {
      visible = isMichaels;
      el('michaels-weekly').hidden = !isMichaels;
      if (isMichaels) enter(); else leave();
    },
    receipt: () => receipt,
    refresh: () => refresh(true), hasSources: () => !!(state?.has_xml || state?.has_pdf), hasReport: () => !!state?.report,
    canSubmit: () => !!endpoint && available && Number.isSafeInteger(total()) && total() > 0,
    update: () => { if (Date.now()-lastRefresh > 1500) { lastRefresh = Date.now(); refresh(); } },
    request: async (form, viewId) => {
      if (viewId) return global.LabelKitAPI.response(`/results/${encodeURIComponent(viewId)}/status`, {}, 0);
      if (!endpoint || !available) throw new Error('Enter Michaels to start a fresh temporary batch.');
      form.set('total', String(total()));
      receipt = '';
      const response = await global.LabelKitAPI.response(endpoint, { method: 'POST', body: form }, 0);
      const result = await response.clone().json();
      if (result.added_files === 0 && result.reused_result !== false) receipt = result.detail;
      return response;
    },
  };
})(window);
