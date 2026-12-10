// Scenario weather under water (viewer/fx/weather.js) and the free-dive weather choice (viewer/menu/weather_choice.js).
import assert from 'node:assert/strict';
import test from 'node:test';
import {refractedCosine, surfaceTransmission, underwaterWeather, whitecapCover} from '../viewer/fx/weather.js';
import {
  WEATHER_CHOICES, launchScenarioCommand, launchWeather, setLaunchWeather, weatherChoice
} from '../viewer/menu/weather_choice.js';

const KD = [0.45, 0.12, 0.1];
const W = WEATHER_CHOICES;

function green(light) {
  return light.total[1];
}

test('without weather the calibrated underwater rig is kept', function () {
  assert.equal(underwaterWeather(null, 5, KD), null);
  assert.equal(underwaterWeather(undefined, 5, KD), null);
});

test('a clear morning just below the surface is the calibration', function () {
  const light = underwaterWeather(W.sunny, 0, KD);
  for (const channel of light.total) assert.ok(Math.abs(channel - 1) < 0.02, `total ${light.total}`);
  assert.ok(light.focusing > 0.5, 'wave focusing in clear shallow water');
});

test('cloud, dusk, night and rain dim the natural light in that order of strength', function () {
  const at = (name) => underwaterWeather(W[name], 6, KD);
  assert.equal(at('overcast').direct[1], 0, 'no direct sun under full cloud');
  assert.ok(green(at('overcast')) < 0.4 * green(at('sunny')));
  assert.ok(green(at('rain')) < green(at('overcast')));
  assert.ok(green(at('dusk')) < 0.1 * green(at('sunny')));
  assert.deepEqual(at('night').total, [0, 0, 0]);
  assert.ok(at('night').night);
  assert.ok(at('rain').focusing < 0.01, 'rain on the surface washes out the focusing');
  assert.ok(at('rough').focusing < at('sunny').focusing);
});

test('depth: a low sun loses more of each channel with depth than a high one', function () {
  const low = {time_of_day: 'dawn', cloud_cover: 0, sea_state: 1, rain: 0};
  const high = {time_of_day: 'day', cloud_cover: 0, sea_state: 1, rain: 0};
  function ratio(weather, z) {
    return underwaterWeather(weather, z, KD).direct[0] / underwaterWeather(weather, 0, KD).direct[0];
  }
  assert.ok(ratio(low, 15) < ratio(high, 15));
  assert.ok(refractedCosine(3) < refractedCosine(60));
  assert.ok(surfaceTransmission(3) < surfaceTransmission(60));
  const sunny = underwaterWeather(W.sunny, 2, KD);
  const deep = underwaterWeather(W.sunny, 20, KD);
  assert.ok(deep.focusing < 0.2 * sunny.focusing, 'caustics fade with depth');
});

test('breaking seas inject a bubble layer that thins with depth', function () {
  assert.ok(whitecapCover(1) < 0.001);
  assert.ok(whitecapCover(6) > 0.01);
  const shallow = underwaterWeather(W.rough, 1, KD);
  const deep = underwaterWeather(W.rough, 12, KD);
  assert.ok(shallow.bubbles > 0.1);
  assert.ok(deep.bubbles < 0.1 * shallow.bubbles);
  assert.ok(underwaterWeather(W.sunny, 1, KD).bubbles < 0.001);
});

test("Snell's window: a clear sky is darker than the calibration, an overcast one brighter", function () {
  assert.ok(underwaterWeather(W.sunny, 5, KD).window[1] < 0.6);
  assert.ok(underwaterWeather(W.overcast, 5, KD).window[1] > 1);
});

test('only a free dive sends a weather choice with the scenario command', function () {
  assert.deepEqual(launchWeather(new URLSearchParams('scenario=jacket_inspection&weather=dusk')), {});
  assert.deepEqual(launchWeather(new URLSearchParams('freeDive=1')), {});
  assert.deepEqual(launchWeather(new URLSearchParams('freeDive=1&weather=dusk')), {weather: {...W.dusk}});
  assert.deepEqual(launchWeather(new URLSearchParams('freeDive=1&weather=storm')), {weather: {...W.sunny}});
  assert.equal(weatherChoice('rain'), 'rain');
  const url = new URL('http://localhost/?weather=rain');
  setLaunchWeather(url, {route: 'story', weather: 'rain'});
  assert.equal(url.searchParams.has('weather'), false);
  setLaunchWeather(url, {route: 'freeDive'});
  assert.equal(url.searchParams.get('weather'), 'sunny');
});

test('the launched site is requested once by the host, with the free-dive weather', function () {
  const params = new URLSearchParams('scenario=jacket_inspection&seed=42&freeDive=1&weather=night');
  const world = {scenario: {key: 'open_water', seed: 0}};
  assert.deepEqual(launchScenarioCommand('jacket_inspection', world, params, true),
    {type: 'scenario', key: 'jacket_inspection', seed: 42, weather: {...W.night}});
  assert.equal(launchScenarioCommand('jacket_inspection', world, params, false), null);
  assert.equal(launchScenarioCommand('jacket_inspection', {scenario: {key: 'jacket_inspection', seed: 42}}, params,
    true), null);
  const story = new URLSearchParams('scenario=harbor_shallows&mission=campaign');
  assert.deepEqual(launchScenarioCommand('harbor_shallows', world, story, true),
    {type: 'scenario', key: 'harbor_shallows', seed: 42});
});
