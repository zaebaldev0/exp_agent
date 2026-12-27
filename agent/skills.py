"""Навыки: общие способы, найденные в решённых делах. Навык — совет, прав он не даёт.

skills/active — видит агент; skills/rejected — не видит, но помним, кто и почему отклонил.
Человеку: python -m agent.skills [reject|restore] имя "причина"
"""

import re
import sys
from dataclasses import dataclass
from pathlib import Path

import config

LIMIT = 20  # активных навыков: каждый занимает строку промпта на каждом шаге
MAX_DESCRIPTION = 120
MAX_BODY = 1200


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    body: str
    rejected_by: str = ""  # human или check
    reason: str = ""

    def dump(self):
        head = {
            "name": self.name,
            "description": self.description,
            "rejected_by": self.rejected_by,
            "reason": self.reason,
        }
        lines = [f"{k}: {' '.join(v.split())}" for k, v in head.items() if v]
        return "\n".join(["---", *lines, "---", self.body.strip(), ""])

    @classmethod
    def load(cls, path):
        _, head, body = path.read_text().split("---\n", 2)
        return cls(
            body=body.strip(), **dict(line.split(": ", 1) for line in head.splitlines())
        )


class Library:
    def __init__(self, folder=config.ROOT / "skills"):
        self.folder = Path(folder)

    def _all(self, kind):
        return {
            p.stem: Skill.load(p) for p in sorted((self.folder / kind).glob("*.md"))
        }

    def active(self):
        return self._all("active")

    def rejected(self):
        return self._all("rejected")

    def _save(self, kind, skill):
        (self.folder / kind).mkdir(parents=True, exist_ok=True)
        (self.folder / kind / f"{skill.name}.md").write_text(skill.dump())

    def problems(self, skill, private=()):
        """Почему навык нельзя даже проверять. private — слова о человеке, которых быть не должно."""
        found = []
        if not re.fullmatch(r"[a-z][a-z0-9-]{2,40}", skill.name):
            return ["имя: латиница, цифры и дефис"]
        if not 0 < len(skill.description) <= MAX_DESCRIPTION:
            found.append(f"описание: до {MAX_DESCRIPTION} знаков")
        if not 0 < len(skill.body) <= MAX_BODY:
            found.append(f"текст: до {MAX_BODY} знаков")
        text = f"{skill.name} {skill.description} {skill.body}".lower()
        if leaked := [w for w in private if w.lower() in text]:
            found.append(f"личные данные: {', '.join(leaked)}")
        old = self.rejected().get(skill.name)
        if old and old.rejected_by == "human":
            found.append(f"отклонён человеком: {old.reason}")
        active = self.active()
        if skill.name in active:
            found.append("такой навык уже есть")
        if len(active) >= LIMIT:
            found.append(f"уже {LIMIT} навыков, сначала убери лишний")
        return found

    def accept(self, skill):
        self._save("active", skill)
        (self.folder / "rejected" / f"{skill.name}.md").unlink(missing_ok=True)

    def reject(self, skill, by, reason):
        self._save(
            "rejected", Skill(skill.name, skill.description, skill.body, by, reason)
        )
        (self.folder / "active" / f"{skill.name}.md").unlink(missing_ok=True)


def main():
    library, args = Library(), sys.argv[1:]
    if len(args) == 3 and args[0] == "reject" and args[1] in library.active():
        library.reject(library.active()[args[1]], "human", args[2])
    elif len(args) == 2 and args[0] == "restore" and args[1] in library.rejected():
        old = library.rejected()[args[1]]
        library.accept(Skill(old.name, old.description, old.body))
    elif args:
        sys.exit(__doc__)
    for skill in library.active().values():
        print(f"включён   {skill.name}: {skill.description}")
    for skill in library.rejected().values():
        print(f"отклонён  {skill.name} ({skill.rejected_by}): {skill.reason}")


if __name__ == "__main__":
    main()
