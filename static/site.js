// Confirmation prompts for forms marked with data-confirm="Question?".
// (Kept out of inline onsubmit="" attributes so the Content-Security-Policy can
// block all inline scripts.)
document.addEventListener("submit", function (event) {
  var form = event.target;
  var question = form.getAttribute && form.getAttribute("data-confirm");
  if (question && !window.confirm(question)) event.preventDefault();
});

// Fridge form: show the per-day hours table only for "Set hours for each day".
(function () {
  var table = document.querySelector("[data-hours-table]");
  if (!table) return;
  var radios = document.querySelectorAll('input[name="hours_mode"]');
  function update() {
    var weekly = document.querySelector('input[name="hours_mode"]:checked');
    table.hidden = !(weekly && weekly.value === "weekly");
  }
  radios.forEach(function (r) { r.addEventListener("change", update); });
  update();
})();
