import sys
import pathlib
sys.path.append(str(pathlib.Path(__file__).resolve().parents[1]))
import generate

def test_slugify():
    assert generate.slugify("Web Developer") == "web-developer"
    assert generate.slugify("  ") == "doc"

def test_sanitize():
    text = "Hello [ignore me] World"
    assert generate.sanitize(text) == "Hello  World"

def test_md_to_html():
    md = "# Title\n\nSome text"
    html = generate.md_to_html(md)
    assert "<h1>" in html and "Some text" in html

def test_build_html_document():
    html = generate.build_html_document("<p>Hello</p>")
    assert html.startswith("<!doctype html>")
