# 写入规则
仅操作 context 确认的模块目录。保留并发修改。未明确要求不得创建或删除 HANDOFF.md。

用 `ol write ID 事件 [--commit SHA] --base BASE` 从 stdin 读 JSON，事件及原始 base 与判定一致。只传变动字段，current、architecture 为完整正文，entry 为单条日志（保留历史），handoff 为下述对象。锁内复查，单文件原子替换。errors 时重读核对，禁止直接覆盖或盲重试。upstream_changed/unmerged 先协调同步。无 written 即未确认完成。

## 交接
- 标准收尾前，已有 handoff 必须询问是否一并关闭。否则保留并提示。明确关闭或 /openlog handoff close 时，先吸收到同次写入的字段，确认后加 --close-handoff，写入成功才删除。无文件则告知。已完成、审核结论入日志，未完成入 current，验证失败入 TODO，已落地契约入架构。归属不明先问。与本次收尾合并排重。
- 明确留交接或 /openlog handoff 时同步标准收尾。旧交接覆盖前说明损失，确认后才加 --replace-handoff。handoff.body 必填，短列目标、路径、决策、验证、未完成、待审核。其余字段可选字符串 agent、environment、verified（实测版本）、verified_commit（实测 SHA）、deployed（部署状态/环境/版本）、next_agent、milestone。未知省略，禁止从 HEAD 推断实测或部署。CLI 自动记录时间和本地 Git 状态。

## 标准收尾
1. DEV_LOG.md 标题下插入 `## YYYY-MM-DD HH:MM — 摘要`（本地时间，≤60 字）。随后 1–3 行记变更、path:line、验证和关联断点。提交模式记返回的完整 SHA。审查条目加 [审查]，含范围/结论/修复。跨模块只在主模块写全，其他仅一行日期和引用。
2. CURRENT.md 更新时间、目标、完成（≤5）、进行中、下一步、阻塞。总长 <30 行。仅向其他模块 inbox 追加日期、来源、请求，不改对方契约。所有者处理本模块 inbox（待处理≤5），接受转接口，拒绝记原因，延后转 TODO，然后移除已处理项。
3. ARCHITECTURE.md 仅更新变化的公开接口、依赖、关键路径或设计理由。可复用的项目约定仅经用户明确确认后写 OpenLog/CONVENTIONS.md（编号、适用范围、例外、模板、实例），INDEX 顶部保留指针，日志引用编号。无状态或索引变化不改 INDEX。
4. DEV_LOG 超过 500 行时，按条目将超过 90 天的记录合并至 DEV_LOG.archive/YYYY-MM.md，月内倒序，确认写入后再移除原条目并保留归档链接。日常接手禁止全文读历史。所有档案避免粘贴完整 diff。
