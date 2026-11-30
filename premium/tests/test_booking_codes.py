"""Decoded references can prove a booking, never an individual ticket holder."""
from copy import deepcopy
from dataclasses import replace
import hashlib
import io
from types import SimpleNamespace
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader
import pytest
from app.document_schema import Understanding,Service,Fact,Evidence,CodeAssociation
from app.document_validation import validate_understanding
from app.booking_codes import repair_booking_code_associations,validation_rebuild_available
from test_html_template import case


def booking_case():
    text='Reservation: ZX000321AB'
    evidence=Evidence(block_id='p1-b1',quote=text)
    source={'pages':[{'page':1,'blocks':[{'text':text,'bbox':[40,90,190,100]}]}],
            'codes':[{'id':'qr','source_page':1,'payloads':['R/ZX000321AB']}]}
    doc=Understanding(services=[Service(id='rental',kind='car_rental',name=None,entity_ids=[],evidence=[evidence])],
        facts=[Fact(id='ref',service_id='rental',entity_id=None,kind='rental_reference',label='Reserva',
            raw_value='ZX000321AB',status='supported',evidence=[evidence])],
        code_associations=[CodeAssociation(code_id='qr',purpose='unknown',service_ids=[],
            holder_entity_ids=[],number_fact_ids=[],evidence=[])])
    return doc,source


def test_booking_reference_is_repaired_once_and_preserves_raw_input():
    doc,source=booking_case();original=deepcopy(source);values=doc.model_dump()
    assert not validate_understanding(doc,source)[0]['evidence_validation_passed']
    changes=repair_booking_code_associations(doc,source)
    assert len(changes)==1 and changes[0]['policy']=='literal_booking_reference_v1'
    assert validate_understanding(doc,source)[0]['evidence_validation_passed']
    association=doc.code_associations[0]
    assert association.purpose=='booking' and association.holder_entity_ids==[]
    assert association.number_fact_ids==['ref'] and association.service_ids==['rental']
    assert repair_booking_code_associations(doc,source)==[]
    assert source==original
    after=doc.model_dump();after['code_associations']=values['code_associations'];assert after==values


@pytest.mark.parametrize('change',['substring','different_page','invalid_quote','short','ticket',
                                  'uncertain','unknown_service','holder_claim','wrong_service',
                                  'other_purpose','two_references','conflicting_decodes','ticket_label'])
def test_ambiguous_or_unproven_associations_are_not_repaired(change):
    doc,source=booking_case();fact=doc.facts[0];a=doc.code_associations[0]
    if change=='substring':source['codes'][0]['payloads']=['R/ZX000321AB99']
    elif change=='different_page':source['codes'][0]['source_page']=2
    elif change=='invalid_quote':fact.evidence[0]=Evidence(block_id='p1-b1',quote='Not printed')
    elif change=='short':
        fact.raw_value='ZX';fact.evidence[0]=Evidence(block_id='p1-b1',quote='Reservation: ZX')
        source['pages'][0]['blocks'][0]['text']='Reservation: ZX';source['codes'][0]['payloads']=['R/ZX']
    elif change=='ticket':doc.services[0].kind='ticket'
    elif change=='uncertain':fact.status='ambiguous'
    elif change=='unknown_service':fact.service_id='absent'
    elif change=='holder_claim':a.holder_entity_ids=['unproven-person']
    elif change=='wrong_service':a.service_ids=['absent']
    elif change=='other_purpose':a.purpose='other'
    elif change=='two_references':
        source['pages'][0]['blocks'].append({'text':'Reservation: XY000654CD','bbox':[40,110,190,120]})
        doc.facts.append(fact.model_copy(update={'id':'second','raw_value':'XY000654CD',
            'evidence':[Evidence(block_id='p1-b2',quote='Reservation: XY000654CD')]}))
        source['codes'][0]['payloads']=['R/ZX000321AB/XY000654CD']
    elif change=='conflicting_decodes':source['codes'][0]['payloads'].append('R/another-reference')
    elif change=='ticket_label':
        source['pages'][0]['blocks'][0]['text']='Ticket number: ZX000321AB'
        fact.evidence[0]=Evidence(block_id='p1-b1',quote='Ticket number: ZX000321AB')
        doc.services[0].evidence=fact.evidence
    before=doc.model_dump()
    assert repair_booking_code_associations(doc,source)==[]
    assert doc.model_dump()==before


def test_shared_booking_can_have_multiple_explicitly_linked_services():
    doc,source=booking_case()
    doc.services.append(doc.services[0].model_copy(update={'id':'return-rental'}))
    doc.facts.append(doc.facts[0].model_copy(update={'id':'second-ref','service_id':'return-rental'}))
    assert repair_booking_code_associations(doc,source)
    assert set(doc.code_associations[0].service_ids)=={'rental','return-rental'}
    assert validate_understanding(doc,source)[0]['evidence_validation_passed']


def test_booking_validation_rechecks_decoded_payload_and_service_scope():
    doc,source=booking_case();repair_booking_code_associations(doc,source)
    source['codes'][0]['payloads']=['R/not-the-printed-reference']
    assert any(i['code']=='CODE_ASSOCIATION_REVIEW' for i in validate_understanding(doc,source)[1])


