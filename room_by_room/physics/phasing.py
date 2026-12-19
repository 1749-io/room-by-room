"""Pure-Python living-through-works CPM phasing and slip-sensitivity engine.

Zero external dependencies beyond the Python 3.11+ standard library.
Computes Critical Path Method (CPM) early/late schedules, float days, and
dependency cycle detection; checks every day/night that required household
facilities (WC, shower, kitchen, etc.) remain available; quantifies slip
knock-on delays and new conflict nights; and renders a crisp architectural
Gantt chart SVG in the Room by Room palette.
"""

from __future__ import annotations

from collections import deque
import math
from typing import Any
from xml.sax.saxutils import escape

# Room by Room brand palette
PAPER = "#f6f3eb"
PAPER_CARD = "#fbf9f4"
FOREST = "#163c32"
INK = "#1f332c"
MUTED_INK = "#4c5f58"
PASS_GREEN = "#205d48"
AMBER = "#c88a3b"
RUST = "#a6462b"
SAGE = "#8fa396"

PHASING_CAVEAT = (
    "Trial feasibility pre-check only, prepared to brief a builder, site "
    "manager or architect on living-through-works sequencing. Confirm lead "
    "times, trade availability, temporary services, drying times, and health "
    "and safety welfare arrangements before committing to dates."
)


def _parse_predecessors(raw: Any) -> list[str]:
    if raw is None or raw == "":
        return []
    if isinstance(raw, str):
        tokens = [tok.strip() for tok in raw.replace(",", " ").split() if tok.strip()]
        return tokens
    if isinstance(raw, (list, tuple)):
        return [str(tok).strip() for tok in raw if str(tok).strip()]
    raise ValueError("Task predecessors must be a list of task IDs or delimited string.")


def _parse_outages(
    raw: Any,
    required_set: set[str],
) -> list[dict[str, Any]]:
    """Parse facility outage entries into normalised dicts: {facility, unit, count, all}."""
    if not raw:
        return []
    if isinstance(raw, str):
        items: list[Any] = [tok.strip() for tok in raw.split(",") if tok.strip()]
    elif isinstance(raw, dict):
        items = [{"facility": k, "count": v} for k, v in raw.items()]
    elif isinstance(raw, (list, tuple)):
        items = list(raw)
    else:
        raise ValueError("Task outages must be a list, dict, or comma-separated string.")

    parsed: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item, str):
            text = item.strip().lower()
            if not text:
                continue
            if ":" in text:
                p0, p1 = [p.strip() for p in text.split(":", 1)]
                if p0 == "all":
                    parsed.append({"facility": p1, "unit": None, "count": None, "all": True})
                elif p1 == "all":
                    parsed.append({"facility": p0, "unit": None, "count": None, "all": True})
                elif p0 in required_set:
                    parsed.append({"facility": p0, "unit": p1, "count": 1, "all": False})
                elif p1 in required_set:
                    parsed.append({"facility": p1, "unit": p0, "count": 1, "all": False})
                else:
                    parsed.append({"facility": p0, "unit": p1, "count": 1, "all": False})
            else:
                parsed.append({"facility": text, "unit": None, "count": 1, "all": False})
        elif isinstance(item, dict):
            fac = str(item.get("facility", "")).strip().lower()
            if not fac:
                raise ValueError("Outage dictionary must include a non-empty 'facility' key.")
            is_all = bool(item.get("all", False)) or str(item.get("count", "")).strip().lower() == "all"
            unit = str(item["unit"]).strip().lower() if item.get("unit") else None
            count = None if is_all else int(item.get("count", 1))
            parsed.append({"facility": fac, "unit": unit, "count": count, "all": is_all})
        else:
            raise ValueError("Each outage entry must be a string or dict.")
    return parsed


