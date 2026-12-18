import { useEffect, useMemo, useState } from "react";
import { PropCard } from "./components";
import { TopFive } from "./leaders";
import { copyText, oddsLabel } from "./format";
import { applyBookLine } from "./slip";
import { SlipPhoto } from "./slipPhoto";
import { forgetToken, publishKoatFile, readToken, saveToken } from "./publish";
import type { KoatEntry, KoatFile, LeaderGroup, Pick } from "./types";

export const DRAFT_KEY = "koat-klub-koat-draft-v1";

export function togglePin(current: KoatFile, pick: Pick, slateDate: string): { file: KoatFile; notice: string } {
  const exists = current.picks.some((entry) => entry.id === pick.id);
  if (!exists && current.picks.length >= 10) return { file: current, notice: "Koat's list holds 10." };
  const picksNext = exists
    ? current.picks.filter((entry) => entry.id !== pick.id)
    : [...current.picks, { rank: current.picks.length + 1, id: pick.id, note: "", pick }];
  return {
    notice: "",
    file: {
      ...current,
      date: slateDate,
      picks: picksNext.map((entry, index) => ({ ...entry, rank: index + 1 })),
    },
  };
}

export function TopTen({
  slateDate,
  picks,
  published,
  draft,
  onDraft,
  koatMode,
  openId,
  slipIds,
  onToggleOpen,
  onToggleSlip,
  onPublished,
  pool,
  onOpenPlayer,
  bookLines,
  leaders,
}: {
  slateDate: string;
  picks: Pick[];
  published: KoatFile | null;
  draft: KoatFile;
  onDraft: (file: KoatFile) => void;
  koatMode: boolean;
  openId: string | null;
  slipIds: string[];
  onToggleOpen: (id: string) => void;
  onToggleSlip: (pick: Pick) => void;
  onPublished: (file: KoatFile) => void;
  pool?: Pick[];
  onOpenPlayer?: (pick: Pick) => void;
  bookLines?: Record<string, Partial<Pick>>;
  leaders?: LeaderGroup[];
}) {
  const [side, setSide] = useState<"bot" | "koat" | "leaders">("bot");
  const [preview, setPreview] = useState(false);
  const [token, setToken] = useState("");
  const [tokenSaved, setTokenSaved] = useState(false);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [finder, setFinder] = useState("");

  useEffect(() => {
    setTokenSaved(Boolean(readToken()));
  }, []);

  const bot = useMemo(
    () => picks.filter((pick) => typeof pick.botRank === "number" && onSlateDay(pick)).sort((a, b) => (a.botRank ?? 0) - (b.botRank ?? 0)),
    [picks, slateDate],
  );
  const editing = koatMode && !preview;
  const publicFile = preview ? draft : published;
  const publishedToday = Boolean(publicFile && publicFile.date === slateDate && publicFile.picks.length);

  function pin(pick: Pick) {
    const next = togglePin(draft, pick, slateDate);
    onDraft(next.file);
    setStatus(next.notice);
    setSide("koat");
  }

  function move(index: number, direction: -1 | 1) {
    const next = draft.picks.slice();
    const target = index + direction;
    if (target < 0 || target >= next.length) return;
    const [row] = next.splice(index, 1);
    next.splice(target, 0, row);
    onDraft({ ...draft, picks: next.map((entry, rank) => ({ ...entry, rank: rank + 1 })) });
  }

  function setNote(id: string, note: string) {
    onDraft({
      ...draft,
      picks: draft.picks.map((entry) => (entry.id === id ? { ...entry, note } : entry)),
    });
  }

  function onSlateDay(pick: Pick): boolean {
    if (!slateDate) return true;
    const start = new Date(pick.startTimeUtc);
    if (Number.isNaN(start.getTime())) return pick.slateDate === slateDate;
    const ct = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Chicago", year: "numeric", month: "2-digit", day: "2-digit" }).format(start);
    return ct === slateDate;
  }

  function toggleSport(sport: "NBA" | "NHL" | "NFL" | "CFB") {
    const has = draft.sports.includes(sport);
    const sports = has ? draft.sports.filter((item) => item !== sport) : [...draft.sports, sport];
    const nextSports = sports.length ? sports : draft.sports;
    onDraft({
      ...draft,
      sports: nextSports,
      picks: draft.picks
        .filter((entry) => nextSports.includes(entry.pick.sport))
        .map((entry, index) => ({ ...entry, rank: index + 1 })),
    });
  }

  async function publish() {
    const payload: KoatFile = {
      ...draft,
      date: slateDate,
      updatedAt: new Date().toISOString(),
      updatedAtCt: new Intl.DateTimeFormat("en-US", {
        timeZone: "America/Chicago",
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
        timeZoneName: "short",
      }).format(new Date()),
    };
    setBusy(true);
    setStatus("");
    try {
      await publishKoatFile(payload, readToken());
      onDraft(payload);
      onPublished(payload);
      setStatus("Published. The site rebuilds from that push.");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Publish failed.");
    } finally {
      setBusy(false);
    }
  }

  const needle = finder.trim().toLowerCase();
  const found = picks.filter((pick) => {
    if (!draft.sports.includes(pick.sport)) return false;
    if (!needle) return true;
    return `${pick.player} ${pick.team} ${pick.statLabel}`.toLowerCase().includes(needle);
  });

  return (
    <section>
      <div className="segment three" role="tablist" aria-label="Top lists">
        <button type="button" role="tab" aria-selected={side === "bot"} onClick={() => setSide("bot")}>
          Bot's 10
        </button>
        <button type="button" role="tab" aria-selected={side === "koat"} onClick={() => setSide("koat")}>
          Koat's 10
        </button>
        <button type="button" role="tab" aria-selected={side === "leaders"} aria-label="Top 5 by stat" onClick={() => setSide("leaders")}>
          Top 5
        </button>
      </div>
      {side === "leaders" && onOpenPlayer && (
        <>
          <p className="note">Highest model projection in each category. Anytime TD is ranked by the model's score probability. No extra book request.</p>
          <TopFive groups={leaders ?? []} slipIds={slipIds} onOpen={onOpenPlayer} onSlip={onToggleSlip} />
        </>
      )}
      {side === "bot" && (
        <div className="list">
          {bot.length === 0 && (
            <div className="empty">
              <strong>No ranked plays</strong>
              <p>The bot list fills when today's board has qualified picks.</p>
            </div>
          )}
          {bot.map((pick) => (
            <PropCard
              key={pick.id}
              pick={pick}
              rank={pick.botRank}
              why={pick.botRank && pick.botRank <= 5 ? pick.whyTop5 : undefined}
              open={openId === pick.id}
              inSlip={slipIds.includes(pick.id)}
              onToggleOpen={() => onToggleOpen(pick.id)}
              onToggleSlip={onToggleSlip}
              pinned={draft.picks.some((entry) => entry.id === pick.id)}
              onPin={editing ? () => pin(pick) : undefined}
              onOpenPlayer={onOpenPlayer ? () => onOpenPlayer(pick) : undefined}
            />
          ))}
        </div>
      )}
      {side === "koat" && editing && (
        <div className="koat-editor">
          <p className="note">Choose the sports and pin up to 10 plays. Notes on the first five publish with the card.</p>
          <button
            type="button"
            className="slip-btn on"
            onClick={() => {
              const chosen = bot.filter((pick) => draft.sports.includes(pick.sport)).slice(0, 10);
              onDraft({
                ...draft,
                date: slateDate,
                picks: chosen.map((pick, index) => ({ rank: index + 1, id: pick.id, note: "", pick })),
              });
              setStatus(chosen.length ? `Loaded ${chosen.length} from Bot's Top 10. Edit, then publish.` : "Bot's Top 10 is empty.");
            }}
          >
            Fill from Bot's Top 10
          </button>
          <SlipPhoto
            picks={pool ?? picks}
            onUse={(selected) => {
              const room = selected.filter((pick) => !draft.picks.some((entry) => entry.id === pick.id));
              const next = [...draft.picks];
              for (const pick of room) {
                if (next.length >= 10) break;
                next.push({ rank: next.length + 1, id: pick.id, note: "", pick });
              }
              onDraft({
                ...draft,
                date: slateDate,
                picks: next.map((entry, index) => ({ ...entry, rank: index + 1 })),
              });
              setStatus(next.length ? "Slip legs are in Koat's list. Remove any you do not want, then publish." : "No matched legs to add.");
            }}
          />
          <div className="presets">
            {(["NBA", "NHL", "NFL", "CFB"] as const).map((sport) => (
              <button key={sport} type="button" aria-pressed={draft.sports.includes(sport)} onClick={() => toggleSport(sport)}>
                {sport}
              </button>
            ))}
          </div>
          <input className="search" value={finder} placeholder="Find a play to pin" aria-label="Find a play to pin" onChange={(event) => setFinder(event.target.value)} />
          <div className="finder">
            {found.slice(0, 8).map((pick) => (
              <button key={pick.id} type="button" onClick={() => pin(pick)}>
                {draft.picks.some((entry) => entry.id === pick.id) ? "Remove" : "Pin"} {pick.player} {pick.direction} {pick.lineDisplay} {pick.statLabel}
              </button>
            ))}
          </div>
          <ol className="koat-order">
            {draft.picks.map((entry, index) => (
              <li key={entry.id}>
                <div>
                  <strong>#{entry.rank} {entry.pick.player}</strong>
                  <p>{entry.pick.direction} {entry.pick.lineDisplay} {entry.pick.statLabel} · {oddsLabel(entry.pick)}</p>
                  {entry.rank <= 5 && (
                    <textarea
                      value={entry.note}
                      maxLength={280}
                      placeholder="Why this is in the top 5"
                      aria-label={`Reasoning for ${entry.pick.player}`}
                      onChange={(event) => setNote(entry.id, event.target.value)}
                    />
                  )}
                </div>
                <div className="nudge">
                  <button type="button" aria-label={`Move ${entry.pick.player} up`} onClick={() => move(index, -1)}>↑</button>
                  <button type="button" aria-label={`Move ${entry.pick.player} down`} onClick={() => move(index, 1)}>↓</button>
                </div>
              </li>
            ))}
          </ol>
          <label className="token">
            GitHub token
            <input
              type="password"
              autoComplete="off"
              placeholder={tokenSaved ? "Saved on this phone" : "Paste once"}
              value={token}
              onChange={(event) => setToken(event.target.value)}
            />
          </label>
          <div className="card-actions">
            <button
              type="button"
              className="slip-btn on"
              onClick={() => {
                if (token.trim()) {
                  saveToken(token);
                  setToken("");
                  setTokenSaved(true);
                  setStatus("Token saved in this browser only.");
                }
              }}
            >
              Save token
            </button>
            <button type="button" className="ghost" onClick={() => { forgetToken(); setTokenSaved(false); setStatus("Token removed from this phone."); }}>
              Forget token
            </button>
          </div>
          <p className="fine">The token needs contents write on LogoutTower/koat-klub. It is not stored in the repo.</p>
          <div className="card-actions">
            <button type="button" className="slip-btn on" disabled={busy || draft.picks.length === 0} onClick={() => void publish()}>
              {busy ? "Publishing" : "Publish Koat's Top 10"}
            </button>
            <button type="button" className="ghost" disabled={draft.picks.length === 0} onClick={() => void copyText(koatText(draft, slateDate)).then((ok) => setStatus(ok ? "Copied." : "Copy failed."))}>
              Copy Koat's Top 10
            </button>
            <button type="button" className="ghost" onClick={() => setPreview(true)}>
              Preview as public
            </button>
          </div>
          {status && <p className="alert" role="status">{status}</p>}
        </div>
      )}
      {side === "koat" && !editing && (
        <div>
          {koatMode && (
            <button type="button" className="ghost back-edit" onClick={() => setPreview(false)}>
              Back to editor
            </button>
          )}
          {!publishedToday || !publicFile ? (
            <div className="empty">
              <strong>Koat's Top 10 for today drops soon</strong>
              <p>Check Bot's Top 10 in the meantime.</p>
            </div>
          ) : (
            <KoatPublic
              file={publicFile}
              bookLines={bookLines}
              openId={openId}
              slipIds={slipIds}
              onToggleOpen={onToggleOpen}
              onToggleSlip={onToggleSlip}
              onOpenPlayer={onOpenPlayer}
            />
          )}
        </div>
      )}
    </section>
  );
}

