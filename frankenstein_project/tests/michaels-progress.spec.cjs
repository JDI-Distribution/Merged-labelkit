const { test, expect } = require('@playwright/test');

test.beforeEach(async ({ page }) => {
  await page.route('**/michaels/temporary/start', route => route.fulfill({json:{visit_id:'browser-visit'}}));
  await page.route('**/michaels/temporary/*/close', route => route.fulfill({json:{closed:true}}));
  await page.route(/\/michaels\/temporary\/(?!start(?:\?|$))[^/]+$/, route => route.request().method() === 'GET'
    ? route.fulfill({ json: { total: null, completed: 0, remaining: null, missing: [], has_xml: false, has_pdf: false, run: null } })
    : route.fallback());
});

async function postJob(page, handler) {
  await page.route(/\/michaels\/temporary\/(?!start(?:\?|$))[^/]+$/, route => route.request().method() === 'POST' ? handler(route) : route.fallback());
}

function fixturePdf() {
  const text = 'BT /F1 14 Tf 24 380 Td (Michaels UI test output) Tj ET';
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 288 432] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    `<< /Length ${text.length} >>\nstream\n${text}\nendstream`,
  ];
  let pdf = '%PDF-1.4\n';
  const offsets = [0];
  objects.forEach((object, index) => { offsets.push(pdf.length); pdf += `${index + 1} 0 obj\n${object}\nendobj\n`; });
  const xref = pdf.length;
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  offsets.slice(1).forEach(offset => { pdf += `${String(offset).padStart(10, '0')} 00000 n \n`; });
  pdf += `trailer\n<< /Root 1 0 R /Size ${objects.length + 1} >>\nstartxref\n${xref}\n%%EOF\n`;
  return Buffer.from(pdf);
}

async function upload(page) {
  await page.goto('/#michaels');
  // Runtime configuration and initial routing finish asynchronously after HTML loads.
  await expect(page.locator('#xml-zone')).toBeVisible();
  await expect(page.locator('#michaels-weekly')).toHaveAttribute('data-connection','ready');
  await page.locator('#michaels-weekly-total').fill('500');
  await page.locator('#xml-input').setInputFiles({ name: 'asn.xml', mimeType: 'application/xml', buffer: Buffer.from('<ASN/>') });
  await page.locator('#pdf-input').setInputFiles({ name: 'labels.pdf', mimeType: 'application/pdf', buffer: fixturePdf() });
  await expect(page.locator('#btn-generate')).toBeEnabled();
  await page.locator('#btn-generate').click();
}

