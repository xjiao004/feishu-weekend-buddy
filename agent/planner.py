from __future__ import annotations

import re

from .models import ActivityOption, AgentOutput, UserPreference

WEEKEND_TASK_KEYWORDS = [
    "周末",
    "这周",
    "本周",
    "周六",
    "周日",
    "活动",
    "组局",
    "约",
    "邀约",
    "预算",
    "地点",
    "去哪",
    "吃饭",
    "桌游",
    "电影",
    "露营",
    "夜跑",
    "排球",
    "羽毛球",
    "篮球",
    "足球",
]

SMALL_TALK_KEYWORDS = [
    "你好",
    "hi",
    "hello",
    "在吗",
    "哈哈",
    "早上好",
    "晚上好",
    "谢谢",
    "辛苦了",
]

KEY_ALIAS = {
    "activity": "activity",
    "活动": "activity",
    "availability": "availability",
    "时间": "availability",
    "location": "location",
    "地点": "location",
    "budget": "budget",
    "预算": "budget",
    "vibe": "vibe",
    "氛围": "vibe",
}


def _normalize_activity_phrase(raw: str) -> str:
    phrase = re.sub(r"[，。,.；;!！?？\s]+", " ", (raw or "").strip())
    phrase = phrase.strip(" ,，。.;；:：")
    # Trim common trailing intent words.
    phrase = re.sub(r"(吗|呀|呢|吧)$", "", phrase).strip()
    return phrase


def _infer_activity_from_text(text: str) -> str:
    """Infer activity phrase from natural language, not fixed categories."""
    # Patterns focus on user intent segments and keep extracted phrase as-is.
    patterns = [
        r"(?:想|要|准备|打算)(?:在[^，。,.；;]{0,16})?(?:约|去|来|一起)?([^，。,.；;]{2,24})",
        r"(?:周末|这周末|本周末)?(?:约|组|搞)([^，。,.；;]{2,24})",
        r"(?:一起|约几个人一起)([^，。,.；;]{2,24})",
        r"(?:去)([^，。,.；;]{2,24})",
    ]
    for p in patterns:
        m = re.search(p, text)
        if not m:
            continue
        candidate = _normalize_activity_phrase(m.group(1))
        # Filter generic fragments that are not activities.
        if candidate and candidate not in {"活动", "一下", "周末", "本周末"}:
            return candidate
    return ""


def _parse_kv(raw_text: str) -> dict:
    updates: dict = {}
    for chunk in re.split(r"[;\n；]", raw_text):
        if "=" not in chunk and "：" not in chunk and ":" not in chunk:
            continue
        if "=" in chunk:
            key, value = chunk.split("=", 1)
        elif "：" in chunk:
            key, value = chunk.split("：", 1)
        else:
            key, value = chunk.split(":", 1)
        norm_key = KEY_ALIAS.get(key.strip().lower()) or KEY_ALIAS.get(key.strip())
        if norm_key and value.strip():
            updates[norm_key] = value.strip()
    return updates


def _parse_natural_language(raw_text: str) -> dict:
    text = raw_text.strip()
    updates: dict = {}

    m = re.search(r"(周[一二三四五六日天][上下]午|周[一二三四五六日天]晚上|这周[末六日天][上下]午?)", text)
    if m:
        updates["availability"] = m.group(1)
    elif any(k in text for k in ["周末", "本周末"]):
        updates["availability"] = "周末"

    m = re.search(r"(预算)?\s*(\d{2,4}\s*[-~到至]\s*\d{2,4})\s*(元|块)?", text)
    if m:
        updates["budget"] = re.sub(r"\s+", "", m.group(2))
    elif any(k in text for k in ["预算不限", "不设预算"]):
        updates["budget"] = "预算不限"

    m = re.search(r"(在|去|到)([^，。,.；;]{2,16})(附近|一带|这边)?", text)
    if m:
        updates["location"] = m.group(2).strip()
    else:
        for p in ["静安寺", "徐汇", "陆家嘴", "五角场", "中关村", "三里屯", "天河", "南山"]:
            if p in text:
                updates["location"] = p
                break

    inferred_activity = _infer_activity_from_text(text)
    if inferred_activity:
        updates["activity"] = inferred_activity

    activity_map = [
        ("桌游", "桌游局"),
        ("喝一杯", "小酒馆聊天"),
        ("酒吧", "小酒馆聊天"),
        ("看电影", "电影"),
        ("爬山", "户外徒步"),
        ("露营", "露营"),
        ("排球", "排球"),
        ("羽毛球", "羽毛球"),
        ("篮球", "篮球"),
        ("足球", "足球"),
        ("夜跑", "夜跑"),
        ("吃饭", "聚餐"),
        ("密室", "密室逃脱"),
        ("KTV", "KTV"),
    ]
    if "activity" not in updates:
        for kw, val in activity_map:
            if kw in text:
                updates["activity"] = val
                break

    if any(k in text for k in ["熟人", "不尬", "轻松"]):
        updates["vibe"] = "轻松、熟人局、不要太尬"
    elif any(k in text for k in ["热闹", "high", "嗨"]):
        updates["vibe"] = "热闹、外向、偏社牛"
    elif any(k in text for k in ["安静", "chill"]):
        updates["vibe"] = "安静、chill"

    return updates


