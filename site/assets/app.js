/* Shared interactive behaviours for Room by Room static site. */
(function () {
  "use strict";

  /* Mobile navigation drawer */
  var navToggle = document.querySelector("[data-nav-toggle]");
  var navLinks = document.getElementById("primary-nav");
  if (navToggle && navLinks) {
    navToggle.addEventListener("click", function () {
      var expanded = navToggle.getAttribute("aria-expanded") === "true";
      navToggle.setAttribute("aria-expanded", String(!expanded));
      navLinks.classList.toggle("is-open", !expanded);
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && navLinks.classList.contains("is-open")) {
        navToggle.setAttribute("aria-expanded", "false");
        navLinks.classList.remove("is-open");
        navToggle.focus();
      }
    });
  }

  /* Clipboard copy buttons */
  function copyText(text, button) {
    function markCopied() {
      var original = button.dataset.label || button.textContent;
      button.dataset.label = original;
      button.textContent = "Copied";
      button.classList.add("copied");
      window.setTimeout(function () {
        button.textContent = original;
        button.classList.remove("copied");
      }, 1800);
    }

    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(markCopied).catch(function () {
        fallbackCopy(text, markCopied);
      });
    } else {
      fallbackCopy(text, markCopied);
    }
  }

  function fallbackCopy(text, done) {
    var area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    try {
      document.execCommand("copy");
      done();
    } catch (_err) {
      /* ignore */
    }
    document.body.removeChild(area);
  }

  document.addEventListener("click", function (event) {
    var btn = event.target.closest("[data-copy-target]");
    if (!btn) return;
    var targetId = btn.getAttribute("data-copy-target");
    var el = document.getElementById(targetId);
    if (!el) return;
    copyText(el.textContent.trim(), btn);
  });

  /* Quickstart / generic tabs */
  document.querySelectorAll("[data-tabs]").forEach(function (group) {
    var tabs = Array.prototype.slice.call(group.querySelectorAll('[role="tab"]'));
    var panels = Array.prototype.slice.call(group.querySelectorAll('[role="tabpanel"]'));

    function activate(tab) {
      tabs.forEach(function (t) {
        var selected = t === tab;
        t.setAttribute("aria-selected", String(selected));
        t.tabIndex = selected ? 0 : -1;
      });
      var target = tab.getAttribute("aria-controls");
      panels.forEach(function (p) {
        p.hidden = p.id !== target;
      });
    }

    tabs.forEach(function (tab, idx) {
      tab.addEventListener("click", function () {
        activate(tab);
      });
      tab.addEventListener("keydown", function (event) {
        if (event.key === "ArrowRight") {
          event.preventDefault();
          var next = tabs[(idx + 1) % tabs.length];
          next.focus();
          activate(next);
        } else if (event.key === "ArrowLeft") {
          event.preventDefault();
          var prev = tabs[(idx - 1 + tabs.length) % tabs.length];
          prev.focus();
          activate(prev);
        }
      });
    });
  });

  /* Reusable 2-image comparison sliders */
  function bindCompareSlider(slider) {
    var range = slider.querySelector(".compare-range");
    if (!range) return;
    function sync() {
      slider.style.setProperty("--pos", range.value + "%");
    }
    range.addEventListener("input", sync);
    range.addEventListener("change", sync);
    sync();
  }

  document.querySelectorAll("[data-compare]").forEach(bindCompareSlider);

  /* Hero 3-stage CAD / Blender / Verified AI interactive widget */
  document.querySelectorAll("[data-stage-widget]").forEach(function (widget) {
    var stages = {
      cad: {
        src: widget.dataset.cadSrc,
        alt: "FreeCAD parametric CAD view of the rebuilt Ryecroft conservatory with sliding doors and clearance envelopes",
        badge: "1. FreeCAD CAD",
        caption: "<strong>Stage 1: FreeCAD CAD</strong> · 1,540 mm clear sliding doorway, 130 mm clearance behind each armchair."
      },
      blender: {
        src: widget.dataset.blenderSrc,
        alt: "Blender 3D camera read-back of the furnished Ryecroft conservatory matching CAD within 0.005 mm",
        badge: "2. Blender 3D Camera",
        caption: "<strong>Stage 2: Blender 3D</strong> · 45 objects transferred within 0.005 mm; rattan chairs modelled at 740 x 790 x 820 mm."
      },
      photo: {
        src: widget.dataset.photoSrc,
        alt: "Verified AI concept photograph generated directly from the Blender camera with identical doors, chairs and garden",
        badge: "3. Verified AI Photo",
        caption: "<strong>Stage 3: Verified AI Photo</strong> · Generated from the Blender camera and checked back for doors, armchairs and garden."
      }
    };

    var pairs = [
      { left: "cad", right: "photo", label: "Pair: CAD vs AI Photo" },
      { left: "cad", right: "blender", label: "Pair: CAD vs Blender" },
      { left: "blender", right: "photo", label: "Pair: Blender vs AI Photo" }
    ];
    var pairIdx = 0;

    var beforeImg = widget.querySelector("[data-stage-before]");
    var afterImg = widget.querySelector("[data-stage-after]");
    var badgeLeft = widget.querySelector("[data-badge-left]");
    var badgeRight = widget.querySelector("[data-badge-right]");
    var captionEl = widget.querySelector("[data-stage-caption]");
    var pairBtn = widget.querySelector("[data-stage-pair]");
    var pills = Array.prototype.slice.call(widget.querySelectorAll("[data-stage-pick]"));

    function setActivePill(mode) {
      pills.forEach(function (p) {
        var active = p.getAttribute("data-stage-pick") === mode;
        p.classList.toggle("is-active", active);
        p.setAttribute("aria-pressed", String(active));
      });
    }

    function showSplit() {
      var pair = pairs[pairIdx];
      var left = stages[pair.left];
      var right = stages[pair.right];
      widget.classList.remove("single-mode");
      beforeImg.src = left.src;
      beforeImg.alt = left.alt;
      afterImg.src = right.src;
      afterImg.alt = right.alt;
      badgeLeft.textContent = left.badge;
      badgeRight.textContent = right.badge;
      captionEl.innerHTML = "<strong>Drag the slider</strong> to inspect " + left.badge + " against " + right.badge + " pixel for pixel.";
      if (pairBtn) {
        pairBtn.textContent = pair.label;
        pairBtn.hidden = false;
      }
      setActivePill("split");
    }

    function showSingle(key) {
      var item = stages[key];
      if (!item) return;
      widget.classList.add("single-mode");
      beforeImg.src = item.src;
      beforeImg.alt = item.alt;
      badgeLeft.textContent = item.badge;
      captionEl.innerHTML = item.caption;
      if (pairBtn) pairBtn.hidden = true;
      setActivePill(key);
    }

    pills.forEach(function (pill) {
      pill.addEventListener("click", function () {
        var pick = pill.getAttribute("data-stage-pick");
        if (pick === "split") {
          showSplit();
        } else {
          showSingle(pick);
        }
      });
    });

    if (pairBtn) {
      pairBtn.addEventListener("click", function () {
        pairIdx = (pairIdx + 1) % pairs.length;
        showSplit();
      });
    }

    showSplit();
  });

  /* Click-to-play YouTube privacy-enhanced facade + chapter buttons */
  document.querySelectorAll("[data-youtube-facade]").forEach(function (facade) {
    var videoId = facade.getAttribute("data-youtube-id");
    var title = facade.getAttribute("data-youtube-title") || "Room by Room film";

    function mountEmbed(startSeconds) {
      var startParam = startSeconds ? "&start=" + encodeURIComponent(String(startSeconds)) : "";
      var iframe = document.createElement("iframe");
      iframe.src = "https://www.youtube-nocookie.com/embed/" + encodeURIComponent(videoId) + "?autoplay=1&rel=0" + startParam;
      iframe.title = title;
      iframe.allow = "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture";
      iframe.allowFullscreen = true;
      facade.innerHTML = "";
      facade.appendChild(iframe);
    }

    var playBtn = facade.querySelector("[data-youtube-play]");
    if (playBtn) {
      playBtn.addEventListener("click", function () {
        mountEmbed(0);
      });
    }

    var scope = facade.closest("[data-film-section]") || document;
    scope.querySelectorAll("[data-chapter-start]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var secs = Number(btn.getAttribute("data-chapter-start")) || 0;
        mountEmbed(secs);
      });
    });
  });

  /* Orchard Fold Interactive 8,760-Hour Comfort Explorer */
  document.querySelectorAll("[data-orchard-explorer]").forEach(function (root) {
    var dataEl = document.getElementById("orchard-results-data");
    if (!dataEl) return;
    var results;
    try {
      results = JSON.parse(dataEl.textContent);
    } catch (_err) {
      return;
    }

    var notes = {
      "Original": "Baseline uninsulated glass roof and single-aspect ventilation. Summer peaks at 67.2 °C and only 11.5% of summer hours sit in the 18 to 26 °C band.",
      "External screens": "External screens protect the vertical walls, trimming peak heat to 55.2 °C, but the original glazed roof still causes 1,478 hot occupied hours.",
      "Cross ventilation": "Upgrading opposing vents from 2.5 to 6 ACH helps slightly, yet 1,547 hot hours remain while solar gain pours straight through the roof.",
      "Roof and glazing": "Replacing the glass roof with an insulated opaque roof (U=0.18) and solar-control glazing (g=0.40) cuts peak temperature by over 32 °C.",
      "Combined": "Roof, glazing, external screens and cross ventilation eliminate every hot hour above 26 °C, leaving 663 cold occupied hours in winter.",
      "All-season design": "Adding timed 04:00 preheating and a thermostatic fan coil meets the 95% target in every season (99.3% Winter, 100% Spring, Summer and Autumn).",
      "Smaller crowns": "Sensitivity check with smaller tree crowns: the all-season design still hits 99.3% in Winter and 100% across Spring, Summer and Autumn.",
      "Vents unavailable": "Sensitivity check with automated vents held closed: cooling load rises from 1 to 49 kWh/yr while comfort stays above 99% in all seasons."
    };

    var buttons = Array.prototype.slice.call(root.querySelectorAll("[data-case-key]"));
    var titleEl = root.querySelector("[data-exp-title]");
    var verdictEl = root.querySelector("[data-exp-verdict]");
    var noteEl = root.querySelector("[data-exp-note]");
    var kpiHot = root.querySelector("[data-kpi-hot]");
    var kpiCold = root.querySelector("[data-kpi-cold]");
    var kpiPeak = root.querySelector("[data-kpi-peak]");
    var kpiHeat = root.querySelector("[data-kpi-heat]");

    function renderCase(key) {
      var item = results[key];
      if (!item) return;

      buttons.forEach(function (b) {
        var active = b.getAttribute("data-case-key") === key;
        b.classList.toggle("is-active", active);
        b.setAttribute("aria-pressed", String(active));
      });

      if (titleEl) titleEl.textContent = key;
      if (noteEl) noteEl.textContent = notes[key] || "";
      if (kpiHot) kpiHot.textContent = item.hot_hours.toLocaleString("en-GB") + " h";
      if (kpiCold) kpiCold.textContent = item.cold_hours.toLocaleString("en-GB") + " h";
      if (kpiPeak) kpiPeak.textContent = item.peak_C.toFixed(1) + " °C";
      if (kpiHeat) kpiHeat.textContent = item.heating_kWh.toLocaleString("en-GB") + " kWh";

      var seasons = ["Winter", "Spring", "Summer", "Autumn"];
      var passed = 0;
      seasons.forEach(function (season) {
        var pct = item.in_band_pct[season];
        if (pct >= 95.0) passed += 1;
        var fill = root.querySelector('[data-season-bar="' + season + '"]');
        var label = root.querySelector('[data-season-val="' + season + '"]');
        if (fill) {
          fill.style.width = Math.max(2, Math.min(100, pct)) + "%";
          fill.classList.toggle("is-low", pct < 95.0);
        }
        if (label) {
          label.textContent = pct.toFixed(1) + "%";
        }
      });

      if (verdictEl) {
        if (passed === 4) {
          verdictEl.textContent = "Passes 95% target in all 4 seasons";
          verdictEl.className = "pill pill-pass";
        } else {
          verdictEl.textContent = "Meets target in " + passed + " of 4 seasons";
          verdictEl.className = "pill pill-fail";
        }
      }
    }

    buttons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        renderCase(btn.getAttribute("data-case-key"));
      });
    });

    renderCase("All-season design");
  });

  /* Guides search and category filter */
  document.querySelectorAll("[data-guides-filter]").forEach(function (section) {
    var searchInput = section.querySelector("[data-guide-search]");
    var filterBtns = Array.prototype.slice.call(section.querySelectorAll("[data-guide-cat]"));
    var cards = Array.prototype.slice.call(section.querySelectorAll("[data-guide-card]"));
    var countEl = section.querySelector("[data-guide-count]");
    var activeCat = "all";

    function applyFilter() {
      var query = searchInput ? searchInput.value.trim().toLowerCase() : "";
      var visible = 0;
      cards.forEach(function (card) {
        var cat = card.getAttribute("data-category") || "";
        var hay = (card.textContent || "").toLowerCase();
        var matchCat = activeCat === "all" || cat === activeCat;
        var matchText = !query || hay.indexOf(query) !== -1;
        var show = matchCat && matchText;
        card.hidden = !show;
        if (show) visible += 1;
      });
      if (countEl) {
        countEl.textContent = "Showing " + visible + " of " + cards.length + " guides";
      }
    }

    if (searchInput) {
      searchInput.addEventListener("input", applyFilter);
    }
    filterBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        activeCat = btn.getAttribute("data-guide-cat") || "all";
        filterBtns.forEach(function (b) {
          b.classList.toggle("is-active", b === btn);
          b.setAttribute("aria-pressed", String(b === btn));
        });
        applyFilter();
      });
    });
  });

  /* Live Interactive 3D Architectural Gallery switcher */
  document.querySelectorAll("[data-gallery-root]").forEach(function (root) {
    var manifestEl = document.getElementById("gallery-manifest-data");
    if (!manifestEl) return;
    var items;
    try {
      items = JSON.parse(manifestEl.textContent);
    } catch (_err) {
      return;
    }
    if (!Array.isArray(items) || !items.length) return;

    var bySlug = {};
    items.forEach(function (item) {
      bySlug[item.slug] = item;
    });

    var titleEl = document.getElementById("gal-title");
    var basisEl = document.getElementById("gal-basis");
    var scoreBadge = document.getElementById("gal-score-badge");
    var kpiLivability = document.getElementById("gal-kpi-livability");
    var kpiLivabilityMeta = document.getElementById("gal-kpi-livability-meta");
    var kpiArea = document.getElementById("gal-kpi-area");
    var kpiCost = document.getElementById("gal-kpi-cost");
    var kpiRooms = document.getElementById("gal-kpi-rooms");
    var kpiRoute = document.getElementById("gal-kpi-route");
    var marketPill = document.getElementById("gal-market-pill");
    var routesList = document.getElementById("gal-routes-list");
    var ergoCounts = document.getElementById("gal-ergo-counts");
    var ergoFindings = document.getElementById("gal-ergo-findings");
    var ergoCaveat = document.getElementById("gal-ergo-caveat");
    var iframeEl = document.getElementById("gallery-3d-frame");
    var cutawayImg = document.getElementById("gallery-cutaway-img");
    var svgImg = document.getElementById("gallery-2d-img");
    var ergoImg = document.getElementById("gallery-ergo-img");
    var open3d = document.getElementById("gal-open-3d");
    var openCutaway = document.getElementById("gal-open-cutaway");
    var open2d = document.getElementById("gal-open-2d");
    var openErgo = document.getElementById("gal-open-ergo");
    var dlIfc = document.getElementById("gal-dl-ifc");
    var ifcMeta = document.getElementById("gal-ifc-meta");
    var dlSpec = document.getElementById("gal-dl-spec");
    var dlCutaway = document.getElementById("gal-dl-cutaway");
    var dlSvg = document.getElementById("gal-dl-svg");
    var dlErgo = document.getElementById("gal-dl-ergo");
    var dlGltf = document.getElementById("gal-dl-gltf");
    var dlFreecad = document.getElementById("gal-dl-freecad");
    var dlBlender = document.getElementById("gal-dl-blender");

    var tab3d = document.getElementById("gal-tab-3d");
    var tabCutaway = document.getElementById("gal-tab-cutaway");
    var tab2d = document.getElementById("gal-tab-2d");
    var tabErgo = document.getElementById("gal-tab-ergo");
    var panel3d = document.getElementById("gal-panel-3d");
    var panelCutaway = document.getElementById("gal-panel-cutaway");
    var panel2d = document.getElementById("gal-panel-2d");
    var panelErgo = document.getElementById("gal-panel-ergo");

    var pills = Array.prototype.slice.call(document.querySelectorAll("[data-gallery-pick]"));

    function escHtml(text) {
      return String(text || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function setView(mode) {
      var target = mode === "cutaway" || mode === "2d" || mode === "ergo" ? mode : "3d";
      var mapping = [
        { key: "3d", tab: tab3d, panel: panel3d },
        { key: "cutaway", tab: tabCutaway, panel: panelCutaway },
        { key: "2d", tab: tab2d, panel: panel2d },
        { key: "ergo", tab: tabErgo, panel: panelErgo }
      ];
      mapping.forEach(function (entry) {
        var active = entry.key === target;
        if (entry.tab) {
          entry.tab.classList.toggle("is-active", active);
          entry.tab.setAttribute("aria-selected", String(active));
        }
        if (entry.panel) {
          entry.panel.hidden = !active;
        }
      });
    }

    if (tab3d) {
      tab3d.addEventListener("click", function () { setView("3d"); });
    }
    if (tabCutaway) {
      tabCutaway.addEventListener("click", function () { setView("cutaway"); });
    }
    if (tab2d) {
      tab2d.addEventListener("click", function () { setView("2d"); });
    }
    if (tabErgo) {
      tabErgo.addEventListener("click", function () { setView("ergo"); });
    }

    function scorePillClass(score, failCount) {
      if (score >= 90 && failCount === 0) return "pill-pass";
      if (score >= 75) return "pill-warn";
      return "pill-fail";
    }

    function selectModel(slug, scrollTop) {
      var item = bySlug[slug];
      if (!item) return;

      pills.forEach(function (btn) {
        var active = btn.getAttribute("data-gallery-pick") === slug;
        if (btn.classList.contains("gallery-pill")) {
          btn.classList.toggle("is-active", active);
          btn.setAttribute("aria-pressed", String(active));
        }
      });

      if (titleEl) titleEl.textContent = item.display_title;
      if (basisEl) basisEl.textContent = item.basis;
      var counts = item.ergonomics_summary_counts || {};
      var passN = Number(counts.pass || 0);
      var advN = Number(counts.advisory || 0);
      var failN = Number(counts.fail || 0);
      var naN = Number(counts.not_applicable || 0);
      var livScore = Number(item.livability_score || 0);
      var livKpi = item.livability_kpi || (livScore + " / 100");
      var livGrade = item.livability_grade || "";
      if (scoreBadge) {
        scoreBadge.textContent = "Livability: " + livKpi + (livGrade ? " · " + livGrade : "");
        scoreBadge.className = "pill " + scorePillClass(livScore, failN);
      }
      if (kpiLivability) kpiLivability.textContent = livKpi;
      if (kpiLivabilityMeta) {
        kpiLivabilityMeta.textContent = "Livability score · " + livGrade + " (" + passN + " pass, " + advN + " advisory, " + failN + " fail)";
      }
      if (kpiArea) kpiArea.textContent = item.total_area_formatted;
      if (kpiCost) kpiCost.textContent = item.total_cost_formatted;
      if (kpiRooms) kpiRooms.textContent = item.rooms_summary;
      if (kpiRoute) kpiRoute.textContent = item.route_kpi;
      if (marketPill) marketPill.textContent = item.market_badge;

      var cutRel = item.cutaway_rel || (slug + "/cutaway.webp");
      if (iframeEl) {
        iframeEl.src = slug + "/viewer_3d.html";
        iframeEl.title = "Interactive 3D architectural viewer for " + item.display_title;
      }
      if (cutawayImg) {
        cutawayImg.src = cutRel;
        cutawayImg.alt = "Blender 5.3 studio isometric cutaway render for " + item.display_title;
      }
      if (svgImg) {
        svgImg.src = slug + "/plan.svg";
        svgImg.alt = "Dimensioned 2D architectural SVG floor plan for " + item.display_title;
      }
      if (ergoImg) {
        ergoImg.src = slug + "/ergonomics.svg";
        ergoImg.alt = "Automated ergonomic and code pre-check scorecard SVG for " + item.display_title;
      }
      if (open3d) open3d.href = slug + "/viewer_3d.html";
      if (openCutaway) openCutaway.href = cutRel;
      if (open2d) open2d.href = slug + "/plan.svg";
      if (openErgo) openErgo.href = slug + "/ergonomics.svg";
      if (dlIfc) {
        var ifcFile = item.ifc_file || (slug + ".ifc");
        dlIfc.href = ifcFile;
        dlIfc.setAttribute("download", ifcFile);
      }
      if (ifcMeta && item.ifc_badge) {
        ifcMeta.innerHTML = "<strong>" + escHtml(item.ifc_badge) + "</strong> · Opens in FreeCAD BIM, Revit, ArchiCAD &amp; Bonsai (validated with IfcOpenShell).";
      }
      if (dlSpec) dlSpec.href = slug + "/house_spec.json";
      if (dlCutaway) {
        dlCutaway.href = cutRel;
        dlCutaway.setAttribute("download", slug + "-cutaway.webp");
      }
      if (dlSvg) dlSvg.href = slug + "/plan.svg";
      if (dlErgo) dlErgo.href = slug + "/ergonomics.svg";
      if (dlGltf) dlGltf.href = slug + "/scene.gltf";
      if (dlFreecad) dlFreecad.href = slug + "/build_freecad.py";
      if (dlBlender) dlBlender.href = slug + "/build_blender.py";

      if (ergoCounts) {
        ergoCounts.innerHTML =
          '<span class="pill pill-pass">' + passN + " Pass</span>" +
          '<span class="pill pill-warn">' + advN + " Advisory</span>" +
          '<span class="pill pill-fail">' + failN + " Fail</span>" +
          '<span class="pill">' + naN + " N/A</span>";
      }
      if (ergoCaveat && item.ergonomics_caveat) {
        ergoCaveat.textContent = item.ergonomics_caveat;
      }
      if (ergoFindings) {
        var checks = item.ergonomics_checks || [];
        if (!checks.length) {
          ergoFindings.innerHTML = '<div class="verdict-row"><span>No active ergonomic checks triggered</span><span class="pill">INFO</span></div>';
        } else {
          ergoFindings.innerHTML = checks.map(function (chk) {
            var st = chk.status || "pass";
            var cls = st === "pass" ? "pill-pass" : (st === "fail" ? "pill-fail" : "pill-warn");
            var tag = st === "pass" ? "PASS" : (st === "fail" ? "FAIL" : "ADVISORY");
            var measFmt = chk.measured_formatted || chk.measured_value || "n/a";
            var mmSuffix = "";
            if (typeof chk.measured_mm === "number" && chk.measured_mm > 0 && measFmt.toLowerCase().indexOf("mm") === -1) {
              mmSuffix = " (" + Math.round(chk.measured_mm).toLocaleString("en-GB") + " mm)";
            }
            return (
              '<article class="ergo-finding-card is-' + escHtml(st) + '">' +
              '<div class="ergo-finding-head">' +
              '<div><strong>' + escHtml(chk.title) + '</strong>' +
              '<div class="ergo-finding-target">Target: ' + escHtml(chk.target) + "</div></div>" +
              '<span class="pill ' + cls + '">' + tag + "</span>" +
              "</div>" +
              '<div class="ergo-finding-measure">Measured: <code>' + escHtml(measFmt + mmSuffix) + "</code></div>" +
              '<p class="ergo-finding-text">' + escHtml(chk.finding) + "</p>" +
              '<p class="ergo-finding-rec"><strong>Recommendation:</strong> ' + escHtml(chk.recommendation) + "</p>" +
              "</article>"
            );
          }).join("");
        }
      }

      if (routesList) {
        if (!item.routes || !item.routes.length) {
          routesList.innerHTML = '<div class="verdict-row"><span>No walking journeys defined</span><span class="pill">INFO</span></div>';
        } else {
          routesList.innerHTML = item.routes.map(function (r) {
            var cls = r.status === "fits" ? "pill-pass" : (r.status === "restricted" ? "pill-fail" : "pill-warn");
            var tag = r.status === "fits" ? "FITS" : (r.status === "restricted" ? "RESTRICTED" : "CHECK");
            var meta = r.tested_formatted && r.tested_formatted !== "not evaluated"
              ? "Tested <strong>" + escHtml(r.tested_formatted) + "</strong> vs " + escHtml(r.required_formatted) + " target" + (r.beside ? " · pinch beside " + escHtml(r.beside) : "")
              : "Target " + escHtml(r.required_formatted) + " clear (install Shapely for live evaluation)";
            return (
              '<div class="gallery-route-card">' +
              '<div class="gallery-route-head"><strong>' + escHtml(r.name) + '</strong><span class="pill ' + cls + '">' + tag + '</span></div>' +
              '<div class="gallery-route-meta">' + meta + '</div>' +
              '</div>'
            );
          }).join("");
        }
      }

      if (scrollTop) {
        root.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    }

    pills.forEach(function (btn) {
      btn.addEventListener("click", function () {
        var slug = btn.getAttribute("data-gallery-pick");
        var shouldScroll = btn.hasAttribute("data-gallery-scroll");
        selectModel(slug, shouldScroll);
      });
    });

    /* Support URL hash preselection e.g. /3d-gallery/#willow-terrace */
    var initialHash = (window.location.hash || "").replace(/^#/, "");
    if (initialHash && bySlug[initialHash]) {
      selectModel(initialHash, false);
    }
  });

  /* Lightweight hover/focus prefetch for instant internal page navigation */
  (function () {
    var conn = navigator.connection;
    if (conn && (conn.saveData || /2g/.test(conn.effectiveType || ""))) return;
    var prefetched = {};
    function maybePrefetch(event) {
      var link = event.target && event.target.closest ? event.target.closest("a[href]") : null;
      if (!link || link.hasAttribute("download")) return;
      var raw = link.getAttribute("href") || "";
      if (!raw || raw.charAt(0) === "#" || raw.indexOf("mailto:") === 0 || raw.indexOf("javascript:") === 0) return;
      var url;
      try {
        url = new URL(link.href, window.location.href);
      } catch (_e) {
        return;
      }
      if (url.origin !== window.location.origin) return;
      if (url.pathname === window.location.pathname) return;
      if (/\.(zip|ifc|mp4|pdf|fcstd|blend|gltf|json|csv|svg|png|jpe?g|webp|py|txt|xml)$/i.test(url.pathname)) return;
      var key = url.origin + url.pathname;
      if (prefetched[key]) return;
      prefetched[key] = true;
      var el = document.createElement("link");
      el.rel = "prefetch";
      el.as = "document";
      el.href = key;
      document.head.appendChild(el);
    }
    document.addEventListener("pointerenter", maybePrefetch, true);
    document.addEventListener("focusin", maybePrefetch, true);
  })();
})();
