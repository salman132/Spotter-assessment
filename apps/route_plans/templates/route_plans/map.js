(function () {
  "use strict";
  var params = new URLSearchParams(window.location.search);
  var status = document.getElementById("status");
  var form = document.getElementById("plan-form");
  form.start.value = params.get("start") || "";
  form.finish.value = params.get("finish") || "";

  // Suggest the towns that have fuel stations (any US place is still accepted).
  fetch("/api/v1/places/", { headers: { Accept: "application/json" } })
    .then(function (response) { return response.json(); })
    .then(function (body) {
      if (!body.success) { return; }
      var list = document.getElementById("places");
      var fragment = document.createDocumentFragment();
      body.data.places.forEach(function (place) {
        var option = document.createElement("option");
        option.value = place;
        fragment.appendChild(option);
      });
      list.appendChild(fragment);
    })
    .catch(function () { /* suggestions are optional */ });
  if (!params.get("start") || !params.get("finish")) {
    status.textContent = "Enter a start and a finish in the USA (place name or lat,lng).";
    return;
  }
  var map = L.map("map");
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 18,
    attribution: "&copy; OpenStreetMap contributors"
  }).addTo(map);

  function text(tag, value) {
    var element = document.createElement(tag);
    element.textContent = value;
    return element;
  }

  status.textContent = "Planning route…";
  fetch("/api/v1/route-plans/?" + params.toString(), { headers: { Accept: "application/json" } })
    .then(function (response) { return response.json(); })
    .then(function (body) {
      if (!body.success) {
        status.textContent = body.message + " (" + body.code + ")";
        return;
      }
      var data = body.data;
      var layer = L.geoJSON(data.map.geojson, {
        style: function () { return { color: "#2563eb", weight: 4 }; },
        pointToLayer: function (feature, latlng) {
          var stop = feature.properties.role === "fuel_stop";
          return L.circleMarker(latlng, {
            radius: stop ? 8 : 6,
            color: stop ? "#b45309" : "#111827",
            fillOpacity: 0.9
          });
        },
        onEachFeature: function (feature, featureLayer) {
          var p = feature.properties;
          if (p.role === "fuel_stop") {
            var popup = document.createElement("div");
            popup.appendChild(text("strong", "#" + p.sequence + " " + p.name));
            popup.appendChild(text("div", p.gallons + " gal × $" + p.price_per_gallon + " = $" + p.cost));
            featureLayer.bindPopup(popup);
          } else if (p.label) {
            featureLayer.bindPopup(text("div", p.role + ": " + p.label));
          }
        }
      }).addTo(map);
      map.fitBounds(layer.getBounds(), { padding: [20, 20] });

      status.textContent = data.route.distance_miles + " miles · " + data.summary.stops +
        " fuel stops · total fuel cost $" + data.summary.total_fuel_cost.toFixed(2);
      var list = document.getElementById("stops");
      data.fuel_stops.forEach(function (stop) {
        list.appendChild(text("li",
          "Mile " + stop.mile_marker + " — " + stop.station.name + ", " + stop.station.city + ", " +
          stop.station.state + ": " + stop.gallons + " gal at $" + stop.price_per_gallon +
          " = $" + stop.cost));
      });
    })
    .catch(function () { status.textContent = "The route plan could not be loaded."; });
})();
