import sys
import pathlib
sys.path.append(str(pathlib.Path(__file__).resolve().parents[1]))
import json
import pytest
from pathlib import Path
import build_letter_db

SPECS = Path("specs/letter-db-schema.json")

@pytest.fixture
def schema():
    return json.load(open(SPECS, encoding="utf-8"))

def test_schema_load(schema):
    assert "properties" in schema

def test_dedup_list():
    lst = [{"a":1},{"a":1},{"a":2}]
    out = build_letter_db.dedup_list(lst)
    assert len(out) == 2

def test_merge_partial():
    merged = {}
    part = {"motivations":["x"], "valeurs":["y"]}
    build_letter_db.merge_partial(merged, part)
    assert merged["motivations"] == ["x"]
    assert merged["valeurs"] == ["y"]
