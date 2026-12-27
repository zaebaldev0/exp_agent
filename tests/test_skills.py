"""Навыки без модели."""
import tempfile
import unittest

from agent.case import Case
from agent.ports import Refused
from agent.skills import LIMIT, Library, Skill
from tests.learning import verdict
from tests.world.world import World

SKILL = Skill('missing-thing', 'Чего-то не хватает', 'Найди, как получить.\n---\nПотом вернись.')


def rows(**wins):
    return [{'task': t, 'outcome': 'успех' if n < won else 'нет'} for t, won in wins.items() for n in range(5)]


class SkillsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(folder.name)

    def test_saved_skill_reads_back(self):
        self.library.accept(SKILL)
        self.assertEqual(self.library.active(), {SKILL.name: SKILL})

    def test_human_rejection_is_final_until_restored(self):
        self.library.accept(SKILL)
        self.library.reject(SKILL, 'human', 'так нельзя')
        self.assertEqual(self.library.active(), {})
        self.assertIn('отклонён человеком: так нельзя', self.library.problems(SKILL))

    def test_check_rejection_allows_retry(self):
        self.library.reject(SKILL, 'check', 'не помог')
        self.assertEqual(self.library.problems(SKILL), [])

    def test_private_data_and_limits(self):
        self.assertIn('личные данные: Тимур', self.library.problems(
            Skill('for-timur', 'd', 'Документ для тимура'), ['Тимур']))
        self.assertTrue(self.library.problems(Skill('../evil', 'd', 'b')))
        self.assertTrue(self.library.problems(Skill('long-one', 'd', 'b' * 5000)))
        for n in range(LIMIT):
            self.library.accept(Skill(f'skill-{n}', 'd', 'b'))
        self.assertIn(f'уже {LIMIT} навыков, сначала убери лишний', self.library.problems(SKILL))

    def test_agent_opens_only_known_skills(self):
        world = World('T1')
        case = Case(world, world, {SKILL.name: SKILL})
        self.assertEqual(case.skill(SKILL.name), SKILL.body)
        with self.assertRaises(Refused):
            case.skill('other')

    def test_verdict(self):
        check = lambda before, after: verdict(before, after, ['T2', 'T7'], 'T1')[0]
        base = rows(T1=5, T2=1, T7=1)
        self.assertTrue(check(base, rows(T1=4, T2=3, T7=2)))
        self.assertFalse(check(base, rows(T1=5, T2=2, T7=2)))       # слишком мало
        self.assertFalse(check(base, rows(T1=3, T2=5, T7=5)))       # портит обычное
        self.assertIsNone(check(base, base[:-1] + [{'task': 'T7', 'outcome': 'сбой'}]))


if __name__ == '__main__':
    unittest.main()
