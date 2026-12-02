// Maps for FridgeFinder, built on Leaflet (static/vendor/leaflet).
//  - #fridge-map: shows every fridge in the JSON from #fridge-map-data.
//  - #location-picker: on the admin form, click to set latitude/longitude.

(function () {
  "use strict";

  var DEFAULT_CENTER = [42.3601, -71.0589]; // Boston
  var DEFAULT_ZOOM = 12;
  var STATUS_COLORS = { active: "#2e7d4f", paused: "#c47f17", closed: "#8a8f8b" };

  function addTiles(map) {
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text; // textContent, never innerHTML: names come from admins
    return node;
  }

  function popupFor(fridge) {
    var box = el("div", "map-popup");
    var title = el("a", "map-popup-title", fridge.name);
    title.href = fridge.url;
    box.appendChild(title);
    box.appendChild(el("div", null, fridge.address));
    var place = [fridge.neighborhood, fridge.city].filter(Boolean).join(", ");
    if (place) box.appendChild(el("div", "muted", place));
    var labels = (document.getElementById("fridge-map-labels") || {}).dataset || {};
    if (fridge.status === "active" && fridge.open === true) box.appendChild(el("div", "map-popup-open", labels.open || "Open now"));
    else if (fridge.status === "active" && fridge.open === false) box.appendChild(el("div", "map-popup-closed", labels.closed || "Closed now"));
    var access = [fridge.cost, fridge.id_label].filter(Boolean).join(" · ");
    if (access) box.appendChild(el("div", "map-popup-access", access));
    if (fridge.status !== "active") box.appendChild(el("span", "badge", fridge.status));
    var directions = el("a", "map-popup-directions", labels.directions || "Get directions →");
    directions.href = "https://www.google.com/maps/search/?api=1&query=" +
      encodeURIComponent(fridge.lat + "," + fridge.lng);
    directions.target = "_blank";
    directions.rel = "noopener";
    box.appendChild(directions);
    return box;
  }

  function initFridgeMap() {
    var container = document.getElementById("fridge-map");
    var dataNode = document.getElementById("fridge-map-data");
    if (!container || !dataNode) return;
    var fridges = JSON.parse(dataNode.textContent);

    var map = L.map(container, { scrollWheelZoom: false }).setView(DEFAULT_CENTER, DEFAULT_ZOOM);
    addTiles(map);

    var bounds = [];
    fridges.forEach(function (fridge) {
      var color = STATUS_COLORS[fridge.status] || STATUS_COLORS.closed;
      L.circleMarker([fridge.lat, fridge.lng], {
        radius: 10, color: "#ffffff", weight: 2, fillColor: color, fillOpacity: 0.95,
      })
        .bindPopup(popupFor(fridge))
        .bindTooltip(el("span", null, fridge.name)) // a plain string would be parsed as HTML
        .addTo(map);
      bounds.push([fridge.lat, fridge.lng]);
    });

    function frame() {
      if (bounds.length === 1) map.setView(bounds[0], 15);
      else if (bounds.length > 1) map.fitBounds(bounds, { padding: [40, 40], maxZoom: 15 });
    }
    frame();
    // The page can still shift (styles, images) after the map is drawn; re-measure
    // once everything has loaded so pins sit exactly where they're clicked.
    whenLoaded(function () { map.invalidateSize(); frame(); });

    // Zoom with the scroll wheel only after the map is clicked, so scrolling the page doesn't get stuck.
    map.on("click", function () { map.scrollWheelZoom.enable(); });
    map.on("mouseout", function () { map.scrollWheelZoom.disable(); });

    var locate = document.getElementById("locate-me");
    var youAreHere = null;  // one marker, moved on each "Near me" press
    if (locate && navigator.geolocation) {
      locate.hidden = false;
      locate.addEventListener("click", function () {
        locate.disabled = true;
        var idle = locate.textContent;
        locate.textContent = locate.dataset.finding || "Finding you…";
        navigator.geolocation.getCurrentPosition(function (pos) {
          var here = [pos.coords.latitude, pos.coords.longitude];
          if (youAreHere) youAreHere.setLatLng(here);
          else youAreHere = L.circleMarker(here, { radius: 8, color: "#ffffff", weight: 3, fillColor: "#1a73e8", fillOpacity: 1 })
            .bindTooltip(el("span", null, locate.dataset.here || "You are here")).addTo(map);
          map.setView(here, 14);
          locate.textContent = idle;
          locate.disabled = false;
        }, function () {
          locate.textContent = locate.dataset.unavailable || "Location unavailable";
          locate.disabled = false;
          setTimeout(function () { locate.textContent = idle; }, 4000);
        }, { timeout: 10000 });
      });
    }
  }

  function whenLoaded(fn) {
    if (document.readyState === "complete") fn();
    else window.addEventListener("load", fn, { once: true });
  }

  function initLocationPicker() {
    var container = document.getElementById("location-picker");
    if (!container) return;
    var latInput = document.querySelector('input[name="latitude"]');
    var lngInput = document.querySelector('input[name="longitude"]');

    function current() {
      var lat = parseFloat(latInput.value), lng = parseFloat(lngInput.value);
      if (isNaN(lat) || isNaN(lng) || Math.abs(lat) > 90 || Math.abs(lng) > 180) return null;
      return [lat, lng];
    }

    var start = current();
    var map = L.map(container).setView(start || DEFAULT_CENTER, start ? 16 : DEFAULT_ZOOM);
    addTiles(map);
    var marker = null;

    function place(latlng) {
      if (marker) marker.setLatLng(latlng);
      else {
        marker = L.marker(latlng, { draggable: true }).addTo(map);
        marker.on("dragend", function () { fill(marker.getLatLng()); });
      }
    }
    function fill(latlng) {
      latlng = latlng.wrap();  // keep longitude in -180..180 even if the map was panned around the world
      latInput.value = latlng.lat.toFixed(6);
      lngInput.value = latlng.lng.toFixed(6);
    }

    if (start) place(start);
    whenLoaded(function () { map.invalidateSize(); });
    map.on("click", function (e) { place(e.latlng.wrap()); fill(e.latlng); });
    [latInput, lngInput].forEach(function (input) {
      input.addEventListener("change", function () {
        var ll = current();
        if (ll) { place(ll); map.setView(ll, Math.max(map.getZoom(), 15)); }
      });
    });

    var clear = document.getElementById("clear-location");
    if (clear) clear.addEventListener("click", function () {
      latInput.value = ""; lngInput.value = "";
      if (marker) { map.removeLayer(marker); marker = null; }
    });
  }

  initFridgeMap();
  initLocationPicker();
})();
