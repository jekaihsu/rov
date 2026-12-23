"""Catalogue evidence levels stay enforceable without a prose reminder."""
from copy import deepcopy
import unittest

from qysim.evidence import validate_catalog, validate_entry
from qysim.vehicles import X1_PARAMETERS, X1_TETHER_PARAMETERS

RESELLER_LOCKED = {
    'X1_PARAMETERS': ('vmax',),
    'X1_TETHER_PARAMETERS': ('reel_haul_rate',),
}
# Printed on the maker's data sheet (docs/reference/x1-official-sheet.md); claims, not measurements.
SHEET_LOCKED = {
    'X1_TETHER_PARAMETERS': ('diameter', 'max_length', 'breaking_n'),
}
CATALOGS = {
    'X1_PARAMETERS': X1_PARAMETERS,
    'X1_TETHER_PARAMETERS': X1_TETHER_PARAMETERS,
}


class EvidenceTests(unittest.TestCase):
    def test_shipped_catalogs_match_the_evidence_api(self):
        validate_catalog('X1_PARAMETERS', X1_PARAMETERS)
        validate_catalog('X1_TETHER_PARAMETERS', X1_TETHER_PARAMETERS)

    def test_reseller_claims_are_not_relabelled(self):
        for catalog_name, keys in RESELLER_LOCKED.items():
            catalog = CATALOGS[catalog_name]
            for key in keys:
                self.assertEqual(catalog[key]['level'], 'reseller', f'{catalog_name}.{key}')

    def test_sheet_claims_are_not_relabelled(self):
        for catalog_name, keys in SHEET_LOCKED.items():
            catalog = CATALOGS[catalog_name]
            for key in keys:
                self.assertEqual(catalog[key]['level'], 'official', f'{catalog_name}.{key}')
                self.assertIn('非實測', catalog[key]['source'])

    def test_measured_level_is_rejected(self):
        item = {'value': 0.0095, 'level': 'measured', 'source': 'checklist item 14'}
        with self.assertRaises(ValueError):
            validate_entry('diameter', item)

    def test_unmarked_measurement_claim_is_rejected(self):
        item = {'value': 0.0095, 'level': 'official', 'source': 'X1 實測直徑'}
        with self.assertRaises(ValueError):
            validate_entry('diameter', item)

    def test_explicit_non_measurement_is_accepted(self):
        item = {'value': 1.0, 'level': 'estimated', 'source': '暫定工程估算；非 X1 實測'}
        self.assertEqual(validate_entry('example', item)['level'], 'estimated')

    def test_published_literature_default_is_accepted(self):
        item = {'value': 1.25, 'level': 'published', 'source': '公開文獻的纜線法向阻力係數；非 X1 實測'}
        self.assertEqual(validate_entry('cd_normal', item)['level'], 'published')

    def test_catalog_copy_does_not_mutate_the_shipped_tables(self):
        before = deepcopy(X1_TETHER_PARAMETERS['diameter'])
        validate_catalog('X1_TETHER_PARAMETERS', X1_TETHER_PARAMETERS)
        self.assertEqual(X1_TETHER_PARAMETERS['diameter'], before)


if __name__ == '__main__':
    unittest.main()
