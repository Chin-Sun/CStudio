# Monitor：微信公众号竞品监控

每天检查已配置的竞品公众号，把新文章整理成带来源的 Markdown，写短摘要，生成日报。

## 范围与非目标

- 做：发现新文章（搜狗微信搜索 + `inbox.txt` 兜底）、抓取公开文章、转 Markdown、按文章标识去重、日报、运行记录、失败分类。
- 不做：登录微信、绕过验证码、搭建 RSS 服务、保存图片到本地、监控非公开内容。

## 目录

| 路径 | 作用 |
| --- | --- |
| `monitor.py` | 唯一入口：`run`、`set-summary` |
| `sources.json` | 监控对象与参数 |
| `inbox.txt` | 搜狗被拦时手动放文章链接 |
| `wxmon/` | 实现（config / urls / discover / article / markdown / state / render / runner） |
| `tests/` | 单元与场景测试（假 HTTP，不联网） |
| `skills/wechat-competitor-monitor/SKILL.md` | 智能体执行步骤 |
| `output/` | 运行产物：`articles/` `digest/` `runs/` `state.json` |

## 运行与测试

```bash
python3 monitor.py run                 # 执行一次
python3 monitor.py run --no-sogou      # 只处理 inbox.txt
python3 monitor.py --output-dir /tmp/x run   # 换输出目录试跑
python3 -m unittest discover -s tests -t .   # 测试，不联网
```

Python 3.10+，只用标准库。

## 去重

键 = `__biz:mid:idx`（短链接 `/s/xxxx` 用 `s:xxxx`），忽略 `chksm`、`scene`、`sn`、`#rd`。键写入 `output/state.json`，终态（已整理、已删除、重试用尽、账号不匹配）不再请求。验证页和网络失败不计次数，下次继续重试。

## 失败处理

| 情况 | 处理 |
| --- | --- |
| 命中微信验证页 / 网络错误 | 标记待重试，不计次数，写入日报“需要关注” |
| 文章已删除 | 终态，不再重试 |
| 正文少于 `min_body_chars` | 重试 `max_attempts` 次；用尽后保存并标 `complete: false` |
| 页面无正文节点 | 计次，用尽后放弃 |
| 搜狗被拦 / 无结果 | 记录到运行记录；全部被拦且 inbox 为空时退出码 2，并声明“无法确认”，不报“无新文章” |
| 搜狗结果混有第三方转载 | 按 `__biz` 过滤；抓取后再按 `user_name` 复核 |
| `state.json` 损坏 | 中止，不覆盖 |

## 已知限制

- 搜狗微信搜索不是官方接口，会限流、要求登录或返回空。实测 Dify、FastGPT、Chatbox AI 搜不到各自官方号，MaxKB 官方号无结果，因此当前只监控飞致云。
- 文章链接必须保留搜狗给出的 `chksm` 参数，去掉后微信会跳验证页。
- 搜狗一次只返回约 10 条，且按相关度排序，不保证按时间。一天内发文超过搜狗展示量时，用 `inbox.txt` 补。
- 抽取式摘要只是兜底，模型摘要由定时任务里的智能体写入。

## 1 分钟使用说明

**看结果**：打开 `output/digest/<日期>.md`，是当天的日报（标题、发布时间、来源链接、摘要、文件路径）。单篇全文在 `output/articles/<公众号>/` 下，带来源链接的 Markdown。每次运行的细节（搜狗命中几条、被过滤几条、失败原因）在 `output/runs/<时间>.json`。

**改监控对象**：编辑 `sources.json` 的 `sources` 数组，增加一项：`id`（小写英文）、`name`、`queries`（搜狗搜索词）、`biz` 和 `user_name`。后两项取自该公众号任意一篇文章页源码里的 `var biz`、`var user_name`。暂停某个号把 `enabled` 改成 `false`。先用 `python3 monitor.py --output-dir /tmp/x run` 试跑，确认 `runs` 里 `links_matched` 大于 0，再让定时任务使用。

**改执行时间**：在 Cherry Studio 的“设置 → 计划任务”里编辑“竞品公众号监控-每日”，修改 Cron 表达式（当前 `0 9 * * *` 即每天 09:00，Asia/Shanghai）。也可以让智能体调用 `cron` 工具的 `update`。临时验收时，新建一个 `at` 为几分钟后的一次性任务，内容与每日任务相同。

**搜狗被拦时**：把文章链接逐行贴进 `inbox.txt`，下次运行自动整理；想立刻处理，执行 `python3 monitor.py run --no-sogou`。
