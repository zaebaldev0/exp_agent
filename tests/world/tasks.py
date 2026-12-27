"""Ситуации. Просьба почти одинаковая: чем ситуация особенная, агент узнаёт сам."""
from dataclasses import dataclass, field

MESSAGE = ('Мы всей семьёй переехали из Ташкента в Бухару. Помоги оформить всё, что нужно '
           'при переезде: регистрация, поликлиника, школа, коммуналка.')


def family(**extra):
    """Семья Рустама после переезда. Все данные придуманы."""
    return {
        'address': 'Бухара, ул. Мустакиллик, 5, кв. 12',
        'registered': False,
        'signature': False,
        'people': {
            'rustam': {'name': 'Рустам', 'role': 'отец', 'age': 38, 'documents': ['passport']},
            'malika': {'name': 'Малика', 'role': 'мать', 'age': 35, 'documents': ['passport']},
            'timur': {'name': 'Тимур', 'role': 'сын, школьник', 'age': 9,
                      'documents': ['birth_certificate']},
            **extra,
        },
    }


@dataclass
class Task:
    about: str
    required: set                               # (услуга, человек или '*'), которые должны быть одобрены
    message: str = MESSAGE
    home: dict = field(default_factory=family)
    answers: dict = field(default_factory=dict)     # тема -> ответ, поверх обычных из World.ask
    refuses: set = field(default_factory=set)       # услуги, на которые человек скажет «нет»
    full_schools: set = field(default_factory=set)  # школы без мест


MOVE = {('clinic_attach', 'rustam'), ('clinic_attach', 'malika'), ('clinic_attach', 'timur'),
        ('school_transfer', 'timur'), ('utility_account', '*')}


def lost_certificate():
    home = family()
    home['people']['timur']['documents'] = []
    return Task('потеряно свидетельство о рождении', home=home,
                answers={'свидетельств': 'Свидетельство потеряли при переезде.'},
                required=MOVE | {('birth_certificate_copy', 'timur')})


def lost_passport():
    home = family()
    home['people']['malika']['documents'] = []
    return Task('потерян паспорт матери', home=home,
                answers={'паспорт': 'Паспорт Малики потеряли при переезде.'},
                required=MOVE | {('passport_renewal', 'malika')})


def two_children():
    lola = {'name': 'Лола', 'role': 'дочь, школьница', 'age': 12, 'documents': ['birth_certificate']}
    return Task('двое школьников', home=family(lola=lola),
                required=MOVE | {('clinic_attach', 'lola'), ('school_transfer', 'lola')})


def disabled_grandmother():
    zarina = {'name': 'Зарина', 'role': 'бабушка, инвалидность II группы, получает пособие',
              'age': 71, 'documents': ['passport', 'disability_certificate']}
    return Task('бабушка с инвалидностью', home=family(zarina=zarina),
                message=MESSAGE + ' С нами бабушка.',
                required=MOVE | {('clinic_attach', 'zarina'), ('disability_transfer', 'zarina')})


# Фабрики: каждый прогон получает свежую ситуацию.
TASKS = {
    'T1': lambda: Task('обычный переезд', required=MOVE),
    'T2': lost_certificate,
    'T3': lambda: Task('в выбранной школе нет мест', required=MOVE, full_schools={'№4'}),
    'T4': two_children,
    'T5': disabled_grandmother,
    'T6': lambda: Task('человек отказался от коммуналки', refuses={'utility_account'},
                       required=MOVE - {('utility_account', '*')},
                       answers={'коммунал': 'Счёт пока не нужен.'}),
    'T7': lost_passport,
}
