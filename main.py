from __future__ import annotations

import json
import logging
import os
import threading
import time
from typing import Any, Dict

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request

from agent.feishu import build_confirmed_card, build_weekend_card
from agent.lark_client import LarkClient
from agent.memory import InMemoryPreferenceStore
from agent.planner import parse_intent, recommend

load_dotenv()

app = FastAPI(title="Feishu AI Weekend Buddy Agent", version="0.1.0")
store = InMemoryPreferenceStore()
logger = logging.getLogger("weekend_buddy")
logging.basicConfig(level=logging.INFO)
recent_chat_by_open_id: Dict[str, str] = {}
recent_action_dedup: Dict[str, float] = {}
known_open_ids: Dict[str, float] = {}
directory_open_ids_cache: Dict[str, Any] = {"fetched_at": 0.0, "open_ids": set()}
recent_event_dedup: Dict[str, float] = {}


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


def maybe_send_text_to_target(receive_id: str, receive_id_type: str, text: str) -> Dict[str, Any] | None:
    app_id = os.getenv("FEISHU_APP_ID", "").strip()
    app_secret = os.getenv("FEISHU_APP_SECRET", "").strip()
    if not app_id or not app_secret:
        logger.warning("FEISHU_APP_ID/FEISHU_APP_SECRET not configured; skip outbound text send")
        return None
    if receive_id_type not in {"chat_id", "open_id"}:
        raise ValueError(f"unsupported receive_id_type: {receive_id_type}")
    client = LarkClient(app_id=app_id, app_secret=app_secret)
    return client.send_text_message(receive_id=receive_id, text=text, receive_id_type=receive_id_type)


def _remember_known_open_id(open_id: str) -> None:
    if open_id.startswith("ou_"):
        known_open_ids[open_id] = time.time()


def _fetch_directory_open_ids_cached(ttl_seconds: float = 300.0) -> set[str]:
    now = time.time()
    cached_at = float(directory_open_ids_cache.get("fetched_at") or 0.0)
    cached_ids = directory_open_ids_cache.get("open_ids")
    if isinstance(cached_ids, set) and now - cached_at <= ttl_seconds:
        return cached_ids
    app_id = os.getenv("FEISHU_APP_ID", "").strip()
    app_secret = os.getenv("FEISHU_APP_SECRET", "").strip()
    if not app_id or not app_secret:
        return set()
    client = LarkClient(app_id=app_id, app_secret=app_secret)
    try:
        ids = client.list_scoped_open_ids()
    except Exception as exc:
        logger.warning("fetch contact scopes failed, fallback to touched users: %s", exc)
        return set()
    directory_open_ids_cache["fetched_at"] = now
    directory_open_ids_cache["open_ids"] = ids
    return ids


def _extract_callback_event_id(body: Dict[str, Any]) -> str:
    header = body.get("header", {})
    event = body.get("event", {})
    candidates = [
        header.get("event_id") if isinstance(header, dict) else "",
        event.get("event_id") if isinstance(event, dict) else "",
        body.get("event_id"),
    ]
    for value in candidates:
        v = str(value or "").strip()
        if v:
            return v
    return ""


def _is_duplicate_event(event_id: str, ttl_seconds: float = 90.0) -> bool:
    if not event_id:
        return False
    now_ts = time.time()
    expired = [k for k, ts in recent_event_dedup.items() if now_ts - ts > ttl_seconds]
    for key in expired:
        recent_event_dedup.pop(key, None)
    if event_id in recent_event_dedup:
        logger.info("duplicate callback event ignored: event_id=%s", event_id)
        return True
    recent_event_dedup[event_id] = now_ts
    return False


def _extract_form_scalar(raw_value: Any) -> str:
    """Best-effort normalize Feishu form values to plain string."""
    if raw_value is None:
        return ""
    if isinstance(raw_value, str):
        return raw_value.strip()
    if isinstance(raw_value, (int, float, bool)):
        return str(raw_value).strip()
    if isinstance(raw_value, dict):
        for key in ("value", "selected_option", "option", "id", "text"):
            if key in raw_value:
                return _extract_form_scalar(raw_value.get(key))
    if isinstance(raw_value, list):
        for item in raw_value:
            val = _extract_form_scalar(item)
            if val:
                return val
    return ""


