# Bounded Model 工作流总览

在 Codex 里用 `$bounded-model:bounded-model-workflow` 打开总览，表中的阶段对应 `$bounded-model:bounded-model-阶段名`。Semanta 项目内可直接使用 `$bounded-model`。

新项目从脚手架开始。接手已有服务从项目总览开始。已有明确问题时，直接进入对应阶段。

| 目标 | 工作流 | 交付 |
| --- | --- | --- |
| 新建 Java DDD 工程 | scaffold → overview | 目录、POM、构建结果和依赖图 |
| 看懂一个服务 | overview → 按需 analysis | 分层、依赖、入口与待核实项 |
| 定位问题 | analysis | 一条实际调用链、首个偏离点、影响范围 |
| 只出方案 | analysis → design | 聚合、不变式、事务、接口和待确认决策 |
| 开发业务 | analysis → design → implementation → review | 复用已确认设计，验证成功、拒绝和回滚路径 |
| 改造存量 | analysis → refactoring → review | 兼容次序、回归证据和回退边界 |
| 审查变更 | review | 按严重度列出触发条件、位置、影响与修正建议 |

## 常用命令

```bash
# 新项目，在目标父目录下运行。只看计划时换成 --dry-run
bounded-model init catalog --verify --graph

# 已有项目，在单个服务根目录下运行
bounded-model overview
bounded-model overview --graph target/architecture.html

# 改动后验证，在 Git 仓库根目录下运行
bounded-model check --changed --details
bounded-model check --staged
```

`init` 生成 Java 21 多模块骨架。`--verify` 先检查架构，通过后执行 `mvn verify`。`--graph` 输出离线 HTML，生成时默认放在新项目的 `target/architecture.html`。
`overview` 默认只读，包含基线中的问题。要看方法调用，加 `--deep`，按需加 `--maven-classpath`。先确认深度分析是否完整，再判断调用缺失。

只读、仅设计或审查任务在对应阶段结束。明确业务边界和执行授权后再实现。没有业务代码的骨架只能验证结构和构建。
