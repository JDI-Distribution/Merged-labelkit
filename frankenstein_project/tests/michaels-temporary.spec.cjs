const {test,expect}=require('@playwright/test');

test('saved batch survives reload until the user acknowledges clearing it',async({page,request},info)=>{
  await page.route('**/assets/local-preview.json',route=>route.fulfill({status:404}));
  const oldChoices=await (await request.get('/michaels/temporary')).json();
  for(const batch of oldChoices.batches)await request.post('/michaels/temporary/'+batch.visit_id+'/close',{form:{confirmed:'true'}});
  const xml='<ASN><SegmentRef ID="BSN"><Element Pos="02" Value="TEST"/></SegmentRef><HL-LOOP><SegmentRef ID="HL"><Element Pos="03" Value="O"/></SegmentRef><SegmentRef ID="PRF"><Element Pos="01" Value="40000001"/></SegmentRef></HL-LOOP><HL-LOOP><SegmentRef ID="HL"><Element Pos="03" Value="P"/></SegmentRef><SegmentRef ID="MAN"><Element Pos="02" Value="000000000000000001"/></SegmentRef><SegmentRef ID="REF"><Element Pos="02" Value="1Z999AA10123456781"/></SegmentRef></HL-LOOP></ASN>';
  await page.goto('/#michaels');
  await expect(page.locator('#michaels-weekly')).toHaveAttribute('data-connection','ready');
  await page.locator('#xml-input').setInputFiles({name:'temporary.xml',mimeType:'application/xml',buffer:Buffer.from(xml)});
  const total=page.locator('#michaels-weekly-total');
  await expect(total).toHaveValue('1');
  await total.fill('');
  await expect(page.locator('#btn-generate')).toBeDisabled();
  await expect(page.locator('#michaels-generate-help')).toBeVisible();
  await page.locator('#michaels-use-count').click();
  await expect(total).toHaveValue('1');
  await total.fill('100');
  await page.locator('#btn-generate').click();
  await expect(page.locator('#generation-progress-title')).toHaveText('Waiting for matches');
  const current=(await (await request.get('/michaels/temporary')).json()).batches[0].visit_id;
  await page.reload();
  await expect(page.locator('#michaels-weekly-total')).toHaveValue('100');
  await expect(page.locator('#match-table-body')).toContainText('Shipping label needed');
  expect((await (await request.get('/michaels/temporary')).json()).batches).toHaveLength(1);
  await page.locator('[data-workspace="home"]').click();
  expect((await request.get('/michaels/temporary/'+current)).status()).toBe(200);
  await page.locator('.michaels-choice').click();
  await expect(page.locator('#michaels-weekly-total')).toHaveValue('100');
  await expect(page.locator('#michaels-batch-choice')).toBeHidden();
  await page.locator('#michaels-new-batch').click();
  await expect(page.locator('#michaels-batch-clear-warning')).toContainText('permanently');
  await expect(page.locator('#michaels-batch-fresh')).toBeDisabled();
  await page.screenshot({path:info.outputPath('batch-choice-desktop.png')});
  await page.setViewportSize({width:390,height:844});
  await page.screenshot({path:info.outputPath('batch-choice-mobile.png')});
  expect(await page.locator('#michaels-batch-choice').evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
  await page.locator('#michaels-batch-clear-confirm').check();
  await page.locator('#michaels-batch-fresh').click();
  await expect(page.locator('#michaels-weekly')).toHaveAttribute('data-connection','ready');
  await expect(page.locator('#michaels-weekly-total')).toHaveValue('');
  expect((await request.get('/michaels/temporary/'+current)).status()).toBe(410);
  const fresh=(await (await request.get('/michaels/temporary')).json()).batches[0].visit_id;
  expect(fresh).not.toBe(current);
  await request.post('/michaels/temporary/'+fresh+'/close',{form:{confirmed:'true'}});
});

test('local page with older backend automatically opens the current preview', async({page,baseURL})=>{
  const target=new URL(baseURL);
  target.hostname=target.hostname==='localhost'?'127.0.0.1':'localhost';
  await page.route('**/assets/local-preview.json',route=>route.fulfill({json:{origin:target.origin,app_id:'merged-labelkit',capability:'michaels-temporary'}}));
  await page.route('**/openapi.json',route=>route.fulfill({json:{paths:{}}}));
  await page.goto('/#michaels');
  await expect(page).toHaveURL(target.origin+'/#michaels');
  await expect(page.locator('#michaels-weekly')).toHaveAttribute('data-connection','ready');
});

test('local preview marker cannot redirect to an external website', async({page,baseURL})=>{
  await page.route('**/assets/local-preview.json',route=>route.fulfill({json:{origin:'http://elsewhere.example',app_id:'merged-labelkit',capability:'michaels-temporary'}}));
  await page.goto('/#michaels');
  await expect(page.locator('#michaels-weekly')).toHaveAttribute('data-connection','ready');
  await expect(page).toHaveURL(new URL('/#michaels',baseURL).href);
});


test('download warning and acknowledgement precede any destructive clear',async({page})=>{
  let cleared=0,started=0;
  const batch={visit_id:'saved',total:750,completed:100,saved_result_id:'existing-output'};
  await page.route('**/assets/local-preview.json',r=>r.fulfill({status:404}));
  await page.route('**/michaels/temporary',r=>r.fulfill({json:{batches:cleared?[]:[batch]}}));
  await page.route('**/michaels/temporary/start',r=>{started++;return r.fulfill({json:{visit_id:'fresh'}});});
  await page.route('**/michaels/temporary/saved/close',r=>{
    expect(r.request().postData()).toContain('confirmed');
    expect(r.request().postData()).toContain('true');
    cleared++;return r.fulfill({json:{closed:true}});
  });
  await page.route(/\/michaels\/temporary\/(saved|fresh)$/,r=>r.fulfill({json:r.request().url().endsWith('/saved')
    ? {total:750,completed:100,has_xml:true,has_pdf:true,run:null,saved_result_id:'existing-output'}
    : {total:null,completed:0,has_xml:false,has_pdf:false,run:null,saved_result_id:null}}));
  await page.goto('/#michaels');
  await expect(page.locator('#michaels-weekly-total')).toHaveValue('750');
  await page.locator('#michaels-new-batch').click();
  const popup=page.getByRole('dialog',{name:'Continue or start fresh?'});
  await expect(popup).toBeVisible();
  await expect(page.locator('#michaels-batch-choice-summary')).toContainText('100 of 750');
  await expect(page.locator('#michaels-batch-choice-download')).toHaveAttribute('href','/results/existing-output/file');
  await expect(page.locator('#michaels-batch-fresh')).toBeDisabled();
  await page.locator('#michaels-batch-choice-cancel').click();
  expect(cleared).toBe(0);expect(started).toBe(0);
  await expect(popup).toBeHidden();
  await page.locator('#michaels-new-batch').click();
  await expect(popup).toBeVisible();
  await page.locator('#michaels-batch-continue').click();
  await expect(page.locator('#michaels-weekly-total')).toHaveValue('750');
  expect(cleared).toBe(0);expect(started).toBe(0);
  await page.locator('#michaels-new-batch').click();
  await expect(popup).toBeVisible();
  await expect(page.locator('#michaels-batch-clear-warning')).toContainText('will be gone');
  await page.locator('#michaels-batch-clear-confirm').check();
  await page.locator('#michaels-batch-fresh').click();
  await expect(popup).toBeHidden();
  await expect(page.locator('#michaels-weekly')).toHaveAttribute('data-connection','ready');
  expect(cleared).toBe(1);expect(started).toBe(1);
  await expect(page.locator('#michaels-weekly-total')).toHaveValue('');
});
