"use strict";
// Nothing on the site needs this file to be read. It adds the menu on small screens, the moving snake, the searches, buttons to copy commands, and things to try.
document.documentElement.classList.add("js");

// Opened from the disk, a link to a folder would show its list of files
if (location.protocol === "file:") {
  for (const a of document.querySelectorAll("a[href]")) {
    const m = a.getAttribute("href").match(/^(?!https?:|mailto:|#)([^#?]*\/)([?#].*)?$/);
    if (m) a.setAttribute("href", m[1] + "index.html" + (m[2] || ""));
  }
}

const menu = document.getElementById("menu"), nav = document.getElementById("nav");
if (menu) {
  const wide = matchMedia("(min-width: 62.01rem)"), show = () => { menu.hidden = wide.matches; };
  wide.addEventListener("change", show);
  show();
  const open = (on) => { nav.classList.toggle("open", on); menu.setAttribute("aria-expanded", String(on)); };
  menu.addEventListener("click", () => open(!nav.classList.contains("open")));
  addEventListener("keydown", (e) => { if (e.key === "Escape" && nav.classList.contains("open")) { open(false); menu.focus(); } });
}

// ---- commands to copy, where the browser allows it: over https and on this computer ------------------------------------
if (navigator.clipboard) {
  for (const pre of document.querySelectorAll("pre")) {
    const text = pre.textContent, first = text.split("\n").find((l) => l.trim() && !l.startsWith("#")) || "";
    if (!/^(bash|cd|cp|git|mkdir|pip|python3|snakenest|ssh) /.test(first)) continue;  // not the pictures of folders
    const box = document.createElement("div"), button = document.createElement("button");
    box.className = "copyable";
    button.className = "copy";
    button.type = "button";
    button.textContent = "Copy";
    button.setAttribute("aria-label", "Copy the commands");
    button.setAttribute("aria-live", "polite");
    button.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(text.trim()); button.textContent = "Copied"; } catch { button.textContent = "Not possible here"; }
      button.removeAttribute("aria-label");
      button.classList.add("done");
      setTimeout(() => { button.textContent = "Copy"; button.setAttribute("aria-label", "Copy the commands"); button.classList.remove("done"); }, 2000);
    });
    pre.before(box);
    box.append(pre, button);
  }
}

// ---- slides within a page: a click on the picture loads them, where there is room ---------------------------------------
for (const poster of document.querySelectorAll(".poster[data-src]")) {
  poster.addEventListener("click", (e) => {
    if (e.ctrlKey || e.metaKey || e.shiftKey || matchMedia("(max-width: 46rem)").matches) return;  // then it is a link
    e.preventDefault();
    const box = document.createElement("div"), frame = document.createElement("iframe");
    box.className = "deck-frame";
    frame.src = poster.dataset.src;
    frame.title = poster.dataset.title;
    frame.allowFullscreen = true;
    frame.addEventListener("load", () => frame.contentWindow.focus());  // so that the arrow keys work at once
    box.append(frame);
    poster.parentNode.classList.add("on");
    poster.replaceWith(box);
  });
}

// ---- the snake of the front page -----------------------------------------------------------------------------------
const snake = document.getElementById("snake");
if (snake) {
  const cells = [...snake.querySelectorAll("rect")], button = document.getElementById("snake-pause");
  const RUN = 5, QUEUE = 5, BAD = 79;  // one job of assemble fails, waits again, and succeeds
  const state = (i, head) => {
    if (i === BAD && head >= BAD + 2 && head < BAD + 18) return head < BAD + 8 ? "fail" : head < BAD + 12 ? "queue" : "run";
    return i < head - RUN ? "done" : i <= head ? "run" : i <= head + QUEUE ? "queue" : "todo";
  };
  let head = 0, timer = null;
  const draw = () => cells.forEach((c, i) => { const s = state(i, head); if (c.getAttribute("class") !== s) c.setAttribute("class", s); });
  const step = () => { head = head > cells.length + RUN + 28 ? -QUEUE : head + 1; draw(); };
  const play = (on) => { clearInterval(timer); timer = on ? setInterval(step, 140) : null; button.textContent = on ? "Pause" : "Play"; };
  button.hidden = false;
  button.addEventListener("click", () => play(!timer));
  head = 92;
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) play(false); else play(true);
  document.addEventListener("visibilitychange", () => { if (document.hidden && timer) { play(false); document.addEventListener("visibilitychange", () => play(true), { once: true }); } });
}

// ---- how the resource sets work, on the page of the standard ---------------------------------------------------------
const esc = document.getElementById("esc");
if (esc) {
  const SETS = [["small", 16], ["medium", 160], ["large", 320]], slider = esc.querySelector("input"), out = esc.querySelector("output"), box = esc.querySelector(".tries"), said = esc.querySelector(".said");
  const show = () => {
    const need = Math.round(4 * 100 ** (slider.value / 100));  // 4 to 400 GB
    let done = false, tries = 0;
    out.textContent = need + " GB";
    box.replaceChildren(...SETS.map(([name, gb], i) => {
      const row = document.createElement("div"), fits = need <= gb, skipped = done;
      if (!skipped) tries++;
      row.className = "try " + (skipped ? "skip" : fits ? "ok" : "fail");
      row.innerHTML = `<span>Try ${i + 1}: <code>${name}</code></span><span class="track"><span class="fill" style="width:${skipped ? 0 : Math.min(100, 100 * need / gb)}%"></span></span><span>${skipped ? "not needed" : fits ? `fits into ${gb} GB` : `stopped at ${gb} GB`}</span>`;
      done = done || fits;
      return row;
    }));
    said.textContent = done ? `The job succeeds at try ${tries}. Nobody had to do anything.` : "Even the last set is too small. The job counts as failed, the others go on, and you give the rule a bigger set, such as highmem with 1,400 GB.";
  };
  slider.addEventListener("input", show);
  esc.hidden = false;
  show();
}

