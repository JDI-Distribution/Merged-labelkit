/* One batch total; the server owns file identity, numbering and completed work. */
(function (global) {
  const el = id => document.getElementById(id);
  let endpoint = null, opening = false, visible = false, epoch = 0, phase = 'starting';
  let state = null, available = false, loading = null, lastRefresh = 0, receipt = '';
  const choice = el('michaels-batch-choice');
  let choiceBatches = [], choiceBusy = false;
  const input = el('michaels-weekly-total');
  const total = () => Number(input.value);
  const validTotal = () => Number.isSafeInteger(total()) && total() > 0;
  let manual = false, counting = false, countError = false, revision = 0;
  let selectedIds = new Set();

  // Match normalize_sscc in the Michaels renderer, including the GS1 00 prefix.
  function sscc(value) {
    const digits = value.replace(/\D/g, '');
    return digits.length >= 20 && digits.startsWith('00') ? digits.slice(2,20) : digits.slice(-18);
  }

  async function countXml(files) {
    const current = ++revision;
    if (!input.value) manual = false;
    selectedIds = new Set();
    counting = files.length > 0;
    countError = false;
    if (!visible) return;
    draw();
    if (!counting) return;
    const ids = new Set();
    try {
      for (const file of files.slice()) {
        const text = await file.text();
        if (revision !== current) return;
        const xml = new DOMParser().parseFromString(text, 'application/xml');
        const packs = xml.querySelectorAll('HL-LOOP > SegmentRef[ID="HL"] > Element[Pos="03"][Value="P"]');
        if (!packs.length || xml.querySelector('parsererror')) throw new Error();
        for (const pack of packs) {
          const man = pack.closest('HL-LOOP').querySelector(':scope > SegmentRef[ID="MAN"] > Element[Pos="02"]');
          const id = sscc(man?.getAttribute('Value') || '');
          if (id.length !== 18) throw new Error();
          ids.add(id);
        }
      }
      selectedIds = ids;
    } catch {
      if (revision !== current) return;
      countError = true;
    }
    counting = false;
    draw();
  }

  function blocker() {
    if (!available || !endpoint) return phase === 'starting' ? 'Connecting to the batch…' : 'Check the batch connection above.';
    if (counting) return 'Counting XML orders…';
    if (!validTotal()) return 'Enter a positive whole number in Total orders or add a valid ASN XML file.';
    return '';
  }

  function draw() {
    el('michaels-weekly').dataset.connection = phase;
    const ids = new Set(selectedIds);
    for (const id of state?.xml_ssccs || []) ids.add(sscc(id));
    const count = Math.max(ids.size, state?.xml_orders || 0);
    if (!manual) input.value = countError ? state?.total || '' : count || state?.total || '';
    const info = el('michaels-count-info');
    const found = count + (count === 1 ? ' order' : ' orders');
    info.textContent = counting ? 'Counting orders…'
      : countError ? 'Check the XML and enter the full batch size.'
      : manual && validTotal() && count && total() !== count
        ? `Found ${found} in the XML. The full batch has ${total()} ${total() === 1 ? 'order' : 'orders'}.`
      : count ? `We found ${found}. Expecting more? Change the total before you generate.`
      : 'Add your XML to fill this in automatically, or type the total now.';
    el('michaels-use-count').hidden = !manual || !count || counting || countError;
    const target = validTotal() ? total() : null;
    const completed = state?.completed || 0;
    const hasWork = !!(state?.has_xml || state?.has_pdf || completed);
    el('michaels-weekly').hidden = !visible || (!hasWork && !['failed','ended'].includes(phase));
    el('michaels-new-batch').hidden = !hasWork && !['failed','ended'].includes(phase);
    el('michaels-new-batch').textContent = phase === 'failed' ? 'Try again' : 'Start new batch';
    el('michaels-view-report').hidden = !hasWork;
    const summary = el('michaels-weekly-summary');
    summary.hidden = !hasWork;
    summary.textContent = completed === target && target === 1 ? '1 order completed' : target
      ? `${completed.toLocaleString()} of ${target.toLocaleString()} ${target === 1 ? 'order' : 'orders'} completed`
      : `${completed.toLocaleString()} orders completed`;
    const bar = el('michaels-weekly-progress');
    bar.hidden = !target || !hasWork;
    bar.max = target || 1;
    bar.value = Math.min(completed, bar.max);

    const xmlOrders = count || state?.report?.summary.xml_orders;
    const gap = target && xmlOrders != null ? Math.max(0,target-xmlOrders) : null;
    const labels = state?.report?.summary.shipping_needed;
    const needs = [];
    if (gap) needs.push(`Add XML for ${gap} more ${gap === 1 ? 'order' : 'orders'}`);
    if (labels > 0) needs.push(`Add ${labels} shipping ${labels === 1 ? 'label' : 'labels'}`);
    if (state?.report?.rows.some(row => row.status === 'XML match needed')) needs.push('Review unmatched labels');
    if (target && completed > target) needs.push('Check the batch total');
    if (!needs.length && target > completed) needs.push(`${target-completed} ${target-completed === 1 ? 'order' : 'orders'} left`);
    const remaining = el('michaels-weekly-remaining');
    remaining.hidden = !hasWork || !needs.length;
    remaining.textContent = needs.join(' · ');
    const outputPanel = el('generation-progress-dialog');
    const outputShown = !outputPanel.hidden && ['complete','partial'].includes(outputPanel.dataset.state);
    el('michaels-weekly-download').hidden = !(state?.saved_result_id || state?.run?.output_path) || outputShown;
    if (visible && state?.report && typeof global.renderReport === 'function') {
      let rows = state.report.rows;
      if (xmlOrders != null) {
        rows = rows.filter(row => !row.xml_total_gap);
        if (gap) rows = [...rows, {status:'XML needed',xml_total_gap:true,order_number:'',tracking:'',
          details:`${gap} ${gap === 1 ? 'order' : 'orders'}`,source:'Not supplied',
          note:`${gap} more ${gap === 1 ? 'order is' : 'orders are'} needed in XML to reach the batch total.`}];
      }
      global.renderReport({...state.report,rows,summary:{...state.report.summary,
        weekly_total:target ?? 'Not entered',
        ...(xmlOrders != null ? {xml_needed:gap ?? 'Enter batch total'} : {}),
        remaining:target != null ? Math.max(0,target-completed) : 'Enter batch total'}});
    }
    if (visible && !global.LabelKitGenerationProgress.isActive()) {
      const action = hasWork ? 'Continue batch' : 'Generate documents';
      el('btn-label').textContent = phase === 'starting' ? 'Connecting…'
        : phase === 'choosing' ? 'Choose a batch'
        : phase !== 'ready' ? 'Connection required'
        : target ? `${action} · ${target} ${target === 1 ? 'order' : 'orders'} total` : action;
    }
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
        if (!state && next.total && next.total !== next.xml_orders && !manual) {
          manual = true;
          input.value = next.total;
        }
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
    revision++;
    selectedIds.clear();
    counting = countError = manual = false;
    if (discard) input.value = '';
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

  input.addEventListener('input', () => { manual = true; draw(); });
  el('michaels-use-count').addEventListener('click', () => { manual = false; draw(); });
  el('michaels-weekly-download').addEventListener('click', () => global.generate({ viewResult: state.saved_result_id || state.run.result_id }));
  global.LabelKitMichaelsSessions = {
    show: isMichaels => {
      visible = isMichaels;
      el('michaels-count').hidden = !isMichaels;
      el('michaels-weekly').hidden = !isMichaels;
      if (isMichaels) enter(); else leave();
    },
    receipt: () => receipt,
    refresh: () => refresh(true), hasSources: () => !!(state?.has_xml || state?.has_pdf), hasReport: () => !!state?.report,
    countXml, blocker,
    canSubmit: () => !blocker(),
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
