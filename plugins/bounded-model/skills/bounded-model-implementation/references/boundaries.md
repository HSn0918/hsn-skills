# 读写与集成边界

## Command、Query 与 HTTP

- 有业务入参的用例只接收一个具体的 Command 或 Query，包括主键、筛选、排序和分页。Controller 与 Application 使用同一业务对象。无业务入参时允许无参。分页复用已有 `PageParam`、`PageResult` 和 Query 契约。
- Spring HTTP 写操作通常使用 `@Validated @RequestBody`，查询使用 `@Validated @ParameterObject @ModelAttribute`。Controller 负责协议绑定、入口验证、权限、应用调用和响应包装。沿用项目的 OpenAPI、权限及统一响应。上传、下载和流式传输所需的协议参数留在入口，业务字段保持在同一个对象内。
- REST 路径使用非空、唯一且有业务语义的映射。查询使用 `GET`，创建使用 `POST`，幂等更新可用 `PUT`，动作命令采用语义化路径。真实资源定位可按已确认的协议使用路径变量。只暴露已确认用例，禁止从仓储能力推导公开 CRUD。迁移时核对调用方、网关、OpenAPI 和契约测试，旧入口按明确的版本或弃用计划兼容。

## 校验与业务错误

- 面向 HTTP 绑定或 OpenAPI 暴露的 Command / Query 字段在 Bean Validation 之前声明中文 `@Schema`。必填字段标记 `requiredMode = Schema.RequiredMode.REQUIRED`，可选字段写清语义。所需 Bean Validation 使用具体边界和明确的中文 `message`，嵌套对象按需级联。对外 View 使用中文 `@Schema` 描述含义。
- 在真实入口触发校验。Kafka、RPC 和调度入口应保证同等的必需校验。已验证的非空、格式、范围、分页上限直接使用。可空字段按契约透传，统一归一化只用于有明确业务语义的场景。创建覆盖需要外部输入的数据库必填字段，领域生成字段由模型负责，部分更新保留“未提供即保留”语义。
- 权限、数据范围、唯一性、状态迁移和跨字段不变式留在其责任层。可预期的领域失败使用项目已有的 `DomainException` 和领域错误码枚举，对新错误码同步 i18n。禁止以通用 `IllegalStateException`、`IllegalArgumentException` 或随意字符串码代替业务错误。
- 在应用事务内加载聚合、调用行为和保存。复用现有版本号、锁或数据库约束处理并发，涉及多聚合的原子操作时核对锁顺序、完整回滚及重试。

## 只读查询

列表、报表、统计和搜索可直接读取所需数据。典型链路为 `入站适配器 → 应用 QueryService → 应用查询端口 → 基础设施 Mapper/Projection → 应用 View`。查询不写领域状态、无需虚假聚合，也无需默认装载完整聚合。需要判断业务规则时复用领域能力。核对授权范围、逻辑删除、稳定排序、分页计数和空结果。CQRS 可以使用同一数据库。

## Kafka、RPC 与事件

- Kafka Listener 接收消息，Translator 负责协议版本、字段与单位映射，随后传完整 Command 给应用。应由应用协调去重、事务、领域行为和持久化，并明确失败是否重试及提交后重复投递的结果。
- gRPC 的协议、服务端和客户端职责见[RPC 层](architecture.md#rpc-层)。验证协议转换、入口校验、超时和错误映射，重试规则以操作的幂等性为依据。
- Domain Event 表达领域事实，由业务行为成功后按项目机制登记。Integration Event 是外部契约，应用或适配器负责转换。外部消息载荷不进入领域事件。事件不携带密码或长期密钥等敏感明文。数据库与消息系统要求可靠投递时，优先在业务事务内写 Outbox，由发布器重试并由消费侧按稳定事件标识去重。