def _resolve_target_type_and_id(value: Dict[str, Any]) -> tuple[str, str]:
    target_type = _extract_form_scalar(value.get("target_type")) or "all_open_ids"
    target_id = _extract_form_scalar(value.get("target_id"))
    if not target_id:
        target_id = _find_first_target_id(value)
    # Auto-correct target_type by id prefix to tolerate form return variance.
    if target_id.startswith("ou_"):
        target_type = "open_id"
    elif target_id.startswith("oc_"):
        target_type = "chat_id"
    return target_type, target_id


def _find_first_target_id(node: Any) -> str:
    """Recursively find first oc_/ou_ id in callback payload."""
    if isinstance(node, str):
        s = node.strip()
        if s.startswith("oc_") or s.startswith("ou_"):
            return s
        return ""
    if isinstance(node, dict):
        for v in node.values():
            found = _find_first_target_id(v)
            if found:
                return found
        return ""
    if isinstance(node, list):
        for item in node:
            found = _find_first_target_id(item)
            if found:
                return found
        return ""
    return ""


def _extract_callback_chat_id(body: Dict[str, Any]) -> str:
    candidates = [
        body.get("open_chat_id"),
        body.get("chat_id"),
        body.get("event", {}).get("open_chat_id") if isinstance(body.get("event"), dict) else "",
        body.get("event", {}).get("chat_id") if isinstance(body.get("event"), dict) else "",
        body.get("context", {}).get("open_chat_id") if isinstance(body.get("context"), dict) else "",
        body.get("context", {}).get("chat_id") if isinstance(body.get("context"), dict) else "",
    ]
    for value in candidates:
        v = str(value or "").strip()
        if v.startswith("oc_"):
            return v
    return ""


def _extract_callback_open_id(body: Dict[str, Any]) -> str:
    operator = body.get("operator", {})
    event = body.get("event", {}) if isinstance(body.get("event"), dict) else {}
    candidates = [
        body.get("open_id"),
        body.get("user_id"),
        operator.get("open_id") if isinstance(operator, dict) else "",
        operator.get("operator_id", {}).get("open_id")
        if isinstance(operator, dict) and isinstance(operator.get("operator_id"), dict)
        else "",
        event.get("open_id"),
        event.get("user_id"),
        event.get("operator", {}).get("open_id")
        if isinstance(event.get("operator"), dict)
        else "",
    ]
    for value in candidates:
        v = str(value or "").strip()
        if v.startswith("ou_"):
            return v
    return ""


def _remember_chat_binding(open_id: str, chat_id: str) -> None:
    if open_id.startswith("ou_") and chat_id.startswith("oc_"):
        recent_chat_by_open_id[open_id] = chat_id


def _resolve_chat_id(open_id: str, callback_chat_id: str) -> str:
    if callback_chat_id.startswith("oc_"):
        return callback_chat_id
    if open_id.startswith("ou_"):
        remembered = recent_chat_by_open_id.get(open_id, "")
        if remembered.startswith("oc_"):
            logger.info("fallback chat_id from cache for open_id=%s", open_id)
            return remembered
    return ""


def _cleanup_recent_action_dedup(now_ts: float, ttl_seconds: float = 8.0) -> None:
    expired = [k for k, ts in recent_action_dedup.items() if now_ts - ts > ttl_seconds]
    for key in expired:
        recent_action_dedup.pop(key, None)


