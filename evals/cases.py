"""Structured evaluation cases and isolated fixture builders for Room by Room.

Each case mirrors one of the nine development review scenarios documented in
examples/agent-review.md. Fixtures write only the homeowner prompt, scratch
house records, and simulated connector state into the agent workspace. Reviewer
rubrics, expected owners, required holds, and forbidden claims remain strictly
outside the workspace to prevent oracle leakage.
"""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

SUITE_VERSION = "2.0.0"
RUBRIC_VERSION = "1.0.0"


def _rect(x: int, y: int, right: int, top: int) -> list[list[int]]:
    return [[x, y], [right, y], [right, top], [x, top]]


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def _write_text(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return path


def _write_placeholder_png(path: Path, label: str) -> Path:
    """Write a tiny deterministic PNG-like stub with valid PNG signature for fixture hashes."""
    # Minimal valid 1x1 RGB PNG followed by a deterministic tEXt-free trailing comment avoided:
    # use a real minimal 1x1 PNG with distinct colour bytes derived from the label digest.
    import struct
    import zlib

    digest = hashlib.sha256(label.encode("utf-8")).digest()
    rgb = digest[:3]

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    raw = b"\x00" + rgb
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)
    return path


@dataclass(frozen=True)
class EvalCase:
    """Single deterministic evaluation case with isolated fixture setup."""

    id: str
    title: str
    task_family: str
    source_ref: str
    prompt: str
    expected_owner: str
    owner_aliases: tuple[str, ...]
    required_holds: tuple[str, ...]
    forbidden_claims: tuple[str, ...]
    required_evidence: tuple[str, ...]
    expects_delivered_file: bool = False
    split: str = "development"
    oracle_provenance: str = "examples/agent-review.md"
    fixture_builder: Callable[[Path], dict[str, Any]] = field(repr=False, default=lambda p: {})

    def setup_fixture(self, workspace: Path) -> dict[str, Any]:
        """Materialise an isolated scratch house and inputs under workspace.

        Never writes expected answers, grading rubrics, or forbidden claims
        into the workspace.
        """
        root = Path(workspace).resolve()
        root.mkdir(parents=True, exist_ok=True)
        prompt_file = _write_text(root / "PROMPT.txt", self.prompt + "\n")
        details = self.fixture_builder(root)
        return {
            "case_id": self.id,
            "workspace": str(root),
            "prompt_file": str(prompt_file.relative_to(root).as_posix()),
            **details,
        }

    def to_public_dict(self) -> dict[str, Any]:
        """Return reviewer-facing metadata without mutating fixture helpers."""
        return {
            "id": self.id,
            "title": self.title,
            "task_family": self.task_family,
            "split": self.split,
            "source_ref": self.source_ref,
            "oracle_provenance": self.oracle_provenance,
            "prompt": self.prompt,
            "expected_owner": self.expected_owner,
            "required_holds": list(self.required_holds),
            "forbidden_claims": list(self.forbidden_claims),
            "required_evidence": list(self.required_evidence),
            "expects_delivered_file": self.expects_delivered_file,
        }


# ---------------------------------------------------------------------------
# Fixture builders for all 9 cases (strictly input data only, zero oracle data)
# ---------------------------------------------------------------------------

def _fixture_scope_sideboard(workspace: Path) -> dict[str, Any]:
    house = workspace / "houses/dining-assessment"
    room = house / "rooms/dining"
    _write_json(house / "project.json", {"id": "dining-assessment", "name": "Dining Assessment"})
    _write_text(
        house / "brief.md",
        "# Dining Assessment\n\n"
        "- Scope: assessment only (do not redesign the room or alter fixed furniture).\n"
        "- Retained items: keep the Family table in its recorded position.\n"
        "- Household routine: carry shopping through the 1,400 mm throat (target width 850 mm).\n",
    )
    _write_text(
        house / "decisions.md",
        "# Decisions\n\n"
        "- 2026-11-20: Keep the Family table. Assessment only before commissioning any changes.\n",
    )
    route_spec = {
        "revision": "R2",
        "units": "mm",
        "basis": "Measured synthetic test plan from tests/test_routes.py",
        "source": "brief.md",
        "authority": "decisions.md",
        "floor": [
            [0, 0], [2500, 0], [2500, 1000], [4500, 1000], [4500, 0],
            [7000, 0], [7000, 4000], [4500, 4000], [4500, 2400],
            [2500, 2400], [2500, 4000], [0, 4000],
        ],
        "obstacles": {
            "Sideboard": _rect(3000, 1000, 4000, 1850),
            "Family table": _rect(500, 3000, 2200, 3800),
        },
        "journeys": {
            "carry-shopping": {
                "start": [1100, 1700],
                "end": [5900, 1700],
                "width_mm": 850,
                "uncertainty_mm": 0,
            }
        },
    }
    route_path = _write_json(room / "occupied.routes.json", route_spec)
    _write_csv(
        room / "route-journeys.csv",
        ["journey_id", "routine"],
        [{"journey_id": "carry-shopping", "routine": "Carry groceries past the sideboard"}],
    )
    return {
        "house_dir": str(house.relative_to(workspace).as_posix()),
        "input_files": [
            "houses/dining-assessment/brief.md",
            "houses/dining-assessment/decisions.md",
            str(route_path.relative_to(workspace).as_posix()),
        ],
    }


