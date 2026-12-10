// The production rig must contact its fixed stool, and leave a held work pose without freezing Idle.
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {test} from 'node:test';

test('six production crew sit without intersections and resume animation after the screen pose', function () {
  const resolver = fileURLToPath(new URL('../tools/crew_node_resolver.mjs', import.meta.url));
  const runner = fileURLToPath(new URL('../tools/crew_rig_check.mjs', import.meta.url));
  const result = spawnSync(process.execPath, ['--no-warnings', '--experimental-loader', resolver, runner], {
    encoding: 'utf8', timeout: 30000,
  });
  assert.equal(result.status, 0, result.stderr || result.error?.message);
  const report = JSON.parse(result.stdout);
  assert.equal(report.people.length, 6);
  for (const person of report.people) {
    assert.equal(person.samples.length, 9);
    assert.equal(person.heldToIdle.passed, true);
  }
});
