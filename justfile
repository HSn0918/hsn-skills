cli := "plugins/bounded-model/skills/bounded-model-review/scripts/bounded-model"

default:
    @just --list

# 查看从新建工程到交付的工作流
workflow:
    @"{{cli}}" workflow

# just ddd build catalog [目标父目录] [--verify] [--graph]
[positional-arguments]
ddd +args:
    @"{{cli}}" ddd "$@"

# just overview --root /path/to/service [--graph report.html]
[positional-arguments]
overview *args:
    @"{{cli}}" overview "$@"
