---
name: bounded-model-scaffold
description: >-
  新建、初始化、一键生成或补齐 Java 21 DDD Maven 工程，使用 Semanta Layerforge 同款四层和独立 RPC 模板。
  用于“拉起 DDD 项目”“just ddd build”“生成服务骨架”。已有服务的启动与部署另查该服务运行入口。
---

# Java DDD 脚手架

确认项目名和目标父目录。保留用户指定的名称，要求以小写字母开头，后续仅用小写字母和数字，避开 Java 保留字。目标是 `父目录/项目名`。只问流程时说明命令即可。

用[随附入口](../bounded-model-review/scripts/bounded-model)执行，已加入 PATH 时可以直接调用 `bounded-model`。将示例中的 `catalog` 替换成实际项目名。

```bash
bounded-model init catalog --dry-run
bounded-model init catalog --verify --graph
```

- 在目标父目录执行，或把父目录作为项目名后的第二个参数。兼容 `bounded-model ddd build catalog`。默认坐标 `com.semanta.cloud:catalog:1.0.0`，可传 `--group-id` 和 `--project-version`。
- 使用随附模板，Python 3.9+ 即可生成。构建需 Maven 和 JDK 21，依赖已缓存可加 `--offline`。仅对可信工程执行构建。已有同名目录时先看计划，确认属于待补齐的工程。保留已有文件，只补缺失项。
- 核对根 POM、四层、RPC 父模块与 API、Client、Server，合计 9 个 POM。装配入口对 Infrastructure 和 RPC Server 使用 runtime 依赖。平台下继承项目策略，独立项目附带最小策略。
- 输出生成路径、增量、架构诊断、构建结果和报告路径。构建失败时保留生成结果，指出失败阶段。HTML 默认位于项目的 `target/architecture.html`。
- 这是空骨架。没有启动类、业务接口和用例测试。需要首个用例时转入分析和设计，按已确认的范围实施。
