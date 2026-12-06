(function (input) {
  var data = JSON.parse(input);
  return data.doors_open === true ? "OPEN" : "CLOSED";
})(input)
