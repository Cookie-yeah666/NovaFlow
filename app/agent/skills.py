from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.agent.store import AgentStore


FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)


def parse_skill(content: str, fallback_name: str) -> tuple[str, str, str]:
    name = fallback_name
    description = ""
    body = content
    match = FRONTMATTER_RE.match(content)
    if match:
        body = content[match.end():]
        for line in match.group(1).splitlines():
            if ":" not in line:
                continue
            key, value = line.split(":", 1)
            if key.strip() == "name" and value.strip():
                name = value.strip().strip("\"'")
            elif key.strip() == "description" and value.strip():
                description = value.strip().strip("\"'")
    if not description:
        for line in body.splitlines():
            text = line.strip().lstrip("#").strip()
            if text:
                description = text[:240]
                break
    return name.strip()[:80], description, body.strip()


class SkillRegistry:
    def __init__(self, store: AgentStore, root: Path) -> None:
        self.store = store
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def import_skill(self, owner_id: str, filename: str, content: str) -> dict[str, Any]:
        fallback = Path(filename).stem or "skill"
        name, description, body = parse_skill(content, fallback)
        return self.store.upsert_skill(
            owner_id,
            name=name,
            description=description,
            content=body,
        )

    def catalog(self, owner_id: str) -> str:
        skills = self.store.list_skills(owner_id)
        if not skills:
            return "当前没有额外 Skill。"
        return "\n".join(
            f"- {item['name']}: {item['description']}" for item in skills[:50]
        )
