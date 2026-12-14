// Copyright (c) Meta Platforms, Inc. and affiliates.
import "@astryxdesign/core/reset.css";
import "@astryxdesign/core/astryx.css";
import { Fragment, useState } from "react";
import { createRoot } from "react-dom/client";
import { Theme } from "@astryxdesign/core/theme";
import { themes, defaultThemeSlug } from "./astryx-themes";
import {
  HStack,
  VStack,
  StackItem,
  Layout,
  LayoutHeader,
  LayoutContent,
  LayoutPanel,
} from "@astryxdesign/core/Layout";
import { Tab, TabList } from "@astryxdesign/core/TabList";
import { useMediaQuery } from "@astryxdesign/core/hooks";
import { TextInput } from "@astryxdesign/core/TextInput";
import { Selector } from "@astryxdesign/core/Selector";
import { Heading, Text } from "@astryxdesign/core/Text";
import { Button } from "@astryxdesign/core/Button";
import { List } from "@astryxdesign/core/List";
import { Item } from "@astryxdesign/core/Item";
import { Badge } from "@astryxdesign/core/Badge";
import { Token } from "@astryxdesign/core/Token";
import { Icon } from "@astryxdesign/core/Icon";
import { Section } from "@astryxdesign/core/Section";
import { Divider } from "@astryxdesign/core/Divider";
import { Banner } from "@astryxdesign/core/Banner";
import { EmptyState } from "@astryxdesign/core/EmptyState";
import {
  Network,
  Workflow,
  Layers,
  Search,
  ArrowRight,
  ArrowDown,
  ChevronRight,
  RotateCcw,
  CircleAlert,
  ArrowUpRight,
} from "lucide-react";
import { ModuleMap, type Edge } from "./ModuleMap";
import {
  caption,
  indexReport,
  levels,
  location,
  method,
  severityOrder,
  short,
  type Finding,
  type Report,
} from "./model";

const report: Report = JSON.parse(document.getElementById("report")!.textContent!);
document.title = report.project + " · Bounded Model";
const { issues, owners, counts, incoming, outgoing, methods } = indexReport(report);
const scope = { full: "全量", staged: "暂存区", changed: "变更", files: "指定文件" };
const filters = [
  { value: "all", label: "全部结果" },
  { value: "findings", label: "仅诊断" },
  { value: "dependencies", label: "仅依赖" },
  { value: "violation", label: "违规依赖" },
  { value: "runtime", label: "运行时依赖" },
  ...severityOrder.map((value) => ({ value, label: levels[value].label })),
];
const pageSize = 40;
const local = new Set(report.modules);
const role = (name: string) =>
  name.startsWith(report.project + "-") ? name.slice(report.project.length + 1) : name;
const edgeName = (e: Edge) => role(e.from) + " → " + role(e.to);
const sameSite = (e: Edge, f: Finding) => e.path === f.path && e.line === f.line;

function Legend({
  label,
  color,
  dashed = false,
}: {
  label: string;
  color: string;
  dashed?: boolean;
}) {
  return (
    <HStack gap={1} vAlign="center">
      <svg width="24" height="8" aria-hidden="true">
        <path
          d="M0 4 H23"
          stroke={"var(--color-" + color + ")"}
          strokeWidth={2.5}
          strokeDasharray={dashed ? "5 3" : undefined}
        />
      </svg>
      <Text type="supporting" color="secondary">
        {label}
      </Text>
    </HStack>
  );
}

