import unittest

from audio_meter import MIN_DB, amplitude_to_db, db_to_level


class TestAudioMeter(unittest.TestCase):
    def test_amplitude_db_and_normalization(self):
        self.assertEqual(amplitude_to_db(0), MIN_DB)
        self.assertEqual(amplitude_to_db(1), 0)
        self.assertAlmostEqual(amplitude_to_db(0.5), -6.0206, places=3)
        self.assertEqual(db_to_level(MIN_DB), 0)
        self.assertEqual(db_to_level(0), 1)
        self.assertEqual(db_to_level(-100), 0)
        self.assertEqual(db_to_level(10), 1)


if __name__ == "__main__":
    unittest.main()
