# Obsidian Cognition Skills 协作规范

## 项目目标

本仓库公开一组用于 Obsidian 认知治理与主动回忆的 Codex Skills，以及可独立运行的脱敏演示 Vault。仓库只保存可复用机制，不保存任何用户的真实笔记、附件、练习进度或本机配置。

## 目录约定

- `skills/`：可独立安装的 Codex Skill；每个 Skill 目录只保留运行所需文件。
- `examples/demo-vault/`：虚构内容组成的最小演示 Vault，同时作为集成测试夹具。
- `tools/`：与 Skill 配套但不随单个 Skill 安装的仓库级工具。
- `tests/`：仓库级自动化测试。
- `.github/workflows/`：GitHub Actions 验证入口。

## 公开边界

- 禁止复制真实 Vault 的 cognition、source、掌握度、附件、截图、Canvas 和 `.obsidian/workspace.json`。
- 禁止提交用户名、家庭信息、真实绝对路径、邮箱、令牌、Cookie、API Key 或本机 Python 路径。
- 示例必须使用虚构人物、虚构来源和不涉及隐私的通用认知。
- 本地覆盖配置使用未跟踪的 `settings.local.json` 或环境变量；仓库只提供 `settings.example.json`。

## Skill 约定

- Skill 文件夹名与 YAML `name` 一致，只使用小写字母、数字和连字符。
- `SKILL.md` 的 frontmatter 只包含 `name` 和 `description`。
- Skill 不复制演示 Vault 契约；运行时以目标 Vault 的 `AGENTS.md` 为唯一事实源。
- 脚本必须支持显式 `--vault`，不得依赖固定盘符或用户名。
- `agents/openai.yaml` 必须与 `SKILL.md` 保持一致。

## 验证规则

- 两个 Skill 都必须通过 `quick_validate.py`。
- Python 测试必须使用临时目录或 `examples/demo-vault/` 的副本，不得读取真实 Vault。
- 发布前运行单元测试、演示 Vault 审计、敏感信息扫描和全新安装结构检查。
- 修改契约时先更新本文件和演示 Vault 的 `AGENTS.md`，再修改脚本与测试。

## 发布规则

- 默认分支为 `main`，首次公开版本为 `v0.1.0`。
- `obsidian-cognition-governance` 作为稳定 Skill；`obsidian-cognition-mastery` 在跨平台测试稳定前标记为实验性。
- 采用 MIT License。
