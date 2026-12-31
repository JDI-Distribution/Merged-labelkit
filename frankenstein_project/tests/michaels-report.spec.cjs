const {test,expect}=require('@playwright/test');
const fs=require('node:fs/promises');

function reportState(){return {total:20,completed:3,has_xml:true,has_pdf:true,run:null,
 report:{weekly:true,summary:{weekly_total:20,xml_orders:8,matched_pages:3,remaining:17,xml_needed:12,shipping_needed:1},rows:[
  {order_number:10,status:'Matched',tracking:'TRACK10',details:'40010 / 100 / 00010',source:'labels.pdf · page 10',note:'Saved'},
  {order_number:'',status:'Shipping label needed',tracking:'MISSING',details:'40050 / 500 / 00050',source:'orders.xml',note:'Missing label'},
  {order_number:2,status:'Matched',tracking:'TRACK2',details:'40002 / 100 / 00002',source:'labels.pdf · page 2',note:'Saved'},
  {order_number:'',status:'XML match needed',tracking:'UNRESOLVED',details:'40030 / 300 / —',source:'other.pdf · page 1',note:'Review match'},
  {order_number:'',status:'XML needed',xml_total_gap:true,tracking:'',details:'12 orders',source:'Not supplied',note:'12 more unique orders are needed in XML'},
  {order_number:1,status:'Matched',tracking:'TRACK1',details:'40001 / 200 / 00001',source:'other.pdf · page 2',note:'Saved'}]}};}

async function openReport(page,state){
 await page.route('**/michaels/temporary',route=>route.fulfill({json:{batches:[]}}));
 await page.route('**/michaels/temporary/start',route=>route.fulfill({json:{visit_id:'report-view'}}));
 await page.route(/\/michaels\/temporary\/(?!start(?:\?|$))[^/]+$/,route=>route.request().method()==='GET'?route.fulfill({json:state}):route.fulfill({json:{closed:true}}));
 await page.goto('/#michaels');await expect(page.locator('#michaels-weekly')).toHaveAttribute('data-connection','ready');
 await expect(page.locator('#michaels-report-controls')).toBeVisible();
 await expect(page.locator('#match-table-body tr')).toHaveCount(6);
}
const values=(page,column)=>page.locator('#match-table-body .report-col-'+column).allTextContents();
async function home(page) {
 const button=page.locator('[data-workspace="home"]');
 if(!await button.isVisible())await page.locator('#workspace-menu-toggle').click();
 await button.click();
}

test('report filters, natural sorting, serials and CSV follow the same view',async({page})=>{
 const state=reportState();await openReport(page,state);
 expect(await values(page,'serial')).toEqual(['1','2','3','4','5','6']);
 await page.locator('#michaels-report-status').selectOption('Matched');
 await expect(page.locator('#match-table-body tr')).toHaveCount(3);
 await page.locator('#michaels-report-source').selectOption('labels.pdf');
 await expect(page.locator('#match-table-body tr')).toHaveCount(2);
 await page.locator('#michaels-report-sort').selectOption('order_number');
 expect(await values(page,'order_number')).toEqual(['2','10']);
 expect(await values(page,'serial')).toEqual(['1','2']);
 await page.locator('#michaels-report-direction').click();
 expect(await values(page,'order_number')).toEqual(['10','2']);
 await expect(page.locator('th.report-col-order_number')).toHaveAttribute('aria-sort','descending');
 await page.locator('[data-report-sort="tracking"]').click();
 expect(await values(page,'tracking')).toEqual(['TRACK2','TRACK10']);
 await page.locator('[data-report-sort="tracking"]').click();
 expect(await values(page,'tracking')).toEqual(['TRACK10','TRACK2']);
 await page.locator('#michaels-report-search').fill('track10');
 await expect(page.locator('#michaels-report-count')).toHaveText('Showing 1 of 6 rows');
 expect(await values(page,'serial')).toEqual(['1']);
 const downloadPromise=page.waitForEvent('download');
 await page.locator('#btn-export-report').click();
 const downloaded=await downloadPromise;
 const csv=await fs.readFile(await downloaded.path(),'utf8');
 const lines=csv.replace(/^\uFEFF/,'').trim().split(/\r?\n/);
 expect(lines).toHaveLength(2);
 expect(lines[0]).toContain('S.No.,Order #,Status');
 expect(lines[1]).toContain('"1","10","Matched","TRACK10"');
 state.report.rows.push({order_number:100,status:'Matched',tracking:'TRACK100',details:'40100 / 100 / 00100',source:'labels.pdf · page 100',note:'Newly processed'});
 await page.evaluate(()=>LabelKitMichaelsSessions.refresh());
 await expect(page.locator('#michaels-report-count')).toHaveText('Showing 2 of 7 rows');
 expect(await values(page,'tracking')).toEqual(['TRACK100','TRACK10']);
 await expect(page.locator('#michaels-report-status')).toHaveValue('Matched');
 await expect(page.locator('#michaels-report-source')).toHaveValue('labels.pdf');
 await page.locator('#michaels-report-reset').click();
 await expect(page.locator('#michaels-report-count')).toHaveText('Showing 7 of 7 rows');
 expect(await values(page,'order_number')).toEqual(['10','','2','','1','100','']);
 expect(await values(page,'serial')).toEqual(['1','2','3','4','5','6','7']);
 await page.locator('#michaels-report-search').fill('no-such-order');
 await expect(page.locator('#match-table-body')).toContainText('No rows match these filters');
 await expect(page.locator('#btn-export-report')).toBeDisabled();
});

