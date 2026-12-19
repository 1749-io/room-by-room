"""Packaging, PyPI wheel, MCP Registry, Smithery and bundled data tests."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest import mock
import zipfile

from room_by_room import _pkgdata

REPO_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_VERSION = "2.3.0"
EXPECTED_DEMO_SPECS = {
    "accessible-bathroom.json",
    "brooklyn-brownstone.json",
    "maple-cottage.json",
    "maple-cottage-fixed.json",
    "studio-flat-loft.json",
    "willow-terrace.json",
}
EXPECTED_TEMPLATE_FILES = {
    "room.md",
    "activity-positions.csv",
    "decorator-finishes.csv",
    "finish-checks.csv",
    "layout-checks.csv",
    "route-journeys.csv",
}
EXPECTED_HOUSE_TEMPLATE_FILES = {
    "README.md",
    "CHECKLIST.md",
    "brief.md",
    "budget.csv",
    "cad-assumptions.csv",
    "decisions.md",
    "exterior-views.csv",
    "programme.csv",
    "shopping.csv",
    "sources.csv",
    "survey-returns.csv",
}


def _load_yaml_optional(path: Path) -> dict | None:
    if importlib.util.find_spec("yaml") is None:
        return None
    import yaml

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else None


def _stage_clean_package_source(dst: Path) -> None:
    """Copy package source inputs into an isolated temp directory with decoy private files."""
    ignore_pycache = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo")
    for filename in ("pyproject.toml", "README.md", "LICENSE", "house.py"):
        shutil.copy2(REPO_ROOT / filename, dst / filename)
    shutil.copytree(REPO_ROOT / "room_by_room", dst / "room_by_room", ignore=ignore_pycache)
    shutil.copytree(REPO_ROOT / "tools", dst / "tools", ignore=ignore_pycache)
    shutil.copytree(
        REPO_ROOT / "skills" / "blender-interiors" / "scripts" / "room_assets",
        dst / "skills" / "blender-interiors" / "scripts" / "room_assets",
        ignore=ignore_pycache,
    )
    shutil.copytree(
        REPO_ROOT / "examples" / "parametric-demo",
        dst / "examples" / "parametric-demo",
        ignore=ignore_pycache,
    )
    shutil.copytree(REPO_ROOT / "templates", dst / "templates", ignore=ignore_pycache)
    shutil.copytree(REPO_ROOT / "docs" / "brand", dst / "docs" / "brand", ignore=ignore_pycache)

    # Plant decoy private and non-bundled files to prove they never leak into the wheel.
    (dst / "houses").mkdir(exist_ok=True)
    (dst / "houses" / "private-house.json").write_text('{"secret": true}\n', encoding="utf-8")
    (dst / ".env").write_text("SECRET_TOKEN=do-not-ship\n", encoding="utf-8")
    renders_dir = dst / "examples" / "parametric-demo" / "renders"
    renders_dir.mkdir(exist_ok=True)
    (renders_dir / "decoy-render.png").write_bytes(b"\x89PNG\r\n\x1a\ndecoy")


class PackagingMetadataTests(unittest.TestCase):
    def test_pyproject_metadata_and_scripts(self):
        pyproject_path = REPO_ROOT / "pyproject.toml"
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))

        project = data["project"]
        self.assertEqual(project["name"], "room-by-room")
        self.assertEqual(project["version"], EXPECTED_VERSION)
        self.assertEqual(project["dependencies"], [])
        self.assertEqual(project["license"], "MIT")
        self.assertEqual(project["requires-python"], ">=3.11")

        keywords = set(project["keywords"])
        for kw in ("ifc4", "bim", "mcp-server", "renovations", "floor-plan", "freecad", "blender"):
            self.assertIn(kw, keywords)

        urls = project["urls"]
        for key in ("Homepage", "Repository", "Documentation", "Issues", "Changelog"):
            self.assertIn(key, urls)
            self.assertTrue(urls[key].startswith("https://"), f"{key} must be HTTPS: {urls[key]}")

        scripts = project["scripts"]
        self.assertEqual(scripts["room-by-room"], "room_by_room.cli:main")
        self.assertEqual(scripts["room-by-room-mcp"], "room_by_room.mcp_server:main")

        extras = project["optional-dependencies"]
        for extra_name in ("routes", "packs", "dev", "all"):
            self.assertIn(extra_name, extras)
            self.assertGreater(len(extras[extra_name]), 0)

        setuptools_cfg = data["tool"]["setuptools"]
        self.assertIn("house", setuptools_cfg["py-modules"])
        self.assertFalse(setuptools_cfg["include-package-data"])
        package_dir = setuptools_cfg["package-dir"]
        self.assertEqual(
            package_dir["room_by_room._bundled.room_assets"],
            "skills/blender-interiors/scripts/room_assets",
        )
        self.assertEqual(
            package_dir["room_by_room._bundled.examples"],
            "examples/parametric-demo",
        )
        self.assertEqual(
            package_dir["room_by_room._bundled.templates"],
            "templates",
        )

    def test_server_json_matches_mcp_registry_schema(self):
        pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        server_path = REPO_ROOT / "server.json"
        self.assertTrue(server_path.is_file(), "server.json must exist at repository root")
        server = json.loads(server_path.read_text(encoding="utf-8"))

        self.assertEqual(
            server["$schema"],
            "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json",
        )
        self.assertEqual(server["name"], "io.github.1749-io/room-by-room")
        self.assertRegex(server["name"], r"^[a-zA-Z0-9.-]+/[a-zA-Z0-9._-]+$")
        self.assertEqual(server["title"], "Room by Room")
        self.assertEqual(server["version"], pyproject["project"]["version"])
        self.assertTrue(1 <= len(server["description"]) <= 100, "MCP Registry schema caps description at 100 chars")
        self.assertEqual(server["websiteUrl"], "https://roombyroom.1749.io/")

        repo = server["repository"]
        self.assertEqual(repo["url"], "https://github.com/1749-io/room-by-room")
        self.assertEqual(repo["source"], "github")

        packages = server["packages"]
        self.assertIsInstance(packages, list)
        self.assertGreaterEqual(len(packages), 1)
        pypi_pkgs = [p for p in packages if p.get("registryType") == "pypi"]
        self.assertEqual(len(pypi_pkgs), 1)
        pkg = pypi_pkgs[0]
        self.assertEqual(pkg["identifier"], "room-by-room")
        self.assertEqual(pkg["version"], pyproject["project"]["version"])
        self.assertEqual(pkg["runtimeHint"], "uvx")
        self.assertEqual(pkg["transport"], {"type": "stdio"})
        self.assertTrue(
            any(arg.get("type") == "positional" and arg.get("value") == "mcp" for arg in pkg.get("packageArguments", [])),
            "PyPI package must pass positional 'mcp' argument so `uvx room-by-room mcp` starts the MCP server",
        )

        pub_meta = server["_meta"]["io.modelcontextprotocol.registry/publisher-provided"]
        self.assertEqual(pub_meta["license"], "MIT")
        self.assertEqual(pub_meta["command"], "room-by-room-mcp")

    def test_smithery_yaml_structure(self):
        smithery_path = REPO_ROOT / "smithery.yaml"
        self.assertTrue(smithery_path.is_file(), "smithery.yaml must exist at repository root")
        raw = smithery_path.read_text(encoding="utf-8")
        self.assertIn("startCommand:", raw)
        self.assertIn("type: stdio", raw)
        self.assertIn("room_by_room.mcp_server", raw)

        parsed = _load_yaml_optional(smithery_path)
        if parsed is not None:
            start = parsed["startCommand"]
            self.assertEqual(start["type"], "stdio")
            schema = start["configSchema"]
            self.assertEqual(schema["type"], "object")
            self.assertFalse(schema.get("required"), "Zero-config MCP server should have no required secrets")
            self.assertIn("room_by_room.mcp_server", start["commandFunction"])

    def test_publish_pypi_workflow(self):
        wf_path = REPO_ROOT / ".github" / "workflows" / "publish-pypi.yml"
        self.assertTrue(wf_path.is_file(), "publish-pypi.yml must exist")
        raw = wf_path.read_text(encoding="utf-8")

        self.assertIn("id-token: write", raw)
        self.assertIn("skip-existing: true", raw)
        self.assertIn("twine check", raw)
        self.assertIn("room-by-room", raw)
        self.assertIn("doctor", raw)
        self.assertIn("assets", raw)

        # Every `uses:` action must be pinned to a 40-char commit SHA.
        uses_refs = re.findall(r"^\s*-?\s*uses:\s*([^\s#]+)", raw, flags=re.MULTILINE)
        self.assertGreaterEqual(len(uses_refs), 3)
        for ref in uses_refs:
            self.assertRegex(
                ref,
                r"^[^@]+@[0-9a-f]{40}$",
                f"GitHub Action must be pinned to a full 40-char commit SHA: {ref}",
            )

        # Reuse exact pinned checkout and setup-python SHAs from checks.yml.
        checks_raw = (REPO_ROOT / ".github" / "workflows" / "checks.yml").read_text(encoding="utf-8")
        for action_prefix in ("actions/checkout@", "actions/setup-python@"):
            checks_match = re.search(rf"{re.escape(action_prefix)}[0-9a-f]{{40}}", checks_raw)
            self.assertIsNotNone(checks_match)
            self.assertIn(checks_match.group(0), raw)

        parsed = _load_yaml_optional(wf_path)
        if parsed is not None:
            triggers = parsed.get("on", parsed.get(True))
            self.assertIn("release", triggers)
            self.assertIn("published", triggers["release"]["types"])
            self.assertIn("workflow_dispatch", triggers)
            publish_job = parsed["jobs"]["publish"]
            self.assertEqual(publish_job["permissions"]["id-token"], "write")
            env = publish_job["environment"]
            env_name = env["name"] if isinstance(env, dict) else env
            self.assertEqual(env_name, "pypi")

    def test_no_em_dashes_in_packaging_files(self):
        targets = (
            REPO_ROOT / "pyproject.toml",
            REPO_ROOT / ".github" / "workflows" / "publish-pypi.yml",
            REPO_ROOT / "server.json",
            REPO_ROOT / "smithery.yaml",
            REPO_ROOT / "room_by_room" / "_pkgdata.py",
            REPO_ROOT / "tests" / "test_packaging.py",
        )
        for path in targets:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("\u2014", text, f"Em dash found in {path}")


class PkgDataTests(unittest.TestCase):
    def test_repo_checkout_locators(self):
        self.assertTrue(_pkgdata.is_repo_checkout())

        cat_path = _pkgdata.find_asset_catalogue()
        self.assertTrue(cat_path.is_file())
        catalogue = json.loads(cat_path.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(catalogue["assets"]), 54)

        scripts_dir = _pkgdata.find_room_assets_scripts_dir()
        self.assertTrue((scripts_dir / "room_assets" / "catalogue.json").is_file())

        examples_dir = _pkgdata.find_parametric_examples_dir()
        found_specs = {p.name for p in examples_dir.glob("*.json")}
        self.assertTrue(EXPECTED_DEMO_SPECS.issubset(found_specs), f"Missing specs: {EXPECTED_DEMO_SPECS - found_specs}")

        templates_dir = _pkgdata.find_templates_dir()
        for name in EXPECTED_TEMPLATE_FILES:
            self.assertTrue((templates_dir / name).is_file(), f"Missing template: {name}")
        for name in EXPECTED_HOUSE_TEMPLATE_FILES:
            self.assertTrue((templates_dir / "house" / name).is_file(), f"Missing house template: {name}")

        brand_svg = _pkgdata.find_brand_svg()
        self.assertIsNotNone(brand_svg)
        self.assertTrue(brand_svg.is_file())

    def test_bundled_wheel_fallback_and_missing_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_repo = root / "empty-site-packages"
            fake_repo.mkdir()
            fake_bundled = root / "site-packages" / "room_by_room" / "_bundled"
            (fake_bundled / "room_assets").mkdir(parents=True)
            (fake_bundled / "room_assets" / "catalogue.json").write_text('{"assets": {"chair": {}}}\n', encoding="utf-8")
            (fake_bundled / "examples").mkdir(parents=True)
            (fake_bundled / "examples" / "maple-cottage.json").write_text("{}\n", encoding="utf-8")
            (fake_bundled / "templates" / "house").mkdir(parents=True)
            (fake_bundled / "templates" / "room.md").write_text("# Room\n", encoding="utf-8")
            (fake_bundled / "templates" / "house" / "brief.md").write_text("# Brief\n", encoding="utf-8")
            (fake_bundled / "brand").mkdir(parents=True)
            (fake_bundled / "brand" / "room-by-room.svg").write_text("<svg/>\n", encoding="utf-8")

            with mock.patch.object(_pkgdata, "_REPO_ROOT", fake_repo), mock.patch.object(
                _pkgdata, "_BUNDLED_DIR", fake_bundled
            ):
                self.assertFalse(_pkgdata.is_repo_checkout())
                self.assertEqual(_pkgdata.find_asset_catalogue(), (fake_bundled / "room_assets" / "catalogue.json").resolve())
                self.assertEqual(_pkgdata.find_room_assets_scripts_dir(), fake_bundled.resolve())
                self.assertEqual(_pkgdata.find_parametric_examples_dir(), (fake_bundled / "examples").resolve())
                self.assertEqual(_pkgdata.find_templates_dir(), (fake_bundled / "templates").resolve())
                self.assertEqual(_pkgdata.find_brand_svg(), (fake_bundled / "brand" / "room-by-room.svg").resolve())

            missing_bundled = root / "missing"
            with mock.patch.object(_pkgdata, "_REPO_ROOT", fake_repo), mock.patch.object(
                _pkgdata, "_BUNDLED_DIR", missing_bundled
            ):
                with self.assertRaises(FileNotFoundError):
                    _pkgdata.find_asset_catalogue()
                with self.assertRaises(FileNotFoundError):
                    _pkgdata.find_room_assets_scripts_dir()
                with self.assertRaises(FileNotFoundError):
                    _pkgdata.find_parametric_examples_dir()
                with self.assertRaises(FileNotFoundError):
                    _pkgdata.find_templates_dir()
                self.assertIsNone(_pkgdata.find_brand_svg())


class IsolatedWheelBuildTests(unittest.TestCase):
    def test_real_isolated_wheel_build_and_runtime_import(self):
        has_setuptools = importlib.util.find_spec("setuptools") is not None
        uv_bin = shutil.which("uv")
        if not has_setuptools and not uv_bin:
            self.skipTest("Neither setuptools nor uv is available to build an isolated wheel")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src_dir = tmp_path / "src"
            dist_dir = tmp_path / "dist"
            src_dir.mkdir()
            dist_dir.mkdir()
            _stage_clean_package_source(src_dir)

            if has_setuptools:
                cmd = [
                    sys.executable,
                    "-m",
                    "pip",
                    "wheel",
                    "--no-deps",
                    "--no-build-isolation",
                    "--wheel-dir",
                    str(dist_dir),
                    str(src_dir),
                ]
            else:
                assert uv_bin is not None
                cmd = [uv_bin, "build", "--wheel", "--out-dir", str(dist_dir), str(src_dir)]

            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(
                proc.returncode,
                0,
                f"Wheel build failed ({cmd}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
            )

            wheels = list(dist_dir.glob("room_by_room-*.whl"))
            self.assertEqual(len(wheels), 1, f"Expected exactly 1 wheel in {dist_dir}, got {wheels}")
            wheel_path = wheels[0]

            with zipfile.ZipFile(wheel_path) as zf:
                names = set(zf.namelist())
                metadata_files = [n for n in names if n.endswith(".dist-info/METADATA")]
                self.assertEqual(len(metadata_files), 1)
                metadata_text = zf.read(metadata_files[0]).decode("utf-8")

            # Verify required code modules.
            for expected in (
                "house.py",
                "room_by_room/__init__.py",
                "room_by_room/_pkgdata.py",
                "room_by_room/cli.py",
                "room_by_room/mcp_server.py",
                "room_by_room/parametric/ifc4.py",
                "tools/house_pack.py",
            ):
                self.assertIn(expected, names, f"Wheel missing required module: {expected}")

            # Verify bundled runtime data assets.
            self.assertIn("room_by_room/_bundled/room_assets/catalogue.json", names)
            self.assertIn("room_by_room/_bundled/brand/room-by-room.svg", names)
            for spec_name in EXPECTED_DEMO_SPECS:
                self.assertIn(f"room_by_room/_bundled/examples/{spec_name}", names)
            for tpl_name in EXPECTED_TEMPLATE_FILES:
                self.assertIn(f"room_by_room/_bundled/templates/{tpl_name}", names)
            for house_tpl in EXPECTED_HOUSE_TEMPLATE_FILES:
                self.assertIn(f"room_by_room/_bundled/templates/house/{house_tpl}", names)

            # Verify zero private or non-bundled files leaked into the wheel.
            forbidden_prefixes = ("houses/", ".env", ".ssh/", "private-backups/", "backups/")
            for member in names:
                lower = member.lower()
                for bad in forbidden_prefixes:
                    self.assertFalse(
                        lower.startswith(bad) or f"/{bad}" in lower,
                        f"Private path leaked into wheel: {member}",
                    )
                self.assertFalse(lower.endswith((".fcstd", ".blend", ".png")), f"Unexpected binary in wheel: {member}")
                self.assertNotIn("/renders/", lower, f"Untracked render leaked into wheel: {member}")

            # Verify version and zero mandatory dependencies in wheel METADATA.
            self.assertIn(f"Version: {EXPECTED_VERSION}", metadata_text)
            for line in metadata_text.splitlines():
                if line.startswith("Requires-Dist:"):
                    self.assertIn("extra ==", line, f"Unexpected mandatory dependency in wheel METADATA: {line}")

            # Extract the wheel into an isolated site directory outside the repo and smoke-test it
            # using `python -I` (excluding venv site-packages) to prove zero mandatory dependencies.
            site_dir = tmp_path / "isolated-site"
            outside_cwd = tmp_path / "outside-cwd"
            site_dir.mkdir()
            outside_cwd.mkdir()
            with zipfile.ZipFile(wheel_path) as zf:
                zf.extractall(site_dir)

            resolved_site = str(site_dir.resolve())
            smoke_script = (
                "import json, sys\n"
                "from pathlib import Path\n"
                f"sys.path.insert(0, {resolved_site!r})\n"
                "import house\n"
                "from room_by_room import _pkgdata, cli, mcp_server\n"
                "from room_by_room.parametric import ifc4\n"
                f"assert str(Path(_pkgdata.__file__).resolve()).startswith({resolved_site!r}), _pkgdata.__file__\n"
                f"assert str(Path(house.__file__).resolve()).startswith({resolved_site!r}), house.__file__\n"
                "assert not _pkgdata.is_repo_checkout(), 'Should detect wheel install, not repo checkout'\n"
                "cat = _pkgdata.find_asset_catalogue()\n"
                f"assert str(cat).startswith({resolved_site!r}), cat\n"
                "assert len(json.loads(cat.read_text(encoding='utf-8'))['assets']) >= 54\n"
                "ex = _pkgdata.find_parametric_examples_dir()\n"
                f"assert str(ex).startswith({resolved_site!r}), ex\n"
                "assert len(list(ex.glob('*.json'))) == 6\n"
                "tpl = _pkgdata.find_templates_dir()\n"
                f"assert str(tpl).startswith({resolved_site!r}), tpl\n"
                "assert (tpl / 'room.md').is_file() and (tpl / 'house' / 'brief.md').is_file()\n"
                "brand = _pkgdata.find_brand_svg()\n"
                f"assert brand is not None and str(brand).startswith({resolved_site!r}), brand\n"
                "print('ISOLATED_WHEEL_OK')\n"
            )
            smoke = subprocess.run(
                [sys.executable, "-I", "-c", smoke_script],
                cwd=outside_cwd,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                smoke.returncode,
                0,
                f"Isolated wheel smoke test failed:\nSTDOUT:\n{smoke.stdout}\nSTDERR:\n{smoke.stderr}",
            )
            self.assertIn("ISOLATED_WHEEL_OK", smoke.stdout)

            # Confirm `doctor --json` runs cleanly from the isolated wheel with zero third-party deps.
            doctor_script = (
                "import sys\n"
                f"sys.path.insert(0, {resolved_site!r})\n"
                "from room_by_room import cli\n"
                "cli.main(['doctor', '--json'])\n"
            )
            doc_proc = subprocess.run(
                [sys.executable, "-I", "-c", doctor_script],
                cwd=outside_cwd,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                doc_proc.returncode,
                0,
                f"Isolated wheel doctor failed:\nSTDOUT:\n{doc_proc.stdout}\nSTDERR:\n{doc_proc.stderr}",
            )
            doc_payload = json.loads(doc_proc.stdout)
            self.assertTrue(doc_payload["capabilities"]["room_by_room_mcp_server"])


if __name__ == "__main__":
    unittest.main()
