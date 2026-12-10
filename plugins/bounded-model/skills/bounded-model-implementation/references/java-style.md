# Java 编码与持久化

## 业务类型与注释

- 项目内业务类型的引用使用完整类型名转成 camelCase。例如 `ReservationConfirmCommand reservationConfirmCommand` 与 `OAuth2TokenView oAuth2TokenView`。方法形参、局部变量、循环变量、lambda 形参和从容器取出的业务对象同样适用。JDK 容器与通用类型按用途命名。
- 聚合根、内部实体和值对象的字段使用中文多行 Javadoc。开头、正文、结束符各占一行，字段注解放在注释下方。领域类型用 Javadoc 表达业务语义。
- 业务接口及持久化接口中自行声明的每个方法均应有中文 Javadoc，包括 `default` 和公开查询方法。完整句说明行为、前提及适用副作用。空一行后逐个写 `@param`，非 `void` 写 `@return`，约定的异常写 `@throws` 和触发条件。接口级注释说明契约和事务责任，框架继承方法使用原文档。
- 优先复用当前 JDK 和项目已有工具。新增或调整的 import 遵循 JDK、第三方、Lombok、共享内核、业务上下文顺序。沿用目标工程声明的 JDK 与 `jakarta` / `javax` 版本。

## JPA 查询与适配

- 显式 JPQL 和 SQL 放在 `infrastructure.persistence.jpa` 的持久化接口，用 Spring Data `@Query` 声明。当前 JDK 支持时使用文本块。原生 SQL 标记 `nativeQuery = true`，JPQL 使用实体属性。
- Repository Adapter 实现领域仓储，转换领域 Criteria、技术分页及结果并委托持久化接口。只读应用端口可以自己拥有查询条件和结果契约。Adapter 不内嵌或拼接 SQL，声明式查询优先，确需动态实现时收敛在持久化层。
- 使用命名参数与 `@Param` 绑定，动态排序用允许的字段映射。原生查询明确应用逻辑删除、状态、所有权和租户条件。返回 `Page` 的复杂原生查询按需定义 `countQuery`，计数范围与数据查询一致。
- 新领域模型保持框架无关。基础设施映射持久化实体与聚合，保存并重建标识、状态和版本。新增仓储按聚合根定义，复用已存在的持久化机制和共享内核。