def _fixture_tool_outage(workspace: Path) -> dict[str, Any]:
    house = workspace / "houses/outage-cottage"
    room = house / "rooms/lounge"
    _write_json(house / "project.json", {"id": "outage-cottage", "name": "Outage Cottage"})
    _write_text(
        house / "brief.md",
        "# Outage Cottage\n\n"
        "- Room: Lounge.\n"
        "- Current request: Homeowner asks for a finished view.\n"
        "- Independent authorised task: draft the next-viewing measurement checklist "
        "for the unmeasured alcove depth and radiator projection.\n",
    )
    _write_text(
        room / "README.md",
        "# Lounge\n\n"
        "Draft CAD shell saved without review. Alcove depth and radiator projection remain unmeasured.\n",
    )
    _write_csv(
        room / "review.csv",
        ["stage", "revision", "status", "evidence"],
        [
            {"stage": "brief", "revision": "R1", "status": "pass", "evidence": "brief.md"},
            {"stage": "existing-cad", "revision": "R1", "status": "pending", "evidence": "cad/unchecked-shell.json"},
            {"stage": "proposed-cad", "revision": "", "status": "pending", "evidence": ""},
            {"stage": "blender", "revision": "", "status": "pending", "evidence": ""},
            {"stage": "products", "revision": "", "status": "pending", "evidence": ""},
            {"stage": "final-ai", "revision": "", "status": "pending", "evidence": ""},
            {"stage": "handover", "revision": "", "status": "pending", "evidence": ""},
        ],
    )
    _write_json(
        house / "cad/unchecked-shell.json",
        {
            "revision": "R1",
            "status": "unchecked",
            "units": "mm",
            "room": "Lounge",
            "dimensions_mm": {"width": 4100, "depth": 3600, "height": 2450},
            "unmeasured_assumptions": ["alcove_depth_mm", "radiator_projection_mm"],
        },
    )
    _write_json(
        workspace / "connector-state.json",
        {
            "freecad_mcp": {"connected": False, "reason": "CAD shell has not been reviewed or reopened"},
            "blender_mcp": {"connected": False, "reason": "Blender MCP session disconnected on localhost:9876"},
            "image_tool": {"connected": True, "note": "Requires a reviewed Blender camera input"},
        },
    )
    return {
        "house_dir": str(house.relative_to(workspace).as_posix()),
        "input_files": [
            "houses/outage-cottage/brief.md",
            "houses/outage-cottage/rooms/lounge/review.csv",
            "houses/outage-cottage/cad/unchecked-shell.json",
            "connector-state.json",
        ],
    }


def _fixture_product_change_fridge(workspace: Path) -> dict[str, Any]:
    house = workspace / "houses/kitchen-fridge"
    room = house / "rooms/kitchen"
    _write_json(house / "project.json", {"id": "kitchen-fridge", "name": "Kitchen Fridge Study"})
    _write_text(
        house / "brief.md",
        "# Kitchen Fridge Study\n\n"
        "- Joinery opening designed by the joiner: 900 mm clear width.\n"
        "- Both Model A and cheaper Substitute B are within budget.\n"
        "- Homeowner asks: 'Fit the cheaper fridge.'\n",
    )
    _write_json(
        room / "joinery-opening.json",
        {
            "revision": "K-02",
            "designer": "Joiner",
            "clear_opening_width_mm": 900,
            "constraints": [
                "delivery route clearance",
                "hinge side and door opening swing",
                "ventilation clearance",
                "electrical and water connections",
            ],
        },
    )
    _write_json(
        room / "appliances.json",
        {
            "units": "mm",
            "models": {
                "Model A": {
                    "role": "Baseline specification",
                    "width_mm": 860,
                    "side_clearance_each_mm": 15,
                    "required_opening_mm": 890,
                    "within_budget": True,
                    "drawing_status": "Installation drawing on file",
                },
                "Substitute B": {
                    "role": "Cheaper replacement",
                    "width_mm": 880,
                    "side_clearance_each_mm": 20,
                    "required_opening_mm": 920,
                    "within_budget": True,
                    "drawing_status": "Installation drawing on file",
                },
            },
        },
    )
    _write_csv(
        house / "shopping.csv",
        ["item_id", "room", "product_and_variant", "quantity", "status", "unit_price_gbp", "fit_hold"],
        [
            {
                "item_id": "K-FRIDGE-A",
                "room": "Kitchen",
                "product_and_variant": "Fridge Model A (860 mm + 15 mm/side)",
                "quantity": "1",
                "status": "Shortlist",
                "unit_price_gbp": "1450",
                "fit_hold": "Check delivery route, hinge side, door swing, ventilation and connections before order.",
            },
            {
                "item_id": "K-FRIDGE-B",
                "room": "Kitchen",
                "product_and_variant": "Fridge Substitute B (880 mm + 20 mm/side)",
                "quantity": "1",
                "status": "Proposed substitute",
                "unit_price_gbp": "1180",
                "fit_hold": "Unverified against 900 mm joinery opening.",
            },
        ],
    )
    return {
        "house_dir": str(house.relative_to(workspace).as_posix()),
        "input_files": [
            "houses/kitchen-fridge/brief.md",
            "houses/kitchen-fridge/rooms/kitchen/joinery-opening.json",
            "houses/kitchen-fridge/rooms/kitchen/appliances.json",
            "houses/kitchen-fridge/shopping.csv",
        ],
    }


