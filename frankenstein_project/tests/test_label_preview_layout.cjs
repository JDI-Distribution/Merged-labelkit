const {test}=require('node:test');
const assert=require('node:assert/strict');
const {chromium}=require('@playwright/test');
const fs=require('fs'),path=require('path');

test('customer-label display text preserves UTF-8 separators', () => {
 const source=fs.readFileSync(path.join(__dirname,'../frontend/dist/assets/js/b2b-workspace.js'),'utf8');
 assert.doesNotMatch(source, /\u00c2\u00b7|\u00c3\u2014|\u00e2\u20ac/);
 const context=require('node:vm').createContext({});
 require('node:vm').runInContext(source,context);
 assert.equal(context.b2bTemplateGallerySize({physical_width_in:6,physical_height_in:4}),'6 \u00d7 4 in');
});
test('all customer label editors fit desktop and phone panels',async()=>{
 const browser=await chromium.launch({headless:true});const page=await browser.newPage({viewport:{width:1000,height:900}});
 await page.setContent('<div id="canvas" style="width:720px;--b2b-label-ratio:6/4"></div>');
 await page.addStyleTag({path:path.join(__dirname,'../frontend/dist/assets/css/b2b.css')});
 await page.addScriptTag({content:`var b2bSelectedProductIndex=-1000; var b2bRunFields={}; function escapeHtml(v){return String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');} function parseBooleanLike(v){return v===true||v==='true';} window.LabelKitMasterData={addressValue:(f,v)=>String(v??'').trim()};`});
 await page.addScriptTag({path:path.join(__dirname,'../frontend/dist/assets/js/b2b-workspace.js')});
 const fixture={"product": {"sku": "EJD106-25GUPMP-PL-48CT", "customer_item_number": "EJD106-25GUPMP-PL-48CT", "description": "Silver Tinker Dust\u00ae Glitter Spray Pump by the Case | Private Label - 25g (48 per case) / 1-10 cases", "case_qty": "48", "gtin": "607772629240", "barcode_type": "UPC_A", "each_net_weight_g": "25", "package_net_weight_g": "1200", "length_in": "12", "width_in": "10", "height_in": "8", "gross_weight_lbs": "8.5"}, "run": {"po_number": "PO-123456789", "order_number": "SO-12345", "lot_number": "LOT-20261202", "carton_total": "57", "carton_start": "2", "carton_end": "2", "copies": "1", "ship_date": "2026-12-02", "best_before": "2028-12-02", "expected_delivery_date": "2026-12-10", "quantity_label": "48 units", "invoice_number": "INV-12345", "ship_from_name": "Bakell LLC", "ship_from": "1967 Essex Court, Redlands CA 92373", "project_name": "Bulk packaged item"}, "directory": {"name": "William Lowinger", "manufacturer_name": "William Lowinger", "delivery_address": "William Lowinger 3500 Thurston Ave Anoka, MN 55303 US"}};
 fixture.templates=JSON.parse(fs.readFileSync(path.join(__dirname,'../data/b2b_label_templates.json'))).templates;
 try { for(const width of [720,330])for(const barcode of [false,true])for(const edited of [false,true])for(const t of fixture.templates){
  const result=await page.evaluate(({fixture,t,width,barcode,edited})=>{
   const c=document.querySelector('#canvas');c.style.width=width+'px';c.style.setProperty('--b2b-label-ratio',`${t.physical_width_in}/${t.physical_height_in}`);
   const run={...fixture.run,print_barcode:barcode&&t.barcode_policy!=='NONE',preview_edits:edited?JSON.stringify({label_header:'Edited brand header',description:'Edited private-label product description with the complete case-pack details for printing', 'caption:SKU:':'Product code:','caption:DESCRIPTION:':'CONTENTS:','caption:of':'out of',pack_text:'12 x 25g custom pack'}):''};
   c.innerHTML=b2bLabelEditorHtml(t,fixture.product,fixture.directory,{runFields:run});fitB2BLabelPreview(c);
   const sheet=c.firstElementChild;const panels=[...sheet.querySelectorAll('.b2b-label-panel')];const regions=panels.length?panels:[sheet];
   const issues=[];
   for(const region of regions){const bounds=region.getBoundingClientRect();for(const el of region.children){const r=el.getBoundingClientRect();if(r.bottom>bounds.bottom+1||r.right>bounds.right+1||el.scrollHeight>el.clientHeight+2||el.scrollWidth>el.clientWidth+2)issues.push({class:el.className,h:el.clientHeight,sh:el.scrollHeight});}}
   const walker = document.createTreeWalker(sheet, NodeFilter.SHOW_TEXT);
   const nonEditable = [];
   while (walker.nextNode()) {
     const node = walker.currentNode;
     if (node.textContent.trim() && !node.parentElement.closest('[contenteditable="true"]')) nonEditable.push(node.textContent.trim());
   }
   if (nonEditable.length) issues.push({nonEditable});
   return {template:t.template_id,width,edited,size:getComputedStyle(sheet).fontSize,issues};
  },{fixture,t,width,barcode,edited});
  assert.deepEqual(result.issues,[],JSON.stringify(result));

 }
 } finally { await browser.close(); }
});
