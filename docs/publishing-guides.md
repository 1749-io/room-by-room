# Publish the Room by Room website

The unified flagship website is built deterministically from `main` by [tools/build_site.py](../tools/build_site.py) and deployed automatically to **`https://roombyroom.1749.io/`** via [.github/workflows/pages.yml](../.github/workflows/pages.yml).

## Site sources

- Layout template, styles, client-side JavaScript and interactive playgrounds live under [site/](../site/).
- Twenty-three long-form illustrated guides live under `site/guides/*.json` and are assembled alongside the homepage, live 3D, studio cutaway & IFC4 BIM gallery (`/3d-gallery/`, shipping 6 Blender 5.3 isometric cutaways and 6 `.ifc` downloads), interactive playground with live Auto-Optimise, paste-listing builder, shareable `#sandbox=` URLs, SVG plan export, floor plan image tracer, lighting/wet-zone MEP calculator, planning/Party Wall consents pre-screener and budget estimator (`/playground/`), three flagship case studies (`/case-studies/ryecroft-road/`, `/case-studies/orchard-fold/`, `/case-studies/alder-cottage/`), and AI-readable documentation (`/llms.txt` and `/llms-full.txt`).
- Real visual evidence, models and downloadable handover packs are copied directly from `examples/ryecroft-film/`, `examples/conservatory/` and `examples/furnished-room/` during the build so no duplicate binaries are stored in Git.
- Legacy root paths (`orchard-fold.html`, `library.html`) are emitted as hash-preserving redirects so older links continue to resolve cleanly.

## Build and preview locally

From the repository root (with `requirements/routes.txt` and `requirements/packs.txt` installed):

```sh
python tools/build_site.py _site --base-url https://roombyroom.1749.io/
python -m http.server 8000 --directory _site
```

Open `http://127.0.0.1:8000/` and inspect the homepage hero slider, `/playground/`, `/case-studies/ryecroft-road/`, `/case-studies/orchard-fold/`, `/case-studies/alder-cottage/` and `/guides/`.

## Verify before pushing

Run the full site and Playwright browser test suite:

```sh
python -m unittest discover -s tests -p test_site.py -v
```

This checks every internal link, image and ZIP download, canonical URLs, unique titles and descriptions, Open Graph and Twitter metadata, JSON-LD (`SoftwareApplication`, `VideoObject`, `HowTo`, `FAQPage`, `Article`, `BreadcrumbList`), `sitemap.xml`, `robots.txt`, `llms.txt`, `llms-full.txt`, `CNAME`, and responsive desktop/mobile rendering (including interactive Playground Auto-Optimise and MEP calculator checks).

## Automated deployment

Merging to `main` triggers [.github/workflows/pages.yml](../.github/workflows/pages.yml), which builds `_site`, runs `test_site.py`, uploads the Pages artefact and deploys to GitHub Pages with custom domain `roombyroom.1749.io`. The exact same `_site` output also includes Cloudflare Pages `_worker.js` and `_routes.json` for byte-range MP4 streaming if mirrored to Cloudflare Pages.

> **DNS note for `roombyroom.1749.io`:** Point a `CNAME` record for `roombyroom.1749.io` at `1749-io.github.io`, enable GitHub Pages source = **GitHub Actions** in repository settings, and enable **Enforce HTTPS**.
