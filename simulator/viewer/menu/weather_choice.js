// Free dive's weather choice on the dive-site card, and the launch's scenario command with the optional `weather`
// member (simulator/PROTOCOL.md "情境天候"). Training and story launches never send one: story scenarios carry
// their own weather in their data, training uses the viewer's default clear morning.
// The presets are presentation choices (fx/weather.js), not site measurements.
import { localize } from '../i18n/index.js';

export const STRINGS = localize('menu.weather_choice', {
  label: '天氣',
  sunny: '晴天上午',
  overcast: '陰天',
  dusk: '黃昏',
  night: '夜間',
  rough: '浪大',
  rain: '雨天',
});

export const WEATHER_CHOICES = Object.freeze({
  sunny: Object.freeze({ time_of_day: 'morning', cloud_cover: 0.15, sea_state: 1, rain: 0 }),
  overcast: Object.freeze({ time_of_day: 'day', cloud_cover: 1, sea_state: 1, rain: 0 }),
  dusk: Object.freeze({ time_of_day: 'dusk', cloud_cover: 0.32, sea_state: 1, rain: 0 }),
  night: Object.freeze({ time_of_day: 'night', cloud_cover: 0.3, sea_state: 1, rain: 0 }),
  rough: Object.freeze({ time_of_day: 'day', cloud_cover: 0.62, sea_state: 6, rain: 0 }),
  rain: Object.freeze({ time_of_day: 'day', cloud_cover: 0.91, sea_state: 3, rain: 0.9 }),
});
export const DEFAULT_WEATHER = 'sunny';

/** The chosen preset id, or the default for anything unknown. */
export function weatherChoice(id) {
  return Object.hasOwn(WEATHER_CHOICES, id) ? id : DEFAULT_WEATHER;
}

/** Extra members for the scenario command: `{weather}` on a free dive with `?weather=`, else nothing. */
export function launchWeather(params) {
  if (params.get('freeDive') !== '1' || !params.has('weather')) return {};
  return { weather: { ...WEATHER_CHOICES[weatherChoice(params.get('weather'))] } };
}

/**
 * The scenario command for the site the menu launched (`?scenario=`), once the first world arrives: only the
 * host sends it, and only when the room is not already on that site and seed. Null when nothing is to be sent.
 */
export function launchScenarioCommand(key, world, params, isHost) {
  const seed = Number(params.get('seed') || 42);
  if (!isHost || (world.scenario?.key === key && world.scenario?.seed === seed)) return null;
  return { type: 'scenario', key, seed, ...launchWeather(params) };
}

/** Writes the free-dive weather to a launch URL; other routes drop it. */
export function setLaunchWeather(url, choice) {
  if (choice.route === 'freeDive') url.searchParams.set('weather', weatherChoice(choice.weather));
  else url.searchParams.delete('weather');
}

/** Radio row of weather chips for the free-dive site card. `onChange(id)` after each pick. */
export function createWeatherPicker(choice, onChange = null) {
  const row = document.createElement('div');
  row.className = 'menu-stickers menu-weather';
  row.setAttribute('role', 'radiogroup');
  row.setAttribute('aria-label', STRINGS.label);
  const label = document.createElement('span');
  label.className = 'bp-row-label';
  label.textContent = STRINGS.label;
  row.append(label);
  const buttons = Object.keys(WEATHER_CHOICES).map(function weatherButton(id) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'menu-chip menu-chip-small';
    button.dataset.weather = id;
    button.textContent = STRINGS[id];
    button.addEventListener('click', function pickWeather() {
      choice.weather = id;
      render();
      onChange?.(id);
    });
    return button;
  });
  row.append(...buttons);
  function render() {
    const current = weatherChoice(choice.weather);
    for (const button of buttons) button.setAttribute('aria-pressed', String(button.dataset.weather === current));
  }
  render();
  return { element: row, render };
}
