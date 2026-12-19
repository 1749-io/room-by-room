/* Interactive Room & Door Clearance Sandbox + Auto-Optimise + Turning Circle +
 * Zero-Upload Floor Plan Image Tracer & Calibrator +
 * Renovation Prompt Generator + Trial Steel Beam Deflection Estimator +
 * Multi-Market Budget Calculator + Lighting, IP Wet-Zone & Extract Fan (MEP) Calculator.
 * 100% client-side, zero backend, zero uploads.
 */
(function () {
  "use strict";

  var MM_PER_INCH = 25.4;
  var MM_PER_FOOT = 304.8;
  var TARGET_CLEARANCE_MM = 850;
  var CHAIR_PULLBACK_MM = 520;
  var TURNING_DIAM_MM = 1500;
  var TURNING_RADIUS_MM = TURNING_DIAM_MM / 2;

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
        return ft + "' " + remIn + '"';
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
   * TOOL 1A / 1B TAB SWITCHER
   * ========================================================================= */
  var tabSandbox = document.getElementById("tab-sandbox");
  var tabTracer = document.getElementById("tab-tracer");
  var panelSandbox = document.getElementById("panel-sandbox");
  var panelTracer = document.getElementById("panel-tracer");
  var onTracerShow = null;
  var onSandboxShow = null;

  function activateStudioTab(which) {
    var isTracer = which === "tracer";
    if (tabSandbox) tabSandbox.setAttribute("aria-selected", String(!isTracer));
    if (tabTracer) tabTracer.setAttribute("aria-selected", String(isTracer));
    if (panelSandbox) panelSandbox.hidden = isTracer;
    if (panelTracer) panelTracer.hidden = !isTracer;
    if (isTracer && typeof onTracerShow === "function") {
      window.requestAnimationFrame(onTracerShow);
    } else if (!isTracer && typeof onSandboxShow === "function") {
      window.requestAnimationFrame(onSandboxShow);
    }
  }

  if (tabSandbox && tabTracer) {
    tabSandbox.addEventListener("click", function () { activateStudioTab("sandbox"); });
    tabTracer.addEventListener("click", function () { activateStudioTab("tracer"); });
    document.querySelectorAll("[data-open-tracer]").forEach(function (link) {
      link.addEventListener("click", function () { activateStudioTab("tracer"); });
    });
    if (window.location.hash === "#floor-plan-tracer" || window.location.hash === "#tracer") {
      activateStudioTab("tracer");
    }
    window.addEventListener("hashchange", function () {
      if (window.location.hash === "#floor-plan-tracer" || window.location.hash === "#tracer") {
        activateStudioTab("tracer");
      }
    });
  }

  /* =========================================================================
   * TOOL 1A: INTERACTIVE ROOM & DOOR CLEARANCE SANDBOX + TURNING CIRCLE
   * ========================================================================= */
  var sandboxEl = document.getElementById("clearance-sandbox");
  var canvas = document.getElementById("sandbox-canvas");
  if (sandboxEl && canvas) {
    var ctx = canvas.getContext("2d");

    var unitToggle = document.getElementById("sb-units");
    var presetSelect = document.getElementById("sb-preset");
    var doorSelect = document.getElementById("sb-door-type");
    var turningToggle = document.getElementById("sb-turning-circle");
    var tableLenInput = document.getElementById("sb-table-len");
    var tableWidInput = document.getElementById("sb-table-wid");
    var tableLenOut = document.getElementById("sb-table-len-out");
    var tableWidOut = document.getElementById("sb-table-wid-out");

    var outDoor = document.getElementById("sb-out-door");
    var outChairs = document.getElementById("sb-out-chairs");
    var outRoute = document.getElementById("sb-out-route");
    var outTurning = document.getElementById("sb-out-turning");
    var outSummary = document.getElementById("sb-out-summary");
    var specPreview = document.getElementById("sb-spec-preview");
    var optBtn = document.getElementById("sb-optimise-btn");
    var optResult = document.getElementById("sb-opt-result");
    var shareBtn = document.getElementById("sb-share-btn");
    var downloadSvgBtn = document.getElementById("sb-download-svg-btn");
    var roomDimsOut = document.getElementById("sb-room-dims-out");
    var listingToggle = document.getElementById("sb-listing-toggle");
    var listingPanel = document.getElementById("sb-listing-panel");
    var listingInput = document.getElementById("sb-listing-input");
    var listingExampleBtn = document.getElementById("sb-listing-example");
    var listingApplyBtn = document.getElementById("sb-listing-apply");
    var listingCopySpecBtn = document.getElementById("sb-listing-copy-spec");
    var listingStatus = document.getElementById("sb-listing-status");
    var listingRoomsHost = document.getElementById("sb-listing-rooms");
    var parsedListingRooms = [];
    var optAnimFrame = null;

    function cancelOptAnim() {
      if (optAnimFrame !== null) {
        window.cancelAnimationFrame(optAnimFrame);
        optAnimFrame = null;
      }
    }

    function hideOptResult() {
      if (optResult) {
        optResult.hidden = true;
        optResult.classList.remove("is-warn");
        optResult.textContent = "";
      }
    }

    var PRESETS = {
      pinched: {
        name: "Pinched Dining Room",
        roomW: 4100,
        roomH: 3650,
        doorType: "hinged",
        kitchenDoorY: 420,
        gardenDoorX: 1480,
        turnStart: { x: 860, y: 1750 },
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
        turnStart: { x: 780, y: 1850 },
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
        turnStart: { x: 1825, y: 1250 },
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
      customRoomName: "",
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
      turningEnabled: false,
      turningCircle: { x: 860, y: 1750 },
      view: { scale: 1, ox: 0, oy: 0 }
    };

    function loadPreset(key) {
      cancelOptAnim();
      hideOptResult();
      var p = PRESETS[key] || PRESETS.pinched;
      state.preset = key;
      state.customRoomName = "";
      state.roomW = p.roomW;
      state.roomH = p.roomH;
      state.doorType = p.doorType;
      state.kitchenDoorY = p.kitchenDoorY;
      state.gardenDoorX = p.gardenDoorX;
      state.turningCircle = { x: p.turnStart.x, y: p.turnStart.y };
      state.items = p.items.map(function (it) {
        return { id: it.id, label: it.label, kind: it.kind, x: it.x, y: it.y, w: it.w, h: it.h, rot: it.rot || 0 };
      });
      state.selectedId = state.items[0].id;
      if (presetSelect) presetSelect.value = state.preset;
      if (doorSelect) doorSelect.value = state.doorType;
      var tbl = state.items[0];
      if (tableLenInput && tbl) tableLenInput.value = String(clamp(tbl.w, 900, 2400));
      if (tableWidInput && tbl) tableWidInput.value = String(clamp(tbl.h, 500, 1100));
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

    function evaluateGeometry(itemsOverride, turningOverride) {
      var activeItems = itemsOverride || state.items;
      var activeTurning = turningOverride || state.turningCircle;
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

      var occupied = [];
      var chairOverlap = false;
      activeItems.forEach(function (it) {
        occupied.push({ item: it, rect: it, isChair: false, label: it.label });
        if (it.kind === "table") {
          var envelopes = computeChairEnvelopes(it);
          envelopes.forEach(function (c) {
            occupied.push({ item: it, rect: c, isChair: true, label: "pulled-back chair" });
            if (c.x < 40 || c.y < 40 || c.x + c.w > state.roomW - 40 || c.y + c.h > state.roomH - 40) {
              chairOverlap = true;
            }
            activeItems.forEach(function (other) {
              if (other.id !== it.id && rectOverlap(c, other)) {
                chairOverlap = true;
              }
            });
          });
        }
      });

      if (state.doorType === "hinged") {
        var hingeX = doorInfo.x;
        var hingeY = state.roomH;
        var arcRect = { x: hingeX, y: hingeY - hingedW, w: hingedW, h: hingedW };
        occupied.forEach(function (occ) {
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
      var goal = { x: doorInfo.x + doorInfo.width / 2, y: state.roomH - 220 };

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
      var pinchPoint;
      if (minWestCorridor <= minSouthGap) {
        routeWidthMm = Math.max(0, minWestCorridor);
        pinchPoint = { x: Math.max(80, minWestCorridor / 2), y: pinchY, axis: "x", span: routeWidthMm };
      } else {
        routeWidthMm = Math.max(0, minSouthGap);
        pinchPoint = { x: southPinchX, y: southLimitY - Math.max(80, minSouthGap / 2), axis: "y", span: routeWidthMm };
      }

      var laneX = clamp(minWestCorridor / 2, 240, Math.min(920, goal.x));
      var southLaneY = clamp(southLimitY - Math.max(180, minSouthGap / 2), 600, state.roomH - 240);
      var corridorWaypoints = [
        { x: 90, y: start.y },
        { x: laneX, y: start.y },
        { x: laneX, y: southLaneY },
        { x: goal.x, y: southLaneY },
        { x: goal.x, y: state.roomH - 70 }
      ];

      /* Evaluate 1,500 mm (60 in) Accessibility Turning Circle */
      var turning = {
        enabled: state.turningEnabled,
        clear: true,
        minClearMm: 9999,
        blocker: ""
      };
      if (state.turningEnabled) {
        var tc = activeTurning;
        var wallMargins = [
          { d: tc.x - TURNING_RADIUS_MM, name: "west wall" },
          { d: state.roomW - tc.x - TURNING_RADIUS_MM, name: "east wall" },
          { d: tc.y - TURNING_RADIUS_MM, name: "north wall" },
          { d: state.roomH - tc.y - TURNING_RADIUS_MM, name: "south wall" }
        ];
        wallMargins.forEach(function (wm) {
          if (wm.d < turning.minClearMm) {
            turning.minClearMm = wm.d;
            if (wm.d < 0) turning.blocker = wm.name;
          }
        });
        occupied.forEach(function (occ) {
          var d = distPointToRect(tc.x, tc.y, occ.rect) - TURNING_RADIUS_MM;
          if (d < turning.minClearMm) {
            turning.minClearMm = d;
            if (d < 0) turning.blocker = occ.label;
          }
        });
        if (state.doorType === "hinged") {
          var leafRect = { x: doorInfo.x - 22, y: state.roomH - hingedW, w: 44, h: hingedW };
          var dLeaf = distPointToRect(tc.x, tc.y, leafRect) - TURNING_RADIUS_MM;
          if (dLeaf < turning.minClearMm) {
            turning.minClearMm = dLeaf;
            if (dLeaf < 0) turning.blocker = "open hinged door";
          }
        }
        turning.clear = turning.minClearMm >= 0;
      }

      return {
        door: doorInfo,
        chairOverlap: chairOverlap,
        routeWidthMm: routeWidthMm,
        pinchPoint: pinchPoint,
        waypoints: corridorWaypoints,
        occupied: occupied,
        turning: turning
      };
    }

    function updateSpecPreview(evalRes) {
      if (!specPreview) return;
      var presetMeta = PRESETS[state.preset] || PRESETS.pinched;
      var spec = {
        house: state.customRoomName || presetMeta.name,
        units: state.unit,
        room_mm: { width: Math.round(state.roomW), depth: Math.round(state.roomH), height: 2450 },
        garden_door: {
          type: state.doorType,
          clear_width_mm: evalRes.door.width,
          offset_x_mm: Math.round(state.gardenDoorX)
        },
        furniture: state.items.map(function (it) {
          return {
            id: it.id,
            label: it.label,
            x_mm: Math.round(it.x),
            y_mm: Math.round(it.y),
            w_mm: Math.round(it.w),
            d_mm: Math.round(it.h),
            rot_deg: Number(it.rot || 0)
          };
        }),
        route_check: {
          target_clear_mm: TARGET_CLEARANCE_MM,
          measured_clear_mm: Math.round(evalRes.routeWidthMm),
          door_clash: evalRes.door.clash,
          chair_overlap: evalRes.chairOverlap
        }
      };
      if (evalRes.turning.enabled) {
        spec.accessibility_turning_circle = {
          diameter_mm: TURNING_DIAM_MM,
          centre_mm: [Math.round(state.turningCircle.x), Math.round(state.turningCircle.y)],
          fits: evalRes.turning.clear
        };
      }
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

      var wallT = Math.max(8, 130 * scale);
      ctx.lineWidth = wallT;
      ctx.strokeStyle = "#163c32";
      ctx.strokeRect(sx(0) - wallT / 2, sy(0) - wallT / 2, state.roomW * scale + wallT, state.roomH * scale + wallT);

      var kDoorW = 840;
      ctx.fillStyle = "#fffdf8";
      ctx.fillRect(sx(0) - wallT - 2, sy(state.kitchenDoorY), wallT + 4, kDoorW * scale);
      ctx.strokeStyle = "#a65a2d";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(sx(0), sy(state.kitchenDoorY));
      ctx.lineTo(sx(0), sy(state.kitchenDoorY + kDoorW));
      ctx.stroke();

      ctx.fillStyle = "#4a5d54";
      ctx.font = "600 11px 'Plus Jakarta Sans', sans-serif";
      ctx.textAlign = "right";
      ctx.fillText("Kitchen", sx(0) - wallT - 6, sy(state.kitchenDoorY + kDoorW / 2) + 4);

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
        ctx.lineWidth = 4;
        ctx.beginPath();
        ctx.moveTo(sx(dX), sy(state.roomH));
        ctx.lineTo(sx(dX), sy(state.roomH - dW));
        ctx.stroke();
        ctx.restore();
      } else {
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

      var pp = ev.pinchPoint;
      ctx.fillStyle = routeOk ? "rgba(28, 107, 75, 0.16)" : "rgba(158, 47, 36, 0.2)";
      ctx.beginPath();
      ctx.arc(sx(pp.x), sy(pp.y), 18, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = routeColour;
      ctx.lineWidth = 2;
      ctx.stroke();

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

      /* Draw draggable 1,500 mm (60 in) Accessibility Turning Circle above furniture */
      if (state.turningEnabled) {
        var tc = state.turningCircle;
        var tcx = sx(tc.x);
        var tcy = sy(tc.y);
        var tcr = TURNING_RADIUS_MM * scale;
        var tCol = ev.turning.clear ? "#1c6b4b" : "#9e2f24";
        var tFill = ev.turning.clear ? "rgba(28, 107, 75, 0.16)" : "rgba(158, 47, 36, 0.19)";

        ctx.save();
        ctx.fillStyle = tFill;
        ctx.strokeStyle = tCol;
        ctx.lineWidth = state.selectedId === "__turning__" ? 3.2 : 2.2;
        ctx.setLineDash([7, 4]);
        ctx.beginPath();
        ctx.arc(tcx, tcy, tcr, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        ctx.setLineDash([]);

        /* Diameter crosshair */
        ctx.strokeStyle = tCol;
        ctx.lineWidth = 1.1;
        ctx.globalAlpha = 0.7;
        ctx.beginPath();
        ctx.moveTo(tcx - tcr, tcy);
        ctx.lineTo(tcx + tcr, tcy);
        ctx.moveTo(tcx, tcy - tcr);
        ctx.lineTo(tcx, tcy + tcr);
        ctx.stroke();
        ctx.globalAlpha = 1;

        /* Drag hub */
        ctx.fillStyle = tCol;
        ctx.beginPath();
        ctx.arc(tcx, tcy, 5, 0, Math.PI * 2);
        ctx.fill();

        var diamLabel = state.unit === "imperial" ? "60\" turn " : "1,500 mm ";
        var badgeTxt = diamLabel + (ev.turning.clear ? "FITS" : "CLASH");
        ctx.font = "700 11px 'JetBrains Mono', monospace";
        var bw = ctx.measureText(badgeTxt).width + 14;
        ctx.fillStyle = tCol;
        ctx.fillRect(tcx - bw / 2, tcy - 26, bw, 20);
        ctx.fillStyle = "#fffdf8";
        ctx.textAlign = "center";
        ctx.fillText(badgeTxt, tcx, tcy - 12);
        ctx.restore();
      }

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

      if (tableLenOut && state.items[0]) tableLenOut.textContent = fmtLen(state.items[0].w, state.unit);
      if (tableWidOut && state.items[0]) tableWidOut.textContent = fmtLen(state.items[0].h, state.unit);
      if (roomDimsOut) {
        roomDimsOut.textContent = fmtLen(state.roomW, state.unit) + " x " + fmtLen(state.roomH, state.unit);
      }

      if (outDoor) {
        if (ev.door.clash) {
          outDoor.innerHTML = '<span class="pill pill-fail">CLASH</span>';
        } else {
          outDoor.innerHTML = '<span class="pill pill-pass">PASS · ' + fmtLen(ev.door.minDistMm, state.unit) + " clear</span>";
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
          outRoute.innerHTML = '<span class="pill pill-pass">PASS · ' + valStr + " (target " + targetStr + ")</span>";
        } else {
          outRoute.innerHTML = '<span class="pill pill-fail">PINCH · ' + valStr + " (target " + targetStr + ")</span>";
        }
      }
      if (outTurning) {
        if (!ev.turning.enabled) {
          outTurning.innerHTML = '<span class="pill">OFF</span>';
        } else if (ev.turning.clear) {
          outTurning.innerHTML = '<span class="pill pill-pass">PASS · ' + fmtLen(TURNING_DIAM_MM, state.unit) + " clear</span>";
        } else {
          outTurning.innerHTML = '<span class="pill pill-fail">CLASH · hits ' + ev.turning.blocker + "</span>";
        }
      }

      if (outSummary) {
        if (ev.turning.enabled && !ev.turning.clear) {
          outSummary.textContent = "1,500 mm (60 in) accessibility turning circle hits " + ev.turning.blocker + ". Drag the circle to an open zone or move furniture clear.";
        } else if (!ev.door.clash && !ev.chairOverlap && routeOk) {
          outSummary.textContent = "Layout passes occupied route, door movement" + (ev.turning.enabled ? ", 1,500 mm turning circle" : "") + " and chair pull-back targets. Ready to transfer to FreeCAD and Blender.";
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
      cancelOptAnim();
      var pt = canvasPoint(evt);
      if (state.turningEnabled) {
        var dTurn = Math.hypot(pt.x - state.turningCircle.x, pt.y - state.turningCircle.y);
        if (dTurn <= TURNING_RADIUS_MM) {
          state.selectedId = "__turning__";
          state.draggingId = "__turning__";
          state.dragOffsetX = pt.x - state.turningCircle.x;
          state.dragOffsetY = pt.y - state.turningCircle.y;
          if (canvas.setPointerCapture) canvas.setPointerCapture(evt.pointerId);
          render();
          return;
        }
      }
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
      if (state.draggingId === "__turning__") {
        state.turningCircle.x = clamp(Math.round((pt.x - state.dragOffsetX) / 25) * 25, 250, state.roomW - 250);
        state.turningCircle.y = clamp(Math.round((pt.y - state.dragOffsetY) / 25) * 25, 250, state.roomH - 250);
        render();
        return;
      }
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
        if (parsedListingRooms.length && listingRoomsHost) {
          Array.prototype.slice.call(listingRoomsHost.querySelectorAll(".listing-room-pill")).forEach(function (btn, idx) {
            var rm = parsedListingRooms[idx];
            var sm = btn.querySelector("small");
            if (rm && sm) sm.textContent = fmtLen(rm.widthMm, state.unit) + " x " + fmtLen(rm.depthMm, state.unit);
          });
        }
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
        cancelOptAnim();
        hideOptResult();
        state.doorType = doorSelect.value;
        render();
      });
    }
    if (turningToggle) {
      turningToggle.addEventListener("change", function () {
        cancelOptAnim();
        state.turningEnabled = turningToggle.checked;
        if (state.turningEnabled) state.selectedId = "__turning__";
        render();
      });
    }
    if (tableLenInput) {
      tableLenInput.addEventListener("input", function () {
        cancelOptAnim();
        hideOptResult();
        if (!state.items[0]) return;
        state.items[0].w = Number(tableLenInput.value);
        state.items[0].x = clamp(state.items[0].x, 40, state.roomW - state.items[0].w - 40);
        render();
      });
    }
    if (tableWidInput) {
      tableWidInput.addEventListener("input", function () {
        cancelOptAnim();
        hideOptResult();
        if (!state.items[0]) return;
        state.items[0].h = Number(tableWidInput.value);
        state.items[0].y = clamp(state.items[0].y, 40, state.roomH - state.items[0].h - 40);
        render();
      });
    }

    /* Deterministic client-side layout optimiser over permitted furniture moves */
    function hasLayoutConflict(items) {
      var throat = {
        x: 0,
        y: Math.max(0, state.kitchenDoorY - 20),
        w: 500,
        h: 880
      };
      for (var i = 0; i < items.length; i += 1) {
        var a = items[i];
        if (a.x < 40 || a.y < 40 || a.x + a.w > state.roomW - 40 || a.y + a.h > state.roomH - 40) {
          return true;
        }
        if (rectOverlap(a, throat)) {
          return true;
        }
        for (var j = i + 1; j < items.length; j += 1) {
          if (distRectToRect(a, items[j]) < 40) {
            return true;
          }
        }
      }
      return false;
    }

    function scoreLayout(items, baseItems, turningPos) {
      if (hasLayoutConflict(items)) return { score: -1e12, ev: null };
      var ev = evaluateGeometry(items, turningPos);
      var doorPass = !ev.door.clash;
      var chairPass = !ev.chairOverlap;
      var routePass = ev.routeWidthMm >= TARGET_CLEARANCE_MM;
      var turnPass = !state.turningEnabled || ev.turning.clear;

      var routeScore = ev.routeWidthMm < TARGET_CLEARANCE_MM
        ? ev.routeWidthMm * 25
        : TARGET_CLEARANCE_MM * 25 + Math.min(ev.routeWidthMm - TARGET_CLEARANCE_MM, 420) * 14;
      var doorScore = doorPass ? Math.min(ev.door.minDistMm, 450) * 1.4 : ev.door.minDistMm * 4;

      var wallBonus = 0;
      var disp = 0;
      for (var i = 0; i < items.length; i += 1) {
        var it = items[i];
        var b = baseItems[i];
        disp += Math.hypot(it.x - b.x, it.y - b.y);
        var minWall = Math.min(it.x - 40, it.y - 40, state.roomW - (it.x + it.w) - 40, state.roomH - (it.y + it.h) - 40);
        if (it.kind === "cabinet" && minWall <= 30) {
          wallBonus += 240;
        } else if (it.kind === "armchair" && minWall <= 100) {
          wallBonus += 90;
        }
      }

      var total = (doorPass ? 1e6 : 0) +
        (chairPass ? 1e6 : 0) +
        (routePass ? 1e6 : 0) +
        (turnPass ? 5e5 : 0) +
        routeScore +
        doorScore +
        wallBonus -
        disp * 0.10;

      return { score: total, ev: ev };
    }

    function bestTurningSpot(items) {
      if (!state.turningEnabled) {
        return { x: state.turningCircle.x, y: state.turningCircle.y };
      }
      var currentEv = evaluateGeometry(items, state.turningCircle);
      if (currentEv.turning.clear) {
        return { x: state.turningCircle.x, y: state.turningCircle.y };
      }
      var bestPos = { x: state.turningCircle.x, y: state.turningCircle.y };
      var bestClear = currentEv.turning.minClearMm;
      var loX = TURNING_RADIUS_MM;
      var hiX = state.roomW - TURNING_RADIUS_MM;
      var loY = TURNING_RADIUS_MM;
      var hiY = state.roomH - TURNING_RADIUS_MM;
      for (var x = loX; x <= hiX; x += 100) {
        for (var y = loY; y <= hiY; y += 100) {
          var cand = { x: Math.round(x), y: Math.round(y) };
          var ev = evaluateGeometry(items, cand);
          if (ev.turning.minClearMm > bestClear) {
            bestClear = ev.turning.minClearMm;
            bestPos = cand;
          }
        }
      }
      return bestPos;
    }

    function candidatePositionsForSecondary(item, primaryItem) {
      var list = [];
      var maxX = state.roomW - item.w - 40;
      var maxY = state.roomH - item.h - 40;
      var doorW = state.doorType === "hinged" ? 838 : 1540;
      var eastOfDoorX = clamp(state.gardenDoorX + doorW + 60, 40, maxX);
      var westOfDoorX = clamp(state.gardenDoorX - item.w - 60, 40, maxX);

      function pushPos(px, py) {
        var cx = clamp(Math.round(px / 10) * 10, 40, maxX);
        var cy = clamp(Math.round(py / 10) * 10, 40, maxY);
        for (var k = 0; k < list.length; k += 1) {
          if (list[k].x === cx && list[k].y === cy) return;
        }
        list.push({ x: cx, y: cy });
      }

      pushPos(item.x, item.y);

      if (item.kind === "cabinet") {
        /* Curated wall-hugging placements along North and South walls */
        pushPos(primaryItem.x, 40);
        pushPos(Math.max(40, 920), 40);
        pushPos(Math.max(40, 1280), 40);
        pushPos(Math.round((40 + maxX) / 2), 40);
        pushPos(maxX, 40);
        if (state.gardenDoorX + doorW + 40 + item.w <= state.roomW - 40) {
          pushPos(eastOfDoorX, maxY);
          pushPos(maxX, maxY);
        }
        if (state.gardenDoorX - 40 >= item.w + 40) {
          pushPos(westOfDoorX, maxY);
          pushPos(40, maxY);
        }
      } else {
        /* Curated corner and perimeter placements (fast, natural room composition) */
        pushPos(maxX, 60);
        pushPos(maxX, maxY);
        pushPos(maxX, Math.round((state.roomH - item.h) / 2));
        pushPos(maxX - 80, 120);
        pushPos(maxX - 80, maxY - 120);
        pushPos(eastOfDoorX, maxY);
        pushPos(eastOfDoorX, 60);
        pushPos(clamp(920, 40, maxX), 60);
        pushPos(clamp(1200, 40, maxX), 60);
        pushPos(40, maxY);
      }
      return list;
    }

    function findOptimalLayout() {
      var baseItems = state.items.map(function (it) {
        return { id: it.id, label: it.label, kind: it.kind, x: it.x, y: it.y, w: it.w, h: it.h };
      });
      if (!baseItems.length) return null;

      var bestItems = baseItems.map(function (it) {
        return { id: it.id, label: it.label, kind: it.kind, x: it.x, y: it.y, w: it.w, h: it.h };
      });
      var bestTurn = { x: state.turningCircle.x, y: state.turningCircle.y };
      var initialRes = scoreLayout(bestItems, baseItems, bestTurn);
      var bestScore = initialRes.score;

      var p0 = baseItems[0];
      var minX0 = 40;
      var maxX0 = state.roomW - p0.w - 40;
      var minY0 = p0.kind === "table" ? CHAIR_PULLBACK_MM + 40 : 40;
      var maxY0 = p0.kind === "table" ? state.roomH - p0.h - CHAIR_PULLBACK_MM - 40 : state.roomH - p0.h - 40;
      if (minY0 > maxY0) {
        minY0 = 40;
        maxY0 = state.roomH - p0.h - 40;
      }

      var xVals0 = [];
      for (var x0 = Math.max(minX0, 860); x0 <= maxX0; x0 += 100) xVals0.push(x0);
      if (xVals0.indexOf(maxX0) === -1 && maxX0 >= minX0) xVals0.push(maxX0);
      if (xVals0.indexOf(p0.x) === -1) xVals0.push(p0.x);
      for (var xf = minX0; xf < 860 && xf <= maxX0; xf += 240) xVals0.push(xf);

      var yVals0 = [];
      for (var y0 = minY0; y0 <= maxY0; y0 += 100) yVals0.push(y0);
      if (yVals0.indexOf(maxY0) === -1 && maxY0 >= minY0) yVals0.push(maxY0);
      if (yVals0.indexOf(p0.y) === -1) yVals0.push(p0.y);

      var workItems = baseItems.map(function (it) {
        return { id: it.id, label: it.label, kind: it.kind, x: it.x, y: it.y, w: it.w, h: it.h };
      });

      for (var xi = 0; xi < xVals0.length; xi += 1) {
        for (var yi = 0; yi < yVals0.length; yi += 1) {
          workItems[0].x = xVals0[xi];
          workItems[0].y = yVals0[yi];

          /* Fast pre-filter on primary item alone before checking secondary items */
          var p0Ev = evaluateGeometry([workItems[0]], bestTurn);
          if (bestScore >= 1e6 && p0Ev.door.clash) continue;
          if (bestScore >= 3e6 && (p0Ev.chairOverlap || p0Ev.routeWidthMm < TARGET_CLEARANCE_MM)) continue;

          if (workItems.length === 1) {
            var s1 = scoreLayout(workItems, baseItems, bestTurn);
            if (s1.score > bestScore) {
              bestScore = s1.score;
              bestItems = workItems.map(function (it) { return Object.assign({}, it); });
            }
            continue;
          }

          var cands1 = candidatePositionsForSecondary(baseItems[1], workItems[0]);
          var cands2 = workItems.length >= 3 ? candidatePositionsForSecondary(baseItems[2], workItems[0]) : null;

          for (var c1 = 0; c1 < cands1.length; c1 += 1) {
            workItems[1].x = cands1[c1].x;
            workItems[1].y = cands1[c1].y;
            if (distRectToRect(workItems[0], workItems[1]) < 40) continue;

            if (bestScore >= 2e6) {
              var p01Ev = evaluateGeometry([workItems[0], workItems[1]], bestTurn);
              if (p01Ev.door.clash || p01Ev.chairOverlap) continue;
            }

            if (!cands2) {
              var s2 = scoreLayout(workItems, baseItems, bestTurn);
              if (s2.score > bestScore) {
                bestScore = s2.score;
                bestItems = workItems.map(function (it) { return Object.assign({}, it); });
              }
            } else {
              for (var c2 = 0; c2 < cands2.length; c2 += 1) {
                workItems[2].x = cands2[c2].x;
                workItems[2].y = cands2[c2].y;
                if (distRectToRect(workItems[0], workItems[2]) < 40 || distRectToRect(workItems[1], workItems[2]) < 40) {
                  continue;
                }
                var s3 = scoreLayout(workItems, baseItems, bestTurn);
                if (s3.score > bestScore) {
                  bestScore = s3.score;
                  bestItems = workItems.map(function (it) { return Object.assign({}, it); });
                }
              }
            }
          }
        }
      }

      /* Fine local coordinate refinement on 20 mm grid */
      var steps = [40, 20];
      for (var pass = 0; pass < steps.length; pass += 1) {
        var delta = steps[pass];
        for (var idx = 0; idx < bestItems.length; idx += 1) {
          var origX = bestItems[idx].x;
          var origY = bestItems[idx].y;
          var offsets = [
            [-delta, 0], [delta, 0], [0, -delta], [0, delta],
            [-delta, -delta], [delta, -delta], [-delta, delta], [delta, delta]
          ];
          for (var oi = 0; oi < offsets.length; oi += 1) {
            var nx = clamp(origX + offsets[oi][0], 40, state.roomW - bestItems[idx].w - 40);
            var ny = clamp(origY + offsets[oi][1], 40, state.roomH - bestItems[idx].h - 40);
            bestItems[idx].x = nx;
            bestItems[idx].y = ny;
            var sr = scoreLayout(bestItems, baseItems, bestTurn);
            if (sr.score > bestScore) {
              bestScore = sr.score;
              origX = nx;
              origY = ny;
            } else {
              bestItems[idx].x = origX;
              bestItems[idx].y = origY;
            }
          }
        }
      }

      bestTurn = bestTurningSpot(bestItems);
      var finalEv = evaluateGeometry(bestItems, bestTurn);
      return { items: bestItems, turning: bestTurn, ev: finalEv };
    }

    function runAutoOptimise() {
      cancelOptAnim();
      var beforeEv = evaluateGeometry();
      var beforeRouteMm = Math.round(beforeEv.routeWidthMm);
      var startItems = state.items.map(function (it) {
        return { x: it.x, y: it.y };
      });
      var startTurn = { x: state.turningCircle.x, y: state.turningCircle.y };

      var solution = findOptimalLayout();
      if (!solution) return;

      var targetItems = solution.items;
      var targetTurn = solution.turning;
      var afterEv = solution.ev;
      var afterRouteMm = Math.round(afterEv.routeWidthMm);

      function showResultBanner() {
        if (!optResult) return;
        var allPass = !afterEv.door.clash && !afterEv.chairOverlap && afterEv.routeWidthMm >= TARGET_CLEARANCE_MM && (!state.turningEnabled || afterEv.turning.clear);
        var diffMm = afterRouteMm - beforeRouteMm;
        var diffStr = (diffMm >= 0 ? "+" : "") + fmtLen(Math.abs(diffMm), state.unit);
        if (diffMm < 0) diffStr = "-" + fmtLen(Math.abs(diffMm), state.unit);

        optResult.hidden = false;
        optResult.classList.toggle("is-warn", !allPass);

        if (allPass) {
          var alreadyPassing = !beforeEv.door.clash && !beforeEv.chairOverlap && beforeEv.routeWidthMm >= TARGET_CLEARANCE_MM && Math.abs(diffMm) < 15;
          if (alreadyPassing) {
            optResult.textContent = "Already passing all checks: carrying shopping " + fmtLen(afterRouteMm, state.unit) + ", zero door clash, " + CHAIR_PULLBACK_MM + " mm chair pull-back.";
          } else {
            optResult.textContent = "Optimised: carrying shopping " + fmtLen(beforeRouteMm, state.unit) + " -> " + fmtLen(afterRouteMm, state.unit) + " (" + diffStr + "), zero door clash, " + CHAIR_PULLBACK_MM + " mm chair pull-back.";
          }
        } else {
          optResult.textContent = "Best permitted move found (" + fmtLen(afterRouteMm, state.unit) + " route), but current table size or hinged door still pinches. Switch to sliding doors or trim table length.";
        }
      }

      var reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      if (reducedMotion) {
        for (var k = 0; k < state.items.length; k += 1) {
          state.items[k].x = targetItems[k].x;
          state.items[k].y = targetItems[k].y;
        }
        state.turningCircle.x = targetTurn.x;
        state.turningCircle.y = targetTurn.y;
        render();
        showResultBanner();
        return;
      }

      var durationMs = 350;
      var startTs = null;
      function stepAnim(ts) {
        if (startTs === null) startTs = ts;
        var rawT = clamp((ts - startTs) / durationMs, 0, 1);
        var eased = 1 - Math.pow(1 - rawT, 3);
        for (var k = 0; k < state.items.length; k += 1) {
          state.items[k].x = rawT >= 1 ? targetItems[k].x : startItems[k].x + (targetItems[k].x - startItems[k].x) * eased;
          state.items[k].y = rawT >= 1 ? targetItems[k].y : startItems[k].y + (targetItems[k].y - startItems[k].y) * eased;
        }
        state.turningCircle.x = rawT >= 1 ? targetTurn.x : startTurn.x + (targetTurn.x - startTurn.x) * eased;
        state.turningCircle.y = rawT >= 1 ? targetTurn.y : startTurn.y + (targetTurn.y - startTurn.y) * eased;
        render();
        if (rawT < 1) {
          optAnimFrame = window.requestAnimationFrame(stepAnim);
        } else {
          optAnimFrame = null;
          showResultBanner();
        }
      }
      optAnimFrame = window.requestAnimationFrame(stepAnim);
    }

    if (optBtn) {
      optBtn.addEventListener("click", runAutoOptimise);
    }

    sandboxEl.querySelectorAll("[data-nudge]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        cancelOptAnim();
        var dir = btn.getAttribute("data-nudge");
        if (dir === "reset") {
          loadPreset(state.preset);
          return;
        }
        hideOptResult();
        var step = 100;
        if (state.selectedId === "__turning__" && state.turningEnabled) {
          if (dir === "left") state.turningCircle.x = clamp(state.turningCircle.x - step, 250, state.roomW - 250);
          if (dir === "right") state.turningCircle.x = clamp(state.turningCircle.x + step, 250, state.roomW - 250);
          if (dir === "up") state.turningCircle.y = clamp(state.turningCircle.y - step, 250, state.roomH - 250);
          if (dir === "down") state.turningCircle.y = clamp(state.turningCircle.y + step, 250, state.roomH - 250);
          render();
          return;
        }
        var item = state.items.find(function (it) { return it.id === state.selectedId; }) || state.items[0];
        if (!item) return;
        if (dir === "rotate") {
          var cx = item.x + item.w / 2;
          var cy = item.y + item.h / 2;
          var nextW = Math.min(item.h, Math.max(300, state.roomW - 80));
          var nextH = Math.min(item.w, Math.max(300, state.roomH - 80));
          item.w = nextW;
          item.h = nextH;
          item.rot = ((item.rot || 0) + 90) % 360;
          item.x = clamp(Math.round((cx - item.w / 2) / 25) * 25, 40, state.roomW - item.w - 40);
          item.y = clamp(Math.round((cy - item.h / 2) / 25) * 25, 40, state.roomH - item.h - 40);
          if (item === state.items[0]) {
            if (tableLenInput) tableLenInput.value = String(clamp(item.w, 900, 2400));
            if (tableWidInput) tableWidInput.value = String(clamp(item.h, 500, 1100));
          }
          render();
          return;
        }
        if (dir === "left") item.x = clamp(item.x - step, 40, state.roomW - item.w - 40);
        if (dir === "right") item.x = clamp(item.x + step, 40, state.roomW - item.w - 40);
        if (dir === "up") item.y = clamp(item.y - step, 40, state.roomH - item.h - 40);
        if (dir === "down") item.y = clamp(item.y + step, 40, state.roomH - item.h - 40);
        render();
      });
    });

    /* --- Tool 1A Viral Upgrade 1: Shareable Room Link (#sandbox=<base64url JSON>) --- */
    function copyStringWithFeedback(text, button, doneLabel) {
      function confirm() {
        if (!button) return;
        var orig = button.dataset.origLabel || button.textContent;
        button.dataset.origLabel = orig;
        button.textContent = doneLabel || "Copied!";
        button.classList.add("copied");
        window.setTimeout(function () {
          button.textContent = orig;
          button.classList.remove("copied");
        }, 2100);
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(confirm).catch(function () {
          fallbackCopyText(text, confirm);
        });
      } else {
        fallbackCopyText(text, confirm);
      }
    }

    function fallbackCopyText(text, onDone) {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand("copy");
      } catch (_err) {
        /* clipboard restricted in headless mode */
      }
      document.body.removeChild(ta);
      if (typeof onDone === "function") onDone();
    }

    function encodeBase64Url(obj) {
      var json = JSON.stringify(obj);
      var bin = "";
      if (typeof TextEncoder !== "undefined") {
        var bytes = new TextEncoder().encode(json);
        for (var i = 0; i < bytes.length; i += 1) bin += String.fromCharCode(bytes[i]);
      } else {
        bin = unescape(encodeURIComponent(json));
      }
      return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
    }

    function decodeBase64Url(token) {
      var b64 = String(token || "").replace(/-/g, "+").replace(/_/g, "/");
      while (b64.length % 4 !== 0) b64 += "=";
      var bin = atob(b64);
      var json;
      if (typeof TextDecoder !== "undefined") {
        var bytes = new Uint8Array(bin.length);
        for (var i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
        json = new TextDecoder().decode(bytes);
      } else {
        json = decodeURIComponent(escape(bin));
      }
      return JSON.parse(json);
    }

    function serializeSandboxState() {
      var tbl = state.items[0];
      return {
        v: 1,
        p: state.preset,
        rn: state.customRoomName || "",
        w: Math.round(state.roomW),
        h: Math.round(state.roomH),
        dt: state.doorType,
        ky: Math.round(state.kitchenDoorY),
        gx: Math.round(state.gardenDoorX),
        tw: tbl ? Math.round(tbl.w) : 1900,
        td: tbl ? Math.round(tbl.h) : 950,
        u: state.unit,
        te: state.turningEnabled ? 1 : 0,
        tc: [Math.round(state.turningCircle.x), Math.round(state.turningCircle.y)],
        it: state.items.map(function (it) {
          return {
            id: it.id,
            l: it.label,
            k: it.kind,
            x: Math.round(it.x),
            y: Math.round(it.y),
            w: Math.round(it.w),
            h: Math.round(it.h),
            r: Number(it.rot || 0)
          };
        })
      };
    }

    function restoreSandboxFromHash() {
      var rawHash = window.location.hash || "";
      var match = /^#sandbox=([A-Za-z0-9_-]+)$/.exec(rawHash);
      if (!match) return false;
      var data;
      try {
        data = decodeBase64Url(match[1]);
      } catch (_err) {
        return false;
      }
      if (!data || typeof data !== "object") return false;

      cancelOptAnim();
      hideOptResult();

      var presetKey = data.p || data.preset || "pinched";
      var p = PRESETS[presetKey] || PRESETS.pinched;
      state.preset = PRESETS[presetKey] ? presetKey : "pinched";
      state.customRoomName = typeof (data.rn || data.roomName) === "string" ? String(data.rn || data.roomName).slice(0, 80) : "";

      var rawW = Number(data.w !== undefined ? data.w : data.roomW);
      var rawH = Number(data.h !== undefined ? data.h : data.roomH);
      state.roomW = Number.isFinite(rawW) ? clamp(Math.round(rawW), 2200, 9000) : p.roomW;
      state.roomH = Number.isFinite(rawH) ? clamp(Math.round(rawH), 2000, 7500) : p.roomH;

      var dt = data.dt || data.doorType;
      state.doorType = (dt === "sliding" || dt === "hinged") ? dt : p.doorType;
      var doorW = state.doorType === "hinged" ? 838 : 1540;

      var rawKy = Number(data.ky !== undefined ? data.ky : data.kitchenDoorY);
      state.kitchenDoorY = Number.isFinite(rawKy)
        ? clamp(Math.round(rawKy), 120, Math.max(120, state.roomH - 960))
        : clamp(p.kitchenDoorY, 120, Math.max(120, state.roomH - 960));

      var rawGx = Number(data.gx !== undefined ? data.gx : data.gardenDoorX);
      state.gardenDoorX = Number.isFinite(rawGx)
        ? clamp(Math.round(rawGx), 120, Math.max(120, state.roomW - doorW - 120))
        : clamp(Math.round((state.roomW - doorW) * 0.45), 120, Math.max(120, state.roomW - doorW - 120));

      var u = data.u || data.unit;
      state.unit = (u === "imperial" || u === "metric") ? u : "metric";

      var te = data.te !== undefined ? Boolean(data.te) : Boolean(data.turningEnabled);
      state.turningEnabled = te;
      var rawTc = data.tc || data.turningCircle;
      if (Array.isArray(rawTc) && rawTc.length === 2 && Number.isFinite(Number(rawTc[0])) && Number.isFinite(Number(rawTc[1]))) {
        state.turningCircle = {
          x: clamp(Math.round(Number(rawTc[0])), 250, Math.max(250, state.roomW - 250)),
          y: clamp(Math.round(Number(rawTc[1])), 250, Math.max(250, state.roomH - 250))
        };
      } else {
        state.turningCircle = {
          x: clamp(p.turnStart.x, 250, Math.max(250, state.roomW - 250)),
          y: clamp(p.turnStart.y, 250, Math.max(250, state.roomH - 250))
        };
      }

      var rawItems = Array.isArray(data.it) ? data.it : (Array.isArray(data.items) ? data.items : null);
      if (rawItems && rawItems.length > 0) {
        state.items = rawItems.slice(0, 12).map(function (it, idx) {
          var w = clamp(Math.round(Number(it.w) || 800), 300, Math.max(300, state.roomW - 80));
          var h = clamp(Math.round(Number(it.h) || 600), 300, Math.max(300, state.roomH - 80));
          var x = clamp(Math.round(Number(it.x) || 200), 40, Math.max(40, state.roomW - w - 40));
          var y = clamp(Math.round(Number(it.y) || 200), 40, Math.max(40, state.roomH - h - 40));
          var kind = it.k || it.kind || "table";
          if (["table", "cabinet", "armchair", "coffee"].indexOf(kind) === -1) kind = "table";
          return {
            id: String(it.id || ("item_" + idx)).slice(0, 40),
            label: String(it.l || it.label || ("Item " + (idx + 1))).slice(0, 40),
            kind: kind,
            x: x,
            y: y,
            w: w,
            h: h,
            rot: ((Math.round(Number(it.r !== undefined ? it.r : it.rot) || 0) % 360) + 360) % 360
          };
        });
      } else {
        state.items = p.items.map(function (it) {
          var w = Math.min(it.w, Math.max(300, state.roomW - 120));
          var h = Math.min(it.h, Math.max(300, state.roomH - 120));
          return {
            id: it.id,
            label: it.label,
            kind: it.kind,
            w: w,
            h: h,
            x: clamp(it.x, 40, Math.max(40, state.roomW - w - 40)),
            y: clamp(it.y, 40, Math.max(40, state.roomH - h - 40)),
            rot: 0
          };
        });
        if (state.items[0]) {
          if (Number.isFinite(Number(data.tw))) {
            state.items[0].w = clamp(Math.round(Number(data.tw)), 600, Math.max(600, state.roomW - 120));
          }
          if (Number.isFinite(Number(data.td))) {
            state.items[0].h = clamp(Math.round(Number(data.td)), 400, Math.max(400, state.roomH - 120));
          }
        }
      }

      state.selectedId = state.items[0] ? state.items[0].id : null;
      if (presetSelect) presetSelect.value = state.preset;
      if (doorSelect) doorSelect.value = state.doorType;
      if (unitToggle) unitToggle.value = state.unit;
      if (turningToggle) turningToggle.checked = state.turningEnabled;
      if (tableLenInput && state.items[0]) tableLenInput.value = String(clamp(state.items[0].w, 900, 2400));
      if (tableWidInput && state.items[0]) tableWidInput.value = String(clamp(state.items[0].h, 500, 1100));

      activateStudioTab("sandbox");
      render();
      return true;
    }

    if (shareBtn) {
      shareBtn.addEventListener("click", function () {
        var token = encodeBase64Url(serializeSandboxState());
        var hashPart = "#sandbox=" + token;
        if (window.history && window.history.replaceState) {
          window.history.replaceState(null, "", hashPart);
        } else {
          window.location.hash = hashPart;
        }
        var canonicalUrl = "https://roombyroom.1749.io/playground/" + hashPart;
        shareBtn.dataset.shareUrl = canonicalUrl;
        copyStringWithFeedback(canonicalUrl, shareBtn, "Shareable Link Copied!");
      });
    }

    window.addEventListener("hashchange", function () {
      if ((window.location.hash || "").indexOf("#sandbox=") === 0) {
        restoreSandboxFromHash();
      }
    });

    /* --- Tool 1A Viral Upgrade 2: Standalone Architectural Plan SVG Export --- */
    function escSvgText(text) {
      return String(text || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function buildSandboxSvgString() {
      var ev = evaluateGeometry();
      var svgW = 920;
      var svgH = 660;
      var headerH = 64;
      var footerH = 44;
      var padX = 76;
      var padY = 54;
      var drawW = svgW - padX * 2;
      var drawH = svgH - headerH - footerH - padY * 2;
      var scale = Math.min(drawW / state.roomW, drawH / state.roomH);
      var ox = (svgW - state.roomW * scale) / 2;
      var oy = headerH + padY + (drawH - state.roomH * scale) / 2;
      var wallT = Math.max(10, 130 * scale);

      function sx(x) { return ox + x * scale; }
      function sy(y) { return oy + y * scale; }

      var roomTitle = state.customRoomName || (PRESETS[state.preset] ? PRESETS[state.preset].name : "Room Plan");
      var routeOk = ev.routeWidthMm >= TARGET_CLEARANCE_MM;
      var allPass = !ev.door.clash && !ev.chairOverlap && routeOk && (!ev.turning.enabled || ev.turning.clear);
      var routeCol = routeOk ? "#1c6b4b" : (ev.routeWidthMm >= 750 ? "#b26918" : "#9e2f24");
      var badgeBg = allPass ? "#dff1e7" : "#fae4e1";
      var badgeCol = allPass ? "#1c6b4b" : "#9e2f24";
      var badgeText = allPass ? "ALL CHECKS PASS" : "CLEARANCE CHECK FAILED";
      var sans = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";
      var mono = "ui-monospace, SFMono-Regular, Consolas, monospace";

      var out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" width="' + svgW + '" height="' + svgH + '" viewBox="0 0 ' + svgW + " " + svgH + '">',
        "<title>" + escSvgText("Room by Room Floor Plan: " + roomTitle) + "</title>",
        '<rect x="0" y="0" width="' + svgW + '" height="' + svgH + '" fill="#f6f3eb"/>',
        /* Header banner */
        '<rect x="0" y="0" width="' + svgW + '" height="' + headerH + '" fill="#163c32"/>',
        '<rect x="0" y="' + (headerH - 4) + '" width="' + svgW + '" height="4" fill="#c88a3b"/>',
        '<text x="28" y="29" fill="#fffdf8" font-size="18" font-weight="700" font-family="Georgia, serif">' + escSvgText(roomTitle) + "</text>",
        '<text x="28" y="48" fill="#cddad3" font-size="11.5" font-weight="600" font-family="' + mono + '">' + escSvgText("Room by Room · " + fmtLen(state.roomW, state.unit) + " x " + fmtLen(state.roomH, state.unit) + " · Units: " + state.unit) + "</text>",
        '<rect x="' + (svgW - 216) + '" y="16" width="188" height="28" rx="14" fill="' + badgeBg + '"/>',
        '<text x="' + (svgW - 122) + '" y="34" text-anchor="middle" fill="' + badgeCol + '" font-size="11" font-weight="700" font-family="' + mono + '">' + badgeText + "</text>",
        /* Room interior & 500 mm grid */
        '<rect x="' + sx(0).toFixed(1) + '" y="' + sy(0).toFixed(1) + '" width="' + (state.roomW * scale).toFixed(1) + '" height="' + (state.roomH * scale).toFixed(1) + '" fill="#fffdf8"/>'
      ];

      for (var gx = 500; gx < state.roomW; gx += 500) {
        out.push('<line x1="' + sx(gx).toFixed(1) + '" y1="' + sy(0).toFixed(1) + '" x2="' + sx(gx).toFixed(1) + '" y2="' + sy(state.roomH).toFixed(1) + '" stroke="#e6eae3" stroke-width="1"/>');
      }
      for (var gy = 500; gy < state.roomH; gy += 500) {
        out.push('<line x1="' + sx(0).toFixed(1) + '" y1="' + sy(gy).toFixed(1) + '" x2="' + sx(state.roomW).toFixed(1) + '" y2="' + sy(gy).toFixed(1) + '" stroke="#e6eae3" stroke-width="1"/>');
      }

      /* Perimeter walls */
      out.push(
        '<rect x="' + (sx(0) - wallT / 2).toFixed(1) + '" y="' + (sy(0) - wallT / 2).toFixed(1) + '" width="' + (state.roomW * scale + wallT).toFixed(1) + '" height="' + (state.roomH * scale + wallT).toFixed(1) + '" fill="none" stroke="#163c32" stroke-width="' + wallT.toFixed(1) + '"/>'
      );

      /* West Kitchen doorway */
      var kDoorW = 840;
      out.push('<rect x="' + (sx(0) - wallT - 2).toFixed(1) + '" y="' + sy(state.kitchenDoorY).toFixed(1) + '" width="' + (wallT + 4).toFixed(1) + '" height="' + (kDoorW * scale).toFixed(1) + '" fill="#fffdf8"/>');
      out.push('<line x1="' + sx(0).toFixed(1) + '" y1="' + sy(state.kitchenDoorY).toFixed(1) + '" x2="' + sx(0).toFixed(1) + '" y2="' + sy(state.kitchenDoorY + kDoorW).toFixed(1) + '" stroke="#a65a2d" stroke-width="2.5"/>');
      out.push('<text x="' + (sx(0) - wallT - 8).toFixed(1) + '" y="' + (sy(state.kitchenDoorY + kDoorW / 2) + 4).toFixed(1) + '" text-anchor="end" fill="#4a5d54" font-size="11.5" font-weight="600" font-family="' + sans + '">Kitchen</text>');

      /* South Garden doorway */
      var dX = state.gardenDoorX;
      var dW = ev.door.width;
      out.push('<rect x="' + sx(dX).toFixed(1) + '" y="' + (sy(state.roomH) - 2).toFixed(1) + '" width="' + (dW * scale).toFixed(1) + '" height="' + (wallT + 4).toFixed(1) + '" fill="#fffdf8"/>');
      if (state.doorType === "hinged") {
        var rPx = dW * scale;
        var hx = sx(dX);
        var hy = sy(state.roomH);
        var swingFill = ev.door.clash ? "rgba(158, 47, 36, 0.16)" : "rgba(200, 138, 59, 0.16)";
        var swingStroke = ev.door.clash ? "#9e2f24" : "#a65a2d";
        out.push(
          '<path d="M ' + hx.toFixed(1) + " " + hy.toFixed(1) + " L " + hx.toFixed(1) + " " + (hy - rPx).toFixed(1) +
          " A " + rPx.toFixed(1) + " " + rPx.toFixed(1) + " 0 0 1 " + (hx + rPx).toFixed(1) + " " + hy.toFixed(1) + ' Z" ' +
          'fill="' + swingFill + '" stroke="' + swingStroke + '" stroke-width="2" stroke-dasharray="6 4"/>'
        );
        out.push('<line x1="' + hx.toFixed(1) + '" y1="' + hy.toFixed(1) + '" x2="' + hx.toFixed(1) + '" y2="' + (hy - rPx).toFixed(1) + '" stroke="' + swingStroke + '" stroke-width="4"/>');
      } else {
        var trFill = ev.door.clash ? "rgba(158, 47, 36, 0.18)" : "rgba(32, 93, 72, 0.12)";
        out.push('<rect x="' + sx(dX).toFixed(1) + '" y="' + sy(state.roomH - 110).toFixed(1) + '" width="' + (dW * scale).toFixed(1) + '" height="' + (110 * scale).toFixed(1) + '" fill="' + trFill + '"/>');
        out.push('<line x1="' + sx(dX).toFixed(1) + '" y1="' + (sy(state.roomH) + wallT * 0.25).toFixed(1) + '" x2="' + sx(dX + dW * 0.55).toFixed(1) + '" y2="' + (sy(state.roomH) + wallT * 0.25).toFixed(1) + '" stroke="#205d48" stroke-width="3"/>');
        out.push('<line x1="' + sx(dX + dW * 0.45).toFixed(1) + '" y1="' + (sy(state.roomH) + wallT * 0.65).toFixed(1) + '" x2="' + sx(dX + dW).toFixed(1) + '" y2="' + (sy(state.roomH) + wallT * 0.65).toFixed(1) + '" stroke="#205d48" stroke-width="3"/>');
      }

      /* Occupied chair pull-back envelopes */
      ev.occupied.forEach(function (occ) {
        if (!occ.isChair) return;
        var c = occ.rect;
        var cf = ev.chairOverlap ? "rgba(158, 47, 36, 0.16)" : "rgba(32, 93, 72, 0.11)";
        var cs = ev.chairOverlap ? "#9e2f24" : "#5e7a6d";
        out.push(
          '<rect x="' + sx(c.x).toFixed(1) + '" y="' + sy(c.y).toFixed(1) + '" width="' + (c.w * scale).toFixed(1) + '" height="' + (c.h * scale).toFixed(1) + '" ' +
          'fill="' + cf + '" stroke="' + cs + '" stroke-width="1.3" stroke-dasharray="4 3"/>'
        );
      });

      /* Carrying-shopping walking route */
      var pts = ev.waypoints.map(function (pt) { return sx(pt.x).toFixed(1) + "," + sy(pt.y).toFixed(1); }).join(" ");
      out.push('<polyline points="' + pts + '" fill="none" stroke="' + routeCol + '" stroke-width="3" stroke-dasharray="9 6"/>');
      var pp = ev.pinchPoint;
      out.push('<circle cx="' + sx(pp.x).toFixed(1) + '" cy="' + sy(pp.y).toFixed(1) + '" r="18" fill="' + (routeOk ? "rgba(28, 107, 75, 0.16)" : "rgba(158, 47, 36, 0.2)") + '" stroke="' + routeCol + '" stroke-width="2"/>');
      var pTxt = fmtLen(ev.routeWidthMm, state.unit) + " clear";
      var pBoxW = Math.max(96, pTxt.length * 7.2 + 16);
      var pBoxX = clamp(sx(pp.x) - pBoxW / 2, 16, svgW - pBoxW - 16);
      var pBoxY = clamp(sy(pp.y) - 34, headerH + 8, svgH - footerH - 28);
      out.push('<rect x="' + pBoxX.toFixed(1) + '" y="' + pBoxY.toFixed(1) + '" width="' + pBoxW.toFixed(1) + '" height="22" rx="4" fill="' + routeCol + '"/>');
      out.push('<text x="' + (pBoxX + pBoxW / 2).toFixed(1) + '" y="' + (pBoxY + 15).toFixed(1) + '" text-anchor="middle" fill="#fffdf8" font-size="11" font-weight="700" font-family="' + mono + '">' + escSvgText(pTxt) + "</text>");

      /* Furniture items */
      state.items.forEach(function (it) {
        var fill = it.kind === "table" ? "#e4d2b4" : (it.kind === "cabinet" ? "#cfd7c6" : "#d9c2a3");
        var dimText = state.unit === "metric"
          ? Math.round(it.w) + "x" + Math.round(it.h) + " mm"
          : fmtLen(it.w, state.unit) + " x " + fmtLen(it.h, state.unit);
        out.push(
          '<rect x="' + sx(it.x).toFixed(1) + '" y="' + sy(it.y).toFixed(1) + '" width="' + (it.w * scale).toFixed(1) + '" height="' + (it.h * scale).toFixed(1) + '" ' +
          'fill="' + fill + '" stroke="#163c32" stroke-width="1.8"/>'
        );
        out.push('<text x="' + sx(it.x + it.w / 2).toFixed(1) + '" y="' + (sy(it.y + it.h / 2) - 3).toFixed(1) + '" text-anchor="middle" fill="#163c32" font-size="12" font-weight="700" font-family="' + sans + '">' + escSvgText(it.label) + "</text>");
        out.push('<text x="' + sx(it.x + it.w / 2).toFixed(1) + '" y="' + (sy(it.y + it.h / 2) + 12).toFixed(1) + '" text-anchor="middle" fill="#4a5d54" font-size="10.5" font-weight="600" font-family="' + mono + '">' + escSvgText(dimText) + "</text>");
      });

      /* Optional 1,500 mm accessibility turning circle */
      if (state.turningEnabled) {
        var tc = state.turningCircle;
        var tcx = sx(tc.x);
        var tcy = sy(tc.y);
        var tcr = TURNING_RADIUS_MM * scale;
        var tCol = ev.turning.clear ? "#1c6b4b" : "#9e2f24";
        var tFill = ev.turning.clear ? "rgba(28, 107, 75, 0.16)" : "rgba(158, 47, 36, 0.19)";
        out.push('<circle cx="' + tcx.toFixed(1) + '" cy="' + tcy.toFixed(1) + '" r="' + tcr.toFixed(1) + '" fill="' + tFill + '" stroke="' + tCol + '" stroke-width="2.2" stroke-dasharray="7 4"/>');
        out.push('<line x1="' + (tcx - tcr).toFixed(1) + '" y1="' + tcy.toFixed(1) + '" x2="' + (tcx + tcr).toFixed(1) + '" y2="' + tcy.toFixed(1) + '" stroke="' + tCol + '" stroke-width="1" opacity="0.7"/>');
        out.push('<line x1="' + tcx.toFixed(1) + '" y1="' + (tcy - tcr).toFixed(1) + '" x2="' + tcx.toFixed(1) + '" y2="' + (tcy + tcr).toFixed(1) + '" stroke="' + tCol + '" stroke-width="1" opacity="0.7"/>');
        var tLbl = (state.unit === "imperial" ? '60" turn ' : "1,500 mm ") + (ev.turning.clear ? "FITS" : "CLASH");
        out.push('<rect x="' + (tcx - 62).toFixed(1) + '" y="' + (tcy - 24).toFixed(1) + '" width="124" height="20" rx="4" fill="' + tCol + '"/>');
        out.push('<text x="' + tcx.toFixed(1) + '" y="' + (tcy - 10).toFixed(1) + '" text-anchor="middle" fill="#fffdf8" font-size="10.5" font-weight="700" font-family="' + mono + '">' + escSvgText(tLbl) + "</text>");
      }

      /* Outer architectural dimension callouts */
      out.push('<text x="' + sx(state.roomW / 2).toFixed(1) + '" y="' + (sy(0) - wallT - 14).toFixed(1) + '" text-anchor="middle" fill="#163c32" font-size="12.5" font-weight="700" font-family="' + mono + '">' + escSvgText("Room width: " + fmtLen(state.roomW, state.unit)) + "</text>");
      out.push('<text x="' + sx(dX + dW / 2).toFixed(1) + '" y="' + (sy(state.roomH) + wallT + 22).toFixed(1) + '" text-anchor="middle" fill="#163c32" font-size="12" font-weight="700" font-family="' + mono + '">' + escSvgText((state.doorType === "hinged" ? "Inward hinged door (" : "Sliding doors (") + fmtLen(dW, state.unit) + ")") + "</text>");
      out.push('<text x="' + (sx(state.roomW) + wallT + 22).toFixed(1) + '" y="' + sy(state.roomH / 2).toFixed(1) + '" text-anchor="middle" fill="#163c32" font-size="12.5" font-weight="700" font-family="' + mono + '" transform="rotate(90 ' + (sx(state.roomW) + wallT + 22).toFixed(1) + " " + sy(state.roomH / 2).toFixed(1) + ')">' + escSvgText("Depth: " + fmtLen(state.roomH, state.unit)) + "</text>");

      /* Footer strip */
      out.push('<rect x="0" y="' + (svgH - footerH) + '" width="' + svgW + '" height="' + footerH + '" fill="#e9eddf"/>');
      out.push('<line x1="0" y1="' + (svgH - footerH) + '" x2="' + svgW + '" y2="' + (svgH - footerH) + '" stroke="#d4d9cb" stroke-width="1"/>');
      var footSummary = "Door: " + (ev.door.clash ? "CLASH" : "PASS") +
        " | Chairs: " + (ev.chairOverlap ? "OVERLAP" : "PASS") +
        " | Route: " + fmtLen(ev.routeWidthMm, state.unit) + " (target " + fmtLen(TARGET_CLEARANCE_MM, state.unit) + ")" +
        " | Generated at roombyroom.1749.io/playground/";
      out.push('<text x="28" y="' + (svgH - 17) + '" fill="#1f332c" font-size="11" font-weight="600" font-family="' + mono + '">' + escSvgText(footSummary) + "</text>");
      out.push("</svg>\n");
      return out.join("\n");
    }

    if (downloadSvgBtn) {
      downloadSvgBtn.addEventListener("click", function () {
        var svgContent = buildSandboxSvgString();
        downloadSvgBtn.dataset.lastSvgLength = String(svgContent.length);
        var blob = new Blob([svgContent], { type: "image/svg+xml;charset=utf-8" });
        var url = URL.createObjectURL(blob);
        var a = document.createElement("a");
        a.href = url;
        a.download = "room-by-room-plan.svg";
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        window.setTimeout(function () { URL.revokeObjectURL(url); }, 1200);
        var orig = downloadSvgBtn.dataset.origLabel || downloadSvgBtn.textContent;
        downloadSvgBtn.dataset.origLabel = orig;
        downloadSvgBtn.textContent = "Plan SVG Saved";
        downloadSvgBtn.classList.add("copied");
        window.setTimeout(function () {
          downloadSvgBtn.textContent = orig;
          downloadSvgBtn.classList.remove("copied");
        }, 1800);
      });
    }

    /* --- Tool 1A Viral Upgrade 3: Paste Listing Dimensions Quick Importer --- */
    function parseMetricNumber(raw, unit) {
      var s = String(raw || "").trim();
      var u = String(unit || "m").toLowerCase();
      if (u === "mm" && /^\d{1,2},\d{3}$/.test(s)) {
        return Number(s.replace(/,/g, ""));
      }
      return Number(s.replace(",", "."));
    }

    function metricToMm(val, unit) {
      var u = String(unit || "m").toLowerCase();
      if (u === "mm") return Math.round(val);
      if (u === "cm") return Math.round(val * 10);
      return Math.round(val * 1000);
    }

    function parseListingDimensionsText(rawText) {
      var text = String(rawText || "")
        .replace(/[\u2019\u2032]/g, "'")
        .replace(/[\u201d\u2033]/g, '"')
        .replace(/\u00d7/g, "x")
        .replace(/\u00bd/g, ".5")
        .replace(/\u00bc/g, ".25")
        .replace(/\u00be/g, ".75");

      var lines = text.split(/\r?\n|;/);
      var rooms = [];
      var metricRe = /(\d{1,2},\d{3}|\d+(?:[.,]\d+)?)\s*(mm|cm|m)?\s*(?:x|by|\*)\s*(\d{1,2},\d{3}|\d+(?:[.,]\d+)?)\s*(mm|cm|m)\b/i;
      var impRe = /(\d+(?:\.\d+)?)\s*(?:'|ft\.?|feet)\s*(?:(\d+(?:\.\d+)?)\s*(?:"|in\.?|inches?)?)?\s*(?:x|by|\*)\s*(\d+(?:\.\d+)?)\s*(?:'|ft\.?|feet)\s*(?:(\d+(?:\.\d+)?)\s*(?:"|in\.?|inches?)?)?/i;

      lines.forEach(function (rawLine) {
        var line = rawLine.trim();
        if (!line) return;

        var mMatch = metricRe.exec(line);
        var iMatch = impRe.exec(line);
        if (!mMatch && !iMatch) return;

        var widthMm = 0;
        var depthMm = 0;
        var source = "metric";

        if (mMatch) {
          var u2 = mMatch[4].toLowerCase();
          var u1 = (mMatch[2] || u2).toLowerCase();
          widthMm = metricToMm(parseMetricNumber(mMatch[1], u1), u1);
          depthMm = metricToMm(parseMetricNumber(mMatch[3], u2), u2);
          source = "metric";
        } else if (iMatch) {
          var ft1 = Number(iMatch[1]) || 0;
          var in1 = Number(iMatch[2]) || 0;
          var ft2 = Number(iMatch[3]) || 0;
          var in2 = Number(iMatch[4]) || 0;
          widthMm = Math.round((ft1 * 12 + in1) * MM_PER_INCH);
          depthMm = Math.round((ft2 * 12 + in2) * MM_PER_INCH);
          source = "imperial";
        }

        if (!Number.isFinite(widthMm) || !Number.isFinite(depthMm) || widthMm < 500 || depthMm < 500 || widthMm > 30000 || depthMm > 30000) {
          return;
        }

        var firstIdx = Math.min(mMatch ? mMatch.index : Infinity, iMatch ? iMatch.index : Infinity);
        var namePart = line.slice(0, firstIdx)
          .replace(/[\s:\-\u2013(\[•]+$/g, "")
          .replace(/\b(approx\.?|about|max\.?|min\.?)\s*$/i, "")
          .replace(/\s+/g, " ")
          .trim();
        if (!namePart) namePart = "Room " + (rooms.length + 1);

        var hasQualifier = /\b(max|into bay|bay|narrowing|recess|approx)\b/i.test(line);
        rooms.push({
          name: namePart,
          widthMm: widthMm,
          depthMm: depthMm,
          source: source,
          hasQualifier: hasQualifier
        });
      });

      return rooms;
    }

    function inferRoomCategory(name) {
      var low = String(name || "").toLowerCase();
      if (/kitchen|diner|dining|utility/.test(low)) return "kitchen";
      if (/bath|wc|shower|wetroom|ensuite|en-suite|cloak/.test(low)) return "bathroom";
      if (/bed|master|guest/.test(low)) return "bedroom";
      if (/study|office|library/.test(low)) return "study";
      if (/conservatory|garden room|sunroom/.test(low)) return "conservatory";
      return "living";
    }

    function slugRoomId(name, idx) {
      var s = String(name || "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
      if (!s) s = "room_" + (idx + 1);
      if (/^[0-9]/.test(s)) s = "room_" + s;
      return s;
    }

    function buildListingHouseSpec(rooms) {
      var isImp = state.unit === "imperial";
      var used = {};
      var curX = 0;
      var specRooms = rooms.map(function (r, idx) {
        var baseId = slugRoomId(r.name, idx);
        var rid = baseId;
        var n = 2;
        while (used[rid]) {
          rid = baseId + "_" + n;
          n += 1;
        }
        used[rid] = true;
        var x0 = curX;
        var x1 = curX + r.widthMm;
        curX = x1;
        var cat = inferRoomCategory(r.name);
        return {
          id: rid,
          name: r.name,
          category: cat,
          floor_finish: cat === "bathroom" ? "tile" : "oak",
          ceiling_mm: 2450,
          rect_mm: [x0, 0, x1, r.depthMm]
        };
      });
      return {
        schema_version: 1,
        house_name: "Listing Import",
        option_name: "Provisional listing rooms",
        revision: "R1",
        basis: "Imported from estate-agent listing text in Room by Room Playground. Mark all dimensions provisional until verified on site with a laser measure.",
        market: isImp ? "US" : "UK",
        units: state.unit,
        currency: isImp ? "USD" : "GBP",
        north_deg: 0,
        wall_thickness_mm: isImp ? 165 : 180,
        ceiling_mm: 2450,
        rooms: specRooms,
        openings: [],
        furniture: [],
        journeys: []
      };
    }

    function applyParsedRoomToSandbox(room, pillIndex) {
      if (!room) return;
      cancelOptAnim();
      hideOptResult();
      var clampedW = clamp(room.widthMm, 2200, 9000);
      var clampedH = clamp(room.depthMm, 2000, 7500);
      var wasClamped = (clampedW !== room.widthMm || clampedH !== room.depthMm);

      state.roomW = clampedW;
      state.roomH = clampedH;
      state.customRoomName = room.name;

      var doorW = state.doorType === "hinged" ? 838 : 1540;
      state.kitchenDoorY = clamp(Math.round(clampedH * 0.14), 120, Math.max(120, clampedH - 960));
      state.gardenDoorX = clamp(Math.round((clampedW - doorW) * 0.45), 120, Math.max(120, clampedW - doorW - 120));

      state.items.forEach(function (it) {
        it.w = Math.min(it.w, Math.max(300, clampedW - 160));
        it.h = Math.min(it.h, Math.max(300, clampedH - 160));
        it.x = clamp(it.x, 40, Math.max(40, clampedW - it.w - 40));
        it.y = clamp(it.y, 40, Math.max(40, clampedH - it.h - 40));
      });
      if (state.items[0]) {
        if (tableLenInput) tableLenInput.value = String(clamp(state.items[0].w, 900, 2400));
        if (tableWidInput) tableWidInput.value = String(clamp(state.items[0].h, 500, 1100));
      }
      state.turningCircle.x = clamp(state.turningCircle.x, 250, Math.max(250, clampedW - 250));
      state.turningCircle.y = clamp(state.turningCircle.y, 250, Math.max(250, clampedH - 250));

      if (listingRoomsHost) {
        Array.prototype.slice.call(listingRoomsHost.querySelectorAll(".listing-room-pill")).forEach(function (btn, idx) {
          var active = idx === pillIndex;
          btn.classList.toggle("is-active", active);
          btn.setAttribute("aria-pressed", String(active));
        });
      }

      if (listingStatus) {
        var note = "Loaded " + room.name + " (" + fmtLen(clampedW, state.unit) + " x " + fmtLen(clampedH, state.unit) + ").";
        if (wasClamped) note += " Clamped to sandbox range (2.2 to 9.0 m x 2.0 to 7.5 m); full dimensions stay intact in copied house_spec.json.";
        if (room.hasQualifier) note += " Watch for 'max' or 'into bay' estate-agent qualifiers.";
        listingStatus.classList.remove("is-warn");
        listingStatus.textContent = note;
      }

      render();
    }

    function renderListingPills(rooms) {
      if (!listingRoomsHost) return;
      listingRoomsHost.innerHTML = "";
      rooms.forEach(function (rm, idx) {
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "listing-room-pill" + (idx === 0 ? " is-active" : "");
        btn.setAttribute("aria-pressed", idx === 0 ? "true" : "false");
        btn.dataset.roomIdx = String(idx);
        var labelSpan = document.createElement("span");
        labelSpan.textContent = rm.name;
        var dimSmall = document.createElement("small");
        dimSmall.textContent = fmtLen(rm.widthMm, state.unit) + " x " + fmtLen(rm.depthMm, state.unit);
        btn.appendChild(labelSpan);
        btn.appendChild(dimSmall);
        btn.addEventListener("click", function () {
          applyParsedRoomToSandbox(rm, idx);
        });
        listingRoomsHost.appendChild(btn);
      });
    }

    if (listingToggle && listingPanel) {
      listingToggle.addEventListener("click", function () {
        var willOpen = listingPanel.hidden;
        listingPanel.hidden = !willOpen;
        listingToggle.setAttribute("aria-expanded", String(willOpen));
        var caret = listingToggle.querySelector(".listing-toggle-caret");
        if (caret) caret.textContent = willOpen ? "-" : "+";
        if (willOpen && listingInput) listingInput.focus();
      });
    }

    if (listingExampleBtn && listingInput) {
      listingExampleBtn.addEventListener("click", function () {
        listingInput.value = [
          'Kitchen/Diner 15\' 6" x 11\' 2" (4.72m x 3.40m)',
          'Lounge 14\' 3" x 12\' 0"',
          "Bedroom 1 3,85m x 3,20m",
          "Bathroom 240cm x 195cm"
        ].join("\n");
        if (listingStatus) {
          listingStatus.classList.remove("is-warn");
          listingStatus.textContent = 'Example filled. Click "Parse & Apply" to resize the sandbox and generate house_spec.json.';
        }
      });
    }

    if (listingApplyBtn && listingInput) {
      listingApplyBtn.addEventListener("click", function () {
        var rooms = parseListingDimensionsText(listingInput.value);
        parsedListingRooms = rooms;
        if (!rooms.length) {
          if (listingRoomsHost) listingRoomsHost.innerHTML = "";
          if (listingCopySpecBtn) listingCopySpecBtn.hidden = true;
          if (listingStatus) {
            listingStatus.classList.add("is-warn");
            listingStatus.textContent = 'No room dimensions recognised. Try lines like: Kitchen/Diner 15\' 6" x 11\' 2" (4.72m x 3.40m).';
          }
          return;
        }
        renderListingPills(rooms);
        if (listingCopySpecBtn) {
          listingCopySpecBtn.hidden = false;
          listingCopySpecBtn.dataset.lastSpecJson = JSON.stringify(buildListingHouseSpec(rooms), null, 2);
        }
        applyParsedRoomToSandbox(rooms[0], 0);
      });
    }

    if (listingCopySpecBtn) {
      listingCopySpecBtn.addEventListener("click", function () {
        if (!parsedListingRooms.length) return;
        var specJson = JSON.stringify(buildListingHouseSpec(parsedListingRooms), null, 2);
        listingCopySpecBtn.dataset.lastSpecJson = specJson;
        copyStringWithFeedback(specJson, listingCopySpecBtn, "Copied house_spec.json!");
      });
    }

    onSandboxShow = render;
    window.addEventListener("resize", render);
    if (!restoreSandboxFromHash()) {
      loadPreset("pinched");
    }
  }

  /* =========================================================================
   * TOOL 1B: BROWSER FLOOR PLAN IMAGE TRACER & CALIBRATOR (ZERO UPLOAD)
   * ========================================================================= */
  var tracerApp = document.getElementById("floor-plan-tracer-app");
  var trCanvas = document.getElementById("tracer-canvas");
  if (tracerApp && trCanvas) {
    var trCtx = trCanvas.getContext("2d");
    var trDropzone = document.getElementById("tr-dropzone");
    var trFileInput = document.getElementById("tr-file-input");
    var trLoadSample = document.getElementById("tr-load-sample");
    var trClearAll = document.getElementById("tr-clear-all");
    var trRotateBtn = document.getElementById("tr-rotate-item");
    var trDeleteBtn = document.getElementById("tr-delete-item");
    var trStatus = document.getElementById("tr-status");
    var trCalLen = document.getElementById("tr-cal-length");
    var trCalUnit = document.getElementById("tr-cal-unit");
    var trMmPerPxOut = document.getElementById("tr-mm-per-px");
    var trOpacity = document.getElementById("tr-opacity");
    var trOpacityOut = document.getElementById("tr-opacity-out");
    var trHouseName = document.getElementById("tr-house-name");
    var trRoomName = document.getElementById("tr-room-name");
    var trExportUnits = document.getElementById("tr-export-units");
    var trCeilingMm = document.getElementById("tr-ceiling-mm");
    var trJsonOut = document.getElementById("tr-json-out");
    var trPromptOut = document.getElementById("tr-prompt-out");
    var trDownloadBtn = document.getElementById("tr-download-json");
    var trToolBtns = Array.prototype.slice.call(tracerApp.querySelectorAll("[data-tr-tool]"));

    var FURN_CATALOG = {
      dining_table: { name: "Dining Table", asset: "dining_table", size: [1600, 900, 750], price: 695, sku: "TR-DT-160", fill: "#e4d2b4" },
      sofa: { name: "Three-Seat Sofa", asset: "sofa", size: [2100, 920, 820], price: 1150, sku: "TR-SF-210", fill: "#d8cbb8" },
      bed: { name: "Double / Queen Bed", asset: "bed", size: [1600, 2050, 550], price: 890, sku: "TR-BD-160", fill: "#d9dfd1" },
      kitchen_island: { name: "Kitchen Island", asset: "kitchen_island", size: [1800, 900, 910], price: 2200, sku: "TR-IS-180", fill: "#c8d5cd" },
      sideboard: { name: "Oak Sideboard", asset: "sideboard", size: [1500, 450, 850], price: 740, sku: "TR-SB-150", fill: "#cfd7c6" },
      rattan_armchair: { name: "Armchair", asset: "rattan_armchair", size: [740, 790, 820], price: 420, sku: "TR-AC-074", fill: "#dec4a1" },
      shower_enclosure: { name: "Walk-in Shower", asset: "shower_enclosure", size: [1200, 900, 2000], price: 950, sku: "TR-SH-120", fill: "#cfe2e4" }
    };

    var trState = {
      image: null,
      imgW: 1000,
      imgH: 680,
      opacity: 0.78,
      tool: "calibrate",
      calA: null,
      calB: null,
      mmPerPx: 10.0,
      calibrated: false,
      rooms: [],
      openings: [],
      furniture: [],
      selectedKind: null,
      selectedId: null,
      dragMode: null,
      dragStartImg: null,
      dragCurrImg: null,
      dragOffset: { x: 0, y: 0 },
      nextSeq: 1,
      view: { scale: 1, ox: 0, oy: 0 }
    };

    function slugify(text, fallback) {
      var s = String(text || "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
      if (!s) s = fallback || "item";
      if (/^[0-9]/.test(s)) s = (fallback || "item") + "_" + s;
      return s;
    }

    function calLengthMm() {
      var raw = Number(trCalLen ? trCalLen.value : 4.8) || 4.8;
      var u = trCalUnit ? trCalUnit.value : "m";
      if (u === "m") return raw * 1000;
      if (u === "ft") return raw * MM_PER_FOOT;
      if (u === "in") return raw * MM_PER_INCH;
      return raw;
    }

    function recomputeScale() {
      if (trState.calA && trState.calB) {
        var pxDist = Math.hypot(trState.calB.x - trState.calA.x, trState.calB.y - trState.calA.y);
        if (pxDist > 4) {
          trState.mmPerPx = calLengthMm() / pxDist;
          trState.calibrated = true;
          if (trMmPerPxOut) {
            trMmPerPxOut.textContent = trState.mmPerPx.toFixed(2) + " mm / px (" + Math.round(pxDist) + " px)";
          }
          return;
        }
      }
      trState.calibrated = false;
      if (trMmPerPxOut) trMmPerPxOut.textContent = "Click 2 ends of a known wall";
    }

    function setTracerTool(tool) {
      trState.tool = tool;
      trToolBtns.forEach(function (btn) {
        var active = btn.getAttribute("data-tr-tool") === tool;
        btn.classList.toggle("is-active", active);
        btn.setAttribute("aria-pressed", String(active));
      });
      var hints = {
        calibrate: "Step 1: Click two endpoints of any known wall on your floor plan, then confirm its length.",
        room: "Step 2: Click and drag across any room to trace its rectangular boundary.",
        door_hinged: "Click near any traced room wall to snap an 838 mm inward hinged door.",
        door_sliding: "Click near any traced room wall to snap a 1,800 mm sliding patio door.",
        window: "Click near any traced room wall to snap a 1,500 mm window opening.",
        select: "Click and drag any placed furniture piece to position it, or rotate / delete it."
      };
      if (trStatus) trStatus.textContent = hints[tool] || "";
    }

    function createSampleFloorPlanCanvas() {
      var off = document.createElement("canvas");
      off.width = 1000;
      off.height = 680;
      var c = off.getContext("2d");

      /* Crisp estate-agent style 2-room floor plan */
      c.fillStyle = "#ffffff";
      c.fillRect(0, 0, 1000, 680);

      /* Subtle title block */
      c.fillStyle = "#f4f6f4";
      c.fillRect(0, 0, 1000, 74);
      c.strokeStyle = "#d4dcd7";
      c.lineWidth = 1;
      c.beginPath();
      c.moveTo(0, 74);
      c.lineTo(1000, 74);
      c.stroke();

      c.fillStyle = "#163c32";
      c.font = "700 22px Georgia, serif";
      c.fillText("Sample Property Listing Floor Plan (Ground Floor)", 36, 42);
      c.fillStyle = "#52665e";
      c.font = "500 13px system-ui, sans-serif";
      c.fillText("Approx. Gross Internal Floor Area: 31.2 sq m (335 sq ft) · For layout calibration test", 36, 62);

      /* North compass */
      c.save();
      c.translate(932, 38);
      c.strokeStyle = "#163c32";
      c.lineWidth = 1.6;
      c.beginPath();
      c.arc(0, 0, 20, 0, Math.PI * 2);
      c.stroke();
      c.fillStyle = "#163c32";
      c.beginPath();
      c.moveTo(0, -14); c.lineTo(6, 5); c.lineTo(0, 1); c.lineTo(-6, 5);
      c.closePath();
      c.fill();
      c.font = "700 11px sans-serif";
      c.textAlign = "center";
      c.fillText("N", 0, -24);
      c.restore();

      /* Room interiors: Kitchen Diner (90..570, 160..540 = 480x380 px = 4.80x3.80 m)
       * and Living Room (570..910, 160..540 = 340x380 px = 3.40x3.80 m) */
      c.fillStyle = "#f9f7f1";
      c.fillRect(90, 160, 480, 380);
      c.fillStyle = "#f6f8f4";
      c.fillRect(570, 160, 340, 380);

      /* Subtle kitchen worktop sketch along north wall of Kitchen Diner */
      c.fillStyle = "#eceae1";
      c.strokeStyle = "#9aa8a0";
      c.lineWidth = 1.5;
      c.fillRect(96, 166, 360, 62);
      c.strokeRect(96, 166, 360, 62);
      /* Sink symbol */
      c.strokeRect(210, 174, 72, 44);
      c.beginPath();
      c.arc(246, 196, 6, 0, Math.PI * 2);
      c.stroke();
      /* Hob rings */
      [350, 382].forEach(function (hx) {
        [184, 210].forEach(function (hy) {
          c.beginPath();
          c.arc(hx, hy, 9, 0, Math.PI * 2);
          c.stroke();
        });
      });

      /* Architectural black walls (14px outer, 10px party partition) */
      c.strokeStyle = "#1f2925";
      c.lineWidth = 14;
      c.strokeRect(83, 153, 834, 394);
      c.lineWidth = 10;
      c.beginPath();
      c.moveTo(570, 160);
      c.lineTo(570, 340);
      c.moveTo(570, 435);
      c.lineTo(570, 540);
      c.stroke();

      /* Windows punched in north & south walls */
      c.fillStyle = "#ffffff";
      c.fillRect(220, 145, 180, 16);
      c.fillRect(660, 145, 160, 16);
      c.fillRect(650, 539, 180, 16);
      c.strokeStyle = "#4b6970";
      c.lineWidth = 2;
      c.strokeRect(220, 149, 180, 8);
      c.strokeRect(660, 149, 160, 8);
      c.strokeRect(650, 543, 180, 8);

      /* West hallway door cutout & swing arc */
      c.fillStyle = "#ffffff";
      c.fillRect(75, 420, 16, 84);
      c.strokeStyle = "#5a6b63";
      c.lineWidth = 1.5;
      c.beginPath();
      c.moveTo(90, 504);
      c.lineTo(174, 504);
      c.arc(90, 504, 84, 0, -Math.PI / 2, true);
      c.stroke();

      /* Room text labels (classic estate agent style) */
      c.fillStyle = "#1f2925";
      c.textAlign = "center";
      c.font = "700 20px system-ui, sans-serif";
      c.fillText("KITCHEN / DINER", 330, 342);
      c.font = "600 15px system-ui, sans-serif";
      c.fillStyle = "#3f534a";
      c.fillText("4.80 m x 3.80 m", 330, 368);
      c.font = "400 13px system-ui, sans-serif";
      c.fillText("(15' 9\" x 12' 6\")", 330, 388);

      c.fillStyle = "#1f2925";
      c.font = "700 20px system-ui, sans-serif";
      c.fillText("LIVING ROOM", 740, 342);
      c.font = "600 15px system-ui, sans-serif";
      c.fillStyle = "#3f534a";
      c.fillText("3.40 m x 3.80 m", 740, 368);
      c.font = "400 13px system-ui, sans-serif";
      c.fillText("(11' 2\" x 12' 6\")", 740, 388);

      /* Top dimension callout arrow for calibration */
      c.strokeStyle = "#205d48";
      c.fillStyle = "#205d48";
      c.lineWidth = 1.5;
      c.beginPath();
      c.moveTo(90, 122);
      c.lineTo(570, 122);
      c.moveTo(90, 112); c.lineTo(90, 134);
      c.moveTo(570, 112); c.lineTo(570, 134);
      c.stroke();
      c.font = "700 14px 'JetBrains Mono', monospace";
      c.fillText("Known wall: 4.80 m (15' 9\")", 330, 114);

      /* Bottom disclaimer */
      c.fillStyle = "#6c7c74";
      c.font = "400 12px system-ui, sans-serif";
      c.fillText("Sample illustrative floor plan generated locally inside your browser (zero network traffic).", 500, 622);
      return off;
    }

    function buildTracedHouseSpec() {
      var unitMode = trExportUnits ? trExportUnits.value : "metric";
      var isImp = unitMode === "imperial";
      var houseName = (trHouseName && trHouseName.value.trim()) || "Traced Home";
      var ceilMm = clamp(Number(trCeilingMm ? trCeilingMm.value : 2450) || 2450, 2000, 4500);
      var scale = trState.calibrated ? trState.mmPerPx : 10.0;

      if (!trState.rooms.length) {
        return {
          schema_version: 1,
          house_name: houseName,
          option_name: "Browser traced layout",
          revision: "R1",
          basis: "Calibrated in browser Floor Plan Tracer (" + scale.toFixed(2) + " mm/px). Trace at least one room to populate geometry.",
          market: isImp ? "US" : "UK",
          units: unitMode,
          currency: isImp ? "USD" : "GBP",
          north_deg: 0,
          wall_thickness_mm: isImp ? 165 : 180,
          ceiling_mm: ceilMm,
          rooms: [
            {
              id: "main_room",
              name: (trRoomName && trRoomName.value.trim()) || "Main Room",
              category: "living",
              floor_finish: "oak",
              ceiling_mm: ceilMm,
              rect_mm: [0, 0, 4800, 3800]
            }
          ],
          openings: [],
          furniture: [],
          journeys: []
        };
      }

      /* Compute bounding origin across all traced rooms (canvas Y flips to +Y North) */
      var minPxX = Infinity;
      var maxPxY = -Infinity;
      trState.rooms.forEach(function (r) {
        minPxX = Math.min(minPxX, r.x0);
        maxPxY = Math.max(maxPxY, r.y1);
      });

      function pxToArchX(px) { return Math.round(((px - minPxX) * scale) / 10) * 10; }
      function pxToArchY(py) { return Math.round(((maxPxY - py) * scale) / 10) * 10; }

      var usedRoomIds = {};
      var roomIdMap = {};
      var specRooms = trState.rooms.map(function (r, idx) {
        var baseId = slugify(r.name, "room_" + (idx + 1));
        var rid = baseId;
        var n = 2;
        while (usedRoomIds[rid]) {
          rid = baseId + "_" + n;
          n += 1;
        }
        usedRoomIds[rid] = true;
        roomIdMap[r.id] = {
          id: rid,
          x0: pxToArchX(r.x0),
          y0: pxToArchY(r.y1),
          x1: Math.max(pxToArchX(r.x0) + 600, pxToArchX(r.x1)),
          y1: Math.max(pxToArchY(r.y1) + 600, pxToArchY(r.y0))
        };
        var rect = roomIdMap[r.id];
        return {
          id: rid,
          name: r.name,
          category: "living",
          floor_finish: "oak",
          ceiling_mm: ceilMm,
          rect_mm: [rect.x0, rect.y0, rect.x1, rect.y1]
        };
      });

      /* Build non-overlapping openings per room wall */
      var wallSpans = {};
      var specOpenings = [];
      trState.openings.forEach(function (op, idx) {
        var rm = roomIdMap[op.roomId];
        if (!rm) return;
        var edgeLen = (op.wall === "north" || op.wall === "south") ? (rm.x1 - rm.x0) : (rm.y1 - rm.y0);
        var w = Math.min(op.widthMm, Math.max(500, edgeLen - 200));
        var rawOffset = Math.round((op.t * edgeLen - w / 2) / 10) * 10;
        var offset = clamp(rawOffset, 100, Math.max(100, edgeLen - w - 100));
        var wKey = rm.id + ":" + op.wall;
        wallSpans[wKey] = wallSpans[wKey] || [];
        var clash = wallSpans[wKey].some(function (sp) {
          return offset < sp[1] + 60 && offset + w > sp[0] - 60;
        });
        if (clash) return;
        wallSpans[wKey].push([offset, offset + w]);

        if (op.kind === "window") {
          specOpenings.push({
            id: "window_" + (idx + 1),
            name: "Window " + (idx + 1),
            kind: "window",
            room: rm.id,
            wall: op.wall,
            offset_mm: offset,
            width_mm: Math.round(w),
            sill_mm: 900,
            height_mm: Math.min(1200, ceilMm - 1050)
          });
        } else if (op.doorType === "sliding") {
          specOpenings.push({
            id: "slider_" + (idx + 1),
            name: "Sliding door " + (idx + 1),
            kind: "door",
            door_type: "sliding",
            room: rm.id,
            wall: op.wall,
            offset_mm: offset,
            width_mm: Math.round(w),
            height_mm: Math.min(2050, ceilMm - 200),
            panels: 2,
            slide_to: "end",
            open_fraction: 0.92,
            state: "open",
            include_leaf_in_routes: true
          });
        } else {
          specOpenings.push({
            id: "door_" + (idx + 1),
            name: "Hinged door " + (idx + 1),
            kind: "door",
            door_type: "hinged",
            room: rm.id,
            wall: op.wall,
            offset_mm: offset,
            width_mm: Math.round(w),
            height_mm: Math.min(2040, ceilMm - 200),
            hinge: "start",
            swing: "inward",
            open_angle_deg: 90,
            state: "open",
            include_leaf_in_routes: true
          });
        }
      });

      var specFurniture = trState.furniture.map(function (f, idx) {
        var cxMm = pxToArchX(f.cx);
        var cyMm = pxToArchY(f.cy);
        var assignedRoom = specRooms[0].id;
        specRooms.forEach(function (sr) {
          var b = sr.rect_mm;
          if (cxMm >= b[0] && cxMm <= b[2] && cyMm >= b[1] && cyMm <= b[3]) {
            assignedRoom = sr.id;
          }
        });
        return {
          id: slugify(f.asset, "item") + "_" + (idx + 1),
          sku: f.sku,
          name: f.name,
          asset: f.asset,
          room: assignedRoom,
          centre_mm: [cxMm, cyMm],
          size_mm: [Math.round(f.wMm), Math.round(f.dMm), Math.round(f.hMm)],
          yaw_deg: f.yawDeg,
          price: f.price,
          permission: "reposition"
        };
      });

      var journeys = [];
      var r0 = specRooms[0].rect_mm;
      if (r0[2] - r0[0] >= 1800 && r0[3] - r0[1] >= 1800) {
        journeys.push({
          id: "primary_walkway",
          name: "Walk across " + specRooms[0].name,
          start_mm: [r0[0] + 450, r0[1] + 500],
          end_mm: [r0[2] - 450, r0[3] - 500],
          width_mm: 750,
          uncertainty_mm: 20,
          include_clearances: []
        });
      }

      return {
        schema_version: 1,
        house_name: houseName,
        option_name: "Browser traced layout",
        revision: "R1",
        basis: "Calibrated locally in browser Floor Plan Tracer (" + scale.toFixed(2) + " mm/px). Verify critical spans with a tape or laser measure.",
        market: isImp ? "US" : "UK",
        units: unitMode,
        currency: isImp ? "USD" : "GBP",
        north_deg: 0,
        wall_thickness_mm: isImp ? 165 : 180,
        ceiling_mm: ceilMm,
        rooms: specRooms,
        openings: specOpenings,
        furniture: specFurniture,
        journeys: journeys
      };
    }

    function updateTracerExports() {
      var spec = buildTracedHouseSpec();
      var jsonStr = JSON.stringify(spec, null, 2);
      if (trJsonOut) trJsonOut.textContent = jsonStr;
      if (trPromptOut) {
        var roomDesc = spec.rooms.map(function (r) {
          var w = r.rect_mm[2] - r.rect_mm[0];
          var d = r.rect_mm[3] - r.rect_mm[1];
          return r.name + " (" + fmtLen(w, spec.units) + " x " + fmtLen(d, spec.units) + ")";
        }).join(", ");
        var promptText = [
          'Compile and check the browser-traced house_spec.json for "' + spec.house_name + '" (' + spec.market + " market, " + spec.units + " units).",
          "Rooms traced: " + roomDesc + " (" + spec.openings.length + " openings, " + spec.furniture.length + " furniture items).",
          "Run: python -m room_by_room.cli compile house_spec.json --units " + spec.units + " --output ./traced-out",
          "Then verify occupied chair pull-backs, door swings and Shapely route clearances before building the native FreeCAD .FCStd and Blender scenes. Flag all image-traced spans as provisional until laser-checked on site."
        ].join("\n");
        trPromptOut.textContent = promptText;
      }
    }

    function tracerImgPoint(evt) {
      var rect = trCanvas.getBoundingClientRect();
      var cx = evt.clientX - rect.left;
      var cy = evt.clientY - rect.top;
      return {
        x: (cx - trState.view.ox) / trState.view.scale,
        y: (cy - trState.view.oy) / trState.view.scale
      };
    }

    function drawTracer() {
      var dpr = window.devicePixelRatio || 1;
      var cssW = trCanvas.clientWidth || 720;
      var cssH = Math.round(cssW * 11 / 16);
      if (trCanvas.width !== Math.round(cssW * dpr) || trCanvas.height !== Math.round(cssH * dpr)) {
        trCanvas.width = Math.round(cssW * dpr);
        trCanvas.height = Math.round(cssH * dpr);
      }

      trCtx.save();
      trCtx.scale(dpr, dpr);
      trCtx.clearRect(0, 0, cssW, cssH);

      trCtx.fillStyle = "#f9f7f1";
      trCtx.fillRect(0, 0, cssW, cssH);

      var pad = 16;
      var scale = Math.min((cssW - pad * 2) / trState.imgW, (cssH - pad * 2) / trState.imgH);
      var ox = (cssW - trState.imgW * scale) / 2;
      var oy = (cssH - trState.imgH * scale) / 2;
      trState.view = { scale: scale, ox: ox, oy: oy };

      function sx(x) { return ox + x * scale; }
      function sy(y) { return oy + y * scale; }

      if (trState.image) {
        trCtx.save();
        trCtx.globalAlpha = trState.opacity;
        trCtx.drawImage(trState.image, ox, oy, trState.imgW * scale, trState.imgH * scale);
        trCtx.restore();
      } else {
        /* Empty canvas prompt */
        trCtx.strokeStyle = "#c8d0c7";
        trCtx.lineWidth = 1.5;
        trCtx.setLineDash([8, 6]);
        trCtx.strokeRect(24, 24, cssW - 48, cssH - 48);
        trCtx.setLineDash([]);
        trCtx.fillStyle = "#163c32";
        trCtx.font = "600 16px 'Fraunces', Georgia, serif";
        trCtx.textAlign = "center";
        trCtx.fillText("Drop a floor plan image or sketch here", cssW / 2, cssH / 2 - 12);
        trCtx.fillStyle = "#4a5d54";
        trCtx.font = "500 13px 'Plus Jakarta Sans', sans-serif";
        trCtx.fillText('Or click "Load Sample Floor Plan" above to try calibration in 1 click', cssW / 2, cssH / 2 + 14);
      }

      var mmPerPx = trState.calibrated ? trState.mmPerPx : 10.0;
      var unitMode = trExportUnits ? trExportUnits.value : "metric";

      /* Traced rooms */
      trState.rooms.forEach(function (rm) {
        var rx = sx(rm.x0), ry = sy(rm.y0), rw = (rm.x1 - rm.x0) * scale, rh = (rm.y1 - rm.y0) * scale;
        var selected = trState.selectedKind === "room" && trState.selectedId === rm.id;
        trCtx.fillStyle = "rgba(32, 93, 72, 0.13)";
        trCtx.strokeStyle = selected ? "#a65a2d" : "#163c32";
        trCtx.lineWidth = selected ? 3 : 2.2;
        trCtx.fillRect(rx, ry, rw, rh);
        trCtx.strokeRect(rx, ry, rw, rh);

        var wMm = (rm.x1 - rm.x0) * mmPerPx;
        var dMm = (rm.y1 - rm.y0) * mmPerPx;
        trCtx.fillStyle = "#163c32";
        trCtx.font = "700 12px 'Plus Jakarta Sans', sans-serif";
        trCtx.textAlign = "center";
        trCtx.fillText(rm.name, rx + rw / 2, ry + 18);
        trCtx.font = "600 10.5px 'JetBrains Mono', monospace";
        trCtx.fillText(fmtLen(wMm, unitMode) + " x " + fmtLen(dMm, unitMode), rx + rw / 2, ry + 32);
      });

      /* Active room drag rubberband */
      if (trState.dragMode === "room" && trState.dragStartImg && trState.dragCurrImg) {
        var bx0 = Math.min(trState.dragStartImg.x, trState.dragCurrImg.x);
        var by0 = Math.min(trState.dragStartImg.y, trState.dragCurrImg.y);
        var bx1 = Math.max(trState.dragStartImg.x, trState.dragCurrImg.x);
        var by1 = Math.max(trState.dragStartImg.y, trState.dragCurrImg.y);
        trCtx.fillStyle = "rgba(200, 138, 59, 0.2)";
        trCtx.strokeStyle = "#a65a2d";
        trCtx.lineWidth = 2;
        trCtx.setLineDash([6, 4]);
        trCtx.fillRect(sx(bx0), sy(by0), (bx1 - bx0) * scale, (by1 - by0) * scale);
        trCtx.strokeRect(sx(bx0), sy(by0), (bx1 - bx0) * scale, (by1 - by0) * scale);
        trCtx.setLineDash([]);
      }

      /* Openings snapped to room walls */
      trState.openings.forEach(function (op) {
        var rm = trState.rooms.find(function (r) { return r.id === op.roomId; });
        if (!rm) return;
        var wPx = op.widthMm / mmPerPx;
        var x1, y1, x2, y2, nx = 0, ny = 0;
        if (op.wall === "north") {
          var midX = rm.x0 + op.t * (rm.x1 - rm.x0);
          x1 = clamp(midX - wPx / 2, rm.x0, rm.x1 - wPx);
          x2 = x1 + wPx;
          y1 = y2 = rm.y0;
          ny = 1;
        } else if (op.wall === "south") {
          var midXs = rm.x0 + op.t * (rm.x1 - rm.x0);
          x1 = clamp(midXs - wPx / 2, rm.x0, rm.x1 - wPx);
          x2 = x1 + wPx;
          y1 = y2 = rm.y1;
          ny = -1;
        } else if (op.wall === "west") {
          var midYw = rm.y1 - op.t * (rm.y1 - rm.y0);
          y1 = clamp(midYw - wPx / 2, rm.y0, rm.y1 - wPx);
          y2 = y1 + wPx;
          x1 = x2 = rm.x0;
          nx = 1;
        } else {
          var midYe = rm.y1 - op.t * (rm.y1 - rm.y0);
          y1 = clamp(midYe - wPx / 2, rm.y0, rm.y1 - wPx);
          y2 = y1 + wPx;
          x1 = x2 = rm.x1;
          nx = -1;
        }

        trCtx.save();
        if (op.kind === "window") {
          trCtx.strokeStyle = "#2b7a8c";
          trCtx.lineWidth = 6;
          trCtx.beginPath();
          trCtx.moveTo(sx(x1), sy(y1));
          trCtx.lineTo(sx(x2), sy(y2));
          trCtx.stroke();
        } else if (op.doorType === "sliding") {
          trCtx.strokeStyle = "#205d48";
          trCtx.lineWidth = 6;
          trCtx.beginPath();
          trCtx.moveTo(sx(x1), sy(y1));
          trCtx.lineTo(sx(x2), sy(y2));
          trCtx.stroke();
        } else {
          trCtx.strokeStyle = "#a65a2d";
          trCtx.lineWidth = 4;
          trCtx.beginPath();
          trCtx.moveTo(sx(x1), sy(y1));
          trCtx.lineTo(sx(x2), sy(y2));
          trCtx.stroke();
          /* Hinged swing indicator */
          var rPx = Math.hypot(x2 - x1, y2 - y1) * scale;
          trCtx.strokeStyle = "rgba(166, 90, 45, 0.85)";
          trCtx.lineWidth = 1.6;
          trCtx.setLineDash([4, 3]);
          trCtx.beginPath();
          trCtx.arc(sx(x1), sy(y1), rPx, 0, Math.PI * 2);
          trCtx.stroke();
          trCtx.setLineDash([]);
          trCtx.lineWidth = 2.2;
          trCtx.beginPath();
          trCtx.moveTo(sx(x1), sy(y1));
          trCtx.lineTo(sx(x1) + nx * rPx, sy(y1) + ny * rPx);
          trCtx.stroke();
        }
        trCtx.restore();
      });

      /* Placed furniture */
      trState.furniture.forEach(function (f) {
        var rot = (Math.abs(f.yawDeg) % 180) === 90;
        var drawW = (rot ? f.dMm : f.wMm) / mmPerPx * scale;
        var drawH = (rot ? f.wMm : f.dMm) / mmPerPx * scale;
        var fx = sx(f.cx) - drawW / 2;
        var fy = sy(f.cy) - drawH / 2;
        var selected = trState.selectedKind === "furniture" && trState.selectedId === f.id;
        trCtx.fillStyle = f.fill || "#e4d2b4";
        trCtx.strokeStyle = selected ? "#a65a2d" : "#163c32";
        trCtx.lineWidth = selected ? 2.8 : 1.5;
        trCtx.fillRect(fx, fy, drawW, drawH);
        trCtx.strokeRect(fx, fy, drawW, drawH);
        trCtx.fillStyle = "#163c32";
        trCtx.font = "600 10px 'Plus Jakarta Sans', sans-serif";
        trCtx.textAlign = "center";
        trCtx.fillText(f.name, sx(f.cx), sy(f.cy) + 3);
      });

      /* Calibration scale line */
      if (trState.calA) {
        trCtx.save();
        trCtx.fillStyle = "#a65a2d";
        trCtx.beginPath();
        trCtx.arc(sx(trState.calA.x), sy(trState.calA.y), 5.5, 0, Math.PI * 2);
        trCtx.fill();
        if (trState.calB) {
          trCtx.strokeStyle = "#a65a2d";
          trCtx.lineWidth = 2.6;
          trCtx.beginPath();
          trCtx.moveTo(sx(trState.calA.x), sy(trState.calA.y));
          trCtx.lineTo(sx(trState.calB.x), sy(trState.calB.y));
          trCtx.stroke();
          trCtx.beginPath();
          trCtx.arc(sx(trState.calB.x), sy(trState.calB.y), 5.5, 0, Math.PI * 2);
          trCtx.fill();

          var midX = (sx(trState.calA.x) + sx(trState.calB.x)) / 2;
          var midY = (sy(trState.calA.y) + sy(trState.calB.y)) / 2;
          var lbl = fmtLen(calLengthMm(), unitMode) + " (" + trState.mmPerPx.toFixed(1) + " mm/px)";
          trCtx.font = "700 11px 'JetBrains Mono', monospace";
          var lw = trCtx.measureText(lbl).width + 14;
          trCtx.fillStyle = "#a65a2d";
          trCtx.fillRect(midX - lw / 2, midY - 24, lw, 19);
          trCtx.fillStyle = "#fffdf8";
          trCtx.textAlign = "center";
          trCtx.fillText(lbl, midX, midY - 11);
        }
        trCtx.restore();
      }

      trCtx.restore();
    }

    function loadSamplePlan() {
      var sampleCanvas = createSampleFloorPlanCanvas();
      trState.image = sampleCanvas;
      trState.imgW = sampleCanvas.width;
      trState.imgH = sampleCanvas.height;
      /* Calibrate exact 4.80 m north wall (480 px = 10.00 mm/px) */
      trState.calA = { x: 90, y: 160 };
      trState.calB = { x: 570, y: 160 };
      if (trCalLen) trCalLen.value = "4.80";
      if (trCalUnit) trCalUnit.value = "m";
      if (trHouseName) trHouseName.value = "Sample Terrace";
      recomputeScale();

      /* Pre-trace the 2 rooms, doors, window and furniture so 1 click gives valid house_spec.json */
      trState.rooms = [
        { id: "room_1", name: "Kitchen Diner", x0: 90, y0: 160, x1: 570, y1: 540 },
        { id: "room_2", name: "Living Room", x0: 570, y0: 160, x1: 910, y1: 540 }
      ];
      trState.openings = [
        { id: "op_1", roomId: "room_1", wall: "west", t: 0.22, kind: "door", doorType: "hinged", widthMm: 838 },
        { id: "op_2", roomId: "room_1", wall: "north", t: 0.46, kind: "window", doorType: "none", widthMm: 1800 },
        { id: "op_3", roomId: "room_2", wall: "south", t: 0.50, kind: "door", doorType: "sliding", widthMm: 1800 }
      ];
      trState.furniture = [
        { id: "f_1", asset: "dining_table", name: "Dining Table", sku: "TR-DT-160", cx: 330, cy: 360, wMm: 1600, dMm: 900, hMm: 750, yawDeg: 0, price: 695, fill: "#e4d2b4" },
        { id: "f_2", asset: "sideboard", name: "Oak Sideboard", sku: "TR-SB-150", cx: 330, cy: 505, wMm: 1500, dMm: 450, hMm: 850, yawDeg: 0, price: 740, fill: "#cfd7c6" },
        { id: "f_3", asset: "sofa", name: "Three-Seat Sofa", sku: "TR-SF-210", cx: 740, cy: 255, wMm: 2100, dMm: 920, hMm: 820, yawDeg: 180, price: 1150, fill: "#d8cbb8" }
      ];
      trState.selectedKind = "furniture";
      trState.selectedId = "f_1";
      trState.nextSeq = 10;
      setTracerTool("select");
      if (trStatus) {
        trStatus.textContent = "Sample 2-room floor plan calibrated at 10.00 mm/px (4.80 m wall). Drag furniture, add openings, or download house_spec.json below.";
      }
      updateTracerExports();
      drawTracer();
    }

    function loadUploadedFile(file) {
      if (!file || !file.type.startsWith("image/")) return;
      var reader = new FileReader();
      reader.onload = function (ev) {
        var img = new Image();
        img.onload = function () {
          trState.image = img;
          trState.imgW = img.naturalWidth || 1000;
          trState.imgH = img.naturalHeight || 680;
          trState.calA = null;
          trState.calB = null;
          trState.calibrated = false;
          trState.rooms = [];
          trState.openings = [];
          trState.furniture = [];
          trState.selectedKind = null;
          trState.selectedId = null;
          recomputeScale();
          setTracerTool("calibrate");
          if (trStatus) {
            trStatus.textContent = "Image loaded locally (never uploaded). Step 1: Click both ends of any known wall to calibrate mm/px.";
          }
          updateTracerExports();
          drawTracer();
        };
        img.src = ev.target.result;
      };
      reader.readAsDataURL(file);
    }

    function hitFurniture(pt) {
      var mmPerPx = trState.calibrated ? trState.mmPerPx : 10.0;
      for (var i = trState.furniture.length - 1; i >= 0; i -= 1) {
        var f = trState.furniture[i];
        var rot = (Math.abs(f.yawDeg) % 180) === 90;
        var hw = (rot ? f.dMm : f.wMm) / mmPerPx / 2;
        var hh = (rot ? f.wMm : f.dMm) / mmPerPx / 2;
        if (Math.abs(pt.x - f.cx) <= hw && Math.abs(pt.y - f.cy) <= hh) {
          return f;
        }
      }
      return null;
    }

    function snapOpeningToWall(pt, toolKind) {
      if (!trState.rooms.length) {
        if (trStatus) trStatus.textContent = "Trace at least one room first (Step 2) before placing doors or windows.";
        return;
      }
      var best = null;
      trState.rooms.forEach(function (rm) {
        var edges = [
          { wall: "north", dist: Math.abs(pt.y - rm.y0), t: clamp((pt.x - rm.x0) / Math.max(1, rm.x1 - rm.x0), 0.12, 0.88), inside: pt.x >= rm.x0 - 40 && pt.x <= rm.x1 + 40 },
          { wall: "south", dist: Math.abs(pt.y - rm.y1), t: clamp((pt.x - rm.x0) / Math.max(1, rm.x1 - rm.x0), 0.12, 0.88), inside: pt.x >= rm.x0 - 40 && pt.x <= rm.x1 + 40 },
          { wall: "west", dist: Math.abs(pt.x - rm.x0), t: clamp((rm.y1 - pt.y) / Math.max(1, rm.y1 - rm.y0), 0.12, 0.88), inside: pt.y >= rm.y0 - 40 && pt.y <= rm.y1 + 40 },
          { wall: "east", dist: Math.abs(pt.x - rm.x1), t: clamp((rm.y1 - pt.y) / Math.max(1, rm.y1 - rm.y0), 0.12, 0.88), inside: pt.y >= rm.y0 - 40 && pt.y <= rm.y1 + 40 }
        ];
        edges.forEach(function (e) {
          if (e.inside && (!best || e.dist < best.dist)) {
            best = { roomId: rm.id, wall: e.wall, t: e.t, dist: e.dist };
          }
        });
      });
      if (!best) return;
      var id = "op_" + (trState.nextSeq += 1);
      var entry = {
        id: id,
        roomId: best.roomId,
        wall: best.wall,
        t: best.t,
        kind: toolKind === "window" ? "window" : "door",
        doorType: toolKind === "door_sliding" ? "sliding" : (toolKind === "window" ? "none" : "hinged"),
        widthMm: toolKind === "door_sliding" ? 1800 : (toolKind === "window" ? 1500 : 838)
      };
      trState.openings.push(entry);
      trState.selectedKind = "opening";
      trState.selectedId = id;
      if (trStatus) trStatus.textContent = "Added " + (entry.kind === "window" ? "window" : entry.doorType + " door") + " on " + best.wall + " wall.";
      updateTracerExports();
      drawTracer();
    }

    trCanvas.addEventListener("pointerdown", function (evt) {
      var pt = tracerImgPoint(evt);
      if (trState.tool === "calibrate") {
        if (!trState.calA || trState.calB) {
          trState.calA = { x: pt.x, y: pt.y };
          trState.calB = null;
          if (trStatus) trStatus.textContent = "Now click the opposite end of that wall to lock the mm/px scale.";
        } else {
          trState.calB = { x: pt.x, y: pt.y };
          recomputeScale();
          if (trStatus) trStatus.textContent = "Scale calibrated! Click Step 2 (Trace Room) to drag your room boundary.";
        }
        updateTracerExports();
        drawTracer();
        return;
      }

      if (trState.tool === "room") {
        trState.dragMode = "room";
        trState.dragStartImg = pt;
        trState.dragCurrImg = pt;
        if (trCanvas.setPointerCapture) trCanvas.setPointerCapture(evt.pointerId);
        drawTracer();
        return;
      }

      if (trState.tool === "door_hinged" || trState.tool === "door_sliding" || trState.tool === "window") {
        snapOpeningToWall(pt, trState.tool);
        return;
      }

      /* Select / move furniture */
      var hitF = hitFurniture(pt);
      if (hitF) {
        trState.selectedKind = "furniture";
        trState.selectedId = hitF.id;
        trState.dragMode = "furniture";
        trState.dragOffset = { x: pt.x - hitF.cx, y: pt.y - hitF.cy };
        if (trCanvas.setPointerCapture) trCanvas.setPointerCapture(evt.pointerId);
        drawTracer();
      }
    });

    trCanvas.addEventListener("pointermove", function (evt) {
      if (!trState.dragMode) return;
      var pt = tracerImgPoint(evt);
      if (trState.dragMode === "room") {
        trState.dragCurrImg = pt;
        drawTracer();
      } else if (trState.dragMode === "furniture") {
        var f = trState.furniture.find(function (item) { return item.id === trState.selectedId; });
        if (!f) return;
        f.cx = clamp(pt.x - trState.dragOffset.x, 10, trState.imgW - 10);
        f.cy = clamp(pt.y - trState.dragOffset.y, 10, trState.imgH - 10);
        updateTracerExports();
        drawTracer();
      }
    });

    function finishTracerDrag() {
      if (trState.dragMode === "room" && trState.dragStartImg && trState.dragCurrImg) {
        var x0 = Math.min(trState.dragStartImg.x, trState.dragCurrImg.x);
        var y0 = Math.min(trState.dragStartImg.y, trState.dragCurrImg.y);
        var x1 = Math.max(trState.dragStartImg.x, trState.dragCurrImg.x);
        var y1 = Math.max(trState.dragStartImg.y, trState.dragCurrImg.y);
        if (x1 - x0 > 24 && y1 - y0 > 24) {
          var id = "room_" + (trState.nextSeq += 1);
          var rLabel = (trRoomName && trRoomName.value.trim()) || ("Room " + (trState.rooms.length + 1));
          trState.rooms.push({ id: id, name: rLabel, x0: x0, y0: y0, x1: x1, y1: y1 });
          trState.selectedKind = "room";
          trState.selectedId = id;
          if (trStatus) trStatus.textContent = "Traced " + rLabel + ". Add doors, windows or drop furniture from the right panel.";
          updateTracerExports();
        }
      }
      trState.dragMode = null;
      trState.dragStartImg = null;
      trState.dragCurrImg = null;
      drawTracer();
    }
    trCanvas.addEventListener("pointerup", finishTracerDrag);
    trCanvas.addEventListener("pointercancel", finishTracerDrag);

    trToolBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        setTracerTool(btn.getAttribute("data-tr-tool"));
      });
    });

    tracerApp.querySelectorAll("[data-tr-add-furn]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var key = btn.getAttribute("data-tr-add-furn");
        var tpl = FURN_CATALOG[key];
        if (!tpl) return;
        var targetRoom = trState.rooms[trState.rooms.length - 1];
        var cx = targetRoom ? (targetRoom.x0 + targetRoom.x1) / 2 : trState.imgW / 2;
        var cy = targetRoom ? (targetRoom.y0 + targetRoom.y1) / 2 : trState.imgH / 2;
        var fid = "f_" + (trState.nextSeq += 1);
        trState.furniture.push({
          id: fid,
          asset: tpl.asset,
          name: tpl.name,
          sku: tpl.sku,
          cx: cx,
          cy: cy,
          wMm: tpl.size[0],
          dMm: tpl.size[1],
          hMm: tpl.size[2],
          yawDeg: 0,
          price: tpl.price,
          fill: tpl.fill
        });
        trState.selectedKind = "furniture";
        trState.selectedId = fid;
        setTracerTool("select");
        if (trStatus) trStatus.textContent = "Dropped " + tpl.name + " (" + tpl.size[0] + " x " + tpl.size[1] + " mm). Drag to align or click Rotate 90 deg.";
        updateTracerExports();
        drawTracer();
      });
    });

    if (trRotateBtn) {
      trRotateBtn.addEventListener("click", function () {
        if (trState.selectedKind !== "furniture") return;
        var f = trState.furniture.find(function (item) { return item.id === trState.selectedId; });
        if (!f) return;
        f.yawDeg = (f.yawDeg + 90) % 360;
        updateTracerExports();
        drawTracer();
      });
    }

    if (trDeleteBtn) {
      trDeleteBtn.addEventListener("click", function () {
        if (trState.selectedKind === "furniture") {
          trState.furniture = trState.furniture.filter(function (f) { return f.id !== trState.selectedId; });
        } else if (trState.selectedKind === "room") {
          trState.openings = trState.openings.filter(function (o) { return o.roomId !== trState.selectedId; });
          trState.rooms = trState.rooms.filter(function (r) { return r.id !== trState.selectedId; });
        } else if (trState.selectedKind === "opening") {
          trState.openings = trState.openings.filter(function (o) { return o.id !== trState.selectedId; });
        }
        trState.selectedKind = null;
        trState.selectedId = null;
        updateTracerExports();
        drawTracer();
      });
    }

    if (trLoadSample) trLoadSample.addEventListener("click", loadSamplePlan);
    if (trClearAll) {
      trClearAll.addEventListener("click", function () {
        trState.image = null;
        trState.calA = null;
        trState.calB = null;
        trState.calibrated = false;
        trState.rooms = [];
        trState.openings = [];
        trState.furniture = [];
        trState.selectedKind = null;
        trState.selectedId = null;
        recomputeScale();
        setTracerTool("calibrate");
        updateTracerExports();
        drawTracer();
      });
    }

    if (trFileInput) {
      trFileInput.addEventListener("change", function () {
        if (trFileInput.files && trFileInput.files[0]) loadUploadedFile(trFileInput.files[0]);
      });
    }

    if (trDropzone) {
      ["dragenter", "dragover"].forEach(function (evName) {
        trDropzone.addEventListener(evName, function (ev) {
          ev.preventDefault();
          trDropzone.classList.add("is-dragover");
        });
      });
      ["dragleave", "drop"].forEach(function (evName) {
        trDropzone.addEventListener(evName, function (ev) {
          ev.preventDefault();
          trDropzone.classList.remove("is-dragover");
        });
      });
      trDropzone.addEventListener("drop", function (ev) {
        if (ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files[0]) {
          loadUploadedFile(ev.dataTransfer.files[0]);
        }
      });
    }

    [trCalLen, trCalUnit].forEach(function (el) {
      if (!el) return;
      el.addEventListener("input", function () {
        recomputeScale();
        updateTracerExports();
        drawTracer();
      });
      el.addEventListener("change", function () {
        recomputeScale();
        updateTracerExports();
        drawTracer();
      });
    });

    if (trOpacity) {
      trOpacity.addEventListener("input", function () {
        trState.opacity = Number(trOpacity.value) / 100;
        if (trOpacityOut) trOpacityOut.textContent = trOpacity.value + "%";
        drawTracer();
      });
    }

    [trHouseName, trRoomName, trExportUnits, trCeilingMm].forEach(function (el) {
      if (!el) return;
      el.addEventListener("input", function () { updateTracerExports(); drawTracer(); });
      el.addEventListener("change", function () { updateTracerExports(); drawTracer(); });
    });

    if (trDownloadBtn) {
      trDownloadBtn.addEventListener("click", function () {
        var spec = buildTracedHouseSpec();
        var blob = new Blob([JSON.stringify(spec, null, 2) + "\n"], { type: "application/json" });
        var url = URL.createObjectURL(blob);
        var a = document.createElement("a");
        a.href = url;
        a.download = slugify(spec.house_name, "house") + "_spec.json";
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        window.setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
      });
    }

    onTracerShow = drawTracer;
    window.addEventListener("resize", drawTracer);
    updateTracerExports();
    drawTracer();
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
        'Start a house project called "' + house + '" using Room by Room (' + market + " market, " + units + " dimensions).",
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

  /* =========================================================================
   * TOOL 3: TRIAL STEEL BEAM DEFLECTION ESTIMATOR (5wL^4 / 384EI)
   * ========================================================================= */
  var beamCalc = document.getElementById("beam-calculator");
  if (beamCalc) {
    /* Standard UK UB (BS EN 10365) & US AISC W-shape properties
     * Ix in mm^4, Wel in mm^3, depth in mm, E in MPa (N/mm^2), fy in MPa.
     */
    var SECTIONS = {
      ub_152_89_16: { label: "152 x 89 x 16 UB", family: "UK", h: 152.4, ix: 834e4, wel: 109e3, E: 210000, fy: 275 },
      ub_178_102_19: { label: "178 x 102 x 19 UB", family: "UK", h: 177.8, ix: 1356e4, wel: 153e3, E: 210000, fy: 275 },
      ub_203_102_23: { label: "203 x 102 x 23 UB", family: "UK", h: 203.2, ix: 2105e4, wel: 207e3, E: 210000, fy: 275 },
      ub_203_133_25: { label: "203 x 133 x 25 UB", family: "UK", h: 203.2, ix: 2340e4, wel: 230e3, E: 210000, fy: 275 },
      ub_203_133_30: { label: "203 x 133 x 30 UB", family: "UK", h: 206.8, ix: 2896e4, wel: 280e3, E: 210000, fy: 275 },
      ub_254_102_28: { label: "254 x 102 x 28 UB", family: "UK", h: 260.4, ix: 4005e4, wel: 308e3, E: 210000, fy: 275 },
      ub_254_146_31: { label: "254 x 146 x 31 UB", family: "UK", h: 251.4, ix: 4413e4, wel: 351e3, E: 210000, fy: 275 },
      ub_254_146_37: { label: "254 x 146 x 37 UB", family: "UK", h: 256.0, ix: 5537e4, wel: 433e3, E: 210000, fy: 275 },
      ub_305_165_40: { label: "305 x 165 x 40 UB", family: "UK", h: 303.4, ix: 8503e4, wel: 560e3, E: 210000, fy: 275 },
      w6x15: { label: "W6x15 (AISC)", family: "US", h: 152.1, ix: 29.1 * 416231.4256, wel: 9.72 * 16387.064, E: 200000, fy: 345 },
      w8x18: { label: "W8x18 (AISC)", family: "US", h: 206.8, ix: 61.9 * 416231.4256, wel: 15.2 * 16387.064, E: 200000, fy: 345 },
      w8x24: { label: "W8x24 (AISC)", family: "US", h: 201.4, ix: 82.7 * 416231.4256, wel: 20.9 * 16387.064, E: 200000, fy: 345 },
      w10x22: { label: "W10x22 (AISC)", family: "US", h: 259.1, ix: 118.0 * 416231.4256, wel: 23.2 * 16387.064, E: 200000, fy: 345 },
      w10x30: { label: "W10x30 (AISC)", family: "US", h: 266.7, ix: 170.0 * 416231.4256, wel: 32.4 * 16387.064, E: 200000, fy: 345 },
      w12x26: { label: "W12x26 (AISC)", family: "US", h: 309.9, ix: 204.0 * 416231.4256, wel: 33.4 * 16387.064, E: 200000, fy: 345 }
    };

    var bmUnits = document.getElementById("bm-units");
    var bmLimit = document.getElementById("bm-limit");
    var bmSection = document.getElementById("bm-section");
    var bmSpan = document.getElementById("bm-span");
    var bmLoad = document.getElementById("bm-load");
    var bmSpanOut = document.getElementById("bm-span-out");
    var bmLoadOut = document.getElementById("bm-load-out");
    var bmDeflOut = document.getElementById("bm-out-defl");
    var bmRatioOut = document.getElementById("bm-out-ratio");
    var bmStressOut = document.getElementById("bm-out-stress");
    var bmReactOut = document.getElementById("bm-out-reaction");
    var bmDownstandOut = document.getElementById("bm-out-downstand");
    var bmVerdictDefl = document.getElementById("bm-verdict-defl");
    var bmVerdictStress = document.getElementById("bm-verdict-stress");
    var bmBriefOut = document.getElementById("bm-brief-out");
    var bmSvgHost = document.getElementById("bm-svg-host");

    var PLF_PER_KNM = 68.521766;
    var KIP_PER_KN = 0.2248089;
    var KSI_PER_MPA = 0.1450377;

    function updateBeam(switchDefaultSection) {
      var unit = bmUnits ? bmUnits.value : "metric";
      var isImp = unit === "imperial";
      if (switchDefaultSection && bmSection) {
        var cur = SECTIONS[bmSection.value];
        if (isImp && cur && cur.family === "UK") bmSection.value = "w8x18";
        if (!isImp && cur && cur.family === "US") bmSection.value = "ub_203_133_25";
      }

      var sec = SECTIONS[bmSection.value] || SECTIONS.ub_203_133_25;
      var L = Number(bmSpan.value) || 2830;      /* mm */
      var w = Number(bmLoad.value) || 13.5;      /* kN/m === N/mm */
      var limitDenom = Number(bmLimit.value) || 360;

      /* Exact Euler-Bernoulli simply-supported UDL formulae */
      var deflMm = (5 * w * Math.pow(L, 4)) / (384 * sec.E * sec.ix);
      var maxMomentNmm = (w * L * L) / 8;
      var stressMpa = maxMomentNmm / sec.wel;
      var reactionKn = (w * (L / 1000)) / 2;
      var ratio = deflMm > 1e-6 ? L / deflMm : 99999;
      var limitMm = L / limitDenom;
      var downstandMm = Math.round(sec.h + 30); /* +30 mm fire-line plasterboard & skim */

      var deflOk = deflMm <= limitMm;
      var utilPct = (stressMpa / sec.fy) * 100;

      if (bmSpanOut) {
        bmSpanOut.textContent = isImp ? (L / MM_PER_FOOT).toFixed(2) + " ft (" + fmtLen(L, "imperial") + ")" : (L / 1000).toFixed(2) + " m";
      }
      if (bmLoadOut) {
        bmLoadOut.textContent = isImp ? Math.round(w * PLF_PER_KNM).toLocaleString("en-GB") + " plf" : w.toFixed(1) + " kN/m";
      }
      if (bmDeflOut) {
        bmDeflOut.textContent = isImp ? (deflMm / MM_PER_INCH).toFixed(3) + " in" : deflMm.toFixed(2) + " mm";
      }
      if (bmRatioOut) {
        bmRatioOut.textContent = "L / " + Math.round(ratio).toLocaleString("en-GB");
      }
      if (bmStressOut) {
        bmStressOut.textContent = isImp ? (stressMpa * KSI_PER_MPA).toFixed(1) + " ksi" : stressMpa.toFixed(1) + " MPa";
      }
      if (bmReactOut) {
        bmReactOut.textContent = isImp ? (reactionKn * KIP_PER_KN).toFixed(2) + " kips" : reactionKn.toFixed(1) + " kN";
      }
      if (bmDownstandOut) {
        bmDownstandOut.textContent = isImp
          ? (downstandMm / MM_PER_INCH).toFixed(1) + " in (incl. 1.2 in fire board)"
          : downstandMm + " mm (incl. 30 mm fire board)";
      }

      if (bmVerdictDefl) {
        var limTxt = isImp ? (limitMm / MM_PER_INCH).toFixed(3) + " in" : limitMm.toFixed(2) + " mm";
        if (deflOk) {
          bmVerdictDefl.innerHTML = '<span class="pill pill-pass">PASS · within L/' + limitDenom + " (" + limTxt + ")</span>";
        } else {
          bmVerdictDefl.innerHTML = '<span class="pill pill-fail">EXCEEDS L/' + limitDenom + " (" + limTxt + ")</span>";
        }
      }
      if (bmVerdictStress) {
        if (utilPct <= 55) {
          bmVerdictStress.innerHTML = '<span class="pill pill-pass">' + Math.round(utilPct) + "% of nominal yield (" + sec.fy + " MPa)</span>";
        } else if (utilPct <= 75) {
          bmVerdictStress.innerHTML = '<span class="pill pill-warn">' + Math.round(utilPct) + "% of yield · check buckling</span>";
        } else {
          bmVerdictStress.innerHTML = '<span class="pill pill-fail">' + Math.round(utilPct) + "% of yield · upsize trial section</span>";
        }
      }

      /* Render crisp deflected beam SVG diagram */
      if (bmSvgHost) {
        var sagPx = clamp((deflMm / Math.max(limitMm, 1)) * 28, 6, 48);
        var curveCol = deflOk ? "#1c6b4b" : "#9e2f24";
        var spanLbl = isImp ? (L / MM_PER_FOOT).toFixed(2) + " ft effective span" : (L / 1000).toFixed(2) + " m effective span";
        var loadLbl = isImp ? Math.round(w * PLF_PER_KNM).toLocaleString("en-GB") + " plf UDL" : w.toFixed(1) + " kN/m UDL";
        var deflLbl = (isImp ? (deflMm / MM_PER_INCH).toFixed(3) + " in" : deflMm.toFixed(2) + " mm") + " (L/" + Math.round(ratio) + ")";
        var arrows = "";
        for (var ax = 95; ax <= 545; ax += 45) {
          arrows += '<line x1="' + ax + '" y1="36" x2="' + ax + '" y2="68" stroke="#a65a2d" stroke-width="1.6"/>' +
            '<polygon points="' + (ax - 3.5) + ',64 ' + (ax + 3.5) + ',64 ' + ax + ',72" fill="#a65a2d"/>';
        }
        bmSvgHost.innerHTML =
          '<svg class="beam-svg" viewBox="0 0 640 210" role="img" aria-label="Trial simply supported steel beam deflection diagram">' +
          '<rect x="0" y="0" width="640" height="210" fill="#fbfaf5"/>' +
          '<text x="320" y="24" text-anchor="middle" fill="#a65a2d" font-size="12" font-weight="700" font-family="JetBrains Mono, monospace">Assumed UDL: ' + loadLbl + "</text>" +
          arrows +
          /* Masonry piers & padstones */
          '<rect x="38" y="96" width="54" height="96" fill="#d4d9cb" stroke="#163c32" stroke-width="1.5"/>' +
          '<rect x="548" y="96" width="54" height="96" fill="#d4d9cb" stroke="#163c32" stroke-width="1.5"/>' +
          '<rect x="44" y="96" width="44" height="14" fill="#8fa396" stroke="#163c32" stroke-width="1.2"/>' +
          '<rect x="552" y="96" width="44" height="14" fill="#8fa396" stroke="#163c32" stroke-width="1.2"/>' +
          '<text x="65" y="150" text-anchor="middle" fill="#163c32" font-size="10" font-weight="700">Pier</text>' +
          '<text x="575" y="150" text-anchor="middle" fill="#163c32" font-size="10" font-weight="700">Pier</text>' +
          /* Undeflected trial steel section */
          '<rect x="64" y="76" width="512" height="20" fill="#163c32" fill-opacity="0.16" stroke="#163c32" stroke-width="1.8"/>' +
          '<text x="320" y="90" text-anchor="middle" fill="#163c32" font-size="11" font-weight="700" font-family="JetBrains Mono, monospace">' + sec.label + "</text>" +
          /* Exaggerated deflected neutral axis curve */
          '<path d="M 80 96 Q 320 ' + (96 + sagPx * 2).toFixed(1) + ' 560 96" fill="none" stroke="' + curveCol + '" stroke-width="3" stroke-dasharray="7 4"/>' +
          /* Mid-span deflection arrow */
          '<line x1="320" y1="96" x2="320" y2="' + (96 + sagPx).toFixed(1) + '" stroke="' + curveCol + '" stroke-width="2"/>' +
          '<circle cx="320" cy="' + (96 + sagPx).toFixed(1) + '" r="4" fill="' + curveCol + '"/>' +
          '<text x="320" y="' + (116 + sagPx).toFixed(1) + '" text-anchor="middle" fill="' + curveCol + '" font-size="12" font-weight="700" font-family="JetBrains Mono, monospace">Mid-span sag: ' + deflLbl + "</text>" +
          /* Effective span baseline */
          '<line x1="80" y1="184" x2="560" y2="184" stroke="#4a5d54" stroke-width="1.4"/>' +
          '<line x1="80" y1="176" x2="80" y2="192" stroke="#4a5d54" stroke-width="1.4"/>' +
          '<line x1="560" y1="176" x2="560" y2="192" stroke="#4a5d54" stroke-width="1.4"/>' +
          '<text x="320" y="199" text-anchor="middle" fill="#4a5d54" font-size="11.5" font-weight="600" font-family="JetBrains Mono, monospace">' + spanLbl + "</text>" +
          "</svg>";
      }

      if (bmBriefOut) {
        bmBriefOut.textContent = [
          "TRIAL STRUCTURAL FEASIBILITY NOTE (FOR STRUCTURAL ENGINEER REVIEW ONLY)",
          "Trial section: " + sec.label + " (E = " + (sec.E / 1000) + " GPa, Ix = " + (sec.ix / 1e4).toFixed(0) + " cm4)",
          "Effective span L: " + (L / 1000).toFixed(2) + " m (" + (L / MM_PER_FOOT).toFixed(2) + " ft) | Assumed UDL w: " + w.toFixed(1) + " kN/m (" + Math.round(w * PLF_PER_KNM) + " plf)",
          "Euler-Bernoulli mid-span deflection (5wL^4 / 384EI): " + deflMm.toFixed(2) + " mm (" + (deflMm / MM_PER_INCH).toFixed(3) + " in) = L/" + Math.round(ratio) + " vs L/" + limitDenom + " target",
          "Mid-span bending stress: " + stressMpa.toFixed(1) + " MPa (" + (stressMpa * KSI_PER_MPA).toFixed(1) + " ksi) | End reaction: " + reactionKn.toFixed(1) + " kN (" + (reactionKn * KIP_PER_KN).toFixed(2) + " kips) per pier",
          "Estimated fire-boarded downstand depth: " + downstandMm + " mm (" + (downstandMm / MM_PER_INCH).toFixed(1) + " in). Next step: cross-check in PyNite + CalculiX and commission a chartered structural engineer (MIStructE / PE)."
        ].join("\n");
      }
    }

    if (bmUnits) bmUnits.addEventListener("change", function () { updateBeam(true); });
    [bmLimit, bmSection, bmSpan, bmLoad].forEach(function (el) {
      if (!el) return;
      el.addEventListener("input", function () { updateBeam(false); });
      el.addEventListener("change", function () { updateBeam(false); });
    });
    updateBeam(false);
  }

  /* =========================================================================
   * TOOL 4: MULTI-MARKET RENOVATION BUDGET & TRADE ALLOWANCE CALCULATOR
   * Mirrors room_by_room/pricing.py (benchmark date 2026-12) exactly.
   * ========================================================================= */
  var budgetCalc = document.getElementById("budget-calculator");
  if (budgetCalc) {
    var PRICING_DATE = "2026-12";
    var BUDGET_MARKETS = {
      UK: {
        label: "United Kingdom",
        currency: "GBP",
        symbol: "£",
        costIndex: 1.00,
        taxPct: 20.0,
        taxName: "VAT",
        taxBasis: "all",
        materialsShare: 1.0,
        notes: "UK regional baseline (South East / national blended domestic renovation index, 20% standard VAT)."
      },
      US: {
        label: "United States",
        currency: "USD",
        symbol: "$",
        costIndex: 1.45,
        taxPct: 8.0,
        taxName: "Sales tax (materials)",
        taxBasis: "materials",
        materialsShare: 0.45,
        notes: "US metro blended renovation allowance (default 8% sales tax applied to estimated 45% materials share)."
      },
      EU: {
        label: "Europe",
        currency: "EUR",
        symbol: "€",
        costIndex: 1.18,
        taxPct: 20.0,
        taxName: "VAT",
        taxBasis: "all",
        materialsShare: 1.0,
        notes: "Eurozone urban residential allowance (default 20% standard VAT; adjust for local reduced renovation VAT rates)."
      },
      CA: {
        label: "Canada",
        currency: "CAD",
        symbol: "CA$",
        costIndex: 1.85,
        taxPct: 13.0,
        taxName: "HST / GST+PST",
        taxBasis: "all",
        materialsShare: 1.0,
        notes: "Canadian metropolitan domestic renovation allowance (default 13% HST; adjust by province)."
      },
      AU: {
        label: "Australia",
        currency: "AUD",
        symbol: "A$",
        costIndex: 2.05,
        taxPct: 10.0,
        taxName: "GST",
        taxBasis: "all",
        materialsShare: 1.0,
        notes: "Australian capital-city domestic renovation allowance (10% GST)."
      }
    };

    var BUDGET_TIERS = {
      economy: {
        label: "Economy",
        mult: 0.72,
        desc: "Trade-counter cabinetry, standard ceramics, practical off-the-shelf fittings."
      },
      mid_range: {
        label: "Mid-Range",
        mult: 1.00,
        desc: "Architect-specified cabinetry, branded appliances, durable stone/timber finishes."
      },
      bespoke: {
        label: "Bespoke",
        mult: 1.55,
        desc: "Custom joinery, natural stone, premium architectural lighting and ironmongery."
      }
    };

    var FLOORING_RATES = {
      engineered_oak: { label: "Engineered oak", base: 450, perM2: 145 },
      porcelain_tile: { label: "Porcelain tile", base: 500, perM2: 135 },
      lvt: { label: "Luxury vinyl tile (LVT)", base: 400, perM2: 92 },
      carpet: { label: "Wool-blend carpet", base: 250, perM2: 65 }
    };

    function fmtMoney(amount, mkt) {
      var val = Math.round(amount);
      var sign = val < 0 ? "-" : "";
      return sign + mkt.symbol + Math.abs(val).toLocaleString("en-GB");
    }

    function escBudgetHtml(text) {
      return String(text || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    var bgMarket = document.getElementById("bg-market");
    var bgTier = document.getElementById("bg-tier");
    var bgContingency = document.getElementById("bg-contingency");
    var bgIncludeFees = document.getElementById("bg-include-fees");
    var bgMarketNote = document.getElementById("bg-market-note");

    var bgPkgKitchen = document.getElementById("bg-pkg-kitchen");
    var bgKitchenM2 = document.getElementById("bg-kitchen-m2");
    var bgKitchenM2Out = document.getElementById("bg-kitchen-m2-out");
    var bgKitchenIsland = document.getElementById("bg-kitchen-island");
    var bgKitchenApps = document.getElementById("bg-kitchen-appliances");

    var bgPkgBathroom = document.getElementById("bg-pkg-bathroom");
    var bgBathroomM2 = document.getElementById("bg-bathroom-m2");
    var bgBathroomM2Out = document.getElementById("bg-bathroom-m2-out");
    var bgBathroomAcc = document.getElementById("bg-bathroom-accessible");

    var bgPkgStructural = document.getElementById("bg-pkg-structural");
    var bgStructuralSpan = document.getElementById("bg-structural-span");
    var bgStructuralSpanOut = document.getElementById("bg-structural-span-out");
    var bgStructuralLb = document.getElementById("bg-structural-lb");

    var bgPkgConservatory = document.getElementById("bg-pkg-conservatory");
    var bgConservatoryM2 = document.getElementById("bg-conservatory-m2");
    var bgConservatoryM2Out = document.getElementById("bg-conservatory-m2-out");
    var bgConsRoof = document.getElementById("bg-cons-roof");
    var bgConsGlazing = document.getElementById("bg-cons-glazing");
    var bgConsScreens = document.getElementById("bg-cons-screens");

    var bgPkgRewire = document.getElementById("bg-pkg-rewire");
    var bgRewireM2 = document.getElementById("bg-rewire-m2");
    var bgRewireM2Out = document.getElementById("bg-rewire-m2-out");

    var bgPkgPlaster = document.getElementById("bg-pkg-plaster");
    var bgPlasterM2 = document.getElementById("bg-plaster-m2");
    var bgPlasterM2Out = document.getElementById("bg-plaster-m2-out");

    var bgPkgFlooring = document.getElementById("bg-pkg-flooring");
    var bgFlooringM2 = document.getElementById("bg-flooring-m2");
    var bgFlooringM2Out = document.getElementById("bg-flooring-m2-out");
    var bgFlooringMat = document.getElementById("bg-flooring-mat");

    var bgOutLow = document.getElementById("bg-out-low");
    var bgOutMid = document.getElementById("bg-out-mid");
    var bgOutHigh = document.getElementById("bg-out-high");
    var bgOutTaxNote = document.getElementById("bg-out-tax-note");
    var bgStackBar = document.getElementById("bg-stack-bar");
    var bgStackLegend = document.getElementById("bg-stack-legend");
    var bgTableBody = document.getElementById("bg-table-body");
    var bgBriefOut = document.getElementById("bg-brief-out");

    function setPkgDimmed(key, enabled) {
      var box = budgetCalc.querySelector('[data-pkg-box="' + key + '"]');
      if (box) box.classList.toggle("is-disabled", !enabled);
    }

    function updateBudget() {
      var mktKey = (bgMarket && bgMarket.value) || "UK";
      var mkt = BUDGET_MARKETS[mktKey] || BUDGET_MARKETS.UK;
      var tierKey = (bgTier && bgTier.value) || "mid_range";
      var tier = BUDGET_TIERS[tierKey] || BUDGET_TIERS.mid_range;
      var contPct = Number((bgContingency && bgContingency.value) || 15);
      var includeFees = bgIncludeFees ? bgIncludeFees.checked : true;

      if (bgMarketNote) bgMarketNote.textContent = mkt.notes + " Tier: " + tier.desc;

      var scale = mkt.costIndex * tier.mult;
      var packages = [];
      var scopePackagesObj = {};
      var needsSE = false;

      var kOn = bgPkgKitchen ? bgPkgKitchen.checked : false;
      var kArea = Number((bgKitchenM2 && bgKitchenM2.value) || 16);
      var kIsland = bgKitchenIsland ? bgKitchenIsland.checked : false;
      var kApps = bgKitchenApps ? bgKitchenApps.checked : false;
      if (bgKitchenM2Out) bgKitchenM2Out.textContent = kArea + " m\u00b2";
      setPkgDimmed("kitchen", kOn);
      if (kOn) {
        var kMidGbp = 11500 + 650 * kArea + (kIsland ? 4200 : 0) + (kApps ? 4500 : 0);
        var kMid = kMidGbp * scale;
        var kParts = [kArea.toFixed(0) + " m\u00b2"];
        if (kIsland) kParts.push("island");
        if (kApps) kParts.push("appliances");
        packages.push({
          label: "Kitchen refit",
          summary: kParts.join(", "),
          low: kMid * 0.85,
          mid: kMid,
          high: kMid * 1.20
        });
        scopePackagesObj.kitchen_refit = {
          area_m2: kArea,
          include_island: kIsland,
          include_appliances: kApps
        };
      }

      var bOn = bgPkgBathroom ? bgPkgBathroom.checked : false;
      var bArea = Number((bgBathroomM2 && bgBathroomM2.value) || 6);
      var bAcc = bgBathroomAcc ? bgBathroomAcc.checked : false;
      if (bgBathroomM2Out) bgBathroomM2Out.textContent = bArea + " m\u00b2";
      setPkgDimmed("bathroom", bOn);
      if (bOn) {
        var bMidGbp = 6500 + 750 * bArea + (bAcc ? 3800 : 0);
        var bMid = bMidGbp * scale;
        packages.push({
          label: bAcc ? "Accessible wetroom refit" : "Bathroom refit",
          summary: bArea.toFixed(0) + " m\u00b2, " + (bAcc ? "accessible wetroom" : "standard bathroom"),
          low: bMid * 0.85,
          mid: bMid,
          high: bMid * 1.20
        });
        scopePackagesObj.bathroom_refit = {
          area_m2: bArea,
          accessible_wetroom: bAcc
        };
      }

      var sOn = bgPkgStructural ? bgPkgStructural.checked : false;
      var sSpan = Number((bgStructuralSpan && bgStructuralSpan.value) || 2.8);
      var sLb = bgStructuralLb ? bgStructuralLb.checked : true;
      if (bgStructuralSpanOut) bgStructuralSpanOut.textContent = sSpan.toFixed(1) + " m span";
      setPkgDimmed("structural", sOn);
      if (sOn) {
        var sMidGbp;
        var sLoFrac = 0.85;
        var sHiFrac = 1.20;
        if (sLb) {
          needsSE = true;
          var extra = 220 * Math.pow(Math.max(0, sSpan - 2.5), 2);
          sMidGbp = 2800 + 1350 * sSpan + extra;
          sLoFrac = 0.80;
          sHiFrac = 1.30;
        } else {
          sMidGbp = 950 + 350 * sSpan;
        }
        var sMid = sMidGbp * scale;
        packages.push({
          label: "Structural wall opening",
          summary: sSpan.toFixed(1) + " m span, " + (sLb ? "load-bearing" : "non-load-bearing"),
          low: sMid * sLoFrac,
          mid: sMid,
          high: sMid * sHiFrac
        });
        scopePackagesObj.structural_opening = {
          span_m: Number(sSpan.toFixed(1)),
          load_bearing: sLb
        };
      }

      var cOn = bgPkgConservatory ? bgPkgConservatory.checked : false;
      var cArea = Number((bgConservatoryM2 && bgConservatoryM2.value) || 14);
      var cRoof = bgConsRoof ? bgConsRoof.checked : true;
      var cGlaz = bgConsGlazing ? bgConsGlazing.checked : true;
      var cScr = bgConsScreens ? bgConsScreens.checked : false;
      if (bgConservatoryM2Out) bgConservatoryM2Out.textContent = cArea + " m\u00b2";
      setPkgDimmed("conservatory", cOn);
      if (cOn) {
        var cMidGbp = 1200;
        var cOpts = [];
        if (cRoof) {
          needsSE = true;
          cMidGbp += 2400 + 520 * cArea;
          cOpts.push("insulated roof");
        }
        if (cGlaz) {
          cMidGbp += 1500 + 340 * cArea;
          cOpts.push("low-g glazing");
        }
        if (cScr) {
          cMidGbp += 1400 + 160 * cArea;
          cOpts.push("external screens");
        }
        var cMid = cMidGbp * scale;
        packages.push({
          label: "Conservatory thermal upgrade",
          summary: cArea.toFixed(0) + " m\u00b2" + (cOpts.length ? " (" + cOpts.join(", ") + ")" : " (base seal)"),
          low: cMid * 0.85,
          mid: cMid,
          high: cMid * 1.20
        });
        scopePackagesObj.conservatory_upgrade = {
          area_m2: cArea,
          insulated_roof: cRoof,
          low_g_glazing: cGlaz,
          external_screens: cScr
        };
      }

      var rOn = bgPkgRewire ? bgPkgRewire.checked : false;
      var rArea = Number((bgRewireM2 && bgRewireM2.value) || 45);
      if (bgRewireM2Out) bgRewireM2Out.textContent = rArea + " m\u00b2";
      setPkgDimmed("rewire", rOn);
      if (rOn) {
        var rMid = (1200 + 95 * rArea) * scale;
        packages.push({
          label: "Rewire and architectural lighting",
          summary: rArea.toFixed(0) + " m\u00b2",
          low: rMid * 0.85,
          mid: rMid,
          high: rMid * 1.20
        });
        scopePackagesObj.rewire_and_lighting = { area_m2: rArea };
      }

      var pOn = bgPkgPlaster ? bgPkgPlaster.checked : false;
      var pArea = Number((bgPlasterM2 && bgPlasterM2.value) || 45);
      if (bgPlasterM2Out) bgPlasterM2Out.textContent = pArea + " m\u00b2";
      setPkgDimmed("plaster", pOn);
      if (pOn) {
        var pMid = (650 + 62 * pArea) * scale;
        packages.push({
          label: "Plastering and decoration",
          summary: pArea.toFixed(0) + " m\u00b2",
          low: pMid * 0.85,
          mid: pMid,
          high: pMid * 1.20
        });
        scopePackagesObj.plaster_and_decorate = { area_m2: pArea };
      }

      var fOn = bgPkgFlooring ? bgPkgFlooring.checked : false;
      var fArea = Number((bgFlooringM2 && bgFlooringM2.value) || 32);
      var fMatKey = (bgFlooringMat && bgFlooringMat.value) || "engineered_oak";
      var fMat = FLOORING_RATES[fMatKey] || FLOORING_RATES.engineered_oak;
      if (bgFlooringM2Out) bgFlooringM2Out.textContent = fArea + " m\u00b2";
      setPkgDimmed("flooring", fOn);
      if (fOn) {
        var fMid = (fMat.base + fMat.perM2 * fArea) * scale;
        packages.push({
          label: "Flooring (" + fMat.label + ")",
          summary: fArea.toFixed(0) + " m\u00b2, " + fMat.label,
          low: fMid * 0.85,
          mid: fMid,
          high: fMid * 1.20
        });
        scopePackagesObj.flooring = { area_m2: fArea, material: fMatKey };
      }

      var works = { low: 0, mid: 0, high: 0 };
      packages.forEach(function (pkg) {
        works.low += pkg.low;
        works.mid += pkg.mid;
        works.high += pkg.high;
      });

      var feeItems = [];
      var fees = { low: 0, mid: 0, high: 0 };
      if (includeFees && works.mid > 0) {
        if (needsSE) {
          var seMid = 1450 * mkt.costIndex;
          feeItems.push({
            label: "Structural engineer",
            summary: "Calculations, padstone/beam sizing and Building Control pack",
            low: seMid * 0.78,
            mid: seMid,
            high: seMid * 1.30
          });
        }
        var minFloor = 1200 * mkt.costIndex;
        feeItems.push({
          label: "Architect / architectural technician",
          summary: "Measured drawings, technical design and tender package (~8-12% of works)",
          low: Math.max(minFloor * 0.80, works.low * 0.08),
          mid: Math.max(minFloor, works.mid * 0.10),
          high: Math.max(minFloor * 1.25, works.high * 0.12)
        });
        var bcBase = 650 * mkt.costIndex;
        feeItems.push({
          label: "Building Control / statutory permits",
          summary: "Statutory plan check, site inspection and completion certificate fees",
          low: bcBase * 0.85 + works.low * 0.010,
          mid: bcBase + works.mid * 0.012,
          high: bcBase * 1.25 + works.high * 0.015
        });
        feeItems.forEach(function (fi) {
          fees.low += fi.low;
          fees.mid += fi.mid;
          fees.high += fi.high;
        });
      }

      var preCont = {
        low: works.low + fees.low,
        mid: works.mid + fees.mid,
        high: works.high + fees.high
      };
      var cont = {
        low: preCont.low * (contPct / 100),
        mid: preCont.mid * (contPct / 100),
        high: preCont.high * (contPct / 100)
      };
      var net = {
        low: preCont.low + cont.low,
        mid: preCont.mid + cont.mid,
        high: preCont.high + cont.high
      };

      var taxBase;
      var taxLabel;
      if (mkt.taxBasis === "materials") {
        taxBase = {
          low: works.low * mkt.materialsShare,
          mid: works.mid * mkt.materialsShare,
          high: works.high * mkt.materialsShare
        };
        taxLabel = mkt.taxName + " (" + mkt.taxPct + "% on " + Math.round(mkt.materialsShare * 100) + "% materials)";
      } else {
        taxBase = net;
        taxLabel = mkt.taxName + " (" + mkt.taxPct + "%)";
      }

      var tax = {
        low: taxBase.low * (mkt.taxPct / 100),
        mid: taxBase.mid * (mkt.taxPct / 100),
        high: taxBase.high * (mkt.taxPct / 100)
      };
      var grand = {
        low: net.low + tax.low,
        mid: net.mid + tax.mid,
        high: net.high + tax.high
      };

      if (bgOutLow) bgOutLow.textContent = fmtMoney(grand.low, mkt);
      if (bgOutMid) bgOutMid.textContent = fmtMoney(grand.mid, mkt);
      if (bgOutHigh) bgOutHigh.textContent = fmtMoney(grand.high, mkt);
      if (bgOutTaxNote) {
        bgOutTaxNote.textContent = mktKey + " " + mkt.currency + " · " + tier.label + " · " + contPct + "% contingency · " + taxLabel;
      }

      /* Stacked horizontal composition bar */
      var segments = [
        { key: "packages", label: "Work packages", val: works.mid, colour: "#163c32" },
        { key: "fees", label: "Prof. & permit fees", val: fees.mid, colour: "#205d48" },
        { key: "contingency", label: "Contingency (" + contPct + "%)", val: cont.mid, colour: "#c88a3b" },
        { key: "tax", label: mkt.taxName, val: tax.mid, colour: "#a65a2d" }
      ];
      if (bgStackBar && bgStackLegend) {
        if (grand.mid <= 0) {
          bgStackBar.innerHTML = '<div class="budget-stack-empty">Enable at least one work package to calculate allowances.</div>';
          bgStackLegend.innerHTML = "";
        } else {
          bgStackBar.innerHTML = segments.map(function (seg) {
            var pct = (seg.val / grand.mid) * 100;
            if (pct <= 0.1) return "";
            var txt = pct >= 11 ? Math.round(pct) + "%" : "";
            return (
              '<div class="budget-stack-seg" style="width:' + pct.toFixed(2) + "%;background:" + seg.colour + ';" title="' +
              escBudgetHtml(seg.label + ": " + fmtMoney(seg.val, mkt) + " (" + pct.toFixed(1) + "%)") + '">' +
              txt + "</div>"
            );
          }).join("");
          bgStackLegend.innerHTML = segments.map(function (seg) {
            var pct = grand.mid > 0 ? (seg.val / grand.mid) * 100 : 0;
            return (
              '<div class="budget-legend-item">' +
              '<span class="budget-legend-swatch" style="background:' + seg.colour + ';"></span>' +
              "<span>" + escBudgetHtml(seg.label) + ": <strong>" + fmtMoney(seg.val, mkt) + "</strong> (" + pct.toFixed(0) + "%)</span>" +
              "</div>"
            );
          }).join("");
        }
      }

      /* Itemised breakdown table */
      if (bgTableBody) {
        if (!packages.length) {
          bgTableBody.innerHTML = '<tr><td colspan="5" style="color:var(--muted);">No work packages selected. Toggle one or more packages on the left.</td></tr>';
        } else {
          var rowsHtml = packages.map(function (pkg) {
            return (
              "<tr>" +
              "<td><strong>" + escBudgetHtml(pkg.label) + "</strong></td>" +
              "<td>" + escBudgetHtml(pkg.summary) + "</td>" +
              '<td class="num-col">' + fmtMoney(pkg.low, mkt) + "</td>" +
              '<td class="num-col"><strong>' + fmtMoney(pkg.mid, mkt) + "</strong></td>" +
              '<td class="num-col">' + fmtMoney(pkg.high, mkt) + "</td>" +
              "</tr>"
            );
          });
          feeItems.forEach(function (fi) {
            rowsHtml.push(
              '<tr class="budget-row-sub">' +
              "<td>" + escBudgetHtml(fi.label) + "</td>" +
              "<td>" + escBudgetHtml(fi.summary) + "</td>" +
              '<td class="num-col">' + fmtMoney(fi.low, mkt) + "</td>" +
              '<td class="num-col">' + fmtMoney(fi.mid, mkt) + "</td>" +
              '<td class="num-col">' + fmtMoney(fi.high, mkt) + "</td>" +
              "</tr>"
            );
          });
          rowsHtml.push(
            '<tr class="budget-row-sub">' +
            "<td><strong>Contingency reserve (" + contPct + "%)</strong></td>" +
            "<td>Applied to works" + (includeFees ? " + professional fees" : "") + "</td>" +
            '<td class="num-col">' + fmtMoney(cont.low, mkt) + "</td>" +
            '<td class="num-col"><strong>' + fmtMoney(cont.mid, mkt) + "</strong></td>" +
            '<td class="num-col">' + fmtMoney(cont.high, mkt) + "</td>" +
            "</tr>"
          );
          rowsHtml.push(
            '<tr class="budget-row-sub">' +
            "<td>" + escBudgetHtml(taxLabel) + "</td>" +
            "<td>" + escBudgetHtml(mkt.taxBasis === "materials" ? "Applied to estimated materials share" : "Applied to net works, fees & contingency") + "</td>" +
            '<td class="num-col">' + fmtMoney(tax.low, mkt) + "</td>" +
            '<td class="num-col">' + fmtMoney(tax.mid, mkt) + "</td>" +
            '<td class="num-col">' + fmtMoney(tax.high, mkt) + "</td>" +
            "</tr>"
          );
          rowsHtml.push(
            '<tr class="budget-row-total">' +
            "<td><strong>Total Planning Allowance</strong></td>" +
            "<td>" + escBudgetHtml(mktKey + " (" + mkt.currency + ") · " + tier.label + " · Benchmark " + PRICING_DATE) + "</td>" +
            '<td class="num-col"><strong>' + fmtMoney(grand.low, mkt) + "</strong></td>" +
            '<td class="num-col"><strong>' + fmtMoney(grand.mid, mkt) + "</strong></td>" +
            '<td class="num-col"><strong>' + fmtMoney(grand.high, mkt) + "</strong></td>" +
            "</tr>"
          );
          bgTableBody.innerHTML = rowsHtml.join("");
        }
      }

      /* Agent brief output */
      if (bgBriefOut) {
        var scopePayload = {
          market: mktKey,
          tier: tierKey,
          contingency_pct: contPct,
          include_professional_fees: includeFees,
          packages: scopePackagesObj
        };
        var briefLines = [
          "ROOM BY ROOM RENOVATION BUDGET BRIEF (PLANNING ALLOWANCE ONLY, NOT A BUILDER QUOTE)",
          "Market: " + mkt.label + " (" + mktKey + ", " + mkt.currency + ") | Tier: " + tier.label + " | Benchmark date: " + PRICING_DATE,
          "Estimated total range: " + fmtMoney(grand.low, mkt) + " (Low) / " + fmtMoney(grand.mid, mkt) + " (Mid) / " + fmtMoney(grand.high, mkt) + " (High)",
          "Includes " + contPct + "% contingency, " + (includeFees ? "professional & permit fees" : "no professional fees") + ", and " + taxLabel + ".",
          "Call MCP tool `estimate_renovation_budget` with this scope and export an SVG chart + trade tender checklist:",
          JSON.stringify(scopePayload)
        ];
        bgBriefOut.textContent = briefLines.join("\n");
      }
    }

    budgetCalc.addEventListener("input", updateBudget);
    budgetCalc.addEventListener("change", updateBudget);
    updateBudget();
  }

  /* =========================================================================
   * TOOL 5: LIGHTING (LUX/LUMENS), BATHROOM IP WET-ZONE & EXTRACT FAN (MEP)
   * CIBSE / IES illuminance targets, BS 7671 Section 701 wet zones,
   * UK Approved Document F & ASHRAE 62.2 extract ventilation pre-check.
   * ========================================================================= */
  var mepApp = document.getElementById("mep-calculator-app");
  if (mepApp) {
    var FT_PER_M = 3.280839895;
    var CFM_PER_LS = 2.11888;
    var LUMENS_PER_DOWNLIGHT = 600;
    var WATTS_PER_DOWNLIGHT = 6.5;

    var MEP_ROOMS = {
      kitchen: {
        label: "Kitchen",
        ambientLux: 300,
        taskLux: 500,
        taskLabel: "500 lux worktops & hob",
        kelvin: "3,000 K to 4,000 K (Warm-Neutral White)",
        defaultL: 4.2,
        defaultW: 3.4,
        defaultHob: true,
        defaultShower: false,
        circuits: [
          "Dedicated 32 A radial for induction hob / cooker with accessible DP isolator clear of hob",
          "Dedicated 20 A radial if built-in single/double oven exceeds 3.0 kW",
          "32 A socket ring / radial with 6+ worktop double sockets (>= 300 mm clear of sink edge)",
          "20 A double-pole grid switches for dishwasher, washing machine and fridge-freezer",
          "Switched 24 V under-cabinet LED task strip (~12 to 18 W) + 30 mA RCD/RCBO protection"
        ]
      },
      kitchen_diner: {
        label: "Kitchen-Diner",
        ambientLux: 250,
        taskLux: 500,
        taskLabel: "500 lux prep / 300 lux dining table",
        kelvin: "2,700 K to 3,000 K (Dimmable Warm White)",
        defaultL: 6.0,
        defaultW: 3.8,
        defaultHob: true,
        defaultShower: false,
        circuits: [
          "Dedicated 32 A hob radial + separate 20 A oven circuit where load exceeds 3.0 kW",
          "Separate dimmable pendant circuit centred 750 to 850 mm above dining table",
          "Under-floor conduit for central kitchen island sockets laid before screed / UFH",
          "6 to 8 worktop double sockets (>= 300 mm from sink) + 20 A DP under-counter grid panel",
          "Switched under-cabinet LED task lighting + full 30 mA RCD/RCBO circuit protection"
        ]
      },
      bathroom: {
        label: "Bathroom / Wetroom",
        ambientLux: 200,
        taskLux: 400,
        taskLabel: "300 to 500 lux vanity mirror",
        kelvin: "2,700 K to 3,000 K (Warm White, CRI >= 90)",
        defaultL: 2.8,
        defaultW: 2.2,
        defaultHob: false,
        defaultShower: true,
        circuits: [
          "All bathroom circuits protected by 30 mA RCD/RCBO (BS 7671 Section 701)",
          "Dedicated 40 to 45 A radial + ceiling pull-cord / external DP switch if electric shower fitted",
          "3-pole extract fan isolator switch mounted neatly outside door or outside wet zones",
          "3 A switched FCU outside wet zones for heated towel rail and demister mirror",
          "BS EN 61558-2-5 shaver socket permitted in Zone 2 or outside; NO 230 V sockets within 3.0 m of Zone 1"
        ]
      },
      living_room: {
        label: "Living Room",
        ambientLux: 150,
        taskLux: 300,
        taskLabel: "300 lux reading chair",
        kelvin: "2,700 K (Warm White, layered dimmers)",
        defaultL: 4.8,
        defaultW: 3.8,
        defaultHob: false,
        defaultShower: false,
        circuits: [
          "4 to 6 double sockets distributed across opposing walls (450 to 1,200 mm Part M band)",
          "Dimmable ceiling circuit paired with switched 5 A floor/table lamp sockets or wall sconces",
          "Media bay quad socket + twin Cat6A ethernet drops concealed behind TV cabinet",
          "30 mA RCD/RCBO protection across lighting and power circuits"
        ]
      },
      bedroom: {
        label: "Bedroom",
        ambientLux: 100,
        taskLux: 300,
        taskLabel: "300 lux bedside reading",
        kelvin: "2,700 K (Warm White, low glare)",
        defaultL: 4.0,
        defaultW: 3.4,
        defaultHob: false,
        defaultShower: false,
        circuits: [
          "Two-way switching at bedroom door and beside bed head for central dimmable luminaire",
          "Double socket + USB-C outlet on both sides of the bed cleared of bedside table edges",
          "Shielded warm bedside reading sconces + dressing area double socket",
          "30 mA RCD/RCBO circuit protection"
        ]
      },
      home_office: {
        label: "Home Office",
        ambientLux: 300,
        taskLux: 500,
        taskLabel: "500 lux desk surface (UGR < 19)",
        kelvin: "3,500 K to 4,000 K (Neutral White)",
        defaultL: 3.4,
        defaultW: 2.8,
        defaultHob: false,
        defaultShower: false,
        circuits: [
          "4 to 6 desk-level double sockets with surge protection clear of knee well",
          "Twin Cat6A data sockets routed back to router / patch cabinet",
          "Low-glare overhead lighting (UGR < 19) + angled task lamp perpendicular to monitor",
          "30 mA RCD/RCBO circuit protection"
        ]
      },
      conservatory: {
        label: "Conservatory",
        ambientLux: 200,
        taskLux: 300,
        taskLabel: "300 lux breakfast / reading seat",
        kelvin: "2,700 K to 3,000 K (Warm White)",
        defaultL: 4.5,
        defaultW: 3.2,
        defaultHob: false,
        defaultShower: false,
        circuits: [
          "2 to 4 double sockets mounted >= 450 mm above floor on insulated dwarf walls",
          "Dedicated switched FCU for thermostatic fan-coil heater, UFH or motorised external screens",
          "Low-glare warm wall washers / beam uplights to avoid harsh night-time glass reflections",
          "Optional IP65 weatherproof garden socket fed via internal DP isolator + 30 mA RCBO"
        ]
      }
    };

    var mepRoomType = document.getElementById("mep-room-type");
    var mepUnits = document.getElementById("mep-units");
    var mepLength = document.getElementById("mep-length");
    var mepWidth = document.getElementById("mep-width");
    var mepHeight = document.getElementById("mep-height");
    var mepLengthOut = document.getElementById("mep-length-out");
    var mepWidthOut = document.getElementById("mep-width-out");
    var mepHeightOut = document.getElementById("mep-height-out");
    var mepHob = document.getElementById("mep-hob-present");
    var mepShower = document.getElementById("mep-shower-present");

    var mepOutLux = document.getElementById("mep-out-lux");
    var mepOutTaskLux = document.getElementById("mep-out-task-lux");
    var mepOutLumens = document.getElementById("mep-out-lumens");
    var mepOutArea = document.getElementById("mep-out-area");
    var mepOutGrid = document.getElementById("mep-out-grid");
    var mepOutWatts = document.getElementById("mep-out-watts");
    var mepOutExtract = document.getElementById("mep-out-extract");
    var mepOutCfm = document.getElementById("mep-out-cfm");
    var mepOutKelvin = document.getElementById("mep-out-kelvin");
    var mepOutExtractDetail = document.getElementById("mep-out-extract-detail");
    var mepOutIpVerdict = document.getElementById("mep-out-ip-verdict");
    var mepIpPanel = document.getElementById("mep-ip-panel");
    var mepIpTitle = document.getElementById("mep-ip-title");
    var mepIpBadge = document.getElementById("mep-ip-badge");
    var mepIpBody = document.getElementById("mep-ip-body");
    var mepCircuitsList = document.getElementById("mep-circuits-list");
    var mepSvgHost = document.getElementById("mep-svg-host");
    var mepBriefOut = document.getElementById("mep-brief-out");

    var mepUnitState = "metric";

    function escMepHtml(text) {
      return String(text || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function pickDownlightGrid(count, lenM, widM) {
      var minN = Math.max(2, count);
      var aspect = Math.max(0.4, Math.min(2.8, lenM / Math.max(widM, 0.5)));
      var bestCols = Math.max(1, Math.round(Math.sqrt(minN * aspect)));
      var bestRows = Math.max(1, Math.ceil(minN / bestCols));
      var bestCost = 1e9;
      for (var c = 1; c <= 10; c += 1) {
        var r = Math.max(1, Math.ceil(minN / c));
        if (r > 10) continue;
        var total = c * r;
        var overshoot = total - minN;
        var spacingX = lenM / c;
        var spacingY = widM / r;
        var ratioPenalty = Math.abs(spacingX - spacingY) * 1.8;
        var cost = overshoot * 1.3 + ratioPenalty;
        if (cost < bestCost) {
          bestCost = cost;
          bestCols = c;
          bestRows = r;
        }
      }
      return { cols: bestCols, rows: bestRows, count: bestCols * bestRows };
    }

    function applyRoomPreset() {
      var key = (mepRoomType && mepRoomType.value) || "kitchen";
      var room = MEP_ROOMS[key] || MEP_ROOMS.kitchen;
      if (mepHob) mepHob.checked = Boolean(room.defaultHob);
      if (mepShower) mepShower.checked = Boolean(room.defaultShower);
      if (mepLength && mepWidth) {
        if (mepUnitState === "imperial") {
          mepLength.value = (room.defaultL * FT_PER_M).toFixed(1);
          mepWidth.value = (room.defaultW * FT_PER_M).toFixed(1);
        } else {
          mepLength.value = room.defaultL.toFixed(1);
          mepWidth.value = room.defaultW.toFixed(1);
        }
      }
    }

    function syncMepUnits() {
      var nextUnit = (mepUnits && mepUnits.value) || "metric";
      if (nextUnit === mepUnitState) return;
      var curL = Number((mepLength && mepLength.value) || 4.2);
      var curW = Number((mepWidth && mepWidth.value) || 3.4);
      var curH = Number((mepHeight && mepHeight.value) || 2.45);
      if (nextUnit === "imperial") {
        if (mepLength) { mepLength.min = "5.0"; mepLength.max = "50.0"; mepLength.step = "0.5"; mepLength.value = (curL * FT_PER_M).toFixed(1); }
        if (mepWidth) { mepWidth.min = "4.0"; mepWidth.max = "40.0"; mepWidth.step = "0.5"; mepWidth.value = (curW * FT_PER_M).toFixed(1); }
        if (mepHeight) { mepHeight.min = "7.0"; mepHeight.max = "13.0"; mepHeight.step = "0.2"; mepHeight.value = clamp(curH * FT_PER_M, 7.0, 13.0).toFixed(1); }
      } else {
        if (mepLength) { mepLength.min = "1.5"; mepLength.max = "15.0"; mepLength.step = "0.1"; mepLength.value = (curL / FT_PER_M).toFixed(1); }
        if (mepWidth) { mepWidth.min = "1.2"; mepWidth.max = "12.0"; mepWidth.step = "0.1"; mepWidth.value = (curW / FT_PER_M).toFixed(1); }
        if (mepHeight) { mepHeight.min = "2.10"; mepHeight.max = "4.00"; mepHeight.step = "0.05"; mepHeight.value = clamp(curH / FT_PER_M, 2.1, 4.0).toFixed(2); }
      }
      mepUnitState = nextUnit;
    }

    function updateMep() {
      var key = (mepRoomType && mepRoomType.value) || "kitchen";
      var room = MEP_ROOMS[key] || MEP_ROOMS.kitchen;
      var isImp = mepUnitState === "imperial";
      var rawL = clamp(Number((mepLength && mepLength.value) || (isImp ? 13.8 : 4.2)), isImp ? 4.0 : 1.2, isImp ? 55.0 : 16.0);
      var rawW = clamp(Number((mepWidth && mepWidth.value) || (isImp ? 11.2 : 3.4)), isImp ? 3.5 : 1.0, isImp ? 45.0 : 14.0);
      var rawH = clamp(Number((mepHeight && mepHeight.value) || (isImp ? 8.0 : 2.45)), isImp ? 6.5 : 2.0, isImp ? 14.0 : 4.2);

      var lenM = isImp ? rawL / FT_PER_M : rawL;
      var widM = isImp ? rawW / FT_PER_M : rawW;
      var hgtM = isImp ? rawH / FT_PER_M : rawH;
      var areaM2 = lenM * widM;
      var areaSqFt = areaM2 * FT_PER_M * FT_PER_M;

      if (mepLengthOut) mepLengthOut.textContent = isImp ? rawL.toFixed(1) + " ft" : lenM.toFixed(2) + " m";
      if (mepWidthOut) mepWidthOut.textContent = isImp ? rawW.toFixed(1) + " ft" : widM.toFixed(2) + " m";
      if (mepHeightOut) mepHeightOut.textContent = isImp ? rawH.toFixed(1) + " ft" : hgtM.toFixed(2) + " m";

      var hasHob = mepHob ? mepHob.checked : false;
      var hasShower = mepShower ? mepShower.checked : false;
      var isWetRoom = key === "bathroom" || hasShower;

      /* Lighting calculation: floor area * ambient lux * ceiling height factor / 0.80 optical utilisation */
      var heightMult = hgtM <= 2.6 ? 1.0 : 1.0 + (hgtM - 2.6) * 0.16;
      var installedLumens = Math.ceil((areaM2 * room.ambientLux * heightMult) / 0.80 / 10) * 10;
      var minDownlights = Math.max(2, Math.ceil(installedLumens / LUMENS_PER_DOWNLIGHT));
      var grid = pickDownlightGrid(minDownlights, lenM, widM);
      var estWatts = Math.round(grid.count * WATTS_PER_DOWNLIGHT + (hasHob ? 14 : 0));

      /* Extract ventilation (UK Part F + ASHRAE 62.2) */
      var extractLs = 0;
      var extractCfm = 0;
      var extractHeadline = "Purge";
      var extractSub = "Window + trickle vents";
      var extractDetail = "Background purge ventilation (openable window + 8,000 mm2 Part F trickle vents)";

      if (hasHob) {
        extractLs = 30;
        extractCfm = Math.round(extractLs * CFM_PER_LS);
        extractHeadline = "30 l/s";
        extractSub = extractCfm + " CFM · UK Part F / ASHRAE";
        extractDetail = "30 l/s (64 CFM) adjacent to hob or 60 l/s (127 CFM) elsewhere (ASHRAE 62.2: 100 CFM vented hood)";
      } else if (isWetRoom) {
        extractLs = 15;
        extractCfm = Math.round(extractLs * CFM_PER_LS);
        extractHeadline = "15 l/s";
        extractSub = extractCfm + " CFM · UK Part F / ASHRAE";
        extractDetail = "15 l/s (32 CFM) intermittent + 15 min overrun or 8 l/s continuous (ASHRAE 62.2: 50 CFM)";
      } else if (key === "kitchen" || key === "kitchen_diner") {
        extractLs = 60;
        extractCfm = Math.round(extractLs * CFM_PER_LS);
        extractHeadline = "60 l/s";
        extractSub = extractCfm + " CFM · UK Part F elsewhere";
        extractDetail = "60 l/s (127 CFM) mechanical extract when no adjacent vented hob hood is fitted";
      } else if (key === "conservatory") {
        extractHeadline = ">= 6 ACH";
        extractSub = "Cross-vent summer purge";
        extractDetail = "Opposing high/low purge vents (>= 6 ACH summer peak) + low-g glazing to prevent overheating";
      }

      if (mepOutLux) mepOutLux.textContent = room.ambientLux + " lux";
      if (mepOutTaskLux) mepOutTaskLux.textContent = "Ambient · " + room.taskLabel;
      if (mepOutLumens) mepOutLumens.textContent = installedLumens.toLocaleString("en-GB") + " lm";
      if (mepOutArea) {
        mepOutArea.textContent = "Installed lumens (" + (isImp ? Math.round(areaSqFt) + " sq ft" : areaM2.toFixed(1) + " m\u00b2") + ")";
      }
      if (mepOutGrid) mepOutGrid.textContent = grid.cols + " x " + grid.rows + " (" + grid.count + ")";
      if (mepOutWatts) mepOutWatts.textContent = "600 lm LEDs · ~" + estWatts + " W" + (hasHob ? " incl. task LED" : "");
      if (mepOutExtract) mepOutExtract.textContent = extractHeadline;
      if (mepOutCfm) mepOutCfm.textContent = extractSub;
      if (mepOutKelvin) mepOutKelvin.textContent = room.kelvin;
      if (mepOutExtractDetail) mepOutExtractDetail.textContent = extractDetail;

      /* BS 7671 IP Wet-Zone panel */
      if (mepIpPanel && mepIpTitle && mepIpBadge && mepIpBody) {
        mepIpPanel.classList.toggle("is-wet", isWetRoom);
        if (isWetRoom) {
          mepIpTitle.textContent = "BS 7671 Section 701 Bathroom IP Wet Zones";
          mepIpBadge.textContent = "WET ZONES ACTIVE (IPX4 / IPX7)";
          mepIpBadge.className = "pill pill-warn";
          mepIpBody.innerHTML =
            '<ul class="mep-zone-list">' +
            "<li><strong>Zone 0 (inside bath / shower tray):</strong> Min <code>IPX7</code>, SELV &le; 12 V AC / 30 V DC, transformer outside zones.</li>" +
            "<li><strong>Zone 1 (above bath / shower to 2.25 m high, or 1.2 m wetroom radius):</strong> Min <code>IPX4</code> (IPX5 if water-jet cleaned).</li>" +
            "<li><strong>Zone 2 (0.6 m horizontally outside Zone 1 to 2.25 m high):</strong> Min <code>IPX4</code>; BS EN 61558-2-5 shaver socket permitted.</li>" +
            "<li><strong>3.0 m socket exclusion (Reg 701.512.3):</strong> No standard 13 A / 230 V sockets within <strong>3.0 m</strong> horizontally of Zone 1; all circuits 30 mA RCD/RCBO.</li>" +
            "</ul>";
          if (mepOutIpVerdict) {
            mepOutIpVerdict.innerHTML = '<span class="pill pill-warn">Zone 0: IPX7 · Zone 1 &amp; 2: IPX4 · 3.0 m socket rule</span>';
          }
        } else {
          mepIpTitle.textContent = "Electrical & IP Zone Summary";
          mepIpBadge.textContent = hasHob ? "KITCHEN DRY / SPLASH" : "DRY ZONE (IP20)";
          mepIpBadge.className = "pill pill-pass";
          mepIpBody.innerHTML = hasHob
            ? '<p style="margin:0;color:var(--ink);">General dry ceiling fittings (<code>IP20</code>) are acceptable; use <code>IP44</code> splashproof fittings directly over sinks or high-steam zones and keep 230 V sockets at least <strong>300 mm horizontally from the sink edge</strong>.</p>'
            : '<p style="margin:0;color:var(--ink);">Standard domestic dry room: <code>IP20</code> interior luminaires, 30 mA RCD/RCBO protection, and switches/sockets within the 450 to 1,200 mm Approved Document M height band.</p>';
          if (mepOutIpVerdict) {
            mepOutIpVerdict.innerHTML = hasHob
              ? '<span class="pill pill-pass">IP20 ceiling / IP44 over sink · 300 mm sink gap</span>'
              : '<span class="pill pill-pass">IP20 standard dry interior · 30 mA RCD/RCBO</span>';
          }
        }
      }

      /* Dedicated circuits & sockets checklist */
      if (mepCircuitsList) {
        var cItems = room.circuits.slice();
        if (hasHob && key !== "kitchen" && key !== "kitchen_diner") {
          cItems.unshift("Dedicated 32 A radial for cooking hob + accessible double-pole isolator + 30 l/s externally ducted hood");
        }
        if (hasShower && key !== "bathroom") {
          cItems.unshift("Bath/shower present: apply BS 7671 Zone 0 (IPX7), Zone 1/2 (IPX4), 3.0 m socket exclusion and 15 l/s extract fan");
        }
        mepCircuitsList.innerHTML = cItems.map(function (line) {
          return "<li>" + escMepHtml(line) + "</li>";
        }).join("");
      }

      /* Architectural SVG ceiling lighting & wet-zone plan */
      if (mepSvgHost) {
        var svgW = 640;
        var svgH = 260;
        var padX = 56;
        var padY = 38;
        var maxDrawW = svgW - padX * 2;
        var maxDrawH = svgH - padY * 2 - 18;
        var scale = Math.min(maxDrawW / lenM, maxDrawH / widM);
        var rw = lenM * scale;
        var rh = widM * scale;
        var rx = (svgW - rw) / 2;
        var ry = padY + (maxDrawH - rh) / 2;

        var parts = [
          '<svg class="mep-svg" viewBox="0 0 ' + svgW + " " + svgH + '" role="img" aria-label="Reflected ceiling plan showing ' + grid.cols + " by " + grid.rows + ' LED downlight grid and extract fan placement">',
          '<rect x="0" y="0" width="' + svgW + '" height="' + svgH + '" fill="#f6f3eb"/>',
          '<rect x="' + rx.toFixed(1) + '" y="' + ry.toFixed(1) + '" width="' + rw.toFixed(1) + '" height="' + rh.toFixed(1) + '" fill="#fffdf8" stroke="#163c32" stroke-width="2.6"/>'
        ];

        /* Wet-zone overlay when Bathroom or Shower active */
        if (isWetRoom) {
          var z1W = Math.min(rw * 0.42, 1.2 * scale);
          var z1H = Math.min(rh * 0.56, 0.9 * scale);
          var z2Pad = Math.min(rw - z1W, 0.6 * scale);
          var z2W = Math.min(rw, z1W + z2Pad);
          var z2H = Math.min(rh, z1H + Math.min(rh - z1H, 0.6 * scale));
          parts.push('<rect x="' + rx.toFixed(1) + '" y="' + ry.toFixed(1) + '" width="' + z2W.toFixed(1) + '" height="' + z2H.toFixed(1) + '" fill="rgba(200, 138, 59, 0.16)" stroke="#c88a3b" stroke-width="1.4" stroke-dasharray="5 3"/>');
          parts.push('<rect x="' + rx.toFixed(1) + '" y="' + ry.toFixed(1) + '" width="' + z1W.toFixed(1) + '" height="' + z1H.toFixed(1) + '" fill="rgba(32, 93, 72, 0.18)" stroke="#205d48" stroke-width="1.8"/>');
          parts.push('<text x="' + (rx + 6).toFixed(1) + '" y="' + (ry + 13).toFixed(1) + '" text-anchor="start" fill="#163c32" font-size="10" font-weight="700" font-family="JetBrains Mono, monospace">Z0/Z1 IPX4</text>');
          if (z2W - z1W > 34) {
            parts.push('<text x="' + (rx + z1W + (z2W - z1W) / 2).toFixed(1) + '" y="' + (ry + 16).toFixed(1) + '" text-anchor="middle" fill="#9a5b13" font-size="9.5" font-weight="700" font-family="JetBrains Mono, monospace">Z2</text>');
          }
          var sockX = rx + z1W + 3.0 * scale;
          if (sockX < rx + rw - 6) {
            parts.push('<line x1="' + sockX.toFixed(1) + '" y1="' + ry.toFixed(1) + '" x2="' + sockX.toFixed(1) + '" y2="' + (ry + rh).toFixed(1) + '" stroke="#9e2f24" stroke-width="1.5" stroke-dasharray="4 3"/>');
            parts.push('<text x="' + (sockX + 4).toFixed(1) + '" y="' + (ry + rh - 8).toFixed(1) + '" fill="#9e2f24" font-size="9" font-weight="700" font-family="JetBrains Mono, monospace">3.0m</text>');
          }
        }

        /* Downlight grid markers */
        var dx = rw / grid.cols;
        var dy = rh / grid.rows;
        for (var ci = 0; ci < grid.cols; ci += 1) {
          for (var ri = 0; ri < grid.rows; ri += 1) {
            var lx = rx + (ci + 0.5) * dx;
            var ly = ry + (ri + 0.5) * dy;
            parts.push('<circle cx="' + lx.toFixed(1) + '" cy="' + ly.toFixed(1) + '" r="10.5" fill="rgba(200, 138, 59, 0.22)" stroke="#c88a3b" stroke-width="1.4"/>');
            parts.push('<circle cx="' + lx.toFixed(1) + '" cy="' + ly.toFixed(1) + '" r="3.4" fill="#163c32"/>');
          }
        }

        /* Extract fan badge on exterior perimeter */
        if (extractLs > 0) {
          var fx = rx + rw - 18;
          var fy = ry + 18;
          parts.push('<rect x="' + (fx - 12).toFixed(1) + '" y="' + (fy - 10).toFixed(1) + '" width="24" height="20" rx="4" fill="#163c32"/>');
          parts.push('<text x="' + fx.toFixed(1) + '" y="' + (fy + 3.5).toFixed(1) + '" text-anchor="middle" fill="#fffdf8" font-size="9" font-weight="700" font-family="JetBrains Mono, monospace">FAN</text>');
        }

        /* Dimension annotations */
        var lenTxt = isImp ? rawL.toFixed(1) + " ft" : lenM.toFixed(2) + " m";
        var widTxt = isImp ? rawW.toFixed(1) + " ft" : widM.toFixed(2) + " m";
        var spX = isImp ? ((lenM / grid.cols) * FT_PER_M).toFixed(1) + " ft" : (lenM / grid.cols).toFixed(2) + " m";
        var spY = isImp ? ((widM / grid.rows) * FT_PER_M).toFixed(1) + " ft" : (widM / grid.rows).toFixed(2) + " m";
        parts.push('<text x="' + (svgW / 2).toFixed(1) + '" y="' + (ry - 12).toFixed(1) + '" text-anchor="middle" fill="#163c32" font-size="11.5" font-weight="700" font-family="JetBrains Mono, monospace">' + escMepHtml(room.label) + " · " + lenTxt + " x " + widTxt + " · Grid " + grid.cols + "x" + grid.rows + "</text>");
        parts.push('<text x="' + (svgW / 2).toFixed(1) + '" y="' + (svgH - 12).toFixed(1) + '" text-anchor="middle" fill="#4a5d54" font-size="10.5" font-weight="600" font-family="JetBrains Mono, monospace">Approx. downlight pitch: ' + spX + " x " + spY + " · " + room.ambientLux + " lux target · " + extractHeadline + " extract</text>");
        parts.push("</svg>");
        mepSvgHost.innerHTML = parts.join("");
      }

      /* Copyable MEP Brief for Agent */
      if (mepBriefOut) {
        var brief = [
          "ROOM BY ROOM MEP PRE-CHECK BRIEF (DESIGN PRE-CHECK ONLY; COMMISSION A QUALIFIED ELECTRICIAN AND PLUMBER)",
          "Room: " + room.label + " | Size: " + lenM.toFixed(2) + " x " + widM.toFixed(2) + " m (" + (lenM * FT_PER_M).toFixed(1) + " x " + (widM * FT_PER_M).toFixed(1) + " ft, " + areaM2.toFixed(1) + " m2) | Ceiling: " + hgtM.toFixed(2) + " m",
          "Lighting (CIBSE/IES): " + room.ambientLux + " lux ambient / " + room.taskLabel + " | Required installed lumens: " + installedLumens + " lm",
          "Suggested LED downlights (600 lm each): " + grid.cols + " x " + grid.rows + " grid (" + grid.count + " fittings, ~" + estWatts + " W) | Colour temperature: " + room.kelvin,
          "Extract ventilation (UK Part F / ASHRAE 62.2): " + extractDetail,
          "Electrical IP Wet Zones (BS 7671 Section 701): " + (isWetRoom ? "WET ROOM ACTIVE - Zone 0 IPX7 (SELV <= 12V), Zone 1 IPX4 (to 2.25 m / 1.2 m wetroom radius), Zone 2 IPX4 (+0.6 m), NO 230V sockets within 3.0 m of Zone 1, 30 mA RCD/RCBO on all circuits." : "Standard dry room (IP20 general; IP44 near kitchen sink; >= 300 mm sink-to-socket separation)."),
          "Next step: Verify against house_spec.json ceiling joists, cabinetry and soil stacks, then issue to a qualified electrician and plumber for formal circuit design and certification."
        ];
        mepBriefOut.textContent = brief.join("\n");
      }
    }

    if (mepRoomType) {
      mepRoomType.addEventListener("change", function () {
        applyRoomPreset();
        updateMep();
      });
    }
    if (mepUnits) {
      mepUnits.addEventListener("change", function () {
        syncMepUnits();
        updateMep();
      });
    }
    [mepLength, mepWidth, mepHeight, mepHob, mepShower].forEach(function (el) {
      if (!el) return;
      el.addEventListener("input", updateMep);
      el.addEventListener("change", updateMep);
    });
    updateMep();
  }

  /* =========================================================================
   * TOOL 6: UK PERMITTED DEVELOPMENT, PARTY WALL & US PERMIT PRE-SCREENER
   * Deterministic pre-screening matrix for England GPDO (Class A & Class B),
   * Scotland (Building Warrant), Wales / NI, US IRC / Municipal Permits and
   * Party Wall etc. Act 1996 (Sections 1, 2 & 6).
   * ========================================================================= */
  var consentsApp = document.getElementById("consents-screener-app");
  if (consentsApp) {
    var CS_FT_PER_M = 3.280839895;
    var CS_CUFT_PER_M3 = 35.3146667;

    var csJurisdiction = document.getElementById("cs-jurisdiction");
    var csProperty = document.getElementById("cs-property-type");
    var csWorkWall = document.getElementById("cs-work-wall");
    var csWorkExt = document.getElementById("cs-work-extension");
    var csWorkLoft = document.getElementById("cs-work-loft");
    var csWorkCons = document.getElementById("cs-work-conservatory");
    var csWorkMep = document.getElementById("cs-work-mep");

    var csExtGroup = document.getElementById("cs-ext-depth-group");
    var csExtDepth = document.getElementById("cs-ext-depth");
    var csExtDepthOut = document.getElementById("cs-ext-depth-out");
    var csExtLimitHint = document.getElementById("cs-ext-limit-hint");

    var csLoftGroup = document.getElementById("cs-loft-vol-group");
    var csLoftVol = document.getElementById("cs-loft-vol");
    var csLoftVolOut = document.getElementById("cs-loft-vol-out");
    var csLoftLimitHint = document.getElementById("cs-loft-limit-hint");

    var csConListed = document.getElementById("cs-con-listed");
    var csConConservation = document.getElementById("cs-con-conservation");
    var csConArticle4 = document.getElementById("cs-con-article4");
    var csConPartyWall = document.getElementById("cs-con-party-wall");
    var csConExcavation = document.getElementById("cs-con-excavation");

    var csVerdictCard = document.getElementById("cs-verdict-card");
    var csVerdictPill = document.getElementById("cs-verdict-pill");
    var csVerdictTitle = document.getElementById("cs-verdict-title");
    var csVerdictSummary = document.getElementById("cs-verdict-summary");
    var csOutLeadTime = document.getElementById("cs-out-lead-time");
    var csOutLeadSub = document.getElementById("cs-out-lead-sub");
    var csOutPwShort = document.getElementById("cs-out-party-wall-short");
    var csOutPwSub = document.getElementById("cs-out-party-wall-sub");
    var csOutRegCount = document.getElementById("cs-out-reg-count");
    var csOutRegSub = document.getElementById("cs-out-reg-sub");
    var csPwPill = document.getElementById("cs-party-wall-pill");
    var csCertTip = document.getElementById("cs-cert-tip");
    var csSeqTip = document.getElementById("cs-sequence-tip");
    var csPwNote = document.getElementById("cs-party-wall-note");
    var csRegsTitle = document.getElementById("cs-regs-title");
    var csRegsAuth = document.getElementById("cs-regs-authority");
    var csRegBadges = document.getElementById("cs-reg-badges");
    var csRegList = document.getElementById("cs-reg-list");
    var csBriefOut = document.getElementById("consents-brief-out");

    var JUR_LABELS = {
      uk_england: "UK (England GPDO)",
      uk_scotland: "UK (Scotland)",
      uk_wales_ni: "UK (Wales / NI)",
      us_irc: "US (IRC / Municipal Permits)"
    };
    var PROP_LABELS = {
      detached: "Detached House",
      semi_detached: "Semi-Detached",
      terraced: "Terraced / Townhouse",
      flat: "Flat / Maisonette / Condo"
    };

    function escCsHtml(text) {
      return String(text || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function updateConsents() {
      var jur = (csJurisdiction && csJurisdiction.value) || "uk_england";
      var prop = (csProperty && csProperty.value) || "detached";
      var wWall = Boolean(csWorkWall && csWorkWall.checked);
      var wExt = Boolean(csWorkExt && csWorkExt.checked);
      var wLoft = Boolean(csWorkLoft && csWorkLoft.checked);
      var wCons = Boolean(csWorkCons && csWorkCons.checked);
      var wMep = Boolean(csWorkMep && csWorkMep.checked);

      var extDepth = clamp(Number((csExtDepth && csExtDepth.value) || 3.5), 1.5, 9.0);
      var loftVol = clamp(Number((csLoftVol && csLoftVol.value) || 35), 15, 65);

      var cListed = Boolean(csConListed && csConListed.checked);
      var cCons = Boolean(csConConservation && csConConservation.checked);
      var cArt4 = Boolean(csConArticle4 && csConArticle4.checked);
      var cPartyWall = Boolean(csConPartyWall && csConPartyWall.checked);
      var cExcavation = Boolean(csConExcavation && csConExcavation.checked);

      var hasExtSlider = wExt || wCons;
      if (csExtGroup) csExtGroup.hidden = !hasExtSlider;
      if (csLoftGroup) csLoftGroup.hidden = !wLoft;

      if (csExtDepthOut) {
        csExtDepthOut.textContent = extDepth.toFixed(1) + " m (" + (extDepth * CS_FT_PER_M).toFixed(1) + " ft)";
      }
      if (csLoftVolOut) {
        csLoftVolOut.textContent = Math.round(loftVol) + " m\u00b3 (" + Math.round(loftVol * CS_CUFT_PER_M3).toLocaleString("en-GB") + " cu ft)";
      }

      var isDetached = prop === "detached";
      var isFlat = prop === "flat";
      var isTerraced = prop === "terraced";
      var stdExtLimit = isDetached ? 4.0 : 3.0;
      var paExtLimit = isDetached ? 8.0 : 6.0;
      var loftLimit = isTerraced ? 40 : 50;

      if (csExtLimitHint) {
        if (jur === "us_irc") {
          csExtLimitHint.textContent = "US residential additions require zoning setback / FAR review plus a municipal building permit (IRC).";
        } else if (isFlat) {
          csExtLimitHint.textContent = "Flats and maisonettes do not hold UK householder Permitted Development rights for rear extensions.";
        } else if (jur === "uk_england") {
          csExtLimitHint.textContent = "England " + (isDetached ? "Detached" : "Semi/Terraced") + " GPDO Class A: <= " + stdExtLimit.toFixed(1) + " m standard PD; " + stdExtLimit.toFixed(1) + " to " + paExtLimit.toFixed(1) + " m 42-day Prior Approval; > " + paExtLimit.toFixed(1) + " m Full Planning.";
        } else {
          csExtLimitHint.textContent = (jur === "uk_scotland" ? "Scotland" : "Wales / NI") + " single-storey rear PD is generally <= " + stdExtLimit.toFixed(1) + " m (no England-style 42-day larger-extension scheme).";
        }
      }
      if (csLoftLimitHint) {
        if (jur === "us_irc") {
          csLoftLimitHint.textContent = "US attic conversions require municipal building permit, IRC egress window, stair headroom and floor joist verification.";
        } else if (isFlat) {
          csLoftLimitHint.textContent = "Flats and maisonettes require Full Planning (and freeholder demise / Licence to Alter) for roof extensions.";
        } else {
          csLoftLimitHint.textContent = "UK Class B loft volume cap: " + loftLimit + " m\u00b3 for " + PROP_LABELS[prop].toLowerCase() + " (dormers excluded from PD in Conservation Areas / AONB).";
        }
      }

      var worksList = [];
      if (wWall) worksList.push("Load-bearing wall removal");
      if (wExt) worksList.push("Single-storey rear extension (" + extDepth.toFixed(1) + " m / " + (extDepth * CS_FT_PER_M).toFixed(1) + " ft)");
      if (wLoft) worksList.push("Loft / attic conversion (" + Math.round(loftVol) + " m3)");
      if (wCons) worksList.push("Conservatory / glazing rebuild");
      if (wMep) worksList.push("Bathroom / kitchen rewire & plumbing");

      var anyWork = worksList.length > 0;
      var anyExternal = wExt || wLoft || wCons;

      /* 1. Determine Planning Route Verdict */
      var verdictLabel = "Likely Permitted Development";
      var verdictCls = "pill-pass";
      var verdictTone = "is-pass";
      var verdictTitle = "Standard Permitted Development Route";
      var verdictSummary = "";
      var certTip = "Lawful Development Certificate (LDC)";
      var seqTip = "Design -> LDC / Building Control -> Start";
      var leadMin = 6;
      var leadMax = 10;

      if (!anyWork) {
        verdictLabel = "Select Proposed Works";
        verdictCls = "pill";
        verdictTone = "is-neutral";
        verdictTitle = "Tick one or more work items to screen statutory routes";
        verdictSummary = "Choose at least one structural, extension, loft, glazing or MEP package on the left to evaluate planning, Party Wall and Building Regulations triggers.";
        certTip = "Select works first";
        seqTip = "Define project scope first";
        leadMin = 0;
        leadMax = 0;
      } else if (cListed) {
        verdictLabel = "Listed Building Consent Required";
        verdictCls = "pill-fail";
        verdictTone = "is-fail";
        if (jur === "us_irc") {
          verdictTitle = "Historic Preservation COA & Municipal Permit Required";
          verdictSummary = "Alterations to a listed historic property or designated US Historic District require a Certificate of Appropriateness (COA) from the local preservation board plus a full municipal building permit before any demolition or structural change.";
          certTip = "Historic Preservation COA + Building Permit";
          seqTip = "Heritage Design -> COA Review -> Municipal Permit";
        } else {
          verdictTitle = "Listed Building Consent" + (anyExternal ? " + Full Planning Permission" : " Required (Criminal Offence Without Consent)");
          verdictSummary = "Listed buildings hold zero Permitted Development rights for alterations affecting special architectural or historic interest, including internal load-bearing walls, extensions, dormers and invasive service chases. Submit a Heritage Impact Assessment alongside Listed Building Consent" + (anyExternal ? " and Householder Full Planning" : "") + ".";
          certTip = anyExternal ? "Listed Building Consent + Full Planning" : "Listed Building Consent (LBC)";
          seqTip = "Heritage Brief -> LBC / LPA -> Building Control";
        }
        leadMin = 14;
        leadMax = 24;
      } else if (jur === "us_irc") {
        verdictLabel = "Full Planning / Municipal Permit Required";
        verdictCls = "pill-warn";
        verdictTone = "is-warn";
        verdictTitle = "US Municipal Building & Trade Permits (IRC / Zoning)";
        verdictSummary = "US residential works are regulated locally via municipal zoning (setbacks, lot coverage, FAR) and building/trade permits under the adopted IRC, NEC, IPC and IECC." + (cArt4 ? " HOA architectural committee sign-off is also required before permit issue." : "") + (cCons ? " Local coastal, park or historic overlay rules may add design review." : "");
        certTip = cArt4 ? "Municipal Permit + HOA Architectural Approval" : "Municipal Plan Check & Building Permit";
        seqTip = "Plans & PE Stamp -> Zoning / Permit -> Inspections";
        leadMin = anyExternal ? 8 : 4;
        leadMax = anyExternal ? 16 : 8;
        if (cArt4 || cCons) {
          leadMin += 3;
          leadMax += 6;
        }
      } else if (isFlat && anyExternal) {
        verdictLabel = "Full Planning / Municipal Permit Required";
        verdictCls = "pill-warn";
        verdictTone = "is-warn";
        verdictTitle = "Full Planning Permission + Freeholder Licence to Alter";
        verdictSummary = "Flats and maisonettes do not benefit from UK GPDO Part 1 householder Permitted Development rights for extensions, loft conversions or conservatories. Submit a Full Planning application to the LPA and check your lease for formal freeholder Licence to Alter.";
        certTip = "Full Planning Application + Leasehold Licence";
        seqTip = "Freeholder Check -> Full Planning -> Building Control";
        leadMin = 12;
        leadMax = 18;
      } else if (cArt4 && anyExternal) {
        verdictLabel = "Full Planning / Municipal Permit Required";
        verdictCls = "pill-warn";
        verdictTone = "is-warn";
        verdictTitle = "Full Planning Required (Article 4 Direction Active)";
        verdictSummary = "An Article 4 Direction withdraws specific Permitted Development rights locally. Confirm the exact wording of the Direction with your LPA and submit a Householder Full Planning application before starting external alterations.";
        certTip = "Householder Full Planning Application";
        seqTip = "Verify Article 4 -> Full Planning -> Building Control";
        leadMin = 10;
        leadMax = 16;
      } else if (jur === "uk_england") {
        var needsFullEng = false;
        var needsPriorEng = false;
        var reasonsEng = [];

        if (cCons && wLoft) {
          needsFullEng = true;
          reasonsEng.push("roof enlargements and dormers are excluded from Class B Permitted Development on Article 2(3) land (Conservation Area / AONB / National Park)");
        }
        if (hasExtSlider && extDepth > paExtLimit) {
          needsFullEng = true;
          reasonsEng.push("rear depth (" + extDepth.toFixed(1) + " m) exceeds the " + paExtLimit.toFixed(1) + " m England GPDO Class A maximum for a " + PROP_LABELS[prop].toLowerCase());
        } else if (hasExtSlider && extDepth > stdExtLimit) {
          if (cCons) {
            needsFullEng = true;
            reasonsEng.push("Larger Home Extension Prior Approval (" + stdExtLimit.toFixed(1) + " to " + paExtLimit.toFixed(1) + " m) is not available on Article 2(3) Conservation Area / AONB land");
          } else {
            needsPriorEng = true;
            reasonsEng.push("rear depth (" + extDepth.toFixed(1) + " m) sits in the England GPDO Class A.1(g) Larger Home Extension band (" + stdExtLimit.toFixed(1) + " to " + paExtLimit.toFixed(1) + " m)");
          }
        }
        if (wLoft && loftVol > loftLimit) {
          needsFullEng = true;
          reasonsEng.push("added loft volume (" + Math.round(loftVol) + " m3) exceeds the Class B cap of " + loftLimit + " m3");
        }

        if (needsFullEng) {
          verdictLabel = "Full Planning / Municipal Permit Required";
          verdictCls = "pill-warn";
          verdictTone = "is-warn";
          verdictTitle = "Householder Full Planning Application Required";
          verdictSummary = "Full Planning Permission is triggered because " + reasonsEng.join("; ") + ". Allow 8 weeks statutory LPA determination after validation plus pre-submission design.";
          certTip = "Householder Full Planning Application (8-week target)";
          seqTip = "Measured CAD -> Full Planning -> Building Control";
          leadMin = 10;
          leadMax = 16;
        } else if (needsPriorEng) {
          verdictLabel = "Prior Approval (42-day scheme)";
          verdictCls = "pill-warn";
          verdictTone = "is-warn";
          verdictTitle = "Larger Home Extension Prior Approval (42-Day Neighbour Scheme)";
          verdictSummary = "Your " + extDepth.toFixed(1) + " m rear projection qualifies for the England 42-day Prior Approval Neighbour Consultation Scheme (" + stdExtLimit.toFixed(1) + " to " + paExtLimit.toFixed(1) + " m for a " + PROP_LABELS[prop].toLowerCase() + "). The LPA notifies adjoining neighbours for 21 days; if no valid objection triggers refusal, Prior Approval is granted within 42 days.";
          certTip = "Prior Approval Notice (Class A.1(g), 42 days)";
          seqTip = "Drawings -> 42-Day Prior Approval -> Building Control";
          leadMin = 8;
          leadMax = 12;
        } else {
          verdictLabel = "Likely Permitted Development";
          verdictCls = "pill-pass";
          verdictTone = "is-pass";
          verdictTitle = anyExternal ? "Likely Permitted Development (GPDO Part 1)" : "Internal Works (Planning Normally Not Required)";
          if (!anyExternal) {
            verdictSummary = "Internal structural alterations, kitchen/bathroom refits and rewiring on an unlisted dwelling normally do not require planning permission, though Building Regulations sign-off" + (isFlat ? " and freeholder Licence to Alter" : "") + " remain mandatory.";
            certTip = isFlat ? "Building Control + Leasehold Licence to Alter" : "Building Control Full Plans / Notice";
            seqTip = "Structural / MEP Design -> Building Control -> Start";
            leadMin = 4;
            leadMax = 8;
          } else {
            verdictSummary = "Proposed dimensions fall inside standard England GPDO limits (rear depth <= " + stdExtLimit.toFixed(1) + " m" + (wLoft ? ", loft volume <= " + loftLimit + " m3" : "") + "), assuming no previous extensions exhaust the 50% curtilage allowance, eaves stay <= 3.0 m within 2 m of a boundary, and external materials match." + (cCons ? " Note: in a Conservation Area, no exterior cladding or side extensions are permitted under PD." : "");
            certTip = "Optional Lawful Development Certificate (LDC, ~8 wks)";
            seqTip = "CAD -> Optional LDC + Building Control -> Start";
            leadMin = 6;
            leadMax = 10;
          }
        }
      } else {
        /* Scotland and Wales / NI */
        var isScotland = jur === "uk_scotland";
        var needsFullDev = false;
        var reasonsDev = [];
        if (cCons && anyExternal) {
          needsFullDev = true;
          reasonsDev.push((isScotland ? "Scottish" : "Wales / NI") + " Conservation Area / National Park restrictions remove most householder PD rights for extensions and roof alterations");
        }
        if (hasExtSlider && extDepth > stdExtLimit) {
          needsFullDev = true;
          reasonsDev.push("rear extension depth (" + extDepth.toFixed(1) + " m) exceeds the " + stdExtLimit.toFixed(1) + " m single-storey PD limit (no England-style 42-day Prior Approval scheme applies)");
        }
        if (wLoft && (isScotland || loftVol > loftLimit)) {
          needsFullDev = true;
          reasonsDev.push(isScotland ? "dormer / roof enlargements in Scotland commonly require Householder Planning Permission alongside a Building Warrant" : "added loft volume (" + Math.round(loftVol) + " m3) exceeds the " + loftLimit + " m3 Class B cap");
        }

        if (needsFullDev) {
          verdictLabel = "Full Planning / Municipal Permit Required";
          verdictCls = "pill-warn";
          verdictTone = "is-warn";
          verdictTitle = (isScotland ? "Scottish Householder Planning + Building Warrant" : "Householder Full Planning Application Required");
          verdictSummary = "Full Planning Permission is indicated because " + reasonsDev.join("; ") + "." + (isScotland ? " In Scotland, a Building Warrant must also be formally granted before starting any structural, extension or drainage work." : "");
          certTip = isScotland ? "Householder Planning + Mandatory Building Warrant" : "Householder Full Planning Application";
          seqTip = isScotland ? "Design -> Planning + Building Warrant -> Start" : "Design -> Full Planning -> Building Control";
          leadMin = isScotland ? 12 : 10;
          leadMax = isScotland ? 20 : 16;
        } else {
          verdictLabel = "Likely Permitted Development";
          verdictCls = "pill-pass";
          verdictTone = "is-pass";
          verdictTitle = isScotland ? "Likely Permitted Development (Building Warrant Still Mandatory)" : "Likely Permitted Development";
          verdictSummary = (anyExternal
            ? "Works appear within standard " + (isScotland ? "Scottish" : "Wales / NI") + " householder PD limits (<= " + stdExtLimit.toFixed(1) + " m rear projection)."
            : "Internal works on an unlisted property normally do not require planning permission.") +
            (isScotland ? " Crucial Scotland rule: unlike England's Building Notice, you MUST obtain a granted Scottish Building Warrant before starting structural or extension works on site." : " Apply for a Certificate of Lawfulness for clean resale records.");
          certTip = isScotland ? "Scottish Building Warrant (Required Before Start)" : "Certificate of Lawfulness + Building Control";
          seqTip = isScotland ? "Drawings -> Building Warrant Approval -> Start" : "Design -> Building Control -> Start";
          leadMin = isScotland ? 10 : 6;
          leadMax = isScotland ? 16 : 10;
        }
      }

      /* 2. Party Wall etc. Act 1996 Status */
      var pwPillText = "Not triggered";
      var pwPillCls = "pill-pass";
      var pwShort = "Not triggered";
      var pwNote = "";
      var pwExtraWeeksMax = 0;

      if (jur === "uk_scotland" || jur === "us_irc") {
        pwPillText = "N/A in Scotland or US";
        pwPillCls = "pill";
        pwShort = "N/A (Jurisdiction)";
        pwNote = jur === "uk_scotland"
          ? "The Party Wall etc. Act 1996 applies only in England and Wales, not Scotland. Check Scottish title deeds, common-law mutual wall rights and your Building Warrant neighbour notifications instead."
          : "The UK Party Wall etc. Act 1996 does not apply in the US. Check local municipal zoning setbacks, HOA CC&Rs, and any state/city underpinning or right-of-entry agreements (for example NYC DOB TPPN / adjoining-owner access).";
      } else {
        var walesNiCaveat = jur === "uk_wales_ni" ? " (Note: the Act applies in Wales, not Northern Ireland.)" : "";
        if (cPartyWall && cExcavation) {
          pwPillText = "Triggered: 2 months notice (Sec 2) + 1 month (Sec 6)";
          pwPillCls = "pill-fail";
          pwShort = "Sec 2 (2m) + Sec 6 (1m)";
          pwNote = "Both Section 2 (cutting into a shared party wall for steel beam padstones / loft steels: minimum 2 months written notice) and Section 6 (excavating foundations within 3 m deeper than neighbour footings: minimum 1 month notice) are triggered. Serve formal written notices early; if an adjoining owner dissents (or fails to reply within 14 days), a surveyor Party Wall Award is required before notifiable work begins." + walesNiCaveat;
          pwExtraWeeksMax = 6;
          leadMin = Math.max(leadMin, 9);
        } else if (cPartyWall) {
          pwPillText = "Triggered: 2 months notice (Sec 2)";
          pwPillCls = "pill-fail";
          pwShort = "2 months (Sec 2)";
          pwNote = "Cutting pockets for steel beam padstones, inserting flashings or removing chimney breasts on a shared party wall triggers Section 2 of the Party Wall etc. Act 1996 (minimum 2 months written notice before starting notifiable works). Neighbours have 14 days to consent or dissent to a Party Wall Award." + walesNiCaveat;
          pwExtraWeeksMax = 6;
          leadMin = Math.max(leadMin, 9);
        } else if (cExcavation) {
          pwPillText = "Triggered: 1 month notice (Sec 6)";
          pwPillCls = "pill-warn";
          pwShort = "1 month (Sec 6)";
          pwNote = "Excavating extension foundations within 3 m of a neighbour's building to a deeper level (or within 6 m intersecting a 45-degree plane) triggers Section 6 of the Party Wall etc. Act 1996 (minimum 1 month written notice accompanied by foundation section drawings)." + walesNiCaveat;
          pwExtraWeeksMax = 4;
          leadMin = Math.max(leadMin, 6);
        } else if ((wWall || wExt || wLoft) && !isDetached) {
          pwPillText = "Check boundary / party wall (Sec 1 or Sec 2)";
          pwPillCls = "pill-warn";
          pwShort = "Check Sec 1 / Sec 2";
          pwNote = "Because this is a " + PROP_LABELS[prop].toLowerCase() + ", verify whether your structural engineer's beam padstones bear on the shared party wall (Sec 2: 2 months notice) or whether an extension wall sits on the boundary line (Sec 1: 1 month notice) before assuming zero Party Wall notice." + walesNiCaveat;
        } else {
          pwPillText = "Not triggered";
          pwPillCls = "pill-pass";
          pwShort = "Not triggered";
          pwNote = "No shared party wall cutting or adjacent deep excavation selected. Confirm exact boundary footing distances with your structural engineer before trenching." + walesNiCaveat;
        }
      }

      if (anyWork && pwExtraWeeksMax > 0) {
        leadMax += pwExtraWeeksMax;
      }

      /* 3. Building Regulations / Code Triggers */
      var regBadges = [];
      var regItems = [];
      var isUS = jur === "us_irc";
      if (isUS) {
        if (wWall || wExt || wLoft || wCons) {
          regBadges.push("IRC Structure & Egress");
          regItems.push("IRC (International Residential Code): structural beam/header sizing (PE stamp where required), lateral bracing, loft stair geometry and bedroom egress windows.");
        }
        if (wMep || wExt || wLoft || wWall) {
          regBadges.push("NEC (NFPA 70)");
          regItems.push("NEC Electrical Permit: GFCI/AFCI branch circuits, bathroom wet-location luminaires, dedicated kitchen appliance circuits and panel load check.");
        }
        if (wMep || wExt) {
          regBadges.push("IPC Plumbing");
          regItems.push("IPC Plumbing & Mechanical: DWV drain slopes (1/4 in per ft), venting, backflow prevention and ASHRAE 62.2 bath/kitchen exhaust ducting.");
        }
        if (wExt || wLoft || wCons) {
          regBadges.push("IECC Energy");
          regItems.push("IECC Thermal Envelope: climate-zone roof/wall R-values, glazing U-factor/SHGC and air-sealing inspection.");
        }
      } else {
        var scotPrefix = jur === "uk_scotland" ? "Scottish Technical Handbook / " : "";
        if (wWall || wExt || wLoft || wCons) {
          regBadges.push("Part A Structure");
          regItems.push(scotPrefix + "Part A (Structure): chartered structural engineer calculations for steel beams, padstones, foundations, roof rafters and lateral stability.");
        }
        if (wWall || wLoft || wExt) {
          regBadges.push("Part B Fire");
          regItems.push(scotPrefix + "Part B (Fire Safety): 30-min fire protection to structural steelwork, interlinked mains smoke/heat alarms and protected escape stair for 3-storey lofts.");
        }
        if (wExt || wCons) {
          regBadges.push("Part C & H Drainage");
          regItems.push(scotPrefix + "Part C (Moisture) & Part H (Drainage): damp-proof courses, surface water soakaways and Water Authority Build-Over Agreement if within 3 m of a public sewer.");
        }
        if (wMep || wExt || wLoft || wCons) {
          regBadges.push("Part F Ventilation");
          regItems.push(scotPrefix + "Part F (Ventilation): 30 l/s hob extract, 15 l/s bathroom extract, background trickle vents and Part O overheating check for high-glazing extensions.");
        }
        if (wExt || wLoft || wCons || wMep) {
          regBadges.push("Part L Thermal");
          regItems.push(scotPrefix + "Part L (Conservation of Fuel & Power): upgraded wall/roof/floor U-values, glazing solar control (low-g) and commissioning records.");
        }
        if (wMep || wWall || wExt || wLoft) {
          regBadges.push("Part P Electrical");
          regItems.push(scotPrefix + "Part P (Electrical Safety / BS 7671): notifiable new circuits, consumer unit changes and bathroom wet zones certified by a registered Part P electrician.");
        }
      }

      /* 4. Paint DOM */
      if (csVerdictCard) {
        csVerdictCard.className = "consents-verdict-card " + verdictTone;
      }
      if (csVerdictPill) {
        csVerdictPill.textContent = verdictLabel;
        csVerdictPill.className = "pill " + verdictCls;
      }
      if (csVerdictTitle) csVerdictTitle.textContent = verdictTitle;
      if (csVerdictSummary) csVerdictSummary.textContent = verdictSummary;
      if (csOutLeadTime) {
        csOutLeadTime.textContent = anyWork ? (leadMin + " to " + leadMax + " weeks") : "0 weeks";
      }
      if (csOutLeadSub) {
        csOutLeadSub.textContent = pwExtraWeeksMax > 0 ? "Incl. Party Wall / award buffer" : "Estimated statutory lead time";
      }
      if (csOutPwShort) csOutPwShort.textContent = pwShort;
      if (csOutPwSub) csOutPwSub.textContent = isUS ? "US boundary / HOA checks" : "Party Wall etc. Act 1996";
      if (csOutRegCount) {
        csOutRegCount.textContent = regBadges.length + (isUS ? (regBadges.length === 1 ? " Code" : " Codes") : (regBadges.length === 1 ? " Part" : " Parts"));
      }
      if (csOutRegSub) csOutRegSub.textContent = isUS ? "IRC / NEC / IPC / IECC" : (jur === "uk_scotland" ? "Scottish Building Warrant" : "Building Regulations triggers");

      if (csPwPill) {
        csPwPill.innerHTML = '<span class="pill ' + pwPillCls + '">' + escCsHtml(pwPillText) + "</span>";
      }
      if (csCertTip) csCertTip.textContent = certTip;
      if (csSeqTip) csSeqTip.textContent = seqTip;
      if (csPwNote) csPwNote.textContent = pwNote;

      if (csRegsTitle) {
        csRegsTitle.textContent = isUS ? "US Building & Trade Code Triggers" : (jur === "uk_scotland" ? "Scottish Building Warrant & Technical Standards" : "UK Building Regulations Triggers");
      }
      if (csRegsAuth) {
        csRegsAuth.textContent = isUS ? "Local Building Dept" : (jur === "uk_scotland" ? "Local Authority Verifier" : "Building Control / RBCA");
      }
      if (csRegBadges) {
        csRegBadges.innerHTML = regBadges.length
          ? regBadges.map(function (b) { return '<span class="pill">' + escCsHtml(b) + "</span>"; }).join("")
          : '<span class="pill">None selected</span>';
      }
      if (csRegList) {
        csRegList.innerHTML = regItems.length
          ? regItems.map(function (item) { return "<li>" + escCsHtml(item) + "</li>"; }).join("")
          : "<li>Select one or more renovation works above to list applicable Building Regulations or code parts.</li>";
      }

      /* 5. Copyable Architect / LPA Pre-Brief */
      if (csBriefOut) {
        var constraintsList = [];
        if (cListed) constraintsList.push("Listed building / Historic district");
        if (cCons) constraintsList.push("Conservation Area / AONB / National Park");
        if (cArt4) constraintsList.push("Article 4 Direction / HOA review");
        if (cPartyWall) constraintsList.push("Cutting into shared party wall (beam padstones)");
        if (cExcavation) constraintsList.push("Excavating within 3 m of neighbour");

        var brief = [
          "ROOM BY ROOM STATUTORY CONSENTS PRE-BRIEF (PRE-SCREENING GUIDE ONLY, NOT LEGAL OR STATUTORY PLANNING ADVICE)",
          "Jurisdiction: " + JUR_LABELS[jur] + " | Property type: " + PROP_LABELS[prop],
          "Proposed works: " + (worksList.length ? worksList.join("; ") : "None selected"),
          "Site & boundary constraints: " + (constraintsList.length ? constraintsList.join("; ") : "None flagged"),
          "Indicated planning route: " + verdictLabel + " (" + certTip + ")",
          "Party Wall etc. Act 1996 status: " + pwPillText,
          "Building Regulations / Code triggers: " + (regBadges.length ? regBadges.join(", ") : "None"),
          "Estimated statutory lead time: " + (anyWork ? leadMin + " to " + leadMax + " weeks" : "N/A") + " (" + seqTip + ")",
          "Verification action: Please confirm property planning history (any removed PD rights or prior extensions), exact local LPA/municipal constraints, drainage build-over needs and formal fee schedule before we submit or start works."
        ];
        csBriefOut.textContent = brief.join("\n");
      }
    }

    consentsApp.addEventListener("input", updateConsents);
    consentsApp.addEventListener("change", updateConsents);
    updateConsents();
  }
})();