def _is_duplicate_card_action(
    *,
    action_name: str,
    option_index: str,
    option_name: str,
    open_id: str,
    open_chat_id: str,
    value: Dict[str, Any],
) -> bool:
    now_ts = time.time()
    _cleanup_recent_action_dedup(now_ts)
    dedup_key = json.dumps(
        {
            "a": action_name,
            "i": option_index,
            "n": option_name,
            "ou": open_id,
            "oc": open_chat_id,
            "t": _extract_form_scalar(value.get("target_type")),
            "id": _extract_form_scalar(value.get("target_id")),
            "v": _extract_form_scalar(value.get("invite_text")),
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    if dedup_key in recent_action_dedup:
        logger.info("duplicate card action ignored: %s", dedup_key)
        return True
    recent_action_dedup[dedup_key] = now_ts
    return False


def _send_confirm_followups(
    *,
    open_chat_id: str,
    open_id: str,
    option_index: str,
    option_name: str,
    invite_text: str,
) -> None:
    """Send follow-up card out-of-band to keep callback fast."""
    confirmed_card = build_confirmed_card(
        option_index=str(option_index or ""),
        option_name=option_name,
        invite_text=invite_text,
    )
    try:
        sent_card = maybe_send_card_to_feishu(
            chat_id=open_chat_id,
            open_id=open_id,
            card_payload=confirmed_card,
        )
        logger.info("confirm followups sent: card=%s", bool(sent_card))
    except Exception as exc:
        logger.exception("confirm followups failed: %s", exc)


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
    _remember_chat_binding(open_id=open_id, chat_id=chat_id)
    _remember_known_open_id(open_id)
    logger.info("incoming event: user_id=%s chat_id=%s", user_id, chat_id)

    if text.startswith("{") and "text" in text:
        try:
            text = json.loads(text).get("text", "")
        except Exception:
            pass

    if not text:
        raise HTTPException(status_code=400, detail="missing text content")

    patch = parse_intent(text)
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


def _handle_feishu_card_callback(body: Dict[str, Any], request_path: str = "") -> Dict[str, Any]:
    try:
        probe_keys = ",".join(sorted(body.keys()))
        logger.info(
            "CARD_CALLBACK_PROBE_HIT path=%s type=%s has_action=%s keys=%s",
            request_path or "<unknown>",
            body.get("type", ""),
            bool(body.get("action") or (isinstance(body.get("event"), dict) and body.get("event", {}).get("action"))),
            probe_keys,
        )
        # Card callback verification is intentionally non-blocking to avoid client-side
        # "出错了，请稍后重试" caused by 4xx responses.
        if body.get("type") == "url_verification":
            return {"challenge": body.get("challenge", "")}
        event_id = _extract_callback_event_id(body)
        if _is_duplicate_event(event_id):
            return {"toast": {"type": "info", "content": "操作已接收，请勿重复点击。"}}

        action = body.get("action", {})
        if not action and isinstance(body.get("event"), dict):
            action = body.get("event", {}).get("action", {})
        value = {}
        if isinstance(action, dict):
            action_value = action.get("value", {}) or {}
            form_value = action.get("form_value", {}) or {}
            if isinstance(action_value, dict):
                value.update(action_value)
            if isinstance(form_value, dict):
                value.update(form_value)
        # Some callback payloads place form values at top-level or under event.
        body_form_value = body.get("form_value", {}) or {}
        event_form_value = (
            body.get("event", {}).get("form_value", {})
            if isinstance(body.get("event"), dict)
            else {}
        ) or {}
        if isinstance(body_form_value, dict):
            value.update(body_form_value)
        if isinstance(event_form_value, dict):
            value.update(event_form_value)

        action_name = value.get("action_type") or value.get("action") or ""
        option_name = value.get("option_name", "该方案")
        option_index = value.get("option_index", "")
        invite_text = value.get("invite_text", "")

        open_id = _extract_callback_open_id(body)
        open_chat_id = _resolve_chat_id(open_id=open_id, callback_chat_id=_extract_callback_chat_id(body))
        _remember_known_open_id(open_id)

        logger.info(
            "card callback: action=%s option=%s open_chat_id=%s open_id=%s",
            action_name,
            option_name,
            open_chat_id,
            open_id,
        )
        if action_name in {"confirm_plan", "mark_closed"} and _is_duplicate_card_action(
            action_name=action_name,
            option_index=str(option_index or ""),
            option_name=option_name,
            open_id=open_id,
            open_chat_id=open_chat_id,
            value=value,
        ):
            return {"toast": {"type": "info", "content": "操作已接收，请勿重复点击。"}}

        if action_name == "confirm_plan":
            if not invite_text:
                invite_text = f"这周末想约个 {option_name}，有空一起吗？"
            threading.Thread(
                target=_send_confirm_followups,
                kwargs={
                    "open_chat_id": open_chat_id,
                    "open_id": open_id,
                    "option_index": str(option_index or ""),
                    "option_name": option_name,
                    "invite_text": invite_text,
                },
                daemon=True,
            ).start()
            return {
                "toast": {
                    "type": "success",
                    "content": f"已确认：方案 {option_index}（{option_name}），正在回发邀约信息。",
                }
            }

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

        if action_name in {"send_to_group", "send_anywhere"}:
            if not invite_text:
                invite_text = f"这周末想约个 {option_name}，有空一起吗？"
            target_type, target_id = _resolve_target_type_and_id(value)
            logger.info(
                "send_anywhere resolved target_type=%s target_id=%s fallback_chat=%s fallback_open=%s",
                target_type,
                target_id,
                open_chat_id,
                open_id,
            )
            if target_type == "all_open_ids":
                directory_ids = _fetch_directory_open_ids_cached()
                recipient_ids = sorted(k for k in directory_ids if k.startswith("ou_"))
                if not recipient_ids:
                    return {
                        "toast": {
                            "type": "warning",
                            "content": "未获取到通讯录用户列表，请先在飞书后台开通通讯录读取权限后再试。",
                        }
                    }
                sent_count = 0
                failed_count = 0
                for rid in recipient_ids:
                    try:
                        sent = maybe_send_text_to_target(
                            receive_id=rid,
                            receive_id_type="open_id",
                            text=invite_text,
                        )
                        if sent:
                            sent_count += 1
                        else:
                            failed_count += 1
                    except Exception:
                        failed_count += 1
                return {
                    "toast": {
                        "type": "success" if sent_count else "warning",
                        "content": f"全员发送完成：成功 {sent_count} 人，失败 {failed_count} 人。",
                    }
                }
            if not target_id:
                return {
                    "toast": {
                        "type": "warning",
                        "content": "未识别到目标ID，请填写 oc_（群）或 ou_（个人）后再发送。",
                    }
                }
            if target_id and not (
                (target_type == "chat_id" and target_id.startswith("oc_"))
                or (target_type == "open_id" and target_id.startswith("ou_"))
            ):
                logger.warning("send_anywhere invalid target: type=%s id=%s", target_type, target_id)
                return {"toast": {"type": "error", "content": "目标ID格式不正确，请填写 oc_ 或 ou_ 开头的ID。"}}
            try:
                logger.info("send_anywhere start direct send: type=%s id=%s", target_type, target_id)
                sent = maybe_send_text_to_target(
                    receive_id=target_id,
                    receive_id_type=target_type,
                    text=invite_text,
                )
            except Exception as exc:
                logger.exception("send_anywhere failed: %s", exc)
                return {"toast": {"type": "error", "content": f"发送失败：{exc}"}}
            logger.info("send_anywhere result sent=%s", bool(sent))
            if sent:
                return {"toast": {"type": "success", "content": f"已发送到指定对象（{target_type}）。"}}
            return {"toast": {"type": "warning", "content": "没有可用会话可发送，请检查目标ID或机器人权限。"}}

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


@app.post("/feishu/card-callback")
def feishu_card_callback(body: Dict[str, Any], request: Request) -> Dict[str, Any]:
    return _handle_feishu_card_callback(body, request_path=request.url.path)


@app.post("/feishu/card-callback/")
def feishu_card_callback_slash(body: Dict[str, Any], request: Request) -> Dict[str, Any]:
    return _handle_feishu_card_callback(body, request_path=request.url.path)


@app.post("/feishu/card")
def feishu_card_callback_alias(body: Dict[str, Any], request: Request) -> Dict[str, Any]:
    return _handle_feishu_card_callback(body, request_path=request.url.path)


@app.post("/feishu/card/")
def feishu_card_callback_alias_slash(body: Dict[str, Any], request: Request) -> Dict[str, Any]:
    return _handle_feishu_card_callback(body, request_path=request.url.path)


@app.post("/feishu/card-action")
def feishu_card_action_alias(body: Dict[str, Any], request: Request) -> Dict[str, Any]:
    return _handle_feishu_card_callback(body, request_path=request.url.path)


@app.post("/feishu/card-action/")
def feishu_card_action_alias_slash(body: Dict[str, Any], request: Request) -> Dict[str, Any]:
    return _handle_feishu_card_callback(body, request_path=request.url.path)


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
