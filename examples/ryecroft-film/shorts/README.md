# Room by Room launch shorts

Deterministic, pure-Python short-film generator for the Ryecroft example house. [render_shorts.py](render_shorts.py) builds two publication-ready 1080p MP4 cuts (a 16:9 landscape teaser and a 9:16 vertical short) from the verified tool outputs committed under [../film/assets/](../film/assets/), together with a synthesised 48 kHz stereo soundtrack at 95 BPM and 4x3 timestamped QA contact sheets decoded directly from the encoded MP4 files.

Rendered MP4 files, WAV tracks and contact sheets are never committed to Git. Write them to an external media directory such as `C:\work\media\room-by-room-launch\`.

## Outputs

| File | Resolution & rate | Length | Target feeds |
| --- | --- | --- | --- |
| `room-by-room-teaser-16x9.mp4` | 1920 x 1080, 30 fps (`yuv420p`, H.264 + AAC 192k, `faststart`) | ~34.4 s | X, LinkedIn, Hacker News, YouTube |
| `room-by-room-short-9x16.mp4` | 1080 x 1920, 30 fps (`yuv420p`, H.264 + AAC 192k, `faststart`) | ~32.2 s | YouTube Shorts, Instagram Reels, vertical X and LinkedIn |
| `teaser-16x9-contact.png` | 4x3 timestamped frame grid decoded from the 16:9 MP4 | 12 frames | Motion, framing and typography QA |
| `short-9x16-contact.png` | 4x3 timestamped frame grid decoded from the 9:16 MP4 | 12 frames | Mobile safe-zone, wipe and typography QA |

## Brand and truth alignment

Every colour token, font role, figure and caveat follows [brand.md](../../../skills/room-by-room-film/references/brand.md), [truth-and-privacy.md](../../../skills/room-by-room-film/references/truth-and-privacy.md) and [RUN-FIGURES.md](../RUN-FIGURES.md):

- **Palette and mark:** Warm paper `#f3f1eb`, deep forest green `#163c32`, accent pine `#205d48`, warm amber `#d9a441` (trial flag), sage `#c9d4ce` (AI concept flag), and the geometric floor-plan mark from [room-by-room.svg](../../../docs/brand/room-by-room.svg) with an animated door swing. Real tool outputs keep their original colours.
- **Type:** Windows system fonts (`Georgia Bold`, `Segoe UI`, `Consolas`) with cross-platform fallbacks when rendered elsewhere.
- **Verified visuals only:** All imagery comes straight from `examples/ryecroft-film/film/assets/` (`existing-plan.jpg`, `proposed-plan.jpg`, `fem.jpg`, `trees.jpg`, `comfort.jpg`, `after.jpg`, `cons-cad.jpg`, `cons-blender.jpg`, `cons-photo.jpg`, `CAM-DINING-01.jpg` and `pack-start.jpg`).
- **Verified figures and explicit limits:**
  - `756 mm -> 895 mm doorway` (`825 mm` needed to be sure; FreeCAD MCP + Shapely).
  - `2.30 / 2.51 mm trial beam` (`203 x 133 UB`, `59 MPa` mid-span; PyNite + CalculiX FEM), flagged `TRIAL CASE · For a structural engineer`.
  - `18 m trees · 15:40 to 16:30` low-sun glare check (QGIS + pvlib, Environment Agency LiDAR OGL v3.0).
  - `35 °C -> 29 °C · 39% -> 90% comfort` (`85 h -> 8 h` above `28 °C`, `16 °C` winter average heated, about `1,630 kWh/yr`; EnergyPlus).
  - `0.005 mm CAD-to-Blender transfer` across `45` IFC4 objects, `54 parametric assets` in the toolkit catalogue, and `20 items placed` at verified scale (`3.65 m` dining room).
  - The conservatory concept render (`cons-photo.jpg`) is explicitly labelled `AI concept photo` and checked against its Blender camera (`cons-blender.jpg`) and FreeCAD model (`cons-cad.jpg`).
  - Nothing in either short is a survey, a structural design or a compliance check. Ryecroft is a fictional example house; see [the Ryecroft Road film README](../README.md) for full data and tool credits.

## Sound

The soundtrack is synthesised deterministically in pure Python (`wave` and `math`) at 48 kHz stereo in D major at 95 BPM (warm marimba pulse, electric-piano harmony, soft sub-bass, subtle drafting ticks locked to cuts and wipes, and a closing D add9 chord), then mastered through FFmpeg to `-14.0 LUFS` with true peak well below `-1 dBTP` and encoded as AAC 192k.

## Render locally

Requirements: Python 3.10+, Pillow (`PIL`), and an FFmpeg binary with `libx264` and `aac` encoders.

The script checks `--ffmpeg`, `FFMPEG_BINARY`, `ffmpeg` on `PATH`, `imageio-ffmpeg` (if installed), and Playwright's bundled `ms-playwright/ffmpeg-*/ffmpeg*`. Note that Playwright's minimal FFmpeg build only includes VP9/WebM encoders; if no full FFmpeg is on `PATH`, run via `uv` with `imageio-ffmpeg`:

```sh
uv run --no-project --with pillow --with imageio-ffmpeg \
  python examples/ryecroft-film/shorts/render_shorts.py \
  --out C:\work\media\room-by-room-launch
```

Useful flags:

- `--format 16x9` or `--format 9x16` to render a single aspect ratio (default: `both`).
- `--ffmpeg <path>` to point at a specific FFmpeg executable.
- `--no-contact-sheets` to skip extracting the 4x3 PNG QA sheets.