def parse_intent(raw_text: str) -> dict:
    kv_updates = _parse_kv(raw_text)
    nl_updates = _parse_natural_language(raw_text)
    return {**nl_updates, **kv_updates}


def is_weekend_task_message(raw_text: str, parsed_patch: dict) -> bool:
    if parsed_patch:
        return True
    text = raw_text.lower().strip()
    return any(k in text for k in WEEKEND_TASK_KEYWORDS)


def generate_small_talk_reply(raw_text: str) -> str:
    text = (raw_text or "").strip().lower()
    if any(k in text for k in ["你好", "hi", "hello"]):
        return "你好呀，我在～要不要我帮你顺手组个周末局？你可以直接说“周六晚上徐汇，预算200内，想轻松吃饭聊天”。"
    if any(k in text for k in ["谢谢", "辛苦", "thx", "thanks"]):
        return "不客气！如果你愿意，我也可以继续帮你把周末计划推进到“已成局”。"
    if any(k in text for k in ["在吗"]):
        return "在的！你可以直接告诉我活动、时间、地点、预算和想要的氛围，我来帮你出方案并生成邀约文案。"
    if any(k in text for k in ["哈哈", "hhh"]):
        return "哈哈，懂你～要不要顺便把这个周末安排上？"
    return (
        "我可以陪你闲聊，也可以帮你快速组周末局。"
        "如果要组局，直接发一句："
        "“周六下午静安寺附近，预算100-200，想轻松熟人局”。"
    )


def recommend(preference: UserPreference) -> AgentOutput:
    activity = (preference.activity or "").strip()
    budget_text = preference.budget if preference.budget else "人均 80-150"
    option_blueprints = [
        (
            f"{preference.location} {activity} 标准局",
            f"严格围绕“{activity}”展开，时间落在 {preference.availability}，适配“{preference.vibe}”氛围。",
            "2-3 位同部门熟人 + 1 位跨团队朋友",
            budget_text,
        ),
        (
            f"{preference.location} {activity} + 轻社交收尾",
            "先围绕主活动成局，再安排短时收尾环节，通常更容易确认到场。",
            "愿意参与该活动的同事/朋友，小群 4-8 人",
            budget_text,
        ),
        (
            f"{preference.location} {activity} 新手友好局",
            "降低门槛，兼顾没经验的人，能提升报名率并减少临时放鸽子。",
            "1-2 位组织型朋友 + 3-5 位轻熟人",
            budget_text,
        ),
        (
            f"{preference.location} {activity} 高效速成局",
            "节奏更紧凑，目标是快速约齐、快速开局，适合临近周末临时成团。",
            "决策快的核心成员 2-4 人 + 可替补成员",
            budget_text,
        ),
    ]

    options = []
    for name, reason, buddy_type, estimated_cost in option_blueprints:
        options.append(
            ActivityOption(
                name=name,
                reason=reason,
                buddy_type=buddy_type,
                estimated_cost=estimated_cost,
                timing=preference.availability,
            )
        )
    invite = (
        f"这周 {preference.availability} 有人一起吗？我想在 {preference.location} 约个"
        f"“{preference.activity}”局，预算 {preference.budget}，主打 {preference.vibe}。"
        "有空的话我来拉个小群定时间～"
    )
    return AgentOutput(
        summary="我帮你把偏好转成了可执行计划，下面给你 4 个可直接挑选的方案。",
        options=options,
        invite_text=invite,
    )
