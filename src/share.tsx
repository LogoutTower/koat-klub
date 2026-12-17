import { useState } from "react";
import { pct, recordLine } from "./format";
import type { Pick, RecordBucket } from "./types";

export function ShareCard({
  title,
  date,
  rows,
  record,
}: {
  title: string;
  date: string;
  rows?: Pick[];
  record?: RecordBucket;
}) {
  const [note, setNote] = useState("");
  async function make(wide: boolean) {
    const canvas = document.createElement("canvas");
    canvas.width = wide ? 1200 : 1080;
    canvas.height = wide ? 675 : 1350;
    const context = canvas.getContext("2d");
    if (!context) return;
    paint(context, canvas.width, canvas.height, title, date, rows ?? [], record);
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
    if (!blob) return;
    const file = new File([blob], `${title.replace(/\s+/g, "-").toLowerCase()}.png`, { type: "image/png" });
    const share = navigator.share as ((data: { files?: File[]; title?: string }) => Promise<void>) | undefined;
    if (share && navigator.canShare?.({ files: [file] })) {
      try {
        await share({ files: [file], title: "Koat Klub" });
        setNote("Shared");
        return;
      } catch {
        /* download instead */
      }
    }
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = file.name;
    link.click();
    URL.revokeObjectURL(url);
    setNote("Downloaded");
  }
  return (
    <div className="share-row">
      <button type="button" className="ghost" onClick={() => void make(true)}>Share 1200×675</button>
      <button type="button" className="ghost" onClick={() => void make(false)}>Share 1080×1350</button>
      {note ? <span className="note">{note}</span> : null}
    </div>
  );
}

function paint(
  context: CanvasRenderingContext2D,
  width: number,
  height: number,
  title: string,
  date: string,
  rows: Pick[],
  record: RecordBucket | undefined,
) {
  context.fillStyle = "#060608";
  context.fillRect(0, 0, width, height);
  context.fillStyle = "#d4a44c";
  context.fillRect(0, 0, 10, height);
  context.fillStyle = "#f5e9c9";
  context.font = "700 42px Inter, sans-serif";
  context.fillText("Koat Klub", 48, 72);
  context.fillStyle = "#d4a44c";
  context.font = "600 28px Inter, sans-serif";
  context.fillText(title, 48, 118);
  context.fillStyle = "#9c8b6e";
  context.font = "500 22px Inter, sans-serif";
  context.fillText(date, 48, 156);
  let y = 210;
  if (record) {
    context.fillStyle = "#faf3e0";
    context.font = "700 64px Inter, sans-serif";
    context.fillText(recordLine(record), 48, y + 20);
    context.font = "500 28px Inter, sans-serif";
    context.fillStyle = "#7dcea0";
    context.fillText(record.hitRate == null ? "—" : pct(record.hitRate), 360, y + 20);
    y += 90;
  }
  rows.slice(0, 10).forEach((row, index) => {
    context.fillStyle = "#faf3e0";
    context.font = "600 26px Inter, sans-serif";
    const line = `${index + 1}. ${row.player}  ${row.direction} ${row.lineDisplay} ${row.statLabel}`;
    context.fillText(line.slice(0, 48), 48, y);
    context.fillStyle = "#d4a44c";
    context.font = "700 26px Inter, sans-serif";
    context.fillText(`Bot ${pct(row.prob)}`, width - 220, y);
    y += height > 1000 ? 88 : 42;
  });
  context.fillStyle = "#9c8b6e";
  context.font = "500 18px Inter, sans-serif";
  context.fillText("Research only. Not a sportsbook.", 48, height - 36);
}