function Trace({
  issue,
  open,
  compact,
}: {
  issue: Finding;
  open: (s: string) => void;
  compact: boolean;
}) {
  const chain = issue.chain!;
  return (
    <VStack gap={3} id="trace">
      <HStack vAlign="center" gap={2} wrap="wrap">
        <Icon icon={Workflow} color="accent" />
        <Text weight="semibold">{caption(issue)}</Text>
        <Text color="secondary" type="supporting">
          选择方法查看上下游
        </Text>
      </HStack>
      <HStack vAlign="center" gap={2} wrap="wrap">
        {chain.map((name, i) => {
          const links = (outgoing.get(name) || []).filter((e) => e.to === chain[i + 1]);
          const line = i === 0 ? issue.line : links.length === 1 ? links[0].line : null;
          const linked = incoming.has(name) || outgoing.has(name);
          return (
            <Fragment key={i}>
              {i > 0 && (
                <Icon icon={compact ? ArrowDown : ArrowRight} color="secondary" size="sm" />
              )}
              <StackItem size="fill" style={{ minWidth: compact ? "100%" : "8rem" }}>
                <VStack gap={1}>
                  <Text type="supporting" color="secondary" maxLines={1}>
                    {short(name).split(".")[0]}
                  </Text>
                  <Button
                    size="sm"
                    width="100%"
                    label={method(name)}
                    tooltip={name}
                    isDisabled={!linked}
                    onClick={() => open(name)}
                  />
                  <Text type="supporting" color="secondary">
                    {line ? "第 " + line + " 行" : i === chain.length - 1 ? "目标" : "多处调用"}
                  </Text>
                </VStack>
              </StackItem>
            </Fragment>
          );
        })}
      </HStack>
    </VStack>
  );
}

function Calls({
  center,
  open,
  compact,
}: {
  center: string | undefined;
  open: (s: string) => void;
  compact: boolean;
}) {
  if (!center)
    return (
      <EmptyState
        title={methods.length ? "没有匹配的方法" : "没有可显示的调用"}
        description={
          report.mode === "fast"
            ? "使用 --deep --graph 收集方法调用。"
            : "只展示可解析的静态调用，检查搜索条件与依赖解析状态。"
        }
      />
    );
  return (
    <VStack gap={4}>
      <Section variant="muted" padding={4}>
        <VStack gap={2} id="center">
          <Heading level={3} wordBreak="break-all">
            {short(center)}
          </Heading>
          <Text type="code" wordBreak="break-all">
            {center}
          </Text>
        </VStack>
      </Section>
      <HStack gap={4} wrap={compact ? "wrap" : "nowrap"} id="neighbors">
        {(["from", "to"] as const).map((key) => {
          const list = (key === "from" ? incoming : outgoing).get(center) || [];
          return (
            <StackItem key={key} size="fill" style={{ minWidth: compact ? "100%" : 0 }}>
              <VStack gap={3}>
                <HStack vAlign="center" gap={2}>
                  <Heading level={4}>{key === "from" ? "调用方" : "被调用方"}</Heading>
                  <Badge label={list.length} />
                </HStack>
                {list.length === 0 ? (
                  <Text color="secondary">没有已解析的调用</Text>
                ) : (
                  <List hasDividers edge="flush">
                    {list.map((edge, i) => (
                      <Item
                        key={i}
                        label={
                          <Text weight="medium" wordBreak="break-all">
                            {short(edge[key])}
                          </Text>
                        }
                        description={
                          <VStack gap={1}>
                            <Text type="supporting" wordBreak="break-all">
                              {edge[key]}
                            </Text>
                            <Text type="supporting" color="secondary" wordBreak="break-all">
                              {edge.path}:{edge.line}
                            </Text>
                          </VStack>
                        }
                        onClick={() => open(edge[key])}
                        endContent={<Icon icon={ChevronRight} size="sm" />}
                      />
                    ))}
                  </List>
                )}
              </VStack>
            </StackItem>
          );
        })}
      </HStack>
    </VStack>
  );
}

