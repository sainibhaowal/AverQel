"use client";

import { memo, useEffect, useId, useMemo, useRef, useState } from "react";
import { Download, Eye, Pencil, Save } from "lucide-react";

type ElementRecord = Record<string, unknown> & {
  type: string;
  x?: number;
  y?: number;
  width?: number;
  height?: number;
};

type VisualSpec = {
  title?: string;
  subtitle?: string;
  width: number;
  height: number;
  elements: ElementRecord[];
};

type VisualSceneProps = {
  source: string;
  streaming?: boolean;
  onSourceChange?: (source: string) => Promise<boolean> | boolean;
};

const MAX_SOURCE_CHARS = 500_000;
const MAX_ELEMENTS = 240;
const MAX_DIMENSION = 2_400;
const ELEMENT_TYPES = new Set(["chart", "text", "metric", "shape", "connector"]);
const CHART_TYPES = new Set([
  "bar",
  "bar3d",
  "line",
  "area",
  "scatter",
  "donut",
  "pie",
  "radar",
  "gauge",
]);
const SHAPE_TYPES = new Set([
  "rect",
  "roundRect",
  "circle",
  "ellipse",
  "line",
  "path",
  "cube",
  "orb",
  "sphere",
]);
const PALETTE = ["#a78bfa", "#38bdf8", "#34d399", "#fbbf24", "#fb7185", "#818cf8"];

function finite(value: unknown, fallback: number): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function safeText(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value.slice(0, 500) : fallback;
}

function safeColor(value: unknown, fallback: string): string {
  if (typeof value !== "string") return fallback;
  const color = value.trim();
  return /^#(?:[\da-f]{3,4}|[\da-f]{6}|[\da-f]{8})$/i.test(color) ||
    /^(?:rgb|rgba|hsl|hsla)\([\d.%\s,/-]+\)$/i.test(color) ||
    /^(?:transparent|currentcolor|black|white|[a-z]{3,20})$/i.test(color)
    ? color
    : fallback;
}

function parseVisual(source: string): VisualSpec {
  if (source.length > MAX_SOURCE_CHARS)
    throw new Error("This visual is larger than DeepSpace allows.");
  const parsed: unknown = JSON.parse(source);
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error("A DeepSpace visual must be a JSON object.");
  }
  const spec = parsed as Record<string, unknown>;
  if (spec.format !== "deepspace.visual.v1")
    throw new Error("This DeepSpace visual format is not supported.");
  if (
    !Array.isArray(spec.elements) ||
    spec.elements.length === 0 ||
    spec.elements.length > MAX_ELEMENTS
  ) {
    throw new Error(`A visual needs 1–${MAX_ELEMENTS} drawing elements.`);
  }
  const width = finite(spec.width, 1200);
  const height = finite(spec.height, 700);
  if (width < 240 || width > MAX_DIMENSION || height < 160 || height > MAX_DIMENSION) {
    throw new Error(`Visual canvas dimensions must be between 240 and ${MAX_DIMENSION}px.`);
  }
  for (const element of spec.elements) {
    if (
      !element ||
      typeof element !== "object" ||
      Array.isArray(element) ||
      typeof element.type !== "string"
    ) {
      throw new Error("Each visual element needs a supported type.");
    }
    if (!ELEMENT_TYPES.has(element.type))
      throw new Error(`Unsupported DeepSpace visual element: ${element.type}.`);
    if (element.type === "chart") {
      const chart = safeText(element.chart, "bar").toLowerCase();
      if (!CHART_TYPES.has(chart)) throw new Error(`Unsupported native chart style: ${chart}.`);
      if (!Array.isArray(element.data) || element.data.length === 0 || element.data.length > 100) {
        throw new Error("Native charts need 1–100 inline data points.");
      }
      if (
        element.data.some((point: unknown) => {
          if (!point || typeof point !== "object") return true;
          const value = (point as Record<string, unknown>).value;
          return typeof value !== "number" || !Number.isFinite(value);
        })
      ) {
        throw new Error("Each native chart point needs a finite numeric value.");
      }
    }
    if (element.type === "shape" && !SHAPE_TYPES.has(safeText(element.shape, "roundRect"))) {
      throw new Error(`Unsupported DeepSpace shape: ${safeText(element.shape)}.`);
    }
    for (const key of ["x", "y", "width", "height"]) {
      const value = element[key];
      if (value !== undefined && (typeof value !== "number" || !Number.isFinite(value))) {
        throw new Error(`Visual element ${key} values must be finite numbers.`);
      }
      if (typeof value === "number" && Math.abs(value) > MAX_DIMENSION * 2) {
        throw new Error(`Visual element ${key} exceeds the drawing surface.`);
      }
      if (
        (key === "width" || key === "height") &&
        typeof value === "number" &&
        (value <= 0 || value > MAX_DIMENSION)
      ) {
        throw new Error(`Visual element ${key} must be between 1 and ${MAX_DIMENSION}px.`);
      }
    }
    if (element.type === "shape" && element.shape === "path" && typeof element.path !== "string") {
      throw new Error("Custom vector shapes need a path string.");
    }
  }
  return {
    title: safeText(spec.title),
    subtitle: safeText(spec.subtitle),
    width,
    height,
    elements: spec.elements as ElementRecord[],
  };
}

