/* Generated files only. Server verification always precedes app-record cleanup. */
(() => {
  const selection = new Set();
  let visible = [], rows = [], busy = false, localTest = false, mode = 'save';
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
  function render() {
    document.getElementById('workdrive-items').innerHTML = rows.map((row, index) => {
      const value = row.transfer;
      const destination = value?.simulated ? 'local test storage' : 'WorkDrive';
      let status = value ? 'Ready for review' : 'Preparing PDF…';
      if (value?.state === 'uploading') status = 'Awaiting upload verification';
      if (value?.file_id) status = `Already saved to ${destination} by ${value.actor?.email || value.actor?.name || 'a user'} on ${value.created_at}`;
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
        <strong>${escape(value?.filename || row.name)}</strong>${value?.source?.order_number ? `<small>Order Documents / SO_${escape(value.source.order_number)}</small>` : ''}<p role="status">${escape(status)}</p>
        ${link ? `<a class="btn-secondary" href="${escape(link)}" target="_blank" rel="noopener">${label}</a>` : ''}
        ${review}${conflict}${resume}</article>`;
    }).join('');
    document.getElementById('workdrive-run').disabled = busy || !rows.some(row => row.transfer && row.transfer.state !== 'moved');
    document.getElementById('workdrive-run').textContent = mode === 'move' ? 'Move reviewed files to WorkDrive' : mode === 'history' ? 'Check unfinished saves' : 'Save reviewed files to WorkDrive';
    document.getElementById('workdrive-close').disabled = busy;
    document.getElementById('workdrive-removal').hidden = mode !== 'move';
    changed();
  }
  function open(nextRows, action) {
    rows = nextRows; mode = action;
    document.getElementById('workdrive-remove-confirm').checked = false;
    document.getElementById('workdrive-title').textContent = action === 'move' ? 'Move generated packing lists to WorkDrive' : 'Save generated files to WorkDrive';
    modal().classList.add('visible');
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
    form.append('batch', crypto.randomUUID());
    open([], 'orders'); busy = true; render();
    try {
      await ready();
      const result = await window.LabelKitAPI.json('/api/workdrive/orders/prepare', {method:'POST', body:form}, 0);
      rows = result.transfers.map(transfer => ({transfer, name:transfer.filename, existing:transfer.existing, reviewRequired:false}));
      message('Save the approved files in Order Documents, in a separate folder for each order. Choose Overwrite, Keep both, or Skip for files that already exist.');
    } catch (error) { message(error.message); }
    finally { busy = false; render(); }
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
      }]}));
      return prepareOrderForm(form);
    }
    const entered = reference || window.prompt('Order number or batch reference for this generated file:', '');
    if (!entered?.trim()) return;
    open([{name: output.name || 'Generated file', reviewRequired: false}], 'save');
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
  };
  window.workdriveHistory = async () => {
    if (busy || isOpen()) return;
    open([], 'history');
    busy = true; render();
    try {
      const data = await api('/transfers');
      rows = data.transfers.map(transfer => ({transfer, id: transfer.source?.id, name: transfer.filename}));
      message('Saved files and unfinished transfers. Review pending files before retrying. Use Saved Packing Lists to start a new move.');
    } catch (error) { message(error.message); }
    finally { busy = false; render(); }
  };
  window.workdriveResumeMove = index => {
    rows = [rows[index]]; mode = 'move';
    document.getElementById('workdrive-remove-confirm').checked = false;
    message('Resume this move using its existing transfer. App cleanup runs only after file verification.');
    render();
  };
  async function run() {
    if (busy) return;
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
        if (!row.transfer || row.transfer.state === 'moved' || row.choice === 'skip' || (row.existing && !row.choice && !row.transfer.file_id) || (mode === 'history' && (row.transfer.file_id || row.transfer.intent === 'move')) || (!row.reviewed && !row.transfer.file_id)) { skipped++; continue; }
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
      message(`${saved} saved · ${moved} moved · ${failed} unsuccessful · ${skipped} skipped. Unsuccessful app entries were retained.`);
    } finally { busy = false; render(); }
  }
  document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('workdrive-run').addEventListener('click', run);
    document.getElementById('workdrive-close').addEventListener('click', () => { if (!busy) modal().classList.remove('visible'); });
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
})();
