# 财富1000 CEO 的 X 账号跟踪 — 规格

个人研究工具。UI 为简体中文，所有时间显示为新加坡时间 SGT（UTC+8），并在页面上标明。仓库与页面都是公开的。

## 跟踪什么

2026 年美国 Fortune 1000（按收入）里，**现任 CEO 的个人 X 账号**，同时满足：

1. 粉丝 **> 200,000**
2. 近约 90 天的**原创帖 + 引用帖**周均 **≥ 1**，**或者**账号明显绑着公司 IR/媒体（帖子涉及财报、业绩指引、投资者活动、产品发布，或有证据表明公司 IR 账号转发/链接到它）

纯转发不计入周均，也不单独作为 IR 证据。IR 只看 CEO 自己的原创、引用或回复正文。单独出现 shareholders 不算。

参照样本：George Kurtz，CrowdStrike，https://x.com/George_Kurtz 。用同一套门槛，不单独放宽。

拿不到的粉丝数或发帖频率必须是 `null` / 「未知」，禁止用 0 或估计值代替。

## 约束

- 只使用 Python 3 标准库。Actions 里不 `pip install`。前端是静态 HTML/CSS/JS，不引用 CDN。
- 不把 token、cookie、邮箱写进仓库。X 令牌只从环境变量 `X_BEARER_TOKEN` 读取。
- 生成的站点在 `docs/`（GitHub Pages 用 Actions 部署这个目录）。每日快照在 `data/snapshots/`，提交进仓库。
- `config/universe.json` 是每日要刷新的账号，不是全部 1000 家。没有个人号的公司只留在 `data/screen.json`。

## 目录

| 路径 | 作用 |
|---|---|
| `config/universe.json` | 每日刷新的个人号（达标、临界、接近门槛，以及粉丝≥5万或周均≥1） |
| `config/thresholds.json` | 粉丝门槛、周均门槛、临界带、粉丝跳动阈值 |
| `data/screen.json` | 1000 家公司的筛选结果（排名、CEO、账号或 `none found`、数字、来源、判定） |
| `data/snapshots/YYYY-MM-DD.json` | 某一新加坡日历日的 X 快照，见下方 schema |
| `data/view.json` | 页面用的合并视图 |
| `docs/` | 静态站 |
| `reports/screen_YYYY-MM-DD.md` | 中文筛选报告 |
| `ceox/` | `fetch` / `build` / `site` / `qualify` |
| `.github/workflows/refresh.yml` | 每天 02:30 UTC（10:30 SGT）刷新并部署 Pages |
| `.github/workflows/test.yml` | push / PR 时跑单元测试 |

## 每日快照 schema

路径：`data/snapshots/YYYY-MM-DD.json`。文件名的日期必须等于 `as_of`，而且是**新加坡日期**。

另一个 agent 可以按这个格式推送快照。`python -m ceox build` 会校验，不合格就失败、不改写页面数据。

```json
{
  "schema_version": 1,
  "as_of": "2026-12-10",
  "collected_at": "2026-12-10T18:30:00+08:00",
  "source": "x-api",
  "source_note": "给人看的说明。不要写 token。",
  "window_days": 90,
  "window_start": "2026-09-11",
  "window_end": "2026-12-10",
  "accounts": [
    {
      "handle": "George_Kurtz",
      "user_id": "9674292",
      "name": "George Kurtz",
      "description": "President & CEO CrowdStrike",
      "verified": true,
      "followers": 238576,
      "following": 469,
      "statuses_count": 1779,
      "profile_url": "https://x.com/George_Kurtz",
      "followers_collected_at": "2026-12-10T18:30:00+08:00",
      "posts_collected_at": "2026-12-10T18:31:00+08:00",
      "posts_incomplete": false,
      "original_posts": 12,
      "quote_posts": 2,
      "reply_posts": 1,
      "repost_posts": 0,
      "weekly_avg": 1.0889,
      "ir_linked": true,
      "posts": [
        {
          "id": "2128145454722384305",
          "url": "https://x.com/George_Kurtz/status/2128145454722384305",
          "created_at": "2026-12-02T10:00:00+08:00",
          "text": "Q3 earnings: revenue grew.",
          "kind": "original",
          "ir": true,
          "ir_reasons": ["ir_keywords"]
        }
      ]
    }
  ]
}
```

规则：

- `schema_version` 必须是 `1`。
- `handle` 不带 `@`，长度 1–15，字符集 `[A-Za-z0-9_]`，同一文件内不重复。
- `followers`：非负整数，或 `null`（未知）。不要写字符串。
- `weekly_avg`：数字或 `null`。计算是 `(original_posts + quote_posts) * 7 / window_days`。不要把未知写成 0。
- `ir_linked`：`true` / `false` / `null`。
- `posts[].kind`：`original`、`quote`、`reply`、`repost` 之一。
- `posts_incomplete: true` 表示时间线没翻到窗口起点，`weekly_avg` 只是下限。下限已经 ≥ 1 仍可判达标；下限 < 1 且没有 IR 证据则判「未知」，不判成发帖不足。
- `source` 要写明数字从哪来，例如 `x-api` 或 `fxtwitter`。

