/* Course concept board: every course of a catalogue in columns by when you
   take it (prerequisites, core courses by semester, thesis, electives at any
   time). Searching a concept highlights the courses that teach, apply or
   require it, and those that use it indirectly; the rest stay on the board in
   grey. Data: catalogues/index.js lists the catalogues; catalogues/<id>.js
   holds one (both written by graph/build_graph.py). Same rules as graph/query.py. */
(function () {
  "use strict";

  const ROLES = ["TEACHES", "APPLIES", "REQUIRES"];
  const ROLE_TEXT = { TEACHES: "Teaches", APPLIES: "Applies", REQUIRES: "Requires", INDIRECT: "Indirect" };
  const GROUP_ORDER = ["statistics", "econometrics", "data science", "programming", "mathematics",
                       "economics", "finance", "research"];
  const DEFAULT_CONCEPT = "inferential_statistics";
  const SUGGESTIONS = ["inferential_statistics", "time_series", "machine_learning", "corporate_finance",
                       "r_language", "game_theory"];
  // stage numbers written by graph/build_graph.py
  const PREREQ_STAGES = [0, 9], ELECTIVE = 50, THESIS = 100, CORE_NO_SEMESTER = 60;
  const CATALOGUES = window.KBG_CATALOGUES || [];

  // ------------------------------------------------------------------ catalogue state
  let D = null, catalogueId = null;
  let conceptById, courseByCode, children, users, linksByConcept, linksByCourse, leadsTo, names;
  let TRACKS = [], TRACK_SHORT = {}, COLUMNS = [];

  function useCatalogue(id, data) {
    catalogueId = id; D = data;
    conceptById = new Map(D.concepts.map(c => [c.id, c]));
    courseByCode = new Map(D.courses.map(c => [c.code, c]));
    children = new Map(); users = new Map();
    for (const c of D.concepts) {
      for (const p of c.broader) { if (!children.has(p)) children.set(p, []); children.get(p).push(c.id); }
      for (const p of c.builds_on) { if (!users.has(p)) users.set(p, []); users.get(p).push(c.id); }
    }
    linksByConcept = new Map(); linksByCourse = new Map();
    for (const l of D.links) {
      if (!linksByConcept.has(l.concept)) linksByConcept.set(l.concept, []);
      linksByConcept.get(l.concept).push(l);
      if (!linksByCourse.has(l.course)) linksByCourse.set(l.course, []);
      linksByCourse.get(l.course).push(l);
    }
    leadsTo = new Map();
    for (const c of D.courses) for (const p of c.prerequisites) {
      if (!leadsTo.has(p)) leadsTo.set(p, []);
      leadsTo.get(p).push(c.code);
    }
    names = new Map();
    for (const c of D.concepts) {
      names.set(c.label.toLowerCase(), c.id);
      names.set(c.id.replace(/_/g, " "), c.id);
      for (const a of c.aliases) if (!names.has(a.toLowerCase())) names.set(a.toLowerCase(), c.id);
    }
    // Tracks: short names drop the words all track names share
    // ("Advanced Economics and Finance" -> "Advanced").
    TRACKS = D.tracks || [];
    TRACK_SHORT = {};
    const words = TRACKS.map(t => t.split(" "));
    let common = 0;
    while (TRACKS.length > 1 && words.every(w => w.length - common > 1 &&
           w[w.length - 1 - common] === words[0][words[0].length - 1 - common])) common++;
    for (const [i, t] of TRACKS.entries()) TRACK_SHORT[t] = common ? words[i].slice(0, words[i].length - common).join(" ") : t;

    // Columns, in the order a student meets them. Only core courses have a
    // fixed semester; electives can be taken at different points.
    const stages = new Set(D.courses.map(c => c.stage));
    COLUMNS = [];
    if (PREREQ_STAGES.some(s => stages.has(s)))
      COLUMNS.push({ key: "prereq", name: "Prerequisites", sub: "Bachelor or other programme", match: c => PREREQ_STAGES.includes(c.stage) });
    for (const s of [...stages].filter(s => s >= 1 && s <= 8).sort((a, b) => a - b))
      COLUMNS.push({ key: "s" + s, name: stageLabel(s), sub: "Core courses", core: true, match: c => c.stage === s });
    if (stages.has(CORE_NO_SEMESTER))
      COLUMNS.push({ key: "core", name: "Core courses", sub: "Semester not stated", core: true, match: c => c.stage === CORE_NO_SEMESTER });
    if (stages.has(THESIS))
      COLUMNS.push({ key: "thesis", name: "Thesis", sub: "Core", core: true, match: c => c.stage === THESIS });
    if (stages.has(ELECTIVE))
      COLUMNS.push({ key: "elective", name: "Electives", sub: "Any semester", match: c => c.stage === ELECTIVE });
  }

  function loadCatalogue(id) {
    const ready = () => window.KBG_CATALOGUE_DATA && window.KBG_CATALOGUE_DATA[id];
    if (ready()) return Promise.resolve(ready());
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = "catalogues/" + encodeURIComponent(id) + ".js";
      s.onload = () => (ready() ? resolve(ready()) : reject(new Error("Empty catalogue file")));
      s.onerror = () => reject(new Error("Could not load catalogues/" + id + ".js"));
      document.head.append(s);
    });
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
  const label = id => conceptById.get(id).label;
  const stageLabel = s => D.stages[String(s)] || "";
  const isMandatory = c => /^(Mandatory|Obligatorisk)/.test(c.type || "");
  const isCore = c => c.stage === THESIS || c.stage === CORE_NO_SEMESTER || (c.stage >= 1 && c.stage <= 8);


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
    // courses outside both tracks (e.g. bachelor prerequisites) belong to every track
    if (f.track && course.track && !course.track.startsWith(f.track)) return false;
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
        if (!direct.has(l.course)) direct.set(l.course, { roles: {}, evidence: [] });
        const entry = direct.get(l.course);
        (entry.roles[l.role] = entry.roles[l.role] || new Set()).add(cid);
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
  const state = { concept: null, course: null, panel: null };   // panel: null | "course" | "browse"
  const filters = () => ({ track: $("track").value, dept: $("dept").value, indirect: $("indirect").checked });

  function writeHash() {
    const p = new URLSearchParams();
    p.set("cat", catalogueId);
    p.set("concept", state.concept || "none");   // "none" keeps a cleared board cleared on reload
    if (state.panel === "course" && state.course) p.set("course", state.course);
    if (state.panel === "browse") p.set("view", "browse");
    const f = filters();
    if (f.track) p.set("track", f.track);
    if (f.dept) p.set("dept", f.dept);
    if (!f.indirect) p.set("indirect", "0");
    if ($("by-track").checked) p.set("bytrack", "1");
    if ($("hide-unrelated").checked) p.set("hide", "1");
    const h = "#" + p.toString();
    if (location.hash !== h) history.replaceState(null, "", h);
  }

  async function readHash() {
    const p = new URLSearchParams(location.hash.slice(1));
    const wanted = CATALOGUES.some(c => c.id === p.get("cat")) ? p.get("cat") : (catalogueId || CATALOGUES[0].id);
    if (wanted !== catalogueId) await switchCatalogue(wanted, false);
    const t = p.get("track");
    const match = t ? [...$("track").options].find(o => o.value && o.value.startsWith(t)) : null;
    $("track").value = match ? match.value : "";
    $("dept").value = [...$("dept").options].some(o => o.value === p.get("dept")) ? p.get("dept") : "";
    $("indirect").checked = p.get("indirect") !== "0";
    $("by-track").checked = p.get("bytrack") === "1" && TRACKS.length > 1;
    $("hide-unrelated").checked = p.get("hide") === "1";
    const fallback = location.hash ? null : (courseCount(DEFAULT_CONCEPT) ? DEFAULT_CONCEPT : null);
    state.concept = conceptById.has(p.get("concept")) ? p.get("concept") : fallback;
    state.course = courseByCode.has(p.get("course")) ? p.get("course") : null;
    state.panel = state.course ? "course" : p.get("view") === "browse" ? "browse" : null;
    render();
  }

  /** Load a catalogue and refill the controls that depend on it. */
  async function switchCatalogue(id, rerender = true) {
    let data;
    try {
      data = await loadCatalogue(id);
    } catch (e) {
      $("board").textContent = e.message;
      return;
    }
    useCatalogue(id, data);
    $("catalogue").value = id;
    const cat = D.catalogue || {};
    const inScope = D.courses.filter(c => c.in_scope !== false).length;
    $("scope").textContent = `${cat.name || id} · ${cat.study_board ? cat.study_board.name : ""} · ` +
      `${inScope} courses` + (D.courses.length > inScope ? ` (+${D.courses.length - inScope} prerequisite courses)` : "") +
      ` · ${D.concepts.length} concepts`;
    const dl = $("concept-list");
    dl.replaceChildren();
    for (const c of [...D.concepts].sort((a, b) => a.label.localeCompare(b.label))) {
      if (courseCount(c.id)) dl.append(el("option", { value: c.label }));
    }
    const dept = $("dept"), oldDept = dept.value;
    dept.replaceChildren(el("option", { value: "", text: "All departments" }));
    for (const d of [...new Set(D.courses.flatMap(c => c.departments))].sort()) dept.append(el("option", { value: d, text: d }));
    dept.value = [...dept.options].some(o => o.value === oldDept) ? oldDept : "";
    const track = $("track");
    track.replaceChildren(el("option", { value: "", text: "All tracks" }));
    for (const t of TRACKS) track.append(el("option", { value: t, text: t }));
    $("track-control").hidden = TRACKS.length < 2;
    $("by-track-control").hidden = TRACKS.length < 2;
    if (TRACKS.length < 2) $("by-track").checked = false;
    state.course = null;
    if (state.panel === "course") state.panel = null;
    if (state.concept && !conceptById.has(state.concept)) state.concept = null;
    if (rerender) render();
  }

  // ------------------------------------------------------------------ rendering
  function catalogueLink(c, cls, text) {
    return el("a", { class: cls, href: c.url, target: "_blank", rel: "noopener",
                     title: "Open in the CBS course catalogue", "aria-label": `${c.title} (${c.code}) in the CBS course catalogue`,
                     text: (text || c.code) + " ↗" });
  }

  function badge(role, text, title) {
    return el("span", { class: "badge " + role, title: title || null, text: text || ROLE_TEXT[role] });
  }

  function card(c, res, f) {
    const entry = res && res.direct.get(c.code);
    const via = res && res.indirect.get(c.code);
    const status = !res ? "plain" : entry ? "related" : via ? "indirect" : "unrelated";
    const out = el("li", { class: `card ${status}${isMandatory(c) ? "" : " elective"}${state.course === c.code ? " selected" : ""}`,
                           "data-code": c.code },
      el("button", { type: "button", class: "title", text: c.title, onclick: () => openCourse(c.code) }),
      el("div", { class: "meta" },
        catalogueLink(c, "code"),
        el("span", { text: [c.ects ? c.ects + " ECTS" : "", c.start_time, c.departments.join(", ")]
                              .filter(Boolean).join(" · ") })));
    if (entry) {
      out.append(el("div", { class: "badges" }, ROLES.filter(r => entry.roles[r]).map(r =>
        badge(r, null, [...entry.roles[r]].map(label).join(", ")))));
      // the parts of the concept this course touches, when the concept has narrower ones
      const parts = new Set(ROLES.flatMap(r => [...(entry.roles[r] || [])]));
      if (res.scope.length > 1) out.append(el("div", { class: "meta", text: [...parts].map(label).join(", ") }));
      const seen = new Set();
      out.append(el("details", { class: "why" }, el("summary", { text: "Why?" }),
        el("ul", {}, entry.evidence.filter(e => !seen.has(e.text) && seen.add(e.text)).map(e =>
          el("li", {}, el("span", { class: "muted", text: `${ROLE_TEXT[e.role]} ${label(e.concept)}: ` }), e.text)))));
    } else if (via) {
      out.append(el("div", { class: "badges" }, badge("INDIRECT", "Indirect")),
                 el("div", { class: "meta", text: "via " + [...via].map(label).join(", ") }));
    }
    out.dataset.rank = { related: 0, indirect: 1, plain: 2, unrelated: 3 }[status];
    return out;
  }

  function sortCards(cards) {
    return cards.sort((a, b) => (a.dataset.rank - b.dataset.rank) || a.dataset.code.localeCompare(b.dataset.code));
  }

  function renderSummary(res) {
    const box = $("summary");
    if (!res) {
      box.replaceChildren(
        el("p", { class: "count", text: "Pick a concept to highlight the courses that use it. Try: " }),
        el("div", { class: "chips" }, SUGGESTIONS.filter(id => conceptById.has(id)).map(id =>
          el("button", { type: "button", class: "chip", text: label(id), onclick: () => selectConcept(id) }))));
      return;
    }
    const count = r => [...res.direct.values()].filter(e => e.roles[r]).length;
    box.replaceChildren(
      el("h2", { text: label(state.concept) }),
      el("span", { class: "count", text: res.direct.size
        ? `${res.direct.size} courses use it: ${count("TEACHES")} teach it, ${count("APPLIES")} apply it, ` +
          `${count("REQUIRES")} expect you to know it` + (res.indirect.size ? `; ${res.indirect.size} more use it indirectly.` : ".")
        : "No course mentions it with the current filters." }),
      res.scope.length > 1 ? el("p", { class: "includes", text: "Includes " + res.scope.slice(1).map(label).join(", ") }) : null);
  }

  function renderBoard(res) {
    const board = $("board"), f = filters();
    const byTrack = $("by-track").checked;
    board.classList.toggle("no-concept", !res);
    board.classList.toggle("hide-unrelated", !!res && $("hide-unrelated").checked);
    board.replaceChildren();
    // A track filter removes the other track's core courses; electives (open
    // to both tracks) and prerequisite courses have no track and stay.
    const tracks = TRACKS.filter(t => !f.track || t.startsWith(f.track));
    const inTrack = c => !f.track || !c.track || c.track.startsWith(f.track);
    const rows = byTrack ? Math.max(tracks.length, 1) : 1;
    board.style.gridTemplateColumns = `repeat(${COLUMNS.length}, minmax(210px, 1fr))`;
    board.style.gridTemplateRows = `auto ${"auto ".repeat(Math.max(rows - 1, 0))}1fr`;

    COLUMNS.forEach((col, ci) => {
      const courses = D.courses.filter(c => col.match(c) && inTrack(c));
      const cards = courses.map(c => card(c, res, f));
      const hits = cards.filter(x => x.dataset.rank < 2).length;
      const head = el("div", { class: "col-head" + (col.core ? " core" : ""), style: `grid-column:${ci + 1};grid-row:1` },
        el("div", { class: "name", text: col.name }),
        el("div", { class: "sub", text: col.sub }),
        el("div", { class: "hits", text: res ? `${hits} of ${courses.length} use it` : `${courses.length} courses` }));
      board.append(head);

      if (col.core && byTrack) {
        tracks.forEach((track, ri) => {
          const mine = sortCards(cards.filter(x => courseByCode.get(x.dataset.code).track === track));
          board.append(el("div", { class: "cell", style: `grid-column:${ci + 1};grid-row:${ri + 2}` },
            el("div", { class: "track-label", text: (TRACK_SHORT[track] || track) + (TRACK_SHORT[track] !== track ? " track" : "") }),
            el("ul", { class: "cell" }, mine),
            mine.length ? null : el("div", { class: "empty-cell", text: "No courses" })));
        });
      } else {
        board.append(el("ul", { class: "cell" + (col.core ? "" : " wash"), style: `grid-column:${ci + 1};grid-row:2 / span ${rows}` },
          sortCards(cards)));
      }
    });
  }

  function renderDetail() {
    const box = $("detail");
    const fill = kids => box.replaceChildren(...kids.flat(Infinity).filter(k => k !== null && k !== undefined && k !== false));
    if (state.panel === "course" && state.course) {
      box.hidden = false;
      fill(courseDetail(state.course));
    } else if (state.panel === "browse") {
      box.hidden = false;
      fill(browseDetail());
    } else {
      box.hidden = true;
      box.replaceChildren();
    }
  }

  function closeButton() {
    return el("button", { type: "button", class: "close", "aria-label": "Close", text: "×",
                          onclick: () => { state.panel = null; state.course = null; render(); } });
  }

  function courseDetail(code) {
    const c = courseByCode.get(code);
    const links = linksByCourse.get(code) || [];
    const chipsFor = role => {
      const ids = [...new Set(links.filter(l => l.role === role).map(l => l.concept))]
        .sort((a, b) => label(a).localeCompare(label(b)));
      return ids.length
        ? el("div", { class: "chips" }, ids.map(id => el("button", { type: "button", class: "chip", text: label(id),
                                                                    onclick: () => selectConcept(id) })))
        : el("p", { class: "small muted", text: "None found." });
    };
    const courseButtons = codes => el("div", { class: "chips" }, codes.map(k => el("button", {
      type: "button", class: "chip", text: `${courseByCode.get(k).title} (${k})`, onclick: () => openCourse(k) })));
    return [
      el("div", { class: "detail-head" },
        el("div", {},
          el("h2", { text: c.title }),
          el("p", { class: "small" }, el("span", { class: "muted", text: c.code + " · " }),
             catalogueLink(c, "", "Open in the CBS course catalogue"))),
        closeButton()),
      el("div", { class: "detail-cols" },
        el("div", {},
          el("dl", { class: "facts" },
            el("dt", { text: "When" }), el("dd", { text: isCore(c) ? stageLabel(c.stage) + " · " + c.start_time
                                                     : [stageLabel(c.stage), c.start_time].filter(Boolean).join(" · ") }),
            el("dt", { text: "Type" }), el("dd", { text: c.type }),
            c.track ? [el("dt", { text: "Track" }), el("dd", { text: c.track })] : null,
            el("dt", { text: "Department" }), el("dd", { text: c.departments.join(", ") || "–" }),
            el("dt", { text: "ECTS" }), el("dd", { text: c.ects ?? "–" })),
          el("h3", { text: "Teaches" }), chipsFor("TEACHES"),
          el("h3", { text: "Applies" }), chipsFor("APPLIES"),
          el("h3", { text: "Expects you to know" }), chipsFor("REQUIRES"),
          c.prerequisites.length ? [el("h3", { text: "Earlier courses named in the prerequisites" }), courseButtons(c.prerequisites)] : null,
          (leadsTo.get(code) || []).length ? [el("h3", { text: "Later courses that name this one" }), courseButtons(leadsTo.get(code))] : null),
        el("div", {},
          el("h3", { text: "Learning objectives" }),
          el("ol", { class: "objectives" }, c.learning_objectives.map(o => el("li", { text: o }))))),
    ];
  }

  function browseDetail() {
    const groups = new Map();
    for (const c of D.concepts) {
      if (!groups.has(c.group)) groups.set(c.group, []);
      groups.get(c.group).push(c);
    }
    const order = [...GROUP_ORDER, ...[...groups.keys()].filter(g => !GROUP_ORDER.includes(g))].filter(g => groups.has(g));
    return [
      el("div", { class: "detail-head" },
        el("div", {}, el("h2", { text: "All concepts" }),
           el("p", { class: "small muted", text: "Number of courses that mention each concept or a narrower one. Click to highlight them on the board." })),
        closeButton()),
      order.map(g => [
        el("h3", { text: g }),
        el("div", { class: "chips" }, groups.get(g).sort((a, b) => a.label.localeCompare(b.label)).map(c => {
          const n = courseCount(c.id);
          return el("button", { type: "button", class: "chip", disabled: n === 0 ? true : null, onclick: () => selectConcept(c.id) },
                    c.label, el("span", { class: "n", text: String(n) }));
        })),
      ]).flat(),
    ];
  }

  function render() {
    const f = filters();
    const res = state.concept ? whereUsed(state.concept, f) : null;
    $("search").value = state.concept ? label(state.concept) : "";
    renderSummary(res);
    renderBoard(res);
    renderDetail();
    writeHash();
  }

  // ------------------------------------------------------------------ actions
  function selectConcept(id) {
    state.concept = id;
    if (state.panel === "browse") state.panel = null;
    render();
    $("summary").scrollIntoView({ behavior: "smooth", block: "start" });
  }
  function openCourse(code) {
    state.course = code; state.panel = "course";
    render();
    $("detail").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function init() {
    const sel = $("catalogue");
    for (const c of CATALOGUES) sel.append(el("option", { value: c.id, text: c.name }));
    $("catalogue-control").hidden = CATALOGUES.length < 2;
    sel.addEventListener("change", () => switchCatalogue(sel.value));

    const run = () => {
      const q = $("search").value;
      if (!q.trim()) { state.concept = null; render(); return; }
      const id = resolve(q);
      if (id) selectConcept(id);
      else $("summary").replaceChildren(el("p", { class: "count", text: `No concept matches “${q}”. Try “All concepts”.` }));
    };
    $("controls").addEventListener("submit", e => { e.preventDefault(); run(); });
    $("search").addEventListener("change", run);
    for (const id of ["track", "dept", "indirect", "by-track", "hide-unrelated"]) $(id).addEventListener("change", render);
    $("browse").addEventListener("click", () => { state.panel = "browse"; render(); $("detail").scrollIntoView({ behavior: "smooth" }); });
    $("clear").addEventListener("click", () => { state.concept = null; render(); });
    window.addEventListener("hashchange", readHash);
    readHash();
  }

  if (!CATALOGUES.length) {
    document.getElementById("board").textContent =
      "No catalogues yet: add one with the data app (python -m app.server) or run `python -m graph.build_graph`.";
    return;
  }
  init();
})();
