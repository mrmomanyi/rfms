import unittest

from momanyi.gps import check_gps_reading

NAN = float('nan')


class GpsRuleTests(unittest.TestCase):

    def check(self, lat=-0.3031, lng=36.08, accuracy=8, age=3, max_accuracy=30, max_age=60):
        return check_gps_reading(lat, lng, accuracy, age, max_accuracy, max_age)[0]

    def test_good_reading(self):
        self.assertTrue(self.check())

    def test_accuracy_limit_is_inclusive(self):
        self.assertTrue(self.check(accuracy=30))
        self.assertFalse(self.check(accuracy=30.5))

    def test_laptop_style_rough_location_is_refused(self):
        self.assertFalse(self.check(accuracy=1500))

    def test_zero_accuracy_is_refused(self):
        self.assertFalse(self.check(accuracy=0))

    def test_old_reading_is_refused_and_small_clock_jitter_is_not(self):
        self.assertFalse(self.check(age=3600))
        self.assertTrue(self.check(age=-2))

    def test_outside_kenya_and_null_island_are_refused(self):
        self.assertFalse(self.check(lat=51.5, lng=-0.12))
        self.assertFalse(self.check(lat=0, lng=0))

    def test_missing_or_broken_values_are_refused(self):
        self.assertFalse(self.check(accuracy=None))
        self.assertFalse(self.check(lat=NAN))
        self.assertFalse(self.check(age=None))

    def test_message_explains_what_to_do(self):
        ok, message = check_gps_reading(-0.3031, 36.08, 500, 3, 30, 60)
        self.assertFalse(ok)
        self.assertIn('500 m', message)
        self.assertIn('30 m', message)


if __name__ == '__main__':
    unittest.main()
