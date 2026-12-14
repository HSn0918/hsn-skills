# hsn-skills

Bounded Model 是一组用于 Java DDD 开发的 Codex 技能。

| Skill | 适用场景 |
| --- | --- |
| [`$bounded-model:bounded-model-workflow`](plugins/bounded-model/skills/bounded-model-workflow/SKILL.md) | 按实际任务选择分析、设计、实施和审查路径 |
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
