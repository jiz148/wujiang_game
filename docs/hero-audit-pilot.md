# 星辰短测记录

本轮用星辰（R114）校验逐将测试方法。公开名册有 388 名武将，另有 10 个战略模式单位注册项。星辰的运行时清单包含 6 项技能。本轮验证了下面 5 个场景，完成了流星的单技能测时和一次完整选招测时。星辰的全部技能和其余 387 名武将仍待逐项验收。

## 从原文写出的预期

依据《武将yoo.xlsx》「最新武将」第 114 行，星辰可以用星辰步追加一次普通移动，用流星处理直线上超出普攻距离的敌人，并通过附近单位实际受伤积攒变身资源。飞龙形态的分身收益取决于走过的距离和对方回合结束时的清除效果。已有答复 R114-1 规定流星的直线起点须在当前范内，R114-2 给出了走六格留下三个分身的例子。

| 独立场景 | 实际验证的行为 | 原始记录 |
| --- | --- | --- |
| 星辰步 | 已走一步后发动，第二次普通移动成功，自己的回合结束后普通移动上限恢复为一 | [结果](../reports/hero-rule-audit/f0f8a24784c84fc1a3c7ed88601a3129/audit.json) |
| 受伤蓄能 | 远处伤害和完全被盾挡住的攻击均未加点。范围内敌人、本人、友方实际掉血后各加一点 | [结果](../reports/hero-rule-audit/54b48db1ccb144e89808bcf3613d7cf1/audit.json) |
| 分身清除 | 飞龙走六格留下三个分身，自己的回合结束时仍在，对方回合结束时清除 | [结果](../reports/hero-rule-audit/c4f6eb92a1bb4c98ad6ac7a9e7c57d36/audit.json) |
| 流星手动对照 | 星辰已移动，两名敌人各剩 1 血。选择同一条合法六格直线后，两敌阵亡，消耗 2 魔 | [结果](../reports/hero-rule-audit/0b10de6b1fb949b5ac53e596dc274c5f/audit.json) |
| 流星自由选择 | 在相同初始局面，标准 AI 第一手自行选择了覆盖两人的流星。经正式结算，两敌均为 0 血 | [实际动作](../reports/hero-rule-audit/9570496321584087a930c931d6d3bd53/worker.log) |

第一次自由选招测试误读了决策函数的返回值。修正后，手动对照又发现原棋局的一条攻击线伸出了地图。修正起点并验证合法性后，保留原先的双杀断言重测通过。这两次属于测试工具和棋局构造问题。

## 同一压力棋局的分项耗时

请求 30 个单位，开放棋局加入入场附属单位后实际有 33 个。使用标准完整 AI、种子 17、单工作进程、Windows 进程组 CPU 上限 5%、内存上限 768 MiB。下表三次墙钟读数取自未开启分段跟踪的测量，建局时间另计。两个测试保存的输入 SHA-256 相同。

| 测量范围 | 三次墙钟耗时（毫秒） | 中位数 | 最大值 | CPU 时间中位数 | 候选数 | 原始记录 |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 流星单技能候选及评分 | 734、581、602 | 602 ms | 734 ms | 484 ms | 10 | [测时及分段](../reports/hero-rule-audit/adf6599eba34494a97b732eaf4cf8447/result.json) |
| 完整 AI 自由选招 | 892、750、768 | 768 ms | 892 ms | 641 ms | 25 | [测时及选择](../reports/hero-rule-audit/8156798e804b4c3ab0fa0d42cd829275/result.json) |

完整 AI 选了流星。在独立的诊断样本里，单技能的候选生成约 162 ms，敌方收益筛选调用 12 次，评分调用 10 次。源码中 `H1LineDamageSkill.preview` 会求两次同一组攻击线；`StarMeteorSkill.ai_payload_value` 在计算每个落点价值时还会通过 `chosen_cells` 重新枚举合法攻击线。下一项可做保持现有候选和评分的同输入优化实验，节省多少仍待实测。

另一个贴身棋局实际有 31 个单位。在三次测量中，单技能管线中位耗时约 953 ms，最终没有接受流星候选。这个结果记录为覆盖缺口。需检查具体落点和敌我收益，才能判定 AI 筛选是否合理。[贴身棋局记录](../reports/hero-rule-audit/33b4ef4676414b55b25bdc12a373a1d1/audit.json)

## 复跑与保护

以下每条命令只派发一个任务。规则测试有 12 秒进程上限，AI 测试有 8 秒进程上限。另一次演练将上限缩到 0.2 秒，触发超时，随后在相同入口成功读取全名册。整机硬件或驱动故障仍可能导致系统失去响应。[超时记录](../reports/hero-rule-audit/b254175bf9e546749e69379b5b0078f7/audit.json) · [后续名册读取](../reports/hero-rule-audit/94d381e1b90346c8a86004847aa14754/audit.json)

```powershell
python tools/audit_hero_case.py --hero excel_r114 --case meteor-control
python tools/audit_hero_case.py --hero excel_r114 --case meteor-free-choice
python tools/audit_hero_case.py --hero excel_r114 --skill star_meteor --scenario mixed-open
python tools/audit_hero_case.py --hero excel_r114 --full --scenario mixed-open
```