test('matching report is reachable from batch details with matched and missing-file counts',async({page})=>{
 await page.setViewportSize({width:1366,height:768});
 await openReport(page,reportState());
 await expect(page.locator('#michaels-weekly-summary')).toHaveText('3 of 20 orders completed');
 await expect(page.locator('#michaels-weekly-remaining')).toContainText('Add 1 shipping label');
 await expect(page.locator('#match-summary')).toBeHidden();
 await expect(page.locator('#match-rules')).toBeHidden();
 await expect(page.locator('#report-title')).toHaveText('Order matches');
 await page.getByRole('button',{name:'View matching report',exact:true}).click();
 await expect(page.locator('#michaels-report-search')).toBeFocused();
 // A compact report can fit entirely before its heading reaches the top.
 await expect(page.locator('#report-title')).toBeInViewport({ratio:1});
 await expect(page.locator('#match-table-body tr').first()).toBeInViewport({ratio:1});
 await expect.poll(()=>page.locator('#match-panel').evaluate(panel=>{
   const scroller=panel.closest('#upload-page');
   return panel.getBoundingClientRect().top < 130 || scroller.scrollHeight-scroller.clientHeight-scroller.scrollTop < 2;
 })).toBe(true);
 await expect(page.locator('#match-table-body')).toContainText('XML match needed');
 await expect(page.locator('#match-table-body')).toContainText('Shipping label needed');
});

test('report controls fit mobile and reset when leaving Michaels',async({page},info)=>{
 const state=reportState();await openReport(page,state);
 await page.locator('#michaels-report-status').selectOption('XML match needed');
 await expect(page.locator('#michaels-report-count')).toHaveText('Showing 1 of 6 rows');
 await page.locator('#match-panel').screenshot({path:info.outputPath('report-filters-desktop.png')});
 await page.setViewportSize({width:390,height:844});
 expect(await page.locator('#michaels-report-controls').evaluate(node=>node.scrollWidth<=node.clientWidth)).toBe(true);
 expect(await page.locator('#michaels-report-controls').evaluate(node=>node.getBoundingClientRect().bottom<=node.closest('#match-panel').getBoundingClientRect().bottom)).toBe(true);
 await page.locator('#match-panel').screenshot({path:info.outputPath('report-filters-mobile.png')});
 await home(page);
 await page.locator('.kit-choice-btn').filter({hasText:'KeHE'}).click();
 await expect(page.locator('#michaels-report-controls')).toBeHidden();
 await home(page);
 await page.locator('.michaels-choice').click();await expect(page.locator('#michaels-weekly')).toHaveAttribute('data-connection','ready');
 await expect(page.locator('#michaels-report-status')).toHaveValue('');
 await expect(page.locator('#michaels-report-count')).toHaveText('Showing 6 of 6 rows');
});
