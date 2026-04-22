# Short Write-up - Feishu AI Weekend Buddy Agent

## Problem & MVP scope
- Problem: users有周末社交意图，但难以快速落到确认计划。
- MVP: 在飞书内完成意图捕捉、推荐解释、邀约推进闭环。

## How AI/LLMs used
- 当前使用轻量规则+模板生成确保稳定交付；
- 后续可接 LLM 做自然语言偏好推断与多轮协调。

## Build notes
- 优先做端到端闭环（收消息 -> 出卡片 -> 按钮回调 -> 回发邀约）
- 有意不做：持久化数据库、复杂日程冲突求解、外部地点API。

## V2 roadmap
- LLM 多轮追问补全偏好
- 结合地图/天气/活动API
- RSVP 跟进与自动催办
