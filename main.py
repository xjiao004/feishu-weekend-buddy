from __future__ import annotations

import json
import logging
import os
from typing import Any, Dict

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException

from agent.feishu import build_confirmed_card, build_weekend_card
from agent.lark_client import LarkClient
from agent.memory import InMemoryPreferenceStore
from agent.planner import generate_small_talk_reply, is_weekend_task_message, parse_intent, recommend

load_dotenv()

app = FastAPI(title="Feishu AI Weekend Buddy Agent", version="0.1.0")
store = InMemoryPreferenceStore()
logger = logging.getLogger("weekend_buddy")
logging.basicConfig(level=logging.INFO)


def verify_feishu_token(body: Dict[str, Any], *, strict: bool = True) -> None:
    expected = os.getenv("FEISHU_VERIFICATION_TOKEN", "").strip()
    if not expected:
        return
    got = str(body.get("token") or body.get("header", {}).get("token") or body.get("schema", "")).strip()
    if not got and not strict:
        logger.warning("verification token missing in callback body; skip due to non-strict mode")
        return
    if got != expected:
        raise HTTPException(status_code=401, detail="invalid feishu verification token")


def maybe_send_card_to_feishu(chat_id: str, open_id: str, card_payload: Dict[str, Any]) -> Dict[str, Any] | None:
    app_id = os.getenv("FEISHU_APP_ID", "").strip()
    app_secret = os.getenv("FEISHU_APP_SECRET", "").strip()
    if not app_id or not app_secret:
        logger.warning("FEISHU_APP_ID/FEISHU_APP_SECRET not configured; skip outbound send")
        return None
    client = LarkClient(app_id=app_id, app_secret=app_secret)
    if chat_id:
        try:
            return client.send_interactive_card(receive_id=chat_id, card_payload=card_payload, receive_id_type="chat_id")
        except Exception as exc:
            logger.exception("send by chat_id failed: %s", exc)
    if open_id:
        return client.send_interactive_card(receive_id=open_id, card_payload=card_payload, receive_id_type="open_id")
    return None


def maybe_send_text_to_feishu(chat_id: str, open_id: str, text: str) -> Dict[str, Any] | None:
    app_id = os.getenv("FEISHU_APP_ID", "").strip()
    app_secret = os.getenv("FEISHU_APP_SECRET", "").strip()
    if not app_id or not app_secret:
        logger.warning("FEISHU_APP_ID/FEISHU_APP_SECRET not configured; skip outbound text send")
        return None
    client = LarkClient(app_id=app_id, app_secret=app_secret)
    if chat_id:
        try:
            return client.send_text_message(receive_id=chat_id, text=text, receive_id_type="chat_id")
        except Exception as exc:
            logger.exception("send text by chat_id failed: %s", exc)
    if open_id:
        return client.send_text_message(receive_id=open_id, text=text, receive_id_type="open_id")
    return None


@app.get("/healthz")
def healthz() -> Dict[str, str]:
    return {"status": "ok"}


@app.post("/feishu/events")
def feishu_events(body: Dict[str, Any], x_lark_request_timestamp: str | None = Header(default=None)) -> Dict[str, Any]:
    verify_feishu_token(body, strict=True)

    if body.get("type") == "url_verification":
        return {"challenge": body.get("challenge", "")}

    event = body.get("event", {})
    sender = event.get("sender", {}).get("sender_id", {})
    user_id = sender.get("open_id", "demo-user")
    open_id = sender.get("open_id", "")
    message = event.get("message", {})
    text = message.get("content", "")
    chat_id = message.get("chat_id", "")
    logger.info("incoming event: user_id=%s chat_id=%s", user_id, chat_id)

    if text.startswith("{") and "text" in text:
        try:
            text = json.loads(text).get("text", "")
        except Exception:
            pass

    if not text:
        raise HTTPException(status_code=400, detail="missing text content")

    patch = parse_intent(text)
    is_task = is_weekend_task_message(text, patch)
    if not is_task:
        chat_reply = generate_small_talk_reply(text)
        outbound = None
        if chat_id or open_id:
            try:
                outbound = maybe_send_text_to_feishu(chat_id=chat_id, open_id=open_id, text=chat_reply)
            except Exception as exc:
                logger.exception("small-talk send failed: %s", exc)
                outbound = {"ok": False, "error": str(exc)}
        return {
            "ok": True,
            "mode": "chat",
            "received_at": x_lark_request_timestamp,
            "user_id": user_id,
            "chat_id": chat_id,
            "reply": chat_reply,
            "outbound_result": outbound,
        }

    preference = store.upsert(user_id, patch)
    result = recommend(preference)
    card_payload = build_weekend_card(preference, result)
    outbound = None
    if chat_id or open_id:
        try:
            outbound = maybe_send_card_to_feishu(chat_id=chat_id, open_id=open_id, card_payload=card_payload)
        except Exception as exc:
            logger.exception("outbound send failed: %s", exc)
            outbound = {"ok": False, "error": str(exc)}

    return {
        "ok": True,
        "received_at": x_lark_request_timestamp,
        "user_id": user_id,
        "chat_id": chat_id,
        "parsed_patch": patch,
        "outbound_result": outbound,
        "card_preview": card_payload,
    }


