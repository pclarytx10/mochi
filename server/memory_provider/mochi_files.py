"""Memory provider that puts this device's memory files into the prompt."""
from plugins_func.functions.mochi_memory import prompt_block

from ..base import MemoryProviderBase


class MemoryProvider(MemoryProviderBase):
    def __init__(self, config, summary_memory=None):
        super().__init__(config)

    async def save_memory(self, msgs, session_id=None):
        return None  # The model saves through the memory tool as it goes.

    async def query_memory(self, query: str) -> str:
        return prompt_block(self.role_id)
