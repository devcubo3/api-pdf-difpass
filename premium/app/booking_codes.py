"""Associate decoded booking references with already supported source facts.

No network, model call, payload rewriting or holder inference. Individual ticket
codes and ambiguous matches retain their existing review requirements.
"""
from .document_schema import CodeAssociation
from .document_validation import (BOOKING_REFERENCE_KINDS, contains, literal,
                                  reference_is_labelled, source_blocks, validate_understanding)


def repair_booking_code_associations(document, extracted):
    blocks = source_blocks(extracted)
    _, issues = validate_understanding(document, extracted)
    invalid = {item.get('field') for item in issues if item.get('blocking')}
    services = {s.id: s for s in document.services}
    associations = {a.code_id: a for a in document.code_associations}
    if len(associations) != len(document.code_associations):
        return []
    repairs = []
    for code in extracted.get('codes', []):
        existing = associations.get(code['id'])
        if existing and (existing.purpose != 'unknown' or existing.holder_entity_ids):
            continue
        payloads = code.get('payloads') or []
        if not payloads or any(not isinstance(p, str) or not p.strip() for p in payloads):
            continue
        candidates = []
        for fact in document.facts:
            service = services.get(fact.service_id)
            if (fact.kind not in BOOKING_REFERENCE_KINDS or fact.status != 'supported'
                    or len(literal(fact.raw_value)) < 6 or not service or service.kind == 'ticket'
                    or f'facts.{fact.id}' in invalid or f'services.{service.id}' in invalid
                    or not reference_is_labelled(fact,blocks)
                    or not fact.evidence
                    or not all(e.block_id in blocks and blocks[e.block_id]['page'] == code['source_page']
                               for e in fact.evidence)
                    or not all(contains(fact.raw_value, payload) for payload in payloads)):
                continue
            candidates.append(fact)
        if not candidates or len({literal(f.raw_value).casefold() for f in candidates}) != 1:
            continue
        service_ids = list(dict.fromkeys(f.service_id for f in candidates))
        fact_ids = [f.id for f in candidates]
        if existing and (not set(existing.service_ids) <= set(service_ids)
                         or not set(existing.number_fact_ids) <= set(fact_ids)):
            continue
        evidence = []
        seen = set()
        for fact in candidates:
            for entry in fact.evidence:
                if (entry.block_id, entry.quote) not in seen:
                    evidence.append(entry.model_copy(deep=True))
                    seen.add((entry.block_id, entry.quote))
        replacement = CodeAssociation(code_id=code['id'], purpose='booking', service_ids=service_ids,
            holder_entity_ids=[], number_fact_ids=fact_ids, evidence=evidence)
        if existing:
            document.code_associations[document.code_associations.index(existing)] = replacement
        else:
            document.code_associations.append(replacement)
        repairs.append({'code_id': code['id'], 'number_fact_ids': fact_ids,
            'service_ids': service_ids, 'policy': 'literal_booking_reference_v1'})
    return repairs


def validation_rebuild_available(row):
    """Choose cache-only recovery only when the new checks prove it sufficient."""
    data=row['data_json']
    if data.get('pipeline_version')!='canonical_v1' or not data.get('understanding_snapshot'):
        return False
    blocking=[i for i in row['issues_json'] if i.get('blocking')]
    if not blocking or any(i.get('code') not in {'FACT_EVIDENCE_REVIEW','CODE_ASSOCIATION_REVIEW'} for i in blocking):
        return False
    from .document_schema import Understanding
    from .entity_evidence import repair_public_entity_evidence
    try:
        document=Understanding.model_validate(data['understanding'])
        extracted={'pages':data['evidence'],'codes':data['codes']}
        repair_public_entity_evidence(document,extracted)
        repair_booking_code_associations(document,extracted)
        return validate_understanding(document,extracted)[0]['evidence_validation_passed']
    except (ValueError,KeyError,TypeError):
        return False
