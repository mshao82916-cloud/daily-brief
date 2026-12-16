# 每日情报官（云端版）

每天两次把 4 个信息源的「值得看」推到飞书群。**跑在 GitHub Actions 上，你的电脑关机也照常推送。**

## 它做什么

```
定时（08:00 / 20:00 北京时间）
  → 抓 GitHub Trending、Hacker News、阮一峰周刊、Simon Willison（纯 HTTP，不需要浏览器）
  → DeepSeek 判断筛选：A 组项目 6 条 + B 组观点 6 条
  → 排除 30 天内推送过的 URL（去重）
  → 推送到飞书群；失败则推告警
  → 把本次推送记录写回仓库 state/pushed.json
```

## 部署（5 分钟）

### 1. 建仓库

GitHub 新建一个仓库，名字随意（例如 `daily-brief`），**私有或公开都行**。

### 2. 上传这 4 个文件

把本目录内容原样上传（保持目录结构）：

```
brief.py
requirements.txt
.github/workflows/brief.yml
state/pushed.json
```

网页上传方式：仓库首页 → **Add file → Upload files** → 把文件拖进去 →
**注意 `.github/workflows/brief.yml` 必须放在 `.github/workflows/` 目录下**（网页上传不支持建子目录时，用 git 命令推更省事）。

用命令行：

```bash
git init
git add .
git commit -m "init: daily brief"
git branch -M main
git remote add origin https://github.com/<你的用户名>/daily-brief.git
git push -u origin main
```

### 3. 配置两个 Secret

仓库 → **Settings → Secrets and variables → Actions → New repository secret**

| Name | Value |
|---|---|
| `DEEPSEEK_API_KEY` | 你的 DeepSeek API Key（`sk-` 开头） |
| `FEISHU_WEBHOOK` | 飞书群机器人 webhook 地址 |

> 密钥只存在 Secrets 里，代码里不出现，日志里也会被自动打码。

### 4. 手动跑一次验证

仓库 → **Actions** 标签 → 左侧选 `daily-brief` → 右侧 **Run workflow** → 绿色按钮。

跑完看两处：
- 日志里有 `推送成功，记账 N 条`
- 飞书群里收到消息

### 5. 确认定时生效

`brief.yml` 里已经写好了两个 cron：

```yaml
- cron: "0 0 * * *"    # 北京时间 08:00
- cron: "0 12 * * *"   # 北京时间 20:00
```

**cron 用的是 UTC**，改时间时记得换算（北京时间 = UTC+8）。

## 本地调试

```bash
pip install -r requirements.txt
export DEEPSEEK_API_KEY=sk-xxx
export FEISHU_WEBHOOK=https://open.feishu.cn/open-apis/bot/v2/hook/xxx
python brief.py --dry-run     # 只抓取+筛选，打印结果，不推送
python brief.py               # 真跑（会推送并记账）
```

## 可调参数

| 想改什么 | 改哪里 |
|---|---|
| 推送条数 | `brief.py` 里 `MAX_ITEMS`，以及 `SYS_PROMPT` 里的 6+6 |
| 抓哪些源 | `collect()` 里的列表 |
| 去重窗口（默认 30 天） | `save_state()` 里的 `30 * 86400` |
| 推送时间 | `.github/workflows/brief.yml` 的 cron |

## 已知限制

- GitHub Actions 的定时器**可能延迟 5~20 分钟**（官方行为，免费额度下无法避免）。
- 仓库连续 60 天没有任何提交，GitHub 会自动停用定时任务 —— 但本流程每次推送都会提交 `state/pushed.json`，等于自动续命。
- 这里**不用浏览器**，所以拿不到「需要登录才可见」的页面；需要登录态的场景请用本地版（GenericAgent）。
