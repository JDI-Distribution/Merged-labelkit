const {test,expect}=require('@playwright/test');

test('real HTTP visit discards uploaded batch on reload and navigation',async({page,request})=>{
  const visits=[];
  await page.route('**/assets/local-preview.json', route=>route.fulfill({status:404}));
  page.on('response',async response=>{if(response.url().endsWith('/michaels/temporary/start') && response.ok())visits.push((await response.json()).visit_id);});
  const xml='<ASN><SegmentRef ID="BSN"><Element Pos="02" Value="TEST"/></SegmentRef><HL-LOOP><SegmentRef ID="HL"><Element Pos="03" Value="O"/></SegmentRef><SegmentRef ID="PRF"><Element Pos="01" Value="40000001"/></SegmentRef></HL-LOOP><HL-LOOP><SegmentRef ID="HL"><Element Pos="03" Value="P"/></SegmentRef><SegmentRef ID="MAN"><Element Pos="02" Value="000000000000000001"/></SegmentRef><SegmentRef ID="REF"><Element Pos="02" Value="1Z999AA10123456781"/></SegmentRef></HL-LOOP></ASN>';
  await page.goto('/#michaels');
  await expect.poll(()=>visits.length).toBe(1);
  await expect(page.locator('#michaels-weekly')).toHaveAttribute('data-connection','ready');
  await page.locator('#michaels-weekly-total').fill('100');
  await page.locator('#xml-input').setInputFiles({name:'temporary.xml',mimeType:'application/xml',buffer:Buffer.from(xml)});
  await page.locator('#btn-generate').click();
  await expect(page.locator('#generation-progress-title')).toHaveText('Waiting for matches');
  await expect(page.locator('#match-table-body')).toContainText('Shipping label needed');
  const old='/michaels/temporary/'+visits[0];
  expect((await request.get(old)).status()).toBe(200);
  await page.reload();
  await expect.poll(()=>visits.length).toBe(2);
  await expect(page.locator('#michaels-weekly')).toHaveAttribute('data-connection','ready');
  await expect(page.locator('#michaels-weekly-total')).toHaveValue('');
  await expect(page.locator('#xml-file-list .file-chip')).toHaveCount(0);
  await expect.poll(async()=> (await request.get(old)).status()).toBe(410);
  expect((await request.get('/michaels/temporary/'+visits[1])).status()).toBe(200);
  await page.locator('#btn-change-kit').click();
  await expect.poll(async()=> (await request.get('/michaels/temporary/'+visits[1])).status()).toBe(410);
  await page.locator('.michaels-choice').click();
  await expect.poll(()=>visits.length).toBe(3);
  await expect(page.locator('#michaels-weekly-total')).toHaveValue('');
  await expect(page.locator('#michaels-weekly-summary')).toHaveText('0 orders completed');
});

test('local page with older backend automatically opens the current preview', async({page,baseURL})=>{
  const target=new URL(baseURL);
  target.hostname=target.hostname==='localhost'?'127.0.0.1':'localhost';
  await page.route('**/assets/local-preview.json',route=>route.fulfill({json:{origin:target.origin,app_id:'merged-labelkit',capability:'michaels-temporary'}}));
  await page.route('**/openapi.json',route=>route.fulfill({json:{paths:{}}}));
  await page.goto('/#michaels');
  await expect(page).toHaveURL(target.origin+'/#michaels');
  await expect(page.locator('#michaels-weekly')).toHaveAttribute('data-connection','ready');
  await page.locator('#michaels-weekly-total').fill('100');
  await expect(page.locator('#michaels-weekly-total')).toHaveValue('100');
});

test('local preview marker cannot redirect to an external website', async({page,baseURL})=>{
  await page.route('**/assets/local-preview.json',route=>route.fulfill({json:{origin:'http://elsewhere.example',app_id:'merged-labelkit',capability:'michaels-temporary'}}));
  await page.goto('/#michaels');
  await expect(page.locator('#michaels-weekly')).toHaveAttribute('data-connection','ready');
  await expect(page).toHaveURL(new URL('/#michaels',baseURL).href);
});
