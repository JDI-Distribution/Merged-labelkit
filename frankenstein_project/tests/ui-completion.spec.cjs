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
test('Home recent drafts use the existing list endpoint and render plain text safely',async({page})=>{
  await page.route('**/api/kehe/mpl-drafts',r=>r.fulfill({json:{drafts:[{id:'QA-only',name:'QA <draft>',status:'DRAFT',updated_at:'2026-12-14T12:00:00Z'}]}}));
  await page.goto('/#home');
  await page.getByRole('button',{name:'Refresh recent work',exact:true}).click();
  await expect(page.locator('#home-recent-list')).toContainText('QA <draft>');
  await expect(page.locator('#home-recent-list .recent-draft')).toHaveCount(1);
  await expect(page.locator('#home-order-numbers')).toBeVisible();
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