// ---- the catalogue of pipelines --------------------------------------------------------------------------------------
const plain = (s) => s.toLowerCase().replace(/[^a-z0-9]+/g, "");  // so that "kraken2" also finds "Kraken 2"
const finds = (text, tools, query) => query.toLowerCase().split(/\s+/).filter(Boolean).every((w) => text.includes(w)) || (plain(query) !== "" && tools.some((t) => plain(t).includes(plain(query))));
const finder = document.querySelector(".finder");
if (finder) {
  const input = finder.querySelector("input"), entries = [...document.querySelectorAll(".entry")], old = document.getElementById("older");
  const state = { data: "", topics: "" }, reset = finder.querySelector(".reset"), chips = [...finder.querySelectorAll(".chips button")];
  const show = () => {
    const q = input.value.trim();
    let n = 0;
    for (const e of entries) {
      const ok = (!state.data || e.dataset.data.split("|").includes(state.data)) && (!state.topics || e.dataset.topics.split("|").includes(state.topics)) && (!q || finds(e.dataset.text, [...e.querySelectorAll("[data-tool]")].map((i) => i.dataset.tool), q));
      e.hidden = !ok;
      n += ok;
      const where = new Map(), hits = e.querySelector(".hits");
      if (!hits) continue;
      for (const i of e.querySelectorAll(".strip i[data-tool]")) {
        const hit = plain(q).length > 1 && plain(i.dataset.tool).includes(plain(q));
        i.classList.toggle("hit", hit);
        if (hit) where.set(i.dataset.tool, [...(where.get(i.dataset.tool) || []), i.closest("a").querySelector(".label").textContent]);
      }
      e.classList.toggle("searching", where.size > 0);
      hits.hidden = !where.size;
      hits.textContent = [...where].map(([tool, modules]) => `${tool} in ${modules.join(", ")}`).join("; ");
    }
    for (const b of chips) b.setAttribute("aria-pressed", state[b.dataset.key] === b.dataset.value);
    const any = !!(q || state.data || state.topics);
    old.hidden = any && !old.querySelector(".entry:not([hidden])");
    document.querySelector(".nothing").hidden = n > 0;
    finder.querySelector("[role=status]").textContent = any ? `${n} of ${entries.length} pipelines` : `${entries.length} pipelines`;
    reset.hidden = !any;
    const ask = new URLSearchParams(Object.entries({ ...state, q }).filter((x) => x[1]));
    try { history.replaceState(null, "", location.pathname + (any ? "?" + ask : "") + location.hash); } catch { /* not possible from the disk */ }
  };
  const asked = new URLSearchParams(location.search);
  for (const b of chips) if (asked.get(b.dataset.key) === b.dataset.value) state[b.dataset.key] = b.dataset.value;
  input.value = asked.get("q") || "";
  finder.addEventListener("click", (e) => {
    const b = e.target.closest(".chips button");
    if (b) state[b.dataset.key] = state[b.dataset.key] === b.dataset.value ? "" : b.dataset.value;
    else if (e.target === reset) { state.data = state.topics = input.value = ""; input.focus(); }
    else return;
    show();
  });
  finder.addEventListener("submit", (e) => e.preventDefault());
  input.addEventListener("input", show);
  finder.hidden = false;
  show();
}
const toolSearch = document.querySelector("[data-filter=tools]");
if (toolSearch) {
  const input = toolSearch.querySelector("input"), rows = [...document.querySelectorAll(".tool-index tbody tr")], said = toolSearch.querySelector("[role=status]");
  input.addEventListener("input", () => {
    let n = 0;
    for (const r of rows) { r.hidden = input.value.trim() !== "" && !finds(r.dataset.text, [r.cells[0].textContent], input.value.trim()); n += !r.hidden; }
    said.textContent = n === rows.length ? "" : n ? `${n} found` : "No pipeline has this yet";
  });
  toolSearch.hidden = false;
}

// ---- the modules of a pipeline: a link to one opens it ----------------------------------------------------------------
const mods = [...document.querySelectorAll(".mod")];
if (mods.length) {
  const all = document.querySelector(".mod-all"), button = all.querySelector("button");
  const say = () => { button.textContent = mods.every((m) => m.open) ? "Close all" : "Open all"; };
  const open = (how) => { const m = mods.find((x) => "#" + x.id === location.hash); if (m) { m.open = true; m.scrollIntoView({ behavior: how === "jump" ? "instant" : "auto" }); } };
  all.hidden = false;
  button.addEventListener("click", () => { const on = !mods.every((m) => m.open); for (const m of mods) m.open = on; });
  for (const m of mods) m.addEventListener("toggle", say);
  for (const a of document.querySelectorAll('a[href^="#"]')) a.addEventListener("click", () => setTimeout(() => open()));  // also if the address has it already
  addEventListener("hashchange", () => open());
  addEventListener("beforeprint", () => { for (const m of mods) m.open = true; });
  open("jump");
  addEventListener("load", () => open("jump"));  // once more, as fonts and pictures move things
}

// ---- the roadmap by part ---------------------------------------------------------------------------------------------
const filter = document.querySelector(".filter");
if (filter) {
  filter.hidden = false;
  filter.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    for (const x of filter.querySelectorAll("button")) x.setAttribute("aria-pressed", x === b);
    for (const li of document.querySelectorAll(".road li")) li.hidden = b.dataset.part !== "all" && li.dataset.part !== b.dataset.part;
  });
}
