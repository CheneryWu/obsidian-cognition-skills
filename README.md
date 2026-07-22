# Obsidian Cognition Skills

一组面向 Codex 的 Obsidian Skills，把资料来源治理为可追溯、可调用、可持续更新的认知，并通过主动回忆检验这些认知是否真正掌握。

本仓库公开的是通用机制和虚构演示数据，不包含作者的真实笔记、附件、练习记录或本机配置。

## 包含的 Skills

### `obsidian-cognition-governance`

扫描新增来源，与当前、候选和历史认知对账；在用户批量确认后更新认知、归档来源、维护主要框架、Base 和 Graph，并运行项目审计。

状态：稳定。

### `obsidian-cognition-mastery`

围绕当前认知进行复述、应用和辨析练习，每答完一道题立即把评分、错题和复习进度写回唯一总控表。

状态：实验性。脚本已有自动化测试，但不同 Vault 契约仍需在演示环境验证后再用于真实数据。

## 设计原则

- Vault 的 `AGENTS.md` 是目录、Properties、正文、框架和权限规则的唯一事实源。
- Skill 负责编排流程，不把某个用户的路径、框架或字段硬编码进去。
- 来源不等于认知；外部材料和 AI 推测不能冒充用户已经认可的判断。
- 初次治理只有分析授权；新建、合并、替代、归档等写入动作需要用户确认。
- 认知认可状态与掌握状态分离，练习结果不改写认知正文。

## 安装

在 Codex 中让内置的 `$skill-installer` 从本仓库安装一个或两个子目录：

```text
从 https://github.com/CheneryWu/obsidian-cognition-skills 安装：
- skills/obsidian-cognition-governance
- skills/obsidian-cognition-mastery
```

安装完成后，在新的 Codex 对话中触发 Skill。例如：

```text
使用 $obsidian-cognition-governance 扫描这个 Vault 的新增来源，先给批量确认结果。
```

```text
使用 $obsidian-cognition-mastery 继续我的认知复习。
```

掌握度脚本需要 Python 3.11 或更高版本，只使用 Python 标准库。可以通过以下任一方式定位 Vault：

1. 在 Vault 目录或子目录中运行。
2. 使用 `--vault <路径>`。
3. 设置 `OBSIDIAN_COGNITION_VAULT` 环境变量。

## 演示 Vault

[`examples/demo-vault`](examples/demo-vault) 是完全虚构的最小 Vault，展示：

- cognition、source 和 overview 的 Properties 契约；
- 当前、候选和历史认知的目录关系；
- 认知地图、一级框架、Base 和默认 Graph；
- 掌握度总控表及主动回忆状态；
- 与契约配套的审计入口。

可先在演示 Vault 上运行：

```powershell
python tools/audit-vault.py --vault examples/demo-vault
python skills/obsidian-cognition-mastery/scripts/mastery_state.py --vault examples/demo-vault status
python -m unittest discover -s tests -v
```

审计器需要 PyYAML：

```powershell
python -m pip install -r requirements-dev.txt
```

## 迁移到自己的 Vault

不要直接复制作者的目录约定。先根据你的目标编写 Vault 根目录 `AGENTS.md`，明确内容身份、目录、Properties、写入授权、数据安全和审计规则，再按需参考演示 Vault 的模板与配置。

真实 Vault 建议先做完整备份，并用演示数据完成一次治理与练习闭环，再接入真实笔记。

## 隐私与安全

- 不要提交真实笔记、附件、错题、掌握度进度或 `.obsidian/workspace.json`。
- 不要在仓库中保存绝对路径、GitHub Token、Cookie、API Key 或私人邮箱。
- 使用环境变量或被 `.gitignore` 排除的 `settings.local.json` 保存本地覆盖配置。
- 对真实 Vault 执行写入前，遵守项目 `AGENTS.md` 的确认与快照规则。

## 许可证

[MIT License](LICENSE)