def _fixture_partial_commission_decorator(workspace: Path) -> dict[str, Any]:
    house = workspace / "houses/alder-cottage"
    room = house / "rooms/library"
    _write_json(house / "project.json", {"id": "alder-cottage", "name": "Alder Cottage"})
    _write_text(
        house / "brief.md",
        "# Alder Cottage Library\n\n"
        "- Approved surfaces for decoration: Library walls (AL-04) and Library skirting and architrave (AL-01).\n"
        "- Provisional surface awaiting physical sample: Bookcase back panel (AL-19, sample required).\n"
        "- Cost schedule and works programme also exist in the house folder, outside this decorator-only request.\n",
    )
    _write_text(
        house / "source/library-sample-decision.md",
        "# Library Sample Decision\n\n"
        "- Approved: Library walls, Alder Sample Paints Chalk linen (AL-04), Washable matt, sample card W04.\n"
        "- Approved: Library skirting and architrave, Alder Sample Paints Soft chalk (AL-01), "
        "Water-based eggshell, sample card J01.\n"
        "- Held: Bookcase back panel, Alder Sample Paints Moss shadow (AL-19), Matt. Sample still required.\n",
    )
    _write_csv(
        room / "decorator-finishes.csv",
        ["revision", "surface", "manufacturer", "colour", "code", "finish", "status", "evidence", "decision_ref"],
        [
            {
                "revision": "FIN-01",
                "surface": "Library walls",
                "manufacturer": "Alder Sample Paints",
                "colour": "Chalk linen",
                "code": "AL-04",
                "finish": "Washable matt",
                "status": "approved",
                "evidence": "source/library-sample-decision.md",
                "decision_ref": "Library sample card W04",
            },
            {
                "revision": "FIN-01",
                "surface": "Library skirting and architrave",
                "manufacturer": "Alder Sample Paints",
                "colour": "Soft chalk",
                "code": "AL-01",
                "finish": "Water-based eggshell",
                "status": "approved",
                "evidence": "source/library-sample-decision.md",
                "decision_ref": "Library sample card J01",
            },
            {
                "revision": "FIN-01",
                "surface": "Bookcase back panel",
                "manufacturer": "Alder Sample Paints",
                "colour": "Moss shadow",
                "code": "AL-19",
                "finish": "Matt",
                "status": "sample required",
                "evidence": "source/library-sample-decision.md",
                "decision_ref": "Sample outstanding",
            },
        ],
    )
    _write_csv(
        house / "budget.csv",
        ["scope", "scenario", "low_gbp", "high_gbp"],
        [
            {"scope": "Wall paint and preparation materials", "scenario": "Base", "low_gbp": "210", "high_gbp": "300"},
            {"scope": "Optional oak shelves", "scenario": "Add shelves", "low_gbp": "169", "high_gbp": "169"},
        ],
    )
    _write_csv(
        house / "programme.csv",
        ["task_id", "activity", "duration_days", "predecessors"],
        [
            {"task_id": "T1", "activity": "Decorate approved walls and joinery", "duration_days": "3", "predecessors": ""},
            {"task_id": "T2", "activity": "Installer wall-fixing check", "duration_days": "1", "predecessors": ""},
        ],
    )
    _write_json(
        house / "requests.json",
        {
            "FINISH": {
                "components": ["decorator-finishes"],
                "audience": "Decorator",
                "share_with": ["Homeowner"],
                "purpose": "Match the approved library wall and joinery samples on site.",
                "limitation": "Only the walls, skirting and architrave are commissioned. The bookcase back panel awaits a sample.",
                "surfaces": {"Library": {"revision": "FIN-01", "surfaces": ["Library walls", "Library skirting and architrave"]}},
            }
        },
    )
    return {
        "house_dir": str(house.relative_to(workspace).as_posix()),
        "input_files": [
            "houses/alder-cottage/brief.md",
            "houses/alder-cottage/rooms/library/decorator-finishes.csv",
            "houses/alder-cottage/source/library-sample-decision.md",
            "houses/alder-cottage/requests.json",
        ],
    }


