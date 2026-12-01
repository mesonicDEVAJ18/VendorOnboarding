/* Vendor language switcher (issue 6.1). Progressive: without JS the vendor picks a language and
   presses "Change". With it, picking submits at once, and anything typed into a form on the page
   (marked data-keep-on-switch) survives the reload: it is kept in sessionStorage for that one
   reload and removed as soon as it is put back. The CSRF token is never kept. */
(function () {
  "use strict";
  var switcher = document.querySelector("[data-lang-switch]");
  if (!switcher) return;
  var key = "lang-keep:" + location.pathname;
  var SKIP = { csrfmiddlewaretoken: true };

  function keptForms() {
    return Array.prototype.slice.call(document.querySelectorAll("form[data-keep-on-switch]"));
  }

  function save() {
    var saved = [];
    keptForms().forEach(function (form, index) {
      Array.prototype.forEach.call(form.elements, function (el) {
        if (!el.name || SKIP[el.name] || el.type === "file" || el.type === "submit" || el.type === "button") return;
        if (el.type === "checkbox" || el.type === "radio") {
          saved.push({ f: index, n: el.name, v: el.value, c: el.checked });
        } else {
          saved.push({ f: index, n: el.name, v: el.value });
        }
      });
    });
    try {
      if (saved.length) sessionStorage.setItem(key, JSON.stringify(saved));
    } catch (e) { /* storage off: the page reloads with what the server knows */ }
  }

  function restore() {
    var raw;
    try {
      raw = sessionStorage.getItem(key);
      sessionStorage.removeItem(key);
    } catch (e) { return; }
    if (!raw) return;
    var forms = keptForms();
    JSON.parse(raw).forEach(function (item) {
      var form = forms[item.f];
      if (!form) return;
      Array.prototype.forEach.call(form.elements, function (el) {
        if (el.name !== item.n) return;
        if (el.type === "checkbox" || el.type === "radio") {
          if (el.value === item.v) el.checked = item.c;
        } else if (el.type !== "file") {
          el.value = item.v;
        }
      });
    });
  }

  restore();
  switcher.addEventListener("submit", save);
  var select = switcher.querySelector("select");
  var button = switcher.querySelector("[type=submit]");
  if (button) button.hidden = true;
  select.addEventListener("change", function () {
    save();
    switcher.submit();
  });
})();