function ReportView() {
  const compact = useMediaQuery("(max-width: 60rem)");
  const [view, setView] = useState("modules");
  const [filter, setFilter] = useState("all");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<string | Edge | Finding | null>(null);
  const [limit, setLimit] = useState(pageSize);
  const calling = view === "calls";
  const key = query.trim().toLowerCase();
  const matches = (...values: string[]) =>
    !key || values.some((v) => v.toLowerCase().includes(key));
  const node = typeof selected === "string" ? selected : null;
  const issue = selected && typeof selected === "object" && "rule" in selected ? selected : null;
  const edge = selected && typeof selected === "object" && "from" in selected ? selected : null;
  function reset(nextView = view, nextFilter = "all", item: string | null = null) {
    setView(nextView);
    setFilter(nextFilter);
    setSelected(item);
    setQuery("");
    setLimit(pageSize);
  }
  function select(value: string | Edge | Finding) {
    setSelected(value === selected ? null : value);
    if (typeof value === "string" || !("rule" in value)) setLimit(pageSize);
    if (compact || (typeof value === "object" && "rule" in value)) {
      requestAnimationFrame(() => {
        const id = typeof value === "object" && "rule" in value ? "detail" : "panel";
        document.getElementById(id)?.scrollIntoView({ block: "nearest" });
      });
    }
  }
  const open = (name: string) => {
    reset("calls", "all", name);
    requestAnimationFrame(() =>
      document.getElementById("center")?.scrollIntoView({ block: "nearest" }),
    );
  };
  const visible = issues.filter(
    (f) =>
      (filter === "all" || filter === "findings" || filter === f.severity) &&
      (!node || owners.get(f) === node) &&
      (!edge || sameSite(edge, f)) &&
      matches(
        f.path + ":" + f.line,
        f.detail,
        f.symbol,
        caption(f),
        f.severity,
        owners.get(f) || "",
      ),
  );
  const edges = report.dependencies.filter(
    (e) =>
      (filter === "all" ||
        filter === "dependencies" ||
        (filter === "violation" && e.violation) ||
        (filter === "runtime" && e.scope === "runtime")) &&
      (!node || e.from === node || e.to === node) &&
      (!edge || edge === e) &&
      (!issue || sameSite(e, issue)) &&
      matches(e.from, e.to, e.path + ":" + e.line, e.scope),
  );
  const external = edges.filter((e) => !local.has(e.from) || !local.has(e.to));
  const filteredMethods = calling ? methods.filter((name) => matches(name)) : [];
  const center = node || filteredMethods[0];
  const trace = issue || visible.find((f) => f.chain);
  const panelSize = calling ? filteredMethods.length : visible.length + edges.length;
  const title = calling ? "方法列表" : node ? role(node) : edge ? "依赖声明" : "检查结果";
  const panel = (
    <VStack gap={3} padding={4} id="panel">
      <HStack vAlign="center" hAlign="between" wrap="wrap" gap={2}>
        <HStack gap={2} vAlign="center">
          <Heading level={3}>{title}</Heading>
          {calling ? (
            <Badge label={panelSize} />
          ) : (
            <Text type="supporting" color="secondary">
              {visible.length} 条诊断 · {edges.length} 条依赖
            </Text>
          )}
        </HStack>
        <Button
          label="重置"
          variant="ghost"
          size="sm"
          icon={<Icon icon={RotateCcw} />}
          onClick={() => reset()}
        />
      </HStack>
      <Divider />
      {panelSize === 0 && (
        <EmptyState isCompact title="没有匹配的结果" description="清除筛选或更换关键词。" />
      )}
      <List hasDividers edge="flush">
        {calling
          ? filteredMethods.slice(0, limit).map((name) => (
              <Item
                key={name}
                label={<Text wordBreak="break-all">{short(name)}</Text>}
                description={
                  <Text type="supporting" wordBreak="break-all" maxLines={2}>
                    {name}
                  </Text>
                }
                onClick={() => {
                  setSelected(name);
                  if (compact)
                    requestAnimationFrame(() =>
                      document.getElementById("center")?.scrollIntoView({ block: "nearest" }),
                    );
                }}
                isSelected={center === name}
              />
            ))
          : [
              ...visible.slice(0, limit).map((f, i) => (
                <Item
                  key={"f" + i}
                  isSelected={issue === f}
                  onClick={() => select(f)}
                  label={
                    <HStack gap={2} vAlign="center">
                      <Icon
                        icon={CircleAlert}
                        color={levels[f.severity].color}
                        size="sm"
                        label={levels[f.severity].label}
                      />
                      <Text weight="semibold">{caption(f)}</Text>
                    </HStack>
                  }
                  description={
                    <VStack gap={1}>
                      <Text wordBreak="break-all" maxLines={2}>
                        {f.chain ? method(f.chain[0]) + " → " + method(f.chain.at(-1)!) : f.detail}
                      </Text>
                      <Text type="supporting" color="secondary" wordBreak="break-all">
                        {location(f)}
                      </Text>
                    </VStack>
                  }
                  endContent={<Icon icon={ChevronRight} size="sm" color="secondary" />}
                />
              )),
              ...edges.slice(0, Math.max(0, limit - visible.length)).map((e, i) => (
                <Item
                  key={"e" + i}
                  isSelected={edge === e}
                  onClick={() => select(e)}
                  label={
                    <Text weight="medium" wordBreak="break-all">
                      {edgeName(e)}
                    </Text>
                  }
                  description={
                    <Text type="supporting" wordBreak="break-all">
                      {e.scope}
                      {e.violation ? " · 违规" : ""} · {e.path}:{e.line}
                    </Text>
                  }
                />
              )),
            ]}
      </List>
      {limit < panelSize && (
        <Button
          label={"继续显示 · 剩余 " + (panelSize - limit)}
          onClick={() => setLimit(limit + pageSize)}
        />
      )}
    </VStack>
  );
  const header = (
    <LayoutHeader hasDivider label="报告和筛选">
      <Section variant="transparent" padding={4}>
        <VStack gap={4}>
          <HStack vAlign="center" hAlign="between" gap={3} wrap="wrap">
            <HStack gap={3} vAlign="center">
              <Icon icon={Layers} color="accent" size="lg" />
              <VStack gap={1}>
                <Heading level={2}>{report.project}</Heading>
                <Text color="secondary" type="supporting">
                  Bounded Model · {report.mode === "deep" ? "深度" : "快速"}检查 ·{" "}
                  {scope[report.scope]} {report.scanned} 个文件
                  {report.baselineMatched > 0 && " · 基线匹配 " + report.baselineMatched}
                </Text>
              </VStack>
            </HStack>
            <HStack wrap="wrap" gap={2} vAlign="center">
              {severityOrder.map((level) =>
                report.counts[level] ? (
                  <Button
                    key={level}
                    label={levels[level].label}
                    size="sm"
                    variant={filter === level ? "primary" : "secondary"}
                    endContent={
                      <Badge variant={levels[level].badge} label={report.counts[level]} />
                    }
                    onClick={() => reset("modules", filter === level ? "all" : level)}
                  />
                ) : null,
              )}
            </HStack>
          </HStack>
          <HStack gap={3} vAlign="center" hAlign="between" wrap="wrap">
            <TabList value={view} onChange={(next) => reset(next)} role="tablist">
              <Tab
                value="modules"
                label="模块依赖"
                icon={<Icon icon={Network} />}
                panelId="canvas"
              />
              <Tab
                value="calls"
                label="方法调用"
                icon={<Icon icon={Workflow} />}
                panelId="canvas"
              />
            </TabList>
            <HStack gap={2} vAlign="center" width={compact ? "100%" : "27rem"}>
              <StackItem size="fill">
                <TextInput
                  type="search"
                  label="搜索"
                  isLabelHidden
                  startIcon={Search}
                  width="100%"
                  placeholder={calling ? "搜索类名或方法" : "搜索模块、规则、文件或行号"}
                  value={query}
                  onChange={(value) => {
                    setQuery(value);
                    setSelected(null);
                    setLimit(pageSize);
                  }}
                />
              </StackItem>
              {!calling && (
                <Selector
                  isLabelHidden
                  label="筛选"
                  width="8rem"
                  value={filter}
                  options={filters}
                  onChange={(value) => {
                    setFilter(value || "all");
                    setSelected(null);
                    setLimit(pageSize);
                  }}
                />
              )}
            </HStack>
          </HStack>
        </VStack>
      </Section>
    </LayoutHeader>
  );
  const content = (
    <LayoutContent role="region" padding={4} label="依赖与调用">
      <VStack gap={4} id="canvas" role="tabpanel">
        {report.partial && (
          <Banner
            status="warning"
            title={"解析不完整 · " + report.unresolved + " 项"}
            description="仅显示已解析的关系。请核对 classpath 和生成类型。"
          >
            <List hasDividers>
              {report.gaps.slice(0, 3).map((gap, i) => (
                <Item key={i} label={gap.code} description={location(gap)} />
              ))}
            </List>
            {report.unresolved > 3 && (
              <Text type="supporting">使用 --format json 查看全部解析错误。</Text>
            )}
          </Banner>
        )}
        {!!report.disabled.length && (
          <Banner status="info" title={"消融检查 · 已关闭 " + report.disabled.join("、")} />
        )}
        {report.scanned === 0 && (
          <Banner status="info" title="当前范围没有待检文件" description="下图仅展示项目上下文。" />
        )}
        <HStack hAlign="between" vAlign="center" wrap="wrap" gap={2}>
          <Heading level={3}>
            {calling
              ? methods.length + " 个方法 · " + report.calls.length + " 处调用"
              : report.modules.length
                ? report.modules.length + " 个模块 · " + report.dependencies.length + " 条依赖"
                : "诊断分布"}
          </Heading>
          {!calling && report.modules.length > 0 && (
            <HStack gap={3} wrap="wrap">
              <Legend label="依赖方向" color="data-categorical-blue" />
              <Legend label="运行时" color="data-categorical-purple" dashed />
              <Legend label="违规" color="error" />
            </HStack>
          )}
        </HStack>
        {calling ? (
          <Calls center={center} compact={compact} open={open} />
        ) : (
          <>
            {report.modules.length ? (
              <Section variant="muted" padding={2}>
                <ModuleMap
                  modules={report.modules}
                  edges={report.dependencies}
                  visible={new Set(edges)}
                  counts={counts}
                  active={issue ? owners.get(issue) || null : node || edge}
                  onSelect={select}
                  compact={compact}
                />
              </Section>
            ) : (
              <VStack gap={2}>
                <Text color="secondary">没有识别到 Maven 分层模块，可按规则查看诊断。</Text>
                <HStack gap={2} wrap="wrap">
                  {[...new Set(visible.map((f) => f.rule))].map((rule) => (
                    <Token
                      key={rule}
                      label={rule + " · " + visible.filter((f) => f.rule === rule).length}
                      onClick={() => setQuery(rule)}
                    />
                  ))}
                </HStack>
              </VStack>
            )}
            {trace?.chain && <Trace issue={trace} open={open} compact={compact} />}
            {issue && (
              <Section variant="muted">
                <VStack gap={2} id="detail">
                  <Text weight="semibold">{caption(issue)}</Text>
                  <Text type="code" wordBreak="break-all">
                    {issue.path}:{issue.line}
                  </Text>
                  <Text wordBreak="break-all">{issue.detail}</Text>
                  {issue.symbol && (
                    <Text color="secondary" type="supporting" wordBreak="break-all">
                      {issue.symbol}
                    </Text>
                  )}
                </VStack>
              </Section>
            )}
            {edge && (
              <Text type="code" wordBreak="break-all">
                {edgeName(edge)} · {edge.scope} · {edge.path}:{edge.line}
              </Text>
            )}
            {external.length > 0 && (
              <HStack gap={2} wrap="wrap" vAlign="center">
                <Text type="supporting" color="secondary">
                  图外依赖
                </Text>
                {external.map((e, i) => (
                  <Token
                    key={i}
                    color={e.violation ? "red" : "default"}
                    icon={<Icon icon={ArrowUpRight} />}
                    label={edgeName(e)}
                    onClick={() => select(e)}
                  />
                ))}
              </HStack>
            )}
          </>
        )}
        {compact && (
          <>
            <Divider />
            {panel}
          </>
        )}
      </VStack>
    </LayoutContent>
  );
  return (
    <Layout
      height="fill"
      padding={0}
      header={header}
      content={content}
      end={
        compact ? undefined : (
          <LayoutPanel width="30%" hasDivider padding={0} label={title}>
            {panel}
          </LayoutPanel>
        )
      }
    />
  );
}

createRoot(document.getElementById("app")!).render(
  <Theme theme={themes[defaultThemeSlug]}>
    <ReportView />
  </Theme>,
);
