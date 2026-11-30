/* Vendor form (issue 2.3): show the rule pack's blocks for the chosen country.
   Progressive: without JS every block shows and the server uses the country's pack. */
(function () {
  "use strict";
  var form = document.querySelector("[data-vendor-form]");
  if (!form) return;
  var country = form.querySelector("[name=country]");
  var noGst = form.querySelector("[name=not_gst_registered]");
  var gstin = form.querySelector("[name=gstin]");
  var declaration = form.querySelector("[name=gst_declaration]");

  function field(el) { return el && el.closest(".field"); }

  function sync() {
    var pack = country.value === "IN" ? "IN" : "GENERIC";
    form.querySelectorAll("[data-pack]").forEach(function (el) {
      el.hidden = el.getAttribute("data-pack") !== pack;
    });
    if (pack === "IN" && noGst) {
      if (field(gstin)) field(gstin).hidden = noGst.checked;
      if (field(declaration)) field(declaration).hidden = !noGst.checked;
    }
  }

  country.addEventListener("change", sync);
  if (noGst) noGst.addEventListener("change", sync);
  sync();
})();
