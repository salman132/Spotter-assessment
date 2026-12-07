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

  var DRIVE_MS = 6000;
  var PAUSE_MS = 900;
  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var replay = document.getElementById("replay");
  var stepsList = document.getElementById("steps");

  function money(value) { return "$" + value.toFixed(2); }
  function miles(value) { return value.toLocaleString("en-US", { maximumFractionDigits: 1 }); }

  function pin(className, label, size) {
    return L.divIcon({ className: "pin " + className, html: label, iconSize: [size, size] });
  }

  function haversine(a, b) {
    var rad = Math.PI / 180;
    var dLat = (b[0] - a[0]) * rad, dLng = (b[1] - a[1]) * rad;
    var h = Math.pow(Math.sin(dLat / 2), 2) +
      Math.cos(a[0] * rad) * Math.cos(b[0] * rad) * Math.pow(Math.sin(dLng / 2), 2);
    return 2 * 3958.7613 * Math.asin(Math.min(1, Math.sqrt(h)));
  }

  status.textContent = "Planning route…";
  fetch("/api/v1/route-plans/?" + params.toString(), { headers: { Accept: "application/json" } })
    .then(function (response) { return response.json(); })
    .then(function (body) {
      if (!body.success) {
        status.textContent = body.message + " (" + body.code + ")";
        return;
      }
      draw(body.data);
    })
    .catch(function () { status.textContent = "The route plan could not be loaded."; });

  function draw(data) {
    var line = data.map.geojson.features.filter(function (f) { return f.properties.role === "route"; })[0];
    var path = line.geometry.coordinates.map(function (c) { return [c[1], c[0]]; });
    // Cumulative length along the drawn line, so a route mile maps to a point on it.
    var along = [0];
    for (var i = 1; i < path.length; i++) { along.push(along[i - 1] + haversine(path[i - 1], path[i])); }
    var total = data.route.distance_miles;
    var scale = along[along.length - 1] / total;

    function pointAt(mile) {
      var target = Math.min(mile * scale, along[along.length - 1]);
      var low = 0, high = along.length - 1;
      while (high - low > 1) {
        var mid = (low + high) >> 1;
        if (along[mid] <= target) { low = mid; } else { high = mid; }
      }
      var span = along[high] - along[low] || 1;
      var t = (target - along[low]) / span;
      var point = [path[low][0] + (path[high][0] - path[low][0]) * t,
        path[low][1] + (path[high][1] - path[low][1]) * t];
      return { index: low, point: point };
    }

    L.polyline(path, { color: "#93c5fd", weight: 4, opacity: 0.7 }).addTo(map);
    var driven = L.polyline([], { color: "#2563eb", weight: 5 }).addTo(map);
    map.fitBounds(L.latLngBounds(path), { padding: [30, 30] });

    // One entry per step of the journey: start, each fuel stop, finish.
    var steps = [];
    function popupFor(title, detail) {
      var popup = document.createElement("div");
      popup.appendChild(text("strong", title));
      popup.appendChild(text("div", detail));
      return popup;
    }
    function addStep(kind, mile, latlng, icon, badge, title, detail, popupDetail) {
      var marker = L.marker(latlng, { icon: icon, keyboard: false, zIndexOffset: kind === "stop" ? 500 : 1000 })
        .bindPopup(popupFor(title, popupDetail)).addTo(map);
      var item = document.createElement("li");
      item.className = "step step-" + kind;
      var dot = text("span", badge);
      dot.className = "dot";
      dot.setAttribute("aria-hidden", "true");
      var button = document.createElement("button");
      button.type = "button";
      button.appendChild(text("strong", title));
      button.appendChild(text("small", detail));
      item.appendChild(dot);
      item.appendChild(button);
      stepsList.appendChild(item);
      var step = { kind: kind, mile: mile, marker: marker, item: item, cost: 0 };
      button.addEventListener("click", function () { focusStep(step); });
      marker.on("click", function () { focusStep(step); });
      steps.push(step);
      return step;
    }

    addStep("start", 0, [data.start.lat, data.start.lng], pin("pin-start", "A", 28), "A",
      data.start.label, "Mile 0 · starts with " + data.vehicle.start_fuel_gallons + " gal",
      "Start · " + data.vehicle.start_fuel_gallons + " gal in the tank");
    data.fuel_stops.forEach(function (stop) {
      var s = stop.station;
      var detail = stop.gallons + " gal × $" + stop.price_per_gallon + " = " + money(stop.cost);
      addStep("stop", stop.mile_marker, [s.lat, s.lng], pin("pin-stop", String(stop.sequence), 26),
        String(stop.sequence), "#" + stop.sequence + " " + s.name + " — " + s.city + ", " + s.state,
        "Mile " + miles(stop.mile_marker) + " · " + detail, detail).cost = stop.cost;
    });
    addStep("finish", total, [data.finish.lat, data.finish.lng], pin("pin-finish", "B", 28), "B",
      data.finish.label, "Mile " + miles(total) + " · total fuel cost " + money(data.summary.total_fuel_cost),
      "Finish · " + miles(total) + " miles");

    var finalStatus = miles(total) + " miles · " + data.summary.stops + " fuel stops · total fuel cost " +
      money(data.summary.total_fuel_cost);
    var truck = L.marker(path[0], {
      icon: L.divIcon({ className: "truck", html: "🚚", iconSize: [28, 28] }),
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
    }

    function driveTo(mile) {
      var at = pointAt(mile);
      driven.setLatLngs(path.slice(0, at.index + 1).concat([at.point]));
      truck.setLatLng(at.point);
    }

    function complete() {
      if (frame !== null) { cancelAnimationFrame(frame); frame = null; }
      driven.setLatLngs(path);
      truck.remove();
      mark(steps.length - 1, null);
      status.textContent = finalStatus;
      replay.hidden = false;
    }

    function focusStep(step) {
      complete();
      mark(steps.length - 1, step);
      document.getElementById("map").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "nearest" });
      map.flyTo(step.marker.getLatLng(), Math.max(map.getZoom(), 9), { duration: reduceMotion ? 0 : 0.8 });
      step.marker.openPopup();
    }

    function play() {
      if (frame !== null) { cancelAnimationFrame(frame); }
      map.closePopup();
      map.fitBounds(L.latLngBounds(path), { padding: [30, 30], animate: !reduceMotion });
      truck.setLatLng(path[0]).addTo(map);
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
          driveTo(mile);
          status.textContent = "Mile " + miles(mile) + " of " + miles(total) + " · " + money(spent) + " spent on fuel";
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
    if (reduceMotion) { complete(); } else { play(); }
  }
})();
