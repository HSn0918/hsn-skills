# hsn-skills

Bounded Model 是一组用于 Java DDD 开发的 Codex 技能。

| Skill | 适用场景 |
| --- | --- |
| [`$bounded-model:bounded-model-workflow`](plugins/bounded-model/skills/bounded-model-workflow/SKILL.md) | [工作流总览](plugins/bounded-model/skills/bounded-model-workflow/references/overview.md)，按实际任务选择入口和交付物 |
| [`$bounded-model:bounded-model-scaffold`](plugins/bounded-model/skills/bounded-model-scaffold/SKILL.md) | 一键生成 Java 21 多模块骨架、检查、构建和出图 |
| [`$bounded-model:bounded-model-overview`](plugins/bounded-model/skills/bounded-model-overview/SKILL.md) | 只读查看单个服务的分层、依赖、入口和诊断 |
| [`$bounded-model:bounded-model-analysis`](plugins/bounded-model/skills/bounded-model-analysis/SKILL.md) | 只读追踪模块、用例、数据所有权与事务 |
| [`$bounded-model:bounded-model-design`](plugins/bounded-model/skills/bounded-model-design/SKILL.md) | 建模、划定聚合和事务边界、交付设计 |
| [`$bounded-model:bounded-model-implementation`](plugins/bounded-model/skills/bounded-model-implementation/SKILL.md) | 实现已确认的设计，接通应用、领域和适配器 |
| [`$bounded-model:bounded-model-refactoring`](plugins/bounded-model/skills/bounded-model-refactoring/SKILL.md) | 评估和实施兼容迁移，验证原行为与回退边界 |
| [`$bounded-model:bounded-model-review`](plugins/bounded-model/skills/bounded-model-review/SKILL.md) | 审查设计或代码，检查 Java AST、Maven 依赖和方法调用，生成交互图 |

## 本地安装

在仓库根目录注册本地市场，再按需安装对应插件。

```bash
codex plugin marketplace add "$PWD"
codex plugin add bounded-model@hsn-skills
```

安装后，在需要的项目中通过表中的技能名调用。也可以在项目的 `AGENTS.md` 指定相应技能。

## 一键生成与总览

在仓库根目录运行。将 `catalog` 换成项目名，第二个位置参数是目标父目录，默认当前目录。

```bash
just workflow
just ddd build catalog --verify --graph
just overview --root catalog
```

也可以直接用 CLI。下面给出同一流程的命令，先在本仓库根目录设置当前终端的 PATH。

```bash
export PATH="$PWD/plugins/bounded-model/skills/bounded-model-review/scripts:$PATH"
bounded-model workflow
bounded-model init catalog --dry-run
bounded-model init catalog --verify --graph
bounded-model overview --root catalog --graph catalog/target/architecture.html
```

`init` 使用随插件分发的 Semanta Layerforge Java DDD 模板快照，复用 `just ddd build` 的命名和目录约定。只需 Python 3.9+ 即可生成。项目名以小写字母开头，后续仅用小写字母和数字，不能用 Java 保留字。默认 `com.semanta.cloud:catalog:1.0.0`，可传 `--group-id` 和 `--project-version`。已有工程只补缺失文件，先用 `--dry-run` 核对计划。

生成四层和独立 RPC 的 9 个 POM、包目录和项目 README。Interfaces 对 Infrastructure 和 RPC Server 使用 runtime 装配。无父级平台策略时附带 `.bounded-model.yaml`。`--verify` 先检查架构，再用 Maven 和 JDK 21 构建可信工程，已有依赖缓存时可加 `--offline`。默认不启动服务，空骨架没有业务代码。`init --graph` 默认输出到新项目的 `target/architecture.html`。

`overview` 默认只读，扫描单个服务并包含基线问题。要看方法调用，加 `--deep` 和可选的 `--maven-classpath`。显式指定的 HTML 路径相对当前命令的工作目录。

## 静态检查

在本仓库根目录设置脚本路径，把 `service` 换成待审查的服务根目录。需要 Python 3.9+，检查 Java 还需同一套 JDK 17+ 的 `java` 和 `javac`。如果终端找不到 `bounded-model`，直接使用下方路径即可。也可将 `$review/scripts` 加入 PATH。

```bash
review="$PWD/plugins/bounded-model/skills/bounded-model-review"
service=/path/to/service
"$review/scripts/bounded-model" check --root "$service" --changed
"$review/scripts/bounded-model" check --root "$service" --full --deep --maven-classpath --graph review.html
```

`--changed` 检查 Git 工作区相对 HEAD 的改动和未忽略的新文件。只查暂存内容用 `--staged`，全量检查用 `--full`。第二条检查命令通过本机 Maven 离线解析依赖，同时在当前目录生成 `review.html`。用浏览器离线打开，切换模块依赖和方法调用。仅加 `--graph` 时默认写入 `bounded-model.html`，方法调用需要 `--deep`。

交互图使用 Astryx 0.7.19 和 Neutral 主题，HTML 包含全部资源。日常检查无需 Node。修改报告界面时在 [报告项目](tools/bounded-model-report/README.md) 重建模板。Lombok 项目可以显式加 `--lombok-jar /path/to/lombok.jar`，该选项会执行指定 JAR 中的处理器，只传入可信路径。

默认 ERROR 阻断检查，`--strict` 也阻断 WARNING。深度分析返回 `partial=true` 时结果不完整，默认退出码为 2。见[规则、项目配置与基线](plugins/bounded-model/skills/bounded-model-review/references/checks.md)。

仍可批量指定文件，或从本仓库运行检查器测试。

```bash
python3 -B "$review/scripts/check_java_ddd.py" /path/to/Changed.java /path/to/pom.xml
python3 -B -m unittest discover -s "$review/tests" -v
```

## 基准与消融

从 Git 历史提取 `ea2eb83` 的 0.1.0 检查器，在同一批标注样例上运行旧版、当前版和七次单组件消融。浅克隆缺少基线时，可用 `--baseline` 指向旧版脚本。`--comparison` 可额外指定独立对照脚本。

```bash
python3 -B benchmarks/bounded-model/benchmark.py --repeat 5 --output /tmp/bounded-model-regression.json
python3 -B benchmarks/bounded-model/benchmark.py --dataset benchmarks/bounded-model/fresh.json --repeat 5 --output /tmp/bounded-model-fresh.json
python3 -B benchmarks/bounded-model/speed.py --repeat 5 --output /tmp/bounded-model-speed.json
python3 -B benchmarks/bounded-model/graph_speed.py --root "$service" --repeat 7
```

`holdout.json` 是首次盲测后用于调优的 100 例回归集。`fresh.json` 是另行编写的 60 个 Java 例，首次测试前未参与调优，发现的问题修复后也纳入回归。按文件和规则编号去重，四种诊断级别均计入检出。报告分别给出完整规则和原三条规则的精确率、召回率、F1 及错例。旧版不处理 POM，全量统计将其视为空预测。准确性测试对当前版本关闭结果缓存，仅复用检查器编译产物。额外对照版本沿用其默认缓存，耗时不可直接比较。消融每项单跑一次，只比较检出差异。`speed.py` 默认以 `--no-cache` 为对照，也可传 `--before` 指向未优化的 AST 入口。测速包含进程启动，排除样例准备，校验各轮诊断和退出码一致。`graph_speed.py` 预热后交替测试快速全量检查与额外生成 HTML，要求嵌入数据和 JSON 一致。真实项目按[离线评估说明](benchmarks/bounded-model/evaluate.md)核对同一版本与标注，分别消融项目策略、类型归因和调用图。