function pointsFor(
  element: ElementRecord,
): Array<{ label: string; value: number; color?: string; z?: number }> {
  if (!Array.isArray(element.data)) return [];
  return element.data.slice(0, 100).flatMap((point, index) => {
    if (!point || typeof point !== "object") return [];
    const item = point as Record<string, unknown>;
    const value = finite(item.value, NaN);
    if (!Number.isFinite(value)) return [];
    return [
      {
        label: safeText(item.label, `Item ${index + 1}`),
        value,
        color: typeof item.color === "string" ? item.color : undefined,
        z: finite(item.z, 7),
      },
    ];
  });
}

function polar(cx: number, cy: number, radius: number, angle: number) {
  return { x: cx + Math.cos(angle) * radius, y: cy + Math.sin(angle) * radius };
}

function arcPath(cx: number, cy: number, radius: number, start: number, end: number): string {
  const first = polar(cx, cy, radius, start);
  const last = polar(cx, cy, radius, end);
  const large = end - start > Math.PI ? 1 : 0;
  return `M ${first.x} ${first.y} A ${radius} ${radius} 0 ${large} 1 ${last.x} ${last.y}`;
}

function pieSlicePath(radius: number, start: number, end: number): string {
  const first = polar(0, 0, radius, start);
  const last = polar(0, 0, radius, end);
  const large = end - start > Math.PI ? 1 : 0;
  return `M 0 0 L ${first.x} ${first.y} A ${radius} ${radius} 0 ${large} 1 ${last.x} ${last.y} Z`;
}

