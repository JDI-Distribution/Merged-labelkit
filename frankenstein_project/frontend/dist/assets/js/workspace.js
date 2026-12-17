/* Application presentation only. Document renderers and workflow handlers own their state. */
(() => {
  let currentRoute = location.hash.slice(1) || 'home';
  let headerChangedAt = 0, userScrolledAt = 0;
  const scrollPositions = new Map(), scrollOffsets = new WeakMap();
  const tableSelectors = '.match-table,.kehe-data-table,.kehe-product-master-table,.kehe-dc-directory-table,.mpl-order-instance-table,.version-compare-table,.workdrive-history-table';
  const smallScreen = () => matchMedia('(max-width: 48em)').matches;
  const closeMenus = except => document.querySelectorAll('.row-actions[open],#auth-user-chip[open]').forEach(menu => {
    if (!menu.contains(except)) menu.open = false;
  });
  window.toggleWorkspaceNavigation = () => {
    const collapsed = document.body.classList.toggle('navigation-collapsed');
    document.getElementById('workspace-menu-toggle').setAttribute('aria-expanded', String(!collapsed));
    document.getElementById('workspace-menu-toggle').setAttribute('aria-label', collapsed ? 'Expand navigation' : 'Collapse navigation');
  };
  window.revealWorkspaceHeader = () => {
    document.body.classList.remove('header-hidden');
    headerChangedAt = performance.now();
    if (smallScreen()) window.toggleWorkspaceNavigation();
  };
  window.workspaceNavigate = destination => navigateToRoute(destination === 'saved' ? 'operations/saved' : destination === 'transfers' ? `${getCurrentPage()}/transfers` : destination);
  window.LabelKitWorkspace = {
    allowNavigation(destination) {
      if (destination === currentRoute) return true;
      if (window.LabelKitGenerationProgress?.isActive() || globalThis.documentPipelineActive || window.LabelKitWorkDriveUI?.isBusy() || (typeof orderDocumentsState !== 'undefined' && orderDocumentsState.loading)) {
        window.setStatus?.('Finish the current calculation before switching pages.', 'info');
        return false;
      }
      const leavingWorkflow = routePage(destination) !== getCurrentPage();
      const editorOpen = document.getElementById('document-editor-panel').classList.contains('visible');
      const relatedDocument = /\/(document-editor|preview|tihi\/)/.test(destination);
      const dirty = typeof mplDraftSync !== 'undefined' && mplDraftSync?.hasUnsavedChanges();
      const hasOrders = typeof orderDocumentsState !== 'undefined' && (orderDocumentsState.payload || orderDocumentsState.customMode);
      if ((dirty && editorOpen && !relatedDocument) || (leavingWorkflow && hasOrders)) {
        return window.confirm(leavingWorkflow ? 'Leave this workflow? Unsaved work on this page will be cleared. Saved packing lists and downloaded files stay available.' : 'Leave the editor? Unsaved changes remain in this session. Save the draft first if you need to keep them.');
      }
      return true;
    },
    currentRoute: () => currentRoute,
    rememberRoute: route => { currentRoute = route; sync(); },
    didNavigate(route) {
      document.querySelectorAll('.editor-body,.operations-workspace-page,.upload-page').forEach((node, index) => {
        if (node.offsetParent) node.scrollTop = scrollPositions.get(`${route}:${index}`) || 0;
      });
      currentRoute = route;
      if (smallScreen()) document.body.classList.add('navigation-collapsed');
      sync();
    },
  };
  function sync() {
    const collapsed = document.body.classList.contains('navigation-collapsed'), toggle = document.getElementById('workspace-menu-toggle');
    toggle.setAttribute('aria-expanded', String(!collapsed));
    toggle.setAttribute('aria-label', collapsed ? 'Expand navigation' : 'Collapse navigation');
    const route = location.hash.slice(1) || 'home';
    const active = route.endsWith('/saved') ? 'saved' : route.endsWith('/transfers') ? 'transfers' : /(?:product-master|directory)/.test(route) ? '' : route.split('/')[0];
    document.querySelectorAll('[data-workspace]').forEach(button => {
      const current = button.dataset.workspace === active;
      button.classList.toggle('active', current);
      if (current) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
      button.setAttribute('aria-label', button.title);
    });
    document.querySelectorAll('#header-data-nav button').forEach(button => {
      button.classList.toggle('active', route.includes(button.textContent === 'Product Master' ? 'product-master' : 'directory'));
    });
    const pageTitle = route.includes('/import/') ? 'Import Preview' : route.includes('/audit/') ? 'Change History' : route.includes('product-master') ? 'Product Master' : route.includes('directory') ? 'Customer Directory' : route.endsWith('/saved') ? 'Saved Packing Lists' : route.endsWith('/transfers') ? 'WorkDrive Transfers' : ({home:'LabelKit',operations:'Order Documents',michaels:'Michaels DTS · LabelKit',kehe:'KeHE / PFG North GS1 · LabelKit'}[route.split('/')[0]] || 'LabelKit');
    document.getElementById('header-app-name').textContent = pageTitle;
    document.title = pageTitle.includes('LabelKit') ? pageTitle : `${pageTitle} · LabelKit`;
    document.querySelectorAll(tableSelectors).forEach(table => table.classList.add('workspace-table'));
  }
  window.addEventListener('hashchange', sync);
  document.addEventListener('click', event => { closeMenus(event.target); queueMicrotask(sync); });
  document.addEventListener('toggle', event => {
    const menu = event.target;
    if (!menu.matches('.row-actions') || !menu.open) return;
    closeMenus(menu);
    const bounds = menu.querySelector('summary').getBoundingClientRect(), panel = menu.querySelector('.row-action-menu');
    const height = panel.offsetHeight;
    panel.style.left = `${Math.max(8, Math.min(bounds.right - panel.offsetWidth, innerWidth - panel.offsetWidth - 8))}px`;
    panel.style.top = `${bounds.bottom + height + 8 <= innerHeight ? bounds.bottom + 4 : Math.max(8, bounds.top - height - 4)}px`;
  }, true);
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      const menu = event.target.closest('.row-actions,#auth-user-chip');
      if (menu?.open) { menu.open = false; menu.querySelector('summary').focus(); event.stopPropagation(); }
    }
  });
  document.addEventListener('focusin', event => {
    if (event.target.closest('body > header')) document.body.classList.remove('header-hidden');
  });
  for (const event of ['wheel','touchmove']) document.addEventListener(event, () => { userScrolledAt = performance.now(); }, {passive:true});
  document.addEventListener('keydown', event => {
    if (['PageDown','PageUp','ArrowDown','ArrowUp','Home','End',' '].includes(event.key) && !event.target.matches('input,textarea,select,[contenteditable]')) userScrolledAt = performance.now();
  });
  document.addEventListener('pointerdown', event => {
    if (event.target.matches('.editor-body,.operations-workspace-page,.upload-page,.kehe-product-master-scroll')) userScrolledAt = performance.now();
  });
  document.addEventListener('scroll', event => {
    const node = event.target;
    if (!(node instanceof Element) || !node.matches('.editor-body,.operations-workspace-page,.upload-page,.kehe-product-master-scroll')) return;
    const top = node.scrollTop, previous = scrollOffsets.get(node) || 0;
    scrollOffsets.set(node, top);
    closeMenus(null);
    const index = [...document.querySelectorAll('.editor-body,.operations-workspace-page,.upload-page')].indexOf(node);
    if (index >= 0) scrollPositions.set(`${currentRoute}:${index}`, top);
    if (Math.abs(top - previous) < 12 || performance.now() - userScrolledAt > 300 || performance.now() - headerChangedAt < 220 || document.activeElement?.closest('body > header')) return;
    const hidden = top > previous && top > 120;
    if (document.body.classList.contains('header-hidden') !== hidden) {
      document.body.classList.toggle('header-hidden', hidden);
      headerChangedAt = performance.now();
    }
  }, {capture:true, passive:true});
  new MutationObserver(sync).observe(document.body, {attributes:true, attributeFilter:['data-module']});
  if (smallScreen()) document.body.classList.add('navigation-collapsed');
  matchMedia('(max-width: 48em)').addEventListener('change', event => {
    document.body.classList.toggle('navigation-collapsed', event.matches);
    document.getElementById('workspace-menu-toggle').setAttribute('aria-expanded', String(!event.matches));
    document.getElementById('workspace-menu-toggle').setAttribute('aria-label', event.matches ? 'Expand navigation' : 'Collapse navigation');
  });
  sync();
})();
