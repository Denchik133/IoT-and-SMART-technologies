(function (input) {
  var data = JSON.parse(input);
  var eventName = data.event_type === "arrived" ? "прибув" : "відправився";
  return eventName + " - " + (data.stop_name || data.stop_id || "зупинка");
})(input)
