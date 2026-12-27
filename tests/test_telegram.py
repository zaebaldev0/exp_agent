"""Telegram без сети и модели."""
import threading
import time
import unittest

from agent.bot import handle, pair
from agent.case import Case
from agent.ports import Refused
from agent.telegram import TelegramHuman, pieces, to_html
from tests.bot import WorldSession
from tests.world.world import World


class FakeApi:
    def __init__(self):
        self.calls = []

    def __call__(self, method, **params):
        self.calls.append((method, params))

    def sent(self):
        return [p for m, p in self.calls if m == 'sendMessage']


def later(action):
    """Выполняет action, когда бот уже ждёт ответа."""
    def wait():
        for _ in range(200):
            if action():
                return
            time.sleep(0.01)
    threading.Thread(target=wait, daemon=True).start()


class TelegramTest(unittest.TestCase):
    def setUp(self):
        self.api = FakeApi()
        self.human = TelegramHuman(self.api, 7, wait=1)

    def test_consent_by_button(self):
        for value, agreed in (('yes', True), ('no', False)):
            later(lambda: self.human._asking and self.human.got_button(f'{self.human._asking[0]}:{value}'))
            self.assertIs(self.human.confirm('Отправить?'), agreed)

    def test_old_button_does_not_confirm_new_question(self):
        stale = []
        later(lambda: self.human._asking and (stale.append(self.human.got_button('99:yes')) or True))
        with self.assertRaises(Refused):
            self.human.confirm('Отправить?')
        self.assertEqual(stale, [False])

    def test_text_is_not_consent(self):
        stale = []
        later(lambda: self.human._asking and (stale.append(self.human.got_text('да')) or True))
        with self.assertRaises(Refused):
            self.human.confirm('Отправить?')
        self.assertEqual(stale, [False])

    def test_silence_sends_nothing_and_is_not_a_refusal(self):
        world, human = World('T1'), TelegramHuman(self.api, 7, wait=0.01)
        case = Case(world, human)
        with self.assertRaisesRegex(Refused, 'не ответил'):
            case.submit('clinic_attach', 'rustam', {})
        self.assertEqual((world.sent, case.declined), ([], []))

    def test_strangers_are_ignored(self):
        session = WorldSession(self.human)
        handle(session, self.api, 7, {'message': {'chat': {'id': 8}, 'text': 'привет'}})
        handle(session, self.api, 7, {'callback_query': {'id': '1', 'from': {'id': 8}, 'data': 'skip'}})
        self.assertTrue(session.jobs.empty())
        self.assertEqual(self.api.calls, [])
        handle(session, self.api, 7, {'message': {'chat': {'id': 7}, 'text': 'привет'}})
        self.assertEqual(session.jobs.get_nowait(), 'Человек пишет: привет')

    def test_pairing_needs_the_code_in_private_chat(self):
        message = lambda text, kind='private': {'message': {'chat': {'id': 7, 'type': kind}, 'text': text}}
        self.assertEqual(pair(message('/start abc'), 'abc'), 7)
        self.assertIsNone(pair(message('/start'), 'abc'))
        self.assertIsNone(pair(message('/start abc', 'group'), 'abc'))

    def test_run_answers_and_offers_to_skip_time(self):
        def run(model, case, reason, transcript, meter):
            case.schedule(2, 'проверить')
            return 'Оформите регистрацию в ЦГУ.'
        session = WorldSession(self.human, run=run)
        session.step('Человек пишет: помоги')
        session.skip()
        self.assertTrue(session.world.home['registered'])
        self.assertIn('проверить', session.jobs.get_nowait())

    def test_statuses_are_sent_only_when_changed(self):
        def run(model, case, reason, transcript, meter):
            if reason == 'подать':
                case.services.submit('clinic_attach', 'rustam', {})
            return 'Ответ.'
        session = WorldSession(self.human, run=run)
        for reason, count in (('ничего', 0), ('подать', 1), ('ничего', 1)):
            session.step(reason)
            self.assertEqual(str(self.api.calls).count('Заявления'), count)

    def test_situation_is_chosen_by_button(self):
        session = WorldSession(self.human)
        session.text('/new')
        rows = self.api.sent()[-1]['reply_markup']['inline_keyboard']
        self.assertEqual([len(row) for row in rows], [1] * 7)
        self.assertEqual(session.button(rows[4][0]['callback_data']), '')
        self.assertIn('zarina', session.world.home['people'])
        self.assertIn('Зарина', self.api.sent()[-1]['text'])
        session.busy = True
        self.assertEqual(session.button('task:T1'), 'Агент ещё работает')
        self.assertIn('zarina', session.world.home['people'])

    def test_start_greets_and_shows_menu(self):
        WorldSession(self.human).text('/start')
        self.assertIn('Тестовый режим', self.api.sent()[0]['text'])
        self.assertIn('Выбери ситуацию', self.api.sent()[1]['text'])

    def test_worker_thread_runs_agent_on_message(self):
        reasons, ran = [], threading.Event()

        def run(model, case, reason, transcript, meter):
            reasons.append(reason)
            ran.set()
            return 'Ответ.'
        session = WorldSession(self.human, run=run)
        threading.Thread(target=session.work, daemon=True).start()
        session.text('помоги')
        self.assertTrue(ran.wait(5))
        self.assertEqual(reasons, ['Человек пишет: помоги'])

    def test_formatting(self):
        self.assertEqual(to_html('## **Итог**\n**A** <b> `x`'), '<b>Итог</b>\n<b>A</b> &lt;b&gt; <code>x</code>')
        long = 'строка\n' * 2000 + 'x' * 9000
        self.assertEqual(''.join(pieces(long)), long)
        self.assertTrue(all(len(p) <= 3500 for p in pieces(long)))


if __name__ == '__main__':
    unittest.main()
