import type { Edge } from "./ModuleMap";

export const levels = {
  ERROR: { label: "错误", color: "red", badge: "error" },
  WARNING: { label: "警告", color: "orange", badge: "warning" },
  REVIEW: { label: "需复核", color: "purple", badge: "purple" },
  INFO: { label: "提示", color: "blue", badge: "info" },
} as const;
export type Level = keyof typeof levels;
export const severityOrder = Object.keys(levels) as Level[];
export type Site = { path: string; line: number };
export type Finding = Site & {
  severity: Level;
  rule: string;
  symbol: string;
  detail: string;
  chain?: string[];
  fingerprint: string;
};
export type Call = Site & { from: string; to: string };
export type Report = {
  project: string;
  version: string;
  mode: "fast" | "deep";
  scope: "full" | "changed" | "staged" | "files";
  scanned: number;
  sources: number;
  baselineMatched: number;
  partial: boolean;
  unresolved: number;
  gaps: Array<Site & { code: string }>;
  findings: Finding[];
  counts: Partial<Record<Level, number>>;
  modules: string[];
  modulePaths: Record<string, string>;
  dependencies: Edge[];
  calls: Call[];
  disabled: string[];
};

const rules = [
  "",
  "Java record",
  "领域依赖",
  "应用依赖",
  "跨上下文依赖",
  "模块依赖方向",
  "RPC 边界",
  "领域 setter",
  "暴露领域集合",
  "控制器依赖仓储",
  "监听器依赖技术组件",
  "用例入参",
  "中文文档",
  "变量命名",
  "JPA 查询位置",
  "领域注解",
  "控制器修改聚合",
  "应用层修改实体",
  "领域调用远程服务",
  "监听器修改领域状态",
  "事务内远程调用",
  "事务自调用",
  "暴露可变字段",
  "仓储持久化非聚合根",
  "单实现接口",
  "查询触发写入",
  "聚合持有其他聚合根",
  "应用层业务计算",
  "消费幂等性",
];
export const caption = (f: Finding) =>
  f.rule + " · " + (rules[Number(f.rule.slice(3))] || f.severity);
export const short = (id: string) => id.split("(")[0].split(".").slice(-2).join(".");
export const method = (id: string) => short(id).split(".").pop() + (id.includes("(") ? "()" : "");
export const location = (site: Site) => site.path.split(/[\\/]/).pop() + ":" + site.line;

function indexCalls(calls: Call[], key: "from" | "to") {
  const result = new Map<string, Call[]>();
  for (const call of calls) {
    const name = call[key];
    if (!result.has(name)) result.set(name, []);
    result.get(name)!.push(call);
  }
  return result;
}

export function indexReport(report: Report) {
  const incoming = indexCalls(report.calls, "to");
  const outgoing = indexCalls(report.calls, "from");
  const methods = [...new Set([...outgoing.keys(), ...incoming.keys()])];
  const roots = Object.entries(report.modulePaths).sort((a, b) => b[1].length - a[1].length);
  const counts = new Map<string, { total: number; errors: number }>();
  const owners = new Map<Finding, string>();
  const issues = [...report.findings].sort(
    (a, b) => severityOrder.indexOf(a.severity) - severityOrder.indexOf(b.severity),
  );
  for (const f of issues) {
    const path = f.path.replaceAll("\\", "/");
    const name = roots.find(
      ([, root]) => root === "." || path.startsWith(root.replaceAll("\\", "/") + "/"),
    )?.[0];
    if (!name) continue;
    owners.set(f, name);
    const count = counts.get(name) || { total: 0, errors: 0 };
    count.total++;
    if (f.severity === "ERROR") count.errors++;
    counts.set(name, count);
  }
  return { incoming, outgoing, methods, counts, owners, issues };
}