def test_only_successfully_revalidated_checkpoints_enable_free_manual_rebuild():
    doc,source=booking_case()
    row={'issues_json':[{'code':'CODE_ASSOCIATION_REVIEW','blocking':True}],
         'data_json':{'pipeline_version':'canonical_v1','understanding_snapshot':{'key':'saved'},
             'understanding':doc.model_dump(),'evidence':source['pages'],'codes':source['codes']}}
    before=deepcopy(row)
    assert validation_rebuild_available(row) and row==before
    row['data_json']['codes'][0]['payloads']=['R/unknown']
    assert not validation_rebuild_available(row)


def test_existing_http_retry_rebuilds_a_verified_checkpoint_without_provider_calls(case,monkeypatch):
    from app import ai_images
    from app.extraction import extract_document
    from app.main import create_app
    from app.pipeline import process_next
    from app.storage import Storage
    from test_api import qr_image,QR_PAYLOAD
    from test_canonical import evidence
    settings,_,_,_=case
    settings=replace(settings,pipeline_version='canonical_v1',review_policy='validated_auto',
        require_legacy_pdf_url=True,legacy_pdf_hosts_json='{"a":["files.example.test"]}',
        ai_document_budget_usd=.05,ai_daily_budget_usd=.05)
    original=io.BytesIO();pdf=canvas.Canvas(original,pagesize=(595,842),invariant=True)
    pdf.drawString(40,790,'CAR RENTAL - SYNTHETIC FIXTURE')
    pdf.drawString(40,750,'Reservation: '+QR_PAYLOAD)
    pdf.drawImage(ImageReader(qr_image()),420,680,width=100,height=100)
    pdf.showPage();pdf.save();original=original.getvalue()
    source=settings.data_dir.parent/'historical-rental.pdf';source.write_bytes(original)
    extracted=extract_document(source,settings.data_dir/'fixture-codes',generic=True)
    ref=evidence(extracted,'Reservation:')
    document=Understanding(services=[Service(id='rental',kind='car_rental',name=None,
        entity_ids=[],evidence=[ref])],facts=[Fact(id='ref',service_id='rental',entity_id=None,
        kind='rental_reference',label='Reserva',raw_value=QR_PAYLOAD,status='supported',evidence=[ref])],
        code_associations=[CodeAssociation(code_id=c['id'],purpose='unknown',service_ids=[],
            holder_entity_ids=[],number_fact_ids=[],evidence=[]) for c in extracted['codes']])
    def forbidden(**kwargs):raise AssertionError('A cache-only manual rebuild cannot call a provider')
    monkeypatch.setattr(ai_images,'OpenAI',lambda **kwargs:SimpleNamespace(responses=SimpleNamespace(create=forbidden)))
    auth={'Authorization':'Bearer reviewer'}
    with TestClient(create_app(settings)) as client:
        upload=client.post('/v2/documents',headers={**auth,'Idempotency-Key':'historical-rental'},
            data={'legacy_pdf_url':'https://files.example.test/safety.pdf'},
            files={'input_pdf':('rental.pdf',original,'application/pdf')})
        assert upload.status_code==202
        identifier=upload.json()['document_id'];route='/v2/documents/'+identifier;db=client.app.state.db
        raw=document.model_dump_json().encode();snapshot_path=Storage(settings.data_dir).revision_dir(identifier,1)/'saved.json'
        snapshot_path.write_bytes(raw)
        snapshot={'path':str(snapshot_path),'sha256':hashlib.sha256(raw).hexdigest(),
            'source_sha256':hashlib.sha256(original).hexdigest(),'key':'historical-fixture','schema_version':'canonical_v1'}
        row=db.get(identifier,'a')
        row=db.update_document(identifier,'a',row['etag'],status='needs_review',
            issues_json=[{'code':'CODE_ASSOCIATION_REVIEW','blocking':True,'message':'Historical unknown booking'}],
            data_json={**row['data_json'],'understanding_snapshot':snapshot,'understanding':document.model_dump(),
                'evidence':extracted['pages'],'codes':extracted['codes']})
        old=client.get(route+'/review',headers=auth).json()
        retry=client.post(route+'/reprocess',headers={**auth,'If-Match':old['etag']},json={'reason':'Explicit staff recovery'})
        assert retry.status_code==202 and retry.json()['revision']==2
        assert db.get(identifier,'a')['data_json']['ai_plan_cache_only']
        assert process_next(settings)
        new=client.get(route+'/review',headers=auth).json()
        assert new['status']=='ready',new['issues']
        assert new['checks']['codes_valid'] and new['checks']['validations_passed']
        assert new['checks']['ai_usage']==[] and new['checks']['ai_cache_hits']==['plan']
        assert snapshot_path.read_bytes()==raw
        assert any(e['details'].get('reused_understanding') for e in new['events'])
        assert client.get(route+'/pdf',headers=auth).status_code==200
    row['issues_json']=[{'code':'OPENAI_SERVICE_UNAVAILABLE','blocking':True}]
    assert not validation_rebuild_available(row)
