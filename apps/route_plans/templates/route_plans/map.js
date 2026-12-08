(function () {
  "use strict";
  var DRIVE_MS = 6000;
  var PAUSE_MS = 900;
  var USA_CENTER = [39.5, -98.35];
  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var params = new URLSearchParams(window.location.search);
  var status = document.getElementById("status");
  var replay = document.getElementById("replay");
  var progress = document.getElementById("progress");
  var fuelLevel = document.getElementById("fuel-level");
  var fuelBar = document.getElementById("fuel-bar");
  var stepsList = document.getElementById("steps");
  var form = document.getElementById("plan-form");
  var planButton = document.getElementById("plan-button");
  var loading = document.getElementById("loading");
  var DEFAULT_FUEL = 50;
  var DEFAULT_CORRIDOR = 10;
  form.start.value = params.get("start") || "";
  form.finish.value = params.get("finish") || "";

  // Trip options mirror the API's optional parameters; defaults stay out of the URL.
  var fuelInput = form.start_fuel_gallons;
  var fuelOut = document.getElementById("start-fuel-out");
  var corridorInput = form.corridor_miles;
  if (params.has("start_fuel_gallons")) { fuelInput.value = params.get("start_fuel_gallons"); }
  if (params.has("corridor_miles")) {
    var corridor = params.get("corridor_miles");
    if (!Array.prototype.some.call(corridorInput.options, function (o) { return o.value === corridor; })) {
      var custom = document.createElement("option");
      custom.value = corridor;
      custom.textContent = corridor + " mi";
      corridorInput.appendChild(custom);
    }
    corridorInput.value = corridor;
  }
  function showFuelOption() {
    var value = Number(fuelInput.value);
    fuelOut.textContent = value >= DEFAULT_FUEL ? "full (50 gal)" : value === 0 ? "empty" : value + " gal";
  }
  fuelInput.addEventListener("input", showFuelOption);
  showFuelOption();

  document.getElementById("swap").addEventListener("click", function () {
    var start = form.start.value;
    form.start.value = form.finish.value;
    form.finish.value = start;
    form.start.focus();
  });

  function resetForm() {
    fuelInput.disabled = false;
    corridorInput.disabled = false;
    planButton.disabled = false;
    planButton.textContent = "Plan route";
  }
  form.addEventListener("submit", function () {
    fuelInput.disabled = Number(fuelInput.value) === DEFAULT_FUEL;
    corridorInput.disabled = Number(corridorInput.value) === DEFAULT_CORRIDOR;
    planButton.disabled = true;
    planButton.textContent = "Planning…";
  });
  // Coming back with the browser's Back button restores the page as it was left.
  window.addEventListener("pageshow", resetForm);

  var ERROR_HINTS = {
    LOCATION_NOT_FOUND: "Check the spelling, pick a town from the suggestions, or enter coordinates as lat,lng.",
    LOCATION_OUTSIDE_USA: "Both ends of the trip must be in the USA. After a city, use a US state code (e.g. Austin, TX).",
    SAME_START_AND_FINISH: "Start and finish are the same place. Pick two different locations.",
    ROUTE_NOT_FOUND: "No drivable truck route connects these points. Try nearby towns.",
    NO_FUEL_STATION_IN_RANGE: "Part of this route has no station within reach. Try a larger max distance off route or more fuel at the start.",
    ROUTING_PROVIDER_ERROR: "The routing service did not accept the request. Try again shortly.",
    ROUTING_PROVIDER_TIMEOUT: "The routing service took too long to answer. Try again.",
    ROUTING_PROVIDER_UNAVAILABLE: "The routing service is unavailable right now. Try again in a minute.",
    SERVICE_UNAVAILABLE: "The planner is temporarily unavailable. Try again in a minute.",
    RATE_LIMIT_EXCEEDED: "Too many requests in a short time. Wait a minute and try again."
  };
  var FIELD_LABELS = { start: "From", finish: "To", start_fuel_gallons: "Fuel at start", corridor_miles: "Max distance off route" };

  function showError(body) {
    var card = document.getElementById("error");
    var details = document.getElementById("error-details");
    document.getElementById("error-message").textContent = body.message || "The route plan could not be loaded.";
    details.textContent = "";
    (body.errors || []).forEach(function (error) {
      var input = form.elements[error.field];
      if (input) { input.setAttribute("aria-invalid", "true"); }
      if (error.message === body.message) { return; }
      var item = document.createElement("li");
      item.textContent = (FIELD_LABELS[error.field] ? FIELD_LABELS[error.field] + ": " : "") + error.message;
      details.appendChild(item);
    });
    details.hidden = !details.childElementCount;
    var hint = document.getElementById("error-hint");
    hint.textContent = ERROR_HINTS[body.code] || "";
    hint.hidden = !hint.textContent;
    card.hidden = false;
    status.textContent = "No route planned.";
  }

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

  var map = L.map("map", { zoomSnap: 0.25 }).setView(USA_CENTER, 4);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 18,
    attribution: "&copy; OpenStreetMap contributors"
  }).addTo(map);

  if (!params.get("start") || !params.get("finish")) {
    status.textContent = "Enter a start and a finish in the USA (place name or lat,lng).";
    return;
  }

  function text(tag, value, className) {
    var element = document.createElement(tag);
    element.textContent = value;
    if (className) { element.className = className; }
    return element;
  }
  function gal(value) { return Math.max(0, value).toFixed(2) + " gal"; }
  function km(mileValue) { return (mileValue * 1.609344).toLocaleString("en-US", { maximumFractionDigits: 1 }); }
  function money(value) { return "$" + value.toFixed(2); }
  function miles(value) { return value.toLocaleString("en-US", { maximumFractionDigits: 1 }); }
  function hours(value) {
    var minutes = Math.round(value * 60);
    return Math.floor(minutes / 60) + " h " + (minutes % 60) + " m";
  }
  function pin(className, label, size) {
    return L.divIcon({ className: "pin " + className, html: label, iconSize: [size, size] });
  }
  // Opens turn-by-turn directions to a point in Google Maps (app on phones, web elsewhere).
  function navigateLink(latlng, label) {
    var link = document.createElement("a");
    link.className = "nav-link";
    link.href = "https://www.google.com/maps/dir/?api=1&destination=" + latlng[0] + "," + latlng[1];
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = "Navigate ↗";
    link.setAttribute("aria-label", "Navigate to " + label + " in Google Maps (opens in a new tab)");
    return link;
  }
  function haversine(a, b) {
    var rad = Math.PI / 180;
    var dLat = (b[0] - a[0]) * rad, dLng = (b[1] - a[1]) * rad;
    var h = Math.pow(Math.sin(dLat / 2), 2) +
      Math.cos(a[0] * rad) * Math.cos(b[0] * rad) * Math.pow(Math.sin(dLng / 2), 2);
    return 2 * 3958.7613 * Math.asin(Math.min(1, Math.sqrt(h)));
  }

  form.addEventListener("input", function (event) { event.target.removeAttribute("aria-invalid"); });

  function setLoading(on) {
    loading.hidden = !on;
    planButton.disabled = on;
    planButton.textContent = on ? "Planning…" : "Plan route";
  }

  status.textContent = "Planning route…";
  setLoading(true);
  // The map shows the other stations too, which the API sends only when asked.
  var apiParams = new URLSearchParams(params);
  apiParams.set("include", "stations");
  fetch("/api/v1/route-plans/?" + apiParams.toString(), { headers: { Accept: "application/json" } })
    .then(function (response) { return response.json(); })
    .then(function (body) {
      setLoading(false);
      if (!body.success) {
        showError(body);
        return;
      }
      draw(body.data);
    })
    .catch(function () {
      setLoading(false);
      showError({ message: "The route plan could not be loaded. Check your connection and try again." });
    });

  function summarize(data) {
    document.getElementById("route-title").textContent = data.start.label + " → " + data.finish.label;
    var kpis = document.getElementById("kpis");
    [
      ["Distance", miles(data.route.distance_miles) + " mi", false],
      ["Est. drive time", hours(data.route.duration_hours), false],
      ["Fuel stops", String(data.summary.stops), false],
      ["Total fuel cost", money(data.summary.total_fuel_cost), true]
    ].forEach(function (kpi) {
      var cell = document.createElement("div");
      if (kpi[2]) { cell.className = "highlight"; }
      cell.appendChild(text("dt", kpi[0]));
      cell.appendChild(text("dd", kpi[1]));
      kpis.appendChild(cell);
    });
    document.getElementById("route-meta").textContent =
      data.summary.total_gallons + " gal purchased · avg $" + data.summary.average_price_per_gallon +
      "/gal · " + data.summary.stations_considered + " stations considered · " +
      data.vehicle.range_miles + " mi range at " + data.vehicle.mpg + " MPG";
    document.getElementById("summary").hidden = false;
  }

  function draw(data) {
    summarize(data);
    document.getElementById("gauge").hidden = false;
    var line = data.map.geojson.features.filter(function (f) { return f.properties.role === "route"; })[0];
    var path = line.geometry.coordinates.map(function (c) { return [c[1], c[0]]; });
    // Cumulative length along the drawn line, so a route mile maps to a point on it.
    var along = [0];
    for (var i = 1; i < path.length; i++) { along.push(along[i - 1] + haversine(path[i - 1], path[i])); }
    var total = data.route.distance_miles;
    var scale = along[along.length - 1] / total;
    var bounds = L.latLngBounds(path);

    function pointAt(mile) {
      var target = Math.min(mile * scale, along[along.length - 1]);
      var low = 0, high = along.length - 1;
      while (high - low > 1) {
        var mid = (low + high) >> 1;
        if (along[mid] <= target) { low = mid; } else { high = mid; }
      }
      var t = (target - along[low]) / (along[high] - along[low] || 1);
      return {
        index: low,
        point: [path[low][0] + (path[high][0] - path[low][0]) * t, path[low][1] + (path[high][1] - path[low][1]) * t]
      };
    }

    L.polyline(path, { color: "#94a3b8", weight: 4, opacity: 0.8 }).addTo(map);
    var driven = L.polyline([], { color: "#1d4ed8", weight: 5 }).addTo(map);
    map.invalidateSize();
    map.fitBounds(bounds, { padding: [40, 40] });

    // One entry per step of the journey: start, each fuel stop, finish.
    var steps = [];
    function addStep(spec) {
      var marker = L.marker(spec.latlng, {
        icon: pin("pin-" + spec.kind, spec.badge, spec.kind === "stop" ? 24 : 28),
        keyboard: false,
        zIndexOffset: spec.kind === "stop" ? 500 : 1000
      }).addTo(map);
      var item = document.createElement("li");
      item.className = "step step-" + spec.kind;
      var dot = text("span", spec.badge, "dot");
      dot.setAttribute("aria-hidden", "true");
      var button = document.createElement("button");
      button.type = "button";
      button.appendChild(text("span", spec.label, "kind"));
      button.appendChild(text("span", spec.name, "name"));
      button.appendChild(text("span", spec.detail, "detail"));
      var leg = text("span", "", "leg");
      button.appendChild(leg);
      if (spec.amount) { button.appendChild(text("span", spec.amount, "amount")); }
      item.appendChild(dot);
      item.appendChild(button);
      if (spec.kind !== "start") { item.appendChild(navigateLink(spec.latlng, spec.name)); }
      stepsList.appendChild(item);
      var step = {
        kind: spec.kind, mile: spec.mile, cost: spec.cost || 0, marker: marker, item: item, latlng: spec.latlng,
        arrival: spec.arrival, leaves: spec.leaves, leg: leg,
        label: spec.label, name: spec.name, place: spec.place, price: spec.price, gallons: spec.gallons
      };
      button.addEventListener("click", function () { focusStep(step); });
      marker.on("click", function () { focusStep(step); });
      steps.push(step);
    }

    addStep({
      kind: "start", badge: "A", label: "Start · mile 0", mile: 0,
      latlng: [data.start.lat, data.start.lng], name: data.start.label,
      detail: data.vehicle.start_fuel_gallons + " gal in the tank",
      arrival: data.vehicle.start_fuel_gallons, leaves: data.vehicle.start_fuel_gallons
    });
    data.fuel_stops.forEach(function (stop) {
      var s = stop.station;
      var purchase = stop.gallons + " gal × $" + stop.price_per_gallon;
      addStep({
        kind: "stop", badge: String(stop.sequence), mile: stop.mile_marker, cost: stop.cost,
        arrival: stop.fuel_on_arrival_gallons, leaves: stop.fuel_on_arrival_gallons + stop.gallons,
        label: "Fuel stop " + stop.sequence + " · mile " + miles(stop.mile_marker),
        latlng: [s.lat, s.lng], name: s.name, amount: money(stop.cost),
        place: s.city + ", " + s.state, price: stop.price_per_gallon, gallons: stop.gallons,
        detail: s.city + ", " + s.state + " · buys " + purchase
      });
    });
    addStep({
      kind: "finish", badge: "B", label: "Destination · mile " + miles(total), mile: total,
      latlng: [data.finish.lat, data.finish.lng], name: data.finish.label,
      detail: "Total fuel cost", amount: money(data.summary.total_fuel_cost)
    });

    // Fuel check per leg: what the tank holds on leaving, and what the next leg needs.
    var mpg = data.vehicle.mpg;
    var tank = data.vehicle.tank_gallons;
    steps.forEach(function (step, index) {
      var nextStep = steps[index + 1];
      if (!nextStep) {
        var previous = steps[index - 1];
        step.arrival = previous.leaves - (step.mile - previous.mile) / mpg;
        step.leaves = step.arrival;
        step.leg.textContent = "Tank on arrival " + gal(step.arrival);
        return;
      }
      var legMiles = nextStep.mile - step.mile;
      var needs = legMiles / mpg;
      var tankLine = step.kind === "stop" ? "Tank " + gal(step.arrival) + " → " + gal(step.leaves) : "Tank " + gal(step.leaves);
      step.leg.textContent = tankLine + " · next " + miles(legMiles) + " mi needs " + gal(needs);
      step.leg.classList.toggle("ok", step.leaves + 0.005 >= needs);
    });

    // Popups and leg labels need the next step, so they are built once every step exists.
    // Labels show miles only (km is in the popup) and are kept compact so they don't hide the map.
    var legLabels = [];
    var labelsLayer = L.layerGroup().addTo(map);
    steps.forEach(function (step, index) {
      var next = steps[index + 1];
      step.marker.bindPopup(popupFor(step, next), { maxWidth: 270, minWidth: 210, autoPanPadding: [24, 24] });
      if (next) {
        var legMiles = next.mile - step.mile;
        legLabels.push(
          L.tooltip({ permanent: true, direction: "center", className: "leg-label", interactive: false })
            .setLatLng(pointAt((step.mile + next.mile) / 2).point)
            .setContent(miles(Math.round(legMiles)) + " mi")
            .addTo(labelsLayer)
        );
      }
    });

    // Every other station the planner weighed, coloured by price, so the choice is visible.
    var stationsLayer = L.layerGroup();
    var others = data.map.geojson.features.filter(function (f) { return f.properties.role === "station"; });
    var prices = others.map(function (f) { return f.properties.price_per_gallon; })
      .concat(data.fuel_stops.map(function (stop) { return stop.price_per_gallon; }));
    var low = Math.min.apply(null, prices), high = Math.max.apply(null, prices);
    function priceColour(price) {
      var t = high > low ? (price - low) / (high - low) : 0;
      return "hsl(" + Math.round(130 - 130 * t) + ", 70%, 42%)";
    }
    var dots = L.canvas({ padding: 0.5 });
    others.forEach(function (feature) {
      var p = feature.properties;
      var tip = document.createElement("div");
      tip.appendChild(text("div", p.name, "pop-name"));
      tip.appendChild(text("div", p.city + ", " + p.state + " · $" + p.price_per_gallon.toFixed(3) +
        "/gal · mile " + miles(p.mile_marker), "pop-sub"));
      L.circleMarker([feature.geometry.coordinates[1], feature.geometry.coordinates[0]], {
        renderer: dots, radius: 4, weight: 1, color: "#ffffff", fillColor: priceColour(p.price_per_gallon), fillOpacity: 0.9
      })
        .bindTooltip(tip, { direction: "top", className: "station-tip" })
        .addTo(stationsLayer);
    });
    if (others.length) {
      stationsLayer.addTo(map);
      var legend = L.control({ position: "bottomleft" });
      legend.onAdd = function () {
        var box = L.DomUtil.create("div", "legend");
        box.appendChild(text("div", "Other stations on the way", "legend-title"));
        var scale = L.DomUtil.create("div", "legend-scale", box);
        scale.appendChild(text("span", "$" + low.toFixed(2)));
        L.DomUtil.create("span", "legend-bar", scale);
        scale.appendChild(text("span", "$" + high.toFixed(2)));
        box.appendChild(text("div", "Numbered pins are the chosen stops", "legend-note"));
        return box;
      };
      legend.addTo(map);
      map.on("overlayremove", function (event) { if (event.layer === stationsLayer) { legend.remove(); } });
      map.on("overlayadd", function (event) { if (event.layer === stationsLayer) { legend.addTo(map); } });
    }
    var overlays = { "Distance labels": labelsLayer };
    if (others.length) { overlays["Other stations (" + others.length + ")"] = stationsLayer; }
    L.control.layers(null, overlays, { position: "topright", collapsed: window.innerWidth < 900 }).addTo(map);
    map.on("overlayadd", function (event) { if (event.layer === labelsLayer) { declutterLegLabels(); } });

    // Hide any leg label that would cover a marker or another label; zooming in reveals them.
    function declutterLegLabels() {
      if (!map.hasLayer(labelsLayer)) { return; }
      var taken = steps.map(function (step) {
        var el = step.marker.getElement();
        return el ? el.getBoundingClientRect() : null;
      }).filter(Boolean);
      function overlaps(a, b) {
        var gap = 4;
        return a.left < b.right + gap && b.left < a.right + gap && a.top < b.bottom + gap && b.top < a.bottom + gap;
      }
      legLabels.forEach(function (label) {
        var el = label.getElement();
        if (!el) { return; }
        el.style.visibility = "";
        var rect = el.getBoundingClientRect();
        var clash = taken.some(function (other) { return overlaps(rect, other); });
        el.style.visibility = clash ? "hidden" : "";
        if (!clash) { taken.push(rect); }
      });
    }
    map.on("zoomend moveend", declutterLegLabels);
    declutterLegLabels();

    function popupFor(step, next) {
      var box = document.createElement("div");
      box.className = "pop";
      box.appendChild(text("div", step.label, "pop-kind"));
      box.appendChild(text("div", step.name, "pop-name"));
      if (step.place) { box.appendChild(text("div", step.place + " · $" + step.price + "/gal", "pop-sub")); }
      var rows = document.createElement("dl");
      rows.className = "pop-rows";
      function row(label, value) {
        rows.appendChild(text("dt", label));
        rows.appendChild(text("dd", value));
      }
      if (step.kind === "stop") {
        row("Buys", step.gallons + " gal = " + money(step.cost));
        row("Tank", gal(step.arrival) + " → " + gal(step.leaves));
      } else if (step.kind === "start") {
        row("Tank", gal(step.leaves));
      } else {
        row("Tank on arrival", gal(step.arrival));
        row("Total fuel cost", money(data.summary.total_fuel_cost));
      }
      box.appendChild(rows);
      if (step.kind !== "start") { box.appendChild(navigateLink(step.latlng, step.name)); }
      if (next) {
        var legMiles = next.mile - step.mile;
        // The look-ahead is folded away so the popup stays small; one click opens it.
        var ahead = document.createElement("details");
        ahead.className = "pop-next";
        ahead.appendChild(text("summary", (next.kind === "finish" ? "Destination" : "Next stop") +
          " in " + miles(Math.round(legMiles)) + " mi"));
        ahead.addEventListener("toggle", function () { step.marker.getPopup().update(); });
        ahead.appendChild(text("div", next.name, "pop-name"));
        var facts = [];
        if (next.place) { facts.push(next.place); }
        if (next.price) {
          var change = step.price ? " (" + (next.price < step.price ? "−" : "+") + "$" +
            Math.abs(next.price - step.price).toFixed(3) + ")" : "";
          facts.push("$" + next.price + "/gal" + change);
        }
        ahead.appendChild(text("div", facts.join(" · "), "pop-sub"));
        var leg = document.createElement("dl");
        leg.className = "pop-rows";
        leg.appendChild(text("dt", "Distance"));
        leg.appendChild(text("dd", miles(legMiles) + " mi · " + km(legMiles) + " km"));
        leg.appendChild(text("dt", "Fuel needed"));
        leg.appendChild(text("dd", gal(legMiles / mpg)));
        ahead.appendChild(leg);
        box.appendChild(ahead);
      }
      return box;
    }

    function fuelAt(mile, reached) {
      var from = steps[reached];
      return Math.max(0, from.leaves - (mile - from.mile) / mpg);
    }
    function showFuel(gallons) {
      fuelLevel.textContent = gallons.toFixed(1) + " / " + tank + " gal · " + miles(gallons * mpg) + " mi range";
      fuelBar.style.width = (gallons / tank * 100).toFixed(2) + "%";
      fuelBar.parentNode.classList.toggle("low", gallons < tank * 0.15);
    }

    var finalStatus = "Route complete · " + miles(total) + " mi · " + money(data.summary.total_fuel_cost) + " fuel";
    var vehicle = L.marker(path[0], {
      icon: L.divIcon({ className: "vehicle", iconSize: [18, 18] }),
      keyboard: false, interactive: false, zIndexOffset: 2000
    });
    var frame = null;

    function mark(upTo, active) {
      steps.forEach(function (step, index) {
        step.item.classList.toggle("is-done", index <= upTo);
        step.item.classList.toggle("is-active", step === active);
        var icon = step.marker.getElement();
        if (step.kind === "stop" && icon) { icon.classList.toggle("is-reached", index <= upTo); }
      });
      if (active) { active.item.scrollIntoView({ block: "nearest", behavior: reduceMotion ? "auto" : "smooth" }); }
    }

    function driveTo(mile, reached) {
      showFuel(fuelAt(mile, reached));
      var at = pointAt(mile);
      driven.setLatLngs(path.slice(0, at.index + 1).concat([at.point]));
      vehicle.setLatLng(at.point);
      progress.style.width = (mile / total * 100).toFixed(2) + "%";
    }

    function complete() {
      if (frame !== null) { cancelAnimationFrame(frame); frame = null; }
      driveTo(total, steps.length - 1);
      driven.setLatLngs(path);
      vehicle.remove();
      mark(steps.length - 1, null);
      status.textContent = finalStatus;
      replay.hidden = false;
    }

    function focusStep(step) {
      complete();
      mark(steps.length - 1, step);
      document.getElementById("map").scrollIntoView({ block: "nearest", behavior: reduceMotion ? "auto" : "smooth" });
      map.flyTo(step.marker.getLatLng(), Math.max(map.getZoom(), 9), { duration: reduceMotion ? 0 : 0.8 });
      step.marker.openPopup();
    }

    function play() {
      if (frame !== null) { cancelAnimationFrame(frame); }
      map.closePopup();
      map.fitBounds(bounds, { padding: [40, 40], animate: !reduceMotion });
      vehicle.setLatLng(path[0]).addTo(map);
      replay.hidden = true;
      var mile = 0, last = null, pauseUntil = 0, next = 1, spent = 0;
      mark(0, steps[0]);
      function tick(now) {
        if (last === null) { last = now; }
        var elapsed = now - last;
        last = now;
        if (now >= pauseUntil) {
          mile = Math.min(total, mile + elapsed / DRIVE_MS * total);
          var step = steps[next];
          if (step && mile >= step.mile) {
            mile = step.mile;
            spent += step.cost;
            mark(next, step);
            if (step.kind === "stop") { step.marker.openPopup(); pauseUntil = now + PAUSE_MS; }
            next += 1;
          }
          // While paused at a stop the gauge shows the tank on arrival; it refills when the pause ends.
          driveTo(mile, now < pauseUntil ? next - 2 : next - 1);
          status.textContent = "Mile " + miles(mile) + " of " + miles(total) + " · " + money(spent) + " fuel";
        }
        if (mile >= total) {
          frame = null;
          complete();
          return;
        }
        frame = requestAnimationFrame(tick);
      }
      frame = requestAnimationFrame(tick);
    }

    replay.addEventListener("click", play);
    var printButton = document.getElementById("print");
    printButton.hidden = false;
    printButton.addEventListener("click", function () { complete(); window.print(); });
    if (reduceMotion) { complete(); } else { play(); }
  }
})();
