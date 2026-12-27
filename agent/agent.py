"""Прогон pi: без bash и файлов, только тулы дела. Модель и провайдера выбирает config.MODELS."""

import json
import os
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import config
from agent.tools import serve

TIMEOUT = 1800  # секунд на весь прогон
PROMPT = (Path(__file__).parent / "prompt.md").read_text()


@dataclass
class Meter:
    """Расход на дело, общий для всех прогонов."""

    steps: int = 0
    tokens: int = 0
    cost: float = 0.0

    def add(self, usage):
        self.steps += 1
        self.tokens += usage.get("totalTokens") or 0
        self.cost += (usage.get("cost") or {}).get("total") or 0

    def exhausted(self):
        if self.steps >= config.MAX_STEPS:
            return f"Лимит шагов: {config.MAX_STEPS}"
        if self.cost >= config.MAX_COST_USD:
            return f"Лимит бюджета: ${config.MAX_COST_USD}"
        return None


def show(message):
    """Сообщение pi в читаемом виде для лога."""
    content = message.get("content") or []
    if isinstance(content, str):
        content = [{"type": "text", "text": content}]
    lines = [f"--- {message['role']} {message.get('toolName', '')}".rstrip()]
    for part in content:
        if part["type"] == "toolCall":
            lines.append(
                f"вызов {part['name']}: {json.dumps(part['arguments'], ensure_ascii=False)}"
            )
        else:
            lines.append(
                part.get("text") or part.get("thinking") or f"[{part['type']}]"
            )
    if message.get("errorMessage"):
        lines.append(f"ошибка: {message['errorMessage']}")
    return "\n".join(lines)


@contextmanager
def pi(model, prompt, message, tools, mcp=None):
    """Команда pi, окружение и рабочая папка. Из инструментов только то, что передали."""
    model = config.model_id(model)
    extensions, bridge = [], config.PI_HOME / "npm/node_modules/pi-claude-bridge"
    if model.startswith("claude-bridge/"):
        if not bridge.is_dir():
            raise RuntimeError("Нет моста Claude: pi install npm:pi-claude-bridge")
        extensions = ["-e", str(bridge)]
    # Одна постоянная пустая папка: Claude Code заводит журнал на каждую рабочую папку.
    cwd = config.ROOT / "logs" / "pi-cwd"
    cwd.mkdir(parents=True, exist_ok=True)
    # Своя папка настроек: личные расширения, хуки и промпты не должны влиять на агента.
    with tempfile.TemporaryDirectory(prefix="exp-pi-") as home:
        for name in ("auth.json", "models.json"):  # входы и свои провайдеры берём из pi
            if (config.PI_HOME / name).exists():
                (Path(home) / name).symlink_to(config.PI_HOME / name)
        (Path(home) / "mcp.json").write_text(json.dumps({"mcpServers": mcp or {}}))
        (Path(home) / "claude-bridge.json").write_text(
            json.dumps(
                {"provider": {"userSettings": False, "systemPromptPreset": False}}
            )
        )
        env = {k: v for k, v in os.environ.items() if k != "BOT_TOKEN"}
        if extensions:  # иначе мост пойдёт по ключу, а не по подписке
            env = {k: v for k, v in env.items() if not k.startswith("ANTHROPIC_")}
        env |= {"PI_CODING_AGENT_DIR": home, "PI_OFFLINE": "1"}
        yield (
            [
                "pi",
                "--mode",
                "json",
                "--no-session",
                "--no-approve",
                "--no-skills",
                "--no-context-files",
                *extensions,
                *tools,
                "--model",
                model,
                "--system-prompt",
                prompt,
                message,
            ],
            env,
            cwd,
        )


def complete(model, prompt, message):
    """Один ответ модели без инструментов."""
    # Дело длинное, а аргумент командной строки ограничен: передаём файлом.
    with tempfile.NamedTemporaryFile("w", suffix=".md") as file:
        file.write(message)
        file.flush()
        with pi(model, prompt, f"@{file.name}", ["--no-tools"]) as run:
            messages, late = execute(*run, lambda _: True)
    answers = [m for m in messages if m["role"] == "assistant"]
    if late or not answers or answers[-1].get("errorMessage"):
        raise RuntimeError(
            f"Модель не ответила: {answers and answers[-1].get('errorMessage')}"
        )
    return "".join(p["text"] for p in answers[-1]["content"] if p["type"] == "text")


def execute(command, env, cwd, on_message):
    """Запускает pi и отдаёт сообщения по мере появления. on_message -> False останавливает."""
    messages, late = [], threading.Event()
    with tempfile.TemporaryFile("w+") as errors:
        process = subprocess.Popen(
            command,
            env=env,
            cwd=cwd,
            text=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=errors,
        )
        timer = threading.Timer(TIMEOUT, lambda: (late.set(), process.kill()))
        timer.start()
        stopped = False
        try:
            for line in process.stdout:
                event = json.loads(line) if line.startswith("{") else {}
                if event.get("type") == "message_end":
                    messages.append(event["message"])
                    if not on_message(event["message"]):
                        stopped = True
                        process.terminate()
                        break
            process.stdout.close()
            code = process.wait(30)
        finally:
            timer.cancel()
            process.kill()
        errors.seek(0)
        if code and not (late.is_set() or stopped):
            raise RuntimeError(f"pi завершился с кодом {code}: {errors.read()[-2000:]}")
    return messages, late.is_set()


def solve(model, case, reason, transcript, meter):
    """Один прогон pi. Возвращает ответ для человека."""
    prompt = PROMPT.replace("{today}", f"{case.services.today:%d.%m.%Y}")
    if case.skills:
        prompt += (
            "\n\nНавыки из прошлых дел, полный текст — get_skill(name):\n"
            + "\n".join(f"- {s.name}: {s.description}" for s in case.skills.values())
        )
    message = reason
    if case.journal:  # pi всё забыл, память дела — журнал
        message += "\n\nЖурнал дела:\n" + "\n".join(case.journal)
    case.log(reason)  # чтобы в следующий раз были видны и просьба, и ответы человека

    def on_message(message):
        if message["role"] == "system" and "mcp__assistant__" not in json.dumps(
            message
        ):
            raise RuntimeError("Тулы не дошли до модели")
        if message["role"] != "assistant":
            return True
        meter.add(message.get("usage") or {})
        return not meter.exhausted()

    with serve(case) as url:
        mcp = {
            "assistant": {
                "url": url,
                "exposure": "direct",
                "timeout": 600.0,
            },
        }
        with pi(model, prompt, message, ["--tools", "mcp__assistant__*"], mcp) as run:
            messages, late = execute(*run, on_message)
    transcript.append("\n===== pi =====\n" + "\n".join(show(m) for m in messages))
    if late:
        transcript.append(f"Прогон остановлен: дольше {TIMEOUT} с.")
        return "Агент не успел ответить."
    last = next((m for m in reversed(messages) if m["role"] == "assistant"), None)
    if last is None:
        raise RuntimeError("pi не дал ответа")
    if reason := meter.exhausted():
        transcript.append(reason)
        return f"Ответа нет: {reason}"
    if last.get("errorMessage"):  # сбой поставщика, а не решение агента
        raise RuntimeError(f"Модель недоступна: {last['errorMessage']}")
    return (
        "".join(p["text"] for p in last["content"] if p["type"] == "text")
        or "Ответа нет."
    )
