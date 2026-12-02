/* Stage step-through (#62): select a step on the rail without reloading, Play through the run,
   and step with the arrow keys. Progressive: every stage and Prev/Next is a ?stage=N link, so the
   page works the same without this script. Motion is a 200 ms fade only; under
   prefers-reduced-motion, Play jumps straight to the final state (the decision). */
(function () {
  "use strict";
  var root = document.querySelector("[data-stepper]");
  if (!root) return;

  var DECISION = 6;
  var STEP_MS = 1200;
  var reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var steps = Array.prototype.slice.call(root.querySelectorAll("[data-rail] [data-step]"));
  var panels = Array.prototype.slice.call(root.querySelectorAll("[data-panel]"));
  var prev = root.querySelector("[data-step-prev]");
  var next = root.querySelector("[data-step-next]");
  var play = root.querySelector("[data-step-play]");
  var position = root.querySelector("[data-step-position]");
  var hint = root.querySelector("[data-step-hint]");
  var passable = ["pass", "na", "warn", "fix", "review", "reject", "checked", "none", "decided"];
  var selected = parseInt(root.getAttribute("data-selected"), 10) || 0;
  var timer = null;

  function stepUrl(n) {
    var url = new URL(window.location.href);
    url.searchParams.set("stage", String(n));
    return url.pathname + url.search;
  }

  /* Same rules as onboarding/rail.py finish(): the line reaches up to the cursor and stops at
     a stage that is still waiting; steps after the cursor recede. */
  function render(n) {
    var reached = true;
    steps.forEach(function (el, i) {
      reached = reached && passable.indexOf(el.getAttribute("data-node")) !== -1 && i <= n;
      el.classList.toggle("is-reached", reached);
      el.classList.toggle("is-ahead", i > n);
      el.classList.toggle("is-current", i === n);
      var link = el.querySelector("[data-step-link]");
      if (link) {
        if (i === n) link.setAttribute("aria-current", "step"); else link.removeAttribute("aria-current");
      }
    });
    steps.forEach(function (el, i) {
      var below = steps[i + 1];
      el.classList.toggle("is-linked", !!below && el.classList.contains("is-reached") && below.classList.contains("is-reached"));
    });
    panels.forEach(function (panel) {
      var show = parseInt(panel.getAttribute("data-panel"), 10) === n;
      if (show && panel.hidden) {
        panel.hidden = false;
        if (!reduced) { panel.classList.remove("fade-in"); void panel.offsetWidth; panel.classList.add("fade-in"); }
      } else if (!show) {
        panel.hidden = true;
      }
    });
    setLink(prev, n > 0 ? n - 1 : null);
    setLink(next, n < DECISION ? n + 1 : null);
    if (position) position.textContent = n === DECISION ? "Decision" : "Stage " + (n + 1) + " of 6";
  }

  function setLink(el, n) {
    if (!el) return;
    if (n === null) { el.setAttribute("aria-disabled", "true"); el.setAttribute("href", "#"); }
    else { el.removeAttribute("aria-disabled"); el.setAttribute("href", stepUrl(n)); }
  }

  function select(n, keepPlaying) {
    selected = Math.max(0, Math.min(DECISION, n));
    if (!keepPlaying) stop();
    render(selected);
    window.history.replaceState(null, "", stepUrl(selected));
  }

  function stop() {
    if (timer) { clearInterval(timer); timer = null; }
    if (play) { play.textContent = "Play"; play.setAttribute("aria-pressed", "false"); }
  }

  function start() {
    if (reduced) { select(DECISION); return; }  // show the final state, no animation
    if (selected >= DECISION) select(0, true); else select(selected + 1, true);
    play.textContent = "Pause";
    play.setAttribute("aria-pressed", "true");
    timer = setInterval(function () {
      if (selected >= DECISION) { stop(); return; }
      select(selected + 1, true);
    }, STEP_MS);
  }

  root.addEventListener("click", function (event) {
    var link = event.target.closest("[data-step-link]");
    if (link) { event.preventDefault(); select(parseInt(link.getAttribute("data-step-link"), 10)); return; }
    if (event.target.closest("[data-step-prev]")) { event.preventDefault(); if (selected > 0) select(selected - 1); return; }
    if (event.target.closest("[data-step-next]")) { event.preventDefault(); if (selected < DECISION) select(selected + 1); }
  });

  if (play) {
    play.hidden = false;
    play.setAttribute("aria-pressed", "false");
    play.addEventListener("click", function () { if (timer) stop(); else start(); });
  }
  if (hint) hint.hidden = false;

  document.addEventListener("keydown", function (event) {
    var tag = (event.target.tagName || "").toLowerCase();
    if (["input", "select", "textarea"].indexOf(tag) !== -1 || event.metaKey || event.ctrlKey || event.altKey) return;
    if (event.key === "ArrowRight") { event.preventDefault(); select(selected + 1); }
    else if (event.key === "ArrowLeft") { event.preventDefault(); select(selected - 1); }
    else if (event.key === " " && play && (tag === "body" || event.target === play)) {
      event.preventDefault();
      if (timer) stop(); else start();
    }
  });
})();
