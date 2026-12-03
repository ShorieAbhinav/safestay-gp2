import json
import pytest

from numcheck import numbers_ok
from llm import parse_json_object


@pytest.mark.parametrize("summary,source", [
    ("The nightly rate is $1,234.50.", {"rate": 1234.5}),
    ("The seasonal ratio is .5.", {"ratio": 0.5}),
    ("The difference is -$12.50.", {"difference": -12.5}),
    ("The share is 12.50%.", {"share_pct": 12.5}),
    ("The value is 1.25e2.", {"value": 125}),
    ("There are twenty-five hotels.", {"count": 25}),
    ("There are one hundred twenty-five reported incidents.", {"count": 125}),
    ("The difference is minus one point five.", {"difference": -1.5}),
    ("First place is Four Seasons.", {"rank": 1, "hotel": "Four Seasons"}),
    ("Check in on 2027-03-12.", {"date": "2027-03-12"}),
])
def test_supported_numbers_pass(summary, source):
    assert numbers_ok(summary, json.dumps(source)) == (True, [])


@pytest.mark.parametrize("summary,source,missing", [
    ("The rate is .5.", {"rate": 5}, [0.5]),
    ("The change is -10.", {"change": 10}, [-10]),
    ("There are one hundred hotels.", {"count": 1}, [100]),
    ("There are twenty-five hotels.", {"a": 20, "b": 5}, [25]),
    ("There are 999 reported incidents.", {"count": 99}, [999]),
    ("It is $100.", {"a": True, "b": None}, [100]),
])
def test_unsupported_numbers_fail(summary, source, missing):
    assert numbers_ok(summary, json.dumps(source)) == (False, missing)


def test_csv_commas_are_fields_and_quoted_grouped_values_are_numbers():
    assert numbers_ok("There are 15,120 hotels.", "a,b,c\n15,120,77\n")[0] is False
    assert numbers_ok("There are 120 hotels.", "a,b,c\n15,120,77\n") == (True, [])
    assert numbers_ok("There are 15,120 hotels.", 'name,count\nfixture,"15,120"\n') == (True, [])
    assert numbers_ok("There are 15,120 hotels.", "15,120,77")[0] is False


def test_signs_separators_word_lists_and_explicit_allowed_values():
    assert numbers_ok("There are one and two.", '{"a":1,"b":2}') == (True, [])
    assert numbers_ok("There are 1 and 2.", '{"a":12}') == (False, [1.0, 2.0])
    assert numbers_ok("Top five are shown.", '{"count":30}', allowed=(5,)) == (True, [])
    assert numbers_ok("The summary has no quantities.", "{}") == (True, [])


@pytest.mark.parametrize("bad", [
    '{"a":1,"a":2}', '{"outer":{"a":1,"a":2}}', '{"a":NaN}',
    '{"a":Infinity}', '{"a":-Infinity}', '{"a":1e999}',
    '{"a":[0,1e999]}', '[1,2]', 'null', 'text {"a":1}',
    '{"a":1} trailing', '{"a":1,}', '```python\n{"a":1}\n```',
])
def test_invalid_json_is_rejected(bad):
    with pytest.raises(ValueError):
        parse_json_object(bad)


def test_strict_json_accepts_one_object_and_optional_json_fence():
    assert parse_json_object('```json\n{"a":1.5,"b":null}\n```') == {"a": 1.5, "b": None}
    assert parse_json_object('{"a":1e2}') == {"a": 100.0}
