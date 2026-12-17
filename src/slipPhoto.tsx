import { useState } from "react";
import { matchLegs, nameScore, parseSlipText, type SlipMatch } from "./matchSlip";
import { readSlipImage } from "./ocr";
import type { Pick } from "./types";

export function SlipPhoto({
  picks,
  onUse,
}: {
  picks: Pick[];
  onUse: (picks: Pick[]) => void;
}) {
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [rows, setRows] = useState<SlipMatch[] | null>(null);

  async function onFile(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    setStatus("Reading the screenshot on this phone. The image is not uploaded.");
    setRows(null);
    try {
      const text = await readSlipImage(file);
      const matched = matchLegs(parseSlipText(text), picks);
      if (!matched.length) {
        setStatus("No legs were readable. Try a tighter crop of the slip.");
      } else {
        setRows(matched);
        setStatus("");
      }
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "The screenshot could not be read.");
    } finally {
      setBusy(false);
    }
  }

  function choose(index: number, id: string) {
    setRows((current) => {
      if (!current) return current;
      const pick = picks.find((item) => item.id === id) ?? null;
      return current.map((row, rowIndex) =>
        rowIndex === index ? { ...row, pick, confidence: pick ? 1 : 0, reason: pick ? "Chosen by hand." : row.reason } : row,
      );
    });
  }

  const ready = (rows ?? []).map((row) => row.pick).filter((pick): pick is Pick => Boolean(pick));

  return (
    <div className="slip-photo">
      <label className="token">
        Slip screenshot
        <input
          type="file"
          accept="image/*"
          capture="environment"
          aria-label="Upload a sportsbook slip screenshot"
          disabled={busy}
          onChange={(event) => void onFile(event.target.files?.[0])}
        />
      </label>
      <p className="fine">OCR runs in this browser, and only after you choose a photo. Nothing is sent to a server.</p>
      {status && <p className="alert" role="status">{status}</p>}
      {rows && (
        <div className="confirm">
          <h3>Confirm legs</h3>
          <ol className="koat-order">
            {rows.map((row, index) => (
              <li key={`${row.leg.player}-${index}`}>
                <div>
                  <strong>{row.pick ? row.pick.player : "Unmatched"}</strong>
                  <p>
                    {row.leg.side ?? "?"} {row.leg.line ?? "?"} {row.leg.stat ?? "stat"} · {Math.round(row.confidence * 100)}%
                  </p>
                  <p>{row.reason}</p>
                  <select aria-label={`Fix leg ${index + 1}`} value={row.pick?.id ?? ""} onChange={(event) => choose(index, event.target.value)}>
                    <option value="">Leave unmatched</option>
                    {choices(picks, row).map((pick) => (
                      <option key={pick.id} value={pick.id}>
                        {pick.player} {pick.direction} {pick.lineDisplay} {pick.statLabel}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="nudge">
                  <button type="button" aria-label={`Remove leg ${index + 1}`} onClick={() => setRows((current) => current?.filter((_, rowIndex) => rowIndex !== index) ?? null)}>
                    ×
                  </button>
                </div>
              </li>
            ))}
          </ol>
          <button type="button" className="slip-btn on" disabled={ready.length === 0} onClick={() => onUse(ready)}>
            Add {ready.length} to Koat's Top 10
          </button>
        </div>
      )}
    </div>
  );
}

function choices(picks: Pick[], row: SlipMatch): Pick[] {
  return [...picks]
    .map((pick) => ({ pick, score: nameScore(row.leg.player, pick.player) }))
    .sort((a, b) => b.score - a.score)
    .slice(0, 8)
    .map((item) => item.pick);
}
