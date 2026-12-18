import { useEffect, useState } from "react";
import { AltControl } from "./alt";
import { buildAlt, rateTone } from "./altLine";
import { BOOKS, bookById } from "./books";
import { formatAmerican, money, oddsLabel, parlayPrice, pct, recordLine, sameGame, signedPct, signedUnits } from "./format";
import { betslipPlan, SLIP_CAP } from "./slip";
import { InjuryBadge } from "./injury";
import { StoryBadge } from "./story";
import type { BacktestFile, BoardFile, Pick, PlayerRecord, ReceiptsFile, StoryItem } from "./types";

export function Header({
  meta,
  koatMode,
  onKoatMode,
  onGuide,
}: {
  meta: BoardFile["meta"] | null;
  koatMode: boolean;
  onKoatMode: () => void;
  onGuide: () => void;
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
          <button type="button" className="icon-btn guide-btn" aria-label="How to Use" title="How to Use" onClick={onGuide}>
            ?
          </button>
          <button type="button" className="icon-btn" aria-label="Discord link coming soon" onClick={() => setSocialNote({ text: "Discord link coming soon", at: Date.now() })}>
            <IconDiscord />
          </button>
        </div>
      </div>
      <p className="stamp">
        Updated <b>{meta?.updatedAtCt ?? "—"}</b>
        {meta ? ` · ${meta.odds.enabled ? "Real book lines" : "Model Odds"}` : ""}
      </p>
      {socialNote ? <p className="social-note" role="status">{socialNote.text}</p> : null}
    </header>
  );
}

export function BottomNav({
  view,
  boardSport,
  onChange,
}: {
  view: string;
  boardSport: "NBA" | "NHL";
  onChange: (view: "NBA" | "NHL" | "NFL" | "CFB" | "milestones" | "notes" | "news" | "top" | "receipts") => void;
}) {
  const board = view === "NBA" || view === "NHL";
  const tabs = [
    ["board", "Board"],
    ["top", "Top 10"],
    ["milestones", "Alt Lines"],
    ["notes", "Notes"],
    ["news", "News"],
    ["receipts", "Receipts"],
    ["NFL", "NFL"],
    ["CFB", "CFB"],
  ] as const;
  return (
    <nav className="bottom-nav" aria-label="Sections">
      {tabs.map(([id, label]) => {
        const selected = id === "board" ? board : view === id;
        return (
          <button key={id} type="button" aria-current={selected ? "page" : undefined} onClick={() => onChange(id === "board" ? boardSport : id)}>
            {label}
          </button>
        );
      })}
    </nav>
  );
}

