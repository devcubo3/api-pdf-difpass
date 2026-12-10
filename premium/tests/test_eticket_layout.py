"""Airline e-tickets share one row of equal-width cards instead of a 1.65:1 pair plus a wide card."""
from pathlib import Path
from app.ai_images import Page,Plan,Section
from app.html_rendering import build_html

BRAND=Path(__file__).resolve().parents[1]/'assets'/'brand'


def plan(titles):
    sections=[Section(title=t,tone='neutral',bullets=[f'Número do bilhete: 127 000000{i}']) for i,t in enumerate(titles)]
    return Plan(title='Documentos',omitted_blocks=[],pages=[Page(title='Seus bilhetes',eyebrow='Sua viagem',
        introduction='',code_id=None,source_block_ids=['p1-b1'],critical_values=[],sections=sections)])


def test_three_eticket_cards_use_equal_columns():
    html=build_html(plan(['Bilhete eletrônico']*3),[],{},BRAND,'full',None,measurement=True,lite=True)
    assert 'summary equal equal-3' in html and 'summary paired' not in html


def test_other_cards_keep_the_paired_layout():
    html=build_html(plan(['Dados do serviço']*2),[],{},BRAND,'full',None,measurement=True,lite=True)
    assert 'summary paired' in html and 'equal-' not in html.split('</style>',1)[1]


def test_flight_card_after_etickets_stays_below_the_row():
    html=build_html(plan(['Bilhete eletrônico']*2+['Dados do voo']),[],{},BRAND,'full',None,measurement=True,lite=True)
    assert 'equal-2' in html.split('</style>',1)[1] and html.split('</style>',1)[1].count('class="wide"')==1
