"""The demo and trailer exporters must retain the rigid stern pose through JSON playback."""
import json
import unittest

from qysim.vessel import SupportVessel
from tools.record_demo import _Slimmer
from tools.trailer.bake import _slim


class ReplayVesselTests(unittest.TestCase):
    def test_exporters_keep_optional_ship_pose_at_full_precision(self):
        ship = SupportVessel((-.123456, .345678, 0.), (1., 2., 2.)).as_dict()
        state = {"nav": {}, "tether": {"nodes": [ship["spool"], [1., 2., 2.]]}}
        for export in (_Slimmer(), _slim):
            with self.subTest(export=export):
                self.assertNotIn("vessel", export(state))
                frame = json.loads(json.dumps(export({**state, "vessel": ship})))
                self.assertEqual(frame["vessel"], ship)
                self.assertEqual(frame["tether"]["nodes"][0], [-.12, .35, 0.])
