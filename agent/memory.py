from __future__ import annotations

from dataclasses import asdict
from typing import Dict

from .models import UserPreference


class InMemoryPreferenceStore:
    def __init__(self) -> None:
        self._data: Dict[str, UserPreference] = {}

    def get(self, user_id: str) -> UserPreference:
        return self._data.get(user_id, UserPreference())

    def upsert(self, user_id: str, patch: dict) -> UserPreference:
        current = self.get(user_id)
        merged = asdict(current)
        for key, value in patch.items():
            if key in merged and value:
                merged[key] = value
        updated = UserPreference(**merged)
        self._data[user_id] = updated
        return updated
