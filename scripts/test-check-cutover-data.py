#!/usr/bin/env python3
"""Acceptance fixtures; no real endpoints, credentials or application state are used."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('cutover_checks', Path(__file__).with_name('check-cutover-data.py'))
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)


class AcceptanceTests(unittest.TestCase):
    def baseline(self):
        return {'schema': 1, 'windows': {
            'fermentation': {'start': '2026-10-22T00:00:00Z', 'end': '2026-10-23T00:00:00Z', 'count': 433},
            'fridge': {'start': '2026-12-11T13:00:00Z', 'end': '2026-12-11T13:30:00Z', 'count': 29}}}

    def test_comparison_reuses_recorded_windows(self):
        baseline = self.baseline()
        with patch.object(checks, 'count', side_effect=[433, 29]) as count:
            checks.compare(baseline, {})
        self.assertEqual(count.call_args_list[1].args[1:3],
                         ('2026-12-11T13:00:00Z', '2026-12-11T13:30:00Z'))

    def test_lost_rows_prevent_acceptance(self):
        with patch.object(checks, 'count', return_value=432):
            with self.assertRaisesRegex(RuntimeError, 'count changed'):
                checks.compare(self.baseline(), {})

    def test_empty_baselines_are_not_successful_checks(self):
        with patch.object(checks, 'count', return_value=0):
            with self.assertRaisesRegex(RuntimeError, 'Empty fermentation'):
                checks.capture({}, '2026-10-22')

    def test_fractional_seconds_form_a_valid_positive_window(self):
        with patch.object(checks, 'request', return_value=[{'n': 1}]):
            value = checks.count('fridge', '2026-12-11T13:00:00Z',
                                 '2026-12-11T13:00:00.1Z', {'GRAFANA_FRIDGE_TOKEN': 'fixture'})
            self.assertEqual(value, 1)

    def test_timestamp_input_cannot_change_sql(self):
        with self.assertRaises(ValueError):
            checks.timestamp("2026-12-11'; DROP TABLE fermentation; --")
        with self.assertRaises(ValueError):
            checks.timestamp('2026-12-11T00:00:00')


if __name__ == '__main__':
    unittest.main()
