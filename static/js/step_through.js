/* Stage step-through (issue 2.10): "Replay" reveals the run's stages in order, as they ran.
   Calm motion only: a 200 ms fade per stage. With prefers-reduced-motion the button is not
   shown and the page keeps its final state. Without JS, Prev/Next links step server-side. */
(function () {
  "use strict";
  var button = document.querySelector("[data-replay]");
  var list = document.querySelector("[data-stages]");
  if (!button || !list) return;
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

  var stages = Array.prototype.slice.call(list.querySelectorAll("[data-stage]"));
  var STEP_MS = 650;
  var timers = [];

  button.hidden = false;
  button.addEventListener("click", function () {
    timers.forEach(clearTimeout);
    timers = [];
    stages.forEach(function (el) { el.classList.add("step--hidden"); });
    stages.forEach(function (el, i) {
      timers.push(setTimeout(function () {
        el.classList.remove("step--hidden");
        el.classList.add("fade-in");
      }, STEP_MS * (i + 1)));
    });
  });
})();
