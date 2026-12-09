const {test,expect}=require('@playwright/test');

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
  const popup=page.getByRole('dialog',{name:'Continue or start fresh?'});
  await expect(popup).toBeVisible();
  await expect(page.locator('#michaels-batch-choice-summary')).toContainText('100 of 750');
  await expect(page.locator('#michaels-batch-choice-download')).toHaveAttribute('href','/results/existing-output/file');
  await expect(page.locator('#michaels-batch-fresh')).toBeDisabled();
  await page.locator('#michaels-batch-choice-cancel').click();
  expect(cleared).toBe(0);expect(started).toBe(0);
  await page.locator('.michaels-choice').click();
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
