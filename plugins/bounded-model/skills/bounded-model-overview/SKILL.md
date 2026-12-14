---
name: bounded-model-overview
description: >-
  只读梳理一个 Java DDD 服务的架构总览、模块依赖、业务入口、风险分布与调用图。
  用于“带我看懂这个项目”“看全貌”“生成项目架构图”。询问开发步骤或如何选 Skill 时使用 bounded-model-workflow。
---

# 项目总览

1. 确认单个服务根目录、Git 状态和项目规则。多个独立仓库按服务分开看。目录名和 POM 是结构证据，入口还要从源码核实。
2. 在服务根目录使用[随附入口](../bounded-model-review/scripts/bounded-model)。默认运行 `bounded-model overview`，不改项目。明确要图时再写入指定位置。

```bash
bounded-model overview
bounded-model overview --details --format json
bounded-model overview --deep --maven-classpath --graph target/architecture.html
```

3. 按模块说明职责、直接依赖和违规方向。区分编译依赖与 runtime 装配。全量统计包含基线，不能直接认定为本次新增。用 `check --changed` 或 `check --staged` 审查改动。
4. 有业务代码时，选一条代表性路径，从 HTTP、RPC 或消息入口追到用例、领域规则和持久化或外部系统，标明文件位置、数据所有权、事务边界。空骨架只展示模块。解析不完整时列出缺失项，不能凭空图断言无调用。
5. 先给一句项目职责，再给依赖图或简表、真实链路、优先关注点及证据。复杂问题转到现状分析。未经授权不修复、不写基线、不执行服务。