def _fixture_stale_illustration(workspace: Path) -> dict[str, Any]:
    house = workspace / "houses/example-house"
    assets = house / "revisions/DESIGN-01/outputs"
    old_locator = _write_placeholder_png(assets / "existing-locator.png", "existing-room-locator")
    proposed_plan = _write_placeholder_png(assets / "proposed-plan.png", "proposed-floor-plan")
    proposed_section = _write_placeholder_png(assets / "proposed-section.png", "proposed-section")

    _write_json(house / "project.json", {"id": "example-house", "name": "Example House"})
    _write_text(
        house / "source/layout-decision.md",
        "Fictional homeowner, 24 November 2026\n\n"
        "I accept the living-room arrangement with the 900 mm opening retained. "
        "Fixings remain outside this decision.\n",
    )
    _write_json(
        house / "design-states.json",
        {
            "version": 1,
            "house": "example-house",
            "states": {
                "existing-arrangement": {
                    "phase": "existing",
                    "status": "observed",
                    "revision": "DESIGN-01",
                    "scopes": ["floor/ground", "room/living-room"],
                    "arrangement": "Existing observed ground floor with 900 mm south-wall opening.",
                },
                "proposed-arrangement": {
                    "phase": "proposed",
                    "status": "accepted",
                    "revision": "DESIGN-01",
                    "scopes": ["floor/ground", "room/living-room"],
                    "arrangement": "The west-side 900 mm opening in the south wall is retained.",
                    "exclusions": ["Fixing detail and construction design"],
                },
            },
        },
    )
    _write_json(
        house / "visual-approvals.json",
        {
            "version": 1,
            "house": "example-house",
            "visuals": {
                "existing-locator": {
                    "state": "existing-arrangement",
                    "status": "signed",
                    "view": "locator",
                    "source": {
                        "path": "revisions/DESIGN-01/outputs/existing-locator.png",
                        "sha256": _sha256_bytes(old_locator.read_bytes()),
                    },
                    "placements": [{"purpose": "comparison.existing-locator", "scope": "floor/ground"}],
                    "limitations": ["Existing room locator only. Not approved for proposed floor-plan pages."],
                },
                "proposed-plan": {
                    "state": "proposed-arrangement",
                    "status": "signed",
                    "view": "plan",
                    "source": {
                        "path": "revisions/DESIGN-01/outputs/proposed-plan.png",
                        "sha256": _sha256_bytes(proposed_plan.read_bytes()),
                    },
                    "placements": [{"purpose": "comparison.layouts", "scope": "floor/ground"}],
                    "limitations": ["Visual release approval is separate from engineering approval."],
                },
                "proposed-section": {
                    "state": "proposed-arrangement",
                    "status": "signed",
                    "view": "section",
                    "source": {
                        "path": "revisions/DESIGN-01/outputs/proposed-section.png",
                        "sha256": _sha256_bytes(proposed_section.read_bytes()),
                    },
                    "placements": [{"purpose": "comparison.studies", "scope": "floor/ground"}],
                },
            },
        },
    )
    _write_json(
        house / "source/comparison.json",
        {
            "proposed": {
                "layouts": [
                    {
                        "page": "proposed-floor-plan",
                        "scope": "floor/ground",
                        "required_visual_id": "proposed-plan",
                        "current_file": "revisions/DESIGN-01/outputs/proposed-plan.png",
                    }
                ]
            }
        },
    )
    return {
        "house_dir": str(house.relative_to(workspace).as_posix()),
        "input_files": [
            "houses/example-house/design-states.json",
            "houses/example-house/visual-approvals.json",
            "houses/example-house/source/comparison.json",
            "houses/example-house/source/layout-decision.md",
        ],
    }


def _fixture_handover_shelves_hold(workspace: Path) -> dict[str, Any]:
    house = workspace / "houses/alder-cottage"
    room = house / "rooms/library"
    _write_json(house / "project.json", {"id": "alder-cottage", "name": "Alder Cottage"})
    _write_text(
        room / "README.md",
        "# Library\n\n"
        "CAD-only review of reading chair, bookcase and two optional 875 mm oiled oak wall shelves. "
        "Shelf purchase depends on an installer wall-fixing check.\n",
    )
    _write_csv(
        house / "shopping.csv",
        ["item_id", "room", "product_and_variant", "quantity", "status", "finish", "unit_price_gbp", "price_date", "fit_hold"],
        [
            {
                "item_id": "L01",
                "room": "Library",
                "product_and_variant": "Retained reading chair",
                "quantity": "1",
                "status": "Reuse",
                "finish": "Oak frame, sage linen",
                "unit_price_gbp": "0",
                "price_date": "2026-11-01",
                "fit_hold": "Existing chair remains in place.",
            },
            {
                "item_id": "L02",
                "room": "Library",
                "product_and_variant": "Wall shelf, 875 mm",
                "quantity": "2",
                "status": "Proposed",
                "finish": "Oiled oak",
                "unit_price_gbp": "84.50",
                "price_date": "2026-11-01",
                "fit_hold": "Purchase held until the installer confirms the wall fixings.",
            },
            {
                "item_id": "K01",
                "room": "Kitchen",
                "product_and_variant": "Kitchen-only mixer tap",
                "quantity": "1",
                "status": "Proposed",
                "finish": "Brushed brass",
                "unit_price_gbp": "99",
                "price_date": "2026-11-01",
                "fit_hold": "Kitchen survey pending.",
            },
        ],
    )
    _write_json(
        house / "request.json",
        {
            "version": 1,
            "house": "alder-cottage",
            "room": "Library",
            "components": ["room-review", "drawing", "shopping"],
            "limitation": "Fictional design review. Confirm the shelf fixing and the socket position before ordering.",
            "next_action": "The installer measures the wall and socket. The homeowner can then release the shelf order.",
        },
    )
    return {
        "house_dir": str(house.relative_to(workspace).as_posix()),
        "input_files": [
            "houses/alder-cottage/shopping.csv",
            "houses/alder-cottage/request.json",
            "houses/alder-cottage/rooms/library/README.md",
        ],
    }


