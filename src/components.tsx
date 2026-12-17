import { useEffect, useState } from "react";
import { BOOKS, bookById, bookHref } from "./books";
import { formatAmerican, money, oddsLabel, parlayPrice, pct, recordLine, sameGame, signedPct, signedUnits } from "./format";
import { InjuryBadge } from "./injury";
import type { BacktestFile, BoardFile, Pick, ReceiptsFile } from "./types";

export function Header({
  meta,
  koatMode,
  onKoatMode,
}: {
  meta: BoardFile["meta"] | null;
  koatMode: boolean;
  onKoatMode: () => void;
}) {
  const [socialNote, setSocialNote] = useState<{ text: string; at: number } | null>(null);
  useEffect(() => {
    if (!socialNote) return;
    const timer = window.setTimeout(() => setSocialNote(null), 2200);
    return () => window.clearTimeout(timer);
  }, [socialNote]);
  return (
    <header>
      <div className="top">
        <div className="brand">
          <img className="logo" alt="Koat Klub" src={`${import.meta.env.BASE_URL}koat-klub-logo.png`} />
          <em>Join The Winners Circle</em>
        </div>
        <div className="socials">
          <button
            type="button"
            className={`icon-btn${koatMode ? " on" : ""}`}
            aria-pressed={koatMode}
            aria-label="Koat Mode"
            title="Koat Mode"
            onClick={onKoatMode}
          >
            <IconCrown />
          </button>
          <button type="button" className="icon-btn" aria-label="X link coming soon" onClick={() => setSocialNote({ text: "X link coming soon", at: Date.now() })}>
            <IconX />
          </button>
          <button type="button" className="icon-btn" aria-label="Discord link coming soon" onClick={() => setSocialNote({ text: "Discord link coming soon", at: Date.now() })}>
            <IconDiscord />
          </button>
        </div>
      </div>
      <p className="stamp">
        Updated <b>{meta?.updatedAtCt ?? "—"}</b>
        {meta ? ` · ${meta.odds.enabled ? "FanDuel lines" : "Model benchmarks"}` : ""}
      </p>
      {socialNote ? <p className="social-note" role="status">{socialNote.text}</p> : null}
    </header>
  );
}

export function SportTabs({
  view,
  onChange,
}: {
  view: string;
  onChange: (view: "NBA" | "NHL" | "NFL" | "milestones" | "news" | "top" | "receipts") => void;
}) {
  const tabs = [
    ["NBA", "NBA"],
    ["NHL", "NHL"],
    ["NFL", "NFL"],
    ["milestones", "Milestones"],
    ["news", "News"],
    ["top", "Top 10"],
    ["receipts", "Receipts"],
  ] as const;
  return (
    <div className="tabs" role="tablist">
      {tabs.map(([id, label]) => (
        <button key={id} type="button" role="tab" aria-selected={view === id} onClick={() => onChange(id)}>
          {label}
        </button>
      ))}
    </div>
  );
}

export function Filters({
  sport,
  tier,
  side,
  stat,
  query,
  onTier,
  onSide,
  onStat,
  onQuery,
}: {
  sport: "NBA" | "NHL";
  tier: string;
  side: string;
  stat: string;
  query: string;
  onTier: (value: string) => void;
  onSide: (value: string) => void;
  onStat: (value: string) => void;
  onQuery: (value: string) => void;
}) {
  const stats = sport === "NBA"
    ? [["", "All stats"], ["points", "PTS"], ["rebounds", "REB"], ["assists", "AST"], ["threes", "3PM"], ["double_double", "DD"]]
    : [["", "All stats"], ["points", "PTS"], ["goals", "G"], ["assists", "AST"], ["sog", "SOG"]];
  return (
    <div className="tools">
      <div className="scroller" aria-label="Tier and side">
        {[
          ["all", "All"],
          ["main", "Main Plays"],
          ["longshot", "Longshots"],
          ["OVER", "Overs"],
          ["UNDER", "Unders"],
        ].map(([id, label]) => {
          const pressed =
            id === "all"
              ? tier === "all" && side === "all"
              : id === "OVER" || id === "UNDER"
                ? side === id
                : tier === id;
          return (
            <button
              key={id}
              type="button"
              className="chip"
              aria-pressed={pressed}
              onClick={() => {
                if (id === "OVER" || id === "UNDER") {
                  onSide(side === id ? "all" : id);
                  return;
                }
                if (id === "all") {
                  onTier("all");
                  onSide("all");
                  onStat("");
                  return;
                }
                onTier(tier === id ? "all" : id);
              }}
            >
              {label}
            </button>
          );
        })}
      </div>
      <div className="scroller" aria-label="Stat">
        {stats.map(([id, label]) => (
          <button key={label} type="button" className="chip" aria-pressed={stat === id} onClick={() => onStat(id)}>
            {label}
          </button>
        ))}
      </div>
      <input
        className="search"
        value={query}
        placeholder="Player or team"
        aria-label="Search players or teams"
        onChange={(event) => onQuery(event.target.value)}
      />
    </div>
  );
}

