# Java AST 和 Maven 规则

从审查 Skill 目录调用 `scripts/bounded-model`，用 `--root` 指定服务根目录，默认使用当前目录。将脚本目录加入 PATH 后可直接运行 `bounded-model`。需要 Python 3.9+。检查 Java 时，PATH 下的 `javac` 与 `java` 应来自同一套 JDK 17+，且支持项目语法。

## 项目总览

`scripts/bounded-model overview --root /path/to/service` 对单个服务全量检查，显示生产 Java、POM、分层模块、模块间直接依赖、候选入口和各规则诊断数。包含已入基线的问题，不写基线。指定 `--graph target/architecture.html` 可出图，路径相对运行命令的目录。只有 `--deep` 才解析调用，`--format json` 提供 `overview` 汇总和原始结果。退出码沿用检查命令。无输入或检测到独立子仓库时返回 2，请选择具体服务。用 `check` 执行局部检查。

## 选择范围

```bash
service=/path/to/service
scripts/bounded-model check --root "$service" --changed --details
scripts/bounded-model check --root "$service" --staged --format json
scripts/bounded-model check --root "$service" --full --deep --maven-classpath --graph review.html
```

- `--full` 枚举生产 Java 文件和 `pom.xml`，跳过常见测试、生成和构建目录。默认全量。Git 根目录配置 `checks.mode: incremental` 后，未指定范围的快速检查默认使用 `--changed`。未指定范围时，`--deep` 或 `--graph` 都会选择全量。
- `--changed` 检查当前工作区相对 HEAD 的改动和未忽略的未跟踪文件。`--staged` 读取 Git 索引中的暂存版本，含已暂存的配置和基线。显式指定的项目外配置、上级策略和外部依赖仍读取本地文件。两者要求服务根目录为 Git 工作树根目录，均跳过已删除文件。
- `check` 后可指定相对服务根目录的文件，不能同时指定范围。兼容命令 `python3 -B scripts/check_java_ddd.py /path/to/Changed.java /path/to/pom.xml` 只分析所列文件，逐条输出，不过滤基线。

## 深度检查与离线图

默认快速模式用 JDK Compiler Tree API 的 `parse()` 检查语法树。`--deep` 追加 `analyze()`，使用项目源码解析类型和方法。增量深度检查也读取其他生产源码作为上下文，只报告目标文件的诊断。默认不运行注解处理器。多实现分派、反射、框架代理和生成代码可能缺少调用边。

- `--deep --maven-classpath` 需要根 `pom.xml` 和 PATH 上的 `mvn`。检查器在临时目录用精简 POM 离线调用 `dependency:build-classpath`，不运行项目 wrapper 或构建生命周期。插件、父 POM、依赖或模块产物本地不可用时，改用显式路径。
- `--deep --classpath '/path/to/classes:/path/to/lib/*'` 指定类目录和 JAR，按系统路径分隔符连接。相对路径从服务根目录解析。与 Maven 合用时显式条目优先。
- 项目依赖 Lombok 时可追加 `--lombok-jar /path/to/lombok.jar`。只传入自己信任的本地 JAR，这会执行指定的 Lombok 注解处理器。默认关闭。生成的成员可用于符号解析，检查器只索引原始源码声明的方法体。
- `--graph [file.html]` 在文本或 JSON 之外写入单个 Astryx 离线交互页面，内含组件、样式和字体，无需前端运行环境或 CDN。点击模块、连线、严重度和规则查看匹配路径与行号，选择 DDD020 或 DDD025 的调用链可继续跳到方法上下游。没有待检文件时，图仍可展示上下文，扫描计数保持为 0。默认文件为当前目录下的 `bounded-model.html`。模块图展示可识别的 POM 依赖，`--deep` 还提供方法调用图，可查看调用方、被调用方和源码位置。报告含项目路径、符号和诊断，分享前核对内容。

## 诊断与基线

