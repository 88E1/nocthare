from pathlib import Path
from typing import Dict, List, Optional

from ..config import cfg
from ..role import SystemRole
from .handler import Handler

CHAT_CACHE_LENGTH = int(cfg.get("CHAT_CACHE_LENGTH"))
CHAT_CACHE_PATH = Path(cfg.get("CHAT_CACHE_PATH"))


class DefaultHandler(Handler):
    def __init__(self, role: SystemRole, markdown: bool, color: Optional[str] = None) -> None:
        super().__init__(role, markdown)
        self.role = role
        # Override color if provided (e.g., for -s flag)
        if color is not None:
            self.color = color

    def make_messages(self, prompt: str) -> List[Dict[str, str]]:
        system_content = self._inject_system_context(self.role.role)
        messages = [
            {"role": "system", "content": system_content},
            {"role": "user", "content": prompt},
        ]
        return messages
