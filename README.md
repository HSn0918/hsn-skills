# hsn-skills

Bounded Model 是一组用于 Java DDD 开发的 Codex 技能。

| Skill | 适用场景 |
| --- | --- |
| [`$bounded-model:bounded-model-workflow`](plugins/bounded-model/skills/bounded-model-workflow/SKILL.md) | Bounded Model 开发流程，包含四阶段顺序、输出提纲及行为约束 |
| [`$bounded-model:bounded-model-design`](plugins/bounded-model/skills/bounded-model-design/SKILL.md) | 建模、划定聚合和事务边界、交付设计 |
| [`$bounded-model:bounded-model-implementation`](plugins/bounded-model/skills/bounded-model-implementation/SKILL.md) | 实现已确认的设计，接通应用、领域和适配器 |
| [`$bounded-model:bounded-model-review`](plugins/bounded-model/skills/bounded-model-review/SKILL.md) | 审查设计或代码，运行 Python 静态检查 |

## 本地安装

在 Codex 中将四个技能作为一个 Bounded Model 插件安装。以下命令在本仓库根目录执行。

```bash
codex plugin marketplace add "$PWD"
codex plugin add bounded-model@hsn-skills
```

安装后，在需要的项目中通过表中的技能名调用。也可以在项目的 `AGENTS.md` 指定相应技能。

## 静态检查

从目标项目运行以下命令，将路径替换为本次需要检查的 Java 源文件。检查器使用 Python 3.9+ 标准库，可用于本地或 CI。

```bash
python3 /Users/a1/github/hsn-skills/plugins/bounded-model/skills/bounded-model-review/scripts/check_java_ddd.py path/to/Changed.java
```

| 规则 | 检查内容 |
| --- | --- |
| `DDD001` | Java `record` 声明 |
| `DDD002` | 领域源码引用列出的技术框架或同上下文的外层包 |
| `DDD003` | 应用源码引用 RPC 协议类型或同上下文的基础设施、接口、RPC 包 |

检查器按文件报告结果。项目采用非标准领域包时，用 `--domain-package com.example.core` 指定领域包前缀。聚合边界、业务规则归属和接口必要性由审查技能结合实际调用链判断。
