# Java DDD 工程结构

## 模块与包

Java DDD 工程划分为领域、应用、基础设施、接口和 RPC 五层。单模块项目可用包隔离，需要编译期约束或独立交付时使用 Maven 模块。按业务子域组织层内代码，涉及 RPC 的服务设置独立的 RPC 层。

| 层 | 多模块命名 | 常用包 |
| --- | --- | --- |
| 领域 | `<service>-domain` | `entity`、`valueobject`、`specification/<context>`、`repository`、`service`、`event` |
| 应用 | `<service>-application` | `command`、`query`、`service`、`assembler`、`view` |
| 基础设施 | `<service>-infrastructure` | `persistence`、`repository`、`acl`、`messaging` |
| 接口 | `<service>-interfaces` | `controller`、`messaging/listener`、`messaging/translator`、`scheduler` |
| RPC | `<service>-rpc` | `rpc.api`、`rpc.server`、`rpc.client` |

避免 `common`、`manager`、`domain.model` 等兜底包。第三方契约的防腐与转换实现放在 `infrastructure.acl`。聚合、实体、仓储、事件和 Command / Query 复用已有的 `AggregateRoot`、`Entity`、`DomainRepository`、`DomainEvent` 等共享契约。

## 依赖与装配

- `application → domain`。应用用例可以直接使用领域类型和端口。面向页面列表、统计的查询端口由 Application 定义。
- `infrastructure → domain/application`。适配器依赖它实现的端口及其契约。仅在实现应用端口时依赖 Application。领域模型保持框架无关。
- `interfaces → application`。Controller、Listener 和调度入口通过应用用例执行操作。启动配置在实际装配点绑定应用端口与适配器，实现依赖集中在装配处。

## RPC 层

采用多模块时，`<service>-rpc` 下按需启用以下子模块。

| 子模块 | 职责 | 直接依赖 |
| --- | --- | --- |
| `<service>-rpc-api` | 拥有 `.proto`、生成的协议类型和服务契约 | 协议及生成代码所需依赖 |
| `<service>-rpc-server` | 校验入站消息，映射到应用 Command / Query，转换结果及 RPC 状态 | 本服务的 RPC API、Application |
| `<service>-rpc-client` | 管理远程调用、请求元数据和传输配置，提供协议级客户端 | 被调用服务的 RPC API |

- 入站链路为 `RPC Server → Application → Domain`。业务事务和用例编排位于应用层。
- 出站链路为 `Application / Domain 端口 → Infrastructure 适配器 → RPC Client → 远端服务`。基础设施适配器负责业务契约与 protobuf 的转换，RPC Client 保持协议级职责。
- Domain 和 Application 的业务契约不暴露 protobuf 或 RPC 状态。启动模块按需装配 Server、Client 和端口适配器。Application 和 Domain 的 Maven 模块禁止依赖 RPC 模块。

## 预留单示例

| 用例 | 调用关系 |
| --- | --- |
| 确认预留 | `ReservationController.confirm` → `ConfirmReservationCommand` → `ReservationApplicationService.confirm` → `ReservationRepository` 加载 → `Reservation.confirm` 执行状态迁移 → 仓储保存 |
| 查询预留列表 | `ReservationController.list` → `ReservationQueryService` → `ReservationReadPort` → 查询适配器 → `ReservationView` |
| RPC 确认预留 | `ReservationGrpcService.confirm` → `ConfirmReservationCommand` → `ReservationApplicationService.confirm` |
| 消费确认消息 | `ConfirmReservationListener` → Translator → `ConfirmReservationCommand` → 应用用例协调幂等并调用聚合 |

例如，`Reservation.confirm` 只允许从 `PENDING` 进入 `CONFIRMED`。状态规则留在聚合。应用用例在事务中完成加载、调用和保存。HTTP 与 Kafka 的协议映射各自在入口完成，可以共用应用用例。

## 维护已有代码

小范围修复保留当前包名、模块边界和对外契约。已有框架映射、接口和 DTO 的迁移应纳入明确的任务范围。拆分领域与持久化模型时，验证聚合重建、版本或锁、事件交付以及已有数据的兼容性。
