/* Data page: talks to the local data app (app/server.py), which runs the
   scraper on this computer. All text from the API is inserted with
   textContent. */
(function () {
  "use strict";
  const $ = id => document.getElementById(id);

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

  async function api(path, options = {}) {
    const res = await fetch(path, {
      ...options,
      headers: options.body ? { "Content-Type": "application/json" } : undefined,
    });
    let data = {};
    try { data = await res.json(); } catch (e) { /* empty body */ }
    if (!res.ok) throw new Error(data.error || `${res.status} ${res.statusText}`);
    return data;
  }

  // same rule as scraper/catalogues.py slugify()
  const slugify = t => (t.toLowerCase().replace(/ø/g, "o").replace(/æ/g, "ae").replace(/å/g, "aa")
    .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 80) || "catalogue");

  let saved = [], boards = [], fetched = null, busy = false, nameEdited = false;

  // ------------------------------------------------------------------ jobs
  function setBusy(on) {
    busy = on;
    for (const id of ["fetch-btn", "save-btn"]) $(id).disabled = on || (id === "fetch-btn" && !$("board").value);
    document.querySelectorAll("#saved button").forEach(b => { b.disabled = on; });
  }

  function showProgress(job, label) {
    $("progress-step").hidden = false;
    const bar = $("progress-bar");
    const pct = job.total ? Math.round((100 * job.done) / job.total) : 0;
    bar.classList.toggle("indeterminate", !job.total);
    bar.firstElementChild.style.width = pct + "%";
    bar.setAttribute("aria-valuenow", String(pct));
    $("progress-text").textContent = job.total
      ? `${label}: ${job.done} of ${job.total} pages · ${job.message}`
      : `${label}: ${job.message}`;
  }

  /** Poll a job until it ends; resolves with its result, rejects with its error. */
  function waitFor(jobId, label) {
    return new Promise((resolve, reject) => {
      const tick = async () => {
        try {
          const job = await api("/api/jobs/" + jobId);
          showProgress(job, label);
          if (job.status === "done") return resolve(job.result);
          if (job.status === "error") return reject(new Error(job.error));
          setTimeout(tick, 700);
        } catch (e) { reject(e); }
      };
      tick();
    });
  }

  function showError(e) {
    $("progress-step").hidden = false;
    $("progress-text").replaceChildren(el("span", { class: "error", text: e.message }));
  }

  // ------------------------------------------------------------------ saved catalogues
  async function loadSaved() {
    saved = (await api("/api/catalogues")).catalogues;
    const box = $("saved");
    if (!saved.length) {
      box.replaceChildren(el("p", { class: "muted small", text: "No catalogues yet. Add one below." }));
      return;
    }
    const selection = m => {
      const parts = [];
      if (m.programmes && m.programmes.length) parts.push(m.programmes.join(", "));
      if (m.disciplines && m.disciplines.length) parts.push("Disciplines: " + m.disciplines.join(", "));
      return parts.join(" · ") || "Whole study board";
    };
    box.replaceChildren(el("table", { class: "saved" },
      el("thead", {}, el("tr", {}, ["Catalogue", "Year", "Study board", "Selection", "Courses", "Fetched", ""].map(h => el("th", { text: h })))),
      el("tbody", {}, saved.map(m => el("tr", {},
        el("td", {}, el("strong", { text: m.name }), el("div", { class: "small muted", text: m.id })),
        el("td", { class: "num", text: m.volume }),
        el("td", { text: m.study_board ? m.study_board.name : "" }),
        el("td", { class: "small", text: selection(m) }),
        el("td", { class: "num", text: `${m.course_count}` + (m.prerequisite_count ? ` + ${m.prerequisite_count}` : "") }),
        el("td", { class: "num small", text: (m.fetched_at || "").slice(0, 10) }),
        el("td", {}, el("div", { class: "actions" },
          el("a", { class: "link-button", href: "index.html#cat=" + encodeURIComponent(m.id), text: "Open on board" }),
          el("button", { type: "button", class: "link-button", text: "Refresh", title: "Download it again from CBS",
                         onclick: () => refresh(m) }),
          el("button", { type: "button", class: "link-button danger", text: "Delete", onclick: () => remove(m) }))))))));
    setBusy(busy);
    updateNameNote();
  }

  async function refresh(m) {
    if (busy) return;
    setBusy(true);
    try {
      const { job } = await api(`/api/catalogues/${encodeURIComponent(m.id)}/refresh`, { method: "POST", body: "{}" });
      const result = await waitFor(job, `Refreshing ${m.name}`);
      const c = result.catalogue;
      $("progress-text").textContent = `Refreshed ${c.name}: ${c.course_count} courses + ${c.prerequisite_count} prerequisite courses.`;
      await loadSaved();
    } catch (e) { showError(e); } finally { setBusy(false); }
  }

  async function remove(m) {
    if (busy || !confirm(`Delete the catalogue “${m.name}”? Downloaded pages stay in data/raw.`)) return;
    try {
      await api("/api/catalogues/" + encodeURIComponent(m.id), { method: "DELETE" });
      await loadSaved();
    } catch (e) { showError(e); }
  }

  // ------------------------------------------------------------------ step 1: year and study board
  async function loadVolumes() {
    const vols = (await api("/api/volumes")).volumes;
    $("volume").replaceChildren(el("option", { value: "", text: "Choose a year" }), ...vols.map(v => el("option", { value: v, text: v })));
  }

  async function loadBoards() {
    const vol = $("volume").value, sel = $("board");
    sel.disabled = true; $("fetch-btn").disabled = true;
    if (!vol) { sel.replaceChildren(el("option", { value: "", text: "Choose a year first" })); return; }
    sel.replaceChildren(el("option", { value: "", text: "Loading…" }));
    try {
      boards = (await api("/api/boards?volume=" + encodeURIComponent(vol))).boards;
      sel.replaceChildren(el("option", { value: "", text: "Choose a study board" }),
        ...boards.map(b => el("option", { value: b.code, text: `${b.name.replace(/^Study Board for /, "")} (${b.code})` })));
      sel.disabled = false;
    } catch (e) {
      sel.replaceChildren(el("option", { value: "", text: "Could not load study boards" }));
      showError(e);
    }
  }

  async function fetchBoard(ev) {
    ev.preventDefault();
    if (busy) return;
    const vol = $("volume").value, code = $("board").value;
    if (!vol || !code) return;
    setBusy(true);
    $("select-step").hidden = true; $("done-step").hidden = true;
    try {
      const { job } = await api("/api/fetch", { method: "POST",
        body: JSON.stringify({ volume: vol, board: code, refresh: $("refresh").checked }) });
      fetched = await waitFor(job, "Downloading course pages");
      fetched.boardInfo = boards.find(b => b.code === code) || { code, name: code };
      $("progress-text").textContent = `Done: ${fetched.courses} courses found.`;
      showSelection();
    } catch (e) { showError(e); } finally { setBusy(false); }
  }

  // ------------------------------------------------------------------ step 2: selection and saving
  function checkList(box, items, onChange) {
    box.replaceChildren(...items.map(it => el("label", {},
      el("input", { type: "checkbox", value: it.name, onchange: onChange }),
      el("span", { text: it.name }),
      el("span", { class: "n", text: String(it.count) }))));
  }
  const checked = id => [...$(id).querySelectorAll("input:checked")].map(i => i.value);

  function showSelection() {
    $("select-step").hidden = false;
    const board = fetched.boardInfo.name.replace(/^Study Board for /, "");
    $("found").textContent = `${fetched.courses} courses found for ${board} in ${fetched.volume}.`;
    if (fetched.programmes_listed) {
      checkList($("programmes"), fetched.programmes, suggestName);
    } else {
      $("programmes").replaceChildren(el("p", { class: "small muted",
        text: "The course pages of this year do not list programmes, so the whole study board is used " +
              "(narrowed by discipline if you tick any)." }));
    }
    checkList($("disciplines"), fetched.disciplines, suggestName);
    nameEdited = false;
    suggestName();
    $("select-step").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function suggestName() {
    if (!fetched) return;
    const parts = checked("programmes").length ? checked("programmes") : checked("disciplines");
    if (!nameEdited) {
      const base = parts.length ? parts.join(" + ") : fetched.boardInfo.name.replace(/^Study Board for /, "");
      $("name").value = `${base} ${fetched.volume}`;
    }
    const progs = checked("programmes"), discs = checked("disciplines");
    const count = list => list.reduce((s, n) => s + ((fetched.programmes.concat(fetched.disciplines).find(x => x.name === n) || {}).count || 0), 0);
    $("selected-count").textContent = !progs.length && !discs.length
      ? `All ${fetched.courses} courses will be kept.`
      : progs.length && !discs.length ? `Up to ${count(progs)} courses will be kept (a course can be in more than one programme).`
      : `Courses in ${progs.length ? "the ticked programmes and " : ""}the ticked disciplines will be kept.`;
    updateNameNote();
  }

  function updateNameNote() {
    const id = slugify($("name").value || "");
    const existing = saved.find(m => m.id === id);
    $("name-note").textContent = existing
      ? `A catalogue with this name exists (${existing.name}); saving replaces it with this selection.`
      : "";
  }

  async function saveCatalogue(ev) {
    ev.preventDefault();
    if (busy || !fetched) return;
    setBusy(true);
    $("done-step").hidden = true;
    try {
      const body = {
        volume: fetched.volume, board: fetched.boardInfo,
        programmes: checked("programmes"), disciplines: checked("disciplines"),
        name: $("name").value.trim(), follow_prereqs: $("follow").checked,
      };
      const { job } = await api("/api/catalogues", { method: "POST", body: JSON.stringify(body) });
      const { catalogue: c } = await waitFor(job, "Saving catalogue");
      $("progress-text").textContent = "Done.";
      $("done-step").hidden = false;
      $("done-text").replaceChildren(
        `Saved “${c.name}”: ${c.course_count} courses` + (c.prerequisite_count ? ` + ${c.prerequisite_count} prerequisite courses` : "") + ". ",
        el("a", { href: "index.html#cat=" + encodeURIComponent(c.id), text: "Open it on the course board →" }));
      await loadSaved();
    } catch (e) { showError(e); } finally { setBusy(false); }
  }

  // ------------------------------------------------------------------ start
  async function init() {
    $("volume").addEventListener("change", loadBoards);
    $("board").addEventListener("change", () => { $("fetch-btn").disabled = busy || !$("board").value; });
    $("fetch-form").addEventListener("submit", fetchBoard);
    $("save-form").addEventListener("submit", saveCatalogue);
    $("name").addEventListener("input", () => { nameEdited = true; updateNameNote(); });
    if (location.protocol === "file:") {
      $("no-server").hidden = false;
      $("saved").replaceChildren();
      return;
    }
    try {
      await loadSaved();
    } catch (e) {
      $("no-server").hidden = false;
      $("saved").replaceChildren();
      return;
    }
    try { await loadVolumes(); } catch (e) { showError(e); }
  }
  init();
})();