@app.post("/feishu/card-callback")
def feishu_card_callback(body: Dict[str, Any]) -> Dict[str, Any]:
    try:
        # Card callback verification is intentionally non-blocking to avoid client-side
        # "出错了，请稍后重试" caused by 4xx responses.
        if body.get("type") == "url_verification":
            return {"challenge": body.get("challenge", "")}

        action = body.get("action", {})
        if not action and isinstance(body.get("event"), dict):
            action = body.get("event", {}).get("action", {})
        value = {}
        if isinstance(action, dict):
            value = action.get("value", {}) or action.get("form_value", {}) or {}

        action_name = value.get("action_type") or value.get("action") or ""
        option_name = value.get("option_name", "该方案")
        option_index = value.get("option_index", "")
        invite_text = value.get("invite_text", "")

        open_id = body.get("open_id") or body.get("operator", {}).get("open_id", "") or body.get("user_id", "")
        open_chat_id = body.get("open_chat_id", "")

        logger.info(
            "card callback: action=%s option=%s open_chat_id=%s open_id=%s",
            action_name,
            option_name,
            open_chat_id,
            open_id,
        )

        if action_name == "confirm_plan":
            if not invite_text:
                invite_text = f"这周末想约个 {option_name}，有空一起吗？"
            content = f"已确认：方案 {option_index}（{option_name}）。已自动生成并回发邀约文案。"
            confirmed_card = build_confirmed_card(
                option_index=str(option_index or ""),
                option_name=option_name,
                invite_text=invite_text,
            )
            sent_any = False
            try:
                text_result = maybe_send_text_to_feishu(
                    chat_id=open_chat_id,
                    open_id=open_id,
                    text=(
                        f"已确认本周末计划：方案 {option_index}（{option_name}）。\n\n"
                        f"建议邀约文案：\n{invite_text}"
                    ),
                )
                if text_result:
                    sent_any = True
                sent_card = maybe_send_card_to_feishu(
                    chat_id=open_chat_id,
                    open_id=open_id,
                    card_payload=confirmed_card,
                )
                logger.info("confirmed card outbound result: %s", sent_card)
                if sent_card:
                    sent_any = True
            except Exception as exc:
                logger.exception("send confirm text failed: %s", exc)
            if sent_any:
                return {"toast": {"type": "success", "content": content}}
            return {"toast": {"type": "warning", "content": "已确认方案，但消息回发失败，请检查机器人发消息权限。"}}

        if action_name == "generate_invite":
            if not invite_text:
                invite_text = f"这周末想约个 {option_name}，有空一起吗？"
            try:
                sent = maybe_send_text_to_feishu(
                    chat_id=open_chat_id, open_id=open_id, text=f"建议邀约文案：\n{invite_text}"
                )
            except Exception as exc:
                logger.exception("send invite text failed: %s", exc)
                return {"toast": {"type": "error", "content": f"发送邀约失败：{exc}"}}
            if sent:
                return {"toast": {"type": "success", "content": "已回发邀约文案到当前会话。"}}
            return {"toast": {"type": "warning", "content": "没有可用会话可回发，请检查机器人权限。"}}

        if action_name == "send_to_group":
            if not invite_text:
                invite_text = f"这周末想约个 {option_name}，有空一起吗？"
            try:
                sent = maybe_send_text_to_feishu(
                    chat_id=open_chat_id,
                    open_id=open_id,
                    text=f"【周末组局邀约】\n{invite_text}",
                )
            except Exception as exc:
                logger.exception("send_to_group failed: %s", exc)
                return {"toast": {"type": "error", "content": f"发送到群聊失败：{exc}"}}
            if sent:
                return {"toast": {"type": "success", "content": "已发送到当前群聊。"}}
            return {"toast": {"type": "warning", "content": "未找到可发送会话。"}}

        if action_name == "mark_closed":
            close_text = f"✅ 已成局：方案 {option_index}（{option_name}）。祝大家周末玩得开心！"
            try:
                maybe_send_text_to_feishu(chat_id=open_chat_id, open_id=open_id, text=close_text)
            except Exception as exc:
                logger.exception("mark_closed send failed: %s", exc)
            return {"toast": {"type": "success", "content": "已标记为成局，并同步状态消息。"}}

        return {"toast": {"type": "info", "content": "已收到操作。"}}
    except Exception as exc:
        logger.exception("card callback fatal error: %s", exc)
        return {"toast": {"type": "error", "content": "操作已收到，但处理失败，请稍后再试。"}}


@app.post("/demo/plan")
def demo_plan(body: Dict[str, str]) -> Dict[str, Any]:
    user_id = body.get("user_id", "demo-user")
    text = body.get("text", "")
    patch = parse_intent(text)
    preference = store.upsert(user_id, patch)
    result = recommend(preference)
    return {"preference": preference.__dict__, "card": build_weekend_card(preference, result)}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host=os.getenv("APP_HOST", "0.0.0.0"),
        port=int(os.getenv("APP_PORT", "8000")),
        reload=os.getenv("DEBUG", "true").lower() == "true",
    )
