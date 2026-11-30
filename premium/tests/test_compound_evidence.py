"""Address joins must respect the geometry and every literal source line."""
from copy import deepcopy
import pytest
from app.document_schema import Understanding,Service,Fact,Evidence
from app.document_validation import validate_understanding


def address_case():
    blocks=[{'text':'Pickup address','bbox':[40,80,140,90]},
        {'text':'Address','bbox':[40,100,100,110]},
        {'text':'Address','bbox':[320,100,380,110]},
        {'text':'42 Sample Street','bbox':[40,113,180,123]},
        {'text':'84 Other Street','bbox':[320,113,450,123]},
        {'text':'Test City, ZZ 00000','bbox':[40,126,190,136]},
        {'text':'Other City, ZZ 11111','bbox':[320,126,480,136]}]
    source={'pages':[{'page':1,'blocks':blocks}],'codes':[]}
    evidence=[Evidence(block_id=f'p1-b{i}',quote=blocks[i-1]['text']) for i in (2,4,6)]
    doc=Understanding(services=[Service(id='rental',kind='car_rental',name=None,entity_ids=[],
        evidence=[Evidence(block_id='p1-b1',quote=blocks[0]['text'])])],facts=[
        Fact(id='address',service_id='rental',entity_id=None,kind='address',label='Endereço de retirada',
            raw_value='42 Sample Street\nTest City, ZZ 00000',status='supported',evidence=evidence),
        Fact(id='pickup',service_id='rental',entity_id=None,kind='pickup',label='Retirada',
            raw_value='Pickup address',status='supported',evidence=[Evidence(block_id='p1-b1',quote=blocks[0]['text'])])])
    return doc,source


def address_issues(doc,source):
    return [i for i in validate_understanding(doc,source)[1] if i.get('field')=='facts.address']


def test_interleaved_two_column_addresses_are_valid_without_changing_values():
    doc,source=address_case();before=deepcopy(source);values=doc.model_dump()
    assert address_issues(doc,source)==[]
    assert source==before and doc.model_dump()==values
    doc.facts[0].evidence=doc.facts[0].evidence[1:]
    assert address_issues(doc,source)==[]
    doc.facts[0].evidence.reverse()  # Geometric source order, not JSON order.
    assert address_issues(doc,source)==[]


@pytest.mark.parametrize('change',['column','page','invented','reversed','quote','missing_line',
                                  'gap','no_geometry','invalid_geometry','person','amount','partial_line'])
def test_unproven_compound_values_remain_blocked(change):
    doc,source=address_case();fact=doc.facts[0];blocks=source['pages'][0]['blocks']
    if change=='column':
        fact.evidence[-1]=Evidence(block_id='p1-b7',quote=blocks[6]['text'])
        fact.raw_value='42 Sample Street\nOther City, ZZ 11111'
    elif change=='page':
        source['pages'].append({'page':2,'blocks':[blocks[5]]})
        fact.evidence[-1].block_id='p2-b1'
    elif change=='invented':fact.raw_value+=' - 123'
    elif change=='reversed':fact.raw_value='Test City, ZZ 00000\n42 Sample Street'
    elif change=='quote':fact.evidence[-1].quote='Invented City'
    elif change=='missing_line':blocks.append({'text':'Do not use this location','bbox':[40,123,170,126]})
    elif change=='gap':blocks[5]['bbox']=[40,226,190,236]
    elif change=='no_geometry':blocks[5].pop('bbox')
    elif change=='invalid_geometry':blocks[5]['bbox'][0]=float('nan')
    elif change=='person':fact.kind='holder_name'
    elif change=='amount':fact.kind='amount'
    elif change=='partial_line':blocks[5]['text']+=' - CLOSED'
    assert address_issues(doc,source)
