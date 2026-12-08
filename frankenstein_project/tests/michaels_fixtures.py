"""Synthetic Michaels inputs for native OCR tests."""
import pymupdf as fitz

def xml_fixture(numbers=(1, 2)):
    def segment(name, **values):
        return f'<SegmentRef ID="{name}">' + ''.join(f'<Element Pos="{key[1:]}" Value="{value}"/>' for key, value in values.items()) + '</SegmentRef>'
    def level(value, body):
        return '<HL-LOOP>' + segment('HL', p03=value) + body + '</HL-LOOP>'
    data = '<ASN>' + segment('BSN', p01='00', p02='TEST-SHIPMENT')
    data += level('O', segment('PRF', p01='40000001') + '<N1-LOOP>' + segment('N1', p01='BY', p04='100') + '</N1-LOOP>')
    for number in numbers:
        data += level('P', segment('MAN', p02=f'{number:018d}') + segment('REF', p02=f'1Z999AA1012345678{number}'))
        data += level('I', segment('LIN', p01='VN', p02='TEST-ITEM', p03='CB', p04='123456') + segment('SN1', p02='1') + segment('PID', p05='Test product'))
    return (data + '</ASN>').encode()


def shipping(number):
    with fitz.open() as doc:
        page = doc.new_page(width=288, height=432)
        page.insert_text((20, 60), f'1Z999AA1012345678{number}', fontname='hebo', fontsize=16)
        page.insert_text((20, 100), 'PO 40000001', fontsize=14)
        page.insert_text((20, 130), 'MICHAELS #100', fontsize=14)
        return doc.tobytes()
