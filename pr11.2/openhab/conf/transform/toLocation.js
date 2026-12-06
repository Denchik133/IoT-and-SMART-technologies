(function (input) {
  var data = JSON.parse(input);
  var lat = Number(data.lat);
  var lon = Number(data.lon);
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return null;
  return lat + "," + lon;
})(input)
