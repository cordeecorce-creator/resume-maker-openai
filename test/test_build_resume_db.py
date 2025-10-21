import sys
import pathlib
sys.path.append(str(pathlib.Path(__file__).resolve().parents[1]))
import json
import pytest
from pathlib import Path
import build_resume_db

SPECS = Path("specs/resume-db-schema.json")

@pytest.fixture
def schema():
    return json.load(open(SPECS, encoding="utf-8"))

def test_schema_load(schema):
    assert "properties" in schema

def test_chunking():
    text = "line\n" * 2000
    chunks = build_resume_db.chunk_text(text, max_chars=500)
    assert isinstance(chunks, list)
    assert all(isinstance(c, str) for c in chunks)
    assert sum(len(c) for c in chunks) >= len(text)

def test_dedup_list():
    lst = ["a","b","a"]
    out = build_resume_db.dedup_list(lst)
    assert out == ["a","b"]

def build_minimal(schema):
    """Recursively build minimal valid data for a schema."""
    t = schema.get("type")
    if t == "object":
        out = {}
        for k, subschema in schema.get("properties", {}).items():
            if k in schema.get("required", []):
                out[k] = build_minimal(subschema)
        return out
    elif t == "array":
        # arrays can be empty
        return []
    elif t == "string":
        return ""
    elif t == "number":
        return 0
    elif t == "boolean":
        return False
    else:
        return None

def test_validate_schema(schema):
    minimal = build_minimal(schema)
    build_resume_db.validate_schema(minimal, schema)  # should not raise
