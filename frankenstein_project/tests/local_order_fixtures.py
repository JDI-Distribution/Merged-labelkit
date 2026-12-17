"""Create synthetic endpoint-test data in an explicitly supplied disposable directory."""
import argparse
import csv
import json
import os
import sys
from pathlib import Path


def read_rows(path):
    payload = json.loads(Path(path).read_text(encoding='utf8'))
    rows = payload.get('rows') if isinstance(payload, dict) else payload
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError('Baseline reference data must contain a list of records.')
    return rows


def create(root, base_orders=None, base_products=None, base_directory=None):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise ValueError("Choose an empty directory so existing data cannot be replaced.")
    products = []
    for config, sku in [('QA-CASE', 'QA-EACH'), ('QA-OTHER', 'QA-OTHER-EACH')]:
        for level, suffix, quantity in [('Each', '', '1'), ('Case', '-CASE', '25')]:
            products.append(dict(storefront='Standard B2B', config_id=config, sku=sku+suffix,
                description='Synthetic shipping product', packaging_level=level, case_qty=quantity,
                gtin='00850079841581' if level == 'Each' else '10850079841588',
                barcode_type='GTIN_14', length_in='12', width_in='10', height_in='5',
                gross_weight_lbs='26', each_net_weight_g='453.59237',
                label_enabled=level == 'Case', label_template_id='STANDARD_CASE_PACK_4X6',
                default_copies='1', in_packing_list=True, is_active=True, verification_status='VERIFIED'))
    for customer, template in [('KeHE', 'STANDARD_CASE_PACK_4X6'), ('Michaels', 'STANDARD_CASE_PACK_4X6'),
                               ('DecoPac', 'DECOPAC_CASE_4X6'), ('Dutch Bros', 'DUTCH_OTHER_3X3'),
                               ('Fancy Sprinkles', 'STANDARD_CASE_PACK_4X6')]:
        key = customer.upper().replace(' ', '-')
        for original in products[:2]:
            products.append({**original, 'storefront': customer, 'config_id': 'QA-'+key,
                'sku': 'QA-'+key+'-'+original['packaging_level'].upper(), 'label_template_id': template})
    orders = []
    for number, instance, sku, quantity, description in [
        ('70801','QA-A','QA-EACH',650,'Synthetic shipping product'),
        ('70804','QA-B','QA-EACH',50,'Synthetic shipping product'),
        ('70803','QA-C1','QA-EACH',25,'Synthetic shipping product'),
        ('70803','QA-C2','QA-EACH',25,'Synthetic shipping product'),
        ('99126030','QA-INLINE','CMB109-1LB',650,'Candy Mini Bits - Bubblegum (1LB)'),
        ('99126030','QA-INLINE','QA-OTHER-EACH',25,'Synthetic second line')]:
        orders.append({'Sales Order Number':number, 'Ecomdash ID':instance,
            'Invoice Date':'2026-12-16', 'Storefront':'Standard B2B',
            'Standardized Storefront':'Standard B2B', 'Email':'qa@example.test',
            'SKUNumber':sku, 'Quantity Ordered':quantity, 'ProductName':description,
            'Shipping Street1':'100 QA Street', 'Shipping City':'Redlands', 'Shipping State':'CA',
            'Shipping Zip Code':'92373', 'Shipping Country':'US', 'Ship To Name':'QA Warehouse',
            'Billing Customer Name':'QA Buyer', 'Billing Street1':'100 QA Street',
            'Billing City':'Redlands', 'Billing State':'CA', 'Billing Zip Code':'92373',
            'Billing Country':'US'})
    if base_orders:
        with Path(base_orders).open(encoding='utf-8-sig', newline='') as handle:
            baseline = list(csv.DictReader(handle))
        replaced = {row['Sales Order Number'] for row in orders}
        orders = [row for row in baseline if str(row.get('Sales Order Number', '')).strip() not in replaced] + orders
    columns = list(dict.fromkeys(key for row in orders for key in row))
    with (root/'orders.csv').open('w', newline='', encoding='utf8') as handle:
        writer=csv.DictWriter(handle, fieldnames=columns); writer.writeheader(); writer.writerows(orders)
    baseline = read_rows(base_products) if base_products else []
    used_gtins = {str(row.get('gtin') or row.get('GTIN') or '') for row in baseline}
    serial = 9800000000000
    for product in products:
        while True:
            body = str(serial)
            serial += 1
            check = (-sum(int(digit) * (3 if index % 2 == 0 else 1)
                          for index, digit in enumerate(reversed(body)))) % 10
            gtin = body + str(check)
            if gtin not in used_gtins:
                break
        product['gtin'] = gtin
        used_gtins.add(gtin)
    products = [row for row in baseline if str(row.get('sku', '')).casefold() != 'cmb109-1lb'] + products
    (root/'products.json').write_text(json.dumps({'rows':products}), encoding='utf8')
    directory = read_rows(base_directory) if base_directory else []
    if not any(str(row.get('dc', '')).upper() == 'DEFAULT-SHIP-FROM' for row in directory):
        directory.append(dict(id='QA-ORIGIN', dc='DEFAULT-SHIP-FROM', name='QA Supplier',
            storefront='Standard B2B', record_type='SHIP_FROM', address_type='SHIP_FROM',
            address_roles=['SHIP_FROM'], address='QA Supplier\n100 QA Street\nRedlands CA 92373',
            ship_from='QA Supplier\n100 QA Street\nRedlands CA 92373', is_active=True, verification_status='VERIFIED'))
    directory.append(dict(id='QA-DESTINATION', dc='QA-DC', name='QA Warehouse', storefront='Standard B2B',
        record_type='SHIP_TO', address_type='SHIP_TO', address_roles=['SHIP_TO'],
        address='QA Warehouse\n200 QA Street\nRedlands CA 92373',
        delivery_address='QA Warehouse\n200 QA Street\nRedlands CA 92373', is_active=True, verification_status='VERIFIED'))
    (root/'directory.json').write_text(json.dumps({'rows':directory}), encoding='utf8')
    profile = dict(app_env='local', auth_required=False, auth_mode='none',
        allow_local_json_fallback=True, allow_browser_local_cache=False,
        analytics_order_source='file', analytics_local_file=str(root/'orders.csv'),
        workdrive_mode='local_test', workdrive_local_root=str(root/'workdrive'),
        workdrive_transfer_root=str(root/'transfers'))
    for key, filename in [('mpl_product_master','products.json'),('mpl_directory','directory.json'),
                          ('mpl_drafts','drafts.json'),('audit_log','audit.json')]:
        profile[key+'_store']='file'; profile[key+'_file']=str(root/filename)
    (root/'config.json').write_text(json.dumps(dict(active_profile='local',
        allow_environment_overrides=False, profiles={'local':profile}), indent=2), encoding='utf8')
    return root/'config.json'


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--serve', action='store_true', help='Start the isolated local server after generating fixtures')
    parser.add_argument('--port', type=int, default=9005)
    parser.add_argument('--base-orders', type=Path, help='Read-only existing local regression CSV')
    parser.add_argument('--base-products', type=Path, help='Read-only existing catalog JSON')
    parser.add_argument('--base-directory', type=Path, help='Read-only existing directory JSON')
    args = parser.parse_args()
    config = create(args.directory, args.base_orders, args.base_products, args.base_directory)
    print(config, flush=True)
    if args.serve:
        os.environ.update(LABELKIT_CONFIG_FILE=str(config), LABELKIT_PROFILE='local',
            MPL_PRODUCT_MASTER_FILE=str(config.parent/'products.json'),
            MPL_DIRECTORY_FILE=str(config.parent/'directory.json'),
            AUDIT_LOG_FILE=str(config.parent/'audit.json'))
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import uvicorn
        uvicorn.run('server:app', host='0.0.0.0', port=args.port)
