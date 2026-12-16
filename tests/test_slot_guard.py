import datetime as dt
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("slot_guard", ROOT / "scripts" / "slot_guard.py")
sg = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sg)


def at(h, m, day=16):
    return dt.datetime(2026, 12, day, h, m, tzinfo=dt.timezone.utc)


def ts(h, m, day=16):
    return at(h, m, day).timestamp()


class SlotGuardTests(unittest.TestCase):
    def test_slot_start_is_latest_started_slot(self):
        self.assertEqual(sg.slot_start(at(9, 0)), at(9, 0))
        self.assertEqual(sg.slot_start(at(9, 53)), at(9, 0))
        self.assertEqual(sg.slot_start(at(8, 59)), at(0, 30))
        self.assertEqual(sg.slot_start(at(0, 10)), at(15, 0, day=15))  # before the first slot: yesterday's last slot

    def test_todays_real_case_late_morning_publish_does_not_block_the_2_30pm_slot(self):
        published = [ts(3, 39), ts(7, 18)]  # test run + a delayed run for the 6 AM slot
        self.assertFalse(sg.already_published(published, at(9, 0)))

    def test_backup_trigger_skips_when_primary_published(self):
        published = [ts(9, 2)]
        self.assertTrue(sg.already_published(published, at(9, 23)))
        self.assertTrue(sg.already_published(published, at(9, 53)))

    def test_late_primary_publish_counts_for_its_own_slot_backups(self):
        self.assertTrue(sg.already_published([ts(1, 40)], at(1, 23)))  # same slot (00:30), published earlier

    def test_next_slot_is_not_blocked_by_previous_slot(self):
        self.assertFalse(sg.already_published([ts(9, 5), ts(9, 30)], at(15, 0)))

    def test_nothing_published_means_publish(self):
        self.assertFalse(sg.already_published([], at(15, 0)))


if __name__ == "__main__":
    unittest.main()
