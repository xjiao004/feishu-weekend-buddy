from __future__ import annotations

from typing import Any, Dict, List

from .models import AgentOutput, UserPreference


def build_weekend_card(preference: UserPreference, result: AgentOutput) -> Dict[str, Any]:
    elements: List[Dict[str, Any]] = [
        {
            "tag": "div",
            "text": {
                "tag": "lark_md",
                "content": (
                    f"**Weekend Buddy 建议**\n"
                    f"- 活动偏好：{preference.activity}\n"
                    f"- 时间：{preference.availability}\n"
                    f"- 地点：{preference.location}\n"
                    f"- 预算：{preference.budget}\n"
                    f"- 氛围：{preference.vibe}\n\n"
                    f"{result.summary}"
                ),
            },
        }
    ]

    for i, option in enumerate(result.options, 1):
        option_invite_text = (
            f"这周 {option.timing} 想约个 {option.name}，"
            f"预算大概 {option.estimated_cost}，氛围希望是 {preference.vibe}。"
            "有空一起吗？我来拉群定具体时间。"
        )
        elements.append(
            {
                "tag": "div",
                "text": {
                    "tag": "lark_md",
                    "content": (
                        f"**方案 {i}: {option.name}**\n"
                        f"- Why: {option.reason}\n"
                        f"- 推荐搭子类型: {option.buddy_type}\n"
                        f"- 时间: {option.timing}\n"
                        f"- 预算: {option.estimated_cost}"
                    ),
                },
            }
        )
        elements.append(
            {
                "tag": "action",
                "actions": [
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": f"确认方案 {i}"},
                        "type": "primary",
                        "value": {
                            "action_type": "confirm_plan",
                            "option_index": str(i),
                            "option_name": option.name,
                            "plan_summary": f"方案 {i}：{option.name}",
                            "invite_text": option_invite_text,
                        },
                    },
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": f"生成方案 {i} 邀约"},
                        "value": {
                            "action_type": "generate_invite",
                            "option_index": str(i),
                            "option_name": option.name,
                            "invite_text": option_invite_text,
                        },
                    },
                ],
            }
        )
    elements.append({"tag": "hr"})
    elements.append(
        {
            "tag": "div",
            "text": {"tag": "lark_md", "content": f"**邀约文案**\n{result.invite_text}"},
        }
    )
    return {
        "msg_type": "interactive",
        "card": {
            "config": {"wide_screen_mode": True},
            "header": {
                "title": {"tag": "plain_text", "content": "Feishu AI Weekend Buddy"},
            },
            "elements": elements,
        },
    }


def build_confirmed_card(option_index: str, option_name: str, invite_text: str) -> Dict[str, Any]:
    return {
        "msg_type": "interactive",
        "card": {
            "config": {"wide_screen_mode": True},
            "header": {
                "title": {"tag": "plain_text", "content": "Weekend Buddy · Confirmed"},
            },
            "elements": [
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": (
                            "✅ **计划已确认**\n"
                            f"- 方案：{option_index}（{option_name}）\n"
                            "- 状态：已进入邀约推进阶段\n"
                            "- 下一步：将邀约文案发到目标群并收集回应"
                        ),
                    },
                },
                {"tag": "hr"},
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": f"**推荐邀约文案**\n{invite_text}",
                    },
                },
                {
                    "tag": "note",
                    "elements": [
                        {
                            "tag": "plain_text",
                            "content": "Tip: 可填写目标ID后点击“发送到指定对象”，支持群聊(chat_id, oc_)和个人(open_id, ou_)。",
                        }
                    ],
                },
                {
                    "tag": "form",
                    "name": "send_target_form",
                    "elements": [
                        {
                            "tag": "select_static",
                            "placeholder": {"tag": "plain_text", "content": "选择目标类型（默认应用内所有人）"},
                            "value": "all_open_ids",
                            "name": "target_type",
                            "options": [
                                {"text": {"tag": "plain_text", "content": "应用内所有已触达用户"}, "value": "all_open_ids"},
                                {"text": {"tag": "plain_text", "content": "群聊 chat_id (oc_...)"}, "value": "chat_id"},
                                {"text": {"tag": "plain_text", "content": "个人 open_id (ou_...)"}, "value": "open_id"},
                            ],
                        },
                        {
                            "tag": "input",
                            "label": {"tag": "plain_text", "content": "目标ID（选填）"},
                            "name": "target_id",
                            "required": False,
                            "placeholder": {"tag": "plain_text", "content": "选择个人/群聊时填写；全员发送可留空"},
                        },
                        {
                            "tag": "button",
                            "name": "send_target_submit",
                            "action_type": "form_submit",
                            "text": {"tag": "lark_md", "content": "发送到指定对象"},
                            "type": "primary",
                            "value": {
                                "action_type": "send_anywhere",
                                "option_index": str(option_index),
                                "option_name": option_name,
                                "invite_text": invite_text,
                            },
                        },
                    ],
                },
                {
                    "tag": "action",
                    "actions": [
                        {
                            "tag": "button",
                            "text": {"tag": "plain_text", "content": "标记已成局"},
                            "value": {
                                "action_type": "mark_closed",
                                "option_index": str(option_index),
                                "option_name": option_name,
                            },
                        }
                    ],
                },
            ],
        },
    }
