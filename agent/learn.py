"""Из решённого дела агент предлагает навык или говорит, что записывать нечего."""
import json
import re

from agent.agent import complete
from agent.skills import MAX_BODY, MAX_DESCRIPTION, Skill

PROMPT = f"""Ты разбираешь решённое дело личного помощника и решаешь, стоит ли записать навык:
общий способ, который поможет в ДРУГИХ делах. Навык прочитает помощник с теми же инструментами.

Записывай, только если путь был неочевиден: отказ, обход, недостающее условие.
Обычный порядок (узнал требования, подал, проверил статус) записывать не нужно.

Требования к навыку:
- Обобщи: опиши вид ситуации, а не этот случай. Без имён, адресов, номеров, дат,
  названий и id конкретных услуг и документов из дела.
- Скажи, как узнать ситуацию, что сделать по шагам и чего не делать.
- Не повторяй навыки из списка. Не предлагай отклонённое, если способ тот же.

Ответь одним JSON без пояснений:
{{"skill": null, "why": "почему нечего записывать"}}
или
{{"skill": {{"name": "latin-with-dashes", "description": "когда применять, до {MAX_DESCRIPTION} знаков",
"body": "текст до {MAX_BODY} знаков"}}, "topic": "process | health | emergency | legal", "why": "что было неочевидно"}}"""


def propose(model, transcript, library):
    """Возвращает (навык или None, тема, объяснение)."""
    known = [f'- есть: {s.name}: {s.description}' for s in library.active().values()]
    known += [f'- отклонён ({s.reason}): {s.name}: {s.description}' for s in library.rejected().values()]
    message = 'Навыки:\n' + ('\n'.join(known) or 'пока нет') + '\n\nДело:\n' + '\n'.join(transcript)
    reply = complete(model, PROMPT, message)
    match = re.search(r'\{.*\}', reply, re.S)
    if not match:
        raise RuntimeError(f'Нет JSON в ответе: {reply[:500]}')
    data = json.loads(match[0])
    if not data.get('skill'):
        return None, '', data.get('why', '')
    fields = {k: str(data['skill'].get(k, '')).strip() for k in ('name', 'description', 'body')}
    return Skill(**fields), data.get('topic', ''), data.get('why', '')
