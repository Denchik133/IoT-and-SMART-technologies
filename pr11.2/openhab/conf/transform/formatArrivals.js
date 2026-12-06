(function (input) {
  var data = JSON.parse(input);
  var arrivals = Array.isArray(data.arrivals) ? data.arrivals : [];
  if (arrivals.length === 0) return "Немає автобусів у прогнозі";
  return arrivals.slice(0, 3).map(function (arrival) {
    var id = String(arrival.vehicle_id || "bus").replace("bus-114-", "114-");
    var seconds = Math.max(0, Number(arrival.eta_seconds) || 0);
    var eta = arrival.state === "at_stop" ? "на зупинці" : Math.max(1, Math.round(seconds / 60)) + " хв";
    return id + ": " + eta;
  }).join(" | ");
})(input)
