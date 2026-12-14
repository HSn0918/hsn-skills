# @name@

服务采用 `domain`、`application`、`infrastructure`、`interfaces` 四层及独立的 `rpc` 模块。空目录中的 `.gitkeep` 用于让 Git 保留目录结构。

## 构建

这是一个空的 Java 21 多模块工程。包根为 `@groupId@.@name@`。还没有应用启动类、业务代码或测试。

在包含根 `pom.xml` 的项目目录下使用 JDK 21 运行 Maven 构建。

```bash
mvn verify
```

已安装 Bounded Model 时，在根目录执行 `bounded-model overview --graph target/architecture.html` 查看模块依赖。

## Maven 模块依赖

根 POM 聚合 DDD 四层和 RPC 父模块。RPC 父模块聚合 API、Client 和 Server 三个子模块。

| 模块 | 项目内直接依赖 |
| --- | --- |
| `@name@-domain` | 无 |
| `@name@-application` | `@name@-domain` |
| `@name@-infrastructure` | `@name@-domain` |
| `@name@-interfaces` | `@name@-application`、`@name@-infrastructure`（runtime）、`@name@-rpc-server`（runtime） |
| `@name@-rpc-api` | 无 |
| `@name@-rpc-client` | `@name@-rpc-api` |
| `@name@-rpc-server` | `@name@-rpc-api`、`@name@-application` |

## `@name@-domain/`

- `src/main/java/@packagePath@/domain/criteria/` 定义领域查询条件。
- `src/main/java/@packagePath@/domain/entity/` 存放聚合根与领域实体。
- `src/main/java/@packagePath@/domain/enums/` 存放领域枚举。
- `src/main/java/@packagePath@/domain/event/` 定义领域事件。
- `src/main/java/@packagePath@/domain/exception/` 定义领域异常与错误码。
- `src/main/java/@packagePath@/domain/gateway/` 定义外部业务能力的领域端口。
- `src/main/java/@packagePath@/domain/repository/` 定义聚合仓储接口。
- `src/main/java/@packagePath@/domain/service/` 存放需要领域服务协调的业务规则。
- `src/main/java/@packagePath@/domain/valueobject/` 存放领域值对象。
- `src/main/resources/` 存放领域层资源，例如错误消息资源。
- `src/test/java/@packagePath@/domain/` 测试聚合行为、领域服务与业务不变式。

## `@name@-application/`

- `src/main/java/@packagePath@/application/assembler/` 转换领域对象与应用层数据。
- `src/main/java/@packagePath@/application/command/` 定义写用例的入参。
- `src/main/java/@packagePath@/application/query/` 定义读用例的入参。
- `src/main/java/@packagePath@/application/service/` 编排用例并管理事务边界。
- `src/main/java/@packagePath@/application/view/` 定义用例返回的视图对象。
- `src/test/java/@packagePath@/application/` 测试用例编排与应用服务。

## `@name@-infrastructure/`

- `src/main/java/@packagePath@/infrastructure/acl/` 适配外部系统并转换外部模型。
- `src/main/java/@packagePath@/infrastructure/config/` 存放基础设施组件配置。
- `src/main/java/@packagePath@/infrastructure/messaging/kafka/` 存放 Kafka 消息传输适配。
- `src/main/java/@packagePath@/infrastructure/persistence/jpa/` 存放 JPA 持久化接口及查询。
- `src/main/java/@packagePath@/infrastructure/repository/` 实现领域仓储接口。
- `src/main/resources/` 存放基础设施资源，例如数据库迁移脚本。

## `@name@-interfaces/`

- `src/main/java/@packagePath@/interfaces/config/` 存放接口层组件配置。
- `src/main/java/@packagePath@/interfaces/controller/app/` 存放面向应用端的 HTTP Controller。
- `src/main/java/@packagePath@/interfaces/event/listener/` 接收事件并调用应用用例。
- `src/main/java/@packagePath@/interfaces/scheduler/` 提供定时任务入口。
- `src/main/resources/` 存放服务入口的运行配置和资源。

## `@name@-rpc/@name@-rpc-api/`

- `src/main/proto/` 定义 Protobuf 消息和 gRPC 服务契约。

## `@name@-rpc/@name@-rpc-client/`

- `src/main/java/@packagePath@/rpc/client/` 封装对外部 gRPC 服务的调用。
- `src/main/resources/META-INF/spring/` 注册 RPC 客户端的 Spring Boot 自动配置。

## `@name@-rpc/@name@-rpc-server/`

- `src/main/java/@packagePath@/rpc/server/` 接收 gRPC 请求并委派给应用层。
