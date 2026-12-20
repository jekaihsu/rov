"""The SDK survey must pause on stale DVL fixes and release control on actual loss."""
import unittest
from unittest.mock import Mock, patch

from tests.test_sdk_sandbox_examples import load_example


class SurveyFeedbackTest(unittest.TestCase):
    def test_coasting_fix_at_the_target_is_not_a_photo_or_a_drive_command(self):
        survey = load_example("pile_photos")
        _, north, east = survey.PILES[0]
        bridge = Mock()
        bridge.sim_time.return_value = 1.0
        states = iter(("coasting", "lost"))
        commands = []

        def sdk(owner, method, *args):
            if method == "get_rov_data":
                state = next(states)
                dvl = dict(lock=state, position_valid=state != "lost", x=north-2, y=east, vx=0.3, vy=0.)
                return {"status": "ok", "data": {"dvl": dvl, "rov": {"yaw": 0.0}}}
            commands.append((method, args))
            return {"status": "ok"}

        bridge.sdk.side_effect = sdk
        status = {"RC_Switch_Status": {"Rov_Operation_Mode": "ROV_USA"}}
        with patch.object(survey, "get_status", return_value=status):
            with self.assertRaisesRegex(RuntimeError, "DVL position unavailable"):
                survey.run(bridge, timeout=5.)
        self.assertNotIn("take_photo_normal", [cmd for cmd, _ in commands])
        bridge.sleep_or_advance.assert_called_once_with(0.2)
        self.assertEqual(commands[-1], ("set_remote_control_status", ("OFF",)))
        for channel in ("set_right_joystick_up_down", "set_right_wave_left_right", "set_left_joystick_left_right"):
            sends = [value for cmd, value in commands if cmd == channel]
            self.assertEqual(sends, [(1500,), (1500,), (1500,)])
