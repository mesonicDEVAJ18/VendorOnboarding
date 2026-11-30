/* Easter egg: click the credit name in the footer and a cat peeks in from a random screen edge,
   meows, blinks and leaves. One cat at a time. The look (slide, or a plain appear under
   prefers-reduced-motion) lives in chrome.css (.peek-cat); this only picks the spot and the timing. */
(function () {
  "use strict";
  var trigger = document.querySelector("[data-cat-trigger]");
  var cat = document.querySelector("[data-cat]");
  if (!trigger || !cat) return;

  var EDGES = ["bottom", "left", "right", "top"];
  var HOLD = 2600; // ms the cat stays out
  var EXIT = 300;  // ms for the slide back out (CSS transition is 250ms)
  var busy = false;

  function meow() {
    var src = trigger.getAttribute("data-meow");
    if (!src || typeof Audio === "undefined") return;
    try {
      var played = new Audio(src).play();
      if (played && played.catch) played.catch(function () {});
    } catch (e) { /* muted or blocked: the cat still comes */ }
  }

  trigger.addEventListener("click", function () {
    if (busy) return;
    busy = true;
    cat.setAttribute("data-edge", EDGES[Math.floor(Math.random() * EDGES.length)]);
    cat.style.setProperty("--along", (15 + Math.random() * 70).toFixed(1) + "%");
    cat.hidden = false;
    cat.getBoundingClientRect(); // paint the off-screen start before sliding in
    requestAnimationFrame(function () { cat.classList.add("is-out"); });
    meow();
    setTimeout(function () {
      cat.classList.remove("is-out");
      setTimeout(function () {
        cat.hidden = true;
        busy = false;
      }, EXIT);
    }, HOLD);
  });
})();
