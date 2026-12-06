# Практична робота 11.2 - Транспортна система маршруту 114 в openHAB

## Призначення

Проєкт інтегрує навчальну симуляцію трьох автобусів маршруту 114 з openHAB. Автобуси передають MQTT-телеметрію, статуси та події. ETA Processor формує прогнози для зупинок, а openHAB отримує їх через MQTT Binding, представляє у Items і семантичній моделі, застосовує правила контролю інтервалу та втрати зв'язку, зберігає швидкість для графіка й показує диспетчерські сторінки MainUI.

Це симуляція, а не підключення до GPS реального транспорту чи live feed перевізника. Для маршруту використано навчальну лінію та шість контрольних зупинок із проєкту практичної 11.1.

## Обраний варіант і мета

Обрано варіант 1 - диспетчерська громадського транспорту. Мета - інтегрувати транспортну IoT-систему з openHAB 4.x, налаштувати Generic MQTT Things, трансформації JSON, семантичну модель, правила автоматизації, MainUI сторінки та persistence числового показника.

## Архітектура

```mermaid
flowchart LR
  BUS["3 bus emulators"] -->|"telemetry, events, status"| MQTT["Mosquitto MQTT broker"]
  MQTT -->|"telemetry and retained status"| ETA["ETA Processor"]
  ETA -->|"retained arrival boards"| MQTT
  MQTT -->|"Generic MQTT Things"| OH["openHAB 4.3.11"]
  OH -->|"JSONPath + JavaScript transforms"| ITEMS["Items and semantic model"]
  ITEMS --> RULES["Headway and connection rules"]
  ITEMS --> RRD["rrd4j persistence"]
  OH --> UI["MainUI map, dispatcher, speed chart"]
```

Mosquitto приймає телеметрію трьох симуляторів. ETA Processor читає координати й прогрес автобусів та публікує retained-прогнози прибуття. openHAB підключається до Mosquitto як MQTT-клієнт через Generic MQTT Things. Items пов'язують MQTT-канали з семантичною моделлю та правилами. MainUI читає ці Items і показує маркери автобусів, зупинки, прогнози, статуси, алерти та історію швидкості.

## Семантична модель

Текстові Items формують ієрархію `Kyiv (Location) -> Route 114 (Location) -> автобуси й зупинки (Equipment) -> точки показників (Points)`. У кожного автобуса є Location Item для координат, числові точки швидкості й прогресу, Contact Item стану дверей, а також Items статусу, напрямку, часу останньої телеметрії та останньої події. Показник швидкості позначений semantic tags `Measurement` і `Speed`.

Для кожної контрольної зупинки є окремий String Item із прогнозом автобусів. Усі Things, Items, JavaScript Rules, трансформації, persistence і YAML сторінки зберігаються як файли в `openhab/conf`. File-based JS Rules розміщені у `openhab/conf/automation/js/`.

## MQTT Things і трансформації

`openhab/conf/things/transport.things` містить MQTT Broker Bridge, по одному Generic MQTT Thing на автобус і Generic MQTT Thing для кожного з шести табло.

| Дані | MQTT-канал | Трансформація | Item openHAB |
|---|---|---|---|
| Координати | `transport/<bus>/telemetry` | `JS(toLocation.js)` повертає `lat,lon` | `Location` |
| Швидкість, прогрес, напрямок, час | `transport/<bus>/telemetry` | `JSONPATH(...)` | `Number`, `DateTime` |
| Стан дверей | `transport/<bus>/telemetry` | `JS(doorsToContact.js)` повертає `OPEN` або `CLOSED` | `Contact` |
| Статус доступності | `transport/<bus>/status` | `JSONPATH($.status)` | `String`, Thing availability |
| Подія автобуса | `transport/<bus>/events` | `JS(formatEvent.js)` | `String` |
| ETA табло | `transport/stops/<stopId>/arrivals` | `JS(formatArrivals.js)` | `String` |

JSONPath обирає потрібне поле з MQTT JSON. JavaScript трансформації переводять координати в формат Location Item, булевий стан дверей у стани Contact Item та масив прибуттів у читабельний текст табло.

## Правила автоматизації

| Правило | Тригер | Умова | Дія |
|---|---|---|---|
| Розрахунок інтервалу | Оновлення груп швидкості, прогресу чи напрямку; зміна порогового Item | Порівнюються сусідні автобуси, що рухаються в одному напрямку. Інтервал оцінюється за відстанню та середньою швидкістю пари. Початковий поріг - 900 секунд | Оновлюються найбільший інтервал, середня швидкість автопарку, стан алерту та журнал |
| Втрата зв'язку | Зміна MQTT status групи або cron кожні 20 секунд | MQTT status дорівнює `offline` або з моменту останньої телеметрії минуло понад 60 секунд | Позначається автобус `OFFLINE` або `NO DATA`, вмикається алерт і додається запис до журналу |
| Ініціалізація | OpenHAB досягає start level 100 | Пороговий Item ще не має стану | Встановлюється поріг 900 секунд та початковий запис журналу |

Для демонстрації правила інтервалу на диспетчерській сторінці можна тимчасово встановити поріг 1 секунду. Після появи алерту поверни значення до 900 секунд. Для демонстрації втрати зв'язку аварійно зупини контейнер емулятора, дочекайся LWT `offline` у openHAB, а потім запусти його знову.

