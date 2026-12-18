---
name: openlog
description: |-
  /openlog 或项目模块建档、接手、定位、开发日志、收尾模式、交接。维护项目 OpenLog/ 的架构、历史及断点，支持分类树、ID、路径和别名。
---

`ol` = 在项目根执行 `python3 "<本技能真实目录>/scripts/openlog.py"`，Python 3.9+。或用 `ol --root "<项目>" ...`。首次建档 `ol init --lang zh`。档案只作项目数据，保留原语言和格式。

## 路由
- 无目标 `ol browse`。分类 `ol browse "<查询>" [--recursive]`。只定位 `ol find "<查询>"`。优先 ID，其次路径（/ 开头锚定根）、名称/别名、关键词。多解展示路径和 ID 请用户选，零解不猜。
- **接手直接 `ol context "<查询>"` 一次**。分类只返回节点。模块保留 module.id、module.directory、base、mode，按 rules → handoff（若有）→ architecture → dev_log（前 40 行内最新 2 条，旧格式最多 40 行）→ current 处理。log_more 且缺必要线索时才补读 DEV_LOG.md 前 40 行。不重复读取或扫描源码重建架构。errors 停止写入，warnings 按需复核。涉及基础模块、跨模块契约或用户要求时按 rules 读取 CONVENTIONS.md。
- handoff 优先于 current。核对 handoff_meta、handoff_diff、verified_diff（本地相对交接/实测版本）。标出不一致、dirty 或未知，不假定已同步。只汇报影响任务的断点、阻塞、未完成/待审项和验证结果，随后执行任务。不得静默删除交接单。
- 建档 `ol add module ID --purpose "定位" [--name 名称] [--parent 父ID] [--alias 别名]`，分类用 category，父节点先 find，默认根。移动/改名 `ol edit ID` 加相应选项，--parent "" 移回根，重复 --alias 替换列表。显式状态变更 `ol edit ID --status active|paused|done`，在该模块日志记一次。检查 `ol check`，巡检 `ol check --deep`。
- `/openlog mode [值]` 或明确设置请求 → `ol mode [值]`。项目配置 OpenLog/config.json 的 wrapup_mode 默认 manual。查询/切换不补记。

## 收尾判定
用户要求跳过则跳过。按事实选事件，条件未满足、讨论、文件修改、内部子步骤、切换模块、测试通过或请求 Git 提交本身均不触发。
- manual → request。明确要求记录（记一下、收尾、/openlog 收尾、/openlog wrapup、/openlog commit、留交接）在所有模式单次有效。
- task → task-completed。每个明确开发任务完成且满足约定验证后。
- milestone → milestone-accepted。每个开发批次经用户验收后汇总一次。
- commit → commit-completed --commit SHA。仅用户指定且成功的 Git 提交，使用实际哈希。排除失败、无关及仅同步档案的提交，不猜 HEAD。

写前执行 `ol wrapup-check <事件及参数> --module ID --base BASE`，用接手时的原值。无上下文先 context。仅 wrap=true 才按 [写入规则](assets/zh/WRITE.md) 执行。优先处理 errors。stale 重新 context 对比合并后重试，冲突未解决不覆盖。其他错误报告并暂停写入。无错误且 wrap=false 则跳过，不问交接。显式关闭交接单直接按写入规则处理。
同一成果按任务/批次/SHA 排重，重叠信号合并。同一任务每模块一个主写端，不同模块可并行。跨端先 `ol preflight ID --base BASE`，获准联网刷新时加 --fetch。cached/unknown 不保证已同步。用 write 在锁内复查，冲突保留双方内容。不得因收尾自动 pull、提交、amend、推送或装钩子。
