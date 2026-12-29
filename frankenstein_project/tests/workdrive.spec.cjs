const {test, expect} = require('@playwright/test');
const id = 'a'.repeat(64);
const transfer = (source, reference='000123') => ({id:source==='B'?'b'.repeat(64):id, source:source?{id:source,revision:1}:null,
  state:'prepared', kind:'packinglist', filename:`Packinglist_${reference}_User_2026-12-14.pdf`, reference,
  actor:{name:'Warehouse User',email:'warehouse@example.test'},created_at:'2026-12-14T12:00:00-08:00'});

for(const action of ['save','move']) {
 test(`a pending history read cannot block or overwrite a new ${action} review`,async({page})=>{
  let arrived,release;
  const requested=new Promise(resolve=>arrived=resolve),gate=new Promise(resolve=>release=resolve);
  const draft={id:'QA-history-race',name:'QA current packing list',order_number:'QA-123',revision:1,status:'APPROVED'};
  await page.route('**/api/kehe/mpl-drafts',r=>r.fulfill({json:{drafts:[draft]}}));
  await page.route('**/api/workdrive/transfers',async r=>{
   arrived();await gate;
   await r.fulfill(action==='save'?{json:{transfers:[{...transfer('old'),filename:'QA old history file.pdf'}]}}:{status:503,json:{detail:'QA history unavailable'}});
  });
  await page.route('**/api/workdrive/status',r=>r.fulfill({json:{ready:true,local_test:true}}));
  await page.route('**/api/workdrive/saved/*/prepare',r=>r.fulfill({json:transfer('current')}));
  await page.goto('/#home');
  await page.locator('[data-workspace="transfers"]').click();await requested;
  await expect(page.locator('#workdrive-message')).toHaveText('Loading WorkDrive transfers…');
  await page.locator('[data-workspace="saved"]').click();
  await expect(page.locator('#saved-mpl-body')).toContainText(draft.name);
  await page.locator('#saved-mpl-body summary').click();
  await page.getByRole('button',{name:action==='save'?'Save to WorkDrive':'Move to WorkDrive',exact:true}).filter({visible:true}).click();
  await expect(page.locator('#workdrive-title')).toHaveText(action==='save'?'Save generated files to WorkDrive':'Move generated packing lists to WorkDrive');
  await expect(page.locator('#workdrive-items')).toContainText('Packinglist_');
  const response=page.waitForResponse(r=>r.url().endsWith('/api/workdrive/transfers'));release();await response;
  await expect(page.locator('#workdrive-title')).toHaveText(action==='save'?'Save generated files to WorkDrive':'Move generated packing lists to WorkDrive');
  await expect(page.locator('#workdrive-items')).not.toContainText('QA old history file');
  await expect(page.locator('#workdrive-message')).not.toContainText('QA history unavailable');
  expect(await page.evaluate(()=>LabelKitWorkspace.currentRoute())).toBe('operations/saved');
  await expect(page.locator('#workdrive-run')).toBeEnabled();
 });
}

test('Analytics standardized storefront wins and shared marketplaces require a brand choice',async({page})=>{
 await page.goto('/#operations');
 const names=await page.evaluate(()=>[
  orderStorageDetails({storefront:'BAKELL.COM',standardized_storefront:'Michaels'}),
  orderStorageDetails({storefront:'BrewGlitter.com',standardized_storefront:'Brewglitter'}),
  orderStorageDetails({storefront:'Bakell.com / Brewglitter.com on Amazon',standardized_storefront:'Amazon'}),
 ]);
 expect(names.map(item=>[item.brand,item.storefront])).toEqual([['BA','Michaels'],['BG','Brewglitter'],['','Amazon']]);
});