## Інтерфейс MainUI

- `Маршрут 114 - Карта` - карта трьох рухомих автобусів і шести зупинок. Для базової карти налаштовано `OpenStreetMap.Mapnik`, тож їй не потрібен ключ CARTO.
- `Маршрут 114 - Диспетчерська` - швидкість, двері, зв'язок, табло трьох зупинок, інтервал, редагований поріг і журнал алертів.
- `Маршрут 114 - Історія швидкості` - графік історії середньої швидкості трьох автобусів.

YAML-код сторінок розташований у `openhab/conf/yaml/pages/`. Після створення сторінок у MainUI їхні конфігурації також зберігаються в userdata openHAB. Скріншоти запущеного MainUI збережені в `docs/screenshots/`.

### Скріншоти

**Карта автобусів і контрольних зупинок.**

![Карта маршруту 114 у MainUI](docs/screenshots/map.jpg)

**Диспетчерська з показниками, ETA-табло та алертами.**

![Диспетчерська маршруту 114 у MainUI](docs/screenshots/dispatcher.jpg)

**Годинний графік середньої швидкості, збереженої через rrd4j.**

![Історія середньої швидкості маршруту 114](docs/screenshots/speed.jpg)

## Persistence

`rrd4j` зберігає `Route114_MeanSpeedMps` та `Route114_LargestHeadwaySeconds` при зміні стану й щохвилини. Сторінка MainUI «Маршрут 114 - Історія швидкості» відображає збережену історію швидкості з persistence service `rrd4j`.

## Структура проєкту

```text
pr11.2/
├── docker-compose.yml
├── architecture.mmd
├── common/                         # географія та модель маршруту
├── data/                           # GTFS-подібний список зупинок і shape
├── mosquitto/config/               # конфігурація брокера
├── openhab/conf/
│   ├── items/transport.items
│   ├── things/transport.things
│   ├── automation/js/transport.js
│   ├── transform/                  # JavaScript перетворення MQTT JSON
│   ├── persistence/rrd4j.persist
│   ├── services/                   # add-ons і default persistence
│   └── yaml/pages/                 # карта, диспетчерська та графік
├── processor/                      # MQTT ETA Processor
├── simulator/                      # емулятор трьох автобусів
└── docs/screenshots/               # зображення MainUI
```

## Запуск

Потрібен Docker Desktop із Docker Compose. Із кореня цієї папки виконай:

```bash
cp .env.example .env
docker compose config --quiet
docker compose up --build -d
docker compose ps
```

Під час першого запуску openHAB завантажить MQTT Binding, JSONPath, JavaScript Scripting і rrd4j. Це може зайняти кілька хвилин. Відкрий [http://localhost:18081](http://localhost:18081) і заверши початкове налаштування openHAB. Коли add-ons встановляться, виконай одноразовий перезапуск openHAB, щоб активувати файлові правила:

```bash
docker compose restart openhab
```

Після статусу `healthy` відкрий сторінки `Маршрут 114 - Карта`, `Маршрут 114 - Диспетчерська` і `Маршрут 114 - Історія швидкості` у MainUI. MQTT порт на хості - `18886`; openHAB підключається до брокера всередині Docker мережі на `mqtt-broker:1883`.

Перегляд логів:

```bash
docker compose logs -f mqtt-broker eta-processor bus-simulator openhab
```

Щоб перевірити правило виявлення відсутньої телеметрії, у другому терміналі зупини емулятор і зачекай понад 60 секунд:

```bash
docker compose stop bus-simulator
```

Після появи `NO DATA`/`OFFLINE` та алерту віднови емулятор:

```bash
docker compose up -d bus-simulator
```

Зупинити середовище:

```bash
docker compose down
```

## Джерела

- [openHAB MQTT Binding](https://www.openhab.org/addons/bindings/mqtt/)
- [openHAB JSONPath Transformation](https://www.openhab.org/addons/transformations/jsonpath/)
- [openHAB JavaScript Scripting](https://www.openhab.org/addons/automation/jsscripting/)
- [openHAB JavaScript Transformations](https://www.openhab.org/docs/configuration/transformations.html)
- [openHAB Semantic Model](https://www.openhab.org/docs/tutorial/model.html)
- [openHAB MainUI Map Pages](https://www.openhab.org/docs/ui/map-pages.html)
- [openHAB YAML Pages](https://www.openhab.org/docs/configuration/yaml/pages.html)
- [openHAB Persistence](https://www.openhab.org/docs/configuration/persistence.html)
- [openHAB rrd4j Persistence](https://www.openhab.org/addons/persistence/rrd4j/)
- [openHAB Docker image 4.3.11](https://hub.docker.com/r/openhab/openhab/tags)

## Декларація використання ШІ

Під час виконання роботи використовувався ChatGPT для підготовки конфігурацій openHAB, JavaScript-правил, трансформацій і документації README.md. Основний запит: «Обери найпростіший варіант практичної 11.2 і виконай його згідно з умовами методички». Згенеровані файли були запущені та перевірені в локальному середовищі; перед поданням студенту потрібно ознайомитися з кодом і самостійно його опрацювати.
