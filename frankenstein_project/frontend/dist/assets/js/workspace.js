/* Navigation presentation only; existing route handlers own workflow state. */
(() => {
  window.workspaceNavigate = destination => {
    const route = location.hash.slice(1) || 'home';
    if (route === destination) return;
    if (destination === 'home') return resetToSelection();
    if (destination === 'operations') return selectOperationsWorkspace();
    if (destination === 'saved') return navigateToRoute('operations/saved');
    return selectKit(destination);
  };
  document.addEventListener('click', event => {
    if (!event.target.closest('#workspace-nav button,#header-data-nav button,.jdi-mark')) return;
    const generating = window.LabelKitGenerationProgress?.isActive() || globalThis.documentPipelineActive;
    const editing = typeof selectedKit !== 'undefined' && selectedKit === 'operations' && !canSwitchWorkspaceOrder();
    if (generating || editing) {
      event.preventDefault(); event.stopImmediatePropagation();
      window.setStatus?.('Finish the current calculation or document review before switching pages.', 'info');
    }
  }, true);
  function sync() {
    const route = location.hash.slice(1) || 'home';
    const active = route.endsWith('/saved') ? 'saved' : route.split('/')[0];
    document.querySelectorAll('[data-workspace]').forEach(button => {
      const current = button.dataset.workspace === active;
      button.classList.toggle('active', current);
      if (current) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
    });
    document.querySelectorAll('#header-data-nav button').forEach(button => {
      button.classList.toggle('active', route.includes(button.textContent === 'Product Master' ? 'product-master' : 'directory'));
    });
  }
  window.addEventListener('hashchange', sync);
  document.addEventListener('click', () => queueMicrotask(sync));
  new MutationObserver(sync).observe(document.body, {attributes:true, attributeFilter:['data-module']});
  sync();
})();
