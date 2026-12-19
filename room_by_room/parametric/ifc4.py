"""Zero-dependency pure-Python ISO-10303-21 IFC4 STEP BIM exporter.

Converts any validated `house_spec` v1 JSON (or `CompiledHouse`) into a
standards-compliant IFC4 (`ReferenceView_V1.2`) `.ifc` file suitable for
FreeCAD BIM, Revit, ArchiCAD, Bonsai/BlenderBIM and `ifcopenshell`.

All internal geometric units are exact millimetres (`LENGTHUNIT` = mm),
with square metres (`m2`) for area, cubic metres (`m3`) for volume and
radians (`rad`) for plane angles.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any

from room_by_room.parametric.schema import (
    CompiledHouse,
    FurnitureModel,
    OpeningModel,
    RoomModel,
    WallModel,
    parse_house_spec,
)

IFC4_SCHEMA = "IFC4"
IFC4_VIEW_DEFINITION = "ViewDefinition [ReferenceView_V1.2]"
IFC4_CAVEAT = (
    "Concept BIM export for briefing qualified professionals; "
    "verify site dimensions, structure and services before construction."
)
IFC_GUID_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
_IFC_GUID_CHARS = frozenset(IFC_GUID_ALPHABET)
_IFC_GUID_FIRST_CHARS = frozenset("0123")

# IFC4 entities inheriting from IfcRoot whose first argument is IfcGloballyUniqueId.
_IFC_ROOT_ENTITIES = frozenset(
    {
        "IFCPROJECT",
        "IFCSITE",
        "IFCBUILDING",
        "IFCBUILDINGSTOREY",
        "IFCSPACE",
        "IFCWALL",
        "IFCWALLSTANDARDCASE",
        "IFCOPENINGELEMENT",
        "IFCDOOR",
        "IFCWINDOW",
        "IFCFURNISHINGELEMENT",
        "IFCFURNITURE",
        "IFCSLAB",
        "IFCROOF",
        "IFCBEAM",
        "IFCCOLUMN",
        "IFCSTAIR",
        "IFCRELAGGREGATES",
        "IFCRELCONTAINEDINSPATIALSTRUCTURE",
        "IFCRELVOIDSELEMENT",
        "IFCRELFILLSELEMENT",
        "IFCRELDEFINESBYPROPERTIES",
        "IFCRELASSOCIATESMATERIAL",
        "IFCPROPERTYSET",
        "IFCELEMENTQUANTITY",
    }
)


def deterministic_ifc_guid(project_key: str, element_key: str) -> str:
    """Return a deterministic, standards-valid 22-character IFC4 GlobalId.

    Uses SHA-256 over `project_key` and `element_key` to derive a 128-bit
    RFC 4122 version-5-style UUID and encodes it using buildingSMART's official
    base-64 alphabet (`0-9A-Za-z_$`), MSB-first (2 bits + 21 x 6 bits = 128 bits).
    """
    seed = f"room-by-room:ifc4:{project_key}:{element_key}"
    raw = bytearray(hashlib.sha256(seed.encode("utf-8")).digest()[:16])
    raw[6] = (raw[6] & 0x0F) | 0x50
    raw[8] = (raw[8] & 0x3F) | 0x80
    num = int.from_bytes(raw, "big")

    chars = [IFC_GUID_ALPHABET[(num >> 126) & 0x03]]
    for shift in range(120, -1, -6):
        chars.append(IFC_GUID_ALPHABET[(num >> shift) & 0x3F])
    return "".join(chars)


def is_valid_ifc_guid(value: str) -> bool:
    """Return True if `value` is a valid 22-character buildingSMART IFC GlobalId."""
    if not isinstance(value, str) or len(value) != 22:
        return False
    if value[0] not in _IFC_GUID_FIRST_CHARS:
        return False
    return all(ch in _IFC_GUID_CHARS for ch in value)


def escape_ifc_string(text: str) -> str:
    """Encode a Python string into a safe ISO-10303-21 single-quoted STEP string.

    Escapes single quotes (`'` -> `''`), backslashes (`\\` -> `\\\\`), collapses
    control whitespace safely, and encodes non-ASCII Unicode characters using
    STEP `\\X2\\....\\X0\\` (BMP) or `\\X4\\........\\X0\\` (supplementary plane).
    """
    out: list[str] = []
    bmp_run: list[str] = []

    def flush_bmp() -> None:
        if bmp_run:
            out.append("\\X2\\" + "".join(bmp_run) + "\\X0\\")
            bmp_run.clear()

    for ch in str(text):
        code = ord(ch)
        if code == 0x27:  # single quote
            flush_bmp()
            out.append("''")
        elif code == 0x5C:  # backslash
            flush_bmp()
            out.append("\\\\")
        elif 0x20 <= code <= 0x7E:
            flush_bmp()
            out.append(ch)
        elif ch in ("\r", "\n", "\t"):
            flush_bmp()
            out.append(" ")
        elif code < 0x20:
            flush_bmp()
            out.append(f"\\X\\{code:02X}")
        elif code <= 0xFFFF:
            bmp_run.append(f"{code:04X}")
        else:
            flush_bmp()
            out.append(f"\\X4\\{code:08X}\\X0\\")

    flush_bmp()
    return "'" + "".join(out) + "'"


def _fmt_real(value: float) -> str:
    """Format a finite float as a valid ISO-10303-21 REAL literal with decimal point."""
    val = float(value)
    if not math.isfinite(val):
        raise ValueError(f"IFC numeric value must be finite (got {value!r})")
    if abs(val) < 1e-9:
        return "0.0"
    formatted = f"{val:.6f}".rstrip("0")
    if formatted.endswith("."):
        formatted += "0"
    if formatted == "-0.0":
        return "0.0"
    return formatted


def _fmt_bool(flag: bool) -> str:
    return ".T." if flag else ".F."


def _fmt_opt_str(text: str | None) -> str:
    if text is None or text == "":
        return "$"
    return escape_ifc_string(text)


def _fmt_ref_list(refs: list[str]) -> str:
    return "(" + ",".join(refs) + ")"


def _resolve_timestamp(timestamp: str | None) -> tuple[str, int]:
    """Return `(iso_step_timestamp, unix_epoch_seconds)` for HEADER and OwnerHistory."""
    if timestamp is None:
        dt = datetime.now(timezone.utc).replace(microsecond=0)
        return dt.strftime("%Y-%m-%dT%H:%M:%S"), int(dt.timestamp())

    cleaned = str(timestamp).strip()
    if not cleaned:
        raise ValueError("timestamp must be a non-empty ISO-8601 string")
    parse_src = cleaned[:-1] + "+00:00" if cleaned.endswith("Z") else cleaned
    try:
        dt = datetime.fromisoformat(parse_src)
    except ValueError as exc:
        raise ValueError(f"Invalid ISO-8601 timestamp {timestamp!r}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt_utc = dt.astimezone(timezone.utc).replace(microsecond=0)
    return dt_utc.strftime("%Y-%m-%dT%H:%M:%S"), int(dt_utc.timestamp())


def _safe_filename(house_name: str, output_path: str | Path | None) -> str:
    if output_path is not None:
        return Path(output_path).name
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", house_name.strip()).strip("_") or "model"
    return f"{slug}.ifc"


class _Ifc4Builder:
    """Sequential entity emitter for IFC4 STEP files."""

    def __init__(self, project_key: str) -> None:
        self.project_key = project_key
        self._records: list[str] = []
        self._next_id = 1
        self._pt3_cache: dict[tuple[str, str, str], str] = {}
        self._pt2_cache: dict[tuple[str, str], str] = {}
        self._dir3_cache: dict[tuple[str, str, str], str] = {}
        self._dir2_cache: dict[tuple[str, str], str] = {}

    @property
    def entity_count(self) -> int:
        return len(self._records)

    def guid(self, element_key: str) -> str:
        return deterministic_ifc_guid(self.project_key, element_key)

    def add(self, entity_type: str, *args: str) -> str:
        eid = self._next_id
        self._next_id += 1
        self._records.append(f"#{eid}={entity_type}({','.join(args)});")
        return f"#{eid}"

    def pt3(self, x: float, y: float, z: float) -> str:
        key = (_fmt_real(x), _fmt_real(y), _fmt_real(z))
        ref = self._pt3_cache.get(key)
        if ref is None:
            ref = self.add("IFCCARTESIANPOINT", f"({key[0]},{key[1]},{key[2]})")
            self._pt3_cache[key] = ref
        return ref

    def pt2(self, x: float, y: float) -> str:
        key = (_fmt_real(x), _fmt_real(y))
        ref = self._pt2_cache.get(key)
        if ref is None:
            ref = self.add("IFCCARTESIANPOINT", f"({key[0]},{key[1]})")
            self._pt2_cache[key] = ref
        return ref

    def dir3(self, dx: float, dy: float, dz: float) -> str:
        key = (_fmt_real(dx), _fmt_real(dy), _fmt_real(dz))
        ref = self._dir3_cache.get(key)
        if ref is None:
            ref = self.add("IFCDIRECTION", f"({key[0]},{key[1]},{key[2]})")
            self._dir3_cache[key] = ref
        return ref

    def dir2(self, dx: float, dy: float) -> str:
        key = (_fmt_real(dx), _fmt_real(dy))
        ref = self._dir2_cache.get(key)
        if ref is None:
            ref = self.add("IFCDIRECTION", f"({key[0]},{key[1]})")
            self._dir2_cache[key] = ref
        return ref

    def axis2p3d(
        self,
        loc: tuple[float, float, float],
        axis: tuple[float, float, float] = (0.0, 0.0, 1.0),
        ref_dir: tuple[float, float, float] = (1.0, 0.0, 0.0),
    ) -> str:
        return self.add(
            "IFCAXIS2PLACEMENT3D",
            self.pt3(*loc),
            self.dir3(*axis),
            self.dir3(*ref_dir),
        )

    def axis2p2d(
        self,
        loc: tuple[float, float],
        ref_dir: tuple[float, float] = (1.0, 0.0),
    ) -> str:
        return self.add(
            "IFCAXIS2PLACEMENT2D",
            self.pt2(*loc),
            self.dir2(*ref_dir),
        )

    def local_placement(
        self,
        rel_to: str | None,
        loc: tuple[float, float, float],
        yaw_deg: float = 0.0,
    ) -> str:
        rad = math.radians(yaw_deg)
        ref_dir = (math.cos(rad), math.sin(rad), 0.0)
        rel_axis = self.axis2p3d(loc, (0.0, 0.0, 1.0), ref_dir)
        return self.add("IFCLOCALPLACEMENT", rel_to or "$", rel_axis)

    def extruded_box(
        self,
        x_dim: float,
        y_dim: float,
        z_height: float,
        *,
        centre_xy: tuple[float, float] = (0.0, 0.0),
        z_base: float = 0.0,
        profile_name: str | None = None,
    ) -> str:
        prof_pos = self.axis2p2d(centre_xy, (1.0, 0.0))
        profile = self.add(
            "IFCRECTANGLEPROFILEDEF",
            ".AREA.",
            _fmt_opt_str(profile_name),
            prof_pos,
            _fmt_real(x_dim),
            _fmt_real(y_dim),
        )
        solid_pos = self.axis2p3d((0.0, 0.0, z_base), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))
        return self.add(
            "IFCEXTRUDEDAREASOLID",
            profile,
            solid_pos,
            self.dir3(0.0, 0.0, 1.0),
            _fmt_real(z_height),
        )

    def prop_single(self, name: str, value_expr: str) -> str:
        return self.add("IFCPROPERTYSINGLEVALUE", escape_ifc_string(name), "$", value_expr, "$")

    def attach_pset(
        self,
        owner_history: str,
        target_ref: str,
        pset_key: str,
        pset_name: str,
        properties: list[str],
    ) -> str:
        pset = self.add(
            "IFCPROPERTYSET",
            escape_ifc_string(self.guid(f"pset:{pset_key}")),
            owner_history,
            escape_ifc_string(pset_name),
            "$",
            _fmt_ref_list(properties),
        )
        self.add(
            "IFCRELDEFINESBYPROPERTIES",
            escape_ifc_string(self.guid(f"rel_pset:{pset_key}")),
            owner_history,
            "$",
            "$",
            f"({target_ref})",
            pset,
        )
        return pset

    def render(self, file_name: str, iso_timestamp: str, author: str = "Room by Room") -> str:
        header = [
            "ISO-10303-21;",
            "HEADER;",
            f"FILE_DESCRIPTION(({escape_ifc_string(IFC4_VIEW_DEFINITION)}),'2;1');",
            (
                "FILE_NAME("
                f"{escape_ifc_string(file_name)},"
                f"{escape_ifc_string(iso_timestamp)},"
                f"({escape_ifc_string(author)}),"
                f"({escape_ifc_string('Room by Room')}),"
                f"{escape_ifc_string('Room by Room IFC4 Exporter')},"
                f"{escape_ifc_string('Room by Room')},"
                "''"
                ");"
            ),
            f"FILE_SCHEMA(({escape_ifc_string(IFC4_SCHEMA)}));",
            "ENDSEC;",
            "DATA;",
        ]
        footer = [
            "ENDSEC;",
            "END-ISO-10303-21;",
        ]
        return "\n".join([*header, *self._records, *footer]) + "\n"


def _door_operation_enum(op: OpeningModel) -> str:
    if op.door_type == "hinged":
        return ".SINGLE_SWING_LEFT." if op.hinge == "start" else ".SINGLE_SWING_RIGHT."
    if op.door_type in {"double_hinged", "french"}:
        return ".DOUBLE_DOOR_SINGLE_SWING."
    if op.door_type == "sliding":
        return ".SLIDING_TO_LEFT." if op.slide_to == "start" else ".SLIDING_TO_RIGHT."
    return ".NOTDEFINED."


def _emit_door_solids(b: _Ifc4Builder, op: OpeningModel, wall_t: float) -> list[str]:
    """Emit extruded frame and leaf/panel solids for a door in opening-local mm."""
    w = op.width_mm
    h = op.height_mm
    fw = min(45.0, w * 0.15, h * 0.1)
    fd = min(wall_t, 100.0)
    mid_y = wall_t / 2.0
    solids: list[str] = []

    # Perimeter door frame: left jamb, right jamb and head.
    solids.append(b.extruded_box(fw, fd, h, centre_xy=(fw / 2.0, mid_y), z_base=0.0))
    solids.append(b.extruded_box(fw, fd, h, centre_xy=(w - fw / 2.0, mid_y), z_base=0.0))
    inner_w = max(10.0, w - 2.0 * fw)
    inner_h = max(10.0, h - fw)
    solids.append(b.extruded_box(inner_w, fd, fw, centre_xy=(w / 2.0, mid_y), z_base=inner_h))

    leaf_t = min(op.leaf_thickness_mm, max(20.0, wall_t * 0.6))
    if op.door_type == "hinged":
        solids.append(b.extruded_box(inner_w, leaf_t, inner_h, centre_xy=(w / 2.0, mid_y), z_base=0.0))
    elif op.door_type in {"double_hinged", "french"}:
        gap = min(4.0, inner_w * 0.05)
        leaf_w = max(10.0, (inner_w - gap) / 2.0)
        solids.append(b.extruded_box(leaf_w, leaf_t, inner_h, centre_xy=(fw + leaf_w / 2.0, mid_y), z_base=0.0))
        solids.append(
            b.extruded_box(leaf_w, leaf_t, inner_h, centre_xy=(w - fw - leaf_w / 2.0, mid_y), z_base=0.0)
        )
    elif op.door_type == "sliding":
        panels = max(2, op.panels)
        panel_w = inner_w / panels
        track_offset = min(leaf_t * 0.65, max(1.0, (fd - leaf_t) / 2.0))
        for i in range(panels):
            cx = fw + (i + 0.5) * panel_w
            cy = mid_y + (-track_offset if i % 2 == 0 else track_offset)
            solids.append(b.extruded_box(panel_w, leaf_t, inner_h, centre_xy=(cx, cy), z_base=0.0))

    return solids


def _emit_window_solids(b: _Ifc4Builder, op: OpeningModel, wall_t: float) -> tuple[list[str], str]:
    """Emit extruded frame, optional centre mullion and glazing for a window."""
    w = op.width_mm
    h = op.height_mm
    fw = min(55.0, w * 0.15, h * 0.15)
    fd = min(wall_t, 90.0)
    mid_y = wall_t / 2.0
    glaze_t = min(24.0, fd * 0.4)
    inner_w = max(10.0, w - 2.0 * fw)
    inner_h = max(10.0, h - 2.0 * fw)

    solids: list[str] = [
        # Sill and head frame members.
        b.extruded_box(w, fd, fw, centre_xy=(w / 2.0, mid_y), z_base=0.0),
        b.extruded_box(w, fd, fw, centre_xy=(w / 2.0, mid_y), z_base=h - fw),
        # Left and right jamb frame members.
        b.extruded_box(fw, fd, inner_h, centre_xy=(fw / 2.0, mid_y), z_base=fw),
        b.extruded_box(fw, fd, inner_h, centre_xy=(w - fw / 2.0, mid_y), z_base=fw),
    ]

    if w >= 1500.0 and inner_w > fw * 3.0:
        mullion_w = min(fw, inner_w * 0.1)
        pane_w = (inner_w - mullion_w) / 2.0
        solids.append(b.extruded_box(mullion_w, fd, inner_h, centre_xy=(w / 2.0, mid_y), z_base=fw))
        solids.append(b.extruded_box(pane_w, glaze_t, inner_h, centre_xy=(fw + pane_w / 2.0, mid_y), z_base=fw))
        solids.append(
            b.extruded_box(pane_w, glaze_t, inner_h, centre_xy=(w - fw - pane_w / 2.0, mid_y), z_base=fw)
        )
        partitioning = ".DOUBLE_PANEL_VERTICAL."
    else:
        solids.append(b.extruded_box(inner_w, glaze_t, inner_h, centre_xy=(w / 2.0, mid_y), z_base=fw))
        partitioning = ".SINGLE_PANEL."

    return solids, partitioning


def _extract_raw_furniture_status(raw_spec: dict[str, Any]) -> dict[str, str]:
    """Capture optional raw `status` strings on furniture entries before compilation."""
    statuses: dict[str, str] = {}
    raw_items = raw_spec.get("furniture")
    if not isinstance(raw_items, list):
        return statuses
    for idx, entry in enumerate(raw_items):
        if not isinstance(entry, dict):
            continue
        raw_status = entry.get("status")
        if raw_status is None or not str(raw_status).strip():
            continue
        clean_status = str(raw_status).strip()
        raw_id = entry.get("id")
        if isinstance(raw_id, str) and raw_id.strip():
            statuses[raw_id.strip()] = clean_status
        statuses[f"__idx_{idx}"] = clean_status
    return statuses


def _default_furniture_status(item: FurnitureModel) -> str:
    if item.permission == "fixed" and item.price == 0.0:
        return "existing"
    return "proposed"


def _emit_space(
    b: _Ifc4Builder,
    owner_history: str,
    storey_pl: str,
    ctx_body: str,
    room: RoomModel,
) -> str:
    min_x, min_y, _, _ = room.bounds_mm
    space_pl = b.local_placement(storey_pl, (min_x, min_y, 0.0), 0.0)

    poly_pts = [b.pt2(px - min_x, py - min_y) for px, py in room.polygon_mm]
    poly_pts.append(poly_pts[0])
    polyline = b.add("IFCPOLYLINE", _fmt_ref_list(poly_pts))
    profile = b.add(
        "IFCARBITRARYCLOSEDPROFILEDEF",
        ".AREA.",
        escape_ifc_string(f"{room.id}_profile"),
        polyline,
    )
    solid_pos = b.axis2p3d((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))
    solid = b.add(
        "IFCEXTRUDEDAREASOLID",
        profile,
        solid_pos,
        b.dir3(0.0, 0.0, 1.0),
        _fmt_real(room.ceiling_mm),
    )
    shape_rep = b.add("IFCSHAPEREPRESENTATION", ctx_body, "'Body'", "'SweptSolid'", f"({solid})")
    prod_shape = b.add("IFCPRODUCTDEFINITIONSHAPE", "$", "$", f"({shape_rep})")

    desc = f"Category: {room.category}; floor finish: {room.floor_finish}"
    space_ref = b.add(
        "IFCSPACE",
        escape_ifc_string(b.guid(f"space:{room.id}")),
        owner_history,
        escape_ifc_string(room.id),
        escape_ifc_string(desc),
        escape_ifc_string(room.category),
        space_pl,
        prod_shape,
        escape_ifc_string(room.name),
        ".ELEMENT.",
        ".INTERNAL.",
        "0.0",
    )

    # Space base quantities: NetFloorArea (m2), GrossVolume (m3), Height (mm).
    gross_vol_m3 = round(room.area_m2 * (room.ceiling_mm / 1000.0), 4)
    q_area = b.add("IFCQUANTITYAREA", "'NetFloorArea'", "$", "$", _fmt_real(room.area_m2), "$")
    q_vol = b.add("IFCQUANTITYVOLUME", "'GrossVolume'", "$", "$", _fmt_real(gross_vol_m3), "$")
    q_height = b.add("IFCQUANTITYLENGTH", "'Height'", "$", "$", _fmt_real(room.ceiling_mm), "$")
    qto = b.add(
        "IFCELEMENTQUANTITY",
        escape_ifc_string(b.guid(f"qto:space:{room.id}")),
        owner_history,
        "'Qto_SpaceBaseQuantities'",
        "$",
        "$",
        _fmt_ref_list([q_area, q_vol, q_height]),
    )
    b.add(
        "IFCRELDEFINESBYPROPERTIES",
        escape_ifc_string(b.guid(f"rel_qto:space:{room.id}")),
        owner_history,
        "$",
        "$",
        f"({space_ref})",
        qto,
    )

    b.attach_pset(
        owner_history,
        space_ref,
        f"space_common:{room.id}",
        "Pset_SpaceCommon",
        [
            b.prop_single("Reference", f"IFCIDENTIFIER({escape_ifc_string(room.id)})"),
            b.prop_single("IsExternal", "IFCBOOLEAN(.F.)"),
            b.prop_single("FloorCovering", f"IFCLABEL({escape_ifc_string(room.floor_finish)})"),
        ],
    )
    return space_ref


def _emit_wall_and_openings(
    b: _Ifc4Builder,
    owner_history: str,
    storey_pl: str,
    ctx_body: str,
    ctx_axis: str,
    wall: WallModel,
) -> tuple[str, list[str], int, int, int]:
    """Emit an IFCWALL plus its voiding openings, doors and windows.

    Returns `(wall_ref, door_and_window_refs, openings_count, doors_count, windows_count)`.
    """
    wall_pl = b.local_placement(storey_pl, wall.origin_mm, wall.yaw_deg)

    # 2D centreline axis representation.
    half_t = wall.thickness_mm / 2.0
    axis_poly = b.add(
        "IFCPOLYLINE",
        _fmt_ref_list([b.pt2(0.0, half_t), b.pt2(wall.length_mm, half_t)]),
    )
    axis_rep = b.add("IFCSHAPEREPRESENTATION", ctx_axis, "'Axis'", "'Curve2D'", f"({axis_poly})")

    # 3D extruded wall body solid.
    wall_solid = b.extruded_box(
        wall.length_mm,
        wall.thickness_mm,
        wall.height_mm,
        centre_xy=(wall.length_mm / 2.0, half_t),
        z_base=0.0,
        profile_name=f"{wall.id}_profile",
    )
    body_rep = b.add("IFCSHAPEREPRESENTATION", ctx_body, "'Body'", "'SweptSolid'", f"({wall_solid})")
    wall_shape = b.add("IFCPRODUCTDEFINITIONSHAPE", "$", "$", _fmt_ref_list([axis_rep, body_rep]))

    predefined = ".PARTITIONING." if wall.kind == "interior" else ".STANDARD."
    wall_ref = b.add(
        "IFCWALL",
        escape_ifc_string(b.guid(f"wall:{wall.id}")),
        owner_history,
        escape_ifc_string(wall.label),
        escape_ifc_string(f"{wall.kind} wall ({wall.thickness_mm:g} mm thick)"),
        escape_ifc_string(wall.kind),
        wall_pl,
        wall_shape,
        escape_ifc_string(wall.id),
        predefined,
    )

    b.attach_pset(
        owner_history,
        wall_ref,
        f"wall_common:{wall.id}",
        "Pset_WallCommon",
        [
            b.prop_single("Reference", f"IFCIDENTIFIER({escape_ifc_string(wall.id)})"),
            b.prop_single("IsExternal", f"IFCBOOLEAN({_fmt_bool(wall.kind == 'exterior')})"),
        ],
    )

    filled_refs: list[str] = []
    openings_count = 0
    doors_count = 0
    windows_count = 0

    for op in wall.openings:
        openings_count += 1
        op_pl = b.local_placement(
            wall_pl,
            (op.offset_along_wall_mm, 0.0, op.sill_mm),
            0.0,
        )
        # Extend opening box 20 mm beyond each wall face for clean boolean subtraction.
        cut_depth = wall.thickness_mm + 40.0
        op_solid = b.extruded_box(
            op.width_mm,
            cut_depth,
            op.height_mm,
            centre_xy=(op.width_mm / 2.0, half_t),
            z_base=0.0,
            profile_name=f"{op.id}_opening_profile",
        )
        op_rep = b.add("IFCSHAPEREPRESENTATION", ctx_body, "'Body'", "'SweptSolid'", f"({op_solid})")
        op_shape = b.add("IFCPRODUCTDEFINITIONSHAPE", "$", "$", f"({op_rep})")

        opening_ref = b.add(
            "IFCOPENINGELEMENT",
            escape_ifc_string(b.guid(f"opening:{op.id}")),
            owner_history,
            escape_ifc_string(f"Opening: {op.name}"),
            escape_ifc_string(f"{op.kind} opening in {wall.id}"),
            escape_ifc_string(op.kind),
            op_pl,
            op_shape,
            escape_ifc_string(f"{op.id}_opening"),
            ".OPENING.",
        )
        b.add(
            "IFCRELVOIDSELEMENT",
            escape_ifc_string(b.guid(f"rel_void:{wall.id}:{op.id}")),
            owner_history,
            "$",
            "$",
            wall_ref,
            opening_ref,
        )

        if op.kind == "door":
            doors_count += 1
            door_pl = b.local_placement(op_pl, (0.0, 0.0, 0.0), 0.0)
            door_solids = _emit_door_solids(b, op, wall.thickness_mm)
            door_rep = b.add(
                "IFCSHAPEREPRESENTATION",
                ctx_body,
                "'Body'",
                "'SweptSolid'",
                _fmt_ref_list(door_solids),
            )
            door_shape = b.add("IFCPRODUCTDEFINITIONSHAPE", "$", "$", f"({door_rep})")
            door_ref = b.add(
                "IFCDOOR",
                escape_ifc_string(b.guid(f"door:{op.id}")),
                owner_history,
                escape_ifc_string(op.name),
                escape_ifc_string(f"{op.door_type} door ({op.width_mm:g} x {op.height_mm:g} mm)"),
                escape_ifc_string(op.door_type),
                door_pl,
                door_shape,
                escape_ifc_string(op.id),
                _fmt_real(op.height_mm),
                _fmt_real(op.width_mm),
                ".DOOR.",
                _door_operation_enum(op),
                "$",
            )
            b.add(
                "IFCRELFILLSELEMENT",
                escape_ifc_string(b.guid(f"rel_fill:{op.id}")),
                owner_history,
                "$",
                "$",
                opening_ref,
                door_ref,
            )
            b.attach_pset(
                owner_history,
                door_ref,
                f"door_common:{op.id}",
                "Pset_DoorCommon",
                [
                    b.prop_single("Reference", f"IFCIDENTIFIER({escape_ifc_string(op.id)})"),
                    b.prop_single("IsExternal", f"IFCBOOLEAN({_fmt_bool(not op.connects_rooms)})"),
                    b.prop_single("FireExit", "IFCBOOLEAN(.F.)"),
                    b.prop_single("HandicapAccessible", f"IFCBOOLEAN({_fmt_bool(op.width_mm >= 850.0)})"),
                ],
            )
            filled_refs.append(door_ref)

        elif op.kind == "window":
            windows_count += 1
            win_pl = b.local_placement(op_pl, (0.0, 0.0, 0.0), 0.0)
            win_solids, partitioning = _emit_window_solids(b, op, wall.thickness_mm)
            win_rep = b.add(
                "IFCSHAPEREPRESENTATION",
                ctx_body,
                "'Body'",
                "'SweptSolid'",
                _fmt_ref_list(win_solids),
            )
            win_shape = b.add("IFCPRODUCTDEFINITIONSHAPE", "$", "$", f"({win_rep})")
            win_ref = b.add(
                "IFCWINDOW",
                escape_ifc_string(b.guid(f"window:{op.id}")),
                owner_history,
                escape_ifc_string(op.name),
                escape_ifc_string(
                    f"Window ({op.width_mm:g} x {op.height_mm:g} mm, sill {op.sill_mm:g} mm)"
                ),
                "'window'",
                win_pl,
                win_shape,
                escape_ifc_string(op.id),
                _fmt_real(op.height_mm),
                _fmt_real(op.width_mm),
                ".WINDOW.",
                partitioning,
                "$",
            )
            b.add(
                "IFCRELFILLSELEMENT",
                escape_ifc_string(b.guid(f"rel_fill:{op.id}")),
                owner_history,
                "$",
                "$",
                opening_ref,
                win_ref,
            )
            b.attach_pset(
                owner_history,
                win_ref,
                f"window_common:{op.id}",
                "Pset_WindowCommon",
                [
                    b.prop_single("Reference", f"IFCIDENTIFIER({escape_ifc_string(op.id)})"),
                    b.prop_single("IsExternal", f"IFCBOOLEAN({_fmt_bool(not op.connects_rooms)})"),
                ],
            )
            filled_refs.append(win_ref)

    return wall_ref, filled_refs, openings_count, doors_count, windows_count


def _emit_furniture(
    b: _Ifc4Builder,
    owner_history: str,
    storey_pl: str,
    ctx_body: str,
    item: FurnitureModel,
    item_status: str,
) -> str:
    cx, cy = item.centre_mm
    w, d, h = item.size_mm
    furn_pl = b.local_placement(storey_pl, (cx, cy, item.elevation_mm), item.yaw_deg)

    solid = b.extruded_box(
        w,
        d,
        h,
        centre_xy=(0.0, 0.0),
        z_base=0.0,
        profile_name=f"{item.id}_profile",
    )
    shape_rep = b.add("IFCSHAPEREPRESENTATION", ctx_body, "'Body'", "'SweptSolid'", f"({solid})")
    prod_shape = b.add("IFCPRODUCTDEFINITIONSHAPE", "$", "$", f"({shape_rep})")

    furn_ref = b.add(
        "IFCFURNISHINGELEMENT",
        escape_ifc_string(b.guid(f"furniture:{item.id}")),
        owner_history,
        escape_ifc_string(item.name),
        _fmt_opt_str(item.notes),
        escape_ifc_string(item.asset),
        furn_pl,
        prod_shape,
        escape_ifc_string(item.id),
    )

    b.attach_pset(
        owner_history,
        furn_ref,
        f"item:{item.id}",
        "Pset_RoomByRoomItem",
        [
            b.prop_single("Asset", f"IFCLABEL({escape_ifc_string(item.asset)})"),
            b.prop_single("Label", f"IFCLABEL({escape_ifc_string(item.name)})"),
            b.prop_single("Permission", f"IFCLABEL({escape_ifc_string(item.permission)})"),
            b.prop_single("Status", f"IFCLABEL({escape_ifc_string(item_status)})"),
            b.prop_single("RoomId", f"IFCIDENTIFIER({escape_ifc_string(item.room_id)})"),
            b.prop_single("SKU", f"IFCIDENTIFIER({escape_ifc_string(item.sku)})"),
        ],
    )
    return furn_ref


def export_ifc4(
    spec: dict[str, Any] | str | Path | CompiledHouse,
    output_path: str | Path | None = None,
    *,
    timestamp: str | None = None,
) -> dict[str, Any]:
    """Export a `house_spec` v1 JSON dict, JSON file path or `CompiledHouse` to IFC4 STEP.

    Parameters
    ----------
    spec:
        Declarative `house_spec` dictionary, path to a JSON file, or an already
        validated `CompiledHouse`.
    output_path:
        Optional destination `.ifc` file path. When provided, UTF-8 text is
        written with LF line endings.
    timestamp:
        Optional ISO-8601 UTC timestamp string (for example
        `'2026-01-01T00:00:00'`) for byte-identical deterministic output.

    Returns
    -------
    dict
        Structured export summary containing `schema`, `project_name`,
        `ifc_text`, `output_path`, `counts`, and `caveat`.
    """
    raw_statuses: dict[str, str] = {}
    if isinstance(spec, CompiledHouse):
        house = spec
    elif isinstance(spec, (str, Path)):
        spec_path = Path(spec)
        raw_spec = json.loads(spec_path.read_text(encoding="utf-8-sig"))
        if not isinstance(raw_spec, dict):
            raise ValueError("house_spec JSON file must contain a top-level object")
        raw_statuses = _extract_raw_furniture_status(raw_spec)
        house = parse_house_spec(raw_spec)
    elif isinstance(spec, dict):
        raw_statuses = _extract_raw_furniture_status(spec)
        house = parse_house_spec(spec)
    else:
        raise TypeError("spec must be a dict, path to a JSON file, or CompiledHouse")

    iso_ts, epoch_ts = _resolve_timestamp(timestamp)
    project_key = f"{house.house_name}|{house.option_name}|{house.revision}"
    b = _Ifc4Builder(project_key)

    # 1. Owner history and application metadata.
    person = b.add("IFCPERSON", "$", "'Room by Room'", "'Designer'", "$", "$", "$", "$", "$")
    org = b.add(
        "IFCORGANIZATION",
        "$",
        "'Room by Room'",
        "'Declarative parametric architectural design toolkit'",
        "$",
        "$",
    )
    person_org = b.add("IFCPERSONANDORGANIZATION", person, org, "$")
    app = b.add("IFCAPPLICATION", org, "'2.2.0'", "'Room by Room'", "'room-by-room'")
    owner_history = b.add(
        "IFCOWNERHISTORY",
        person_org,
        app,
        "$",
        ".NOCHANGE.",
        "$",
        "$",
        "$",
        str(epoch_ts),
    )

    # 2. Project units (mm, m2, m3, rad).
    u_len = b.add("IFCSIUNIT", "*", ".LENGTHUNIT.", ".MILLI.", ".METRE.")
    u_area = b.add("IFCSIUNIT", "*", ".AREAUNIT.", "$", ".SQUARE_METRE.")
    u_vol = b.add("IFCSIUNIT", "*", ".VOLUMEUNIT.", "$", ".CUBIC_METRE.")
    u_ang = b.add("IFCSIUNIT", "*", ".PLANEANGLEUNIT.", "$", ".RADIAN.")
    unit_assignment = b.add("IFCUNITASSIGNMENT", _fmt_ref_list([u_len, u_area, u_vol, u_ang]))

    # 3. Geometric representation context and Body/Axis subcontexts.
    wcs = b.axis2p3d((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))
    north_rad = math.radians(house.north_deg)
    true_north = b.dir2(math.sin(north_rad), math.cos(north_rad))
    ctx_model = b.add(
        "IFCGEOMETRICREPRESENTATIONCONTEXT",
        "$",
        "'Model'",
        "3",
        "1.0E-5",
        wcs,
        true_north,
    )
    ctx_body = b.add(
        "IFCGEOMETRICREPRESENTATIONSUBCONTEXT",
        "'Body'",
        "'Model'",
        "*",
        "*",
        "*",
        "*",
        ctx_model,
        "$",
        ".MODEL_VIEW.",
        "$",
    )
    ctx_axis = b.add(
        "IFCGEOMETRICREPRESENTATIONSUBCONTEXT",
        "'Axis'",
        "'Model'",
        "*",
        "*",
        "*",
        "*",
        ctx_model,
        "$",
        ".GRAPH_VIEW.",
        "$",
    )

    # 4. Spatial hierarchy: Project -> Site -> Building -> BuildingStorey.
    project_ref = b.add(
        "IFCPROJECT",
        escape_ifc_string(b.guid("project")),
        owner_history,
        escape_ifc_string(house.house_name),
        escape_ifc_string(house.basis),
        "$",
        escape_ifc_string(house.option_name),
        escape_ifc_string(house.revision),
        f"({ctx_model})",
        unit_assignment,
    )

    site_pl = b.local_placement(None, (0.0, 0.0, 0.0), 0.0)
    site_ref = b.add(
        "IFCSITE",
        escape_ifc_string(b.guid("site")),
        owner_history,
        "'Site'",
        escape_ifc_string(IFC4_CAVEAT),
        "$",
        site_pl,
        "$",
        escape_ifc_string(f"{house.house_name} Site"),
        ".ELEMENT.",
        "$",
        "$",
        "0.0",
        "$",
        "$",
    )

    building_pl = b.local_placement(site_pl, (0.0, 0.0, 0.0), 0.0)
    building_ref = b.add(
        "IFCBUILDING",
        escape_ifc_string(b.guid("building")),
        owner_history,
        escape_ifc_string(house.house_name),
        escape_ifc_string(house.basis),
        "$",
        building_pl,
        "$",
        escape_ifc_string(house.option_name),
        ".ELEMENT.",
        "0.0",
        "0.0",
        "$",
    )

    storey_pl = b.local_placement(building_pl, (0.0, 0.0, 0.0), 0.0)
    storey_ref = b.add(
        "IFCBUILDINGSTOREY",
        escape_ifc_string(b.guid("storey:ground")),
        owner_history,
        "'Ground Floor'",
        "$",
        "$",
        storey_pl,
        "$",
        "'Ground Floor'",
        ".ELEMENT.",
        "0.0",
    )

    b.add(
        "IFCRELAGGREGATES",
        escape_ifc_string(b.guid("rel_agg:project_site")),
        owner_history,
        "'ProjectToSite'",
        "$",
        project_ref,
        f"({site_ref})",
    )
    b.add(
        "IFCRELAGGREGATES",
        escape_ifc_string(b.guid("rel_agg:site_building")),
        owner_history,
        "'SiteToBuilding'",
        "$",
        site_ref,
        f"({building_ref})",
    )
    b.add(
        "IFCRELAGGREGATES",
        escape_ifc_string(b.guid("rel_agg:building_storey")),
        owner_history,
        "'BuildingToStorey'",
        "$",
        building_ref,
        f"({storey_ref})",
    )

    # 5. Spaces (rooms) aggregated into BuildingStorey.
    space_refs = [_emit_space(b, owner_history, storey_pl, ctx_body, room) for room in house.rooms]
    if space_refs:
        b.add(
            "IFCRELAGGREGATES",
            escape_ifc_string(b.guid("rel_agg:storey_spaces")),
            owner_history,
            "'StoreyToSpaces'",
            "$",
            storey_ref,
            _fmt_ref_list(space_refs),
        )

    # 6. Walls, openings, doors and windows.
    contained_refs: list[str] = []
    openings_count = 0
    doors_count = 0
    windows_count = 0
    for wall in house.walls:
        wall_ref, filled_refs, n_op, n_door, n_win = _emit_wall_and_openings(
            b,
            owner_history,
            storey_pl,
            ctx_body,
            ctx_axis,
            wall,
        )
        contained_refs.append(wall_ref)
        contained_refs.extend(filled_refs)
        openings_count += n_op
        doors_count += n_door
        windows_count += n_win

    # 7. Furnishing elements.
    for idx, item in enumerate(house.furniture):
        status = raw_statuses.get(
            item.id,
            raw_statuses.get(f"__idx_{idx}", _default_furniture_status(item)),
        )
        furn_ref = _emit_furniture(b, owner_history, storey_pl, ctx_body, item, status)
        contained_refs.append(furn_ref)

    # 8. Spatial containment of all physical elements in the storey.
    if contained_refs:
        b.add(
            "IFCRELCONTAINEDINSPATIALSTRUCTURE",
            escape_ifc_string(b.guid("rel_contain:storey")),
            owner_history,
            "'StoreyElements'",
            "$",
            _fmt_ref_list(contained_refs),
            storey_ref,
        )

    file_name = _safe_filename(house.house_name, output_path)
    ifc_text = b.render(file_name=file_name, iso_timestamp=iso_ts)

    written_path: str | None = None
    if output_path is not None:
        dest = Path(output_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(ifc_text, encoding="utf-8", newline="\n")
        written_path = str(dest)

    return {
        "schema": IFC4_SCHEMA,
        "project_name": house.house_name,
        "ifc_text": ifc_text,
        "output_path": written_path,
        "counts": {
            "spaces": len(space_refs),
            "walls": len(house.walls),
            "openings": openings_count,
            "doors": doors_count,
            "windows": windows_count,
            "furniture": len(house.furniture),
            "entities": b.entity_count,
        },
        "caveat": IFC4_CAVEAT,
    }


def _scan_step_statements(section_text: str) -> tuple[list[str], list[str]]:
    """Split a STEP HEADER or DATA section into `;`-terminated statements.

    Properly ignores `;`, `(`, `)` inside single-quoted STEP strings (handling
    doubled `''` escapes) and `/* ... */` block comments. Returns
    `(statements, lexical_errors)`.
    """
    statements: list[str] = []
    errors: list[str] = []
    buf: list[str] = []
    in_string = False
    paren_depth = 0
    i = 0
    n = len(section_text)

    while i < n:
        ch = section_text[i]
        if in_string:
            buf.append(ch)
            if ch == "'":
                if i + 1 < n and section_text[i + 1] == "'":
                    buf.append("'")
                    i += 2
                    continue
                in_string = False
            i += 1
            continue

        # Block comment /* ... */
        if ch == "/" and i + 1 < n and section_text[i + 1] == "*":
            end_idx = section_text.find("*/", i + 2)
            if end_idx == -1:
                errors.append("Unterminated block comment in STEP section")
                break
            i = end_idx + 2
            continue

        if ch == "'":
            in_string = True
            buf.append(ch)
            i += 1
            continue

        if ch == "(":
            paren_depth += 1
            buf.append(ch)
            i += 1
            continue

        if ch == ")":
            paren_depth -= 1
            if paren_depth < 0:
                errors.append("Unbalanced closing parenthesis ')' in STEP section")
                paren_depth = 0
            buf.append(ch)
            i += 1
            continue

        if ch == ";":
            stmt = "".join(buf).strip()
            if paren_depth != 0:
                errors.append(f"Unbalanced parentheses in STEP statement: {stmt[:80]!r}")
                paren_depth = 0
            if stmt:
                statements.append(stmt)
            buf.clear()
            i += 1
            continue

        buf.append(ch)
        i += 1

    if in_string:
        errors.append("Unterminated single-quoted string literal in STEP section")
    if paren_depth != 0:
        errors.append("Unbalanced opening parenthesis '(' at end of STEP section")
    trailing = "".join(buf).strip()
    if trailing:
        errors.append(f"Trailing unterminated STEP content without ';': {trailing[:80]!r}")

    return statements, errors


def _extract_refs_outside_strings(args_text: str) -> list[int]:
    """Return all `#N` entity references appearing outside STEP string literals."""
    refs: list[int] = []
    in_string = False
    i = 0
    n = len(args_text)
    while i < n:
        ch = args_text[i]
        if in_string:
            if ch == "'":
                if i + 1 < n and args_text[i + 1] == "'":
                    i += 2
                    continue
                in_string = False
            i += 1
            continue
        if ch == "'":
            in_string = True
            i += 1
            continue
        if ch == "#":
            j = i + 1
            while j < n and args_text[j].isdigit():
                j += 1
            if j > i + 1:
                refs.append(int(args_text[i + 1 : j]))
                i = j
                continue
        i += 1
    return refs


def _extract_first_string_arg(args_text: str) -> str | None:
    """Return the unescaped first argument if it is a STEP string literal."""
    text = args_text.lstrip()
    if not text.startswith("'"):
        return None
    chars: list[str] = []
    i = 1
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "'":
            if i + 1 < n and text[i + 1] == "'":
                chars.append("'")
                i += 2
                continue
            return "".join(chars)
        chars.append(ch)
        i += 1
    return None


_DATA_RECORD_RE = re.compile(r"^#(\d+)\s*=\s*([A-Z0-9_]+)\s*\((.*)\)$", re.DOTALL)
_FILE_SCHEMA_RE = re.compile(r"^FILE_SCHEMA\s*\(\s*\((.*?)\)\s*\)$", re.DOTALL)


def validate_ifc_step(ifc_text: str) -> dict[str, Any]:
    """Structurally validate an ISO-10303-21 IFC4 STEP document using pure Python.

    Verifies:
    - ISO-10303-21 envelope (`ISO-10303-21;` ... `END-ISO-10303-21;`)
    - `HEADER;` / `ENDSEC;` and `DATA;` / `ENDSEC;` sections
    - `FILE_SCHEMA(('IFC4'))` declaration
    - Balanced quotes and parentheses across all header and data records
    - Unique `#N` entity definitions and zero dangling `#N` references
    - Valid, unique 22-character buildingSMART GlobalIds on `IfcRoot` entities
    - Exact entity counts by IFC class and semantic BIM category
    """
    errors: list[str] = []
    dangling_refs: set[int] = set()
    duplicate_ids: set[int] = set()
    invalid_global_ids: list[dict[str, Any]] = []
    duplicate_global_ids: set[str] = set()
    seen_global_ids: dict[str, int] = {}
    type_counts: dict[str, int] = {}
    detected_schema: str | None = None

    if not isinstance(ifc_text, str) or not ifc_text.strip():
        return {
            "valid": False,
            "schema": None,
            "errors": ["IFC STEP content is empty"],
            "dangling_references": [],
            "duplicate_ids": [],
            "invalid_global_ids": [],
            "duplicate_global_ids": [],
            "global_id_count": 0,
            "counts": {
                "entities": 0,
                "spaces": 0,
                "walls": 0,
                "openings": 0,
                "doors": 0,
                "windows": 0,
                "furniture": 0,
            },
            "entity_counts": {},
        }

    text = ifc_text.lstrip("\ufeff").strip()
    if not text.startswith("ISO-10303-21;"):
        errors.append("Missing leading 'ISO-10303-21;' envelope header")
    if not text.endswith("END-ISO-10303-21;"):
        errors.append("Missing trailing 'END-ISO-10303-21;' envelope footer")

    # Locate HEADER; ... ENDSEC; and DATA; ... ENDSEC;.
    header_match = re.search(r"\bHEADER\s*;(.*?)\bENDSEC\s*;", text, re.DOTALL)
    data_match = re.search(r"\bDATA\s*;(.*?)\bENDSEC\s*;", text, re.DOTALL)

    if header_match is None:
        errors.append("Missing 'HEADER; ... ENDSEC;' section")
    else:
        header_stmts, header_lex_errors = _scan_step_statements(header_match.group(1))
        errors.extend(f"HEADER: {err}" for err in header_lex_errors)
        header_names: set[str] = set()
        for stmt in header_stmts:
            head_name = stmt.split("(", 1)[0].strip().upper()
            header_names.add(head_name)
            schema_match = _FILE_SCHEMA_RE.match(stmt)
            if schema_match:
                schemas = re.findall(r"'([^']+)'", schema_match.group(1))
                if schemas:
                    detected_schema = schemas[0]
        for required_header in ("FILE_DESCRIPTION", "FILE_NAME", "FILE_SCHEMA"):
            if required_header not in header_names:
                errors.append(f"HEADER missing required {required_header} statement")
        if detected_schema != IFC4_SCHEMA:
            errors.append(f"Expected FILE_SCHEMA(('IFC4')), found {detected_schema!r}")

    defined_ids: set[int] = set()
    referenced_ids: list[tuple[int, int]] = []

    if data_match is None:
        errors.append("Missing 'DATA; ... ENDSEC;' section")
    else:
        if header_match is not None and data_match.start() < header_match.end():
            errors.append("DATA section must appear after HEADER section")

        data_stmts, data_lex_errors = _scan_step_statements(data_match.group(1))
        errors.extend(f"DATA: {err}" for err in data_lex_errors)

        for stmt in data_stmts:
            rec_match = _DATA_RECORD_RE.match(stmt)
            if rec_match is None:
                errors.append(f"Malformed STEP entity record: {stmt[:80]!r}")
                continue
            eid = int(rec_match.group(1))
            etype = rec_match.group(2)
            args_text = rec_match.group(3)

            if eid <= 0:
                errors.append(f"Entity ID must be positive (got #{eid})")
            if eid in defined_ids:
                duplicate_ids.add(eid)
                errors.append(f"Duplicate entity ID #{eid}")
            defined_ids.add(eid)

            type_counts[etype] = type_counts.get(etype, 0) + 1

            for ref_id in _extract_refs_outside_strings(args_text):
                referenced_ids.append((eid, ref_id))

            if etype in _IFC_ROOT_ENTITIES:
                guid_val = _extract_first_string_arg(args_text)
                if guid_val is None or not is_valid_ifc_guid(guid_val):
                    invalid_global_ids.append({"entity_id": eid, "entity_type": etype, "global_id": guid_val})
                    errors.append(f"Invalid GlobalId {guid_val!r} on #{eid}={etype}")
                else:
                    if guid_val in seen_global_ids:
                        duplicate_global_ids.add(guid_val)
                        errors.append(
                            f"Duplicate GlobalId {guid_val!r} on #{eid}={etype} "
                            f"(previously on #{seen_global_ids[guid_val]})"
                        )
                    else:
                        seen_global_ids[guid_val] = eid

        for src_id, target_id in referenced_ids:
            if target_id not in defined_ids:
                dangling_refs.add(target_id)
                errors.append(f"Dangling reference #{target_id} referenced from #{src_id}")

    return {
        "valid": len(errors) == 0,
        "schema": detected_schema,
        "errors": errors,
        "dangling_references": sorted(dangling_refs),
        "duplicate_ids": sorted(duplicate_ids),
        "invalid_global_ids": invalid_global_ids,
        "duplicate_global_ids": sorted(duplicate_global_ids),
        "global_id_count": len(seen_global_ids),
        "counts": {
            "entities": len(defined_ids),
            "spaces": type_counts.get("IFCSPACE", 0),
            "walls": type_counts.get("IFCWALL", 0) + type_counts.get("IFCWALLSTANDARDCASE", 0),
            "openings": type_counts.get("IFCOPENINGELEMENT", 0),
            "doors": type_counts.get("IFCDOOR", 0),
            "windows": type_counts.get("IFCWINDOW", 0),
            "furniture": type_counts.get("IFCFURNISHINGELEMENT", 0) + type_counts.get("IFCFURNITURE", 0),
        },
        "entity_counts": dict(sorted(type_counts.items())),
    }
