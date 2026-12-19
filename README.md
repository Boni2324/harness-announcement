# Harness Announcement

**先读 [ANNOUNCEMENT.md](ANNOUNCEMENT.md)（v2.0 · 2026-12-19）。它是唯一规范正文；本页只帮助找到入口，不替代正文。**

这是一个公开的跨 harness 档案操作规范。它说明 Skill、插件恢复资料和稳定记忆放在哪里、谁能写入、怎样同步，以及怎样如实报告结果。公开仓库**只放规则与同步工具**，不放任何人的 Skill、插件、记忆、实际本机路径（无论是否敏感）或凭据。

- **人读**：打开 [规范正文](ANNOUNCEMENT.md)。第一次来可先看开头“先看这五句话”和导读表，再按要做的任务查对应章节。
- **Agent、工具和其他平台读取**：以 `main` 分支 `ANNOUNCEMENT.md` 的[原始文件](https://raw.githubusercontent.com/Boni2324/harness-announcement/main/ANNOUNCEMENT.md)为准，不把网页排版当原文。本机镜像的约定位置是 `~/.agents/ANNOUNCEMENT.md`，不要手改；什么情况可正常同步、什么情况要停写，只看正文第 6 节，不要自行覆盖疑似不一致的镜像。
- **动手前记住**：受管档案默认只读；正式版本只来自各自的受管档案仓库，运行目录只是投影；不同 harness 的记忆不互通；凭据和原始聊天记录不入库；现状不明确时保留现场，不覆盖、不猜、不把失败报成成功。

## 工具警告

`tools/harness_sync.py` 中的 `snapshot`、`install-skills`、`sync-local`、`sync`，以及调用它们的自动任务（例如 `tools/auto_sync.ps1`），**不符合规范，不得用于备份、安装或同步**。当前只有 `status` 可作为只读查询；其他写操作也不在授权范围内。

禁令不会因运行成功或作者自行测试而解除；只有用户核验修复证据后明确宣布解除，指定命令才能恢复使用。修复要实现什么、怎样算验证通过，见正文第 6 节。要求更新镜像本身不等于解禁。
