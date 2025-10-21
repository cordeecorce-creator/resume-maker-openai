#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
generate.py
Generates résumé and/or cover letter.
- Loads data/resume-db.json and data/letter-db.json
- Prompts for job info
- Lets you review/refine
- On save, asks which format(s) to export (txt, md, pdf)
- Saves only to output/
"""

import os, json, re, argparse
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv
from openai import OpenAI
from rich.console import Console
from rich.panel import Panel
from rich.rule import Rule
import markdown as mdlib
from weasyprint import HTML, CSS

BASE = Path(__file__).resolve().parent
DATA_DIR = BASE / "data"
PROMPTS_DIR = BASE / "prompts"
OUTPUT_DIR = BASE / "output"
RESUME_DB_PATH = DATA_DIR / "resume-db.json"
LETTER_DB_PATH = DATA_DIR / "letter-db.json"
RESUME_PROMPT_PATH = PROMPTS_DIR / "resume-prompt.txt"
LETTER_PROMPT_PATH = PROMPTS_DIR / "letter-prompt.txt"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

FR_MONTHS = ["janvier","février","mars","avril","mai","juin","juillet","août","septembre","octobre","novembre","décembre"]

console = Console()

# ---------- OpenAI ----------
load_dotenv()
api_key = os.getenv("OPENAI_API_KEY")
if not api_key:
    raise RuntimeError("Missing OPENAI_API_KEY")
client = OpenAI(api_key=api_key)

# ---------- Helpers ----------
def french_date()->str:
    now = datetime.now()
    return f"{now.day} {FR_MONTHS[now.month-1]} {now.year}"

def sanitize(text:str)->str:
    return re.sub(r"\[[^\]]*\]", "", text).strip()

def read_json(p): return json.load(open(p, "r", encoding="utf-8"))
def read_txt(p): return open(p, "r", encoding="utf-8").read() if p.exists() else ""
def write_txt(p, c): open(p, "w", encoding="utf-8").write(c)

def slugify(s:str)->str:
    s = s.strip().lower().replace(" ", "-")
    return "".join(ch for ch in s if ch.isalnum() or ch in ("-","_")) or "doc"

def timestamp()->str: return datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

# ---------- Markdown -> PDF ----------
def md_to_html(content: str) -> str:
    extensions = ["extra", "sane_lists", "nl2br"]
    return mdlib.markdown(content or "", extensions=extensions)

def build_html_document(body_html: str) -> str:
    css = """
    <style>
      @page { size: A4; margin: 20mm 18mm; }
      body { font-family: Arial, Helvetica, sans-serif; font-size: 11pt; color:#111; }
      h1,h2,h3 { color:#0b3d91; margin: 0.6em 0 0.3em; }
      h1 { font-size: 20pt; border-bottom: 1px solid #ccc; padding-bottom: 4px; }
      h2 { font-size: 14pt; }
      h3 { font-size: 12pt; }
      p { line-height: 1.4; margin: 0.4em 0 0.8em; }
      ul, ol { margin: 0.3em 0 0.8em 1.2em; }
      li { margin: 0.2em 0; }
    </style>
    """
    return f"<!doctype html><html><head><meta charset='utf-8'>{css}</head><body>{body_html}</body></html>"

def write_pdf(path: Path, content: str, is_letter: bool):
    if is_letter:
        # Split into paragraphs
        paras = [p.strip() for p in content.split("\n\n") if p.strip()]
        html_body = "".join(f"<p>{p}</p>" for p in paras)
    else:
        # Treat as Markdown (resume)
        html_body = md_to_html(content)
    html_doc = build_html_document(html_body)
    HTML(string=html_doc).write_pdf(str(path), stylesheets=[CSS(string="")])

# ---------- LLM ----------
def llm(msgs, temp=0.7) -> str:
    resp = client.chat.completions.create(model="gpt-4o-mini", messages=msgs, temperature=temp)
    return resp.choices[0].message.content.strip()

def build_resume_msgs(db, job, prompt):
    return [
        {"role":"system","content":"Tu es expert en rédaction de CV. Sortie: TEXTE BRUT en Markdown structuré (titres, listes, puces)."},
        {"role":"user","content":f"DB:\n{json.dumps(db,ensure_ascii=False)}\n\nJob:\n{job}\n\nPrompt:\n{prompt}"}
    ]

def build_letter_msgs(resume_db, letter_db, job, prompt):
    head = f"{resume_db.get('identité',{}).get('contact',{}).get('adresse','').split(',')[0]}, le {french_date()}\n\n"
    return [
        {"role":"system","content":"Tu es expert en lettres de motivation. Sortie: TEXTE BRUT avec paragraphes séparés par des lignes vides."},
        {"role":"user","content":f"Résumé DB:\n{json.dumps(resume_db,ensure_ascii=False)}\n\nLettre DB:\n{json.dumps(letter_db,ensure_ascii=False)}\n\nJob:\n{job}\n\nPrompt:\n{prompt}\n\nEn-tête:\n{head}"}
    ]

# ---------- Save ----------
def save_output(kind: str, slug: str, content: str, formats):
    is_letter = "cover" in kind.lower()
    for fmt in formats:
        fname = f"{slug}-{kind.replace(' ','-')}-{timestamp()}.{fmt}"
        path = OUTPUT_DIR / fname
        if fmt == "txt":
            write_txt(path, content)
        elif fmt == "md":
            write_txt(path, content)
        elif fmt == "pdf":
            write_pdf(path, content, is_letter)
        console.print(Panel(f"✔ {kind} saved as {fmt.upper()} → {path}", style="green"))

# ---------- Review ----------
def review_loop(kind, msgs, slug):
    content = sanitize(llm(msgs))
    while True:
        console.rule(f"[bold cyan]Generated {kind}[/bold cyan]")
        console.print(content, style="yellow")
        console.print(Rule(style="bright_black"))
        fb = input(f"Accept {kind}? Type 'yes' to save, or feedback to refine: ").strip().lower()
        if fb == "yes":
            fmts = input("Which format(s) to export? (comma separated: txt, md, pdf): ").strip().lower()
            formats = [f.strip() for f in fmts.split(",") if f.strip() in ["txt","md","pdf"]]
            if not formats: formats = ["pdf"]
            save_output(kind, slug, content, formats)
            break
        msgs.append({"role":"user","content":f"Feedback:\n{fb}\n\nRévise le texte sans inventer ni ajouter de placeholders."})
        content = sanitize(llm(msgs))

# ---------- Main ----------
def main():
    p = argparse.ArgumentParser()
    p.add_argument("--resume-only", action="store_true")
    p.add_argument("--letter-only", action="store_true")
    a = p.parse_args()

    resume_db = read_json(RESUME_DB_PATH)
    resume_prompt = read_txt(RESUME_PROMPT_PATH)
    letter_db = read_json(LETTER_DB_PATH) if LETTER_DB_PATH.exists() else {}
    letter_prompt = read_txt(LETTER_PROMPT_PATH)

    title = input("Job title: ") or "Poste"
    employer = input("Employer: ") or "Entreprise"
    desc = input("Description: ")
    job = {"title": title, "employer": employer, "description": desc}
    slug = slugify(title)

    if not a.letter_only:
        review_loop("résumé", build_resume_msgs(resume_db, job, resume_prompt), slug)
    if not a.resume_only and letter_db:
        if input("Generate cover letter? (yes/no): ").lower() == "yes":
            review_loop("cover letter", build_letter_msgs(resume_db, letter_db, job, letter_prompt), slug)

if __name__ == "__main__":
    main()
