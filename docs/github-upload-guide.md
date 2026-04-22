# 上传到 GitHub 操作指南

这份指南用于把 `weekend-buddy-agent` 项目安全、规范地上传到 GitHub。

## 1. 上传前准备

在项目根目录确认你已经完成本地开发，并且项目可以正常运行：

```bash
cd weekend-buddy-agent
python main.py
```

然后停止服务（`Ctrl + C`），准备提交代码。

## 2. 先配置 `.gitignore`（非常重要）

当前项目里有 `.env`（包含密钥）和 `.venv`（本地虚拟环境），这些文件不应上传到 GitHub。

如果根目录还没有 `.gitignore`，先创建一个：

```bash
cat > .gitignore << 'EOF'
.env
.venv/
__pycache__/
*.pyc
.DS_Store
EOF
```

## 3. 初始化 Git 仓库（如果还没初始化）

```bash
git init
git branch -M main
```

> 如果你已经有 Git 仓库，可以跳过这一步。

## 4. 提交本地代码

```bash
git add .
git status
git commit -m "Initial commit: weekend buddy agent MVP"
```

建议先看一眼 `git status`，确认没有把 `.env`、`.venv` 加进去再提交。

## 5. 在 GitHub 创建远程仓库

在 GitHub 网页上新建一个仓库（例如：`weekend-buddy-agent`），不要勾选自动生成 README（避免和本地冲突）。

创建后复制仓库地址，例如：

- HTTPS: `https://github.com/<your-username>/weekend-buddy-agent.git`
- SSH: `git@github.com:<your-username>/weekend-buddy-agent.git`

## 6. 关联远程并推送

```bash
git remote add origin https://github.com/<your-username>/weekend-buddy-agent.git
git push -u origin main
```

如果你已经配置了 `origin`，可改用：

```bash
git remote set-url origin https://github.com/<your-username>/weekend-buddy-agent.git
git push -u origin main
```

## 7. 验证上传结果

执行：

```bash
git remote -v
git log --oneline -n 5
```

然后刷新 GitHub 仓库页面，确认以下内容已上传：

- `main.py`
- `agent/`
- `docs/`
- `README.md`

并确认以下内容没有上传：

- `.env`
- `.venv/`

## 8. 后续日常提交流程

后续每次改动可以按这个流程：

```bash
git add .
git commit -m "feat: your change summary"
git push
```

## 常见问题

### Q1: 不小心把 `.env` 提交了怎么办？

1. 立刻在 GitHub 平台撤销泄露的密钥（重新生成新的 App Secret/Token）。
2. 删除仓库中的 `.env` 并更新 `.gitignore`。
3. 重新提交并推送修复。

### Q2: `git push` 失败，提示认证问题？

- HTTPS 方式需要配置 GitHub Token。
- 或改用 SSH 方式并配置公钥。

