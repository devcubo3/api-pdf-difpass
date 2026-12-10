"""Trial layouts skip size-neutral heavy assets; only the final measurement carries them."""
import time
from app.ai_images import Page,Plan,Section
from app import pagination
from app.pagination import compact_measured,paginate_measured
from app.html_rendering import LITE_HERO


def long_pages(count=4):
    return [Page(title='Condições',eyebrow='Sua viagem',introduction='',code_id=None,
        source_block_ids=[f'p1-b{i}'],critical_values=[f'REF-{i}{j}' for j in range(3)],
        sections=[Section(title='Regras',tone='attention',bullets=[f'REF-{i}{j} condição integral' for j in range(3)])])
        for i in range(count)]


def lite_measure(log):
    def measure(plan,lite=False):
        log.append(lite)
        return [{'passed':sum(len(s.bullets) for s in p.sections)<=5} for p in plan.pages],'markup'
    measure.supports_lite=True
    return measure


def test_exploration_is_lite_and_the_final_measurement_is_full():
    log=[];plan=Plan(title='Sua viagem',pages=long_pages(),omitted_blocks=[])
    result,layout,_=paginate_measured(plan,lite_measure(log),40)
    assert log[-1] is False          # What gets printed was measured with the real assets.
    assert log.count(True)>=1 and log.count(False)==1
    assert all(p['passed'] for p in layout)


def test_engines_without_lite_support_keep_the_original_call():
    calls=[]
    def measure(plan):
        calls.append(1)
        return [{'passed':sum(len(s.bullets) for s in p.sections)<=5} for p in plan.pages],'markup'
    result,layout,_=compact_measured(Plan(title='Sua viagem',pages=long_pages(),omitted_blocks=[]),measure)
    assert calls and all(p['passed'] for p in layout)


def test_lite_and_original_modes_choose_the_same_layout():
    plan=Plan(title='Sua viagem',pages=long_pages(6),omitted_blocks=[])
    full=lambda p:([{'passed':sum(len(s.bullets) for s in x.sections)<=5} for x in p.pages],'markup')
    a=paginate_measured(plan.model_copy(deep=True),full,40)[0]
    b=paginate_measured(plan.model_copy(deep=True),lite_measure([]),40)[0]
    assert a.model_dump()==b.model_dump()


def test_compaction_stops_at_its_time_budget_but_keeps_a_valid_layout(monkeypatch):
    monkeypatch.setattr(pagination,'COMPACT_BUDGET_SECONDS',0)
    log=[];plan=Plan(title='Sua viagem',pages=long_pages(6),omitted_blocks=[])
    result,layout,_=compact_measured(plan,lite_measure(log))
    assert all(p['passed'] for p in layout) and log==[False]  # Only the final check ran.
    assert len(result.pages)==6


def test_trial_markup_drops_heavy_brand_and_photo_assets(tmp_path):
    from app.html_rendering import build_html
    from pathlib import Path
    from PIL import Image
    import hashlib
    photo=tmp_path/'p.jpg';Image.new('RGB',(900,500),'blue').save(photo)
    asset={'path':str(photo),'sha256':hashlib.sha256(photo.read_bytes()).hexdigest(),'credit':'x',
           'source_page_url':'https://x.example','authority':'destination_stock'}
    brand=Path(__file__).resolve().parents[1]/'assets'/'brand'
    plan=Plan(title='Viagem',pages=long_pages(3),omitted_blocks=[])
    full=build_html(plan,[],{},brand,'full',asset,measurement=True)
    lite=build_html(plan,[],{},brand,'full',asset,measurement=True,lite=True)
    assert len(lite)*10<len(full) and LITE_HERO in lite
    assert lite.count('class="scene"')==full.count('class="scene"')  # Same boxes, only lighter pixels.
