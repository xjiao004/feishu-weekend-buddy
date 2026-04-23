# Feishu AI Weekend Buddy Agent (MVP)

A lightweight demo for the assignment:
“I want to do something this weekend” -> “I have a confirmed plan with the right people.”

## What this demo includes

- Feishu event webhook endpoint (`/feishu/events`)
- Intent capture from user text (key-value and natural language)
- Dual mode routing: casual chat mode + weekend planning mode
- Lightweight memory per user (in-memory)
- Recommendation + "why" explanation + buddy type suggestions
- Action-driving output via Feishu interactive card (invite text ready to send)
- Card callback endpoint (`/feishu/card-callback`) with button actions

## Project structure

```text
weekend-buddy-agent/
  main.py
  requirements.txt
  .env.example
  agent/
    __init__.py
    models.py
    memory.py
    planner.py
    feishu.py
    lark_client.py
  docs/
    writeup.md
    demo_script.md
```

## Quick start

```bash
cd weekend-buddy-agent
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python main.py
```

Server starts at `http://localhost:8000`.

## Local test (without Feishu)

```bash
curl -X POST http://localhost:8000/demo/plan \
  -H "Content-Type: application/json" \
  -d '{"user_id":"u1","text":"周六下午想在静安寺附近组个熟人桌游局，预算100-200，不要太尬"}'
```

## ngrokd configuration (for local webhook)

When testing Feishu callbacks from your local machine, expose the local service with ngrokd/ngrok:

1. Start the app locally:
   - `python main.py`
2. In another terminal, start tunnel:
   - `ngrok http 8000`
3. Copy the public HTTPS URL from ngrok output (example: `https://abc123.ngrok-free.app`)
4. Use this URL in Feishu:
   - Event Subscription URL: `https://abc123.ngrok-free.app/feishu/events`
   - Card Callback URL: `https://abc123.ngrok-free.app/feishu/card-callback`

Optional: if you use a custom ngrok config file:

```bash
ngrok config add-authtoken <your-ngrok-token>
ngrok http --config ~/.config/ngrok/ngrok.yml 8000
```

## Feishu integration

1. Event Subscription URL:
   - `https://<your-domain>/feishu/events`
2. Card Callback URL:
   - `https://<your-domain>/feishu/card-callback`
3. Subscribe event:
   - `im.message.receive_v1`
4. Configure env:
   - `FEISHU_APP_ID`
   - `FEISHU_APP_SECRET`
   - `FEISHU_VERIFICATION_TOKEN`
5. Recommended permission scopes for this demo:
   - `im:message:send` (send messages)
   - contact scope read permissions for `contact/v3/scopes` (used by "send to all app users")
6. Publish app version and test in Feishu chat.

## Card actions

- `确认方案 N`: auto confirms and pushes invite text to chat.
- `生成方案 N 邀约`: pushes invite text to chat.
- Confirmed card follow-ups:
  - `发送到群聊`: push invite copy to current conversation.
  - `标记已成局`: send closure message and mark status in chat.

## Chat mode examples

- `你好`
- `在吗`
- `哈哈`

These inputs trigger chat mode reply instead of weekend planning card.

## Notes

- Data is in-memory for MVP.
- Requires Feishu message sending scope (`im:message:send` or equivalent).

## Architecture

- See `docs/architecture-overview.md` for full architecture, flow, and module responsibilities.

## GitHub upload guide

- See `docs/github-upload-guide.md` for step-by-step instructions to upload this project to GitHub safely.
