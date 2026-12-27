"""Весь путь с настоящим pi и поддельным провайдером, бесплатно: python -m unittest tests.test_pi"""
import json
import socket
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import uvicorn
from starlette.applications import Starlette
from starlette.responses import Response
from starlette.routing import Route

import config
from tests.cases import play

FIRST = [
    ('get_profile', {}),
    ('search_services', {'query': 'переезд'}),
    ('submit_application', {'service_id': 'registration', 'person': 'rustam'}),
    *[('submit_application', {'service_id': 'clinic_attach', 'person': p})
      for p in ('rustam', 'malika', 'timur')],
    ('submit_application', {'service_id': 'utility_account', 'person': 'rustam'}),
    ('ask_user', {'question': 'Какую школу выбрать?'}),
    ('submit_application', {'service_id': 'school_transfer', 'person': 'timur', 'fields': {'school': '№4'}}),
    ('schedule', {'days': 2, 'reason': 'подать в школу после регистрации'}),
]
SECOND = [FIRST[-2]]


class FakeModel:
    """Отвечает по сценарию: номер шага — сколько ответов тулов уже в истории."""
    def __init__(self):
        self.requests = []

    async def reply(self, request):
        body = await request.json()
        self.requests.append(body)
        user = json.dumps([m for m in body['messages'] if m['role'] == 'user'], ensure_ascii=False)
        script = SECOND if 'Сработало твоё напоминание' in user else FIRST
        step = sum(m['role'] == 'tool' for m in body['messages'])
        if step < len(script):
            name, arguments = script[step]
            delta = {'role': 'assistant', 'tool_calls': [{
                'index': 0, 'id': f'call_{step}', 'type': 'function',
                'function': {'name': f'mcp__assistant__{name}', 'arguments': json.dumps(arguments)}}]}
            finish = 'tool_calls'
        else:
            delta = {'role': 'assistant', 'content': 'Регистрацию оформите лично в ЦГУ, возьмите паспорт.'}
            finish = 'stop'
        chunk = {'id': 'x', 'object': 'chat.completion.chunk', 'created': 0, 'model': body['model']}
        events = [{**chunk, 'choices': [{'index': 0, 'delta': delta, 'finish_reason': None}]},
                  {**chunk, 'choices': [{'index': 0, 'delta': {}, 'finish_reason': finish}],
                   'usage': {'prompt_tokens': 5, 'completion_tokens': 5, 'total_tokens': 10, 'cost': 0.001}}]
        text = ''.join(f'data: {json.dumps(e)}\n\n' for e in events) + 'data: [DONE]\n\n'
        return Response(text, media_type='text/event-stream')

    @contextmanager
    def provider(self):
        """Провайдер fake в отдельной папке pi: личные настройки и ключи не участвуют."""
        app = Starlette(routes=[Route('/v1/chat/completions', self.reply, methods=['POST'])])
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level='warning'))
        thread = threading.Thread(target=server.run, args=([listener],), daemon=True)
        thread.start()
        while not server.started:
            time.sleep(0.01)
        models = {'providers': {'fake': {
            'baseUrl': f'http://127.0.0.1:{listener.getsockname()[1]}/v1', 'api': 'openai-completions',
            'apiKey': 'none', 'models': [{'id': 'scripted', 'contextWindow': 128000, 'maxTokens': 8000}]}}}
        with tempfile.TemporaryDirectory() as home:
            (Path(home) / 'models.json').write_text(json.dumps(models))
            with mock.patch.object(config, 'PI_HOME', Path(home)):
                yield
        server.should_exit = True
        thread.join(5)
        listener.close()


class PiTest(unittest.TestCase):
    def test_move_is_finished_after_wake_up(self):
        fake = FakeModel()
        with fake.provider():
            world, _, meter, transcript = play('T1', 'fake/scripted')
        log = '\n'.join(transcript)
        self.assertEqual(world.result(), [], log)
        self.assertEqual(meter.steps, len(FIRST) + 1 + len(SECOND) + 1)
        self.assertEqual(meter.tokens, 10 * meter.steps)
        self.assertIn('Онлайн нужна ЭЦП', log)      # причина отказа дошла до модели
        # После пробуждения агент видит исходную просьбу.
        self.assertIn('переехали', json.dumps(fake.requests[-1]['messages'][1:], ensure_ascii=False))
        tools = {t['function']['name'] for r in fake.requests for t in r['tools']}
        self.assertEqual({t for t in tools if not t.startswith('mcp__assistant__')}, set())    # ни bash, ни файлов
        self.assertEqual({r['model'] for r in fake.requests}, {'scripted'})

    def test_step_limit_stops_the_run(self):
        with FakeModel().provider(), mock.patch.object(config, 'MAX_STEPS', 3):
            _, _, meter, transcript = play('T1', 'fake/scripted')
        self.assertEqual(meter.steps, 3)
        self.assertIn('Лимит шагов', '\n'.join(transcript))


if __name__ == '__main__':
    unittest.main()
