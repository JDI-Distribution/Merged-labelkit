/* Generated files only. Server verification always precedes app-record cleanup. */
(() => {
  const selection = new Set();
  let visible = [], rows = [], busy = false, localTest = false, mode = 'save';
  let historyLoading = false, historyRequest = 0;
  let pendingOrderForm = null, pendingOrderNames = [];
  const orderNames = new Map();
  const orderNameKey = order => `${order.order_number}|${order.record_id || order.reviewed_order?.id || ''}`;
  const orderFolderPreview = item => `${item.brand || 'BA/BG'}_${item.order_number}_${String(item.storefront || 'Storefront').trim().replace(/[\\/:*?"<>|\x00-\x1f]+/g,'_').replace(/\s+/g,'_').replace(/^[ ._]+|[ ._]+$/g,'')}`;
  const escape = value => window.escapeHtml(String(value ?? ''));
  const api = (path, payload) => window.LabelKitAPI.json('/api/workdrive' + path, payload === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload),
  }, 0);
  const modal = () => document.getElementById('workdrive-dialog');
  const isOpen = () => modal().classList.contains('visible');
  const message = text => {
    const prefix = localTest ? 'Local test — files stay on this computer; no WorkDrive upload occurs. ' : '';
    document.getElementById('workdrive-message').textContent = prefix + text;
  };
  const changed = () => {
    const count = document.getElementById('workdrive-selected-count');
    if (count) count.textContent = `${selection.size} selected`;
    document.querySelectorAll('[data-workdrive-bulk]').forEach(button => { button.disabled = busy || !selection.size; });
    const all = document.getElementById('workdrive-select-all');
    if (all) { all.checked = !!visible.length && visible.every(id => selection.has(id)); all.indeterminate = visible.some(id => selection.has(id)) && !all.checked; }
  };
  const notice = () => document.getElementById('workdrive-notice');
  function notify(title, files = []) {
    const box = notice();
    box.querySelector('div').innerHTML = '<strong>'+escape(title)+'</strong>'+files.map(file => {
      const name = escape(file.filename);
      if (!file.url) return '<span>'+name+'</span>';
      const label = file.simulated || localTest ? 'Open local test file' : 'Open in WorkDrive';
      return '<a target="_blank" rel="noopener" href="'+escape(file.url)+'">'+label+' · '+name+'</a>';
    }).join('');
    box.hidden = false;
  }
  function closeReview() {
    modal().classList.remove('visible');
    pendingOrderForm = null;
    pendingOrderNames = [];
    if (location.hash.endsWith('/transfers')) closeCurrentRouteView();
  }
  function pending(row) {
    const file = row.transfer;
    if (!file || file.state === 'moved' || row.verified) return false;
    return mode !== 'history' || (!file.file_id && file.intent !== 'move');
  }
  function renderHistory() {
    const states = [...new Set(rows.map(row => row.transfer?.state).filter(Boolean))];
    const previousFilter = document.getElementById('workdrive-history-filter')?.value || '';
    document.getElementById('workdrive-items').innerHTML = `<div class="table-filter-toolbar"><label class="table-filter-control"><span>Status</span><select id="workdrive-history-filter"><option value="">All transfers</option>${states.map(state => `<option value="${escape(state)}" ${state === previousFilter ? 'selected' : ''}>${escape(state.replaceAll('_', ' '))}</option>`).join('')}</select></label><span class="table-filter-count">${rows.length} transfers</span></div>
      <div class="workdrive-history-scroll"><table class="workspace-table workdrive-history-table"><thead><tr><th>File / Destination</th><th>Status</th><th>Updated / Saved by</th><th>Actions</th></tr></thead><tbody>${rows.map((row,index) => {
        const value = row.transfer;
        const link = value.url || `/api/workdrive/transfers/${encodeURIComponent(value.id)}/preview`;
        const status = value.state.replaceAll('_', ' ');
        const date = value.updated_at || value.created_at;
        const review = !value.file_id && row.reviewRequired !== false ? `<label class="transfer-review"><input type="checkbox" data-workdrive-reviewed="${index}" ${row.reviewed ? 'checked' : ''} ${busy ? 'disabled' : ''}> I reviewed this generated file</label>` : '';
        return `<tr data-transfer-state="${escape(value.state)}" ${previousFilter && previousFilter !== value.state ? 'hidden' : ''}><td><strong>${escape(value.filename || row.name)}</strong><small>${escape(value.source?.order_folder_name || value.reference || value.kind || '')}</small>${review}${row.error ? `<p class="transfer-error" role="status">${escape(row.error)}</p>` : ''}</td><td><span class="status-tag ${value.file_id ? 'success' : 'needs-review'}">${escape(status)}</span></td><td><time datetime="${escape(date)}" title="${escape(date)}">${escape(formatDateTime(date))}</time><small>${escape(value.actor?.name || value.actor?.email || '—')}</small></td><td><a class="btn-secondary" href="${escape(link)}" target="_blank" rel="noopener">${value.url ? (value.simulated ? 'Open local test file' : 'Open in WorkDrive') : 'Preview generated file'}</a>${value.intent === 'move' && value.state !== 'moved' ? `<button class="btn-secondary" type="button" onclick="workdriveResumeMove(${index})">Resume move</button>` : ''}</td></tr>`;
      }).join('') || `<tr><td colspan="4" class="empty-row">${historyLoading ? 'Loading WorkDrive transfers…' : 'No WorkDrive transfers yet.'}</td></tr>`}</tbody></table></div>`;
  }
  function render() {
    if (mode === 'order_details') {
      document.getElementById('workdrive-run').hidden = false;
      document.getElementById('workdrive-items').innerHTML = pendingOrderNames.map((item,index) => `<article class="workdrive-item">
        <strong>Order ${escape(item.order_number)}</strong>
        ${item.raw_storefront ? `<p>Analytics storefront: ${escape(item.raw_storefront)}</p>` : ''}
        <label>Brand — ${escape(item.order_number)}<select data-order-brand="${index}"><option value="">Choose BA or BG</option><option value="BA" ${item.brand === 'BA' ? 'selected' : ''}>BA — Bakell</option><option value="BG" ${item.brand === 'BG' ? 'selected' : ''}>BG — Brew Glitter</option></select></label>
        <label>Storefront — ${escape(item.order_number)}<input data-order-storefront="${index}" value="${escape(item.storefront || '')}" required maxlength="${196 - item.order_number.length}"></label>
        <small data-order-folder-preview="${index}">Folder: ${escape(orderFolderPreview(item))}</small>
      </article>`).join('');
      document.getElementById('workdrive-run').textContent = 'Continue';
      document.getElementById('workdrive-run').disabled = !pendingOrderNames.every(item => item.brand && item.storefront?.trim());
      document.getElementById('workdrive-close').disabled = false;
      document.getElementById('workdrive-removal').hidden = true;
      return;
    }
    if (mode === 'history') renderHistory();
    else document.getElementById('workdrive-items').innerHTML = rows.map((row, index) => {
      const value = row.transfer;
      const destination = value?.simulated ? 'local test storage' : 'WorkDrive';
      let status = value ? 'Ready for review' : 'Preparing PDF…';
      if (value?.state === 'uploading') status = 'Awaiting upload verification';
      if (value?.file_id) status = `Already saved to ${destination} by ${value.actor?.email || value.actor?.name || 'a user'} on ${formatDateTime(value.created_at)}`;
      if (value?.state === 'moved') status = `Moved to ${destination}`;
      if (row.error) status = row.error;
      const link = value?.url || (value ? `/api/workdrive/transfers/${encodeURIComponent(value.id)}/preview` : '');
      const label = value?.url ? (value.simulated ? 'Open local test file' : 'Open in WorkDrive') : 'Preview generated file';
      const review = value && !value.file_id && row.reviewRequired !== false ? `<label>
        <input type="checkbox" data-workdrive-reviewed="${index}" ${row.reviewed ? 'checked' : ''} ${busy ? 'disabled' : ''}>
        I reviewed this generated file</label>` : '';
      const resume = mode === 'history' && value?.intent === 'move' && value.state !== 'moved'
        ? `<button class="btn-secondary" type="button" onclick="workdriveResumeMove(${index})">Resume move</button>` : '';
      const conflict = row.existing && !value?.file_id ? `<fieldset class="workdrive-conflict"><legend>${escape(row.existing.name)} already exists</legend>
        <p>Choose how to save this file in the existing order folder.</p>
        ${[['overwrite','Overwrite (save a new WorkDrive version)'],['keep_both','Keep both (_1, _2, _3…)'],['skip','Skip this file']].map(([choice,label]) => `<label><input type="radio" name="workdrive-conflict-${index}" data-workdrive-choice="${index}" value="${choice}" ${row.choice === choice ? 'checked' : ''} ${busy ? 'disabled' : ''}> ${label}</label>`).join('')}</fieldset>` : '';
      return `<article class="workdrive-item">
        <strong>${escape(value?.filename || row.name)}</strong>${value?.source?.order_number ? `<small>Order Documents / ${escape(value.source.order_folder_name || 'SO_' + value.source.order_number)}</small>` : ''}<p role="status">${escape(status)}</p>
        ${link ? `<a class="btn-secondary" href="${escape(link)}" target="_blank" rel="noopener">${label}</a>` : ''}
        ${review}${conflict}${resume}</article>`;
    }).join('');
    const actionable = rows.some(pending);
    document.getElementById('workdrive-run').hidden = !actionable;
    document.getElementById('workdrive-run').disabled = busy || !actionable;
    document.getElementById('workdrive-run').textContent = mode === 'move' ? 'Move reviewed files to WorkDrive' : mode === 'history' ? 'Check unfinished saves' : 'Save reviewed files to WorkDrive';
    document.getElementById('workdrive-close').disabled = busy;
    document.getElementById('workdrive-removal').hidden = mode !== 'move';
    changed();
  }
  function open(nextRows, action, silent = false) {
    historyRequest += 1;
    historyLoading = action === 'history';
    rows = nextRows; mode = action;
    modal().classList.toggle('workdrive-history-page', action === 'history');
    modal().setAttribute('role', action === 'history' ? 'region' : 'dialog');
    if (action === 'history') modal().removeAttribute('aria-modal');
    else modal().setAttribute('aria-modal', 'true');
    document.getElementById('workdrive-remove-confirm').checked = false;
    document.getElementById('workdrive-title').textContent = action === 'history' ? 'WorkDrive Transfers' : action === 'move' ? 'Move generated packing lists to WorkDrive' : 'Save generated files to WorkDrive';
    modal().classList.toggle('visible', !silent);
    notice().hidden = true;
    if (silent) notify('Saving files…');
    message(action === 'move' ? 'After each PDF is saved and verified, its saved packing list and version history will be removed from the app.' : 'The generated file will be saved in its WorkDrive folder. Existing saved packing lists stay in the app.');
    render();
  }
  async function ready() {
    const status = await api('/status');
    localTest = status.local_test === true;
    if (localTest) message('Review the generated files before continuing.');
  }
  window.workdriveOrderDocuments = async () => {
    if (busy || isOpen()) return;
    let form;
    try { form = approvedWorkspaceDocuments(); } catch (error) { return window.setStatus?.(error.message, 'error'); }
    await prepareOrderForm(form);
  };
  async function prepareOrderForm(form) {
    const manifest = JSON.parse(form.get('manifest'));
    pendingOrderNames = manifest.orders.map(order => {
      const source = order.storage || order.reviewed_order?.storage || {}, remembered = orderNames.get(orderNameKey(order)) || {};
      return {...source, order_number:order.order_number, brand:source.brand || remembered.brand || '', storefront:source.storefront || remembered.storefront || ''};
    });
    if (pendingOrderNames.some(item => !item.brand || !item.storefront?.trim())) {
      pendingOrderForm = form;
      open([], 'order_details');
      message('Every order folder includes its storefront. Choose BA or BG when the Analytics brand is ambiguous, and enter a storefront if it is missing.');
      render(); return;
    }
    manifest.orders.forEach((order,index) => { order.storage = pendingOrderNames[index]; });
    form.set('manifest', JSON.stringify(manifest));
    await stageOrderForm(form);
  }
  async function stageOrderForm(form) {
    form.append('batch', crypto.randomUUID());
    open([], 'orders', true); busy = true; render();
    try {
      await ready();
      const result = await window.LabelKitAPI.json('/api/workdrive/orders/prepare', {method:'POST', body:form}, 0);
      rows = result.transfers.map(transfer => ({transfer, name:transfer.filename, existing:transfer.existing, reviewRequired:false}));
      JSON.parse(form.get('manifest')).orders.forEach(order => orderNames.set(orderNameKey(order), order.storage));
      message('Save the approved files in Order Documents, in a separate folder for each order. Choose Overwrite, Keep both, or Skip for files that already exist.');
    } catch (error) { message(error.message); }
    finally { busy = false; render(); }
    if (rows.length === 1 && !rows[0].existing) await run();
    else showReview();
  }
  function showReview() {
    notice().hidden = true;
    modal().classList.add('visible');
  }
  window.workdriveSetVisible = ids => { visible = ids; changed(); };
  window.workdriveToggle = (id, checked) => { checked ? selection.add(id) : selection.delete(id); changed(); };
  window.workdriveSelectAll = checked => { visible.forEach(id => checked ? selection.add(id) : selection.delete(id)); window.renderSavedMplList?.(); };
  window.workdriveIsSelected = id => selection.has(id);
  window.workdriveSavedActions = draft => {
    const id = jsString(draft.id);
    const save = `<button class="btn-secondary table-action-btn" type="button" onclick="workdriveSaved(['${id}'], 'save')">Save to WorkDrive</button>`;
    const move = `<button class="btn-secondary table-action-btn" type="button" onclick="workdriveSaved(['${id}'], 'move')">Move to WorkDrive</button>`;
    return save + (hasPermission('delete_mpl') ? move : '');
  };
  window.workdriveSaved = async (ids, action = 'save') => {
    if (busy || isOpen()) return;
    const chosen = ids || [...selection];
    if (!chosen.length) return;
    const saved = chosen.map(id => savedMplDrafts.find(row => row.id === id)).filter(Boolean);
    open(saved.map(row => ({id: row.id, name: row.name, revision: row.revision, reference: row.order_number})), action);
    busy = true; render();
    try {
      await ready();
      for (const row of rows) {
        try {
          let reference = row.reference;
          if (!reference) reference = window.prompt(`Order number or manual reference for ${row.name}:`, '');
          if (!reference?.trim()) throw new Error('A reference is required. This packing list was retained.');
          row.transfer = await api(`/saved/${encodeURIComponent(row.id)}/prepare`, {expected_revision: Number(row.revision), reference});
        } catch (error) { row.error = error.message; }
        render();
      }
      message('Review each newly generated file, then select Save or Move. Unsuccessful items stay in the app.');
    } catch (error) { message(error.message); }
    finally { busy = false; render(); }
  };
  window.workdriveGenerated = async (key, suppliedOutput = null) => {
    if (busy || isOpen()) return;
    const output = suppliedOutput || window.getGeneratedOutputs?.().find(([name]) => name === key)?.[1];
    if (!output?.blob) return;
    const snapshot = output.documentSnapshot || {};
    const scope = ['michaels', 'kehe'].find(kind => String(output.scope || '').startsWith(kind));
    const reference = snapshot.packing_lists?.[0]?.order_no || snapshot.reviewed_order?.order_number
      || (!scope && typeof orderDocumentsState !== 'undefined' && orderDocumentsState.orderNumber) || '';
    if (output.scope === 'operations' && reference) {
      const form = new FormData();
      form.append('files', output.blob, output.name || 'document.pdf');
      form.append('manifest', JSON.stringify({order_numbers:[reference], orders:[{
        order_number:reference, files:[{index:0, name:output.name || 'document.pdf'}],
        record_id:snapshot.reviewed_order?.id || '', storage:snapshot.reviewed_order?.storage,
      }]}));
      return prepareOrderForm(form);
    }
    const entered = reference || window.prompt('Order number or batch reference for this generated file:', '');
    if (!entered?.trim()) return;
    open([{name: output.name || 'Generated file', reviewRequired: false}], 'save', true);
    busy = true; render();
    try {
      await ready();
      const form = new FormData();
      form.append('file', output.blob, output.name || (output.kind === 'zip' ? 'labels.zip' : 'document.pdf'));
      form.append('kind', scope || (/mpl|packing/i.test(key + ' ' + (output.labelType || '')) ? 'packinglist' : 'labels'));
      form.append('reference', entered.trim());
      form.append('variant', output.labelType || key);
      form.append('customer', snapshot.storefront || snapshot.packing_lists?.[0]?.customer_name || '');
      rows[0].transfer = await window.LabelKitAPI.json('/api/workdrive/prepare', {method: 'POST', body: form}, 0);
      render();
    } catch (error) { rows[0].error = error.message; message(error.message); }
    finally { busy = false; render(); }
    if (rows[0]?.transfer && !rows[0].error) await run();
    else showReview();
  };
  window.workdriveHistory = async () => {
    if (busy || isOpen()) return;
    if (!location.hash.endsWith('/transfers')) return navigateToRoute(`${getCurrentPage()}/transfers`);
    open([], 'history');
    const request = historyRequest;
    const current = () => request === historyRequest && mode === 'history' && isOpen();
    message('Loading WorkDrive transfers…');
    try {
      const data = await api('/transfers');
      if (!current()) return;
      rows = data.transfers.map(transfer => ({transfer, id: transfer.source?.id, name: transfer.filename}));
      message('Saved files and unfinished transfers. Review pending files before retrying. Use Saved Packing Lists to start a new move.');
    } catch (error) { if (current()) message(error.message); }
    finally { if (current()) { historyLoading = false; render(); } }
  };
  window.workdriveResumeMove = index => {
    rows = [{...rows[index], verified:false}]; mode = 'move';
    modal().classList.remove('workdrive-history-page');
    modal().setAttribute('role', 'dialog');
    modal().setAttribute('aria-modal', 'true');
    document.getElementById('workdrive-title').textContent = 'Move generated packing lists to WorkDrive';
    document.getElementById('workdrive-remove-confirm').checked = false;
    message('Resume this move using its existing transfer. App cleanup runs only after file verification.');
    render();
  };
  async function run() {
    if (busy) return;
    if (mode === 'order_details') {
      if (!pendingOrderNames.every(item => item.brand && item.storefront?.trim())) return;
      const form = pendingOrderForm, manifest = JSON.parse(form.get('manifest'));
      manifest.orders.forEach((order,index) => { order.storage = pendingOrderNames[index]; });
      form.set('manifest', JSON.stringify(manifest));
      pendingOrderForm = null;
      return stageOrderForm(form);
    }
    if (mode === 'move' && !document.getElementById('workdrive-remove-confirm').checked) {
      message('Confirm removal of the app entries and their version history after verification.'); return;
    }
    rows.forEach((row, index) => {
      row.reviewed = row.reviewRequired === false || !!document.querySelector(`[data-workdrive-reviewed="${index}"]`)?.checked;
    });
    busy = true; render();
    let saved = 0, moved = 0, failed = 0, skipped = 0;
    try {
      for (const row of rows) {
        if (!pending(row)) continue;
        if (row.choice === 'skip' || (row.existing && !row.choice) || (!row.reviewed && !row.transfer.file_id)) { skipped++; continue; }
        try {
          const action = mode === 'move' ? 'move' : 'save';
          const payload = {draft_id: row.id, confirm_remove_app_record: action === 'move', choice:row.choice, existing:row.existing};
          let value = await api(`/transfers/${row.transfer.id}/${action}`, payload);
          if (value.conflict) {
            if (value.kind === 'orderfile') { row.existing = value.existing; row.choice = ''; row.error = 'This file already exists or changed. Choose Overwrite, Keep both, or Skip.'; render(); skipped++; continue; }
            const prior = value.previous[0];
            const user = prior.actor?.email || prior.actor?.name || 'another user';
            if (!window.confirm(`This order/document was already saved by ${user} on ${prior.created_at}. Save the changed output as a separate revision?`)) { skipped++; continue; }
            value = await api(`/transfers/${row.transfer.id}/${action}`, {...payload, allow_revision: true});
          }
          if (!value.file_id && value.state !== 'moved') throw new Error('Save not verified. Check WorkDrive transfers before retrying.');
          row.alreadySaved = !!(row.transfer.file_id || value.reused || value.previously_saved_by);
          row.verified = true;
          row.transfer = value; row.error = '';
          row.existing = null;
          if (value.state === 'moved') {
            moved++; selection.delete(row.id);
            savedMplDrafts = savedMplDrafts.filter(item => item.id !== row.id);
            if (typeof activeKeheDocumentDraft !== 'undefined' && activeKeheDocumentDraft?._saved_draft_id === row.id) {
              delete activeKeheDocumentDraft._saved_draft_id;
              delete activeKeheDocumentDraft._saved_draft_name;
              delete activeKeheDocumentDraft._saved_draft_revision;
            }
          } else {
            saved++;
            if (value.reused || row.transfer.previously_saved_by) row.error = `Already saved by ${value.previously_saved_by?.email || value.actor?.email || value.actor?.name || 'a user'}. Existing WorkDrive file verified; no new copy uploaded.`;
          }
        } catch (error) { row.error = error.message; failed++; }
        render();
      }
      window.renderSavedMplList?.();
      const complete = rows.length && rows.every(row => row.transfer?.file_id && !pending(row));
      if (complete && (mode === 'save' || mode === 'orders')) {
        const files = rows.map(row => row.transfer);
        const destination = localTest || files[0].simulated ? 'local test storage' : 'WorkDrive';
        const already = rows.every(row => row.alreadySaved);
        closeReview();
        notify((already ? 'Already saved to ' : 'Saved to ')+destination, files);
      } else {
        if (!isOpen()) showReview();
        message(`${saved} saved · ${moved} moved · ${failed} unsuccessful · ${skipped} skipped.` + (failed ? ' Unsuccessful app entries were retained.' : ''));
      }
    } finally { busy = false; render(); }
  }
  document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('workdrive-run').addEventListener('click', run);
    document.getElementById('workdrive-close').addEventListener('click', () => { if (!busy) closeReview(); });
    notice().querySelector('button').addEventListener('click', () => { notice().hidden = true; });
    document.getElementById('workdrive-items').addEventListener('change', event => {
      if (event.target.id === 'workdrive-history-filter') document.querySelectorAll('[data-transfer-state]').forEach(row => { row.hidden = !!event.target.value && row.dataset.transferState !== event.target.value; });
    });
    const updateOrderName = event => {
      const index = event.target.dataset.orderBrand ?? event.target.dataset.orderStorefront;
      if (index === undefined || mode !== 'order_details') return;
      pendingOrderNames[Number(index)][event.target.dataset.orderBrand !== undefined ? 'brand' : 'storefront'] = event.target.value;
      document.querySelector(`[data-order-folder-preview="${index}"]`).textContent = 'Folder: ' + orderFolderPreview(pendingOrderNames[Number(index)]);
      document.getElementById('workdrive-run').disabled = !pendingOrderNames.every(item => item.brand && item.storefront?.trim());
    };
    document.getElementById('workdrive-items').addEventListener('input', updateOrderName);
    document.getElementById('workdrive-items').addEventListener('change', updateOrderName);
    document.getElementById('workdrive-items').addEventListener('change', event => {
      if (event.target.matches('[data-workdrive-reviewed]')) rows[Number(event.target.dataset.workdriveReviewed)].reviewed = event.target.checked;
      if (event.target.matches('[data-workdrive-choice]')) rows[Number(event.target.dataset.workdriveChoice)].choice = event.target.value;
    });
  });
  window.workdriveCurrent = async () => {
    const link = document.getElementById('btn-download');
    if (busy || isOpen() || link.getAttribute('aria-disabled') === 'true' || !link.href) return;
    const active = window.workdriveActiveOutput;
    if (active) return window.workdriveGenerated(active.key, active.output);
    const href = link.href, name = link.download, kit = selectedKit;
    try {
      const blob = await window.LabelKitAPI.blob(href, {}, 0);
      if (link.href !== href || selectedKit !== kit) return window.setStatus?.('The generated file changed. Select Save to WorkDrive again for the current file.', 'info');
      const key = 'workdrive-current-generated';
      const scope = ['kehe', 'michaels'].includes(kit) ? kit : 'workdrive-review';
      await window.recordGeneratedOutput(key, {scope, blob, name:name || 'document.pdf',
        kind:name?.toLowerCase().endsWith('.zip') ? 'zip' : 'pdf', labelType:scope === 'workdrive-review' ? 'Labels' : scope + ' generated output'});
      await window.workdriveGenerated(key);
    } catch (error) { window.setStatus?.(error.message, 'error'); }
  };
  window.workdriveEditor = async () => {
    if (busy || isOpen() || !activeKeheDocumentDraft) return;
    const button = document.getElementById('btn-workdrive-editor');
    button.disabled = true;
    try {
      const key = 'workdrive-editor-generated';
      const generated = await renderEditedKeheDocument({outputKey:key,scope:selectedKit === 'kehe' ? 'kehe' : 'workdrive-review',keepEditorOpen:true,openPreview:false,showSummary:false});
      if (generated) await window.workdriveGenerated(key);
    } finally { button.disabled = false; }
  };
  window.LabelKitWorkDriveUI = {
    isBusy: () => busy,
    close: () => { if (!busy) { historyRequest += 1; modal().classList.remove('visible'); } },
    closeHistory: () => { if (mode === 'history' && !location.hash.endsWith('/transfers')) modal().classList.remove('visible'); },
  };
})();
