from __future__ import annotations

import json
from typing import Any, Dict, Set

import httpx


class LarkClient:
    def __init__(self, app_id: str, app_secret: str) -> None:
        self.app_id = app_id
        self.app_secret = app_secret
        self.base = "https://open.feishu.cn/open-apis"

    def _tenant_access_token(self) -> str:
        payload = {"app_id": self.app_id, "app_secret": self.app_secret}
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(f"{self.base}/auth/v3/tenant_access_token/internal", json=payload)
            resp.raise_for_status()
            data = resp.json()
        if data.get("code") != 0:
            raise RuntimeError(f"get tenant_access_token failed: {data}")
        return data["tenant_access_token"]

    @staticmethod
    def _raise_with_feishu_detail(resp: httpx.Response) -> None:
        try:
            payload = resp.json()
        except Exception:
            payload = {"raw": resp.text}
        raise RuntimeError(f"Feishu API failed: status={resp.status_code}, body={payload}")

    def send_interactive_card(
        self, receive_id: str, card_payload: Dict[str, Any], receive_id_type: str = "chat_id"
    ) -> Dict[str, Any]:
        token = self._tenant_access_token()
        card_json = json.dumps(card_payload["card"], ensure_ascii=False)
        body = {
            "receive_id": receive_id,
            "msg_type": "interactive",
            "content": card_json,
        }
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(
                f"{self.base}/im/v1/messages?receive_id_type={receive_id_type}",
                headers=headers,
                json=body,
            )
            if resp.status_code >= 400:
                self._raise_with_feishu_detail(resp)
            data = resp.json()
        if data.get("code") != 0:
            raise RuntimeError(f"Feishu API business error: {data}")
        return data

    def send_text_message(
        self, receive_id: str, text: str, receive_id_type: str = "chat_id"
    ) -> Dict[str, Any]:
        token = self._tenant_access_token()
        body = {
            "receive_id": receive_id,
            "msg_type": "text",
            "content": json.dumps({"text": text}, ensure_ascii=False),
        }
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(
                f"{self.base}/im/v1/messages?receive_id_type={receive_id_type}",
                headers=headers,
                json=body,
            )
            if resp.status_code >= 400:
                self._raise_with_feishu_detail(resp)
            data = resp.json()
        if data.get("code") != 0:
            raise RuntimeError(f"Feishu API business error: {data}")
        return data

    @staticmethod
    def _collect_open_ids(node: Any) -> Set[str]:
        found: Set[str] = set()
        if isinstance(node, str):
            if node.startswith("ou_"):
                found.add(node)
            return found
        if isinstance(node, dict):
            for value in node.values():
                found.update(LarkClient._collect_open_ids(value))
            return found
        if isinstance(node, list):
            for item in node:
                found.update(LarkClient._collect_open_ids(item))
            return found
        return found

    def list_scoped_open_ids(self) -> Set[str]:
        """Read open_ids from app contact scopes.

        Requires contact-related permissions enabled in Feishu app.
        """
        token = self._tenant_access_token()
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(
                f"{self.base}/contact/v3/scopes",
                headers=headers,
                params={"user_id_type": "open_id", "department_id_type": "open_department_id"},
            )
            if resp.status_code >= 400:
                self._raise_with_feishu_detail(resp)
            data = resp.json()
        if data.get("code") != 0:
            raise RuntimeError(f"Feishu API business error: {data}")
        return self._collect_open_ids(data.get("data", {}))
