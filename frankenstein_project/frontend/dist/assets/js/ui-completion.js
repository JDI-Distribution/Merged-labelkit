/* Presentation adapters: reuse existing routes, validation and document handlers. */
(() => {
  const navigationIcons={home:'M3 10 12 3l9 7M5 9v12h5v-7h4v7h5V9',operations:'M6 3h12v18H6zM9 8h6M9 12h6M9 16h4',michaels:'M3 7h18v14H3zM8 7V3h8v4M8 12h8',kehe:'M3 6h12v12H3zM15 10h4l3 4v4h-7M6 18v3M18 18v3',saved:'M4 3h14l3 3v15H3V3zM7 3v6h10V3M7 21v-8h10v8',transfers:'M8 3v16m-4-4 4 4 4-4M16 21V5m-4 4 4-4 4 4'};
  document.querySelectorAll('#workspace-nav [data-workspace] .nav-icon').forEach(icon=>{
    const path=navigationIcons[icon.parentElement.dataset.workspace];
    if(path)icon.innerHTML=`<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${path}"/></svg>`;
  });
  window.showMichaelsMatchingReport = () => {
    const panel = document.getElementById('match-panel');
    panel.scrollIntoView({block:'start'});
    const search = document.getElementById('michaels-report-search');
    if (!search.closest('[hidden]')) search.focus({preventScroll:true});
  };
  window.reviewDocumentIssue = (sku,message) => {
    const body=document.getElementById('document-editor-body');
    const fields=[...body.querySelectorAll('[data-draft-path]')];
    const names=[['ship to','ship_to'],['bill to','bill_to'],['customer po','customer_po_number'],['total ordered','total_ordered'],['total shipped','total_shipped'],['quantity on pallet','qty_on_pallet'],['item description','description'],['item number','item_number']];
    const fieldName=names.find(([text])=>message.toLowerCase().includes(text))?.[1];
    const identity=fields.find(field=>field.value===sku && field.dataset.draftPath.includes('.items.'));
    const prefix=identity?.dataset.draftPath.replace(/\.[^.]+$/,'');
    const target=fields.find(field=>fieldName && field.dataset.draftPath.endsWith('.'+fieldName) && (!prefix || field.dataset.draftPath.startsWith(prefix+'.')));
    const region=target || body.querySelector('.mpl-pdf-editor-tools') || body;
    region.scrollIntoView({block:'center'});
    if(target)target.focus({preventScroll:true});
  };
  const summary = document.getElementById('match-summary');
  new MutationObserver(()=>{
    if (document.body.dataset.module !== 'michaels') return;
    const parts = [...summary.querySelectorAll('.match-pill')].map(pill=>[pill.querySelector('strong')?.textContent,pill.querySelector('span')?.textContent].filter(Boolean).join(': '));
    document.getElementById('michaels-visible-report-summary').textContent = parts.length && !parts[0].includes('Waiting for run') ? parts.join(' · ') : 'Matched orders and missing XML or shipping labels appear in the matching report after processing.';
  }).observe(summary,{childList:true,subtree:true});
  window.openHomeOrders = async event => {
    event.preventDefault();
    const input = document.getElementById('home-order-numbers');
    await navigateToRoute('operations');
    if (getCurrentPage() !== 'operations') return;
    document.getElementById('operations-sales-order-number').value = input.value;
    updateWorkspaceOrderCount();
    await loadOrderDocuments();
  };
  window.openQuickDocument = async (button,mode) => {
    button.disabled=true;
    button.setAttribute('aria-busy','true');
    const status=document.getElementById('home-quick-status');
    status.textContent='';
    try {
      await navigateToRoute('operations');
      if(getCurrentPage()!=='operations' || getRouteFromHash()!=='operations')return;
      if(mode==='labels')openOperationsCustomLabels();
      else await openOperationsCustomMpl();
    } catch {
      status.textContent='Could not open the document workspace. Please try again.';
      setStatus(status.textContent,'error');
    } finally {
      button.disabled=false;
      button.removeAttribute('aria-busy');
    }
  };
  let loadingRecent = false;
  window.loadHomeRecentWork = async () => {
    if (loadingRecent || document.getElementById('app-shell').classList.contains('auth-locked')) return;
    loadingRecent = true;
    const status = document.getElementById('home-recent-status'), list = document.getElementById('home-recent-list');
    status.textContent = 'Loading saved packing lists…';
    try {
      const data = await window.LabelKitAPI.json('/api/kehe/mpl-drafts', {cache:'no-store'});
      const drafts = [...(data.drafts || [])].sort((a,b)=>String(b.updated_at || '').localeCompare(String(a.updated_at || '')));
      status.textContent = drafts.length ? 'Five most recently updated drafts. All saved work remains available from Saved Packing Lists.' : 'No saved packing lists yet. Create Packing List to begin.';
      list.replaceChildren();
      drafts.slice(0,5).forEach(draft => {
        const button = document.createElement('button');
        button.type = 'button'; button.className = 'recent-draft';
        button.textContent = [draft.name || 'Untitled MPL', draft.customer_code, draft.order_number, draft.status, formatDateTime(draft.updated_at || draft.created_at)].filter(Boolean).join(' · ');
        button.disabled = !!draft.storage_error;
        button.addEventListener('click', async()=>{
          await navigateToRoute('operations/saved');
          if (getRouteFromHash() === 'operations/saved') await loadSavedMplDraft(draft.id);
        });
        list.appendChild(button);
      });
    } catch { status.textContent = 'Could not load recent drafts. Use Refresh recent work to retry; existing saved work is unchanged.'; }
    finally { loadingRecent = false; }
  };

  const editor = document.getElementById('document-editor-body');
  const sectionNav = document.createElement('nav');
  sectionNav.className = 'document-section-navigation hidden';
  sectionNav.setAttribute('aria-label','Packing-list sections');
  editor.before(sectionNav);
  let sectionFocus=null;
  function focusEditorSection(selector) {
    const target=editor.querySelector(selector);
    if(!target)return;
    target.scrollIntoView({block:'start'});
    const field=[...target.querySelectorAll('input,textarea,select,button,[tabindex]')].find(node=>
      !node.disabled && node.tabIndex>=0 && node.getBoundingClientRect().width>2 && getComputedStyle(node).visibility!=='hidden');
    const focusTarget=field || target;
    if(!field)target.tabIndex=-1;
    sectionFocus={selector,field:focusTarget};
    focusTarget.focus({preventScroll:true});
  }
  function updateEditorSections() {
    const sections = [['Details','.mpl-address-grid'],['Products & Pallets','.mpl-pdf-editor-tools'],['Ti-Hi','.mpl-live-tihi-panel'],['Preview','.pdf-sheet.mpl-sheet']];
    const signature = sections.filter(([,selector])=>editor.querySelector(selector)).map(([label])=>label).join('|');
    if (sectionNav.dataset.sections === signature) return;
    sectionNav.dataset.sections = signature;
    sectionNav.replaceChildren();
    sections.forEach(([label,selector])=>{
      if (!editor.querySelector(selector)) return;
      const button = document.createElement('button');
      button.type='button'; button.className='btn-secondary'; button.textContent=label;
      button.addEventListener('click',()=>focusEditorSection(selector));
      sectionNav.appendChild(button);
    });
    sectionNav.classList.toggle('hidden', !sectionNav.children.length);
  }
  new MutationObserver(()=>{
    updateEditorSections();
    if(sectionFocus && !sectionFocus.field.isConnected && document.activeElement===document.body && editor.getClientRects().length)focusEditorSection(sectionFocus.selector);
  }).observe(editor,{childList:true});
  document.addEventListener('focusin',event=>{if(sectionFocus && event.target!==sectionFocus.field && !sectionNav.contains(event.target))sectionFocus=null;});
  window.addEventListener('hashchange',()=>{sectionFocus=null;});
  const refreshHome = () => {
    if ((location.hash || '#home') === '#home' && window.LabelKitAPI) loadHomeRecentWork();
  };
  new MutationObserver(refreshHome).observe(document.getElementById('app-shell'),{attributes:true,attributeFilter:['class']});
  new MutationObserver(refreshHome).observe(document.body,{attributes:true,attributeFilter:['data-module']});
  const retailerNav = document.createElement('nav');
  retailerNav.className='retailer-section-navigation';
  retailerNav.setAttribute('aria-label','Workflow sections');
  document.querySelector('.upload-intro').prepend(retailerNav);
  function updateRetailerNavigation() {
    const michaels=document.body.dataset.module==='michaels';
    retailerNav.replaceChildren();
    const stages=michaels
      ? [['Batch Details','#michaels-weekly'],['Upload ASN & Shipping Labels','.upload-grid'],['Validate Orders','#match-panel'],['Preview & Download','#generation-progress-dialog']]
      : [['Upload ASN XML','.upload-grid'],['Review Shipment','#kehe-extracted-panel'],['Prepare Documents','#kehe-document-actions'],['Generate & Preview','.generate-block']];
    stages.forEach(([label,selector])=>{
      const button=document.createElement('button');button.type='button';button.className='btn-secondary';button.textContent=label;
      button.addEventListener('click',()=>{
        const target=document.querySelector(selector);
        if (!target || target.hidden || !target.getClientRects().length) {
          setStatus(michaels?'Process the uploaded files to make the preview and download available.':'Upload ASN XML and prepare a document to review shipment data.','info');return;
        }
        target.scrollIntoView({block:'start'});
      });
      retailerNav.appendChild(button);
    });
  }
  new MutationObserver(updateRetailerNavigation).observe(document.body,{attributes:true,attributeFilter:['data-module']});
  updateRetailerNavigation();
  function updateRetailerHelp() {
    const kehe=document.body.dataset.module==='kehe';
    const generate=document.getElementById('btn-generate');
    const documentButtons=[...document.querySelectorAll('#kehe-document-actions button')];
    document.getElementById('retailer-action-help').textContent=kehe
      ? (documentButtons.every(button=>button.disabled) ? 'Upload ASN XML to enable document preparation. Multiple POs must belong to the same shipment.' : 'Choose a document to prepare, or generate GS1 labels. Review editable documents before approving their PDF.')
      : (generate.disabled ? 'Add ASN XML and shipping-label PDFs, then enter the expected total orders to begin. Existing batch results remain in the matching report.' : 'Process the uploaded files to update matching results and prepare the batch output.');
    const previewButtons=[...document.querySelectorAll(kehe?'#kehe-preview-actions button':'#btn-open-preview')];
    document.getElementById('retailer-preview-help').textContent=previewButtons.every(button=>button.disabled)
      ? (kehe?'Previews become available after their document is generated or approved. Export for Excel becomes available when report rows exist.':'Preview and Save to WorkDrive become available after batch files are generated. Export for Excel uses the current report view.') : '';
    document.getElementById('match-panel').classList.toggle('empty-kehe-report',kehe && !document.querySelector('#match-table-body tr:not(.empty-row) td:not(.empty-row)'));
  }
  new MutationObserver(updateRetailerHelp).observe(document.querySelector('.generate-block'),{attributes:true,subtree:true,attributeFilter:['disabled']});
  new MutationObserver(updateRetailerHelp).observe(document.getElementById('match-table-body'),{childList:true});
  new MutationObserver(updateRetailerHelp).observe(document.getElementById('kehe-preview-actions'),{attributes:true,subtree:true,attributeFilter:['disabled']});
  new MutationObserver(updateRetailerHelp).observe(document.body,{attributes:true,attributeFilter:['data-module']});
  updateRetailerHelp();
  const popupOpeners=new WeakMap();
  document.querySelectorAll('.master-record-editor-panel,.workflow-popup-panel:not(#workflow-progress-modal)').forEach(popup=>{
    const title=popup.querySelector('.editor-title');
    if(title){title.id ||= popup.id+'-title';popup.setAttribute('aria-labelledby',title.id);title.tabIndex=-1;}
    popup.setAttribute('role','dialog');
    let visible=popup.classList.contains('visible');
    new MutationObserver(()=>{
      const opened=popup.classList.contains('visible');
      if(opened===visible)return;
      visible=opened;
      if(opened){
        const element=document.activeElement;
        popupOpeners.set(popup,{element,directoryIndex:element.closest('[data-directory-row-index]')?.dataset.directoryRowIndex,productKey:element.closest('[data-group-key]')?.dataset.groupKey});
        if(!popup.contains(document.activeElement))title?.focus({preventScroll:true});
      } else {
        const saved=popupOpeners.get(popup);
        const opener=saved?.element?.isConnected ? saved.element
          : saved?.directoryIndex!==undefined ? document.querySelector(`[data-directory-row-index="${CSS.escape(saved.directoryIndex)}"] .mpl-directory-row-main`)
          : saved?.productKey ? document.querySelector(`[data-group-key="${CSS.escape(saved.productKey)}"]`) : null;
        if(opener?.isConnected && opener.getClientRects().length)opener.focus({preventScroll:true});
      }
    }).observe(popup,{attributes:true,attributeFilter:['class']});
    popup.addEventListener('keydown',event=>{
      if(event.key!=='Escape' || event.defaultPrevented || event.target.matches('select,[role="combobox"]'))return;
      const close=[...popup.querySelectorAll('.editor-toolbar button')].find(button=>button.textContent.trim()==='Close' && !button.disabled);
      if(close){event.preventDefault();close.click();}
    });
  });
})();
