"""UI behaviour with explicitly synthetic fixtures, never live transcript evidence."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import config
import facts
import places


@pytest.fixture
def synthetic_hotels():
    received = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
    rows = []
    for key, name, price, lon in (
        ('test-a', 'Synthetic quoted hotel', 100.0, -87.63),
        ('test-b', 'Synthetic unavailable hotel', None, -87.631),
        ('test-c', 'Synthetic expensive hotel', 350.0, -87.632),
    ):
        row = {'hotel_key':key, 'hotel':name, 'lat':41.88, 'lon':lon, 'neighbourhood':'LOOP',
               'cheapest_nightly':price, 'cheapest_site':'Synthetic site' if price else None,
               'total_stay':price * 2 if price else None, 'retrieved_at':received, 'from_cache':True,
               'check_in':'2027-07-12', 'check_out':'2027-07-14', 'nights':2, 'guests':2,
               'rooms':1, 'currency':'USD', 'age_seconds':10800, 'stale':False,
               'prices_by_site':[{'site':'Synthetic site','nightly_price':price}] if price else [],
               'price_status':'available' if price else 'no_rates', 'source':'synthetic test fixture'}
        rows.append(row)
    return {'hotels':rows, 'query':{'check_in':'2027-07-12','check_out':'2027-07-14','nights':2,
                'guests':2,'rooms':1,'month':7,'max_price_per_night':150,'excluded_top5':['AUSTIN']},
            'sources':[], 'warnings':['Synthetic fixture for UI tests, not a live quotation.'],
            'cheapest':rows[0], 'cheapest_outside_top5':rows[0]}


@pytest.fixture
def synthetic_map(monkeypatch, synthetic_hotels):
    st.cache_data.clear()
    calls = {'attractions':0}
    def get_attractions(service, force_refresh=False):
        calls['attractions'] += 1
        service.sources = []
        service.warnings = []
        return [{'osm_id':'node/test-only','osm_objects':['node/test-only'],
                 'attraction':'Synthetic test museum','category':'museum','lat':41.881,'lon':-87.63,
                 'neighbourhood':'LOOP','has_wikipedia_or_wikidata':True,
                 'retrieved_at':'2026-12-02T10:00:00+00:00','from_cache':True}]
    monkeypatch.setattr(places.PlacesService, 'attractions', get_attractions)
    monkeypatch.setattr(facts, 'load_saved_hotels', lambda month=None: deepcopy(synthetic_hotels) if month in (None, 7) else None)
    yield calls
    st.cache_data.clear()


def app_at(page):
    app = AppTest.from_file(str(config.ROOT / 'app.py'), default_timeout=30).run()
    app.toggle[0].set_value(True)
    app.radio[0].set_value(page).run()
    assert not app.exception
    return app


def test_map_colours_budget_and_no_repeat_loads(synthetic_map):
    app = app_at('Map & places')
    app.number_input[0].set_value(150.0).run()
    assert not app.exception
    chart = json.loads(app.get('deck_gl_json_chart')[0].proto.json)
    points = chart['layers'][0]['data']
    assert len(points) == 2  # One eligible quoted hotel and one attraction.
    assert len({tuple(point['color']) for point in points}) == 2
    captions = ' '.join(item.value for item in app.caption)
    assert 'OpenStreetMap contributors' in captions
    assert '2027-07-12' in captions
    assert synthetic_map['attractions'] == 1
    app.number_input[0].set_value(50.0).run()
    chart = json.loads(app.get('deck_gl_json_chart')[0].proto.json)
    assert len(chart['layers'][0]['data']) == 1
    assert synthetic_map['attractions'] == 1
    assert any('No qualifying records' in item.value for item in app.info)


def test_map_unknown_month_quote_context_does_not_reuse_july_prices(synthetic_map):
    app = app_at('Map & places')
    app.selectbox[0].set_value(3).run()
    assert not app.exception
    assert any('No dated hotel search' in item.value for item in app.info)
    chart = json.loads(app.get('deck_gl_json_chart')[0].proto.json)
    assert len(chart['layers'][0]['data']) == 1
    assert synthetic_map['attractions'] == 1


def test_hotels_page_keeps_unknown_quote_blank_and_shows_cache_evidence(synthetic_map):
    app = app_at('Hotels')
    button = next(item for item in app.button if item.label == 'Open saved July example')
    button.click().run()
    assert not app.exception
    tables = [element.value for element in app.dataframe]
    quote_table = next(frame for frame in tables if 'hotel_key' in frame and 'selected_hotel_key' not in frame)
    unknown = quote_table[quote_table.hotel_key == 'test-b'].iloc[0]
    assert pd.isna(unknown.cheapest_nightly)
    assert pd.isna(unknown.total_stay)
    nearby = next(frame for frame in tables if 'selected_hotel_key' in frame)
    assert set(nearby.hotel_key) == {'test-b', 'test-c'}
    assert 'test-a' not in nearby.hotel_key.tolist()
    assert pd.isna(nearby[nearby.hotel_key == 'test-b'].iloc[0].cheapest_nightly)
    captions = ' '.join(item.value for item in app.caption)
    assert 'cached' in captions and 'Retrieved ' in captions and 'hours' in captions


def test_saved_scenario_selection_matches_requested_month(tmp_path, monkeypatch, synthetic_hotels):
    root_table = tmp_path / 'outputs' / 't4_hotels.csv'
    scenarios = tmp_path / 'outputs' / 'scenarios'
    monkeypatch.setattr(config, 'T4_HOTELS_FILE', root_table)
    monkeypatch.setattr(config, 'SCENARIO_DIR', scenarios)
    for month, destination in ((3, root_table.parent), (7, scenarios / 'july')):
        destination.mkdir(parents=True)
        rows = deepcopy(synthetic_hotels['hotels'])
        for row in rows:
            row['prices_by_site'] = json.dumps(row['prices_by_site'])
            row['check_in'] = f'2027-{month:02d}-12'
        pd.DataFrame(rows).to_csv(destination / 't4_hotels.csv', index=False)
        query = dict(synthetic_hotels['query'], month=month, check_in=f'2027-{month:02d}-12')
        (destination / config.T4_PROVENANCE_NAME).write_text(json.dumps({'query':query,'sources':[],'warnings':[]}))
    assert facts.load_saved_hotels(3)['query']['check_in'] == '2027-03-12'
    assert facts.load_saved_hotels(7)['query']['check_in'] == '2027-07-12'
    assert facts.load_saved_hotels(12) is None
