const { rules, triggers, items, time } = require('openhab');

const VIBRATION_RANGE = { min: 0, max: 50 };
const TEMPERATURE_RANGE = { min: -20, max: 150 };
const ZONE = { latitude: 50.4501, longitude: 30.5234, radiusMeters: 80 };

function stateText(name) {
  return items.getItem(name).state.toString();
}

function rejectQuality(message) {
  items.getItem('Machine_LastRejectedSample').postUpdate(message);
}

function validateAndForward(inputName, acceptedName, limits, unit) {
  const raw = Number(stateText(inputName));
  if (!Number.isFinite(raw)) {
    rejectQuality('Пропущене або нечислове значення ' + unit);
    return;
  }
  if (raw < limits.min || raw > limits.max) {
    rejectQuality(
      'Відхилено ' + raw + ' ' + unit + ': допустимий діапазон ' +
      limits.min + '..' + limits.max
    );
    return;
  }
  items.getItem(acceptedName).postUpdate(raw.toString());
}

function numericResult(persisted) {
  if (persisted === null || persisted === undefined) return null;
  if (persisted.numericState === null) return null;
  const candidate = persisted.numericState !== undefined
    ? persisted.numericState
    : persisted.state;
  const value = Number(candidate);
  return Number.isFinite(value) ? value : null;
}

function persistAggregate(sourceName, prefix, unit) {
  const source = items.getItem(sourceName);
  const since = time.toZDT().minusHours(1);
  const minimum = numericResult(source.persistence.minimumSince(since, 'rrd4j'));
  const maximum = numericResult(source.persistence.maximumSince(since, 'rrd4j'));
  const average = numericResult(source.persistence.averageSince(since, undefined, 'rrd4j'));

  const values = [
    [prefix + '_Min1h', minimum],
    [prefix + '_Avg1h', average],
    [prefix + '_Max1h', maximum]
  ];
  values.forEach(function (entry) {
    if (entry[1] === null) {
      items.getItem(entry[0]).postUpdate('UNDEF');
    } else {
      items.getItem(entry[0]).postUpdate(entry[1].toFixed(2));
    }
  });
}

function updateHourlyAggregates() {
  persistAggregate('Machine_Vibration', 'Machine_Vibration', 'мм/с');
  persistAggregate('Machine_BearingTemperature', 'Machine_Temperature', '°C');
}

function appendGeofenceEvent(message) {
  const item = items.getItem('Geofence_LastEvent');
  const timestamp = new Date().toLocaleTimeString('uk-UA');
  item.postUpdate(timestamp + ' - ' + message);
}

function geofenceDistanceMeters(latitude, longitude) {
  const toRadians = function (value) { return value * Math.PI / 180; };
  const earthRadius = 6371000;
  const lat1 = toRadians(latitude);
  const lat2 = toRadians(ZONE.latitude);
  const dLat = toRadians(ZONE.latitude - latitude);
  const dLon = toRadians(ZONE.longitude - longitude);
  const a = Math.sin(dLat / 2) ** 2 +
    Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLon / 2) ** 2;
  return earthRadius * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

function updateGeofence() {
  const state = stateText('Forklift_Position').split(',');
  const latitude = Number(state[0]);
  const longitude = Number(state[1]);
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return;

  const distance = geofenceDistanceMeters(latitude, longitude);
  const isInside = distance <= ZONE.radiusMeters;
  const zoneItem = items.getItem('Geofence_InZone');
  const previous = zoneItem.state.toString() === 'ON';
  if (isInside === previous) return;

  zoneItem.postUpdate(isInside ? 'ON' : 'OFF');
  if (isInside) {
    items.getItem('Machine_Ready').sendCommand('ON');
    items.getItem('Machine_ReadyReason').postUpdate('Навантажувач прибув у зону дільниці');
    appendGeofenceEvent('Вхід у геозону, відстань ' + Math.round(distance) + ' м. Верстат переведено в готовність');
  } else {
    items.getItem('Machine_Ready').sendCommand('OFF');
    items.getItem('Machine_ReadyReason').postUpdate('Навантажувач залишив зону дільниці');
    appendGeofenceEvent('Вихід із геозони, відстань ' + Math.round(distance) + ' м. Готовність знята');
  }
}

rules.JSRule({
  name: 'MC2 - validate vibration sample',
  description: 'Rejects nonnumeric or out-of-range vibration before persistence.',
  triggers: [triggers.ItemStateUpdateTrigger('Machine_Vibration_Raw')],
  execute: function () {
    validateAndForward(
      'Machine_Vibration_Raw',
      'Machine_Vibration',
      VIBRATION_RANGE,
      'мм/с'
    );
  }
});

rules.JSRule({
  name: 'MC2 - validate bearing temperature sample',
  description: 'Rejects nonnumeric or out-of-range temperature before persistence.',
  triggers: [triggers.ItemStateUpdateTrigger('Machine_BearingTemperature_Raw')],
  execute: function () {
    validateAndForward(
      'Machine_BearingTemperature_Raw',
      'Machine_BearingTemperature',
      TEMPERATURE_RANGE,
      '°C'
    );
  }
});

rules.JSRule({
  name: 'MC2 - calculate last-hour aggregates',
  description: 'Updates minimum, maximum and time-weighted mean from rrd4j history.',
  triggers: [
    triggers.GenericCronTrigger('0 * * * * ?'),
    triggers.SystemStartlevelTrigger(100)
  ],
  execute: function () {
    updateHourlyAggregates();
  }
});

rules.JSRule({
  name: 'MC2 - forklift geofence and machine readiness',
  description: 'Entering the workcell readies the machine; leaving clears readiness.',
  triggers: [triggers.ItemStateUpdateTrigger('Forklift_Position')],
  execute: function () {
    updateGeofence();
  }
});
