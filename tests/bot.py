"""Тестовый режим бота: python -m tests.bot. Ведомства и семья придуманы, агент настоящий.

Сам бот — agent/bot.py. Здесь он получает выдуманный мир и команды
/new — выбрать ситуацию, /skip — перемотать время к напоминанию.
"""
from agent.bot import Session, serve
from tests.world.tasks import TASKS
from tests.world.world import World

HELLO = ('**Тестовый режим.** Агент настоящий, а семья, ведомства и время придуманы: '
         'никуда на самом деле ничего не отправляется. Настоящие личные данные не присылай.\n\n'
         '/new — выбрать ситуацию\n'
         '/skip — перемотать время к напоминанию')
DOCUMENTS = {'passport': 'паспорт', 'birth_certificate': 'свидетельство о рождении',
             'disability_certificate': 'справка об инвалидности'}


class WorldSession(Session):
    alarm_buttons = [('⏩ Перемотать', 'skip')]

    def __init__(self, human, **options):
        super().__init__(human, World('T1'), **options)

    @property
    def world(self):
        return self.case.services

    def hello(self):
        self.human.send(HELLO)
        self.menu()

    def text(self, text):
        command, _, argument = text.partition(' ')
        if command in ('/new', '/skip') and self.busy:
            self.human.send('Агент ещё работает, подожди его ответа.')
        elif command == '/new':
            task_id = argument.strip().upper()
            self.start(task_id) if task_id in TASKS else self.menu()
        elif command == '/skip':
            self.skip()
        else:
            super().text(text)

    def button(self, data):
        kind, _, task_id = data.partition(':')
        if data != 'skip' and not (kind == 'task' and task_id in TASKS):
            return super().button(data)
        if self.busy:
            return 'Агент ещё работает'
        self.skip() if data == 'skip' else self.start(task_id)
        return ''

    def tell(self, answer):
        super().tell(answer)
        self.world.tell(answer)     # если агент послал в ЦГУ, семья в этом мире сходит

    def menu(self):
        self.human.send('Выбери ситуацию. Текущее дело закроется.', column=True, buttons=[
            (f'{i}. {make().about}', f'task:{i}') for i, make in TASKS.items()])

    def start(self, task_id):
        self.open(World(task_id))
        home = self.world.home
        people = [f"• {p['name']}, {p['role']}, {p['age']}: "
                  + (', '.join(DOCUMENTS[d] for d in p['documents']) or 'документов в системе нет')
                  for p in home['people'].values()]
        self.human.send('\n'.join([
            f'**{task_id}. {self.world.task.about.capitalize()}**', '',
            f"Ты Рустам. Семья переехала из Ташкента: {home['address']}.", *people, '',
            'Агент этого пока не знает, но может посмотреть в системе. Напиши, что нужно, например:',
            self.world.task.message]))

    def skip(self):
        alarm = self.case.next_alarm()
        if alarm is None:
            return self.human.send('Напоминаний нет.')
        self.world.advance(alarm[0])
        self.human.send(f'⏩ Сегодня {self.world.today:%d.%m.%Y}')
        self.busy = True
        self.jobs.put(f'Сработало твоё напоминание: {alarm[1]}')


if __name__ == '__main__':
    serve(WorldSession)
