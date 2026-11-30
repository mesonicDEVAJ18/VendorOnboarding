/* "Check inbox" (#60): one click, one check. The button disables and says so at once, so a
   second click can't send a second request whose quick "already checked" reply would replace
   the real result. Without JS the server still reports the last check with its time. */
(function () {
  "use strict";
  document.querySelectorAll("form[data-check-inbox]").forEach(function (form) {
    form.addEventListener("submit", function () {
      var button = form.querySelector("[data-busy-label]");
      if (!button) return;
      // Disable after the submit is under way, or the browser would drop the button's value.
      setTimeout(function () {
        button.disabled = true;
        button.setAttribute("aria-busy", "true");
        button.textContent = button.getAttribute("data-busy-label");
      }, 0);
    });
  });
})();
