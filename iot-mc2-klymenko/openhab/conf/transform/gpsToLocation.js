(function (input) {
  var data = JSON.parse(input);
  var lat = Number(data.latitude);
  var lon = Number(data.longitude);
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) {
    throw new Error("GPS message must contain numeric latitude and longitude");
  }
  return lat + "," + lon;
})(input);