function NativeChart({ element, paletteId }: { element: ElementRecord; paletteId: string }) {
  const x = finite(element.x, 0);
  const y = finite(element.y, 0);
  const width = Math.max(100, finite(element.width, 380));
  const height = Math.max(90, finite(element.height, 230));
  const data = pointsFor(element);
  const type = safeText(element.chart, "bar").toLowerCase();
  const title = safeText(element.title);
  const max = Math.max(1, ...data.map((point) => point.value));
  const min = Math.min(0, ...data.map((point) => point.value));
  const plotX = x + 24;
  const plotY = y + (title ? 48 : 24);
  const plotW = width - 44;
  const plotH = height - (title ? 76 : 48);
  const barW = plotW / Math.max(data.length, 1);
  const linePoints = data.map((point, index) => ({
    ...point,
    x: plotX + (data.length <= 1 ? plotW / 2 : (index / (data.length - 1)) * plotW),
    y: plotY + plotH - ((point.value - min) / Math.max(max - min, 1)) * plotH,
  }));
  const line = linePoints
    .map((point, index) => `${index ? "L" : "M"} ${point.x} ${point.y}`)
    .join(" ");
  const area = `${line} L ${plotX + plotW} ${plotY + plotH} L ${plotX} ${plotY + plotH} Z`;

  return (
    <g className="ds-visual-element" transform={`translate(${x} ${y})`}>
      <rect x={0} y={0} width={width} height={height} rx={24} className="ds-visual-panel" />
      <rect
        x={1}
        y={1}
        width={width - 2}
        height={height - 2}
        rx={23}
        fill="none"
        className="ds-visual-panel-edge"
      />
      {title ? (
        <text x={24} y={31} className="ds-visual-title">
          {title}
        </text>
      ) : null}
      <g transform={`translate(${-x} ${-y})`}>
        {type === "donut" || type === "pie" ? (
          <g transform={`translate(${x + width * 0.39} ${y + height * 0.55})`}>
            {(() => {
              let cursor = -Math.PI / 2;
              const total = data.reduce((sum, point) => sum + Math.max(0, point.value), 0) || 1;
              return data.map((point, index) => {
                const next = cursor + (Math.max(0, point.value) / total) * Math.PI * 2;
                const radius = Math.min(width, height) * 0.28;
                const d =
                  type === "pie"
                    ? pieSlicePath(radius, cursor, next - 0.025)
                    : arcPath(0, 0, radius, cursor, next - 0.025);
                const current = cursor;
                cursor = next;
                const labelPosition = polar(
                  0,
                  0,
                  Math.min(width, height) * 0.39,
                  (current + next) / 2,
                );
                return (
                  <g key={`${point.label}-${index}`}>
                    <path
                      d={d}
                      fill={
                        type === "pie"
                          ? safeColor(point.color, `url(#${paletteId}-${index % 6})`)
                          : "none"
                      }
                      stroke={
                        type === "donut"
                          ? safeColor(point.color, `url(#${paletteId}-${index % 6})`)
                          : "none"
                      }
                      strokeWidth={type === "donut" ? 24 : 0}
                      className="ds-visual-mark"
                    />
                    {type === "donut" ? (
                      <text
                        x={labelPosition.x}
                        y={labelPosition.y}
                        className="ds-visual-label"
                        textAnchor="middle"
                      >
                        {point.label}
                      </text>
                    ) : null}
                    <title>{`${point.label}: ${point.value}`}</title>
                  </g>
                );
              });
            })()}
            {type === "donut" ? (
              <text x={0} y={5} textAnchor="middle" className="ds-visual-value">
                {safeText(
                  element.centerLabel,
                  String(data.reduce((sum, point) => sum + point.value, 0)),
                )}
              </text>
            ) : null}
          </g>
        ) : type === "radar" ? (
          <g transform={`translate(${x + width / 2} ${y + height * 0.56})`}>
            {[0.35, 0.65, 1].map((scale) => (
              <polygon
                key={scale}
                points={data
                  .map((_, index) => {
                    const p = polar(
                      0,
                      0,
                      Math.min(width, height) * 0.34 * scale,
                      -Math.PI / 2 + (index / Math.max(data.length, 1)) * Math.PI * 2,
                    );
                    return `${p.x},${p.y}`;
                  })
                  .join(" ")}
                className="ds-visual-grid"
              />
            ))}
            {data.map((point, index) => {
              const angle = -Math.PI / 2 + (index / Math.max(data.length, 1)) * Math.PI * 2;
              const p = polar(
                0,
                0,
                (Math.min(width, height) * 0.34 * Math.max(0, point.value)) / max,
                angle,
              );
              const label = polar(0, 0, Math.min(width, height) * 0.41, angle);
              return (
                <g key={`${point.label}-${index}`}>
                  <line
                    x1={0}
                    y1={0}
                    x2={polar(0, 0, Math.min(width, height) * 0.34, angle).x}
                    y2={polar(0, 0, Math.min(width, height) * 0.34, angle).y}
                    className="ds-visual-grid"
                  />
                  <text x={label.x} y={label.y} textAnchor="middle" className="ds-visual-label">
                    {point.label}
                  </text>
                  <circle cx={p.x} cy={p.y} r={4} fill={safeColor(point.color, "#a78bfa")} />
                  <title>{`${point.label}: ${point.value}`}</title>
                </g>
              );
            })}
            <polygon
              points={data
                .map((point, index) => {
                  const p = polar(
                    0,
                    0,
                    (Math.min(width, height) * 0.34 * Math.max(0, point.value)) / max,
                    -Math.PI / 2 + (index / Math.max(data.length, 1)) * Math.PI * 2,
                  );
                  return `${p.x},${p.y}`;
                })
                .join(" ")}
              className="ds-visual-area"
            />
          </g>
        ) : type === "gauge" ? (
          <g transform={`translate(${x + width / 2} ${y + height * 0.76})`}>
            <path
              d={arcPath(0, 0, Math.min(width, height) * 0.34, Math.PI, Math.PI * 2)}
              className="ds-visual-grid"
              fill="none"
              strokeWidth={18}
            />
            <path
              d={arcPath(
                0,
                0,
                Math.min(width, height) * 0.34,
                Math.PI,
                Math.PI +
                  Math.PI *
                    Math.max(
                      0,
                      Math.min(
                        1,
                        finite(element.value, data[0]?.value ?? 0) /
                          Math.max(1, finite(element.max, 100)),
                      ),
                    ),
              )}
              className="ds-visual-gauge"
              fill="none"
              strokeWidth={18}
              strokeLinecap="round"
            />
            <text x={0} y={-8} textAnchor="middle" className="ds-visual-value">
              {Math.round(finite(element.value, data[0]?.value ?? 0))}
              {safeText(element.suffix, "%")}
            </text>
            <text x={0} y={17} textAnchor="middle" className="ds-visual-label">
              {safeText(element.caption, title)}
            </text>
          </g>
        ) : type === "scatter" ? (
          <g>
            {[0, 0.33, 0.66, 1].map((fraction) => (
              <line
                key={fraction}
                x1={plotX}
                y1={plotY + plotH * fraction}
                x2={plotX + plotW}
                y2={plotY + plotH * fraction}
                className="ds-visual-grid"
              />
            ))}
            {linePoints.map((point, index) => (
              <circle
                key={`${point.label}-${index}`}
                cx={point.x}
                cy={point.y}
                r={Math.max(5, Math.min(13, finite(point.z, 7)))}
                fill={safeColor(point.color, `url(#${paletteId}-${index % 6})`)}
                className="ds-visual-mark"
              >
                <title>{`${point.label}: ${point.value}`}</title>
              </circle>
            ))}
          </g>
        ) : type === "line" || type === "area" ? (
          <g>
            {[0, 0.33, 0.66, 1].map((fraction) => (
              <line
                key={fraction}
                x1={plotX}
                y1={plotY + plotH * fraction}
                x2={plotX + plotW}
                y2={plotY + plotH * fraction}
                className="ds-visual-grid"
              />
            ))}
            {type === "area" ? (
              <path d={area} fill={`url(#${paletteId}-area)`} className="ds-visual-mark" />
            ) : null}
            <path d={line} className="ds-visual-line" />
            {linePoints.map((point, index) => (
              <g key={`${point.label}-${index}`}>
                <circle cx={point.x} cy={point.y} r={5} className="ds-visual-point" />
                <title>{`${point.label}: ${point.value}`}</title>
              </g>
            ))}
          </g>
        ) : (
          <g>
            {[0, 0.33, 0.66, 1].map((fraction) => (
              <line
                key={fraction}
                x1={plotX}
                y1={plotY + plotH * fraction}
                x2={plotX + plotW}
                y2={plotY + plotH * fraction}
                className="ds-visual-grid"
              />
            ))}
            {data.map((point, index) => {
              const barHeight = Math.max(
                2,
                ((point.value - min) / Math.max(max - min, 1)) * (plotH - 12),
              );
              const bx = plotX + index * barW + barW * 0.19;
              const bw = barW * 0.62;
              const by = plotY + plotH - barHeight;
              if (type === "bar3d") {
                const depth = Math.min(15, bw * 0.22);
                const barColor = safeColor(point.color, `url(#${paletteId}-${index % 6})`);
                return (
                  <g key={`${point.label}-${index}`}>
                    <polygon
                      points={`${bx},${by} ${bx + depth},${by - depth} ${bx + bw + depth},${by - depth} ${bx + bw},${by}`}
                      fill={barColor}
                      opacity=".8"
                    />
                    <polygon
                      points={`${bx + bw},${by} ${bx + bw + depth},${by - depth} ${bx + bw + depth},${plotY + plotH - depth} ${bx + bw},${plotY + plotH}`}
                      fill="#312e81"
                      opacity=".78"
                    />
                    <rect
                      x={bx}
                      y={by}
                      width={bw}
                      height={barHeight}
                      rx={Math.min(10, bw / 4)}
                      fill={barColor}
                      className="ds-visual-mark"
                    />
                    <text
                      x={bx + bw / 2}
                      y={plotY + plotH + 19}
                      textAnchor="middle"
                      className="ds-visual-label"
                    >
                      {point.label}
                    </text>
                    <title>{`${point.label}: ${point.value}`}</title>
                  </g>
                );
              }
              return (
                <g key={`${point.label}-${index}`}>
                  <rect
                    x={bx}
                    y={by}
                    width={bw}
                    height={barHeight}
                    rx={Math.min(12, bw / 3)}
                    fill={safeColor(point.color, `url(#${paletteId}-${index % 6})`)}
                    className="ds-visual-mark"
                  />
                  <text
                    x={bx + bw / 2}
                    y={plotY + plotH + 19}
                    textAnchor="middle"
                    className="ds-visual-label"
                  >
                    {point.label}
                  </text>
                  <title>{`${point.label}: ${point.value}`}</title>
                </g>
              );
            })}
          </g>
        )}
      </g>
    </g>
  );
}

