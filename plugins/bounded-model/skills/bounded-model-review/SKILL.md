---
name: bounded-model-review
description: >-
  审查 Java DDD 设计、PR 或工作区改动，定位聚合、读写边界、依赖方向、事务与幂等问题，
  用 JDK AST 与 Maven POM 检查依赖方向，按需追踪跨文件调用并生成离线交互图。
---

# Bounded Model 审查

1. 确认审查范围，沿受影响的 HTTP、Kafka、gRPC 或调度入口追踪应用用例、领域行为、读写端口和存储。涉及 RPC 时核对 API、Server、Client 的依赖方向，检查应用和领域契约是否泄漏协议类型。只读审查保留工作区原样。
2. 只审设计时略过扫描。审查代码时先读[规则、配置和退出码](references/checks.md)。需要 Python 3.9+ 和能解析项目语法的 JDK 17+。若 PATH 中没有 `bounded-model`，从当前 Skill 目录直接运行[检查器](scripts/bounded-model)。替换服务根目录，按范围选用 `--changed`、`--staged` 或 `--full`。

   ```bash
   scripts/bounded-model check --root /path/to/service --changed
   scripts/bounded-model check --root /path/to/service --full --deep --maven-classpath --graph review.html
   ```

3. 追踪调用时启用 `--deep`，按项目选用 Maven 离线依赖或显式 `--classpath`。需要交互图时加 `--graph [file.html]`，只读审查将报告写到工作区外。单独检查文件仍可用 `python3 -B scripts/check_java_ddd.py /path/to/Changed.java /path/to/pom.xml`。
4. 核对扫描文件数、基线命中和 `partial`。工具缺失、解析失败或覆盖不全时说明缺口，继续人工检查。默认 ERROR 阻断，WARNING 和 REVIEW 结合 diff、包归属、注入和实际调用核实。核对传递依赖、生成边界、框架代理与存量映射。静态结果不能证明事务、幂等和领域规则正确。

## 逐项自检

| 检查面 | 核对项 |
| --- | --- |
| 设计顺序 | 先确认行为、聚合和事务，再设计技术边界。新增接口有调用方、实现方及理由。识别 Interface First 和多余的 Interface / Impl、工厂及包装。 |
| 领域 | 聚合根有可测试的业务方法并控制内部实体。领域规则留在聚合或有独立职责的领域服务。状态与不变式可验证，业务失败使用项目领域错误与 i18n。 |
| 应用与查询 | 用例控制事务和流程，应用服务、Listener、Controller 和 Adapter 无领域规则泄漏。仓储按聚合建模，只读查询无需多余的聚合加载。 |
| 入站契约 | 单一 Command / Query，入口校验实际生效，`@Schema` 与中文校验消息顺序正确，下游避免重复字段校验。REST 路径唯一且只暴露确认过的用例。 |
| 依赖与持久化 | 核对五层及 RPC API / Server / Client 依赖。领域无外层和技术依赖，应用无外层实现和 RPC 协议依赖。核对查询参数绑定、数据范围、分页计数、版本和锁。 |
| 可靠性 | 区分领域事件与集成事件，检查 Kafka 入站映射、提交和重投幂等。验证跨系统发布、回滚、重试和异常结果。 |
| 代码约定 | 检查 `record`、业务类型变量命名、领域字段与业务接口方法的中文 Javadoc。 |

逐项记录涉及的检查。按严重度报告触发条件、影响、具体位置及最小修正。区分本次引入的偏差、存量项和未验证项。实施任务中发现本次引入的偏差时修复并重新验证。
