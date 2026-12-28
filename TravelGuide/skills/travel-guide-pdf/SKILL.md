---
name: travel-guide-pdf
description: 为国内城市生成 3 日旅行攻略 PDF(不超过 3 页,含行程、交通、住宿、预算、待确认与需核实标注、工具附录)。用户说"我要去某城市玩"、要旅行攻略或行程 PDF 时使用。
---

# 旅行攻略 PDF

输入一个国内城市,输出 `artifacts/<城市>/guide.pdf`:A4、3 页、可直接发给客户。

## 流程(顺序固定)

1. **确认输入**。只处理国内城市。缺省值:2 位成人、中档、上海出发、近期春秋季、人民币。
2. **建工作目录**:`artifacts/<城市>/`。日志文件为 `artifacts/<城市>/toollog.jsonl`。
3. **联网检索**。用 web_search / web_fetch 查景点、交通、住宿片区、价格、开放规则。每次调用后立刻记录:
   ```
   python <skill>/scripts/toollog.py add --log artifacts/<城市>/toollog.jsonl --tool web_search --purpose "一句话说明查了什么"
   ```
   调用失败时加 `--status failed`。`--tool` 只用真实工具名(web_search、web_fetch)。
4. **写 content.json**,保存到 `artifacts/<城市>/content.json`。字段、长度上限和写法见 [prompts.md](prompts.md)。
5. **构建**:
   ```
   uv run --with pypdf python <skill>/scripts/build_guide.py --content artifacts/<城市>/content.json --log artifacts/<城市>/toollog.jsonl --out artifacts/<城市>
   ```
6. **按退出码处理**:

   | 退出码 | 含义 | 动作 |
   |---|---|---|
   | 0 | 成功 | 交付 PDF |
   | 2 | 输入或内容校验失败 | 按错误清单改 content.json 后重跑 |
   | 3 | 排不进 3 页或页面太空 | 缩短或补充对应页内容后重跑 |
   | 4 | Chrome 缺失或超时 | 告知用户安装 Google Chrome 或设置 CHROME_PATH,不重试内容 |
   | 5 | PDF 检查失败 | 按清单排查,不交付 |

   2、3、5 最多重试 2 次,仍失败就如实汇报。
7. **回复用户**:PDF 路径加 3 到 5 句概述。

## 规则

- 易变信息(开放时间、票价、班次、预约、价格)必须出现在 verify_items。
- 取决于客户的信息(日期、出发地、人数、预算、偏好)必须出现在 confirm_items,并写明采用的假设。
- 行程里依赖这些信息的条目,把 `flag` 设为 `confirm` 或 `verify`。
- 预算全部用整数人民币区间,备注口径(几人、几晚、含不含大交通)。合计由脚本计算,不要自己写。
- 检索全部失败时,在 content.json 加 `offline_notice`(说明未联网核对),并如实告知用户。
- 不手写附录。附录由脚本从 toollog.jsonl 生成。

## 依赖

Python 3、uv、Google Chrome(或 CHROME_PATH 指向 Chromium 系浏览器)。pypdf 由 `uv run --with pypdf` 临时提供。中文字体用系统字体(macOS 自带)。