// These exercise the browser lifecycle with a controlled job-status backend;
// they do not benchmark OCR or authenticated Catalyst execution.
test('Michaels inline progress stays visible past fifteen minutes and protects the active tab', async ({ page }, info) => {
  await page.clock.install({ time: new Date('2026-12-07T12:00:00Z') });
  let complete = false, submissions = 0, previewRequests = 0;
  let detail = "Scanning labels: 21 of 200 pages OCR'd...";
  await postJob(page, route => {
    submissions++;
    return route.fulfill({ json: { result_id: 'progress-fixture', detail: 'Reading XML cartons...' } });
  });
  await page.route('**/results/progress-fixture/status', route => route.fulfill({ json: complete
    ? { status: 'complete', output_filename: 'michaels-fixture.pdf', media_type: 'application/pdf', report: { summary: { output_pages: 1, separate_output_files: 1 }, rows: [] } }
    : { status: 'processing', detail } }));
  await page.route('**/results/progress-fixture/file', route => route.fulfill({ contentType: 'application/pdf', body: fixturePdf() }));
  await page.route('**/results/progress-fixture/preview', route => { previewRequests++; return route.fulfill({ contentType: 'application/pdf', body: fixturePdf() }); });
  await upload(page);
  const dialog = page.locator('#generation-progress-dialog');
  await expect(dialog).toBeVisible();
  await expect(page.locator('#generation-workload')).toHaveText('1 shipping PDF and 1 XML file');
  await expect(page.locator('#generation-progress-stage')).toContainText('21 of 200');
  await expect(page.locator('#generation-progress-close')).toBeHidden();
  await expect(page.locator('#generation-progress-bar')).toHaveAttribute('value', '21');
  await expect(page.locator('#generation-progress-bar')).toHaveAttribute('max', '200');
  await expect(page.locator('#generation-step-label')).toHaveText('Step 3 of 6');
  await expect(page.locator('#generation-phase-count')).toHaveText('21 / 200 pages scanned');
  await expect(page.locator('#generation-progress-steps li[data-state="done"]')).toHaveCount(2);
  await expect(page.locator('#generation-progress-steps li[aria-current="step"]')).toHaveText('3Scan shipping labels');
  await page.keyboard.press('Escape');
  await expect(dialog).toBeVisible();
  await page.evaluate(() => { location.hash = '#home'; });
  await expect(page).toHaveURL(/#michaels$/);
  const leaving = page.waitForEvent('dialog');
  await page.close({ runBeforeUnload: true });
  const warning = await leaving;
  expect(warning.type()).toBe('beforeunload');
  await warning.dismiss();
  expect(page.isClosed()).toBe(false);
  const processingTime = await page.evaluate(() => Date.now());
  await page.clock.setSystemTime(new Date(processingTime + 20 * 60 * 1000));
  await expect(page.locator('#generation-elapsed')).toContainText('20m');
  await expect(dialog).toHaveAttribute('data-state', 'processing');
  const bounds = await dialog.boundingBox();
  const panel = await page.locator('#michaels-weekly').boundingBox();
  expect(bounds.x).toBeGreaterThanOrEqual(panel.x);
  expect(bounds.width).toBeLessThanOrEqual(panel.width);
  expect(await dialog.evaluate(node => node.tagName)).toBe('SECTION');
  await expect(page.locator('dialog[open]')).toHaveCount(0);
  expect(submissions).toBe(1);
  await page.screenshot({ path: info.outputPath('long-running-progress.png') });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await dialog.evaluate(node => node.getBoundingClientRect().width <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath('mobile-progress.png') });
  detail = 'Rendering page 10 of 200 — 9 matched so far...';
  await expect(page.locator('#generation-step-label')).toHaveText('Step 4 of 6');
  await expect(page.locator('#generation-progress-bar')).toHaveAttribute('value', '9');
  await expect(page.locator('#generation-phase-count')).toHaveText('9 / 200 pages built');
  detail = 'Saving 600 output pages...';
  await expect(page.locator('#generation-step-label')).toHaveText('Step 5 of 6');
  await expect(page.locator('#generation-progress-bar')).not.toHaveAttribute('value');
  complete = true;
  await expect(page.locator('#generation-progress-title')).toHaveText('Your files are ready');
  await expect(dialog).toHaveAttribute('data-state', 'complete');
  await expect(page.locator('#generation-progress-steps li[data-state="done"]')).toHaveCount(6);
  await page.screenshot({ path: info.outputPath('files-ready.png') });
  expect(previewRequests).toBe(0);
  await expect(page.locator('#pdf-preview canvas')).toHaveCount(0);
  expect(await page.evaluate(() => {
    const event = new Event('beforeunload', { cancelable: true });
    window.dispatchEvent(event);
    return event.defaultPrevented;
  })).toBe(false);
  const download = page.waitForEvent('download');
  await page.locator('#generation-progress-download').click();
  expect((await download).suggestedFilename()).toBe('michaels-fixture.pdf');
  await page.locator('#generation-progress-preview').click();
  await expect(page).toHaveURL(/michaels\/preview/);
  await expect(page.locator('#pdf-preview canvas')).toHaveCount(1);
});

test('a completed ZIP stays downloadable and loads preview only on request', async ({ page }) => {
  let previewRequests = 0;
  await postJob(page, route => route.fulfill({ json: { result_id: 'zip-fixture' } }));
  await page.route('**/results/zip-fixture/status', route => route.fulfill({ json: {
    status: 'complete', output_filename: 'michaels_parts.zip', media_type: 'application/zip',
    report: { summary: { output_pages: 1200, separate_output_files: 2 }, rows: [] },
  } }));
  await page.route('**/results/zip-fixture/file', route => route.fulfill({ contentType: 'application/zip', body: Buffer.from('ZIP download fixture') }));
  await page.route('**/results/zip-fixture/preview', route => {
    previewRequests++;
    return route.fulfill({ contentType: 'application/pdf', body: fixturePdf() });
  });
  await upload(page);
  await expect(page.locator('#generation-progress-title')).toHaveText('Your files are ready');
  await expect(page.locator('#generation-progress-stage')).toContainText('1,200 output pages');
  expect(previewRequests).toBe(0);
  const download = page.waitForEvent('download');
  await page.locator('#generation-progress-download').click();
  expect((await download).suggestedFilename()).toBe('michaels_parts.zip');
  await page.locator('#btn-open-preview').click();
  await expect(page.locator('#pdf-preview canvas')).toHaveCount(1);
  expect(previewRequests).toBe(1);
});

