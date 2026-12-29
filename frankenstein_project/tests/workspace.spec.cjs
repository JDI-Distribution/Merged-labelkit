const {test,expect} = require('@playwright/test');
const drafts = Array.from({length:12}, (_,i) => ({id:'QA-'+i,name:'QA Packing List '+(i+1),customer_code:'Bakell',order_number:'QA-'+i,customer_po_number:'QA-PO',ship_to:'QA TEST ONLY, DO NOT SHIP',total_pallets:1,item_count:1,status:i%2?'DRAFT':'APPROVED',created_by:'warehouse.user.with.a.long.email@example.test',updated_at:'2026-12-14T12:00:00Z'}));
const transfers = [{id:'QA-transfer',state:'saved',file_id:'QA-file',filename:'QA_Packing_List.pdf',actor:{name:'QA User'},created_at:'2026-12-14T12:00:00Z',source:{order_folder_name:'BA_QA_QA_Storefront'},url:'https://workdrive.zoho.com/file/QA-file'}];
test.beforeEach(async({page}) => {
  await page.route('**/api/kehe/mpl-drafts',r => r.fulfill({json:{drafts}}));
  await page.route('**/api/workdrive/transfers',r => r.fulfill({json:{transfers}}));
  await page.route('**/assets/local-preview.json',r => r.fulfill({status:404}));
});
test('logo, navigation and browser Back remain available in full-page work surfaces',async({page}) => {
  const errors=[]; page.on('pageerror',e=>errors.push(e.message));
  await page.goto('/#home');
  await page.getByRole('button',{name:'Customer Directory',exact:true}).click();
  await expect(page.locator('#mpl-directory-modal')).toBeVisible();
  await page.getByRole('button',{name:'Go to Home',exact:true}).click();
  await expect(page.locator('#kit-selection')).toBeVisible();
  await page.goBack();
  await expect(page.locator('#mpl-directory-modal')).toBeVisible();
  await page.locator('[data-workspace="saved"]').click();
  await expect(page.locator('#saved-mpl-modal')).toBeVisible();
  await page.locator('[data-workspace="transfers"]').click();
  await expect(page.locator('#workdrive-title')).toHaveText('WorkDrive Transfers');
  await expect(page.locator('#workdrive-dialog')).toHaveAttribute('role','region');
  await expect(page.getByRole('link',{name:'Open in WorkDrive',exact:true})).toHaveAttribute('href',transfers[0].url);
  await page.goBack();
  await expect(page.locator('#saved-mpl-modal')).toBeVisible();
  await expect(page.locator('#workdrive-dialog')).toBeHidden();
  expect(errors).toEqual([]);
});
test('saved work keeps compact rows, full actions, sorting, filters and bulk selection',async({page}) => {
  await page.goto('/#operations/saved');
  await expect(page.locator('#saved-mpl-body tr')).toHaveCount(12);
  const row=page.locator('#saved-mpl-body tr').first();
  expect((await row.boundingBox()).height).toBeLessThanOrEqual(72);
  await expect(row).toContainText('1 pallet'); await expect(row).toContainText('1 item');
  await expect(row.getByRole('button',{name:'Open MPL',exact:true})).toBeVisible();
  await row.getByText('⋯',{exact:true}).click();
  for(const action of ['Copy','Save to WorkDrive','Move to WorkDrive','Delete']) await expect(row.getByRole('button',{name:action,exact:true})).toBeVisible();
  const menu=await row.locator('.row-action-menu').boundingBox();
  expect(menu.x).toBeGreaterThanOrEqual(0); expect(menu.y+menu.height).toBeLessThanOrEqual(900);
  await row.locator('summary').press('Escape'); await expect(row.locator('details')).not.toHaveAttribute('open','');
  await page.getByRole('button',{name:'MPL / PO',exact:true}).click();
  await expect(page.locator('.saved-mpl-table th').first()).toHaveAttribute('aria-sort','descending');
  await page.locator('#saved-mpl-search').fill('List 1');
  await page.locator('#workdrive-select-all').check();
  await expect(page.locator('#workdrive-selected-count')).toHaveText('4 selected');
  await page.locator('[data-workspace="transfers"]').click();
  await expect(page.locator('#workdrive-title')).toHaveText('WorkDrive Transfers');
  await page.goBack(); await expect(page.locator('#saved-mpl-search')).toHaveValue('List 1');
  await expect(page.locator('#saved-mpl-body tr').first()).toContainText('QA Packing List 12');
});
test('unsaved editor navigation can be cancelled and does not hide the sidebar',async({page}) => {
  await page.goto('/#operations');
  await page.getByRole('button',{name:'Create Packing List Without an Order',exact:true}).click();
  await expect(page.locator('#document-editor-panel')).toBeVisible();
  await expect(page.locator('#btn-operations-review-top')).toBeHidden();
  await expect(page.locator('#btn-operations-review-continue')).toBeVisible();
  await page.locator('#workspace-menu-toggle').click();
  await expect.poll(async()=>(await page.locator('#document-editor-panel').boundingBox()).x).toBe(64);
  page.once('dialog',dialog=>dialog.dismiss());
  await page.getByRole('button',{name:'Go to Home',exact:true}).click();
  await expect(page.locator('#document-editor-panel')).toBeVisible();
  page.once('dialog',dialog=>dialog.accept());
  await page.getByRole('button',{name:'Go to Home',exact:true}).click();
  await expect(page.locator('#kit-selection')).toBeVisible();
});
test('Michaels empty batch setup is inline and leaves navigation available',async({page}) => {
  await page.route('**/michaels/temporary',r=>r.fulfill({json:{batches:[]}}));
  await page.route('**/michaels/temporary/start',r=>r.fulfill({json:{visit_id:'blank'}}));
  await page.route('**/michaels/temporary/blank',r=>r.fulfill({json:{completed:0}}));
  await page.goto('/#michaels');
  await expect(page.locator('#michaels-batch-choice')).toBeHidden();
  await expect(page.locator('#michaels-weekly')).toHaveAttribute('data-connection','ready');
  await expect(page.locator('#michaels-batch-continue')).toBeHidden();
  await page.getByRole('button',{name:'Go to Home',exact:true}).click();
  await expect(page.locator('#kit-selection')).toBeVisible();
});
test('header makes room while scrolling and can be revealed without leaving the page',async({page}) => {
  await page.goto('/#operations/saved');
  await expect(page.locator('#saved-mpl-body tr')).toHaveCount(12);
  await page.locator('#saved-mpl-modal .kehe-product-master-scroll').hover();
  await page.mouse.wheel(0,200);
  await expect(page.locator('body')).toHaveClass(/header-hidden/);
  await page.getByRole('button',{name:'Show header and navigation',exact:true}).click();
  await expect(page.locator('body')).not.toHaveClass(/header-hidden/);
  await expect(page.locator('#saved-mpl-modal')).toBeVisible();
});
for (const [width,height] of [[1280,720],[1366,768],[1440,900],[1536,864],[1920,1080],[768,1024],[390,844]]) {
  test(`table pages fit ${width} by ${height} with reachable navigation and actions`,async({page},info) => {
    await page.setViewportSize({width,height});
    for(const [name,route,id] of [['saved','operations/saved','saved-mpl-modal'],['products','home/shared-product-master','mpl-product-master-modal'],['directory','home/shared-directory','mpl-directory-modal'],['transfers','home/transfers','workdrive-dialog']]) {
      await page.goto('/#'+route); await expect(page.locator('#'+id)).toBeVisible();
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
      const bounds=await page.locator('#'+id).boundingBox();
      expect(bounds.x).toBeGreaterThanOrEqual(0); expect(bounds.x+bounds.width).toBeLessThanOrEqual(width+1); expect(bounds.y+bounds.height).toBeLessThanOrEqual(height+1);
      await expect(page.locator('#workspace-menu-toggle')).toBeVisible();
      await page.screenshot({path:info.outputPath(name+'.png')});
    }
  });
}
