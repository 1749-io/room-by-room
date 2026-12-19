"""Verification suite for the Room by Room static website and build pipeline."""

from __future__ import annotations

from functools import partial
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import threading
import unittest
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET
import zipfile

from PIL import Image

from room_by_room.parametric.ifc4 import validate_ifc_step
from room_by_room.parametric.schema import parse_house_spec
from tools import build_site

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "https://roombyroom.1749.io/"

CANONICAL_REL_PATHS = (
    "index.html",
    "3d-gallery/index.html",
    "playground/index.html",
    "case-studies/ryecroft-road/index.html",
    "case-studies/orchard-fold/index.html",
    "case-studies/alder-cottage/index.html",
    "guides/index.html",
    *(f"guides/{slug}.html" for slug in build_site.GUIDE_ORDER),
)

LEGACY_REDIRECTS = {
    "orchard-fold.html": BASE_URL + "case-studies/orchard-fold/",
    "library.html": BASE_URL + "case-studies/alder-cottage/",
}


class PageInspector(HTMLParser):
    """Lightweight HTML parser extracting SEO metadata, links, IDs, JSON-LD and body text."""

    def __init__(self) -> None:
        super().__init__()
        self.title_parts: list[str] = []
        self.in_title = False
        self.in_json_ld = False
        self.in_skip_text = 0
        self.json_ld_buf: list[str] = []
        self.json_ld_blocks: list[str] = []
        self.metas: list[dict[str, str]] = []
        self.links: list[dict[str, str]] = []
        self.refs: list[tuple[str, str]] = []
        self.ids: set[str] = set()
        self.text_parts: list[str] = []
        self.in_article = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if "id" in attr_map and attr_map["id"]:
            self.ids.add(attr_map["id"])
        if tag == "title":
            self.in_title = True
        elif tag == "meta":
            self.metas.append(attr_map)
        elif tag == "link":
            self.links.append(attr_map)
            if attr_map.get("rel") in {"stylesheet", "icon"} and attr_map.get("href"):
                self.refs.append((tag, attr_map["href"]))
        elif tag == "script":
            self.in_skip_text += 1
            if attr_map.get("type") == "application/ld+json":
                self.in_json_ld = True
                self.json_ld_buf = []
            elif attr_map.get("src"):
                self.refs.append((tag, attr_map["src"]))
        elif tag in {"style", "noscript"}:
            self.in_skip_text += 1
        elif tag == "article" and "guide-article" in attr_map.get("class", ""):
            self.in_article = True

        for attr_name in ("href", "src", "poster", "data-cad-src", "data-blender-src", "data-photo-src"):
            if tag in {"a", "img", "video", "source", "track", "div", "iframe"} and attr_map.get(attr_name):
                self.refs.append((tag, attr_map[attr_name]))

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.in_title = False
        elif tag == "script":
            self.in_skip_text = max(0, self.in_skip_text - 1)
            if self.in_json_ld:
                self.json_ld_blocks.append("".join(self.json_ld_buf))
                self.in_json_ld = False
        elif tag in {"style", "noscript"}:
            self.in_skip_text = max(0, self.in_skip_text - 1)
        elif tag == "article" and self.in_article:
            self.in_article = False

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
        if self.in_json_ld:
            self.json_ld_buf.append(data)
        if self.in_article and self.in_skip_text == 0:
            self.text_parts.append(data)

    @property
    def title(self) -> str:
        return "".join(self.title_parts).strip()

    def meta_by_name(self, name: str) -> str | None:
        for m in self.metas:
            if m.get("name", "").lower() == name.lower():
                return m.get("content", "")
        return None

    def meta_by_prop(self, prop: str) -> str | None:
        for m in self.metas:
            if m.get("property", "").lower() == prop.lower():
                return m.get("content", "")
        return None

    @property
    def canonical(self) -> str | None:
        for lk in self.links:
            if lk.get("rel", "").lower() == "canonical":
                return lk.get("href", "")
        return None


def _extract_ld_types(blocks: list[str]) -> set[str]:
    found: set[str] = set()

    def walk(node: object) -> None:
        if isinstance(node, dict):
            t = node.get("@type")
            if isinstance(t, str):
                found.add(t)
            elif isinstance(t, list):
                found.update(str(x) for x in t)
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    for raw in blocks:
        walk(json.loads(raw))
    return found


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def copyfile(self, source, outputfile) -> None:
        try:
            super().copyfile(source, outputfile)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return