def _normalise_tasks(
    tasks: list[dict[str, Any]],
    required_set: set[str],
) -> list[dict[str, Any]]:
    if not isinstance(tasks, (list, tuple)) or not tasks:
        raise ValueError("tasks must be a non-empty list of task dictionaries.")

    normalised: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for idx, raw in enumerate(tasks):
        if not isinstance(raw, dict):
            raise ValueError(f"Task at index {idx} must be a dictionary.")
        tid = str(raw.get("id", raw.get("task_id", ""))).strip()
        if not tid:
            raise ValueError(f"Task at index {idx} is missing a non-empty 'id'.")
        if tid in seen_ids:
            raise ValueError(f"Duplicate task id '{tid}'.")
        seen_ids.add(tid)

        name = str(raw.get("name", raw.get("task", tid))).strip() or tid
        phase = str(raw.get("phase", "Works")).strip() or "Works"
        duration = float(raw.get("duration_days", 0.0))
        if duration < 0.0:
            raise ValueError(f"Task '{tid}' duration_days cannot be negative ({duration}).")
        not_before = float(raw.get("not_before_day", 0.0))
        if not_before < 0.0:
            raise ValueError(f"Task '{tid}' not_before_day cannot be negative ({not_before}).")

        preds = _parse_predecessors(raw.get("predecessors", raw.get("depends_on")))
        if tid in preds:
            raise ValueError(f"Dependency cycle detected: task '{tid}' depends on itself.")

        raw_outages = (
            raw.get("outages")
            if "outages" in raw
            else raw.get("disables", raw.get("facilities_offline", raw.get("offline_facilities")))
        )
        outages = _parse_outages(raw_outages, required_set)

        normalised.append(
            {
                "id": tid,
                "name": name,
                "phase": phase,
                "duration_days": duration,
                "not_before_day": not_before,
                "predecessors": preds,
                "outages": outages,
                "order_index": idx,
            }
        )

    for task in normalised:
        for pred in task["predecessors"]:
            if pred not in seen_ids:
                raise ValueError(
                    f"Task '{task['id']}' lists unknown predecessor '{pred}'."
                )
    return normalised


def _find_cycle_path(tasks_by_id: dict[str, dict[str, Any]], remaining: set[str]) -> list[str]:
    """Return a concrete cycle path A -> B -> ... -> A among remaining cyclic nodes."""
    # Build predecessor-to-successor adjacency on remaining nodes
    adj: dict[str, list[str]] = {tid: [] for tid in remaining}
    for tid in remaining:
        for pred in tasks_by_id[tid]["predecessors"]:
            if pred in remaining:
                adj[pred].append(tid)

    state: dict[str, int] = {tid: 0 for tid in remaining}  # 0=unvisited, 1=stack, 2=done
    stack: list[str] = []

    def dfs(node: str) -> list[str] | None:
        state[node] = 1
        stack.append(node)
        for nxt in adj[node]:
            if state[nxt] == 1:
                idx = stack.index(nxt)
                return stack[idx:] + [nxt]
            if state[nxt] == 0:
                found = dfs(nxt)
                if found:
                    return found
        stack.pop()
        state[node] = 2
        return None

    for start in sorted(remaining):
        if state[start] == 0:
            cycle = dfs(start)
            if cycle:
                return cycle
    return sorted(remaining)


