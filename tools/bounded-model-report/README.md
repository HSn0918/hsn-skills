# Bounded Model 报告

检查器只读取预编译的 `graph.html` 并嵌入当前扫描的 JSON。Node 仅供修改报告页面使用。

在此目录使用 Node 22 和 npm。

```sh
npm ci --ignore-scripts
npm run build
python3 -B -m unittest discover -s ../../plugins/bounded-model/skills/bounded-model-review/tests -p 'test*graph*.py'
```

入口 `Report.tsx` 使用 Astryx 的 table-filter 布局、Neutral 主题和组件。数据索引在 `model.ts`，自定义依赖箭头与键盘交互在 `ModuleMap.tsx`。构建写入 `../../plugins/bounded-model/skills/bounded-model-review/scripts/graph.html`。模板及其源文件应一起更新。

检查生成页面时断开网络，用键盘选中模块，筛选运行时依赖或诊断，展开第 41 条结果，从调用路径进入方法视图，再核对上下游与源码行号。在窄屏核对模块图与列表。报告保存实际路径和方法签名，只在适合查看这些信息的范围内分享。