class SiteBuildTests(unittest.TestCase):
    temp_dir: TemporaryDirectory[str]
    site_dir: Path
    parsed_pages: dict[Path, PageInspector]

    @classmethod
    def setUpClass(cls) -> None:
        cls.temp_dir = TemporaryDirectory()
        cls.site_dir = (Path(cls.temp_dir.name) / "site").resolve()
        cls.summary = build_site.build(cls.site_dir, base_url=BASE_URL)
        cls.parsed_pages = {}
        for html_file in sorted(cls.site_dir.rglob("*.html")):
            resolved = html_file.resolve()
            parser = PageInspector()
            parser.feed(resolved.read_text(encoding="utf-8"))
            cls.parsed_pages[resolved] = parser

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temp_dir.cleanup()

    def test_root_files_and_binary_assets_exist(self) -> None:
        self.assertEqual((self.site_dir / "CNAME").read_text(encoding="utf-8").strip(), "roombyroom.1749.io")
        self.assertTrue((self.site_dir / ".nojekyll").is_file())
        self.assertTrue((self.site_dir / "favicon.svg").is_file())
        self.assertTrue((self.site_dir / "_worker.js").is_file())
        self.assertTrue((self.site_dir / "_routes.json").is_file())

        robots = (self.site_dir / "robots.txt").read_text(encoding="utf-8")
        self.assertIn("Allow: /", robots)
        self.assertIn(f"Sitemap: {BASE_URL}sitemap.xml", robots)
        self.assertIn(f"{BASE_URL}llms.txt", robots)
        self.assertIn(f"{BASE_URL}llms-full.txt", robots)

        og_card = self.site_dir / "og-card.png"
        self.assertTrue(og_card.is_file())
        with Image.open(og_card) as img:
            self.assertEqual(img.size, (1200, 630))

        # Orchard Fold assets and native models
        for rel in (
            "orchard/camera.png",
            "orchard/concept.png",
            "orchard/results.json",
            "orchard/hourly.csv",
            "orchard/walkthrough-v3.mp4",
            "orchard/walkthrough-v3.vtt",
            "orchard/survey.json",
            "orchard/method.txt",
            "examples/conservatory/reference/Orchard-Fold.FCStd",
            "examples/conservatory/reference/Orchard-Fold.blend",
        ):
            self.assertTrue((self.site_dir / rel).is_file(), f"Missing Orchard asset: {rel}")

        # Alder Cottage rendered PDF/PNG + all 9 standalone ZIPs + complete handover ZIP
        self.assertTrue((self.site_dir / "alder" / "plan.pdf").is_file())
        with Image.open(self.site_dir / "alder" / "plan.png") as plan_img:
            self.assertGreaterEqual(plan_img.width, 1500)

        expected_zips = [
            "Alder-Cottage-furnished-handover.zip",
            *(f"Alder-Cottage-{key}.zip" for key, _, _ in build_site.ALDER_PACKS),
        ]
        for zname in expected_zips:
            zpath = self.site_dir / "downloads" / zname
            self.assertTrue(zpath.is_file(), f"Missing Alder ZIP: {zname}")
            with zipfile.ZipFile(zpath) as zf:
                names = set(zf.namelist())
                self.assertIn("Start here.html", names)
                self.assertIn("Link-register.csv", names)

        # Compiled 3D Gallery models: every examples/parametric-demo/*.json spec compiled with all deliverables + IFC4 BIM + Blender 5.3 cutaway
        spec_slugs = [p.stem for p in build_site._discover_parametric_specs()]
        self.assertEqual(len(spec_slugs), 6)
        gallery_index_html = (self.site_dir / "3d-gallery" / "index.html").read_text(encoding="utf-8")
        home_index_html = (self.site_dir / "index.html").read_text(encoding="utf-8")
        for slug in spec_slugs:
            for fname in (
                "house_spec.json",
                "plan.svg",
                "ergonomics.svg",
                "cutaway.webp",
                "viewer_3d.html",
                "scene.gltf",
                "build_freecad.py",
                "build_blender.py",
                "manifest.json",
            ):
                fpath = self.site_dir / "3d-gallery" / slug / fname
                self.assertTrue(fpath.is_file(), f"Missing 3D Gallery deliverable: 3d-gallery/{slug}/{fname}")

            cutaway_path = self.site_dir / "3d-gallery" / slug / "cutaway.webp"
            with Image.open(cutaway_path) as cut_img:
                self.assertEqual(cut_img.format, "WEBP", f"Cutaway is not WebP for {slug}")
                self.assertEqual(cut_img.width, 1280, f"Unexpected cutaway width for {slug}: {cut_img.size}")
                self.assertEqual(cut_img.height, 800, f"Unexpected cutaway height for {slug}: {cut_img.size}")
            self.assertIn(f'src="{slug}/cutaway.webp"', gallery_index_html, f"Missing cutaway render on /3d-gallery/ for {slug}")

            ifc_path = self.site_dir / "3d-gallery" / f"{slug}.ifc"
            self.assertTrue(ifc_path.is_file(), f"Missing IFC4 BIM export: 3d-gallery/{slug}.ifc")
            ifc_text = ifc_path.read_text(encoding="utf-8")
            ifc_check = validate_ifc_step(ifc_text)
            self.assertTrue(ifc_check["valid"], f"Invalid IFC4 STEP for {slug}: {ifc_check['errors']}")
            self.assertEqual(ifc_check["schema"], "IFC4")
            self.assertEqual(ifc_check["dangling_references"], [])
            self.assertGreaterEqual(ifc_check["counts"]["walls"], 4)
            self.assertGreaterEqual(ifc_check["counts"]["doors"], 1)
            self.assertIn(f'href="{slug}.ifc"', gallery_index_html, f"Missing .ifc link on /3d-gallery/ for {slug}")
            self.assertIn(f'download="{slug}.ifc"', gallery_index_html, f"Missing download attr on /3d-gallery/ for {slug}")

        for home_slug in ("maple-cottage-fixed", "brooklyn-brownstone", "accessible-bathroom"):
            self.assertIn(
                f'src="3d-gallery/{home_slug}/cutaway.webp"',
                home_index_html,
                f"Missing Blender 5.3 cutaway on Homepage for {home_slug}",
            )

        self.assertTrue((self.site_dir / "assets" / "budget-example.svg").is_file())

    def test_llms_txt_and_llms_full_txt_geo_readiness(self) -> None:
        from room_by_room import mcp_server

        llms_path = self.site_dir / "llms.txt"
        llms_full_path = self.site_dir / "llms-full.txt"
        self.assertTrue(llms_path.is_file(), "Missing /llms.txt")
        self.assertTrue(llms_full_path.is_file(), "Missing /llms-full.txt")

        llms_txt = llms_path.read_text(encoding="utf-8")
        llms_full = llms_full_path.read_text(encoding="utf-8")
        self.assertGreater(len(llms_txt), 1500)
        self.assertGreater(len(llms_full), 8000)
        self.assertNotIn("\u2014", llms_txt, "Em dash found in llms.txt")
        self.assertNotIn("\u2014", llms_full, "Em dash found in llms-full.txt")

        for heading in (
            "# Room by Room",
            "## Core Links",
            "## Interactive Browser Tools",
            "## Flagship Case Studies",
            "## Renovation Guides (23)",
            "## Capabilities & MCP Server",
            "## Verified Benchmark Figures",
        ):
            self.assertIn(heading, llms_txt)

        self.assertIn("IFC4 BIM", llms_txt)
        self.assertIn(".ifc", llms_txt)
        self.assertIn("cutaway.webp", llms_txt)
        self.assertIn(BASE_URL + "llms-full.txt", llms_txt)
        self.assertIn(BASE_URL + "playground/#mep-calculator", llms_txt)
        self.assertIn(BASE_URL + "playground/#consents-screener", llms_txt)
        for slug in build_site.GUIDE_ORDER:
            guide_url = f"{BASE_URL}guides/{slug}.html"
            self.assertIn(guide_url, llms_txt, f"Missing guide URL in llms.txt: {guide_url}")
            self.assertIn(guide_url, llms_full, f"Missing guide URL in llms-full.txt: {guide_url}")

        catalogue = json.loads(build_site.CATALOGUE_JSON.read_text(encoding="utf-8-sig"))
        assets = catalogue["assets"]
        self.assertEqual(len(assets), 54)
        for asset_name in assets:
            self.assertIn(f"`{asset_name}`", llms_full, f"Missing Blender asset in llms-full.txt: {asset_name}")

        for tool in mcp_server.TOOLS:
            self.assertIn(f"`{tool['name']}`", llms_full, f"Missing MCP tool in llms-full.txt: {tool['name']}")

        for spec_slug in build_site.GALLERY_PREFERRED_ORDER:
            self.assertIn(spec_slug, llms_full, f"Missing parametric house in llms-full.txt: {spec_slug}")
            self.assertIn(f"{BASE_URL}3d-gallery/{spec_slug}.ifc", llms_full, f"Missing IFC4 URL in llms-full.txt: {spec_slug}")
            self.assertIn(
                f"{BASE_URL}3d-gallery/{spec_slug}/cutaway.webp",
                llms_full,
                f"Missing cutaway URL in llms-full.txt: {spec_slug}",
            )

        self.assertIn("Ryecroft Road", llms_full)
        self.assertIn("0.005 mm", llms_full)
        self.assertIn("Orchard Fold", llms_full)
        self.assertIn("67.2 °C", llms_full)

    def test_seo_metadata_uniqueness_and_json_ld(self) -> None:
        titles: dict[str, str] = {}
        descriptions: dict[str, str] = {}
        canonical_owners: dict[str, str] = {}

        for html_file, page in self.parsed_pages.items():
            rel = html_file.relative_to(self.site_dir).as_posix()

            # Embedded 3D iframe viewers are standalone canvas apps marked noindex (not SEO landing pages)
            if rel.startswith("3d-gallery/") and rel.endswith("/viewer_3d.html"):
                self.assertTrue(page.title, f"{rel}: missing <title>")
                self.assertIn("noindex", page.meta_by_name("robots") or "", f"{rel}: embedded viewer must be noindex")
                continue

            # Unique title & description on every SEO/site HTML file
            self.assertTrue(page.title, f"{rel}: missing <title>")
            self.assertNotIn(page.title, titles, f"Duplicate <title> on {rel} and {titles.get(page.title)}")
            titles[page.title] = rel

            desc = page.meta_by_name("description")
            self.assertTrue(desc and len(desc) >= 40, f"{rel}: missing or short meta description")
            self.assertNotIn(desc, descriptions, f"Duplicate description on {rel} and {descriptions.get(desc)}")
            descriptions[desc] = rel

            # Canonical URL check
            self.assertTrue(page.canonical and page.canonical.startswith(BASE_URL), f"{rel}: bad canonical {page.canonical}")
            if rel in LEGACY_REDIRECTS:
                self.assertEqual(page.canonical, LEGACY_REDIRECTS[rel])
                self.assertIn("noindex", page.meta_by_name("robots") or "")
            else:
                self.assertNotIn(page.canonical, canonical_owners, f"Duplicate canonical {page.canonical} on {rel}")
                canonical_owners[page.canonical] = rel

            # Full Open Graph and Twitter Card tags
            for og_prop in ("og:type", "og:site_name", "og:title", "og:description", "og:url", "og:image", "og:image:width", "og:image:height"):
                self.assertTrue(page.meta_by_prop(og_prop), f"{rel}: missing {og_prop}")
            self.assertEqual(page.meta_by_name("twitter:card"), "summary_large_image", f"{rel}: missing twitter:card")
            self.assertTrue(page.meta_by_name("twitter:title"), f"{rel}: missing twitter:title")
            self.assertTrue(page.meta_by_name("twitter:description"), f"{rel}: missing twitter:description")
            self.assertTrue(page.meta_by_name("twitter:image"), f"{rel}: missing twitter:image")

            # Valid parseable JSON-LD on every page
            self.assertGreaterEqual(len(page.json_ld_blocks), 1, f"{rel}: missing JSON-LD")
            types = _extract_ld_types(page.json_ld_blocks)
            if rel == "index.html":
                self.assertTrue({"Organization", "SoftwareApplication", "VideoObject"}.issubset(types), types)
            elif rel == "3d-gallery/index.html":
                self.assertTrue({"WebApplication", "ItemList", "BreadcrumbList"}.issubset(types), types)
            elif rel.startswith("guides/") and rel != "guides/index.html":
                self.assertTrue({"HowTo", "FAQPage", "BreadcrumbList"}.issubset(types), f"{rel}: {types}")
            elif rel.startswith("case-studies/"):
                self.assertTrue({"Article", "BreadcrumbList"}.issubset(types), f"{rel}: {types}")

    def test_sitemap_contains_exact_canonical_pages(self) -> None:
        self.assertEqual(len(build_site.GUIDE_ORDER), 23)
        self.assertEqual(len(CANONICAL_REL_PATHS), 30)
        tree = ET.parse(self.site_dir / "sitemap.xml")
        ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [el.text for el in tree.findall("sm:url/sm:loc", ns)]

        expected = []
        for rel in CANONICAL_REL_PATHS:
            if rel == "index.html":
                expected.append(BASE_URL)
            elif rel.endswith("/index.html"):
                expected.append(BASE_URL + rel[:-len("index.html")])
            else:
                expected.append(BASE_URL + rel)

        self.assertEqual(locs, expected)
        self.assertNotIn(BASE_URL + "404.html", locs)
        self.assertNotIn(BASE_URL + "orchard-fold.html", locs)
        self.assertNotIn(BASE_URL + "library.html", locs)

    def test_zero_broken_internal_links_missing_assets_or_placeholders(self) -> None:
        for html_file, page in self.parsed_pages.items():
            raw = html_file.read_text(encoding="utf-8")
            rel = html_file.relative_to(self.site_dir).as_posix()
            self.assertNotRegex(raw, r"\{\{[a-z_]+\}\}", f"{rel}: unexpanded template placeholder found")

            for tag, raw_ref in page.refs:
                parsed = urlsplit(raw_ref)
                if parsed.scheme in {"http", "https", "mailto", "data"} or parsed.netloc:
                    continue
                target_path = (html_file.parent / unquote(parsed.path)).resolve() if parsed.path else html_file.resolve()
                if target_path.is_dir():
                    target_path = target_path / "index.html"
                self.assertTrue(
                    target_path.is_relative_to(self.site_dir.resolve()),
                    f"{rel}: ref escapes site root: {raw_ref}",
                )
                self.assertTrue(
                    target_path.is_file(),
                    f"{rel}: broken local reference in <{tag}>: {raw_ref} -> {target_path}",
                )
                if parsed.fragment and target_path in self.parsed_pages:
                    self.assertIn(
                        parsed.fragment,
                        self.parsed_pages[target_path].ids,
                        f"{rel}: missing #{parsed.fragment} anchor in {target_path.name}",
                    )

    def test_guides_have_substantive_depth_and_zero_em_dashes(self) -> None:
        wave3_guides = {
            "home-renovation-budget-and-contingency",
            "room-ergonomics-and-code-clearances",
        }
        wave4_guides = {
            "lighting-and-electrical-layout-guide",
            "plumbing-drainage-falls-and-ventilation",
        }
        wave5_guides = {
            "ifc4-bim-export-from-floor-plan",
            "rightmove-zillow-floor-plan-to-3d",
        }
        wave6_guides = {
            "uk-permitted-development-and-party-wall-guide",
            "architectural-revision-diff-and-change-control",
        }
        for slug in build_site.GUIDE_ORDER:
            g_file = self.site_dir / "guides" / f"{slug}.html"
            words = re.findall(r"[A-Za-z0-9]+", " ".join(self.parsed_pages[g_file].text_parts))
            self.assertGreaterEqual(len(words), 700, f"Guide {slug} is unexpectedly short ({len(words)} words)")
            if slug in wave3_guides:
                self.assertGreaterEqual(len(words), 950, f"Wave 3 guide {slug} below 950 words ({len(words)})")
                self.assertLessEqual(len(words), 1500, f"Wave 3 guide {slug} above 1,500 words ({len(words)})")
            if slug in wave4_guides:
                self.assertGreaterEqual(len(words), 950, f"Wave 4 guide {slug} below 950 words ({len(words)})")
                self.assertLessEqual(len(words), 1350, f"Wave 4 guide {slug} above 1,350 words ({len(words)})")
            if slug in wave5_guides:
                self.assertGreaterEqual(len(words), 1100, f"Wave 5 guide {slug} below 1,100 words ({len(words)})")
                self.assertLessEqual(len(words), 1450, f"Wave 5 guide {slug} above 1,450 words ({len(words)})")
            if slug in wave6_guides:
                self.assertGreaterEqual(len(words), 1100, f"Wave 6 guide {slug} below 1,100 words ({len(words)})")
                self.assertLessEqual(len(words), 1500, f"Wave 6 guide {slug} above 1,500 words ({len(words)})")

        # Enforce zero em dashes across all generated HTML/CSS/JS/SVG/IFC/TXT and owned source files
        generated_text_files = (
            list(self.site_dir.rglob("*.html"))
            + list(self.site_dir.rglob("*.css"))
            + list(self.site_dir.rglob("*.js"))
            + list(self.site_dir.rglob("*.svg"))
            + list(self.site_dir.rglob("*.ifc"))
            + [self.site_dir / "llms.txt", self.site_dir / "llms-full.txt", self.site_dir / "robots.txt"]
        )
        for out_file in generated_text_files:
            if out_file.name == "_worker.js":
                continue
            text = out_file.read_text(encoding="utf-8")
            self.assertNotIn("\u2014", text, f"Em dash found in generated file: {out_file}")

        owned_sources = [
            ROOT / "tools" / "build_site.py",
            ROOT / ".github" / "workflows" / "pages.yml",
            ROOT / "tests" / "test_site.py",
            *sorted((ROOT / "site").rglob("*.*")),
        ]
        for src in owned_sources:
            self.assertNotIn("\u2014", src.read_text(encoding="utf-8-sig"), f"Em dash found in source: {src}")

    def test_playwright_responsive_and_interactive_widgets(self) -> None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright package not installed in this environment")

        handler = partial(QuietHandler, directory=str(self.site_dir))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        try:
            with sync_playwright() as p:
                try:
                    browser = p.chromium.launch()
                except Exception as exc:  # pragma: no cover - skips cleanly if browser binary absent
                    self.skipTest(f"Chromium binary unavailable for Playwright check: {exc}")

                try:
                    base = f"http://127.0.0.1:{port}"
                    check_paths = (
                        "/",
                        "/3d-gallery/",
                        "/playground/",
                        "/case-studies/ryecroft-road/",
                        "/case-studies/orchard-fold/",
                        "/case-studies/alder-cottage/",
                        "/guides/",
                        "/guides/start.html",
                        "/guides/us-imperial-renovation-workflow.html",
                        "/guides/home-renovation-budget-and-contingency.html",
                        "/guides/room-ergonomics-and-code-clearances.html",
                        "/guides/lighting-and-electrical-layout-guide.html",
                        "/guides/plumbing-drainage-falls-and-ventilation.html",
                        "/guides/ifc4-bim-export-from-floor-plan.html",
                        "/guides/rightmove-zillow-floor-plan-to-3d.html",
                        "/guides/uk-permitted-development-and-party-wall-guide.html",
                        "/guides/architectural-revision-diff-and-change-control.html",
                    )

                    # Block external font/video network calls during offline unit test verification
                    def route_filter(route):
                        if route.request.url.startswith(base):
                            route.continue_()
                        else:
                            route.abort()

                    for width, height in ((1440, 900), (375, 812)):
                        ctx = browser.new_context(viewport={"width": width, "height": height})
                        page = ctx.new_page()
                        page.route("**/*", route_filter)
                        errors: list[str] = []
                        failed_local: list[str] = []
                        page.on("pageerror", lambda err: errors.append(str(err)))
                        page.on(
                            "response",
                            lambda resp: failed_local.append(f"{resp.status} {resp.url}")
                            if resp.url.startswith(base) and resp.status >= 400
                            else None,
                        )

                        for path in check_paths:
                            page.goto(base + path, wait_until="domcontentloaded")
                            page.wait_for_load_state("networkidle")
                            overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                            self.assertLessEqual(overflow, 1, f"Horizontal overflow ({overflow}px) on {path} at {width}px")

                        self.assertEqual(errors, [], f"Uncaught JS errors at {width}px: {errors}")
                        self.assertEqual(failed_local, [], f"Failed local requests at {width}px: {failed_local}")
                        ctx.close()

                    # Interactive widget verification on desktop
                    ctx = browser.new_context(viewport={"width": 1280, "height": 860})
                    page = ctx.new_page()
                    page.route("**/*", route_filter)
                    interactive_errors: list[str] = []
                    page.on("pageerror", lambda err: interactive_errors.append(str(err)))

                    # 1. Homepage 3-stage widget & quickstart tabs
                    page.goto(base + "/", wait_until="networkidle")
                    page.click('[data-stage-pick="blender"]')
                    self.assertIn("0.005 mm", page.locator("[data-stage-caption]").inner_text())
                    page.click("#tab-claude")
                    self.assertFalse(page.locator("#panel-claude").is_hidden())

                    # 2. Playground sandbox, Auto-Optimise Layout, Turning Circle, Floor Plan Tracer, Prompt Studio & Beam Calculator
                    page.goto(base + "/playground/", wait_until="networkidle")
                    # 2.0 Click Auto-Optimise Layout on the default Pinched Dining Room preset
                    self.assertIn("CLASH", page.locator("#sb-out-door").inner_text())
                    self.assertIn("PINCH", page.locator("#sb-out-route").inner_text())
                    page.click("#sb-optimise-btn")
                    page.wait_for_function(
                        "() => document.getElementById('sb-out-door').innerText.includes('PASS') "
                        "&& document.getElementById('sb-out-route').innerText.includes('PASS') "
                        "&& !document.getElementById('sb-opt-result').hidden",
                        timeout=4000,
                    )
                    self.assertIn("PASS", page.locator("#sb-out-door").inner_text())
                    self.assertIn("PASS", page.locator("#sb-out-route").inner_text())
                    self.assertIn("PASS", page.locator("#sb-out-chairs").inner_text())
                    opt_banner_text = page.locator("#sb-opt-result").inner_text()
                    self.assertIn("Optimised:", opt_banner_text)
                    self.assertIn("zero door clash", opt_banner_text)

                    page.select_option("#sb-preset", "fixed")
                    self.assertIn("PASS", page.locator("#sb-out-door").inner_text())
                    page.select_option("#sb-units", "imperial")
                    self.assertIn("'", page.locator("#sb-table-len-out").inner_text())

                    # 2A. Accessibility Turning Circle toggle
                    self.assertEqual(page.locator("#sb-out-turning").inner_text().strip(), "OFF")
                    page.check("#sb-turning-circle")
                    turn_verdict = page.locator("#sb-out-turning").inner_text()
                    self.assertTrue("PASS" in turn_verdict or "CLASH" in turn_verdict, turn_verdict)
                    self.assertIn("accessibility_turning_circle", page.locator("#sb-spec-preview").inner_text())

                    # 2A-2. Paste Listing Dimensions importer -> 4,720 mm x 3,400 mm + Copy house_spec.json
                    page.select_option("#sb-units", "metric")
                    page.click("#sb-listing-toggle")
                    self.assertFalse(page.locator("#sb-listing-panel").is_hidden())
                    page.fill(
                        "#sb-listing-input",
                        "Kitchen/Diner 15' 6\" x 11' 2\" (4.72m x 3.40m)\nLounge 14' 3\" x 12' 0\"",
                    )
                    page.click("#sb-listing-apply")
                    self.assertEqual(page.locator("#sb-room-dims-out").inner_text().strip(), "4,720 mm x 3,400 mm")
                    listing_preview = json.loads(page.locator("#sb-spec-preview").inner_text())
                    self.assertEqual(listing_preview["room_mm"]["width"], 4720)
                    self.assertEqual(listing_preview["room_mm"]["depth"], 3400)
                    self.assertEqual(page.locator("#sb-listing-rooms .listing-room-pill").count(), 2)
                    page.locator("#sb-listing-rooms .listing-room-pill").nth(1).click()
                    self.assertEqual(page.locator("#sb-room-dims-out").inner_text().strip(), "4,343 mm x 3,658 mm")
                    page.locator("#sb-listing-rooms .listing-room-pill").nth(0).click()
                    self.assertEqual(page.locator("#sb-room-dims-out").inner_text().strip(), "4,720 mm x 3,400 mm")
                    multi_room_spec = json.loads(page.locator("#sb-listing-copy-spec").get_attribute("data-last-spec-json") or "{}")
                    self.assertEqual(len(parse_house_spec(multi_room_spec).rooms), 2)

                    # 2A-3. Download Plan SVG button -> valid standalone SVG file
                    with page.expect_download() as svg_dl_info:
                        page.click("#sb-download-svg-btn")
                    svg_dl = svg_dl_info.value
                    self.assertEqual(svg_dl.suggested_filename, "room-by-room-plan.svg")
                    svg_dl_path = svg_dl.path()
                    self.assertIsNotNone(svg_dl_path)
                    svg_text = Path(svg_dl_path).read_text(encoding="utf-8")
                    self.assertIn('xmlns="http://www.w3.org/2000/svg"', svg_text)
                    self.assertIn("4,720 mm", svg_text)
                    self.assertNotIn("\u2014", svg_text)

                    # 2A-4. Copy Shareable Room Link (#sandbox=<base64url JSON>) & restore on fresh page load
                    page.click("#sb-share-btn")
                    share_hash = page.evaluate("window.location.hash")
                    self.assertTrue(share_hash.startswith("#sandbox="), f"Unexpected share hash: {share_hash}")
                    share_url = page.locator("#sb-share-btn").get_attribute("data-share-url") or ""
                    self.assertTrue(share_url.startswith("https://roombyroom.1749.io/playground/#sandbox="), share_url)
                    restored_page = ctx.new_page()
                    restored_page.route("**/*", route_filter)
                    restored_page.on("pageerror", lambda err: interactive_errors.append(str(err)))
                    restored_page.goto(base + "/playground/" + share_hash, wait_until="networkidle")
                    self.assertEqual(restored_page.locator("#sb-room-dims-out").inner_text().strip(), "4,720 mm x 3,400 mm")
                    restored_spec = json.loads(restored_page.locator("#sb-spec-preview").inner_text())
                    self.assertEqual(restored_spec["room_mm"]["width"], 4720)
                    self.assertEqual(restored_spec["room_mm"]["depth"], 3400)
                    self.assertEqual(restored_spec["garden_door"]["type"], "sliding")
                    self.assertTrue(restored_page.locator("#sb-turning-circle").is_checked())
                    restored_page.close()

                    # 2B. Browser Floor Plan Image Tracer & Calibrator ("Load Sample Floor Plan" -> valid house_spec.json)
                    page.click("#tab-tracer")
                    self.assertFalse(page.locator("#panel-tracer").is_hidden())
                    self.assertIn("stays in your browser", page.locator("#panel-tracer").inner_text())
                    page.click("#tr-load-sample")
                    self.assertIn("10.00 mm / px", page.locator("#tr-mm-per-px").inner_text())
                    traced_json_text = page.locator("#tr-json-out").inner_text()
                    traced_spec = json.loads(traced_json_text)
                    self.assertEqual(traced_spec["house_name"], "Sample Terrace")
                    self.assertEqual(len(traced_spec["rooms"]), 2)
                    compiled_check = parse_house_spec(traced_spec)
                    self.assertEqual(len(compiled_check.rooms), 2)
                    page.click('[data-tr-add-furn="kitchen_island"]')
                    updated_spec = json.loads(page.locator("#tr-json-out").inner_text())
                    self.assertTrue(any(f["asset"] == "kitchen_island" for f in updated_spec["furniture"]))
                    self.assertIn("Sample Terrace", page.locator("#tr-prompt-out").inner_text())

                    # 2C. Prompt Studio
                    page.fill("#pg-house", "Cedar Villa")
                    self.assertIn("Cedar Villa", page.locator("#pg-prompt-out").inner_text())

                    # 2D. Trial Steel Beam Deflection Estimator (Metric UK UB -> Imperial US W-shape)
                    self.assertEqual(page.locator("#bm-out-defl").inner_text().strip(), "2.29 mm")
                    self.assertEqual(page.locator("#bm-out-stress").inner_text().strip(), "58.8 MPa")
                    self.assertIn("PASS", page.locator("#bm-verdict-defl").inner_text())
                    page.select_option("#bm-units", "imperial")
                    self.assertEqual(page.locator("#bm-section").input_value(), "w8x18")
                    self.assertIn("in", page.locator("#bm-out-defl").inner_text())
                    self.assertIn("ksi", page.locator("#bm-out-stress").inner_text())
                    self.assertIn("kips", page.locator("#bm-out-reaction").inner_text())

                    # 2E. Tool 4: Multi-Market Renovation Budget & Allowance Calculator (#budget-estimator)
                    page.goto(base + "/playground/#budget-estimator", wait_until="networkidle")
                    uk_mid_text = page.locator("#bg-out-mid").inner_text().strip()
                    self.assertTrue(uk_mid_text.startswith("£"), f"Expected GBP £ symbol, got {uk_mid_text}")
                    page.select_option("#bg-market", "US")
                    us_mid_text = page.locator("#bg-out-mid").inner_text().strip()
                    self.assertTrue(us_mid_text.startswith("$"), f"Expected USD $ symbol, got {us_mid_text}")
                    self.assertIn("Planning allowance only", page.locator("#budget-estimator").inner_text())

                    def _parse_money(raw: str) -> int:
                        digits = re.sub(r"[^0-9]", "", raw)
                        return int(digits)

                    page.select_option("#bg-tier", "economy")
                    econ_mid = _parse_money(page.locator("#bg-out-mid").inner_text())
                    page.select_option("#bg-tier", "mid_range")
                    mid_tier_mid = _parse_money(page.locator("#bg-out-mid").inner_text())
                    page.select_option("#bg-tier", "bespoke")
                    bespoke_mid = _parse_money(page.locator("#bg-out-mid").inner_text())
                    self.assertGreater(mid_tier_mid, econ_mid, "Mid-range tier should exceed economy tier")
                    self.assertGreater(bespoke_mid, mid_tier_mid, "Bespoke tier should exceed mid-range tier")
                    self.assertIn("estimate_renovation_budget", page.locator("#bg-brief-out").inner_text())

                    # 2F. Tool 5: Lighting (Lux/Lumens), Bathroom IP Wet-Zone & Extract Fan Calculator (#mep-calculator)
                    page.goto(base + "/playground/#mep-calculator", wait_until="networkidle")
                    self.assertIn("300 lux", page.locator("#mep-out-lux").inner_text())
                    self.assertIn("30 l/s", page.locator("#mep-out-extract").inner_text())
                    self.assertIn("Design pre-check only", page.locator("#mep-calculator").inner_text())
                    page.select_option("#mep-room-type", "bathroom")
                    self.assertIn("200 lux", page.locator("#mep-out-lux").inner_text())
                    self.assertIn("15 l/s", page.locator("#mep-out-extract").inner_text())
                    self.assertIn("IPX4", page.locator("#mep-ip-panel").inner_text())
                    self.assertIn("IPX7", page.locator("#mep-ip-panel").inner_text())
                    self.assertIn("3.0 m", page.locator("#mep-ip-panel").inner_text())
                    self.assertIn("IPX4", page.locator("#mep-out-ip-verdict").inner_text())
                    self.assertIn("COMMISSION A QUALIFIED ELECTRICIAN AND PLUMBER", page.locator("#mep-brief-out").inner_text())

                    # Visual Polish Fixes A, B & C assertions
                    fix_a = page.evaluate(
                        """() => {
                            const host = document.getElementById('mep-svg-host');
                            const label = Array.from(host.querySelectorAll('text')).find(t => t.textContent.includes('Z0/Z1 IPX4'));
                            const circles = Array.from(host.querySelectorAll('circle'));
                            if (!label) return { found: false };
                            const lr = label.getBoundingClientRect();
                            const overlaps = circles.some(c => {
                                const cr = c.getBoundingClientRect();
                                return !(lr.right < cr.left || lr.left > cr.right || lr.bottom < cr.top || lr.top > cr.bottom);
                            });
                            return { found: true, anchor: label.getAttribute('text-anchor'), overlaps };
                        }"""
                    )
                    self.assertTrue(fix_a["found"], "Missing Z0/Z1 IPX4 SVG text label")
                    self.assertEqual(fix_a["anchor"], "start")
                    self.assertFalse(fix_a["overlaps"], "Z0/Z1 IPX4 label overlaps an LED downlight circle")

                    self.assertIsNotNone(page.locator("#mep-brief-code").get_attribute("data-no-copy"))
                    self.assertEqual(page.locator("#mep-brief-code").locator("..").locator(".copy-btn").count(), 0)
                    for anchor_id in ("consents-screener", "mep-calculator", "budget-estimator", "floor-plan-tracer", "prompt-builder"):
                        smt = page.evaluate(f"getComputedStyle(document.getElementById({anchor_id!r})).scrollMarginTop")
                        self.assertEqual(smt, "84px", f"Unexpected scroll-margin-top on #{anchor_id}: {smt}")

                    mep_overflow_desktop = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                    self.assertLessEqual(mep_overflow_desktop, 1, f"Tool 5 desktop overflow: {mep_overflow_desktop}px")

                    # Check Tool 5 Bathroom wet-zone state also has <= 1 px overflow at 375px mobile width
                    page.set_viewport_size({"width": 375, "height": 812})
                    mep_overflow_mobile = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                    self.assertLessEqual(mep_overflow_mobile, 1, f"Tool 5 mobile overflow at 375px: {mep_overflow_mobile}px")
                    page.set_viewport_size({"width": 1440, "height": 900})

                    # 2G. Tool 6: UK Permitted Development, Party Wall & US Permit Pre-Screener (#consents-screener)
                    page.goto(base + "/playground/#consents-screener", wait_until="networkidle")
                    self.assertIn(
                        "Pre-screening guide only, not legal or statutory planning advice",
                        page.locator("#consents-screener").inner_text(),
                    )
                    self.assertEqual(page.locator("#cs-verdict-pill").inner_text().strip(), "Likely Permitted Development")
                    self.assertIn("Not triggered", page.locator("#cs-party-wall-pill").inner_text())

                    # Raise rear extension depth from 3.5 m to 5.5 m -> Prior Approval (42-day scheme)
                    page.locator("#cs-ext-depth").fill("5.5")
                    page.locator("#cs-ext-depth").dispatch_event("input")
                    self.assertEqual(page.locator("#cs-verdict-pill").inner_text().strip(), "Prior Approval (42-day scheme)")

                    # Enable Listed Building + Party Wall cutting -> Listed Building Consent + Sec 2 triggered
                    page.check("#cs-con-listed")
                    page.check("#cs-con-party-wall")
                    self.assertEqual(page.locator("#cs-verdict-pill").inner_text().strip(), "Listed Building Consent Required")
                    self.assertIn("Triggered: 2 months notice (Sec 2)", page.locator("#cs-party-wall-pill").inner_text())
                    self.assertIsNotNone(page.locator("#consents-brief-code").get_attribute("data-no-copy"))
                    self.assertEqual(page.locator("#consents-brief-code").locator("..").locator(".copy-btn").count(), 0)
                    self.assertIn("Listed Building Consent Required", page.locator("#consents-brief-out").inner_text())
                    self.assertIn("Triggered: 2 months notice (Sec 2)", page.locator("#consents-brief-out").inner_text())

                    cs_overflow_1440 = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                    self.assertLessEqual(cs_overflow_1440, 1, f"Tool 6 desktop (1440px) overflow: {cs_overflow_1440}px")
                    page.set_viewport_size({"width": 375, "height": 812})
                    cs_overflow_375 = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                    self.assertLessEqual(cs_overflow_375, 1, f"Tool 6 mobile (375px) overflow: {cs_overflow_375}px")

                    # Check US IRC mode resets Party Wall to N/A and shows IRC/NEC/IPC/IECC codes
                    page.set_viewport_size({"width": 1280, "height": 860})
                    page.uncheck("#cs-con-listed")
                    page.select_option("#cs-jurisdiction", "us_irc")
                    self.assertIn("N/A in Scotland or US", page.locator("#cs-party-wall-pill").inner_text())
                    self.assertIn("IRC", page.locator("#cs-reg-badges").inner_text())

                    # 3. Live Interactive 3D Gallery switcher (3D iframe + Blender 5.3 Studio Cutaway + 2D SVG + Ergonomics scorecard & IFC4 downloads)
                    page.goto(base + "/3d-gallery/", wait_until="networkidle")
                    self.assertIn("Maple Cottage", page.locator("#gal-title").inner_text())
                    self.assertEqual(page.locator("#gal-dl-ifc").get_attribute("href"), "maple-cottage.ifc")
                    self.assertEqual(page.locator("#gal-dl-cutaway").get_attribute("href"), "maple-cottage/cutaway.webp")
                    self.assertIn("Opens in FreeCAD BIM, Revit, ArchiCAD", page.locator("#gal-ifc-meta").inner_text())
                    self.assertTrue(page.locator("#gallery-3d-frame").get_attribute("src").endswith("maple-cottage/viewer_3d.html"))

                    # 3A. Studio Cutaway (Blender 5.3) tab switches cleanly and renders crisp 1280px WebP
                    page.click("#gal-tab-cutaway")
                    self.assertFalse(page.locator("#gal-panel-cutaway").is_hidden())
                    self.assertTrue(page.locator("#gallery-cutaway-img").get_attribute("src").endswith("maple-cottage/cutaway.webp"))
                    page.wait_for_function(
                        "() => { const img = document.getElementById('gallery-cutaway-img'); return Boolean(img && img.complete && img.naturalWidth > 0); }",
                        timeout=4000,
                    )
                    cut_nat_w = page.evaluate("document.getElementById('gallery-cutaway-img').naturalWidth")
                    self.assertEqual(cut_nat_w, 1280)

                    page.click('.gallery-pill[data-gallery-pick="maple-cottage-fixed"]')
                    self.assertEqual(page.locator("#gal-dl-ifc").get_attribute("href"), "maple-cottage-fixed.ifc")
                    self.assertEqual(page.locator("#gal-dl-cutaway").get_attribute("href"), "maple-cottage-fixed/cutaway.webp")
                    self.assertTrue(page.locator("#gallery-cutaway-img").get_attribute("src").endswith("maple-cottage-fixed/cutaway.webp"))
                    page.wait_for_function(
                        "() => { const img = document.getElementById('gallery-cutaway-img'); return Boolean(img && img.complete && img.naturalWidth > 0); }",
                        timeout=4000,
                    )
                    self.assertTrue(page.locator("#gallery-3d-frame").get_attribute("src").endswith("maple-cottage-fixed/viewer_3d.html"))
                    self.assertTrue(page.locator("#gal-dl-freecad").get_attribute("href").endswith("maple-cottage-fixed/build_freecad.py"))
                    self.assertIn("FITS", page.locator("#gal-kpi-route").inner_text())
                    page.click('.gallery-pill[data-gallery-pick="brooklyn-brownstone"]')
                    self.assertIn("Brooklyn Brownstone", page.locator("#gal-title").inner_text())
                    self.assertIn("sq ft", page.locator("#gal-kpi-area").inner_text())
                    page.click("#gal-tab-2d")
                    self.assertFalse(page.locator("#gal-panel-2d").is_hidden())
                    self.assertTrue(page.locator("#gallery-2d-img").get_attribute("src").endswith("brooklyn-brownstone/plan.svg"))

                    # 3B. Accessible Bathroom (100 / 100 livability score + Ergonomics tab + ergonomics.svg download)
                    page.click('.gallery-pill[data-gallery-pick="accessible-bathroom"]')
                    self.assertEqual(page.locator("#gal-kpi-livability").inner_text().strip(), "100 / 100")
                    page.click("#gal-tab-ergo")
                    self.assertFalse(page.locator("#gal-panel-ergo").is_hidden())
                    self.assertTrue(page.locator("#gallery-ergo-img").get_attribute("src").endswith("accessible-bathroom/ergonomics.svg"))
                    self.assertTrue(page.locator("#gal-dl-ergo").get_attribute("href").endswith("accessible-bathroom/ergonomics.svg"))
                    self.assertIn("1,961 mm", page.locator("#gal-ergo-findings").inner_text())

                    # 3C. Willow Terrace (92 / 100 livability score + glazing thermal advisory)
                    page.click('.gallery-pill[data-gallery-pick="willow-terrace"]')
                    self.assertEqual(page.locator("#gal-kpi-livability").inner_text().strip(), "92 / 100")
                    self.assertTrue(page.locator("#gallery-ergo-img").get_attribute("src").endswith("willow-terrace/ergonomics.svg"))
                    willow_findings = page.locator("#gal-ergo-findings").inner_text()
                    self.assertIn("Glazing ratio", willow_findings)
                    self.assertIn("70.9%", willow_findings)

                    # 4. Orchard Fold 8,760-hour explorer
                    page.goto(base + "/case-studies/orchard-fold/", wait_until="networkidle")
                    page.click('[data-case-key="Original"]')
                    self.assertEqual(page.locator("[data-kpi-peak]").inner_text(), "67.2 °C")
                    self.assertEqual(page.locator('[data-season-val="Summer"]').inner_text(), "11.5%")
                    page.click('[data-case-key="All-season design"]')
                    self.assertEqual(page.locator("[data-kpi-peak]").inner_text(), "25.0 °C")
                    self.assertEqual(page.locator('[data-season-val="Summer"]').inner_text(), "100.0%")

                    # 5. Guides search filter across all 23 guides
                    page.goto(base + "/guides/", wait_until="networkidle")
                    self.assertIn("Showing 23 of 23", page.locator("[data-guide-count]").inner_text())
                    page.fill("[data-guide-search]", "EnergyPlus")
                    self.assertNotIn("Showing 23", page.locator("[data-guide-count]").inner_text())

                    # 6. Legacy redirect preserving hash
                    page.goto(base + "/library.html#downloads", wait_until="networkidle")
                    self.assertTrue(page.url.endswith("/case-studies/alder-cottage/#downloads"), page.url)

                    self.assertEqual(interactive_errors, [], f"Uncaught JS errors during interactive checks: {interactive_errors}")
                    ctx.close()
                finally:
                    browser.close()
        finally:
            server.shutdown()
            server.server_close()

    def test_performance_budget_webp_async_fonts_and_no_eager_video(self) -> None:
        # 1. Heavy raw PNGs must have dramatically compressed WebP display and thumbnail variants
        for rel, max_full_kb, max_thumb_kb in (
            ("orchard/concept", 230, 100),
            ("orchard/camera", 160, 80),
            ("alder/library-concept", 180, 90),
            ("alder/library-camera", 160, 80),
            ("assets/ryecroft/cons-photo", 140, 70),
            ("assets/ryecroft/cons-cad", 120, 60),
        ):
            full_p = self.site_dir / f"{rel}.webp"
            thumb_p = self.site_dir / f"{rel}-thumb.webp"
            self.assertTrue(full_p.is_file(), f"Missing WebP display image: {full_p}")
            self.assertTrue(thumb_p.is_file(), f"Missing WebP thumbnail: {thumb_p}")
            self.assertLess(full_p.stat().st_size, max_full_kb * 1024, f"{rel}.webp too large")
            self.assertLess(thumb_p.stat().st_size, max_thumb_kb * 1024, f"{rel}-thumb.webp too large")

        # 2. All canonical pages use WebP/SVG for displayed images with async decoding and non-blocking fonts
        img_tag_re = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
        src_re = re.compile(r'\bsrc="([^"]+)"', re.IGNORECASE)
        for rel_path in CANONICAL_REL_PATHS:
            html = (self.site_dir / rel_path).read_text(encoding="utf-8")
            # Non-blocking Google Fonts (media="print" onload)
            self.assertIn('media="print" onload="this.media=\'all\'"', html, f"Render-blocking font stylesheet on {rel_path}")
            for tag in img_tag_re.findall(html):
                self.assertIn('decoding="async"', tag, f"Missing decoding=async on {rel_path}: {tag}")
                m = src_re.search(tag)
                if m:
                    src = m.group(1)
                    self.assertFalse(
                        re.search(r"\.(png|jpe?g)(?:[?#]|$)", src, re.IGNORECASE),
                        f"Unoptimised raster image referenced in <img> on {rel_path}: {src}",
                    )

        # 3. Orchard Fold video must not eagerly preload megabytes of MP4 and must use WebP poster
        orch_html = (self.site_dir / "case-studies" / "orchard-fold" / "index.html").read_text(encoding="utf-8")
        self.assertIn('preload="none"', orch_html)
        self.assertIn('poster="../../orchard/concept.webp"', orch_html)

        # 4. Homepage preloads its LCP WebP image and CSS is minified without backdrop-filter blur
        home_html = (self.site_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn('rel="preload" as="image" href="assets/ryecroft/cons-cad.webp"', home_html)
        built_css = (self.site_dir / "assets" / "style.css").read_text(encoding="utf-8")
        self.assertNotIn("backdrop-filter", built_css)
        self.assertIn("contain: layout style", built_css)
        src_css = (ROOT / "site" / "assets" / "style.css").read_text(encoding="utf-8")
        self.assertLess(len(built_css), len(src_css) * 0.85, "CSS minifier did not shrink style.css as expected")


if __name__ == "__main__":
    unittest.main()