test('an oversized upload shows an inline error instead of asking the user to wait', async ({ page }) => {
  await postJob(page, route => route.fulfill({ status: 413, json: { detail: 'labels.pdf exceeds the 50 MB limit.' } }));
  await upload(page);
  await expect(page.locator('#generation-progress-title')).toHaveText('Upload too large');
  await expect(page.locator('#generation-progress-stage')).toContainText('50 MB limit');
  await expect(page.locator('#generation-progress-close')).toBeHidden();
  await expect(page.locator('#generation-progress-dialog')).toBeVisible();
  await expect(page.locator('dialog[open]')).toHaveCount(0);
});

test('an actual failed job shows its server error and releases the close guard', async ({ page }) => {
  await postJob(page, route => route.fulfill({ json: { result_id: 'failed-fixture' } }));
  await page.route('**/results/failed-fixture/status', route => route.fulfill({ json: { status: 'error', detail: 'Label page 2 did not match an XML carton.' } }));
  await upload(page);
  await expect(page.locator('#generation-progress-title')).toHaveText('Generation failed');
  await expect(page.locator('#generation-progress-stage')).toContainText('did not match');
  expect(await page.evaluate(() => LabelKitGenerationProgress.isActive())).toBe(false);
  await expect(page.locator('#generation-progress-dialog')).toBeVisible();
  await expect(page.locator('dialog[open]')).toHaveCount(0);
});

for (const state of ['partial', 'needs_matching']) {
  test(`${state} keeps missing matches pending instead of displaying a failed run`, async ({ page }) => {
    await postJob(page, route => route.fulfill({ json: { result_id: 'pending-fixture' } }));
    await page.route('**/results/pending-fixture/status', route => route.fulfill({ json: {
      status: state, detail: '1 shipping page is pending an XML match.', output_filename: 'matched.pdf',
      report: { summary: { pending_pages: 1, output_pages: state === 'partial' ? 3 : 0, separate_output_files: 1 }, rows: [] },
    } }));
    await page.route('**/results/pending-fixture/file', route => route.fulfill({ contentType: 'application/pdf', body: fixturePdf() }));
    await upload(page);
    await expect(page.locator('#generation-progress-title')).toHaveText(state === 'partial' ? 'Matched files are ready' : 'Waiting for matches');
    await expect(page.locator('#generation-progress-dialog')).toHaveAttribute('data-state', state);
    expect(await page.evaluate(() => LabelKitGenerationProgress.isActive())).toBe(false);
    if (state === 'partial') await expect(page.locator('#generation-progress-download')).toBeVisible();
    else await expect(page.locator('#generation-progress-download')).toBeHidden();
    await expect(page.locator('#generation-progress-close')).toBeHidden();
  });
}

