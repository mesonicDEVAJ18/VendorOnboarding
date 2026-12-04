/* Home page wordmark: "vendor onboarding" drawn in dots on one canvas, to play with.
 *
 * Every dot starts ink. Each has a colour picked once from a seeded PRNG (the same on every load) and shows it
 * when the pointer passes over it, then keeps it. The pointer pushes dots away and they spring back; a click,
 * tap, Enter or Space sends a burst that scatters and colours the dots around it.
 *
 * Cheap for the server and the visitor: a static file, one canvas, and the animation loop runs only while
 * something moves (it stops once every dot has settled, and while the band is off screen).
 * A few dots of the "a" start loose, as in zamp's mark, and drift home at the first interaction.
 * prefers-reduced-motion: nothing moves; dots still take their colours. Without this script the band shows
 * the plain H1.
 */
(function () {
  "use strict";

  var band = document.querySelector("[data-wordmark]");
  if (!band) return;
  var canvas = band.querySelector("canvas");
  var ctx = canvas && canvas.getContext && canvas.getContext("2d");
  if (!ctx) return;

  // --- Glyphs: 12 rows (3 ascender, 7 x-height, 2 descender), strokes 2 dots wide. -------------------------
  var A = ["", "", ""];            // empty ascender
  var D = ["", ""];                // empty descender
  var GLYPHS = {
    v: A.concat(["##..##", "##..##", "##..##", "##..##", ".####.", ".####.", "..##.."], D),
    e: A.concat([".####.", "##..##", "##..##", "######", "##....", "##....", ".#####"], D),
    n: A.concat(["#####.", "##..##", "##..##", "##..##", "##..##", "##..##", "##..##"], D),
    d: ["....##", "....##", "....##"].concat([".#####", "##..##", "##..##", "##..##", "##..##", "##..##", ".#####"], D),
    o: A.concat([".####.", "##..##", "##..##", "##..##", "##..##", "##..##", ".####."], D),
    r: A.concat(["##.###", "####..", "###...", "##....", "##....", "##....", "##...."], D),
    b: ["##....", "##....", "##...."].concat(["#####.", "##..##", "##..##", "##..##", "##..##", "##..##", "#####."], D),
    a: A.concat([".####.", "....##", ".#####", "##..##", "##..##", "##..##", ".#####"], D),
    i: ["", "##", ""].concat(["##", "##", "##", "##", "##", "##", "##"], D),
    g: A.concat([".#####", "##..##", "##..##", "##..##", "##..##", ".#####", "....##"], ["....##", ".####."]),
  };
  var ROWS = 12, GAP = 2, SPACE = 4, PAD = 1, LINE_GAP = 3;
  var WORDS = ["vendor", "onboarding"];

  function width(word) {
    var w = 0;
    for (var i = 0; i < word.length; i++) w += GLYPHS[word[i]][3].length + (i ? GAP : 0);
    return w;
  }

  // --- Seeded colours: the lighter palette, weighted (pale greys most, a few saturated). --------------------
  var INK = [23, 23, 23];
  var PALETTE = [
    [[222, 222, 222], 5], [[207, 207, 207], 4], [[154, 154, 154], 2], [[179, 187, 159], 3],
    [[169, 203, 255], 3], [[246, 201, 230], 3], [[92, 106, 74], 1], [[0, 94, 255], 1],
  ];
  var seed = 20261204;
  function rand() {  // mulberry32
    seed |= 0; seed = (seed + 0x6d2b79f5) | 0;
    var t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  }
  var total = PALETTE.reduce(function (s, p) { return s + p[1]; }, 0);
  function pick() {
    var r = rand() * total;
    for (var i = 0; i < PALETTE.length; i++) { r -= PALETTE[i][1]; if (r < 0) return PALETTE[i][0]; }
    return PALETTE[0][0];
  }

  // --- Dots, in text order (the same order in either layout, so a resize keeps each dot's state). ----------
  // Each: cell (word, column in word, row) → home; position, velocity; colour; reveal 0..1.
  var dots = [];
  var aDots = [];  // the "a" of onboarding: a few start loose, as in zamp's mark
  WORDS.forEach(function (word, w) {
    var x0 = 0;
    for (var i = 0; i < word.length; i++) {
      var g = GLYPHS[word[i]], gw = g[3].length;
      for (var r = 0; r < ROWS; r++) {
        for (var c = 0; c < gw; c++) {
          if ((g[r] || "")[c] !== "#") continue;
          var dot = { w: w, col: x0 + c, row: r, color: pick(), reveal: 0, target: 0, ring: false };
          dots.push(dot);
          if (word[i] === "a") aDots.push(dot);
        }
      }
      x0 += gw + GAP;
    }
  });
  // Stray dots and hollow rings above the "a", homed where they float.
  var aCol = aDots.length ? aDots[0].col : 30;
  for (var s = 0; s < 10; s++) {
    dots.push({
      w: 1, col: aCol - 2 + rand() * 9, row: -0.5 + rand() * 2.6, color: pick(),
      reveal: 0, target: 0, ring: rand() < 0.4, stray: true,
    });
  }
  var loose = aDots.filter(function () { return rand() < 0.3; });

  // --- Layout ------------------------------------------------------------------------------------------------
  var narrow = window.matchMedia("(max-width: 700px)");
  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
  var pitch = 10, cssW = 0, cssH = 0, dpr = 1, laidOut = false;

  function layout() {
    var two = narrow.matches;
    var cols = (two ? Math.max(width(WORDS[0]), width(WORDS[1])) : width(WORDS[0]) + SPACE + width(WORDS[1])) + 2 * PAD;
    var rows = (two ? 2 * ROWS + LINE_GAP : ROWS) + 2 * PAD;
    cssW = band.clientWidth;
    if (!cssW) return;
    var scale = laidOut ? cssW / cols / pitch : 1;
    pitch = cssW / cols;
    cssH = pitch * rows;
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.style.height = cssH + "px";
    canvas.width = Math.round(cssW * dpr);
    canvas.height = Math.round(cssH * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    var shift = two ? 0 : width(WORDS[0]) + SPACE;
    dots.forEach(function (d) {
      var col = d.col + PAD + (d.w === 1 ? shift : 0);
      var row = d.row + PAD + (two && d.w === 1 ? ROWS + LINE_GAP : 0);
      var hx = (col + 0.5) * pitch, hy = (row + 0.5) * pitch;
      if (!laidOut) {
        d.x = hx; d.y = hy; d.vx = 0; d.vy = 0;
      } else {  // keep any displacement (the loose dots), scaled to the new pitch
        d.x = hx + (d.x - d.hx) * scale; d.y = hy + (d.y - d.hy) * scale;
      }
      d.hx = hx; d.hy = hy;
    });
    if (!laidOut && !reduced.matches) {
      loose.forEach(function (d) {
        d.x += (rand() - 0.5) * pitch * 3; d.y += (rand() - 0.6) * pitch * 3;
      });
    }
    laidOut = true;
  }

  // --- Drawing -----------------------------------------------------------------------------------------------
  function mix(d) {
    var t = d.reveal, c = d.color;
    return "rgb(" + Math.round(INK[0] + (c[0] - INK[0]) * t) + "," + Math.round(INK[1] + (c[1] - INK[1]) * t) +
      "," + Math.round(INK[2] + (c[2] - INK[2]) * t) + ")";
  }
  function draw() {
    ctx.clearRect(0, 0, cssW, cssH);
    var r = pitch * 0.36;
    ctx.lineWidth = Math.max(1, pitch * 0.12);
    for (var i = 0; i < dots.length; i++) {
      var d = dots[i];
      ctx.beginPath();
      ctx.arc(d.x, d.y, d.ring ? r * 0.8 : r, 0, 6.2832);
      if (d.ring) { ctx.strokeStyle = mix(d); ctx.stroke(); } else { ctx.fillStyle = mix(d); ctx.fill(); }
    }
  }

  // --- Motion: springs home, pushed by the pointer; runs only while anything moves. -----------------------
  var pointer = null, running = false, played = false, visible = true, last = 0;
  var FADE_MS = 200;

  function reveal(x, y, radius) {
    var r2 = radius * radius, any = false;
    for (var i = 0; i < dots.length; i++) {
      var d = dots[i];
      if (d.target) continue;
      var dx = d.x - x, dy = d.y - y;
      if (dx * dx + dy * dy <= r2) { d.target = 1; any = true; }
    }
    return any;
  }

  function step(now) {
    var dt = last ? Math.min(now - last, 50) : 16;
    last = now;
    var moving = false, k = 0.075, damp = 0.8;
    var push = pitch * 4, push2 = push * push;
    for (var i = 0; i < dots.length; i++) {
      var d = dots[i];
      if (d.reveal < d.target) {
        d.reveal = reduced.matches ? 1 : Math.min(1, d.reveal + dt / FADE_MS);
        moving = true;
      }
      if (reduced.matches) continue;
      var ax = (d.hx - d.x) * k, ay = (d.hy - d.y) * k;
      if (pointer) {
        var dx = d.x - pointer.x, dy = d.y - pointer.y, q = dx * dx + dy * dy;
        if (q < push2 && q > 0.01) {
          var dist = Math.sqrt(q), f = (1 - dist / push) * pitch * 0.35;
          ax += (dx / dist) * f; ay += (dy / dist) * f;
        }
      }
      d.vx = (d.vx + ax) * damp; d.vy = (d.vy + ay) * damp;
      d.x += d.vx; d.y += d.vy;
      if (Math.abs(d.vx) > 0.02 || Math.abs(d.vy) > 0.02 || Math.abs(d.hx - d.x) > 0.1 || Math.abs(d.hy - d.y) > 0.1) {
        moving = true;
      } else {
        d.x = d.hx; d.y = d.hy; d.vx = 0; d.vy = 0;
      }
    }
    draw();
    if ((moving || pointer) && visible) {
      requestAnimationFrame(step);
    } else {
      running = false; last = 0;
    }
  }
  function start() {
    played = true;
    if (running || !visible || !laidOut) return;
    running = true;
    requestAnimationFrame(step);
  }

  function local(e) {
    var rect = canvas.getBoundingClientRect();
    return { x: e.clientX - rect.left, y: e.clientY - rect.top };
  }
  function burst(at) {
    reveal(at.x, at.y, pitch * 6);
    if (!reduced.matches) {
      var reach = pitch * 10;
      dots.forEach(function (d) {
        var dx = d.x - at.x, dy = d.y - at.y, dist = Math.sqrt(dx * dx + dy * dy) || 1;
        if (dist > reach) return;
        var f = (1 - dist / reach) * pitch * 2.2;
        d.vx += (dx / dist) * f + (rand() - 0.5) * pitch * 0.4;
        d.vy += (dy / dist) * f + (rand() - 0.5) * pitch * 0.4;
      });
    }
    start();
  }

  canvas.addEventListener("pointermove", function (e) {
    pointer = local(e);
    reveal(pointer.x, pointer.y, pitch * 1.6);
    if (reduced.matches) pointer = null;
    start();
  });
  canvas.addEventListener("pointerleave", function () { pointer = null; start(); });
  canvas.addEventListener("pointercancel", function () { pointer = null; start(); });
  canvas.addEventListener("pointerdown", function (e) { burst(local(e)); });
  canvas.addEventListener("keydown", function (e) {
    if (e.key !== "Enter" && e.key !== " ") return;
    e.preventDefault();
    burst({ x: cssW / 2, y: cssH / 2 });
  });

  // --- Lifecycle ---------------------------------------------------------------------------------------------
  canvas.hidden = false;
  band.classList.add("is-drawn");
  layout();
  draw();  // the loose dots stay loose until the first interaction

  var resizeTimer = 0;
  function relayout() {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () { layout(); draw(); }, 120);
  }
  if ("ResizeObserver" in window) {
    new ResizeObserver(relayout).observe(band);
  } else {
    window.addEventListener("resize", relayout);
  }
  if (narrow.addEventListener) narrow.addEventListener("change", relayout);
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(function (entries) {
      visible = entries[0].isIntersecting;
      if (visible && played) start();  // finish a burst cut off by scrolling away
    }).observe(band);
  }
})();
