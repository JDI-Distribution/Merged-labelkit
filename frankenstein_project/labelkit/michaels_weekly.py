"""Persistent Michaels batch progress and cumulative source reuse, without renumbering outputs."""
from pathlib import Path
import uuid

from fastapi import HTTPException
import pymupdf as fitz

from labelkit.michaels_sessions import ExecutionState, read_checkpoint
from pipelines.michaels.asn_parser import parse_asn

SOURCE_FIELDS = ('xml_paths', 'pdf_paths', 'pdf_display_names', 'input_hashes', 'xml_inventory', 'pdf_pages')


def find_week(store, owner, week='current'):
    # Legacy URL argument is ignored: a batch has no calendar boundary.
    sessions = store.list(owner)
    current = next((s for s in sessions if s['is_current']), None)
    if current:
        return current
    candidates = [s for s in sessions if s['assigned'] or (s['run'] and s['run']['status'] in {'complete','partial','needs_matching','interrupted','processing'})]
    if len(candidates) > 1:
        raise HTTPException(409, 'Multiple saved batches exist. Start a new batch explicitly; existing progress will be retained separately.')
    return candidates[0] if candidates else None


def configure_week(store, owner, week, total):
    if type(total) is not int or not 1 <= total <= 9007199254740991:
        raise HTTPException(400, 'Enter a positive whole number for total orders in this batch.')
    session = find_week(store, owner)
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        existing = db.execute('SELECT id FROM sessions WHERE owner=? AND is_current=1', (owner,)).fetchone()
        session_id = existing[0] if existing else session['id'] if session else uuid.uuid4().hex
        if not existing and not session:
            db.execute('INSERT INTO sessions(id,owner,name,expected,ordering) VALUES(?,?,?,?,?)',
                       (session_id,owner,'Order batch',None,'pdf'))
        db.execute('UPDATE sessions SET is_current=1,weekly_total=? WHERE id=?', (total,session_id))
    return store.get(session_id, owner)


def new_batch(store, owner):
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        sessions = list(db.execute('SELECT id FROM sessions WHERE owner=?', (owner,)))
        locks = []
        try:
            for session in sessions:
                locks.append(store.acquire(session['id']))
            db.execute('UPDATE sessions SET is_current=0 WHERE owner=?', (owner,))
            session_id = uuid.uuid4().hex
            db.execute('INSERT INTO sessions(id,owner,name,expected,ordering,is_current) VALUES(?,?,?,?,?,1)',
                       (session_id,owner,'Order batch',None,'pdf'))
        finally:
            for lock in locks:
                lock.close()
    return overview(store, owner, 'current')


def source_inputs(store, session):
    empty = dict(xml_paths=[], pdf_paths=[], pdf_display_names=[], input_hashes={}, xml_inventory=[], pdf_pages={})
    if not session:
        return empty
    path = store.directory(session['id']) / 'weekly-sources.json'
    accepted = read_checkpoint(path)
    run = session['run']
    if run and (run['status'] in {'complete', 'partial', 'needs_matching', 'interrupted'} or (accepted is None and session['assigned'])):
        accepted = run
    if not accepted:
        return empty
    return {key: accepted.get(key, empty[key]) for key in SOURCE_FIELDS}


def inventory(inputs):
    packs, sources = [], {}
    for path in inputs['xml_paths']:
        _, parsed = parse_asn(path, retain_duplicates=True)
        packs.extend(parsed)
        for pack in parsed:
            sources.setdefault(ExecutionState.key(pack), Path(path).name)
    ExecutionState.validate_sources(packs)
    unique = {}
    for pack in packs:
        key = ExecutionState.key(pack)
        unique[key] = dict(identity=key, sscc=pack.sscc, po=pack.po, store=pack.store,
                           tracking=pack.tracking, source=sources[key])
    inputs['xml_inventory'] = list(unique.values())
    for path in inputs['pdf_paths']:
        if path not in inputs['pdf_pages']:
            with fitz.open(path) as doc:
                inputs['pdf_pages'][path] = doc.page_count