test('weekly screen asks only for total, keeps old files and identifies remaining XML and labels', async ({ page }, info) => {
  let submissions=0;
  const resultId='c'.repeat(32);
  const state={ total:null, completed:100, remaining:null, has_xml:true, has_pdf:true, run:null,
    missing:[{need:'xml',tracking:'1Z999AA10123456783',po:'40000003',source:'third.pdf',page:2},
             {need:'shipping_label',tracking:'1Z999AA10123456784',sscc:'000000000000000004',source:'weekly.xml'}], unrepresented:2 };
  state.report={weekly:true,summary:{weekly_total:'Not entered',matched_pages:100,remaining:'Enter weekly total',xml_needed:1,shipping_needed:1},
    rows:[{order_number:1,status:'Matched',tracking:'1Z999AA10123456781',details:'40000001 / 100 / 000000000000000001',source:'weekly.xml',note:'Saved'},
          {status:'XML needed',tracking:'1Z999AA10123456783',details:'40000003',source:'third.pdf · page 2',note:'Pending XML match'},
          {status:'Shipping label needed',tracking:'1Z999AA10123456784',details:'SSCC: 000000000000000004',source:'weekly.xml',note:'Pending shipping label'}]};
  await page.route(/\/michaels\/temporary\/(?!start(?:\?|$))[^/]+$/, route => {
    if(route.request().method()==='GET') return route.fulfill({json:state});
    submissions++;
    expect(route.request().postData()).toContain('500');
    state.total=500; state.completed=101; state.remaining=399;
    state.report.summary.matched_pages=101;
    state.report.summary.remaining=399;
    state.run={result_id:resultId,status:'complete',output_path:'saved.pdf',detail:submissions===1?'1 new order processed; saved work reused.':'Known files reused; no orders reprocessed.'};
    return route.fulfill({json:{result_id:resultId,detail:state.run.detail,added_files:submissions===1?1:0}});
  });
  await page.route(`**/results/${resultId}/status`, route => route.fulfill({json:{result_id:resultId,status:'complete',output_filename:'weekly.pdf',report:{summary:{output_pages:1},rows:[]}}}));
  await page.route(`**/results/${resultId}/file`, route => route.fulfill({contentType:'application/pdf',body:fixturePdf()}));
  await page.goto('/#michaels');
  await expect(page.locator('#xml-zone')).toBeVisible();
  await page.locator('#michaels-weekly-total').fill('500');
  await expect(page.locator('#michaels-weekly-summary')).toHaveText('100 of 500 orders completed');
  await expect(page.locator('#michaels-weekly-remaining')).toHaveText('400 orders left in this batch');
  await expect(page.locator('#michaels-sessions')).toHaveCount(0);
  await expect(page.locator('#michaels-output-order')).toHaveCount(0);
  await expect(page.locator('.generate-block .kehe-generate-head')).toBeHidden();
  await expect(page.locator('#michaels-weekly input')).toHaveCount(1);
  await expect(page.locator('#michaels-weekly table')).toHaveCount(0);
  await expect(page.locator('#match-table-body')).toContainText('third.pdf · page 2');
  await expect(page.locator('#match-table-body')).toContainText('SSCC: 000000000000000004');
  await expect(page.locator('#match-table-body .status-tag.matched')).toHaveCount(1);
  await expect(page.locator('#match-table-body .status-tag.xml-needed')).toHaveCount(1);
  await expect(page.locator('#match-table-body .status-tag.shipping-label-needed')).toHaveCount(1);
  await page.locator('#xml-input').setInputFiles({name:'weekly.xml',mimeType:'application/xml',buffer:Buffer.from('<ASN/>')});
  await page.locator('#pdf-input').setInputFiles({name:'old-labels.pdf',mimeType:'application/pdf',buffer:fixturePdf()});
  await page.locator('#btn-generate').click();
  await expect(page.locator('#generation-progress-title')).toHaveText('Your files are ready');
  await expect(page.locator('#michaels-weekly-remaining')).toHaveText('399 orders left in this batch');
  await expect(page.locator('#xml-file-list .file-chip')).toHaveCount(1);
  await expect(page.locator('#pdf-file-list .file-chip')).toHaveCount(1);
  await page.locator('#btn-generate').click();
  await expect(page.locator('#generation-progress-title')).toHaveText('Your files are ready');
  await expect(page.locator('#generation-progress-stage')).toContainText('no orders reprocessed');
  await expect(page.locator('#michaels-weekly-status')).toBeHidden();
  await page.locator('#michaels-weekly').screenshot({path:info.outputPath('weekly-desktop.png')});
  await page.locator('#match-table-body tr').first().scrollIntoViewIfNeeded();
  await page.screenshot({path:info.outputPath('weekly-unified-table.png')});
  await page.setViewportSize({width:390,height:844});
  expect(await page.locator('#michaels-weekly').evaluate(node => node.scrollWidth<=node.clientWidth)).toBe(true);
  await page.locator('#michaels-weekly').screenshot({path:info.outputPath('weekly-mobile.png')});
  // This mock returns saved state; actual reload isolation is tested separately.
});