初始的 `2026-12-10` 快照来自 FxTwitter 公开接口（`https://api.fxtwitter.com/2/profile/{handle}` 和 `/statuses`），不是官方 X API。接口偶发 404/空页，脚本会重试；仍然失败的格子保持 `null`。

## 判定

`ceox/qualify.py`：

| 结果 | 条件 |
|---|---|
| 达标 `yes` | 粉丝 > 200000，且（周均 ≥ 1，或 `ir_linked` 为 true） |
| 临界 `borderline` | 粉丝在 180000–200000 且周均 ≥ 1；或粉丝已超过 20 万但周均在 0.75–1 且没有 IR |
| 未知 `unknown` | 有账号但粉丝未知；或粉丝超过 20 万但频率和 IR 都未知；或时间线不完整且下限不够 |
| 未达标 `no` | 其余。其中「粉丝够但发帖不够」和「发帖够但粉丝不够」记为接近门槛 |

公司有联合 CEO 时拆成两个人。公司级结果取更高一档：达标 > 临界 > 未知 > 未达标。

IR 关键词（`ceox/ir.py`）包括 earnings、guidance、investor day、quarterly results、revenue grew、product launch、unveil 等。单独一个 `$TICKER` 不算，除非同时有财务词。单独出现 shareholders 不算。

## 命令

```bash
python3 -m ceox fetch     # 仅当环境变量 X_BEARER_TOKEN 存在时写今日快照
python3 -m ceox build     # 合并 screen + snapshots → data/view.json 和 docs/data/
python3 -m ceox site      # 写 docs/index.html
python3 -m ceox changed data docs   # 除时间戳外有实质变化则 exit 0
python3 -m unittest discover -s tests -v
python3 -m http.server 8000 -d docs
```

`fetch` 使用 X API v2：`GET /2/users/by`（`user.fields=public_metrics,description,verified`）和 `GET /2/users/:id/tweets`（`exclude=retweets`，`start_time` 为 90 天前）。引用帖看 `referenced_tweets.type=quoted`，回复看 `replied_to`。没有令牌时打印一行并退出 0，不编造数据。

## 工作流

`refresh.yml`：

- cron `30 2 * * *`（02:30 UTC = 10:30 SGT）。GitHub 的 cron 可能会晚几分钟。
- 也在 `workflow_dispatch`，以及推送 `data/snapshots/*.json`、`config/**`、`data/screen.json` 时运行。
- 步骤：测试 → 有 `X_BEARER_TOKEN` 才 `fetch` → `build` → `site` → 有实质变化才提交 `data/`、`docs/`、`reports/`（信息含 `[skip ci]`）→ 用 Actions 部署 Pages。
- 没有令牌、也没有新快照时，仍然用仓库里已有的快照重建页面，部署「最后更新」时间。

## 页面

`docs/index.html` 读 `data/view.json`。六个区块：相对昨日、达标表、接近门槛、账号详情（粉丝走势、周均、带 IR 标记的最近帖）、全量 1000 家、方法与局限。表头可排序，可搜索。最后更新时间标 SGT（UTC+8）。

「相对昨日」比较最近两份快照：新达标、掉出、粉丝绝对变化 ≥ `follower_jump_abs`（10000）或比例 ≥ `follower_jump_pct`（5%）、新的 IR 帖。只有一份快照时写明无法对比。

## 筛选方法（2026-12-10 那一版）

1. 公司名单来自 Fortune 官网 2026 Fortune 500 页面内嵌的完整 1000 家（`franchiseSearch.items`），不是第三方重排。详见 `data/screen.json` 的 `list_note`。
2. CEO 默认是 Fortune 公司页 `companyInfo.CEO`，并保存该页 Updated 日期。Apple、Nvidia 用更新的公司/SEC 原文改过现任，原因写在该行。
3. 每个 CEO 都做了 Wikidata 人物检索（`wbsearchentities` + `P2002`）。没有 Wikidata 账号时再查英文维基百科外链里的 `x.com` / `twitter.com`。另外有一份很小的公开句柄种子，必须和主页姓名/简介对得上才采用。
4. 粉丝和帖子只来自当时 FxTwitter 返回的 JSON，并记下采集时间与 URL。
5. 对不上姓名的候选账号记在 `rejected_handles`，不进入达标表。

重跑筛选（需要网络，不在 CI 里）：

```bash
python3 scripts/collect_screen.py
```

它依赖本机 `/tmp/research/companies_partial.json`（Fortune 公司页抓取结果）。日常刷新不要跑这个脚本，用快照或 `X_BEARER_TOKEN`。
