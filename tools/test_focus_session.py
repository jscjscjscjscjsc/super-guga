"""专注模式核心逻辑回归：计时、暂停、阶段切换、统计与持久化。

不启动 Qt，直接跑 core.focus_session，注入假时钟保证确定性。
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.focus_session import FocusSession


class Clock:
    def __init__(self, t=None):
        import time as _time
        self.t = float(_time.time() if t is None else t)

    def __call__(self):
        return self.t

    def advance(self, seconds):
        self.t += float(seconds)
        return self.t


class FocusSessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'focus.json'
        self.clock = Clock()
        self.s = FocusSession(self.path, clock=self.clock)

    def tearDown(self):
        self.tmp.cleanup()

    def test_start_and_countdown(self):
        st = self.s.start(25)
        self.assertTrue(st['active'])
        self.assertEqual(st['phase'], 'focus')
        self.assertAlmostEqual(st['remaining'], 1500, places=3)
        self.clock.advance(60)
        st = self.s.status()
        self.assertAlmostEqual(st['remaining'], 1440, places=3)
        self.assertAlmostEqual(st['progress'], 0.04, places=2)

    def test_focus_done_starts_break(self):
        self.s.start(25, '写文档', break_minutes=5, auto_break=True)
        self.clock.advance(1500)
        events = self.s.tick()
        self.assertEqual([e['type'] for e in events], ['focus_done'])
        self.assertEqual(events[0]['minutes'], 25)
        st = self.s.status()
        self.assertTrue(st['active'])
        self.assertEqual(st['phase'], 'break')
        self.assertAlmostEqual(st['remaining'], 300, places=3)
        self.assertEqual(st['series'], 2)

    def test_break_done_ends(self):
        self.s.start(1, break_minutes=1, auto_break=True)
        self.clock.advance(60)
        self.s.tick()
        self.clock.advance(60)
        events = self.s.tick()
        self.assertEqual([e['type'] for e in events], ['break_done'])
        self.assertFalse(self.s.status()['active'])
        self.assertEqual(len(self.s.sessions), 1)

    def test_no_auto_break(self):
        self.s.start(1, break_minutes=5, auto_break=False)
        self.clock.advance(60)
        self.s.tick()
        self.assertFalse(self.s.status()['active'])

    def test_tick_is_idempotent_before_deadline(self):
        self.s.start(10)
        self.clock.advance(30)
        self.assertEqual(self.s.tick(), [])
        self.assertEqual(self.s.tick(), [])
        self.assertTrue(self.s.status()['active'])

    def test_pause_freezes_and_resume_continues(self):
        self.s.start(10)
        self.clock.advance(120)
        self.s.pause()
        st = self.s.status()
        self.assertTrue(st['paused'])
        frozen = st['remaining']
        self.clock.advance(600)
        self.assertAlmostEqual(self.s.status()['remaining'], frozen, places=3)
        self.assertEqual(self.s.tick(), [])   # 暂停时不结算
        self.s.resume()
        self.clock.advance(30)
        self.assertAlmostEqual(self.s.status()['remaining'], frozen - 30, places=3)

    def test_stop_records_partial(self):
        self.s.start(25, '改代码')
        self.clock.advance(600)
        info = self.s.stop()
        self.assertTrue(info['stopped'])
        self.assertEqual(info['minutes'], 10)
        self.assertFalse(self.s.status()['active'])
        self.assertEqual(self.s.summary(1)['minutes'], 10)
        self.assertEqual(self.s.sessions[0]['label'], '改代码')
        self.assertFalse(self.s.sessions[0]['completed'])

    def test_stop_under_one_minute_not_recorded(self):
        self.s.start(25)
        self.clock.advance(20)
        self.s.stop()
        self.assertEqual(len(self.s.sessions), 0)

    def test_skip_focus_goes_to_break(self):
        self.s.start(25, break_minutes=5)
        self.clock.advance(300)
        result = self.s.skip()
        self.assertEqual(result['phase'], 'break')
        self.assertFalse(result.get('ended'))
        self.assertEqual(self.s.status()['phase'], 'break')
        self.assertEqual(self.s.summary(1)['minutes'], 5)

    def test_summary_week_aggregates_days(self):
        self.s.start(25)
        self.clock.advance(1500)
        self.s.tick()
        self.s.stop()
        self.assertEqual(self.s.summary(1)['count'], 1)
        self.clock.advance(2 * 86400)
        self.s.start(30)
        self.clock.advance(1800)
        self.s.tick()
        self.assertEqual(self.s.summary(1)['minutes'], 30)
        self.assertEqual(self.s.summary(7)['minutes'], 55)
        self.assertEqual(len(self.s.summary(7)['per_day']), 7)

    def test_persistence_round_trip(self):
        self.s.start(25, '持久化')
        self.clock.advance(1500)
        self.s.tick()          # 进休息，落盘时 active=break
        again = FocusSession(self.path, clock=self.clock)
        st = again.status()
        self.assertTrue(st['active'])
        self.assertEqual(st['phase'], 'break')
        self.assertEqual(len(again.sessions), 1)
        self.assertEqual(again.sessions[0]['minutes'], 25)

    def test_restore_expired_records_and_clears(self):
        self.s.start(25, '关着也算')
        self.clock.advance(4000)      # 关软件期间早就到点
        again = FocusSession(self.path, clock=self.clock)
        self.assertFalse(again.status()['active'])
        self.assertIsNotNone(again.restored_expired)
        self.assertEqual(again.restored_expired['minutes'], 25)
        self.assertEqual(again.summary(1)['minutes'], 25)


if __name__ == '__main__':
    unittest.main(verbosity=2)