function NativeElement({
  element,
  index,
  paletteId,
}: {
  element: ElementRecord;
  index: number;
  paletteId: string;
}) {
  const x = finite(element.x, 0);
  const y = finite(element.y, 0);
  const width = finite(element.width, 160);
  const height = finite(element.height, 80);
  const color = safeColor(element.color, PALETTE[index % PALETTE.length]!);
  const text = safeText(element.text);
  const title = safeText(element.title);
  const style = safeText(element.style).toLowerCase();
  const rotate = finite(element.rotate, 0);
  const transform = `translate(${x} ${y}) rotate(${rotate} ${width / 2} ${height / 2})`;

  if (element.type === "chart") return null;
  if (element.type === "text" || element.type === "metric") {
    const label = safeText(element.label);
    const value = safeText(element.value);
    return (
      <g transform={transform} className="ds-visual-element">
        {style === "card" || element.type === "metric" ? (
          <>
            <rect width={width} height={height} rx={22} className="ds-visual-panel" />
            <rect x={0} y={0} width={4} height={height} rx={2} fill={color} />
          </>
        ) : null}
        {title ? (
          <text x={16} y={24} className="ds-visual-title">
            {title}
          </text>
        ) : null}
        {label ? (
          <text x={16} y={title ? 47 : 24} className="ds-visual-label">
            {label}
          </text>
        ) : null}
        {value ? (
          <text x={16} y={height - 14} className="ds-visual-value">
            {value}
          </text>
        ) : text ? (
          <text x={16} y={Math.min(height - 8, 48)} className="ds-visual-copy">
            {text}
          </text>
        ) : null}
      </g>
    );
  }
  if (element.type === "shape") {
    const shape = safeText(element.shape, "roundRect");
    if (shape === "line")
      return (
        <line
          x1={x}
          y1={y}
          x2={finite(element.x2, x + width)}
          y2={finite(element.y2, y + height)}
          stroke={color}
          strokeWidth={finite(element.strokeWidth, 3)}
          className="ds-visual-line"
        />
      );
    if (shape === "cube") {
      const d = Math.min(24, width * 0.22, height * 0.22);
      return (
        <g transform={transform} className="ds-visual-element">
          <polygon
            points={`0,${d} ${d},0 ${width},0 ${width - d},${d}`}
            fill={safeColor(element.topColor, "#c4b5fd")}
          />
          <polygon
            points={`${width - d},${d} ${width},0 ${width},${height - d} ${width - d},${height}`}
            fill={safeColor(element.sideColor, "#5b21b6")}
          />
          <rect x={0} y={d} width={width - d} height={height - d} rx={4} fill={color} />
        </g>
      );
    }
    if (shape === "orb" || shape === "sphere")
      return (
        <circle
          cx={x + width / 2}
          cy={y + height / 2}
          r={Math.min(width, height) / 2}
          fill={`url(#${paletteId}-orb-${index % 6})`}
          className="ds-visual-orb"
        />
      );
    if (shape === "circle" || shape === "ellipse")
      return (
        <ellipse
          cx={x + width / 2}
          cy={y + height / 2}
          rx={width / 2}
          ry={height / 2}
          fill={color}
          className="ds-visual-mark"
        />
      );
    if (shape === "path" && typeof element.path === "string")
      return (
        <path
          d={element.path.slice(0, 5000)}
          transform={transform}
          fill={safeColor(element.fill, "none")}
          stroke={safeColor(element.stroke, color)}
          strokeWidth={finite(element.strokeWidth, 3)}
          strokeLinecap="round"
          strokeLinejoin="round"
          className="ds-visual-line"
        />
      );
    return (
      <rect
        x={x}
        y={y}
        width={width}
        height={height}
        rx={shape === "rect" ? 4 : finite(element.radius, 22)}
        fill={color}
        opacity={finite(element.opacity, 1)}
        className="ds-visual-mark"
      />
    );
  }
  if (element.type === "connector") {
    const x2 = finite(element.x2, x + width);
    const y2 = finite(element.y2, y + height);
    return (
      <g>
        <path
          d={`M ${x} ${y} C ${x + (x2 - x) * 0.48} ${y}, ${x + (x2 - x) * 0.52} ${y2}, ${x2} ${y2}`}
          className="ds-visual-connector"
          markerEnd={`url(#${paletteId}-arrow)`}
        />
        {text ? (
          <text
            x={(x + x2) / 2}
            y={(y + y2) / 2 - 8}
            textAnchor="middle"
            className="ds-visual-label"
          >
            {text}
          </text>
        ) : null}
      </g>
    );
  }
  return null;
}