def _solve_cpm(
    norm_tasks: list[dict[str, Any]],
    required_facilities: tuple[str, ...],
    facility_counts: dict[str, int] | None,
) -> dict[str, Any]:
    """Compute CPM forward/backward pass and day-by-day facility conflict audit."""
    by_id = {t["id"]: t for t in norm_tasks}
    successors: dict[str, list[str]] = {t["id"]: [] for t in norm_tasks}
    in_degree: dict[str, int] = {t["id"]: len(t["predecessors"]) for t in norm_tasks}

    for t in norm_tasks:
        for pred in t["predecessors"]:
            successors[pred].append(t["id"])

    # Kahn topological sort
    queue = deque([t["id"] for t in norm_tasks if in_degree[t["id"]] == 0])
    topo: list[str] = []
    while queue:
        curr = queue.popleft()
        topo.append(curr)
        for nxt in successors[curr]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                queue.append(nxt)

    if len(topo) != len(norm_tasks):
        remaining = {t["id"] for t in norm_tasks} - set(topo)
        cycle = _find_cycle_path(by_id, remaining)
        raise ValueError(f"Dependency cycle detected involving tasks: {' -> '.join(cycle)}")

    # Forward pass
    es: dict[str, float] = {}
    ef: dict[str, float] = {}
    for tid in topo:
        t = by_id[tid]
        start_val = t["not_before_day"]
        for pred in t["predecessors"]:
            if ef[pred] > start_val:
                start_val = ef[pred]
        es[tid] = start_val
        ef[tid] = start_val + t["duration_days"]

    total_duration = max(ef.values(), default=0.0)

    # Backward pass
    ls: dict[str, float] = {}
    lf: dict[str, float] = {}
    for tid in reversed(topo):
        t = by_id[tid]
        if not successors[tid]:
            lf_val = total_duration
        else:
            lf_val = min(ls[s] for s in successors[tid])
        lf[tid] = lf_val
        ls[tid] = lf_val - t["duration_days"]

    scheduled_tasks: list[dict[str, Any]] = []
    critical_path: list[str] = []
    for t in norm_tasks:
        tid = t["id"]
        total_float = max(0.0, ls[tid] - es[tid])
        if successors[tid]:
            free_float = max(0.0, min(es[s] for s in successors[tid]) - ef[tid])
        else:
            free_float = max(0.0, total_duration - ef[tid])
        is_crit = abs(total_float) < 1e-9

        scheduled_tasks.append(
            {
                "id": tid,
                "name": t["name"],
                "phase": t["phase"],
                "duration_days": round(t["duration_days"], 3),
                "not_before_day": round(t["not_before_day"], 3),
                "predecessors": list(t["predecessors"]),
                "successors": list(successors[tid]),
                "outages": [dict(o) for o in t["outages"]],
                "early_start": round(es[tid], 3),
                "early_finish": round(ef[tid], 3),
                "late_start": round(ls[tid], 3),
                "late_finish": round(lf[tid], 3),
                "total_float": round(total_float, 3),
                "free_float": round(free_float, 3),
                "is_critical": is_crit,
            }
        )

    # Order critical path in topological sequence
    for tid in topo:
        if abs(ls[tid] - es[tid]) < 1e-9:
            critical_path.append(tid)

    # Determine facility inventory counts (supporting both explicit counts and named units)
    req_list = [str(f).strip().lower() for f in required_facilities if str(f).strip()]
    named_units: dict[str, set[str]] = {f: set() for f in req_list}
    for t in norm_tasks:
        for out in t["outages"]:
            fac = out["facility"]
            if fac in named_units and out["unit"]:
                named_units[fac].add(out["unit"])

    inventory: dict[str, int] = {}
    explicit = {str(k).strip().lower(): int(v) for k, v in (facility_counts or {}).items()}
    for fac in req_list:
        if fac in explicit:
            inventory[fac] = max(1, explicit[fac])
        elif len(named_units[fac]) >= 2:
            inventory[fac] = len(named_units[fac])
        else:
            inventory[fac] = 1

    # Day-by-day (1-indexed working day / night) facility check
    total_days_int = int(math.ceil(total_duration))
    daily_status: list[dict[str, Any]] = []
    conflict_days: list[dict[str, Any]] = []

    for day in range(1, total_days_int + 1):
        d_start = float(day - 1)
        d_end = float(day)
        active = [
            st
            for st in scheduled_tasks
            if st["duration_days"] > 0.0 and st["early_start"] < d_end - 1e-9 and st["early_finish"] > d_start + 1e-9
        ]

        avail_map: dict[str, int] = {}
        missing: list[str] = []
        causing_by_fac: dict[str, list[str]] = {}

        for fac in req_list:
            total_u = inventory[fac]
            offline_named: set[str] = set()
            offline_anon = 0
            all_down = False
            causes: list[str] = []

            for st in active:
                for out in st["outages"]:
                    if out["facility"] != fac:
                        continue
                    causes.append(st["id"])
                    if out["all"]:
                        all_down = True
                    elif out["unit"]:
                        offline_named.add(out["unit"])
                    else:
                        offline_anon += int(out["count"] or 1)

            offline_total = total_u if all_down else min(total_u, len(offline_named) + offline_anon)
            remaining_u = max(0, total_u - offline_total)
            avail_map[fac] = remaining_u
            if remaining_u == 0:
                missing.append(fac)
                causing_by_fac[fac] = sorted(set(causes))

        is_conflict = bool(missing)
        day_rec = {
            "day": day,
            "active_tasks": [st["id"] for st in active],
            "facilities_available": avail_map,
            "missing_facilities": missing,
            "is_conflict": is_conflict,
        }
        daily_status.append(day_rec)

        if is_conflict:
            all_causes = sorted({tid for tids in causing_by_fac.values() for tid in tids})
            conflict_days.append(
                {
                    "day": day,
                    "missing_facilities": missing,
                    "causing_tasks": all_causes,
                    "causing_by_facility": causing_by_fac,
                    "summary": (
                        f"Day/Night {day}: no working {', '.join(missing)} "
                        f"(caused by {', '.join(all_causes)})"
                    ),
                }
            )

    return {
        "tasks": scheduled_tasks,
        "total_duration_days": round(total_duration, 3),
        "total_working_days": total_days_int,
        "critical_path": critical_path,
        "required_facilities": req_list,
        "facility_inventory": inventory,
        "daily_status": daily_status,
        "conflict_days": conflict_days,
        "conflict_count": len(conflict_days),
        "living_through_ok": len(conflict_days) == 0,
    }


