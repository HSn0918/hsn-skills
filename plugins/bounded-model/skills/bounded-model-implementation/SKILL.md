---
name: bounded-model-implementation
description: >-
  实现、修复或重构已明确设计的 Java Spring Boot DDD 用例。
  落实充血聚合、应用编排、按需 CQRS、Repository Adapter 及 HTTP、gRPC、Kafka 适配。
---

# Bounded Model 实现

## 开工条件

先按[流程](../bounded-model-workflow/SKILL.md#确认范围)判断是否具备开工条件。复用已有分析和设计，小修复只说明变更差异。领域、事务或类型职责未明确时先做[设计](../bounded-model-design/SKILL.md)。

## 实现顺序

1. **Domain**。先实现由普通 class 表达的聚合、实体、值对象及其业务行为。在规则确有需要时才增加领域服务、事件及仓储端口。用独立领域测试验证正常转换、不变式及拒绝分支。
2. **Application**。实现已确认的 Command / Query、用例编排、事务和幂等。应用加载聚合，调用其业务行为并保存，通过项目机制协调事件。复杂业务计算由领域承担。
3. **Infrastructure、Interfaces 与 RPC**。实现端口及持久化，在最后接通 HTTP、消息、调度和 RPC。禁止 Interface First，禁止在完成领域设计前从 Controller、Listener、Service 接口或 Repository 占位开始。
4. **验证**。从真实入口验证变化，按下方清单完成自检。

## 代码职责

| 层 | 职责 |
| --- | --- |
| `domain` | 聚合、实体、值对象、领域规则、领域服务、领域事件以及必要仓储与领域端口 |
| `application` | Command、Query、读模型、授权与数据范围、用例编排、事务、幂等 |
| `infrastructure` | JPA、MyBatis、读模型查询、Repository Adapter、消息生产、缓存及外部系统适配 |
| `interfaces` | HTTP、Kafka、调度等入站协议的解码、边界校验、映射和应用调用 |
| `rpc` | 独立的 RPC 协议层，拥有协议契约、服务端入站适配及客户端远程调用 |

- 应用依赖领域，基础设施实现领域或应用拥有的端口。Interfaces 和 RPC Server 的入站适配器调用应用入口。RPC Client 由基础设施的出站适配器使用。启动装配可以依赖真实适配器。新建和迁移后的领域禁止依赖 Spring、JPA、MyBatis、Kafka、Redis、HTTP 或 gRPC。存量耦合按任务范围兼容。
- 聚合根以业务方法维护不变式。字段默认 private，禁止只有 getter / setter 的贫血写模型、公开通用 setter 和暴露可直接修改的内部集合。实体表达身份及生命周期，外部只能经根改变内部实体。跨聚合通过 ID 引用，禁止加载无界关联并顺手修改。
- 服务默认用具体类。只有存在明确的架构边界、依赖倒置、真实多实现、外部替换或业务多态需要时才创建接口。给出依赖方、实现方及用具体类会产生的问题，禁止机械生成 Interface / Impl、工厂及委托包装。领域服务需有独立的业务职责。仓储按聚合根定义，外部 Gateway 保持独立。
- 新写或重构的 Java 类型统一使用普通 class。领域模型、Command、Query、DTO、View 和持久化类型均禁止 `record`。值对象仍可用 `final` 字段和防御性复制保持不可变性。
- 新建服务或调整模块边界时，阅读[工程结构](references/architecture.md)。涉及 Command、Query、HTTP、事务、CQRS 或消息时，阅读[读写与集成边界](references/boundaries.md)。
- 领域模型取舍见[建模判断](../bounded-model-design/references/domain-modeling.md)，组合条件见[Specification](../bounded-model-design/references/specification.md)。涉及锁、异步或补偿时读[一致性](references/consistency.md)，涉及事件消费时读[消息](references/messaging.md)，涉及远程契约时读[RPC](references/rpc.md)。
- 修改 Java 业务代码时，按[Java 编码与持久化](references/java-style.md)执行命名、中文 Javadoc 和查询约定。沿用实际构建、共享内核和调用方向。

## 验证

- 对照 diff 自检领域规则归属、聚合状态入口、接口理由、只读链路、五层依赖和协议映射。按[审查](../bounded-model-review/SKILL.md)用 AST 和 POM 检查器验证受影响文件。本次引入的偏差在交付前修复。
- 用项目真实构建入口运行受影响的领域、应用、持久化与协议测试。覆盖正常和非法状态转换、用例编排、回滚及查询范围。涉及异步或并发更新时验证重投幂等、失败后重试及并发更新结果。
- 检查 diff、格式及项目静态检查。报告实际通过、失败和无法覆盖的验证项。
