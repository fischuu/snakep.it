"use strict";
// Nothing on the site needs this file to be read. It adds the menu on small screens, the moving snake, and two things to try.
document.documentElement.classList.add("js");

// Opened from the disk, a link to a folder would show its list of files
if (location.protocol === "file:") {
  for (const a of document.querySelectorAll("a[href]")) {
    const m = a.getAttribute("href").match(/^(?!https?:|mailto:|#)([^#?]*\/)(#.*)?$/);
    if (m) a.setAttribute("href", m[1] + "index.html" + (m[2] || ""));
  }
}

const menu = document.getElementById("menu"), nav = document.getElementById("nav");
if (menu) {
  const wide = matchMedia("(min-width: 62.01rem)"), show = () => { menu.hidden = wide.matches; };
  wide.addEventListener("change", show);
  show();
  menu.addEventListener("click", () => menu.setAttribute("aria-expanded", nav.classList.toggle("open")));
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
