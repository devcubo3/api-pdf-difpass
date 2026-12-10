"""A cover-page voucher QR proves only the one labelled booking reference printed on its page."""
import pytest
from app.document_schema import Understanding,Service,Fact,Entity,Evidence,CodeAssociation
from app.document_validation import validate_understanding

URL='https://agency.example/voucher/voucher.aspx?idRes=10092295&securityKey=ABC-123'


def cover_case():
    blocks=[{'text':'Booking ZQY4L4','bbox':[40,40,190,52]},
            {'text':'Holder Name: NATALIA ALCAZAR','bbox':[40,90,250,102]}]
    source={'pages':[{'page':1,'blocks':blocks},{'page':2,'blocks':[{'text':'Booking OTHER99','bbox':[40,40,190,52]}]}],
            'codes':[{'id':'qr','source_page':1,'payloads':[URL]}]}
    ref=[Evidence(block_id='p1-b1',quote='Booking ZQY4L4')]
    who=[Evidence(block_id='p1-b2',quote='Holder Name: NATALIA ALCAZAR')]
    doc=Understanding(
        entities=[Entity(id='person-n',role='person',name='NATALIA ALCAZAR',locality=None,evidence=who)],
        services=[Service(id='t1',kind='ticket',name=None,entity_ids=[],evidence=ref),
                  Service(id='t2',kind='ticket',name=None,entity_ids=[],evidence=ref)],
        facts=[Fact(id='ref',service_id=None,entity_id=None,kind='booking_reference',label='Código da reserva',
                    raw_value='ZQY4L4',status='supported',evidence=ref)],
        code_associations=[CodeAssociation(code_id='qr',purpose='booking',service_ids=['t1','t2'],
            holder_entity_ids=['person-n'],number_fact_ids=['ref'],evidence=ref+who)])
    return doc,source


def code_issues(doc,source):
    return [i for i in validate_understanding(doc,source)[1] if i.get('field')=='codes.qr' or 'qr' in str(i.get('field'))]


def test_voucher_qr_is_accepted_for_the_single_labelled_booking_reference_on_its_page():
    doc,source=cover_case()
    assert code_issues(doc,source)==[]
    doc.code_associations[0].holder_entity_ids=[]
    assert code_issues(doc,source)==[]


@pytest.mark.parametrize('change',['http','relative','two_payloads','whitespace','other_page','other_reference_same_page',
                                   'wrong_kind','unlabelled','short','uncertain','ticket_purpose','unknown_service',
                                   'service_outside','ungrounded_holder','two_numbers'])
def test_unproven_voucher_codes_remain_blocked(change):
    doc,source=cover_case();fact=doc.facts[0];a=doc.code_associations[0];blocks=source['pages'][0]['blocks']
    if change=='http':source['codes'][0]['payloads']=['http://agency.example/v?id=1']
    elif change=='relative':source['codes'][0]['payloads']=['/voucher?id=1']
    elif change=='two_payloads':source['codes'][0]['payloads']=[URL,URL+'2']
    elif change=='whitespace':source['codes'][0]['payloads']=['https://agency.example/a b']
    elif change=='other_page':source['codes'][0]['source_page']=2
    elif change=='other_reference_same_page':
        blocks.append({'text':'Booking XY000654CD','bbox':[40,120,190,132]})
        doc.facts.append(fact.model_copy(update={'id':'second','raw_value':'XY000654CD',
            'evidence':[Evidence(block_id='p1-b3',quote='Booking XY000654CD')]}))
    elif change=='wrong_kind':fact.kind='ticket_number'
    elif change=='unlabelled':
        blocks[0]['text']='ZQY4L4';fact.evidence[0]=Evidence(block_id='p1-b1',quote='ZQY4L4')
    elif change=='short':
        fact.raw_value='ZQY';blocks[0]['text']='Booking ZQY';fact.evidence[0]=Evidence(block_id='p1-b1',quote='Booking ZQY')
    elif change=='uncertain':fact.status='ambiguous'
    elif change=='ticket_purpose':a.purpose='ticket'
    elif change=='unknown_service':a.service_ids=['t1','absent']
    elif change=='service_outside':fact.service_id='t3'
    elif change=='ungrounded_holder':doc.entities[0].name='SOMEONE ELSE'
    elif change=='two_numbers':
        doc.facts.append(fact.model_copy(update={'id':'dup'}));a.number_fact_ids=['ref','dup']
    assert code_issues(doc,source)