`check` 按文件和规则分组，同一文件的部分持久化依赖与注解归为 `persistence`。`--details` 逐条输出 `file:line: rule: severity detail`。`--format json` 保留 `findings`、`groups`、`baselineMatched`、`dependencies`、`calls` 和解析缺口 `gaps`。核对 `scanned`，空范围无法证明项目合规。

| 退出码 | 含义 |
| --- | --- |
| 0 | 无阻断项，或基线写入成功 |
| 1 | 有 ERROR，或开启 `--strict` 或配置 `checks.severity: warning` 后有 WARNING。REVIEW 和 INFO 不阻断 |
| 2 | 输入、工具、配置、语法解析或基线校验失败，或深度分析不完整 |

类型分析出现 javac 错误时仍可输出部分结果，JSON 中 `partial=true`，`unresolved` 为错误数。先核对依赖和生成类型。`--allow-partial` 仅允许深度检查按已有诊断返回 0 或 1，结果仍不完整，无法绕过 Maven 或语法解析失败。

确认接受存量问题后，运行 `scripts/bounded-model baseline --root "$service"` 全量写入或更新服务根目录的 `.bounded-model-baseline.json`。深度基线需带相应的 `--deep` 和依赖参数。空扫描、部分结果和消融不可建立基线。`check` 按路径、规则、级别、符号和描述匹配指纹，按次数扣除，忽略行号。模式或策略不匹配时用 `--no-baseline` 查看全部问题。只读审查不更新基线。

## 项目策略

在服务根目录放置 `.bounded-model.yaml`，或用 `--config FILE` 指定。服务没有配置且上级目录存在 `.agents/skills/bounded-model/SKILL.md` 时，检查器尝试读取上级配置。支持两空格缩进的简单映射，要求 `version: 1`。未知键、重复键和冲突的 JPA 设置会报错。

```yaml
version: 1
architecture:
  bootstrapModule: interfaces
  persistence: jpa-mapped
  rpc: independent
domain:
  allowJpaMapping: true
  allowSpringService: false
  allowRepositoryImplementation: false
application:
  commandQuery: business-use-case
  allowSingleTechnicalParameter: true
rpc:
  allowDomainEnum: true
  allowDomainErrorCode: true
  allowValueObject: true
  allowAggregateMutation: false
  allowRepositoryAccess: false
naming:
  businessVariable: full-type-name
  repositoryVariable: descriptive
checks:
  mode: incremental
  severity: error
rules:
  DDD013: INFO
```

此例允许 `interfaces` 以 `runtime` 依赖本服务的 `infrastructure` 和 `rpc-server`。`jpa-mapped` 只放行已识别的映射类型。RPC Server 的领域类型例外按同一上下文的包名识别。可在 `rules` 下为单条规则指定 ERROR、WARNING、REVIEW 或 INFO。

## 默认规则