function KoatPublic({
  file,
  bookLines,
  openId,
  slipIds,
  onToggleOpen,
  onToggleSlip,
  onOpenPlayer,
}: {
  file: KoatFile;
  bookLines?: Record<string, Partial<Pick>>;
  openId: string | null;
  slipIds: string[];
  onToggleOpen: (id: string) => void;
  onToggleSlip: (pick: Pick) => void;
  onOpenPlayer?: (pick: Pick) => void;
}) {
  return (
    <div className="list">
      <p className="note">
        {file.sports.join(" + ")}
        {file.updatedAtCt ? ` · ${file.updatedAtCt}` : ""}
      </p>
      {file.picks.map((entry) => {
        const pick = applyBookLine(entry.pick, bookLines?.[entry.pick?.id ?? entry.id]);
        return (
        <PropCard
          key={entry.id}
          pick={pick}
          rank={entry.rank}
          note={entry.rank <= 5 ? entry.note : ""}
          open={openId === entry.id}
          inSlip={slipIds.includes(entry.id)}
          onToggleOpen={() => onToggleOpen(entry.id)}
          onToggleSlip={onToggleSlip}
          onOpenPlayer={onOpenPlayer ? () => onOpenPlayer(pick) : undefined}
        />
        );
      })}
    </div>
  );
}