def overview(store, owner, week):
    session = find_week(store, owner, week)
    if session is None:
        result = dict(batch_id=None, total=None, completed=0, remaining=None, missing=[], unrepresented=None,
                      has_xml=False, has_pdf=False, xml_orders=0, run=None,saved_result_id=None)
        result['report'] = weekly_report(result,[],{})
        return result
    inputs = source_inputs(store, session)
    if not inputs['xml_inventory'] and inputs['xml_paths']:
        inventory(inputs)
    with store.connect() as db:
        ready_rows = [dict(row) for row in db.execute("SELECT identity,ordinal,sscc,po,store FROM packing_lists WHERE session_id=? AND status='ready'", (session['id'],))]
        ready = {row['identity'] for row in ready_rows}
    missing = [dict(need='shipping_label', **item) for item in inputs['xml_inventory'] if item['identity'] not in ready]
    run = session['run']
    for row in (run or {}).get('report', {}).get('rows', []) if (run or {}).get('report') else []:
        if row['status'] != 'unmatched':
            continue
        page = int(row['label_page'])
        for path in inputs['pdf_paths']:
            count = inputs['pdf_pages'][path]
            if page <= count:
                missing.append(dict(need='xml', source=Path(path).name, page=page,
                                    tracking=row.get('ocr_tracking', ''), po=row.get('ocr_po', ''), store=row.get('ocr_store', ''), sscc=''))
                break
            page -= count
    total = session['weekly_total']
    saved_run=run if run and run.get('output_path') else None
    accepted_path=store.directory(session['id'])/'weekly-sources.json'
    if not saved_run and accepted_path.exists():
        saved_run=store.load_run((read_checkpoint(accepted_path) or {}).get('result_id'))
    result = dict(batch_id=session['id'], total=total, completed=session['completed'],
                remaining=max(0, total-session['completed']) if total is not None else None,
                over_target=max(0, session['completed']-total) if total is not None else 0,
                missing=missing, xml_orders=len(inputs['xml_inventory']),
                xml_ssccs=[item['sscc'] for item in inputs['xml_inventory']],
                unrepresented=max(0,total-len(inputs['xml_inventory'])) if total is not None else None,
                has_xml=bool(inputs['xml_paths']), has_pdf=bool(inputs['pdf_paths']),saved_result_id=saved_run['result_id'] if saved_run and saved_run.get('output_path') else None,
                run={key: run.get(key) for key in ('result_id','status','detail','output_path')} if run else None)
    result['report'] = weekly_report(result,ready_rows,{item['identity']:item for item in inputs['xml_inventory']},(run or {}).get('report'))
    return result


def weekly_report(week,ready,inventory,run_report=None):
    def details(item):
        return ' / '.join(str(item.get(key) or '—') for key in ('po','store','sscc'))
    # The entered total is a goal, not evidence that every uploaded label matched.
    # Surplus XML candidates may be hidden at the goal; unresolved shipping pages
    # must still contribute to XML-needed warnings and counts.
    pending = [item for item in week['missing'] if item['need'] == 'xml'
               or week['remaining'] is None or week['remaining'] > 0]
    rows = [dict(order_number='',status='XML match needed' if item['need']=='xml' else 'Shipping label needed',
                 tracking=item.get('tracking',''),details=details(item),
                 source=item['source']+(f" · page {item['page']}" if item.get('page') else ''),
                 note='Pending match; check unreadable identifiers as well as missing files.') for item in pending]
    for record in sorted(ready,key=lambda item:item['ordinal']):
        item=inventory.get(record['identity'],record)
        rows.append(dict(order_number=record['ordinal'],status='Matched',tracking=item.get('tracking',''),
                         details=details(item),source=item.get('source','Saved output'),note='Saved; original order number retained.'))
    xml_orders = week.get('xml_orders', len(inventory))
    xml_needed = max(0, week['total'] - xml_orders) if week['total'] is not None else None
    if xml_needed:
        rows.append(dict(status='XML needed', xml_total_gap=True, order_number='', tracking='',
                         details=f'{xml_needed} orders', source='Not supplied',
                         note=f'{xml_needed} more unique orders are needed in XML to reach the batch total. See any unmatched shipping labels for known identifiers.'))
    summary=dict((run_report or {}).get('summary') or {})
    summary.update(weekly_total=week['total'] if week['total'] is not None else 'Not entered',
                   matched_pages=week['completed'],remaining=week['remaining'] if week['remaining'] is not None else 'Enter batch total',
                   xml_orders=xml_orders, xml_needed=xml_needed if xml_needed is not None else 'Enter batch total',shipping_needed=sum(item['need']=='shipping_label' for item in pending))
    return dict(weekly=True,summary=summary,rows=rows,
                matching_rules=['Matched orders and missing-file warnings are listed together. Unreadable labels can produce unresolved XML and shipping-label matches; completed orders are counted once. XML needed is the batch total minus unique XML orders; XML match warnings are not added again.'])
