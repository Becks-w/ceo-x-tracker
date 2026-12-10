# 财富1000 CEO 的 X 账号跟踪

**中文** | [English](#english)

公开的美股研究页：在最新一届美国 Fortune 1000 里，找出**现任 CEO** 的个人 X 账号——粉丝超过 20 万，并且仍在发帖，或帖子明显和财报 / 产品 / 投资者活动绑在一起。页面是简体中文，时间是新加坡时间 SGT（UTC+8）。

站点由 GitHub Actions 生成到 `docs/`，并用 Pages 发布。仓库是公开的，跟踪名单和快照都会被人看到。

## 目录

| 路径 | 说明 |
|---|---|
| `config/universe.json` | 每日要刷新的个人号 |
| `config/thresholds.json` | 粉丝、周均、临界、粉丝跳动阈值 |
| `data/screen.json` | 1000 家公司的筛选底稿 |
| `data/snapshots/YYYY-MM-DD.json` | 按新加坡日期存放的 X 快照 |
| `docs/` | 静态页面 |
| `reports/` | 中文筛选报告 |
| `SPEC.md` | 快照 schema 和判定规则 |

## 你需要做的两件事

### 1. 打开 GitHub Pages

Settings → Pages → Build and deployment → **Source: GitHub Actions**。

仓库是公开的，免费账号就可以用 Actions 部署。部署成功后的地址：

`https://becks-w.github.io/ceo-x-tracker/`

如果 Actions 里的 deploy 作业是红的，并且日志写 Pages 未启用，就是这一项还没打开。抓数和提交不受影响。

### 2. （可选）设置 `X_BEARER_TOKEN`

有这个 Actions secret 时，每天 **10:30 SGT**（cron `30 2 * * *` UTC）工作流会自己向 X API v2 拉粉丝数和近 90 天帖子，写入 `data/snapshots/YYYY-MM-DD.json`。

没有这个 secret 时，工作流**不会失败**。它只根据仓库里已经有的快照重建页面。你可以让另一个 agent 按 `SPEC.md` 的 schema 推送：

`data/snapshots/YYYY-MM-DD.json`

推送后 `refresh.yml` 会自动重建并部署。日期必须是新加坡日历日，而且等于 JSON 里的 `as_of`。不要把 token 写进文件。

设置 secret（不要把值写在命令参数里）：

```bash
gh secret set X_BEARER_TOKEN -R Becks-w/ceo-x-tracker
```

或 Settings → Secrets and variables → Actions → New repository secret → `X_BEARER_TOKEN`。

手动跑一次：Actions → refresh → Run workflow。

## 本地

```bash
python3 -m unittest discover -s tests -v
python3 -m ceox build
python3 -m ceox site
python3 -m http.server 8000 -d docs
```

有令牌时：

```bash
X_BEARER_TOKEN=... python3 -m ceox fetch
python3 -m ceox build && python3 -m ceox site
```

没令牌时 `fetch` 只打印一行并退出。

## 数据口径

- 达标：现任 CEO 个人号，粉丝 > 200,000，且近 90 天原创+引用周均 ≥ 1，或窗口内有财报/IR/产品发布内容。
- 接近门槛：粉丝够但发得不够，或发得够但粉丝不到 20 万，或落在临界带。
- 未知就是未知，不当作 0。
- 初始筛选的数字来自 FxTwitter 对公开主页的读取，每条都有采集时间。之后的每日数字以快照的 `source` 为准。
- 不是投资建议。

完整名单、接近门槛和局限见 `reports/screen_2026-12-10.md`，页面上也有同一份表。

---

<a id="english"></a>

## English

Public research page for US equities. Among current CEOs on the 2026 US Fortune 1000, it keeps personal X accounts with more than 200,000 followers that still post (about one original or quote post a week over ~90 days) or that are tied to company IR. The UI is Simplified Chinese. Times are Singapore time, SGT (UTC+8).

**Pages:** Settings → Pages → Source: **GitHub Actions**. The site is `https://becks-w.github.io/ceo-x-tracker/`.

**Daily refresh** at 10:30 SGT. If the `X_BEARER_TOKEN` Actions secret is set, the workflow calls the X API itself. If it is not set, the workflow does not fail: it rebuilds from `data/snapshots/YYYY-MM-DD.json`. Push a file of that name using the schema in `SPEC.md` and the site rebuilds. Do not commit the token.

```bash
python3 -m unittest discover -s tests -v
python3 -m ceox build && python3 -m ceox site
python3 -m http.server 8000 -d docs
```
