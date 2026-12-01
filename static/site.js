// Confirmation prompts for forms marked with data-confirm="Question?".
// (Kept out of inline onsubmit="" attributes so the Content-Security-Policy can
// block all inline scripts.)
document.addEventListener("submit", function (event) {
  var form = event.target;
  var question = form.getAttribute && form.getAttribute("data-confirm");
  if (question && !window.confirm(question)) event.preventDefault();
});
