# 旅行攻略智能体

用户给出一个国内城市,智能体生成 3 日旅行攻略 PDF:A4、不超过 3 页,由旅行顾问(Cherry Studio)发给客户。

PDF 内容:行程安排、交通、住宿区域建议、大致预算、待客户确认的信息、需核实的信息、工具与 Skill 附录。

## 范围与非目标
- 只做国内城市。海外城市告知不支持。
- 不接任何付费或私有数据源,只用公开网页检索。
- 不放 Logo 和联系方式,页眉页脚只署公司名 Cherry Studio。
- 不做预订、支付、实时票务查询。

## 目录
| 路径 | 职责 |
|---|---|
| `agent/system-prompt.md` | 目标智能体的系统提示词(可直接粘贴) |
| `skills/travel-guide-pdf/` | Skill:流程说明、提示词规范、模板、脚本 |
| `skills/travel-guide-pdf/scripts/` | `build_guide.py` 入口,`validate.py` 校验,`render.py` 渲染,`chrome.py` 打印,`check_pdf.py` 检查,`toollog.py` 调用记录 |
| `tests/` | 单元与端到端测试,`fixtures/` 放样例 content.json |
| `docs/plans/` | 设计计划 |
| `artifacts/` | 运行产物,不入库 |

## 工作流
1. 智能体检索公开网页,每次调用用 `toollog.py` 记入 `toollog.jsonl`。
2. 智能体按 `prompts.md` 写 `content.json`。
3. `build_guide.py` 依次执行:校验、选择能排进 3 页的最大字号、Chrome 打印、pypdf 检查。
4. 附录由脚本根据 `toollog.jsonl` 生成,模型不手写。

退出码:0 成功,2 输入或内容校验失败,3 排不进 3 页,4 环境或 Chrome 问题,5 PDF 检查失败。失败时不留下 `guide.pdf`。

## 运行环境
Python 3、uv、Google Chrome(或 `CHROME_PATH` 指向 Chromium 系浏览器)。不需要密钥。

## 验证
```
uv run --with pypdf python -m unittest discover -s tests
```

## 已验证 / 未验证

已验证(2026-12-01,macOS,Chrome 158):
- 26 个测试通过,覆盖校验规则、调用记录、HTML 转义、退出码 0/2/3/4/5。
- 对 4 处关键规则做过突变检查(天数、转义、预算上下限、页数),测试都能变红。页数检查最初没被测试覆盖,已补负例。
- 用样例内容(成都)生成 PDF:3 页,无溢出,中文可提取,字体已嵌入,逐页目视无乱码、无大块空白。第 1 页底部留白约 20%。

未验证:
- 未在 Cherry Studio 中导入 Skill、绑定智能体,也未用真实对话跑过完整流程。
- 样例 PDF 的内容来自测试夹具,不是联网检索结果,不能当作真实攻略发给客户。
- 联网检索的质量、模型写出的 content.json 一次通过校验的比例,没有测过。
- 只测过成都一个城市。城市名过长、景点名过长时的版式没有测。
- 只在 macOS 上测过。Windows 和 Linux 的 Chrome 路径与中文字体未测。
