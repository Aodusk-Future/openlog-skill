# OpenLog

> A lightweight per-module development journal for [Claude Code](https://claude.com/claude-code) and [Codex CLI](https://github.com/openai/codex) — keep architecture, dev log, and current-stage notes for every module of a large project, so agents can resume work with one CLI call.
>
> 一个轻量级的"按模块开发档案"工具,同时支持 [Claude Code](https://claude.com/claude-code) 和 [Codex CLI](https://github.com/openai/codex)——为大型项目的每个模块沉淀架构说明、开发日志、当前断点,让 Agent 通过一次 CLI 调用接手工作。

[中文版说明 ↓](#中文)

---

## Why OpenLog?

When a project grows past a handful of modules, three things start to hurt:

1. **High handoff cost** — a new session (or a new agent) has to re-derive "where did we stop?" and "why is it built this way?"
2. **Design / implementation drift** — architectural decisions live in chat history and slowly disappear.
3. **Wasted tokens on re-exploration** — every fresh context has to grep / read the same files to rebuild understanding.

OpenLog fixes this by writing the three pieces of context that matter — **architecture, dev log, current breakpoint** — into three fixed files per module, then standardising how Claude reads and updates them.

## Quick Start

Works with both [Claude Code](https://claude.com/claude-code) and [Codex CLI](https://github.com/openai/codex) — they use the same SKILL.md format.

```bash
# For Claude Code
git clone https://github.com/Aodusk-Future/openlog-skill ~/.claude/skills/openlog

# For Codex CLI (identical workflow, same trigger commands)
git clone https://github.com/Aodusk-Future/openlog-skill ~/.codex/skills/openlog
```

For a shared checkout, install `SKILL.md`, `scripts/` and `assets/` together. From the checkout root, use the command below to refresh a physical Codex copy. If your existing post-commit hook copies only `SKILL.md`, replace its copy command with this one. A Claude installation symlinking `SKILL.md` can use the resources beside its resolved target. The CLI requires Python 3.9+ and uses the standard library.

```bash
rsync -a --exclude __pycache__ SKILL.md scripts assets ~/.codex/skills/openlog/
```

Then in any Claude Code or Codex session, type:

```
/openlog
```

…or just say something like "let's work on the Combat module" / "start the Combat module" — the agent will recognise the trigger and run the OpenLog workflow.

## How It Works

### Data layout (lives in your project root)

```
OpenLog/
├── config.json                       # Optional project wrap-up mode
├── INDEX.md                          # Category tree, module metadata and project rules
├── <ModuleA>/
│   ├── ARCHITECTURE.md               # Module architecture — kept up to date
│   ├── DEV_LOG.md                    # Dev log, newest entries on top
│   ├── DEV_LOG.archive/              # Auto-archive when DEV_LOG > 500 lines
│   │   └── YYYY-MM.md
│   └── CURRENT.md                    # Current breakpoint, <30 lines
└── <ModuleB>/...
```

The `OpenLog/` directory is committed to your project's git, so multiple worktrees / multiple agents / multiple humans share the same journal.

### Browse or search from the command line

Run from the project root. This example uses the Codex install path. You can also pass `--root PROJECT` before any subcommand.

```bash
ol() { python3 ~/.codex/skills/openlog/scripts/openlog.py "$@"; }
ol init --lang en
ol add category gameplay --name Gameplay --purpose "Gameplay modules"
ol add module Combat --name Battle --purpose "Combat flow" --parent gameplay
ol add module Damage --name "Damage Calculation" --purpose "Calculate final damage" --parent Combat --alias Hits
ol browse gameplay --recursive
ol find Hits
ol find "Battle/Damage Calculation"
ol edit Damage --parent gameplay
ol context Damage
ol check
```

`find` returns the stable ID, full display path and module directory. It returns all tied candidates for selection. A leading slash anchors a path at the root. Legacy `Module | One-line definition | Status` tables work immediately. The first edit that needs tree metadata expands the index in place. Moving or renaming a node preserves dossier paths and history.

### Two-phase workflow

**Startup phase** (when you invoke the skill):
1. Run `ol context QUERY` for a single JSON response with module metadata, project rules, mode, any handoff, architecture, recent log, current progress and a local fingerprint (`base`). Ambiguous queries return candidates. A category returns only its node.
2. For a versioned handoff, `handoff_meta` holds the saved metadata. `handoff_diff` and `verified_diff` compare local HEAD with the saved and tested commits respectively. A dirty tree cannot be reproduced from HEAD alone. Text-only handoffs remain readable.

**Wrap-up phase** follows the project mode described below. The agent runs these steps once per outcome.
1. Prepend a new entry to DEV_LOG (timestamp + summary + key files + link to CURRENT items).
2. Update CURRENT (move "in progress" items, log new blockers, refresh timestamp).
3. Update ARCHITECTURE **only** if interfaces / dependencies / key files changed.
4. Auto-archive old DEV_LOG entries when the file exceeds 500 lines.

### Choose when to wrap up

In chat, use `/openlog mode` to see the current mode or `/openlog mode milestone` to switch. The equivalent CLI commands are `ol mode` and `ol mode milestone`. The setting is shared across the project in `OpenLog/config.json`, for example `{"wrapup_mode": "milestone"}`. Projects without a setting use manual mode.

| Mode | When the agent records progress |
| --- | --- |
| `manual` (default) | You explicitly request a log entry |
| `task` | Each clearly defined development task is complete |
| `milestone` | You accept a batch of work, with one entry for the batch |
| `commit` | A Git commit you designated succeeds and its hash is verified |

Use `/openlog wrapup` to record once in any mode. The alias `/openlog commit` also requests a log entry. Neither command runs Git commit. For commit mode, identify the commit in advance or supply its hash. The active agent checks the event and updates the documents. There is no background watcher or Git hook.

To preview the decision without writing, run `ol wrapup-check milestone-accepted` or `ol wrapup-check commit-completed --commit <SHA>`. See all events with `ol wrapup-check --help`. Invalid configuration stops the check and is reported by `ol check`.

### Agent checks

- Pickup uses the first 40 lines of DEV_LOG and returns up to two recent timestamped entries for standard logs. `log_more` indicates omitted text. A review warning uses the last Git change for a clean tracked architecture file, otherwise its modification time. Write instructions load on demand from `assets/en/WRITE.md` or `assets/zh/WRITE.md`.
- Pass the original module ID and base to `ol wrapup-check request --module ID --base BASE` (substitute the actual event). A changed local context returns `stale` and exit 1. Reload and reconcile before writing. This checks the module, rules, mode and dossier including the 40-line log window. The preview holds no lock across commands. Use the guarded writer below.
- `ol check` validates the index, configuration and module files. Missing, empty, unreadable or symlinked dossiers fail. Length limits and unregistered dossier directories produce warnings. Issues use `[code, module, file?]`. Use `ol check --index-only` to skip dossier checks during migration.
- `ol check --deep` also checks local Markdown links in active documents, project-relative paths in architecture file lists, inboxes over 5 items, handoffs over 7 days old, version evidence and architecture drift (over 30 days with at least 5 newer log entries). Add `--strict` to fail on warnings. Checks never repair files.

### Multi-device writes

Keep one primary writer per module. Different modules can progress independently. `ol preflight Combat --base BASE` checks local conflicts and the current branch's cached upstream. Add `--fetch` for a network refresh without merging. A missing upstream is unknown. Changes that have not reached a shared remote are invisible to other clones.

```bash
# BASE comes from ol context Combat. Supply the actual event and evidence.
ol write Combat request --base "$BASE" <<'JSON'
{"entry":"## 2026-01-01 12:00 — Tests passed","handoff":{"body":"Review pending","environment":"Cloud","verified":"v1.2","deployed":"NAS v1.1","next_agent":"Mac","milestone":"M5"}}
JSON
```

The JSON patch accepts full `current` and `architecture` documents, one prepended `entry`, and a `handoff` object. Set `handoff.verified_commit` only for an actual tested SHA. The CLI resolves it locally, captures time and Git state and leaves unknown fields null. Existing handoffs require confirmation before `--replace-handoff` or `--close-handoff`. For closure include the absorbed information in the patch.

The writer checks the event, local base, merge conflicts and incoming module changes under the shared checkout lock. Each file replacement is atomic. A multi-file patch is not a transaction. Reload context after interruption. External editors and other clones do not share this lock.

## Customisation

The workflow entry point is [`SKILL.md`](SKILL.md). Edit the rules, file templates, or wrap-up triggers to match your team's conventions.

A reference English-language version of the skill body is provided at [`SKILL.en.md`](SKILL.en.md). To use it, replace the YAML body of `SKILL.md` with the English content, or rename it directly.

## License

[MIT](LICENSE) — do whatever you want with it; attribution appreciated but not required.

---

<a id="中文"></a>
# 中文

## 为什么需要 OpenLog？

当项目模块数超过几个，就会遇到三个痛点：

1. **接手成本高**——新会话或新 agent 要重新摸清"上次做到哪""为什么这么设计"
2. **设计与实现分裂**——架构决策散落在对话里，没有沉淀
3. **重复探索浪费 token**——每次新上下文都要 grep / read 同一批文件重建理解

OpenLog 把"架构说明 + 开发日志 + 当前断点"沉淀到每个模块固定的三个文件里，并标准化 Claude 读写它们的方式。

## 快速上手

同时支持 [Claude Code](https://claude.com/claude-code) 和 [Codex CLI](https://github.com/openai/codex)——两者用相同的 SKILL.md 格式。

```bash
# Claude Code
git clone https://github.com/Aodusk-Future/openlog-skill ~/.claude/skills/openlog

# Codex CLI（工作流完全一致,触发命令也相同）
git clone https://github.com/Aodusk-Future/openlog-skill ~/.codex/skills/openlog
```

使用同一份源码安装时，在仓库根目录运行下面的命令更新 Codex 副本。如果已有 post-commit 钩子只复制 `SKILL.md`，请将其复制命令替换为这一行。Claude 通过符号链接读取 `SKILL.md` 时，可从链接目标所在目录找到脚本及模板。索引命令需要 Python 3.9 或更高版本，仅依赖标准库。

```bash
rsync -a --exclude __pycache__ SKILL.md scripts assets ~/.codex/skills/openlog/
```

之后在任何 Claude Code 或 Codex 会话里输入：

```
/openlog
```

…或者直接说"开始开发 Combat 模块" / "接手战斗模块"等,agent 会识别触发条件并走 OpenLog 工作流。

## 工作原理

### 数据布局（位于项目根目录）

```
OpenLog/
├── config.json                       # 可选的项目收尾模式
├── INDEX.md                          # 分类树、模块元数据及项目约定
├── <模块A>/
│   ├── ARCHITECTURE.md               # 模块架构（保持最新）
│   ├── DEV_LOG.md                    # 开发日志（倒序，最新在最上）
│   ├── DEV_LOG.archive/              # DEV_LOG > 500 行时自动归档
│   │   └── YYYY-MM.md
│   └── CURRENT.md                    # 当前断点（< 30 行）
└── <模块B>/...
```

`OpenLog/` 目录跟随项目 git 仓库提交，团队 / 多 worktree / 多 agent 共享同一份档案。

### 从命令行浏览或定位

在目标项目根目录运行。下面使用 Codex 的安装位置，也可在子命令前用 `--root 项目目录` 指定项目。

```bash
ol() { python3 ~/.codex/skills/openlog/scripts/openlog.py "$@"; }
ol init --lang zh
ol add category gameplay --name 玩法 --purpose "玩法模块分组"
ol add module Combat --name 战斗 --parent gameplay --purpose "战斗流程"
ol add module Damage --name 伤害结算 --parent Combat --alias 算伤 --purpose "计算最终伤害"
ol browse gameplay --recursive
ol find 算伤
ol find 战斗/伤害结算
ol edit Damage --parent gameplay
ol context Damage
ol check
```

`find` 返回稳定 ID、完整显示路径和模块目录。同名时返回候选路径供选择，路径开头加 `/` 可指定从根匹配。旧的「模块｜一句话定位｜状态」三列表直接可用，首次写入树状元数据时自动扩表。移动或改名保留原有档案路径和历史。

### 两阶段工作流

**启动阶段**（唤起 skill 时）：
1. 运行 `ol context 查询词`，一次返回模块、项目约定、模式、交接单（若有）、架构、近期日志、当前断点与本地内容摘要 `base`。多解只返回候选，分类只返回节点。
2. 新版交接单返回 `handoff_meta`。以本地 HEAD 为观察点，`handoff_diff` 对比留交接时的提交，`verified_diff` 对比明确记录的实测提交。dirty 为真时仅靠 HEAD 无法复现现场。兼容旧版纯文本交接单。

**收尾阶段**按下方配置触发，同一份成果只记录一次。
1. 在 DEV_LOG 顶部插一条新记录（时间戳 + 摘要 + 关键文件 + 关联 CURRENT 条目）
2. 更新 CURRENT（"进行中"移走 / 标记新阻塞 / 刷新时间戳）
3. **仅当**接口 / 依赖 / 关键文件变化时才改 ARCHITECTURE
4. DEV_LOG > 500 行时自动归档老条目

### 设置收尾模式

在对话中用 `/openlog mode` 查看当前模式，用 `/openlog mode milestone` 切换到里程碑模式。命令行对应 `ol mode` 和 `ol mode milestone`。设置保存在项目共用的 `OpenLog/config.json` 中，例如 `{"wrapup_mode": "milestone"}`。未配置的项目默认使用手动模式。

| 模式 | 配置值 | 何时记录 |
| --- | --- | --- |
| 手动模式（默认） | `manual` | 用户明确要求后记录 |
| 任务模式 | `task` | 每个明确的开发任务完成后记录 |
| 里程碑模式 | `milestone` | 每个开发批次验收通过后汇总记录一次 |
| 提交模式 | `commit` | 指定的 Git 提交成功并核验哈希后记录 |

任何模式下都可以用 `/openlog 收尾` 单次记录。别名 `/openlog commit` 同样只请求记日志，不执行 Git 提交。使用提交模式时，请事先说明要记录哪次提交，或提供提交哈希。收尾由使用 OpenLog 的 agent 在工作流内执行，无后台监听或 Git 钩子。

可用 `ol wrapup-check milestone-accepted` 或 `ol wrapup-check commit-completed --commit <SHA>` 只读预览判定结果，用 `ol wrapup-check --help` 查看全部事件。配置无效时判定会报错，`ol check` 也会检查配置。

### Agent 检查

- DEV_LOG 最多读取前 40 行，标准时间戳日志只返回其中最近两条。省略内容时标记 `log_more`。架构复核提醒优先采用无本地修改文件的 Git 最后变更时间，无法获取时使用文件修改时间。写入时才加载 `assets/zh/WRITE.md`。
- 收尾时运行 `ol wrapup-check request --module ID --base BASE`，替换为实际事件并传入接手时的 ID、base。本地上下文已变时返回 `stale` 和退出码 1，需要重新接手、合并。比较范围包括模块信息、协作约定、模式及档案（日志只比较前 40 行）。预检不会跨命令持锁，实际写入使用下方命令。
- `ol check` 检查索引、配置和模块档案。目录缺失、必需文件缺失、空文件、不可读或符号链接会报错，超过长度限制或发现未注册档案目录会警告。问题格式为 `[代码, 模块, 可选文件名]`。迁移时用 `ol check --index-only` 跳过档案检查。
- `ol check --deep` 额外检查活动档案的 Markdown 本地链接、架构文件清单中的项目相对路径、超过 5 条的 inbox、超过 7 天的交接单、交接版本和架构复核条件（超过 30 天且至少有 5 条更新日志）。加 `--strict` 让警告也返回失败。检查始终只读。

### 跨设备写入

每个模块由一个主要开发端维护，不同模块可并行。`ol preflight Combat --base BASE` 检查本地冲突和当前分支已缓存的上游状态。加 `--fetch` 刷新远端引用，不合并。无上游时状态未知。未推送的其他副本变更对本地不可见。

```bash
# BASE 取自 ol context Combat，事件和证据按实际情况填写
ol write Combat request --base "$BASE" <<'JSON'
{"entry":"## 2026-01-01 12:00 — 测试通过","handoff":{"body":"待复核","environment":"Cloud","verified":"v1.2","deployed":"NAS v1.1","next_agent":"Mac","milestone":"M5"}}
JSON
```

JSON 按需传入完整的 `current`、`architecture`、待插入的单条 `entry` 和 `handoff` 对象。实测提交明确时传 `handoff.verified_commit`。CLI 在本地解析为完整 SHA，自动采集时间和 Git 状态，未知字段填 null。已有交接单须确认后才可用 `--replace-handoff` 覆盖或 `--close-handoff` 关闭。关闭时将吸收的信息写入同一份变更。

写入命令在本地锁内重查收尾事件、原始 base、合并冲突和上游同模块变更。单文件原子替换，多文件无整体事务保障，中断后应重新读取上下文。外部编辑器和不同 Git 副本不共用此锁。

## 自定义

技能工作流入口为 [`SKILL.md`](SKILL.md)，规则、模板、触发口令都可以按团队习惯改。

如需英文版 skill body，参考 [`SKILL.en.md`](SKILL.en.md)。把 `SKILL.md` 的正文替换为英文内容，或者直接改名使用即可。

## 许可证

[MIT](LICENSE)——随便用，署名鼓励但不强制。