def analyse_programme(
    tasks: list[dict[str, Any]],
    *,
    required_facilities: tuple[str, ...] = ("wc", "shower", "kitchen"),
    slip_task: str | None = None,
    slip_days: float = 0.0,
    facility_counts: dict[str, int] | None = None,
    project_name: str = "Living-Through-Works Programme",
) -> dict[str, Any]:
    """Run CPM phasing, living-through facility audit, and optional slip sensitivity.

    Computes early/late start & finish days, total float, critical path, and
    exact conflict days/nights when required household facilities drop to zero.
    When `slip_task` and non-zero `slip_days` are supplied, runs both baseline
    and slipped schedules and quantifies knock-on duration and conflict impact.
    """
    req_tuple = tuple(str(f).strip().lower() for f in required_facilities if str(f).strip())
    req_set = set(req_tuple)
    norm_tasks = _normalise_tasks(tasks, req_set)

    baseline = _solve_cpm(norm_tasks, req_tuple, facility_counts)

    if slip_task is None or float(slip_days) == 0.0:
        return {
            "project_name": project_name,
            **baseline,
            "baseline": None,
            "slip_analysis": None,
            "caveat": PHASING_CAVEAT,
        }

    slip_id = str(slip_task).strip()
    known_ids = {t["id"] for t in norm_tasks}
    if slip_id not in known_ids:
        raise ValueError(f"Unknown slip_task '{slip_id}'. Available tasks: {', '.join(sorted(known_ids))}")

    delta_d = float(slip_days)
    slipped_inputs: list[dict[str, Any]] = []
    for t in norm_tasks:
        copy_t = dict(t)
        if copy_t["id"] == slip_id:
            copy_t["duration_days"] = max(0.0, copy_t["duration_days"] + delta_d)
        slipped_inputs.append(copy_t)

    slipped = _solve_cpm(slipped_inputs, req_tuple, facility_counts)

    base_by_id = {st["id"]: st for st in baseline["tasks"]}
    affected_tasks: list[dict[str, Any]] = []
    for st in slipped["tasks"]:
        bt = base_by_id[st["id"]]
        start_shift = round(st["early_start"] - bt["early_start"], 3)
        finish_shift = round(st["early_finish"] - bt["early_finish"], 3)
        if abs(start_shift) > 1e-9 or abs(finish_shift) > 1e-9:
            affected_tasks.append(
                {
                    "id": st["id"],
                    "name": st["name"],
                    "start_shift_days": start_shift,
                    "finish_shift_days": finish_shift,
                    "baseline_start": bt["early_start"],
                    "slipped_start": st["early_start"],
                    "baseline_finish": bt["early_finish"],
                    "slipped_finish": st["early_finish"],
                }
            )

    base_conflict_set = {c["day"] for c in baseline["conflict_days"]}
    slip_conflict_set = {c["day"] for c in slipped["conflict_days"]}
    new_conflicts = sorted(slip_conflict_set - base_conflict_set)
    resolved_conflicts = sorted(base_conflict_set - slip_conflict_set)

    slip_analysis = {
        "slip_task": slip_id,
        "slip_days": delta_d,
        "baseline_duration_days": baseline["total_duration_days"],
        "slipped_duration_days": slipped["total_duration_days"],
        "duration_delta_days": round(slipped["total_duration_days"] - baseline["total_duration_days"], 3),
        "baseline_conflict_count": baseline["conflict_count"],
        "slipped_conflict_count": slipped["conflict_count"],
        "new_conflict_days": new_conflicts,
        "resolved_conflict_days": resolved_conflicts,
        "affected_tasks": affected_tasks,
    }

    return {
        "project_name": project_name,
        **slipped,
        "baseline": {
            "total_duration_days": baseline["total_duration_days"],
            "conflict_count": baseline["conflict_count"],
            "conflict_days": baseline["conflict_days"],
            "tasks": baseline["tasks"],
        },
        "slip_analysis": slip_analysis,
        "caveat": PHASING_CAVEAT,
    }


