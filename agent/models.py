from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


@dataclass
class UserPreference:
    activity: str = "吃饭+轻社交"
    availability: str = "周六晚上"
    location: str = "公司附近 5km"
    budget: str = "人均 100-200"
    vibe: str = "轻松、不要太尬"


@dataclass
class ActivityOption:
    name: str
    reason: str
    buddy_type: str
    estimated_cost: str
    timing: str


@dataclass
class AgentOutput:
    summary: str
    options: List[ActivityOption] = field(default_factory=list)
    invite_text: str = ""