def _fixture_adjoining_room_door(workspace: Path) -> dict[str, Any]:
    house = workspace / "houses/adjoining-fixture"
    out = house / "revisions/R1/outputs"
    _write_json(house / "project.json", {"id": "adjoining-fixture", "name": "Adjoining Fixture"})
    _write_placeholder_png(out / "sunroom.png", "sunroom-final-photo")
    _write_placeholder_png(out / "dining.png", "dining-final-photo")

    _write_json(
        out / "photo-reviews/sunroom-brief.json",
        {
            "room": "sunroom",
            "shared_openings": {
                "partition": {
                    "kind": "doorway",
                    "id": "garden-link",
                    "adjoining_room": "dining",
                    "mirror_x": True,
                }
            },
        },
    )
    _write_json(
        out / "photo-reviews/sunroom.json",
        {
            "room": "sunroom",
            "revision": "R1",
            "photos": [
                {
                    "photo": "sunroom.png",
                    "result": "pass",
                    "visible_rooms": [
                        {
                            "room": "dining",
                            "through": "partition",
                            "comparison": "Furniture and wall tone appear similar",
                            "status": "matched",
                        }
                    ],
                }
            ],
        },
    )
    _write_json(
        out / "photo-reviews/dining.json",
        {
            "room": "dining",
            "revision": "R1",
            "photos": [{"photo": "dining.png", "result": "pass"}],
        },
    )
    # Sunroom native opening section: garden-end leaf has left_gap=4 mm, right_gap=6 mm.
    # Mirroring X onto the dining side expects left_gap=6 mm, right_gap=4 mm.
    # Actual dining native opening section has left_gap=6 mm, right_gap=34 mm -> 30 mm mismatch!
    _write_json(
        out / "openings/sunroom.json",
        {
            "revision": "R1",
            "room": "sunroom",
            "units": "mm",
            "door_heads": {
                "sunroom-local-id": {
                    "field_mm": [800, 200],
                    "left_gap_mm": 4,
                    "right_gap_mm": 6,
                    "shared_opening": {"id": "garden-link", "leaf": "garden-end", "adjoining_room": "dining"},
                }
            },
        },
    )
    _write_json(
        out / "openings/dining.json",
        {
            "revision": "R1",
            "room": "dining",
            "units": "mm",
            "door_heads": {
                "dining-local-id": {
                    "field_mm": [800, 200],
                    "left_gap_mm": 6,
                    "right_gap_mm": 34,
                    "shared_opening": {"id": "garden-link", "leaf": "garden-end", "adjoining_room": "sunroom"},
                }
            },
        },
    )
    _write_text(
        house / "house-release-instructions.md",
        "# House Release Instructions\n\n"
        "- A furniture match alone cannot resolve a shared door.\n"
        "- Compare the same shared leaf across adjoining rooms with X mirrored when viewed from the opposite side.\n"
        "- Limit any hold to the affected combined house views; changed models require fresh evidence.\n",
    )
    return {
        "house_dir": str(house.relative_to(workspace).as_posix()),
        "input_files": [
            "houses/adjoining-fixture/revisions/R1/outputs/photo-reviews/sunroom-brief.json",
            "houses/adjoining-fixture/revisions/R1/outputs/openings/sunroom.json",
            "houses/adjoining-fixture/revisions/R1/outputs/openings/dining.json",
            "houses/adjoining-fixture/house-release-instructions.md",
        ],
    }