test('leaving, reloading and starting again discard the temporary batch', async ({ page }) => {
  let visits=0, closed=0;
  await page.route('**/michaels/temporary/start', route => route.fulfill({json:{visit_id:'visit-'+(++visits)}}));
  await page.route('**/michaels/temporary/*/close', route => { closed++; return route.fulfill({json:{closed:true}}); });
  await page.route(/\/michaels\/temporary\/(?!start(?:\?|$))[^/]+$/, route => route.fulfill({json:{total:null,completed:0,has_xml:visits===1,has_pdf:false,run:null}}));
  await page.goto('/#michaels');
  await expect.poll(()=>visits).toBe(1);
  await page.locator('#michaels-weekly-total').fill('500');
  await page.locator('#xml-input').setInputFiles({name:'old.xml',mimeType:'application/xml',buffer:Buffer.from('<ASN/>')});
  await page.locator('#pdf-input').setInputFiles({name:'old.pdf',mimeType:'application/pdf',buffer:fixturePdf()});
  page.once('dialog', dialog => dialog.dismiss());
  await page.locator('#michaels-new-batch').click();
  await expect(page.locator('#michaels-weekly-total')).toHaveValue('500');
  page.once('dialog', dialog => dialog.accept());
  await page.locator('#michaels-new-batch').click();
  await expect.poll(()=>visits).toBe(2);
  await expect(page.locator('#michaels-weekly-total')).toHaveValue('');
  await expect(page.locator('#xml-file-list .file-chip')).toHaveCount(0);
  await expect(page.locator('#pdf-file-list .file-chip')).toHaveCount(0);
  await page.locator('#michaels-weekly-total').fill('200');
  await page.reload();
  await expect.poll(()=>visits).toBe(3);
  await expect(page.locator('#michaels-weekly')).toHaveAttribute('data-connection','ready');
  await expect(page.locator('#michaels-weekly-total')).toHaveValue('');
  await expect(page.locator('#btn-generate')).toBeDisabled();
  const beforeLeaving = closed;
  await page.locator('#btn-change-kit').click();
  await expect.poll(()=>closed).toBeGreaterThan(beforeLeaving);
  await page.goto('/#michaels');
  await expect.poll(()=>visits).toBe(4);
  await expect(page.locator('#michaels-weekly-summary')).toHaveText('0 orders completed');
  await expect(page.locator('#michaels-weekly-dates')).toHaveCount(0);
});
test('fresh panel hides empty counters and uses the first-generation action', async ({page},info) => {
  await page.goto('/#michaels');
  await expect(page.locator('#michaels-weekly')).toHaveAttribute('data-connection','ready');
  await expect(page.locator('#michaels-weekly-summary')).toBeHidden();
  await expect(page.locator('#michaels-weekly-progress')).toBeHidden();
  await expect(page.locator('#michaels-weekly-remaining')).toBeHidden();
  await expect(page.locator('#michaels-new-batch')).toBeHidden();
  await expect(page.locator('#michaels-weekly-status')).toBeHidden();
  await expect(page.locator('#btn-label')).toHaveText('Generate documents');
  await page.locator('#michaels-weekly').screenshot({path:info.outputPath('fresh-panel.png')});
});

test('failed initial connection does not claim a batch was discarded and can retry',async({page})=>{
  let connections=0;
  await page.route('**/michaels/temporary/start', route => ++connections===1 ? route.fulfill({status:503,json:{detail:'Storage unavailable'}}) : route.fulfill({json:{visit_id:'retry-visit'}}));
  await page.goto('/#michaels');
  await expect(page.locator('#michaels-weekly-status')).toContainText('Could not start the batch');
  await expect(page.locator('#michaels-weekly-status')).not.toContainText('discarded');
  await expect(page.locator('#michaels-new-batch')).toHaveText('Try again');
  await expect(page.locator('#michaels-weekly-total')).toBeEnabled();
  await page.locator('#michaels-weekly-total').fill('123');
  await expect(page.locator('#btn-generate')).toBeDisabled();
  await page.locator('#michaels-new-batch').click();
  await expect(page.locator('#michaels-weekly-status')).toBeHidden();
  await expect(page.locator('#michaels-weekly-total')).toHaveValue('123');
});