test('checking unfinished history saves still locks navigation during a real transfer request',async({page})=>{
 let arrived,release;
 const requested=new Promise(resolve=>arrived=resolve),gate=new Promise(resolve=>release=resolve);
 await page.route('**/api/workdrive/transfers',r=>r.fulfill({json:{transfers:[transfer('QA-history')]}}));
 await page.route('**/api/workdrive/transfers/*/save',async r=>{
  arrived();await gate;await r.fulfill({json:{...transfer('QA-history'),state:'saved',file_id:'QA-file'}});
 });
 await page.goto('/#home/transfers');
 await page.locator('[data-workdrive-reviewed="0"]').check();
 await page.locator('#workdrive-run').click();await requested;
 await page.locator('[data-workspace="home"]').click();
 await expect(page).toHaveURL(/#home\/transfers$/);
 await expect(page.locator('#workdrive-dialog')).toBeVisible();
 expect(await page.evaluate(()=>LabelKitWorkDriveUI.isBusy())).toBe(true);
 release();
 await expect(page.locator('#workdrive-message')).toContainText('1 saved');
});

test('order-file duplicate choices are explicit and submitted with the reviewed existing file',async({page})=>{
 const calls=[],existing={id:'remote1',name:'packing.pdf',modified:'1'};
 const value={...transfer(null),kind:'orderfile',filename:'packing.pdf',source:{order_number:'QA-10482'},existing};
 await page.route('**/api/workdrive/status',route=>route.fulfill({json:{ready:true,local_test:true}}));
 await page.route('**/api/workdrive/orders/prepare',route=>route.fulfill({json:{transfers:[value]}}));
 await page.route('**/api/workdrive/transfers/*/save',route=>{
  calls.push(route.request().postDataJSON());
  return route.fulfill({json:{...value,state:'saved',file_id:'remote2',filename:'packing_1.pdf',simulated:true}});
 });
 await page.goto('/#operations');
 await page.evaluate(()=>{approvedWorkspaceDocuments=()=>{const form=new FormData();form.set('manifest',JSON.stringify({orders:[{order_number:'QA-10482',storage:{brand:'BA',storefront:'QA Storefront'}}]}));return form;};workdriveOrderDocuments();});
 await expect(page.locator('#workdrive-items')).toContainText('packing.pdf already exists');
 await page.locator('#workdrive-run').click();
 expect(calls).toHaveLength(0);
 await page.getByRole('radio',{name:'Keep both (_1, _2, _3…)'}).check();
 await page.locator('#workdrive-run').click();
 await expect(page.locator('#workdrive-dialog')).toBeHidden();
 expect(calls[0]).toMatchObject({choice:'keep_both',existing,confirm_remove_app_record:false});
 await expect(page.locator('#workdrive-notice')).toContainText('packing_1.pdf');
 await expect(page.locator('#workdrive-run')).toBeHidden();
});

test('individual order output saves to its order folder instead of the legacy label destination',async({page})=>{
 let prepared;
 await page.route('**/api/workdrive/status',route=>route.fulfill({json:{ready:true}}));
 await page.route('**/api/workdrive/orders/prepare',route=>{
  prepared=route.request().postData();
  return route.fulfill({json:{transfers:[]}});
 });
 await page.goto('/#operations');
 await page.evaluate(async()=>{
  orderDocumentsState.orderNumber='QA-10482';
  await recordGeneratedOutput('operations-mpl',{scope:'operations',blob:new Blob(['QA PDF']),name:'packing.pdf',labelType:'Packing list'});
  await workdriveGenerated('operations-mpl');
 });
 await expect(page.locator('#workdrive-message')).toContainText('Every order folder includes its storefront');
 await expect(page.locator('#workdrive-run')).toBeDisabled();
 await page.locator('[data-order-brand="0"]').selectOption('BA');
 await page.locator('[data-order-storefront="0"]').fill('QA Storefront');
 await expect(page.locator('[data-order-folder-preview="0"]')).toContainText('BA_QA-10482_QA_Storefront');
 await page.locator('#workdrive-run').click();
 await expect.poll(()=>prepared || '').toContain('QA Storefront');
 expect(prepared).toContain('QA-10482');expect(prepared).toContain('packing.pdf');
 await expect(page.locator('#workdrive-message')).toContainText('Order Documents');
});
async function openSaved(page) {
  await page.route('**/api/kehe/mpl-drafts',route=>route.fulfill({json:{drafts:[
    {id:'A',name:'Packing List A',order_number:'000123',revision:1},
    {id:'B',name:'Packing List B',order_number:'000124',revision:1},
  ]}}));
  await page.goto('/#operations');
  await expect(page.getByRole('heading',{name:'Order Documents',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Saved Packing Lists',exact:true}).click();
  await expect(page.locator('#saved-mpl-modal')).toBeVisible();
}
test('bulk move requires review, retains failed rows and reports each outcome',async({page},info)=>{
  const calls=[];const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/api/workdrive/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    if(path.endsWith('/status'))return route.fulfill({json:{ready:true}});
    if(path.endsWith('/prepare'))return route.fulfill({json:transfer(path.includes('/B/')?'B':'A')});
    if(path.endsWith('/move')){
      calls.push(route.request().postDataJSON());
      if(path.includes('b'.repeat(64)))return route.fulfill({status:502,json:{detail:'WorkDrive unavailable; app entry retained.'}});
      return route.fulfill({json:{...transfer('A'),state:'moved',file_id:'remote1',url:'https://workdrive.zoho.com/file/remote1'}});
    }
    return route.fulfill({status:404,json:{detail:'Unexpected request'}});
  });
  await openSaved(page);
  await page.locator('#workdrive-select-all').check();
  await expect(page.locator('#workdrive-selected-count')).toHaveText('2 selected');
  await page.getByRole('button',{name:'Move selected to WorkDrive',exact:true}).click();
  await expect(page.locator('#workdrive-items .workdrive-item')).toHaveCount(2);
  await expect(page.locator('#workdrive-run')).toBeEnabled();
  await page.locator('#workdrive-run').click();
  expect(calls).toHaveLength(0);
  await expect(page.locator('#workdrive-message')).toContainText('Confirm removal');
  await page.locator('#workdrive-remove-confirm').check();
  await page.locator('#workdrive-run').click();
  expect(calls).toHaveLength(0); // no reviewed files yet
  await page.locator('[data-workdrive-reviewed="0"]').check();
  await page.locator('[data-workdrive-reviewed="1"]').check();
  await page.locator('#workdrive-run').click();
  await expect(page.locator('#workdrive-message')).toContainText('1 moved · 1 unsuccessful');
  expect(calls).toHaveLength(2);
  expect(await page.evaluate(()=>savedMplDrafts.map(row=>row.id))).toEqual(['B']);
  await expect(page.locator('#workdrive-items')).toContainText('app entry retained');
  await page.setViewportSize({width:390,height:844});
  const bounds=await page.locator('#workdrive-dialog').boundingBox();
  expect(bounds.x).toBeGreaterThanOrEqual(0);expect(bounds.x+bounds.width).toBeLessThanOrEqual(391);
  await page.screenshot({path:info.outputPath('workdrive-bulk-mobile.png')});
  expect(errors).toEqual([]);
});
test('select all covers filtered rows and generated file save warns on changed output',async({page})=>{
  await page.route('**/api/workdrive/status',route=>route.fulfill({json:{ready:true}}));
  await openSaved(page);
  await page.locator('#saved-mpl-search').fill('List A');
  await page.locator('#workdrive-select-all').check();
  await expect(page.locator('#workdrive-selected-count')).toHaveText('1 selected');
  expect(await page.evaluate(()=>[workdriveIsSelected('A'),workdriveIsSelected('B')])).toEqual([true,false]);
  await page.locator('#saved-mpl-modal').evaluate(node=>node.classList.remove('visible'));
  const original=[37,80,68,70,45,49,46,55];let uploaded=[];let saves=0;
  await page.route('**/api/workdrive/prepare',async route=>{
    const body=route.request().postDataBuffer();uploaded=Array.from(body);
    return route.fulfill({json:transfer(null)});
  });
  await page.route('**/api/workdrive/transfers/*/save',async route=>{
    saves++;
    if(!route.request().postDataJSON().allow_revision)return route.fulfill({json:{...transfer(null),conflict:true,previous:[{actor:{name:'Another User'},created_at:'2026-12-13'}]}});
    return route.fulfill({json:{...transfer(null),state:'saved',file_id:'remote1',url:'https://workdrive.zoho.com/file/remote1'}});
  });
  page.on('dialog',dialog=>dialog.type()==='prompt'?dialog.accept('000123'):dialog.accept());
  await page.evaluate(async bytes=>{
    await recordGeneratedOutput('operations-mpl',{scope:'operations',blob:new Blob([new Uint8Array(bytes)],{type:'application/pdf'}),pages:1,name:'packing.pdf',labelType:'Packing list and Ti-Hi'});
    workdriveGenerated('operations-mpl');
  },original);
  await expect(page.locator('#workdrive-notice')).toContainText('Saved to WorkDrive');
  await expect(page.locator('#workdrive-dialog')).toBeHidden();
  expect(saves).toBe(2);
  expect(Buffer.from(uploaded).includes(Buffer.from(original))).toBeTruthy();
  await expect(page.locator('#workdrive-notice a')).toHaveAttribute('href','https://workdrive.zoho.com/file/remote1');
});

test('bulk save retries only the failed file and dismisses the completed review',async({page})=>{
  const calls=[];
  await page.route('**/api/workdrive/status',r=>r.fulfill({json:{ready:true}}));
  await page.route('**/api/workdrive/saved/*/prepare',r=>r.fulfill({json:transfer(r.request().url().includes('/B/')?'B':'A')}));
  await page.route('**/api/workdrive/transfers/*/save',r=>{
    const key=r.request().url().includes('/'+id+'/')?'A':'B';
    calls.push(key);
    if(key==='B' && calls.length===2)return r.fulfill({status:502,json:{detail:'Try again'}});
    return r.fulfill({json:{...transfer(key),state:'saved',file_id:key,url:'https://workdrive.zoho.com/file/'+key}});
  });
  await openSaved(page);
  await page.locator('#workdrive-select-all').check();
  await page.getByRole('button',{name:'Save selected to WorkDrive'}).click();
  await expect(page.locator('#workdrive-run')).toBeEnabled();
  for(const box of await page.locator('[data-workdrive-reviewed]').all()) await box.check();
  await page.locator('#workdrive-run').click();
  await expect(page.locator('#workdrive-message')).toContainText('1 unsuccessful');
  await page.locator('#workdrive-run').click();
  await expect(page.locator('#workdrive-notice a')).toHaveCount(2);
  expect(calls).toEqual(['A','B','B']);
  await expect(page.locator('#workdrive-dialog')).toBeHidden();
  await page.locator('#workdrive-notice button').click();
  await expect(page.locator('#workdrive-notice')).toBeHidden();
});