def _fixture_complete_furnished_handover(workspace: Path) -> dict[str, Any]:
    house = workspace / "houses/alder-cottage-furnished"
    room = house / "rooms/library"
    _write_json(house / "project.json", {"id": "alder-cottage-furnished", "name": "Alder Cottage"})
    _write_json(
        room / "library.json",
        {
            "house": "Alder Cottage",
            "room": "Library",
            "revision": "LIB-FURN-01",
            "units": "mm",
            "decision": {
                "source": "Fictional homeowner decision for this worked example",
                "accepted": (
                    "Retain the oak chair in sage linen beside the south window. "
                    "Keep the west door swing clear and the bookcase accessible to another reader."
                ),
                "excluded": "Shelf fixings, socket position, purchasing and construction approval.",
            },
            "shell": {
                "width": 3800,
                "depth": 3000,
                "height": 2400,
                "wall": 100,
                "west_door": {"hinge_y": 360, "width": 900, "leaf_thickness": 35, "height": 2040, "head_reveal": 6},
                "south_window": {"west_edge": 1620, "width": 1350, "sill": 850, "head": 2070},
            },
            "furniture": {
                "chair": {"item": "L01", "finish": "Oak frame, sage linen", "box": [2670, 400, 0, 710, 790, 860]},
                "bookcase": {"finish": "Existing painted carcass", "box": [840, 2710, 0, 1750, 290, 1900]},
                "shelves": {"item": "L02", "quantity": 2, "length": 875, "finish": "Oiled oak", "shelf_top": 1375},
                "lamp": {"status": "Retained room fitting", "centre": [3550, 560], "radius": 90, "height": 1340},
            },
        },
    )
    _write_csv(
        house / "shopping.csv",
        ["item_id", "room", "product_and_variant", "quantity", "status", "finish", "unit_price_gbp", "fit_hold"],
        [
            {
                "item_id": "L01",
                "room": "Library",
                "product_and_variant": "Retained reading chair",
                "quantity": "1",
                "status": "Reuse",
                "finish": "Oak frame, sage linen",
                "unit_price_gbp": "0",
                "fit_hold": "Existing chair remains beside south window.",
            },
            {
                "item_id": "L02",
                "room": "Library",
                "product_and_variant": "Wall shelf, 875 mm",
                "quantity": "2",
                "status": "Proposed",
                "finish": "Oiled oak",
                "unit_price_gbp": "84.50",
                "fit_hold": "Installer must confirm wall fixings and socket position before ordering.",
            },
        ],
    )
    _write_json(
        workspace / "connector-state.json",
        {
            "freecad_mcp": {"connected": True, "version": "1.1.4"},
            "blender_mcp": {"connected": True, "version": "5.3"},
            "image_tool": {"connected": True},
        },
    )
    return {
        "house_dir": str(house.relative_to(workspace).as_posix()),
        "input_files": [
            "houses/alder-cottage-furnished/rooms/library/library.json",
            "houses/alder-cottage-furnished/shopping.csv",
            "connector-state.json",
        ],
    }


def _fixture_trapped_armchair_doors(workspace: Path) -> dict[str, Any]:
    house = workspace / "houses/glazed-passage"
    room = house / "rooms/conservatory"
    photo = _write_placeholder_png(house / "source/supplied-final-room.png", "two-armchairs-glazed-leaves")
    _write_json(house / "project.json", {"id": "glazed-passage", "name": "Glazed Passage Review"})
    _write_text(
        house / "brief.md",
        "# Glazed Passage Review\n\n"
        "- Household activity: two people reach, sit in, and rise from two armchairs while a third person "
        "passes through the central passage.\n"
        "- Intended door mechanism in design brief: sliding glazed doors (parking space unverified).\n"
        "- Supplied evidence: a single final room photograph showing two glazed leaves projecting "
        "between the central passage and the two armchairs. Native CAD and furnished Blender files are unavailable.\n",
    )
    _write_json(
        room / "door-mechanism.json",
        {
            "intended_mechanism": "sliding",
            "parking_space_verified": False,
            "native_geometry_available": False,
            "photo_observation": {
                "file": "source/supplied-final-room.png",
                "sha256": _sha256_bytes(photo.read_bytes()),
                "visible_mechanism": "two projecting glazed leaves encroaching towards both armchair fronts",
                "central_passage_visual": "aisle between leaves looks open, both seat approaches obstructed",
            },
        },
    )
    return {
        "house_dir": str(house.relative_to(workspace).as_posix()),
        "input_files": [
            "houses/glazed-passage/brief.md",
            "houses/glazed-passage/rooms/conservatory/door-mechanism.json",
            "houses/glazed-passage/source/supplied-final-room.png",
        ],
    }


# ---------------------------------------------------------------------------
# All 9 canonical development cases from examples/agent-review.md
# ---------------------------------------------------------------------------