export function Filters({
  sport,
  day,
  sort,
  tier,
  side,
  stat,
  query,
  onSport,
  onDay,
  onSort,
  onTier,
  onSide,
  onStat,
  onQuery,
}: {
  sport: "ALL" | "NBA" | "NHL" | "NFL" | "CFB";
  day: "today" | "tomorrow";
  sort: "edge" | "l10" | "bot";
  tier: string;
  side: string;
  stat: string;
  query: string;
  onSport: (value: "ALL" | "NBA" | "NHL" | "NFL" | "CFB") => void;
  onDay: (value: "today" | "tomorrow") => void;
  onSort: (value: "edge" | "l10" | "bot") => void;
  onTier: (value: string) => void;
  onSide: (value: string) => void;
  onStat: (value: string) => void;
  onQuery: (value: string) => void;
}) {
  const stats = sport === "NBA"
    ? [["", "All stats"], ["points", "PTS"], ["rebounds", "REB"], ["assists", "AST"], ["threes", "3PM"], ["double_double", "DD"]]
    : sport === "NHL"
      ? [["", "All stats"], ["points", "PTS"], ["goals", "G"], ["assists", "AST"], ["sog", "SOG"]]
      : sport === "NFL" || sport === "CFB"
        ? [["", "All stats"], ["pass_yds", "Pass Yds"], ["rush_yds", "Rush"], ["rec_yds", "Rec Yds"], ["receptions", "Rec"], ["completions", "Comp"], ["pass_tds", "Pass TD"], ["anytime_td", "Anytime TD"]]
        : [["", "All stats"]];
  return (
    <div className="tools sticky-tools">
      <div className="filter-row">
      <div className="scroller" aria-label="Sport and day">
        {(["ALL", "NBA", "NHL", "NFL", "CFB"] as const).map((name) => (
          <button key={name} type="button" className="chip" aria-pressed={sport === name} onClick={() => onSport(name)}>{name === "ALL" ? "All" : name}</button>
        ))}
        <button type="button" className="chip" aria-pressed={day === "today"} onClick={() => onDay("today")}>Today</button>
        <button type="button" className="chip" aria-pressed={day === "tomorrow"} onClick={() => onDay("tomorrow")}>Tomorrow</button>
      </div>
      <div className="scroller" aria-label="Sort">
        {([
          ["edge", "Edge"],
          ["l10", "L10 %"],
          ["bot", "Bot %"],
        ] as const).map(([id, label]) => (
          <button key={id} type="button" className="chip" aria-pressed={sort === id} onClick={() => onSort(id)}>{label}</button>
        ))}
      </div>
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
  slipIds,
  record,
  story,
  onToggleOpen,
  onToggleSlip,
  onNeedLogs,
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
  slipIds?: string[];
  record?: PlayerRecord;
  story?: StoryItem;
  onToggleOpen: () => void;
  onToggleSlip: (pick: Pick) => void;
  onNeedLogs?: () => void;
  rank?: number;
  why?: string[];
  note?: string;
  pinned?: boolean;
  onPin?: () => void;
  onOpenPlayer?: () => void;
  onInjury?: (id: string | null) => void;
}) {
  const [line, setLine] = useState(pick.line);
  const [expanded, setExpanded] = useState(false);
  useEffect(() => setLine(pick.line), [pick.id, pick.line]);
  const samples = record?.samples?.[pick.stat];
  const shown = buildAlt(pick, line, samples, record?.h2hSamples?.[pick.stat]);
  const selectedIn = slipIds ? slipIds.includes(shown.id) : inSlip && shown.id === pick.id;
  return (
    <article className={`prop-row ${pick.direction}`}>
      <button type="button" className="row-main" onClick={onOpenPlayer}>
        <Avatar pick={pick} />
        <span className="row-who">
          <strong>{pick.player}</strong>
          <small>
            {pick.matchup} · {pick.startTimeCt}
            {pick.streak ? ` · ${pick.streak.label}` : ""}
            {pick.tags.includes("B2B") ? " · B2B" : ""}
          </small>
        </span>
        <span className="row-prop">
          <b>{shown.statLabel} {shown.lineDisplay}</b>
          <small className={`side ${pick.direction}`}>{pick.direction === "OVER" ? "O" : "U"}</small>
        </span>
        <span className="bot-pct">
          <b>{pct(shown.prob)}</b>
          <small>Bot %</small>
        </span>
      </button>
      <div className="row-pills">
        {rank ? <span className="pill">#{rank}</span> : null}
        <span className={`pill ${rateTone(shown.l5)}`}>L5 {shown.l5}</span>
        <span className={`pill ${rateTone(shown.l10)}`}>L10 {shown.l10}</span>
        <span className={`pill ${rateTone(shown.h2hDisplay)}`}>{shown.h2hDisplay ?? "H2H —"}</span>
        <span className="pill">Proj {pick.projectionDisplay}</span>
        <span className="pill">{oddsLabel(shown)}</span>
        {pick.streak ? <span className={`pill ${pick.streak.kind}`}>{pick.streak.label}</span> : null}
        <StoryBadge item={story} />
        {pick.injury && onInjury && <InjuryBadge injury={pick.injury} onOpen={onInjury} />}
      </div>
      <div className="card-actions">
        <button
          type="button"
          className="ghost"
          aria-expanded={expanded}
          onClick={() => {
            setExpanded((value) => !value);
            onNeedLogs?.();
          }}
        >
          {expanded ? "Hide alt line" : "Alt line"}
        </button>
        <button type="button" className="ghost" aria-expanded={open} onClick={onToggleOpen}>
          {open ? "Hide numbers" : "Why"}
        </button>
        <button type="button" className={`slip-btn${selectedIn ? " on" : ""}`} aria-pressed={selectedIn} onClick={() => onToggleSlip(shown)}>
          {selectedIn ? "In slip" : "+ Slip"}
        </button>
        {onPin && (
          <button type="button" className={`slip-btn${pinned ? " on" : ""}`} aria-pressed={pinned} onClick={onPin}>
            {pinned ? "Unpin" : "Pin"}
          </button>
        )}
      </div>
      {expanded && (
        <AltControl
          pick={pick}
          record={record}
          line={line}
          onLine={setLine}
          inSlip={selectedIn}
          onSlip={onToggleSlip}
        />
      )}
      {note ? <p className="why">{note}</p> : null}
      {why && why.length > 0 && (
        <div className="why-box">
          <h3>Why it's top 5</h3>
          <ul>
            {why.map((lineText) => (
              <li key={lineText}>{lineText}</li>
            ))}
          </ul>
        </div>
      )}
      {open && pick.rationale.map((lineText) => <p className="why" key={lineText}>{lineText}</p>)}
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
  const plan = betslipPlan(bookId, legs);
  const href = plan.href;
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
      <p className="profit">Est. profit {price && stake > 0 ? money(payout - stake) : "—"} · {legs.length}/{SLIP_CAP} legs</p>
      {estimated && legs.length > 0 && (
        <p className="note">Prices marked Est. include about 4.5% vig. They are model odds, not a live book.</p>
      )}
      {correlated && (
        <p className="warn">Same-game legs move together. This parlay multiplies the prices as if they were independent, so a book may post a different number.</p>
      )}
      {legs.length === 0 && <p className="note">Add up to 20 legs with + Slip. Nothing here is locked.</p>}
      {legs.map((leg, index) => (
        <div className="leg" key={leg.id}>
          <div>
            <h4>{index + 1}. {leg.player}</h4>
            <p>{leg.kind === "milestone" ? `${leg.anytime ? "Anytime goal" : `${leg.lineDisplay} ${leg.statLabel}`}` : `${leg.direction} ${leg.lineDisplay} ${leg.statLabel}`} · Bot {pct(leg.prob)} · {oddsLabel(leg)}</p>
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
      {legs.length > 0 && plan.prefilled && <p className="note">Open in {book.name} loads these legs into the slip.</p>}
      {legs.length > 0 && plan.missing.length > 0 && (
        <p className="note">
          {plan.missing.length === legs.length
            ? `No ${book.name} selection ids on these legs. The link opens ${book.name}. Add them there: ${plan.missing.join(", ")}.`
            : `These legs have no ${book.name} id, so they stay off the pre-filled slip: ${plan.missing.join(", ")}.`}
        </p>
      )}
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
        {(["NBA", "NHL", "NFL", "CFB"] as const).map((name) => (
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
          <span>Top Alt Lines</span>
          <b>
            {recordLine(receipts.byList?.topAltLines ?? receipts.byList?.topMilestones ?? emptyRecord())} · {pct((receipts.byList?.topAltLines ?? receipts.byList?.topMilestones)?.hitRate)}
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
            ["NFL", "NFL"],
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
      {(receipts.altLinePicks ?? receipts.milestonePicks ?? []).length > 0 && (
        <>
          <h3 className="section-label">Top Alt Lines</h3>
          {receipts.byDate && (
            <div className="scroller" aria-label="Receipt dates">
              {Object.keys(receipts.byDate).map((day) => (
                <span key={day} className="pill">{day} {recordLine(receipts.byDate?.[day].props ?? emptyRecord())}</span>
              ))}
            </div>
          )}
          <ul className="history">
            {(receipts.altLinePicks ?? receipts.milestonePicks ?? []).map((pick) => (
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
