const {test,expect}=require('@playwright/test');

for(const [name,selector] of [['Create Label','#b2b-template-gallery'],['Create Packing List','#document-editor-panel']]) {
  test(`Home quick action ${name} initializes and opens its document workspace`,async({page})=>{
    await page.goto('/#home');
    await page.locator('.home-quick-actions').getByRole('button',{name,exact:true}).click();
    await expect(page.locator('#operations-workspace-page')).toBeVisible();
    await expect(page.locator('#kit-selection')).toBeHidden();
    await expect(page.locator(selector)).toBeVisible();
    expect(await page.evaluate(()=>selectedKit)).toBe('operations');
    expect(await page.evaluate(()=>orderDocumentsState.initialized)).toBe(true);
    if(name==='Create Label')expect(await page.locator('#b2b-template-gallery input[type="checkbox"]').count()).toBeGreaterThan(0);
    else await expect(page.locator('#btn-operations-review-continue')).toBeVisible();
  });
}

test('Directory shared origin summary and direct editing remain available',async({page})=>{
  await page.goto('/#home/shared-directory');
  const summary=page.getByRole('region',{name:'Shared Ship From',exact:true});
  await expect(summary).toBeVisible();
  await expect(page.locator('#mpl-shared-origin-address')).not.toHaveText('Loading shared origin…');
  const edit=summary.getByRole('button',{name:'Edit shared origin',exact:true});
  await edit.click();
  await expect(page.locator('#mpl-directory-editor-modal')).toHaveClass(/is-edit-mode/);
  await page.locator('#mpl-directory-editor-modal .editor-toolbar').getByRole('button',{name:'Close',exact:true}).click();
  await expect(edit).toBeFocused();
});
test('manual label missing configuration offers recovery instead of asking for an unavailable product',async({page})=>{
  await page.route('**/api/mpl/product-master',r=>r.fulfill({json:{rows:[],revision:'QA-empty'}}));
  await page.goto('/#operations');
  await page.getByRole('button',{name:'Create Label Without an Order',exact:true}).click();
  await page.getByRole('checkbox',{name:/DecoPac Combined A\/B Case Label/}).check();
  await expect(page.locator('#b2b-configuration-status')).toHaveText('No compatible products configured');
  await expect(page.locator('#b2b-product-select')).toBeDisabled();
  await expect(page.locator('#b2b-template-summary')).toContainText('No products are configured');
  await expect(page.getByRole('button',{name:'Change Template',exact:true})).toBeVisible();
  await expect(page.locator('#b2b-missing-product-master')).toBeVisible();
  await expect(page.locator('.label-setup-stages li')).toHaveCount(3);
});
test('packing-list section navigation surrounds the original sheet',async({page})=>{
  await page.goto('/#operations');
  await page.getByRole('button',{name:'Create Packing List Without an Order',exact:true}).click();
  const nav=page.getByRole('navigation',{name:'Packing-list sections',exact:true});
  await expect(nav).toBeVisible();
  await nav.getByRole('button',{name:'Details',exact:true}).click();
  await expect.poll(()=>page.locator('.mpl-address-grid').first().evaluate(n=>n.contains(document.activeElement))).toBe(true);
  expect(await page.locator('.pdf-sheet .document-section-navigation').count()).toBe(0);
  await expect(page.locator('#btn-operations-review-continue')).toBeVisible();
});
test('Home does not show or fetch recent drafts and Saved Packing Lists remains available',async({page})=>{
  let calls=0;
  await page.route('**/api/kehe/mpl-drafts',r=>{calls++;return r.fulfill({json:{drafts:[]}})});
  await page.goto('/#home');
  await expect(page.locator('.home-quick-actions')).toBeVisible();
  await expect(page.locator('#home-recent-list,.home-recent-work')).toHaveCount(0);
  await expect(page.locator('#home-order-numbers')).toBeVisible();
  expect(calls).toBe(0);
  await page.locator('[data-workspace="saved"]').click();
  await expect(page.locator('#saved-mpl-modal')).toBeVisible();
  expect(calls).toBe(1);
});
test('directory record popup supports keyboard dismissal and returns focus',async({page})=>{
  await page.goto('/#home/shared-directory');
  const row=page.locator('.mpl-directory-row-main').first();
  await row.click();
  const popup=page.locator('#mpl-directory-editor-modal');
  await expect(popup).toBeVisible();
  await expect(popup).toHaveAttribute('role','dialog');
  expect(await popup.evaluate(n=>n.contains(document.activeElement))).toBe(true);
  await page.keyboard.press('Escape');
  await expect(popup).toBeHidden();
  await expect(row).toBeFocused();
});

test('pallet dimensions edit, measured height persists, and automatic height can be restored',async({page,request})=>{
  await page.goto('/#home');
  await page.locator('.home-quick-actions').getByRole('button',{name:'Create Packing List',exact:true}).click();
  const editor=page.locator('.mpl-pallet-dimensions-editor').first();
  await expect(editor).toBeVisible();
  await expect(editor.locator('[data-dimension-height]')).not.toContainText('?');
  for(const [name,value] of [['length','60'],['width','42']]){
    const input=page.getByRole('spinbutton',{name:`Pallet 1 ${name} (in)`,exact:true});
    await input.fill(value);await input.press('Tab');
    await expect(input).toHaveValue(value);
  }
  await editor.locator('summary').click();
  const height=page.getByRole('spinbutton',{name:'Pallet 1 measured height (in)',exact:true});
  await height.fill('72.5');await height.press('Tab');
  await expect(editor.locator('[data-dimension-height]')).toHaveText('Height: 72.5 in — measured override');
  await page.locator('#btn-mpl-undo').click();
  expect(await page.evaluate(()=>getMpl(0)._pallet_height_overrides?.['1'])).toBeUndefined();
  await page.locator('#btn-mpl-redo').click();
  await expect(editor.locator('[data-dimension-height]')).toContainText('72.5 in — measured override');
  const id=await page.evaluate(async()=>{
    if(!await saveActiveMplDraft({name:'QA editable pallet dimensions',showStatus:false}))throw Error('QA save failed');
    return activeKeheDocumentDraft._saved_draft_id;
  });
  try{
    await page.reload();
    await page.evaluate(id=>loadSavedMplDraft(id),id);
    await expect(page.getByRole('spinbutton',{name:'Pallet 1 length (in)',exact:true})).toHaveValue('60');
    await expect(page.getByRole('spinbutton',{name:'Pallet 1 width (in)',exact:true})).toHaveValue('42');
    await expect(editor.locator('[data-dimension-height]')).toContainText('72.5 in — measured override');
    await editor.getByRole('button',{name:'Use calculated height',exact:true}).click();
    await expect(editor.locator('[data-dimension-height]')).not.toContainText('measured override');
    expect(await page.evaluate(()=>getMpl(0)._pallet_height_overrides?.['1'])).toBeUndefined();
  }finally{await request.delete(`/api/kehe/mpl-drafts/${id}`);}
});
