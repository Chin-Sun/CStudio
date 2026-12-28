# 星野生活 售后规则问答助手

客服输入订单情况和问题，助手只依据三份规则文件作答，并标注出处；资料没有的内容说明“无法确认”并转人工。

```
agent/system-prompt.md              粘贴到 Cherry Studio 智能体的系统提示词
skills/aftersales-qa/               导入 Cherry Studio 的 Skill（文件夹整体导入）
  SKILL.md                          判断流程、回答格式、缺口处理
  rules.json                        无理由退货期限、活动支付窗口（改规则时改这里）
  scripts/check_window.py           日期核算（天数不让模型心算）
  references/*.md                   三份规则的文本版，由脚本生成，带页码
scripts/build_references.py         考生资料 -> references 的转换脚本
tests/test_check_window.py          日期脚本测试，另含 rules.json 与原文一致性检查
docs/交付说明.md                    配置方式、三道题实际回答与依据、维护与限制
考生资料/                           客户提供的原始资料（只读）
```

重新生成并自检：

```
uv run --with python-docx --with pypdf python3 scripts/build_references.py
python3 -m unittest discover -s tests -v
```
