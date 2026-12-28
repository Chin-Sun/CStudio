# content.json 生成说明

本 Skill 只有一个模型步骤:把检索结果写成 content.json。校验由 `validate.py` 执行,下面的上限与它一致。

## 输入变量
- `city`:用户给的城市名
- `meta`:出行假设(season、travelers、origin、budget_level),缺省值见 SKILL.md
- `facts`:本次检索得到的要点(景点、交通、住宿片区、价格、开放规则)

## 输出
只输出合法 JSON。字段与上限(字符数):

| 字段 | 要求 |
|---|---|
| city | ≤12 |
| title | ≤20,如"成都 3 日深度游" |
| subtitle | ≤40 |
| overview | ≤100 |
| meta | season、travelers、origin、budget_level,各 ≤16 |
| highlights | 3 到 4 条,各 ≤24 |
| transport | arrival ≤90,local ≤90,tips 2 到 4 条各 ≤40 |
| days | 恰好 3 项,day 为 1、2、3 |
| days[].theme | ≤16 |
| days[].day_transport | ≤60 |
| days[].slots | 恰好 3 项,period 依次为 上午、下午、晚上 |
| slot.time | `HH:MM-HH:MM` |
| slot.title | ≤22 |
| slot.detail | ≤64 |
| slot.transport | 可为 null,否则 ≤30 |
| slot.flag | null、confirm、verify 三选一,全文至少一个非 null |
| budget | basis ≤40;items 4 到 7 项:name ≤12、low/high 非负整数且 low ≤ high、note ≤30 |
| lodging | 2 到 3 项:area ≤12、fit/pros/cons ≤30、price_range ≤20 |
| confirm_items | 3 到 6 项:item ≤16、assumption ≤40 |
| verify_items | 3 到 7 项:item ≤24、why ≤40、source ≤30 |
| sources | 0 到 5 项:name ≤20、url 以 http(s):// 开头 |
| offline_notice | 仅在没有成功检索时必填,≤60 |

## 写作要求
- 同一天的景点按区域集中安排,减少折返。时间要写得出可执行的先后顺序。
- 所有文本是具体陈述。不用"某某""待定""TBD"等占位词。
- 不确定的数字不写,改写成 verify_items。
- 不输出 Markdown,不加注释。

## 校验失败时
把脚本打印的错误清单逐条修正后重跑。"limit N" 表示字符超限,要缩短该字段,不要删除其他必填信息。

## 样例
`tests/fixtures/chengdu.content.json` 是一份通过全部校验的完整样例,仅用于测试,其中内容不是联网检索结果。