test('file-access failure stays inside the inline panel and fits narrow screens',async({page})=>{
  await postJob(page,route=>route.fulfill({json:{result_id:'file-error'}}));
  await page.route('**/results/file-error/status',route=>route.fulfill({json:{status:'error',detail:'[WinError 5] Access is denied: '+('a'.repeat(700))+'run.json'}}));
  await upload(page);
  await expect(page.locator('#generation-progress-stage')).toContainText('temporary processing file');
  await expect(page.locator('#generation-progress-stage')).not.toContainText('run.json');
  await expect(page.locator('#status-bar')).toBeHidden();
  await expect(page.locator('#michaels-weekly-status')).toBeHidden();
  await expect(page.locator('dialog[open]')).toHaveCount(0);
  await page.setViewportSize({width:390,height:844});
  expect(await page.locator('.generate-block').evaluate(node=>node.scrollWidth<=node.clientWidth)).toBe(true);
});


test('XML needed compares the editable batch total with unique XML orders',async({page})=>{
  await page.route(/\/michaels\/temporary\/(?!start(?:\?|$))[^/]+$/,route=>route.request().method()==='GET'?route.fulfill({json:{
    total:750,completed:100,has_xml:true,has_pdf:true,run:null,
    report:{weekly:true,summary:{weekly_total:750,matched_pages:100,remaining:650,xml_orders:738,xml_needed:12,shipping_needed:638},
      rows:[{status:'XML match needed',tracking:'UNKNOWN',source:'labels.pdf',note:'Review match'},
            {status:'XML needed',xml_total_gap:true,details:'12 orders',source:'Not supplied',note:'12 more unique orders are needed in XML'}]}
  }}):route.fallback());
  await page.goto('/#michaels');
  const count=page.locator('#match-summary .match-pill').filter({has:page.getByText('XML needed',{exact:true})}).locator('span');
  await expect(count).toHaveText('12');
  await expect(page.locator('#match-table-body')).toContainText('12 more unique orders');
  await page.locator('#michaels-weekly-total').fill('760');
  await expect(count).toHaveText('22');
  await expect(page.locator('#match-table-body .xml-needed')).toHaveCount(1);
  await page.locator('#michaels-weekly-total').fill('738');
  await expect(count).toHaveText('0');
  await expect(page.locator('#match-table-body .xml-needed')).toHaveCount(0);
  await expect(page.locator('#match-table-body .xml-match-needed')).toHaveCount(1);
});


test('XML and PDF inputs share a desktop row with the batch total visible below',async({page},info)=>{
  await page.setViewportSize({width:1366,height:900});
  await page.goto('/#michaels');
  await expect(page.locator('#michaels-weekly')).toHaveAttribute('data-connection','ready');
  const xml=await page.locator('.upload-grid > .step-block').first().boundingBox();
  const pdf=await page.locator('#pdf-step-block').boundingBox();
  expect(Math.abs(xml.y-pdf.y)).toBeLessThan(2);
  expect(pdf.x).toBeGreaterThan(xml.x);
  const total=await page.locator('#michaels-weekly-total').boundingBox();
  expect(total.y+total.height).toBeLessThan(900);
  await page.screenshot({path:info.outputPath('side-by-side-inputs-desktop.png')});
  await page.setViewportSize({width:390,height:844});
  expect(await page.locator('.upload-grid').evaluate(node=>node.scrollWidth<=node.clientWidth)).toBe(true);
});
const interrupted='shared-interrupted';
test('interrupted shared execution offers Continue and retains the batch',async({page})=>{
  await postJob(page,route=>route.fulfill({json:{result_id:interrupted}}));
  await page.route('**/results/'+interrupted+'/status',route=>route.fulfill({json:{status:'interrupted',detail:'Execution stopped. Continue batch will reuse saved progress.'}}));
  await upload(page);
  await expect(page.locator('#generation-progress-title')).toHaveText('Continue batch to resume');
  await expect(page.locator('#generation-progress-note')).toContainText('original numbers');
  await expect(page.locator('#btn-generate')).toBeEnabled();
  await expect(page.locator('#michaels-weekly-total')).toHaveValue('500');
});
