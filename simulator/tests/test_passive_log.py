"""Passive capture timing, preservation of missing data, and independent setpoint evidence."""
import io
import json
from pathlib import Path
import tempfile
import unittest

from tools.sysid.import_data import telemetry_control
from tools.sysid.passive import record


class PassiveLogTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'samples.jsonl'
        self.t = 10.0
        self.switches = {'RC_Lock': 'unlock', 'Depth_Keeping': 'ON', 'Rov_Ctrl_Mode': 'A'}
        self.status = {'status': 'ok', 'RC_Switch_Status': self.switches}
        self.nav = {'status': 'ok', 'data': {'rov': {'depth': 2.1, 'yaw': 359},
                                             'dvl': {'velocity_valid': False, 'vx': 0, 'vy': 0}}}
        self.command = {'source': 'synthetic controller log', 'manual_input': False, 'depth_m': 3, 'yaw_deg': 1}
        self.windows = []

    def clock(self):
        return self.t

    def wait(self, duration):
        self.t += duration

    def read_status(self):
        self.wait(.01)
        return self.status

    def read_data(self):
        self.wait(.02)
        return self.nav

    def lookup(self, start, end):
        self.windows.append((start, end))
        return self.command

    def capture(self):
        with self.path.open('w') as output:
            record(self.read_status, self.read_data, output, source='fixture', seconds=.29,
                   clock=self.clock, wait=self.wait)
        return [json.loads(line) for line in self.path.read_text().splitlines()]

    def test_bad_reading_does_not_end_the_capture(self):
        replies = iter([self.nav, {'status': 'ok', 'data': {'rov': {'depth': float('nan'), 'yaw': 1}}},
                        ValueError('truncated reply')])

        def read_data():
            self.wait(.02)
            reply = next(replies)
            if isinstance(reply, Exception):
                raise reply
            return reply

        self.read_data = read_data
        rows = self.capture()
        self.assertEqual(len(rows), 3)
        self.assertNotIn('nonfinite', rows[0]['timing']['get_rov_data'])
        self.assertIsNone(rows[1]['get_rov_data']['data']['rov']['depth'])
        self.assertTrue(rows[1]['timing']['get_rov_data']['nonfinite'])
        self.assertIsNone(rows[2]['get_rov_data'])
        self.assertEqual(rows[2]['timing']['get_rov_data']['error'], 'ValueError')

    def test_independent_targets_and_raw_replies(self):
        rows = self.capture()
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]['status'], self.status)
        self.assertEqual(rows[0]['get_rov_data'], self.nav)
        self.assertNotIn('targets', rows[0])
        with self.assertRaisesRegex(ValueError, 'setpoint'):
            telemetry_control(self.path)
        converted = telemetry_control(self.path, target_lookup=self.lookup)
        self.assertEqual(len(converted), len(rows))
        self.assertEqual(converted[0]['yaw_deg'], 359)
        self.assertEqual(converted[0]['yaw_target_deg'], 1)
        self.assertEqual(converted[0]['depth_m'], 2.1)
        self.assertEqual(converted[0]['depth_target_m'], 3)
        for i, row in enumerate(rows):
            timing = row['timing']
            self.assertAlmostEqual(self.windows[i][0], 10 + i*.1)
            self.assertAlmostEqual(self.windows[i][1], 10 + i*.1 + .03)
            self.assertAlmostEqual(timing['status']['response_s'], timing['get_rov_data']['request_s'])
            self.assertAlmostEqual(row['time_s'], i*.1 + .03)
        replies = [row['timing']['get_rov_data']['response_s'] for row in rows]
        self.assertEqual(self.windows[len(rows):], list(zip(replies, replies[1:])))

    def test_reject_unsupported_commands_between_polls(self):
        self.capture()

        def lookup(start, end):
            if start < 10.08 and end > 10.05:
                return between
            return self.command

        for between in (None, dict(self.command, manual_input=True), dict(self.command, depth_m=4),
                        dict(self.command, yaw_deg=90), dict(self.command, yaw_deg=True)):
            with self.subTest(between=between), self.assertRaisesRegex(ValueError, 'setpoint'):
                telemetry_control(self.path, target_lookup=lookup)

    def test_never_use_incomplete_switches_or_failed_reads(self):
        del self.switches['RC_Lock']
        self.assertIsNone(self.capture()[0]['state']['locked'])
        with self.assertRaises(ValueError):
            telemetry_control(self.path, target_lookup=self.lookup)
        self.switches['RC_Lock'] = 'unlock'
        self.status['status'] = 'error'
        self.assertIsNone(self.capture()[0]['state']['mode'])
        self.status['status'] = 'ok'
        self.nav = {'status': 'error', 'text': 'No data'}
        self.assertEqual(self.capture()[0]['get_rov_data'], self.nav)
        with self.assertRaises(ValueError):
            telemetry_control(self.path, target_lookup=self.lookup)

    def test_reject_unknown_input_and_unpaired_times(self):
        rows = self.capture()
        target = self.command
        for bad in (None, {}, dict(target, manual_input=True), dict(target, manual_input=None),
                    dict(target, source=''), dict(target, depth_m=None), dict(target, yaw_deg=True)):
            self.command = bad
            with self.subTest(target=bad), self.assertRaises(ValueError):
                telemetry_control(self.path, target_lookup=self.lookup)
        self.command = target
        rows[1]['timing']['get_rov_data']['request_s'] = 0
        self.path.write_text(''.join(json.dumps(row)+'\n' for row in rows))
        with self.assertRaises(ValueError):
            telemetry_control(self.path, target_lookup=self.lookup)

    def test_transport_loss_is_not_a_zero_sample(self):
        def timeout():
            self.wait(.15)
            raise TimeoutError()

        output = io.StringIO()
        count = record(self.read_status, timeout, output, source='fixture', seconds=.29,
                       clock=self.clock, wait=self.wait)
        self.assertEqual(count, 2)
        for line in output.getvalue().splitlines():
            row = json.loads(line)
            self.assertEqual(row['timing']['get_rov_data']['error'], 'TimeoutError')
            self.assertIsNone(row['get_rov_data'])


if __name__ == '__main__':
    unittest.main()