const VisualScene = memo(function VisualScene({
  source,
  streaming = false,
  onSourceChange,
}: VisualSceneProps) {
  const visualId = useId().replace(/:/g, "");
  const svgRef = useRef<SVGSVGElement>(null);
  const [mode, setMode] = useState<"preview" | "source">("preview");
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(source);
  const [activeSource, setActiveSource] = useState(source);
  const lastSource = useRef(source);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    if (lastSource.current === source) return;
    lastSource.current = source;
    setActiveSource(source);
    setDraft(source);
  }, [source]);
  const spec = useMemo(() => {
    try {
      return parseVisual(activeSource);
    } catch {
      return null;
    }
  }, [activeSource]);

  const serializeSvg = () => {
    const node = svgRef.current;
    if (!node) return null;
    const copy = node.cloneNode(true) as SVGSVGElement;
    copy.setAttribute("xmlns", "http://www.w3.org/2000/svg");
    const originalNodes = [node, ...Array.from(node.querySelectorAll("*"))];
    const copiedNodes = [copy, ...Array.from(copy.querySelectorAll("*"))];
    const styleProperties = [
      "fill",
      "stroke",
      "stroke-width",
      "stroke-linecap",
      "stroke-linejoin",
      "opacity",
      "font-family",
      "font-size",
      "font-weight",
      "text-anchor",
      "filter",
    ];
    originalNodes.forEach((original, index) => {
      const target = copiedNodes[index];
      if (!target || !(original instanceof Element)) return;
      const computed = window.getComputedStyle(original);
      const inline = styleProperties
        .map((property) => {
          const value = computed.getPropertyValue(property);
          return value && value !== "normal" ? `${property}:${value}` : "";
        })
        .filter(Boolean)
        .join(";");
      if (inline) target.setAttribute("style", inline);
    });
    return new XMLSerializer().serializeToString(copy);
  };

  const save = async () => {
    setError(null);
    try {
      parseVisual(draft);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The visual specification is invalid.");
      return;
    }
    if (!onSourceChange) {
      setActiveSource(draft);
      setEditing(false);
      setMode("preview");
      return;
    }
    setSaving(true);
    try {
      if (!(await onSourceChange(draft))) throw new Error("DeepSpace could not save this visual.");
      setActiveSource(draft);
      setDraft(draft);
      setEditing(false);
      setMode("preview");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "DeepSpace could not save this visual.");
    } finally {
      setSaving(false);
    }
  };

  const exportSvg = () => {
    const serialized = serializeSvg();
    if (!serialized) return;
    const blob = new Blob([serialized], { type: "image/svg+xml;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "deepspace-visual.svg";
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const exportJson = () => {
    const url = URL.createObjectURL(
      new Blob([activeSource], { type: "application/json;charset=utf-8" }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = "deepspace-visual.json";
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const exportPng = async () => {
    const node = svgRef.current;
    if (!node) return;
    try {
      const serialized = serializeSvg();
      if (!serialized) return;
      const sourceUrl = URL.createObjectURL(
        new Blob([serialized], { type: "image/svg+xml;charset=utf-8" }),
      );
      try {
        const image = new Image();
        image.src = sourceUrl;
        await image.decode();
        const canvas = document.createElement("canvas");
        canvas.width = spec?.width ?? 1200;
        canvas.height = spec?.height ?? 700;
        const context = canvas.getContext("2d");
        if (!context) throw new Error("PNG export is unavailable in this browser.");
        context.drawImage(image, 0, 0, canvas.width, canvas.height);
        const blob = await new Promise<Blob | null>((resolve) =>
          canvas.toBlob(resolve, "image/png"),
        );
        if (!blob) throw new Error("DeepSpace could not create the PNG export.");
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = "deepspace-visual.png";
        link.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      } finally {
        URL.revokeObjectURL(sourceUrl);
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "DeepSpace could not export this PNG.");
    }
  };

  return (
    <section className="deepspace-native-visual border-glass-border bg-surface-1/85 my-4 overflow-hidden rounded-[26px] border shadow-[0_24px_70px_rgba(35,25,90,0.12)] dark:bg-[#10111a]">
      <header className="border-glass-border/70 flex flex-wrap items-center justify-between gap-2 border-b px-4 py-3">
        <div>
          <p className="text-primary text-[10px] font-bold tracking-[0.2em] uppercase">
            DeepSpace visual
          </p>
          {spec?.title ? (
            <p className="text-foreground mt-0.5 text-sm font-semibold">{spec.title}</p>
          ) : null}
        </div>
        <div className="flex flex-wrap gap-1.5">
          <button
            type="button"
            className="ds-visual-button"
            onClick={() => {
              setMode("preview");
              setEditing(false);
            }}
          >
            <Eye size={13} /> View
          </button>
          <button type="button" className="ds-visual-button" onClick={() => setMode("source")}>
            <Pencil size={13} /> Customize
          </button>
          {mode === "source" && editing ? (
            <button
              type="button"
              className="ds-visual-button ds-visual-button-primary"
              disabled={saving}
              onClick={() => void save()}
            >
              <Save size={13} /> {saving ? "Saving…" : onSourceChange ? "Save visual" : "Apply"}
            </button>
          ) : null}
          {mode === "source" && !editing ? (
            <button
              type="button"
              className="ds-visual-button"
              onClick={() => {
                setDraft(activeSource);
                setEditing(true);
              }}
            >
              Edit design
            </button>
          ) : null}
          {mode === "preview" ? (
            <>
              <button type="button" className="ds-visual-button" onClick={exportJson}>
                <Download size={13} /> JSON
              </button>
              <button type="button" className="ds-visual-button" onClick={exportSvg}>
                <Download size={13} /> SVG
              </button>
              <button type="button" className="ds-visual-button" onClick={() => void exportPng()}>
                <Download size={13} /> PNG
              </button>
            </>
          ) : null}
        </div>
      </header>
      {mode === "source" ? (
        <textarea
          aria-label="Customize DeepSpace visual"
          value={editing ? draft : activeSource}
          onChange={(event) => setDraft(event.target.value)}
          readOnly={!editing}
          className="text-foreground min-h-72 w-full resize-y bg-transparent p-4 font-mono text-xs leading-5 outline-none read-only:opacity-70"
        />
      ) : (
        <div className="ds-visual-stage">
          {spec ? (
            <svg
              ref={svgRef}
              viewBox={`0 0 ${spec.width} ${spec.height}`}
              role="img"
              aria-label={spec.title || "DeepSpace visual"}
              className="ds-visual-canvas"
            >
              <defs>
                <style>{`.ds-visual-background{fill:#151523}.ds-visual-panel{fill:rgba(255,255,255,.035);stroke:rgba(255,255,255,.10);stroke-width:1}.ds-visual-panel-edge{stroke:rgba(255,255,255,.035)}.ds-visual-heading,.ds-visual-title,.ds-visual-value,.ds-visual-copy{fill:#f4f3ff;font-family:Inter,ui-sans-serif,system-ui,sans-serif}.ds-visual-heading{font-size:25px;font-weight:700}.ds-visual-title{font-size:15px;font-weight:650}.ds-visual-value{font-size:25px;font-weight:750}.ds-visual-copy{font-size:14px}.ds-visual-subtitle,.ds-visual-label{fill:#b5b4c8;font-family:Inter,ui-sans-serif,system-ui,sans-serif}.ds-visual-subtitle{font-size:13px}.ds-visual-label{font-size:11px}.ds-visual-grid{fill:none;stroke:rgba(185,180,220,.16);stroke-width:1}.ds-visual-line,.ds-visual-gauge{fill:none;stroke:#a78bfa;stroke-width:3;stroke-linecap:round;stroke-linejoin:round}.ds-visual-point{fill:#f7f5ff;stroke:#a78bfa;stroke-width:3}.ds-visual-area{fill:rgba(167,139,250,.2);stroke:#a78bfa;stroke-width:2}.ds-visual-glow{filter:blur(20px)}.ds-visual-connector{fill:none;stroke:#8b7cf6;stroke-width:2;stroke-dasharray:6 6}.ds-visual-mark{transition:opacity .25s ease,filter .25s ease}.ds-visual-mark:hover{filter:brightness(1.18);opacity:.92}`}</style>
                {PALETTE.map((color, index) => (
                  <linearGradient
                    key={color}
                    id={`${visualId}-${index}`}
                    x1="0"
                    y1="1"
                    x2="1"
                    y2="0"
                  >
                    <stop offset="0%" stopColor={color} />
                    <stop offset="100%" stopColor={PALETTE[(index + 2) % PALETTE.length]} />
                  </linearGradient>
                ))}
                <linearGradient id={`${visualId}-area`} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#a78bfa" stopOpacity=".42" />
                  <stop offset="100%" stopColor="#38bdf8" stopOpacity=".02" />
                </linearGradient>
                {PALETTE.map((color, index) => (
                  <radialGradient
                    key={`orb-${color}`}
                    id={`${visualId}-orb-${index}`}
                    cx="30%"
                    cy="25%"
                  >
                    <stop offset="0%" stopColor="#fff" />
                    <stop offset="24%" stopColor={color} />
                    <stop offset="100%" stopColor="#312e81" />
                  </radialGradient>
                ))}
                <marker
                  id={`${visualId}-arrow`}
                  markerWidth="10"
                  markerHeight="10"
                  refX="8"
                  refY="5"
                  orient="auto"
                >
                  <path d="M 0 0 L 10 5 L 0 10 z" fill="#8b7cf6" />
                </marker>
              </defs>
              <rect
                width={spec.width}
                height={spec.height}
                rx="30"
                className="ds-visual-background"
              />
              <ellipse
                cx={spec.width * 0.82}
                cy={spec.height * 0.08}
                rx={spec.width * 0.28}
                ry={spec.height * 0.24}
                fill="#7967ff"
                opacity=".08"
                className="ds-visual-glow"
              />
              {spec.title ? (
                <text x="38" y="48" className="ds-visual-heading">
                  {spec.title}
                </text>
              ) : null}
              {spec.subtitle ? (
                <text x="40" y="74" className="ds-visual-subtitle">
                  {spec.subtitle}
                </text>
              ) : null}
              <g className={streaming ? "" : "ds-visual-enter"}>
                {spec.elements.map((element, index) =>
                  element.type === "chart" ? (
                    <NativeChart key={index} element={element} paletteId={visualId} />
                  ) : (
                    <NativeElement
                      key={index}
                      element={element}
                      index={index}
                      paletteId={visualId}
                    />
                  ),
                )}
              </g>
            </svg>
          ) : (
            <div role="alert" className="p-8 text-sm text-rose-600">
              {error || "This DeepSpace visual specification is invalid."}
            </div>
          )}
        </div>
      )}
      {error ? (
        <p
          role="alert"
          className="border-t border-rose-500/20 px-4 py-2 text-xs text-rose-700 dark:text-rose-200"
        >
          {error}
        </p>
      ) : null}
    </section>
  );
});

export default VisualScene;
