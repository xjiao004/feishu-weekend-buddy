# Weekend Buddy Agent 架构总览

## 1. 项目目标

在 Feishu 内实现一个可运行的 MVP Agent，把用户从“想组周末活动”推进到“确认方案并发出邀约”。

核心闭环：
- 意图识别
- 推荐方案
- 按钮确认
- 邀约推进

---

## 2. 代码结构与职责

### `main.py`
- FastAPI 服务入口
- 定义 Feishu webhook 与 card callback
- 负责事件解析、路由、发送消息、异常兜底

### `agent/planner.py`
- 意图解析（key-value + 自然语言）
- 任务判定（闲聊 vs 组局）
- 生成推荐方案与邀约文案

### `agent/feishu.py`
- 构建推荐卡片 `build_weekend_card`
- 构建确认态卡片 `build_confirmed_card`

### `agent/lark_client.py`
- 封装 Feishu OpenAPI 调用
- 获取 tenant_access_token
- 发送文本/卡片消息
- 返回详细错误信息供排查

### `agent/memory.py`
- 内存态用户偏好存储（按 user_id）

### `agent/models.py`
- 领域模型定义（偏好、活动方案、输出结果）

---

## 3. 接口设计

### `GET /healthz`
- 健康检查

### `POST /feishu/events`
- 接收飞书消息事件
- 处理 URL verification
- 做双模式路由：
  - 闲聊模式：回文本
  - 任务模式：回推荐卡片

### `POST /feishu/card-callback`
- 处理卡片按钮点击
- 支持动作：
  - `confirm_plan`
  - `generate_invite`
  - `send_to_group`
  - `mark_closed`
- 统一异常兜底，尽量避免客户端“出错了，请稍后重试”

### `POST /demo/plan`
- 本地调试入口（不依赖 Feishu）

---

## 4. 运行时主流程

1. 用户在 Feishu 发消息  
2. `/feishu/events` 收到消息并解析文本  
3. 判定消息是闲聊还是任务  
4. 若任务：
   - 更新用户偏好
   - 生成两套推荐方案
   - 回发互动卡片
5. 用户点击卡片按钮进入 `/feishu/card-callback`  
6. 根据按钮动作回发邀约文本、确认状态或成局状态

---

## 5. 双模式路由策略

### 闲聊模式
- 典型输入：你好、在吗、哈哈、谢谢
- 输出：自然语言文本回复，不触发推荐卡片

### 任务模式
- 典型输入：包含周末/预算/地点/活动等关键词
- 输出：推荐卡片 + 后续按钮动作

---

## 6. 卡片动作闭环

## 推荐卡片动作
- `确认方案 N`
- `生成方案 N 邀约`

## Confirmed 卡片动作
- `发送到群聊`
- `标记已成局`

点击后都进入 `/feishu/card-callback`，并通过 Feishu API回发文本或卡片，形成“推荐 -> 确认 -> 邀约 -> 成局”闭环。

---

## 7. 环境变量

- `FEISHU_APP_ID`
- `FEISHU_APP_SECRET`
- `FEISHU_VERIFICATION_TOKEN`
- `APP_HOST` / `APP_PORT` / `DEBUG`

---

## 8. 依赖与运行

主要依赖：
- `fastapi`
- `uvicorn`
- `httpx`
- `python-dotenv`

运行方式：
1. 创建并激活虚拟环境
2. 安装 `requirements.txt`
3. 配置 `.env`
4. 启动 `python main.py`

---

## 9. 当前实现边界

- 使用内存存储，不做持久化
- 推荐逻辑以规则与模板为主（MVP稳定优先）
- 未接入外部活动/地图/日历工具

---

## 10. 后续可演进方向（V2）

- 接入 LLM 做更强自然语言理解与多轮澄清
- 加入外部工具（地图、天气、活动平台、日历）
- 做 RSVP 跟进和自动提醒
- 引入持久化用户画像与历史活动效果反馈