function koatText(file: KoatFile, slateDate: string): string {
  const lines = ["KOAT KLUB · Koat's Top 10", slateDate, file.sports.join(" + "), ""];
  file.picks.forEach((entry: KoatEntry) => {
    lines.push(`${entry.rank}) ${entry.pick.player} ${entry.pick.direction} ${entry.pick.lineDisplay} ${entry.pick.statLabel} · ${oddsLabel(entry.pick)}`);
    lines.push(`   ${entry.pick.matchup} · ${entry.pick.startTimeCt}`);
    if (entry.rank <= 5 && entry.note.trim()) lines.push(`   ${entry.note.trim()}`);
  });
  lines.push("", "Research only. Not a sportsbook.");
  return lines.join("\n");
}

export function readDraft(slateDate: string): KoatFile {
  const empty: KoatFile = { date: slateDate, sports: ["NBA", "NHL", "NFL", "CFB"], updatedAt: null, picks: [] };
  try {
    const raw = localStorage.getItem(DRAFT_KEY);
    if (!raw) return empty;
    const parsed = JSON.parse(raw) as KoatFile;
    if (!parsed || !Array.isArray(parsed.picks)) return empty;
    return {
      date: parsed.date || slateDate,
      sports: parsed.sports?.length ? parsed.sports : ["NBA", "NHL", "NFL", "CFB"],
      updatedAt: parsed.updatedAt ?? null,
      updatedAtCt: parsed.updatedAtCt,
      picks: parsed.picks.slice(0, 10),
    };
  } catch {
    return empty;
  }
}
