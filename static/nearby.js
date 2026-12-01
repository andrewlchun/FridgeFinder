// "Nearest first" on the fridge list: sorts the cards by distance from the
// visitor. Their location is used only here in the browser; it's never sent
// to the server. Button text comes from data- attributes so it can be translated.
(function () {
  "use strict";
  var button = document.getElementById("sort-nearest");
  var list = document.getElementById("fridge-cards");
  if (!button || !list || !navigator.geolocation) return;
  if (!list.querySelector("[data-lat]")) return;  // nothing has a location to sort by
  button.hidden = false;
  var label = button.textContent;

  function miles(lat1, lng1, lat2, lng2) {  // great-circle distance (haversine)
    var r = 3958.8, toRad = Math.PI / 180;
    var dLat = (lat2 - lat1) * toRad, dLng = (lng2 - lng1) * toRad;
    var a = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
            Math.cos(lat1 * toRad) * Math.cos(lat2 * toRad) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
    return 2 * r * Math.asin(Math.sqrt(a));
  }

  button.addEventListener("click", function () {
    button.disabled = true;
    button.textContent = button.dataset.finding;
    navigator.geolocation.getCurrentPosition(function (pos) {
      var here = pos.coords, cards = Array.prototype.slice.call(list.children);
      cards.forEach(function (card) {
        var d = card.dataset.lat ? miles(here.latitude, here.longitude, +card.dataset.lat, +card.dataset.lng) : Infinity;
        card.dataset.distance = d;
        var out = card.querySelector(".distance");
        if (out && isFinite(d)) { out.textContent = d.toFixed(d < 10 ? 1 : 0) + " " + button.dataset.unit; out.hidden = false; }
      });
      cards.sort(function (a, b) { return a.dataset.distance - b.dataset.distance; });  // unknown locations last
      cards.forEach(function (card) { list.appendChild(card); });
      button.textContent = button.dataset.sorted;
    }, function () {
      button.textContent = button.dataset.unavailable;
      button.disabled = false;
      setTimeout(function () { button.textContent = label; }, 4000);
    }, { timeout: 10000, maximumAge: 300000 });
  });
})();
