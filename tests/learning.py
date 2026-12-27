"""Урок: дело -> навык -> проверка -> включить или отклонить. Тратит лимит подписки.

python -m tests.learning T2 T7                # учится на T2, перенос проверяет на T7, контроль T1
python -m tests.learning T2 T7 --recheck имя  # перепроверить включённый навык
"""
import argparse
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import config
from agent.learn import propose
from agent.skills import Library
from tests.cases import Suite, play, table

SCREEN_RUNS, RUNS = 3, 5
MIN_GAIN = 3        # на столько больше успехов на T2 и T7 вместе (10 прогонов)
MAX_LOSS = 1        # столько успехов можно потерять на контроле (5 прогонов)


def private_words(world):
    """Что о человеке не должно попасть в навык."""
    people = world.home['people']
    return [*people, *(p['name'] for p in people.values()), 'мустакиллик', 'A-10']


def wins(rows, tasks):
    return sum(r['outcome'] == 'успех' for r in rows if r['task'] in tasks)


def verdict(before, after, targets, control):
    """Правило приёма. Сбои запуска ничего не доказывают, поэтому с ними решения нет."""
    if any(r['outcome'] in ('сбой', 'пропуск') for r in before + after):
        return None, 'были сбои запуска, замер надо повторить'
    gain = wins(after, targets) - wins(before, targets)
    loss = wins(before, [control]) - wins(after, [control])
    if gain < MIN_GAIN:
        return False, f'не помог: {gain:+d} успехов при пороге +{MIN_GAIN}'
    if loss > MAX_LOSS:
        return False, f'портит обычное дело: -{loss} успехов'
    return True, f'{gain:+d} успехов, на обычном деле {-loss:+d}'


def learn(args, library, folder):
    """Учитель решает дело и пишет навык. None — включать нечего, причина напечатана."""
    world, _, _, transcript = play(args.source, args.teacher, skills=library.active())
    (folder / 'lesson.log').write_text('\n'.join(transcript))
    if problems := world.result():
        return print('Учитель сам не решил дело, учиться не на чем:', problems)
    skill, topic, why = propose(args.teacher, transcript, library)
    if skill is None:
        return print('Записывать нечего:', why)
    print(f'{skill.dump()}\nТема: {topic}. Почему: {why}\n', flush=True)
    if problems := library.problems(skill, private_words(world)):
        return print('Навык не прошёл отсев:', '; '.join(problems))
    if topic != 'process':
        return print(f'Тема «{topic}»: решает человек, навык не включён.')
    return skill


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('transfer')
    parser.add_argument('--recheck', metavar='ИМЯ')
    parser.add_argument('--control', default='T1')
    parser.add_argument('--teacher', default='sonnet')
    parser.add_argument('--student', default='haiku')
    args = parser.parse_args()
    logging.disable(logging.WARNING)
    library = Library()
    folder = config.ROOT / 'logs' / f'{datetime.now():%Y%m%d-%H%M%S}-learning'
    folder.mkdir(parents=True)

    old = library.active()
    if args.recheck:
        skill = old.pop(args.recheck, None) or parser.error('нет такого включённого навыка')
    else:
        skill = learn(args, library, folder)
        if skill is None:
            return

    def measure(name, jobs, skills):
        place = folder / name
        place.mkdir()
        with ThreadPoolExecutor(3) as pool:
            return list(pool.map(Suite(args.student, 0.01, place, skills).run, jobs))

    new = {**old, skill.name: skill}
    screen = measure('screen', [(args.source, n) for n in range(1, SCREEN_RUNS + 1)], new)
    if any(r['outcome'] == 'сбой' for r in screen):
        return print('Сбой запуска, решения нет:', screen)
    if not wins(screen, [args.source]):
        library.reject(skill, 'check', f'не помог на {args.source}: 0 из {SCREEN_RUNS}')
        return print('Отклонён на дешёвой проверке: 0 успехов')

    jobs = [(t, n) for n in range(1, RUNS + 1) for t in (args.source, args.transfer, args.control)]
    with ThreadPoolExecutor(2) as pool:
        before, after = pool.map(lambda x: measure(x[0], jobs, x[1]), [('before', old), ('after', new)])
    (folder / 'result.json').write_text(json.dumps({'before': before, 'after': after}, ensure_ascii=False, indent=1))
    print(f'\nБез навыка\n{table(before)}\n\nС навыком\n{table(after)}')
    print('Открывал навык:', sum(skill.name in r.get('skills', []) for r in after), 'из', len(after))
    good, reason = verdict(before, after, [args.source, args.transfer], args.control)
    if good is None:
        return print('Решения нет:', reason)
    library.accept(skill) if good else library.reject(skill, 'check', reason)
    print('ВКЛЮЧЁН:' if good else 'ОТКЛОНЁН:', reason, f'\nЛоги: {folder}')


if __name__ == '__main__':
    main()
