# 跨 Harness 档案与记忆公告

版本：**v1.1**　生效日期：**2026-12-19**　维护者：**Boni2324**

规范地址：<https://github.com/Boni2324/harness-announcement/blob/main/ANNOUNCEMENT.md>

本文件是所有 harness 共读的**治理公告**，不是聊天记录，也不是共同记忆。它只规定文件放在哪里、什么可以共享、什么必须隔离、怎样备份和恢复。所有在本机或同一 GitHub 账户下工作的 agent 都应先读本公告，再处理 harness 文件。

## 1. 总设定

按用途分仓；只有**可移植的 Skill** 跨 harness 共用，**插件按 harness 记录或备份**，**记忆按 harness 独立分仓**。凭据、会话数据库、原始日志、缓存和本机二进制永不进入存档。

当前本机接入 **Codex**、**DSH**。另有一个已经存在的 Codex 技能库 `BoniSkillsCool`，其中还保留 Claude 专用条目；尊重并保留它的原结构，不迁移、不覆盖。以后新增 harness 不修改共享记忆（因为不存在共享记忆），只在对应类别下增加自己的命名空间或独立记忆仓库。

## 2. 仓库地图

| 仓库 | 可见性 | 管什么 |
|---|---|---|
| [`harness-announcement`](https://github.com/Boni2324/harness-announcement) | Public | 本公告、规范、同步工具；不含个人数据 |
| [`harness-skills`](https://github.com/Boni2324/harness-skills) | Private | `shared/` 共用 Skill；`codex/`、`dsh/` 各自独立的 Skill |
| [`BoniSkillsCool`](https://github.com/Boni2324/BoniSkillsCool)（已有） | Private | 独立的 Codex 专用技能库及 Claude 专用条目；保留原安装器、历史和结构 |
| [`harness-plugins`](https://github.com/Boni2324/harness-plugins) | Private | `codex/` 插件内容备份与清单；`dsh/` 插件清单 |
| [`harness-memory-codex`](https://github.com/Boni2324/harness-memory-codex) | Private | 只属于 Codex 的关键记忆 |
| [`harness-memory-dsh`](https://github.com/Boni2324/harness-memory-dsh) | Private | 只属于 DSH 的关键记忆 |

私有仓库用于个人配置与记忆，不对外发布。公告独立公开，是为了任何新设备上的 harness 都能先读到规则；公告里禁止写入本机路径、用户名以外的身份信息、密钥或任何记忆正文。

## 3. Skill：一份可共用，各自专有各自放

- 共用：`harness-skills/shared/<skill-name>/`。入口必须是 `SKILL.md`，目录名为小写 kebab-case，frontmatter 同时有 `name` 与 `description`。不依赖某一 harness 私有 API，输入/输出可移植。
- Codex 独立：`harness-skills/codex/skills/<skill-name>/`。只适用于 Codex 的调用方式、工具或插件适配。
- DSH 独立：`harness-skills/dsh/skills/<skill-name>/`。只适用于 DSH 的协议、插件或槽位。
- 一个 Skill 只有一个规范副本。优先放 `shared/`；用了特定 harness 的能力才降为该 harness 专有。不要把同一 Skill 复制三份后各自改动。
- 安装投影：共用 Skill 从规范仓库安装到 `~/.agents/skills`（跨 harness 中立目录）、`~/.codex/skills`（Codex 可发现目录）与 `~/.dsh/skills`（DSH 用户级目录）。这些是运行副本，不作为新的规范源。
- Codex 自带 `.system` 六项（`create-statusline`、`imagegen`、`openai-docs`、`review-agent`、`skill-creator`、`skill-installer`）由 Codex 管理，只在清单记录为内建，不复制进仓库。
- 已有的 [`BoniSkillsCool`](https://github.com/Boni2324/BoniSkillsCool) 是独立维护的 Codex 专用技能库：`skills/` 下 16 个条目（15 个通用方法 Skill + `vb`），另有 `claude/vibe-learning/` 专用入口。它保留自己的安装脚本、版本历史和许可证；本系统把它登记为外部专有库，不在 `harness-skills` 复制出第二份，也不代替它执行安装。新 `harness-skills/codex/` 只用于未来明确归此管理的新 Codex 专有 Skill，目前为空。

**v1.1 实存内容：** 新 `harness-skills` 中共用 2 个——`prompt-master`、`qwen-image-2-1-prompter`；归本仓管理的 Codex 专有 0 个；DSH 专有 0 个。另有已存在的 `BoniSkillsCool` 16 个 Codex 条目与 1 个 Claude 专用入口，原仓独立管理。

## 4. 插件：Codex 做内容备份，DSH 做可重建清单

### Codex

- 位置：`harness-plugins/codex/`。
- `plugins/cache/openai-primary-runtime/` 保存已安装的五个插件内容及版本：`documents`、`pdf`、`presentations`、`spreadsheets`、`template-creator`，均为 `26.1130.10127`，当前全部启用。
- `marketplace.json` 保存官方 marketplace 的本地声明；`config.toml.template` 只从非秘密字段重建启用配置。`plugins.json` 记录版本、上游、文件数、字节数与树哈希。
- 排除 `__pycache__`、`.pyc`、运行时依赖缓存、认证文件、日志、SQLite 和 OAuth 令牌。Codex 的运行时目录约 1.1 GB，属于可重装应用依赖，不进 Git。
- 恢复流程见该仓 `README.md`。恢复时先放到隔离目录并验证哈希，再替换正在使用的配置；不得抹掉已有的其他插件或用户设置。

### DSH

- 位置：`harness-plugins/dsh/plugins.json`，模式是**清单记录，不是二进制备份**。
- 从 `~/.dsh/profiles/desktop/package.json` 的顶层依赖与已安装包元数据生成；记录请求版本、实装版本、来源类型和上游。`declared dependency` 不等于宣称运行期已启用。
- v1.0：`billion-context 0.1.219`、`dsh-better-sidebar 0.33.0`、`dsh-context 0.94.0`、`dsh-ops 0.5.7`、`dsh-pet 0.4.14`、`dsh-purge-community 1.8.15`（当前是本机 link 来源，需要其源码 checkout 才能重建）。
- 不归档 `node_modules`、原生库、应用、账户文件、缓存或会话。跨设备按清单用 DSH 插件市场/包管理器重装，并把本机 link 依赖单独重新链接；该恢复是人工按记录执行，不是已实现的自动安装。

## 5. 记忆：每个 harness 独立，不制造“共同记忆”

- `harness-memory-codex` 只保存 Codex 的稳定事实、决定、偏好和必要来源；`harness-memory-dsh` 只保存 DSH 的。两者不互相写入、不交叉引用为同一份记忆、不建共享合并文件。
- `MEMORY.md` 是该 harness 的入口索引；话题多时在同仓拆为 `topics/<topic>.md`，一个话题一个文件。每条写入要带日期与来源；只记明确、长期有用的信息，不把整段聊天、临时推理、幻觉或自动摘要当记忆。
- 不自动生成回忆。当前两个原生存档均为空：Codex `memories_1.sqlite` 的 `stage1_outputs`、`jobs` 均为 0 行；DSH 没有用户确认保留的 curated memory。两个记忆仓 v1.0 只有空白入口模板和规则，没有任何虚构记忆条目。
- 原始会话日志、SQLite、WAL/SHM、附件、缓存一律不提交。以后若要导出原生记忆，必须人工审阅、脱敏、只抽取稳定条目。

## 6. 所有 harness 必须遵守

1. **先读公告**：本机镜像 `~/.agents/ANNOUNCEMENT.md`；新设备从规范地址读。Codex 全局 `~/.codex/AGENTS.md` 与 DSH 工作区 `AGENTS.md` 只放指向公告的短钩子，不复制规则正文。
2. **只读为本分**：普通任务不得擅自改公告、改别家 Skill、改别家记忆或推送。只有用户明确要求管理档案时才写入相应仓库。
3. **共享有边界**：可共享的是公告规范与 `harness-skills/shared/` 的可移植 Skill；插件不跨家乱装，记忆绝不跨家写。
4. **不泄密**：令牌、Cookie、`.credentials.yaml`、`oauth_token.txt`、`auth.json`、私钥、`.env`、原始聊天库永远不提交。同步脚本只复制白名单字段和明确的内容快照。
5. **最小改动**：恢复/安装前备份目标；不删除未知文件；文件冲突报给用户，不强行覆盖。新 skill 先验 frontmatter、脚本依赖和行为再安装。
6. **变更留痕**：公告改动必须由用户明确要求，更新版本与文末变更记录；普通快照由同步工具生成说明性提交。

## 7. 同步与跨设备使用

规范工具在 `harness-announcement/tools/harness_sync.py`（Python 3.11+、Git、仅标准库）：

```text
python tools/harness_sync.py snapshot        # 刷新 Skill 与插件快照/清单
python tools/harness_sync.py install-skills  # 将仓库共用 Skill 投影到三家发现目录
python tools/harness_sync.py sync-local      # 更新 ~/.agents/ANNOUNCEMENT.md 镜像
python tools/harness_sync.py status          # 查看本地仓库状态
python tools/harness_sync.py sync            # 快照→提交→推送（需要本机令牌）
```

认证令牌只放本机私有位置（`~/.config/harness-github/token` 或环境变量），不能放进任何仓库。自动备份只提交变化；跨设备先认证并克隆私有仓，再运行安装/恢复。GitHub 私有仓本身提供版本历史与异地副本，同步失败时不能宣称已备份。

Windows 上可用隐藏的计划任务入口 `tools/auto_sync.ps1`：本机任务名 `HarnessGitHubAutoSync`，登录时及每日 12:00 执行一次；日志仅在本机 `~/.config/harness-github/sync.log`，不入库。任务运行失败不会阻止手动同步。

推送先直接走 Git HTTPS；若 `github.com:443` 临时不可达，自动回退到 GitHub Git Data API（只上传变化文件、校验远端树与本地提交一致、`force=false`，不改写历史）。令牌只在内存或受限的本机令牌文件中，不写入远端 URL、仓库文件或日志。

## 8. 变更记录

- **v1.0 — 2026-12-19**：首次建立五仓结构；盘点 Codex 5 个插件、DSH 6 个插件依赖、2 个可共享 Skill；确立独立记忆、禁止凭据/原始会话入库、公告只读与最小改动规则。
- **v1.1 — 2026-12-19**：登记已有 `BoniSkillsCool` 为保留原结构的 Codex 专用技能库，避免双份权威副本；补充自动同步与远端校验说明。
