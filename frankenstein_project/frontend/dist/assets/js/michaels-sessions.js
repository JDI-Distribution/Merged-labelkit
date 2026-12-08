/* One batch total; the server owns file identity, numbering and completed work. */
(function (global) {
  const el = id => document.getElementById(id);
  let endpoint = null, socket = null, visible = false, epoch = 0, phase = 'starting';
  let state = null, available = false, loading = null, lastRefresh = 0, receipt = '';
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
    if (!el('michaels-weekly').hidden && !global.LabelKitGenerationProgress.isActive()) el('btn-label').textContent = phase === 'starting' ? 'Connecting…' : phase !== 'ready' ? 'Connection required' : hasWork ? 'Continue batch' : 'Generate documents';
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
        phase = 'failed';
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
    const oldEndpoint = endpoint, oldSocket = socket, hadVisit = !!(endpoint || socket || state);
    endpoint = null; socket = null; state = null; available = false; loading = null; receipt = '';
    if (discard) el('michaels-weekly-total').value = '';
    if (oldEndpoint) {
      // Best effort on navigation; the socket disconnect is the server's fallback.
      global.navigator.sendBeacon(oldEndpoint + '/close', '');
    }
    oldSocket?.close();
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

  async function enter() {
    if (socket || !visible) return;
    const generation = ++epoch;
    phase = 'starting';
    status('Connecting…');
    draw();
    if (await openCurrentLocalPreview()) return;
    if (generation !== epoch || !visible) return;
    const url = new URL('/michaels/temporary/live', global.location.href);
    url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
    const connection = new WebSocket(url);
    socket = connection;
    connection.onmessage = event => {
      if (generation !== epoch) return;
      const message = JSON.parse(event.data);
      endpoint = '/michaels/temporary/' + encodeURIComponent(message.visit_id);
      refresh();
    };
    connection.onclose = () => {
      if (generation !== epoch) return;
      const hadBatch = !!endpoint;
      leave({discard:hadBatch});
      phase = hadBatch ? 'ended' : 'failed';
      status(hadBatch
        ? 'Connection lost. This temporary batch has ended. Start a new batch and upload your files again.'
        : 'Could not connect. Open the current local preview and try again.', true);
      draw();
    };
    connection.onerror = () => {
      if (generation === epoch) status('Could not connect to this server.', true);
    };
  }

  el('michaels-new-batch').addEventListener('click', () => {
    if (global.LabelKitGenerationProgress.isActive()) return;
    if (state && !global.confirm('Discard this temporary batch and start at Order 1? Download anything you need first.')) return;
    leave({discard: phase !== 'failed'}); draw(); enter();
  });
  global.addEventListener('pagehide', leave);
  global.addEventListener('pageshow', event => { if (event.persisted && visible) enter(); });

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
