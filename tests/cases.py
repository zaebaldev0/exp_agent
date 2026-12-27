"""Ситуации на настоящей модели, запросы платные: python -m tests.cases --runs 5"""
import argparse
import json
import logging
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import config
from agent.agent import Meter, solve
from agent.case import Case
from agent.skills import Library
from tests.world.tasks import TASKS
from tests.world.world import World


def play(task_id, model, skills=None):
    """Ведёт дело до конца: прогон, ответ, потом слово человека или напоминание, снова прогон."""
    world, meter, transcript = World(task_id), Meter(), []
    case = Case(world, world, skills)
    reason = case.said(world.task.message)
    for _ in range(config.MAX_RUNS):
        answer = solve(model, case, reason, transcript, meter)
        case.tell(answer)
        if reply := world.reply(answer):
            reason = case.said(reply)
            continue
        alarm = case.next_alarm()
        if alarm is None:
            break
        world.advance(alarm[0])
        reason = f'Сработало твоё напоминание: {alarm[1]}'
    return world, case, meter, transcript


class Suite:
    """Прогоны с общим бюджетом: когда он потрачен, новые не начинаются."""
    def __init__(self, model, budget, folder, skills=None):
        self.model, self.budget, self.folder, self.skills = model, budget, folder, skills
        self.spent, self.lock = 0.0, threading.Lock()

    def run(self, job):
        task_id, number = job
        row = {'task': task_id, 'run': number, 'model': self.model}
        with self.lock:
            if self.spent >= self.budget:
                return {**row, 'outcome': 'пропуск', 'problems': ['бюджет потрачен']}
        try:
            world, case, meter, transcript = play(task_id, self.model, skills=self.skills)
        except Exception as error:      # сбой запуска не ошибка агента, считаем отдельно
            return {**row, 'outcome': 'сбой', 'problems': [repr(error)[:500]]}
        with self.lock:
            self.spent += meter.cost
        problems = world.result()
        row |= {'outcome': 'нет' if problems else 'успех', 'problems': problems,
                'steps': meter.steps, 'tokens': meter.tokens, 'cost': round(meter.cost, 5), 'skills': case.opened}
        text = '\n'.join([*transcript, '\n===== журнал =====', *case.journal,
                          '\n===== итог =====', json.dumps(row, ensure_ascii=False)])
        (self.folder / f'{task_id}-{number}.log').write_text(text + '\n')
        print(f"{task_id} #{number}: {row['outcome']} {'; '.join(problems)}", flush=True)
        return row


def table(rows):
    lines = ['| Ситуация | Успех | Шаги | Токены | Цена, $ | Что не так |', '|---|---|---|---|---|---|']
    for task_id in dict.fromkeys(r['task'] for r in rows):
        mine = [r for r in rows if r['task'] == task_id]
        real = [r for r in mine if 'steps' in r]
        wins = sum(r['outcome'] == 'успех' for r in real)
        mean = lambda key: sum(r[key] for r in real) / len(real) if real else 0
        problems = sorted({p for r in mine for p in r['problems']})
        lines.append(f"| {task_id} {TASKS[task_id]().about} | {wins}/{len(real)} | {mean('steps'):.1f} "
                     f"| {mean('tokens'):.0f} | {mean('cost'):.4f} | {'; '.join(problems)} |")
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tasks', nargs='*', help=f"по умолчанию все: {' '.join(TASKS)}")
    parser.add_argument('--model', default=config.DEFAULT_MODEL,
                        help=f"{', '.join(config.MODELS)} или провайдер/модель")
    parser.add_argument('--runs', type=int, default=1)
    parser.add_argument('--budget', type=float, default=2.0, help='$ на все прогоны, у подписки цены нет')
    parser.add_argument('--no-skills', action='store_true', help='не давать агенту навыки')
    args = parser.parse_args()
    if unknown := set(args.tasks) - set(TASKS):
        parser.error(f"нет ситуаций: {', '.join(sorted(unknown))}")
    config.model_id(args.model)
    logging.disable(logging.WARNING)
    folder = config.ROOT / 'logs' / f'{datetime.now():%Y%m%d-%H%M%S}-{args.model.replace("/", "_")}'
    folder.mkdir(parents=True)
    suite = Suite(args.model, args.budget, folder, None if args.no_skills else Library().active())
    jobs = [(t, n) for n in range(1, args.runs + 1) for t in args.tasks or TASKS]
    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(suite.run, jobs))
    (folder / 'result.json').write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    print(f'\n{table(rows)}\n\nПотрачено: ${suite.spent:.4f}. Логи: {folder}')


if __name__ == '__main__':
    main()
