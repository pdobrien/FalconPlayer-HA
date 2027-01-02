/**
 * Dashboard cards for the Falcon Player (FPP) integration: the show, and the ports.
 *
 * Plain JavaScript without a build step. Home Assistant provides <ha-card> and
 * <ha-icon>; everything else is standard HTML, so the card follows the theme
 * and does not depend on Home Assistant's internal elements.
 */

const PLATFORM = "fpp";
const FEATURE = { VOLUME: 4, PREVIOUS: 16, NEXT: 32, STOP: 4096, PLAY: 16384, REPEAT: 262144 };
// The colors of C9 bulbs, in the order they usually hang
const BULBS = ["#e5383b", "#2fa84f", "#f5a623", "#2f6fed"];
const RGB = { r: "#ff2d2d", g: "#22c55e", b: "#3b82f6", w: "#fff4d6" };
const PATTERNS = {
  rgb_chase: { colors: [RGB.r, RGB.g, RGB.b], move: "chase" },
  rgb_white_chase: { colors: [RGB.r, RGB.g, RGB.b, RGB.w], move: "chase" },
  rgb_cycle: { colors: [RGB.r, RGB.g, RGB.b], move: "cycle" },
  rgb_white_cycle: { colors: [RGB.r, RGB.g, RGB.b, RGB.w], move: "cycle" },
  white: { colors: [RGB.w] },
  red: { colors: [RGB.r] },
  green: { colors: [RGB.g] },
  blue: { colors: [RGB.b] },
};

// FPP runs presets with these names by itself, when it happens.
const TRIGGERS =
  /^(FPPD|MEDIA|PLAYLIST)_(STARTED|STOPPED|STOPPING_\w+)$|^OUTPUTS_(EN|DIS)ABLED$|^EFUSE_TRIGGERED$/;
const HOURLY_FORECAST = 2;
const WEATHER = {
  "clear-night": "weather-night",
  exceptional: "alert-circle-outline",
  partlycloudy: "weather-partly-cloudy",
  "snowy-rainy": "weather-snowy-rainy",
};
const EXPECTED = { rain: "mdi:weather-pouring", snow: "mdi:weather-snowy-heavy", wind: "mdi:weather-windy" };
// What a forecast can tell
const GIVES = { chance: "chance of rain", amount: "amount of rain", speed: "wind", gust: "gusts" };
// Shown until the plugin's own picture is there
const PLUGIN_ICONS = { announcement_assistant: "mdi:bullhorn", remote_falcon: "mdi:bird", pulsemesh: "mdi:cast-audio", tailscale: "mdi:vpn" };

// The parts of the card, in their usual order
const BLOCKS = {
  show: "Current status",
  play: "Play",
  psa: "PSAs",
  effects: "Effects",
  timing: "Show timing",
  volume: "Volume",
  brightness: "Brightness",
  check: "Preshow check",
  alerts: "Weather alerts",
  sensors: "Sensors",
  entities: "Home Assistant entities",
  cameras: "Cameras",
  controllers: "Controllers",
  plugins: "Plugins",
  test: "Display testing",
  commands: "Run command",
  history: "Show history",
  logs: "Logs",
  help: "Help",
};
// One tap makes a show so many minutes longer, and one step of a time is so much.
const EXTEND = [15, 30];
const STEP = 5;
const CLOSED = ["psa", "effects", "volume", "brightness", "check", "alerts", "test", "commands", "history", "logs", "help"]; // until someone opens them
const OTHER = "other"; // no entity ID
// Devices that the show controls over DMX or a relay
const EFFECTS = {
  snow: { label: "Snow machine", icon: "mdi:snowflake", verb: "Snow", amount: true },
  fog: { label: "Fog or haze machine", icon: "mdi:weather-fog", verb: "Fog", amount: true },
  bubbles: { label: "Bubble machine", icon: "mdi:chart-bubble", verb: "Bubbles" },
  light: { label: "Moving head or other DMX light", icon: "mdi:spotlight-beam" },
  other: { label: "Relay or something else", icon: "mdi:power-plug", verb: "On" },
};
// How often a PSA plays in turn, and what it can wait for
const TURNS = { songs: [1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20], minutes: [10, 15, 20, 30, 45, 60] };
const BEFORE_END = [5, 10, 15, 20, 30, 45, 60]; // minutes
const PAUSES = [1, 2, 5, 10, 15, 30, 60]; // minutes
const LASTS = [0, 5, 10, 20, 30, 60, 120, 300]; // seconds
const WATCHED = ["binary_sensor", "input_boolean", "sensor", "input_number", "number", "weather"];
// What the card says about a model that sounds like one
const SOUNDS = { snow: "a snow machine", fog: "a fog machine", bubbles: "a bubble machine", light: "a moving head" };
const RUNS = [[30, "30 sec"], [120, "2 min"], [300, "5 min"], [600, "10 min"]];
const TRY = 3; // seconds
const LINGER = [1, 2, 5, 10, 15, 30, 60]; // minutes
const NIGHTS = 7; // in the history, before someone asks for more
const LOG_SOURCES = {
  fpp: "FPP",
  remote_falcon: "Remote Falcon",
  pulsemesh: "PulseMesh",
  tailscale: "Tailscale",
};
// Parts inside the blocks that can be left out
const PARTS = {
  queue: "Up next",
  playlists: "Start playlists and sequences",
  presets: "Command presets",
};
// Kinds of binary sensors that tell of a danger, and those where "on" is nothing special
const DANGERS = ["carbon_monoxide", "gas", "moisture", "problem", "safety", "smoke", "tamper"];
const BRIEF = ["motion", "moving", "occupancy", "presence", "sound", "vibration"]; // clear again soon
const USUAL_ON = ["battery_charging", "connectivity", "plug", "power", "running", "update"];
const ICONS = { light: "mdi:lightbulb", switch: "mdi:power-plug", input_boolean: "mdi:toggle-switch" };

/** Open Home Assistant's own dialog of an entity, with its graph. */
function openEntity(node, entityId) {
  node.dispatchEvent(
    new CustomEvent("hass-more-info", { bubbles: true, composed: true, detail: { entityId } }),
  );
}

/** How many bars the Wi-Fi of a WLED board has, if it tells. */
function wledBars(signal) {
  const dbm = missing(signal) ? NaN : Number(signal.state);
  if (!(dbm < 0)) return 0;
  return dbm > -50 ? 4 : dbm > -60 ? 3 : dbm > -70 ? 2 : 1;
}

const list = (value) => (Array.isArray(value) ? value : value ? [value] : []);

// Blocks that were a part of others before 0.19.0. They join those in a list that
// someone made before, unless the setting with their name says that they were taken out.
const NEWER = [
  ["psa", ["play"], () => true], // new in 0.30.0
  ["effects", ["play"], () => true], // new in 0.34.0
  ["timing", ["play", "show"], () => true],
  ["volume", ["play"], ({ levels }) => levels !== false],
  ["brightness", ["play"], ({ levels }) => levels !== false],
  ["check", ["show"], () => true],
  ["alerts", ["show"], ({ weather }) => Boolean(weather)],
  ["sensors", ["alerts", "check", "timing", "show", "play"], ({ sensors }) => list(sensors).length > 0], // new in 0.34.0
  ["history", ["logs"], () => true], // new in 0.22.0
  ["help", [], () => true], // new in 0.33.0, always the last one
];

/** The settings, with those of older versions in their new place. */
function modernize({
  camera, controllers, services, test, commands, psa, effects, timing, volume, brightness, check, alerts, history, help, levels,
  schedule: _, ...config
}) {
  const old = {
    controllers, plugins: services, test, commands, psa, effects, timing, brightness, check, alerts, history, help,
    volume: levels === false ? false : volume,
  };
  // What these are called since 0.19.0
  const now = { switches: "entities", automations: "entities", daylight: "brightness" };
  const named = list(config.blocks).map((name) => now[name] ?? name);
  const blocks = [...new Set(named)].filter((name) => BLOCKS[name]);
  if (blocks.length) {
    let last;
    for (const [name, homes, wanted] of NEWER) {
      const home = homes.find((block) => blocks.includes(block));
      if (home && old[name] !== false && !blocks.includes(name) && wanted({ ...config, levels })) {
        if (home === "logs") blocks.splice(blocks.indexOf(home), 0, name);
        else blocks.splice(blocks.indexOf(blocks.includes(last) ? last : home) + 1, 0, name);
      }
      last = name;
    }
    // Only in the main card, not in those that show one thing
    if (help !== false && !blocks.includes("help") && blocks.includes("show") && blocks.includes("play")) blocks.push("help");
  }
  return {
    ...Object.fromEntries(Object.keys(PARTS).map((name) => [name, true])),
    ...config,
    blocks: blocks.length ? blocks : Object.keys(BLOCKS).filter((name) => old[name] !== false),
    power: list(config.power),
    automations: list(config.automations),
    cameras: list(config.cameras ?? camera),
    sensors: list(config.sensors),
  };
}
const PROJECT = "https://github.com/pdobrien/FalconPlayer-HA";
const LONGEST = 1500; // as much as fits into an address for GitHub, with everything else
const PULSEMESH_STATS = "https://pulsemesh.io/dashboard";
const DAY = 864e5;
const ALWAYS = "always"; // in place of an outlet
const FIELDS = ["scan_interval", "use_mqtt", "mqtt_topic", "model_lights", "song_names"]; // settings of a controller
const SETTINGS_ERRORS = {
  unknown_command: "Restart Home Assistant to use this.",
  invalid_format: "Enter 2 to 300 seconds, and a topic without # and +.",
};
const VARIABLE_HELP = "https://github.com/pdobrien/FalconPlayer-HA/wiki/Troubleshooting#songs-with-a-variable-bitrate";
// What the plugin says when it cannot ask Remote Falcon
const FALCON_ERRORS = {
  fpp: "The plugin in FPP did not answer.",
  settings_unavailable: "The plugin is not set up in FPP yet.",
  no_api_path: "The plugin is not set up in FPP yet.",
  unreachable: "FPP cannot reach Remote Falcon. Look whether the controller is connected to the internet.",
};
const ACCOUNT_ERRORS = {
  unknown_command: "Restart Home Assistant to use this.",
  remote_falcon_both: "Enter both the token and the secret.",
  remote_falcon_auth: "Remote Falcon does not accept this token and secret.",
  remote_falcon_blocked: "Remote Falcon blocks requests from your network. Try again later, or ask its support.",
  remote_falcon_connect: "Could not reach Remote Falcon.",
};
const PAGE_COMMAND = "Remote Falcon - Set Active Viewer Page";
const STALLED = /main loop is stalled/; // a warning of FPP while the lights stand still
const START_TIME = 3e5; // for a controller that just got power
const WIFI = { excellent: 4, good: 3, fair: 2, weak: 1 }; // bars

const SVG = "http://www.w3.org/2000/svg";
const missing = (state) =>
  !state || state.state === "unavailable" || state.state === "unknown";

/** Create an element. Text is always set as text, never as HTML. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (name in node && name !== "list") node[name] = value;
    else node.setAttribute(name, value);
  }
  node.append(...children);
  return node;
}

function setText(node, text) {
  if (node.textContent !== text) node.textContent = text;
}

/** Update a <select> without closing it or losing the focus. */
function setOptions(select, options, value) {
  const key = JSON.stringify(options);
  if (select.dataset.key !== key) {
    select.dataset.key = key;
    select.replaceChildren(
      ...options.map(([id, label]) => el("option", { value: id }, label)),
    );
  }
  if (select.value !== value) select.value = value;
}

/** Show the value of a slider as text and as the filled part of its track. */
function showLevel(input, output) {
  const { value, min, max } = input;
  const fill = ((value - (min || 0)) / ((max || 100) - (min || 0))) * 100;
  input.style.setProperty("--fill", `${fill}%`);
  setText(output, `${value}%`);
}

/** A picture that stays away without an address, and when it does not load. */
const artwork = () =>
  el("img", {
    className: "art",
    alt: "",
    hidden: true,
    referrerPolicy: "no-referrer",
    onload: ({ target }) => setHidden(target, false),
    onerror: ({ target }) => setHidden(target, true),
  });

function showArtwork(image, address) {
  // Browsers do not show pictures without encryption on a page with it.
  const url = address && !(location.protocol === "https:" && /^http:/i.test(address)) ? address : "";
  if ((image.dataset.url ?? "") === url) return;
  image.dataset.url = url;
  setHidden(image, true);
  if (url) image.src = url;
  else image.removeAttribute("src");
}

const setHidden = (node, hidden) => {
  if (node.hidden !== hidden) node.hidden = hidden;
};

/** A switch. The caller decides when it changes. */
function toggle(label, onclick) {
  return el("button", {
    className: "switch",
    type: "button",
    role: "switch",
    "aria-checked": "false",
    "aria-label": label,
    onclick,
  });
}

const clock = (seconds) => {
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

/** Find every FPP controller, with its entities by "domain.translation_key". */
function findControllers(hass) {
  const found = new Map();
  for (const entity of Object.values(hass.entities ?? {})) {
    if (entity.platform !== PLATFORM || !entity.device_id) continue;
    let controller = found.get(entity.device_id);
    if (!controller) {
      const device = hass.devices?.[entity.device_id];
      controller = {
        id: entity.device_id,
        name: device?.name_by_user || device?.name || "FPP",
        url: device?.configuration_url,
        version: device?.sw_version,
        ids: {},
        sensors: [],
        ports: [],
        presets: [],
        plugins: [],
      };
      found.set(entity.device_id, controller);
    }
    const domain = entity.entity_id.split(".")[0];
    if (["port", "port_current"].includes(entity.translation_key)) {
      controller.ports.push(entity.entity_id);
    } else if (entity.translation_key === "receiver") {
      continue; // The card hears about them together with their outlets.
    } else if (entity.translation_key === "preset") {
      controller.presets.push(entity.entity_id);
    } else if (entity.translation_key) {
      controller.ids[`${domain}.${entity.translation_key}`] = entity.entity_id;
    } else if (domain === "sensor") {
      controller.sensors.push(entity.entity_id);
    } else if (domain === "update") {
      controller.plugins.push(entity.entity_id);
    }
  }
  return [...found.values()]
    .filter((controller) => controller.ids["media_player.player"])
    .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
}

/** The WLED boards that Home Assistant's own integration knows, by the ID of the device. */
function findWled(hass) {
  const found = new Map();
  for (const entity of Object.values(hass.entities ?? {})) {
    if (entity.platform !== "wled" || !entity.device_id) continue;
    let board = found.get(entity.device_id);
    if (!board) {
      const device = hass.devices?.[entity.device_id];
      board = {
        id: entity.device_id,
        name: device?.name_by_user || device?.name || "WLED",
        url: device?.configuration_url,
        version: device?.sw_version,
        ids: {},
        segments: [],
        all: [],
      };
      found.set(entity.device_id, board);
    }
    board.all.push(entity.entity_id);
    const domain = entity.entity_id.split(".")[0];
    // Only with several segments, there is a light for all of them.
    if (domain === "light" && entity.translation_key !== "main") board.segments.push(entity.entity_id);
    else if (entity.translation_key) board.ids[`${domain}.${entity.translation_key}`] = entity.entity_id;
  }
  return found;
}

/** The controller that plays, rather than one that follows it. */
function findPlayer(hass) {
  const controllers = findControllers(hass);
  // Only players have a show check. That also tells while they are off.
  const player =
    controllers.find(({ ids }) => hass.states[ids["sensor.mode"]]?.state === "player") ??
    controllers.find(({ ids }) => ids["sensor.show_check"]);
  return (player ?? controllers[0])?.ids["media_player.player"];
}

/** A string of lights on hooks. Lit bulbs show how far the song is. */
class Strand {
  constructor() {
    this.svg = document.createElementNS(SVG, "svg");
    this.svg.setAttribute("class", "strand");
    this.svg.setAttribute("height", "52");
    this.svg.setAttribute("aria-hidden", "true");
    this.bulbs = [];
    this.width = 0;
  }

  resize(width) {
    if (Math.abs(width - this.width) < 2 || width < 40) return;
    this.width = width;
    const swags = Math.max(1, Math.round(width / 170));
    const perSwag = Math.max(5, Math.round(width / swags / 20));
    const span = (width - 8) / swags;
    const sag = 15;
    const parts = [];
    let wire = `M4 5`;
    this.bulbs = [];
    for (let swag = 0; swag < swags; swag += 1) {
      const left = 4 + swag * span;
      wire += ` Q${left + span / 2} ${5 + sag * 2} ${left + span} 5`;
      for (let i = 0; i < perSwag; i += 1) {
        const t = (i + 0.5) / perSwag;
        const x = left + span * t;
        const y = 5 + 4 * sag * t * (1 - t);
        const bulb = this.#bulb(x, y);
        this.bulbs.push(bulb);
        parts.push(bulb);
      }
    }
    const path = document.createElementNS(SVG, "path");
    path.setAttribute("d", wire);
    path.setAttribute("class", "wire");
    this.svg.setAttribute("viewBox", `0 0 ${width} 52`);
    this.svg.replaceChildren(path, ...parts);
    this.shown = undefined;
  }

  #bulb(x, y) {
    const group = document.createElementNS(SVG, "g");
    group.setAttribute("transform", `translate(${x.toFixed(1)} ${y.toFixed(1)})`);
    group.setAttribute("class", "bulb");
    group.innerHTML =
      '<circle class="glow" cy="13" r="10"/>' +
      '<rect class="socket" x="-2.6" y="-1" width="5.2" height="6" rx="1.2"/>' +
      '<path class="glass" d="M-4.4 9C-4.4 3.6 4.4 3.6 4.4 9 4.4 14 1.6 18 0 21-1.6 18-4.4 14-4.4 9Z"/>';
    return group;
  }

  /** Show progress from 0 to 1, or a test pattern. */
  show({ progress = 0, active = false, pattern, step = 0 }) {
    const count = this.bulbs.length;
    if (!count) return;
    const head = active ? Math.min(count - 1, Math.floor(progress * count)) : -1;
    const key = pattern ? `${pattern}/${step}` : `${head}/${active}`;
    if (key === this.shown) return;
    this.shown = key;
    const test = pattern && (PATTERNS[pattern] ?? PATTERNS.white);
    this.bulbs.forEach((bulb, index) => {
      let color = BULBS[index % BULBS.length];
      let lit = index <= head;
      if (test) {
        const size = test.colors.length;
        const offset =
          test.move === "chase" ? index - step : test.move === "cycle" ? step : 0;
        color = test.colors[((offset % size) + size) % size];
        lit = true;
      }
      bulb.style.setProperty("--bulb", color);
      bulb.classList.toggle("lit", lit);
      bulb.classList.toggle("head", !test && active && index === head);
    });
  }
}

// The card gets another column when each can be this wide, and four only on
// very wide screens.
const COLUMN = 340;
const GAP = 12;
const FOUR_COLUMNS = 1600;

/** Put each block in the column that is the shortest so far. */
function spread(heights, columns) {
  const filled = Array.from({ length: columns }, () => 0);
  return heights.map((height) => {
    const column = filled.indexOf(Math.min(...filled));
    filled[column] += height + GAP;
    return column;
  });
}

const STYLE = `
  :host { display: block; }
  .page, .columns, .column { display: grid; grid-template-columns: minmax(0, 1fr); gap: ${GAP}px; }
  .columns { grid-template-columns: repeat(var(--columns, 1), minmax(0, 1fr)); align-items: start; }
  ha-card { display: block; box-sizing: border-box; padding: 8px 16px; overflow: hidden; }
  ha-card.block-show { padding: 16px; }
  .body { display: grid; grid-template-columns: minmax(0, 1fr); gap: 14px; }
  h3 { margin: 0; }
  button.title { display: flex; justify-content: flex-start; gap: 12px; width: 100%; min-height: 40px;
    padding: 0; background: none; border-radius: 6px; font-size: 15px; font-weight: 500; text-align: left; }
  button.title:hover { background: none; }
  button.title:active:not(:disabled) { transform: none; }
  button.title > span:last-child { margin-left: auto; font-size: 14px; font-weight: 400;
    color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
  button.title span.bad { color: var(--error-color, #e5383b); }
  button.title::after { content: ""; flex: none; margin: -4px 4px 0 0; width: 7px; height: 7px;
    border: solid var(--secondary-text-color); border-width: 0 2px 2px 0; transform: rotate(45deg); }
  button.title[aria-expanded="true"]::after { transform: rotate(225deg); margin-top: 4px; }
  h3 ~ .body { padding: 6px 0 8px; }
  button.title span.brief { display: inline-flex; gap: 8px; align-items: center; text-align: right; --mdc-icon-size: 20px; }
  button.title[aria-expanded="true"] span.brief { visibility: hidden; max-height: 0; }
  .errors { list-style: none; margin: 0; padding: 0; display: grid; gap: 2px; }
  .errors li > * { display: grid; grid-template-columns: 10px 1fr; gap: 12px; align-items: center; box-sizing: border-box;
    width: 100%; min-height: 36px; padding: 4px 0; background: none; border-radius: 6px; text-align: left;
    font-size: 14px; font-weight: 400; line-height: 1.4; }
  .errors button:hover { background: none; text-decoration: underline; }
  section { display: grid; grid-template-columns: minmax(0, 1fr); gap: 8px; }
  h4 { display: flex; justify-content: space-between; gap: 12px; margin: 0; font-size: 14px; font-weight: 400;
    color: var(--secondary-text-color); }
  .field.outlet { grid-template-columns: minmax(0, 1fr) 180px; gap: 4px 10px; align-items: center;
    color: var(--primary-text-color); }
  .field.outlet small { display: block; font-size: 12px; font-weight: 400; color: var(--secondary-text-color); overflow-wrap: anywhere; }
  .field.outlet select { padding: 0 30px 0 10px; font-size: 14px; }
  .field.outlet.receiver { padding-left: 14px; }
  .field.outlet:not(.receiver):not(:first-child) { margin-top: 10px; }
  .field.outlet:not(.receiver) > span:first-child { font-weight: 500; }
  .linked .failed { color: var(--error-color, #e5383b); }
  button.tile > div { display: grid; min-width: 0; }
  button.tile small { font-size: 12px; color: var(--secondary-text-color); overflow-wrap: anywhere; }
  button.tile.sensor.on { background: color-mix(in srgb, var(--primary-color) 20%, transparent); }
  button.tile.sensor.on ha-state-icon { color: var(--primary-color); }
  button.tile.sensor.alarm { background: color-mix(in srgb, var(--error-color, #e5383b) 18%, transparent); }
  button.tile.sensor.alarm ha-state-icon { color: var(--error-color, #e5383b); }
  button.tile.sensor:is(.on, .alarm) small { color: var(--primary-text-color); font-weight: 500; }
  button.tile.sensor.value small { font-size: 16px; font-weight: 600; color: var(--primary-text-color);
    font-variant-numeric: tabular-nums; }
  button.tile.sensor.value span { font-size: 12px; color: var(--secondary-text-color); }
  button.tile.sensor.gone small { font-style: italic; }
  .tiles.sensors { grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); }
  button.tile.asked { outline: 2px solid var(--error-color, #e5383b); outline-offset: -2px; }
  .cut { display: grid; gap: 10px; padding: 12px; border-radius: 12px;
    background: color-mix(in srgb, var(--error-color, #e5383b) 10%, transparent); }
  .cut p { margin: 0; font-size: 14px; line-height: 1.4; }
  button.danger { background: var(--error-color, #e5383b); color: #fff; }
  button.danger:hover { background: color-mix(in srgb, var(--error-color, #e5383b) 86%, #000); }
  .tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(136px, 1fr)); gap: 8px; }
  button.tile { justify-content: flex-start; gap: 10px; padding: 6px 12px; font-size: 14px; font-weight: 400;
    line-height: 1.25; text-align: left; }
  button.tile :is(ha-icon, ha-state-icon) { flex: none; --mdc-icon-size: 20px; color: var(--secondary-text-color); }
  button.tile span { min-width: 0; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2;
    -webkit-box-orient: vertical; overflow-wrap: anywhere; }
  button.tile[aria-checked="true"] { background: color-mix(in srgb, var(--primary-color) 20%, transparent); }
  button.tile[aria-checked="true"] ha-icon { color: var(--primary-color); }
  .automations { list-style: none; margin: 0; padding: 0; }
  .automations li { display: grid; grid-template-columns: 44px 1fr auto; gap: 12px; align-items: center;
    min-height: 48px; padding: 3px 0; font-size: 15px; line-height: 1.3; overflow-wrap: anywhere; text-wrap: pretty; }
  .automations .run { min-width: 84px; min-height: 40px; padding: 0 12px; font-size: 14px; }
  .automations small { display: block; font-size: 13px; color: var(--secondary-text-color); }
  .cameras { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, max(200px, 34%)), 1fr)); gap: 10px; }
  .cameras > :first-child:nth-last-child(odd) { grid-column: 1 / -1; }
  .top { display: flex; justify-content: space-between; gap: 12px; align-items: baseline; }
  .muted, .top { color: var(--secondary-text-color); font-size: 14px; line-height: 1.4; }
  h2 { margin: 2px 0 0; font-size: 22px; font-weight: 600; line-height: 1.25;
    letter-spacing: -0.01em; color: var(--primary-text-color); overflow-wrap: anywhere; }
  .top span:last-child { flex: none; font-weight: 500; color: var(--primary-text-color); }
  .now p { margin: 2px 0 0; white-space: pre-line; }
  .song { display: flex; gap: 14px; align-items: center; }
  .song > div { min-width: 0; }
  .song .art { width: 64px; height: 64px; border-radius: 10px; margin-top: 6px; }
  .art { flex: none; object-fit: cover; background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); }
  .strand { display: block; width: 100%; height: 52px; overflow: visible; }
  .wire { fill: none; stroke: var(--secondary-text-color); stroke-width: 1.5; opacity: .55; }
  .socket { fill: var(--secondary-text-color); opacity: .75; }
  .glass { fill: color-mix(in srgb, var(--bulb) 26%, var(--card-background-color, #fff));
    stroke: color-mix(in srgb, var(--bulb) 45%, transparent); stroke-width: .8;
    transition: fill .4s; }
  .glow { fill: var(--bulb); opacity: 0; transition: opacity .4s; filter: blur(4px); }
  .lit .glass { fill: color-mix(in srgb, var(--bulb) 88%, #fff); }
  .lit .glow { opacity: .42; }
  .head .glow { animation: breathe 2s ease-in-out infinite alternate; }
  @keyframes breathe { from { opacity: .35; } to { opacity: .95; } }
  .times { display: flex; justify-content: space-between; margin-top: 2px;
    font-variant-numeric: tabular-nums; }
  button, select { font: inherit; color: var(--primary-text-color); }
  button { display: inline-flex; align-items: center; justify-content: center; gap: 8px;
    min-height: 44px; padding: 0 16px; border: 0; border-radius: 12px; cursor: pointer;
    background: color-mix(in srgb, var(--primary-text-color) 8%, transparent);
    font-size: 15px; font-weight: 500; }
  button:hover { background: color-mix(in srgb, var(--primary-text-color) 14%, transparent); }
  button:active:not(:disabled) { transform: scale(.98); }
  button:disabled { opacity: .4; cursor: default; }
  button.icon { width: 48px; padding: 0; }
  button.main { background: var(--primary-color); color: var(--text-primary-color, #fff); }
  button.main:hover { background: color-mix(in srgb, var(--primary-color) 86%, #000); }
  :is(button, select, input, summary):focus-visible {
    outline: 2px solid var(--primary-color); outline-offset: 2px; }
  .row { display: flex; gap: 8px; align-items: center; }
  .row > .grow { flex: 1; min-width: 0; }
  .transport { flex-wrap: wrap; }
  .transport > .grow { flex: 1 1 64px; }
  .starter { display: grid; gap: 8px; }
  .starter .row { gap: 12px; }
  .starter .row > button:last-child { flex: 1; }
  .repeat { display: flex; align-items: center; gap: 8px; font-size: 15px; color: var(--primary-text-color); }
  .choices { display: grid; grid-template-columns: repeat(auto-fit, minmax(104px, 1fr)); gap: 8px; }
  select { width: 100%; min-height: 44px; padding: 0 36px 0 12px; border-radius: 12px;
    border: 1px solid var(--divider-color); font-size: 15px; text-overflow: ellipsis;
    appearance: none; background-color: var(--card-background-color, #fff); }
  .pick { position: relative; display: block; }
  .pick::after { content: ""; position: absolute; right: 15px; top: 17px; width: 7px; height: 7px;
    border: solid var(--secondary-text-color); border-width: 0 2px 2px 0;
    transform: rotate(45deg); pointer-events: none; }
  .longer { display: grid; gap: 10px; }
  .longer p { margin: 0; font-size: 14px; }
  .times { gap: 14px; padding: 4px 0 6px; }
  .both { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .when { display: grid; gap: 8px; min-width: 0; align-content: start; }
  .when label { display: grid; gap: 4px; font-size: 14px; color: var(--secondary-text-color); }
  .when input { box-sizing: border-box; width: 100%; min-width: 0; min-height: 44px; padding: 0 12px; border-radius: 12px;
    border: 1px solid var(--divider-color); font: inherit; font-size: 16px; color: var(--primary-text-color);
    background: var(--card-background-color, #fff); }
  .when input:disabled { opacity: .5; }
  .when small { font-size: 13px; color: var(--secondary-text-color); }
  .minutes { display: grid; grid-template-columns: 44px minmax(0, 1fr) 44px; }
  .minutes button { min-height: 44px; padding: 0; --mdc-icon-size: 20px; }
  .minutes button:first-child { border-radius: 12px 0 0 12px; }
  .minutes button:last-child { border-radius: 0 12px 12px 0; }
  .minutes input { border-radius: 0; border-width: 1px 0; padding: 0; text-align: center; appearance: textfield; }
  .minutes input::-webkit-inner-spin-button { appearance: none; margin: 0; }
  label.lasting { display: flex; gap: 12px; align-items: center; min-height: 44px; font-size: 14px; cursor: pointer; }
  .lasting small { display: block; font-size: 13px; color: var(--secondary-text-color); }
  .field.outlet > button { min-width: 0; font-size: 14px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .fields.thing { padding: 12px; border-radius: 12px; border: 1px solid var(--divider-color); }
  .lasting input { flex: none; width: 20px; height: 20px; margin: 0; accent-color: var(--primary-color); }
  .expand b { font-weight: 600; color: var(--primary-text-color); }
  .moves { margin: 0; padding: 0; list-style: none; font-size: 14px; }
  .moves li { display: grid; grid-template-columns: 30px 1fr auto minmax(68px, auto); gap: 10px; padding: 5px 0;
    align-items: baseline; border-bottom: 1px solid var(--divider-color); }
  .moves span { overflow-wrap: anywhere; }
  .moves s { color: var(--secondary-text-color); font-size: 13px; }
  .moves b { font-weight: 600; text-align: right; }
  .moves small { font-size: 12px; font-weight: 500; color: var(--secondary-text-color); }
  .moves .same b { font-weight: 400; color: var(--secondary-text-color); }
  .moves .show span { font-weight: 600; }
  .level.slide { grid-template-columns: minmax(0, 1fr) 44px; gap: 10px; align-items: center; margin-bottom: 2px; }
  .level.slide > span { display: none; }
  .level.slide input { grid-area: 1 / 1; min-height: 40px; }
  .level.slide output { grid-area: 1 / 2; text-align: right; color: var(--primary-text-color); }
  .level { display: grid; grid-template-columns: 1fr auto; font-size: 14px;
    color: var(--secondary-text-color); }
  .level output { font-variant-numeric: tabular-nums; }
  .linked { display: grid; gap: 10px; }
  ha-card.waiting { padding: 14px 16px; border-left: 4px solid var(--primary-color); }
  ha-card.waiting[hidden] { display: none; }
  .waiting .head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
  .waiting h3 { font-size: 16px; font-weight: 500; }
  .waiting p { margin: 6px 0 0; font-size: 14px; line-height: 1.45; color: var(--secondary-text-color); }
  .waiting p.failed { color: var(--error-color, #e5383b); }
  .waiting ul { list-style: none; margin: 8px 0 0; padding: 0; }
  .waiting li { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 10px 0; border-top: 1px solid var(--divider-color); }
  .waiting li:last-child { padding-bottom: 0; }
  .waiting li > span { flex: 1 1 190px; min-width: 0; font-size: 14px; overflow-wrap: anywhere; }
  .waiting li b { font-weight: 500; }
  .waiting li small { display: block; font-size: 13px; line-height: 1.4; color: var(--secondary-text-color); }
  .waiting li > div { display: flex; gap: 8px; margin-left: auto; }
  .waiting li button { flex: none; min-height: 40px; padding: 0 14px; font-size: 14px; }
  .wled { margin-top: 8px; }
  .outputs { display: grid; gap: 12px; }
  .outputs h4 { display: flex; justify-content: space-between; margin: 0 0 2px; font-size: 14px; font-weight: 600; }
  .outputs h4 small { font-size: 13px; font-weight: 400; color: var(--secondary-text-color); }
  .outputs ul { display: grid; grid-template-columns: repeat(auto-fill, minmax(128px, 1fr)); gap: 0 20px; margin: 0;
    padding: 0; list-style: none; font-size: 14px; }
  .outputs ul.named { grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); }
  .outputs li small { display: block; font-size: 13px; }
  .outputs li { display: flex; justify-content: space-between; gap: 8px; padding: 4px 0; }
  .outputs li span { color: var(--secondary-text-color); }
  .outputs li b { font-weight: 500; font-variant-numeric: tabular-nums; }
  .outputs li.bad b { color: var(--error-color, #e5383b); }
  .own { display: flex; align-items: center; gap: 12px; font-size: 14px; }
  .own > span { flex: 1; }
  .own small { display: block; font-size: 13px; color: var(--secondary-text-color); }
  .linked p { margin: 0; font-size: 13px; line-height: 1.45; }
  .linked p a, .fields small a { color: var(--primary-color); }
  .linked .tick small { color: var(--secondary-text-color); line-height: 1.4; }
  button.expand { justify-content: flex-start; gap: 12px; width: 100%; min-height: 40px; padding: 0; background: none;
    border-radius: 6px; font-size: 14px; font-weight: 400; }
  button.expand:hover { background: none; }
  button.expand:active:not(:disabled) { transform: none; }
  button.expand span:first-child { margin-right: auto; }
  button.expand span:last-child:not(:first-child) { text-align: right; color: var(--secondary-text-color); }
  .more button.expand span:first-child, .wled button.expand span { color: var(--primary-color); }
  button.expand::after { content: ""; flex: none; margin: -4px 4px 0 0; width: 7px; height: 7px;
    border: solid var(--secondary-text-color); border-width: 0 2px 2px 0; transform: rotate(45deg); }
  button.expand[aria-expanded="true"]::after { transform: rotate(225deg); margin-top: 4px; }
  .level input { grid-column: 1 / -1; width: 100%; height: 32px; margin: 0; padding: 0;
    appearance: none; background: transparent; cursor: pointer; border-radius: 8px;
    --track: linear-gradient(to right, var(--primary-color) var(--fill, 0%),
      color-mix(in srgb, var(--primary-text-color) 16%, transparent) var(--fill, 0%)); }
  .level input::-webkit-slider-runnable-track { height: 6px; border-radius: 3px; background: var(--track); }
  .level input::-moz-range-track { height: 6px; border-radius: 3px; background: var(--track); }
  .level input::-webkit-slider-thumb { appearance: none; width: 20px; height: 20px; margin-top: -7px;
    border: 0; border-radius: 50%; background: var(--primary-color); }
  .level input::-moz-range-thumb { width: 20px; height: 20px; border: 0; border-radius: 50%;
    background: var(--primary-color); }
  .daylight { display: grid; grid-template-columns: minmax(0, 1fr); gap: 16px; }
  .daylight .repeat { gap: 12px; font-size: 14px; line-height: 1.4; }
  .daylight .repeat button { flex: none; }
  .dusk { display: grid; grid-template-columns: auto 1fr auto; gap: 8px 12px; font-size: 13px;
    color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
  .dusk .track { grid-column: 1 / -1; position: relative; height: 12px; border-radius: 6px;
    background: linear-gradient(to right, #141b3c, #4a3f7a 30%, #d9775c 58%, #f6c667 78%, #a9d8f5); }
  .dusk .track i { position: absolute; top: -4px; width: 6px; height: 20px; margin-left: -3px; box-sizing: border-box;
    border-radius: 3px; background: var(--primary-text-color); border: 1px solid var(--card-background-color, #fff);
    transition: left .6s; }
  .dusk span:nth-of-type(2) { text-align: center; color: var(--primary-text-color); }
  .between { display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr) minmax(0, 1fr); gap: 8px 10px;
    align-items: center; font-size: 14px; color: var(--secondary-text-color); }
  .between > span:nth-child(3n + 1) { color: var(--primary-text-color); }
  .unit { position: relative; display: block; }
  .unit input { box-sizing: border-box; width: 100%; min-height: 44px; padding: 0 30px 0 12px; border-radius: 12px;
    border: 1px solid var(--divider-color); font: inherit; font-size: 15px; color: var(--primary-text-color);
    background: var(--card-background-color, #fff); appearance: textfield; }
  .unit input::-webkit-inner-spin-button { display: none; }
  .unit span { position: absolute; right: 12px; top: 0; line-height: 44px; pointer-events: none; }
  .daylight small { font-size: 13px; line-height: 1.45; color: var(--secondary-text-color); }
  .daylight .wrong { margin: 0; font-size: 14px; color: var(--error-color, #e5383b); }
  .expected { display: grid; gap: 8px; margin: 0 0 8px; padding: 0; list-style: none; font-size: 14px; line-height: 1.4; }
  .expected ha-icon { color: var(--error-color, #e5383b); }
  .expected li { display: grid; grid-template-columns: 22px 1fr; gap: 10px; --mdc-icon-size: 22px; }
  .kinds { display: grid; gap: 6px; }
  .kinds > div { display: grid; grid-template-columns: auto minmax(0, 1fr) auto 96px; gap: 10px; align-items: center;
    min-height: 44px; font-size: 15px; }
  .kinds small { text-align: right; }
  .kinds .unit input { padding-right: 46px; }
  .tick { display: grid; gap: 2px; margin: 0; padding: 0; border: 0; min-width: 0; }
  .tick legend { padding: 0 0 2px; font-size: 14px; color: var(--secondary-text-color); }
  .tick label { display: grid; grid-template-columns: 20px minmax(0, 1fr); gap: 0 12px; align-items: center;
    min-height: 44px; padding: 4px 0; box-sizing: border-box; font-size: 15px; cursor: pointer; overflow-wrap: anywhere; }
  .tick input { width: 20px; height: 20px; margin: 0; accent-color: var(--primary-color); }
  .tick small { display: block; }
  .lead { display: grid; grid-template-columns: minmax(0, 1fr) 96px; gap: 10px; align-items: center; font-size: 15px; }
  .lead .unit input { padding-right: 46px; }
  .quiet { display: grid; grid-template-columns: 1fr 1fr; gap: 8px 12px; font-size: 14px; color: var(--secondary-text-color); }
  .quiet label { display: grid; gap: 4px; min-width: 0; }
  .quiet input { box-sizing: border-box; width: 100%; min-width: 0; min-height: 44px; padding: 0 12px; border-radius: 12px;
    border: 1px solid var(--divider-color); font: inherit; font-size: 15px; color: var(--primary-text-color);
    background: var(--card-background-color, #fff); }
  .quiet small { grid-column: 1 / -1; }
  .controllers { list-style: none; margin: 0; padding: 0; }
  .controllers summary { display: grid; grid-template-columns: 10px 1fr auto 12px; gap: 2px 12px;
    align-items: center; align-content: center; min-height: 44px; padding: 6px 0;
    font-weight: 400; box-sizing: border-box; }
  .controllers summary::after { grid-area: 1 / 4; margin: -4px 0 0; justify-self: center; }
  .controllers details[open] summary::after { margin-top: 4px; }
  .lamp { width: 10px; height: 14px; border-radius: 50% 50% 50% 50% / 38% 38% 62% 62%;
    background: var(--success-color, #2fa84f); }
  .lamp.warn { background: var(--warning-color, #f5a623); }
  .lamp.bad { background: var(--error-color, #e5383b); }
  .controllers .what { display: flex; flex-wrap: wrap; gap: 0 10px; align-items: baseline;
    font-size: 15px; color: var(--primary-text-color); }
  .controllers .what b { font-weight: 400; }
  .controllers .what span { color: var(--secondary-text-color); font-size: 14px; }
  .controllers .what a { margin: -6px 0; padding: 6px 0; font-size: 14px;
    color: var(--primary-color); }
  .controllers .what a:focus-visible { outline: 2px solid var(--primary-color); border-radius: 6px; }
  .more .problems { list-style: none; margin: 0; padding: 0; font-size: 14px; line-height: 1.45; color: var(--primary-text-color); }
  .more .problems:empty { display: none; }
  .controllers:not(.services) .problems li { display: flex; justify-content: space-between; gap: 12px; align-items: center; padding: 3px 0; }
  .more .newer { list-style: none; margin: 0; padding: 8px 12px; border-radius: 12px; font-size: 14px; line-height: 1.45; color: var(--primary-text-color); background: var(--secondary-background-color); }
  .linked .newer { list-style: none; margin: 0; padding: 0; font-size: 14px; }
  .newer li { display: flex; justify-content: space-between; gap: 12px; align-items: center; padding: 4px 0; }
  .newer small { display: flex; flex-wrap: wrap; gap: 2px 16px; font-size: 13px; }
  .newer a { color: var(--primary-color); }
  .newer button { flex: none; min-height: 36px; padding: 0 12px; border-radius: 10px; font-size: 13px; }
  .problems li.ignored { color: var(--secondary-text-color); }
  .problems button { flex: none; min-height: 36px; padding: 0 12px; border-radius: 10px; font-size: 13px; }
  .more { display: grid; gap: 12px; padding: 4px 0 14px 22px; }
  .services summary { grid-template-columns: 10px 26px 1fr auto 12px; }
  .services summary::after { grid-area: 1 / 5; }
  .logo { position: relative; display: grid; place-items: center; width: 26px; height: 26px;
    --mdc-icon-size: 22px; color: var(--secondary-text-color); }
  .logo.loaded ha-icon { display: none; }
  .logo .art { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain;
    background: none; border-radius: 5px; }
  .nodes { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
  .nodes li { display: grid; grid-template-columns: 10px 1fr; gap: 2px 12px; align-items: center; }
  .nodes p { grid-column: 2; margin: 0; font-size: 14px; line-height: 1.45; white-space: pre-line;
    color: var(--primary-text-color); overflow-wrap: anywhere; }
  .nodes p:last-child { display: flex; flex-wrap: wrap; gap: 0 12px; color: var(--secondary-text-color); }
  .nodes p a { color: var(--primary-color); }
  .health { font-variant-numeric: tabular-nums; }
  .health ha-icon { --mdc-icon-size: 16px; margin-left: 8px; vertical-align: -1px; }
  .facts { display: grid; grid-template-columns: repeat(auto-fit, minmax(62px, 1fr)); gap: 8px 12px; margin: 0; }
  .facts.wide-facts { grid-template-columns: repeat(auto-fit, minmax(104px, 1fr)); }
  .facts dt { font-size: 13px; color: var(--secondary-text-color); }
  .facts dd { margin: 0; font-size: 15px; font-variant-numeric: tabular-nums; }
  .ports { list-style: none; margin: 0; padding: 0; }
  .ports li { display: grid; grid-template-columns: 1fr auto 44px; gap: 0 12px; align-items: center;
    min-height: 44px; font-size: 14px; }
  .ports li.map { grid-template-columns: 1fr auto; align-items: baseline; min-height: 0; padding: 5px 0; line-height: 1.35; }
  .ports li.map > div:first-child { overflow-wrap: anywhere; }
  .ports li.map div span { color: var(--secondary-text-color); margin-left: 8px; }
  .ports .head { min-height: 26px; font-size: 13px; color: var(--secondary-text-color); }
  .ports .head span:last-child { text-align: center; }
  .more .note { margin: 0; font-size: 14px; line-height: 1.4; color: var(--secondary-text-color); }
  .more .note a { color: var(--primary-color); }
  .ports .where { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .ports .where span { color: var(--secondary-text-color); margin-left: 6px; }
  .ports .amps { font-variant-numeric: tabular-nums; }
  .ports button.amps { min-height: 32px; padding: 0 4px; margin-right: -4px; background: none; font-size: inherit;
    font-weight: 400; color: inherit; border-radius: 8px; }
  .ports button.amps:hover { text-decoration: underline; }
  .ports button.amps:disabled { opacity: 1; }
  .ports .bar { grid-column: 1 / 3; height: 4px; border-radius: 2px; margin-top: -8px;
    background: color-mix(in srgb, var(--primary-text-color) 12%, transparent); overflow: hidden; }
  .ports .bar i { display: block; height: 100%; width: var(--fill, 0%); background: var(--primary-color);
    border-radius: 2px; }
  .ports .switch { grid-area: 1 / 3 / 3; }
  .ports .asked .amps { color: var(--primary-text-color); font-weight: 500; }
  .ports .tripped .amps { color: var(--error-color, #e5383b); font-weight: 500; }
  button.switch { position: relative; width: 44px; min-height: 44px; padding: 0; background: none; }
  button.switch:hover { background: none; }
  button.switch::before { content: ""; position: absolute; inset: 11px 2px; border-radius: 11px;
    background: color-mix(in srgb, var(--primary-text-color) 26%, transparent); transition: background .15s; }
  button.switch::after { content: ""; position: absolute; left: 5px; top: 14px; width: 16px; height: 16px;
    border-radius: 50%; background: #fff; transition: transform .15s; }
  button.switch[aria-checked="true"]::before { background: var(--primary-color); }
  button.switch[aria-checked="true"]::after { transform: translateX(18px); }
  .timing { display: flex; flex-wrap: wrap; gap: 8px; }
  .psatimes { display: flex; padding: 4px; gap: 4px; border-radius: 14px; background: var(--secondary-background-color); }
  .psatimes button { flex: 1; min-height: 40px; background: none; }
  .psatimes button[aria-pressed="true"] { background: var(--ha-card-background, var(--card-background-color)); color: var(--primary-text-color);
    box-shadow: 0 1px 3px rgba(0, 0, 0, .25); font-weight: 500; }
  .source { display: grid; grid-template-columns: 26px 1fr; align-items: center; gap: 0 10px; margin-top: 4px; font-size: 15px; line-height: 1.35; }
  .source .logo { grid-row: 1 / 3; }
  .source > span:last-child { grid-column: 2; font-size: 14px; color: var(--secondary-text-color); }
  .psas { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 8px; }
  .psas:empty { display: none; }
  .psas button { display: grid; align-content: center; justify-content: start; gap: 2px; min-height: 58px; padding: 8px 12px; text-align: left; line-height: 1.25; }
  .psas button > span { overflow-wrap: anywhere; }
  .psas small { font-size: 13px; font-weight: 400; opacity: .8; }
  .psas button.on { background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .psas button.on small, .psas button.on:disabled { opacity: 1; }
  .block-psa .fields p, .block-help .fields p { margin: 0; }
  .block-psa .fields p a { color: var(--primary-color); }
  .links { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 0 12px; margin-bottom: 14px; }
  .links a, .steps a { color: var(--primary-color); text-decoration: none; }
  .links a:hover, .steps a:hover { text-decoration: underline; }
  .links a { display: flex; align-items: center; min-height: 40px; font-size: 15px; }
  .field textarea { box-sizing: border-box; width: 100%; padding: 10px 12px; border: 1px solid var(--divider-color);
    border-radius: 12px; font: inherit; font-size: 16px; line-height: 1.4; resize: vertical;
    color: var(--primary-text-color); background: var(--card-background-color, #fff); }
  .field textarea::placeholder { color: var(--secondary-text-color); opacity: 1; }
  .steps { margin: 0; padding: 0 0 0 22px; display: grid; gap: 12px; font-size: 15px; }
  .steps li::marker { font-weight: 500; color: var(--secondary-text-color); }
  .steps small { display: block; font-size: 13px; color: var(--secondary-text-color); overflow-wrap: anywhere; }
  .steps a { font-weight: 500; }
  .block-help pre { margin: 0; padding: 10px; font-size: 12px; line-height: 1.4; white-space: pre-wrap;
    overflow-wrap: anywhere; border: 1px solid var(--divider-color); border-radius: 12px; }
  .block-effects .fields p { margin: 0; }
  .found { display: grid; gap: 4px; margin-bottom: 14px; padding: 12px 14px; border-radius: 12px; font-size: 14px; line-height: 1.4;
    background: color-mix(in srgb, var(--primary-color) 10%, transparent); }
  .found b { font-weight: 500; }
  .found p { margin: 0; color: var(--secondary-text-color); }
  .found ul, .moments { list-style: none; margin: 0; padding: 0; }
  .found li { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 8px 0; }
  .found li:last-child { padding-bottom: 0; }
  .found li > span { flex: 1 1 150px; min-width: 0; overflow-wrap: anywhere; }
  .found small, .moments small { display: block; font-size: 13px; color: var(--secondary-text-color); }
  .found li > div { display: flex; gap: 8px; margin-left: auto; }
  .found li button { min-height: 40px; padding: 0 14px; font-size: 14px; }
  .moments { display: grid; gap: 8px; }
  .moments:empty { display: none; }
  .moments li { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; gap: 4px; align-items: center; min-height: 44px; font-size: 14px; overflow-wrap: anywhere; }
  .fields h4 { margin: 4px 0 0; font-size: 14px; font-weight: 500; }
  .device { display: grid; gap: 10px; padding: 14px 0; border-top: 1px solid var(--divider-color); }
  .device:first-child { padding-top: 0; border-top: 0; }
  .device .head { display: flex; gap: 12px; align-items: center; }
  .device .head ha-icon { flex: none; color: var(--secondary-text-color); }
  .device.running .head ha-icon { color: var(--primary-color); }
  .device .head span { display: block; font-size: 16px; font-weight: 500; overflow-wrap: anywhere; }
  .device .head small { display: block; font-size: 13px; line-height: 1.4; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
  .device .head small.bad { color: var(--error-color, #e5383b); }
  .device .runs { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .device .runs > span { font-size: 14px; color: var(--secondary-text-color); }
  .device .runs button { flex: 1 1 52px; padding: 0 6px; white-space: nowrap; }
  .device .runs .stop { flex-basis: 100%; background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .psaname { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; align-items: end; }
  .timing > .choices { display: flex; gap: 8px; flex: 2 1 240px; }
  .timing button { flex: 1 1 116px; white-space: nowrap; }
  .changed { display: grid; gap: 6px; padding: 10px 12px; border-radius: 10px;
    background: color-mix(in srgb, var(--primary-color) 12%, transparent); }
  .changed > div { display: flex; gap: 10px; align-items: center; }
  .changed ha-icon { --mdc-icon-size: 20px; flex: none; color: var(--primary-color); }
  .block-timing p { margin: 0; font-size: 14px; }
  .skipped { display: grid; gap: 8px; }
  .skipped > div { display: flex; gap: 12px; align-items: center; }
  .skipped p { flex: 1; margin: 0; }
  .skipped .failed { color: var(--error-color, #e5383b); }
  .moves.gone li { grid-template-columns: 30px 1fr auto; }
  .check { display: grid; grid-template-columns: 10px 1fr auto; gap: 2px 12px; align-items: center;
    font-size: 14px; line-height: 1.4; color: var(--secondary-text-color); }
  .check b { font-weight: 500; color: var(--primary-text-color); }
  .check ul { grid-column: 2 / -1; list-style: none; margin: 0; padding: 0; color: var(--primary-text-color); }
  .check ul:empty { display: none; }
  .check .note { color: var(--secondary-text-color); }
  .lamp.none { background: color-mix(in srgb, var(--primary-text-color) 26%, transparent); }
  .plain { min-width: 0; }
  .plain summary { min-height: 44px; gap: 10px; font-size: 14px; font-weight: 400; line-height: 1.35;
    color: var(--secondary-text-color); }
  .plain summary b { font-weight: 500; color: var(--primary-text-color); overflow-wrap: anywhere; }
  .plain summary::after { flex: none; }
  .plain.bare summary { cursor: default; }
  .plain.bare summary::after { display: none; }
  .list { list-style: none; margin: 0; padding: 2px 0 8px; display: grid; gap: 2px; font-size: 14px;
    max-height: 340px; overflow-y: auto; color: var(--primary-text-color); }
  .list li { display: grid; grid-template-columns: 1fr auto; gap: 0 12px; padding: 5px 0; line-height: 1.35; }
  .list li > span:last-child { color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
  .wait .list li { display: flex; align-items: center; min-height: 32px; }
  .wait .list li > div { flex: 1; min-width: 0; }
  .cover { position: relative; flex: none; display: grid; place-items: center; width: 36px; height: 36px;
    border-radius: 6px; overflow: hidden; --mdc-icon-size: 18px; color: var(--secondary-text-color);
    background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); }
  .cover .art { position: absolute; inset: 0; width: 100%; height: 100%; }
  .list li.past { opacity: .5; }
  .list li.current { font-weight: 600; }
  .list small { font-size: 13px; font-weight: 400; color: var(--secondary-text-color); display: block; }
  .logs { display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; }
  .logs p { margin: 0; }
  .logs .repeat { font-size: 14px; }
  .logs a { margin-left: auto; padding: 10px 0; font-size: 14px; color: var(--primary-color); }
  .log { max-height: 420px; padding: 0; gap: 0; }
  .log:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; border-radius: 6px; }
  .log li { grid-template-columns: 10px 1fr auto; padding: 6px 4px 6px 0; overflow-wrap: anywhere; }
  .log li .lamp { margin-top: 2px; }
  .log li .lamp.none { width: 6px; height: 6px; margin: 6px 2px 0; border-radius: 50%; }
  .log time { color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
  .log .day { display: block; padding: 10px 0 4px; font-size: 13px; color: var(--secondary-text-color); }
  .log .day:first-child { padding-top: 0; }
  .nights { display: grid; grid-template-columns: minmax(0, 1fr); }
  .night + .night { border-top: 1px solid var(--divider-color); }
  .night summary { min-height: 48px; gap: 10px; font-size: 14px; line-height: 1.35; }
  .night summary b { font-weight: 500; font-size: 15px; }
  .night summary > div { flex: 1; min-width: 0; padding: 6px 0; }
  .night summary small { display: block; font-size: 13px; font-weight: 400; color: var(--secondary-text-color); }
  .night summary .count { flex: none; font-size: 13px; font-weight: 500; }
  .night summary .count:empty { display: none; }
  .night summary .count::before { content: ""; display: inline-block; width: 8px; height: 8px; margin-right: 6px;
    border-radius: 50%; background: var(--warning-color, #f5a623); }
  .night summary::after { flex: none; }
  .night .list { max-height: none; }
  .sky { display: flex; align-items: center; gap: 14px; }
  .sky ha-icon { flex: none; --mdc-icon-size: 34px; color: var(--secondary-text-color); }
  .sky p { margin: 0; font-size: 14px; line-height: 1.45; color: var(--secondary-text-color); white-space: pre-line; }
  .switches { list-style: none; margin: 0; padding: 0; }
  .more .choices { grid-template-columns: 1fr 1fr; }
  .wait { display: grid; gap: 2px; }
  .wait p { margin: 0; font-size: 13px; color: var(--secondary-text-color); }
  .wait .list { max-height: 240px; padding: 0; }
  .switches li { display: grid; grid-template-columns: 1fr auto; align-items: center; min-height: 44px; font-size: 15px; }
  button.camera { display: block; width: 100%; padding: 0; background: none; font-size: 13px; font-weight: 400;
    color: var(--secondary-text-color); text-align: left; }
  button.camera:hover { background: none; }
  button.camera img { display: block; width: 100%; border-radius: 12px; }
  button.camera span { display: block; padding: 6px 2px 0; }
  summary { min-height: 40px; display: flex; align-items: center; cursor: pointer;
    font-size: 15px; font-weight: 500; list-style: none; color: var(--primary-text-color); }
  summary::-webkit-details-marker { display: none; }
  summary::after { content: ""; margin: -4px 6px 0 auto; width: 7px; height: 7px;
    border: solid var(--secondary-text-color); border-width: 0 2px 2px 0; transform: rotate(45deg); }
  details[open] summary::after { transform: rotate(225deg); margin-top: 4px; }
  .test { display: grid; gap: 10px; }
  .test p { margin: 0; }
  .fields { display: grid; gap: 10px; }
  .fields:empty { display: none; }
  .field { display: grid; gap: 4px; min-width: 0; font-size: 14px; color: var(--secondary-text-color); }
  .field.inline { grid-template-columns: 1fr auto; align-items: center; }
  .field small { font-size: 13px; grid-column: 1 / -1; }
  .field input:not([type="checkbox"]) { box-sizing: border-box; width: 100%; min-height: 44px;
    padding: 0 12px; border: 1px solid var(--divider-color); border-radius: 12px; font: inherit;
    font-size: 16px; color: var(--primary-text-color); background: var(--card-background-color, #fff); }
  .field input[type="color"] { width: 72px; padding: 5px; }
  .many { max-height: 220px; overflow-y: auto; border: 1px solid var(--divider-color);
    border-radius: 12px; padding: 4px 12px; }
  .many label { display: flex; align-items: center; gap: 10px; min-height: 36px; font-size: 15px;
    color: var(--primary-text-color); }
  .many input { width: 18px; height: 18px; margin: 0; accent-color: var(--primary-color); }
  .result { font-size: 14px; white-space: pre-wrap; overflow-wrap: anywhere; max-height: 240px;
    overflow-y: auto; color: var(--primary-text-color); }
  .result:empty { display: none; }
  .result.failed, .longer .failed, .block-timing .failed, .block-psa .failed, .block-effects .failed, .block-help .failed { color: var(--error-color, #e5383b); }
  [hidden] { display: none !important; }
  @media (prefers-reduced-motion: reduce) {
    .head .glow { animation: none; opacity: .8; }
    .glass, .glow, button.switch::before, button.switch::after { transition: none; }
  }
`;

// The version comes with the address of this file.
const VERSION = new URL(import.meta.url).searchParams.get("v") ?? "unknown";

// What went wrong in this file since the page was loaded, for a report
const ERRORS = [];
window.addEventListener("error", ({ message, filename, lineno }) => {
  if (!filename?.includes("fpp-card.js") || ERRORS.length >= 20) return;
  const text = `${message} (line ${lineno})`.slice(0, 300);
  if (!ERRORS.includes(text)) ERRORS.push(text);
});

const MEMORIES = 20; // cards that a browser remembers

/** Tells cards of the same player apart: by the page they are on, and by their settings. */
function markOf(config) {
  let mark = 5381;
  for (const letter of `${location.pathname} ${JSON.stringify(config)}`) mark = (mark * 33 + letter.codePointAt(0)) % 4294967296;
  return mark.toString(36);
}

/** What this browser remembers of a card. A new or changed one starts like the last one that was used. */
function recall(key, config) {
  try {
    const known = JSON.parse(localStorage.getItem(key)) ?? {};
    const mark = markOf(config);
    return known.cards?.find(([one]) => one === mark)?.[1] ?? known;
  } catch {
    return {}; // Then everything is as usual.
  }
}

function remember(key, config, state) {
  try {
    const mark = markOf(config);
    const others = (JSON.parse(localStorage.getItem(key))?.cards ?? []).filter(([one]) => one !== mark);
    const cards = [[mark, state], ...others].slice(0, MEMORIES);
    localStorage.setItem(key, JSON.stringify({ ...state, cards }));
  } catch {
    // Private windows can refuse. Then it is only until the page is loaded again.
  }
}

/** The browser and the system, without the rest of what browsers say. */
function browserName() {
  const agent = navigator.userAgent;
  const system = /Android [\d.]+|(?:iPhone|iPad).*? OS [\d_]+|Windows|Mac OS X|CrOS|Linux/.exec(agent)?.[0] ?? "unknown";
  const name = /(?:Firefox|FxiOS|Edg|EdgiOS|OPR|SamsungBrowser|CriOS|Chrome|Version)\/\d+/g;
  const found = [...agent.matchAll(name)].map(([one]) => one.replace("Version/", "Safari/"));
  // Others call themselves Chrome, too.
  const best = found.find((one) => !one.startsWith("Chrome")) ?? found[0] ?? "unknown";
  const app = /Home ?Assistant\/[\d.]+/.exec(agent)?.[0];
  return [app, best, system.replace(/^(iPhone|iPad).* OS /, "$1 ").replaceAll("_", ".")].filter(Boolean).join(", ");
}

/** Home Assistant only loads its form together with one of its own editors. */
async function loadForm() {
  if (customElements.get("ha-form")) return;
  const { createCardElement } = await window.loadCardHelpers();
  await createCardElement({ type: "entities", entities: [] }).constructor.getConfigElement();
}

class FppCard extends HTMLElement {
  static getStubConfig(hass) {
    const entity = findPlayer(hass);
    return entity ? { entity } : {};
  }

  static async getConfigElement() {
    await loadForm();
    return document.createElement("fpp-card-editor");
  }

  setConfig(config) {
    if (config.entity && !String(config.entity).startsWith("media_player.")) {
      throw new Error("Choose the media player of an FPP controller");
    }
    const before = this._config && this._memory;
    this._given = config;
    this._config = modernize(config);
    const { power, automations, cameras, sensors, weather } = this._config;
    this._picked = [...power, ...automations, ...cameras, ...sensors, weather].filter(Boolean);
    this._watchExtras();
    // Not while someone changes its settings
    if (before !== this._memory) this._opened = this._remembered();
    if (!this._refs) this._build();
    this._arrangement = undefined;
    if (this._hass) this._update();
  }

  /** Also follow what is not part of a controller. */
  _watchExtras() {
    const outlets = Object.values(this._power ?? {}).flatMap((one) => 
      [
        one,
        ...one.receivers,
        ...(one.things ?? []),
        ...(one.effects ?? []),
        ...(one.boards ?? []),
        ...(one.others ?? []).flatMap((other) => [other, ...(other.receivers ?? [])]),
      ].map(({ outlet }) => outlet),
    );
    this._boards = this._findBoards();
    this._others = this._findOthers();
    this._extras = [
      ...this._picked,
      ...outlets.filter((id) => id && id !== ALWAYS),
      ...this._boards.flatMap(({ all }) => all),
    ];
  }

  getCardSize() {
    return 8;
  }

  getGridOptions() {
    // In a wide section, use all of it.
    return { columns: "full", min_columns: 6, rows: "auto" };
  }

  set hass(hass) {
    const old = this._hass;
    this._hass = hass;
    if (!this._config) return;
    if (!old || old.entities !== hass.entities || old.devices !== hass.devices) {
      this._controllers = findControllers(hass);
      this._watched = this._controllers.flatMap(({ ids, sensors, ports, presets, plugins }) => [
        ...Object.values(ids),
        ...sensors,
        ...ports,
        ...presets,
        ...plugins,
      ]);
      this._wled = findWled(hass);
      this._watchExtras();
    } else if (
      old.locale === hass.locale &&
      [...this._watched, ...this._extras].every((id) => old.states[id] === hass.states[id])
    ) {
      return;
    }
    this._followPower();
    this._update();
  }

  connectedCallback() {
    this._observer ??= new ResizeObserver((entries) => {
      for (const { target, contentRect } of entries) {
        if (target === this._refs.page) {
          this._width = contentRect.width;
          this._arrange();
        } else {
          this._strand.resize(contentRect.width);
          this._tick();
        }
      }
    });
    this._observe();
    this._timer = setInterval(() => this._tick(), 1000);
    if (this._hass && this._config) {
      this._followPower();
      this._update();
    }
  }

  disconnectedCallback() {
    this._observer?.disconnect();
    clearInterval(this._timer);
    clearTimeout(this._queueTimer);
    clearTimeout(this._libraryTimer);
    this._followForecast(undefined);
    this._followLogs();
    this._followHistory();
    this._followPsas();
    this._followEffects();
    this._followDaylight();
    this._followAlerts();
    this._followPower();
  }

  // Building the page, once

  _build() {
    const root = this.attachShadow({ mode: "open" });
    this._strand = new Strand();
    const refs = {};
    const ref = (name, node) => (refs[name] = node);
    const pick = (name, label, onchange) =>
      el("label", { className: "pick" }, ref(name, el("select", { "aria-label": label, onchange })));
    const icon = (name, label, mdi, onclick, extra = "") =>
      ref(
        name,
        el(
          "button",
          { className: `icon ${extra}`, title: label, "aria-label": label, onclick },
          el("ha-icon", { icon: mdi }),
        ),
      );
    const level = (name, label, apply, slide = "") => {
      const output = ref(`${name}Value`, el("output"));
      const input = el("input", {
        type: "range",
        "aria-label": label,
        oninput: () => showLevel(input, output),
        onchange: () => {
          this._held = undefined;
          apply(Number(input.value));
        },
        // A state update must not move the handle from under the finger.
        onpointerdown: () => (this._held = input),
        onpointerup: () => (this._held = undefined),
      });
      ref(name, input);
      return ref(`${name}Row`, el("div", { className: `level ${slide}` }, el("span", {}, label), output, input));
    };

    // A tile with a title that opens and closes it
    this._blocks = {};
    const block = (name, ...parts) => {
      // Something that also shows while it is closed
      const glance = parts.filter((part) => part === refs.expected);
      const body = el("div", { className: "body" }, ...parts.filter((part) => !glance.includes(part)));
      const built = (this._blocks[name] = { body });
      if (name === "show") {
        built.node = el("ha-card", { className: `block-${name}` }, body);
        return;
      }
      built.label = el("span", {}, BLOCKS[name]);
      built.summary = el("span");
      built.title = el(
        "button",
        { className: "title", type: "button", onclick: () => this._open(name, body.hidden) },
        built.label,
        built.summary,
      );
      built.node = el("ha-card", { className: `block-${name}` }, el("h3", {}, built.title), ...glance, body);
    };

    const now = el(
      "div",
      { className: "now" },
      el("div", { className: "top" }, ref("name", el("span")), ref("state", el("span"))),
      el(
        "div",
        { className: "song" },
        ref("art", artwork()),
        el("div", {}, ref("title", el("h2")), ref("detail", el("p", { className: "muted" }))),
      ),
    );
    const strand = el(
      "div",
      {},
      ref("strandBox", el("div", { role: "progressbar" }, this._strand.svg)),
      ref(
        "times",
        el("div", { className: "times muted" }, ref("elapsed", el("span")), ref("length", el("span"))),
      ),
    );
    const transport = ref(
      "transport",
      el(
        "div",
        { className: "row transport" },
        icon("previous", "Previous item", "mdi:skip-previous", () => this._player("media_previous_track")),
        icon("play", "Play", "mdi:play", () => this._playPause(), "main"),
        icon("next", "Next item", "mdi:skip-next", () => this._player("media_next_track")),
        ref(
          "stop",
          el(
            "button",
            {
              className: "grow",
              "aria-expanded": "false",
              onclick: () => this._toggleStop(refs.stopChoices.hidden),
            },
            "Stop",
          ),
        ),
      ),
    );
    const stopChoice = (when, label) =>
      el("button", { onclick: () => this._stop(when) }, label);
    const stopChoices = ref(
      "stopChoices",
      el(
        "div",
        { className: "choices", hidden: true },
        stopChoice("after_item", "After this item"),
        stopChoice("after_loop", "After this loop"),
        stopChoice("now", "Right now"),
      ),
    );
    // Something to read, with more below it
    const fold = (name) =>
      ref(
        name,
        el(
          "details",
          { className: "plain" },
          el("summary", {}, ref(`${name}Text`, el("span"))),
          ref(`${name}List`, el("ul", { className: "list" })),
        ),
      );
    const queue = fold("queue");
    const next = fold("shows");
    // The shows that start or end at another time than usual, for once
    const changed = ref("changed", el("div", { className: "changed", role: "status", hidden: true }));
    // One tap for a longer show, or none at all
    const quick = ref(
      "timing",
      el(
        "div",
        { className: "timing" },
        ref(
          "longer",
          el(
            "span",
            { className: "choices" },
            ...EXTEND.map((minutes) =>
              el("button", { "aria-label": `Extend by ${minutes} minutes`, onclick: () => this._extend(minutes) }, `Extend ${minutes} mins`),
            ),
          ),
        ),
        ref(
          "skip",
          el("button", { "aria-expanded": "false", onclick: () => this._toggleSkip(refs.skipBox.hidden) }, "Skip next show"),
        ),
      ),
    );
    const timingText = ref("timingText", el("p", { role: "status", hidden: true }));
    // Another start or end, and everything that moves with them
    const time = (name, label) =>
      el(
        "div",
        { className: "when" },
        el(
          "label",
          {},
          label,
          ref(`${name}At`, el("input", { type: "time", onchange: () => this._chooseTime(name) })),
        ),
        el(
          "div",
          { className: "minutes", role: "group", "aria-label": `${label}, in minutes from the usual time` },
          ref(
            `${name}Less`,
            el("button", { type: "button", "aria-label": `${STEP} minutes earlier`, onclick: () => this._stepTime(name, -STEP) },
              el("ha-icon", { icon: "mdi:minus" })),
          ),
          ref(
            `${name}By`,
            el("input", {
              type: "number",
              step: "1",
              "aria-label": `${label}, minutes later than usual`,
              onchange: () => this._chooseMinutes(name),
            }),
          ),
          ref(
            `${name}More`,
            el("button", { type: "button", "aria-label": `${STEP} minutes later`, onclick: () => this._stepTime(name, STEP) },
              el("ha-icon", { icon: "mdi:plus" })),
          ),
        ),
        ref(`${name}Usual`, el("small")),
      );
    const timesBox = ref(
      "timesBox",
      el(
        "div",
        { className: "linked" },
        ref(
          "timesButton",
          el(
            "button",
            { type: "button", className: "expand", "aria-expanded": "false", onclick: () => this._toggleTimes(refs.timesForm.hidden) },
            el("span", {}, "Start and end"),
            ref("timesNow", el("span")),
          ),
        ),
        ref(
          "timesForm",
          el(
            "div",
            { className: "longer times", hidden: true },
            el("div", { className: "both" }, time("start", "Start"), time("end", "End")),
            ref("timesText", el("p", { role: "status", hidden: true })),
            ref("timesList", el("ul", { className: "moves", hidden: true })),
            ref("timesHint", el("p", { className: "muted", hidden: true })),
            ref(
              "timesLastingBox",
              el(
                "label",
                { className: "lasting" },
                ref("timesLasting", el("input", { type: "checkbox", onchange: () => this._previewTimes() })),
                "Make this change permanent",
              ),
            ),
            ref("timesNote", el("p", { className: "muted", hidden: true })),
            el(
              "div",
              { className: "row" },
              ref("timesDo", el("button", { className: "grow main", hidden: true, onclick: () => this._changeTimes() }, "Change the times")),
              ref("timesUndo", el("button", { className: "grow", hidden: true, onclick: () => this._usualTimes() }, "Back to usual")),
            ),
          ),
        ),
      ),
    );
    // The shows that do not play, each with a way back
    const skipped = ref("skipped", el("div", { className: "skipped", role: "status", hidden: true }));
    const skipBox = ref(
      "skipBox",
      el(
        "div",
        { className: "longer", hidden: true },
        ref("skipText", el("p", { role: "status", hidden: true })),
        ref("skipMoves", el("ul", { className: "moves gone", hidden: true })),
        ref("skipHint", el("p", { className: "muted", hidden: true })),
        ref("skipDo", el("button", { className: "main", hidden: true, onclick: () => this._skipShow() })),
      ),
    );
    const check = ref(
      "check",
      el(
        "div",
        { className: "check" },
        ref("checkLamp", el("span", { className: "lamp" })),
        ref("checkText", el("span", { role: "status" })),
        ref(
          "checkButton",
          el(
            "button",
            {
              onclick: () => this._call("button", "press", this._main?.ids["button.check_show"]),
            },
            "Check now",
          ),
        ),
        ref("checkList", el("ul")),
      ),
    );
    const songs = ref(
      "songs",
      el(
        "div",
        { className: "linked", hidden: true },
        ref(
          "songsButton",
          el(
            "button",
            { type: "button", className: "expand", "aria-expanded": "false", onclick: () => this._toggleSongs() },
            el("span", {}, "Songs with a variable bitrate"),
            ref("songsCount", el("span")),
          ),
        ),
        ref(
          "songsBox",
          el(
            "div",
            { className: "linked", hidden: true },
            el(
              "p",
              {},
              "In such an MP3 file, a place in the song is only an estimate, so the lights may not match the music. " +
                "Convert them to a constant bitrate, and upload them to FPP again. ",
              el("a", { href: VARIABLE_HELP, target: "_blank", rel: "noreferrer" }, "How to do that"),
            ),
            ref("songsList", el("ul", { className: "newer" })),
            ref("songsError", el("p", { className: "failed", role: "alert", hidden: true })),
          ),
        ),
      ),
    );
    const presets = ref("presets", el("div", { className: "choices" }));
    const sky = ref(
      "sky",
      el("div", { className: "sky" }, ref("skyIcon", el("ha-icon")), ref("skyText", el("p"))),
    );
    const start = ref(
      "start",
      el(
        "div",
        { className: "starter" },
        pick("playlist", "Playlist or sequence", () => {
          this._playlist = refs.playlist.value;
        }),
        el(
          "div",
          { className: "row" },
          el(
            "div",
            { className: "repeat" },
            el("span", {}, "Repeat"),
            ref("repeat", toggle("Repeat", () => this._toggleRepeat())),
          ),
          ref("startButton", el("button", { onclick: () => this._start() }, "Start")),
        ),
      ),
    );
    // How the controllers go together, for the volume and for the brightness
    const linked = (name) =>
      el(
        "div",
        { className: "linked" },
        ref(
          `link_${name}_field`,
          el("label", { className: "field", hidden: true }, "Link the controllers",
            pick(`link_${name}`, `Link the ${name} of the controllers`, () => this._chooseLink(`link_${name}`))),
        ),
        ref(`link_${name}_text`, el("p", { className: "muted", role: "status" })),
      );
    level("volume", "Volume", (value) => this._setVolume(this._main, value), "slide");
    level(
      "brightness",
      "Brightness",
      (value) => this._call("number", "set_value", this._levelOf(this._main)?.entity_id, { value }),
      "slide",
    );
    refs.brightness.max = 200;
    block(
      "test",
      el(
        "div",
        { className: "test" },
        ref("testControllerBox", pick("testController", "Controller to test", () => {
          this._testId = refs.testController.value;
          this._update();
        })),
        el(
          "div",
          { className: "row" },
          icon("testPrevious", "Previous lights", "mdi:chevron-left", () => this._stepTest(-1)),
          el("div", { className: "grow" }, pick("testLights", "Lights to test", () =>
            this._setTest("test_lights", refs.testLights.value),
          )),
          icon("testNext", "Next lights", "mdi:chevron-right", () => this._stepTest(1)),
        ),
        pick("testPattern", "Pattern", () => this._setTest("test_pattern", refs.testPattern.value)),
        level("testBrightness", "Test brightness", (value) =>
          this._call("number", "set_value", this._tested?.ids["number.test_brightness"], { value }),
        ),
        ref("testToggle", el("button", { onclick: () => this._toggleTest() }, "Start test")),
      ),
    );
    refs.testBrightness.min = 1;
    block(
      "commands",
      el(
        "div",
        { className: "test" },
        ref("runControllerBox", pick("runController", "Controller to run it on", () => {
          this._runId = refs.runController.value;
          this._update();
        })),
        pick("command", "Command", () => this._chooseCommand(refs.command.value)),
        ref("commandInfo", el("p", { className: "muted", hidden: true })),
        ref("fields", el("div", { className: "fields" })),
        ref("extraFields", el("div", { className: "fields" })),
        ref("runButton", el("button", { disabled: true, onclick: () => this._runCommand() }, "Run")),
        ref("result", el("p", { className: "result", role: "status" })),
      ),
    );
    block(
      "history",
      el(
        "div",
        { className: "logs" },
        ref("historyText", el("p", { className: "muted", role: "status" })),
        ref("nights", el("div", { className: "nights" })),
        ref("historyMore", el("button", { onclick: () => {
          this._nights = (this._nights ?? NIGHTS) + 2 * NIGHTS;
          this._showHistory();
        } }, "Show earlier")),
        ref("most", el("details", { className: "night" }, el("summary", {}, "Most played this season"), el("ol", { className: "list" }))),
        ref("seasonAsk", el("button", { type: "button", onclick: () => this._askSeason(true) }, "Reset season")),
        ref(
          "seasonBox",
          el(
            "div",
            { className: "cut", hidden: true },
            ref("seasonText", el("p", { role: "alert" })),
            el(
              "div",
              { className: "row" },
              el("button", { type: "button", className: "grow danger", onclick: () => this._startSeason() }, "Reset season"),
              el("button", { type: "button", className: "grow", onclick: () => this._askSeason(false) }, "Cancel"),
            ),
          ),
        ),
      ),
    );
    block(
      "logs",
      el(
        "div",
        { className: "logs" },
        el(
          "div",
          { className: "row" },
          el("div", { className: "grow" }, pick("logSource", "Logs to show", () => this._chooseLogs())),
          el(
            "div",
            { className: "repeat" },
            el("span", {}, "Only problems"),
            ref("logProblems", toggle("Only problems", ({ currentTarget }) => {
              const on = currentTarget.getAttribute("aria-checked") !== "true";
              currentTarget.setAttribute("aria-checked", String(on));
              this._chooseLogs();
            })),
          ),
        ),
        ref("logList", el("ul", { className: "list log", tabIndex: 0, "aria-label": "Logs" })),
        ref("logEmpty", el("p", { className: "muted" })),
        el(
          "div",
          { className: "row" },
          ref("logEarlier", el("button", { className: "grow", onclick: () => {
            this._logsEarlier = !this._logsEarlier;
            this._showLogs();
          } })),
          ref("logFiles", el("a", { target: "_blank", rel: "noreferrer" }, "All logs in FPP")),
        ),
      ),
    );
    block(
      "show",
      now,
      strand,
      queue,
      ref("errors", el("ul", { className: "errors", "aria-label": "Problems" })),
    );
    block("play", transport, stopChoices, start, presets);
    this._buildPsas(ref, pick, block);
    this._buildEffects(ref, block);
    this._buildHelp(ref, block);
    block("timing", changed, quick, skipBox, timingText, next, skipped, timesBox);
    this._buildCheck(ref, toggle, block, check, songs);
    // One heading for each kind, with how they are doing next to it
    const section = (name, title, ...parts) =>
      ref(
        `${name}Section`,
        el(
          "section",
          {},
          el("h4", {}, el("span", {}, title), ref(`${name}Count`, el("span"))),
          ...parts,
        ),
      );
    block("volume", refs.volumeRow, linked("volume"));
    this._buildDaylight(ref, pick, toggle, (...parts) =>
      block("brightness", refs.brightnessRow, linked("brightness"), section("daylight", "Brightness by daylight", ...parts)),
    );
    this._buildAlerts(ref, toggle, block, sky);
    block(
      "entities",
      section(
        "outlets",
        "Controller power",
        ref("outlets", el("div", { className: "tiles" })),
        ref(
          "cutBox",
          el(
            "div",
            { className: "cut", hidden: true },
            ref("cutText", el("p", { role: "alert" })),
            el("button", { type: "button", className: "main", onclick: () => this._shutDown() }, "Shut down, then turn off"),
            el(
              "div",
              { className: "row" },
              el("button", { type: "button", className: "grow danger", onclick: () => this._cutPower() }, "Turn off anyway"),
              el("button", { type: "button", className: "grow", onclick: () => this._dismissCut() }, "Cancel"),
            ),
          ),
        ),
        ref(
          "outletBox",
          el(
            "div",
            { className: "linked" },
            ref(
              "outletButton",
              el(
                "button",
                { type: "button", className: "expand", "aria-expanded": "false", onclick: () => this._toggleOutlets() },
                el("span", {}, "Outlet assignments"),
                ref("outletKnown", el("span")),
              ),
            ),
            ref(
              "outletForm",
              el(
                "div",
                { className: "fields", hidden: true },
                ref("outletFields", el("div", { className: "fields" })),
                el(
                  "p",
                  { className: "muted" },
                  "While its outlet is off, a controller is off on purpose, and not a problem. A receiver cannot tell " +
                    "whether it has power, so its outlet does. The same goes for what you set up under Effects. Something else is what FPP knows nothing about, such as an FM transmitter. " +
                    "An outlet that is not listed: add it under Outlets and switches in the settings of this card.",
                ),
                ref("outletError", el("p", { className: "failed", role: "alert", hidden: true })),
                ref("thingAdd", el("button", { type: "button", onclick: () => this._editThing({}) }, "Add something else")),
                ref(
                  "thingForm",
                  el(
                    "form",
                    { className: "fields thing", hidden: true, onsubmit: (event) => this._saveThing(event) },
                    el(
                      "label",
                      { className: "field" },
                      "Name",
                      ref("thingName", el("input", { type: "text", maxLength: 60, required: true, placeholder: "FM transmitter" })),
                    ),
                    el(
                      "label",
                      { className: "field" },
                      "Outlet",
                      el("span", { className: "pick" }, ref("thingOutlet", el("select"))),
                    ),
                    el(
                      "label",
                      { className: "lasting" },
                      ref("thingNeeded", el("input", { type: "checkbox" })),
                      el("span", {}, "The show needs it", el("small", {}, "You hear about it when its outlet is off")),
                    ),
                    el(
                      "div",
                      { className: "row" },
                      el("button", { className: "grow main" }, "Save"),
                      ref("thingRemove", el("button", { type: "button", className: "grow", onclick: () => this._changeThing(null) }, "Remove")),
                      el("button", { type: "button", className: "grow", onclick: () => this._editThing(undefined) }, "Cancel"),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
      section("switches", "Outlets and switches", ref("switches", el("div", { className: "tiles" }))),
      section("automations", "Automations", ref("automations", el("ul", { className: "automations" }))),
    );
    block("sensors", ref("sensors", el("div", { className: "tiles sensors" })));
    block("cameras", ref("cameras", el("div", { className: "cameras" })));
    block(
      "controllers",
      ref("controllers", el("ul", { className: "controllers" })),
      ref(
        "wledBox",
        el(
          "div",
          { className: "linked wled", hidden: true },
          ref(
            "wledButton",
            el(
              "button",
              { type: "button", className: "expand", "aria-expanded": "false", onclick: () => this._toggleWled() },
              el("span", {}, "Add a WLED board"),
            ),
          ),
          ref(
            "wledForm",
            el(
              "div",
              { className: "fields", hidden: true },
              ref("wledFound", el("div", { className: "fields" })),
              el(
                "p",
                { className: "muted" },
                "These are the boards that Home Assistant knows. Add the ones that FPP sends your show to. The card and the " +
                  "check before the show then tell whether they are there. This also turns on their Wi-Fi sensor in Home Assistant.",
              ),
            ),
          ),
          ref("wledError", el("p", { className: "failed", role: "alert", hidden: true })),
        ),
      ),
      ref(
        "otherBox",
        el(
          "div",
          { className: "linked wled", hidden: true },
          ref(
            "otherButton",
            el(
              "button",
              { type: "button", className: "expand", "aria-expanded": "false", onclick: () => this._toggleOther() },
              el("span", {}, "Add another kind of controller"),
            ),
          ),
          ref(
            "otherForm",
            el(
              "div",
              { className: "fields", hidden: true },
              ref("otherFound", el("div", { className: "fields" })),
              el(
                "p",
                { className: "muted" },
                "These are the controllers without FPP that your player found, such as Falcon, Genius or Baldrick. Add the ones " +
                  "that it sends your show to. The card and the check before the show then tell whether they are there and fine.",
              ),
            ),
          ),
          ref("otherError", el("p", { className: "failed", role: "alert", hidden: true })),
        ),
      ),
    );
    block("plugins", ref("services", el("ul", { className: "controllers services" })));
    this._rows = new Map();
    this._boardRows = new Map();
    this._otherRows = new Map();
    this._services = new Map();
    this._tailscale = undefined;
    this._forms = {};
    this._refs = refs;
    this._arrangement = undefined;
    ref(
      "waiting",
      el(
        "ha-card",
        { className: "waiting", hidden: true, role: "region", "aria-label": "Controllers to add" },
        el("div", { className: "head" }, ref("waitingTitle", el("h3")), ref("waitingAll", el("button", { type: "button", onclick: () => this._answerAll() }, "Add all"))),
        ref("waitingText", el("p")),
        ref("waitingList", el("ul")),
        ref("waitingError", el("p", { className: "failed", role: "alert", hidden: true })),
      ),
    );
    root.append(el("style", {}, STYLE), ref("page", el("div", { className: "page" })));
    if (this.isConnected) this._observe();
  }

  _observe() {
    if (!this._refs || !this._observer) return;
    this._observer.observe(this._refs.strandBox);
    this._observer.observe(this._refs.page);
  }

  // The blocks

  /** Whether each block is open, as this browser remembers it. */
  _remembered() {
    const saved = recall(this._memory, this._given);
    return Object.fromEntries(
      Object.keys(BLOCKS).map((name) => [name, saved[name] ?? !CLOSED.includes(name)]),
    );
  }

  get _memory() {
    return `fpp-card/${this._config.entity ?? ""}`;
  }

  _open(name, open, lasting = true) {
    if (this._opened[name] === open) return;
    this._opened[name] = open;
    if (lasting) remember(this._memory, this._given, this._opened);
    this._showOpen(name);
    if (open && name === "commands") this._loadCommands();
    if (open && name === "cameras") this._tick();
    if (name === "logs") this._followLogs();
    if (name === "history") this._followHistory();
    if (open && name === "brightness") this._showDaylight();
    if (open && ["brightness", "volume"].includes(name)) this._askLinks();
    if (name === "alerts") this._showAlerts();
    if (open && name === "check") this._askCheckOptions();
  }

  _showOpen(name) {
    const { title, body } = this._blocks[name];
    if (!title) return;
    setHidden(body, !this._opened[name]);
    title.setAttribute("aria-expanded", String(this._opened[name]));
  }

  /** Say how a block is doing next to its title, also while it is closed. */
  _summarize(name, text, bad = false, { brief = false, icon = "" } = {}) {
    const { summary } = this._blocks[name];
    const key = JSON.stringify([text, icon]);
    if (summary.dataset.key !== key) {
      summary.dataset.key = key;
      summary.replaceChildren(...(icon ? [el("ha-icon", { icon })] : []), el("span", {}, text));
    }
    summary.classList.toggle("bad", bad);
    // With the block open, the same is below it.
    summary.classList.toggle("brief", brief);
  }

  /** Whether a block is in the settings and has something to show. */
  _offer(name, useful) {
    const shown = Boolean(useful) && this._config.blocks.includes(name);
    this._blocks[name].shown = shown;
    return shown;
  }

  /** Divide the blocks over as many columns as fit. */
  _arrange() {
    const { _refs: refs, _config: config } = this;
    const names = config.blocks.filter((name) => this._blocks[name].shown);
    const width = this._width ?? 0;
    const fit = Math.floor((width + GAP) / (COLUMN + GAP));
    const columns = Math.max(1, Math.min(fit, width < FOUR_COLUMNS ? 3 : 4, names.length));
    const key = JSON.stringify([columns, names]);
    if (key === this._arrangement) return;
    this._arrangement = key;

    // Only now, and with usual heights: opening something must not move others.
    const each = (width - (columns - 1) * GAP) / columns - 32;
    const rows = (count, least, height) => Math.ceil(count / Math.max(1, Math.floor(each / least))) * height;
    // Two next to each other, and the first one large if that leaves no gap
    const pictures = (count) => {
      const pair = Math.floor(count / 2);
      if (each < 410) return count * (each * 0.56 + 30);
      return pair * (each * 0.28 + 30) + (count - pair * 2) * (each * 0.56 + 30);
    };
    const heights = {
      show: 160,
      play: 190 + (config.presets && this._main?.presets.length ? 58 : 0),
      psa: Math.ceil((this._psas?.psas.length ?? 0) / 2) * 66 + 120,
      effects: this._listEffects().length * 190 + 60,
      timing: 150,
      volume: 134,
      brightness: 604,
      check: 420,
      alerts: 560,
      entities:
        (config.power.length ? rows(config.power.length, 144, 52) + 90 : 0) +
        (config.automations.length ? config.automations.length * 48 + 40 : 0),
      cameras: pictures(config.cameras.length),
      sensors: rows(config.sensors.length, 158, 66),
      controllers: refs.controllers.children.length * 44,
      plugins: refs.services.children.length * 44,
      test: 290,
      commands: 170,
      logs: 460,
      help: 330,
    };
    const places = spread(
      names.map((name) => 56 + (this._opened[name] ? heights[name] + 14 : 0)),
      columns,
    );
    const node = (name) => this._blocks[name].node;
    const focused = this.shadowRoot.activeElement;
    const grid = el(
      "div",
      { className: "columns" },
      ...Array.from({ length: columns }, (_, column) =>
        el(
          "div",
          { className: "column" },
          ...names.filter((_name, index) => places[index] === column).map(node),
        ),
      ),
    );
    grid.style.setProperty("--columns", columns);
    refs.page.replaceChildren(refs.waiting, grid);
    focused?.focus({ preventScroll: true });
  }

  /** Everything that is wrong, in one place. Each leads to where it is. */
  _updateErrors() {
    const { _refs: refs } = this;
    const errors = [];
    const main = this._main && this._state(this._main, "media_player.player");
    for (const { controller, item } of this._rows.values()) {
      if (!this._controllers.includes(controller)) continue;
      const player = this._state(controller, "media_player.player");
      const away = missing(player);
      const heard = this._heard(controller);
      // The title tells about the player. While it is off, the others usually are too.
      if ((controller === this._main && ((away && !heard) || player?.state === "off")) || (away && !heard && missing(main))) continue;
      const { level, problems } = this._problems(controller);
      if (controller === this._main && heard) problems.shift();
      errors.push(...problems.map((text) => ({ level, text: `${controller.name}: ${text}`, block: "controllers", item })));
    }
    for (const { board, item } of this._boardRows.values()) {
      if (!this._boards.includes(board)) continue;
      // While the player is off, the boards usually are too.
      if (missing(main) && this._isGone(board)) continue;
      const { level, problems } = this._boardProblems(board);
      errors.push(...problems.map((text) => ({ level, text: `${board.name}: ${text}`, block: "controllers", item })));
    }
    for (const { board, item } of this._otherRows.values()) {
      if (!this._others.includes(board) || !board.now) continue;
      const { level, problems } = this._otherProblems(board);
      errors.push(...problems.map((text) => ({ level, text: `${board.name}: ${text}`, block: "controllers", item })));
    }
    for (const { kind, controller, item, lamp, name } of this._services.values()) {
      if (!this._controllers.includes(controller)) continue;
      const state = this._state(controller, `binary_sensor.${kind}`);
      if (state?.state !== "off") continue;
      const { problems = [] } = state.attributes;
      const level = lamp.className.replace("lamp ", "");
      errors.push(
        ...(problems.length ? problems : ["Not connected"]).map((text) => ({
          level,
          text: text.includes(name.textContent) ? text : `${name.textContent}: ${text}`,
          block: "plugins",
          item,
        })),
      );
    }
    // Not being reachable from outside does not touch the show, so only what someone has to solve.
    for (const controller of this._controllers) {
      const state = this._state(controller, "binary_sensor.tailscale");
      const node = this._tailscale?.controllers.get(controller.id);
      if (!node || missing(state)) continue;
      errors.push(
        ...(state.attributes.problems ?? []).map((text) => ({
          level: "warn",
          text: `${controller.name}: ${text}`,
          block: "plugins",
          item: this._tailscale.item,
        })),
      );
    }
    if (this._isRunning(this._main)) {
      const wishes = this._listEffects();
      const effects = this._poweredEffects().map((one) => ({ ...one, needed: !wishes.find(({ id }) => id === `${one.id}/${one.key}`)?.off }));
      for (const { name, outlet, needed } of [...this._things(), ...effects]) {
        const state = needed && this._hass.states[outlet];
        if (state?.state !== "off") continue;
        errors.push({ level: "bad", text: `${name} has no power: ${state.attributes.friendly_name ?? outlet} is off`, block: "entities" });
      }
    }
    for (const id of this._blocks.sensors.shown ? this._config.sensors : []) {
      const { kind, full } = this._describeSensor(id);
      if (kind === "alarm") errors.push({ level: "bad", text: full, block: "sensors" });
    }
    const check = this._showCheck();
    if (check?.state === "not_ready" && this._isChecked(check)) {
      errors.push({ level: "bad", text: "Not ready for the next show", block: "check" });
    }
    setHidden(refs.errors, !errors.length);
    const key = JSON.stringify(errors.map(({ level, text, block }) => [level, text, this._blocks[block].shown]));
    if (key === refs.errors.dataset.key) return;
    refs.errors.dataset.key = key;
    refs.errors.replaceChildren(
      ...errors.map(({ level, text, block, item }) => {
        const parts = [el("span", { className: `lamp ${level}` }), el("span", {}, text)];
        return el(
          "li",
          {},
          this._blocks[block].shown
            ? el("button", { type: "button", title: "Show it", onclick: () => this._reveal(block, item) }, ...parts)
            : el("div", {}, ...parts),
        );
      }),
    );
  }

  _reveal(block, item) {
    this._open(block, true);
    const { node, title } = this._blocks[block];
    const details = item?.querySelector("details");
    if (details) details.open = true;
    (details?.querySelector("summary") ?? title).focus({ preventScroll: true });
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    (details ?? node).scrollIntoView({ block: "nearest", behavior: still ? "auto" : "smooth" });
  }

  // Showing the state

  _state(controller, key) {
    const id = controller?.ids[key];
    return id ? this._hass.states[id] : undefined;
  }

  _is(controller, key) {
    return this._state(controller, key)?.state === "on";
  }

  _update() {
    const { _hass: hass, _config: config, _refs: refs } = this;
    this._entity = config.entity || findPlayer(hass);
    this._main = this._controllers.find(
      ({ ids }) => ids["media_player.player"] === this._entity,
    );
    const player = hass.states[this._entity];
    const testing = this._is(this._main, "switch.test");
    const features = player?.attributes.supported_features ?? 0;
    const active = player?.state === "playing" || player?.state === "paused";
    const usable = !missing(player) && player.state !== "off";

    setText(refs.name, config.name || this._main?.name || "Falcon Player");
    setText(refs.state, this._summary(player, testing));
    const [title, usual] = this._describe(player, testing);
    const detail = active && !testing && this._psas?.playing ? "PSA" : usual;
    setText(refs.title, title);
    setText(refs.detail, detail);
    refs.detail.hidden = !detail;
    showArtwork(refs.art, active && !testing ? player.attributes.entity_picture : undefined);

    const controls = usable && features & FEATURE.PLAY;
    refs.transport.hidden = !controls || !active;
    const playing = player?.state === "playing";
    const label = playing ? "Pause" : "Resume";
    refs.play.title = label;
    refs.play.setAttribute("aria-label", label);
    refs.play.firstChild.setAttribute("icon", playing ? "mdi:pause" : "mdi:play");
    // With nothing playing, starting something is the main thing to do.
    refs.startButton.classList.toggle("main", !active && !testing);
    if (!active || !controls) this._toggleStop(false);
    this._updateNext(usable, active);
    refs.start.hidden = !config.playlists || !controls;
    if (!refs.start.hidden) this._updateStart(player, active);

    const volume = player?.attributes.volume_level;
    const brightness = this._levelOf(this._main);
    const shared = this._shared();
    refs.brightness.setAttribute("aria-label", shared ? "Brightness of all controllers" : "Brightness");
    const how = {
      relative: "This is the highest one. The others keep their difference.",
      absolute: "All controllers have this level.",
    };
    refs.brightnessRow.title = shared ? (how[brightness.attributes.link] ?? how.relative) : "";
    const sound = this._state(this._main, "number.volume_all");
    const together = !missing(sound);
    refs.volume.setAttribute("aria-label", together ? "Volume of all controllers" : "Volume");
    refs.volumeRow.title = together ? how[sound.attributes.link] : "";
    refs.volumeRow.hidden = !usable || volume === undefined || volume === null;
    refs.brightnessRow.hidden = missing(brightness);
    this._offer("volume", !refs.volumeRow.hidden);
    // Look again when a controller comes or goes.
    const there = this._controllers.filter((one) => !missing(this._state(one, "media_player.player"))).map(({ id }) => id);
    const linkable = JSON.stringify([this._entity, usable, there]);
    if (linkable !== this._linkable) {
      this._linkable = linkable;
      if (this._opened.volume || this._opened.brightness) this._askLinks();
    }
    const loud = together ? Number(sound.state) : Math.round((volume ?? 0) * 100);
    this._setLevel("volume", loud);
    // Only the number while the block is closed: a finger that scrolls must not move a slider.
    this._summarize("volume", `${loud}%`, false, { brief: true });
    this._setLevel("brightness", Number(brightness?.state));
    this._updateDaylight();
    this._updateWeather();
    this._updateAlerts();

    this._updateCheck();
    this._updateQueue(usable && active && !testing);
    this._updatePresets(usable);
    this._updatePsas();
    this._updateEffects();
    this._updateEntities();
    this._updateSensors();
    this._updateCameras();
    this._updateControllers();
    this._updateServices();
    this._updateTest();
    this._updateRun();
    this._updateHistory();
    this._updateLogs();
    this._updateErrors();
    this._offer("help", true);
    setHidden(refs.reportPart, this._hass.user?.is_admin === false);
    this._offer("show", true);
    const { body } = this._blocks.play;
    this._offer("play", [...body.children].some((node) => !node.hidden));
    for (const name of Object.keys(BLOCKS)) this._showOpen(name);
    this._arrange();
    this._tick();
  }

  /** How the show is doing, in a few words. */
  _summary(player, testing) {
    if (missing(player) || player.state === "off" || testing) return "";
    const status = this._state(this._main, "sensor.status");
    if (player.state === "playing" && ["playing", undefined].includes(status?.state)) return "Show running";
    // The title already says that nothing plays.
    return !status || status.state === "idle" ? "" : this._hass.formatEntityState(status);
  }

  /** The playlists and sequences to start, and whether to repeat them. */
  _updateStart(player, active) {
    const { _refs: refs } = this;
    const { source_list: names = [], supported_features: features, repeat } = player.attributes;
    // A new playlist shows up right away, a new sequence within ten minutes.
    const key = JSON.stringify([this._entity, names, Math.floor(Date.now() / 6e5)]);
    if (key !== this._libraryKey) {
      if (this._libraryOf !== this._entity) this._library = undefined;
      this._libraryKey = key;
      this._libraryOf = this._entity;
      this._loadLibrary();
    }
    const { playlists = names.map((name) => ({ name })), sequences = [] } = this._library ?? {};
    const options = [
      ...playlists.map(({ name, items }) => [
        name,
        `Playlist: ${name}${items >= 0 ? ` (${items} ${items === 1 ? "item" : "items"})` : ""}`,
      ]),
      ...sequences.map(({ name, length }) => [
        name,
        `Sequence: ${name.replace(/\.fseq$/, "")}${length ? ` (${clock(length)})` : ""}`,
      ]),
    ];
    refs.start.hidden = !options.length;
    const known = (name) => options.some(([value]) => value === name);
    if (!known(this._playlist)) {
      const next = this._state(this._main, "sensor.next_playlist")?.state;
      this._playlist = known(next) ? next : options[0]?.[0];
    }
    // New options would close the list while someone looks at it.
    if (this.shadowRoot.activeElement !== refs.playlist || !refs.playlist.options.length) {
      setOptions(refs.playlist, options, this._playlist ?? "");
    }

    // During a show, this is about the running playlist, if FPP can change it.
    this._repeats = active && (features & FEATURE.REPEAT) !== 0;
    const on = this._repeats ? repeat !== "off" : Boolean(this._repeat);
    refs.repeat.setAttribute("aria-checked", String(on));
    refs.repeat.title = this._repeats ? "Repeat what plays now" : "Repeat what you start";
  }

  async _loadLibrary() {
    const { _libraryKey: key, _entity: entity_id } = this;
    clearTimeout(this._libraryTimer);
    let library;
    try {
      library = await this._hass.callWS({ type: `${PLATFORM}/library`, entity_id });
    } catch {
      return; // The names of the playlists are known without it.
    }
    if (key !== this._libraryKey) return;
    this._library = library;
    this._update();
    // Lengths come in one by one the first time.
    if (library.pending && this.isConnected) {
      this._libraryTimer = setTimeout(() => this._loadLibrary(), 10000);
    }
  }

  _toggleRepeat() {
    const on = this._refs.repeat.getAttribute("aria-checked") !== "true";
    this._refs.repeat.setAttribute("aria-checked", String(on));
    if (this._repeats) {
      this._call("media_player", "repeat_set", this._entity, { repeat: on ? "all" : "off" });
    } else {
      this._repeat = on;
    }
  }

  /** The show check, also when Home Assistant started while the controllers were off. */
  _showCheck() {
    const check = this._state(this._main, "sensor.show_check");
    if (check?.state !== "unavailable") {
      this._remembers = this._askedCheck = undefined;
      return check;
    }
    if (!(Date.now() - this._askedCheck < 30000)) {
      this._askedCheck = Date.now();
      this._hass
        .callWS({ type: `${PLATFORM}/show_check`, entity_id: this._entity })
        .then((known) => {
          this._remembers = known;
          this._update();
        })
        .catch(() => undefined);
    }
    return this._remembers;
  }

  /** What the schedule starts next, and a way not to wait for it. */
  _updateNext(usable, active) {
    const { _refs: refs } = this;
    const name = this._state(this._main, "sensor.next_playlist");
    const start = this._state(this._main, "sensor.next_start");
    const at = missing(start) ? undefined : new Date(start.state);
    // Home Assistant remembers the next show while the player is off.
    const check = this._showCheck()?.attributes;
    const now = Date.now();
    const [show, from] = usable && !(Date.parse(check?.next_start) > now)
      ? [missing(name) ? undefined : name.state, at]
      : [check?.next_show, check?.next_start && new Date(check.next_start)];
    const known = show && from > now;
    // The show that runs or comes next, as it is planned now
    const plans = (check?.times ?? []).map((plan) => ({
      name: plan.name,
      start: Date.parse(plan.start),
      end: Date.parse(plan.end),
      usual: [Date.parse(plan.usual_start), Date.parse(plan.usual_end)],
    }));
    const isMoved = (plan) => plan.usual[0] !== plan.start;
    // Its new time has come, but controllers that just got power need a while.
    const late = !active && plans.find((plan) => plan.start <= now && isMoved(plan) && (!usable || now - plan.start < 600000));
    const waits = Boolean(late);
    setHidden(refs.shows, !known && !waits);
    if (waits) this._say(refs.showsText, "The show starts ", "once the controllers are ready");
    else if (known) this._say(refs.showsText, "Next show: ", show, `, ${this._when(from)}`);
    const plan = active ? plans.find(({ start }) => start <= now) : late || plans.find(({ start }) => start > now);
    this._updateTiming({ active, usable, plan, waits, skipped: check?.skipped });
    this._updateChanged(plans, active);

    const calendar = this._state(this._main, "calendar.shows");
    const key = `${calendar?.entity_id} ${start?.state} ${Math.floor(Date.now() / 36e5)}`;
    if (!missing(calendar) && key !== this._showsKey) {
      this._showsKey = key;
      this._loadShows(calendar.entity_id);
    }
  }

  /** When the show starts and ends, with ways to change that, and shows that do not play. */
  _updateTiming({ active, usable, plan, waits, skipped }) {
    const { _refs: refs } = this;
    // Only what the schedule started has an end to move.
    const show = this._state(this._main, "sensor.show_end");
    const ends = usable && active && !missing(show);
    const playing = this._hass.states[this._entity]?.state === "playing";
    const start = plan && new Date(plan.start);
    const end = ends ? new Date(show.state) : plan && new Date(plan.end);
    const can = Boolean(plan) && (active ? ends && playing : true);
    this._timesPlan = can ? plan : undefined;
    setHidden(refs.longer, !can || !(active || waits || this._day(start) === "today"));
    // An older version of the integration does not know about it.
    const skips = !active && plan && !waits && skipped !== undefined;
    setHidden(refs.skip, !skips);
    if (!skips && !refs.skipBox.hidden) this._toggleSkip(false);
    setHidden(refs.timing, refs.longer.hidden && refs.skip.hidden);
    this._updateSkipped(skipped ?? []);

    setHidden(refs.timesBox, !can);
    if (!can && !refs.timesForm.hidden) this._toggleTimes(false);
    if (can) {
      const usual = plan.usual.map((at) => this._time(new Date(at)));
      const parts = [start, end].map((at, index) => {
        const text = this._time(at);
        return text === usual[index] ? [text] : [el("b", { title: `Usually ${usual[index]}` }, text)];
      });
      const key = JSON.stringify([start, end, usual]);
      if (refs.timesNow.dataset.key !== key) {
        refs.timesNow.dataset.key = key;
        refs.timesNow.replaceChildren(...parts[0], " to ", ...parts[1]);
        // Someone else may have changed it.
        if (!refs.timesForm.hidden && !this._timesBusy) this._previewTimes(true);
      }
    }

    let text = this._timesProblem ?? "";
    if (!text && ends && !playing) text = "Resume the show to change its end.";
    else if (!text && active && !ends && plan === undefined && skipped !== undefined) text = "You can change the next show once nothing plays.";
    setHidden(refs.timingText, !text);
    refs.timingText.classList.toggle("failed", Boolean(this._timesProblem));
    setText(refs.timingText, text);

    if (ends) this._summarize("timing", `Until ${this._time(end)}`);
    else this._summarize("timing", waits ? "Starting" : plan ? `${plan.name}, ${this._when(start)}` : "", false, { brief: true });
    this._offer("timing", ends || plan || skipped?.length);
  }

  /** The shows that start or end at another time than usual, for once. */
  _updateChanged(plans, active) {
    const { changed } = this._refs;
    const lines = plans.flatMap((plan) => {
      const time = (at) => this._time(new Date(at)).replace(/\s/g, "\u00a0");
      const [[from, start], [to, end]] = [plan.start, plan.end].map((at, index) => [time(plan.usual[index]), time(at)]);
      const runs = active && plan.start <= Date.now();
      const parts = [
        ...(start === from ? [] : [[runs ? "started" : "starts", start, from]]),
        ...(end === to ? [] : [["ends", end, to]]),
      ];
      const day = this._day(new Date(plan.start));
      return parts.length ? [[runs ? "This show" : `${day[0].toUpperCase()}${day.slice(1)}’s show`, parts]] : [];
    });
    const key = JSON.stringify(lines);
    if (key === this._changedKey) return;
    this._changedKey = key;
    setHidden(changed, !lines.length);
    changed.replaceChildren(
      ...lines.map(([what, parts]) =>
        el(
          "div",
          {},
          el("ha-icon", { icon: "mdi:clock-edit-outline" }),
          el(
            "p",
            {},
            what,
            ...parts.flatMap(([verb, now, usual], index) => [`${index ? " and" : ""} ${verb} at `, el("b", {}, now), ` instead of ${usual}`]),
          ),
        ),
      ),
    );
  }

  /** The shows that someone chose to skip. */
  _updateSkipped(shows) {
    const { skipped } = this._refs;
    const key = JSON.stringify([shows, this._skipFailed, this._day(new Date())]);
    if (key === this._skippedKey) return;
    this._skippedKey = key;
    setHidden(skipped, !shows.length);
    skipped.replaceChildren(
      ...shows.map(({ name, start }) => {
        const button = el("button", {}, "Play after all");
        button.onclick = async () => {
          button.disabled = true;
          try {
            await this._askSkip({ skip: false, start: Date.parse(start) / 1000 });
            this._askedCheck = undefined;
            this._skipFailed = undefined;
          } catch (error) {
            this._skipFailed = error.message;
          }
          button.disabled = false;
          this._skippedKey = undefined;
          this._update();
        };
        const text = el("p", {});
        this._say(text, "Skipped: ", name, `, ${this._when(new Date(start))}`);
        return el("div", {}, text, button);
      }),
      ...(this._skipFailed && shows.length ? [el("p", { className: "failed" }, this._skipFailed)] : []),
    );
  }

  /** Whether the last check was for the next show. An older one says nothing about it. */
  _isChecked({ state, attributes: { checked, start, next_start: coming } }) {
    return state !== "checking" && Boolean(checked) && (coming ? start === coming : !start);
  }

  /** Whether everything is ready for the next show. Also works while the player is off. */
  _updateCheck() {
    const { _refs: refs } = this;
    const check = this._showCheck();
    this._offer("check", check);
    if (!check) return;
    const { problems = [], notes = [], checked, next_start: coming, next_check: planned, waits_until: waits } = check.attributes;
    const busy = check.state === "checking";
    const current = this._isChecked(check);
    const ready = current && check.state === "ready";
    refs.checkLamp.className = `lamp ${ready ? "" : current ? "bad" : "none"}`;
    // Home Assistant started while the player was off, and does not have it yet.
    const button = this._state(this._main, "button.check_show");
    const off = this._away(this._main)?.word === "Off" && missing(this._state(this._main, "media_player.player"));
    refs.checkButton.disabled = busy || off || !button || button.state === "unavailable";
    const when = planned ? this._when(new Date(planned)) : "";
    this._summarize(
      "check",
      busy ? (waits ? `Checks at ${this._time(new Date(waits))}` : "Checking") : current ? (ready ? "Ready" : "Not ready")
        : when ? when[0].toUpperCase() + when.slice(1) : coming ? "Off" : "",
      current && !ready,
      { brief: true },
    );
    if (this._opened.check && this._checkOf !== this._entity) this._askCheckOptions();
    this._updateSongs();
    if (busy && waits) this._say(refs.checkText, "The controllers just got power. Checks them ", `at ${this._time(new Date(waits))}`);
    else if (busy) this._say(refs.checkText, "Checking the controllers");
    else if (current) {
      const day = this._day(new Date(checked));
      const when = `${day === "today" ? "" : `${day} `}at ${this._time(new Date(checked))}`;
      const about = coming ? "for the next show" : "";
      this._say(
        refs.checkText,
        "",
        `${ready ? "Ready" : "Not ready"} ${about}`.trim(),
        `, checked ${when}`,
      );
    } else if (planned) {
      this._say(refs.checkText, "Checks the controllers ", this._when(new Date(planned)), off ? ". They are off now" : "");
    } else this._say(refs.checkText, coming ? "Not checked for the next show" : "No show is scheduled");
    const lines = current ? [...problems.map((text) => [text, ""]), ...notes.map((text) => [text, "note"])] : [];
    const key = JSON.stringify(lines);
    if (key !== refs.checkList.dataset.key) {
      refs.checkList.dataset.key = key;
      refs.checkList.replaceChildren(
        ...lines.map(([text, className]) => el("li", { className }, text)),
      );
    }
  }

  /** The MP3 files of the next shows that someone should convert. */
  _updateSongs() {
    const { _refs: refs } = this;
    const device = this._main?.id;
    const songs = this._power?.[device]?.songs ?? [];
    setHidden(refs.songs, !songs.length);
    setText(refs.songsCount, String(songs.length));
    const key = JSON.stringify([device, songs]);
    if (key === refs.songsList.dataset.key) return;
    refs.songsList.dataset.key = key;
    const admin = this._hass.user?.is_admin !== false;
    refs.songsList.replaceChildren(
      ...songs.map((name) => {
        const plain = name.replace(/\.mp3$/i, "");
        const leave = el(
          "button",
          {
            type: "button",
            title: "Do not tell about this file any more",
            "aria-label": `Leave ${plain} as it is`,
            onclick: async () => {
              leave.disabled = true;
              setHidden(refs.songsError, true);
              try {
                await this._hass.callWS({ type: `${PLATFORM}/song/leave`, device_id: device, name });
              } catch (error) {
                leave.disabled = false;
                setText(refs.songsError, `Could not do this: ${error.message}`);
                setHidden(refs.songsError, false);
              }
            },
          },
          "Leave it",
        );
        return el("li", {}, el("span", {}, plain), ...(admin ? [leave] : []));
      }),
    );
  }

  _toggleSongs() {
    const { songsBox, songsButton } = this._refs;
    setHidden(songsBox, !songsBox.hidden);
    songsButton.setAttribute("aria-expanded", String(!songsBox.hidden));
  }

  /** Text with the part that matters in the middle. */
  _say(node, before, main = "", after = "") {
    const key = JSON.stringify([before, main, after]);
    if (node.dataset.key === key) return;
    node.dataset.key = key;
    node.replaceChildren(before, el("b", {}, main), after);
  }

  /** The shows of the next seven days. */
  async _loadShows(calendar) {
    const now = Date.now();
    const period = new URLSearchParams({
      start: new Date(now).toISOString(),
      end: new Date(now + 7 * DAY).toISOString(),
    });
    try {
      const events = await this._hass.callApi("GET", `calendars/${calendar}?${period}`);
      this._shows = events.map(({ summary, start, end }) => ({
        name: summary,
        start: new Date(start.dateTime),
        end: new Date(end.dateTime),
      }));
    } catch {
      this._showsKey = undefined; // The next update tries again.
      return;
    }
    const coming = this._shows.filter(({ start }) => start > now);
    const several = new Set(coming.map(({ name }) => name)).size > 1;
    this._refs.showsList.replaceChildren(
      ...coming.map(({ name, start, end }) => {
        const day = this._day(start);
        return el(
          "li",
          {},
          el("div", {}, day[0].toUpperCase() + day.slice(1), ...(several ? [el("small", {}, name)] : [])),
          el("span", {}, `${this._time(start)} to ${this._time(end)}`),
        );
      }),
    );
    this._refs.shows.classList.toggle("bare", coming.length < 2);
    this._updateSky();
  }

  /** What comes after the current item, and the whole playlist below it. */
  _updateQueue(active) {
    const { _refs: refs, _config: config } = this;
    const show = config.queue && active && this._main?.ids["sensor.next_item"];
    if (!show) {
      setHidden(refs.queue, true);
      this._queueKey = undefined;
      return;
    }
    const { attributes, state } = this._hass.states[this._entity];
    const next = this._state(this._main, "sensor.next_item");
    const status = this._state(this._main, "sensor.status")?.state;
    const key = JSON.stringify([
      this._entity,
      state,
      status,
      attributes.source,
      attributes.playlist_item,
      attributes.media_title,
      attributes.repeat,
      next?.state,
      next?.attributes.artist,
      next?.attributes.requested,
    ]);
    if (key === this._queueKey) return;
    this._queueKey = key;
    this._loadQueue(status);
  }

  async _loadQueue(status) {
    const { _refs: refs, _queueKey: key } = this;
    clearTimeout(this._queueTimer);
    let queue;
    try {
      queue = await this._hass.callWS({ type: `${PLATFORM}/queue`, entity_id: this._entity });
    } catch {
      queue = null;
    }
    if (key !== this._queueKey) return;
    setHidden(refs.queue, !queue);
    if (!queue) return;
    const { items } = queue;
    const artist = queue.next_artist ? ` by ${queue.next_artist}` : "";
    if (status === "stopping_gracefully") this._say(refs.queueText, "Stops after this one");
    else if (queue.next) {
      const why = queue.requested ? ", requested by a visitor" : "";
      this._say(refs.queueText, "Up next: ", queue.next, artist + why);
    }
    else if (queue.ending) this._say(refs.queueText, "The show ends with this one");
    else if (queue.resumes) this._say(refs.queueText, "Up next: back to ", queue.resumes);
    else if (queue.shuffles && status !== "stopping_after_loop") {
      this._say(refs.queueText, "Up next: FPP shuffles the playlist again");
    } else this._say(refs.queueText, "This is the last one");
    refs.queue.classList.toggle("bare", items.length < 2);
    refs.queueList.replaceChildren(
      ...items.map((item) =>
        el(
          "li",
          { className: item.current ? "current" : item.coming ? "" : "past" },
          el("div", {}, item.title, ...(item.artist ? [el("small", {}, item.artist)] : [])),
          el("span", {}, item.duration ? clock(item.duration) : ""),
        ),
      ),
    );
    // Titles come in one by one the first time.
    if (queue.pending && this.isConnected) {
      this._queueTimer = setTimeout(() => this._loadQueue(status), 5000);
    }
  }

  _updatePresets(usable) {
    const { _refs: refs, _config: config, _hass: hass } = this;
    const presets = (this._main?.presets ?? [])
      .map((id) => hass.states[id])
      .filter(
        (state) =>
          state && state.state !== "unavailable" && !TRIGGERS.test(state.attributes.preset ?? ""),
      );
    setHidden(refs.presets, !config.presets || !usable || !presets.length);
    const key = JSON.stringify(presets.map((state) => [state.entity_id, state.attributes.preset]));
    if (key === refs.presets.dataset.key) return;
    refs.presets.dataset.key = key;
    refs.presets.replaceChildren(
      ...presets.map(({ entity_id, attributes }) =>
        el(
          "button",
          { onclick: () => this._call("button", "press", entity_id) },
          attributes.preset ?? attributes.friendly_name,
        ),
      ),
    );
  }

  // Announcements between the songs

  _buildPsas(ref, pick, block) {
    const when = (value, label) =>
      ref(`psa_${value}`, el("button", { type: "button", "aria-pressed": String(value === "after_song"), onclick: () => this._choosePsaTime(value) }, label));
    this._psaWhen = "after_song";
    block(
      "psa",
      ref("psaNote", el("p", { className: "muted", hidden: true }, "Short announcements for between the songs, such as the radio station to tune to.")),
      ref(
        "psaTimes",
        el("div", { className: "psatimes", role: "group", "aria-label": "When to play it" }, when("after_song", "After this song"), when("now", "Right now")),
      ),
      ref("falconHead", el("div", { className: "source", hidden: true })),
      ref("falconTiles", el("div", { className: "psas" })),
      ref("psaHead", el("div", { className: "source", hidden: true })),
      ref("psaTiles", el("div", { className: "psas" })),
      ref(
        "voice",
        el(
          "div",
          { className: "fields", hidden: true },
          ref("voiceHead", el("div", { className: "source", hidden: true })),
          ref("voiceTiles", el("div", { className: "psas" })),
          ref("voiceNote", el("p", { className: "muted", hidden: true }, "People who listen on their phones with PulseMesh do not hear these.")),
        ),
      ),
      ref("psaPlan", el("p", { className: "muted", hidden: true })),
      ref("psaError", el("p", { className: "failed", role: "alert", hidden: true })),
      ref(
        "psaButton",
        el(
          "button",
          { type: "button", className: "expand", "aria-expanded": "false", onclick: () => this._togglePsaForm() },
          el("span", {}, "Choose PSAs"),
          el("span"),
        ),
      ),
      ref(
        "psaForm",
        el(
          "div",
          { className: "fields", hidden: true },
          ref("psaFields", el("div", { className: "fields" })),
          pick("psaAdd", "Add a sequence or playlist", () => this._addPsa()),
          el(
            "p",
            { className: "muted" },
            "Pick short sequences or playlists from FPP, and call them what you like. They do not count as songs in the show history.",
          ),
          ref("psaFalcon", el("p", { className: "muted", hidden: true })),
          ref("voiceHelp", el("p", { className: "muted", hidden: true })),
        ),
      ),
      ref(
        "planButton",
        el(
          "button",
          { type: "button", className: "expand", "aria-expanded": "false", onclick: () => this._togglePlan() },
          el("span", {}, "Play by themselves"),
          ref("planBrief", el("span")),
        ),
      ),
      this._buildPlan(ref),
    );
  }

  /** Which PSAs play without a tap, and when */
  _buildPlan(ref) {
    const text = (label, node, hint) => el("label", { className: "field" }, label, node, hint ?? "");
    const choose = (name, onchange) => el("span", { className: "pick" }, ref(name, el("select", { onchange })));
    const edit = (name, read) => (event) => this._editMoment({ [name]: read(event.target) });
    return ref(
      "planForm",
      el(
        "div",
        { className: "fields", hidden: true },
        ref("planTurns", text("Take turns between the songs", choose("planEvery", ({ target }) => this._chooseTurns(target.value)))),
        ref("planFiles", el("div", {})),
        ref("planFalcon", el("p", { className: "muted", hidden: true }, "Does Remote Falcon play PSAs by itself? Then turn that off there, or leave this off. Otherwise, people hear both.")),
        ref("planSpoken", text("Take turns over the music", choose("planSpokenEvery", ({ target }) => this._chooseTurns(target.value, true)))),
        ref("planSpokenFiles", el("div", {})),
        el("h4", {}, "At certain moments"),
        ref("planMoments", el("ul", { className: "moments" })),
        ref(
          "planAdd",
          el(
            "form",
            {
              className: "fields",
              noValidate: true,
              onsubmit: (event) => {
                event.preventDefault();
                this._addMoment();
              },
            },
            text("Play", choose("momentFile", edit("what", ({ value }) => value))),
            text("When", choose("momentWhen", edit("when", ({ value }) => value))),
            ref("momentMinutesField", text("How long before the end?", choose("momentMinutes", edit("minutes", ({ value }) => Number(value))))),
            ref("momentTimeField", text("At", ref("momentTime", el("input", { type: "time", oninput: edit("time", ({ value }) => value) })))),
            ref("momentPicker", el("div", {})),
            ref(
              "momentAboveField",
              el("label", { className: "field" }, ref("momentAboveLabel", el("span")), ref("momentAbove", el("input", { type: "number", inputMode: "decimal", step: "any", oninput: edit("above", ({ value }) => value) }))),
            ),
            ref("momentLastsField", text("How long does it have to last?", choose("momentLasts", edit("lasts", ({ value }) => Number(value))))),
            ref("momentPauseField", text("Not more often than", choose("momentPause", edit("pause", ({ value }) => Number(value))))),
            ref(
              "momentNowField",
              el(
                "label",
                { className: "lasting" },
                ref("momentNow", el("input", { type: "checkbox", onchange: edit("now", ({ checked }) => checked) })),
                el("span", {}, "Right now", el("small", {}, "It interrupts the song, which goes on afterwards. Otherwise, it plays after the song")),
              ),
            ),
            ref(
              "momentAlertField",
              el(
                "label",
                { className: "lasting" },
                ref("momentAlert", el("input", { type: "checkbox", onchange: edit("alert", ({ checked }) => checked) })),
                el("span", {}, "Send a message right away", el("small", {}, "To the phones that hear about the show, as soon as it happens")),
              ),
            ),
            ref(
              "momentNobody",
              el(
                "p",
                { className: "muted", hidden: true },
                "No phone is chosen yet. Choose one under ",
                el(
                  "a",
                  {
                    href: "#",
                    onclick: (event) => {
                      event.preventDefault();
                      this._reveal("check");
                    },
                  },
                  "Preshow check",
                ),
                ".",
              ),
            ),
            ref("momentCamera", el("div", { hidden: true })),
            el(
              "div",
              { className: "row" },
              ref("momentAdd", el("button", { className: "grow" }, "Add this moment")),
              ref("momentCancel", el("button", { type: "button", hidden: true, onclick: () => this._editMoment(undefined) }, "Cancel")),
            ),
          ),
        ),
        ref("planHelp", el("p", { className: "muted" })),
      ),
    );
  }

  // Snow machines, moving heads and relays

  _buildEffects(ref, block) {
    const text = (label, node) => el("label", { className: "field" }, label, node);
    const choose = (name, onchange) => el("span", { className: "pick" }, ref(name, el("select", { onchange })));
    const edit = (name, read) => (event) => this._editEffect({ [name]: read(event.target) });
    const number = (name, max) =>
      ref(`effect_${name}`, el("input", { type: "number", inputMode: "numeric", min: 1, max, step: 1, oninput: edit(name, ({ value }) => value) }));
    block(
      "effects",
      ref(
        "effectNote",
        el("p", { className: "muted", hidden: true }, "Snow machines, moving heads and other things that the show controls over DMX or a relay. Turn one off for a while, or run it for some minutes."),
      ),
      ref(
        "effectFound",
        el(
          "div",
          { className: "found", hidden: true, role: "region", "aria-label": "Found in your models" },
          el("b", {}, "Found in your models"),
          el("p", {}, "Set them up here, and you can turn them off or run them from this card."),
          ref("effectFoundList", el("ul")),
        ),
      ),
      ref("effectRows", el("div", {})),
      ref("effectError", el("p", { className: "failed", role: "alert", hidden: true })),
      ref(
        "effectButton",
        el(
          "button",
          { type: "button", className: "expand", "aria-expanded": "false", onclick: () => this._toggleEffectForm() },
          el("span", {}, "Set up effects"),
          el("span"),
        ),
      ),
      ref(
        "effectForm",
        el(
          "form",
          {
            className: "fields",
            hidden: true,
            noValidate: true,
            onsubmit: (event) => {
              event.preventDefault();
              this._saveEffect();
            },
          },
          ref("effectWhichField", text("Device", choose("effectWhich", ({ target }) => this._chooseEffect(target.value)))),
          text("Name", ref("effect_name", el("input", { type: "text", maxLength: 60, autocomplete: "off", oninput: edit("name", ({ value }) => value) }))),
          text("What is it?", choose("effect_kind", edit("kind", ({ value }) => value))),
          el(
            "label",
            { className: "field" },
            "Model from FPP",
            choose("effect_place", ({ target }) => this._editEffect({ place: target.value, channel: 1 })),
            ref("effectPlaceHint", el("small")),
          ),
          ref("effectChannelField", el("label", { className: "field" }, ref("effectChannelLabel", el("span")), number("channel", 8388608), ref("effectChannelHint", el("small")))),
          ref("effectLowField", el("label", { className: "field" }, "Value for the least", number("low", 255))),
          el("label", { className: "field" }, ref("effectHighLabel", el("span")), number("high", 255), ref("effectValueHint", el("small"))),
          ref(
            "effectDimField",
            el(
              "label",
              { className: "lasting" },
              ref("effect_undimmed", el("input", { type: "checkbox", onchange: edit("undimmed", ({ checked }) => checked) })),
              el("span", {}, "Leave it alone when the lights are dimmed", ref("effectDimHint", el("small"))),
            ),
          ),
          el(
            "label",
            { className: "lasting" },
            ref("effect_waits", el("input", { type: "checkbox", onchange: edit("waits", ({ checked }) => checked) })),
            el("span", {}, "Only while someone is there", el("small", {}, "It follows the show while a sensor sees a person or a car, and is off without anyone")),
          ),
          ref(
            "effectWaitsBox",
            el(
              "div",
              { className: "fields", hidden: true },
              ref("effectPicker", el("div", {})),
              text("How long after the last one?", choose("effect_linger", edit("linger", ({ value }) => Number(value)))),
            ),
          ),
          ref("effectPresets", el("p", { className: "muted" }, "FPP gets two command presets for this device, so that it ends each run by itself, even if Home Assistant is gone by then. Their names begin with \u201cHome Assistant\u201d.")),
          el(
            "div",
            { className: "row" },
            ref("effectSave", el("button", { className: "grow main" }, "Save")),
            ref("effectTry", el("button", { type: "button", className: "grow", onclick: () => this._tryEffect() }, `Try it for ${TRY} seconds`)),
            ref("effectRemove", el("button", { type: "button", className: "grow", onclick: () => this._removeEffect() }, "Remove")),
          ),
          ref("effectSaid", el("p", { className: "muted", role: "status", hidden: true })),
        ),
      ),
    );
    this._effectNodes = new Map();
  }

  _updateEffects() {
    const player = this._main?.ids["sensor.show_check"];
    this._effectsWanted = Boolean(player) && this._config.blocks.includes("effects");
    this._followEffects();
    const admin = this._hass.user?.is_admin !== false;
    if (this._offer("effects", this._effectsWanted && this._effects && (admin || this._listEffects().length))) this._showEffects();
  }

  /** Get the devices of all controllers, and again when something happens with them. */
  _followEffects() {
    const wanted = this.isConnected && Boolean(this._effectsWanted);
    if (wanted === Boolean(this._stopEffects)) return;
    this._stopEffects?.then((stop) => stop()).catch(() => undefined);
    this._stopEffects = this._effects = undefined;
    if (!wanted) return;
    const stop = (this._stopEffects = this._hass.connection.subscribeMessage(
      (effects) => {
        if (stop !== this._stopEffects) return;
        this._effects = effects;
        this._update();
      },
      { type: `${PLATFORM}/effects` },
    ));
    stop.catch(() => undefined); // Until Home Assistant restarts, it does not know them.
  }

  /** The devices of the controllers on this card */
  _listEffects() {
    return (this._controllers ?? []).flatMap(({ id }) => {
      const { effects = [], online, name: controller } = this._effects?.[id] ?? {};
      return effects.map((effect) => ({ ...effect, id: `${id}/${effect.key}`, device: id, online, controller }));
    });
  }

  /** Models that sound like such a device, and that nobody decided about */
  _showFound(admin) {
    const { _refs: refs } = this;
    const open = !refs.effectForm.hidden && this._effectDraft?.place;
    const found = !admin
      ? []
      : this._controllers.flatMap(({ id }) => {
          const { suggestions = [], name: controller } = this._effects?.[id] ?? {};
          return suggestions.map((one) => ({ ...one, device: id, controller, place: JSON.stringify([id, one.model]) }));
        });
    // The one in the form is not asked about twice.
    const shown = found.filter(({ place }) => place !== open);
    setHidden(refs.effectFound, !shown.length);
    const key = JSON.stringify(shown);
    if (refs.effectFoundList.dataset.key !== key) {
      refs.effectFoundList.dataset.key = key;
      const several = this._controllers.length > 1;
      refs.effectFoundList.replaceChildren(
        ...shown.map((one) =>
          el(
            "li",
            {},
            el("span", {}, el("b", {}, one.name), el("small", {}, `Sounds like ${SOUNDS[one.kind]}${several ? `, on ${one.controller}` : ""}`)),
            el(
              "div",
              {},
              el("button", { type: "button", "aria-label": `${one.name} is something else`, onclick: () => this._askEffects("leave_out", one.device, { model: one.model }) }, "No"),
              el("button", { type: "button", className: "main", "aria-label": `Set up ${one.name}`, onclick: () => this._setUpFound(one) }, "Set up"),
            ),
          ),
        ),
      );
    }
    return found;
  }

  /** Open the form with everything that is known about it. */
  _setUpFound({ device, place, name, kind, channels }) {
    const { _refs: refs } = this;
    if (refs.effectForm.hidden) this._toggleEffectForm();
    else this._chooseEffect("");
    // Two of the same kind mostly have the same channels.
    const size = (effect) => this._effects?.[effect.device]?.models.find(({ name: model }) => model === effect.model)?.channels;
    const twin = this._listEffects().find((effect) => effect.kind === kind && size(effect) === channels);
    const unknown = kind === "light" && channels > 1;
    const values = twin
      ? { channel: twin.channel, low: twin.low, high: twin.high, undimmed: twin.undimmed }
      : { channel: unknown ? "" : 1 };
    this._editEffect({ name, kind, place, ...values });
    this._sayEffect(
      twin
        ? `The channel and values are those of ${twin.name}. Check them, and save.`
        : unknown
          ? "Enter the channel of its dimmer, from its manual, and save."
          : `Check ${channels > 1 ? "the channel and " : ""}the values, and save.`,
    );
    this._showEffects();
    refs.effectForm.scrollIntoView({ block: "nearest", behavior: "smooth" });
    (unknown && !twin ? refs.effect_channel : refs.effect_name).focus({ preventScroll: true });
  }

  _showEffects() {
    const { _refs: refs } = this;
    const effects = this._listEffects();
    const admin = this._hass.user?.is_admin !== false;
    const found = this._showFound(admin);
    for (const [id, node] of this._effectNodes) {
      if (effects.some((effect) => effect.id === id)) continue;
      node.item.remove();
      this._effectNodes.delete(id);
    }
    effects.forEach((effect, index) => {
      let node = this._effectNodes.get(effect.id);
      if (!node) this._effectNodes.set(effect.id, (node = this._buildEffect()));
      if (refs.effectRows.children[index] !== node.item) refs.effectRows.insertBefore(node.item, refs.effectRows.children[index] ?? null);
      this._showEffect(node, effect);
    });
    setHidden(refs.effectRows, !effects.length);
    setHidden(refs.effectNote, effects.length > 0);
    setHidden(refs.effectButton, !admin);
    if (!refs.effectForm.hidden) this._showEffectForm();
    const runs = effects.filter((effect) => this._leftOf(effect));
    const off = effects.filter((effect) => effect.off);
    const waits = effects.filter((effect) => effect.waiting && !effect.off);
    setText(
      this._blocks.effects.summary,
      runs.length ? `${runs[0].name}, ${clock(this._leftOf(runs[0]))}` : off.length > 1 ? `${off.length} are off` : off.length ? `${off[0].name}: off`
        : waits.length ? `${waits.length > 1 ? `${waits.length} wait` : `${waits[0].name} waits`} for someone`
        : found.length ? (found.length > 1 ? `${found.length} found` : `${found[0].name} found`) : "",
    );
  }

  /** How many seconds a run still takes */
  _leftOf({ until }) {
    return until ? Math.max(Math.ceil(until - Date.now() / 1000), 0) : 0;
  }

  _buildEffect() {
    const node = {};
    const mode = (off, label) => el("button", { type: "button", onclick: () => this._setEffect(node, { off }) }, label);
    const output = el("output");
    const input = el("input", {
      type: "range",
      min: 5,
      max: 100,
      step: 5,
      oninput: () => showLevel(input, output),
      onchange: () => {
        this._held = undefined;
        this._setEffect(node, { amount: Number(input.value) });
      },
      onpointerdown: () => (this._held = input),
      onpointerup: () => (this._held = undefined),
    });
    Object.assign(node, {
      icon: el("ha-icon", {}),
      name: el("span"),
      status: el("small"),
      show: mode(false, "With the show"),
      off: mode(true, "Off"),
      input,
      output,
      amount: el("div", { className: "level" }, el("span", {}, "Amount"), output, input),
      verb: el("span"),
      times: RUNS.map(([seconds, label]) => el("button", { type: "button", onclick: () => this._runEffect(node, seconds) }, label)),
      stop: el("button", { type: "button", className: "stop", onclick: () => this._runEffect(node, 0) }, "Stop now"),
    });
    node.runs = el("div", { className: "runs", role: "group" }, node.stop, node.verb, ...node.times);
    node.modes = el("div", { className: "psatimes", role: "group" }, node.show, node.off);
    node.item = el("div", { className: "device" }, el("div", { className: "head" }, node.icon, el("div", {}, node.name, node.status)), node.modes, node.amount, node.runs);
    return node;
  }

  _showEffect(node, effect) {
    const { name, kind, off, online, controller, missing: gone, runs, amount, presence = [], waiting, blind, seen, sees } = effect;
    const { icon, verb, amount: hasAmount } = EFFECTS[kind];
    const left = this._leftOf(effect);
    const dark = this._isOff(effect.outlet) ? this._hass.states[effect.outlet].attributes.friendly_name ?? effect.outlet : "";
    node.effect = effect;
    if (node.icon.getAttribute("icon") !== icon) node.icon.setAttribute("icon", icon);
    setText(node.name, name);
    let status = off ? "Off, also during the show" : "Follows the show";
    if (!off && waiting) status = `Off until someone is there${seen ? `, last ${this._lastSeen(new Date(seen * 1000))}` : ""}`;
    else if (!off && blind) status = "Follows the show, because none of its sensors is available";
    else if (!off && presence.length) status = `Follows the show, someone ${sees || !seen ? "is there" : `was there ${this._lastSeen(new Date(seen * 1000))}`}`;
    if (left) status = `On for another ${clock(left)}${off || waiting ? ", then off again" : ", then with the show"}`;
    else if (gone) status = "FPP does not have its channel any more. Upload the models again, or set it up again";
    else if (!online) status = off ? `Off, as soon as ${controller} is on` : `${controller} is not on`;
    else if (dark && !off) status = `No power: ${dark} is off`;
    setText(node.status, status);
    node.status.classList.toggle("bad", Boolean(gone || (dark && !off && online)) && !left);
    node.item.classList.toggle("running", left > 0);
    node.modes.setAttribute("aria-label", name);
    // While it runs, neither of them is what it does.
    node.show.setAttribute("aria-pressed", String(!left && !off));
    node.off.setAttribute("aria-pressed", String(!left && off));
    setHidden(node.amount, !hasAmount || !runs);
    if (this._held !== node.input) {
      node.input.value = amount;
      node.input.setAttribute("aria-label", `Amount of ${name}`);
      showLevel(node.input, node.output);
    }
    setHidden(node.runs, !runs);
    setText(node.verb, left ? "From now" : `${verb} for`);
    node.runs.setAttribute("aria-label", `Run ${name} for`);
    setHidden(node.stop, !left);
    for (const button of node.times) button.disabled = !online || Boolean(gone || dark);
    node.stop.disabled = !online;
    node.runs.title = dark ? `${dark} is off` : "";
  }

  async _askEffects(kind, device, data) {
    this._tellEffect();
    try {
      return (await this._hass.callWS({ type: `${PLATFORM}/effects/${kind}`, device_id: device, ...data })) ?? {};
    } catch (error) {
      this._tellEffect(error?.message || "This did not work: no answer");
      return undefined;
    }
  }

  _tellEffect(text = "") {
    setText(this._refs.effectError, text);
    setHidden(this._refs.effectError, !text);
  }

  _setEffect({ effect }, change) {
    return this._askEffects("set", effect.device, { key: effect.key, ...change });
  }

  _runEffect({ effect }, seconds) {
    return this._askEffects("run", effect.device, { key: effect.key, seconds });
  }

  _toggleEffectForm() {
    const { effectForm: form, effectButton: button } = this._refs;
    const open = form.hidden;
    setHidden(form, !open);
    button.setAttribute("aria-expanded", String(open));
    this._chooseEffect("");
    this._showFound(true);
  }

  /** Set up another one, or the first one if there is none. */
  _chooseEffect(id) {
    this._effectId = id;
    this._effectDraft = {};
    this._sayEffect();
    this._tellEffect();
    if (!this._refs.effectForm.hidden) this._showEffectForm();
  }

  _sayEffect(text = "") {
    setText(this._refs.effectSaid, text);
    setHidden(this._refs.effectSaid, !text);
  }

  _editEffect(change) {
    this._sayEffect();
    this._effectDraft = { ...this._effectDraft, ...change };
    this._showEffectForm();
    if (change.place) this._showFound(true);
  }

  /** The form as it is now: what is saved, with what someone changed */
  _effectAsForm() {
    const saved = this._listEffects().find(({ id }) => id === this._effectId);
    const usual = { name: "", kind: "snow", channel: 1, low: 1, high: 255, undimmed: true, place: "", waits: false, presence: [], linger: 5 };
    if (!saved) return { form: { ...usual, ...this._effectDraft } };
    const { name, kind, channel, low, high, undimmed, model, device, presence = [], linger = 5 } = saved;
    return { saved, form: { name, kind, channel, low, high, undimmed, presence, linger, waits: presence.length > 0, place: JSON.stringify([device, model]), ...this._effectDraft } };
  }

  _showEffectForm() {
    const { _refs: refs } = this;
    const { form, saved } = this._effectAsForm();
    const effects = this._listEffects();
    const several = this._controllers.length > 1;
    setHidden(refs.effectWhichField, !effects.length);
    setOptions(refs.effectWhich, [["", "Add another one"], ...effects.map(({ id, name }) => [id, name])], saved ? this._effectId : "");
    const active = this.shadowRoot.activeElement;
    for (const name of ["name", "channel", "low", "high"]) {
      const input = refs[`effect_${name}`];
      if (input !== active && input.value !== String(form[name])) input.value = form[name];
    }
    setOptions(refs.effect_kind, Object.entries(EFFECTS).map(([kind, { label }]) => [kind, label]), form.kind);

    // DMX devices have single channels in xLights, so these are first.
    const at = (name) => (several ? `, ${name}` : "");
    const places = this._controllers.flatMap(({ id }) => {
      const { name, models = [] } = this._effects?.[id] ?? {};
      if (!name || (saved && saved.device !== id)) return [];
      return [
        ...models.map(({ name: model, channels, single }) => ({ id: [id, model], order: single ? 0 : 1, label: `${model}, ${channels} channel${channels > 1 ? "s" : ""}${at(name)}` })),
        { id: [id, null], order: 2, label: `Enter a channel of ${name}` },
      ];
    });
    const options = places.sort((one, other) => one.order - other.order).map(({ id, label }) => [JSON.stringify(id), label]);
    if (form.place && !options.some(([id]) => id === form.place)) options.push([form.place, JSON.parse(form.place)[1] ?? "Not there"]);
    setOptions(refs.effect_place, [["", "Choose one"], ...options], form.place);
    const [device, model] = form.place ? JSON.parse(form.place) : [];
    const known = this._effects?.[device];
    const channels = known?.models.find(({ name }) => name === model)?.channels;
    const direct = Boolean(form.place) && model === null;
    setText(
      refs.effectPlaceHint,
      direct
        ? "Without a model, it can only be turned off. Runs need one."
        : "Upload the models with FPP Connect in xLights or configure manually. For a device on a Falcon or Genius controller, take the FPP that sends to it.",
    );

    const light = form.kind === "light";
    const { amount } = EFFECTS[form.kind];
    setHidden(refs.effectChannelField, !form.place || channels === 1);
    setText(refs.effectChannelLabel, light ? "Channel of its dimmer" : "Channel that turns it on");
    setText(
      refs.effectChannelHint,
      direct ? "The number of the channel in FPP, not in DMX." : `${channels ? `From 1 to ${channels}, counted` : "Counted"} within the device, as in its manual.`,
    );
    setHidden(refs.effectLowField, !amount);
    setText(refs.effectHighLabel, amount ? "Value for the most" : light ? "Value for full brightness" : "Value for on");
    setText(
      refs.effectValueHint,
      amount ? "From 1 to 255, see the manual of the device. Many begin above 10, and some need more than 190 to run all the time." : "From 1 to 255. Usually 255 is right.",
    );
    setHidden(refs.effectDimField, !known?.dims);
    refs.effect_undimmed.disabled = !known?.leaves_out;
    refs.effect_undimmed.checked = Boolean(known?.leaves_out && form.undimmed);
    setText(
      refs.effectDimHint,
      !known?.leaves_out
        ? "This version of FPP's brightness plugin cannot do that. So dimming the lights also changes this device."
        : light
          ? "Dimming would also move it. Only its dimmer still dims."
          : "Dimming would make it weaker, or stop it.",
    );
    setHidden(refs.effectPresets, direct || !form.place);
    refs.effect_waits.checked = form.waits;
    setHidden(refs.effectWaitsBox, !form.waits);
    if (form.waits) this._showEffectPicker(form.presence);
    const minutes = [...new Set([...LINGER, form.linger])].sort((one, other) => one - other);
    setOptions(refs.effect_linger, minutes.map((count) => [String(count), `${count} minute${count > 1 ? "s" : ""}`]), String(form.linger));

    const valid = (value, most) => Number.isInteger(Number(value)) && Number(value) >= 1 && Number(value) <= most;
    const ready =
      form.name.trim() && form.place && (!form.waits || form.presence.length) && valid(form.channel, channels ?? 8388608) && valid(form.high, 255) && (!amount || (valid(form.low, 255) && Number(form.low) <= Number(form.high)));
    const changed = !saved || Object.keys(this._effectDraft).length > 0;
    refs.effectSave.disabled = Boolean(this._savingEffect) || !ready || !changed || !known?.online;
    if (form.place && !known?.online) this._sayEffect(`Turn on ${known?.name ?? "the controller"} to change this.`);
    setHidden(refs.effectTry, !saved || !saved.model);
    refs.effectTry.disabled = changed || !saved?.online || this._isOff(saved?.outlet) || this._leftOf(saved ?? {}) > 0;
    setHidden(refs.effectRemove, !saved);
    refs.effectRemove.disabled = Boolean(this._savingEffect) || !saved?.online;
  }

  /** Home Assistant's own choice of entities, because there can be hundreds */
  async _showEffectPicker(chosen) {
    if (!this._effectPicker) {
      this._effectPicker = el("ha-form");
      Object.assign(this._effectPicker, {
        schema: [{ name: "presence", selector: { entity: { multiple: true, filter: { domain: ["binary_sensor", "input_boolean"] } } } }],
        computeLabel: () => "Sensors",
        computeHelper: () => "Such as the person and vehicle detections of your cameras. One of them is enough",
      });
      this._effectPicker.addEventListener("value-changed", (event) => {
        event.stopPropagation();
        this._editEffect({ presence: event.detail.value.presence ?? [] });
      });
      await loadForm();
      this._refs.effectPicker.append(this._effectPicker);
      chosen = this._effectAsForm().form.presence;
    }
    const picker = this._effectPicker;
    picker.hass = this._hass;
    if (JSON.stringify(picker.data?.presence) !== JSON.stringify(chosen)) picker.data = { presence: chosen };
  }

  async _saveEffect() {
    if (this._refs.effectSave.disabled) return;
    const { form, saved } = this._effectAsForm();
    const [device, model] = JSON.parse(form.place);
    const { amount } = EFFECTS[form.kind];
    this._savingEffect = true;
    this._showEffectForm();
    const done = await this._askEffects("save", device, {
      ...(saved ? { key: saved.key } : {}),
      effect: {
        name: form.name.trim(),
        kind: form.kind,
        model,
        channel: Number(form.channel),
        low: amount ? Number(form.low) : 1,
        high: Number(form.high),
        presence: form.waits ? form.presence : [],
        linger: form.linger,
      },
      ...(this._effects?.[device]?.leaves_out ? { undimmed: Boolean(form.undimmed) } : {}),
    });
    this._savingEffect = false;
    if (done) {
      this._effectId = `${device}/${done.key}`;
      this._effectDraft = {};
      // Only for a new one
      const power = saved ? "" : " Is it on a smart plug? Choose that under Outlet assignments, in Home Assistant entities.";
      this._sayEffect(`Saved.${model === null ? "" : " Try it to see whether everything is right."}${power}`);
    }
    this._showEffectForm();
  }

  async _tryEffect() {
    const { saved } = this._effectAsForm();
    if (saved && (await this._askEffects("run", saved.device, { key: saved.key, seconds: TRY }))) {
      this._sayEffect(`${saved.name} is on for ${TRY} seconds. If nothing happens, check the channel and the values.`);
    }
  }

  async _removeEffect() {
    const { saved } = this._effectAsForm();
    this._savingEffect = true;
    this._showEffectForm();
    const done = saved && (await this._askEffects("remove", saved.device, { key: saved.key }));
    this._savingEffect = false;
    if (done) this._chooseEffect("");
    else this._showEffectForm();
  }

  _buildHelp(ref, block) {
    const link = (label, path) => el("a", { href: PROJECT + path, target: "_blank", rel: "noreferrer" }, label);
    const step = (...parts) => el("li", {}, ...parts);
    block(
      "help",
      el(
        "div",
        { className: "links" },
        link("Questions and answers", "/wiki/FAQ"),
        link("Troubleshooting", "/wiki/Troubleshooting"),
        link("Suggest a feature", "/issues/new?template=feature_request.yml"),
        link("Ask a question", "/discussions"),
      ),
      ref(
        "reportPart",
        el(
          "div",
          { className: "fields" },
          el(
            "label",
            { className: "field" },
            "Report a problem",
            ref(
              "reportText",
              el("textarea", {
                rows: 4,
                maxLength: LONGEST,
                placeholder: "What did you do, what happened, and when? What did you expect?",
                oninput: () => this._forgetReport(),
              }),
            ),
          ),
          ref("reportMake", el("button", { type: "button", onclick: () => this._makeReport() }, "Make the report")),
          ref("reportError", el("p", { className: "failed", role: "alert", hidden: true })),
          ref(
            "reportSteps",
            el(
              "div",
              { className: "fields", hidden: true },
              el(
                "ol",
                { className: "steps" },
                step(
                  ref("reportFile", el("a", {}, "Download the file")),
                  ref("reportSize", el("small")),
                ),
                step(
                  ref("reportIssue", el("a", { target: "_blank", rel: "noreferrer" }, "Open GitHub")),
                  el("small", {}, "Your text and your versions are filled in. You need an account there, which is free."),
                ),
                step("Add the file, and submit", el("small", {}, "Drop it into “Report file”, or tap there to choose it.")),
              ),
              ref(
                "reportLook",
                el(
                  "button",
                  { type: "button", className: "expand", "aria-expanded": "false", onclick: () => this._lookAtReport() },
                  el("span", {}, "Look at what is in it"),
                  el("span"),
                ),
              ),
              ref("reportShown", el("pre", { className: "list", tabIndex: 0, "aria-label": "The report", hidden: true })),
            ),
          ),
          el(
            "p",
            { className: "muted" },
            "Everyone can read what is on GitHub. Addresses, passwords and tokens are taken out of the file. The names of your controllers, songs, playlists and props are not.",
          ),
        ),
      ),
    );
  }

  /** Another text needs another report. */
  _forgetReport() {
    this._report = undefined;
    setHidden(this._refs.reportSteps, true);
    setHidden(this._refs.reportError, true);
  }

  /** Have Home Assistant make the file, and get everything ready to send it. */
  async _makeReport() {
    const { _refs: refs, _hass: hass } = this;
    const told = refs.reportText.value.trim();
    this._forgetReport();
    if (!told) {
      setText(refs.reportError, "Tell what went wrong first.");
      setHidden(refs.reportError, false);
      refs.reportText.focus();
      return;
    }
    refs.reportMake.disabled = true;
    setText(refs.reportMake, "Making the report");
    try {
      const report = await hass.callWS({
        type: `${PLATFORM}/report`,
        told,
        card: {
          version: VERSION,
          browser: browserName(),
          width: Math.round(this._width ?? 0),
          blocks: this._config.blocks,
          errors: ERRORS,
        },
      });
      // The app and the browser fetch it without a login, for an hour.
      const { path } = await hass.callWS({ type: "auth/sign_path", path: report.path, expires: 3600 });
      this._report = { ...report, link: hass.hassUrl ? hass.hassUrl(path) : path };
      Object.assign(refs.reportFile, { href: this._report.link, download: report.name });
      setText(refs.reportSize, `${report.name}, ${Math.max(1, Math.round(report.size / 1024))} KB`);
      const title = /^.*?[.!?](?=\s|$)|^.*/.exec(report.told)[0].slice(0, 80);
      const fields = new URLSearchParams({ template: "bug_report.yml", title, what: report.told, versions: report.versions });
      refs.reportIssue.href = `${PROJECT}/issues/new?${fields}`;
      refs.reportLook.setAttribute("aria-expanded", "false");
      setHidden(refs.reportShown, true);
      setHidden(refs.reportSteps, false);
    } catch (error) {
      const old = error?.code === "unknown_command";
      setText(refs.reportError, old ? "Restart Home Assistant to use this." : `Could not make the report: ${error?.message || "no answer"}`);
      setHidden(refs.reportError, false);
    } finally {
      refs.reportMake.disabled = false;
      setText(refs.reportMake, "Make the report");
    }
  }

  /** Show the same file that goes to GitHub. */
  async _lookAtReport() {
    const { reportLook, reportShown } = this._refs;
    const open = reportShown.hidden;
    reportLook.setAttribute("aria-expanded", String(open));
    setHidden(reportShown, !open);
    if (!open || !this._report) return;
    setText(reportShown, "Loading");
    try {
      const answer = await fetch(this._report.link);
      setText(reportShown, answer.ok ? await answer.text() : "It is not there any more. Make the report again.");
    } catch {
      setText(reportShown, "Home Assistant does not answer.");
    }
  }

  _choosePsaTime(when) {
    this._psaWhen = when;
    for (const value of ["after_song", "now"]) this._refs[`psa_${value}`].setAttribute("aria-pressed", String(value === when));
    if (this._psas) this._showPsas();
  }

  _updatePsas() {
    // Only players have announcements, also while they are off.
    const player = this._main?.ids["sensor.show_check"];
    const admin = this._hass.user?.is_admin !== false;
    this._psaPlayer = player && this._config.blocks.includes("psa");
    this._followPsas();
    if (this._offer("psa", this._psaPlayer && this._psas && (admin || this._psas.psas.length || this._psas.voice?.announcements.length))) this._showPsas();
  }

  /** Get the announcements, and again when something happens with them. */
  _followPsas() {
    const wanted = this.isConnected && this._psaPlayer ? this._entity : undefined;
    if (wanted === this._psasOf) return;
    this._psasOf = wanted;
    this._stopPsas?.then((stop) => stop()).catch(() => undefined);
    this._stopPsas = this._psas = undefined;
    if (!wanted) return;
    const stop = (this._stopPsas = this._hass.connection.subscribeMessage(
      (psas) => {
        if (stop !== this._stopPsas) return;
        const different = !this._psas || psas.playing !== this._psas.playing;
        this._psas = psas;
        if (different) this._update();
        else this._showPsas();
      },
      { type: `${PLATFORM}/psa`, entity_id: wanted },
    ));
    stop.catch(() => undefined); // Until Home Assistant restarts, it does not know them.
  }

  _showPsas() {
    const { _refs: refs, _psas: { psas, waiting, sent, playing, online, voice } } = this;
    const spoken = voice?.announcements ?? [];
    const player = this._hass.states[this._entity];
    const active = online && ["playing", "paused"].includes(player?.state);
    const lengths = new Map((this._library?.sequences ?? []).map(({ name, length }) => [name, length]));
    setHidden(refs.psaNote, psas.length + spoken.length > 0);
    setHidden(refs.psaTimes, !active || !psas.length);
    const now = psas.find(({ file }) => file === playing);
    const next = psas.filter(({ file }) => waiting.includes(file));
    const speaks = spoken.find(({ slot }) => slot === voice.speaking);
    setText(
      this._blocks.psa.summary,
      speaks ? `Playing ${speaks.name}` : now ? `Playing ${now.name}` : next.length ? `${next[0].name} is next` : "",
    );

    const tiles = psas.map(({ file, name, source, missing: gone }) => {
      const waits = waiting.indexOf(file);
      const held = waits === 0 && sent;
      const length = lengths.get(file);
      let state = length ? clock(length) : "";
      if (gone) state = "Not in FPP any more";
      else if (file === playing) state = "Playing now";
      else if (held) state = "Plays in a moment";
      else if (waits >= 0) state = `${waits ? "Waits for its turn" : "Plays after this song"}. Tap to cancel`;
      return { file, name, source, state, on: file === playing || waits >= 0, off: !online || gone || held, waits: waits >= 0 };
    });
    const time = active ? (this._psaWhen === "now" ? " right now" : " after this song") : "";
    const show = (node, some) =>
      this._showPsaTiles(
        node,
        some.map(({ file, waits, name, source, ...tile }) => ({ id: file, name, what: waits ? `Do not play ${name}` : `Play ${name}${time}`, ...tile, waits })),
        ({ id, waits }) => this._playPsa(id, waits),
      );
    const theirs = tiles.filter(({ source }) => source === "remote_falcon");
    const own = tiles.filter(({ source }) => source !== "remote_falcon");
    show(refs.falconTiles, theirs);
    show(refs.psaTiles, own);
    this._showSource(refs.falconHead, theirs.length, "remote_falcon", "Remote Falcon", "Between the songs");
    // Without any others, it is clear where they come from.
    this._showSource(refs.psaHead, own.length && theirs.length + spoken.length, undefined, "Chosen here", "Between the songs");

    setHidden(refs.voice, !spoken.length);
    if (spoken.length) {
      this._showSource(refs.voiceHead, 1, "announcement_assistant", "Announcement Assistant", active ? "Over the music, which gets quieter" : "Over the music");
      this._showPsaTiles(
        refs.voiceTiles,
        spoken.map(({ slot, name, length, missing: gone, spaced, interrupts }) => {
          const on = slot === voice.speaking;
          const state = on ? `Playing now${voice.stops ? ". Tap to stop" : ""}` : gone ? "Not in FPP any more" : spaced ? "Its file has a space in its name" : length ? clock(length) : "";
          // Only one at a time, except when it may stop the other one.
          const off = !online || (on ? !voice.stops : (gone || (speaks !== undefined && !interrupts)));
          return { id: String(slot), name, state, on, off, what: on && voice.stops ? `Stop ${name}` : `Play ${name} over the music` };
        }),
        ({ id, on }) => this._speak(Number(id), on),
      );
      setHidden(refs.voiceNote, !voice.phones);
    }
    const admin = this._hass.user?.is_admin !== false;
    setHidden(refs.psaButton, !admin);
    if (!refs.psaForm.hidden) this._showPsaForm();
    this._sayPlan();
    // Until Home Assistant restarts after an update, it does not know this.
    const plans = admin && this._psas.plan && (psas.length > 0 || (this._psas.plan.voice && spoken.length > 0));
    setHidden(refs.planButton, !plans);
    if (!plans) setHidden(refs.planForm, true);
    if (!refs.planForm.hidden) this._showPlan();
  }

  /** Who brings the announcements below, with the picture of the plugin. */
  _showSource(node, shown, plugin, name, when) {
    setHidden(node, !shown);
    if (!shown) return;
    if (!node.firstChild) {
      const icon = plugin ? this._pluginIcon(plugin) : el("span", { className: "logo" }, el("ha-icon", { icon: "mdi:playlist-music" }));
      node.append(icon, el("b", {}, name), el("span"));
    }
    setText(node.lastChild, when);
  }

  /** What plays by itself next, for everyone */
  _sayPlan() {
    const { _refs: refs, _psas: { psas, waiting, plan } } = this;
    const { turns, moments = [], next, left, at, falcon, voice } = plan ?? {};
    const name = psas.find(({ file }) => file === next)?.name;
    const every = ({ every: count, unit }) => (count === 1 ? `after every ${unit === "songs" ? "song" : "minute"}` : `every ${count} ${unit}`);
    let text = "";
    if (falcon && turns) text = "Remote Falcon plays PSAs by itself this evening, so yours do not take turns.";
    else if (waiting.length) text = "";
    else if (left !== null && left !== undefined) text = `${name} plays by itself after ${left > 1 ? `${left} more songs` : left ? "the next song" : "this song"}.`;
    else if (at) text = `${name} plays by itself around ${this._time(new Date(at * 1000))}.`;
    const spoken = this._psas.voice?.announcements.find(({ slot }) => slot === voice?.next)?.name;
    if (spoken && voice.left !== null) text += ` ${spoken} plays over the music ${voice.left > 1 ? `in ${voice.left} songs` : voice.left ? "in the next song" : "in this song"}.`;
    else if (spoken && voice.at) text += ` ${spoken} plays over the music around ${this._time(new Date(voice.at * 1000))}.`;
    text = text.trim();
    setText(refs.psaPlan, text);
    setHidden(refs.psaPlan, !text);
    const count = moments.length + (voice?.moments.length ?? 0);
    const said = [turns, voice?.turns].filter(Boolean).map(every);
    if (count) said.push(`${count} moment${count > 1 ? "s" : ""}`);
    setText(refs.planBrief, said.join(", ").replace(/^./, (one) => one.toUpperCase()) || "Off");
  }

  _togglePlan() {
    const { planForm, planButton } = this._refs;
    const open = planForm.hidden;
    setHidden(planForm, !open);
    planButton.setAttribute("aria-expanded", String(open));
    this._momentDraft = undefined;
    if (open) this._showPlan();
  }

  _showPlan() {
    const { _refs: refs, _psas: { psas, voice, plan: { turns, moments, voice: over }, remote_falcon: falcon } } = this;
    const spoken = over ? voice?.announcements ?? [] : [];
    const show = (select, current) => {
      const options = Object.entries(TURNS).flatMap(([unit, counts]) =>
        [...new Set([...counts, ...(current?.unit === unit ? [current.every] : [])])]
          .sort((one, other) => one - other)
          .map((count) => [`${unit}:${count}`, count === 1 ? "One after every song" : `One every ${count} ${unit}`]),
      );
      setOptions(select, [["", "Off"], ...options], current ? `${current.unit}:${current.every}` : "");
    };
    show(refs.planEvery, turns);
    setHidden(refs.planTurns, !psas.length);
    setHidden(refs.planFalcon, !falcon || !turns);
    this._showTurnChoice(refs.planFiles, psas, turns?.files, (files) => this._savePlan({ turns: { ...turns, files } }));
    show(refs.planSpokenEvery, over?.turns);
    setHidden(refs.planSpoken, !spoken.length && !over?.turns);
    // By what they are called in the plugin, also when a recording has a new name
    const chosen = over?.turns?.announcements.map((one) => this._findSpoken(one)?.file ?? one.file);
    this._showTurnChoice(refs.planSpokenFiles, spoken, chosen, (files) =>
      this._savePlan({ turns: { ...over.turns, announcements: spoken.filter(({ file }) => files.includes(file)).map(({ file, name }) => ({ file, name })) } }, true),
    );
    const all = [...moments.map((moment) => [moment, false]), ...(over?.moments ?? []).map((moment) => [moment, true])];
    const said = all.map(([moment, music]) => this._describeMoment(moment, music));
    const key = JSON.stringify([said, this._momentDraft?.key]);
    if (refs.planMoments.dataset.key !== key) {
      refs.planMoments.dataset.key = key;
      refs.planMoments.replaceChildren(
        ...said.map(([name, when], index) => {
          const [moment, music] = all[index];
          const button = (title, icon, onclick) =>
            el("button", { type: "button", className: "icon", title, "aria-label": `${title} ${name}, ${when}`, onclick }, el("ha-icon", { icon }));
          return el(
            "li",
            { className: this._momentDraft?.key === moment.key ? "edited" : "" },
            el("span", {}, name, el("small", {}, when)),
            button("Change", "mdi:pencil-outline", () => this._changeMoment(moment, music)),
            button("Remove", "mdi:close", () => this._savePlan({ moments: (music ? over.moments : moments).filter(({ key: one }) => one !== moment.key) }, music)),
          );
        }),
      );
    }
    setText(
      refs.planHelp,
      [
        "Only during a show.",
        psas.length ? "A PSA appears above before it plays, and a tap there takes it back." : "",
        spoken.length ? "What plays over the music comes at once, or at the beginning of the next song if this one is almost over." : "",
      ].filter(Boolean).join(" "),
    );
    this._showMomentForm();
  }

  /** Which ones take turns, when there are several */
  _showTurnChoice(node, known, files, save) {
    setHidden(node, !files || known.length < 2);
    const key = JSON.stringify([known.map(({ file, name }) => [file, name]), files]);
    if (node.dataset.key === key) return;
    const focused = this.shadowRoot.activeElement?.dataset.file;
    node.dataset.key = key;
    node.replaceChildren(
      ...known.map(({ file, name }) => {
        const checked = Boolean(files?.includes(file));
        // The last one stays: without any, it is off.
        const input = el("input", { type: "checkbox", checked, disabled: checked && files.length === 1 });
        input.dataset.file = file;
        input.onchange = () => save(known.map((one) => one.file).filter((one) => (one === file ? input.checked : files.includes(one))));
        return el("label", { className: "lasting" }, input, el("span", {}, name));
      }),
    );
    if (focused !== undefined) [...node.querySelectorAll("input")].find((input) => input.dataset.file === focused)?.focus();
  }

  /** The announcement that someone meant, as Home Assistant finds it */
  _findSpoken({ file, name }) {
    const known = this._psas.voice?.announcements ?? [];
    return known.find((one) => one.file === file) ?? known.find((one) => one.name.toLowerCase() === name.toLowerCase());
  }

  /** "Tune to 88.1" and "10 minutes before the show ends" */
  _describeMoment({ file, name: known, when, minutes, time, entity, above, lasts, pause, now, alert, camera }, music) {
    const there = music ? this._findSpoken({ file, name: known }) : this._psas.psas.find((psa) => psa.file === file);
    const name = there?.name ?? known ?? file;
    const gone = music && this._psas.voice && !there ? "Not in Announcement Assistant any more. " : "";
    // Without any PSAs, all of them are over the music.
    const tell = (text) => [name, `${gone}${text}${music && this._psas.psas.length ? ", over the music" : ""}`];
    if (when === "end") return tell(minutes ? `${minutes} minutes before the show ends` : "At the end of the last song");
    if (when === "time") return tell(`At ${this._time(new Date(`2026-01-01T${time}:00Z`), "UTC")}`);
    const state = this._hass.states[entity];
    const thing = state?.attributes.friendly_name ?? entity;
    const what = above === undefined ? `When ${thing} is on` : `When ${entity.startsWith("weather.") ? `the wind (${thing})` : thing} is above ${above}${this._unitOf(entity)}`;
    const often = pause ? `at most ${this._everyMinutes(pause)}` : "once in a show";
    return tell(`${what}${lasts ? ` for ${this._shortTime(lasts)}` : ""}, ${often}${now ? ", right now" : ""}${alert ? `, with a message${camera ? " and a picture" : ""}` : ""}`);
  }

  _everyMinutes(count) {
    return count === 1 ? "every minute" : count === 60 ? "every hour" : `every ${count} minutes`;
  }

  _shortTime(seconds) {
    const [count, unit] = seconds < 60 ? [seconds, "second"] : [Math.round(seconds / 60), "minute"];
    return `${count} ${unit}${count === 1 ? "" : "s"}`;
  }

  _unitOf(entity) {
    const { attributes = {} } = this._hass.states[entity] ?? {};
    const unit = entity.startsWith("weather.") ? attributes.wind_speed_unit : attributes.unit_of_measurement;
    return unit ? ` ${unit}` : "";
  }

  _editMoment(change) {
    this._momentDraft = change && { ...this._momentDraft, ...change };
    this._showPlan();
  }

  _changeMoment(moment, music) {
    const { file, name, now = false, alert = false, lasts = 0, camera = "", above = "", ...rest } = moment;
    const there = music ? this._findSpoken({ file, name })?.file ?? file : file;
    this._momentDraft = { now, alert, lasts, camera, above, time: "", entity: "", minutes: 10, ...rest, was: music, what: `${music ? "say" : "psa"}:${there}` };
    this._showPlan();
    this._refs.planAdd.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  /** Everything that can play, those over the music last */
  _playable() {
    const { psas, voice, plan } = this._psas;
    const spoken = plan.voice ? voice?.announcements ?? [] : [];
    const both = psas.length && spoken.length;
    return [
      ...psas.map(({ file, name }) => [`psa:${file}`, both ? `Between the songs: ${name}` : name]),
      ...spoken.map(({ file, name }) => [`say:${file}`, both ? `Over the music: ${name}` : name]),
    ];
  }

  _momentAsForm() {
    return { what: this._playable()[0]?.[0] ?? "", when: "end", minutes: 10, time: "", entity: "", above: "", lasts: 0, pause: 15, now: false, alert: false, ...this._momentDraft };
  }

  /** The camera that a sensor belongs to, if it does */
  _cameraOf(entity) {
    const device = this._hass.entities?.[entity]?.device_id;
    if (!device) return "";
    const cameras = Object.values(this._hass.entities)
      .filter((one) => one.device_id === device && one.entity_id.startsWith("camera.") && !one.hidden && this._hass.states[one.entity_id])
      .map((one) => one.entity_id);
    // A doorbell can have a second one, which looks at the floor.
    return cameras.find((id) => !/package/i.test(`${id} ${this._hass.states[id].attributes.friendly_name}`)) ?? cameras[0] ?? "";
  }

  _showMomentForm() {
    const { _refs: refs, _psas: { plan } } = this;
    const form = this._momentAsForm();
    const music = form.what.startsWith("say:");
    const playable = this._playable();
    if (!playable.some(([id]) => id === form.what)) playable.push([form.what, "Not there any more"]);
    setOptions(refs.momentFile, playable, form.what);
    setOptions(refs.momentWhen, [["end", "Before the show ends"], ["time", "At a time"], ["entity", "When something happens"]], form.when);
    const minutes = [...new Set([...(music ? [0] : []), ...BEFORE_END, form.minutes || (music ? 0 : 10)])].sort((one, other) => one - other);
    setOptions(refs.momentMinutes, minutes.map((count) => [String(count), count ? `${count} minutes` : "At the end of the last song"]), String(music ? form.minutes : form.minutes || 10));
    setOptions(refs.momentLasts, [...new Set([...LASTS, form.lasts])].sort((one, other) => one - other).map((count) => [String(count), count ? this._shortTime(count).replace(/^/, "At least ") : "A moment is enough"]), String(form.lasts));
    const pauses = [...new Set([...PAUSES, ...(form.pause ? [form.pause] : [])])].sort((one, other) => one - other);
    setOptions(refs.momentPause, [...pauses.map((count) => [String(count), this._everyMinutes(count).replace(/^./, (one) => one.toUpperCase())]), ["0", "Once in a show"]], String(form.pause));
    const sensor = form.when === "entity";
    const number = sensor && Boolean(form.entity) && !/^(binary_sensor|input_boolean)\./.test(form.entity);
    setHidden(refs.momentMinutesField, form.when !== "end");
    setHidden(refs.momentTimeField, form.when !== "time");
    for (const field of [refs.momentPicker, refs.momentLastsField, refs.momentPauseField, refs.momentAlertField]) setHidden(field, !sensor);
    // Until Home Assistant restarts after an update, it does not know these.
    if (!plan.voice) for (const field of [refs.momentLastsField, refs.momentAlertField]) setHidden(field, true);
    setHidden(refs.momentNowField, !sensor || music);
    setHidden(refs.momentAboveField, !number);
    if (number) setText(refs.momentAboveLabel, `${form.entity.startsWith("weather.") ? "Wind or gusts" : "Its value"} above${this._unitOf(form.entity).replace(/(\S+)$/, "($1)")}`);
    const active = this.shadowRoot.activeElement;
    for (const [input, value] of [[refs.momentTime, form.time], [refs.momentAbove, form.above]]) if (input !== active && input.value !== String(value)) input.value = value;
    refs.momentNow.checked = form.now;
    refs.momentAlert.checked = form.alert;
    setHidden(refs.momentNobody, !sensor || !form.alert || plan.phones !== 0);
    setHidden(refs.momentCamera, !sensor || !form.alert);
    if (sensor) {
      this._showPicker(refs.momentPicker, "entity", form.entity, {
        domain: WATCHED,
        label: "What has to happen?",
        help: () => "Something that is on, such as a person in front of a camera, or a number above a limit, such as the wind of your weather service",
      });
      if (form.alert) {
        const own = this._cameraOf(form.entity);
        this._showPicker(refs.momentCamera, "camera", form.camera ?? own, {
          domain: ["camera"],
          label: "Camera for the picture",
          help: () => {
            const { camera, entity } = this._momentAsForm();
            const found = this._cameraOf(entity);
            return found && (camera ?? found) === found ? "It belongs to this sensor. The picture is taken as soon as it happens" : "You can leave this out. Then the message has no picture";
          },
        });
      }
    }
    const ready = playable.length && form.what && (form.when === "end" || (form.when === "time" ? form.time : form.entity && (!number || (form.above !== "" && Number.isFinite(Number(form.above))))));
    const list = (music ? plan.voice?.moments : plan.moments) ?? [];
    refs.momentAdd.disabled = !ready || (!form.key && list.length >= 20);
    setText(refs.momentAdd, form.key ? "Save" : "Add this moment");
    setHidden(refs.momentCancel, !form.key);
  }

  /** Home Assistant's own way to choose an entity */
  async _showPicker(node, name, chosen, { domain, label, help }) {
    const pickers = (this._pickers ??= new Map());
    let picker = pickers.get(name);
    if (!picker) {
      pickers.set(name, (picker = el("ha-form")));
      Object.assign(picker, {
        schema: [{ name, selector: { entity: { filter: { domain } } } }],
        computeLabel: () => label,
      });
      picker.addEventListener("value-changed", (event) => {
        event.stopPropagation();
        const value = event.detail.value[name] ?? "";
        // Another sensor has another camera.
        this._editMoment({ [name]: value, ...(name === "entity" ? { camera: undefined } : {}) });
      });
      await loadForm();
      node.append(picker);
      const form = this._momentAsForm();
      chosen = name === "entity" ? form.entity : form.camera ?? this._cameraOf(form.entity);
    }
    picker.computeHelper = help;
    picker.hass = this._hass;
    if (!picker.data || (picker.data[name] ?? "") !== chosen) picker.data = { [name]: chosen };
  }

  async _addMoment() {
    if (this._refs.momentAdd.disabled) return;
    const form = this._momentAsForm();
    const { key: old, was, what, when, minutes, time, entity, above, lasts, pause, now, alert } = form;
    const music = what.startsWith("say:");
    const key = old ?? `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
    const camera = alert && (form.camera ?? this._cameraOf(entity));
    const how = {
      end: { minutes: music ? minutes : minutes || 10 },
      time: { time: time.slice(0, 5) },
      entity: {
        entity,
        pause,
        ...(music ? {} : { now }),
        ...(lasts ? { lasts } : {}),
        ...(alert ? { alert } : {}),
        ...(camera ? { camera } : {}),
        ...(above !== "" && !/^(binary_sensor|input_boolean)\./.test(entity) ? { above: Number(above) } : {}),
      },
    }[when];
    const file = what.slice(4);
    const { plan, voice } = this._psas;
    const name = music && { name: voice?.announcements.find((one) => one.file === file)?.name ?? file };
    const moment = { key, file, ...name, when, ...how };
    const list = (over) => (over ? plan.voice?.moments : plan.moments) ?? [];
    const same = list(music).some((one) => one.key === key);
    const moments = same ? list(music).map((one) => (one.key === key ? moment : one)) : [...list(music), moment];
    if (!(await this._savePlan({ moments }, music))) return;
    // It was between the songs before, or the other way round.
    if (old && was !== music) await this._savePlan({ moments: list(was).filter((one) => one.key !== key) }, was);
    this._editMoment(undefined);
  }

  _chooseTurns(value, music = false) {
    const [unit, every] = value.split(":");
    const { psas, voice, plan } = this._psas;
    if (!value) return this._savePlan({ turns: null }, music);
    const all = music
      ? { announcements: plan.voice.turns?.announcements ?? voice.announcements.map(({ file, name }) => ({ file, name })) }
      : { files: plan.turns?.files ?? psas.map(({ file }) => file) };
    return this._savePlan({ turns: { unit, every: Number(every), ...all } }, music);
  }

  async _savePlan(change, music = false) {
    this._tellPsa();
    const { turns, moments } = { ...(music ? this._psas.plan.voice : this._psas.plan), ...change };
    try {
      await this._hass.callWS({ type: `${PLATFORM}/${music ? "announcement" : "psa"}/plan`, entity_id: this._psasOf, turns, moments });
      return true;
    } catch (error) {
      this._tellPsa(`Could not save this: ${error?.message || "no answer"}`);
      this._showPlan();
      return false;
    }
  }

  /** Tiles to tap, which keep the focus when they change. */
  _showPsaTiles(node, tiles, act) {
    const key = JSON.stringify(tiles);
    if (node.dataset.key === key) return;
    const focused = this.shadowRoot.activeElement?.dataset.tile;
    node.dataset.key = key;
    node.replaceChildren(
      ...tiles.map((item) => {
        const { id, name, state, what, on, off } = item;
        const tile = el(
          "button",
          { type: "button", className: on ? "on" : "", disabled: off, "aria-label": state ? `${what}. ${state}` : what, onclick: () => act(item) },
          el("span", {}, name),
          state ? el("small", {}, state) : "",
        );
        tile.dataset.tile = id;
        return tile;
      }),
    );
    if (focused !== undefined) [...node.children].find((tile) => tile.dataset.tile === focused)?.focus();
  }

  /** Play or stop an announcement of the plugin Announcement Assistant. */
  async _speak(slot, stop) {
    this._tellPsa();
    try {
      await this._hass.callWS({ type: `${PLATFORM}/announcement/${stop ? "stop" : "play"}`, entity_id: this._psasOf, ...(stop ? {} : { slot }) });
    } catch (error) {
      this._tellPsa(`This did not work: ${error?.message || "no answer"}`);
    }
  }

  _tellPsa(text = "") {
    setText(this._refs.psaError, text);
    setHidden(this._refs.psaError, !text);
  }

  async _playPsa(file, waits) {
    this._tellPsa();
    try {
      const message = waits ? { type: `${PLATFORM}/psa/cancel` } : { type: `${PLATFORM}/psa/play`, when: this._psaWhen };
      const { done = true } = (await this._hass.callWS({ ...message, entity_id: this._psasOf, file })) ?? {};
      if (!done) this._tellPsa("FPP has it already, so it plays in a moment.");
      // The next tap is a gentle one again.
      this._choosePsaTime("after_song");
    } catch (error) {
      this._tellPsa(`This did not work: ${error?.message || "no answer"}`);
    }
  }

  _togglePsaForm() {
    const { psaForm, psaButton, psaFields } = this._refs;
    const open = psaForm.hidden;
    setHidden(psaForm, !open);
    psaButton.setAttribute("aria-expanded", String(open));
    delete psaFields.dataset.key;
    if (open) this._showPsaForm();
  }

  _showPsaForm() {
    const { _refs: refs, _psas: { psas, online, voice, remote_falcon: falcon } } = this;
    setText(
      refs.psaFalcon,
      falcon === "asked"
        ? "PSAs from Remote Falcon appear here by themselves, at the latest when Remote Falcon has played them. Those that you remove stay away."
        : "Do you have PSAs in Remote Falcon? With your Remote Falcon API token, they appear here by themselves.",
    );
    setHidden(refs.psaFalcon, !falcon);
    setText(
      refs.voiceHelp,
      voice?.announcements.length
        ? "What plays over the music comes from the plugin Announcement Assistant. Change it there, in FPP."
        : "Announcement Assistant has no announcements yet. Choose the recordings on its page in FPP, and they appear here.",
    );
    setHidden(refs.voiceHelp, !voice);
    const key = JSON.stringify(psas);
    if (refs.psaFields.dataset.key !== key) {
      refs.psaFields.dataset.key = key;
      refs.psaFields.replaceChildren(
        ...psas.map(({ file, name, source }, index) => {
          const plain = file.replace(/\.fseq$/, "");
          const input = el("input", { type: "text", maxLength: 100, value: name, "aria-label": `Name of ${plain}` });
          input.onchange = () => this._savePsas(psas.map((psa, at) => (at === index ? { ...psa, name: input.value.trim() || plain } : psa)));
          return el(
            "div",
            { className: "psaname" },
            el("label", { className: "field" }, source === "remote_falcon" ? `${plain}, from Remote Falcon` : plain, input),
            el(
              "button",
              { type: "button", className: "icon", title: "Remove", "aria-label": `Remove ${name}`, onclick: () => this._savePsas(psas.filter((_, at) => at !== index)) },
              el("ha-icon", { icon: "mdi:close" }),
            ),
          );
        }),
      );
    }
    const { playlists = [], sequences = [] } = this._library ?? {};
    const chosen = new Set(psas.map(({ file }) => file));
    const short = (length) => (length ? ` (${clock(length)})` : "");
    const options = [
      // The short ones are what people look for.
      ...[...sequences]
        .sort((one, other) => (one.length || 1e6) - (other.length || 1e6))
        .map(({ name, length }) => [name, `Sequence: ${name.replace(/\.fseq$/, "")}${short(length)}`]),
      ...playlists.map(({ name }) => [name, `Playlist: ${name}`]),
    ].filter(([name]) => !chosen.has(name));
    let title = "Add a sequence or playlist";
    if (!options.length) title = online ? "Nothing else to add" : "Turn on the player to add more";
    setOptions(refs.psaAdd, [["", title], ...options], "");
    refs.psaAdd.disabled = !options.length;
  }

  _addPsa() {
    const file = this._refs.psaAdd.value;
    if (file) this._savePsas([...this._psas.psas, { file, name: file.replace(/\.fseq$/, "") }]);
  }

  async _savePsas(psas) {
    this._tellPsa();
    try {
      await this._hass.callWS({
        type: `${PLATFORM}/psa/choose`,
        entity_id: this._psasOf,
        psas: psas.map(({ file, name }) => ({ file, name })),
      });
    } catch (error) {
      this._tellPsa(`Could not save this: ${error?.message || "no answer"}`);
    }
  }

  // Things from elsewhere in Home Assistant

  /** Hear which outlet powers which controller. */
  _followPower() {
    if (this.isConnected === Boolean(this._stopPower) || (this.isConnected && !this._hass)) return;
    if (!this.isConnected) {
      this._stopPower.then((stop) => stop()).catch(() => undefined);
      this._stopPower = undefined;
      return;
    }
    this._stopPower = this._hass.connection.subscribeMessage(
      (power) => {
        const before = this._power ?? {};
        this._power = power;
        this._watchExtras();
        this._update();
        // Someone changed settings, maybe on another card.
        for (const [id, { changed }] of Object.entries(power)) {
          if (before[id] && before[id].changed !== changed) this._refreshForms(id);
        }
      },
      { type: `${PLATFORM}/power` },
    );
    // Until Home Assistant restarts after an update, there is no such thing.
    this._stopPower.catch(() => undefined);
  }

  /** Show the settings of a controller as they are now, where they are open. */
  _refreshForms(id) {
    if (id === this._main?.id && this._opened.check && !this._savingCheck) this._askCheckOptions();
    const row = this._rows.get(id);
    if (row && !row.set.form.hidden && !row.set.save.disabled) this._refreshSettings(row);
    const falcon = this._services.get(`remote_falcon ${id}`);
    if (falcon?.messages.options) this._askMessages(falcon);
  }

  /** Why a controller is expected not to answer: its outlet is off, or just went on. */
  _away(controller) {
    return this._awayBy(this._power?.[controller?.id], "The controller needs");
  }

  _awayBy(power, needs) {
    const outlet = this._hass.states[power?.outlet];
    const name = outlet?.attributes.friendly_name ?? outlet?.entity_id;
    if (outlet?.state === "off") return { word: "Off", text: `${name} is off.` };
    if (outlet?.state !== "on") return undefined;
    if (power.shutdown?.stage) {
      return { word: "Shutting down", text: `${name} goes off when it is done.` };
    }
    // Not its last change, which is also a restart of Home Assistant.
    const left = START_TIME - (Date.now() - new Date(power.on_since ?? 0));
    if (left <= 0) return undefined;
    clearTimeout(this._startTimer);
    this._startTimer = setTimeout(() => this._update(), left + 500);
    return { word: "Starting", text: `${name} is on. ${needs} a moment to start.` };
  }

  /** What another controller tells about one that Home Assistant cannot reach. */
  _heard(controller) {
    if (!missing(this._state(controller, "media_player.player"))) return undefined;
    return this._power?.[controller?.id]?.heard ?? undefined;
  }

  /** What someone added that only has an outlet, such as an FM transmitter. */
  _things() {
    return this._controllers.flatMap(({ id }) => (this._power?.[id]?.things ?? []).map((thing) => ({ ...thing, id })));
  }

  /** The devices that someone set up as effects, with their outlets */
  _poweredEffects() {
    return this._controllers.flatMap(({ id, name: controller }) =>
      (this._power?.[id]?.effects ?? []).map((effect) => ({ ...effect, id, controller })),
    );
  }

  /** The WLED boards that someone added to the show. */
  _findBoards() {
    return (this._controllers ?? []).flatMap(({ id: player }) =>
      (this._power?.[player]?.boards ?? []).flatMap(({ device, ...power }) => {
        const board = this._wled?.get(device);
        return board ? [{ ...board, player, power }] : [];
      }),
    );
  }

  /** The controllers of other makers that someone added to the show. */
  _findOthers() {
    return (this._controllers ?? []).flatMap(({ id: player }) =>
      (this._power?.[player]?.others ?? []).map(({ key, outlet, on_since, ...board }) => ({
        ...board,
        id: key,
        player,
        power: { outlet, on_since },
      })),
    );
  }

  _isOff(outlet) {
    return this._hass.states[outlet]?.state === "off";
  }

  /** The receivers of a controller whose outlet is off, by outlet. */
  _darkReceivers(receivers = []) {
    const off = new Map();
    for (const { name, outlet } of receivers) {
      const state = this._hass.states[outlet];
      if (state?.state !== "off") continue;
      const label = state.attributes.friendly_name ?? outlet;
      off.set(label, [...(off.get(label) ?? []), name]);
    }
    return [...off].map(([label, names]) =>
      `${names.length > 1 ? "Receivers" : "Receiver"} ${names.join(", ")} without power: ${label} is off`,
    );
  }

  _updateEntities() {
    const { _refs: refs, _config: config, _hass: hass, _power: power } = this;
    // For each outlet, the controllers on it, and what to call all that is on it
    const powered = new Map();
    const of = (outlet) => {
      if (!powered.has(outlet)) powered.set(outlet, { controllers: [], names: [] });
      return powered.get(outlet);
    };
    const addReceivers = (controller, receivers = []) => {
      const others = new Map();
      for (const { name, outlet: other } of receivers) if (other && other !== ALWAYS) others.set(other, [...(others.get(other) ?? []), name]);
      for (const [other, names] of others) {
        of(other).names.push(`${controller.name} receiver${names.length > 1 ? "s" : ""} ${names.join(", ")}`);
      }
    };
    for (const controller of this._controllers) {
      const { outlet, receivers } = power?.[controller.id] ?? {};
      if (outlet && outlet !== ALWAYS) {
        of(outlet).controllers.push(controller);
        of(outlet).names.push(controller.name);
      }
      addReceivers(controller, receivers);
    }
    for (const board of [...this._boards, ...this._others]) {
      const { outlet } = board.power;
      if (outlet && outlet !== ALWAYS) of(outlet).names.push(board.name);
      addReceivers(board, board.receivers);
    }
    const things = [...this._things(), ...this._poweredEffects()];
    for (const { name, outlet } of things) if (outlet && outlet !== ALWAYS) of(outlet).names.push(name);
    const outlets = [...powered.keys()];
    const others = config.power.filter((id) => !powered.has(id));
    // A list from before keeps working until Home Assistant has the new version.
    const can = power && this._controllers.length && hass.user?.is_admin !== false;
    setHidden(refs.outletsSection, !outlets.length && !can);
    setHidden(refs.outletBox, !can);
    const all = this._controllers.flatMap(({ id }) => {
      const { outlet, receivers = [] } = power?.[id] ?? {};
      return [outlet, ...receivers.map((receiver) => receiver.outlet)];
    });
    all.push(
      ...[...this._boards, ...this._others].flatMap(({ power: { outlet }, receivers = [] }) => [outlet, ...receivers.map((receiver) => receiver.outlet)]),
      ...things.map(({ outlet }) => outlet),
    );
    const known = all.filter(Boolean).length;
    setText(refs.outletKnown, known === all.length ? `All ${known} assigned` : `${known} of ${all.length} assigned`);
    setHidden(refs.switchesSection, !others.length);
    setHidden(refs.automationsSection, !config.automations.length);
    if (!this._offer("entities", outlets.length || config.power.length || config.automations.length)) return;

    const shutdownOf = (id) => power[powered.get(id).controllers[0]?.id]?.shutdown;
    // One that did not work asks again.
    this._cutting ??= outlets.find((id) => shutdownOf(id)?.error);
    const lit = this._showTiles(refs.outlets, outlets, (id) => powered.get(id));
    setHidden(refs.outlets, !outlets.length);
    if (!outlets.includes(this._cutting)) this._cutting = undefined;
    setHidden(refs.cutBox, !this._cutting);
    if (this._cutting) {
      const { running } = refs.outlets.children[outlets.indexOf(this._cutting)];
      const names = new Intl.ListFormat("en").format(running.map(({ name }) => name));
      const several = running.length > 1;
      const outlet = hass.states[this._cutting].attributes.friendly_name ?? this._cutting;
      const show = !this._isRunning(this._main) ? ""
        : running.includes(this._main) ? " This ends the show."
          : ` The show goes on without ${several ? "them" : "it"}.`;
      const { error } = shutdownOf(this._cutting) ?? {};
      const too = [...[...this._boards, ...this._others].map(({ name, power }) => ({ name, ...power })), ...things]
        .filter(({ outlet: id }) => id === this._cutting)
        .map(({ name }) => name);
      const also = too.length ? ` It also turns off ${new Intl.ListFormat("en").format(too)}.` : "";
      setText(
        refs.cutText,
        `${error ? `${error}. ` : ""}${names} ${several ? "are" : "is"} still running on ${outlet}. ` +
          `Cutting the power can damage ${several ? "their SD cards" : "its SD card"}.${also}${show}`,
      );
    }
    setText(refs.outletsCount, outlets.length ? `${lit} of ${outlets.length} on` : "");
    const on = this._showTiles(refs.switches, others);
    setText(refs.switchesCount, `${on} of ${others.length} on`);
    const enabled = this._updateAutomations();
    setText(refs.automationsCount, `${enabled} of ${config.automations.length} enabled`);
    this._summarize(
      "entities",
      outlets.length
        ? `Power ${lit === 0 ? "off" : lit === outlets.length ? "on" : `${lit} of ${outlets.length} on`}`
        : others.length
          ? `${on} of ${others.length} on`
          : `${enabled} of ${config.automations.length} enabled`,
    );
    if (!refs.outletForm.hidden) this._showOutletForm();
  }

  /** Switches to tap, and how many of them are on. */
  _showTiles(box, ids, on = () => ({ controllers: [], names: [] })) {
    const key = JSON.stringify(ids);
    if (key !== box.dataset.key) {
      box.dataset.key = key;
      box.replaceChildren(
        ...ids.map((id) => {
          const tile = el(
            "button",
            { className: "tile", type: "button", role: "switch", onclick: () => this._tapTile(tile, id) },
            el("ha-icon"),
            el("div", {}, el("span"), el("small", { hidden: true })),
          );
          return tile;
        }),
      );
    }
    let count = 0;
    ids.forEach((id, index) => {
      const state = this._hass.states[id];
      const tile = box.children[index];
      const [icon, words] = tile.children;
      const [name, small] = words.children;
      const lit = state?.state === "on";
      count += lit;
      const label = state?.attributes.friendly_name ?? id;
      icon.setAttribute("icon", state?.attributes.icon ?? ICONS[id.split(".")[0]] ?? "mdi:power");
      setText(name, label);
      const { controllers, names } = on(id);
      tile.running = controllers.filter((one) => !missing(this._state(one, "media_player.player")));
      if (this._cutting === id && (!lit || !tile.running.length)) this._cutting = undefined;
      // "45-48 A" stays on one line.
      const all = names.join(", ").replace(/(\d+)-(\d+)( [A-F])?/g, (text) => text.replace("-", "\u2011").replace(" ", "\u00a0"));
      const stages = { stopping: "Stopping", shutting_down: "Shutting down", finishing: "Going off in a moment" };
      const busy = stages[controllers.map((one) => this._power?.[one.id]?.shutdown?.stage).find(Boolean)];
      if (busy && this._cutting === id) this._cutting = undefined;
      setText(small, busy ?? all);
      setHidden(small, !small.textContent);
      tile.classList.toggle("asked", this._cutting === id);
      tile.title = missing(state) ? `${label} is not available` : label;
      tile.setAttribute("aria-checked", String(lit));
      tile.disabled = missing(state) || Boolean(busy);
    });
    return count;
  }

  /** Cutting the power of a controller that runs needs a second thought. */
  _tapTile(tile, id) {
    const on = this._hass.states[id]?.state === "on";
    if (on && tile.running.length) this._askToCut(this._cutting === id ? undefined : id);
    else this._call("homeassistant", on ? "turn_off" : "turn_on", id);
  }

  _askToCut(id) {
    this._cutting = id;
    this._updateEntities();
    if (id) this._refs.cutBox.scrollIntoView({ block: "nearest" });
  }

  /** Have FPP shut down on all controllers of the outlet, which then goes off. */
  async _shutDown() {
    const outlet = this._cutting;
    this._askToCut(undefined);
    try {
      await this._hass.callWS({ type: `${PLATFORM}/power/shut_down`, outlet });
    } catch (error) {
      this._askToCut(outlet);
      setText(
        this._refs.cutText,
        error.code === "unknown_command" ? "Restart Home Assistant to use this." : `Could not do this: ${error.message}`,
      );
    }
  }

  async _dismissCut() {
    const outlet = this._cutting;
    this._cutting = undefined;
    const failed = Object.values(this._power).some((one) => one.outlet === outlet && one.shutdown?.error);
    if (failed) {
      await this._hass.callWS({ type: `${PLATFORM}/power/shut_down`, outlet, dismiss: true }).catch(() => undefined);
    }
    this._askToCut(undefined);
  }

  _cutPower() {
    this._call("homeassistant", "turn_off", this._cutting);
    this._dismissCut();
  }

  _toggleOutlets() {
    const { _refs: refs } = this;
    const open = refs.outletForm.hidden;
    setHidden(refs.outletForm, !open);
    refs.outletButton.setAttribute("aria-expanded", String(open));
    setHidden(refs.outletError, true);
    if (open) this._showOutletForm();
    else this._editThing(undefined);
  }

  /** Name something and choose its outlet: a new one, one that is there, or none. */
  _editThing(thing) {
    const { _refs: refs } = this;
    this._thing = thing;
    setHidden(refs.thingForm, !thing);
    setHidden(refs.thingAdd, Boolean(thing));
    if (!thing) return;
    setHidden(refs.outletError, true);
    refs.thingName.value = thing.name ?? "";
    refs.thingNeeded.checked = thing.needed ?? true;
    setHidden(refs.thingRemove, !thing.key);
    setOptions(refs.thingOutlet, this._outletChoices(thing.outlet, false), thing.outlet ?? "");
    refs.thingName.focus();
  }

  _saveThing(event) {
    event.preventDefault();
    const { thingName, thingOutlet, thingNeeded } = this._refs;
    const name = thingName.value.trim();
    if (name) this._changeThing({ name, outlet: thingOutlet.value || null, needed: thingNeeded.checked });
  }

  async _changeThing(thing) {
    const { outletError } = this._refs;
    const { key, id = (this._main ?? this._controllers[0]).id } = this._thing;
    try {
      await this._hass.callWS({
        type: `${PLATFORM}/power/thing`,
        device_id: id,
        thing,
        ...(key ? { key } : {}),
      });
      this._editThing(undefined);
    } catch (error) {
      const text = error.code === "unknown_command" ? "Restart Home Assistant to use this." : `Could not save this: ${error.message}`;
      setText(outletError, text);
      setHidden(outletError, false);
    }
  }

  /** The outlets to choose from. */
  _outletChoices(chosen, always = true) {
    const ids = [...new Set([...this._config.power, chosen])].filter((one) => one && one !== ALWAYS);
    return [
      ["", "Not known"],
      ...(always ? [[ALWAYS, "Permanently powered"]] : []),
      ...ids.map((one) => [one, this._hass.states[one]?.attributes.friendly_name ?? one]),
    ];
  }

  /** For each controller, where its power comes from. */
  _showOutletForm() {
    const { _refs: refs } = this;
    const lines = [
      ...this._controllers.flatMap(({ id, name }) => [
        { id, name },
        ...(this._power[id]?.receivers ?? []).map(({ key, name: ports, props }) => ({ id, name, key, ports, props })),
      ]),
      ...this._boards.map(({ id: board, name, player }) => ({ id: player, name, board, props: ["WLED"] })),
      ...this._others.flatMap(({ id: board, name, player: id, model, receivers = [] }) => [
        { id, name, board, props: model ? [model] : [] },
        ...receivers.map(({ key, name: ports, props }) => ({ id, name, board, key, ports, props })),
      ]),
      ...this._poweredEffects().map(({ id, key: effect, name, kind }) => ({ id, name, effect, props: [EFFECTS[kind].label].filter((label) => label !== name) })),
    ];
    const things = this._things();
    const key = JSON.stringify([lines, things]);
    if (refs.outletFields.dataset.key !== key) {
      refs.outletFields.dataset.key = key;
      refs.outletFields.replaceChildren(
        ...lines.map(({ id, name, key: receiver, board, effect, ports, props = [] }) => {
          const label = receiver === undefined ? name : `Receiver ${ports}`;
          const select = el("select", {
            "aria-label": `Outlet of ${receiver === undefined ? name : `receiver ${ports} of ${name}`}`,
            onchange: () =>
              this._chooseOutlet(id, { ...(board ? { board } : {}), ...(effect ? { effect } : {}), ...(receiver === undefined ? {} : { receiver }) }, select),
          });
          const more = props.length > 3 ? ` and ${props.length - 2} more` : "";
          const what = props.slice(0, more ? 2 : 3).join(", ") + more;
          return el(
            "label",
            { className: receiver === undefined ? "field outlet" : "field outlet receiver" },
            el("span", {}, el("span", {}, label), ...(what ? [el("small", {}, what)] : [])),
            el("span", { className: "pick" }, select),
          );
        }),
        ...things.map((thing) => {
          const { name, needed, outlet } = thing;
          const known = outlet ? this._hass.states[outlet]?.attributes.friendly_name ?? outlet : "Not known";
          return el(
            "div",
            { className: "field outlet" },
            el("span", {}, el("span", {}, name), ...(needed ? [] : [el("small", {}, "The show does not need it")])),
            el("button", { type: "button", "aria-label": `Change ${name}`, onclick: () => this._editThing(thing) }, known),
          );
        }),
      );
    }
    const selects = refs.outletFields.querySelectorAll("select");
    lines.forEach(({ id, key: receiver, board, effect }, index) => {
      let part = this._power[id];
      if (effect) part = part?.effects?.find(({ key }) => key === effect);
      if (board) part = part?.boards?.find(({ device }) => device === board) ?? part?.others?.find(({ key }) => key === board);
      if (receiver !== undefined) part = part?.receivers?.find(({ key }) => key === receiver);
      const chosen = part?.outlet ?? "";
      setOptions(selects[index], this._outletChoices(chosen), chosen);
    });
  }

  async _chooseOutlet(id, part, select) {
    const { outletError } = this._refs;
    select.disabled = true;
    setHidden(outletError, true);
    try {
      await this._hass.callWS({
        type: `${PLATFORM}/power/choose`,
        device_id: id,
        outlet: select.value || null,
        ...part,
      });
    } catch (error) {
      setText(outletError, `Could not save this: ${error.message}`);
      setHidden(outletError, false);
      this._showOutletForm();
    }
    select.disabled = false;
  }

  _updateAutomations() {
    const { _refs: refs, _config: config, _hass: hass } = this;
    const key = JSON.stringify(config.automations);
    if (key !== refs.automations.dataset.key) {
      refs.automations.dataset.key = key;
      this._automationRows = config.automations.map((id) => {
        const row = { id, name: el("div"), status: el("small") };
        row.control = toggle(id, () => {
          const enabled = row.control.getAttribute("aria-checked") === "true";
          // It would also stop what it is doing, and leave some of the outlets on.
          this._call("automation", enabled ? "turn_off" : "turn_on", id, enabled ? { stop_actions: false } : {});
        });
        row.run = el("button", { className: "run", type: "button", onclick: () => this._runAutomation(row) });
        row.item = el("li", {}, row.control, el("div", {}, row.name, row.status), row.run);
        return row;
      });
      refs.automations.replaceChildren(...this._automationRows.map(({ item }) => item));
    }
    let enabled = 0;
    for (const { id, name, status, control, run, asked } of this._automationRows) {
      const state = hass.states[id];
      const on = state?.state === "on";
      enabled += on;
      const label = state?.attributes.friendly_name ?? id;
      const { last_triggered: last, current = 0, max = 1 } = state?.attributes ?? {};
      setText(name, label);
      setText(
        status,
        missing(state)
          ? "Not available"
          : current > 0
            ? "Running now"
            : `${on ? "Enabled" : "Disabled"}, ${last ? `ran ${this._when(new Date(last))}` : "never ran"}`,
      );
      control.setAttribute("aria-label", `Enable ${label}`);
      control.setAttribute("aria-checked", String(on));
      control.disabled = missing(state);
      setText(run, asked ? "Run anyway?" : "Run now");
      run.setAttribute("aria-label", `${run.textContent} ${label}`);
      run.classList.toggle("main", Boolean(asked));
      run.disabled = missing(state) || current >= max;
    }
    return enabled;
  }

  /** Run it, also when it is disabled. One may turn off the power, so ask again during a show. */
  _runAutomation(row) {
    clearTimeout(row.timer);
    const player = this._hass.states[this._entity];
    row.asked = !row.asked && ["playing", "paused"].includes(player?.state);
    if (row.asked) {
      row.timer = setTimeout(() => {
        row.asked = false;
        this._updateAutomations();
      }, 6000);
    } else this._call("automation", "trigger", row.id);
    this._updateAutomations();
  }

  /** What a sensor tells, in words, and whether that is something to notice. */
  _describeSensor(id) {
    const { _hass: hass } = this;
    const state = hass.states[id];
    const full = state?.attributes.friendly_name ?? id;
    if (!state) return { name: id, full, text: "Not found", kind: "gone" };
    // "Pool Person detected" with "Clear" below it would be odd.
    const name = full.replace(/(.)\s+detected$/i, "$1");
    if (state.state === "unavailable") return { name, full, text: "Not available", kind: "gone" };
    const domain = id.split(".")[0];
    const { device_class: device } = state.attributes;
    if (domain === "event") {
      if (state.state === "unknown") return { name, full, text: "Nothing yet", kind: "" };
      const what = hass.formatEntityAttributeValue?.(state, "event_type") ?? state.attributes.event_type;
      const at = this._moment(new Date(state.state));
      return { name, full, text: what ? `${what}, ${at}` : at, kind: "" };
    }
    if (state.state === "unknown") return { name, full, text: "Not known", kind: "gone" };
    if (device === "timestamp") return { name, full, text: this._moment(new Date(state.state)), kind: "" };
    if (domain !== "binary_sensor") {
      const value = domain === "sensor" && state.state.trim() !== "" && Number.isFinite(Number(state.state));
      return { name, full, text: hass.formatEntityState(state), kind: value ? "value" : "" };
    }
    const on = state.state === "on";
    // Those of cameras often have no kind, and Home Assistant would say "On".
    const detects = !device && /detect|person|people|vehicle|\bcar\b|animal|trespass|intru|presence/i.test(`${full} ${id.replaceAll("_", " ")}`);
    let text = detects ? (on ? "Detected" : "Clear") : hass.formatEntityState(state);
    const seen = on ? new Date(state.last_changed) : this._seen.get(id);
    if (seen) {
      // A door is closed since then, but a person was there until then.
      const brief = detects || BRIEF.includes(device);
      text += brief ? `${on ? "" : ", last"} ${this._lastSeen(seen)}` : ` since ${this._moment(seen)}`;
    }
    const danger = DANGERS.includes(device) || (detects && /smoke|\bco\b|glass|trespass|intru/i.test(full));
    const kind = !on || USUAL_ON.includes(device) ? "" : danger ? "alarm" : "on";
    return { name, full: detects ? full : `${name}: ${hass.formatEntityState(state)}`, text, kind, watched: true };
  }

  /** "5:51 PM" or "yesterday at 5:51 PM" */
  _moment(date) {
    if (Number.isNaN(+date)) return "";
    // "5:51 PM" stays on one line.
    const time = this._time(date).replace(/\s/g, "\u00a0");
    const day = this._day(date);
    return day === "today" ? time : `${day} at ${time}`;
  }

  /** "at 5:51 PM" or "yesterday at 5:51 PM" */
  _lastSeen(date) {
    return `${this._day(date) === "today" ? "at " : ""}${this._moment(date)}`;
  }

  /** When each binary sensor was last on. Its own time is that of the last restart of Home Assistant. */
  async _askSeen(ids) {
    const key = JSON.stringify(ids);
    if (key === this._askedSeen) return;
    this._askedSeen = key;
    if (!ids.length) return;
    try {
      const found = await this._hass.callWS({
        type: "history/history_during_period",
        start_time: new Date(Date.now() - DAY).toISOString(),
        entity_ids: ids,
        minimal_response: true,
        no_attributes: true,
        significant_changes_only: false,
      });
      for (const [id, states] of Object.entries(found)) {
        const last = states.findLastIndex(({ s }) => s === "on");
        // It was on until the next one.
        const end = states[last + 1]?.lu ?? states[last + 1]?.lc;
        if (last >= 0 && end && !(this._seen.get(id) > end * 1000)) this._seen.set(id, new Date(end * 1000));
      }
    } catch {
      return; // Without the history, only from now on
    }
    if (this._config) this._updateSensors();
  }

  /** The sensors that someone chose: detections of cameras, a weather station and so on. */
  _updateSensors() {
    const { _refs: refs, _config: config, _hass: hass } = this;
    this._seen ??= new Map();
    if (!this._offer("sensors", config.sensors.length)) return;
    const key = JSON.stringify(config.sensors);
    if (key !== refs.sensors.dataset.key) {
      refs.sensors.dataset.key = key;
      this._sensorTiles = config.sensors.map((id) => {
        const tile = { id, icon: el("ha-state-icon"), name: el("span"), text: el("small") };
        tile.node = el(
          "button",
          { className: "tile sensor", type: "button", onclick: () => openEntity(this, id) },
          tile.icon,
          el("div", {}, tile.name, tile.text),
        );
        return tile;
      });
      refs.sensors.replaceChildren(...this._sensorTiles.map(({ node }) => node));
    }
    const all = this._sensorTiles.map((tile) => {
      const state = hass.states[tile.id];
      if (tile.was === "on" && state?.state !== "on" && state) this._seen.set(tile.id, new Date(state.last_changed));
      tile.was = state?.state;
      const about = this._describeSensor(tile.id);
      tile.icon.hass = hass;
      tile.icon.stateObj = state;
      setText(tile.name, about.name);
      setText(tile.text, about.text);
      tile.node.className = `tile sensor ${about.kind}`.trim();
      return about;
    });
    this._askSeen(config.sensors.filter((id) => id.startsWith("binary_sensor.")));
    const active = all.filter(({ kind }) => ["on", "alarm"].includes(kind));
    const gone = all.filter(({ kind }) => kind === "gone").length;
    const values = all.filter(({ kind }) => kind === "value").slice(0, 2);
    this._summarize(
      "sensors",
      active.length === 1 ? active[0].full
        : active.length ? `${active.length} of ${all.length} active`
          : gone ? `${gone} not available`
            : values.length ? values.map(({ text }) => text).join(", ")
              : all.every(({ watched }) => watched) ? "All clear" : "",
      active.some(({ kind }) => kind === "alarm"),
      { brief: true },
    );
  }

  /** Cameras and image entities, or the address of a picture. */
  _updateCameras() {
    const { _refs: refs, _config: config, _hass: hass } = this;
    const fixed = (id) => /^(https?:\/)?\//.test(id);
    const usable = config.cameras.filter((id) => fixed(id) || !missing(hass.states[id]));
    if (!this._offer("cameras", usable.length)) return;
    const several = usable.length > 1;
    const key = JSON.stringify(usable);
    if (key !== refs.cameras.dataset.key) {
      refs.cameras.dataset.key = key;
      this._pictures = usable.map((id) => {
        const picture = { id, fixed: fixed(id), image: el("img", { alt: "" }), name: el("span"), at: 0 };
        if (picture.fixed) picture.image.src = id;
        picture.button = el(
          "button",
          {
            className: "camera",
            type: "button",
            onclick: () =>
              picture.fixed
                ? window.open(id, "_blank", "noreferrer")
                : openEntity(this, id),
          },
          picture.image,
          picture.name,
        );
        return picture;
      });
      refs.cameras.replaceChildren(...this._pictures.map(({ button }) => button));
    }
    const names = this._pictures.map(({ id, fixed: still }) =>
      still ? "" : (hass.states[id].attributes.friendly_name ?? id),
    );
    this._pictures.forEach(({ button, name }, index) => {
      setText(name, names[index]);
      setHidden(name, !several || !names[index]);
      button.setAttribute("aria-label", names[index] ? `Open ${names[index]}` : "Open the picture");
    });
    setText(this._blocks.cameras.label, several ? "Cameras" : "Camera");
    this._summarize("cameras", several ? String(usable.length) : names[0]);
  }

  _updateWeather() {
    const { _config: config, _hass: hass } = this;
    const weather = hass.states[config.weather];
    const hourly = (weather?.attributes.supported_features ?? 0) & HOURLY_FORECAST;
    this._followForecast(hourly && this.isConnected ? config.weather : undefined);
    this._updateSky();
  }

  _followForecast(entity) {
    if (entity === this._forecastOf) return;
    this._forecastOf = entity;
    this._forecast = undefined;
    this._stopForecast?.then((stop) => stop?.()).catch(() => {});
    this._stopForecast =
      entity &&
      this._hass.connection
        .subscribeMessage(
          ({ forecast }) => {
            if (entity !== this._forecastOf) return;
            this._forecast = forecast;
            this._updateSky();
          },
          { type: "weather/subscribe_forecast", forecast_type: "hourly", entity_id: entity },
        )
        .catch(() => undefined);
  }

  /** The weather now, and the worst of it during the show. */
  _updateSky() {
    const { _refs: refs, _hass: hass } = this;
    const weather = hass.states[this._config.weather];
    this._now = undefined;
    setHidden(refs.sky, missing(weather));
    if (refs.sky.hidden) return;
    const { temperature, temperature_unit, wind_speed, wind_speed_unit } = weather.attributes;
    const speed = (value) => `${Math.round(value)} ${wind_speed_unit ?? ""}`.trim();
    const icon = `mdi:${WEATHER[weather.state] ?? `weather-${weather.state}`}`;
    const text = [
      hass.formatEntityState(weather),
      temperature === undefined || temperature === null
        ? ""
        : `${Math.round(temperature)} ${temperature_unit ?? "°"}`,
    ]
      .filter(Boolean)
      .join(", ");
    this._now = { icon, text };
    const lines = [wind_speed ? `${text}, wind ${speed(wind_speed)}` : text];
    const show = (this._shows ?? []).find(({ end }) => end > Date.now());
    const hours = (this._forecast ?? []).filter(({ datetime }) => {
      const at = new Date(datetime);
      return show && at < show.end && +at + 36e5 > Math.max(show.start, Date.now());
    });
    const most = (name) =>
      Math.max(...hours.map((hour) => hour[name]).filter((value) => Number.isFinite(value)));
    const wet = most("precipitation_probability");
    const gusts = most("wind_gust_speed");
    const wind = most("wind_speed");
    const during = [
      wet > 0 ? `up to ${wet}% chance of rain or snow` : wet === 0 ? "dry" : "",
      gusts > 0 ? `gusts to ${speed(gusts)}` : wind > 0 ? `wind to ${speed(wind)}` : "",
    ].filter(Boolean);
    if (during.length) {
      const now = show.start <= Date.now();
      lines.push(`${now ? "Rest of the show" : "During the next show"}: ${during.join(", ")}`);
    }
    setText(refs.skyText, lines.join("\n"));
    refs.skyIcon.setAttribute("icon", icon);
  }

  /** A new picture now and then, more often while there is something to see. */
  _refreshPictures(busy) {
    if (!this._blocks.cameras.shown || !this._opened.cameras) return;
    const { _hass: hass } = this;
    for (const picture of this._pictures) {
      const path = hass.states[picture.id]?.attributes.entity_picture;
      if (picture.fixed || !path || picture.loading) continue;
      if (Date.now() - picture.at < (busy ? 3000 : 10000)) continue;
      // Load it out of sight first, so that the old one stays until then.
      const url = `${hass.hassUrl?.(path) ?? path}&_=${Date.now()}`;
      const image = new Image();
      picture.loading = true;
      const done = () => {
        picture.loading = false;
        picture.at = Date.now();
      };
      image.onload = () => {
        picture.image.src = url;
        done();
      };
      image.onerror = done;
      image.src = url;
    }
  }

  /** The heading and the line below it. */
  _describe(player, testing) {
    if (!player) {
      return this._controllers.length
        ? ["Controller not found", "Choose one in the settings of this card."]
        : ["No controllers yet", "Add one under Settings > Devices & services."];
    }
    if (missing(player)) {
      const away = this._away(this._main);
      if (away) return [away.word, away.text];
      const heard = this._heard(this._main);
      if (heard) {
        const { name } = this._main;
        const look = `Home Assistant cannot reach ${name}, so look at its Wi-Fi or its cable.`;
        if (heard.plays) return ["Still playing", `${heard.playing ? `${heard.playing}. ` : ""}${look}`];
        return heard.running ? ["Out of reach", `${heard.by} can still reach it. ${look}`] : ["FPP is not running", look];
      }
      const always = this._power?.[this._main?.id]?.outlet === ALWAYS;
      return ["Not reachable", always ? "It always has power, so look at its network." : "The controller is off, or not on the network."];
    }
    if (player.state === "off") {
      return ["FPP is not running", "Restart the FPP service on the controller's device page."];
    }
    const { attributes } = player;
    if (testing) {
      const lights = this._state(this._main, "select.test_lights");
      const pattern = this._state(this._main, "select.test_pattern");
      return [
        "Testing lights",
        [lights?.state, pattern && this._hass.formatEntityState(pattern)].filter(Boolean).join("\n"),
      ];
    }
    if (player.state === "playing" || player.state === "paused") {
      const end = this._state(this._main, "sensor.show_end");
      const until = missing(end) ? "" : `, until ${this._time(new Date(end.state))}`;
      const place =
        attributes.playlist_items > 1
          ? `${attributes.source}, ${attributes.playlist_item} of ${attributes.playlist_items}`
          : attributes.source;
      const title = attributes.media_title || attributes.source || "Playing";
      const lines = [
        attributes.media_artist,
        this._chosen(player),
        place && place !== title ? `${place}${until}` : until.replace(", u", "U"),
      ];
      return [title, lines.filter(Boolean).join("\n")];
    }
    if (this._state(this._main, "sensor.mode")?.state === "remote") {
      return ["Waiting for the player", "This controller lights up when its player starts."];
    }
    const at = this._state(this._main, "sensor.next_start");
    return ["Nothing playing", missing(at) ? "Nothing is scheduled." : ""];
  }

  /** Whether visitors chose the current song: they did when it began right after a request. */
  _chosen({ state, attributes }) {
    const last = this._state(this._main, "sensor.requests_today")?.attributes;
    const { sequence, media_position: position, media_position_updated_at: at } = attributes;
    if (state !== "playing" || !last?.sequence || !sequence || position === undefined) return "";
    const began = new Date(at) - position * 1000;
    if (
      sequence.replace(/\.fseq$/, "") !== last.sequence ||
      Math.abs(began - new Date(last.last_request)) > 90000
    ) {
      return "";
    }
    return last.voted ? "Voted for by visitors" : "Requested by a visitor";
  }

  /** "5:30 PM", in the person's own format and time zone. */
  _time(date, timeZone = this._timeZone) {
    const { locale } = this._hass;
    return new Intl.DateTimeFormat(locale.language, {
      timeZone,
      hour: "numeric",
      minute: "2-digit",
      hour12: { 12: true, 24: false }[locale.time_format],
    }).format(date);
  }

  get _timeZone() {
    const { locale, config } = this._hass;
    return locale.time_zone === "server" ? config.time_zone : undefined;
  }

  /** "today", "Monday" or "January 5" */
  _day(date) {
    const { _timeZone: timeZone } = this;
    const day = (value) =>
      new Intl.DateTimeFormat("en-CA", { timeZone, dateStyle: "short" }).format(value);
    if (day(date) === day(Date.now())) return "today";
    if (day(date) === day(Date.now() + DAY)) return "tomorrow";
    if (day(date) === day(Date.now() - DAY)) return "yesterday";
    const soon = Math.abs(date - Date.now()) < 6 * DAY;
    return new Intl.DateTimeFormat(
      this._hass.locale.language,
      soon ? { timeZone, weekday: "long" } : { timeZone, month: "long", day: "numeric" },
    ).format(date);
  }

  /** "today at 5:30 PM" */
  _when(date) {
    return `${this._day(date)} at ${this._time(date)}`;
  }

  // Brightness that follows the daylight

  _buildDaylight(ref, pick, toggle, block) {
    const number = (name, label, extra = {}) => {
      const input = ref(
        name,
        el("input", {
          type: "number",
          step: "any",
          inputMode: "decimal",
          "aria-label": label,
          oninput: () => this._editDaylight({ [name]: input.value }),
          ...extra,
        }),
      );
      return el("span", { className: "unit" }, input, ref(`${name}_unit`, el("span", {}, extra.max ? "%" : "")));
    };
    const percent = { step: 1, min: 1, max: 200, inputMode: "numeric" };
    block(
      el(
        "div",
        { className: "daylight" },
        ref(
          "daylightRow",
          el(
            "div",
            { className: "repeat" },
            ref("daylightSwitch", toggle("Follow the light outside", () => this._toggleDaylight())),
            ref("daylightText", el("span", { role: "status" })),
          ),
        ),
        ref(
          "dusk",
          el(
            "div",
            { className: "dusk" },
            el("div", { className: "track" }, ref("duskMark", el("i"))),
            ref("duskDark", el("span")),
            ref("duskReading", el("span")),
            ref("duskLight", el("span")),
          ),
        ),
        ref(
          "daylightForm",
          el(
            "form",
            {
              className: "fields",
              onsubmit: (event) => {
                event.preventDefault();
                this._saveDaylight();
              },
            },
            el(
              "label",
              { className: "field" },
              "Follow",
              pick("daylight", "Follow", () => this._editDaylight({ daylight: this._refs.daylight.value })),
            ),
            ref(
              "sensorField",
              el(
                "label",
                { className: "field" },
                "Light sensor",
                pick("daylight_sensor", "Light sensor", () => {
                  const { value } = this._refs.daylight_sensor;
                  this._editDaylight(value === OTHER ? { other: true, daylight_sensor: "" } : { daylight_sensor: value });
                }),
              ),
            ),
            ref(
              "otherField",
              el(
                "label",
                { className: "field" },
                "Its entity ID",
                ref(
                  "otherSensor",
                  el("input", {
                    type: "text",
                    placeholder: "sensor.…",
                    autocomplete: "off",
                    autocapitalize: "none",
                    spellcheck: false,
                    list: "numeric-sensors",
                    onchange: () => this._editDaylight({ daylight_sensor: this._refs.otherSensor.value.trim() }),
                  }),
                ),
                ref("otherList", el("datalist", { id: "numeric-sensors" })),
              ),
            ),
            ref(
              "daylightLevels",
              el(
                "div",
                { className: "between" },
                el("span"),
                ref("lightLabel", el("span")),
                el("span", {}, "Brightness"),
                el("span", {}, "When it is dark"),
                number("daylight_dark", "Light when it is dark"),
                number("daylight_dark_brightness", "Brightness when it is dark", percent),
                el("span", {}, "In daylight"),
                number("daylight_light", "Light in daylight"),
                number("daylight_light_brightness", "Brightness in daylight", percent),
              ),
            ),
            ref("daylightHint", el("small")),
            ref("daylightError", el("p", { className: "wrong", role: "alert", hidden: true })),
            ref(
              "daylightButtons",
              el(
                "div",
                { className: "row", hidden: true },
                ref("daylightSave", el("button", { type: "submit", className: "grow main" }, "Save")),
                el(
                  "button",
                  { type: "button", className: "grow", onclick: () => this._editDaylight(undefined) },
                  "Undo changes",
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  _updateDaylight() {
    const ids = this._main?.ids ?? {};
    // Without the plugin, there is no brightness to change.
    this._offer("brightness", ids["number.brightness"] || ids["switch.daylight"]);
    this._followDaylight();
    this._showDaylight();
  }

  /** Hear how it is going for as long as the block is there, also while it is closed. */
  _followDaylight() {
    const wanted = this.isConnected && this._blocks.brightness.shown ? this._entity : undefined;
    if (wanted === this._daylightOf) return;
    this._daylightOf = wanted;
    this._stopDaylight?.then((stop) => stop()).catch(() => undefined);
    this._stopDaylight = undefined;
    this._daylight = undefined;
    this._draft = undefined;
    this._daylightProblem = "";
    if (!wanted) return;
    this._stopDaylight = this._hass.connection.subscribeMessage(
      (now) => {
        if (wanted !== this._daylightOf) return;
        this._daylight = now;
        this._showDaylight();
      },
      { type: `${PLATFORM}/daylight`, entity_id: wanted },
    );
    this._stopDaylight.catch((error) => {
      if (wanted !== this._daylightOf) return;
      this._daylightProblem =
        error?.code === "unknown_command"
          ? "Restart Home Assistant to use this."
          : `Could not get this: ${error?.message || "no answer"}`;
      this._showDaylight();
    });
  }

  _showDaylight() {
    const { _refs: refs, _daylight: now } = this;
    const level = this._levelOf(this._main);
    const bright = missing(level) ? undefined : Math.round(Number(level.state));
    const number = bright === undefined ? "" : `${bright}%`;
    setHidden(refs.daylightForm, !now);
    setHidden(refs.daylightRow, !now && !this._daylightProblem);
    if (!now) {
      setHidden(refs.dusk, true);
      setHidden(refs.daylightSwitch, true);
      setText(refs.daylightText, this._daylightProblem);
      this._summarize("brightness", number, false, { brief: true });
      setText(refs.daylightCount, "");
      return;
    }
    const { doing, goal, share, options } = now;
    const change = bright === undefined || goal === null ? 0 : Math.sign(goal - bright);
    const sun = options.daylight === "sun";
    const sensor = this._hass.states[options.daylight_sensor];
    const dark = options.daylight === "sensor" && missing(sensor);
    const moving = change < 0 ? "Dimming" : "Getting brighter";
    const lost = doing === "following" && dark;
    setText(
      refs.daylightCount,
      {
        off: "Off",
        stopped: "Off",
        away: "Waits for the show",
        waiting: "Waits for the show",
        paused: "Paused",
        following: dark ? "No light sensor" : change ? moving : "On",
      }[doing],
    );
    const why = {
      paused: "daylight paused",
      following: dark ? "no light sensor" : change ? moving.toLowerCase() : "by daylight",
    }[doing];
    this._summarize(
      "brightness",
      [number, why].filter(Boolean).join(", "),
      lost,
      { brief: true },
    );

    const would = goal === null ? "" : ` For the light outside now, it would be ${goal}%.`;
    const text = {
      off: "Bright while it is still light outside, then gradually dimmer. By the sun, or by a light sensor.",
      stopped: "Turned off. The brightness stays as it is.",
      away: "Your controllers are off or cannot be reached. This starts with the next show.",
      waiting: `Starts five minutes before the next show.${would}`,
      paused: `Someone chose ${bright}%, which stays until the show is over.${would}`,
      following: change ? `${moving} from ${bright}% to ${goal}%.` : `At ${bright}%, which is right for the light outside.`,
    }[doing];
    setText(
      refs.daylightText,
      dark && doing !== "off" ? `Your light sensor does not answer, so the brightness stays as it is.` : text,
    );
    setHidden(refs.daylightSwitch, doing === "off" || doing === "away");
    refs.daylightSwitch.setAttribute("aria-checked", String(!["off", "stopped", "paused"].includes(doing)));

    setHidden(refs.dusk, share === null);
    if (share !== null) {
      refs.duskMark.style.left = `${share * 100}%`;
      setText(refs.duskDark, `Dark, ${options.daylight_dark_brightness}%`);
      setText(refs.duskLight, `Daylight, ${options.daylight_light_brightness}%`);
      setText(refs.duskReading, sun ? this._sunText(now.sun) : missing(sensor) ? "" : this._hass.formatEntityState(sensor));
    }
    if (this._opened.brightness) this._showDaylightForm();
  }

  _sunText(height) {
    const degrees = Math.abs(height).toLocaleString(this._hass.locale?.language, { maximumFractionDigits: 1 });
    return `Sun ${degrees}° ${height < 0 ? "below" : "above"} the horizon`;
  }

  /** The numbers that go with a choice: those from before, or the usual ones. */
  _levelsFor(source, sensor) {
    const saved = this._daylight.options;
    const before = saved.daylight === "off" ? (saved.daylight_sensor ? "sensor" : "sun") : saved.daylight;
    const lux = this._isLux(this._hass.states[sensor]);
    const known =
      before === source && (source === "sun" || saved.daylight_sensor === sensor) && saved.daylight_dark !== null;
    const [dark, light] = known
      ? [saved.daylight_dark, saved.daylight_light]
      : source === "sun"
        ? [-6, 5]
        : lux
          ? [5, 1000]
          : ["", ""];
    return {
      daylight_dark: dark,
      daylight_light: light,
      daylight_dark_brightness: saved.daylight_dark_brightness ?? 40,
      daylight_light_brightness: saved.daylight_light_brightness ?? 100,
    };
  }

  _isLux(state) {
    return state?.attributes.unit_of_measurement === "lx" || state?.attributes.device_class === "illuminance";
  }

  /** Change something in the form. Nothing happens before it is saved. */
  _editDaylight(change) {
    this._daylightError = "";
    if (!change) this._draft = undefined;
    else {
      const draft = { ...(this._draft ?? this._savedDaylight()), ...change };
      if (change.daylight_sensor && !change.other && this._refs.daylight_sensor.value !== OTHER) draft.other = false;
      if ("daylight" in change || "daylight_sensor" in change) {
        Object.assign(draft, this._levelsFor(draft.daylight, draft.daylight_sensor));
      }
      this._draft = draft;
    }
    this._showDaylightForm();
  }

  _savedDaylight() {
    const { options } = this._daylight;
    return {
      daylight: options.daylight,
      daylight_sensor: options.daylight_sensor ?? "",
      ...this._levelsFor(options.daylight === "off" ? "sun" : options.daylight, options.daylight_sensor),
    };
  }

  _showDaylightForm() {
    const { _refs: refs, _hass: hass } = this;
    const form = this._draft ?? this._savedDaylight();
    const admin = hass.user?.is_admin !== false;
    const source = form.daylight;
    setOptions(refs.daylight, [["off", "Nothing"], ["sun", "The sun"], ["sensor", "A light sensor"]], source);

    const bySensor = source === "sensor";
    setHidden(refs.sensorField, !bySensor);
    if (bySensor) {
      const name = (id) => hass.states[id]?.attributes.friendly_name ?? id;
      const chosen = form.other ? "" : form.daylight_sensor;
      const found = Object.values(hass.states)
        .filter((state) => state.entity_id.startsWith("sensor.") && this._isLux(state))
        .map((state) => state.entity_id);
      const ids = [...new Set([...found, chosen].filter(Boolean))].sort((a, b) => name(a).localeCompare(name(b)));
      setOptions(
        refs.daylight_sensor,
        [
          ...(chosen || form.other ? [] : [["", "Choose a sensor"]]),
          ...ids.map((id) => [id, name(id)]),
          [OTHER, "Another sensor"],
        ],
        form.other ? OTHER : chosen,
      );
    }
    setHidden(refs.otherField, !bySensor || !form.other);
    if (!refs.otherField.hidden) {
      const numeric = Object.values(hass.states).filter(
        ({ entity_id: id, state }) => /^(sensor|number|input_number)\./.test(id) && state !== "" && isFinite(state),
      );
      const key = numeric.map(({ entity_id: id }) => id).join();
      if (refs.otherList.dataset.key !== key) {
        refs.otherList.dataset.key = key;
        refs.otherList.replaceChildren(
          ...numeric.map((state) => el("option", { value: state.entity_id }, state.attributes.friendly_name ?? "")),
        );
      }
      if (this.shadowRoot.activeElement !== refs.otherSensor) refs.otherSensor.value = form.daylight_sensor;
    }

    setHidden(refs.daylightLevels, source === "off" || (bySensor && !form.daylight_sensor));
    const sensor = hass.states[form.daylight_sensor];
    const unit = bySensor ? (sensor?.attributes.unit_of_measurement ?? "") : "°";
    setText(refs.lightLabel, bySensor ? "Sensor" : "Sun");
    setText(refs.daylight_dark_unit, unit);
    setText(refs.daylight_light_unit, unit);
    const numbers = ["daylight_dark", "daylight_dark_brightness", "daylight_light", "daylight_light_brightness"];
    for (const name of numbers) {
      const value = String(form[name] ?? "");
      if (refs[name].value !== value && this.shadowRoot.activeElement !== refs[name]) refs[name].value = value;
    }

    const reading = bySensor
      ? missing(sensor)
        ? ""
        : `The sensor shows ${hass.formatEntityState(sensor)} now. `
      : `${this._sunText(this._daylight.sun)} now. It sets at 0°, and at -6° it is almost dark. `;
    setHidden(refs.daylightHint, refs.daylightLevels.hidden && admin);
    setText(
      refs.daylightHint,
      `${refs.daylightLevels.hidden ? "" : `${reading}100% is the brightness that your strings have in FPP.`}${
        admin ? "" : " Only an administrator can change this."
      }`.trim(),
    );

    setText(refs.daylightError, this._daylightError ?? "");
    setHidden(refs.daylightError, !this._daylightError);
    setHidden(refs.daylightButtons, !this._draft);
    const ready = source === "off" || (numbers.every((name) => form[name] !== "") && (!bySensor || form.daylight_sensor));
    refs.daylightSave.disabled = !ready || Boolean(this._savingDaylight);
    for (const input of refs.daylightForm.querySelectorAll("input, select")) input.disabled = !admin;
  }

  async _saveDaylight() {
    const { daylight, daylight_sensor: sensor, other: _other, ...levels } = this._draft ?? {};
    if (!daylight || this._refs.daylightSave.disabled) return;
    const options =
      daylight === "off"
        ? { daylight }
        : {
            daylight,
            ...(daylight === "sensor" ? { daylight_sensor: sensor } : {}),
            ...Object.fromEntries(Object.entries(levels).map(([name, value]) => [name, Number(value)])),
          };
    this._savingDaylight = true;
    this._showDaylightForm();
    try {
      await this._hass.callWS({ type: `${PLATFORM}/daylight/choose`, entity_id: this._entity, options });
      this._draft = undefined;
      this._daylightError = "";
    } catch (error) {
      this._daylightError =
        error.code === "invalid_format" ? "Enter a brightness from 1% to 200%, without decimals." : error.message;
    }
    this._savingDaylight = false;
    this._showDaylight();
  }

  _toggleDaylight() {
    const { daylightSwitch } = this._refs;
    const on = daylightSwitch.getAttribute("aria-checked") !== "true";
    daylightSwitch.setAttribute("aria-checked", String(on));
    this._call("switch", on ? "turn_on" : "turn_off", this._main?.ids["switch.daylight"]);
  }

  // The check before a show, with its options

  _buildCheck(ref, toggle, block, check, songs) {
    const minutes = ref(
      "check_minutes",
      el("input", {
        type: "number",
        inputMode: "numeric",
        min: 1,
        step: 1,
        "aria-label": "Minutes before the show",
        oninput: () => this._editCheck({ minutes: minutes.value }),
      }),
    );
    block(
      "check",
      check,
      songs,
      el(
        "div",
        { className: "daylight" },
        ref(
          "checkForm",
          el(
            "form",
            {
              className: "fields",
              noValidate: true,
              hidden: true,
              onsubmit: (event) => {
                event.preventDefault();
                this._saveCheck();
              },
            },
            el(
              "div",
              { className: "repeat" },
              ref(
                "checkSwitch",
                toggle("Check before each show", () =>
                  this._editCheck({ on: this._refs.checkSwitch.getAttribute("aria-checked") !== "true" }),
                ),
              ),
              el("span", {}, "Check before each show"),
            ),
            ref(
              "checkLead",
              el(
                "div",
                { className: "lead" },
                el("span", {}, "Start checking before the show"),
                el("span", { className: "unit" }, minutes, el("span", {}, "min")),
              ),
            ),
            ref(
              "checkPower",
              el("small", {}, "Your controllers need power by then, and get five minutes to start after their outlets go on."),
            ),
            ref("check_notify", el("fieldset", { className: "tick" })),
            ref("check_alerts", el("fieldset", { className: "tick" })),
            ref(
              "checkFalcon",
              el(
                "small",
                {},
                "Messages about Remote Falcon have ",
                el(
                  "a",
                  {
                    href: "#",
                    onclick: (event) => {
                      event.preventDefault();
                      this._revealMessages();
                    },
                  },
                  "their own settings",
                ),
                ", under Plugins.",
              ),
            ),
            ref(
              "checkShared",
              el(
                "small",
                {},
                "Check now sends a message as well, which is a good way to try it.",
              ),
            ),
            ref(
              "checkButtons",
              el(
                "div",
                { className: "row", hidden: true },
                ref("checkSave", el("button", { type: "submit", className: "grow main" }, "Save")),
                el("button", { type: "button", className: "grow", onclick: () => this._editCheck(undefined) }, "Undo changes"),
              ),
            ),
            ref("checkAdmin", el("small", {}, "Only an administrator can change this.")),
          ),
        ),
        ref("checkError", el("p", { className: "wrong", role: "alert", hidden: true })),
      ),
    );
  }

  /** Get the options, or change them. */
  async _askCheckOptions(options) {
    const of = this._entity;
    if (of !== this._checkOf) this._checkOptions = this._checkDraft = undefined;
    this._checkOf = of;
    if (!of) return;
    this._checkError = "";
    this._savingCheck = Boolean(options);
    this._showCheckForm();
    try {
      const now = await this._hass.callWS({
        type: `${PLATFORM}/check_options`,
        entity_id: of,
        ...(options ? { options } : {}),
      });
      if (of !== this._checkOf) return;
      this._checkOptions = now;
      if (options) this._checkDraft = undefined;
    } catch (error) {
      if (of !== this._checkOf) return;
      this._checkError =
        error.code === "unknown_command"
          ? "Restart Home Assistant to change the options here."
          : error.code === "invalid_format"
            ? "Enter at most 240 minutes."
            : `Could not do this: ${error.message}`;
    }
    this._savingCheck = false;
    this._showCheckForm();
  }

  _savedCheck() {
    const { check_minutes: minutes, notify, ...alerts } = this._checkOptions;
    return {
      on: minutes > 0,
      minutes: minutes || 30,
      check_notify: notify,
      check_alerts: Object.keys(alerts).filter((name) => alerts[name]),
    };
  }

  /** Change something in the form. Nothing happens before it is saved. */
  _editCheck(change) {
    this._checkError = "";
    this._checkDraft = change && { ...this._checkDraft, ...change };
    this._showCheckForm();
  }

  _showCheckForm() {
    const { _refs: refs, _hass: hass, _checkDraft: draft } = this;
    setText(refs.checkError, this._checkError ?? "");
    setHidden(refs.checkError, !this._checkError);
    setHidden(refs.checkForm, !this._checkOptions);
    if (!this._checkOptions) return;
    const form = { ...this._savedCheck(), ...draft };
    const admin = hass.user?.is_admin !== false;
    refs.checkSwitch.setAttribute("aria-checked", String(form.on));
    refs.checkSwitch.disabled = !admin;
    setHidden(refs.checkLead, !form.on);
    setHidden(refs.checkPower, !form.on);
    const minutes = String(form.minutes);
    if (refs.check_minutes.value !== minutes && this.shadowRoot.activeElement !== refs.check_minutes) {
      refs.check_minutes.value = minutes;
    }
    const edit = (change) => this._editCheck(change);
    const phones = this._phones().map(({ entity_id: id }) => id);
    this._showTicks(
      "check_notify",
      "Send messages to",
      [...new Set([...phones, ...form.check_notify])].map((id) => [id, hass.states[id]?.attributes.friendly_name ?? id]),
      form.check_notify,
      "Install the Home Assistant app on your phone and sign in, and it shows up here.",
      edit,
    );
    this._showTicks(
      "check_alerts",
      "When",
      [
        ["alert_not_ready", "Something is wrong before the show"],
        ["alert_ready", "Everything is ready for the show"],
        ["alert_problems", "Something goes wrong during the show, or is solved"],
        ["alert_updates", "FPP or its plugins have updates, told together with the check"],
      ].filter(([name]) => name in this._checkOptions),
      form.check_alerts,
      "",
      edit,
    );
    setHidden(refs.check_alerts, !form.check_notify.length);
    setHidden(refs.checkFalcon, !admin || !this._blocks.plugins.shown || !this._falconRow());
    setHidden(refs.checkShared, !form.check_notify.length);
    setHidden(refs.checkButtons, !draft);
    setHidden(refs.checkAdmin, admin);
    refs.checkSave.disabled = Boolean(this._savingCheck) || (form.on && !(form.minutes >= 1));
    for (const input of refs.checkForm.querySelectorAll("input")) input.disabled = !admin;
  }

  _saveCheck() {
    if (!this._checkDraft || this._refs.checkSave.disabled) return;
    const { on, minutes, check_notify: notify, check_alerts: alerts } = { ...this._savedCheck(), ...this._checkDraft };
    const kinds = Object.keys(this._checkOptions).filter((name) => name.startsWith("alert_"));
    this._askCheckOptions({
      check_minutes: on ? Number(minutes) : 0,
      notify,
      ...Object.fromEntries(kinds.map((name) => [name, alerts.includes(name)])),
    });
  }

  // Messages about the weather that is coming

  _buildAlerts(ref, toggle, block, sky) {
    const kind = (name, label, words, field, extra) => {
      const input = ref(
        field,
        el("input", {
          type: "number",
          inputMode: "numeric",
          min: 1,
          "aria-label": `${label}, ${words}`,
          oninput: () => this._editAlerts({ [field]: input.value }),
          ...extra,
        }),
      );
      return el(
        "div",
        {},
        ref(
          name,
          toggle(label, () => this._editAlerts({ [name]: refs()[name].getAttribute("aria-checked") !== "true" })),
        ),
        el("span", {}, label),
        el("small", {}, words),
        el("span", { className: "unit" }, input, ref(`${field}_unit`, el("span", {}, "%"))),
      );
    };
    const refs = () => this._refs;
    const percent = { step: 1, max: 100 };
    const time = (name, label) =>
      el(
        "label",
        {},
        label,
        ref(name, el("input", { type: "time", onchange: () => this._editAlerts({ [name]: refs()[name].value }) })),
      );
    block(
      "alerts",
      ref("expected", el("ul", { className: "expected", "aria-label": "Expected" })),
      sky,
      el(
        "div",
        { className: "daylight" },
        ref(
          "alertsRow",
          el(
            "div",
            { className: "repeat" },
            ref("alertsSwitch", toggle("Weather alerts", () => this._toggleAlerts())),
            ref("alertsText", el("span", { role: "status" })),
          ),
        ),
        ref(
          "alertsForm",
          el(
            "form",
            {
              className: "fields",
              noValidate: true,
              onsubmit: (event) => {
                event.preventDefault();
                this._saveAlerts();
              },
            },
            el(
              "div",
              { className: "kinds" },
              kind("weather_rain", "Rain", "chance from", "weather_rain_chance", percent),
              kind("weather_snow", "Snow", "chance from", "weather_snow_chance", percent),
              kind("weather_wind", "Wind", "or gusts from", "weather_wind_speed", { step: "any", inputMode: "decimal" }),
            ),
            ref("weather_sources", el("fieldset", { className: "tick" })),
            ref("gustHint", el("small")),
            ref("weather_notify", el("fieldset", { className: "tick" })),
            el(
              "div",
              { className: "repeat" },
              ref(
                "weather_quiet",
                toggle("No messages at night", () =>
                  this._editAlerts({ weather_quiet: refs().weather_quiet.getAttribute("aria-checked") !== "true" }),
                ),
              ),
              el("span", {}, "Quiet hours"),
            ),
            ref(
              "quietTimes",
              el(
                "div",
                { className: "quiet" },
                time("weather_quiet_from", "No messages from"),
                time("weather_quiet_until", "Until"),
                el("small", {}, "Anything that is still coming is sent when they end."),
              ),
            ),
            ref("alertsError", el("p", { className: "wrong", role: "alert", hidden: true })),
            ref(
              "alertsButtons",
              el(
                "div",
                { className: "row", hidden: true },
                ref("alertsSave", el("button", { type: "submit", className: "grow main" }, "Save")),
                el(
                  "button",
                  { type: "button", className: "grow", onclick: () => this._editAlerts(undefined) },
                  "Undo changes",
                ),
              ),
            ),
            ref(
              "alertsTest",
              el("button", { type: "button", onclick: () => this._testAlerts() }, "Send a test message"),
            ),
            ref("alertsAdmin", el("small", {}, "Only an administrator can change this.")),
          ),
        ),
      ),
    );
  }

  _updateAlerts() {
    const hourly = Object.values(this._hass.states).some(
      ({ entity_id: id, attributes }) =>
        id.startsWith("weather.") && (attributes.supported_features ?? 0) & HOURLY_FORECAST,
    );
    this._offer("alerts", this._entity && (hourly || this._now));
    this._followAlerts();
    this._showAlerts();
  }

  /** Hear what is coming for as long as the block is there, also while it is closed. */
  _followAlerts() {
    const wanted = this.isConnected && this._blocks.alerts.shown ? this._entity : undefined;
    if (wanted === this._alertsOf) return;
    this._alertsOf = wanted;
    this._stopAlerts?.then((stop) => stop()).catch(() => undefined);
    this._stopAlerts = undefined;
    this._alerts = undefined;
    this._alertsDraft = undefined;
    this._alertsProblem = "";
    if (!wanted) return;
    this._stopAlerts = this._hass.connection.subscribeMessage(
      (now) => {
        if (wanted !== this._alertsOf) return;
        this._alerts = now;
        this._showAlerts();
      },
      { type: `${PLATFORM}/weather`, entity_id: wanted },
    );
    this._stopAlerts.catch((error) => {
      if (wanted !== this._alertsOf) return;
      this._alertsProblem =
        error?.code === "unknown_command"
          ? "Restart Home Assistant to use this."
          : `Could not get this: ${error?.message || "no answer"}`;
      this._showAlerts();
    });
  }

  _showAlerts() {
    const { _refs: refs, _alerts: now } = this;
    if (!now) {
      for (const name of ["alertsForm", "alertsSwitch", "expected"]) setHidden(refs[name], true);
      setHidden(refs.alertsRow, !this._alertsProblem);
      setText(refs.alertsText, this._alertsProblem);
      this._summarizeWeather("");
      return;
    }
    const { options, expected } = now;
    const on = options.weather;
    const items = on ? (expected ?? [{ text: "No forecast for the alerts" }]) : [];
    this._summarizeWeather(on ? (expected?.length === 0 ? "Nothing expected" : "") : "Off");
    setHidden(refs.alertsRow, false);
    setHidden(refs.alertsSwitch, false);
    refs.alertsSwitch.setAttribute("aria-checked", String(Boolean(on || this._alertsDraft)));
    refs.alertsSwitch.disabled = this._hass.user?.is_admin === false;
    setText(
      refs.alertsText,
      !on && this._alertsDraft
        ? "Choose what you want to hear about, and select Save."
        : !on
          ? "Sends a message to your phone when rain, snow or strong wind is in the forecast for the next 24 hours."
          : !expected
            ? "None of your forecasts answers. This looks again every 15 minutes."
            : items.length
              ? "Alerts for the next 24 hours"
              : "Nothing to worry about in the next 24 hours.",
    );
    setHidden(refs.expected, !items.length);
    // While the block is closed, only what and when
    const open = this._opened.alerts;
    const key = JSON.stringify([items, open]);
    if (refs.expected.dataset.key !== key) {
      refs.expected.dataset.key = key;
      refs.expected.replaceChildren(
        ...items.map(({ kind, text }) =>
          el(
            "li",
            {},
            el("ha-icon", { icon: EXPECTED[kind] ?? "mdi:alert-circle-outline" }),
            el("span", {}, open ? text : text.replace(/ \([^)]*\)/, "").replace(/, also during the show\.$/, "").replace(/\.$/, "")),
          ),
        ),
      );
    }
    if (this._opened.alerts) this._showAlertsForm();
  }

  /** The weather now, or without a weather entity how the alerts are doing. */
  _summarizeWeather(otherwise) {
    this._summarize("alerts", this._now?.text ?? otherwise, false, { brief: Boolean(this._now), icon: this._now?.icon });
  }

  _savedAlerts() {
    const { options, sources } = this._alerts;
    const phones = this._phones().map(({ entity_id: id }) => id);
    return {
      ...options,
      weather_sources: options.weather_sources ?? sources.map(({ entity_id: id }) => id),
      // With one phone, there is nothing to choose.
      weather_notify: options.weather_notify ?? (phones.length === 1 ? phones : []),
    };
  }

  _phones() {
    return Object.values(this._hass.states)
      .filter(({ entity_id: id }) => id.startsWith("notify."))
      .sort((a, b) => a.entity_id.localeCompare(b.entity_id));
  }

  /** Change something in the form. Nothing happens before it is saved. */
  _editAlerts(change) {
    this._alertsError = "";
    this._alertsDraft = change && { ...this._alertsDraft, weather: true, ...change };
    this._showAlerts();
  }

  /** Show boxes to tick, and keep them while someone uses them. */
  _showTicks(name, title, items, chosen, nothing, edit = (change) => this._editAlerts(change)) {
    const box = this._refs[name];
    const key = JSON.stringify(items);
    if (box.dataset.key !== key) {
      box.dataset.key = key;
      box.replaceChildren(
        el("legend", {}, title),
        ...items.map(([id, label, more]) =>
          el(
            "label",
            {},
            el("input", {
              type: "checkbox",
              value: id,
              onchange: () =>
                edit({ [name]: [...box.querySelectorAll("input:checked")].map(({ value }) => value) }),
            }),
            el("span", {}, label, ...(more ? [el("small", {}, more)] : [])),
          ),
        ),
        ...(items.length ? [] : [el("small", {}, nothing)]),
      );
    }
    for (const input of box.querySelectorAll("input")) input.checked = chosen.includes(input.value);
  }

  _showAlertsForm() {
    const { _refs: refs, _hass: hass, _alerts: now, _alertsDraft: draft } = this;
    setHidden(refs.alertsForm, !now.options.weather && !draft);
    if (refs.alertsForm.hidden) return;
    const form = { ...this._savedAlerts(), ...draft };
    const admin = hass.user?.is_admin !== false;
    for (const name of ["weather_rain", "weather_snow", "weather_wind", "weather_quiet"]) {
      refs[name].setAttribute("aria-checked", String(Boolean(form[name])));
      refs[name].disabled = !admin;
    }
    const numbers = ["weather_rain_chance", "weather_snow_chance", "weather_wind_speed"];
    for (const name of numbers) {
      const value = String(form[name] ?? "");
      if (refs[name].value !== value && this.shadowRoot.activeElement !== refs[name]) refs[name].value = value;
    }
    setText(refs.weather_wind_speed_unit, now.unit);
    setHidden(refs.quietTimes, !form.weather_quiet);
    const times = ["weather_quiet_from", "weather_quiet_until"];
    for (const name of times) {
      const value = String(form[name] ?? "").slice(0, 5);
      if (refs[name].value !== value && this.shadowRoot.activeElement !== refs[name]) refs[name].value = value;
    }

    const nameOf = (id) => hass.states[id]?.attributes.friendly_name ?? id;
    const known = new Map(now.sources.map((source) => [source.entity_id, source]));
    const more = (ids, all) => [...all, ...ids.filter((id) => !all.includes(id))];
    this._showTicks(
      "weather_sources",
      "Forecasts",
      more(form.weather_sources, [...known.keys()]).map((id) => {
        const { name, provider, gives } = known.get(id) ?? { name: nameOf(id) };
        const words = gives?.map((item) => GIVES[item]).join(", ") ?? "no forecast now";
        // Many are called "Home", so say first which integration it is.
        return [id, provider || name, provider ? `${name}: ${words}` : words[0].toUpperCase() + words.slice(1)];
      }),
      form.weather_sources,
      "No weather integration with a forecast by the hour.",
    );
    const chosen = form.weather_sources.map((id) => known.get(id)?.gives).filter(Boolean);
    const gustless = form.weather_wind && chosen.length && !chosen.some((gives) => gives.includes("gust"));
    setText(
      refs.gustHint,
      gustless
        ? "These forecasts have no gusts, so only the wind itself counts. Open-Meteo has them, and is free: add it under Settings, Devices & services."
        : "One forecast is enough for a message. One without chances counts when it expects rain or snow.",
    );
    this._showTicks(
      "weather_notify",
      "Send messages to",
      more(
        form.weather_notify,
        this._phones().map(({ entity_id: id }) => id),
      ).map((id) => [id, nameOf(id)]),
      form.weather_notify,
      "Install the Home Assistant app on your phone and sign in, and it shows up here.",
    );

    setText(refs.alertsError, this._alertsError ?? "");
    setHidden(refs.alertsError, !this._alertsError);
    setHidden(refs.alertsButtons, !draft);
    setHidden(refs.alertsTest, Boolean(draft) || !admin);
    setHidden(refs.alertsAdmin, admin);
    refs.alertsSave.disabled = Boolean(this._savingAlerts) || !form.weather_sources.length || !form.weather_notify.length ||
      [...numbers, ...times].some((name) => !form[name]);
    for (const input of refs.alertsForm.querySelectorAll("input")) input.disabled = !admin;
  }

  async _chooseAlerts(options) {
    this._savingAlerts = true;
    this._showAlerts();
    try {
      await this._hass.callWS({ type: `${PLATFORM}/weather/choose`, entity_id: this._entity, options });
      this._alertsDraft = undefined;
      this._alertsError = "";
    } catch (error) {
      this._alertsError =
        error.code === "invalid_format" ? "Enter a chance from 1% to 100%, and a wind of 1 or more." : error.message;
    }
    this._savingAlerts = false;
    this._showAlerts();
  }

  _saveAlerts() {
    if (!this._alertsDraft || this._refs.alertsSave.disabled) return;
    const form = { ...this._savedAlerts(), ...this._alertsDraft };
    this._chooseAlerts({
      ...form,
      weather_rain_chance: Number(form.weather_rain_chance),
      weather_snow_chance: Number(form.weather_snow_chance),
      weather_wind_speed: Number(form.weather_wind_speed),
    });
  }

  /** Turning it on for the first time only shows what there is to choose. */
  _toggleAlerts() {
    const { weather, weather_notify: phones, weather_sources: sources } = this._alerts.options;
    if (weather) this._chooseAlerts({ weather: false });
    else if (this._alertsDraft) this._editAlerts(undefined);
    else {
      this._editAlerts({});
      if (phones?.length && sources?.length) this._saveAlerts();
    }
  }

  async _testAlerts() {
    const { alertsTest: button } = this._refs;
    button.disabled = true;
    try {
      await this._hass.callWS({ type: `${PLATFORM}/weather/send`, entity_id: this._entity });
      setText(button, "Sent");
    } catch (error) {
      this._alertsError = error.message;
      this._showAlerts();
    }
    setTimeout(() => {
      button.disabled = false;
      setText(button, "Send a test message");
    }, 4000);
  }

  /** Whether one brightness is for the player and its remotes. */
  _shared() {
    return !missing(this._state(this._main, "number.brightness_all"));
  }

  _levelOf(controller) {
    return this._state(controller, this._shared() ? "number.brightness_all" : "number.brightness");
  }

  _setVolume(controller, value) {
    const all = this._state(controller, "number.volume_all");
    if (missing(all)) {
      this._call("media_player", "volume_set", controller?.ids["media_player.player"], { volume_level: value / 100 });
    } else this._call("number", "set_value", all.entity_id, { value });
  }

  /** How the levels of all controllers go together, or change that. */
  async _askLinks(options) {
    const { _refs: refs } = this;
    const say = (name, text) => {
      setText(refs[`link_${name}_text`], text);
      setHidden(refs[`link_${name}_text`], !text);
    };
    const names = ["brightness", "volume"];
    const nothing = {
      brightness: "Two controllers that are on and have the fpp-brightness plugin can share one brightness.",
      volume: "Two controllers that are on can share one volume.",
    };
    for (const name of names) refs[`link_${name}`].disabled = true;
    try {
      const now = await this._hass.callWS({
        type: `${PLATFORM}/link`,
        entity_id: this._entity,
        ...(options ? { options } : {}),
      });
      const admin = this._hass.user?.is_admin !== false;
      for (const name of names) {
        const { count, mode } = now[`link_${name}`];
        setHidden(refs[`link_${name}_field`], count < 2);
        setOptions(
          refs[`link_${name}`],
          [["off", "Not linked"], ["relative", "Together, with their differences"], ["absolute", "The same for all"]],
          mode,
        );
        say(
          name,
          count < 2 ? nothing[name]
            : !admin ? "Only an administrator can change this."
              : mode === "off" ? `The slider is for ${this._main?.name ?? "the player"} alone.`
                : mode === "relative" ? "The slider shows the highest one, and the others keep their difference."
                  : "The slider is for all controllers.",
        );
        refs[`link_${name}`].disabled = !admin;
      }
    } catch (error) {
      const text = {
        unknown_command: "Restart Home Assistant to use this.",
        not_found: "You can link the controllers when they are on.",
      }[error.code] ?? `Could not do this: ${error.message}`;
      for (const name of names) {
        say(name, text);
        setHidden(refs[`link_${name}_field`], true);
      }
    }
  }

  _chooseLink(name) {
    this._askLinks({ [name]: this._refs[name].value });
  }

  _setLevel(name, value) {
    const input = this._refs[name];
    if (this._held === input || Number.isNaN(value)) return;
    input.value = value;
    showLevel(input, this._refs[`${name}Value`]);
  }

  _updateControllers() {
    const { _refs: refs } = this;
    this._offer("controllers", this._controllers.length);
    const first = this._controllers.filter((controller) => controller === this._main);
    const others = this._controllers.filter((controller) => controller !== this._main);
    const items = [...first, ...others].map((controller) => {
      let row = this._rows.get(controller.id);
      if (!row) this._rows.set(controller.id, (row = this._buildRow()));
      this._updateRow(row, controller);
      return row.item;
    });
    for (const board of this._boards) {
      let row = this._boardRows.get(board.id);
      if (!row) this._boardRows.set(board.id, (row = this._buildBoard()));
      this._updateBoard(row, board);
      items.push(row.item);
    }
    for (const board of this._others) {
      let row = this._otherRows.get(board.id);
      if (!row) this._otherRows.set(board.id, (row = this._buildOther()));
      this._updateOther(row, board);
      items.push(row.item);
    }
    this._updateWled();
    this._updateFound();
    this._updateWaiting();
    // Moving an element closes menus and drops the focus, so only when needed.
    if (items.some((item, index) => refs.controllers.children[index] !== item) ||
        refs.controllers.children.length !== items.length) {
      refs.controllers.replaceChildren(...items);
    }
    const levels = [
      ...this._controllers.map((controller) => this._problems(controller).level),
      ...this._boards.map((board) => this._boardProblems(board).level),
      ...this._others.map((board) => this._otherProblems(board).level),
    ];
    const off = levels.filter((level) => level === "none").length;
    const bad = levels.filter(Boolean).length - off;
    const all = levels.length;
    const word = this._controllers.some((one, index) => levels[index] === "none" && this._away(one)?.word === "Starting")
      ? "starting"
      : "off";
    this._summarize(
      "controllers",
      bad
        ? `${bad} of ${all} with problems`
        : off
          ? off < all ? `${off} of ${all} ${word}` : `${all > 1 ? "All " : ""}${word}`.replace(/^[a-z]/, (letter) => letter.toUpperCase())
          : all > 1 ? `All ${all} fine` : "Fine",
      levels.includes("bad"),
    );
  }

  // WLED boards, which FPP sends the colors of their lights

  _isGone(board) {
    return board.all.every((id) => (this._hass.states[id]?.state ?? "unavailable") === "unavailable");
  }

  _boardProblems(board) {
    const running = this._isRunning(this._main);
    if (this._isGone(board)) {
      const away = this._awayBy(board.power, "The board needs");
      if (!away) return { level: "bad", problems: ["Not reachable"] };
      const alone = away.word === "Off" && running;
      return alone
        ? { level: "bad", problems: [`No power: ${away.text.slice(0, -1)}`] }
        : { level: "none", problems: [], word: away.word };
    }
    const problems = [];
    const override = this._state(board, "select.live_override");
    const ignores = !missing(override) && override.state !== "0";
    if (ignores) problems.push("Live override is on, so it ignores the show");
    const signal = this._state(board, "sensor.wifi_rssi");
    if (wledBars(signal) === 1) problems.push(`Wi-Fi is weak (${this._hass.formatEntityState(signal)})`);
    return { level: ignores && running ? "bad" : problems.length ? "warn" : "", problems, ignores };
  }

  /** The light of a board itself, for while there is no show. */
  _boardLights(board) {
    const main = board.ids["light.main"];
    const lights = main && !missing(this._hass.states[main]) ? [main] : board.segments;
    return lights.filter((id) => !missing(this._hass.states[id]));
  }

  _buildBoard() {
    const row = {};
    const part = (name, node) => (row[name] = node);
    const fact = (name, label) => part(name, el("div", {}, el("dt", {}, label), el("dd")));
    row.item = el(
      "li",
      {},
      el(
        "details",
        {},
        el(
          "summary",
          {},
          part("lamp", el("span", { className: "lamp" })),
          el(
            "span",
            { className: "what" },
            part("name", el("b")),
            part("status", el("span")),
            part(
              "page",
              el("a", { target: "_blank", rel: "noreferrer", onclick: (event) => event.stopPropagation() }, "Open WLED"),
            ),
          ),
          el("span", { className: "health muted" }, part("health", el("span")), part("wifiIcon", el("ha-icon"))),
        ),
        el(
          "div",
          { className: "more" },
          part("problemList", el("ul", { className: "problems" })),
          part(
            "release",
            el(
              "button",
              {
                type: "button",
                hidden: true,
                onclick: () => this._call("select", "select_option", row.board.ids["select.live_override"], { option: "0" }),
              },
              "Turn off Live override",
            ),
          ),
          el(
            "dl",
            { className: "facts wide-facts" },
            fact("wifi", "Wi-Fi"),
            fact("leds", "LEDs"),
            fact("current", "Current (estimate)"),
            fact("version", "Version"),
          ),
          part(
            "own",
            el(
              "div",
              { className: "own" },
              el("span", {}, "Its own light", el("small", {}, "For while there is no show. The show also plays when this is off.")),
              part("light", toggle("Its own light", () => {
                const on = row.light.getAttribute("aria-checked") === "true";
                for (const id of this._boardLights(row.board)) this._call("light", on ? "turn_off" : "turn_on", id);
              })),
            ),
          ),
          part(
            "remove",
            el("button", { type: "button", onclick: () => this._changeWled(row.board.id, false) }, "Take it out of the show"),
          ),
        ),
      ),
    );
    return row;
  }

  _updateBoard(row, board) {
    row.board = board;
    const gone = this._isGone(board);
    const { level, problems, word, ignores } = this._boardProblems(board);
    row.lamp.className = `lamp ${level}`;
    setText(row.name, board.name);
    const status = gone
      ? (word ?? (this._awayBy(board.power)?.word ?? "Not reachable"))
      : ignores ? "Ignores the show" : "Ready";
    setText(row.status, status);
    setHidden(row.page, !/^https?:/.test(board.url ?? ""));
    if (!row.page.hidden) row.page.href = board.url;

    const signal = this._state(board, "sensor.wifi_rssi");
    const bars = wledBars(signal);
    setHidden(row.wifi, !bars);
    setHidden(row.wifiIcon, !bars);
    if (bars) {
      const text = this._hass.formatEntityState(signal);
      setText(row.wifi.lastChild, text);
      row.wifiIcon.title = `Wi-Fi: ${text}`;
      row.wifiIcon.setAttribute("icon", `mdi:wifi-strength-${bars}`);
    }
    const leds = this._state(board, "sensor.info_leds_count");
    const current = this._state(board, "sensor.estimated_current");
    for (const [name, state] of Object.entries({ leds, current })) {
      setHidden(row[name], missing(state));
      if (!missing(state)) setText(row[name].lastChild, this._hass.formatEntityState(state));
    }
    setText(row.health, missing(leds) ? "" : this._hass.formatEntityState(leds));
    setHidden(row.version, !board.version);
    setText(row.version.lastChild, board.version ?? "");

    const key = JSON.stringify(problems);
    if (key !== row.problems) {
      row.problems = key;
      row.problemList.replaceChildren(...problems.map((text) => el("li", {}, el("span", {}, text))));
    }
    setHidden(row.release, !ignores);
    const lights = this._boardLights(board);
    setHidden(row.own, !lights.length);
    row.light.setAttribute("aria-checked", String(lights.some((id) => this._hass.states[id].state === "on")));
    row.light.setAttribute("aria-label", `Own light of ${board.name}`);
    setHidden(row.remove, this._hass.user?.is_admin === false);
  }

  /** Offer the boards that are not part of the show yet. */
  _updateWled() {
    const { _refs: refs } = this;
    const added = new Set(this._boards.map(({ id }) => id));
    const others = [...(this._wled?.values() ?? [])]
      .filter(({ id }) => !added.has(id))
      .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
    setHidden(refs.wledBox, !others.length || !this._power || this._hass.user?.is_admin === false);
    const key = JSON.stringify(others.map(({ id, name }) => [id, name]));
    if (key === refs.wledFound.dataset.key) return;
    refs.wledFound.dataset.key = key;
    refs.wledFound.replaceChildren(
      ...others.map(({ id, name }) =>
        el(
          "div",
          { className: "field outlet" },
          el("span", {}, name),
          el("button", { type: "button", "aria-label": `Add ${name}`, onclick: () => this._changeWled(id, true) }, "Add"),
        ),
      ),
    );
  }

  _toggleWled() {
    const { wledForm, wledButton, wledError } = this._refs;
    const open = wledForm.hidden;
    setHidden(wledForm, !open);
    setHidden(wledError, true);
    wledButton.setAttribute("aria-expanded", String(open));
  }

  async _changeWled(board, wanted) {
    const { wledError } = this._refs;
    const player = this._boards.find(({ id }) => id === board)?.player ?? (this._main ?? this._controllers[0]).id;
    setHidden(wledError, true);
    try {
      await this._hass.callWS({ type: `${PLATFORM}/wled`, device_id: player, board, part_of_show: wanted });
    } catch (error) {
      setText(wledError, error.code === "unknown_command" ? "Restart Home Assistant to use this." : `Could not save this: ${error.message}`);
      setHidden(wledError, false);
    }
  }

  // Controllers of other makers, such as Falcon and Genius. The player asks them.

  _otherProblems({ now, power, receivers }) {
    const running = this._isRunning(this._main);
    const away = this._awayBy(power, "The board needs");
    if (away?.word === "Off") {
      return running
        ? { level: "bad", problems: [`No power: ${away.text.slice(0, -1)}`], word: "Off" }
        : { level: "none", problems: [], word: "Off" };
    }
    if (!now || now.there === null) return { level: "none", problems: [], word: away?.word ?? "Not known" };
    if (!now.there) {
      return away ? { level: "none", problems: [], word: away.word } : { level: "bad", problems: ["Not reachable"], word: "Not reachable" };
    }
    const without = running ? this._darkReceivers(receivers) : [];
    const lost = now.lost.filter((name) => !this._isOff(receivers?.find(({ key }) => key === name)?.outlet));
    const blown = now.ports.filter(({ fuse }) => fuse === "blown").map(({ name }) => name);
    const many = blown.length > 1;
    const dark = now.ports.filter(({ fuse }) => fuse === "unpowered").map(({ name }) => name);
    const problems = [
      ...(now.testing ? ["In its test mode, so it ignores the show"] : []),
      ...(now.too_hot ? ["Too hot, so it dims its lights"] : []),
      ...(blown.length ? [`${many ? "Fuses" : "Fuse"} blown on port${many ? "s" : ""} ${blown.join(", ")}`] : []),
      ...(dark.length ? [dark.length > 3 ? `No power on ${dark.length} ports` : `No power on port${dark.length > 1 ? "s" : ""} ${dark.join(", ")}`] : []),
      ...without,
      ...lost.map((name) => `Receiver ${name} does not answer any more`),
    ];
    return { level: problems.length ? (running ? "bad" : "warn") : "", problems, word: now.testing ? "Test mode" : "Ready" };
  }

  _buildOther() {
    const row = {};
    const part = (name, node) => (row[name] = node);
    const fact = (name, label) => part(name, el("div", {}, el("dt", {}, label), el("dd")));
    row.item = el(
      "li",
      {},
      el(
        "details",
        {},
        el(
          "summary",
          {},
          part("lamp", el("span", { className: "lamp" })),
          el(
            "span",
            { className: "what" },
            part("name", el("b")),
            part("status", el("span")),
            part(
              "page",
              el("a", { target: "_blank", rel: "noreferrer", onclick: (event) => event.stopPropagation() }, "Open its page"),
            ),
          ),
          part("health", el("span", { className: "health muted" })),
        ),
        el(
          "div",
          { className: "more" },
          part("problemList", el("ul", { className: "problems" })),
          el(
            "dl",
            { className: "facts wide-facts" },
            fact("kind", "Kind"),
            fact("temperature", "Temperature"),
            fact("processor", "Processor"),
            fact("voltage", "Voltage"),
            fact("current", "Current"),
            fact("rate", "Frames per second"),
            fact("since", "On since"),
            fact("firmware", "Firmware"),
          ),
          part("locked", el("p", { className: "note", hidden: true }, "Its web page has a password, so FPP can only tell that it is there.")),
          part(
            "closed",
            el(
              "div",
              { className: "linked", hidden: true },
              el(
                "p",
                {},
                "FPP does not pass on questions about its ports. To see them here, its address has to be in the ",
                part("proxies", el("a", { target: "_blank", rel: "noreferrer" }, "Proxy Settings")),
                " of FPP. Your lights do not notice when it is added.",
              ),
              part("passOn", el("button", { type: "button", onclick: () => this._passOn(row) })),
              part("closedError", el("p", { className: "failed", role: "alert", hidden: true })),
            ),
          ),
          part("reset", el("button", { type: "button", hidden: true, onclick: () => this._resetOther(row) })),
          part("outputs", el("div", { className: "outputs" })),
          part(
            "remove",
            el("button", { type: "button", onclick: () => this._changeOther(row.board.player, { board: row.board.id }) }, "Take it out of the show"),
          ),
        ),
      ),
    );
    return row;
  }

  _updateOther(row, board) {
    row.board = board;
    const { now } = board;
    const { level, problems, word } = this._otherProblems(board);
    const language = this._hass.locale?.language;
    row.lamp.className = `lamp ${level}`;
    setText(row.name, board.name);
    const count = now?.there ? problems.length : 0;
    setText(row.status, count ? `${word}, ${count} ${count > 1 ? "problems" : "problem"}` : word);
    row.page.href = `http://${board.address}`;
    const said = now?.there ? now : { temperatures: [], voltages: [], ports: [] };
    const amps = (value, digits = 2) =>
      `${(value / 1000).toLocaleString(language, { minimumFractionDigits: digits, maximumFractionDigits: digits })} A`;
    const fahrenheit = this._hass.config?.unit_system?.temperature === "°F";
    const degrees = (value) => `${Math.round(fahrenheit ? value * 1.8 + 32 : value)} ${fahrenheit ? "°F" : "°C"}`;
    const since = said.started && new Date(said.started);
    const facts = {
      kind: board.model,
      temperature: said.temperatures.map(degrees).join(", "),
      processor: said.processor == null ? "" : degrees(said.processor),
      voltage: said.voltages.map((value) => `${value.toLocaleString(language, { minimumFractionDigits: 1 })} V`).join(", "),
      current: said.milliamps == null ? "" : amps(said.milliamps, 1),
      rate: said.frame_rate == null ? "" : String(Math.round(said.frame_rate)),
      since: since ? since.toLocaleString(language, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "",
      firmware: said.firmware ? `${said.firmware}${said.update ? ` (${said.update} is available)` : ""}` : "",
    };
    for (const [name, text] of Object.entries(facts)) {
      setHidden(row[name], !text);
      setText(row[name].lastChild, text ?? "");
    }
    setText(row.health, facts.current || (said.temperatures.length ? degrees(Math.max(...said.temperatures)) : ""));
    setHidden(row.locked, !said.locked);
    setHidden(row.closed, !said.closed);
    setHidden(row.passOn, this._hass.user?.is_admin === false);
    row.passOn.disabled = Boolean(row.passing);
    setText(row.passOn, row.passing ? "Adding it. This takes some seconds" : `Add ${board.address} to FPP`);
    const player = this._controllers.find(({ id }) => id === board.player)?.url ?? "";
    if (/^https?:/.test(player)) row.proxies.href = `${player.replace(/\/$/, "")}/proxies.php`;
    const key = JSON.stringify(problems);
    if (key !== row.problems) {
      row.problems = key;
      row.problemList.replaceChildren(...problems.map((text) => el("li", {}, el("span", {}, text))));
    }
    const dark = (board.receivers ?? []).filter(({ outlet }) => this._isOff(outlet)).map(({ key: name }) => name);
    const outputs = JSON.stringify([said.ports, dark]);
    if (outputs !== row.shown) {
      row.shown = outputs;
      const groups = new Map();
      // Empty ports are only worth a line when something is wrong or draws power.
      const used = said.ports.filter(({ pixels, milliamps, fuse }) => pixels !== 0 || milliamps > 50 || fuse === "blown");
      const empty = said.ports.length - used.length;
      for (const port of used) groups.set(port.group, [...(groups.get(port.group) ?? []), port]);
      const words = { blown: "Fuse blown", off: "Off", unpowered: "No power" };
      const about = ({ props, pixels }) => [props.join(", "), pixels ? `${pixels.toLocaleString(language)} pixels` : ""].filter(Boolean).join(", ");
      row.outputs.replaceChildren(
        ...[...groups].map(([group, ports]) => {
          // Some receivers never answer, so there is only what the setup says.
          const there = ports.some((port) => port.there !== false);
          return el(
            "section",
            {},
            el("h4", {}, group ? `Receiver ${group}` : "On the board", ...(dark.includes(group) ? [el("small", {}, "No power")] : there ? [] : [el("small", {}, "No answer")])),
            ...(there
              ? [
                  el(
                    "ul",
                    { className: ports.some(about) ? "named" : "" },
                    ...ports.map((port) => {
                      const { name, milliamps, fuse } = port;
                      const value = words[fuse] ?? (milliamps === null ? (port.pixels === null ? "Not known" : "") : amps(milliamps));
                      return el(
                        "li",
                        { className: fuse === "blown" || fuse === "unpowered" ? "bad" : "" },
                        el("span", {}, `Port ${name}`, ...(about(port) ? [el("small", {}, about(port))] : [])),
                        el("b", {}, value),
                      );
                    }),
                  ),
                ]
              : []),
          );
        }),
        ...(empty ? [el("p", { className: "note" }, `Nothing is set up on ${used.length ? `${empty} other` : empty} port${empty > 1 ? "s" : ""}.`)] : []),
      );
    }
    const blown = said.ports.filter(({ fuse }) => fuse === "blown").length;
    const reset = board.reset && this._hass.states[board.reset];
    if (!blown) row.asked = false;
    setHidden(row.reset, !blown || !reset || reset.state === "unavailable");
    setText(row.reset, row.asked ? "Tap again to reset the fuses" : blown > 1 ? `Reset ${blown} fuses` : "Reset the fuse");
    setHidden(row.outputs, !said.ports.length);
    setHidden(row.remove, this._hass.user?.is_admin === false);
  }

  /** Have FPP pass on the questions to this controller. */
  async _passOn(row) {
    row.passing = true;
    setHidden(row.closedError, true);
    this._updateOther(row, row.board);
    try {
      await this._hass.callWS({ type: `${PLATFORM}/board/pass_on`, device_id: row.board.player, board: row.board.id });
    } catch (error) {
      setText(row.closedError, error.code === "unknown_command" ? "Restart Home Assistant to use this." : error.message);
      setHidden(row.closedError, false);
    }
    row.passing = false;
    this._updateOther(row, row.board);
  }

  /** Nothing else changes anything on these controllers, so ask first. */
  async _resetOther(row) {
    row.asked = !row.asked;
    this._updateOther(row, row.board);
    if (row.asked) {
      clearTimeout(row.wait);
      row.wait = setTimeout(() => {
        row.asked = false;
        this._updateOther(row, row.board);
      }, 6000);
      return;
    }
    clearTimeout(row.wait);
    row.reset.disabled = true;
    await this._call("button", "press", row.board.reset);
    row.reset.disabled = false;
  }

  /** Offer the controllers that a player found and that are not part of the show yet. */
  _updateFound() {
    const { _refs: refs } = this;
    const found = this._controllers.flatMap(({ id }) => (this._power?.[id]?.found ?? []).map((one) => ({ ...one, player: id })));
    setHidden(refs.otherBox, !found.length || this._hass.user?.is_admin === false);
    const key = JSON.stringify(found);
    if (key === refs.otherFound.dataset.key) return;
    refs.otherFound.dataset.key = key;
    refs.otherFound.replaceChildren(
      ...found.map(({ address, name, model, player }) =>
        el(
          "div",
          { className: "field outlet" },
          el("span", {}, el("span", {}, name), el("small", {}, [model, address].filter(Boolean).join(", "))),
          el("button", { type: "button", "aria-label": `Add ${name}`, onclick: () => this._changeOther(player, { address }) }, "Add"),
        ),
      ),
    );
  }

  // Controllers that get the show, and that nobody added or left out yet

  _updateWaiting() {
    const { _refs: refs } = this;
    const waiting = this._controllers.flatMap(({ id }) => (this._power?.[id]?.waiting ?? []).map((one) => ({ ...one, player: id })));
    this._waiting = waiting;
    setHidden(refs.waiting, !waiting.length || this._hass.user?.is_admin === false);
    const key = JSON.stringify(waiting);
    if (key === refs.waitingList.dataset.key) return;
    refs.waitingList.dataset.key = key;
    setHidden(refs.waitingError, true);
    setText(refs.waitingTitle, waiting.length > 1 ? `${waiting.length} new controllers found` : "New controller found");
    setText(
      refs.waitingText,
      waiting.length > 1
        ? "Your show goes to these too. Add them, and you hear when one has a problem. What you leave out can still be added later under Controllers."
        : "Your show goes to this one too. Add it, and you hear when it has a problem. If you leave it out, you can still add it later under Controllers.",
    );
    setHidden(refs.waitingAll, waiting.filter(({ kind }) => kind !== "new_wled").length < 2);
    const hints = {
      unknown: "FPP does not know what this is. It can only tell whether it is there.",
      new_wled: "Set it up in Home Assistant first. Then it can be added here.",
    };
    refs.waitingList.replaceChildren(
      ...waiting.map((one) => {
        const { kind, name, model, address } = one;
        const about = [model, address].filter((text) => text && text !== name).join(", ");
        return el(
          "li",
          {},
          el("span", {}, el("b", {}, name), ...(about ? [el("small", {}, about)] : []), ...(hints[kind] ? [el("small", {}, hints[kind])] : [])),
          el(
            "div",
            {},
            el("button", { type: "button", "aria-label": `Leave out ${name}`, onclick: () => this._answer([one], false) }, "Leave out"),
            kind === "new_wled"
              ? el("button", { type: "button", className: "main", "aria-label": `Set up ${name}`, onclick: () => this._setUpWled() }, "Set up")
              : el("button", { type: "button", className: "main", "aria-label": `Add ${name}`, onclick: () => this._answer([one], true) }, "Add"),
          ),
        );
      }),
    );
  }

  _answerAll() {
    return this._answer(this._waiting.filter(({ kind }) => kind !== "new_wled"), true);
  }

  async _answer(some, wanted) {
    const { _refs: refs } = this;
    // The list changes with each answer.
    const buttons = (disabled) => refs.waiting.querySelectorAll("button").forEach((button) => (button.disabled = disabled));
    setHidden(refs.waitingError, true);
    for (const { kind, key, address, name, player } of some) {
      const message = !wanted
        ? { type: `${PLATFORM}/leave_out`, key }
        : kind === "wled"
          ? { type: `${PLATFORM}/wled`, board: key, part_of_show: true }
          : { type: `${PLATFORM}/board`, address };
      buttons(true);
      try {
        await this._hass.callWS({ ...message, device_id: player });
      } catch (error) {
        setText(refs.waitingError, `Could not save this for ${name}: ${error.message}`);
        setHidden(refs.waitingError, false);
        break;
      } finally {
        buttons(false);
      }
    }
  }

  _setUpWled() {
    history.pushState(null, "", "/config/integrations/dashboard/add?domain=wled");
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
  }

  _toggleOther() {
    const { otherForm, otherButton, otherError } = this._refs;
    const open = otherForm.hidden;
    setHidden(otherForm, !open);
    setHidden(otherError, true);
    otherButton.setAttribute("aria-expanded", String(open));
  }

  /** Add a controller by its address, or take one out. */
  async _changeOther(player, which) {
    const { otherError } = this._refs;
    setHidden(otherError, true);
    try {
      await this._hass.callWS({ type: `${PLATFORM}/board`, device_id: player, ...which });
    } catch (error) {
      setText(otherError, `Could not save this: ${error.message}`);
      setHidden(otherError, false);
    }
  }

  /** One controller: a line that opens to its details and ports. */
  _buildRow() {
    const row = { ports: new Map() };
    const part = (name, node) => (row[name] = node);
    const fact = (name, label) =>
      part(name, el("div", {}, el("dt", {}, label), el("dd")));
    row.item = el(
      "li",
      {},
      el(
        "details",
        { ontoggle: () => row.controller && this._updatePorts(row) },
        part(
          "summary",
          el(
            "summary",
            {},
            part("lamp", el("span", { className: "lamp" })),
            el(
              "span",
              { className: "what" },
              part("name", el("b")),
              part("status", el("span")),
              part(
                "page",
                el(
                  "a",
                  // Following the link should not also open or close the row.
                  { target: "_blank", rel: "noreferrer", onclick: (event) => event.stopPropagation() },
                  "Open FPP",
                ),
              ),
            ),
            el(
              "span",
              { className: "health muted" },
              part("health", el("span")),
              part("wifiIcon", el("ha-icon")),
            ),
          ),
        ),
        el(
          "div",
          { className: "more" },
          part("problemList", el("ul", { className: "problems" })),
          part("newer", el("ul", { className: "newer", "aria-label": "Updates" })),
          part("fuses", el("button", { hidden: true, onclick: () => this._resetFuses(row) })),
          part("fix", el("button", { hidden: true, onclick: () => this._restart(row) })),
          el(
            "dl",
            { className: "facts" },
            fact("wifi", "Wi-Fi"),
            fact("cpu", "CPU"),
            fact("memory", "Memory"),
            fact("disk_used", "Storage"),
            fact("version", "Version"),
          ),
          this._buildLevel(row, "brightness"),
          this._buildLevel(row, "volume"),
          part("portList", el("ul", { className: "ports" })),
          part(
            "note",
            el(
              "p",
              { className: "note" },
              "All ports are off now. FPP turns them on when the lights start, and off when they stop.",
            ),
          ),
          this._buildSettings(row),
        ),
      ),
    );
    return row;
  }

  /** How the integration treats a controller. Loaded when someone opens it. */
  _buildSettings(row) {
    const set = (row.set = {});
    const part = (name, node) => (set[name] = node);
    const edit = () => this._showSettings(row, true);
    const tick = (name, text, small) =>
      el(
        "label",
        { className: "lasting" },
        part(name, el("input", { type: "checkbox", onchange: edit })),
        el("span", {}, text, ...(small ? [el("small", {}, small)] : [])),
      );
    return part(
      "box",
      el(
        "div",
        { className: "linked" },
        part(
          "button",
          el(
            "button",
            { type: "button", className: "expand", "aria-expanded": "false", onclick: () => this._toggleSettings(row) },
            el("span", {}, "Settings"),
            el("span"),
          ),
        ),
        part(
          "form",
          el(
            "form",
            {
              className: "fields",
              hidden: true,
              noValidate: true,
              onsubmit: (event) => {
                event.preventDefault();
                this._saveSettings(row);
              },
            },
            part(
              "names",
              el(
                "label",
                { className: "field" },
                "Titles and artists of songs from",
                el(
                  "span",
                  { className: "pick" },
                  part(
                    "song_names",
                    el(
                      "select",
                      { onchange: edit },
                      el("option", { value: "remote_falcon" }, "Remote Falcon"),
                      el("option", { value: "tags" }, "The tags in the media file"),
                      el("option", { value: "file" }, "The file name"),
                    ),
                  ),
                ),
                el("small", {}, "A song that is not there gets the next best name."),
              ),
            ),
            el(
              "div",
              { className: "lead" },
              el("span", {}, "Ask for its status every"),
              el(
                "span",
                { className: "unit" },
                part(
                  "scan_interval",
                  el("input", { type: "number", inputMode: "numeric", min: 2, max: 300, step: 1, "aria-label": "Seconds between updates", oninput: edit }),
                ),
                el("span", {}, "sec"),
              ),
            ),
            tick("use_mqtt", "Instant updates with MQTT", "Does nothing until FPP uses the same broker as Home Assistant"),
            part(
              "topic",
              el(
                "label",
                { className: "field" },
                "MQTT topic",
                part("mqtt_topic", el("input", { type: "text", autocapitalize: "off", spellcheck: false, placeholder: "Found by itself", oninput: edit })),
              ),
            ),
            tick("model_lights", "Add a light for each model", "This can add many lights to Home Assistant"),
            part(
              "buttons",
              el(
                "div",
                { className: "row", hidden: true },
                part("save", el("button", { className: "grow main" }, "Save")),
                el("button", { type: "button", className: "grow", onclick: () => this._showSettings(row, false) }, "Undo changes"),
              ),
            ),
          ),
        ),
        part("error", el("p", { className: "failed", role: "alert", hidden: true })),
      ),
    );
  }

  async _toggleSettings(row) {
    const { form, button, error } = row.set;
    const open = button.getAttribute("aria-expanded") !== "true";
    button.setAttribute("aria-expanded", String(open));
    setHidden(error, true);
    setHidden(form, true);
    if (open) await this._askSettings(row);
  }

  /** Get the settings of a controller, or change them. */
  async _askSettings(row, options) {
    const { form, button, save, error } = row.set;
    save.disabled = true;
    try {
      row.settings = await this._hass.callWS({
        type: `${PLATFORM}/settings`,
        device_id: row.controller.id,
        ...(options ? { options } : {}),
      });
      setHidden(error, true);
      setHidden(form, button.getAttribute("aria-expanded") !== "true");
      this._showSettings(row, false);
    } catch (problem) {
      setText(error, SETTINGS_ERRORS[problem.code] ?? `Could not do this: ${problem.message}`);
      setHidden(error, false);
    }
    save.disabled = false;
  }

  /** Take over what was changed elsewhere, and leave what someone is changing here. */
  async _refreshSettings(row) {
    const { set } = row;
    try {
      const settings = await this._hass.callWS({ type: `${PLATFORM}/settings`, device_id: row.controller.id });
      if (set.form.hidden || set.save.disabled) return;
      const edited = FIELDS.filter((name) => this._isEdited(row, name));
      row.settings = settings;
      for (const name of FIELDS) if (!edited.includes(name)) this._fillSetting(row, name);
      this._showSettings(row, edited.some((name) => this._isEdited(row, name)));
    } catch {
      // What is there stays.
    }
  }

  _isEdited({ set, settings }, name) {
    const input = set[name];
    return input.type === "checkbox" ? input.checked !== settings[name] : input.value !== String(settings[name] ?? "");
  }

  _fillSetting({ set, settings }, name) {
    const input = set[name];
    if (input.type === "checkbox") input.checked = settings[name];
    else input.value = settings[name] ?? "";
  }

  /** Show what is saved, or only what follows from what someone changed. */
  _showSettings(row, changed) {
    const { set, settings } = row;
    if (!changed) {
      for (const name of FIELDS) this._fillSetting(row, name);
      setHidden(set.error, true);
    }
    setHidden(set.names, !("song_names" in settings));
    setHidden(set.topic, !set.use_mqtt.checked);
    setHidden(set.buttons, !changed);
  }

  _saveSettings(row) {
    const { set, settings } = row;
    this._askSettings(row, {
      scan_interval: Math.round(set.scan_interval.value),
      use_mqtt: set.use_mqtt.checked,
      mqtt_topic: set.mqtt_topic.value,
      model_lights: set.model_lights.checked,
      ...("song_names" in settings ? { song_names: set.song_names.value } : {}),
    });
  }

  _updateRow(row, controller) {
    row.controller = controller;
    setHidden(row.set.box, this._hass.user?.is_admin === false);
    const { level, problems, restart } = this._problems(controller);
    const status = this._state(controller, "sensor.status");
    const newer = this._newer(controller);
    this._showNewer(row, newer);
    row.lamp.className = `lamp ${level}`;
    setText(row.name, controller.name);
    setText(
      row.status,
      [
        missing(status) ? (this._away(controller)?.word ?? (this._heard(controller)?.plays ? "Playing, out of reach" : "Not reachable")) : this._hass.formatEntityState(status),
        // The show lists the problems. Without it, there is more inside.
        problems.length && !missing(this._state(controller, "media_player.player"))
          ? `${problems.length} ${problems.length === 1 ? "problem" : "problems"}`
          : "",
        newer.length ? (newer.length > 1 ? `${newer.length} updates available` : "update available") : "",
      ].filter(Boolean).join(", "),
    );
    setText(row.health, this._health(controller));
    this._updateProblems(row, problems);
    const wifi = this._state(controller, "sensor.wifi_signal");
    const { quality } = (missing(wifi) ? undefined : wifi.attributes) ?? {};
    setHidden(row.wifi, !quality);
    setHidden(row.wifiIcon, !quality);
    if (quality) {
      const signal = this._hass.formatEntityState(wifi);
      setText(row.wifi.lastChild, signal);
      row.wifi.title = row.wifiIcon.title = `Wi-Fi: ${signal}, ${quality}`;
      row.wifiIcon.setAttribute("icon", `mdi:wifi-strength-${WIFI[quality] ?? "outline"}`);
    }
    for (const name of ["cpu", "memory", "disk_used"]) {
      const state = this._state(controller, `sensor.${name}`);
      setHidden(row[name], missing(state));
      if (!missing(state)) setText(row[name].lastChild, this._hass.formatEntityState(state));
    }
    setHidden(row.version, !controller.version);
    setText(row.version.lastChild, controller.version ?? "");
    setHidden(row.page, !/^https?:/.test(controller.url ?? ""));
    if (!row.page.hidden) row.page.href = controller.url;

    // Its own levels, unless all have the same
    const all = this._state(this._main, "number.brightness_all");
    const sound = this._state(this._main, "number.volume_all");
    const several = this._controllers.filter((one) => !missing(this._state(one, "number.brightness"))).length > 1;
    const brightness = several && all?.attributes.link !== "absolute" ? this._state(controller, "number.brightness") : undefined;
    const volume = this._state(controller, "media_player.player")?.attributes.volume_level;
    const own = {
      brightness: missing(brightness) ? undefined : Number(brightness.state),
      volume: sound?.attributes.link === "relative" && Number.isFinite(volume) ? Math.round(volume * 100) : undefined,
    };
    for (const [kind, level] of Object.entries(own)) {
      const { node, input, output } = row.levels[kind];
      setHidden(node, level === undefined || level === null);
      if (node.hidden || this._held === input) continue;
      input.setAttribute("aria-label", `${kind === "volume" ? "Volume" : "Brightness"} of ${controller.name}`);
      input.value = level;
      showLevel(input, output);
    }

    // A button that nobody has pressed yet is "unknown", and works.
    const reset = this._state(controller, "button.reset_fuses");
    const tripped = this._state(controller, "binary_sensor.port_fuses")?.attributes.tripped_ports ?? [];
    setHidden(row.fuses, !tripped.length || !reset || reset.state === "unavailable");
    setText(row.fuses, tripped.length > 1 ? `Reset ${tripped.length} fuses` : "Reset the fuse");

    row.restart = restart;
    setHidden(row.fix, !restart);
    if (!restart) row.asked = false;
    const word = restart === "reboot" ? "Reboot" : "Restart FPP";
    setText(row.fix, row.asked ? `Lights are running. ${word} anyway?` : word);
    this._updatePorts(row);
  }

  /** What has a newer version, without what someone skipped. */
  _newer(controller) {
    return (this._power?.[controller.id]?.updates ?? []).filter(
      ({ entity_id: id, latest }) => this._hass.states[id]?.attributes.skipped_version !== latest,
    );
  }

  _showNewer(row, newer) {
    const { url } = row.controller;
    const key = JSON.stringify([newer, url]);
    if (key === row.newest) return;
    row.newest = key;
    setHidden(row.newer, !newer.length);
    const web = /^https?:/.test(url ?? "") ? url.replace(/\/+$/, "") : "";
    const link = (href, text) => el("a", { href, target: "_blank", rel: "noreferrer" }, text);
    row.newer.replaceChildren(
      ...newer.map(({ key: what, name, installed, latest, fixes, major, url: about, entity_id: id }) => {
        const fpp = what === "software";
        const text = !fpp
          ? `The plugin ${name} has a newer version.`
          : fixes
            ? `There are ${latest.replace(/^F/, "f").replace(/ \(.*/, "")}. This controller has ${installed}.`
            : `FPP ${latest} is out${major ? ", a new major version" : ""}. This controller has ${installed}.`;
        const skip = el(
          "button",
          {
            type: "button",
            title: "Do not show this version any more",
            onclick: async () => {
              skip.disabled = true;
              try {
                await this._hass.callService("update", "skip", {}, { entity_id: id });
              } catch {
                skip.disabled = false; // Home Assistant shows the error itself.
              }
            },
          },
          "Skip",
        );
        return el(
          "li",
          {},
          el(
            "span",
            {},
            text,
            el(
              "small",
              {},
              ...(/^https:/.test(about ?? "") ? [link(about, "What is new")] : []),
              ...(web ? [link(`${web}/${fpp ? "about" : "plugins"}.php`, "Install in FPP")] : []),
            ),
          ),
          ...(id && this._hass.user?.is_admin !== false ? [skip] : []),
        );
      }),
    );
  }

  /** What is wrong with a controller. Someone may know that a warning is harmless. */
  _updateProblems(row, problems) {
    const { warnings = [], ignored = [] } =
      this._state(row.controller, "binary_sensor.warnings")?.attributes ?? {};
    const shown = missing(this._state(row.controller, "media_player.player")) ? [] : ignored;
    const key = JSON.stringify([problems, shown]);
    if (key === row.problems) return;
    row.problems = key;
    const line = (warning, ignore) => {
      const choose = () => {
        button.disabled = true;
        this._hass
          .callWS({
            type: `${PLATFORM}/ignore_warning`,
            entity_id: row.controller.ids["media_player.player"],
            warning,
            ignore,
          })
          .catch(() => (button.disabled = false));
      };
      const button = el(
        "button",
        {
          type: "button",
          title: ignore ? "Do not count this warning as a problem" : "Count this warning as a problem again",
          onclick: choose,
        },
        ignore ? "Ignore" : "Stop ignoring",
      );
      return el("li", { className: ignore ? "" : "ignored" }, el("span", {}, warning), button);
    };
    row.problemList.replaceChildren(
      ...problems.map((text) => (warnings.includes(text) ? line(text, true) : el("li", {}, el("span", {}, text)))),
      ...shown.map((text) => line(text, false)),
    );
  }

  /** What is plugged in where, which only changes when someone sets up FPP. */
  async _loadPorts(row, lights) {
    const { controller } = row;
    const key = JSON.stringify([controller.id, lights]);
    if (key === row.mapKey) return;
    row.mapKey = key;
    let ports;
    try {
      ports = await this._hass.callWS({
        type: `${PLATFORM}/ports`,
        entity_id: controller.ids["media_player.player"],
      });
    } catch {
      ports = []; // The next change tries again.
    }
    if (key !== row.mapKey) return;
    row.map = new Map(ports.map((port) => [`Port ${port.name}`, port]));
    this._updatePorts(row);
  }

  /** The ports of a board that does not measure them. */
  _showMap(row) {
    const ports = [...(row.map?.entries() ?? [])];
    setHidden(row.portList, !ports.length);
    setHidden(row.note, true);
    const key = JSON.stringify(ports);
    if (key === row.portNames) return;
    row.portNames = key;
    row.ports = new Map();
    row.portList.replaceChildren(
      el("li", { className: "map head" }, el("span", {}, "Port"), el("span", {}, "Pixels")),
      ...ports.map(([name, { props, pixels }]) =>
        el(
          "li",
          { className: "map" },
          el("div", {}, name, el("span", {}, props.join(", "))),
          el("div", { className: "amps" }, pixels ? String(pixels) : ""),
        ),
      ),
    );
  }

  /** The brightness or volume of one controller, next to the one for all. */
  _buildLevel(row, kind) {
    const output = el("output");
    const input = el("input", {
      type: "range",
      max: kind === "volume" ? 100 : 200,
      oninput: () => showLevel(input, output),
      onchange: () => {
        this._held = undefined;
        const { ids } = row.controller;
        const value = Number(input.value);
        if (kind === "volume") {
          this._call("media_player", "volume_set", ids["media_player.player"], { volume_level: value / 100 });
        } else this._call("number", "set_value", ids["number.brightness"], { value });
      },
      onpointerdown: () => (this._held = input),
      onpointerup: () => (this._held = undefined),
    });
    const label = `${kind === "volume" ? "Volume" : "Brightness"} of this controller`;
    const node = el("div", { className: "level", hidden: true }, el("span", {}, label), output, input);
    row.levels = { ...row.levels, [kind]: { node, input, output } };
    return node;
  }

  /** The current of each port next to its switch. */
  _updatePorts(row) {
    const { controller } = row;
    const ports = new Map();
    for (const id of controller.ports) {
      const state = this._hass.states[id];
      const name = state?.attributes.port;
      if (!name || state.state === "unavailable") continue;
      if (!ports.has(name)) ports.set(name, {});
      ports.get(name)[id.split(".")[0]] = state;
    }
    const lights = this._state(controller, "select.test_lights")?.attributes.options ?? [];
    if (lights.length && row.item.firstChild.open) this._loadPorts(row, lights);
    if (!controller.ports.length) {
      this._showMap(row);
      return;
    }
    const names = [...ports.keys()].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
    setHidden(row.portList, !names.length);
    const key = JSON.stringify(names);
    if (key !== row.portNames) {
      row.portNames = key;
      row.ports = new Map(names.map((name) => [name, this._buildPort(row, name)]));
      row.portList.replaceChildren(
        el(
          "li",
          { className: "head" },
          el("span", {}, "Port"),
          el("span", {}, "Current"),
          el("span", {}, "Power"),
        ),
        ...[...row.ports.values()].map(({ item }) => item),
      );
    }
    const amps = (state) =>
      Number(state?.state) / (state?.attributes.unit_of_measurement === "mA" ? 1000 : 1) || 0;
    // Bars compare ports with each other. Below 1 A in all, they stay short.
    const most = Math.max(1, ...names.map((name) => amps(ports.get(name).sensor)));
    const tripped =
      this._state(controller, "binary_sensor.port_fuses")?.attributes.tripped_ports ?? [];
    for (const name of names) {
      const { sensor, switch: power } = ports.get(name);
      const port = row.ports.get(name);
      // With one smart receiver, FPP names its lights without the letter.
      const starts = [`${name}: `, `${name.replace(/A$/, "")}: `];
      const found = lights.find((option) => starts.some((start) => option.startsWith(start)));
      const known = row.map?.get(name) ?? row.map?.get(name.replace(/A$/, ""));
      const props = known?.props.join(", ") || (found?.slice(found.indexOf(": ") + 2) ?? "");
      setText(port.props, props);
      port.where.title = props ? `${name}: ${props}` : name;
      const fuse = tripped.includes(name);
      port.item.classList.toggle("tripped", fuse);
      port.item.classList.toggle("asked", Boolean(port.asked));
      const current = missing(sensor) ? "" : this._hass.formatEntityState(sensor);
      setText(port.amps, port.asked ? "Tap again to turn off" : fuse ? "Fuse tripped" : current);
      port.bar.style.setProperty("--fill", `${fuse ? 0 : Math.round((amps(sensor) / most) * 100)}%`);
      port.sensor = sensor?.entity_id;
      port.amps.disabled = !sensor;
      setHidden(port.bar, !sensor);
      setHidden(port.power, !power);
      const on = power?.state === "on";
      port.power.setAttribute("aria-checked", String(on));
      port.power.title = on
        ? `Turn off the power to ${name}, until the lights start again`
        : fuse
          ? `Reset the fuse of ${name} and turn it on`
          : `Turn on the power to ${name}`;
      port.entity = power?.entity_id;
    }
    const switches = names.map((name) => ports.get(name).switch).filter(Boolean);
    const idle = this._state(controller, "sensor.status")?.state === "idle";
    setHidden(row.note, !idle || !switches.length || switches.some(({ state }) => state === "on"));
  }

  _buildPort(row, name) {
    const port = {};
    port.props = el("span");
    port.where = el("div", { className: "where" }, name, port.props);
    port.amps = el("button", {
      className: "amps",
      type: "button",
      title: `Show the current of ${name} over time`,
      onclick: () => port.sensor && openEntity(this, port.sensor),
    });
    port.bar = el("div", { className: "bar" }, el("i"));
    port.power = toggle(`Power of ${name}`, () => {
      const on = port.power.getAttribute("aria-checked") === "true";
      if (on && !port.asked && this._isRunning(row.controller)) {
        // A tap by accident would turn lights off that people are looking at.
        port.asked = true;
        setTimeout(() => {
          port.asked = false;
          this._updatePorts(row);
        }, 6000);
      } else {
        port.asked = false;
        this._call("switch", on ? "turn_off" : "turn_on", port.entity);
      }
      this._updatePorts(row);
    });
    port.item = el("li", {}, port.where, port.amps, port.power, port.bar);
    return port;
  }

  /** Whether lights are running, here or on the player that it follows. */
  _isRunning(controller) {
    return [controller, this._main].some((one) =>
      ["playing", "paused"].includes(this._state(one, "media_player.player")?.state) || this._heard(one)?.plays,
    );
  }

  /** Give power to the ports with a tripped fuse, and to no others. */
  async _resetFuses(row) {
    row.fuses.disabled = true;
    await this._call("button", "press", row.controller.ids["button.reset_fuses"]);
    row.fuses.disabled = false;
  }

  /** Restarting stops the show, so ask again while there is one. */
  _restart(row) {
    const { controller, restart } = row;
    const player = this._state(controller, "media_player.player");
    if (["playing", "paused"].includes(player?.state) && !row.asked) {
      row.asked = true;
      setTimeout(() => {
        row.asked = false;
        this._updateRow(row, row.controller);
      }, 6000);
    } else {
      row.asked = false;
      this._call("button", "press", controller.ids[`button.${restart}`]);
    }
    this._updateRow(row, controller);
  }

  // What runs on a controller and reaches visitors

  _updateServices() {
    const { _refs: refs } = this;
    const states = [];
    const rows = ["remote_falcon", "pulsemesh"].flatMap((kind) =>
      this._controllers
        .filter((controller) => this._state(controller, `binary_sensor.${kind}`))
        .map((controller, _, all) => {
          const key = `${kind} ${controller.id}`;
          let row = this._services.get(key);
          if (!row) this._services.set(key, (row = this._buildService(kind)));
          this._updateService(row, controller, all.length > 1);
          states.push(this._state(controller, `binary_sensor.${kind}`).state);
          return row.item;
        }),
    );
    const kind = "announcement_assistant";
    const speakers = this._controllers.filter((controller) => this._state(controller, `binary_sensor.${kind}`));
    for (const controller of speakers) {
      const key = `${kind} ${controller.id}`;
      let row = this._services.get(key);
      if (!row) this._services.set(key, (row = this._buildSpeaker()));
      states.push(this._updateSpeaker(row, controller, speakers.length > 1));
      rows.push(row.item);
    }
    const connected = this._controllers
      .filter((controller) => this._state(controller, "binary_sensor.tailscale"))
      .sort((one, other) => (other === this._main) - (one === this._main));
    if (connected.length) {
      this._tailscale ??= this._buildTailscale();
      states.push(this._updateTailscale(connected));
      rows.push(this._tailscale.item);
    }
    this._offer("plugins", rows.length);
    const count = (state) => states.filter((value) => value === state).length;
    this._summarize(
      "plugins",
      count("off")
        ? `${count("off")} of ${rows.length} with problems`
        : count("on") === rows.length
          ? rows.length > 1 ? (speakers.length ? "All fine" : "All connected") : speakers.length ? "Ready" : "Connected"
          : "",
    );
    if (rows.some((item, index) => refs.services.children[index] !== item) ||
        refs.services.children.length !== rows.length) {
      refs.services.replaceChildren(...rows);
    }
  }

  /** The picture of a plugin, which comes from the controller it runs on. */
  _pluginIcon(kind) {
    const image = artwork();
    const icon = el("span", { className: "logo" }, el("ha-icon", { icon: PLUGIN_ICONS[kind] }), image);
    image.addEventListener("load", () => icon.classList.add("loaded"));
    const key = `fpp-card/icon/${kind}`;
    try {
      showArtwork(image, localStorage.getItem(key) ?? undefined);
    } catch {
      // Then it is asked for each time.
    }
    const entity = this._controllers
      .map((controller) => this._state(controller, `binary_sensor.${kind}`))
      .find((state) => !missing(state))?.entity_id;
    if (entity) {
      this._hass
        .callWS({ type: `${PLATFORM}/plugin_icon`, entity_id: entity, plugin: kind })
        .then((address) => {
          if (!address?.startsWith("data:image/")) return;
          showArtwork(image, address);
          localStorage.setItem(key, address);
        })
        // The general icon stays.
        .catch(() => undefined);
    }
    return icon;
  }

  /** Announcement Assistant, which plays announcements over the music. */
  _buildSpeaker() {
    const row = { kind: "announcement_assistant" };
    const part = (name, node) => (row[name] = node);
    const fact = (name, label) => part(name, el("div", {}, el("dt", {}, label), el("dd")));
    row.item = el(
      "li",
      {},
      el(
        "details",
        {},
        el(
          "summary",
          {},
          part("lamp", el("span", { className: "lamp" })),
          this._pluginIcon(row.kind),
          el(
            "span",
            { className: "what" },
            part("name", el("b")),
            part("status", el("span")),
            part("page", el("a", { target: "_blank", rel: "noreferrer", onclick: (event) => event.stopPropagation() }, "Open")),
          ),
          part("count", el("span", { className: "health muted" })),
        ),
        el(
          "div",
          { className: "more" },
          part("problemList", el("ul", { className: "problems" })),
          el(
            "dl",
            { className: "facts wide-facts" },
            fact("set", "Announcements"),
            fact("today", "Played today"),
            fact("last", "Last one"),
            fact("music", "Music goes down to"),
          ),
          part("note", el("p", { className: "note" })),
          part("go", el("button", { type: "button", onclick: () => this._reveal("psa") }, "Go to the announcements")),
        ),
      ),
    );
    return row;
  }

  _updateSpeaker(row, controller, several) {
    const state = this._state(controller, "binary_sensor.announcement_assistant");
    const { problems = [], announcements = [], places, music_level: music, played_today: today, last_played: at, last_announcement: last } = state.attributes;
    const there = state.state !== "unavailable";
    const known = there && state.state !== "unknown";
    const away = this._away(controller);
    const [level, text] = !there
      ? away ? ["none", away.word] : ["bad", "Not reachable"]
      : !known
        ? ["warn", "Status not known"]
        : problems.length
          ? ["warn", "Needs attention"]
          : announcements.length ? ["", "Ready"] : ["none", "No announcements yet"];
    row.lamp.className = `lamp ${level}`;
    setText(row.name, several ? `Announcement Assistant on ${controller.name}` : "Announcement Assistant");
    setText(row.status, text);
    setText(row.count, known && announcements.length ? `${announcements.length} announcement${announcements.length > 1 ? "s" : ""}` : "");
    const key = JSON.stringify(problems);
    if (key !== row.problems) {
      row.problems = key;
      row.problemList.replaceChildren(...problems.map((text) => el("li", {}, text)));
    }
    const { url = "" } = controller;
    setHidden(row.page, !/^https?:/.test(url));
    if (!row.page.hidden) row.page.href = new URL("/plugin.php?plugin=fpp-AnnouncementAssistant&page=www/index.php", url).href;
    const show = (part, text) => {
      setHidden(row[part], !text);
      setText(row[part].lastChild, text || "");
    };
    show("set", known && `${announcements.length} of ${places}`);
    show("today", known && announcements.length && String(today ?? 0));
    show("last", at && `${last ? `${last}, ` : ""}${this._time(new Date(at))}`);
    show("music", music && (music[0] === music[1] ? `${music[0]}%` : `${music[0]} to ${music[1]}%`));
    setText(row.note, known && !announcements.length ? "Choose the recordings on its page in FPP. They appear here within a minute." : "");
    setHidden(row.note, !row.note.textContent);
    setHidden(row.go, !announcements.length || !this._blocks.psa.shown);
    return problems.length ? "off" : known ? "on" : "other";
  }

  /** Tailscale can run on every controller, so they share one row. */
  _buildTailscale() {
    const row = { controllers: new Map() };
    const part = (name, node) => (row[name] = node);
    row.item = el(
      "li",
      {},
      el(
        "details",
        {},
        el(
          "summary",
          {},
          part("lamp", el("span", { className: "lamp" })),
          this._pluginIcon("tailscale"),
          el("span", { className: "what" }, el("b", {}, "Tailscale"), part("status", el("span"))),
        ),
        el("div", { className: "more" }, part("list", el("ul", { className: "nodes" }))),
      ),
    );
    return row;
  }

  _updateTailscale(controllers) {
    const row = this._tailscale;
    const items = controllers.map((controller) => {
      const state = this._state(controller, "binary_sensor.tailscale");
      const { problems = [], status, ip, dns_name: name } = state.attributes;
      let node = row.controllers.get(controller.id);
      if (!node) {
        node = { lamp: el("span"), name: el("b"), status: el("span"), address: el("p"), problems: el("p") };
        const link = () => el("a", { target: "_blank", rel: "noreferrer" });
        Object.assign(node, { page: link(), away: link() });
        node.page.textContent = "Open";
        node.address.append(node.away, (node.ip = el("span")));
        node.item = el(
          "li",
          {},
          node.lamp,
          el("div", { className: "what" }, node.name, node.status, node.page),
          node.problems,
          node.address,
        );
        row.controllers.set(controller.id, node);
      }
      const text = problems.length
        ? "Needs attention"
        : { on: "Connected", off: status === "starting" ? "Connecting" : "Turned off", unknown: "Status not known" }[
            state.state
          ] ?? this._away(controller)?.word ?? "Not reachable";
      node.level = problems.length || state.state === "unknown" ? "warn"
        : { on: "", off: "none" }[state.state] ?? (this._away(controller) ? "none" : "bad");
      node.lamp.className = `lamp ${node.level}`;
      node.text = text;
      node.problem = problems.length > 0;
      setText(node.name, controller.name);
      setText(node.status, text);
      setText(node.problems, problems.join("\n"));
      setHidden(node.problems, !problems.length);
      const { url = "" } = controller;
      setHidden(node.page, !/^https?:/.test(url));
      if (!node.page.hidden) node.page.href = new URL("/plugin.php?plugin=fpp-tailscale&page=tailscale.php", url).href;
      // This name also works away from home, on a device with Tailscale.
      const reachable = state.state === "on" && /^[\w.-]+$/.test(name ?? "");
      setHidden(node.address, !reachable && !ip);
      setHidden(node.away, !reachable);
      if (reachable) node.away.href = `http://${name}/`;
      setText(node.away, reachable ? name : "");
      setText(node.ip, ip ?? "");
      return node;
    });
    if (items.some(({ item }, index) => row.list.children[index] !== item) ||
        row.list.children.length !== items.length) {
      row.list.replaceChildren(...items.map(({ item }) => item));
    }
    const level = ["bad", "warn", "none", ""].find((name) => items.some((node) => node.level === name));
    row.lamp.className = `lamp ${level}`;
    const on = items.filter(({ text }) => text === "Connected").length;
    setText(
      row.status,
      items.length === 1
        ? items[0].text
        : on === items.length
          ? `All ${on} connected`
          : `${on} of ${items.length} connected`,
    );
    return items.some(({ problem }) => problem) ? "off" : on === items.length ? "on" : "other";
  }

  _buildService(kind) {
    const row = { kind };
    const falcon = kind === "remote_falcon";
    const part = (name, node) => (row[name] = node);
    const fact = (name, label) => part(name, el("div", {}, el("dt", {}, label), el("dd")));
    const command = (label, name) => el("button", { onclick: () => this._remoteFalcon(row, name) }, label);
    row.item = el(
      "li",
      {},
      el(
        "details",
        { ontoggle: ({ target }) => falcon && target.open && this._askMessages(row) },
        part(
          "summary",
          el(
            "summary",
            {},
            part("lamp", el("span", { className: "lamp" })),
            this._pluginIcon(kind),
            el(
              "span",
              { className: "what" },
              part("name", el("b")),
              part("status", el("span")),
              part(
                "page",
                el(
                  "a",
                  { target: "_blank", rel: "noreferrer", onclick: (event) => event.stopPropagation() },
                  "Open",
                ),
              ),
            ),
            part("count", el("span", { className: "health muted" })),
          ),
        ),
        el(
          "div",
          { className: "more" },
          part("problemList", el("ul", { className: "problems" })),
          el(
            "dl",
            { className: falcon ? "facts wide-facts" : "facts" },
            ...(falcon
              ? [fact("today", "Played today"), fact("offer", "Songs on offer"), fact("playlist", "Playlist")]
              : [fact("files", "Songs ready")]),
            fact("version", "Version"),
          ),
          ...(falcon
            ? [
                part(
                  "control",
                  el(
                    "ul",
                    { className: "switches" },
                    el(
                      "li",
                      {},
                      "Visitors can choose songs",
                      part("allow", toggle("Visitors can choose songs", () => {
                        const on = row.allow.getAttribute("aria-checked") === "true";
                        this._call(
                          "switch",
                          on ? "turn_off" : "turn_on",
                          row.controller.ids["switch.viewer_control"],
                        );
                      })),
                    ),
                  ),
                ),
                part(
                  "wait",
                  el(
                    "div",
                    { className: "wait" },
                    part("waitText", el("p")),
                    part("waitList", el("ul", { className: "list" })),
                  ),
                ),
                part("rest", el("p", { className: "note" })),
                ...["Today", "Season"].map((name) =>
                  part(
                    `top${name}`,
                    el(
                      "div",
                      { className: "wait" },
                      el("p", {}, `Most requested ${name === "Today" ? "today" : "this season"}`),
                      el("ul", { className: "list" }),
                    ),
                  ),
                ),
                part(
                  "hint",
                  el(
                    "p",
                    { className: "note" },
                    "To see requests as visitors make them, add your Remote Falcon API token.",
                  ),
                ),
                el(
                  "div",
                  { className: "choices" },
                  part("start", command("Allow requests", "Turn Viewer Control On")),
                  part("stop", command("Stop requests", "Turn Viewer Control Off")),
                  part("clear", command("Clear requests", "Purge Queue/Reset Votes")),
                  command("Restart listener", "Restart Listener"),
                  part("try", el("button", { type: "button", onclick: () => this._tryFalcon(row) }, "Test connection")),
                ),
                part("said", el("p", { className: "note", role: "status" })),
                this._buildVisitorPage(row),
                this._buildMessages(row),
                this._buildAccount(row),
              ]
            : [
                part("waiting", el("p", { className: "note" })),
                el(
                  "p",
                  { className: "note" },
                  el("a", { href: PULSEMESH_STATS, target: "_blank", rel: "noreferrer" }, "See who is listening"),
                  " on pulsemesh.io",
                ),
              ]),
        ),
      ),
    );
    return row;
  }

  _updateService(row, controller, several) {
    Object.assign(row, { controller, several });
    const falcon = row.kind === "remote_falcon";
    const state = this._state(controller, `binary_sensor.${row.kind}`);
    const { problems = [], mode, playlist, files, songs: total, songs_not_ready: later = [], version } = state.attributes;
    const allow = falcon ? this._state(controller, "switch.viewer_control") : undefined;
    const status = {
      on: ["", "Connected"],
      off: ["warn", "Needs attention"],
      unknown: ["warn", falcon ? "The plugin does not report its status" : "Status not known"],
    }[state.state] ?? (this._away(controller) ? ["none", this._away(controller).word] : ["bad", "Not reachable"]);
    row.lamp.className = `lamp ${status[0]}`;
    const name = falcon ? "Remote Falcon" : "PulseMesh";
    setText(row.name, several ? `${name} on ${controller.name}` : name);
    const modes = { jukebox: "jukebox", voting: "voting" };
    const doing =
      state.state !== "on" ? "" : allow?.state === "off" ? "requests are off" : modes[mode?.toLowerCase()];
    setText(row.status, [status[1], doing].filter(Boolean).join(", "));
    const key = JSON.stringify(problems);
    if (key !== row.problems) {
      row.problems = key;
      row.problemList.replaceChildren(...problems.map((text) => el("li", {}, text)));
    }
    const { url = "" } = controller;
    setHidden(row.page, !/^https?:/.test(url));
    if (!row.page.hidden) {
      const page = falcon ? "remote-falcon&page=remote_falcon_ui.html" : "fpp-PulseMesh&page=content.php";
      row.page.href = new URL(`/plugin.php?plugin=${page}`, url).href;
    }
    const show = (part, text) => {
      setHidden(row[part], !text);
      setText(row[part].lastChild, text ?? "");
    };
    show("version", version);
    if (!falcon) {
      // Version 1 of the connector only tells about all songs together.
      show("files", total ? `${Math.max(0, total - later.length)} of ${total}` : files && files[0].toUpperCase() + files.slice(1));
      setHidden(row.waiting, !later.length);
      setText(
        row.waiting,
        later.length > 3
          ? `Phones cannot play ${later.length} songs yet.`
          : `Phones cannot play these yet: ${later.join(", ")}`,
      );
      return;
    }

    const today = this._state(controller, "sensor.requests_today");
    show("today", missing(today) ? "" : today.state);
    show("playlist", playlist);
    const known = !missing(allow);
    setHidden(row.control, !known);
    if (known) row.allow.setAttribute("aria-checked", String(allow.state === "on"));
    setHidden(row.start, known);
    setHidden(row.stop, known);
    setHidden(row.hint, Boolean(allow));
    setHidden(row.account.box, this._hass.user?.is_admin === false);
    setHidden(row.messages.box, this._hass.user?.is_admin === false);
    setHidden(row.try, this._hass.user?.is_admin === false);
    this._showMessages(row);
    setText(row.account.known, allow ? "Saved" : "None");
    setHidden(row.account.remove, !allow);
    const { state: number, attributes } = this._state(controller, "sensor.requests") ?? {};
    const {
      songs = [],
      votes = [],
      limit,
      full,
      songs_offered: offered,
      songs_resting: resting = [],
    } = attributes ?? {};
    const voting = !songs.length && votes.length > 0;
    const waiting = known && songs.length > 0;
    const most = limit > 0 && !voting ? ` of ${limit}` : "";
    setText(row.count, !known ? "" : full && !voting ? "Queue full" : waiting ? `${number}${most} waiting` : "");
    show("offer", known && offered ? `${offered - resting.length} of ${offered}` : "");
    setHidden(row.rest, !known || !resting.length);
    setText(
      row.rest,
      resting.length > 3
        ? `${resting.length} songs just played, and take a break.`
        : `Just played, and on a break: ${resting.join(", ")}`,
    );
    const { today: tops = [], season = [] } = this._state(controller, "sensor.most_requested")?.attributes ?? {};
    this._fillSongs(row.topToday, tops.slice(0, 3), "count");
    // On the first day, both are the same.
    const same = JSON.stringify(tops) === JSON.stringify(season);
    this._fillSongs(row.topSeason, season.slice(0, 5), "count", season.length > 0 && !same);
    setHidden(row.wait, !known);
    setText(
      row.waitText,
      waiting ? (full ? `Waiting to play. Visitors cannot add more than ${limit}` : "Waiting to play")
        : voting ? "Votes"
        : "No requests are waiting.",
    );
    this._fillSongs(row.wait, voting ? votes : songs, voting ? "votes" : undefined, known);
    setText(row.clear, row.asked ? "Clear all of them?" : "Clear requests");
  }

  /** The row of the player, or else the first one */
  _falconRow() {
    return this._services.get(`remote_falcon ${this._main?.id}`) ?? [...this._services.values()].find(({ kind }) => kind === "remote_falcon");
  }

  /** Lead from the preshow check to the messages about Remote Falcon. */
  _revealMessages() {
    const row = this._falconRow();
    if (!row) return;
    this._reveal("plugins", row.item);
    if (row.messages.form.hidden) this._toggleMessages(row);
    row.messages.button.scrollIntoView({ block: "nearest" });
    row.messages.button.focus({ preventScroll: true });
  }

  /** Who hears what about Remote Falcon, in the same way as for the preshow check */
  _buildMessages(row) {
    const messages = (row.messages = {});
    const part = (name, node) => (messages[name] = node);
    // The boxes are known by their name.
    this._messageForms = (this._messageForms ?? 0) + 1;
    for (const name of ["notify", "alerts"]) {
      const id = `falcon_${name}_${this._messageForms}`;
      messages[`${name}Id`] = id;
      this._refs[id] = el("fieldset", { className: "tick" });
    }
    const pause = part(
      "pause",
      el("input", {
        type: "number",
        inputMode: "numeric",
        min: 0,
        max: 240,
        step: 1,
        "aria-label": "Minutes between messages about songs",
        oninput: () => this._editMessages(row, { pause: pause.value }),
      }),
    );
    return part(
      "box",
      el(
        "div",
        { className: "linked" },
        part(
          "button",
          el(
            "button",
            { type: "button", className: "expand", "aria-expanded": "false", onclick: () => this._toggleMessages(row) },
            el("span", {}, "Messages"),
            part("known", el("span")),
          ),
        ),
        part(
          "form",
          el(
            "form",
            {
              className: "fields",
              hidden: true,
              noValidate: true,
              onsubmit: (event) => {
                event.preventDefault();
                this._saveMessages(row);
              },
            },
            this._refs[messages.notifyId],
            this._refs[messages.alertsId],
            part("early", el("p", { className: "muted" }, "Without an API token, a request is only known when the song is about to play. So with both, you get one message for each song.")),
            part(
              "pauseBox",
              el(
                "div",
                { className: "lead" },
                el("span", {}, "Least time between messages about songs"),
                el("span", { className: "unit" }, pause, el("span", {}, "min")),
              ),
            ),
            part("test", el("button", { type: "button", onclick: () => this._testMessages(row) }, "Send a test message")),
            part(
              "buttons",
              el(
                "div",
                { className: "row", hidden: true },
                part("save", el("button", { type: "submit", className: "grow main" }, "Save")),
                el("button", { type: "button", className: "grow", onclick: () => this._editMessages(row, undefined) }, "Undo changes"),
              ),
            ),
          ),
        ),
        part("error", el("p", { className: "failed", role: "alert", hidden: true })),
      ),
    );
  }

  _toggleMessages(row) {
    const { form, button } = row.messages;
    const open = form.hidden;
    button.setAttribute("aria-expanded", String(open));
    setHidden(form, !open);
    row.messages.draft = undefined;
    if (open) this._askMessages(row);
    else this._showMessages(row);
  }

  /** Get who hears what, or change or try it. */
  async _askMessages(row, more = {}) {
    const { messages, controller } = row;
    if (this._hass.user?.is_admin === false || messages.asking) return false;
    messages.asking = true;
    setHidden(messages.error, true);
    this._showMessages(row);
    let done = false;
    try {
      messages.options = await this._hass.callWS({ type: `${PLATFORM}/remote_falcon/alerts`, device_id: controller.id, ...more });
      if (more.options) messages.draft = undefined;
      done = true;
    } catch (error) {
      setText(
        messages.error,
        error.code === "unknown_command"
          ? "Restart Home Assistant to use this."
          : error.code === "invalid_format"
            ? "Enter at most 240 minutes."
            : `Could not do this: ${error.message}`,
      );
      setHidden(messages.error, messages.form.hidden);
    }
    messages.asking = false;
    this._showMessages(row);
    return done;
  }

  /** The form as it is now: what is saved, with what someone changed */
  _messagesAsForm({ messages: { options, draft } }) {
    const { notify, request_pause: pause, account: _, ...alerts } = options;
    return { notify, pause, alerts: Object.keys(alerts).filter((name) => alerts[name]), ...draft };
  }

  _editMessages(row, change) {
    row.messages.draft = change && { ...row.messages.draft, ...change };
    setHidden(row.messages.error, true);
    this._showMessages(row);
  }

  _showMessages(row) {
    const { messages } = row;
    const { options, draft } = messages;
    if (!options) return;
    const count = options.notify.length;
    const any = ["alert_requests", "alert_request_plays", "alert_remote_falcon"].some((name) => options[name]);
    setText(messages.known, !count || !any ? "None" : count > 1 ? `To ${count}` : this._hass.states[options.notify[0]]?.attributes.friendly_name ?? "To one");
    if (messages.form.hidden) return;
    const form = this._messagesAsForm(row);
    const edit = (name) => (change) => this._editMessages(row, { [name]: Object.values(change)[0] });
    const phones = this._phones().map(({ entity_id: id }) => id);
    this._showTicks(
      messages.notifyId,
      "Send messages to",
      [...new Set([...phones, ...form.notify])].map((id) => [id, this._hass.states[id]?.attributes.friendly_name ?? id]),
      form.notify,
      "Install the Home Assistant app on your phone and sign in, and it shows up here.",
      edit("notify"),
    );
    this._showTicks(
      messages.alertsId,
      "When",
      [
        ["alert_requests", "Viewer requests a song"],
        ["alert_request_plays", "Requested song is played"],
        ["alert_remote_falcon", "Problems", "During a show, such as a lost connection, and when it is solved"],
      ],
      form.alerts,
      "",
      edit("alerts"),
    );
    const anyone = form.notify.length > 0;
    const songs = ["alert_requests", "alert_request_plays"].filter((name) => form.alerts.includes(name)).length;
    setHidden(this._refs[messages.alertsId], !anyone);
    setHidden(messages.early, !anyone || options.account || !form.alerts.includes("alert_requests"));
    setHidden(messages.pauseBox, !anyone || !songs);
    const pause = String(form.pause);
    if (messages.pause.value !== pause && this.shadowRoot.activeElement !== messages.pause) messages.pause.value = pause;
    setHidden(messages.buttons, !draft);
    setHidden(messages.test, Boolean(draft) || !anyone);
    messages.save.disabled = Boolean(messages.asking) || pause === "" || !(form.pause >= 0);
  }

  _saveMessages(row) {
    const { draft, save } = row.messages;
    if (!draft || save.disabled) return;
    const { notify, pause, alerts } = this._messagesAsForm(row);
    const kinds = ["alert_requests", "alert_request_plays", "alert_remote_falcon"];
    this._askMessages(row, {
      options: { notify, ...Object.fromEntries(kinds.map((name) => [name, alerts.includes(name)])), request_pause: Math.round(pause) },
    });
  }

  async _testMessages(row) {
    const { test } = row.messages;
    test.disabled = true;
    if (await this._askMessages(row, { test: true })) setText(test, "Sent");
    setTimeout(() => {
      test.disabled = false;
      setText(test, "Send a test message");
    }, 3000);
  }

  /** What visitors see, and PSAs by Remote Falcon. It does not tell how either is set now. */
  _buildVisitorPage(row) {
    const page = (row.visitorPage = {});
    const part = (name, node) => (page[name] = node);
    const command = (label, name, about) =>
      el("button", { type: "button", title: about, onclick: () => this._remoteFalcon(row, name) }, label);
    return part(
      "box",
      el(
        "div",
        { className: "linked" },
        part(
          "button",
          el(
            "button",
            { type: "button", className: "expand", "aria-expanded": "false", onclick: () => this._toggleVisitorPage(row) },
            el("span", {}, "Viewer page and PSAs"),
          ),
        ),
        part(
          "form",
          el(
            "div",
            { className: "fields", hidden: true },
            part(
              "pages",
              el(
                "label",
                { className: "field" },
                "Viewer page",
                el("span", { className: "pick" }, part("choice", el("select", { onchange: () => this._showVisitorPage(row) }))),
                el("small", {}, "Remote Falcon does not tell which page visitors see now."),
              ),
            ),
            part("show", el("button", { type: "button", onclick: () => this._chooseVisitorPage(row) }, "Show this page to visitors")),
            part("none", el("p", { className: "muted", role: "status" })),
            el(
              "div",
              { className: "field" },
              "Managed PSAs",
              el("small", {}, "Remote Falcon plays your PSAs after so many songs, also when nobody asks for a song. It does not tell whether this is on."),
              el(
                "div",
                { className: "row" },
                command("Turn on", "Turn Managed PSA On", "Let Remote Falcon play PSAs by itself"),
                command("Turn off", "Turn Managed PSA Off", "Do not let Remote Falcon play PSAs by itself"),
              ),
            ),
          ),
        ),
      ),
    );
  }

  _toggleVisitorPage(row) {
    const { form, button } = row.visitorPage;
    setHidden(form, !form.hidden);
    button.setAttribute("aria-expanded", String(!form.hidden));
    if (!form.hidden) this._askVisitorPages(row);
  }

  /** The names of the pages, from the plugin. That asks Remote Falcon each time. */
  async _askVisitorPages(row) {
    const { visitorPage: page, controller } = row;
    if (page.asking) return;
    page.asking = true;
    page.failed = undefined;
    this._showVisitorPage(row);
    try {
      const [field] = await this._hass.callWS({
        type: `${PLATFORM}/command_fields`,
        entity_id: controller.ids["media_player.player"],
        command: PAGE_COMMAND,
      });
      const names = (field?.options ?? []).map(([value]) => value);
      page.choice.replaceChildren(el("option", { value: "" }, "Choose a page"), ...names.map((name) => el("option", { value: name }, name)));
      page.names = names;
    } catch (error) {
      page.names = undefined;
      page.failed = error.code === "not_found" ? "This version of the plugin cannot change the page. Update it in FPP." : error.message;
    }
    page.asking = false;
    this._showVisitorPage(row);
  }

  _showVisitorPage(row) {
    const { visitorPage: page } = row;
    const any = !page.asking && page.names?.length > 0;
    setHidden(page.pages, !any);
    setHidden(page.show, !any);
    page.show.disabled = !page.choice.value;
    setHidden(page.none, any);
    setText(page.none, page.asking ? "Asking for your viewer pages" : (page.failed ?? "Remote Falcon did not tell about any viewer pages."));
  }

  async _chooseVisitorPage(row) {
    const { visitorPage: page, controller } = row;
    const name = page.choice.value;
    page.show.disabled = true;
    setText(row.said, "");
    try {
      await this._hass.callService(
        PLATFORM,
        "run_command",
        { command: PAGE_COMMAND, arguments: [name] },
        { entity_id: controller.ids["media_player.player"] },
      );
      this._sayFalcon(row, `FPP told Remote Falcon to show “${name}”.`);
    } catch {
      // Home Assistant shows the error itself.
    }
    this._showVisitorPage(row);
  }

  /** Try both ways to Remote Falcon: that of FPP, and that with the API token. */
  async _tryFalcon(row) {
    row.try.disabled = true;
    setText(row.said, "Asking Remote Falcon");
    let text;
    try {
      const { fpp, token } = await this._hass.callWS({ type: `${PLATFORM}/remote_falcon/test`, device_id: row.controller.id });
      text = fpp.ok
        ? `FPP reaches Remote Falcon${fpp.took ? `, in ${fpp.took} ms` : ""}.`
        : (FALCON_ERRORS[fpp.error] ?? "Remote Falcon answers, but is not well at the moment.");
      if (token) text += token.ok ? " Your API token works." : ` With your API token: ${token.error}.`;
    } catch (error) {
      text = error.code === "unknown_command" ? "Restart Home Assistant to use this." : `Could not do this: ${error.message}`;
    }
    row.try.disabled = false;
    this._sayFalcon(row, text, 20);
  }

  /** Say something below the buttons, for some seconds. */
  _sayFalcon(row, text, seconds = 6) {
    setText(row.said, text);
    clearTimeout(row.quiet);
    row.quiet = setTimeout(() => setText(row.said, ""), seconds * 1000);
  }

  /** The API token of Remote Falcon. What is saved is never shown again. */
  _buildAccount(row) {
    const account = (row.account = {});
    const part = (name, node) => (account[name] = node);
    const field = (name, label, type) =>
      el(
        "label",
        { className: "field" },
        label,
        part(name, el("input", { type, autocomplete: "off", autocapitalize: "off", spellcheck: false, required: true })),
      );
    return part(
      "box",
      el(
        "div",
        { className: "linked" },
        part(
          "button",
          el(
            "button",
            { type: "button", className: "expand", "aria-expanded": "false", onclick: () => this._toggleAccount(row) },
            el("span", {}, "API token"),
            part("known", el("span")),
          ),
        ),
        part(
          "form",
          el(
            "form",
            {
              className: "fields",
              hidden: true,
              noValidate: true,
              onsubmit: (event) => {
                event.preventDefault();
                const [token, secret] = [account.token.value.trim(), account.secret.value.trim()];
                if (token && secret) this._saveAccount(row, token, secret);
                else {
                  setText(account.error, ACCOUNT_ERRORS.remote_falcon_both);
                  setHidden(account.error, false);
                }
              },
            },
            field("token", "API access token", "password"),
            field("secret", "API secret key", "password"),
            el(
              "p",
              { className: "muted" },
              "In the ",
              el("a", { href: "https://remotefalcon.com/control-panel", target: "_blank", rel: "noreferrer" }, "Remote Falcon control panel"),
              ", open Account Settings, then Account, and request API access. The secret key is only shown right after you select " +
                "Refresh Secret there, and other things that use the old one stop working.",
            ),
            el(
              "div",
              { className: "row" },
              part("save", el("button", { className: "grow main" }, "Save")),
              part("remove", el("button", { type: "button", className: "grow", onclick: () => this._saveAccount(row, "", "") }, "Remove")),
            ),
          ),
        ),
        part("error", el("p", { className: "failed", role: "alert", hidden: true })),
      ),
    );
  }

  _toggleAccount(row, open = row.account.form.hidden) {
    const { form, button, token, secret, error } = row.account;
    button.setAttribute("aria-expanded", String(open));
    setHidden(form, !open);
    setHidden(error, true);
    token.value = secret.value = "";
    if (open) token.focus();
  }

  async _saveAccount(row, token, secret) {
    const { save, remove, error } = row.account;
    save.disabled = remove.disabled = true;
    try {
      await this._hass.callWS({ type: `${PLATFORM}/remote_falcon`, device_id: row.controller.id, token, secret });
      this._toggleAccount(row, false);
    } catch (problem) {
      setText(error, ACCOUNT_ERRORS[problem.code] ?? `Could not do this: ${problem.message}`);
      setHidden(error, false);
    }
    save.disabled = remove.disabled = false;
  }

  /** List songs with their artwork, and perhaps a number. */
  _fillSongs(box, songs, number, shown = songs.length > 0) {
    setHidden(box, !shown);
    const key = JSON.stringify(songs);
    if (box.dataset.songs === key) return;
    box.dataset.songs = key;
    const pictures = songs.some(({ image }) => image);
    box.lastChild.replaceChildren(
      ...songs.map((song) => {
        const art = artwork();
        showArtwork(art, song.image ?? undefined);
        return el(
          "li",
          {},
          ...(pictures ? [el("span", { className: "cover" }, el("ha-icon", { icon: "mdi:music-note" }), art)] : []),
          el("div", {}, song.title, ...(song.artist ? [el("small", {}, song.artist)] : [])),
          el("span", {}, number ? String(song[number]) : ""),
        );
      }),
    );
  }

  /** Run one of the plugin's commands. Clearing takes something from visitors, so ask again. */
  async _remoteFalcon(row, name) {
    const again = () => this._updateService(row, row.controller, row.several);
    if (name.startsWith("Purge") && !row.asked) {
      row.asked = true;
      setTimeout(() => {
        row.asked = false;
        again();
      }, 6000);
      again();
      return;
    }
    row.asked = false;
    again();
    setText(row.said, "");
    try {
      await this._hass.callService(
        PLATFORM,
        "run_command",
        { command: `Remote Falcon - ${name}` },
        { entity_id: row.controller.ids["media_player.player"] },
      );
      this._sayFalcon(row, "FPP passed it on to Remote Falcon.");
    } catch {
      // Home Assistant shows the error itself.
    }
  }

  /** The numbers that show trouble first: the hottest and the lowest voltage. */
  _health(controller) {
    const states = controller.sensors.map((id) => this._hass.states[id]).filter((s) => !missing(s));
    const extreme = (kind, better) =>
      states
        .filter((s) => s.attributes.device_class === kind && Number.isFinite(Number(s.state)))
        .reduce((a, b) => (a && better(Number(a.state), Number(b.state)) ? a : b), undefined);
    const current = this._state(controller, "sensor.total_current");
    return [
      extreme("temperature", (a, b) => a >= b),
      extreme("voltage", (a, b) => a <= b),
      missing(current) || Number(current.state) === 0 ? undefined : current,
    ]
      .filter(Boolean)
      .map((state) => this._hass.formatEntityState(state))
      .join(", ");
  }

  _problems(controller) {
    const player = this._state(controller, "media_player.player");
    if (missing(player)) {
      const away = this._away(controller);
      const heard = away ? undefined : this._heard(controller);
      if (heard) {
        const { running, plays, warnings } = heard;
        const what = plays ? "but it still plays" : running ? "but it is on" : "and FPP is not running";
        const good = plays && !warnings.some((text) => STALLED.test(text));
        return { level: good ? "warn" : "bad", problems: [`Out of reach, ${what}`, ...warnings] };
      }
      if (!away) return { level: "bad", problems: ["Not reachable"] };
      // With the lights of the others on, someone would like to know.
      const alone = away.word === "Off" && this._isRunning(controller);
      return alone ? { level: "bad", problems: [`No power: ${away.text.slice(0, -1)}`] } : { level: "none", problems: [] };
    }
    if (player.state === "off") return { level: "bad", problems: ["FPP is not running"] };
    const problems = [];
    let level = "";
    const fuses = this._state(controller, "binary_sensor.port_fuses");
    if (fuses?.state === "on") {
      level = "bad";
      problems.push(`Fuse tripped: ${fuses.attributes.tripped_ports?.join(", ")}`);
    }
    const step = this._state(controller, "binary_sensor.out_of_step");
    if (step?.state === "on") {
      const { expected, actual } = step.attributes;
      level = "bad";
      problems.push(
        actual ? `Playing ${actual} instead of ${expected}` : `Not playing along with ${expected}`,
      );
    }
    if (this._is(controller, "binary_sensor.power")) problems.push("Power supply is too weak");
    const dark = this._isRunning(controller) ? this._darkReceivers(this._power?.[controller.id]?.receivers) : [];
    if (dark.length) level = "bad";
    problems.push(...dark);
    const wifi = this._state(controller, "sensor.wifi_signal");
    if (!missing(wifi) && wifi.attributes.quality === "weak") {
      problems.push(`Wi-Fi is weak (${this._hass.formatEntityState(wifi)})`);
    }
    const warnings = this._state(controller, "binary_sensor.warnings");
    if (warnings?.state === "on") problems.push(...(warnings.attributes.warnings ?? []));
    if (problems.some((text) => STALLED.test(text))) level = "bad";
    let restart;
    const needed = this._state(controller, "binary_sensor.restart_needed");
    if (needed?.state === "on") {
      restart = needed.attributes.reboot ? "reboot" : "restart_fppd";
      problems.push(
        needed.attributes.reboot
          ? "Reboot to apply changed settings"
          : "Restart FPP to apply changed settings",
      );
      // A button that nobody has pressed yet is "unknown", and works.
      const button = this._state(controller, `button.${restart}`);
      if (!button || button.state === "unavailable") restart = undefined;
    }
    return { level: level || (problems.length ? "warn" : ""), problems, restart };
  }

  _updateTest() {
    const { _refs: refs, _hass: hass } = this;
    const testable = this._controllers.filter(({ ids }) => !missing(hass.states[ids["switch.test"]]));
    if (!this._offer("test", testable.length)) return;
    this._tested =
      testable.find(({ id }) => id === this._testId) ??
      testable.find((controller) => this._is(controller, "switch.test")) ??
      testable.find((controller) => controller === this._main) ??
      testable[0];
    refs.testControllerBox.hidden = testable.length < 2;
    setOptions(refs.testController, testable.map(({ id, name }) => [id, name]), this._tested.id);

    const lights = this._state(this._tested, "select.test_lights");
    const options = lights?.attributes.options ?? [];
    setOptions(refs.testLights, options.map((name) => [name, name]), lights?.state ?? "");
    refs.testPrevious.disabled = refs.testNext.disabled = options.length < 2;
    const pattern = this._state(this._tested, "select.test_pattern");
    setOptions(
      refs.testPattern,
      (pattern?.attributes.options ?? []).map((name) => [name, hass.formatEntityState(pattern, name)]),
      pattern?.state ?? "",
    );
    const brightness = this._state(this._tested, "number.test_brightness");
    refs.testBrightnessRow.hidden = missing(brightness);
    this._setLevel("testBrightness", Number(brightness?.state));
    const on = this._is(this._tested, "switch.test");
    setText(refs.testToggle, on ? "Stop test" : "Start test");
    refs.testToggle.classList.toggle("main", on);
    // Someone has to find the way to turn it off.
    if (on && !this._wasTesting) this._open("test", true, false);
    this._summarize("test", on ? "Testing now" : "");
    this._wasTesting = on;
  }

  // Running commands

  _updateRun() {
    const { _refs: refs, _hass: hass } = this;
    const usable = this._controllers.filter(({ ids }) => {
      const player = hass.states[ids["media_player.player"]];
      return !missing(player) && player.state !== "off";
    });
    if (!this._offer("commands", usable.length)) return;
    const target =
      usable.find(({ id }) => id === this._runId) ??
      usable.find((controller) => controller === this._main) ??
      usable[0];
    setHidden(refs.runControllerBox, usable.length < 2);
    setOptions(refs.runController, usable.map(({ id, name }) => [id, name]), target.id);
    if (target.id === this._runTarget?.id) return;
    this._runTarget = target;
    this._commands = undefined;
    if (this._opened.commands) this._loadCommands();
  }

  _ask(type, data = {}) {
    return this._hass.callWS({
      type: `${PLATFORM}/${type}`,
      entity_id: this._runTarget.ids["media_player.player"],
      ...data,
    });
  }

  _showResult(text, failed = false) {
    setText(this._refs.result, text);
    this._refs.result.classList.toggle("failed", failed);
  }

  /** Each controller has its own commands, also those of its plugins. */
  async _loadCommands() {
    const { _refs: refs, _runTarget: target } = this;
    if (!target || this._commands) return;
    try {
      const commands = await this._ask("commands");
      if (target !== this._runTarget) return;
      this._commands = commands;
    } catch (error) {
      if (target === this._runTarget) this._showResult(error.message, true);
      return;
    }
    const names = this._commands.map(({ name }) => name);
    const chosen = names.includes(refs.command.value) ? refs.command.value : "";
    setOptions(
      refs.command,
      [["", "Choose a command"], ...names.map((name) => [name, name])],
      chosen,
    );
    this._chooseCommand(chosen);
  }

  _chooseCommand(command) {
    const { _refs: refs } = this;
    this._clearFields("extraFields");
    this._clearFields("fields");
    const info = this._commands?.find(({ name }) => name === command)?.description ?? "";
    setText(refs.commandInfo, info);
    setHidden(refs.commandInfo, !info);
    if (command) this._loadFields("fields", { command });
  }

  /** Some choices, such as an effect, bring fields of their own. */
  _chooseExtra(command, choice) {
    this._clearFields("extraFields");
    if (choice) this._loadFields("extraFields", { command, choice });
  }

  _clearFields(place) {
    this._forms[place] = undefined;
    this._refs[place].replaceChildren();
    this._showResult("");
    this._checkFields();
  }

  async _loadFields(place, request) {
    // Something else may be chosen before the answer is there.
    const form = (this._forms[place] = {});
    try {
      const fields = await this._ask("command_fields", request);
      if (this._forms[place] !== form) return;
      form.fields = fields.map((field) => this._buildField(field, request.command));
      this._refs[place].replaceChildren(...form.fields.map(({ node }) => node));
      this._checkFields();
    } catch (error) {
      if (this._forms[place] === form) this._showResult(error.message, true);
    }
  }

  /** A field, with a way to read it. No value means that it is still needed. */
  _buildField(field, command) {
    const { label, type, options = [], blank } = field;
    const initial = field.default === undefined ? "" : String(field.default);
    const changed = () => this._checkFields();
    const help = field.help ? [el("small", {}, field.help)] : [];
    const built = { field };
    const wrap = (tag, control, inline = false) =>
      el(tag, { className: inline ? "field inline" : "field" }, el("span", {}, label), control, ...help);

    if (type === "bool") {
      const control = toggle(label, () => {
        const on = control.getAttribute("aria-checked") !== "true";
        control.setAttribute("aria-checked", String(on));
        changed();
      });
      control.setAttribute("aria-checked", String(["true", "1"].includes(initial)));
      built.read = () => control.getAttribute("aria-checked");
      built.node = wrap("div", control, true);
    } else if (type === "multiple") {
      const boxes = options.map(([value, text]) => {
        const box = el("input", { type: "checkbox", value, checked: value === initial, onchange: changed });
        return [box, el("label", {}, box, text)];
      });
      const list = el(
        "div",
        { className: "many", role: "group", "aria-label": label },
        ...(boxes.length ? boxes.map(([, node]) => node) : ["This controller has none"]),
      );
      built.read = () => {
        const values = boxes.filter(([box]) => box.checked).map(([box]) => box.value);
        return values.length || blank ? values.join(",") : undefined;
      };
      built.node = wrap("div", list);
    } else if (type === "select" || type === "choice") {
      const known = options.some(([value]) => value === initial);
      const none = options.length ? "Choose" : "This controller has none";
      const select = el("select", {
        "aria-label": label,
        onchange: () => (type === "choice" ? this._chooseExtra(command, select.value) : changed()),
      });
      setOptions(select, known ? options : [["", blank ? "None" : none], ...options], known ? initial : "");
      built.read = () => (select.value || blank ? select.value : undefined);
      built.node = wrap("label", el("span", { className: "pick" }, select));
      if (type === "choice" && known) this._chooseExtra(command, initial);
    } else {
      const input = el("input", {
        type: { number: "number", color: "color", date: "date", time: "time" }[type] ?? "text",
        value: initial,
        oninput: changed,
      });
      for (const name of ["min", "max", "step"]) {
        if (field[name] !== undefined) input.setAttribute(name, field[name]);
      }
      if (type === "time") input.step = 1;
      const suggestions = [];
      if (options.length) {
        const id = `fpp-${(FppCard.lists = (FppCard.lists ?? 0) + 1)}`;
        input.setAttribute("list", id);
        suggestions.push(el("datalist", { id }, ...options.map(([value, text]) => el("option", { value }, text))));
      }
      built.read = () =>
        input.validity.valid && (type !== "number" || input.value || blank) ? input.value : undefined;
      built.node = wrap("label", el("span", {}, input, ...suggestions), type === "color");
    }
    return built;
  }

  /** Show the fields that count, and allow running once they are filled in. */
  _checkFields() {
    const { _refs: refs } = this;
    const { fields } = this._forms.fields ?? {};
    const extra = this._forms.extraFields?.fields;
    const all = [...(fields ?? []), ...(extra ?? [])];
    for (const { field, read } of all) {
      if (!field.children) continue;
      const shown = field.children[read()] ?? [];
      const names = new Set(Object.values(field.children).flat());
      for (const other of all) {
        if (names.has(other.field.name)) setHidden(other.node, !shown.includes(other.field.name));
      }
    }
    const complete =
      fields &&
      (extra || !fields.some(({ field }) => field.type === "choice")) &&
      all.every(({ node, read }) => node.hidden || read() !== undefined);
    refs.runButton.disabled = !complete || this._running;
    refs.runButton.classList.toggle("main", Boolean(complete));
  }

  async _runCommand() {
    const { _refs: refs, _runTarget: target } = this;
    const command = refs.command.value;
    const entity_id = target.ids["media_player.player"];
    // By position, so a field that does not count still takes its place
    const fields = [
      ...this._forms.fields.fields,
      ...(this._forms.extraFields?.fields ?? []),
    ];
    this._running = true;
    this._checkFields();
    this._showResult("");
    try {
      const { response } = await this._hass.callService(
        PLATFORM,
        "run_command",
        { command, arguments: fields.map(({ read }) => read() ?? "") },
        { entity_id },
        false,
        true,
      );
      const result = response?.[entity_id]?.result;
      const text = typeof result === "string" ? result : JSON.stringify(result, null, 2);
      this._showResult(text && text !== '""' ? `${command}: ${text}` : `${command}: done`);
    } catch (error) {
      this._showResult(error.message || `${command} did not work`, true);
    }
    this._running = false;
    this._checkFields();
  }

  // What there is to look back at

  _updateHistory() {
    // Only players have shows of their own, also while they are off.
    this._offer("history", this._main?.ids["sensor.show_check"]);
    this._followHistory();
    this._showHistory();
  }

  /** Get the shows, and again when one changes, for as long as the block is open. */
  _followHistory() {
    const wanted = this.isConnected && this._opened.history && this._blocks.history.shown ? this._entity : undefined;
    if (wanted === this._historyOf) return;
    this._historyOf = wanted;
    this._stopHistory?.then((stop) => stop()).catch(() => undefined);
    this._stopHistory = this._history = undefined;
    this._historyError = "";
    this._nightsKnown = new Map();
    if (!wanted) return;
    const stop = (this._stopHistory = this._hass.connection.subscribeMessage(
      (history) => {
        if (stop !== this._stopHistory) return;
        this._history = history;
        this._showHistory();
      },
      { type: `${PLATFORM}/history`, entity_id: wanted },
    ));
    stop.catch((error) => {
      if (stop !== this._stopHistory) return;
      this._historyError =
        error?.code === "unknown_command"
          ? "Restart Home Assistant to see the history."
          : `Could not get the history: ${error?.message || "no answer"}`;
      this._showHistory();
    });
  }

  _count(number, one, many = `${one}s`) {
    return `${number.toLocaleString(this._hass.locale?.language)} ${number === 1 ? one : many}`;
  }

  _showHistory() {
    const { _refs: refs, _history: history } = this;
    if (!this._historyOf) return;
    const shows = history?.shows ?? [];
    let text = this._historyError || "Getting the history";
    if (history) {
      const { since, shows: number, seconds, songs, requests } = history.season;
      const day = new Date(since * 1000).toLocaleDateString(this._hass.locale?.language, {
        timeZone: this._timeZone,
        month: "long",
        day: "numeric",
      });
      const hours = Math.round(seconds / 3600);
      const all = [
        this._count(number, "show"),
        hours ? this._count(hours, "hour") : "",
        this._count(songs, "song"),
        requests ? this._count(requests, "request") : "",
      ].filter(Boolean);
      text = number
        ? `This season, since ${day}: ${all.join(", ")}.`
        : since
          ? `A new season, since ${day}. The next show is the first one.`
          : "Nothing yet. This fills up with each show, and stays after the season.";
    }
    setText(refs.historyText, text);

    // A season without a show has nothing to forget.
    const can = Boolean(history?.season.shows) && this._hass.user?.is_admin !== false;
    if (!can) this._seasonAsked = false;
    setHidden(refs.seasonAsk, !can || this._seasonAsked);
    setHidden(refs.seasonBox, !can || !this._seasonAsked);

    const nights = shows.slice(0, this._nights ?? NIGHTS);
    setHidden(refs.nights, !nights.length);
    setHidden(refs.historyMore, nights.length === shows.length);
    const several = new Set(shows.map(({ name }) => name)).size > 1;
    const known = this._nightsKnown;
    refs.nights.replaceChildren(
      ...nights.map((show) => {
        const night = known.get(show.start) ?? this._buildNight(show.start);
        known.set(show.start, night);
        const begun = new Date(show.start * 1000);
        const key = JSON.stringify([show, several, this._day(begun)]);
        if (key === night.key) return night.node;
        night.key = key;
        const day = this._day(begun);
        const times = show.end
          ? `${this._time(begun)} to ${this._time(new Date(show.end * 1000))}`
          : `Since ${this._time(begun)}`;
        setText(night.day, day[0].toUpperCase() + day.slice(1));
        setText(
          night.about,
          [
            several && show.name,
            times,
            this._count(show.songs, "song"),
            show.requests && this._count(show.requests, "request"),
          ].filter(Boolean).join(", "),
        );
        setText(night.bad, show.problems ? this._count(show.problems, "problem") : "");
        if (night.node.open) this._loadNight(night);
        else night.loaded = false;
        return night.node;
      }),
    );
    const most = history?.season.most ?? [];
    setHidden(refs.most, !most.length);
    this._fillCounts(refs.most.lastChild, most);
  }

  _askSeason(asked) {
    this._seasonAsked = asked;
    setText(
      this._refs.seasonText,
      "The totals, the most played songs and the most requested ones start from zero, and what each port usually " +
        "draws is learned again. The list of past shows stays. You cannot undo this.",
    );
    this._showHistory();
    if (asked) this._refs.seasonBox.scrollIntoView({ block: "nearest" });
  }

  async _startSeason() {
    try {
      await this._hass.callWS({ type: `${PLATFORM}/history/start_season`, entity_id: this._historyOf });
      this._seasonAsked = false;
      this._showHistory();
    } catch (error) {
      setText(this._refs.seasonText, `This did not work: ${error?.message || "no answer"}`);
    }
  }

  _buildNight(start) {
    const night = { start, day: el("b"), about: el("small"), bad: el("span", { className: "count" }) };
    night.inside = el("div", {});
    night.node = el(
      "details",
      { className: "night", ontoggle: () => night.node.open && !night.loaded && this._loadNight(night) },
      el("summary", {}, el("div", {}, night.day, night.about), night.bad),
      night.inside,
    );
    return night;
  }

  /** The songs and the problems of one show. */
  async _loadNight(night) {
    night.loaded = true;
    let show;
    try {
      show = await this._hass.callWS({
        type: `${PLATFORM}/history/show`,
        entity_id: this._historyOf,
        start: night.start,
      });
    } catch (error) {
      night.loaded = false;
      night.inside.replaceChildren(el("p", { className: "muted" }, `Could not get this show: ${error?.message || "no answer"}`));
      return;
    }
    if (!show) return;
    const songs = el("ol", { className: "list" });
    this._fillCounts(songs, show.songs);
    const lines = show.problems.map(({ text, at, until, count }) => {
      const begun = new Date(at * 1000);
      const minutes = until ? Math.round((until - at) / 60) : 0;
      const about = [
        count > 1 ? `${count} times` : "",
        until === null ? "still there" : minutes ? `until ${this._time(new Date(until * 1000))}` : "",
      ].filter(Boolean).join(", ");
      return el(
        "li",
        { className: "problem" },
        el("span", { className: "lamp warn", title: "Problem" }),
        el("div", {}, text, ...(about ? [el("small", {}, about[0].toUpperCase() + about.slice(1))] : [])),
        el("time", { dateTime: begun.toISOString() }, this._time(begun)),
      );
    });
    night.inside.replaceChildren(
      ...(lines.length ? [el("ul", { className: "list log", "aria-label": "Problems" }, ...lines)] : []),
      songs,
    );
  }

  /** Songs, and how often each one played. */
  _fillCounts(box, songs) {
    const key = JSON.stringify(songs);
    if (box.dataset.songs === key) return;
    box.dataset.songs = key;
    box.replaceChildren(
      ...songs.map(({ title, artist, count, requests }) => {
        const about = [artist, requests ? this._count(requests, "request") : ""].filter(Boolean).join(", ");
        return el(
          "li",
          {},
          el("div", {}, title, ...(about ? [el("small", {}, about)] : [])),
          el("span", { title: `Played ${this._count(count, "time")}` }, `${count}×`),
        );
      }),
    );
  }

  _updateLogs() {
    const { _refs: refs, _main: main } = this;
    // Only players keep them. Those have a show check, also while they are off.
    this._offer("logs", main?.ids["sensor.show_check"]);
    setHidden(refs.logFiles, !main?.url);
    if (main?.url) refs.logFiles.href = `${main.url}/filemanager.php#tab-logs`;
    this._followLogs();
    this._showLogs();
  }

  /** Get what happened, and then what is new, for as long as the block is open. */
  _followLogs() {
    const wanted = this.isConnected && this._opened.logs && this._blocks.logs.shown ? this._entity : undefined;
    if (wanted === this._logsOf) return;
    this._logsOf = wanted;
    this._stopLogs?.then((stop) => stop()).catch(() => undefined);
    this._stopLogs = undefined;
    this._logs = new Map();
    this._logsKnown = false;
    this._logsError = "";
    if (!wanted) return;
    const receive = ({ all, since, events }) => {
      if (wanted !== this._logsOf) return;
      // After a reconnect, everything comes again.
      if (all) this._logs.clear();
      for (const event of events) this._logs.set(event.id, event);
      this._logsKnown = true;
      this._logsSince = since;
      this._showLogs();
    };
    this._stopLogs = this._hass.connection.subscribeMessage(receive, {
      type: `${PLATFORM}/logs`,
      entity_id: wanted,
    });
    this._stopLogs.catch((error) => {
      if (wanted !== this._logsOf) return;
      this._logsError =
        error?.code === "unknown_command"
          ? "Restart Home Assistant to see the logs."
          : `Could not get the logs: ${error?.message || "no answer"}`;
      this._showLogs();
    });
  }

  _showLogs() {
    const { _refs: refs } = this;
    if (!this._logsOf) {
      this._summarize("logs", "");
      return;
    }
    const all = [...this._logs.values()].sort((a, b) => b.at - a.at || b.id - a.id);
    const recent = this._logsSince ? all.filter(({ until }) => until >= this._logsSince) : all;
    const shown = this._logsEarlier ? all : recent;
    const sources = Object.keys(LOG_SOURCES).filter((source) => all.some((event) => event.source === source));
    const source = sources.includes(refs.logSource.value) ? refs.logSource.value : "";
    setOptions(refs.logSource, [["", "Everything"], ...sources.map((name) => [name, LOG_SOURCES[name]])], source);
    const only = refs.logProblems.getAttribute("aria-checked") === "true";
    const count = recent.filter(({ problem }) => problem).length;
    this._summarize("logs", !recent.length ? "" : count ? `${count} problem${count === 1 ? "" : "s"}` : "No problems");

    const events = shown.filter((event) => (!source || event.source === source) && (!only || event.problem));
    setHidden(refs.logEmpty, events.length > 0);
    setText(
      refs.logEmpty,
      this._logsError ||
        (!this._logsKnown
          ? "Getting the logs"
          : only
            ? "No problems"
            : all.length ? "Nothing during the last show" : "Nothing yet. This fills up while your controllers are on."),
    );
    setHidden(refs.logEarlier, recent.length === all.length);
    setText(refs.logEarlier, this._logsEarlier ? "Only the last show" : "Show earlier");

    const key = JSON.stringify([this._logsEarlier, events.map(({ id, count: times, text }) => [id, times, text])]);
    if (key === refs.logList.dataset.key) return;
    refs.logList.dataset.key = key;
    // Which controller only matters when more than one has such a log.
    const several = new Set(
      sources.filter((name) => new Set(all.filter((e) => e.source === name && e.controller).map((e) => e.controller)).size > 1),
    );
    // The newest is on top, so somebody who scrolled down keeps the same place.
    const { scrollTop: top, scrollHeight: height } = refs.logList;
    let day;
    refs.logList.replaceChildren(
      ...events.flatMap((event) => {
        const at = new Date(event.at * 1000);
        const name = this._day(at);
        const heading = name === day ? [] : [el("li", { className: "day" }, name[0].toUpperCase() + name.slice(1))];
        day = name;
        return [...heading, this._logLine(event, at, several.has(event.source))];
      }),
    );
    setHidden(refs.logList, !events.length);
    if (top > 0) refs.logList.scrollTop = top + refs.logList.scrollHeight - height;
  }

  _chooseLogs() {
    this._refs.logList.scrollTop = 0;
    this._showLogs();
  }

  _logLine({ until, controller, source, problem, text, count }, at, several) {
    const from = [
      source === "fpp" ? "" : LOG_SOURCES[source],
      controller && (several || source === "fpp") ? controller : "",
    ].filter(Boolean).join(" on ");
    const times = count > 1 ? `${count} times until ${this._time(new Date(until * 1000))}` : "";
    const about = [from, times].filter(Boolean).join(", ");
    return el(
      "li",
      { className: problem ? "problem" : "" },
      el("span", { className: problem ? "lamp warn" : "lamp none", title: problem ? "Problem" : "" }),
      el("div", {}, text, ...(about ? [el("small", {}, about)] : [])),
      el(
        "time",
        { dateTime: at.toISOString(), title: at.toLocaleString(this._hass.locale?.language) },
        this._time(at),
      ),
    );
  }

  /** What moves by itself: the time, and the bulbs. */
  _tick() {
    const { _refs: refs, _hass: hass } = this;
    if (!refs || !hass || !this._config || document.hidden) return;
    const player = hass.states[this._entity];
    const { media_position: position, media_duration: duration } = player?.attributes ?? {};
    const active = player?.state === "playing" || player?.state === "paused";
    const testing = this._is(this._main, "switch.test");
    this._refreshPictures(active || this._controllers.some((item) => this._is(item, "switch.test")));
    const timed = active && !testing && duration > 0 && position !== undefined;
    refs.times.hidden = !timed;
    let progress = 0;
    if (timed) {
      let elapsed = position;
      if (player.state === "playing") {
        elapsed += (Date.now() - new Date(player.attributes.media_position_updated_at)) / 1000;
      }
      elapsed = Math.min(Math.max(elapsed, 0), duration);
      progress = elapsed / duration;
      setText(refs.elapsed, clock(elapsed));
      setText(refs.length, clock(duration));
    }
    if (this._listEffects().some(({ until }) => until)) this._showEffects();
    const box = refs.strandBox;
    box.setAttribute("aria-label", "Progress of the current item");
    box.setAttribute("aria-valuenow", String(Math.round(progress * 100)));
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    this._strand.show({
      // Without a length, a playing show still lights the whole string.
      progress: timed ? progress : 1,
      active: active && !testing,
      pattern: testing ? this._state(this._main, "select.test_pattern")?.state || "white" : undefined,
      step: still ? 0 : Math.floor(Date.now() / 1000) % 12,
    });
  }

  // Doing things

  _call(domain, service, entity_id, data = {}) {
    if (!entity_id) return Promise.resolve();
    // Home Assistant shows the error itself.
    return this._hass.callService(domain, service, data, { entity_id }).catch(() => {});
  }

  _player(service) {
    this._call("media_player", service, this._entity);
  }

  _playPause() {
    const { state } = this._hass.states[this._entity] ?? {};
    this._player(state === "playing" ? "media_pause" : "media_play");
  }

  // Another start and end of a show, and what moves with them

  get _timed() {
    return this._config.automations.filter((id) => id.startsWith("automation."));
  }

  /** "17:30", where the card shows its times */
  _clock(at) {
    const { _timeZone: timeZone } = this;
    return new Intl.DateTimeFormat("en-GB", { timeZone, hour: "2-digit", minute: "2-digit" }).format(at * 1000);
  }

  _askTimes(more = {}) {
    return this._hass.callWS({ type: `${PLATFORM}/times`, entity_id: this._entity, automations: this._timed, ...more });
  }

  /** Make the show longer at once. */
  async _extend(minutes) {
    const buttons = [...this._refs.longer.children];
    for (const button of buttons) button.disabled = true;
    this._timesProblem = undefined;
    try {
      await this._hass.callWS({ type: `${PLATFORM}/extend`, entity_id: this._entity, minutes, automations: this._timed });
      this._askedCheck = undefined;
    } catch (error) {
      this._timesProblem = error.message;
    } finally {
      for (const button of buttons) button.disabled = false;
      this._update();
    }
  }

  _toggleTimes(open) {
    const { _refs: refs } = this;
    if (open) this._toggleSkip(false);
    setHidden(refs.timesForm, !open);
    refs.timesButton.setAttribute("aria-expanded", String(open));
    this._times = this._wanted = this._timesAsked = this._timesProblem = undefined;
    refs.timesLasting.checked = false;
    this._showTimes();
    if (open) this._previewTimes(true);
  }

  /** A new time of day. The start stays on its day, and the end is less than half a day away. */
  _chooseTime(name) {
    const index = name === "start" ? 0 : 1;
    const usual = this._times?.usual[index];
    const { value } = this._refs[`${name}At`];
    if (!usual || !value) return;
    const minutes = (text) => text.split(":").reduce((sum, part) => sum * 60 + Number(part), 0);
    let by = minutes(value) - minutes(this._clock(usual));
    if (index && by < -720) by += 1440;
    else if (index && by > 720) by -= 1440;
    this._wanted[index] = usual - (usual % 60) + by * 60;
    this._previewTimes();
  }

  _chooseMinutes(name) {
    const index = name === "start" ? 0 : 1;
    const { value } = this._refs[`${name}By`];
    if (!this._times || value === "") return;
    this._wanted[index] = this._times.usual[index] + Math.round(Number(value)) * 60;
    this._previewTimes();
  }

  /** To the next multiple of the step, so that odd numbers become even ones. */
  _stepTime(name, step) {
    if (!this._times) return;
    const index = name === "start" ? 0 : 1;
    const usual = this._times.usual[index];
    const by = Math.round((this._wanted[index] - usual) / 60);
    const size = Math.abs(step);
    this._wanted[index] = usual + (step > 0 ? Math.floor(by / size) + 1 : Math.ceil(by / size) - 1) * size * 60;
    this._previewTimes();
  }

  /** What would happen when. At first, this is about how it is now. */
  async _previewTimes(first = false) {
    const asked = (this._timesAsked = {});
    if (!first) {
      this._showFields();
      // Someone may tap several times.
      await new Promise((done) => setTimeout(done, 250));
      if (asked !== this._timesAsked) return;
    }
    const lasting = this._refs.timesLasting.checked;
    const wanted = first ? {} : this._wantedTimes();
    let plan;
    try {
      plan = await this._askTimes({ ...wanted, lasting });
      if (lasting && !plan.problem) await this._loadAutomations(plan);
    } catch (error) {
      plan = { problem: error.code === "unknown_command" ? "Restart Home Assistant to use this." : error.message };
    }
    if (asked !== this._timesAsked) return;
    if (first && !plan.problem) this._wanted = [...plan.current];
    if (plan.problem) this._times = this._times && { ...this._times, problem: plan.problem, steps: [] };
    else this._times = plan;
    this._showTimes(plan.problem);
  }

  _wantedTimes() {
    const [start, end] = this._wanted;
    return this._times.playing ? { end } : { start, end };
  }

  /** The two times, each as a time of day and as minutes from the usual one. */
  _showFields() {
    const { _refs: refs, _times: plan, _wanted: wanted } = this;
    ["start", "end"].forEach((name, index) => {
      const fixed = !plan || (index === 0 && plan.playing);
      for (const part of ["At", "By", "Less", "More"]) refs[name + part].disabled = fixed;
      const at = wanted?.[index];
      const usual = plan?.usual[index];
      refs[`${name}At`].value = at ? this._clock(at) : "";
      const by = at ? Math.round((at - usual) / 60) : 0;
      refs[`${name}By`].value = String(by);
      const text = () => (index === 0 && plan.playing ? "Show in progress" : `minutes, usually ${this._time(new Date(usual * 1000))}`);
      setText(refs[`${name}Usual`], plan ? text() : "");
    });
  }

  _showTimes(problem = "") {
    const { _refs: refs, _times: plan, _wanted: wanted } = this;
    this._showFields();
    const time = (at) => this._time(new Date(at * 1000));
    const lasting = refs.timesLasting.checked;
    setHidden(refs.timesLastingBox, !plan || this._hass?.user?.is_admin === false);
    const moved = (one, other) => Math.abs(one - other) > 2;
    const changed = Boolean(plan) && wanted.some((at, index) => moved(at, plan.current[index]) || (lasting && moved(at, plan.usual[index])));

    let text = problem;
    if (!text && plan?.ready && changed)
      text = `The controllers are off, and need a few minutes to start. The show can begin at about ${time(plan.ready)}.`;
    else if (!text && plan?.playing && changed && wanted[1] < plan.current[1])
      text = {
        after_item: "The song that plays at the new end still finishes.",
        after_loop: "The playlist still goes on until its last song.",
        now: "As in your schedule, it stops right then, even in the middle of a song.",
      }[plan.stops] ?? "";
    setHidden(refs.timesText, !text);
    refs.timesText.classList.toggle("failed", Boolean(problem));
    setText(refs.timesText, text);

    // Everything in the order of a usual evening
    const steps = plan?.steps ?? [];
    const rows = steps.length || (plan && !problem)
      ? [
          ...steps,
          { name: "The show starts", from: plan.usual[0], to: wanted[0], show: true, done: plan.playing },
          { name: "The show ends", from: plan.usual[1], to: wanted[1], show: true },
        ].sort((one, other) => one.from - other.from)
      : [];
    this._showMoves(refs.timesList, rows.map((row) => this._row(row, lasting)));

    const own = rows.some(({ automation }) => automation);
    const failed = this._byHand(plan, lasting);
    let hint = "";
    if (failed.length) hint = `Change the time of ${new Intl.ListFormat("en").format(failed)} yourself: not made in the automation editor, or its time is in a blueprint.`;
    else if (rows.length && !own)
      hint = this._timed.length
        ? "None of the automations on this card runs at a fixed time around this show."
        : "Do automations turn on the power of your controllers, or turn off the lights of your house? Add them to this card, and they move with the show.";
    setHidden(refs.timesHint, !hint);
    setText(refs.timesHint, hint);

    const day = plan ? this._day(new Date(plan.usual[0] * 1000)) : "";
    setHidden(refs.timesNote, !changed || Boolean(problem));
    setText(
      refs.timesNote,
      lasting
        ? `For every show of ${plan?.show} at this time, from now on. This changes your automations and the schedule of FPP${plan?.off ? ", which gets it once the player is on" : ""}.`
        : `Only for the show of ${day}. After that, everything is as usual.`,
    );
    setHidden(refs.timesDo, !changed || Boolean(problem));
    setText(refs.timesDo, lasting ? "Change it for good" : "Change the times");
    setHidden(refs.timesUndo, !plan || !plan.current.some((at, index) => moved(at, plan.usual[index]) && !(index === 0 && plan.playing)));
  }

  /** One line: what, its usual time, and the new one. */
  _row({ name, from, to, done, show, automation, clocks }, lasting) {
    if (lasting && !show && clocks) {
      const fixed = automation && !this._edits?.has(automation);
      const seconds = (text) => text.split(":").reduce((sum, part) => sum * 60 + Number(part), 0);
      const by = seconds(clocks[1]) - seconds(clocks[0]);
      return { name, automation, from, to: fixed ? from : from + by };
    }
    return { name, automation, from, to: done && !show ? null : to, bold: show };
  }

  /** The names of automations that only people can change for good. */
  _byHand(plan, lasting) {
    if (!lasting || !plan) return [];
    const moving = plan.steps.filter(({ automation, clocks }) => automation && clocks && clocks[0] !== clocks[1]);
    return [...new Set(moving.filter((step) => !this._edits?.has(step.automation)).map(({ name }) => name))];
  }

  /** Read the automations, and find out how to change their times for good. */
  async _loadAutomations(plan) {
    const edits = new Map();
    const steps = plan.steps.filter(({ automation, clocks }) => automation && clocks && clocks[0] !== clocks[1]);
    for (const entity_id of new Set(steps.map(({ automation }) => automation))) {
      const id = this._hass.states[entity_id]?.attributes.id;
      if (!id) continue;
      let before;
      try {
        before = await this._hass.callApi("GET", `config/automation/config/${id}`);
      } catch {
        continue; // It is in a file of its own.
      }
      const after = structuredClone(before);
      const helpers = [];
      const found = steps
        .filter(({ automation }) => automation === entity_id)
        .every(({ trigger, clocks }) => this._editTime(after, trigger, clocks, helpers));
      if (found) edits.set(entity_id, { id, before, after, helpers });
    }
    this._edits = edits;
  }

  /** Change one time of an automation. Return whether it was there. */
  _editTime(config, index, [from, to], helpers) {
    const triggers = config.triggers ?? config.trigger;
    const trigger = (Array.isArray(triggers) ? triggers : [triggers])[index];
    if (!trigger?.at) return false;
    const full = (text) => {
      const [hours, minutes, seconds = "00"] = String(text).split(":");
      return minutes === undefined ? "" : [hours, minutes, seconds].map((part) => part.padStart(2, "0")).join(":");
    };
    const change = (at) => {
      if (typeof at !== "string") return at;
      if (at.startsWith("input_datetime.") && full(this._hass.states[at]?.state ?? "") === from) {
        if (!helpers.some((helper) => helper.entity_id === at)) helpers.push({ entity_id: at, from, to });
        found = true;
        return at;
      }
      if (full(at) !== from) return at;
      found = true;
      return to;
    };
    let found = false;
    trigger.at = Array.isArray(trigger.at) ? trigger.at.map(change) : change(trigger.at);
    return found;
  }

  async _changeTimes(wanted = this._wantedTimes(), lasting = this._refs.timesLasting.checked) {
    const { _refs: refs } = this;
    const controls = [...refs.timesForm.querySelectorAll("button, input")].filter((node) => !node.disabled);
    for (const control of controls) control.disabled = true;
    this._timesAsked = undefined;
    this._timesBusy = true;
    const done = [];
    try {
      const more = {};
      if (lasting) {
        const now = Date.now() / 1000;
        for (const edit of this._edits.values()) {
          await this._saveAutomation(edit, "after");
          done.push(edit);
        }
        // Those whose new time is over have to run now, or not at all today.
        more.catch_up = this._times.steps
          .filter(({ automation, from, to, done: over }) => this._edits.has(automation) && !over && from > now && to <= now)
          .map(({ automation }) => automation);
        more.lasting = true;
      }
      await this._askTimes({ ...wanted, ...more, do: true });
      this._timesBusy = false;
      this._toggleTimes(false);
      this._askedCheck = undefined;
      this._update();
    } catch (error) {
      // All or nothing
      for (const edit of done.reverse()) await this._saveAutomation(edit, "before").catch(() => undefined);
      this._showTimes(error.message ?? error.body?.message ?? "Could not change this");
    } finally {
      this._timesBusy = false;
      for (const control of controls) control.disabled = false;
      this._showFields();
    }
  }

  async _saveAutomation(edit, which) {
    const back = which === "before";
    await this._hass.callApi("POST", `config/automation/config/${edit.id}`, edit[which]);
    for (const { entity_id, from, to } of edit.helpers)
      await this._hass.callService("input_datetime", "set_datetime", { time: back ? from : to }, { entity_id });
  }

  _usualTimes() {
    const [start, end] = this._times.usual;
    return this._changeTimes(this._times.playing ? { end } : { start, end }, false);
  }

  /** Whether Home Assistant or FPP does something by itself. */
  _who(automation) {
    const name = automation ? "Home Assistant" : "The schedule of FPP";
    return el("small", { title: name, "aria-label": `${name}:` }, automation ? "HA" : "FPP");
  }

  /** What happens, with its usual time and the new one. */
  _showMoves(list, moves) {
    setHidden(list, !moves.length);
    const time = (at) => this._time(new Date(at * 1000));
    list.replaceChildren(
      ...moves.map(({ name, automation, from, to, bold }) => {
        const usual = time(from);
        const now = to === null ? "Done" : time(to);
        return el(
          "li",
          { className: `${bold ? "show" : ""} ${now === usual || to === null ? "same" : ""}` },
          this._who(automation),
          el("span", {}, name),
          now === usual ? el("span") : el("s", { "aria-label": `from ${usual}` }, usual),
          el("b", {}, now),
        );
      }),
    );
  }

  // A show that does not play, and what belongs to it

  _askSkip(more = {}) {
    const automations = this._config.automations.filter((id) => id.startsWith("automation."));
    return this._hass.callWS({ type: `${PLATFORM}/skip`, entity_id: this._entity, automations, ...more });
  }

  async _toggleSkip(open) {
    const { _refs: refs } = this;
    if (open) this._toggleTimes(false);
    setHidden(refs.skipBox, !open);
    refs.skip.setAttribute("aria-expanded", String(open));
    this._skipPlan = undefined;
    const asked = (this._skipAsked = {});
    this._showSkip();
    if (!open) return;
    let plan;
    try {
      plan = await this._askSkip();
    } catch (error) {
      plan = { problem: error.message };
    }
    if (asked === this._skipAsked) this._showSkip(plan);
  }

  _showSkip(plan = undefined) {
    const { _refs: refs } = this;
    const { problem, items = [], begun, other, start, show } = plan ?? {};
    const time = (at) => this._time(new Date(at * 1000));
    this._skipPlan = problem ? undefined : plan;
    setHidden(refs.skipText, !plan);
    refs.skipText.classList.toggle("failed", Boolean(problem));
    const when = start ? this._when(new Date(start * 1000)) : "";
    setText(refs.skipText, problem || (plan ? `${show}, ${when}, does not play, and this does not happen:` : ""));
    setHidden(refs.skipMoves, !items.length);
    refs.skipMoves.replaceChildren(
      ...items.map(({ name, at, automation }) => el("li", {}, this._who(automation), el("span", {}, name), el("s", {}, time(at)))),
    );
    let hint = "";
    if (begun) hint = "Some of what comes before the show has happened already. So everything after it still happens, such as turning the power off.";
    else if (other)
      hint = `${other.name} still plays ${this._when(new Date(other.start * 1000))}. So what comes before and after the shows of that evening still happens.`;
    else if (items.length && !items.some(({ automation }) => automation))
      hint = this._config.automations.length
        ? "None of the automations on this card runs for this show at a fixed time, sunrise or sunset."
        : "Do automations turn on the power of your controllers, or turn off the lights of your house? Add them to this card, and they are skipped too.";
    setHidden(refs.skipHint, !hint);
    setText(refs.skipHint, hint);
    setHidden(refs.skipDo, !this._skipPlan);
    setText(refs.skipDo, "Skip this show");
  }

  async _skipShow() {
    const { skipDo } = this._refs;
    const { start } = this._skipPlan;
    skipDo.disabled = true;
    try {
      await this._askSkip({ skip: true, start });
      this._toggleSkip(false);
      this._askedCheck = undefined;
      this._update();
    } catch (error) {
      this._showSkip({ problem: error.message });
    } finally {
      skipDo.disabled = false;
    }
  }

  _toggleStop(open) {
    this._refs.stopChoices.hidden = !open;
    this._refs.stop.setAttribute("aria-expanded", String(open));
  }

  _stop(when) {
    this._toggleStop(false);
    this._call(PLATFORM, "stop_playlist", this._entity, { when });
  }

  _start() {
    this._call(PLATFORM, "start_playlist", this._entity, {
      playlist: this._refs.playlist.value,
      repeat: this._refs.repeat.getAttribute("aria-checked") === "true",
    });
  }

  _setTest(key, option) {
    return this._call("select", "select_option", this._tested?.ids[`select.${key}`], { option });
  }

  /** Walk along the ports and models, for testing outside with a phone. */
  _stepTest(step) {
    const lights = this._state(this._tested, "select.test_lights");
    const options = lights?.attributes.options ?? [];
    if (!options.length) return;
    const index = options.indexOf(lights.state) + step;
    this._setTest("test_lights", options[(index + options.length) % options.length]);
  }

  _toggleTest() {
    const on = this._is(this._tested, "switch.test");
    this._call("switch", on ? "turn_off" : "turn_on", this._tested?.ids["switch.test"]);
  }
}

/** The settings of the card, in Home Assistant's own form. */
class FppCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = config;
    this._update();
  }

  set hass(hass) {
    this._hass = hass;
    this._update();
  }

  _update() {
    if (!this._config || !this._hass) return;
    if (!this._form) {
      const entities = (domain) => ({ entity: { multiple: true, filter: { domain } } });
      const labels = {
        ...PARTS,
        entity: "Controller",
        name: "Name",
        blocks: "Blocks",
        power: "Outlets and switches",
        automations: "Automations",
        sensors: "Sensors",
        cameras: "Cameras and pictures",
        weather: "Weather",
      };
      const help = {
        entity: "Pick the player. Leave empty to have it found for you",
        blocks: "Drag them into the order you like. Blocks without anything to show stay away",
        power:
          "The outlets of your controllers, and other things such as lights that should be off during the show. " +
          "Choose on the card itself which outlet powers which controller",
        automations:
          "To turn them on and off, and see when they last ran. Those that run around a show move with it when you change its start or its end, and stay off when you skip it",
        sensors:
          "What you like to see next to your show, such as people and cars that a camera detects, or the values of a weather station",
        weather: "Shows the weather now and during the show",
      };
      this._form = el("ha-form");
      Object.assign(this._form, {
        schema: [
          {
            name: "entity",
            selector: { entity: { filter: { integration: PLATFORM, domain: "media_player" } } },
          },
          { name: "name", selector: { text: {} } },
          {
            name: "blocks",
            selector: {
              select: {
                multiple: true,
                reorder: true,
                options: Object.entries(BLOCKS).map(([value, label]) => ({ value, label })),
              },
            },
          },
          { name: "power", selector: entities(["switch", "light", "input_boolean"]) },
          { name: "automations", selector: entities("automation") },
          {
            name: "sensors",
            selector: {
              entity: {
                multiple: true,
                reorder: true,
                filter: { domain: ["binary_sensor", "sensor", "event", "input_boolean", "person", "device_tracker", "alarm_control_panel"] },
              },
            },
          },
          { name: "cameras", selector: entities(["camera", "image"]) },
          { name: "weather", selector: { entity: { filter: { domain: "weather" } } } },
          {
            type: "grid",
            name: "",
            schema: Object.keys(PARTS).map((name) => ({ name, selector: { boolean: {} } })),
          },
        ],
        computeLabel: ({ name }) => labels[name],
        computeHelper: ({ name }) => help[name],
      });
      this._form.addEventListener("value-changed", (event) => {
        event.stopPropagation();
        this._change(event.detail.value);
      });
      this.append(this._form);
    }
    this._form.hass = this._hass;
    this._form.data = modernize(this._config);
  }

  /** Only keep what differs from the usual. */
  _change(data) {
    const usual = modernize({});
    const gone = NEWER.map(([name]) => name).filter((name) => data.blocks && !data.blocks.includes(name) && name !== "sensors");
    // This block has a list with its name, and comes with the first sensor. So taking it out empties the list.
    if (data.blocks && !data.blocks.includes("sensors") && modernize(this._config).blocks.includes("sensors")) data = { ...data, sensors: [] };
    data = { ...data, ...Object.fromEntries(gone.map((name) => [name, false])) };
    const config = Object.fromEntries(
      Object.entries(data).filter(
        ([name, value]) =>
          value !== undefined && value !== "" && JSON.stringify(value) !== JSON.stringify(usual[name]),
      ),
    );
    this._config = config;
    this.dispatchEvent(
      new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }),
    );
  }
}

const PORTS_STYLE = `
  :host { display: block; }
  ha-card { display: block; box-sizing: border-box; padding: 16px; color: var(--primary-text-color);
    font-size: 14px; line-height: 1.4; }
  header { display: flex; flex-wrap: wrap; gap: 10px 16px; align-items: center; margin-bottom: 8px; }
  header > div { flex: 1 1 200px; }
  h2 { margin: 0; font-size: 20px; font-weight: 600; line-height: 1.25; letter-spacing: -0.01em; }
  p { margin: 0; color: var(--secondary-text-color); }
  header > .find { min-width: 0; }
  .find { display: flex; flex: 1 1 280px; gap: 8px; max-width: 460px; }
  input, button, select { box-sizing: border-box; min-height: 44px; border-radius: 12px; font: inherit;
    color: var(--primary-text-color); }
  input[type="search"] { flex: 1; width: 0; min-width: 0; padding: 0 12px; border: 1px solid var(--divider-color);
    font-size: 16px; background: var(--card-background-color, #fff); }
  input::placeholder { color: var(--secondary-text-color); opacity: 1; }
  button { flex: none; padding: 0 14px; border: 0; font-weight: 500; cursor: pointer;
    background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); }
  button:hover { background: color-mix(in srgb, var(--primary-text-color) 14%, transparent); }
  button:disabled { opacity: .35; cursor: default; }
  :is(button, input, select, summary):focus-visible { outline: 2px solid var(--primary-color);
    outline-offset: 2px; border-radius: 8px; }
  .tree { display: grid; grid-template-columns: repeat(var(--columns, 1), minmax(0, 1fr));
    gap: 8px 36px; align-items: start; }
  .column { display: grid; grid-template-columns: minmax(0, 1fr); gap: 8px; }
  .controller > .inside { columns: var(--span, 1); column-gap: 36px; }
  ul { list-style: none; margin: 0; padding: 0; }
  summary, .line { display: grid; grid-template-columns: minmax(0, 1fr) auto auto auto; gap: 0 8px; align-items: center; }
  summary { grid-template-columns: 12px minmax(0, 1fr) auto auto auto; min-height: 40px; cursor: pointer;
    list-style: none; font-weight: 500; }
  summary::-webkit-details-marker { display: none; }
  summary::before { content: ""; width: 7px; height: 7px; margin-left: 1px; border: solid var(--secondary-text-color);
    border-width: 0 2px 2px 0; transform: rotate(-45deg); }
  details[open] > summary::before { transform: rotate(45deg); margin-top: -4px; }
  summary small { display: inline-block; margin-left: 8px; font-size: 13px; font-weight: 400;
    color: var(--secondary-text-color); }
  .controller > summary { min-height: 48px; font-size: 17px; font-weight: 600;
    border-bottom: 1px solid var(--divider-color); }
  .controller > p { padding: 8px 0 4px; }
  .group > summary { break-inside: avoid; break-after: avoid; }
  .controller .ports { padding: 4px 0 8px; }
  .pixels, .amps { font-size: 14px; font-weight: 400; font-variant-numeric: tabular-nums; text-align: right;
    white-space: nowrap; }
  .controller > summary .pixels { font-weight: 600; }
  .amps { color: var(--secondary-text-color); }
  .amps.some { color: var(--primary-text-color); font-weight: 500; }
  .amps.bad { color: var(--error-color, #e5383b); font-weight: 500; }
  button.amps { min-height: 32px; padding: 0 4px; margin: 0 -4px; background: none; border-radius: 8px; }
  button.amps:hover { text-decoration: underline; }
  button.amps:disabled { opacity: 1; text-decoration: none; }
  .supply { padding: 4px 0; font-size: 13px; }
  .supply.bad { color: var(--error-color, #e5383b); }
  .port { break-inside: avoid; padding: 4px 0; }
  .port .most { margin-left: 6px; white-space: nowrap; }
  .port .most.tight { color: var(--primary-text-color);
    text-decoration: underline 2px var(--warning-color, #f5a623); text-underline-offset: 3px; }
  .groups .port { padding: 0; }
  .find .map { display: grid; place-items: center; width: 44px; padding: 0; }
  .find button:not(.map) { padding: 0 12px; }
  header > .paper { display: flex; flex: 1 1 100%; gap: 8px; justify-content: flex-end; }
  .changes { margin: 10px 0 6px; padding-left: 10px; border-left: 3px solid var(--warning-color, #f5a623);
    font-size: 13px; }
  .changes > div { display: flex; gap: 4px 12px; align-items: center; justify-content: space-between; }
  .changes p { flex: 1; color: var(--primary-text-color); font-weight: 500; }
  .changes li { padding: 2px 0; overflow-wrap: anywhere; }
  .changes button { min-height: 36px; padding: 0 12px; border-radius: 10px; font-size: 13px; }
  .count, .found { display: flex; gap: 4px 12px; align-items: center; justify-content: space-between; }
  .count { padding: 8px 0 4px; }
  .count p.bad, .found p.bad { color: var(--primary-text-color); }
  .count p { flex: 1; }
  .count button, .found button { min-height: 36px; padding: 0 12px; border-radius: 10px; font-size: 13px; }
  .found { margin: 0 0 4px; padding-left: 10px; border-left: 3px solid var(--divider-color); font-size: 13px; }
  .found.bad { border-color: var(--warning-color, #f5a623); }
  .found p { flex: 1; }
  .found.bad p { color: var(--primary-text-color); }
  .port > .line .pixels { min-width: 38px; }
  .port > .line > :first-child { font-weight: 500; }
  .port small { font-size: 13px; font-weight: 400; color: var(--secondary-text-color); overflow-wrap: anywhere; }
  .prop { display: flex; flex-wrap: wrap; gap: 0 8px; align-items: baseline; overflow-wrap: anywhere; }
  .prop > * { min-width: 0; }
  .props li { position: relative; padding: 1px 0 1px 18px; }
  .props li::before { content: ""; position: absolute; left: 4px; top: 0; width: 8px; height: 50%;
    border: solid color-mix(in srgb, var(--secondary-text-color) 60%, transparent); border-width: 0 0 1px 1px; }
  .props li:not(:last-child)::before { border-left-color: transparent; }
  .props li:not(:last-child)::after { content: ""; position: absolute; left: 4px; top: 0; bottom: 0;
    border-left: 1px solid color-mix(in srgb, var(--secondary-text-color) 60%, transparent); }
  .props .line { grid-template-columns: minmax(0, 1fr) auto auto; }
  .props .pixels { color: var(--secondary-text-color); min-width: 38px; }
  .buttons { display: flex; }
  .buttons button { display: grid; place-items: center; width: 36px; min-height: 36px; padding: 0; background: none;
    border-radius: 10px; --mdc-icon-size: 20px; color: var(--secondary-text-color); }
  .buttons button:hover { background: color-mix(in srgb, var(--primary-text-color) 10%, transparent); }
  .buttons button.testing { background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .buttons button.off { background: color-mix(in srgb, var(--warning-color, #f5a623) 26%, transparent);
    color: var(--primary-text-color); }
  .buttons i { width: 36px; }
  .line.off > :first-child > span:first-child { text-decoration: line-through; color: var(--secondary-text-color); }
  .bar { position: sticky; bottom: 8px; z-index: 1; display: flex; flex-wrap: wrap; gap: 8px 12px; align-items: center;
    margin-top: 12px; padding: 10px 12px; border-radius: 14px; border: 1px solid var(--divider-color);
    background: var(--card-background-color, #fff); box-shadow: 0 2px 10px rgb(0 0 0 / .16); }
  .bar p { flex: 3 1 200px; color: var(--primary-text-color); }
  .bar p:empty { display: none; }
  .bar .walk { display: flex; flex: 1 0 auto; gap: 8px; }
  .bar .walk button:last-child { flex: 1; }
  .bar .walk button:last-child { padding: 0 18px; background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .bar .walk button ha-icon { display: block; }
  .bar .look { display: flex; flex: 1 1 260px; min-width: 0; gap: 12px; align-items: center; max-width: 420px; }
  .bar select { flex: 1 1 130px; min-width: 0; padding: 0 8px; border: 1px solid var(--divider-color); font-size: 15px;
    background: var(--card-background-color, #fff); }
  .bar label { display: flex; flex: 1 1 130px; gap: 8px; align-items: center; min-width: 0; color: var(--secondary-text-color);
    font-variant-numeric: tabular-nums; }
  .bar input { flex: 1; width: 0; min-width: 0; min-height: 32px; margin: 0; accent-color: var(--primary-color); }
  mark { background: color-mix(in srgb, var(--primary-color) 28%, transparent); color: inherit; border-radius: 3px; }
  [hidden] { display: none !important; }
`;

const sum = (items, count) => items.reduce((total, item) => total + count(item), 0);
const portPixels = (port) => sum(port.props, ({ pixels }) => pixels);
const groupPixels = (group) => sum(group.ports, portPixels);

/** xLights calls the strings of a large prop "Tree-str-1", "Tree-str-2", and so on. */
function stringOf(name) {
  const [, whole, number] = name?.match(/^(.+)-str-(\d+)$/) ?? [];
  return whole ? { whole, number: Number(number) } : undefined;
}

/** The props with more than one string, with all their strings and pixels. */
function findWholes(controllers) {
  const wholes = new Map();
  for (const { groups } of controllers) {
    for (const { name, pixels } of (groups ?? []).flatMap(({ ports }) => ports.flatMap(({ props }) => props))) {
      const string = stringOf(name);
      if (!string) continue;
      const whole = wholes.get(string.whole) ?? { strings: 0, pixels: 0, first: string.number };
      whole.strings += 1;
      whole.pixels += pixels;
      whole.first = Math.min(whole.first, string.number);
      wholes.set(string.whole, whole);
    }
  }
  return wholes;
}

/** "Mega tree, string 3" instead of what xLights calls it. */
function sayProp(name) {
  const string = stringOf(name);
  return string ? `${string.whole}, string ${string.number}` : name || "No name";
}

// What most pixels draw at full white, and what most fuses of ports take. People
// can change both in the settings of the card.
const PIXEL_MA = 50;
const PORT_FUSE = 5;
const PAPER_STYLE = `
  body { margin: 0; font: 11pt/1.35 system-ui, sans-serif; color: #000; background: #fff; }
  h1 { margin: 0; font-size: 18pt; }
  header p { margin: 2pt 0 0; }
  section { margin-top: 16pt; }
  h2 { margin: 0 0 4pt; font-size: 14pt; break-after: avoid; }
  small { font-size: 10pt; font-weight: 400; }
  table { width: 100%; border-collapse: collapse; }
  thead th { font-size: 10pt; }
  th, td { padding: 2.5pt 6pt; text-align: left; vertical-align: top; }
  .number { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
  tbody { break-inside: avoid; border-top: 0.5pt solid #999; }
  tbody:empty { display: none; }
  .place th { padding-top: 8pt; }
  .port { font-weight: 600; white-space: nowrap; }
  .box { width: 10pt; }
  .box i { display: block; width: 8pt; height: 8pt; margin-top: 2pt; border: 0.75pt solid #000; }
  footer { margin-top: 12pt; font-size: 10pt; }
`;
const PORTS_COLUMN = 330;
const PORTS_GAP = 36;
const TEST_PATTERNS = {
  rgb_chase: "Red, green, blue chase",
  rgb_white_chase: "Red, green, blue, white chase",
  rgb_cycle: "Red, green, blue cycle",
  rgb_white_cycle: "Red, green, blue, white cycle",
  white: "White",
  red: "Red",
  green: "Green",
  blue: "Blue",
};

/** What is plugged in where: controllers, their ports and receivers, and the props. */
class FppPortsCard extends HTMLElement {
  static getStubConfig() {
    return {};
  }

  static async getConfigElement() {
    await loadForm();
    return document.createElement("fpp-ports-card-editor");
  }

  setConfig(config) {
    this._config = config;
    const memory = `fpp-ports-card/${list(config.controllers).join(",")}`;
    // Not while someone changes its settings
    if (memory !== this._memory) {
      this._memory = memory;
      const { closed, look, groups } = this._recall();
      // There can be a lot of groups, so they begin closed.
      this._closed = new Set([...(closed ?? []), ...(groups ? [] : ["groups"])]);
      this._look = { pattern: "rgb_chase", brightness: 50, ...look };
    }
    if (!this._tree) this._build();
    this._show();
  }

  getCardSize() {
    return 10;
  }

  getGridOptions() {
    // All of the section, however wide. People can choose less.
    return { columns: "full", min_columns: 3, rows: "auto" };
  }

  set hass(hass) {
    const old = this._hass;
    this._hass = hass;
    this._follow();
    if (!old || old.entities !== hass.entities || old.devices !== hass.devices) {
      this._devices = new Map(findControllers(hass).map((device) => [device.id, device]));
      this._watched = [...this._devices.values()].flatMap(({ ids, ports }) => [
        ids["media_player.player"],
        ids["binary_sensor.port_fuses"],
        ids["sensor.total_current"],
        ...ports,
      ]);
    }
    // Names of controllers, and how numbers are written
    if (old && (old.devices !== hass.devices || old.locale !== hass.locale)) this._show();
    else if (!old || [...this._watched, ...(this._outlets ?? [])].some((id) => old.states[id] !== hass.states[id])) {
      this._live();
    }
  }

  connectedCallback() {
    this._follow();
    this._observer ??= new ResizeObserver(([{ contentRect }]) => {
      this._width = contentRect.width;
      this._arrange();
    });
    if (this._tree) this._observer.observe(this._tree);
  }

  disconnectedCallback() {
    this._observer?.disconnect();
    this._stop?.then((stop) => stop()).catch(() => undefined);
    this._stopPower?.then((stop) => stop()).catch(() => undefined);
    this._stop = this._stopPower = undefined;
  }

  _follow() {
    if (this._stop || !this._hass || !this.isConnected) return;
    const stop = (this._stop = this._hass.connection.subscribeMessage(
      (controllers) => {
        if (stop !== this._stop) return;
        this._error = undefined;
        // Turning off and testing happen often. That needs no new tree.
        const key = JSON.stringify(controllers.map((item) => ({ ...item, off: 0, test: 0, testing: 0, count: 0, low: 0 })));
        this._controllers = controllers;
        if (key !== this._built) this._show();
        else this._live();
        this._built = key;
      },
      { type: `${PLATFORM}/wiring` },
    ));
    stop.catch((error) => {
      if (stop !== this._stop) return;
      this._error =
        error?.code === "unknown_command"
          ? "Restart Home Assistant to see the ports."
          : `Could not get the ports: ${error?.message || "no answer"}`;
      this._show();
    });
    this._stopPower = this._hass.connection.subscribeMessage(
      (power) => {
        this._power = power;
        const all = Object.values(power);
        const others = Object.entries(power).flatMap(([player, one]) => (one.others ?? []).map((other) => ({ ...other, player })));
        this._outlets = [...all, ...others]
          .flatMap((one) => [one, ...(one.receivers ?? [])])
          .map(({ outlet }) => outlet)
          .filter((id) => id && id !== ALWAYS);
        const key = JSON.stringify(others.map(({ key: id, name, model, groups, device_id: device, now, changes }) => [id, name, model, groups, device, now?.there, changes]));
        this._others = others;
        if (key !== this._builtOthers) this._show();
        else this._live();
        this._builtOthers = key;
      },
      { type: `${PLATFORM}/power` },
    );
    // Without it, nobody knows about the outlets.
    this._stopPower.catch(() => undefined);
  }

  /** The name of the outlet of a controller or one of its receivers, if it is off. */
  _outletOff(controller, group) {
    let powered = controller.other ?? this._power?.[controller.device_id];
    if (group) {
      const key = controller.other
        ? `${group.first}-${group.last} ${group.receiver}`
        : `${group.first}${group.receiver.replace(/^A/, "")}`;
      powered = powered?.receivers.find((receiver) => receiver.key === key);
    }
    const outlet = this._hass.states[powered?.outlet];
    return outlet?.state === "off" ? (outlet.attributes.friendly_name ?? outlet.entity_id) : undefined;
  }

  _build() {
    this._title = el("h2");
    this._totals = el("p");
    this._search = el("input", {
      type: "search",
      placeholder: "Find a prop or port",
      "aria-label": "Find a prop or port",
      oninput: () => this._show(),
    });
    this._all = el("button", { type: "button", onclick: () => this._toggleAll() });
    this._paper = el(
      "div",
      { className: "paper", hidden: true },
      // The apps of Home Assistant cannot print.
      ...(window.externalApp || window.webkit?.messageHandlers?.getExternalAuth
        ? []
        : [el("button", { type: "button", onclick: () => this._print() }, "Print")]),
      el("button", { type: "button", onclick: () => this._saveTable() }, "Save as CSV"),
    );
    this._map = el(
      "button",
      {
        type: "button",
        className: "map",
        title: "Print or save this list",
        "aria-label": "Print or save this list",
        "aria-expanded": "false",
        onclick: () => {
          setHidden(this._paper, !this._paper.hidden);
          this._map.setAttribute("aria-expanded", String(!this._paper.hidden));
        },
      },
      el("ha-icon", { icon: "mdi:printer-outline" }),
    );
    this._note = el("p", { role: "status" });
    this._tree = el("div", { className: "tree" });
    const walk = (step, label, mdi) =>
      el(
        "button",
        { type: "button", title: label, "aria-label": label, onclick: () => this._walk(step) },
        el("ha-icon", { icon: mdi }),
      );
    this._doing = el("p", { role: "status" });
    this._steps = [walk(-1, "Test the one before", "mdi:chevron-left"), walk(1, "Test the next one", "mdi:chevron-right")];
    this._pattern = el(
      "select",
      { "aria-label": "Test pattern", onchange: () => this._restyle({ pattern: this._pattern.value }) },
      ...Object.entries(TEST_PATTERNS).map(([value, label]) => el("option", { value }, label)),
    );
    this._percent = el("output");
    this._brightness = el("input", {
      type: "range",
      min: 5,
      max: 100,
      step: 5,
      "aria-label": "Test brightness",
      oninput: () => setText(this._percent, `${this._brightness.value}%`),
      onchange: () => this._restyle({ brightness: Number(this._brightness.value) }),
    });
    this._bar = el(
      "div",
      { className: "bar", hidden: true },
      this._doing,
      el("div", { className: "look" }, this._pattern, el("label", {}, this._brightness, this._percent)),
      (this._walkBox = el(
        "div",
        { className: "walk" },
        ...this._steps,
        el("button", { type: "button", onclick: () => this._send("stop") }, "Stop test"),
      )),
    );
    this.attachShadow({ mode: "open" }).append(
      el("style", {}, PORTS_STYLE),
      el(
        "ha-card",
        {},
        el(
          "header",
          {},
          el("div", {}, this._title, this._totals),
          (this._find = el("div", { className: "find" }, this._search, this._all, this._map)),
          this._paper,
        ),
        this._note,
        this._tree,
        this._bar,
      ),
    );
    if (this.isConnected) this._observer?.observe(this._tree);
  }

  _number(value) {
    return value.toLocaleString(this._hass?.locale?.language);
  }

  _pixels(value) {
    return `${this._number(value)} ${value === 1 ? "pixel" : "pixels"}`;
  }

  /**
   * All controllers. Those of other makers look the same here, only that nothing
   * can be tested or turned off on them. FPP just reads what they tell.
   */
  _everything() {
    if (!this._controllers) return [];
    const others = (this._others ?? []).map((other) => ({
      other,
      entry_id: `board/${other.key}`,
      device_id: other.device_id,
      name: other.name,
      board: other.model,
      online: other.now?.there === true,
      groups: other.groups,
      changes: other.changes,
      off: [],
    }));
    return [...this._controllers, ...others];
  }

  /** The chosen controllers, by name. */
  _chosen() {
    const wanted = list(this._config.controllers);
    return this._everything()
      // Some tell nothing about their ports, so only show them to who asks.
      .filter(({ other, groups, device_id: id }) => !other || groups || wanted.includes(id))
      .filter(({ device_id: id }) => !wanted.length || wanted.includes(id))
      .map((controller) => {
        const device = this._hass?.devices?.[controller.device_id];
        return { ...controller, name: device?.name_by_user || device?.name || controller.name };
      })
      .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
  }

  _show() {
    if (!this._config || !this._tree) return;
    setText(this._title, this._config.name || "Ports and props");
    const controllers = this._chosen();
    const ports = controllers.flatMap(({ groups }) => groups ?? []).flatMap((group) => group.ports);
    // Strings can be on several controllers, also on ones that this card leaves out.
    this._wholes = findWholes(this._everything());
    const strings = ports.flatMap(({ props }) => props).map(({ name }) => stringOf(name)?.whole);
    const props = strings.filter((whole) => !whole).length + new Set(strings.filter(Boolean)).size;
    const count = (number, one, many) => `${this._number(number)} ${number === 1 ? one : many}`;
    this._counts = ports.length
      ? [
          count(controllers.length, "controller", "controllers"),
          count(ports.length, "port", "ports"),
          count(props, "prop", "props"),
          this._pixels(sum(ports, portPixels)),
        ].join(", ")
      : "";
    const most = this._most(ports);
    if (most) this._counts += `. With everything white, they could draw ${most}`;
    setHidden(this._find, !ports.length);
    if (!ports.length) setHidden(this._paper, true);

    const words = this._search.value.trim().toLowerCase();
    this._lines = []; // What changes while you look at it
    this._counting = [];
    this._supplied = []; // What says so when it has no power
    this._shown = controllers.map((controller) => this._controller(controller, words)).filter(Boolean);
    const groups = this._buildGroups(words);
    if (groups) this._shown.push(groups);
    this._arrange(true);
    let note = this._error ?? "";
    if (!note && this._controllers && !controllers.length) note = "No controllers found.";
    if (!note && words && !this._shown.length) note = `Nothing is called “${this._search.value.trim()}”.`;
    setText(this._note, note);
    setHidden(this._note, !note);
    this._all.disabled = Boolean(words);
    setText(this._all, this._anyOpen() ? "Close all" : "Open all");
    this._live();
  }

  /**
   * As many columns as there is room for. With more columns than controllers,
   * the longest ones get several. With fewer, they go below each other.
   */
  _arrange(changed = false) {
    const shown = this._shown ?? [];
    const width = this._width ?? this._tree.clientWidth;
    const room = Math.max(1, Math.floor((width + PORTS_GAP) / (PORTS_COLUMN + PORTS_GAP)));
    const rows = shown.map((branch) => (branch.open ? branch.querySelectorAll("li, .group[open] > summary").length : 0));
    let columns = room;
    const spans = shown.map(() => 1);
    if (room >= shown.length) {
      columns = shown.length;
      while (columns < room) {
        const heights = rows.map((count, index) => count / spans[index]);
        const longest = heights.indexOf(Math.max(...heights));
        if (!(heights[longest] > 12)) break;
        spans[longest] += 1;
        columns += 1;
      }
    }
    const key = JSON.stringify([columns, spans, rows]);
    if (!changed && key === this._arrangement) return;
    this._arrangement = key;
    const focused = this.shadowRoot.activeElement;
    this._tree.style.setProperty("--columns", Math.max(columns, 1));
    shown.forEach((branch, index) => {
      branch.style.setProperty("--span", spans[index]);
      branch.style.gridColumn = columns < shown.length ? "" : `span ${spans[index]}`;
    });
    if (columns >= shown.length) {
      this._tree.replaceChildren(...shown);
    } else {
      const places = spread(rows.map((count) => count * 30 + 60), columns);
      this._tree.replaceChildren(
        ...Array.from({ length: columns }, (_, column) =>
          el("div", { className: "column" }, ...shown.filter((_branch, index) => places[index] === column)),
        ),
      );
    }
    if (focused !== this.shadowRoot.activeElement) focused?.focus({ preventScroll: true });
  }

  _controller(controller, words) {
    const { entry_id: id, groups, online, other } = controller;
    const total = sum(groups ?? [], groupPixels);
    const found = (groups ?? [])
      .map((group) => ({
        group,
        ports: group.ports.map((port) => this._port(controller, port, words)).filter(Boolean),
      }))
      .filter(({ ports }) => ports.length);
    if (words && !found.length) return undefined;
    let note;
    if (!groups) note = other ? "It did not tell what is plugged in where." : "Not seen yet. Its ports appear the next time it is on.";
    else if (!groups.length) note = other ? "Nothing is set up on its ports." : "No pixel ports are set up in FPP.";
    else if (!online) note = " "; // Why is in _live.
    // A board without receivers needs no level in between.
    const [only] = groups?.length === 1 ? groups : [];
    const plain = only && only.receiver === null && !only.title;
    const about = note ? el("p", {}, note) : "";
    if (note === " ") this._supplied.push({ controller, node: about });
    const supply = (group) => {
      if (group.receiver === null) return "";
      const node = el("p", { className: "supply", hidden: true });
      this._supplied.push({ controller, group, node });
      return node;
    };
    return this._branch(
      "controller",
      id,
      words,
      [controller.name, [controller.board, this._upTo(groups?.flatMap(({ ports }) => ports))].filter(Boolean).join(", ")],
      groups?.length ? this._pixels(total) : "",
      groups?.length && { controller, ports: [], inside: groups.flatMap(({ ports }) => ports), name: controller.name },
      about,
      this._buildChanges(controller),
      groups?.length && !other ? this._buildCount(controller) : "",
      el(
        "div",
        { className: "inside" },
        ...found.map(({ group, ports }) =>
          plain
            ? el("ul", { className: "ports" }, ...ports)
            : this._branch(
                "group",
                `${id}/${group.first ?? group.title ?? ""}/${group.receiver ?? ""}`,
                words,
                this._groupName(group, this._upTo(group.ports)),
                this._pixels(groupPixels(group)),
                {
                  controller,
                  group,
                  ports: group.ports.map(({ name }) => name),
                  inside: group.ports,
                  name: `${this._groupName(group)[0]} of ${controller.name}`,
                },
                supply(group),
                el("ul", { className: "ports" }, ...ports),
              ),
        ),
      ),
    );
  }

  _groupName({ title, receiver, first, last, kind }, most) {
    if (receiver === null) return [title || "On the board", most];
    const name = receiver ? `Receiver ${receiver}` : "Receiver";
    return [`${name}, ports ${first}–${last}`, [title, kind, most].filter(Boolean).join(", ")];
  }

  // What ports could draw with everything white: an estimate from the pixels and
  // the brightness that they are set up with

  /** In amperes, or nothing while the brightness is not known. */
  _full(ports) {
    if (this._config.estimate === false || !ports?.length) return undefined;
    if (ports.some(({ light }) => !Number.isFinite(light))) return undefined;
    return (sum(ports, ({ light }) => light) * (this._config.pixel_ma ?? PIXEL_MA)) / 1000;
  }

  _most(ports) {
    const full = this._full(ports);
    if (!full) return "";
    const digits = full < 9.95 ? 1 : 0;
    return `${full.toLocaleString(this._hass?.locale?.language, { minimumFractionDigits: digits, maximumFractionDigits: digits })}\u00a0A`;
  }

  _upTo(ports) {
    const most = this._most(ports);
    return most && `up to ${most}`;
  }

  /** What a port could draw, and whether its fuse takes that. */
  _buildMost(port) {
    const text = this._upTo([port]);
    if (!text) return "";
    const fuse = this._config.fuse ?? PORT_FUSE;
    const tight = fuse > 0 && this._full([port]) > fuse;
    return el(
      "small",
      {
        className: tight ? "most tight" : "most",
        title: tight
          ? `With everything white, more than a fuse of ${fuse} A takes. Few shows do that.`
          : "With everything white, by its pixels and their brightness",
      },
      text,
    );
  }

  // What changed after an upload from xLights

  _buildChanges({ changes, device_id: device, other }) {
    if (!changes) return "";
    const when = changes.at
      ? new Date(changes.at * 1000).toLocaleString(this._hass?.locale?.language, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })
      : "";
    const done = el(
      "button",
      {
        type: "button",
        title: "The wires are right now",
        onclick: () => {
          done.disabled = true;
          this._send("accept", undefined, { device_id: other?.player ?? device, board: other?.key ?? "" });
        },
      },
      "Done",
    );
    return el(
      "div",
      { className: "changes" },
      el("div", {}, el("p", {}, `The setup changed${when ? ` on ${when}` : ""}. Look at these wires:`), this._config.controls === false ? "" : done),
      el("ul", {}, ...changes.lines.map((line) => el("li", {}, line)), ...(changes.more ? [el("li", {}, `And ${changes.more} more`)] : [])),
    );
  }

  // Groups of props from xLights, which can be on several controllers

  _buildGroups(words) {
    const known = new Map();
    for (const group of (this._controllers ?? []).flatMap(({ model_groups: groups }) => groups ?? [])) {
      const { members = 0 } = known.get(group.name) ?? {};
      known.set(group.name, { ...group, members: Math.max(members, group.members) });
    }
    const groups = [...known.values()]
      .filter(({ label }) => !words || label.toLowerCase().includes(words))
      .sort((a, b) => a.label.localeCompare(b.label, undefined, { numeric: true }));
    if (!groups.length || this._config.controls === false) return undefined;
    return this._branch(
      "controller",
      "groups",
      words,
      ["Groups from xLights", `${this._number(groups.length)} to test`],
      "",
      undefined,
      el(
        "div",
        { className: "inside" },
        el(
          "ul",
          { className: "ports groups" },
          ...groups.map(({ name, label, members }) => {
            const line = { kind: "set", set: name, name: label };
            line.test = el(
              "button",
              { type: "button", onclick: () => this._test(line) },
              el("ha-icon"),
            );
            this._lines.push(line);
            return el(
              "li",
              { className: "port" },
              el(
                "div",
                { className: "line" },
                el("span", {}, ...marked(label, words)),
                el("span", { className: "pixels" }, `${this._number(members)} ${members === 1 ? "prop" : "props"}`),
                el("span", { className: "buttons" }, line.test, el("i")),
              ),
            );
          }),
        ),
      ),
    );
  }

  // On paper, or for a spreadsheet

  /** Every prop with its place. */
  _table() {
    return this._chosen().flatMap((controller) =>
      (controller.groups ?? []).map((group) => ({
        controller,
        place: group.receiver === null ? (group.title ?? "") : this._groupName(group).filter(Boolean).join(", "),
        ports: group.ports.map((port) => ({
          ...port,
          pixels: portPixels(port),
          most: this._most([port]),
          full: this._full([port]),
          props: port.props.map((prop) => ({ ...prop, called: sayProp(prop.name) })),
        })),
      })),
    );
  }

  _print() {
    const text = (value) => String(value ?? "").replace(/[&<>"]/g, (sign) => `&#${sign.charCodeAt(0)};`);
    const title = this._config.name || "Ports and props";
    const today = new Date().toLocaleDateString(this._hass?.locale?.language, { year: "numeric", month: "long", day: "numeric" });
    const controllers = new Map();
    for (const group of this._table()) controllers.set(group.controller, [...(controllers.get(group.controller) ?? []), group]);
    const estimate = this._config.estimate !== false;
    const body = [...controllers]
      .map(([controller, groups]) => {
        const rows = groups
          .map(
            ({ place, ports }) =>
              `<tbody>${place ? `<tr class="place"><th colspan="5">${text(place)}</th></tr>` : ""}</tbody>` +
              ports
                .map(
                  ({ name, label, props, pixels, most }) =>
                    `<tbody>${props
                      .map(
                        (prop, index) =>
                          `<tr>${
                            index ? "<td></td><td></td>" : `<td class="box"><i></i></td><td class="port">${text(name)}${label ? ` <small>${text(label)}</small>` : ""}</td>`
                          }<td>${text(prop.called)}</td><td class="number">${text(this._number(prop.pixels))}</td><td class="number">${
                            index ? "" : text([props.length > 1 ? this._number(pixels) : "", most].filter(Boolean).join(", "))
                          }</td></tr>`,
                      )
                      .join("")}</tbody>`,
                )
                .join(""),
          )
          .join("");
        return `<section><h2>${text(controller.name)}${controller.board ? ` <small>${text(controller.board)}</small>` : ""}</h2><table><thead><tr><th></th><th>Port</th><th>Prop</th><th class="number">Pixels</th><th class="number">Port in all</th></tr></thead>${rows}</table></section>`;
      })
      .join("");
    const page = `<!doctype html><html><head><meta charset="utf-8"><title>${text(title)}</title><style>${PAPER_STYLE}</style></head><body><header><h1>${text(title)}</h1><p>${text(today)}. ${text(this._counts)}.</p></header>${body}${
      estimate ? "<footer>Amperes are an estimate for everything white, at the brightness that is set up.</footer>" : ""
    }</body></html>`;
    this._frame?.remove();
    const frame = (this._frame = el("iframe", { title: "", "aria-hidden": "true", tabIndex: -1, srcdoc: page }));
    frame.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0;visibility:hidden";
    frame.addEventListener("load", () => {
      frame.contentWindow.focus();
      frame.contentWindow.print();
    });
    this.shadowRoot.append(frame);
  }

  _saveTable() {
    const cell = (value) => {
      let text = String(value ?? "");
      // Spreadsheets run what begins like this.
      if (typeof value === "string" && /^[=+\-@\t\r]/.test(text)) text = `'${text}`;
      return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
    };
    const rows = [["Controller", "Board", "Receiver", "Port", "Label", "Prop", "Pixels", "Pixels of the port", "Most amperes of the port"]];
    for (const { controller, place, ports } of this._table()) {
      for (const { name, label, props, pixels, full } of ports) {
        props.forEach((prop, index) =>
          rows.push([
            controller.name,
            controller.board,
            place,
            name,
            label,
            prop.called,
            prop.pixels,
            // Once for each port, so that the columns can be added up
            index ? "" : pixels,
            index || full === undefined ? "" : Math.round(full * 10) / 10,
          ]),
        );
      }
    }
    // With a mark at the beginning, Excel reads names with other letters right.
    const file = new Blob([`\ufeff${rows.map((row) => row.map(cell).join(",")).join("\r\n")}\r\n`], { type: "text/csv" });
    const url = URL.createObjectURL(file);
    const link = el("a", { href: url, download: "ports-and-props.csv" });
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  }

  /** Something that opens and closes. While searching, all is open. */
  _branch(kind, key, words, [name, more], pixels, target, ...children) {
    const amps = this._buildAmps(kind === "controller" ? name : undefined);
    const buttons = target ? this._buttons({ kind, amps, ...target }) : "";
    const branch = el(
      "details",
      { className: kind, open: Boolean(words) || !this._closed.has(key) },
      el(
        "summary",
        {},
        el("span", {}, name, more ? el("small", {}, more) : ""),
        amps,
        el("span", { className: "pixels" }, pixels),
        buttons,
      ),
      ...children,
    );
    branch.dataset.key = key;
    branch.addEventListener("toggle", () => {
      if (!branch.isConnected || this._search.value.trim()) return;
      if (branch.open === !this._closed.has(key)) return;
      if (branch.open) this._closed.delete(key);
      else this._closed.add(key);
      this._remember();
      setText(this._all, this._anyOpen() ? "Close all" : "Open all");
      this._arrange();
    });
    return branch;
  }

  _port(controller, port, words) {
    const { name, label, props } = port;
    const title = `Port ${name}`;
    // "45", "port 45" and "45a" find the port, anything else its props.
    const wanted = words.replace(/^port\s*/, "");
    const names = [name, name.replace(/[A-F]$/, ""), label ?? ""].map((text) => text.toLowerCase());
    const whole = !words || (wanted && names.includes(wanted));
    const shown = props
      .map((prop, index) => ({ ...prop, index }))
      .filter((prop) => whole || prop.name?.toLowerCase().includes(words));
    if (!shown.length) return undefined;
    const text = (prop) => {
      const string = stringOf(prop.name);
      const all = string && this._wholes.get(string.whole);
      const called = (all ? string.whole : prop.name) || "No name";
      const parts = [el("span", {}, ...marked(called, whole ? "" : words))];
      if (all?.strings > 1) {
        let more = `string ${string.number} of ${all.strings}`;
        if (string.number === all.first) more += `, ${this._pixels(all.pixels)} in all`;
        parts.push(el("small", {}, more));
      }
      return el("span", { className: "prop" }, ...parts);
    };
    const pixels = (value) => el("span", { className: "pixels" }, this._number(value));
    const line = (what, first, ...rest) => {
      const node = el("div", { className: "line" }, first, ...rest);
      node.append(this._buttons({ controller, ports: [name], inside: [port], line: node, ...what }));
      return node;
    };
    const amps = this._buildAmps(`${title} of ${controller.name}`);
    const found = this._buildFound(controller, name);
    const low = this._buildLow(controller, name);
    return el(
      "li",
      { className: "port" },
      line(
        { kind: "port", amps, found, low, name: `${title} of ${controller.name}` },
        el("span", {}, el("span", {}, title), label ? el("small", {}, ` ${label}`) : "", this._buildMost(port)),
        amps,
        pixels(portPixels(port)),
      ),
      found.node,
      low.node,
      el(
        "ul",
        { className: "props" },
        ...shown.map((prop) =>
          el(
            "li",
            {},
            line({ kind: "prop", prop: prop.index, name: sayProp(prop.name) }, text(prop), pixels(prop.pixels)),
          ),
        ),
      ),
    );
  }

  /** A current, which opens its graph. That of a receiver is not measured. */
  _buildAmps(name) {
    if (!name) return el("span", { className: "amps" });
    const amps = el("button", {
      className: "amps",
      type: "button",
      title: `Show the current of ${name} over time`,
      onclick: (event) => {
        event.preventDefault(); // It can be on a title that opens and closes.
        openEntity(this, amps.dataset.entity);
      },
    });
    return amps;
  }

  /** A port that draws less than usual. */
  _buildLow(controller, port) {
    const text = el("p");
    const button = el(
      "button",
      {
        type: "button",
        title: "Take what it draws from now on for the usual",
        onclick: () => this._send("usual", undefined, { entry_id: controller.entry_id, port }),
      },
      "This is fine",
    );
    const node = el("div", { className: "found bad", hidden: true }, text, this._config.controls === false ? "" : button);
    return { node, text, button };
  }

  // Counting the pixels that respond

  _buildCount(controller) {
    const text = el("p", { role: "status" });
    const button = el("button", { type: "button" });
    const node = el("div", { className: "count" }, text, this._config.controls === false ? "" : button);
    const row = { controller, node, text, button };
    button.addEventListener("click", () =>
      row.running ? this._send("stop") : this._send("count", undefined, { entry_id: controller.entry_id }),
    );
    this._counting.push(row);
    return node;
  }

  /** What the last count found on a port. */
  _buildFound(controller, port) {
    const text = el("p");
    const button = el("button", { type: "button" });
    const node = el("div", { className: "found", hidden: true }, text, this._config.controls === false ? "" : button);
    const found = { node, text, button };
    button.addEventListener("click", () =>
      this._send("normal", undefined, { entry_id: controller.entry_id, port, normal: !found.normal }),
    );
    return found;
  }

  _updateCount(row, { count, online }) {
    const { can = 0, running, at, took, note, counted = 0, bad = 0 } = count ?? {};
    row.running = Boolean(running);
    setHidden(row.node, !(can && online) && !counted);
    const minutes = (seconds) => {
      const value = Math.max(1, Math.round(seconds / 60));
      return `${value} ${value === 1 ? "minute" : "minutes"}`;
    };
    const ports = (number) => `${number} ${number === 1 ? "port" : "ports"}`;
    let text;
    if (running) {
      const passed = Date.now() / 1000 - running;
      text = passed < 60 ? "Counting pixels" : `Counting pixels for ${minutes(passed)}`;
      text += took ? `. Last time, it took ${minutes(took)}.` : `. This can take several minutes.`;
    } else if (counted) {
      const when = new Date(at * 1000).toLocaleString(this._hass.locale?.language, {
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
      });
      text = bad
        ? `Pixels do not match on ${bad} of ${ports(counted)}, ${when}.`
        : `All pixels respond on ${ports(counted)}, ${when}.`;
    } else {
      text = `Check whether all pixels respond, on ${ports(can)}. This takes minutes, and lights come on.`;
    }
    if (note && !running) text = counted ? `${note} Last result: ${text}` : note;
    setText(row.text, text);
    row.text.classList.toggle("bad", bad > 0 && !running);
    setText(row.button, running ? "Stop" : "Check pixels");
    setHidden(row.button, !online || !can);
  }

  _updateFound(found, result) {
    setHidden(found.node, !result);
    if (!result) return;
    found.normal = result.normal;
    found.node.classList.toggle("bad", !result.fine);
    setText(found.text, result.normal ? `${result.text} You said that this is normal.` : result.text);
    setText(found.button, result.normal ? "Not normal" : "This is normal");
  }

  // Testing and turning off

  /** The buttons at the end of a line. Without them, the card is only a map. */
  _buttons(line) {
    this._lines.push(line);
    if (this._config.controls === false || line.controller.other) return "";
    const button = (onclick) =>
      el(
        "button",
        {
          type: "button",
          onclick: (event) => {
            event.preventDefault(); // It can be on a title that opens and closes.
            onclick();
          },
        },
        el("ha-icon"),
      );
    line.test = button(() => this._test(line));
    if (line.kind === "port" || line.kind === "prop") line.power = button(() => this._turn(line));
    return el("span", { className: "buttons" }, line.test, line.power ?? el("i"));
  }

  _state(controller, name) {
    return this._hass?.states[this._devices?.get(controller.device_id)?.ids[name]];
  }

  /** What the board measures on its ports, by their names. */
  _measured(controller) {
    if (controller.other) return this._told(controller.other);
    const amps = new Map();
    const ids = new Map();
    for (const id of this._devices?.get(controller.device_id)?.ports ?? []) {
      const state = this._hass.states[id];
      if (!id.startsWith("sensor.") || missing(state)) continue;
      const parts = state.attributes.unit_of_measurement === "mA" ? 1000 : 1;
      amps.set(state.attributes.port, Number(state.state) / parts);
      ids.set(state.attributes.port, id);
    }
    const tripped = this._state(controller, "binary_sensor.port_fuses")?.attributes.tripped_ports ?? [];
    // With one smart receiver, FPP names its ports without the letter.
    const names = ({ name }) => [`Port ${name}`, `Port ${name.replace(/A$/, "")}`];
    return {
      amps: (port) => names(port).map((name) => amps.get(name)).find(Number.isFinite),
      id: (port) => names(port).map((name) => ids.get(name)).find(Boolean),
      tripped: (port) => names(port).some((name) => tripped.includes(name)),
    };
  }

  /** What a controller of another maker tells about its ports. */
  _told({ now }) {
    const ports = new Map((now?.ports ?? []).map((port) => [port.name, port]));
    const words = { blown: "Fuse blown", unpowered: "No power", off: "Off" };
    return {
      amps: ({ name }) => (ports.get(name)?.milliamps ?? NaN) / 1000,
      id: ({ name }) => ports.get(name)?.entity,
      tripped: () => false,
      word: ({ name }) => words[ports.get(name)?.fuse],
      bad: ({ name }) => ["blown", "unpowered"].includes(ports.get(name)?.fuse),
      // Only some kinds of receivers answer.
      silent: (inside) => inside.length > 0 && inside.every(({ name }) => ports.get(name)?.there === false),
    };
  }

  /** Bring everything up to date that is not about the setup. */
  _live() {
    if (!this._lines || !this._hass) return;
    const now = new Map(this._everything().map((item) => [item.entry_id, item]));
    const measured = new Map();
    let off = 0;
    for (const row of this._counting) {
      const controller = now.get(row.controller.entry_id);
      if (controller) this._updateCount(row, controller);
    }
    for (const { controller: { entry_id: id }, group, node } of this._supplied) {
      const controller = now.get(id);
      if (!controller) continue;
      const outlet = this._outletOff(controller, group);
      if (group) {
        setText(node, outlet ? `${outlet} is off.` : "");
        setHidden(node, !outlet);
        node.classList.toggle("bad", controller.online);
      } else {
        setText(node, `${outlet ? `${outlet} is off` : "Off or not reachable"}. This is how it was set up the last time.`);
      }
    }
    // The minutes go on without news from Home Assistant.
    clearTimeout(this._clock);
    if (this._counting.some(({ running }) => running)) {
      this._clock = setTimeout(() => this.isConnected && this._live(), 15000);
    }
    const all = [...now.values()];
    for (const line of this._lines) {
      if (line.kind === "set") {
        // Some of its props may be on a controller that is off.
        line.now = { online: all.some(({ online, other }) => online && !other) };
        line.on = all.some(({ testing, test }) => testing && test?.group === line.set);
        this._dress(line.test, {
          icon: line.on ? "mdi:lightbulb-on" : "mdi:lightbulb-outline",
          label: line.on ? `Stop testing ${line.name}` : `Test ${line.name}`,
          disabled: !line.now.online || this._busy === line,
          testing: line.on,
        });
        continue;
      }
      const controller = now.get(line.controller.entry_id);
      if (!controller) continue;
      const { online, test, testing } = controller;
      if (!measured.has(controller)) measured.set(controller, this._measured(controller));
      const ports = measured.get(controller);
      line.now = controller;
      const counting = Boolean(controller.count?.running);
      if (line.found) this._updateFound(line.found, controller.count?.ports?.[line.ports[0]]);

      if (line.low) {
        const percent = controller.low?.[line.ports[0]];
        setHidden(line.low.node, !percent);
        setText(line.low.text, percent ? `Draws ${percent}% less than usual. A part of it may be dark.` : "");
        line.low.button.disabled = !online;
      }

      const dark = (port, index) => controller.off.some(([name, at]) => name === port && at === index);
      const { kind, inside } = line;
      line.off =
        kind === "prop"
          ? dark(line.ports[0], line.prop)
          : kind === "port" && inside[0].props.every((_prop, index) => dark(inside[0].name, index));
      if (kind === "prop" && line.off) off += 1;
      line.line?.classList.toggle("off", line.off);

      line.tripped = kind === "port" && ports.tripped(inside[0]);
      if (line.amps) {
        const known = inside.map(ports.amps).filter(Number.isFinite);
        const total = sum(known, (value) => value);
        // Receivers do not measure anything, but may have an outlet.
        const dead = Boolean(line.group?.receiver != null && online && this._outletOff(controller, line.group));
        const text = known.length && online ? this._ampere(total) : "";
        const silent = Boolean(online && line.group?.receiver && ports.silent?.(inside));
        const word = kind === "port" && online ? ports.word?.(inside[0]) : undefined;
        const bad = kind === "port" && online && Boolean(ports.bad?.(inside[0]));
        setText(line.amps, line.tripped ? "Fuse tripped" : dead ? "No power" : silent ? "No answer" : (word ?? text));
        line.amps.classList.toggle("bad", line.tripped || dead || silent || bad);
        if (line.amps.localName === "button") {
          const entity =
            kind === "controller"
              ? (controller.other?.total ?? this._devices?.get(controller.device_id)?.ids["sensor.total_current"])
              : ports.id(inside[0]);
          line.amps.dataset.entity = entity ?? "";
          line.amps.disabled = !entity || !line.amps.textContent;
        }
        line.amps.classList.toggle("some", total >= 0.005);
      }

      if (!line.test) continue;
      line.on =
        testing &&
        !counting &&
        !test?.group &&
        (test
          ? (test.prop ?? null) === (line.prop ?? null) && test.ports.join() === line.ports.join()
          : kind === "controller");
      const busy = this._busy === line;
      this._dress(line.test, {
        icon: line.on ? "mdi:lightbulb-on" : "mdi:lightbulb-outline",
        label: line.on ? `Stop testing ${line.name}` : `Test ${line.name}`,
        disabled: !online || busy || counting,
        testing: line.on,
      });
      if (line.power) {
        this._dress(line.power, {
          icon: "mdi:power",
          label: line.tripped
            ? `Reset the fuse of ${line.name}`
            : `Turn ${line.name} ${line.off ? "on" : "off"}`,
          disabled: !online || busy || counting,
          off: line.off || line.tripped,
        });
        line.power.setAttribute("aria-pressed", String(!line.off));
      }
    }
    setText(this._totals, this._counts + (off ? `. ${this._number(off)} turned off` : ""));
    this._updateBar();
  }

  _dress(button, { icon, label, disabled, testing = false, off = false }) {
    const picture = button.firstChild;
    if (picture.getAttribute("icon") !== icon) picture.setAttribute("icon", icon);
    if (button.title !== label) {
      button.title = label;
      button.setAttribute("aria-label", label);
    }
    button.disabled = disabled;
    button.classList.toggle("testing", testing);
    button.classList.toggle("off", off);
  }

  _ampere(value) {
    const digits = { minimumFractionDigits: 2, maximumFractionDigits: 2 };
    return `${value.toLocaleString(this._hass.locale?.language, digits)}\u00a0A`;
  }

  /** What is tested now, and how it looks. */
  _updateBar() {
    const on = this._lines.filter((line) => line.on);
    const elsewhere = !on.length && this._chosen().find(({ testing, count }) => testing && !count?.running);
    this._tested = on[0];
    let text = this._message ?? "";
    if (!text && on.length) text = `Testing ${on.map(({ name }) => name).join(" and ")}`;
    if (!text && elsewhere) text = `Testing lights of ${elsewhere.name}`;
    setText(this._doing, text);
    setHidden(this._bar, !text);
    const running = on.length > 0 || Boolean(elsewhere);
    setHidden(this._walkBox, !running);
    for (const step of this._steps) step.disabled = !on.length || Boolean(this._busy);
    this._pattern.value = this._look.pattern;
    if (this.shadowRoot.activeElement !== this._brightness) this._brightness.value = this._look.brightness;
    setText(this._percent, `${this._brightness.value}%`);
  }

  _say(message, seconds = 6) {
    this._message = message;
    clearTimeout(this._quiet);
    this._quiet = setTimeout(() => {
      this._message = undefined;
      this._sure = undefined;
      this._updateBar();
    }, seconds * 1000);
    this._updateBar();
  }

  async _send(kind, line, data = {}) {
    this._busy = line;
    this._message = undefined;
    this._live();
    try {
      await this._hass.callWS({ type: `${PLATFORM}/wiring/${kind}`, ...data });
    } catch (error) {
      this._say(error?.message || "The controller did not answer.", 10);
    }
    this._busy = undefined;
    this._live();
  }

  _isRunning() {
    return [...(this._devices?.values() ?? [])].some(({ ids }) =>
      ["playing", "paused"].includes(this._hass.states[ids["media_player.player"]]?.state),
    );
  }

  _test(line) {
    if (line.on) return this._send("stop");
    // Visitors would see it.
    if (this._isRunning() && !this._tested && this._sure !== line) {
      this._say("A show is running, and visitors would see the test. Press again to test anyway.");
      this._sure = line;
      return undefined;
    }
    this._sure = undefined;
    return this._start(line);
  }

  _start(line) {
    if (line.kind === "set") return this._send("test_group", line, { group: line.set, ...this._look });
    return this._send("test", line, {
      entry_id: line.controller.entry_id,
      ports: line.ports,
      prop: line.prop ?? null,
      ...this._look,
    });
  }

  /** Test the next one of the same kind that is shown. */
  _walk(step) {
    const line = this._tested;
    if (!line) return;
    const same = this._lines.filter(({ kind, now, test }) => kind === line.kind && now?.online && test);
    const next = same[(same.indexOf(line) + step + same.length) % same.length];
    next.test.scrollIntoView({ block: "center", behavior: "smooth" });
    this._start(next);
  }

  /** Another pattern or brightness, also for the test that runs. */
  _restyle(look) {
    Object.assign(this._look, look);
    this._remember();
    if (this._tested) this._start(this._tested);
    else this._updateBar();
  }

  _turn(line) {
    const { controller, ports, prop, off, tripped } = line;
    if (!off && !tripped && this._isRunning() && this._sure !== line.power) {
      this._say(`A show is running. Press again to turn ${line.name} off.`);
      this._sure = line.power;
      return undefined;
    }
    this._sure = undefined;
    return this._send("turn", line, {
      entry_id: controller.entry_id,
      port: ports[0],
      prop: prop ?? null,
      on: Boolean(off || tripped),
    });
  }

  // What this browser remembers

  _anyOpen() {
    return this._shown.some((branch) => branch.open);
  }

  /** Close the controllers, or open everything. */
  _toggleAll() {
    const keys = this._shown.map((branch) => branch.dataset.key);
    this._closed = this._anyOpen() ? new Set([...this._closed, ...keys]) : new Set();
    this._remember();
    this._show();
  }

  _recall() {
    const known = recall(this._memory, this._config);
    return Array.isArray(known) ? { closed: known } : known;
  }

  _remember() {
    remember(this._memory, this._config, { closed: [...this._closed], look: this._look, groups: true });
  }
}

/** A name with the part that was searched for. */
function marked(name, words) {
  const at = words ? name.toLowerCase().indexOf(words) : -1;
  if (at < 0) return [name];
  const end = at + words.length;
  return [name.slice(0, at), el("mark", {}, name.slice(at, end)), name.slice(end)];
}

const PORTS_USUAL = { controls: true, estimate: true, pixel_ma: PIXEL_MA, fuse: PORT_FUSE };

/** The settings of the card with the ports. */
class FppPortsCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = config;
    this._update();
  }

  set hass(hass) {
    this._hass = hass;
    this._update();
  }

  _update() {
    if (!this._config || !this._hass) return;
    if (!this._form) {
      this._form = el("ha-form");
      Object.assign(this._form, {
        schema: [
          { name: "name", selector: { text: {} } },
          {
            name: "controllers",
            selector: { device: { multiple: true, filter: { integration: PLATFORM } } },
          },
          { name: "controls", selector: { boolean: {} } },
          { name: "estimate", selector: { boolean: {} } },
          { name: "pixel_ma", selector: { number: { min: 1, max: 200, step: 1, mode: "box", unit_of_measurement: "mA" } } },
          { name: "fuse", selector: { number: { min: 0, max: 50, step: 0.5, mode: "box", unit_of_measurement: "A" } } },
        ],
        computeLabel: ({ name }) =>
          ({
            name: "Name",
            controllers: "Controllers",
            controls: "Buttons to test and turn off",
            estimate: "What ports could draw with everything white",
            pixel_ma: "Current of a pixel at full white",
            fuse: "Fuse of a port",
          })[name],
        computeHelper: ({ name }) =>
          ({
            controllers: "Leave empty to show all of them",
            fuse: "Ports that could draw more are marked. 0 for no marks",
          })[name],
      });
      this._form.addEventListener("value-changed", (event) => {
        event.stopPropagation();
        const config = Object.fromEntries(
          Object.entries(event.detail.value).filter(([name, value]) =>
            name in PORTS_USUAL ? value !== undefined && value !== PORTS_USUAL[name] : Array.isArray(value) ? value.length : value,
          ),
        );
        this._config = config;
        this.dispatchEvent(
          new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }),
        );
      });
      this.append(this._form);
    }
    this._form.hass = this._hass;
    this._form.data = { ...PORTS_USUAL, ...this._config };
  }
}

window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === "fpp-card")) {
  window.customCards.push({
    type: "fpp-card",
    name: "Falcon Player",
    description: "Your light show: what plays, controls, controller health and light testing",
    preview: true,
    documentationURL: "https://github.com/pdobrien/FalconPlayer-HA#dashboard-card",
    getEntitySuggestion: (hass, entityId) =>
      hass.entities?.[entityId]?.platform === PLATFORM && entityId.startsWith("media_player.")
        ? { config: { type: "custom:fpp-card", entity: entityId } }
        : null,
  });
  window.customCards.push({
    type: "fpp-ports-card",
    name: "Falcon Player ports",
    description: "What is plugged in where, with pixels and current, and buttons to test each port and prop",
    preview: true,
    documentationURL: "https://github.com/pdobrien/FalconPlayer-HA#ports-card",
  });
}

// While it starts, Home Assistant replaces window.customElements. This file can
// load before that, and an element defined then would be lost. So wait for Home
// Assistant's own element, and look the registry up again afterwards.
customElements.whenDefined("home-assistant").then(() => {
  if (!window.customElements.get("fpp-card")) {
    window.customElements.define("fpp-card-editor", FppCardEditor);
    window.customElements.define("fpp-card", FppCard);
    window.customElements.define("fpp-ports-card-editor", FppPortsCardEditor);
    window.customElements.define("fpp-ports-card", FppPortsCard);
  }
});
