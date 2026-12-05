# OpenLog

> A lightweight per-module development journal for [Claude Code](https://claude.com/claude-code) and [Codex CLI](https://github.com/openai/codex) — keep architecture, dev log, and current-stage notes for every module of a large project, so any future session or agent can pick up the work in under 1k tokens.
>
> 一个轻量级的"按模块开发档案"工具,同时支持 [Claude Code](https://claude.com/claude-code) 和 [Codex CLI](https://github.com/openai/codex)——为大型项目的每个模块沉淀架构说明、开发日志、当前断点,让未来任何会话 / agent 都能在 1k token 以内接手工作。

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
ol check
```

`find` returns the stable ID, full display path and module directory. It returns all tied candidates for selection. A leading slash anchors a path at the root. Legacy `Module | One-line definition | Status` tables work immediately. The first edit that needs tree metadata expands the index in place. Moving or renaming a node preserves dossier paths and history.

### Two-phase workflow

**Startup phase** (when you invoke the skill):
1. Read the project rules and resolve a query by ID, display path, name, alias or keyword. For plain `/openlog`, browse the root nodes.
2. On ambiguity, choose from full paths and IDs. On pickup, read any open HANDOFF, then ARCHITECTURE, the first 40 lines of DEV_LOG, and CURRENT.

**Wrap-up phase** (only triggered by explicit user signal — "done", "wrap it up", "next task", `/openlog commit`, etc.):
1. Prepend a new entry to DEV_LOG (timestamp + summary + key files + link to CURRENT items).
2. Update CURRENT (move "in progress" items, log new blockers, refresh timestamp).
3. Update ARCHITECTURE **only** if interfaces / dependencies / key files changed.
4. Auto-archive old DEV_LOG entries when the file exceeds 500 lines.

### Designed for low token cost

- Resuming a module: typically **700-1000 tokens** of reads, no grep, no whole-codebase exploration.
- Creating a module: **~300 tokens**.
- Wrap-up: **~150-400 tokens** (ARCHITECTURE updates are skipped most of the time).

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
ol check
```

`find` 返回稳定 ID、完整显示路径和模块目录。同名时返回候选路径供选择，路径开头加 `/` 可指定从根匹配。旧的「模块｜一句话定位｜状态」三列表直接可用，首次写入树状元数据时自动扩表。移动或改名保留原有档案路径和历史。

### 两阶段工作流

**启动阶段**（唤起 skill 时）：
1. 读取项目约定，然后按 ID、显示路径、名称、别名或关键词定位。直接输入 `/openlog` 会列出根节点。
2. 同名时按完整路径和 ID 选择。接手模块时先检查 HANDOFF，再读取 ARCHITECTURE、DEV_LOG 前 40 行和 CURRENT。

**收尾阶段**（仅在用户明确发信号时触发——"做完了""收尾""下一个任务""`/openlog 收尾`"等）：
1. 在 DEV_LOG 顶部插一条新记录（时间戳 + 摘要 + 关键文件 + 关联 CURRENT 条目）
2. 更新 CURRENT（"进行中"移走 / 标记新阻塞 / 刷新时间戳）
3. **仅当**接口 / 依赖 / 关键文件变化时才改 ARCHITECTURE
4. DEV_LOG > 500 行时自动归档老条目

### 为低 token 设计

- 接手已有模块：**~700-1000 tokens**，无需 grep，无需全代码库探索
- 新建模块：**~300 tokens**
- 收尾：**~150-400 tokens**（多数情况下跳过 ARCHITECTURE 更新）

## 自定义

技能工作流入口为 [`SKILL.md`](SKILL.md)，规则、模板、触发口令都可以按团队习惯改。

如需英文版 skill body，参考 [`SKILL.en.md`](SKILL.en.md)。把 `SKILL.md` 的正文替换为英文内容，或者直接改名使用即可。

## 许可证

[MIT](LICENSE)——随便用，署名鼓励但不强制。
