#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
每日情报官 · 云端版
抓 4 个信息源（纯 HTTP，不需要浏览器）→ DeepSeek 判断筛选 → 推飞书群。

环境变量：
  DEEPSEEK_API_KEY   必填
  FEISHU_WEBHOOK     必填
  DEEPSEEK_BASE      选填，默认 https://api.deepseek.com/v1
  DEEPSEEK_MODEL     选填，默认 deepseek-chat

用法：
  python brief.py --dry-run   只抓取+筛选并打印，不推送
  python brief.py             正常执行（推送）
"""
import os
import re
import sys
import json
import time
import datetime

import requests
from bs4 import BeautifulSoup

try:  # Windows 控制台默认 GBK，强制 UTF-8 避免打印中文报错
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

UA = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    )
}
TIMEOUT = 30
STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state", "pushed.json")
MAX_ITEMS = 12


def log(*a):
    print("[brief]", *a, flush=True)


# ---------------------------------------------------------------- 抓取
def fetch_github():
    r = requests.get("https://github.com/trending", headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    r.encoding = r.apparent_encoding or "utf-8"
    soup = BeautifulSoup(r.text, "html.parser")
    out = []
    for row in soup.select("article.Box-row")[:20]:
        a = row.select_one("h2 a")
        if not a:
            continue
        href = a.get("href", "")
        repo = "/".join([p for p in href.split("/") if p])
        if not repo:
            continue
        desc_el = row.select_one("p.col-9")
        desc = desc_el.get_text(" ", strip=True) if desc_el else ""
        star_el = row.select_one('a[href$="/stargazers"]')
        stars = star_el.get_text(strip=True) if star_el else ""
        today_el = row.select_one("span.d-inline-block.float-sm-right")
        today = today_el.get_text(" ", strip=True) if today_el else ""
        out.append({
            "group": "A",
            "title": repo,
            "url": f"https://github.com/{repo}",
            "desc": desc[:120],
            "meta": f"{stars} star / {today}".strip(" /"),
            "source": "GitHub Trending",
        })
    return out


def fetch_hn(limit=25):
    ids = requests.get(
        "https://hacker-news.firebaseio.com/v0/topstories.json", timeout=TIMEOUT
    ).json()[:limit]
    out = []
    for i in ids:
        try:
            it = requests.get(
                f"https://hacker-news.firebaseio.com/v0/item/{i}.json", timeout=15
            ).json()
        except Exception:
            continue
        if not it or not it.get("title"):
            continue
        out.append({
            "group": "A",
            "title": it["title"],
            "url": it.get("url") or f"https://news.ycombinator.com/item?id={i}",
            "desc": "",
            "meta": f"HN {it.get('score', 0)} 分 · {it.get('by', '')}",
            "source": "Hacker News",
        })
    return out


def fetch_ruanyifeng(limit=6):
    r = requests.get("https://www.ruanyifeng.com/blog/", headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    r.encoding = r.apparent_encoding or "utf-8"
    soup = BeautifulSoup(r.text, "html.parser")
    seen, out = set(), []
    for a in soup.find_all("a", href=True):
        h = a["href"]
        if not re.search(r"/blog/20\d\d/\d\d/", h):
            continue
        t = a.get_text(strip=True)
        if len(t) < 8 or h in seen:
            continue
        seen.add(h)
        out.append({
            "group": "B", "title": t, "url": h, "desc": "",
            "meta": "阮一峰周刊", "source": "阮一峰周刊",
        })
        if len(out) >= limit:
            break
    return out


def fetch_simon(limit=8):
    r = requests.get("https://simonwillison.net/", headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    r.encoding = r.apparent_encoding or "utf-8"
    soup = BeautifulSoup(r.text, "html.parser")
    seen, out = set(), []
    for a in soup.select("h3 a")[:20]:
        t = a.get_text(strip=True)
        h = a.get("href", "")
        if len(t) < 15 or h in seen:
            continue
        if h.startswith("/"):
            h = "https://simonwillison.net" + h
        seen.add(h)
        out.append({
            "group": "B", "title": t, "url": h, "desc": "",
            "meta": "Simon Willison", "source": "Simon Willison",
        })
        if len(out) >= limit:
            break
    return out


def collect():
    items, errors = [], []
    for name, fn in (
        ("GitHub Trending", fetch_github),
        ("Hacker News", fetch_hn),
        ("阮一峰周刊", fetch_ruanyifeng),
        ("Simon Willison", fetch_simon),
    ):
        got, last_err = [], None
        for attempt in range(3):
            try:
                got = fn()
                last_err = None
                break
            except Exception as e:
                last_err = e
                log(f"{name} 第 {attempt + 1} 次失败: {type(e).__name__}")
                time.sleep(3 * (attempt + 1))
        if last_err is not None:
            errors.append(f"{name}: {type(last_err).__name__}")
            log(f"{name} 放弃")
        else:
            log(f"{name}: {len(got)} 条")
            items += got
    return items, errors


# ---------------------------------------------------------------- 状态
def load_state():
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def save_state(items):
    cutoff = time.time() - 30 * 86400
    keep = [x for x in items if isinstance(x, dict) and x.get("ts", 0) > cutoff]
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(keep[-500:], f, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------- LLM
SYS_PROMPT = """你是情报编辑。用户给你一批候选条目，你要挑出最值得读的，并写一句趋势总结。
规则：
1. 共挑 12 条：A 组（项目/新闻）6 条，B 组（观点/文章）6 条；某组不够就少挑，不许凑数。
2. 排除与 AI / Agent / 大模型 / 开发者工具 / 产品设计 / 技术趋势无关的（加密货币、融资快讯、课程合集、招聘、awesome 清单）。
3. 已推送过的 URL 一律排除。
4. 每条给一句不超过 40 字的中文推荐理由，必须基于条目本身，不许编造事实。
只输出 JSON，格式：
{"summary":"一句话趋势，20字内","items":[{"i":0,"group":"A","reason":"..."}]}
其中 i 必须是候选条目里给出的编号，group 为 A 或 B。"""


def pick(items, pushed_urls, api_key, base, model):
    cand = [x for x in items if x["url"] not in pushed_urls]
    cand = cand[:60]
    payload_items = [
        {"i": n, "g": x["group"], "t": x["title"], "d": x.get("desc", ""), "m": x.get("meta", "")}
        for n, x in enumerate(cand)
    ]
    user = (
        "候选条目（i 是编号）：\n"
        + json.dumps(payload_items, ensure_ascii=False)
        + "\n\n请严格输出 JSON，items 里的 i 必须是上面出现过的编号。"
    )
    r = requests.post(
        f"{base.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": model,
            "messages": [{"role": "system", "content": SYS_PROMPT},
                         {"role": "user", "content": user}],
            "temperature": 0.3,
            "max_tokens": 2000,
            "response_format": {"type": "json_object"},
        },
        timeout=120,
    )
    r.raise_for_status()
    text = r.json()["choices"][0]["message"]["content"]
    m = re.search(r"\{[\s\S]*\}", text)
    data = json.loads(m.group(0) if m else text)
    by_url = {x["url"]: x for x in cand}
    picked = []
    for it in data.get("items", [])[:MAX_ITEMS]:
        try:
            idx = int(it.get("i"))
        except (TypeError, ValueError):
            continue
        if not (0 <= idx < len(cand)):
            continue
        src = cand[idx]
        picked.append({
            "group": it.get("group") or src["group"],
            "title": src["title"],
            "url": src["url"],
            "reason": (it.get("reason") or "").strip(),
            "meta": src.get("meta", ""),
        })
    return data.get("summary", "").strip(), picked


# ---------------------------------------------------------------- 推送
def build_message(summary, picked, errors, today):
    lines = [f"今日简报 {today}"]
    if summary:
        lines.append(f"一句话：{summary}")
    lines.append("")
    a = [x for x in picked if x["group"] == "A"]
    b = [x for x in picked if x["group"] != "A"]
    if a:
        lines.append("A. 项目与产品")
        for n, x in enumerate(a, 1):
            lines.append(f"{n}. {x['title']} —— {x['reason']}")
            lines.append(f"   {x['url']}")
        lines.append("")
    if b:
        lines.append("B. 观点与文章")
        for n, x in enumerate(b, 1):
            lines.append(f"{n}. {x['title']} —— {x['reason']}")
            lines.append(f"   {x['url']}")
        lines.append("")
    if not picked:
        lines.append("今天没有值得推的新内容（可能都已推送过）。")
    if errors:
        lines.append("抓取失败：" + "；".join(errors))
    lines.append(f"（共 {len(picked)} 条 · 自动生成）")
    return "\n".join(lines)


def push(webhook, text):
    r = requests.post(webhook, json={"msg_type": "text", "content": {"text": text}}, timeout=30)
    r.raise_for_status()
    body = r.json()
    if body.get("code", body.get("StatusCode", -1)) != 0:
        raise RuntimeError(f"飞书拒绝: {body}")
    return True


# ---------------------------------------------------------------- 主流程
def main():
    dry = "--dry-run" in sys.argv
    api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    webhook = os.getenv("FEISHU_WEBHOOK", "").strip()
    base = os.getenv("DEEPSEEK_BASE", "https://api.deepseek.com/v1")
    model = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
    today = datetime.datetime.now().strftime("%m.%d")

    missing = [k for k, v in (("DEEPSEEK_API_KEY", api_key), ("FEISHU_WEBHOOK", webhook)) if not v]
    if missing and not dry:
        log("缺少环境变量:", ", ".join(missing))
        return 2

    items, errors = collect()
    log(f"候选合计 {len(items)} 条，抓取失败 {len(errors)} 个源")
    if not items:
        msg = f"⚠️ {today} 简报失败：4 个源全部抓取失败\n" + "\n".join(errors)
        if not dry and webhook:
            push(webhook, msg)
        log(msg)
        return 1

    state = load_state()
    pushed_urls = {x.get("url") for x in state if isinstance(x, dict)}
    log(f"已推送记录 {len(pushed_urls)} 条")

    try:
        summary, picked = pick(items, pushed_urls, api_key, base, model)
    except Exception as e:
        log("LLM 筛选失败:", e)
        if not dry and webhook:
            push(webhook, f"⚠️ {today} 简报失败：模型筛选出错（{e}）")
        return 1

    msg = build_message(summary, picked, errors, today)
    print("\n" + "-" * 56 + "\n" + msg + "\n" + "-" * 56 + "\n")

    if dry:
        log("dry-run：不推送、不记账")
        return 0

    if not picked:
        push(webhook, msg)
        log("无新内容，已推送说明")
        return 0

    push(webhook, msg)
    now = time.time()
    state += [{"url": x["url"], "title": x["title"], "ts": now} for x in picked]
    save_state(state)
    log(f"推送成功，记账 {len(picked)} 条")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log("未捕获异常:", repr(e))
        wh = os.getenv("FEISHU_WEBHOOK", "").strip()
        if wh and "--dry-run" not in sys.argv:
            try:
                push(wh, f"⚠️ 简报任务异常退出：{e}")
            except Exception:
                pass
        sys.exit(1)