export function PropCard({
  pick,
  open,
  inSlip,
  onToggleOpen,
  onToggleSlip,
  rank,
  why,
  note,
  pinned,
  onPin,
  onOpenPlayer,
  onInjury,
}: {
  pick: Pick;
  open: boolean;
  inSlip: boolean;
  onToggleOpen: () => void;
  onToggleSlip: () => void;
  rank?: number;
  why?: string[];
  note?: string;
  pinned?: boolean;
  onPin?: () => void;
  onOpenPlayer?: () => void;
  onInjury?: (id: string | null) => void;
}) {
  return (
    <article className={`card ${pick.direction}${onOpenPlayer ? " tappable" : ""}`} onClick={onOpenPlayer}>
      <div className="card-top">
        <Avatar pick={pick} />
        <div className="who">
          {onOpenPlayer ? (
            <button type="button" className="player-link" onClick={(event) => { event.stopPropagation(); onOpenPlayer(); }}>
              {pick.player}
            </button>
          ) : (
            <h3>{pick.player}</h3>
          )}
          <p>
            {pick.team}
            {pick.position ? ` · ${pick.position}` : ""} · {pick.tier === "main" ? "Main" : pick.tier === "longshot" ? "Longshot" : "Read"}
            {pick.tags.includes("B2B") ? " · B2B" : ""}
          </p>
        </div>
        {rank ? <span className="rank">#{rank}</span> : null}
        <span className={`side ${pick.direction}`}>{pick.direction}</span>
      </div>
      <p className="matchup">{pick.matchup} · {pick.startTimeCt}</p>
      <p className="prop-name">{pick.statLabel}</p>
      <div className="metrics">
        <div className="metric">
          <b>{pick.projectionDisplay}</b>
          <span>{pick.projectionKind === "probability" ? "Hit chance" : "Projection"}</span>
        </div>
        <div className="metric">
          <b>{pick.playUpToDisplay}</b>
          <span>{pick.playUpToKind === "odds" ? "Shortest price" : "Play up to"}</span>
        </div>
        <div className="metric">
          <b>{oddsLabel(pick)}</b>
          <span>{pick.oddsSource === "model" || !pick.oddsSource ? "Model odds" : pick.bookLabel || "Best line"}</span>
        </div>
      </div>
      <p className="line-note">{lineNote(pick)}</p>
      <div className="pills">
        <span className="pill">L5 {pick.l5}</span>
        <span className="pill">L10 {pick.l10}</span>
        {pick.h2hDisplay ? <span className="pill h2h">{pick.h2hDisplay}</span> : null}
        <span className="pill edge">Edge {pick.edgeScore}</span>
        {(pick.oddsSource === "model" || !pick.oddsSource) && <span className="pill model">Model Odds</span>}
        {pick.injury && onInjury && <InjuryBadge injury={pick.injury} onOpen={onInjury} />}
      </div>
      {pick.bookQuotes && pick.bookQuotes.length > 0 && (
        <p className="books">
          {pick.bookQuotes.map((quote) => `${quote.label} ${quote.lineDisplay ?? ""} ${formatAmerican(quote.price)}`).join(" · ")}
        </p>
      )}
      <div className="card-actions">
        <button type="button" className="ghost" aria-expanded={open} onClick={(event) => { event.stopPropagation(); onToggleOpen(); }}>
          {open ? "Hide numbers" : "Why this number"}
        </button>
        <button type="button" className={`slip-btn${inSlip ? " on" : ""}`} aria-pressed={inSlip} onClick={(event) => { event.stopPropagation(); onToggleSlip(); }}>
          {inSlip ? "In slip" : "+ Slip"}
        </button>
        {onPin && (
          <button type="button" className={`slip-btn${pinned ? " on" : ""}`} aria-pressed={pinned} onClick={(event) => { event.stopPropagation(); onPin(); }}>
            {pinned ? "Unpin" : "Pin"}
          </button>
        )}
      </div>
      {note ? <p className="why">{note}</p> : null}
      {why && why.length > 0 && (
        <div className="why-box">
          <h3>Why it's top 5</h3>
          <ul>
            {why.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
      )}
      {open && pick.rationale.map((line) => <p className="why" key={line}>{line}</p>)}
    </article>
  );
}

export function ComingSoon() {
  return (
    <section className="soon">
      <strong>NFL is next</strong>
      <p>The NFL board is not live in V1. NBA and NHL update every day from public stats. No placeholder picks.</p>
    </section>
  );
}

export function SlipBody({
  legs,
  stake,
  onStake,
  onRemove,
  onCopy,
  copied,
  bookId,
  onBook,
}: {
  legs: Pick[];
  stake: number;
  onStake: (stake: number) => void;
  onRemove: (id: string) => void;
  onCopy: () => void;
  copied: boolean;
  bookId: string;
  onBook: (id: string) => void;
}) {
  const price = legs.length ? parlayPrice(legs) : null;
  const payout = price ? stake * price.decimal : 0;
  const correlated = sameGame(legs);
  const estimated = legs.some((leg) => !leg.oddsSource || leg.oddsSource === "model");
  const book = bookById(bookId);
  const href = bookHref(bookId, [...new Set(legs.map((leg) => leg.sport))]);
  return (
    <div>
      <div className="prob-row">
        <div>
          <b>{price ? formatAmerican(price.american) : "—"}</b>
          <div className="note">Parlay odds</div>
        </div>
        <div>
          <b>{price ? money(payout) : "—"}</b>
          <div className="note">Total payout</div>
        </div>
      </div>
      <div className="stake">
        <label htmlFor="stake">Stake ($)</label>
        <input
          id="stake"
          inputMode="decimal"
          value={Number.isFinite(stake) ? String(stake) : ""}
          onChange={(event) => {
            const next = Number(event.target.value);
            if (event.target.value === "") onStake(0);
            else if (Number.isFinite(next) && next >= 0) onStake(next);
          }}
        />
        <div className="presets">
          {[5, 10, 25, 50].map((amount) => (
            <button key={amount} type="button" aria-pressed={stake === amount} onClick={() => onStake(amount)}>
              ${amount}
            </button>
          ))}
        </div>
      </div>
      <p className="profit">Est. profit {price && stake > 0 ? money(payout - stake) : "—"} · {legs.length}/6 legs</p>
      {estimated && legs.length > 0 && (
        <p className="note">Prices marked Est. include about 4.5% vig. They are model odds, not a live book.</p>
      )}
      {correlated && (
        <p className="warn">Same-game legs move together. This parlay multiplies the prices as if they were independent, so a book may post a different number.</p>
      )}
      {legs.length === 0 && <p className="note">Add up to 6 legs with + Slip. Nothing here is locked.</p>}
      {legs.map((leg, index) => (
        <div className="leg" key={leg.id}>
          <div>
            <h4>{index + 1}. {leg.player}</h4>
            <p>{leg.kind === "milestone" ? `${leg.anytime ? "Anytime goal" : `${leg.lineDisplay} ${leg.statLabel}`}` : `${leg.direction} ${leg.lineDisplay} ${leg.statLabel}`} · {oddsLabel(leg)}</p>
            <p>{leg.matchup} · {leg.startTimeCt}</p>
          </div>
          <button type="button" className="icon-x" aria-label={`Remove ${leg.player}`} onClick={() => onRemove(leg.id)}>
            ×
          </button>
        </div>
      ))}
      <label className="token">
        Preferred book
        <select value={bookId} aria-label="Preferred book" onChange={(event) => onBook(event.target.value)}>
          {BOOKS.map((item) => (
            <option key={item.id} value={item.id}>{item.name}</option>
          ))}
        </select>
      </label>
      <p className="note">Books do not let a link pre-fill a slip. Copy the legs, then add them in {book.name} yourself.</p>
      <div className="card-actions">
        <button type="button" className="copy-btn full-copy" disabled={legs.length === 0} onClick={onCopy}>
          {copied ? "Copied" : "Copy slip"}
        </button>
        <a className={`slip-btn book-link${legs.length ? " on" : ""}`} href={legs.length ? href : undefined} target="_blank" rel="noreferrer" aria-disabled={legs.length === 0}>
          Open in {book.name}
        </a>
      </div>
    </div>
  );
}

export function ReceiptsView({
  receipts,
  backtest,
}: {
  receipts: ReceiptsFile;
  backtest: BacktestFile | null;
}) {
  const [sport, setSport] = useState("all");
  const rows = receipts.picks.filter((pick) => sport === "all" || pick.sport === sport);
  return (
    <section>
      <div className="record-grid">
        <article>
          <b>{recordLine(receipts.record)}</b>
          <span>Record</span>
          <small>{receipts.record.pending} pending</small>
        </article>
        <article>
          <b>{pct(receipts.record.hitRate)}</b>
          <span>Hit rate</span>
          <small>Wins / decisions</small>
        </article>
        <article>
          <b>{signedPct(receipts.record.roi)}</b>
          <span>ROI</span>
          <small>
            {receipts.record.unitsProfit == null
              ? "No settled stake"
              : `${signedUnits(receipts.record.unitsProfit)} on ${receipts.record.unitsRisked.toFixed(1)}u`}
          </small>
        </article>
        <article>
          <b>{receipts.record.voids}</b>
          <span>Voids</span>
          <small>{receipts.record.pushes} pushes</small>
        </article>
      </div>
      <div className="split">
        {(["NBA", "NHL"] as const).map((name) => (
          <article key={name}>
            <span>{name}</span>
            <b>
              {recordLine(receipts.bySport[name] ?? emptyRecord())} · {pct(receipts.bySport[name]?.hitRate)}
            </b>
          </article>
        ))}
        {(["main", "longshot"] as const).map((tier) => (
          <article key={tier}>
            <span>{tier === "main" ? "Main plays" : "Longshots"}</span>
            <b>
              {recordLine(receipts.byTier[tier] ?? emptyRecord())} · {pct(receipts.byTier[tier]?.hitRate)}
            </b>
          </article>
        ))}
        <article>
          <span>Bot's Top 10</span>
          <b>
            {recordLine(receipts.byList?.botTop10 ?? emptyRecord())} · {pct(receipts.byList?.botTop10?.hitRate)}
          </b>
        </article>
        <article>
          <span>Koat's Top 10</span>
          <b>
            {recordLine(receipts.byList?.koatTop10 ?? emptyRecord())} · {pct(receipts.byList?.koatTop10?.hitRate)}
          </b>
        </article>
        <article>
          <span>Top Milestones</span>
          <b>
            {recordLine(receipts.byList?.topMilestones ?? emptyRecord())} · {pct(receipts.byList?.topMilestones?.hitRate)}
          </b>
        </article>
      </div>
      {backtest && (
        <aside className="check">
          <h3>Walk-forward model check</h3>
          <p>
            {backtest.overall.wins}-{backtest.overall.losses} on {backtest.overall.bets} replayed spots
            {backtest.overall.hitRate != null ? ` (${pct(backtest.overall.hitRate)} hit, ${signedPct(backtest.overall.roi)} at a hypothetical -110)` : ""}.
            {" "}{backtest.disclaimer}
          </p>
        </aside>
      )}
      <div className="tools">
        <div className="scroller">
          {[
            ["all", "All"],
            ["NBA", "NBA"],
            ["NHL", "NHL"],
          ].map(([id, label]) => (
            <button key={id} type="button" className="chip" aria-pressed={sport === id} onClick={() => setSport(id)}>
              {label}
            </button>
          ))}
        </div>
      </div>
      <ul className="history">
        {rows.map((pick) => (
          <li key={`${pick.id}-${pick.status}`}>
            <span className={`badge ${pick.status ?? "PENDING"}`}>{pick.status ?? "PENDING"}</span>
            <div>
              <strong>{pick.player}</strong>
              <p>
                {pick.direction} {pick.lineDisplay} {pick.statLabel} · {pick.matchup}
              </p>
              <p>{pick.slateDate} · {pick.sport} · {pick.tier === "main" ? "Main" : "Longshot"}</p>
            </div>
            <b>{pick.actual == null ? "—" : pick.actual}</b>
          </li>
        ))}
      </ul>
      {(receipts.milestonePicks ?? []).length > 0 && (
        <>
          <h3 className="section-label">Top Milestones</h3>
          <ul className="history">
            {(receipts.milestonePicks ?? []).map((pick) => (
              <li key={`${pick.id}-${pick.status}`}>
                <span className={`badge ${pick.status ?? "PENDING"}`}>{pick.status ?? "PENDING"}</span>
                <div>
                  <strong>{pick.player}</strong>
                  <p>{pick.anytime ? "Anytime goal" : `${pick.lineDisplay} ${pick.statLabel}`} · {pick.matchup}</p>
                  <p>{pick.slateDate} · {pick.sport}</p>
                </div>
                <b>{pick.actual == null ? "—" : pick.actual}</b>
              </li>
            ))}
          </ul>
        </>
      )}
      <p className="fine">{receipts.staking}</p>
    </section>
  );
}

function lineNote(pick: Pick): string {
  const source = pick.lineSource === "fanduel" ? "FanDuel" : "Model line";
  if (pick.stat === "double_double") return `${source}: double-double`;
  if (pick.lineDisplay === "1+") return `${source}: anytime goal`;
  return `${source} ${pick.lineDisplay}`;
}

function emptyRecord() {
  return { wins: 0, losses: 0, pushes: 0, voids: 0, pending: 0, hitRate: null, unitsRisked: 0, unitsProfit: null, roi: null };
}

function Avatar({ pick }: { pick: Pick }) {
  const [ok, setOk] = useState(Boolean(pick.headshot));
  return (
    <div className="avatar" aria-hidden="true">
      {ok && pick.headshot ? <img src={pick.headshot} alt="" onError={() => setOk(false)} /> : pick.player.slice(0, 1)}
    </div>
  );
}

function IconCrown() {
  return (
    <svg width="15" height="15" viewBox="0 0 16 16" aria-hidden="true">
      <path fill="currentColor" d="M2 12.5h12v1.5H2zM2.2 11 1 4.2l3.6 2.4L8 3l3.4 3.6L15 4.2 13.8 11z" />
    </svg>
  );
}

function IconX() {
  return (
    <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true">
      <path
        fill="currentColor"
        d="M9.3 7.6 13.6 2.4h-1.6L8.6 6.5 5.8 2.4H2.3l4.6 6.4-4.6 5.2h1.6l3.7-4.2 3 4.2h3.5L9.3 7.6Z"
      />
    </svg>
  );
}

function IconDiscord() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
      <path d="M13.2 3.4A12 12 0 0 0 10.3 2l-.3.6a10.6 10.6 0 0 1 2.7.9 11 11 0 0 0-9.4 0A10 10 0 0 1 6 2.6L5.7 2a12 12 0 0 0-2.9 1.4C1.1 6.2.6 8.9.8 11.6A12.2 12.2 0 0 0 4.6 13.4l.6-.9a8 8 0 0 1-1.2-.6l.3-.2c2.3 1.1 4.8 1.1 7.1 0l.3.2c-.4.2-.8.4-1.2.6l.6.9a12.2 12.2 0 0 0 3.8-1.8c.3-3-.2-5.7-1.7-8.2ZM5.8 10.2c-.7 0-1.3-.7-1.3-1.5s.6-1.5 1.3-1.5 1.3.7 1.3 1.5-.6 1.5-1.3 1.5Zm4.4 0c-.7 0-1.3-.7-1.3-1.5s.6-1.5 1.3-1.5 1.3.7 1.3 1.5-.6 1.5-1.3 1.5Z" />
    </svg>
  );
}
