# Персональный помощник на pi

Цель: агент, который сам комбинирует инструменты и решает незнакомые задачи.
План и решения — [PLAN.md](PLAN.md). Как агент выбирает тулы — [docs/Как_работает_агент.md](docs/Как_работает_агент.md).

| Путь | Что внутри |
|---|---|
| `config.py` | модели и лимиты |
| `agent/` | сам агент: запуск pi (`agent.py`), правила (`prompt.md`), тулы (`tools.py`), дело (`case.py`), что нужно снаружи (`ports.py`) |
| `agent/bot.py` | программа: ждёт сообщения и на каждое запускает агента |
| `agent/telegram.py` | канал к человеку через Telegram |
| `tests/bot.py` | тестовый режим бота: подключает виртуальный мир, `/new` и `/skip` |
| `tests/world/` | виртуальный мир: ситуации (`tasks.py`), услуги (`services.json`) |
| `skills/` | навыки: включённые и отклонённые |
| `docker/` | запуск в Docker: `compose.yaml`, образ pi (`pi/`), образ агента (`agent/`) |
| `tests/cases.py` | платный замер агента на ситуациях |
| `tests/learning.py` | урок: дело → навык → проверка → включить или отклонить |
| `tests/test_*.py` | проверки без платных запросов |

`agent/` ничего не знает о `tests/`: реальные системы подключаются через `agent/ports.py`.

Установка (нужен [pi](https://pi.dev)):

```bash
uv venv && uv pip install -r requirements.txt
```

Проверка, бесплатно (`test_pi` запускает настоящий pi с поддельным провайдером):

```bash
.venv/bin/python -m unittest discover -s tests -t .
```

Модель: `MODEL=sonnet` в `.env` или `--model`. Подходит короткое имя из `config.py` или любая
`провайдер/модель` из `pi --list-models`. Вход — через `/login` в pi или ключ в `.env`.
Claude по подписке: `claude auth login` и `pi install npm:pi-claude-bridge`.

```bash
.venv/bin/python -m tests.cases T1              # одна ситуация
.venv/bin/python -m tests.cases --runs 5              # этап 2 целиком
.venv/bin/python -m tests.cases --model glm --runs 5 --budget 5
```

Навыки:

```bash
.venv/bin/python -m tests.learning T2 T7                   # урок, тратит лимит подписки
.venv/bin/python -m agent.skills                           # список
.venv/bin/python -m agent.skills reject имя "причина"      # отключить
```

Бот в Telegram на виртуальном мире. В `.env` нужны `BOT_TOKEN` и `OWNER_ID` — твой номер
в Telegram, его покажет @userinfobot. Остальным бот не отвечает. Перед первым запуском открой
бота и нажми «Старт»: сам он написать первым не может.

```bash
.venv/bin/python -m tests.bot
```

Тот же бот в Docker. Claude по подписке в контейнере входит по токену: выполни `claude setup-token`
и добавь в `.env` строку `CLAUDE_CODE_OAUTH_TOKEN=...`. Бот с одним токеном Telegram должен
работать в одном месте, поэтому сначала останови запущенный без Docker.

Команды выполняются из корня проекта:

```bash
docker compose -f docker/compose.yaml up -d --build
docker compose -f docker/compose.yaml logs agent
docker compose -f docker/compose.yaml down
```

Образа два: `exp-pi` (Node, pi, мост Claude) и `exp-agent` поверх него (Python и наш код).
Изменился только код — пересоберётся только верхний. Навыки и тесты копируются при сборке,
`logs/` и `skills/` подключаются с диска. `.dockerignore` лежит в корне: оттуда идёт сборка.

Успех показывает, что произошло в мире. Правдивость ответа читайте сами в `logs/`.

У агента нет `bash` и файлов, только тулы из `agent/tools.py`. Условия успеха ему не видны.
