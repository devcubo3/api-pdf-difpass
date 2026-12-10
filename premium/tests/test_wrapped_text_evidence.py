"""A phrase wrapped across adjacent cell blocks is grounded; looser joins stay blocked."""
import pytest
from app.document_schema import Understanding,Service,Fact,Evidence
from app.document_validation import validate_understanding


def flight_case():
    blocks=[{'text':'Voo','bbox':[40,200,80,210]},
        {'text':'07/03\n/2027\n00:05/06:40\nCom bagagem','bbox':[314,232,481,251]},
        {'text':'despachada\n21J','bbox':[435,237,529,251]},
        {'text':'Outra linha','bbox':[40,262,120,272]}]
    source={'pages':[{'page':1,'blocks':blocks}],'codes':[]}
    doc=Understanding(services=[Service(id='f1',kind='flight',name=None,entity_ids=[],
        evidence=[Evidence(block_id='p1-b1',quote='Voo')])],facts=[
        Fact(id='bag',service_id='f1',entity_id=None,kind='baggage',label='Bagagem',
            raw_value='Com bagagem despachada',status='supported',
            evidence=[Evidence(block_id='p1-b2',quote=blocks[1]['text']),
                      Evidence(block_id='p1-b3',quote=blocks[2]['text'])])])
    return doc,source


def bag_issues(doc,source):
    return [i for i in validate_understanding(doc,source)[1] if i.get('field')=='facts.bag']


def test_baggage_wrapped_between_adjacent_blocks_is_valid():
    doc,source=flight_case()
    assert bag_issues(doc,source)==[]
    doc.facts[0].raw_value='Com bagagem\ndespachada'  # Line break inside the value.
    assert bag_issues(doc,source)==[]
    doc.facts[0].evidence.reverse()
    assert bag_issues(doc,source)==[]


@pytest.mark.parametrize('change',['invented','kind','non_adjacent','far','page','first_not_end',
                                   'second_not_start','single_block','amount'])
def test_unproven_wrapped_values_remain_blocked(change):
    doc,source=flight_case();fact=doc.facts[0];blocks=source['pages'][0]['blocks']
    if change=='invented':fact.raw_value='Com bagagem despachada 23kg'
    elif change=='kind':fact.kind='holder_name'
    elif change=='non_adjacent':
        fact.evidence[1]=Evidence(block_id='p1-b4',quote=blocks[3]['text'])
        fact.raw_value='Com bagagem Outra linha'
    elif change=='far':blocks[2]['bbox']=[435,400,529,414]
    elif change=='page':
        source['pages'].append({'page':2,'blocks':[blocks[2]]});fact.evidence[1].block_id='p2-b1'
    elif change=='first_not_end':blocks[1]['text']+=' extra';fact.evidence[0].quote='Com bagagem'
    elif change=='second_not_start':blocks[2]['text']='21J despachada';fact.evidence[1].quote='despachada'
    elif change=='single_block':
        fact.evidence=fact.evidence[:1];fact.raw_value='Com bagagem despachada'
    elif change=='amount':
        fact.kind='amount';fact.raw_value='Com bagagem despachada'
    assert bag_issues(doc,source)
