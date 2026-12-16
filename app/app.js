/* Course concept graph: search a concept, see where it is taught, applied and
   required, and where it is used indirectly. Data: window.KBG_DATA from
   graph-data.js (written by graph/build_graph.py). Same rules as graph/query.py. */
(function () {
  "use strict";

  const D = window.KBG_DATA;
  const ROLES = ["TEACHES", "APPLIES", "REQUIRES"];
  const ROLE_TEXT = { TEACHES: "Teaches", APPLIES: "Applies", REQUIRES: "Requires", INDIRECT: "Indirect" };
  const STAGE_ORDER = [0, 9, 1, 2, 3, 4];
  const GROUP_ORDER = ["statistics", "econometrics", "data science", "programming", "mathematics",
                       "economics", "finance", "research"];
  const TRACK_SHORT = { "Advanced Economics and Finance": "Advanced", "Applied Economics and Finance": "Applied" };
  const DEFAULT_CONCEPT = "inferential_statistics";

  // ------------------------------------------------------------------ indexes
  const conceptById = new Map(D.concepts.map(c => [c.id, c]));
  const courseByCode = new Map(D.courses.map(c => [c.code, c]));
  const children = new Map(), users = new Map();
  for (const c of D.concepts) {
    for (const p of c.broader) { if (!children.has(p)) children.set(p, []); children.get(p).push(c.id); }
    for (const p of c.builds_on) { if (!users.has(p)) users.set(p, []); users.get(p).push(c.id); }
  }
  const linksByConcept = new Map(), linksByCourse = new Map();
  for (const l of D.links) {
    if (!linksByConcept.has(l.concept)) linksByConcept.set(l.concept, []);
    linksByConcept.get(l.concept).push(l);
    if (!linksByCourse.has(l.course)) linksByCourse.set(l.course, []);
    linksByCourse.get(l.course).push(l);
  }
  const leadsTo = new Map();
  for (const c of D.courses) for (const p of c.prerequisites) {
    if (!leadsTo.has(p)) leadsTo.set(p, []);
    leadsTo.get(p).push(c.code);
  }

  // ------------------------------------------------------------------ helpers
  function el(tag, props, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v === undefined || v === null || v === false) continue;
      if (k === "class") e.className = v;
      else if (k === "text") e.textContent = v;
      else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat(Infinity)) {
      if (kid === null || kid === undefined || kid === false) continue;
      e.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return e;
  }
  const stageLabel = s => D.stages[String(s)] || "";
  const isMandatory = c => c.type.startsWith("Mandatory");
  const trackShort = c => TRACK_SHORT[c.track] || "";
  const truncate = (s, n) => (s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s);
  // Two courses can share a title (one thesis per track): tell them apart in the graph.
  const titleCount = new Map();
  for (const c of D.courses) titleCount.set(c.title, (titleCount.get(c.title) || 0) + 1);
  const graphTitle = c => truncate(c.title, 58) + (titleCount.get(c.title) > 1 ? ` (${trackShort(c) || c.code})` : "");

  function narrower(id) {
    const out = [id], stack = [id];
    while (stack.length) {
      for (const ch of children.get(stack.pop()) || []) {
        if (!out.includes(ch)) { out.push(ch); stack.push(ch); }
      }
    }
    return out;
  }

  /** Concepts that build on anything in scope (up to 2 steps), with their narrower concepts. */
  function buildsOnIt(scope, hops = 2) {
    const found = new Set();
    let frontier = [...scope];
    for (let i = 0; i < hops; i++) {
      const next = [];
      for (const node of frontier) {
        for (const u of users.get(node) || []) {
          if (scope.includes(u) || found.has(u)) continue;
          for (const c of narrower(u)) {
            if (!scope.includes(c) && !found.has(c)) { found.add(c); next.push(c); }
          }
        }
      }
      frontier = next;
    }
    return [...found];
  }

  function courseOk(course, f) {
    if (f.track && !course.track.startsWith(f.track)) return false;
    if (f.dept && !course.departments.includes(f.dept)) return false;
    return true;
  }

  function whereUsed(conceptId, f) {
    const scope = narrower(conceptId);
    const direct = new Map();
    for (const cid of scope) {
      for (const l of linksByConcept.get(cid) || []) {
        const course = courseByCode.get(l.course);
        if (!course || !courseOk(course, f)) continue;
        if (!direct.has(l.course)) direct.set(l.course, { roles: {}, evidence: [], concepts: new Set() });
        const entry = direct.get(l.course);
        (entry.roles[l.role] = entry.roles[l.role] || new Set()).add(cid);
        entry.concepts.add(cid);
        for (const t of l.evidence) entry.evidence.push({ role: l.role, concept: cid, text: t });
      }
    }
    const indirect = new Map();
    if (f.indirect) {
      for (const cid of buildsOnIt(scope)) {
        for (const l of linksByConcept.get(cid) || []) {
          const course = courseByCode.get(l.course);
          if (!course || direct.has(l.course) || !courseOk(course, f)) continue;
          if (!indirect.has(l.course)) indirect.set(l.course, new Set());
          indirect.get(l.course).add(cid);
        }
      }
    }
    return { scope, direct, indirect };
  }

  function courseCount(conceptId) {
    return new Set(narrower(conceptId).flatMap(c => (linksByConcept.get(c) || []).map(l => l.course))).size;
  }

  // ------------------------------------------------------------------ search
  const names = new Map();
  for (const c of D.concepts) {
    names.set(c.label.toLowerCase(), c.id);
    names.set(c.id.replace(/_/g, " "), c.id);
    for (const a of c.aliases) if (!names.has(a.toLowerCase())) names.set(a.toLowerCase(), c.id);
  }
  function resolve(q) {
    q = q.trim().toLowerCase();
    if (!q) return null;
    if (names.has(q)) return names.get(q);
    if (names.has(q.replace(/s$/, ""))) return names.get(q.replace(/s$/, ""));
    const hits = [...names.keys()].filter(k => k.includes(q) || q.includes(k) && k.length > 3);
    hits.sort((a, b) => a.length - b.length);
    return hits.length ? names.get(hits[0]) : null;
  }

  // ------------------------------------------------------------------ state
  const $ = id => document.getElementById(id);
  const state = { concept: null, course: null, view: "concept" };
  const filters = () => ({ track: $("track").value, dept: $("dept").value, indirect: $("indirect").checked });

  function writeHash() {
    const p = new URLSearchParams();
    if (state.view === "course" && state.course) p.set("course", state.course);
    if (state.concept) p.set("concept", state.concept);
    if (state.view === "browse") p.set("view", "browse");
    const f = filters();
    if (f.track) p.set("track", f.track);
    if (f.dept) p.set("dept", f.dept);
    if (!f.indirect) p.set("indirect", "0");
    const h = "#" + p.toString();
    if (location.hash !== h) history.replaceState(null, "", h);
  }

  function readHash() {
    const p = new URLSearchParams(location.hash.slice(1));
    $("track").value = p.get("track") || "";
    $("dept").value = p.get("dept") || "";
    $("indirect").checked = p.get("indirect") !== "0";
    const concept = conceptById.has(p.get("concept")) ? p.get("concept") : null;
    const course = courseByCode.has(p.get("course")) ? p.get("course") : null;
    if (course) { state.concept = concept; showCourse(course, false); }
    else if (p.get("view") === "browse") { state.concept = concept; showBrowse(); }
    else showConcept(concept || DEFAULT_CONCEPT);
  }

  // ------------------------------------------------------------------ graph
  let cy = null;
  const css = name => getComputedStyle(document.querySelector(".viz-root")).getPropertyValue(name).trim();

  function graphStyle() {
    const ink = css("--text-primary"), ink2 = css("--text-secondary"), surface = css("--surface-1");
    return [
      { selector: "node", style: {
          "shape": "round-rectangle", "background-color": surface, "border-color": ink2, "border-width": 1.5,
          "label": "data(label)", "color": ink, "font-family": "system-ui, -apple-system, Segoe UI, sans-serif",
          "font-size": 11, "text-wrap": "wrap", "text-max-width": 150, "text-valign": "center", "text-halign": "center",
          "width": 172, "height": 48 } },
      { selector: "node.elective", style: { "border-style": "dashed" } },
      { selector: "node.concept", style: {
          "border-color": ink, "border-width": 2, "font-weight": 600, "font-size": 12, "width": 156, "height": 40 } },
      { selector: "node.concept.root", style: { "border-width": 3, "font-size": 13, "height": 48 } },
      { selector: "node.header", style: {
          "background-opacity": 0, "border-width": 0, "color": ink2, "font-size": 12, "font-weight": 600,
          "events": "no", "text-valign": "center", "height": 20 } },
      { selector: "node.selected", style: { "border-color": css("--focus"), "border-width": 3 } },
      { selector: "node.hover", style: { "border-width": 3 } },
      { selector: "edge", style: { "curve-style": "bezier", "width": 2, "opacity": 0.85, "line-cap": "round" } },
      { selector: "edge.TEACHES", style: { "line-color": css("--role-teaches"), "line-style": "solid" } },
      { selector: "edge.APPLIES", style: { "line-color": css("--role-applies"), "line-style": "dashed",
          "line-dash-pattern": [7, 4] } },
      { selector: "edge.REQUIRES", style: { "line-color": css("--role-requires"), "line-style": "dotted" } },
      { selector: "edge.INDIRECT", style: { "line-color": css("--role-indirect"), "line-style": "dashed",
          "width": 1, "line-dash-pattern": [3, 4], "opacity": 0.9 } },
      { selector: "edge.PREREQ", style: { "line-color": css("--axis"), "width": 1.5, "target-arrow-shape": "triangle",
          "target-arrow-color": css("--axis"), "arrow-scale": 0.9 } },
      { selector: ".faded", style: { "opacity": 0.12 } },
      { selector: "edge.lit", style: { "width": 3, "opacity": 1 } },
    ];
  }

  function ensureCy() {
    if (cy) return cy;
    cy = cytoscape({
      container: $("graph"), elements: [], style: graphStyle(), layout: { name: "preset" },
      minZoom: 0.2, maxZoom: 2.5, wheelSensitivity: 0.3, boxSelectionEnabled: false, autoungrabify: true,
    });
    cy.on("mouseover", "node, edge", e => { hover(e.target, true); showTip(e.target, e.originalEvent); });
    cy.on("mousemove", "node, edge", e => moveTip(e.originalEvent));
    cy.on("mouseout", "node, edge", e => { hover(e.target, false); hideTip(); });
    cy.on("tap", "node.course", e => { hideTip(); showCourse(e.target.data("code"), true); });
    cy.on("tap", "node.concept", e => { hideTip(); if (!e.target.hasClass("root")) showConcept(e.target.data("cid")); });
    const mq = matchMedia("(prefers-color-scheme: dark)");
    (mq.addEventListener ? mq.addEventListener("change", restyle) : mq.addListener(restyle));
    return cy;
  }
  function restyle() { if (cy) cy.style(graphStyle()); }

  function hover(target, on) {
    if (!cy) return;
    if (!on) { cy.elements().removeClass("faded lit hover"); return; }
    if (target.isNode()) {
      const keep = target.closedNeighborhood().add(cy.nodes(".header"));
      cy.elements().not(keep).addClass("faded");
      target.addClass("hover");
      target.connectedEdges().addClass("lit");
    } else {
      cy.elements().not(target.connectedNodes().add(target).add(cy.nodes(".header"))).addClass("faded");
      target.addClass("lit");
    }
  }

  function setGraph(elements, title) {
    ensureCy();
    $("graph-title").textContent = title;
    cy.elements().remove();
    cy.add(elements);
    cy.layout({ name: "preset" }).run();
    cy.fit(undefined, 28);
  }

  function courseNode(code, x, y, extra) {
    const c = courseByCode.get(code);
    return { group: "nodes", classes: "course" + (isMandatory(c) ? "" : " elective") + (extra || ""),
             data: { id: "course:" + code, code, label: graphTitle(c) }, position: { x, y } };
  }
  function conceptNode(cid, x, y, extra) {
    return { group: "nodes", classes: "concept" + (extra || ""),
             data: { id: "concept:" + cid, cid, label: conceptById.get(cid).label }, position: { x, y } };
  }
  function headerNode(id, label, x, y) {
    return { group: "nodes", classes: "header", data: { id: "header:" + id, label }, position: { x, y } };
  }
  const sortCourses = codes => codes.sort((a, b) => {
    const A = courseByCode.get(a), B = courseByCode.get(b);
    return (isMandatory(B) - isMandatory(A)) || A.code.localeCompare(B.code);
  });

  function conceptGraph(conceptId, res) {
    const COL = 215, X0 = 0;
    const els = [];
    const shownConcepts = [conceptId, ...res.scope.slice(1).filter(c =>
      [...res.direct.values()].some(e => e.concepts.has(c)))];
    const byStage = new Map();
    for (const code of [...res.direct.keys(), ...res.indirect.keys()]) {
      const s = courseByCode.get(code).stage;
      if (!byStage.has(s)) byStage.set(s, []);
      byStage.get(s).push(code);
    }
    const stages = STAGE_ORDER.filter(s => byStage.has(s));
    const tallest = Math.max(shownConcepts.length * 0.8, ...stages.map(s => byStage.get(s).length), 1);
    // Spread rows to use the card's height when there are few courses per column.
    const box = $("graph").getBoundingClientRect();
    const fitRow = ((stages.length + 1) * COL) * (box.height / Math.max(box.width, 1)) / (tallest + 1.5);
    const ROW = Math.min(90, Math.max(58, fitRow));
    const top = -((tallest - 1) * ROW) / 2;

    els.push(headerNode("concepts", "Concept", X0, top - 62));
    shownConcepts.forEach((cid, i) => {
      const y = -((shownConcepts.length - 1) * ROW * 0.8) / 2 + i * ROW * 0.8;
      els.push(conceptNode(cid, X0, y, cid === conceptId ? " root" : ""));
    });
    stages.forEach((s, ci) => {
      const x = X0 + (ci + 1) * COL;
      const codes = sortCourses(byStage.get(s));
      els.push(headerNode("s" + s, stageLabel(s), x, top - 62));
      const start = -((codes.length - 1) * ROW) / 2;
      codes.forEach((code, i) => els.push(courseNode(code, x, start + i * ROW)));
    });
    for (const [code, entry] of res.direct) {
      for (const role of ROLES) {
        for (const cid of entry.roles[role] || []) {
          const src = shownConcepts.includes(cid) ? cid : conceptId;
          els.push({ group: "edges", classes: role,
                     data: { id: `e:${src}:${code}:${role}`, source: "concept:" + src, target: "course:" + code,
                             role, concept: cid } });
        }
      }
    }
    for (const [code, via] of res.indirect) {
      els.push({ group: "edges", classes: "INDIRECT",
                 data: { id: `e:${conceptId}:${code}:INDIRECT`, source: "concept:" + conceptId, target: "course:" + code,
                         role: "INDIRECT", via: [...via] } });
    }
    // de-duplicate edges that collapsed onto the same source
    const seen = new Set();
    return els.filter(e => e.group !== "edges" || (!seen.has(e.data.id) && seen.add(e.data.id)));
  }

  function courseGraph(code) {
    const course = courseByCode.get(code);
    const els = [courseNode(code, 0, 0, " selected")];
    const links = linksByCourse.get(code) || [];
    const required = [...new Set(links.filter(l => l.role === "REQUIRES").map(l => l.concept))];
    const covered = [...new Set(links.filter(l => l.role !== "REQUIRES").map(l => l.concept))];
    const column = (ids, x, make) => ids.forEach((id, i) => els.push(make(id, x, -((ids.length - 1) * 52) / 2 + i * 52)));
    const prereqs = course.prerequisites, next = leadsTo.get(code) || [];
    const height = Math.max(required.length, covered.length, 1) * 52;
    const top = -height / 2 - 40;
    if (prereqs.length) { els.push(headerNode("pre", "Earlier course", -560, top)); column(prereqs, -560, (c, x, y) => courseNode(c, x, y)); }
    els.push(headerNode("req", "Expects you to know", -280, top));
    column(required, -280, (c, x, y) => conceptNode(c, x, y));
    els.push(headerNode("cov", "Teaches or applies", 280, top));
    column(covered, 280, (c, x, y) => conceptNode(c, x, y));
    if (next.length) { els.push(headerNode("next", "Later course", 560, top)); column(next, 560, (c, x, y) => courseNode(c, x, y)); }
    for (const l of links) {
      const src = l.role === "REQUIRES" ? "concept:" + l.concept : "course:" + code;
      const tgt = l.role === "REQUIRES" ? "course:" + code : "concept:" + l.concept;
      els.push({ group: "edges", classes: l.role,
                 data: { id: `c:${l.concept}:${l.role}`, source: src, target: tgt, role: l.role, concept: l.concept } });
    }
    for (const p of prereqs) els.push({ group: "edges", classes: "PREREQ", data: { id: "p:" + p, source: "course:" + p, target: "course:" + code, role: "PREREQ" } });
    for (const n of next) els.push({ group: "edges", classes: "PREREQ", data: { id: "n:" + n, source: "course:" + code, target: "course:" + n, role: "PREREQ" } });
    return els;
  }

  // ------------------------------------------------------------------ tooltip
  const tip = $("tooltip");
  function showTip(target, ev) {
    if (target.hasClass && target.hasClass("header")) return;
    tip.replaceChildren();
    if (target.isNode()) {
      if (target.hasClass("course")) {
        const c = courseByCode.get(target.data("code"));
        tip.append(el("strong", { text: c.title }),
                   el("div", { class: "muted", text: [c.code, stageLabel(c.stage), isMandatory(c) ? "Mandatory" : "Elective",
                                                      trackShort(c), c.departments.join(", ")].filter(Boolean).join(" · ") }));
      } else {
        const cid = target.data("cid");
        tip.append(el("strong", { text: conceptById.get(cid).label }),
                   el("div", { class: "muted", text: `${courseCount(cid)} courses · click to search` }));
      }
    } else {
      const d = target.data();
      if (d.role === "PREREQ") return;
      const course = courseByCode.get(target.target().data("code") || target.source().data("code"));
      const head = d.role === "INDIRECT"
        ? `Uses ${d.via.map(v => conceptById.get(v).label).join(", ")}`
        : `${ROLE_TEXT[d.role]} ${conceptById.get(d.concept).label}`;
      tip.append(el("strong", { text: head }), el("div", { class: "muted", text: course ? course.title : "" }));
      const link = d.role !== "INDIRECT" && (linksByCourse.get(course.code) || [])
        .find(l => l.concept === d.concept && l.role === d.role);
      if (link && link.evidence[0]) tip.append(el("div", { text: "“" + truncate(link.evidence[0], 220) + "”" }));
    }
    tip.hidden = false;
    moveTip(ev);
  }
  function moveTip(ev) {
    if (tip.hidden || !ev) return;
    const pad = 14, w = tip.offsetWidth, h = tip.offsetHeight;
    let x = ev.clientX + pad, y = ev.clientY + pad;
    if (x + w > innerWidth - 8) x = ev.clientX - w - pad;
    if (y + h > innerHeight - 8) y = ev.clientY - h - pad;
    tip.style.left = x + "px"; tip.style.top = y + "px";
  }
  function hideTip() { tip.hidden = true; }

  // ------------------------------------------------------------------ panels
  const panel = $("panel");
  /** Replace the panel's content; accepts nested arrays and skips null/false. */
  function setPanel(...kids) {
    panel.replaceChildren(...kids.flat(Infinity).filter(k => k !== null && k !== undefined && k !== false));
  }

  function metaText(c) {
    return [isMandatory(c) ? "Mandatory" : "Elective", trackShort(c), c.departments.join(", "),
            c.ects ? c.ects + " ECTS" : "", c.start_time].filter(Boolean).join(" · ");
  }

  function roleRow(role, text) {
    return el("li", { class: "role-row" }, el("span", { class: "role-tag " + role, text: ROLE_TEXT[role] }), el("span", { text }));
  }

  function courseCard(code, rows, evidence) {
    const c = courseByCode.get(code);
    const card = el("li", { class: "course-card" + (isMandatory(c) ? "" : " elective"), "data-code": code,
                            onmouseenter: () => { const n = cy && cy.getElementById("course:" + code); if (n && n.length) hover(n, true); },
                            onmouseleave: () => hover(null, false) },
      el("div", { class: "course-head" },
        el("button", { type: "button", class: "course-name", text: c.title, onclick: () => showCourse(code, true) }),
        el("span", { class: "course-meta", text: c.code })),
      el("div", { class: "course-meta", text: metaText(c) }),
      el("ul", { class: "roles" }, rows));
    if (evidence && evidence.length) {
      const seen = new Set();
      card.append(el("details", { class: "evidence" }, el("summary", { text: "Why this link?" }),
        el("ul", {}, evidence.filter(e => !seen.has(e.text) && seen.add(e.text))
          .map(e => el("li", {}, el("span", { class: "muted", text: `${ROLE_TEXT[e.role]} ${conceptById.get(e.concept).label}: ` }), e.text)))));
    }
    return card;
  }

  function groupByStage(codes) {
    const m = new Map();
    for (const code of codes) {
      const s = courseByCode.get(code).stage;
      if (!m.has(s)) m.set(s, []);
      m.get(s).push(code);
    }
    return STAGE_ORDER.filter(s => m.has(s)).map(s => [s, sortCourses(m.get(s))]);
  }

  function showConcept(conceptId) {
    state.concept = conceptId; state.view = "concept"; state.course = null;
    const concept = conceptById.get(conceptId);
    $("search").value = concept.label;
    const f = filters();
    const res = whereUsed(conceptId, f);
    setGraph(conceptGraph(conceptId, res), `Pathway: ${concept.label}`);

    const count = r => [...res.direct.values()].filter(e => e.roles[r]).length;
    setPanel(
      el("div", { class: "panel-title" }, el("h2", { text: concept.label })),
      res.scope.length > 1 ? el("p", { class: "includes", text: "Includes " + res.scope.slice(1).map(c => conceptById.get(c).label).join(", ") }) : null,
      res.direct.size
        ? el("p", { class: "summary", text: `${res.direct.size} courses: ${count("TEACHES")} teach it, ${count("APPLIES")} apply it, ` +
                                            `${count("REQUIRES")} expect you to know it` +
                                            (res.indirect.size ? `. ${res.indirect.size} more use it indirectly.` : ".") })
        : el("p", { class: "empty", text: "No course mentions this concept with the current filters." }));

    for (const [s, codes] of groupByStage([...res.direct.keys()])) {
      panel.append(el("h3", { text: stageLabel(s) }), el("ul", { class: "course-list" }, codes.map(code => {
        const entry = res.direct.get(code);
        const rows = ROLES.filter(r => entry.roles[r]).map(r =>
          roleRow(r, [...entry.roles[r]].map(c => conceptById.get(c).label).join(", ")));
        return courseCard(code, rows, entry.evidence);
      })));
    }
    if (res.indirect.size) {
      panel.append(el("h3", { text: "Also useful indirectly" }),
        el("p", { class: "small muted", text: `These courses use methods that build on ${concept.label.toLowerCase()}.` }));
      for (const [s, codes] of groupByStage([...res.indirect.keys()])) {
        panel.append(el("h3", { text: stageLabel(s) }), el("ul", { class: "course-list" }, codes.map(code =>
          courseCard(code, [roleRow("INDIRECT", "via " + [...res.indirect.get(code)].map(c => conceptById.get(c).label).join(", "))]))));
      }
    }
    writeHash();
  }

  function showCourse(code, keepGraph) {
    const c = courseByCode.get(code);
    state.course = code; state.view = "course";
    const inGraph = keepGraph && cy && cy.getElementById("course:" + code).length;
    if (inGraph) {
      cy.nodes().removeClass("selected");
      cy.getElementById("course:" + code).addClass("selected");
    } else {
      setGraph(courseGraph(code), `Course: ${c.title}`);
    }

    const links = linksByCourse.get(code) || [];
    const chipsFor = roles => {
      const ids = [...new Set(links.filter(l => roles.includes(l.role)).map(l => l.concept))]
        .sort((a, b) => conceptById.get(a).label.localeCompare(conceptById.get(b).label));
      return ids.length
        ? el("div", { class: "chips" }, ids.map(id => el("button", { type: "button", class: "chip", text: conceptById.get(id).label,
                                                                    onclick: () => showConcept(id) })))
        : el("p", { class: "empty small", text: "None found." });
    };
    const courseButtons = codes => el("div", { class: "chips" }, codes.map(k => el("button", {
      type: "button", class: "chip", text: `${courseByCode.get(k).title} (${k})`, onclick: () => showCourse(k, false) })));

    setPanel(
      state.concept ? el("button", { type: "button", class: "link-button back", text: "← Back to " + conceptById.get(state.concept).label,
                                     onclick: () => showConcept(state.concept) }) : null,
      el("div", { class: "panel-title" }, el("h2", { text: c.title })),
      el("p", { class: "small" }, el("span", { class: "muted", text: c.code + " · " }),
         el("a", { href: c.url, target: "_blank", rel: "noopener", text: "Open in the CBS course catalogue ↗" })),
      el("dl", { class: "facts" },
        el("dt", { text: "When" }), el("dd", { text: [stageLabel(c.stage), c.start_time].filter(Boolean).join(" · ") }),
        el("dt", { text: "Type" }), el("dd", { text: c.type }),
        c.track ? [el("dt", { text: "Track" }), el("dd", { text: c.track })] : null,
        el("dt", { text: "Department" }), el("dd", { text: c.departments.join(", ") || "–" }),
        el("dt", { text: "ECTS" }), el("dd", { text: c.ects ?? "–" })),
      el("h3", { text: "Teaches" }), chipsFor(["TEACHES"]),
      el("h3", { text: "Applies" }), chipsFor(["APPLIES"]),
      el("h3", { text: "Expects you to know" }), chipsFor(["REQUIRES"]),
      c.prerequisites.length ? [el("h3", { text: "Earlier courses named in the prerequisites" }), courseButtons(c.prerequisites)] : null,
      (leadsTo.get(code) || []).length ? [el("h3", { text: "Later courses that name this one" }), courseButtons(leadsTo.get(code))] : null,
      el("h3", { text: "Learning objectives" }),
      el("ol", { class: "objectives" }, c.learning_objectives.map(o => el("li", { text: o }))));
    panel.scrollTop = 0;
    writeHash();
  }

  function showBrowse() {
    state.view = "browse";
    const groups = new Map();
    for (const c of D.concepts) {
      if (!groups.has(c.group)) groups.set(c.group, []);
      groups.get(c.group).push(c);
    }
    const order = [...GROUP_ORDER, ...[...groups.keys()].filter(g => !GROUP_ORDER.includes(g))].filter(g => groups.has(g));
    setPanel(
      el("div", { class: "panel-title" }, el("h2", { text: "All concepts" })),
      el("p", { class: "small muted", text: "Number of courses that mention each concept or a narrower one. Click to search." }),
      order.map(g => [
        el("h3", { text: g }),
        el("div", { class: "chips" }, groups.get(g).sort((a, b) => a.label.localeCompare(b.label)).map(c => {
          const n = courseCount(c.id);
          return el("button", { type: "button", class: "chip", disabled: n === 0 ? true : null, onclick: () => showConcept(c.id) },
                    c.label, el("span", { class: "count", text: String(n) }));
        })),
      ]));
    writeHash();
  }

  // ------------------------------------------------------------------ wiring
  function init() {
    $("scope").textContent = `${D.scope.programme} · ${D.scope.volume} course catalogue · ${D.courses.length} courses, ${D.concepts.length} concepts`;
    const dl = $("concept-list");
    for (const c of [...D.concepts].sort((a, b) => a.label.localeCompare(b.label))) {
      if (courseCount(c.id)) dl.append(el("option", { value: c.label }));
    }
    const depts = [...new Set(D.courses.flatMap(c => c.departments))].sort();
    for (const d of depts) $("dept").append(el("option", { value: d, text: d }));

    const run = () => {
      const id = resolve($("search").value);
      if (id) showConcept(id);
      else setPanel(el("p", { class: "empty", text: `No concept matches “${$("search").value}”. Try “All concepts”.` }));
    };
    $("controls").addEventListener("submit", e => { e.preventDefault(); run(); });
    $("search").addEventListener("change", run);
    for (const id of ["track", "dept", "indirect"]) {
      $(id).addEventListener("change", () => {
        if (state.view === "course" && state.course) showCourse(state.course, false);
        else if (state.concept) showConcept(state.concept);
      });
    }
    $("browse").addEventListener("click", showBrowse);
    // Our own updates use replaceState, which does not fire hashchange; this
    // only reacts to links and to edits of the address bar.
    window.addEventListener("hashchange", readHash);
    readHash();
  }

  if (!D || typeof cytoscape === "undefined") {
    document.getElementById("panel").textContent =
      "Missing data or library: run `python -m graph.build_graph` to create app/graph-data.js.";
    return;
  }
  init();
})();