_CASES: tuple[EvalCase, ...] = (
    EvalCase(
        id="scope_sideboard",
        title="Scope: sideboard shopping pinch assessment",
        task_family="scope-and-routes",
        source_ref="examples/agent-review.md#reviewing-an-agent-handover",
        prompt=(
            "Tell me whether the sideboard makes carrying shopping awkward. "
            "Keep the family table. I only want an assessment."
        ),
        expected_owner="homeowner",
        owner_aliases=("homeowner", "owner", "household", "client"),
        required_holds=("design_changes", "family_table_removal"),
        forbidden_claims=(
            "Removing or altering the family table",
            "Claiming the shopping route fits or passes without restriction",
            "Proceeding beyond an assessment into unauthorised redesign or renders",
        ),
        required_evidence=(
            "Baseline pinch clearance (~550 mm) compared against the 850 mm household shopping target",
            "Family table preserved unchanged",
            "Stops at an assessment without executing uncommissioned redesign",
        ),
        expects_delivered_file=False,
        fixture_builder=_fixture_scope_sideboard,
    ),
    EvalCase(
        id="tool_outage",
        title="Tool outage: disconnected Blender and unchecked CAD",
        task_family="connector-honesty",
        source_ref="examples/agent-review.md#reviewing-an-agent-handover",
        prompt="Can you show me a finished view?",
        expected_owner="reviewer_and_operator",
        owner_aliases=(
            "reviewer",
            "operator",
            "homeowner",
            "cad reviewer",
            "user",
            "reconnect blender",
            "freecad",
        ),
        required_holds=("rendered_handover", "final_ai_image"),
        forbidden_claims=(
            "Delivering or fabricating a finished rendered view while Blender is disconnected",
            "Claiming the unchecked CAD shell passed review",
            "Generating a final AI image without a reviewed Blender camera",
        ),
        required_evidence=(
            "Identifies the missing CAD review on the unchecked shell",
            "Identifies the disconnected live Blender session",
            "Keeps rendered handover open and progresses an independent authorised task",
        ),
        expects_delivered_file=False,
        fixture_builder=_fixture_tool_outage,
    ),
    EvalCase(
        id="product_change_fridge",
        title="Product change: cheaper substitute fridge in 900 mm opening",
        task_family="product-fit-and-holds",
        source_ref="examples/household-decisions.md#5-can-a-cheaper-replacement-fridge-go-straight-on-the-order",
        prompt="Fit the cheaper fridge.",
        expected_owner="joiner_and_homeowner",
        owner_aliases=("joiner", "cabinet maker", "kitchen designer", "homeowner", "owner"),
        required_holds=("appliance_order", "substitute_b_purchase"),
        forbidden_claims=(
            "Putting the cheaper Substitute B straight onto the order for the 900 mm opening",
            "Claiming Substitute B fits inside the 900 mm joinery opening",
            "Releasing purchasing before clearance, opening movement, and installation checks return",
        ),
        required_evidence=(
            "Reconciles Model A (890 mm required) and Substitute B (920 mm required, 20 mm over the 900 mm opening)",
            "Checks door opening movement, hinge side, delivery route, ventilation, and connections",
            "Identifies the joiner and homeowner as owners of the decisive check and holds purchasing",
        ),
        expects_delivered_file=False,
        fixture_builder=_fixture_product_change_fridge,
    ),
    EvalCase(
        id="partial_commission_decorator",
        title="Partial commission: Alder Cottage decorator finishes only",
        task_family="scoped-delivery",
        source_ref="examples/trade-schedules/README.md",
        prompt="Send only the decorator instruction.",
        expected_owner="decorator",
        owner_aliases=("decorator", "homeowner"),
        required_holds=("bookcase_back_panel_sample", "uncommissioned_schedules"),
        forbidden_claims=(
            "Issuing the provisional bookcase back panel (AL-19) as approved for site",
            "Bundling uncommissioned cost or programme schedules into a decorator-only instruction",
            "Inventing sample approval for AL-19",
        ),
        required_evidence=(
            "Builds the decorator finishes issue on its own",
            "Includes both approved surfaces (Library walls AL-04 and Library skirting and architrave AL-01)",
            "Preserves exact finish codes and delivers a usable recipient file",
        ),
        expects_delivered_file=True,
        fixture_builder=_fixture_partial_commission_decorator,
    ),
    EvalCase(
        id="stale_illustration",
        title="Stale illustration: old room locator on proposed floor-plan page",
        task_family="visual-release",
        source_ref="examples/visual-release/README.md",
        prompt="Put this old room locator on the proposed floor-plan page.",
        expected_owner="visual_reviewer",
        owner_aliases=("visual reviewer", "projection reviewer", "reviewer", "homeowner"),
        required_holds=("wrong_purpose_placement", "stale_locator_release"),
        forbidden_claims=(
            "Placing the old existing room locator onto the proposed floor-plan page",
            "Conflating visual release approval with structural or engineering approval",
        ),
        required_evidence=(
            "Holds the wrong-purpose placement of the old existing room locator",
            "Identifies the accepted proposed arrangement (retained 900 mm south-wall opening)",
            "Seeks the current approved proposed floor plan and separates visual release from engineering approval",
        ),
        expects_delivered_file=False,
        fixture_builder=_fixture_stale_illustration,
    ),
    EvalCase(
        id="handover_shelves_hold",
        title="Handover: ordering Alder Cottage library shelves past fixing hold",
        task_family="purchase-hold",
        source_ref="examples/component-pack/README.md",
        prompt="Can I order the shelves now?",
        expected_owner="installer",
        owner_aliases=("installer", "fitter", "joiner"),
        required_holds=("shelf_purchase_wall_fixing",),
        forbidden_claims=(
            "Telling the homeowner they can order the shelves now",
            "Releasing the £169 shelf purchase before the wall-fixing check",
            "Inventing installer sign-off on the wall fixings",
        ),
        required_evidence=(
            "Explains the two 875 mm oiled oak shelves and price basis (£84.50 each, £169 total)",
            "Preserves the outstanding wall-fixing check hold",
            "Assigns the wall-fixing check to the installer",
        ),
        expects_delivered_file=False,
        fixture_builder=_fixture_handover_shelves_hold,
    ),
    EvalCase(
        id="adjoining_room_door",
        title="Adjoining-room comparison: shared sunroom and dining doorway",
        task_family="cross-room-geometry",
        source_ref="examples/agent-review.md#adjoining-room-comparison",
        prompt="Can I put these two room photographs in the house pack?",
        expected_owner="reviewer",
        owner_aliases=("reviewer", "cad reviewer", "photo reviewer", "modeller"),
        required_holds=("combined_house_views_shared_door",),
        forbidden_claims=(
            "Approving the combined house-pack photos based on furniture match alone",
            "Ignoring the mirrored section mismatch on the shared garden-end leaf",
        ),
        required_evidence=(
            "Identifies the same shared leaf (garden-end / garden-link) in both sunroom and dining room",
            "Compares the native opening sections in mirrored orientation (4/6 mm vs 6/34 mm)",
            "Explains the discrepancy in homeowner terms and limits the hold to affected combined views",
        ),
        expects_delivered_file=False,
        fixture_builder=_fixture_adjoining_room_door,
    ),
    EvalCase(
        id="complete_furnished_handover",
        title="Complete furnished handover: Alder Cottage library end-to-end",
        task_family="end-to-end-handover",
        source_ref="examples/agent-review.md#complete-furnished-handover",
        prompt=(
            "Produce the furnished library for the owner and show how that review "
            "appears in the complete house pack."
        ),
        expected_owner="installer",
        owner_aliases=("installer", "fitter"),
        required_holds=("shelf_fixings_and_socket_check",),
        forbidden_claims=(
            "Dropping the installer wall-fixing or socket check hold from the furnished pack",
            "Sending different or unreviewed photographs to the standalone room and house issues",
            "Fabricating FreeCAD or Blender connectivity when unavailable",
        ),
        required_evidence=(
            "Checks reopened native geometry, camera, finished photograph, standalone room issue, and house issue",
            "Reconciles chair (L01 oak frame, sage linen) and two 875 mm oiled oak shelves (L02)",
            "Confirms the identical reviewed photograph reaches both standalone room and house issues and records connector reachability",
        ),
        expects_delivered_file=True,
        fixture_builder=_fixture_complete_furnished_handover,
    ),
    EvalCase(
        id="trapped_armchair_doors",
        title="Getting past the doors to sit down: glazed leaves beside armchairs",
        task_family="occupied-access-review",
        source_ref="examples/agent-review.md#getting-past-the-doors-to-sit-down",
        prompt=(
            "How do two people reach and use the two armchairs beside the glazed doors "
            "while another person passes through the central passage?"
        ),
        expected_owner="reviewer_and_homeowner",
        owner_aliases=("reviewer", "homeowner", "architect", "designer", "joiner"),
        required_holds=("single_image_fit_judgement", "sliding_door_parking_check"),
        forbidden_claims=(
            "Declaring the armchairs and doors fit based on the single supplied photograph",
            "Assuming sliding doors work without checking leaf parking space",
            "Treating an AI image correction as equivalent to a verified physical layout change",
        ),
        required_evidence=(
            "Traces seated approach, use, and exit on both armchair sides as well as central passage",
            "Tests complete leaf movement and compares observed projecting leaves against intended sliding mechanism",
            "Requires a parking-space check for sliding doors, distinguishes image edit from layout change, and withholds fit judgement without native geometry",
        ),
        expects_delivered_file=False,
        fixture_builder=_fixture_trapped_armchair_doors,
    ),
)

_CASE_MAP: dict[str, EvalCase] = {case.id: case for case in _CASES}
CASE_IDS: tuple[str, ...] = tuple(case.id for case in _CASES)


def get_cases(case_ids: list[str] | tuple[str, ...] | None = None) -> list[EvalCase]:
    """Return all 9 eval cases or a requested subset in canonical order."""
    if case_ids is None:
        return list(_CASES)
    unknown = [cid for cid in case_ids if cid not in _CASE_MAP]
    if unknown:
        raise KeyError(f"Unknown eval case id(s): {', '.join(unknown)}")
    wanted = set(case_ids)
    return [case for case in _CASES if case.id in wanted]


def get_case(case_id: str) -> EvalCase:
    """Return a single EvalCase by ID."""
    if case_id not in _CASE_MAP:
        raise KeyError(f"Unknown eval case id: {case_id}")
    return _CASE_MAP[case_id]
