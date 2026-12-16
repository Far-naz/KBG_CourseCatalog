/* Course concept graph: a timeline network of courses and concepts.
   Courses sit in bands by when you meet them; each concept floats to the
   average position of its courses. Links stay pale until something is in
   focus, then show their role by colour and dash. Data: window.KBG_DATA from
   graph-data.js (written by graph/build_graph.py). Same rules as graph/query.py. */
(function () {
  "use strict";

  const D = window.KBG_DATA;
  const ROLES = ["TEACHES", "APPLIES", "REQUIRES"];
  const ROLE_TEXT = { TEACHES: "Teaches", APPLIES: "Applies", REQUIRES: "Requires", INDIRECT: "Indirect" };
  const STAGE_ORDER = [0, 9, 1, 2, 3, 4];
  const STAGE_SHORT = { 0: "Bachelor", 9: "Other programme", 1: "1st semester", 2: "2nd semester", 3: "Electives", 4: "Thesis" };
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
  const titleCount = new Map();
  for (const c of D.courses) titleCount.set(c.title, (titleCount.get(c.title) || 0) + 1);
  const dupTag = c => trackShort(c) || (c.stage === 0 ? "BSc" : "other MSc");
  const shortTitle = c => truncate(c.title, 25) + (titleCount.get(c.title) > 1 ? ` (${dupTag(c)})` : "");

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
    const hits = [...names.keys()].filter(k => k.includes(q) || (q.includes(k) && k.length > 3));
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
    if (course) { state.concept = concept; showCourse(course); }
    else if (p.get("view") === "browse") { state.concept = concept; showBrowse(); }
    else showConcept(concept || DEFAULT_CONCEPT);
  }

  // ------------------------------------------------------------------ network
  const net = (function () {
    // Courses sit in shaded columns; concepts sit in the white lanes between
    // them, in the lane just before (or after) the courses that use them.
    const COLW = 360;
    const LANE_L = 30, LANE_R = COLW / 2 - 4;   // course column spans colX - LANE_L .. colX + LANE_R
    const laneX = i => (i - 0.5) * COLW;        // concept lane i lies left of course column i
    const box = $("graph");
    const stagesPresent = STAGE_ORDER.filter(s => D.courses.some(c => c.stage === s));
    const colX = new Map(stagesPresent.map((s, i) => [s, i * COLW]));

    // One edge per course-concept pair; its role for colouring is the first of
    // APPLIES, TEACHES, REQUIRES that the pair has (all roles are kept).
    const pairRoles = new Map();
    for (const l of D.links) {
      const k = l.course + "|" + l.concept;
      if (!pairRoles.has(k)) pairRoles.set(k, new Set());
      pairRoles.get(k).add(l.role);
    }
    const conceptCourses = new Map();
    for (const l of D.links) {
      if (!conceptCourses.has(l.concept)) conceptCourses.set(l.concept, new Set());
      conceptCourses.get(l.concept).add(l.course);
    }

    const nodes = [];
    const byId = new Map();
    for (const c of D.courses) {
      const n = { id: "course:" + c.code, kind: "course", code: c.code, course: c,
                  r: 4.5 + 1.1 * Math.sqrt(new Set((linksByCourse.get(c.code) || []).map(l => l.concept)).size),
                  fx: colX.get(c.stage) };
      nodes.push(n); byId.set(n.id, n);
    }
    for (const c of D.concepts) {
      const courses = conceptCourses.get(c.id);
      if (!courses) continue;
      // nearest lane to the average column of its courses; ties go to the earlier lane
      const tx = d3.mean([...courses], code => colX.get(courseByCode.get(code).stage));
      const n = { id: "concept:" + c.id, kind: "concept", cid: c.id, concept: c, n: courses.size,
                  r: 2.5 + 1.6 * Math.sqrt(courses.size), fx: laneX(Math.ceil(tx / COLW - 1e-9)) };
      nodes.push(n); byId.set(n.id, n);
    }
    const edges = [...pairRoles].map(([k, roles]) => {
      const [code, cid] = k.split("|");
      const role = ["APPLIES", "TEACHES", "REQUIRES"].find(r => roles.has(r));
      return { source: byId.get("course:" + code), target: byId.get("concept:" + cid), roles, role };
    });
    const adj = new Map(nodes.map(n => [n.id, new Set()]));
    for (const e of edges) { adj.get(e.source.id).add(e.target.id); adj.get(e.target.id).add(e.source.id); }

    // Layout: x is fixed (course column or concept lane). Within each column
    // and lane, nodes are spread evenly and ordered by the average height of
    // the nodes they link to (a few barycentre passes), which keeps linked
    // nodes level and cuts line crossings.
    for (const n of nodes) n.x = n.fx;
    const groups = d3.group(nodes, n => n.kind + ":" + n.x);
    const spacing = n => (n.kind === "course" ? 34 : 24);
    const H = d3.max([...groups.values()], list => list.length * spacing(list[0]));
    const spread = list => list.forEach((n, i) => { n.y = (i - (list.length - 1) / 2) * (H / Math.max(list.length, 1)); });
    for (const list of groups.values()) {
      list.sort((a, b) => a.kind === "course"
        ? (isMandatory(b.course) - isMandatory(a.course)) || a.code.localeCompare(b.code)
        : b.n - a.n);
      spread(list);
    }
    const neighbours = new Map(nodes.map(n => [n.id, []]));
    for (const e of edges) { neighbours.get(e.source.id).push(e.target); neighbours.get(e.target.id).push(e.source); }
    for (let pass = 0; pass < 6; pass++) {
      for (const kind of pass % 2 ? ["course"] : ["concept"]) {
        for (const list of groups.values()) {
          if (list[0].kind !== kind) continue;
          const bary = new Map(list.map(n => [n, d3.mean(neighbours.get(n.id), m => m.y) ?? n.y]));
          list.sort((a, b) => bary.get(a) - bary.get(b));
          spread(list);
        }
      }
    }

    const svg = d3.select(box).append("svg").attr("class", "net").attr("role", "img")
      .attr("aria-label", "Timeline network of courses and concepts. The list below the graph has the same information.");
    const g = svg.append("g");
    const ys = nodes.map(n => n.y);
    const y0 = d3.min(ys) - 60, y1 = d3.max(ys) + 40;
    g.append("g").selectAll("rect").data(stagesPresent).join("rect")
      .attr("class", "net-band").attr("rx", 10)
      .attr("x", s => colX.get(s) - LANE_L).attr("width", LANE_L + LANE_R)
      .attr("y", y0).attr("height", y1 - y0);
    const edgeSel = g.append("g").selectAll("line").data(edges).join("line")
      .attr("class", e => "net-edge " + e.role)
      .attr("x1", e => e.source.x).attr("y1", e => e.source.y)
      .attr("x2", e => e.target.x).attr("y2", e => e.target.y);
    const nodeSel = g.append("g").selectAll("path").data(nodes).join("path")
      .attr("class", n => "net-node " + n.kind + (n.kind === "course" && !isMandatory(n.course) ? " elective" : ""))
      .attr("transform", n => `translate(${n.x},${n.y})`)
      .attr("d", n => n.kind === "course"
        ? d3.symbol(d3.symbolCircle, Math.PI * n.r * n.r)()
        : d3.symbol(d3.symbolDiamond, 2.2 * n.r * n.r)());
    const labelG = g.append("g").attr("class", "net-labels");
    // Band headers stay at the top of the view while zooming and panning.
    const headG = svg.append("g").attr("class", "net-heads");
    const heads = headG.selectAll("text").data(stagesPresent).join("text").attr("y", 18)
      .text(s => STAGE_SHORT[s]);

    // ---- focus state
    let k = 1, transform = d3.zoomIdentity;
    let focus = null;   // { on, roots, indirect: Set of node ids; edges: Set of edges; why: Map id -> text }
    let dim = new Set(); // node ids dimmed by the filters
    let hoverId = null;

    function labelText(n) { return n.kind === "course" ? shortTitle(n.course) : truncate(n.concept.label, 26); }

    // Place labels at a constant screen size, most important first, skipping overlaps.
    function labels() {
      let cand;
      if (focus) cand = nodes.filter(n => focus.on.has(n.id) || focus.indirect.has(n.id));
      else if (hoverId) cand = nodes.filter(n => n.id === hoverId || adj.get(hoverId).has(n.id));
      else cand = nodes.filter(n => n.kind === "course" || n.n >= 7);
      const pri = n => (focus && focus.roots.has(n.id) ? 4 : 0) + (n.id === hoverId ? 5 : 0) +
                       (n.kind === "course" ? 2 : 0) + (n.kind === "concept" ? n.n / 40 : 0);
      cand.sort((a, b) => pri(b) - pri(a));
      const fs = 11 / k, placed = [];
      const keep = cand.filter(n => {
        const text = labelText(n), x = n.x + n.r + 3 / k;
        const bx = [x, n.y - 0.65 * fs, x + 0.56 * fs * text.length, n.y + 0.65 * fs];
        const hit = placed.some(q => bx[0] < q[2] && bx[2] > q[0] && bx[1] < q[3] && bx[3] > q[1]);
        if (!hit) placed.push(bx);
        return !hit;
      });
      labelG.style("font-size", fs + "px").style("stroke-width", 3 / k + "px");
      labelG.selectAll("text").data(keep, n => n.id).join("text")
        .attr("x", n => n.x + n.r + 3 / k).attr("y", n => n.y + 0.35 * fs)
        .attr("class", n => "net-label " + n.kind + (focus && focus.roots.has(n.id) ? " root" : ""))
        .text(labelText);
    }

    function paint() {
      const hoverSet = !focus && hoverId ? new Set([hoverId, ...adj.get(hoverId)]) : null;
      const touchesHover = e => e.source.id === hoverId || e.target.id === hoverId;
      // filters grey out courses, but never one that is part of the current focus
      const dimmed = id => dim.has(id) && !(focus && (focus.roots.has(id) || focus.mode === "course" && focus.on.has(id)));
      nodeSel
        .classed("off", n => (focus ? !(focus.on.has(n.id) || focus.indirect.has(n.id)) : hoverSet ? !hoverSet.has(n.id) : false)
                             || dimmed(n.id))
        .classed("root", n => !!focus && focus.roots.has(n.id))
        .classed("indirect", n => !!focus && focus.indirect.has(n.id))
        .classed("hover", n => n.id === hoverId);
      edgeSel
        .classed("on", e => (focus ? focus.edges.has(e) : hoverSet ? touchesHover(e) : false) && !dimmed(e.source.id))
        .classed("off", e => (focus ? !focus.edges.has(e) : !!hoverSet && !touchesHover(e)) || dimmed(e.source.id));
      labels();
    }

    // ---- zoom
    const zoom = d3.zoom().scaleExtent([0.25, 6])
      .on("zoom", ev => {
        transform = ev.transform;
        g.attr("transform", transform);
        labelG.style("font-size", 11 / transform.k + "px").style("stroke-width", 3 / transform.k + "px");
        heads.attr("x", s => transform.applyX(colX.get(s) - LANE_L + 8));
      })
      .on("end", ev => { k = ev.transform.k; labels(); });
    svg.call(zoom).on("dblclick.zoom", null);

    function fit(list, ms) {
      const W = box.clientWidth, H = box.clientHeight;
      const xs = list.flatMap(n => [n.x - n.r, n.x + n.r]), yv = list.flatMap(n => [n.y - n.r, n.y + n.r]);
      // keep every band in view horizontally so the timeline stays readable
      const a0 = Math.min(d3.min(xs), -COLW / 2), a1 = colX.get(stagesPresent.at(-1)) + LANE_R + 70;
      const b0 = d3.min(yv), b1 = d3.max(yv);
      const s = Math.min(2.2, (W - 20) / Math.max(a1 - a0, 1), (H - 50) / Math.max(b1 - b0, 1));
      const t = d3.zoomIdentity.translate(W / 2, (H + 26) / 2).scale(s).translate(-(a0 + a1) / 2, -(b0 + b1) / 2);
      if (ms) svg.transition().duration(ms).call(zoom.transform, t); else svg.call(zoom.transform, t);
    }

    // ---- tooltip
    const tip = $("tooltip");
    function tipFor(n) {
      tip.replaceChildren();
      if (n.kind === "course") {
        const c = n.course;
        tip.append(el("strong", { text: c.title }),
                   el("div", { class: "muted", text: [c.code, stageLabel(c.stage), isMandatory(c) ? "Mandatory" : "Elective",
                                                      trackShort(c), c.departments.join(", ")].filter(Boolean).join(" · ") }));
        if (focus && focus.why.has(n.id)) tip.append(el("div", { text: focus.why.get(n.id) }));
      } else {
        tip.append(el("strong", { text: n.concept.label }),
                   el("div", { class: "muted", text: `${courseCount(n.cid)} courses · click to search` }));
        if (focus && focus.why.has(n.id)) tip.append(el("div", { text: focus.why.get(n.id) }));
      }
      tip.hidden = false;
    }
    function moveTip(ev) {
      const pad = 14, w = tip.offsetWidth, h = tip.offsetHeight;
      let x = ev.clientX + pad, y = ev.clientY + pad;
      if (x + w > innerWidth - 8) x = ev.clientX - w - pad;
      if (y + h > innerHeight - 8) y = ev.clientY - h - pad;
      tip.style.left = x + "px"; tip.style.top = y + "px";
    }
    nodeSel
      .on("mouseenter", (ev, n) => { hoverId = n.id; tipFor(n); moveTip(ev); paint(); })
      .on("mousemove", ev => moveTip(ev))
      .on("mouseleave", () => { hoverId = null; tip.hidden = true; paint(); })
      .on("click", (ev, n) => {
        ev.stopPropagation(); tip.hidden = true; hoverId = null;
        if (n.kind === "course") showCourse(n.code); else showConcept(n.cid);
      });

    // ---- public API
    return {
      focusConcept(conceptId, res) {
        const on = new Set(), roots = new Set(["concept:" + conceptId]), why = new Map();
        for (const c of res.scope) if (byId.has("concept:" + c)) on.add("concept:" + c);
        for (const [code, entry] of res.direct) {
          on.add("course:" + code);
          why.set("course:" + code, ROLES.filter(r => entry.roles[r])
            .map(r => `${ROLE_TEXT[r]} ${[...entry.roles[r]].map(c => conceptById.get(c).label).join(", ")}`).join(" · "));
        }
        const indirect = new Set();
        for (const [code, via] of res.indirect) {
          indirect.add("course:" + code);
          why.set("course:" + code, "Indirect, via " + [...via].map(c => conceptById.get(c).label).join(", "));
        }
        const fe = new Set(edges.filter(e => on.has(e.source.id) && on.has(e.target.id)));
        focus = { on, roots, indirect, edges: fe, why };
        paint();
        fit(nodes.filter(n => on.has(n.id) || indirect.has(n.id)), 450);
      },
      focusCourse(code) {
        const id = "course:" + code;
        const on = new Set([id, ...adj.get(id)]);
        const c = courseByCode.get(code);
        for (const p of [...c.prerequisites, ...(leadsTo.get(code) || [])]) on.add("course:" + p);
        const why = new Map();
        for (const e of edges) if (e.source.id === id) why.set(e.target.id, [...e.roles].map(r => ROLE_TEXT[r]).join(", "));
        for (const p of c.prerequisites) why.set("course:" + p, "Named in this course's prerequisites");
        for (const n of leadsTo.get(code) || []) why.set("course:" + n, "Names this course in its prerequisites");
        focus = { mode: "course", on, roots: new Set([id]), indirect: new Set(), edges: new Set(edges.filter(e => e.source.id === id)), why };
        paint();
        fit(nodes.filter(n => on.has(n.id)), 450);
      },
      clearFocus() { focus = null; paint(); fit(nodes, 450); },
      setFilters(f) {
        dim = new Set(D.courses.filter(c => !courseOk(c, f)).map(c => "course:" + c.code));
        paint();
      },
      hover(code, on) {
        hoverId = on ? "course:" + code : null;
        nodeSel.classed("hover", n => n.id === hoverId);
      },
      fitAll() { fit(nodes, 0); },
    };
  })();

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
                            onmouseenter: () => net.hover(code, true), onmouseleave: () => net.hover(code, false) },
      el("div", { class: "course-head" },
        el("button", { type: "button", class: "course-name", text: c.title, onclick: () => showCourse(code) }),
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

  const sortCourses = codes => codes.sort((a, b) => {
    const A = courseByCode.get(a), B = courseByCode.get(b);
    return (isMandatory(B) - isMandatory(A)) || A.code.localeCompare(B.code);
  });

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
    $("graph-title").textContent = `Where ${concept.label.toLowerCase()} is used`;
    const f = filters();
    net.setFilters(f);
    const res = whereUsed(conceptId, f);
    net.focusConcept(conceptId, res);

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

  function showCourse(code) {
    const c = courseByCode.get(code);
    state.course = code; state.view = "course";
    $("graph-title").textContent = c.title;
    net.setFilters(filters());
    net.focusCourse(code);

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
      type: "button", class: "chip", text: `${courseByCode.get(k).title} (${k})`, onclick: () => showCourse(k) })));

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
    writeHash();
  }

  function showBrowse() {
    state.view = "browse";
    $("graph-title").textContent = "All courses and concepts";
    net.setFilters(filters());
    net.clearFocus();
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
        if (state.view === "course" && state.course) showCourse(state.course);
        else if (state.view === "browse") showBrowse();
        else if (state.concept) showConcept(state.concept);
      });
    }
    $("browse").addEventListener("click", showBrowse);
    window.addEventListener("hashchange", readHash);
    net.fitAll();
    readHash();
  }

  if (!D || typeof d3 === "undefined") {
    document.getElementById("panel").textContent =
      "Missing data or library: run `python -m graph.build_graph` to create app/graph-data.js.";
    return;
  }
  init();
})();
