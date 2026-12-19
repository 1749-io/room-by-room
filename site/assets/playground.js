/* Interactive Room & Door Clearance Sandbox + Renovation Prompt Generator.
 * 100% client-side, zero backend, real-time geometric clearance maths.
 */
(function () {
  "use strict";

  var MM_PER_INCH = 25.4;
  var TARGET_CLEARANCE_MM = 850;
  var CHAIR_PULLBACK_MM = 520;

  function fmtLen(mm, unit) {
    if (unit === "imperial") {
      var totalIn = mm / MM_PER_INCH;
      if (totalIn >= 24) {
        var ft = Math.floor(totalIn / 12);
        var remIn = Math.round(totalIn - ft * 12);
        if (remIn === 12) {
          ft += 1;
          remIn = 0;
        }
        return ft + "'" + " " + remIn + '"';
      }
      return totalIn.toFixed(1) + '"';
    }
    return Math.round(mm).toLocaleString("en-GB") + " mm";
  }

  function clamp(val, lo, hi) {
    return Math.max(lo, Math.min(hi, val));
  }

  function distPointToRect(px, py, r) {
    var dx = Math.max(r.x - px, 0, px - (r.x + r.w));
    var dy = Math.max(r.y - py, 0, py - (r.y + r.h));
    return Math.hypot(dx, dy);
  }

  function rectOverlap(a, b) {
    return a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;
  }

  function distRectToRect(a, b) {
    var dx = Math.max(b.x - (a.x + a.w), a.x - (b.x + b.w), 0);
    var dy = Math.max(b.y - (a.y + a.h), a.y - (b.y + b.h), 0);
    return Math.hypot(dx, dy);
  }

  /* =========================================================================
   * TOOL 1: INTERACTIVE ROOM & DOOR CLEARANCE SANDBOX
   * ========================================================================= */
  var sandboxEl = document.getElementById("clearance-sandbox");
  if (sandboxEl) {
    var canvas = document.getElementById("sandbox-canvas");
    var ctx = canvas.getContext("2d");

    var unitToggle = document.getElementById("sb-units");
    var presetSelect = document.getElementById("sb-preset");
    var doorSelect = document.getElementById("sb-door-type");
    var tableLenInput = document.getElementById("sb-table-len");
    var tableWidInput = document.getElementById("sb-table-wid");
    var tableLenOut = document.getElementById("sb-table-len-out");
    var tableWidOut = document.getElementById("sb-table-wid-out");

    var outDoor = document.getElementById("sb-out-door");
    var outChairs = document.getElementById("sb-out-chairs");
    var outRoute = document.getElementById("sb-out-route");
    var outSummary = document.getElementById("sb-out-summary");
    var specPreview = document.getElementById("sb-spec-preview");

    var PRESETS = {
      pinched: {
        name: "Pinched Dining Room",
        roomW: 4100,
        roomH: 3650,
        doorType: "hinged",
        kitchenDoorY: 420,
        gardenDoorX: 1480,
        items: [
          { id: "table", label: "Dining Table", kind: "table", x: 1080, y: 1420, w: 1900, h: 950 },
          { id: "sideboard", label: "Sideboard", kind: "cabinet", x: 1200, y: 110, w: 1550, h: 460 },
          { id: "chair", label: "Accent Chair", kind: "armchair", x: 3240, y: 2420, w: 740, h: 740 }
        ]
      },
      fixed: {
        name: "Fixed Permitted Layout",
        roomW: 4100,
        roomH: 3650,
        doorType: "sliding",
        kitchenDoorY: 420,
        gardenDoorX: 1280,
        items: [
          { id: "table", label: "Dining Table", kind: "table", x: 1380, y: 1220, w: 1750, h: 900 },
          { id: "sideboard", label: "Sideboard", kind: "cabinet", x: 1400, y: 80, w: 1450, h: 420 },
          { id: "chair", label: "Accent Chair", kind: "armchair", x: 3260, y: 2560, w: 720, h: 740 }
        ]
      },
      conservatory: {
        name: "Conservatory Armchairs (Ryecroft)",
        roomW: 3650,
        roomH: 2500,
        doorType: "sliding",
        kitchenDoorY: 220,
        gardenDoorX: 1055,
        items: [
          { id: "table", label: "Coffee Table", kind: "coffee", x: 1320, y: 920, w: 1000, h: 560 },
          { id: "chair-w", label: "Rattan Armchair W", kind: "armchair", x: 340, y: 1540, w: 740, h: 790 },
          { id: "chair-e", label: "Rattan Armchair E", kind: "armchair", x: 2570, y: 1540, w: 740, h: 790 }
        ]
      }
    };

    var state = {
      unit: "metric",
      preset: "pinched",
      roomW: 4100,
      roomH: 3650,
      doorType: "hinged",
      kitchenDoorY: 420,
      gardenDoorX: 1480,
      items: [],
      selectedId: "table",
      draggingId: null,
      dragOffsetX: 0,
      dragOffsetY: 0,
      view: { scale: 1, ox: 0, oy: 0 }
    };

    function loadPreset(key) {
      var p = PRESETS[key] || PRESETS.pinched;
      state.preset = key;
      state.roomW = p.roomW;
      state.roomH = p.roomH;
      state.doorType = p.doorType;
      state.kitchenDoorY = p.kitchenDoorY;
      state.gardenDoorX = p.gardenDoorX;
      state.items = p.items.map(function (it) {
        return { id: it.id, label: it.label, kind: it.kind, x: it.x, y: it.y, w: it.w, h: it.h };
      });
      state.selectedId = state.items[0].id;
      if (doorSelect) doorSelect.value = state.doorType;
      var tbl = state.items[0];
      if (tableLenInput && tbl) {
        tableLenInput.value = String(clamp(tbl.w, 900, 2400));
      }
      if (tableWidInput && tbl) {
        tableWidInput.value = String(clamp(tbl.h, 500, 1100));
      }
      render();
    }

    function computeChairEnvelopes(item) {
      if (item.kind !== "table") return [];
      var chairs = [];
      var seatsPerSide = item.w >= 1650 ? 3 : 2;
      var slot = item.w / seatsPerSide;
      var cw = Math.min(460, slot - 90);
      for (var i = 0; i < seatsPerSide; i += 1) {
        var cx = item.x + i * slot + (slot - cw) / 2;
        chairs.push({ x: cx, y: item.y - CHAIR_PULLBACK_MM, w: cw, h: CHAIR_PULLBACK_MM });
        chairs.push({ x: cx, y: item.y + item.h, w: cw, h: CHAIR_PULLBACK_MM });
      }
      return chairs;
    }

    function evaluateGeometry() {
      var hingedW = 838;
      var slidingW = 1540;
      var doorInfo = {
        type: state.doorType,
        x: state.gardenDoorX,
        y: state.roomH,
        width: state.doorType === "hinged" ? hingedW : slidingW,
        clash: false,
        minDistMm: 9999
      };

      /* Collect all occupied boxes (furniture + chair pull-backs) */
      var occupied = [];
      var chairOverlap = false;
      state.items.forEach(function (it) {
        occupied.push({ item: it, rect: it, isChair: false });
        if (it.kind === "table") {
          var envelopes = computeChairEnvelopes(it);
          envelopes.forEach(function (c) {
            occupied.push({ item: it, rect: c, isChair: true });
            /* Check chair overlap against room bounds */
            if (c.x < 40 || c.y < 40 || c.x + c.w > state.roomW - 40 || c.y + c.h > state.roomH - 40) {
              chairOverlap = true;
            }
            /* Check chair overlap against other furniture */
            state.items.forEach(function (other) {
              if (other.id !== it.id && rectOverlap(c, other)) {
                chairOverlap = true;
              }
            });
          });
        }
      });

      /* Door swing / track clearance check */
      if (state.doorType === "hinged") {
        var hingeX = doorInfo.x;
        var hingeY = state.roomH;
        var arcRect = { x: hingeX, y: hingeY - hingedW, w: hingedW, h: hingedW };
        occupied.forEach(function (occ) {
          /* Distance from hinge to rect minus door radius if inside quadrant */
          var dHinge = distPointToRect(hingeX, hingeY, occ.rect);
          var inQuadrant = rectOverlap(arcRect, occ.rect);
          if (inQuadrant && dHinge < hingedW) {
            doorInfo.clash = true;
            doorInfo.minDistMm = Math.min(doorInfo.minDistMm, dHinge - hingedW);
          } else {
            doorInfo.minDistMm = Math.min(doorInfo.minDistMm, Math.max(0, dHinge - hingedW));
          }
        });
      } else {
        /* Sliding doors: 1540 mm central clear opening, 110 mm track inset inside room */
        var trackZone = { x: doorInfo.x, y: state.roomH - 110, w: slidingW, h: 110 };
        occupied.forEach(function (occ) {
          var dTrack = distRectToRect(trackZone, occ.rect);
          if (dTrack <= 0) {
            doorInfo.clash = true;
            doorInfo.minDistMm = 0;
          } else {
            doorInfo.minDistMm = Math.min(doorInfo.minDistMm, dTrack);
          }
        });
      }

      /* Carrying-shopping walking route from West Kitchen Door to South Garden Door */
      var start = { x: 180, y: state.kitchenDoorY + 420 };
      var midX = 560;
      var goal = { x: doorInfo.x + doorInfo.width / 2, y: state.roomH - 220 };

      /* Compute clear width along primary corridor along West side of room & south approach */
      var westWallClear = 9999;
      var pinchPoint = { x: 420, y: state.roomH * 0.5 };
      var corridorWaypoints = [
        { x: 0, y: start.y },
        { x: midX, y: start.y },
        { x: midX, y: Math.min(state.roomH - 360, start.y + (goal.y - start.y) * 0.55) },
        { x: Math.min(midX + 350, goal.x), y: goal.y - 120 },
        { x: goal.x, y: goal.y }
      ];

      /* Measure actual corridor gap between west wall (x=0) and nearest obstacle in y-band [start.y, goal.y] */
      var minWestCorridor = state.roomW;
      var pinchY = (start.y + goal.y) / 2;
      occupied.forEach(function (occ) {
        var r = occ.rect;
        if (r.y + r.h > 320 && r.y < state.roomH - 220) {
          if (r.x < minWestCorridor) {
            minWestCorridor = r.x;
            pinchY = clamp(r.y + r.h / 2, 420, state.roomH - 420);
          }
        }
      });

      /* Also measure south passage gap between south wall / door swing and nearest furniture */
      var southLimitY = state.doorType === "hinged" ? state.roomH - 220 : state.roomH - 110;
      var minSouthGap = state.roomH;
      var southPinchX = goal.x;
      occupied.forEach(function (occ) {
        var r = occ.rect;
        if (r.x + r.w > 450 && r.x < goal.x + 400) {
          var gap = southLimitY - (r.y + r.h);
          if (gap < minSouthGap) {
            minSouthGap = gap;
            southPinchX = clamp(r.x + r.w / 2, 500, state.roomW - 500);
          }
        }
      });

      var routeWidthMm;
      if (minWestCorridor <= minSouthGap) {
        routeWidthMm = Math.max(0, minWestCorridor);
        pinchPoint = { x: Math.max(80, minWestCorridor / 2), y: pinchY, axis: "x", span: routeWidthMm };
      } else {
        routeWidthMm = Math.max(0, minSouthGap);
        pinchPoint = { x: southPinchX, y: southLimitY - Math.max(80, minSouthGap / 2), axis: "y", span: routeWidthMm };
      }

      /* Position route polyline safely through the centre of the open west lane */
      var laneX = clamp(minWestCorridor / 2, 240, Math.min(920, goal.x));
      var southLaneY = clamp(southLimitY - Math.max(180, minSouthGap / 2), 600, state.roomH - 240);
      corridorWaypoints = [
        { x: 90, y: start.y },
        { x: laneX, y: start.y },
        { x: laneX, y: southLaneY },
        { x: goal.x, y: southLaneY },
        { x: goal.x, y: state.roomH - 70 }
      ];

      return {
        door: doorInfo,
        chairOverlap: chairOverlap,
        routeWidthMm: routeWidthMm,
        pinchPoint: pinchPoint,
        waypoints: corridorWaypoints,
        occupied: occupied
      };
    }

    function updateSpecPreview(evalRes) {
      if (!specPreview) return;
      var spec = {
        house: PRESETS[state.preset].name,
        units: state.unit,
        room_mm: { width: state.roomW, depth: state.roomH, height: 2450 },
        garden_door: {
          type: state.doorType,
          clear_width_mm: evalRes.door.width,
          offset_x_mm: state.gardenDoorX
        },
        furniture: state.items.map(function (it) {
          return { id: it.id, label: it.label, x_mm: Math.round(it.x), y_mm: Math.round(it.y), w_mm: Math.round(it.w), d_mm: Math.round(it.h) };
        }),
        route_check: {
          target_clear_mm: TARGET_CLEARANCE_MM,
          measured_clear_mm: Math.round(evalRes.routeWidthMm),
          door_clash: evalRes.door.clash,
          chair_overlap: evalRes.chairOverlap
        }
      };
      specPreview.textContent = JSON.stringify(spec, null, 2);
    }

    function render() {
      var dpr = window.devicePixelRatio || 1;
      var cssW = canvas.clientWidth || 720;
      var cssH = Math.round(cssW * 11 / 16);
      if (canvas.width !== Math.round(cssW * dpr) || canvas.height !== Math.round(cssH * dpr)) {
        canvas.width = Math.round(cssW * dpr);
        canvas.height = Math.round(cssH * dpr);
      }

      ctx.save();
      ctx.scale(dpr, dpr);
      ctx.clearRect(0, 0, cssW, cssH);

      var pad = 54;
      var scale = Math.min((cssW - pad * 2) / state.roomW, (cssH - pad * 2) / state.roomH);
      var ox = (cssW - state.roomW * scale) / 2;
      var oy = (cssH - state.roomH * scale) / 2;
      state.view = { scale: scale, ox: ox, oy: oy };

      function sx(x) { return ox + x * scale; }
      function sy(y) { return oy + y * scale; }

      var ev = evaluateGeometry();

      /* Architectural grid */
      ctx.fillStyle = "#fffdf8";
      ctx.fillRect(sx(0), sy(0), state.roomW * scale, state.roomH * scale);

      ctx.strokeStyle = "rgba(22, 60, 50, 0.08)";
      ctx.lineWidth = 1;
      for (var gx = 500; gx < state.roomW; gx += 500) {
        ctx.beginPath();
        ctx.moveTo(sx(gx), sy(0));
        ctx.lineTo(sx(gx), sy(state.roomH));
        ctx.stroke();
      }
      for (var gy = 500; gy < state.roomH; gy += 500) {
        ctx.beginPath();
        ctx.moveTo(sx(0), sy(gy));
        ctx.lineTo(sx(state.roomW), sy(gy));
        ctx.stroke();
      }

      /* Outer walls */
      var wallT = Math.max(8, 130 * scale);
      ctx.lineWidth = wallT;
      ctx.strokeStyle = "#163c32";
      ctx.strokeRect(sx(0) - wallT / 2, sy(0) - wallT / 2, state.roomW * scale + wallT, state.roomH * scale + wallT);

      /* Kitchen doorway gap on West wall */
      var kDoorW = 840;
      ctx.fillStyle = "#fffdf8";
      ctx.fillRect(sx(0) - wallT - 2, sy(state.kitchenDoorY), wallT + 4, kDoorW * scale);
      ctx.strokeStyle = "#a65a2d";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(sx(0), sy(state.kitchenDoorY));
      ctx.lineTo(sx(0), sy(state.kitchenDoorY + kDoorW));
      ctx.stroke();

      /* Kitchen label */
      ctx.fillStyle = "#4a5d54";
      ctx.font = "600 11px 'Plus Jakarta Sans', sans-serif";
      ctx.textAlign = "right";
      ctx.fillText("Kitchen", sx(0) - wallT - 6, sy(state.kitchenDoorY + kDoorW / 2) + 4);

      /* South Garden Doorway */
      var dX = state.gardenDoorX;
      var dW = ev.door.width;
      ctx.fillStyle = "#fffdf8";
      ctx.fillRect(sx(dX), sy(state.roomH) - 2, dW * scale, wallT + 4);

      if (state.doorType === "hinged") {
        ctx.save();
        ctx.fillStyle = ev.door.clash ? "rgba(158, 47, 36, 0.16)" : "rgba(200, 138, 59, 0.16)";
        ctx.strokeStyle = ev.door.clash ? "#9e2f24" : "#a65a2d";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(sx(dX), sy(state.roomH));
        ctx.arc(sx(dX), sy(state.roomH), dW * scale, -Math.PI / 2, 0);
        ctx.closePath();
        ctx.fill();
        ctx.setLineDash([5, 4]);
        ctx.stroke();
        ctx.setLineDash([]);
        /* Door leaf */
        ctx.lineWidth = 4;
        ctx.beginPath();
        ctx.moveTo(sx(dX), sy(state.roomH));
        ctx.lineTo(sx(dX), sy(state.roomH - dW));
        ctx.stroke();
        ctx.restore();
      } else {
        /* Sliding track + glass panels */
        ctx.save();
        ctx.fillStyle = ev.door.clash ? "rgba(158, 47, 36, 0.18)" : "rgba(32, 93, 72, 0.12)";
        ctx.fillRect(sx(dX), sy(state.roomH - 110), dW * scale, 110 * scale);
        ctx.strokeStyle = "#205d48";
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(sx(dX), sy(state.roomH + wallT * 0.25));
        ctx.lineTo(sx(dX + dW * 0.55), sy(state.roomH + wallT * 0.25));
        ctx.moveTo(sx(dX + dW * 0.45), sy(state.roomH + wallT * 0.65));
        ctx.lineTo(sx(dX + dW), sy(state.roomH + wallT * 0.65));
        ctx.stroke();
        ctx.restore();
      }

      /* Draw chair pull-back zones first */
      ev.occupied.forEach(function (occ) {
        if (!occ.isChair) return;
        var c = occ.rect;
        ctx.fillStyle = ev.chairOverlap ? "rgba(158, 47, 36, 0.16)" : "rgba(32, 93, 72, 0.11)";
        ctx.strokeStyle = ev.chairOverlap ? "#9e2f24" : "#5e7a6d";
        ctx.lineWidth = 1.25;
        ctx.setLineDash([4, 3]);
        ctx.fillRect(sx(c.x), sy(c.y), c.w * scale, c.h * scale);
        ctx.strokeRect(sx(c.x), sy(c.y), c.w * scale, c.h * scale);
        ctx.setLineDash([]);
      });

      /* Draw walkable route polyline */
      var routeOk = ev.routeWidthMm >= TARGET_CLEARANCE_MM;
      var routeWarn = ev.routeWidthMm >= 750 && ev.routeWidthMm < TARGET_CLEARANCE_MM;
      var routeColour = routeOk ? "#1c6b4b" : (routeWarn ? "#b26918" : "#9e2f24");

      ctx.save();
      ctx.strokeStyle = routeColour;
      ctx.lineWidth = 3;
      ctx.setLineDash([9, 6]);
      ctx.beginPath();
      ev.waypoints.forEach(function (pt, idx) {
        if (idx === 0) ctx.moveTo(sx(pt.x), sy(pt.y));
        else ctx.lineTo(sx(pt.x), sy(pt.y));
      });
      ctx.stroke();
      ctx.setLineDash([]);

      /* Pinch point callout circle */
      var pp = ev.pinchPoint;
      ctx.fillStyle = routeOk ? "rgba(28, 107, 75, 0.16)" : "rgba(158, 47, 36, 0.2)";
      ctx.beginPath();
      ctx.arc(sx(pp.x), sy(pp.y), 18, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = routeColour;
      ctx.lineWidth = 2;
      ctx.stroke();

      /* Pinch pill label */
      var pText = fmtLen(ev.routeWidthMm, state.unit) + " clear";
      ctx.font = "700 11px 'JetBrains Mono', monospace";
      var tw = ctx.measureText(pText).width + 14;
      var lx = clamp(sx(pp.x) - tw / 2, 10, cssW - tw - 10);
      var ly = clamp(sy(pp.y) - 32, 10, cssH - 28);
      ctx.fillStyle = routeColour;
      ctx.fillRect(lx, ly, tw, 20);
      ctx.fillStyle = "#fffdf8";
      ctx.textAlign = "center";
      ctx.fillText(pText, lx + tw / 2, ly + 14);
      ctx.restore();

      /* Draw draggable furniture items */
      state.items.forEach(function (it) {
        var selected = it.id === state.selectedId;
        var fill = it.kind === "table" ? "#e4d2b4" : (it.kind === "cabinet" ? "#cfd7c6" : "#d9c2a3");
        ctx.fillStyle = fill;
        ctx.strokeStyle = selected ? "#a65a2d" : "#163c32";
        ctx.lineWidth = selected ? 3 : 1.75;
        ctx.fillRect(sx(it.x), sy(it.y), it.w * scale, it.h * scale);
        ctx.strokeRect(sx(it.x), sy(it.y), it.w * scale, it.h * scale);

        ctx.fillStyle = "#163c32";
        var boxPxW = it.w * scale;
        ctx.font = (boxPxW < 105 ? "600 10px" : "600 12px") + " 'Plus Jakarta Sans', sans-serif";
        ctx.textAlign = "center";
        ctx.fillText(it.label, sx(it.x + it.w / 2), sy(it.y + it.h / 2) - 2);
        ctx.font = (boxPxW < 105 ? "500 9px" : "500 10px") + " 'JetBrains Mono', monospace";
        ctx.fillStyle = "#4a5d54";
        var dimText = state.unit === "metric"
          ? Math.round(it.w) + "x" + Math.round(it.h) + " mm"
          : fmtLen(it.w, state.unit) + " x " + fmtLen(it.h, state.unit);
        ctx.fillText(dimText, sx(it.x + it.w / 2), sy(it.y + it.h / 2) + 12);
      });

      /* Room exterior dimension annotations */
      ctx.fillStyle = "#163c32";
      ctx.font = "600 12px 'JetBrains Mono', monospace";
      ctx.textAlign = "center";
      ctx.fillText("Room width: " + fmtLen(state.roomW, state.unit), sx(state.roomW / 2), sy(0) - wallT - 12);
      ctx.fillText(
        (state.doorType === "hinged" ? "Inward hinged door (" : "Sliding doors (") + fmtLen(dW, state.unit) + ")",
        sx(dX + dW / 2),
        sy(state.roomH) + wallT + 20
      );

      ctx.save();
      ctx.translate(sx(state.roomW) + wallT + 18, sy(state.roomH / 2));
      ctx.rotate(Math.PI / 2);
      ctx.fillText("Depth: " + fmtLen(state.roomH, state.unit), 0, 0);
      ctx.restore();

      ctx.restore();

      /* Update text readouts */
      if (tableLenOut && state.items[0]) {
        tableLenOut.textContent = fmtLen(state.items[0].w, state.unit);
      }
      if (tableWidOut && state.items[0]) {
        tableWidOut.textContent = fmtLen(state.items[0].h, state.unit);
      }

      if (outDoor) {
        if (ev.door.clash) {
          outDoor.innerHTML = '<span class="pill pill-fail">CLASH</span>';
        } else {
          outDoor.innerHTML = '<span class="pill pill-pass">PASS · ' + fmtLen(ev.door.minDistMm, state.unit) + ' clear</span>';
        }
      }
      if (outChairs) {
        if (ev.chairOverlap) {
          outChairs.innerHTML = '<span class="pill pill-fail">OVERLAP</span>';
        } else {
          outChairs.innerHTML = '<span class="pill pill-pass">PASS · 520 mm pull-back</span>';
        }
      }
      if (outRoute) {
        var targetStr = fmtLen(TARGET_CLEARANCE_MM, state.unit);
        var valStr = fmtLen(ev.routeWidthMm, state.unit);
        if (routeOk) {
          outRoute.innerHTML = '<span class="pill pill-pass">PASS · ' + valStr + ' (target ' + targetStr + ')</span>';
        } else {
          outRoute.innerHTML = '<span class="pill pill-fail">PINCH · ' + valStr + ' (target ' + targetStr + ')</span>';
        }
      }
      if (outSummary) {
        if (!ev.door.clash && !ev.chairOverlap && routeOk) {
          outSummary.textContent = "Layout passes occupied route, door movement and chair pull-back targets. Ready to transfer to FreeCAD and Blender.";
        } else if (ev.door.clash) {
          outSummary.textContent = "Door movement strikes furniture or a pulled-back seat. Switch to sliding doors or drag the table clear of the arc.";
        } else if (!routeOk) {
          outSummary.textContent = "Carrying shopping from the kitchen door pinches below " + fmtLen(TARGET_CLEARANCE_MM, state.unit) + ". Drag the table east or trim its length.";
        } else {
          outSummary.textContent = "Pulled-back dining chairs collide with the wall or sideboard. Give at least 520 mm behind each seat.";
        }
      }

      updateSpecPreview(ev);
    }

    function canvasPoint(evt) {
      var rect = canvas.getBoundingClientRect();
      var cx = evt.clientX - rect.left;
      var cy = evt.clientY - rect.top;
      return {
        x: (cx - state.view.ox) / state.view.scale,
        y: (cy - state.view.oy) / state.view.scale
      };
    }

    canvas.addEventListener("pointerdown", function (evt) {
      var pt = canvasPoint(evt);
      for (var i = state.items.length - 1; i >= 0; i -= 1) {
        var it = state.items[i];
        if (pt.x >= it.x && pt.x <= it.x + it.w && pt.y >= it.y && pt.y <= it.y + it.h) {
          state.selectedId = it.id;
          state.draggingId = it.id;
          state.dragOffsetX = pt.x - it.x;
          state.dragOffsetY = pt.y - it.y;
          if (canvas.setPointerCapture) canvas.setPointerCapture(evt.pointerId);
          render();
          return;
        }
      }
    });

    canvas.addEventListener("pointermove", function (evt) {
      if (!state.draggingId) return;
      var pt = canvasPoint(evt);
      var item = state.items.find(function (it) { return it.id === state.draggingId; });
      if (!item) return;
      item.x = clamp(Math.round((pt.x - state.dragOffsetX) / 25) * 25, 40, state.roomW - item.w - 40);
      item.y = clamp(Math.round((pt.y - state.dragOffsetY) / 25) * 25, 40, state.roomH - item.h - 40);
      render();
    });

    function endDrag() {
      state.draggingId = null;
    }
    canvas.addEventListener("pointerup", endDrag);
    canvas.addEventListener("pointercancel", endDrag);

    if (unitToggle) {
      unitToggle.addEventListener("change", function () {
        state.unit = unitToggle.value;
        render();
      });
    }
    if (presetSelect) {
      presetSelect.addEventListener("change", function () {
        loadPreset(presetSelect.value);
      });
    }
    if (doorSelect) {
      doorSelect.addEventListener("change", function () {
        state.doorType = doorSelect.value;
        render();
      });
    }
    if (tableLenInput) {
      tableLenInput.addEventListener("input", function () {
        if (!state.items[0]) return;
        state.items[0].w = Number(tableLenInput.value);
        state.items[0].x = clamp(state.items[0].x, 40, state.roomW - state.items[0].w - 40);
        render();
      });
    }
    if (tableWidInput) {
      tableWidInput.addEventListener("input", function () {
        if (!state.items[0]) return;
        state.items[0].h = Number(tableWidInput.value);
        state.items[0].y = clamp(state.items[0].y, 40, state.roomH - state.items[0].h - 40);
        render();
      });
    }

    sandboxEl.querySelectorAll("[data-nudge]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var dir = btn.getAttribute("data-nudge");
        var item = state.items.find(function (it) { return it.id === state.selectedId; }) || state.items[0];
        if (!item) return;
        var step = 100;
        if (dir === "left") item.x = clamp(item.x - step, 40, state.roomW - item.w - 40);
        if (dir === "right") item.x = clamp(item.x + step, 40, state.roomW - item.w - 40);
        if (dir === "up") item.y = clamp(item.y - step, 40, state.roomH - item.h - 40);
        if (dir === "down") item.y = clamp(item.y + step, 40, state.roomH - item.h - 40);
        if (dir === "reset") {
          loadPreset(state.preset);
          return;
        }
        render();
      });
    });

    window.addEventListener("resize", render);
    loadPreset("pinched");
  }

  /* =========================================================================
   * TOOL 2: RENOVATION PROMPT GENERATOR
   * ========================================================================= */
  var promptForm = document.getElementById("prompt-generator");
  if (promptForm) {
    var pgHouse = document.getElementById("pg-house");
    var pgRoom = document.getElementById("pg-room");
    var pgMarket = document.getElementById("pg-market");
    var pgUnits = document.getElementById("pg-units");
    var pgInput = document.getElementById("pg-input");
    var pgGoal = document.getElementById("pg-goal");
    var pgHarness = document.getElementById("pg-harness");
    var pgPromptOut = document.getElementById("pg-prompt-out");
    var pgCmdOut = document.getElementById("pg-cmd-out");

    var harnessCommands = {
      "Claude Code": "python -m room_by_room.cli doctor --mcp-config claude\n# Or install the Claude Code plugin from .claude-plugin/plugin.json",
      "Codex": "python -m room_by_room.cli doctor --mcp-config codex\n# Paste the [mcp_servers.room-by-room] block into ~/.codex/config.toml",
      "Cursor": "python -m room_by_room.cli doctor --mcp-config cursor\n# Paste into .cursor/mcp.json in your workspace",
      "Antigravity": "python -m room_by_room.cli doctor --mcp-config antigravity\n# Open the repo folder and let the agent invoke room-by-room MCP tools"
    };

    function updatePrompt() {
      var house = (pgHouse.value || "Maple Cottage").trim();
      var room = pgRoom.value;
      var market = pgMarket.value;
      var units = pgUnits.value;
      var startInput = pgInput.value;
      var goal = pgGoal.value;
      var harness = pgHarness.value;

      var constraints = Array.prototype.slice.call(promptForm.querySelectorAll('input[name="pg-constraint"]:checked')).map(function (cb) {
        return cb.value;
      });

      var lines = [
        "Start a house project called \"" + house + "\" using Room by Room (" + market + " market, " + units + " dimensions).",
        "Target space: " + room + ".",
        "Starting evidence: " + startInput + ".",
        "Primary goal: " + goal + "."
      ];

      if (constraints.length > 0) {
        lines.push("Constraints and checks required:");
        constraints.forEach(function (c) {
          lines.push("- " + c);
        });
      }

      lines.push(
        "Follow AGENTS.md: keep real files private under houses/, show which dimensions are measured vs assumed, run occupied route and opening checks before rendering, and tell me the first measurement that would change your recommendation."
      );

      if (pgPromptOut) pgPromptOut.textContent = lines.join("\n");
      if (pgCmdOut) pgCmdOut.textContent = harnessCommands[harness] || harnessCommands["Claude Code"];
    }

    promptForm.addEventListener("input", updatePrompt);
    promptForm.addEventListener("change", updatePrompt);
    updatePrompt();
  }
})();
