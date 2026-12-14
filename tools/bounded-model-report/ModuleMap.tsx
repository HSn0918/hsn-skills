import { useId, type KeyboardEvent } from "react";

export type Edge = {
  from: string;
  to: string;
  scope: string;
  violation: boolean;
  path: string;
  line: number;
};

type Point = { x: number; y: number; label: string };
const slots = new Map<string, [number, number]>([
  ["interfaces", [0, 1]],
  ["application", [1, 1]],
  ["domain", [2, 0]],
  ["infrastructure", [1, 0]],
  ["rpc-server", [0, 2]],
  ["rpc-api", [1, 2]],
  ["rpc-client", [2, 2]],
]);
const colors = {
  normal: "var(--color-data-categorical-blue)",
  runtime: "var(--color-data-categorical-purple)",
  violation: "var(--color-error)",
};

export function ModuleMap(props: {
  modules: string[];
  edges: Edge[];
  visible: Set<Edge>;
  counts: Map<string, { total: number; errors: number }>;
  active: string | Edge | null;
  onSelect: (item: string | Edge) => void;
  compact: boolean;
}) {
  const { modules, edges, visible, counts, active, onSelect, compact } = props;
  const id = useId();
  const column = compact ? 232 : 276;
  const row = compact ? 164 : 136;
  const halfWidth = compact ? 96 : 98;
  const halfHeight = compact ? 43 : 36;
  const width = compact ? 672 : 800;
  const points = new Map<string, Point>();
  const vacant = new Map(slots);
  let extras = 0;
  for (const name of modules) {
    const role = [...vacant.keys()].find((key) => name === key || name.endsWith("-" + key));
    const [col, level] = role ? vacant.get(role)! : [extras % 3, 3 + Math.floor(extras / 3)];
    if (role) vacant.delete(role);
    else extras++;
    points.set(name, {
      x: width / 2 + (col - 1) * column,
      y: halfHeight + 23 + level * row,
      label: role ?? name,
    });
  }
  const height = 2 * (halfHeight + 23) + (2 + Math.ceil(extras / 3)) * row;
  const connected = new Set([...visible].flatMap((edge) => [edge.from, edge.to]));

  function route(a: Point, b: Point, reverse: boolean) {
    const dx = b.x - a.x,
      dy = b.y - a.y;
    const endX = halfWidth + 4,
      endY = halfHeight + 4;
    if (!dx && !dy) return `M${a.x} ${a.y - halfHeight} v-17 h-55 v13`;
    if (Math.abs(dy) > row) {
      const x = a.x + ((dx < 0 || a.x > width / 2 ? -1 : 1) * column) / 2;
      return `M${a.x + Math.sign(x - a.x) * halfWidth} ${a.y} H${x} V${b.y - (Math.sign(dy) * row) / 2} H${b.x} V${b.y - Math.sign(dy) * endY}`;
    }
    if (Math.abs(dx) > column) {
      const side = dy < 0 || (!dy && a.y > row * 2) ? -1 : 1;
      return `M${a.x} ${a.y + side * halfHeight} v${side * 18} H${b.x} V${b.y + (dy ? -side : side) * endY}`;
    }
    const ox = reverse ? Math.sign(dy) * 9 : 0;
    const oy = reverse && !dy ? -Math.sign(dx) * 9 : 0;
    const trim = Math.min((endX + ox * Math.sign(dx)) / Math.abs(dx), endY / Math.abs(dy));
    const start = Math.min(
      (halfWidth - ox * Math.sign(dx)) / Math.abs(dx),
      halfHeight / Math.abs(dy),
    );
    return `M${a.x + ox + dx * start} ${a.y + oy + dy * start} L${b.x + ox - dx * trim} ${b.y + oy - dy * trim}`;
  }

  function control(item: string | Edge, label: string, shown: boolean) {
    const selected = item === active;
    const kind = typeof item === "string" ? "node" : "edge";
    return {
      className: kind + (selected ? " active" : shown ? "" : " dim"),
      opacity: selected || shown ? 1 : 0.28,
      role: "button",
      tabIndex: 0,
      cursor: "pointer",
      "aria-label": label,
      "aria-pressed": selected,
      onClick: () => onSelect(item),
      onKeyDown(event: KeyboardEvent<SVGGElement>) {
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        if (!event.repeat) onSelect(item);
      },
    };
  }

  return (
    <svg
      width="100%"
      viewBox={`0 0 ${width} ${height}`}
      style={{ height: "auto", maxHeight: compact ? undefined : "50vh" }}
      aria-label="模块依赖方向"
    >
      <defs>
        {Object.entries(colors).map(([kind, fill]) => (
          <marker
            key={kind}
            id={id + kind}
            markerWidth={10}
            markerHeight={10}
            refX={9}
            refY={5}
            orient="auto"
            markerUnits="userSpaceOnUse"
          >
            <path d="M0 0 L10 5 L0 10 Z" fill={fill} />
          </marker>
        ))}
      </defs>
      {edges.map((edge) => {
        const a = points.get(edge.from),
          b = points.get(edge.to);
        if (!a || !b) return null;
        const runtime = edge.scope === "runtime";
        const kind = edge.violation ? "violation" : runtime ? "runtime" : "normal";
        const title = `${a.label} → ${b.label} · ${edge.scope} · ${edge.path}:${edge.line}${edge.violation ? " · 违规" : ""}`;
        const d = route(
          a,
          b,
          edges.some((other) => other.from === edge.to && other.to === edge.from),
        );
        return (
          <g key={title} {...control(edge, title, visible.has(edge))} fill="none">
            <title>{title}</title>
            <path
              d={d}
              stroke={colors[kind]}
              strokeWidth={active === edge ? 4 : 2.2}
              strokeDasharray={runtime ? "7 5" : undefined}
              markerEnd={`url(#${id + kind})`}
            />
            <path d={d} stroke="transparent" strokeWidth={18} />
          </g>
        );
      })}
      {[...points].map(([name, { x, y, label }]) => {
        const { total, errors } = counts.get(name) ?? { total: 0, errors: 0 };
        const detail = errors ? `${errors} 错误 / ${total} 诊断` : `${total} 条诊断`;
        const title = `${name} · ${detail}`;
        const shown =
          connected.has(name) || (!active && (total > 0 || visible.size === edges.length));
        const selected = active === name;
        const text = label.length > 18 ? "…" + label.slice(-17) : label;
        return (
          <g key={name} {...control(name, title, shown)} textAnchor="middle">
            <title>{title}</title>
            <rect
              x={x - halfWidth}
              y={y - halfHeight}
              width={2 * halfWidth}
              height={2 * halfHeight}
              rx={12}
              fill={selected ? "var(--color-background-muted)" : "var(--color-background-surface)"}
              stroke={selected ? "var(--color-accent)" : "var(--color-border-emphasized)"}
              strokeWidth={selected ? 2.5 : 1.5}
            />
            <text
              x={x}
              y={y - 4}
              fontSize={compact ? 22 : 18}
              fontWeight={600}
              textLength={text.length > 14 ? 166 : undefined}
              lengthAdjust="spacingAndGlyphs"
              fill="var(--color-text-primary)"
            >
              {text}
            </text>
            <text
              x={x}
              y={y + (compact ? 25 : 20)}
              fontSize={compact ? 18 : 14}
              fill={errors ? "var(--color-text-error)" : "var(--color-text-secondary)"}
            >
              {detail}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
