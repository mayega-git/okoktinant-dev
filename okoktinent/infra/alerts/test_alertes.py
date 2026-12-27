"""python3 -m unittest discover -s infra/alerts"""
import datetime as dt
import tempfile
import unittest
from pathlib import Path

import alertes


class DecideTests(unittest.TestCase):
    problem = {"disque": "Disque utilise a 90 %"}

    def test_alerts_only_after_two_consecutive_sightings_then_stays_quiet(self):
        message, state = alertes.decide({}, self.problem, 100000)
        self.assertIsNone(message)
        message, state = alertes.decide(state, self.problem, 100300)
        self.assertIn("ALERTE", message[0])
        message, state = alertes.decide(state, self.problem, 100600)
        self.assertIsNone(message)

    def test_reminder_after_a_day_and_recovery(self):
        state = {"seen": ["disque"], "reported": ["disque"], "sent_at": 100000}
        message, state = alertes.decide(state, self.problem, 100000 + alertes.REMINDER_SECONDS)
        self.assertIn("ALERTE", message[0])
        message, state = alertes.decide(state, {}, 200000)
        self.assertEqual(message[0], "Retour a la normale")

    def test_transient_problem_is_ignored(self):
        _, state = alertes.decide({}, self.problem, 100000)
        message, _ = alertes.decide(state, {}, 100300)
        self.assertIsNone(message)


class HelperTests(unittest.TestCase):
    def test_backup_age_uses_latest_key(self):
        keys = "backups/okoktinent-20260101T000000Z.sql.gz\tbackups/okoktinent-20260102T000000Z.sql.gz"
        now = dt.datetime(2026, 1, 2, 3, tzinfo=dt.timezone.utc)
        self.assertEqual(alertes.backup_age_hours(keys, now), 3)
        self.assertIsNone(alertes.backup_age_hours("None", now))

    def test_read_env_strips_quotes_and_name_spaces(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            path.write_text(" ALERT_EMAIL='a@example.com'\n# C=1\n")
            self.assertEqual(alertes.read_env(path), {"ALERT_EMAIL": "a@example.com"})


if __name__ == "__main__":
    unittest.main()
