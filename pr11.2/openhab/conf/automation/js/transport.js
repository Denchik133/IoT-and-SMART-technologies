const { rules, triggers, items } = require('openhab');

console.info('Loaded Route 114 dispatcher automation script');

const BUS_IDS = ['114_01', '114_02', '114_03'];
const DEFAULT_HEADWAY_LIMIT_SECONDS = 900;
const TELEMETRY_TIMEOUT_MS = 60000;

function stateOf(name) {
  return items.getItem(name).state.toString();
}

function numberOf(name) {
  const value = Number(stateOf(name));
  return Number.isFinite(value) ? value : null;
}

function appendJournal(message) {
  const journal = items.getItem('Route114_AlertJournal');
  const current = journal.state.toString();
  const entries = current === 'NULL' || current === 'UNDEF' || current.length === 0
    ? [] : current.split('  |  ');
  entries.unshift(new Date().toLocaleTimeString('uk-UA', { hour: '2-digit', minute: '2-digit', second: '2-digit' }) + ' ' + message);
  journal.postUpdate(entries.slice(0, 8).join('  |  '));
}

function fleetSnapshot() {
  return BUS_IDS.map(function (id) {
    const status = stateOf('Bus' + id + '_Status');
    const progress = numberOf('Bus' + id + '_ProgressM');
    const direction = numberOf('Bus' + id + '_Direction');
    const speed = numberOf('Bus' + id + '_SpeedMps');
    const lastSeenText = stateOf('Bus' + id + '_LastSeen');
    const lastSeen = Date.parse(lastSeenText);
    return {
      id: id,
      status: status,
      progress: progress,
      direction: direction,
      speed: speed,
      lastSeen: lastSeen
    };
  });
}

function updateHeadway() {
  const now = Date.now();
  const buses = fleetSnapshot().filter(function (bus) {
    return bus.status === 'online' && bus.progress !== null && bus.direction !== null &&
      Number.isFinite(bus.lastSeen) && now - bus.lastSeen <= TELEMETRY_TIMEOUT_MS;
  });
  const speeds = buses.map(function (bus) { return Math.max(0, bus.speed || 0); });
  const meanSpeed = speeds.length ? speeds.reduce(function (a, b) { return a + b; }, 0) / speeds.length : 0;
  items.getItem('Route114_MeanSpeedMps').postUpdate(meanSpeed.toFixed(2));

  let largest = 0;
  [1, -1].forEach(function (direction) {
    const sameDirection = buses.filter(function (bus) { return bus.direction === direction; });
    sameDirection.sort(function (a, b) {
      return direction === 1 ? a.progress - b.progress : b.progress - a.progress;
    });
    for (let index = 1; index < sameDirection.length; index++) {
      const previous = sameDirection[index - 1];
      const next = sameDirection[index];
      const distance = Math.abs(next.progress - previous.progress);
      const speed = Math.max(3, ((previous.speed || 8.5) + (next.speed || 8.5)) / 2);
      largest = Math.max(largest, distance / speed);
    }
  });

  items.getItem('Route114_LargestHeadwaySeconds').postUpdate(Math.round(largest).toString());
  const limit = numberOf('Route114_HeadwayLimitSeconds') || DEFAULT_HEADWAY_LIMIT_SECONDS;
  const isAlert = largest > limit && buses.length >= 2;
  const alertItem = items.getItem('Route114_HeadwayAlert');
  const previousAlert = alertItem.state.toString();
  alertItem.postUpdate(isAlert ? 'ON' : 'OFF');
  const message = isAlert
    ? 'Збільшений інтервал руху: ' + Math.round(largest) + ' с, межа ' + Math.round(limit) + ' с'
    : 'Інтервал руху в межах заданої межі';
  items.getItem('Route114_HeadwayMessage').postUpdate(message);
  if ((isAlert ? 'ON' : 'OFF') !== previousAlert) appendJournal(message);
}

rules.JSRule({
  name: 'Route 114 - calculate bus headway',
  description: 'Recalculates the largest interval between buses travelling in the same direction.',
  triggers: [
    triggers.GroupStateUpdateTrigger('gBusProgress'),
    triggers.GroupStateUpdateTrigger('gBusDirection'),
    triggers.GroupStateUpdateTrigger('gBusSpeed'),
    triggers.ItemStateChangeTrigger('Route114_HeadwayLimitSeconds')
  ],
  execute: function () {
    updateHeadway();
  }
});

rules.JSRule({
  name: 'Route 114 - detect bus connection loss',
  description: 'Detects offline MQTT status or missing telemetry for more than 60 seconds.',
  triggers: [
    triggers.GroupStateChangeTrigger('gBusStatus'),
    triggers.GenericCronTrigger('0/20 * * * * ?')
  ],
  execute: function () {
    const now = Date.now();
    let anyLost = false;
    fleetSnapshot().forEach(function (bus) {
      const isOffline = bus.status === 'offline';
      const timedOut = !Number.isFinite(bus.lastSeen) || now - bus.lastSeen > TELEMETRY_TIMEOUT_MS;
      const lost = isOffline || timedOut;
      const connectionItem = items.getItem('Bus' + bus.id + '_Connectivity');
      const nextState = lost ? (isOffline ? 'OFFLINE' : 'NO DATA') : 'ONLINE';
      const previousState = connectionItem.state.toString();
      connectionItem.postUpdate(nextState);
      if (lost) anyLost = true;
      if (nextState !== previousState) {
        appendJournal(lost
          ? 'Втрачено зв’язок з автобусом 114-' + bus.id.slice(-2) + ' (' + nextState + ')'
          : 'Зв’язок з автобусом 114-' + bus.id.slice(-2) + ' відновлено');
      }
    });
    const alertItem = items.getItem('Route114_ConnectionAlert');
    const nextAlert = anyLost ? 'ON' : 'OFF';
    if (alertItem.state.toString() !== nextAlert) {
      alertItem.postUpdate(nextAlert);
      if (!anyLost) appendJournal('Зв’язок з усіма автобусами відновлено');
    }
  }
});

rules.JSRule({
  name: 'Route 114 - initialize dispatcher settings',
  description: 'Sets a 15 minute headway threshold and initializes the alert journal.',
  triggers: [triggers.SystemStartlevelTrigger(100)],
  execute: function () {
    const threshold = items.getItem('Route114_HeadwayLimitSeconds');
    if (threshold.state.toString() === 'NULL' || threshold.state.toString() === 'UNDEF') {
      threshold.postUpdate(DEFAULT_HEADWAY_LIMIT_SECONDS.toString());
    }
    BUS_IDS.forEach(function (id) {
      const lastSeen = items.getItem('Bus' + id + '_LastSeen');
      if (lastSeen.state.toString() === 'NULL' || lastSeen.state.toString() === 'UNDEF') {
        lastSeen.postUpdate(new Date().toISOString());
      }
    });
    if (items.getItem('Route114_AlertJournal').state.toString() === 'NULL') {
      items.getItem('Route114_AlertJournal').postUpdate('Система диспетчеризації запущена');
    }
  }
});
