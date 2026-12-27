"""Прогонщик без модели: бюджет и сбои."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import cases


class SuiteTest(unittest.TestCase):
    def run_jobs(self, solve, budget):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(cases, 'solve', solve):
            suite = cases.Suite('glm', budget, Path(folder))
            return [suite.run(('T1', n)) for n in (1, 2)]

    def test_budget_stops_new_runs(self):
        def solve(model, case, reason, transcript, meter):
            meter.cost += 1
            return 'готово'
        rows = self.run_jobs(solve, budget=0.5)
        self.assertEqual([r['outcome'] for r in rows], ['нет', 'пропуск'])
        self.assertIn('0/1', cases.table(rows))

    def test_reply_continues_the_case(self):
        reasons = []

        def solve(model, case, reason, transcript, meter):
            reasons.append(reason)
            return 'Какую школу выбрать?' if len(reasons) == 1 else 'Готово.'
        with mock.patch.object(cases, 'solve', solve):
            cases.play('T1', 'glm')
        self.assertEqual(reasons[1:], ['Человек пишет: Школа №4.'])

    def test_crash_is_not_agent_failure(self):
        rows = self.run_jobs(mock.Mock(side_effect=RuntimeError('docker')), budget=1)
        self.assertEqual({r['outcome'] for r in rows}, {'сбой'})
        self.assertIn('0/0', cases.table(rows))


if __name__ == '__main__':
    unittest.main()
