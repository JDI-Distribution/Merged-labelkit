const {test,expect}=require('@playwright/test');

test('saved batch survives reload until the user acknowledges clearing it',async({page,request},info)=>{
  await page.route('**/assets/local-preview.json',route=>route.fulfill({status:404}));
  const oldChoices=await (await request.get('/michaels/temporary')).json();
  for(const batch of oldChoices.batches)await request.post('/michaels/temporary/'+batch.visit_id+'/close',{form:{confirmed:'true'}});
  const xml='<ASN><SegmentRef ID="BSN"><Element Pos="02" Value="TEST"/></SegmentRef><HL-LOOP><SegmentRef ID="HL"><Element Pos="03" Value="O"/></SegmentRef><SegmentRef ID="PRF"><Element Pos="01" Value="40000001"/></SegmentRef></HL-LOOP><HL-LOOP><SegmentRef ID="HL"><Element Pos="03" Value="P"/></SegmentRef><SegmentRef ID="MAN"><Element Pos="02" Value="000000000000000001"/></SegmentRef><SegmentRef ID="REF"><Element Pos="02" Value="1Z999AA10123456781"/></SegmentRef></HL-LOOP></ASN>';
  await page.goto('/#michaels');
  await expect(page.getByRole('dialog',{name:'Continue or start fresh?'})).toBeVisible();
  await expect(page.locator('#michaels-batch-continue')).toBeDisabled();
  await page.locator('#michaels-batch-fresh').click();
  await expect(page.locator('#michaels-weekly')).toHaveAttribute('data-connection','ready');
  await page.locator('#michaels-weekly-total').fill('100');
  await page.locator('#xml-input').setInputFiles({name:'temporary.xml',mimeType:'application/xml',buffer:Buffer.from(xml)});
  await page.locator('#btn-generate').click();
  await expect(page.locator('#generation-progress-title')).toHaveText('Waiting for matches');
  const current=(await (await request.get('/michaels/temporary')).json()).batches[0].visit_id;
  await page.reload();
  await expect(page.getByRole('dialog',{name:'Continue or start fresh?'})).toBeVisible();
  await expect(page.locator('#michaels-batch-clear-warning')).toContainText('permanently');
  await expect(page.locator('#michaels-batch-fresh')).toBeDisabled();
  await page.locator('#michaels-batch-continue').click();
  await expect(page.locator('#michaels-weekly-total')).toHaveValue('100');
  await expect(page.locator('#match-table-body')).toContainText('Shipping label needed');
  expect((await (await request.get('/michaels/temporary')).json()).batches).toHaveLength(1);
  await page.locator('#btn-change-kit').click();
  expect((await request.get('/michaels/temporary/'+current)).status()).toBe(200);
  await page.locator('.michaels-choice').click();
  await expect(page.getByRole('dialog',{name:'Continue or start fresh?'})).toBeVisible();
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
  await expect(page.getByRole('dialog',{name:'Continue or start fresh?'})).toBeVisible();
});

test('local preview marker cannot redirect to an external website', async({page,baseURL})=>{
  await page.route('**/assets/local-preview.json',route=>route.fulfill({json:{origin:'http://elsewhere.example',app_id:'merged-labelkit',capability:'michaels-temporary'}}));
  await page.goto('/#michaels');
  await expect(page.getByRole('dialog',{name:'Continue or start fresh?'})).toBeVisible();
  await expect(page).toHaveURL(new URL('/#michaels',baseURL).href);
});