DDD001 至 DDD015 在快速和深度模式下都运行。深度模式还检查 DDD006 的 RPC Server 仓储访问和聚合修改，以及 DDD016 至 DDD028。

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| DDD001 | ERROR | 顶层、嵌套和局部 record 声明 |
| DDD002 | ERROR | 领域引用框架、同上下文应用或外层包 |
| DDD003 | ERROR | 应用引用协议或同上下文适配层 |
| DDD004 | ERROR | 领域、应用直接引用其他上下文已识别的分层包 |
| DDD005 | ERROR | 显式 Maven 生产依赖违反模块方向 |
| DDD006 | ERROR | RPC 的 Java 或 Maven 依赖方向、Server 契约归属违规 |
| DDD007 | WARNING | 领域公开单参数 setter 或公开 Lombok Setter |
| DDD008 | WARNING | 领域直接或借局部别名返回集合字段、底层集合视图或迭代器、Lombok Getter 暴露集合 |
| DDD009 | WARNING | Controller 直接声明 Repository 字段或参数 |
| DDD010 | WARNING | Listener 直接声明仓储、持久化 Mapper 或数据库访问类型 |
| DDD011 | WARNING | 常见应用服务公开实例方法有业务入参，未用单个具体 Command 或 Query |
| DDD012 | WARNING | 模型实例字段缺中文多行 Javadoc，或业务、持久化接口方法缺中文 Javadoc |
| DDD013 | INFO | 常见业务类型的变量名不匹配完整类名小驼峰 |
| DDD014 | WARNING | JPA 查询注解不在 `infrastructure.persistence.jpa` 接口内，或适配器内调用创建查询方法 |
| DDD015 | ERROR | 领域直接使用可识别的技术框架注解。全限定注解只记此项，独立的框架 import 另记 DDD002 |
| DDD016 | ERROR | Controller 直接修改聚合根 |
| DDD017 | ERROR | 应用层直接修改非根实体 |
| DDD018 | ERROR | 领域调用可识别的远程服务 |
| DDD019 | ERROR | Listener 直接修改聚合根或实体 |
| DDD020 | REVIEW | 事务入口的调用链可达远程调用 |
| DDD021 | WARNING | 自调用可能绕过事务代理 |
| DDD022 | WARNING | 领域公开方法返回可识别的可变字段 |
| DDD023 | WARNING | 领域仓储的泛型或写方法参数涉及非根实体 |
| DDD024 | REVIEW | Service 或 UseCase 接口仅有一个同名 Impl，未发现按接口类型使用的调用方 |
| DDD025 | ERROR | 查询调用链可达仓储写入或领域状态修改 |
| DDD026 | WARNING | 聚合根字段持有其他聚合根类型 |
| DDD027 | REVIEW | 应用层方法同时包含分支判断和多次计算 |
| DDD028 | REVIEW | 消费入口的可见调用链中未识别出幂等措施 |

## 缓存

默认在系统临时目录的当前用户私有子目录缓存检查器 JAR 和逐文件诊断。结果包含行号、规则和相关标识符，不保存 Java 源文件。只有输入内容、文件名、规则与包配置、检查器代码及 JDK 工具指纹都匹配时才复用。POM 始终重新解析。深度模式只复用检查器 JAR，不复用逐文件诊断。

- `--cache-dir DIR` 指定缓存父目录。环境不支持私有缓存时退回临时编译与全量解析。
- `--no-result-cache` 复用检查器 JAR，每次重新解析全部 Java 输入。
- `--no-cache` 不复用也不保留缓存。敏感仓库或一次性验证可配合 `python3 -B` 使用。
- 传入所有受影响的文件，用一次 CLI 批处理。不要为每个文件单独启动进程。失败的 Java 解析不会写入诊断缓存。

## 识别范围与消融

- 默认按包中的 `domain`、`application`、`interfaces`、`infrastructure`、`rpc[.api|.server|.client]` 分段识别层，以层名前的包前缀区分上下文。若结构不同，先核对真实模块和包路径。
- `--domain-package org.example.core` 和 `--layer-package application=org.example.usecase` 替换对应层的默认分段，可重复传入前缀。显式前缀最长匹配。`--protocol-package vendor.v1` 增加生成协议包。已证实共享的内核可用 `--shared-package org.example.shared` 排除其层间归属检查，不豁免框架依赖。
- 快速模式只解析 import 和显式语法可见的类型、声明及有限局部引用。未做全项目类型归因。通配符导入、链式调用、生成代码、复杂控制流和跨方法别名需人工确认。名称约定、是否可变、中文注释质量与接口必要性也要结合语义判断。
- Maven 依赖方向规则只读本文件字面量 `artifactId`，按 `<service>-<layer>` 推断角色。检查直接生产依赖，跳过测试、插件、依赖管理、profile、属性和传递依赖。非约定命名和同名第三方库需核对实际坐标。

`--disable-rule DDD008` 和 `--disable-component local-flow` 用于对照实验，均可重复。消融时会在 stderr 列出关闭项。验收用默认全量规则，记录项目明确要求的例外。
