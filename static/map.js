// Maps, drawn with the Leaflet library (static/vendor/leaflet).
//  - On "Find a Fridge" (#fridge-map): a pin for every fridge in the list.
//  - On the fridge form (#picker): click to set the fridge's location.
//
// THIS FILE IS JAVASCRIPT, NOT PYTHON. It runs in the visitor's browser
// after the page has loaded, not on the server. A few differences from Python:
//   - Comments start with // instead of #.
//   - `var x = ...` creates a variable.
//   - Blocks use { curly braces } instead of indentation, and lines end with ;
//   - `function (x) { ... }` is an unnamed function, often passed straight
//     into another function to be called later ("call this when...").
//   - `document` is the web page itself. document.getElementById("pins")
//     finds the HTML element with id="pins" in the page, or gives null.
//   - L is the Leaflet library: L.map, L.marker, ... are its functions.
//
// Both maps are on different pages, so each section first checks whether its
// map's element is on the current page. `if (listMap)` is false when
// getElementById found nothing (null), and then the whole section is skipped.

// Latitude and longitude of downtown Boston, where the maps start.
var BOSTON = [42.3601, -71.0589];

// Every map needs "tiles": the street map images, here from OpenStreetMap.
// The map is split into square images; {z} is the zoom level and {x}/{y}
// which square, and Leaflet downloads the squares it needs as you move around.
function addStreetMap(map) {
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  }).addTo(map);
}

// ---- Find a Fridge: one pin per fridge ----
var listMap = document.getElementById("fridge-map");
if (listMap) {
  // Create the map inside that element, centered on Boston at zoom level 11
  // (higher numbers zoom in further; 11 shows a whole city).
  var map = L.map(listMap).setView(BOSTON, 11);
  addStreetMap(map);

  // GETTING THE PINS FROM PYTHON
  // app.py can't call JavaScript directly, so it writes the pins into the
  // page as JSON text, inside <script type="application/json" id="pins">
  // (see templates/fridges.html). Here we read that text back and turn it
  // into a JavaScript list of objects:
  //   [{name: "...", address: "...", lat: 42.3, lng: -71.1, url: "/fridges/5"}, ...]
  var pins = JSON.parse(document.getElementById("pins").textContent);
  var points = [];

  // pins.forEach(function (pin) {...}) is JavaScript's version of
  //     for pin in pins:
  // The function runs once for each pin, with that pin as `pin`.
  pins.forEach(function (pin) {
    // Build what appears when the pin is clicked: the fridge's name (as a
    // link to its page) and its address. We create the elements one by one
    // and set their text with textContent, which always shows text as plain
    // text. (The other way, innerHTML, would treat a name like
    // "<script>...</script>" as code and run it.)
    var popup = document.createElement("div");
    var link = document.createElement("a");
    link.href = pin.url;
    link.textContent = pin.name;
    var address = document.createElement("div");
    address.textContent = pin.address;
    popup.append(link, address);   // put the link and address inside the popup

    // Add the pin to the map, with the popup attached. Also remember its
    // position so we can fit them all on screen below.
    L.marker([pin.lat, pin.lng]).bindPopup(popup).addTo(map);
    points.push([pin.lat, pin.lng]);   // push = Python's append
  });

  // Zoom the map so every pin fits. fitBounds finds the smallest rectangle
  // containing all the points and zooms to it, with a 30-pixel margin, but
  // never closer than zoom 15 (so a single pin doesn't zoom in to one house).
  // points.length is 0 when there are no pins, and 0 counts as false.
  if (points.length) map.fitBounds(points, { padding: [30, 30], maxZoom: 15 });
}

// ---- Fridge form: click the map to set the location ----
//
// The form has two hidden inputs, latitude and longitude. Hidden inputs
// aren't shown, but their values are sent with the form like any other field.
// This section keeps them in step with the pin: clicking the map or dragging
// the pin writes the new position into them.
var picker = document.getElementById("picker");
if (picker) {
  // querySelector finds an element using a CSS-style description: here,
  // "the <input> whose name is latitude".
  var latInput = document.querySelector('input[name="latitude"]');
  var lngInput = document.querySelector('input[name="longitude"]');

  // When editing a fridge that already has a location, the inputs start
  // filled in. !== means "is not equal to".
  var hasPin = latInput.value !== "";

  // `condition ? a : b` is JavaScript's version of Python's `a if condition else b`.
  // So: if there's a pin, center on it, zoomed in close (16); otherwise
  // center on Boston, zoomed out (11). The + in +latInput.value turns the
  // input's text ("42.36") into a number.
  var pickerMap = L.map(picker).setView(hasPin ? [+latInput.value, +lngInput.value] : BOSTON, hasPin ? 16 : 11);
  addStreetMap(pickerMap);

  // There's only ever one pin on this map. It doesn't exist until the first
  // click (marker is null), and after that it's moved instead of re-created.
  var marker = null;
  function placePin(latlng) {
    if (!marker) {
      // First time: create a pin that can be dragged. marker.on("dragend", ...)
      // means "when the person lets go after dragging, run this function",
      // which saves the pin's new position into the inputs.
      marker = L.marker(latlng, { draggable: true }).addTo(pickerMap);
      marker.on("dragend", function () { saveLocation(marker.getLatLng()); });
    }
    marker.setLatLng(latlng);   // move the pin to the clicked spot
    saveLocation(latlng);
  }

  // Write a position into the hidden inputs, which the form then sends.
  // toFixed(6) keeps 6 decimal places (about 10 cm), enough for any building.
  function saveLocation(latlng) {
    latInput.value = latlng.lat.toFixed(6);
    lngInput.value = latlng.lng.toFixed(6);
  }

  // If the fridge already has a location, show its pin straight away.
  if (hasPin) placePin(L.latLng(+latInput.value, +lngInput.value));

  // Whenever the map is clicked, Leaflet calls this function and passes an
  // event `e`, which includes where on the map the click was (e.latlng).
  pickerMap.on("click", function (e) { placePin(e.latlng); });
}
