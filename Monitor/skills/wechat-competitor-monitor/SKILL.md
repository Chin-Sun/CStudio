---
name: wechat-competitor-monitor
description: 每天检查已配置的竞品微信公众号是否发布新文章，整理成带来源的 Markdown，写模型摘要并生成日报。用户要求"跑一次竞品监控"、"检查飞致云有没有新文章"、或定时任务触发时使用。
---

# 公众号竞品监控

项目目录：`/Users/sunqian/Desktop/InterviewCherryStudio/Monitor`（下称 `$M`）。结果在 `$M/output/`。

## 流程

1. 运行检查，只调用这一个入口，不要自己抓取、不要改 `output/` 里的文件：
   ```bash
   cd "$M" && python3 monitor.py run
   ```
   stdout 是 JSON：`new`（本次新增文章的 key 列表）、`stats`、`notes`（需要关注的事项）、`digest`（日报相对路径）。
2. 对 `new` 里的每个 key，读 `output/state.json` 中 `articles[key].file` 指向的文章文件，写一段 **2 到 3 句、不超过 120 字** 的中文摘要：
   - 说清这篇文章发布了什么产品/功能/活动/数据，写出文中的具体名称、版本号、数字。
   - 只依据正文，不推测，不加评价。正文没提的不写。
   - 与 Cherry Studio 企业版相关的竞品动作（知识库、私有化、权限、SSO、模型接入、定价）放在第一句。
   - 写入：`python3 monitor.py set-summary --key '<key>' --text '<摘要>'`。摘要含引号或换行时，先写入临时文件，再用 `--text-file`。
3. 向用户汇报：新增几篇（每篇：标题、发布时间、一句话摘要、文件路径）、日报路径、`notes` 里的每一条原样转述。

## 结果判定（必须如实汇报，不要美化）

| 情况 | 汇报方式 |
| --- | --- |
| `new` 为空，`notes` 为空 | “今天没有发现新文章”。 |
| `new` 为空，`notes` 含“无法确认今天是否有新文章” | 说明搜狗被拦截、未能确认，**不要说没有新文章**；提示用户把链接放入 `inbox.txt`。退出码为 2。 |
| `notes` 含“待重试” | 说明是验证页/网络问题，明天会自动重试。 |
| `notes` 含“正文可能不完整” | 说明已重试几次，文章当前未保存或已按“不完整”标记保存。 |
| `notes` 含“已删除” | 说明该文章不再重试。 |
| 命令退出码 1 | 把 stderr 原文给用户，不要重试，不要手工改 `state.json`。 |

## 常用维护

- 增删监控公众号：编辑 `$M/sources.json`。`biz` 与 `user_name` 取自该号任意一篇文章页（`var biz`、`var user_name`）。
- 兜底：搜狗拦截时，把文章链接逐行放进 `$M/inbox.txt`，再运行 `python3 monitor.py run --no-sogou`。
- 重新整理某篇文章：删除 `output/state.json` 中对应 key，再运行。
