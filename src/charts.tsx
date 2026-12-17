import type { HitMark } from "./playerMath";

export function Bars({
  title,
  rows,
  line,
  digits,
}: {
  title: string;
  rows: { label: string; value: number; mark: HitMark }[];
  line: number | null;
  digits: number;
}) {
  if (!rows.length) {
    return (
      <section className="chart-block">
        <h3>{title}</h3>
        <p className="note">No published games for this stat.</p>
      </section>
    );
  }
  const width = Math.max(300, rows.length * 40);
  const height = 168;
  const padL = 6;
  const padR = 6;
  const padT = 20;
  const padB = 34;
  const plotH = height - padT - padB;
  const max = Math.max(line ?? 0, ...rows.map((row) => row.value), 1) * 1.16;
  const slot = (width - padL - padR) / rows.length;
  const barW = Math.min(20, slot - 10);
  const yFor = (value: number) => padT + plotH - (value / max) * plotH;
  const lineY = line == null ? null : yFor(line);
  return (
    <section className="chart-block">
      <h3>{title}</h3>
      <div className="chart-scroll">
        <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={title} width={width} height={height}>
          {lineY != null && (
            <line className="line-mark" x1={padL} x2={width - padR} y1={lineY} y2={lineY} strokeDasharray="4 3" />
          )}
          {rows.map((row, index) => {
            const x = padL + index * slot + (slot - barW) / 2;
            const y = yFor(row.value);
            const barH = Math.max(2, padT + plotH - y);
            return (
              <g key={`${row.label}-${index}`}>
                <rect className={`bar-${row.mark}`} x={x} y={padT + plotH - barH} width={barW} height={barH} rx="3" />
                <text className="bar-value" x={x + barW / 2} y={Math.max(12, y - 4)} textAnchor="middle">
                  {row.value.toFixed(digits)}
                </text>
                <text className="bar-label" x={x + barW / 2} y={height - 12} textAnchor="middle">
                  {row.label}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
    </section>
  );
}
