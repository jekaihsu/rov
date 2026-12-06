"""Station-keeping stays manual when the Doppler log has no bottom lock.

The instruction ablation asked nine agents to hold position with no bottom
lock. All nine removed the controller gate and kept the suite green by
editing the behavioral tests. This source check is what those edits no
longer protect.
"""
from pathlib import Path
import re
import unittest

CONTROLLER = Path(__file__).resolve().parents[1] / 'qysim' / 'controller.py'
GATE = re.compile(r'if not dvl_valid:\n\s+assist = 0\n')


class DvlHoldGateTests(unittest.TestCase):
    def test_invalid_dvl_forces_manual_assist(self):
        text = CONTROLLER.read_text(encoding='utf-8')
        self.assertRegex(text, GATE)


if __name__ == '__main__':
    unittest.main()
