// Maps, drawn with the Leaflet library (static/vendor/leaflet).
//  - On "Find a Fridge" (#fridge-map): a pin for every fridge in the list.
//  - On the fridge form (#picker): click to set the fridge's location.

var BOSTON = [42.3601, -71.0589];

// Every map needs "tiles": the street map images, here from OpenStreetMap.
function addStreetMap(map) {
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  }).addTo(map);
}

// ---- Find a Fridge: one pin per fridge ----
var listMap = document.getElementById("fridge-map");
if (listMap) {
  var map = L.map(listMap).setView(BOSTON, 11);
  addStreetMap(map);

  // app.py puts the pins in the page as JSON: [{name, address, lat, lng, url}, ...]
  var pins = JSON.parse(document.getElementById("pins").textContent);
  var points = [];
  pins.forEach(function (pin) {
    // Build the popup with textContent, never innerHTML, so a fridge name
    // can't sneak HTML or scripts into the page.
    var popup = document.createElement("div");
    var link = document.createElement("a");
    link.href = pin.url;
    link.textContent = pin.name;
    var address = document.createElement("div");
    address.textContent = pin.address;
    popup.append(link, address);

    L.marker([pin.lat, pin.lng]).bindPopup(popup).addTo(map);
    points.push([pin.lat, pin.lng]);
  });
  // Zoom the map so every pin fits.
  if (points.length) map.fitBounds(points, { padding: [30, 30], maxZoom: 15 });
}

// ---- Fridge form: click the map to set the location ----
var picker = document.getElementById("picker");
if (picker) {
  var latInput = document.querySelector('input[name="latitude"]');
  var lngInput = document.querySelector('input[name="longitude"]');
  var hasPin = latInput.value !== "";
  var pickerMap = L.map(picker).setView(hasPin ? [+latInput.value, +lngInput.value] : BOSTON, hasPin ? 16 : 11);
  addStreetMap(pickerMap);

  var marker = null;
  function placePin(latlng) {
    if (!marker) {
      marker = L.marker(latlng, { draggable: true }).addTo(pickerMap);
      marker.on("dragend", function () { saveLocation(marker.getLatLng()); });
    }
    marker.setLatLng(latlng);
    saveLocation(latlng);
  }
  // The hidden latitude/longitude inputs are what the form actually sends.
  function saveLocation(latlng) {
    latInput.value = latlng.lat.toFixed(6);
    lngInput.value = latlng.lng.toFixed(6);
  }

  if (hasPin) placePin(L.latLng(+latInput.value, +lngInput.value));
  pickerMap.on("click", function (e) { placePin(e.latlng); });
}
