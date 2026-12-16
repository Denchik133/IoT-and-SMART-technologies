import json
import unittest

from simulator.analytics import (
    FAILURE_THRESHOLD_MM_S,
    decode_payload,
    geofence_distance_m,
    linear_slope_per_minute,
    time_to_failure_minutes,
    validate_measurement,
    z_score_against_history,
)


class ValidationTests(unittest.TestCase):
    def test_accepts_physical_vibration_reading(self):
        value, reason = validate_measurement(
            "vibration",
            {"value": 4.2, "unit": "mm/s", "ts": 1},
        )
        self.assertEqual(value, 4.2)
        self.assertIsNone(reason)

    def test_rejects_out_of_range_value(self):
        value, reason = validate_measurement(
            "vibration",
            {"value": 500, "unit": "mm/s", "ts": 1},
        )
        self.assertIsNone(value)
        self.assertIn("поза фізичним діапазоном", reason)

    def test_rejects_missing_value_and_metadata(self):
        decoded, reason = decode_payload(json.dumps({"unit": "mm/s", "ts": 1}))
        self.assertIsNone(decoded)
        self.assertIn("value", reason)

    def test_rejects_non_finite_value(self):
        value, reason = validate_measurement(
            "vibration",
            {"value": float("nan"), "unit": "mm/s", "ts": 1},
        )
        self.assertIsNone(value)
        self.assertIn("скінченним", reason)


class TrendAndGeofenceTests(unittest.TestCase):
    def test_z_score_detects_three_sigma_outlier(self):
        history = [2.0, 2.1, 1.9, 2.0, 2.05, 1.95, 2.0, 2.1, 1.9, 2.0]
        z_score, mean, standard_deviation, is_anomaly = z_score_against_history(14.0, history)
        self.assertGreater(z_score, 3.0)
        self.assertAlmostEqual(mean, 2.0, places=2)
        self.assertGreater(standard_deviation, 0)
        self.assertTrue(is_anomaly)

    def test_z_score_does_not_flag_readings_inside_three_sigma(self):
        history = [2.0, 2.1, 1.9, 2.0, 2.05, 1.95, 2.0, 2.1, 1.9, 2.0]
        _, _, _, is_anomaly = z_score_against_history(2.2, history)
        self.assertFalse(is_anomaly)

    def test_linear_trend_predicts_time_to_failure_threshold(self):
        samples = [(float(index), 2.0 + index * 0.1) for index in range(10)]
        slope = linear_slope_per_minute(samples)
        eta = time_to_failure_minutes(samples[-1][1], slope)
        self.assertGreater(slope, 0)
        self.assertGreater(eta, 0)
        self.assertGreater(FAILURE_THRESHOLD_MM_S, samples[-1][1])

    def test_stable_trend_has_no_failure_eta(self):
        self.assertIsNone(time_to_failure_minutes(2.5, 0.01))

    def test_center_is_inside_and_outside_coordinate_is_far(self):
        self.assertLess(geofence_distance_m(50.4501, 30.5234, 50.4501, 30.5234), 1)
        self.assertGreater(geofence_distance_m(50.4520, 30.5234, 50.4501, 30.5234), 100)


if __name__ == "__main__":
    unittest.main()
