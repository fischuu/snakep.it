"use strict";
// Shows one slide at a time. Without this file, or on a narrow screen, the slides stand below each other.
const W = 1280, H = 720, root = document.documentElement;
const slides = [...document.querySelectorAll(".slide")], $ = (id) => document.getElementById(id);
const bar = $("bar"), notes = $("notes"), ask = new URLSearchParams(location.search), embed = ask.has("embed");
const narrow = matchMedia("(max-width: 699px)");  // innerWidth grows with the content on a phone
const title = (s) => (s.querySelector("h1, h2") || s).textContent.trim();
let now = Math.min(slides.length, Math.max(1, parseInt(location.hash.slice(1), 10) || 1)) - 1, notesOn = false, idle = null;

if (location.protocol === "file:") {
  for (const a of document.querySelectorAll("a[href]")) {
    const m = a.getAttribute("href").match(/^(?!https?:|mailto:|#)([^#?]*\/)(#.*)?$/);
    if (m) a.setAttribute("href", m[1] + "index.html" + (m[2] || ""));
  }
}
root.classList.toggle("embed", embed);
for (const a of document.querySelectorAll(".slide a[href]")) if (embed) a.target = "_top";

const cells = slides.map((s, i) => {
  const b = document.createElement("button");
  b.type = "button";
  b.title = title(s);
  b.setAttribute("aria-label", `Slide ${i + 1}: ${title(s)}`);
  b.addEventListener("click", () => go(i));
  $("cells").append(b);
  return b;
});

function fit() {
  const flow = narrow.matches;  // then it is a page to scroll
  root.classList.toggle("flow", flow);
  root.classList.toggle("stage", !flow);
  bar.hidden = flow || ask.has("still");  // ?still is for the preview picture
  notes.hidden = flow || !notesOn;
  if (flow) return slides.forEach((s) => { s.style.transform = ""; s.inert = false; });
  const full = !!document.fullscreenElement, w = innerWidth, h = innerHeight - (full ? 0 : bar.offsetHeight) - (notes.hidden ? 0 : notes.offsetHeight);
  const k = Math.min(w / W, h / H);
  slides.forEach((s, j) => { s.style.transform = `translate(${(w - W * k) / 2}px, ${(h - H * k) / 2}px) scale(${k})`; s.inert = j !== now; });
}

function go(i, first) {
  now = Math.max(0, Math.min(slides.length - 1, i));
  slides.forEach((s, j) => { s.classList.toggle("now", j === now); s.inert = !root.classList.contains("flow") && j !== now; });
  cells.forEach((c, j) => { c.className = j < now ? "done" : j === now ? "now" : ""; if (j === now) c.setAttribute("aria-current", "true"); else c.removeAttribute("aria-current"); });
  $("count").textContent = `${now + 1} / ${slides.length}`;
  $("prev").disabled = now === 0;
  $("next").disabled = now === slides.length - 1;
  const n = slides[now].querySelector(".notes");
  notes.innerHTML = n ? n.innerHTML : "<p>There is no note for this slide.</p>";
  if (first) return;
  $("say").textContent = `Slide ${now + 1} of ${slides.length}: ${title(slides[now])}`;
  history.replaceState(null, "", "#" + (now + 1));
}

const toggleNotes = () => { notesOn = !notesOn; $("show-notes").setAttribute("aria-pressed", notesOn); fit(); };
const toggleFull = () => document.fullscreenElement ? document.exitFullscreen() : root.requestFullscreen && root.requestFullscreen();

$("prev").addEventListener("click", () => go(now - 1));
$("next").addEventListener("click", () => go(now + 1));
$("show-notes").addEventListener("click", toggleNotes);
$("full").hidden = !document.fullscreenEnabled;
$("full").addEventListener("click", toggleFull);
addEventListener("keydown", (e) => {
  if (e.ctrlKey || e.metaKey || e.altKey || root.classList.contains("flow")) return;
  const onButton = e.target.closest && e.target.closest("button, a");
  const what = { ArrowRight: 1, ArrowDown: 1, PageDown: 1, " ": onButton ? 0 : 1, ArrowLeft: -1, ArrowUp: -1, PageUp: -1 }[e.key];
  if (what) go(now + what);
  else if (e.key === "Home") go(0);
  else if (e.key === "End") go(slides.length - 1);
  else if (e.key === "n" || e.key === "N") return toggleNotes();
  else if (e.key === "f" || e.key === "F") return toggleFull();
  else return;
  e.preventDefault();
});
let from = null;
addEventListener("touchstart", (e) => { from = e.touches.length === 1 ? [e.touches[0].clientX, e.touches[0].clientY] : null; }, { passive: true });
addEventListener("touchend", (e) => {
  if (!from || root.classList.contains("flow")) return;
  const dx = e.changedTouches[0].clientX - from[0], dy = e.changedTouches[0].clientY - from[1];
  if (Math.abs(dx) > 50 && Math.abs(dx) > 2 * Math.abs(dy)) go(now + (dx < 0 ? 1 : -1));
}, { passive: true });
addEventListener("pointermove", () => { root.classList.remove("idle"); clearTimeout(idle); idle = setTimeout(() => root.classList.add("idle"), 2500); });
addEventListener("hashchange", () => { const n = parseInt(location.hash.slice(1), 10); if (n) go(n - 1); });
addEventListener("resize", fit);
const paper = () => {  // in a PDF, links have to lead to the website
  for (const s of slides) { s.inert = false; for (const a of s.querySelectorAll("a[href]")) a.href = new URL(a.getAttribute("href"), $("deck").dataset.site); }
};
if (ask.has("notes")) {  // ?print&notes is for the PDF with notes: two slides on a page of A4, each with what to say below it
  const size = document.createElement("style");
  size.textContent = "@page { size: A4 portrait; margin: 0; }";
  document.head.append(size);
  root.classList.add("handout");
  for (const s of slides) {
    const sheet = document.createElement("div"), frame = document.createElement("div"), n = s.querySelector(".notes");
    sheet.className = "sheet";
    frame.className = "frame";
    s.before(sheet);
    frame.append(s);
    sheet.append(frame);
    if (n) { const said = document.createElement("div"); said.className = "said"; said.innerHTML = n.innerHTML; sheet.append(said); }
  }
}
addEventListener("beforeprint", paper);
if (ask.has("print")) addEventListener("load", paper);
addEventListener("afterprint", fit);
document.addEventListener("fullscreenchange", fit);
fit();
go(now, true);
fit();