def render_gantt_svg(result: dict[str, Any]) -> str:
    """Render a crisp architectural Gantt chart SVG with CPM & conflict highlights."""
    tasks = list(result.get("tasks", []))
    total_days = max(1, int(result.get("total_working_days", math.ceil(result.get("total_duration_days", 1)))))
    total_dur = float(result.get("total_duration_days", total_days))
    critical_path = list(result.get("critical_path", []))
    conflict_days = list(result.get("conflict_days", []))
    conflict_map = {int(c["day"]): c for c in conflict_days}
    slip = result.get("slip_analysis")
    baseline = result.get("baseline")
    base_by_id = {t["id"]: t for t in (baseline["tasks"] if baseline else [])}
    project_name = str(result.get("project_name", "Living-Through-Works Programme"))
    caveat = str(result.get("caveat", PHASING_CAVEAT))

    width = 1280
    row_h = 38.0
    n_rows = max(1, len(tasks))
    gantt_top = 150.0
    gantt_h = max(240.0, n_rows * row_h + 36.0)
    footer_y = gantt_top + gantt_h + 20.0
    height = int(max(620, footer_y + 132))

    # Columns inside main chart card
    card_x, card_y, card_w = 40.0, 102.0, 1200.0
    card_h = gantt_h + 56.0
    label_w = 310.0
    grid_x0 = card_x + label_w
    grid_x1 = card_x + card_w - 26.0
    grid_w = grid_x1 - grid_x0
    day_w = grid_w / float(total_days)

    def dx(day_val: float) -> float:
        return grid_x0 + (day_val / float(total_days)) * grid_w

    conflict_count = len(conflict_days)
    live_col = PASS_GREEN if conflict_count == 0 else RUST
    live_txt = "LIVEABLE (0 CONFLICTS)" if conflict_count == 0 else f"{conflict_count} CONFLICT NIGHT(S)"

    subtitle_parts = [
        f"Critical path: {' -> '.join(critical_path[:6])}{'...' if len(critical_path) > 6 else ''}",
        f"Required facilities: {', '.join(result.get('required_facilities', []))}",
    ]
    if slip:
        subtitle_parts.append(
            f"Slip test: {slip['slip_task']} +{slip['slip_days']:g}d (total {slip['duration_delta_days']:+g}d)"
        )
    subtitle = " | ".join(subtitle_parts)

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-labelledby="gantt-title">',
        f'  <title id="gantt-title">{escape(project_name)} Gantt &amp; Living-Through Check</title>',
        "  <defs>",
        f'    <marker id="dep-arrow-crit" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="5.5" markerHeight="5.5" orient="auto">',
        f'      <path d="M 0 1 L 7 4 L 0 7 z" fill="{FOREST}"/>',
        "    </marker>",
        f'    <marker id="dep-arrow-norm" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="5" markerHeight="5" orient="auto">',
        f'      <path d="M 0 1 L 7 4 L 0 7 z" fill="{SAGE}"/>',
        "    </marker>",
        "  </defs>",
        f'  <rect x="0" y="0" width="{width}" height="{height}" fill="{PAPER}"/>',
        f'  <rect x="14" y="14" width="{width - 28}" height="{height - 28}" rx="8" fill="none" stroke="{FOREST}" stroke-width="1.5"/>',
        # Header title block
        '  <g class="title-block">',
        f'    <text x="38" y="48" font-size="24" font-weight="700" fill="{FOREST}" font-family="Georgia, serif">{escape(project_name)}</text>',
        f'    <text x="38" y="70" font-size="10.8" fill="{MUTED_INK}" font-family="system-ui, sans-serif">{escape(subtitle)}</text>',
        # Summary chips
        f'    <rect x="752" y="28" width="144" height="46" rx="5" fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>',
        f'    <text x="764" y="45" font-size="8.2" font-weight="700" fill="{MUTED_INK}" letter-spacing="0.6" font-family="system-ui, sans-serif">TOTAL DURATION</text>',
        f'    <text x="764" y="64" font-size="13.5" font-weight="700" fill="{FOREST}" font-family="Georgia, serif">{total_dur:g} work days</text>',
        f'    <rect x="906" y="28" width="144" height="46" rx="5" fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>',
        f'    <text x="918" y="45" font-size="8.2" font-weight="700" fill="{MUTED_INK}" letter-spacing="0.6" font-family="system-ui, sans-serif">CRITICAL TASKS</text>',
        f'    <text x="918" y="64" font-size="13.5" font-weight="700" fill="{FOREST}" font-family="Georgia, serif">{len(critical_path)} of {len(tasks)} tasks</text>',
        f'    <rect x="1060" y="28" width="180" height="46" rx="5" fill="{live_col}"/>',
        f'    <text x="1150" y="46" text-anchor="middle" font-size="8.2" font-weight="700" fill="{PAPER_CARD}" fill-opacity="0.88" letter-spacing="0.7" font-family="system-ui, sans-serif">OCCUPANCY CHECK</text>',
        f'    <text x="1150" y="64" text-anchor="middle" font-size="11.5" font-weight="700" fill="{PAPER_CARD}" font-family="Georgia, serif">{live_txt}</text>',
        f'    <line x1="36" y1="86" x2="{width - 36}" y2="86" stroke="{FOREST}" stroke-width="1.2"/>',
        "  </g>",
    ]

    # === MAIN GANTT CANVAS ===
    lines.append('  <g class="gantt-chart">')
    lines.append(
        f'    <rect x="{card_x:.1f}" y="{card_y:.1f}" width="{card_w:.1f}" height="{card_h:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="{card_x + 16:.1f}" y="{card_y + 24:.1f}" font-size="10.5" font-weight="700" '
        f'fill="{FOREST}" letter-spacing="0.7" font-family="system-ui, sans-serif">PHASE / TASK</text>'
    )
    lines.append(
        f'    <text x="{grid_x0:.1f}" y="{card_y + 24:.1f}" font-size="10.5" font-weight="700" '
        f'fill="{FOREST}" letter-spacing="0.7" font-family="system-ui, sans-serif">WORKING DAY TIMELINE (DAY 1 TO DAY {total_days})</text>'
    )
    lines.append(
        f'    <line x1="{card_x + 12:.1f}" y1="{gantt_top - 4:.1f}" x2="{card_x + card_w - 12:.1f}" '
        f'y2="{gantt_top - 4:.1f}" stroke="{FOREST}" stroke-width="1.0"/>'
    )

    # Vertical day gridlines + conflict night highlights
    label_step = 1 if total_days <= 24 else (2 if total_days <= 48 else 5)
    grid_bottom = gantt_top + n_rows * row_h + 10.0

    for d in range(1, total_days + 1):
        x_left = dx(d - 1)
        x_mid = x_left + 0.5 * day_w
        if d in conflict_map:
            lines.append(
                f'    <rect x="{x_left:.1f}" y="{gantt_top - 3:.1f}" width="{day_w:.1f}" '
                f'height="{grid_bottom - gantt_top + 3:.1f}" fill="{RUST}" fill-opacity="0.14"/>'
            )
            lines.append(
                f'    <rect x="{x_left + 1:.1f}" y="{gantt_top - 22:.1f}" width="{max(12.0, day_w - 2):.1f}" '
                f'height="15" rx="2.5" fill="{RUST}"/>'
            )
            lines.append(
                f'    <text x="{x_mid:.1f}" y="{gantt_top - 11.5:.1f}" text-anchor="middle" font-size="8.0" '
                f'font-weight="700" fill="{PAPER_CARD}" font-family="system-ui, sans-serif">D{d}!</text>'
            )
        elif d % label_step == 0 or d == 1 or d == total_days:
            lines.append(
                f'    <text x="{x_mid:.1f}" y="{gantt_top - 11.5:.1f}" text-anchor="middle" font-size="8.2" '
                f'fill="{MUTED_INK}" font-family="system-ui, sans-serif">D{d}</text>'
            )

        is_week = (d - 1) % 5 == 0
        lines.append(
            f'    <line x1="{x_left:.1f}" y1="{gantt_top - 3:.1f}" x2="{x_left:.1f}" y2="{grid_bottom:.1f}" '
            f'stroke="{SAGE}" stroke-width="{"1.0" if is_week else "0.5"}" '
            f'stroke-dasharray="{"none" if is_week else "2 3"}" stroke-opacity="{"0.65" if is_week else "0.45"}"/>'
        )
    lines.append(
        f'    <line x1="{grid_x1:.1f}" y1="{gantt_top - 3:.1f}" x2="{grid_x1:.1f}" y2="{grid_bottom:.1f}" '
        f'stroke="{SAGE}" stroke-width="0.9"/>'
    )

    # Row backdrops and Y-centres map for dependency arrows
    row_y_mid: dict[str, float] = {}
    for idx, t in enumerate(tasks):
        ry_top = gantt_top + idx * row_h
        cy = ry_top + row_h / 2.0
        row_y_mid[t["id"]] = cy
        if idx % 2 == 1:
            lines.append(
                f'    <rect x="{card_x + 8:.1f}" y="{ry_top:.1f}" width="{card_w - 16:.1f}" '
                f'height="{row_h:.1f}" fill="#f1ede3" fill-opacity="0.45"/>'
            )

        # Left task label
        phase_tag = str(t["phase"])[:12]
        name_txt = str(t["name"])
        if len(name_txt) > 30:
            name_txt = name_txt[:28] + "..."
        lines.append(
            f'    <text x="{card_x + 16:.1f}" y="{cy - 2:.1f}" font-size="9.6" font-weight="700" '
            f'fill="{FOREST if t["is_critical"] else INK}" font-family="system-ui, sans-serif">{escape(name_txt)}</text>'
        )
        outage_tags = sorted({o["facility"] for o in t["outages"]})
        meta_txt = f"{t['id']} | {phase_tag} | {t['duration_days']:g}d"
        if outage_tags:
            meta_txt += f" | off: {','.join(outage_tags)}"
        lines.append(
            f'    <text x="{card_x + 16:.1f}" y="{cy + 11:.1f}" font-size="8.0" '
            f'fill="{RUST if outage_tags else MUTED_INK}" font-family="system-ui, sans-serif">{escape(meta_txt)}</text>'
        )

    # Dependency elbow arrows (drawn behind task bars)
    lines.append('    <g class="dependencies">')
    task_map = {t["id"]: t for t in tasks}
    for t in tasks:
        for pred_id in t["predecessors"]:
            pred = task_map.get(pred_id)
            if pred is None:
                continue
            x_from = dx(pred["early_finish"])
            y_from = row_y_mid[pred_id]
            x_to = dx(t["early_start"])
            y_to = row_y_mid[t["id"]]
            is_crit_edge = pred["is_critical"] and t["is_critical"] and abs(t["early_start"] - pred["early_finish"]) < 1e-6
            col = FOREST if is_crit_edge else SAGE
            sw = "1.4" if is_crit_edge else "1.0"
            marker = "url(#dep-arrow-crit)" if is_crit_edge else "url(#dep-arrow-norm)"
            mid_x = max(x_from + 6.0, x_to - 8.0)
            if x_to >= x_from + 6.0:
                path_d = f"M {x_from:.1f} {y_from:.1f} L {mid_x:.1f} {y_from:.1f} L {mid_x:.1f} {y_to:.1f} L {x_to - 2:.1f} {y_to:.1f}"
            else:
                jog_y = y_from + (12.0 if y_to >= y_from else -12.0)
                path_d = (
                    f"M {x_from:.1f} {y_from:.1f} L {x_from + 6:.1f} {y_from:.1f} "
                    f"L {x_from + 6:.1f} {jog_y:.1f} L {x_to - 8:.1f} {jog_y:.1f} "
                    f"L {x_to - 8:.1f} {y_to:.1f} L {x_to - 2:.1f} {y_to:.1f}"
                )
            lines.append(
                f'      <path d="{path_d}" fill="none" stroke="{col}" stroke-width="{sw}" marker-end="{marker}"/>'
            )
    lines.append("    </g>")

    # Task bars, float tails, and ghost baseline bars (if slip active)
    lines.append('    <g class="task-bars">')
    for t in tasks:
        cy = row_y_mid[t["id"]]
        x0 = dx(t["early_start"])
        x1 = dx(t["early_finish"])
        bar_h = 20.0
        bar_y = cy - bar_h / 2.0

        # Baseline ghost bar when slip shifted this task
        if t["id"] in base_by_id:
            bt = base_by_id[t["id"]]
            if abs(bt["early_start"] - t["early_start"]) > 1e-6 or abs(bt["early_finish"] - t["early_finish"]) > 1e-6:
                bx0 = dx(bt["early_start"])
                bx1 = dx(bt["early_finish"])
                lines.append(
                    f'      <rect x="{bx0:.1f}" y="{bar_y - 3:.1f}" width="{max(4.0, bx1 - bx0):.1f}" '
                    f'height="{bar_h + 6:.1f}" rx="3" fill="none" stroke="{AMBER}" stroke-width="1.2" stroke-dasharray="3 2"/>'
                )

        # Float tail for non-critical tasks
        if t["total_float"] > 0.05 and t["duration_days"] > 0.0:
            xf = dx(t["late_finish"])
            lines.append(
                f'      <rect x="{x1:.1f}" y="{cy - 4:.1f}" width="{max(2.0, xf - x1):.1f}" '
                f'height="8" rx="2" fill="{SAGE}" fill-opacity="0.32" stroke="{SAGE}" stroke-width="0.8" stroke-dasharray="3 2"/>'
            )

        if t["duration_days"] <= 0.0:
            # Milestone diamond
            lines.append(
                f'      <polygon points="{x0:.1f},{cy - 8:.1f} {x0 + 8:.1f},{cy:.1f} {x0:.1f},{cy + 8:.1f} {x0 - 8:.1f},{cy:.1f}" '
                f'fill="{AMBER}" stroke="{FOREST}" stroke-width="1.3"/>'
            )
            lines.append(
                f'      <text x="{x0 + 12:.1f}" y="{cy + 3.5:.1f}" font-size="8.4" font-weight="700" '
                f'fill="{INK}" font-family="system-ui, sans-serif">Day {t["early_start"]:g}</text>'
            )
        else:
            bw = max(6.0, x1 - x0)
            fill_col = FOREST if t["is_critical"] else PASS_GREEN
            lines.append(
                f'      <rect x="{x0:.1f}" y="{bar_y:.1f}" width="{bw:.1f}" height="{bar_h:.1f}" rx="4" '
                f'fill="{fill_col}"/>'
            )
            if t["is_critical"]:
                # Amber accent strip along critical task left edge
                lines.append(
                    f'      <rect x="{x0:.1f}" y="{bar_y:.1f}" width="5" height="{bar_h:.1f}" rx="2" fill="{AMBER}"/>'
                )
            bar_lbl = f"D{int(t['early_start']) + 1}-D{int(math.ceil(t['early_finish']))}"
            if bw >= 54.0:
                lines.append(
                    f'      <text x="{x0 + bw / 2.0 + 2:.1f}" y="{cy + 3.2:.1f}" text-anchor="middle" font-size="8.3" '
                    f'font-weight="700" fill="{PAPER_CARD}" font-family="system-ui, sans-serif">{bar_lbl}</text>'
                )
            else:
                lines.append(
                    f'      <text x="{x1 + 5:.1f}" y="{cy + 3.2:.1f}" font-size="8.1" font-weight="600" '
                    f'fill="{INK}" font-family="system-ui, sans-serif">{bar_lbl}</text>'
                )
    lines.append("    </g>")
    lines.append("  </g>")

    # === FOOTER: Drawing Key, Conflict Summary & Caveat ===
    lines.append('  <g class="footer-key">')
    lines.append(
        f'    <rect x="40" y="{footer_y:.1f}" width="1200" height="106" rx="6" fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    key_items = [
        (f'<rect x="0" y="-6" width="22" height="12" rx="2" fill="{FOREST}"/><rect x="0" y="-6" width="4" height="12" rx="1" fill="{AMBER}"/>', "Critical path task"),
        (f'<rect x="0" y="-6" width="22" height="12" rx="2" fill="{PASS_GREEN}"/>', "Non-critical task"),
        (f'<rect x="0" y="-4" width="22" height="8" rx="2" fill="{SAGE}" fill-opacity="0.35" stroke="{SAGE}" stroke-width="0.9" stroke-dasharray="3 2"/>', "Available float"),
        (f'<rect x="0" y="-6" width="22" height="12" rx="2" fill="{RUST}" fill-opacity="0.24" stroke="{RUST}" stroke-width="1.1"/>', "Facility conflict day"),
        (f'<rect x="0" y="-6" width="22" height="12" rx="2" fill="none" stroke="{AMBER}" stroke-width="1.2" stroke-dasharray="3 2"/>', "Baseline before slip"),
    ]
    for idx, (icon, lbl) in enumerate(key_items):
        kx = 56.0 + idx * 234.0
        ky = footer_y + 24.0
        lines.append(f'    <g transform="translate({kx:.1f} {ky:.1f})">')
        lines.append(f"      {icon}")
        lines.append(f'      <text x="30" y="3.5" font-size="9.2" fill="{INK}" font-family="system-ui, sans-serif">{escape(lbl)}</text>')
        lines.append("    </g>")

    # Conflict summary line
    if conflict_days:
        c_summary = "Conflicts: " + "; ".join(c["summary"] for c in conflict_days[:3])
        if len(conflict_days) > 3:
            c_summary += f" (+{len(conflict_days) - 3} more)"
        c_col = RUST
    else:
        c_summary = "All required household facilities remain available on every working day and night."
        c_col = PASS_GREEN
    lines.append(
        f'    <text x="56" y="{footer_y + 52:.1f}" font-size="9.5" font-weight="700" fill="{c_col}" '
        f'font-family="system-ui, sans-serif">{escape(c_summary)}</text>'
    )
    lines.append(
        f'    <line x1="56" y1="{footer_y + 62:.1f}" x2="1224" y2="{footer_y + 62:.1f}" stroke="{SAGE}" stroke-width="0.8"/>'
    )
    lines.append(
        f'    <rect x="56" y="{footer_y + 72:.1f}" width="118" height="22" rx="3" fill="{AMBER}"/>'
    )
    lines.append(
        f'    <text x="115" y="{footer_y + 86.5:.1f}" text-anchor="middle" font-size="8.4" font-weight="700" '
        f'fill="{PAPER_CARD}" letter-spacing="0.5" font-family="system-ui, sans-serif">TRIAL PRE-CHECK</text>'
    )
    lines.append(
        f'    <text x="186" y="{footer_y + 86.5:.1f}" font-size="9.1" fill="{MUTED_INK}" '
        f'font-family="system-ui, sans-serif">{escape(caveat)}</text>'
    )
    lines.append("  </g>")
    lines.append("</svg>")
    return "\n".join(lines) + "\n"
