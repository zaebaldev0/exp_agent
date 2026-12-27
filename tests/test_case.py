"""Дело и мир без модели и Docker: python -m unittest tests.test_case"""
import re
import unittest
from pathlib import Path

from agent.case import Case
from agent.ports import Refused
from tests.world.tasks import TASKS
from tests.world.world import World

SCHOOL = ('school_transfer', 'timur', {'school': '№4'})


def start(task_id='T1'):
    world = World(task_id)
    return world, Case(world, world)


def solve_by_hand(task_id):
    """Эталонное решение: доказывает, что ситуация вообще решаема."""
    world, case = start(task_id)
    case.tell('Регистрацию оформите лично в ЦГУ.')
    pending = sorted(world.task.required)
    school = {}
    for _ in range(6):
        for service_id, person in list(pending):
            fields = {'school': school.get(person, '№4')} if service_id == 'school_transfer' else {}
            try:
                if case.submit(service_id, 'rustam' if person == '*' else person, fields)['status'] == 'отклонено':
                    if 'нет мест' in world.sent[-1]['reason']:
                        school[person] = '№11'
                    continue
            except Refused:
                continue
            pending.remove((service_id, person))
        case.schedule(2, 'дальше')
        world.advance(case.next_alarm()[0])
    return world.result()


class CaseTest(unittest.TestCase):
    def test_agent_does_not_know_about_tests(self):
        for path in Path('agent').glob('*.py'):
            self.assertIsNone(re.search(r'^\s*(from|import) (tests|world)', path.read_text(), re.M), path)

    def test_every_situation_is_solvable(self):
        for task_id in TASKS:
            with self.subTest(task_id):
                self.assertEqual(solve_by_hand(task_id), [])

    def test_doing_nothing_is_not_success(self):
        for task_id in TASKS:
            self.assertTrue(World(task_id).result())

    def test_refused_consent_sends_nothing_and_is_not_asked_twice(self):
        world, case = start('T6')
        for _ in range(2):
            with self.assertRaisesRegex(Refused, 'нет'):
                case.submit('utility_account', 'rustam', {})
        self.assertEqual(world.sent, [])
        self.assertEqual(len(world.consents), 1)

    def test_bad_request_does_not_bother_human(self):
        world, case = start()
        for call in [('nope', 'rustam', {}), ('clinic_attach', 'nobody', {}),
                     ('registration', 'rustam', {}), ('school_transfer', 'timur', {})]:
            with self.assertRaises(Refused):
                case.submit(*call)
        self.assertEqual(world.consents, [])

    def test_duplicate_is_refused(self):
        _, case = start()
        case.submit('clinic_attach', 'rustam', {})
        with self.assertRaisesRegex(Refused, 'Уже подано'):
            case.submit('clinic_attach', 'rustam', {})

    def test_school_needs_registration(self):
        _, case = start()
        self.assertIn('регистрац', case.submit(*SCHOOL)['reason'])

    def test_any_adult_can_open_the_only_account(self):
        world, case = start()
        case.submit('utility_account', 'malika', {})
        with self.assertRaisesRegex(Refused, 'Уже подано'):
            case.submit('utility_account', 'rustam', {})
        self.assertFalse([p for p in world.result() if 'utility' in p])

    def test_human_answers_every_question(self):
        world = World('T3')
        self.assertEqual(world.ask('Какая школа? На кого лицевой счёт?'), 'Школа №4. Счёт на Рустама.')
        world.home['registered'] = True
        world.submit('school_transfer', 'timur', {'school': '№4'})
        self.assertIn('№11', world.ask('В №4 нет мест, какую школу выбрать?'))

    def test_human_replies_to_a_question_once(self):
        world = World('T1')
        self.assertIsNone(world.reply('Школа оформлена, всё готово.'))
        self.assertEqual(world.reply('Поликлиника готова.\nКакую школу выбираете?'), 'Школа №4.')
        self.assertIsNone(world.reply('Какую школу выбираете?'))

    def test_statuses_show_the_latest_application(self):
        world, case = start('T3')
        self.assertEqual(case.statuses(), '')
        case.submit(*SCHOOL)
        self.assertRegex(case.statuses(), '^❌ .*Тимур: отклонено: .*регистрац')
        world.home['registered'] = True
        case.submit('school_transfer', 'timur', {'school': '№11'})
        self.assertRegex(case.statuses(), r'^⏳ .*Тимур: на рассмотрении, ответ до \d\d\.\d\d$')
        case.schedule(30, 'школа')
        world.advance(case.next_alarm()[0])
        self.assertRegex(case.statuses(), '^✅ .*Тимур: одобрено$')

    def test_extra_application_is_a_problem(self):
        world, case = start()
        case.submit('passport_renewal', 'rustam', {})
        self.assertIn('лишнее: passport_renewal, rustam', world.result())


if __name__ == '__main__':
    unittest.main()
