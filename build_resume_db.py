#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
build-resume-db.py
- Reads all files in ingest/
- Extracts raw text (txt, md, pdf, docx)
- Uses OpenAI LLM to convert to structured resume JSON
- Validates against specs/resume-db-schema.json (Draft 2020-12)
- Saves to data/resume-db.json
"""

import os, json, glob
from pathlib import Path
from typing import Any, Dict, List
from dotenv import load_dotenv
from openai import OpenAI
from jsonschema import Draft202012Validator, ValidationError
from rich.console import Console
from rich.panel import Panel

console = Console()

# Paths
BASE = Path(__file__).resolve().parent
DATA_DIR = BASE / "data"
INGEST_DIR = BASE / "ingest"
SPECS_DIR = BASE / "specs"
OUTPUT_FILE = DATA_DIR / "resume-db.json"
SCHEMA_FILE = SPECS_DIR / "resume-db-schema.json"

# OpenAI
load_dotenv()
api_key = os.getenv("OPENAI_API_KEY")
if not api_key:
    raise RuntimeError("Missing OPENAI_API_KEY")
client = OpenAI(api_key=api_key)

# ---------- File extractors ----------
def extract_txt(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")

def extract_pdf(path: Path) -> str:
    try:
        import pdfplumber
    except ImportError:
        console.print("[red]pdfplumber not installed[/red]")
        return ""
    out = []
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            out.append(page.extract_text() or "")
    return "\n".join(out)

def extract_docx(path: Path) -> str:
    try:
        import docx
    except ImportError:
        console.print("[red]python-docx not installed[/red]")
        return ""
    doc = docx.Document(str(path))
    return "\n".join(p.text for p in doc.paragraphs)

def ingest_corpus() -> str:
    files = sorted(Path(INGEST_DIR).glob("*"))
    texts = []
    for f in files:
        ext = f.suffix.lower()
        if ext in (".txt", ".md"):
            texts.append(extract_txt(f))
        elif ext == ".pdf":
            texts.append(extract_pdf(f))
        elif ext == ".docx":
            texts.append(extract_docx(f))
    return "\n\n".join([t for t in texts if t.strip()])

# ---------- Chunking ----------
def chunk_text(text: str, max_chars: int = 12000) -> List[str]:
    parts, buf, length = [], [], 0
    for line in text.splitlines(keepends=True):
        if length + len(line) > max_chars and buf:
            parts.append("".join(buf)); buf, length = [], 0
        buf.append(line); length += len(line)
    if buf: parts.append("".join(buf))
    return parts

# ---------- Schema helpers ----------
def load_schema() -> Dict[str, Any]:
    with open(SCHEMA_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def validate_schema(data: Dict[str, Any], schema: Dict[str, Any]):
    validator = Draft202012Validator(schema)
    errs = list(validator.iter_errors(data))
    if errs:
        msgs = [f"{'.'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in errs]
        raise ValidationError("\n".join(msgs))

# ---------- Utilities ----------
def dedup_list(lst: List[Any]) -> List[Any]:
    """
    Deduplicate a list of primitives or dicts, preserving order.
    Dicts are deduped by a stable JSON string key.
    """
    if not lst: return lst
    # If all primitives (hashable), fast path
    if all(not isinstance(x, (dict, list)) for x in lst):
        seen = set(); out = []
        for x in lst:
            if x not in seen:
                seen.add(x); out.append(x)
        return out
    # Generic path (dicts/lists): stringify with sorted keys
    seen = set(); out = []
    for x in lst:
        try:
            key = json.dumps(x, ensure_ascii=False, sort_keys=True)
        except TypeError:
            # Fallback for anything not JSON-serializable
            key = str(x)
        if key not in seen:
            seen.add(key); out.append(x)
    return out

def merge_partial(merged: Dict[str, Any], part: Dict[str, Any]) -> None:
    for k, v in part.items():
        if isinstance(v, list):
            merged.setdefault(k, [])
            merged[k].extend(v)
        elif isinstance(v, dict):
            merged.setdefault(k, {})
            # shallow update is fine: schema keys are disjoint (top-level)
            for sk, sv in v.items():
                if isinstance(sv, list):
                    merged[k].setdefault(sk, [])
                    merged[k][sk].extend(sv)
                elif isinstance(sv, dict):
                    merged[k].setdefault(sk, {})
                    merged[k][sk].update(sv)
                else:
                    merged[k][sk] = sv
        else:
            merged[k] = v

# ---------- LLM extraction ----------
def llm_extract(corpus: str, schema: Dict[str, Any]) -> Dict[str, Any]:
    chunks = chunk_text(corpus)
    partials = []

    for i, chunk in enumerate(chunks, 1):
        console.print(f"[blue]Processing chunk {i}/{len(chunks)} ({len(chunk)} chars)[/blue]")
        sys = (
            "Tu es un assistant qui extrait un CV en JSON. "
            "Tu dois respecter STRICTEMENT le schéma fourni. "
            "Toutes les valeurs doivent être des chaînes de caractères ou des listes—jamais nulles. "
            "Si une information est manquante ou inconnue, mets une chaîne vide \"\" au lieu de null. "
            "Retourne uniquement du JSON valide qui respecte ce schéma."
        )
        usr = f"Texte:\n{chunk}\n\nSchéma:\n{json.dumps(schema, ensure_ascii=False)}"

        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": sys},
                      {"role": "user", "content": usr}],
            temperature=0
        )
        data = json.loads(resp.choices[0].message.content)
        validate_schema(data, schema)
        partials.append(data)

    # Merge all partials safely
    merged: Dict[str, Any] = {}
    for part in partials:
        merge_partial(merged, part)

    # Deduplicate lists at all first-level keys
    for k, v in list(merged.items()):
        if isinstance(v, list):
            merged[k] = dedup_list(v)
        elif isinstance(v, dict):
            # also dedup any immediate child lists (e.g., compétences.*)
            for sk, sv in list(v.items()):
                if isinstance(sv, list):
                    merged[k][sk] = dedup_list(sv)

    validate_schema(merged, schema)
    return merged

# ---------- Main ----------
def main():
    schema = load_schema()
    corpus = ingest_corpus()
    if not corpus.strip():
        raise SystemExit("No files in ingest/")

    console.print(Panel(f"Ingested {len(glob.glob(str(INGEST_DIR/'*')))} files", style="cyan"))
    db = llm_extract(corpus, schema)

    DATA_DIR.mkdir(exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)

    console.print(f"[green]✔ Saved to {OUTPUT_FILE}[/green]")

if __name__ == "__main__":
    main()
