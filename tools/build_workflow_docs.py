"""Overlay the user guides on a staged copy of the existing GitHub Pages site."""
import argparse
from html import escape
from pathlib import Path
import re
import shutil
from xml.etree import ElementTree as ET

SOURCE = Path(__file__).resolve().parents[1] / "examples/furnished-room/site/guides"
BASE = "https://1749-io.github.io/room-by-room/"
REPO = "https://github.com/1749-io/room-by-room"
ORDER = ("start", "layout", "furnish", "conservatory", "whole-house", "handover")
NEXT = {"start": "layout", "layout": "furnish", "furnish": "handover",
        "conservatory": "handover", "whole-house": "handover"}


def document(title, description, path, body, prefix):
    url = BASE + path
    home = prefix + "index.html"
    return f'''<!doctype html>
<html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} | Room by Room</title><meta name="description" content="{escape(description)}">
<link rel="canonical" href="{url}"><meta property="og:title" content="{escape(title)}">
<meta property="og:description" content="{escape(description)}"><meta property="og:url" content="{url}">
<meta property="og:image" content="{BASE}orchard/concept.png"><link rel="stylesheet" href="{prefix}guides/style.css">
</head><body><a class="skip" href="#content">Skip to content</a><header><a class="brand" href="{home}">Room by Room</a>
<nav aria-label="Main"><a href="{home}#guides">Guides</a><a href="{prefix}orchard-fold.html">Case study</a><a href="{home}#other-projects">Other projects</a><a href="{REPO}">GitHub</a></nav></header>
<main id="content">{body}</main><footer><a href="{home}">Workflow guides</a><a href="{REPO}/issues/new">Report a problem with a guide</a></footer></body></html>'''


def build(site):
    home = site / "index.html"
    orchard = site / "orchard-fold.html"
    if not all((site / name).is_file() for name in ("library.html", "orchard/concept.png", "library-concept.png")):
        raise ValueError("Start with the existing Pages export, including its library and orchard assets")
    if not orchard.is_file():
        original = home.read_text(encoding="utf-8-sig")
        if "Orchard Fold" not in original or 'id="survey"' not in original:
            raise ValueError("Expected the existing Orchard Fold homepage")
        orchard.write_text(original.replace("<header>", '<header><a href="index.html">Workflow guides</a>', 1), encoding="utf-8")
    dest = site / "guides"
    dest.mkdir(exist_ok=True)
    shutil.copyfile(SOURCE / "style.css", dest / "style.css")
    guides = {}
    for slug in ORDER:
        body = (SOURCE / f"{slug}.html").read_text(encoding="utf-8")
        title = re.search(r"<h1>([^<]+)</h1>", body)[1]
        desc = re.search(r'<p class="intro">([^<]+)</p>', body)[1]
        guides[slug] = (title, desc, body)
    cards = []
    for slug, (title, desc, body) in guides.items():
        if slug in NEXT:
            target = NEXT[slug]
            body += f'<aside>Continue with <a href="{target}.html">{guides[target][0]}</a></aside>'
        cards.append(f'<li><h3><a href="guides/{slug}.html">{title}</a></h3><p>{desc}</p></li>')
        html = document(title, desc, f"guides/{slug}.html", f'<article>{body}</article>', "../")
        (dest / f"{slug}.html").write_text(html, encoding="utf-8")
    title = "Home renovation planning guides"
    desc = "Plan a renovation from the first floor plan to a checked room layout, furnished design and trade handover with FreeCAD, Blender and Room by Room."
    body = f'''<section class="hero"><div><h1>{title}</h1>
<p class="intro">Start with a floor plan, test how the room works on an ordinary day, then turn the agreed design into drawings and shopping lists.</p>
<a class="button" href="guides/start.html">Start your first project</a></div>
<figure><a href="orchard-fold.html"><img src="orchard/concept.png" alt="Furnished Orchard Fold conservatory with an oak breakfast table facing the garden"></a>
<figcaption>Orchard Fold · <a href="orchard-fold.html">Explore the worked conservatory study</a></figcaption></figure></section>
<section id="guides"><h2>What are you planning?</h2><ul class="cards">{''.join(cards)}</ul></section>
<section id="downloads"><h2>Try a finished room pack</h2><p>Open the fictional Alder Cottage library, choose the drawing or decorator pack and inspect the files a homeowner would hand to a trade.</p>
<a href="library.html#downloads">Browse the nine sample packs</a></section>
<section id="survey"><h2>Explore the tools and evidence</h2><ul>
<li><a href="orchard-fold.html#survey">Orchard Fold survey and seasonal results</a></li>
<li><a href="{REPO}/blob/main/docs/tools.md">Installation and tool readiness</a></li>
<li><a href="{REPO}/blob/main/docs/specialist-workflows.md">Specialist studies and workflow diagrams</a></li>
<li><a href="{REPO}/blob/main/docs/output-revisions.md">Save a revision and recover your project</a></li>
<li><a href="{REPO}/blob/main/examples/README.md">Worked example catalogue</a></li></ul></section>
<section id="other-projects"><h2>Other projects from 1749</h2>
<p>1749 also builds Simba, a platform for Bayesian marketing measurement and planning.</p>
<ul class="cards">
<li><h3><a href="https://getsimba.ai/">Simba</a></h3><p>Explore the platform, custom models and product films. <a href="https://demo.simba-mmm.com/">Open the Simba app</a>.</p></li>
<li><h3><a href="https://docs.simba-mmm.com/">Simba documentation</a></h3><p>Build a first model, add experiment evidence and compare budgets.</p></li>
<li><h3><a href="https://github.com/1749-io/simba-mcp">Simba MCP</a></h3><p>Work with models, budgets and studies from a compatible AI assistant. <a href="https://getsimba.ai/mcp-server/">Connect an assistant</a>.</p></li>
<li><h3><a href="https://github.com/pymc-labs/pymc-marketing">PyMC-Marketing</a></h3><p>Explore the open-source Python library behind Simba’s marketing mix models.</p></li>
</ul></section>'''
    home.write_text(document(title, desc, "", body, ""), encoding="utf-8")
    tree = ET.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    for path in ["", *(f"guides/{slug}.html" for slug in ORDER)]:
        ET.SubElement(ET.SubElement(tree, "url"), "loc").text = BASE + path
    ET.ElementTree(tree).write(site / "sitemap.xml", encoding="utf-8", xml_declaration=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path, help="Staged copy of the gh-pages branch")
    build(parser.parse_args().site)
