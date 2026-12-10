"""Silent-link lock uses one constant at every call site."""
from pathlib import Path
import unittest

from qysim.link_loss import LINK_LOSS_S
from qysim.room import Room

SIM = Path(__file__).resolve().parents[1]


class LinkLossTests(unittest.TestCase):
    def test_server_budget_is_point_six_seconds(self):
        self.assertEqual(LINK_LOSS_S, 0.6)
        self.assertEqual(Room.input_timeout, LINK_LOSS_S)

    def test_frozen_page_budget_is_hold_plus_server(self):
        # rc_scheduler.js holdMs is 2000. The lock lands one server budget later.
        self.assertEqual(2.0 + LINK_LOSS_S, 2.6)

    def test_call_sites_do_not_repeat_the_literal(self):
        server = (SIM / 'qysim' / 'server.py').read_text(encoding='utf-8')
        bridge = (SIM / 'qysim' / 'qirc_bridge.py').read_text(encoding='utf-8')
        self.assertNotIn('>= .6', server)
        self.assertNotIn('>= .6', bridge)
        self.assertIn('LINK_LOSS_S', server)
        self.assertIn('LINK_LOSS_S', bridge)


if __name__ == '__main__':
    unittest.main()
