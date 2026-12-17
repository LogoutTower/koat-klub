import { useEffect, useMemo, useState } from "react";
import { bookById, readBook, saveBook } from "./books";
import { ComingSoon, Filters, Header, PropCard, ReceiptsView, SlipBody, SportTabs } from "./components";
import { copyText, formatAmerican, money, parlayPrice, sameGame, slipText } from "./format";
import { GameView } from "./game";
import { MilestonesView } from "./milestones";
import { NewsView } from "./news";
import { GlobalSearch } from "./search";
import { PlayerSheet } from "./sheet";
import { DRAFT_KEY, TopTen, readDraft, togglePin } from "./top10";
import type { BacktestFile, BoardFile, KoatFile, MilestonesFile, NewsFile, Pick, PlayersFile, ReceiptsFile, SheetRequest, StatRow } from "./types";

const SLIP_KEY = "koat-klub-slip-v1";

type View = "NBA" | "NHL" | "NFL" | "milestones" | "news" | "top" | "receipts";

export function App() {
  const [board, setBoard] = useState<BoardFile | null>(null);
  const [receipts, setReceipts] = useState<ReceiptsFile | null>(null);
  const [backtest, setBacktest] = useState<BacktestFile | null>(null);
  const [error, setError] = useState("");
  const [view, setView] = useState<View>("NBA");
  const [tier, setTier] = useState("all");
  const [side, setSide] = useState("all");
  const [stat, setStat] = useState("");
  const [query, setQuery] = useState("");
  const [openId, setOpenId] = useState<string | null>(null);
  const [slipIds, setSlipIds] = useState<string[]>(() => readSlip());
  const [drawer, setDrawer] = useState(false);
  const [copied, setCopied] = useState(false);
  const [stake, setStake] = useState(10);
  const [notice, setNotice] = useState<{ text: string; at: number } | null>(null);
  const [koatMode, setKoatMode] = useState(false);
  const [koatFile, setKoatFile] = useState<KoatFile | null>(null);
  const [draft, setDraft] = useState<KoatFile>(() => readDraft(""));
  const [extras, setExtras] = useState<Record<string, Pick>>({});
  const [gameId, setGameId] = useState<string | null>(null);
  const [bookId, setBookId] = useState(readBook);
  const [find, setFind] = useState("");
  const [logs, setLogs] = useState<PlayersFile | null>(null);
  const [logsState, setLogsState] = useState<"idle" | "loading" | "ready" | "error">("idle");
  const [sheet, setSheet] = useState<SheetRequest | null>(null);
  const [propFilter, setPropFilter] = useState<{ NBA: string; NHL: string }>({ NBA: "all", NHL: "all" });
  const [milestones, setMilestones] = useState<MilestonesFile | null>(null);
  const [news, setNews] = useState<NewsFile | null>(null);
  const [newsFocus, setNewsFocus] = useState<string | null>(null);
  const [milestoneSport, setMilestoneSport] = useState<"NBA" | "NHL">("NBA");
  const [milestoneGame, setMilestoneGame] = useState<string | null>(null);

  useEffect(() => {
    const base = import.meta.env.BASE_URL;
    Promise.all([
      fetch(`${base}data/picks.json`).then((response) => {
        if (!response.ok) throw new Error("Board data is missing");
        return response.json() as Promise<BoardFile>;
      }),
      fetch(`${base}data/receipts.json`).then((response) => {
        if (!response.ok) throw new Error("Receipts are missing");
        return response.json() as Promise<ReceiptsFile>;
      }),
      fetch(`${base}data/backtest.json`)
        .then((response) => (response.ok ? (response.json() as Promise<BacktestFile>) : null))
        .catch(() => null),
      fetch(`${base}data/koat_picks.json`)
        .then((response) => (response.ok ? (response.json() as Promise<KoatFile>) : null))
        .catch(() => null),
    ])
      .then(([nextBoard, nextReceipts, nextBacktest, nextKoat]) => {
        setBoard(nextBoard);
        setReceipts(nextReceipts);
        setBacktest(nextBacktest);
        setKoatFile(nextKoat);
      })
      .catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not load the board");
      });
    fetch(`${base}data/milestones.json`)
      .then((response) => (response.ok ? (response.json() as Promise<MilestonesFile>) : null))
      .then((file) => setMilestones(file))
      .catch(() => setMilestones(null));
    fetch(`${base}data/news.json`)
      .then((response) => (response.ok ? (response.json() as Promise<NewsFile>) : null))
      .then((file) => setNews(file))
      .catch(() => setNews(null));
  }, []);

  useEffect(() => {
    localStorage.setItem(SLIP_KEY, JSON.stringify(slipIds));
  }, [slipIds]);

  useEffect(() => {
    localStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
  }, [draft]);

  const picks = board?.picks ?? [];
  const legs = useMemo(
    () =>
      slipIds
        .map((id) => picks.find((pick) => pick.id === id) ?? extras[id])
        .filter((pick): pick is Pick => Boolean(pick)),
    [extras, picks, slipIds],
  );

  useEffect(() => {
    if (!board) return;
    const live = new Set(board.picks.map((pick) => pick.id));
    for (const entry of koatFile?.picks ?? []) live.add(entry.pick?.id ?? entry.id);
    for (const row of board.catalog ?? []) live.add(row.id);
    for (const row of milestones?.ladders ?? []) live.add(row.id);
    setSlipIds((current) => current.filter((id) => live.has(id)));
  }, [board, koatFile, milestones]);

  const visible = useMemo(() => {
    if (view !== "NBA" && view !== "NHL") return [];
    const needle = query.trim().toLowerCase();
    return picks.filter((pick) => {
      if (pick.sport !== view) return false;
      if (tier === "main" && pick.tier !== "main") return false;
      if (tier === "longshot" && pick.tier !== "longshot") return false;
      if (side !== "all" && pick.direction !== side) return false;
      if (stat && pick.stat !== stat) return false;
      if (!needle) return true;
      const blob = `${pick.player} ${pick.team} ${pick.opponent} ${pick.teamName} ${pick.opponentName}`.toLowerCase();
      return blob.includes(needle);
    });
  }, [picks, query, side, stat, tier, view]);

  useEffect(() => {
    if (!gameId && !sheet) return;
    if (logs || logsState === "loading" || logsState === "error") return;
    const base = import.meta.env.BASE_URL;
    setLogsState("loading");
    fetch(`${base}data/players.json`)
      .then((response) => {
        if (!response.ok) throw new Error("Player logs are missing");
        return response.json() as Promise<PlayersFile>;
      })
      .then((file) => {
        setLogs(file);
        setLogsState("ready");
      })
      .catch(() => setLogsState("error"));
  }, [gameId, sheet, logs, logsState]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), 2400);
    return () => window.clearTimeout(timer);
  }, [notice]);

  function toggleSlip(pickOrId: Pick | string) {
    const pick = typeof pickOrId === "string" ? (picks.find((item) => item.id === pickOrId) ?? extras[pickOrId]) : pickOrId;
    if (!pick) {
      if (typeof pickOrId === "string") setSlipIds(slipIds.filter((item) => item !== pickOrId));
      return;
    }
    setExtras((current) => ({ ...current, [pick.id]: pick }));
    if (slipIds.includes(pick.id)) {
      setNotice(null);
      setSlipIds(slipIds.filter((item) => item !== pick.id));
      return;
    }
    if (slipIds.length >= 6) {
      setNotice({ text: "Slip holds 6 legs.", at: Date.now() });
      return;
    }
    setNotice(null);
    setSlipIds([...slipIds, pick.id]);
  }

  function openPlayer(pick: Pick) {
    if (pick.sport !== "NBA" && pick.sport !== "NHL") return;
    setSheet({
      sport: pick.sport,
      playerId: pick.playerId,
      stat: pick.stat,
      line: pick.line,
      direction: pick.direction,
      player: pick.player,
      team: pick.team,
      opponent: pick.opponent,
      position: pick.position,
    });
  }

  function openStat(row: StatRow, stat: string) {
    if (view !== "NBA" && view !== "NHL") return;
    const game = games.find((item) => item.id === gameId);
    setSheet({
      sport: view,
      playerId: row.playerId,
      stat,
      line: row.line,
      direction: row.direction,
      player: row.player,
      team: row.team,
      opponent: game ? (row.team === game.home ? game.away : game.home) : "",
      position: row.position,
    });
  }

  function openInjury(id: string | null) {
    setNewsFocus(id);
    setView("news");
    setSheet(null);
    setGameId(null);
    setDrawer(false);
  }

  useEffect(() => {
    if (view !== "news" || !newsFocus) return;
    document.getElementById(newsFocus)?.scrollIntoView({ block: "center" });
  }, [news, newsFocus, view]);

  function pinPick(pick: Pick) {
    if (!board) return;
    const next = togglePin(draft, pick, board.meta.slateDate);
    setDraft(next.file);
    if (next.notice) setNotice({ text: next.notice, at: Date.now() });
  }

  async function onCopy() {
    if (!legs.length || !board) return;
    const ok = await copyText(slipText(legs, board.meta.slateDate, stake > 0 ? stake : 10, bookById(bookId).name));
    setCopied(ok);
    window.setTimeout(() => setCopied(false), 1600);
  }

  const sportPicks = view === "NBA" || view === "NHL" ? picks.filter((pick) => pick.sport === view) : [];
  const games = view === "NBA" || view === "NHL" ? (board?.games.filter((game) => game.sport === view) ?? []) : [];
  const firstTip = games[0]?.startTimeCt;

  return (
    <div className="page">
      <Header meta={board?.meta ?? null} koatMode={koatMode} onKoatMode={() => { setKoatMode((on) => !on); setView("top"); }} />
      <SportTabs
        view={view}
        onChange={(next) => {
          setView(next);
          setStat("");
          setTier("all");
          setSide("all");
          setQuery("");
          setDrawer(false);
          setNotice(null);
          setGameId(null);
          setSheet(null);
        }}
      />
      {board && (
        <GlobalSearch
          query={find}
          picks={[...(board.catalog?.length ? board.catalog : picks), ...(milestones?.ladders ?? [])]}
          onQuery={setFind}
          onOpen={openPlayer}
        />
      )}
      {error && (
        <div className="error-box">
          <strong>Board unavailable</strong>
          <p>{error}</p>
        </div>
      )}
      {!board && !error && (
        <div className="list" aria-hidden="true">
          <div className="skeleton" />
          <div className="skeleton" />
          <div className="skeleton" />
        </div>
      )}
      {board && view === "NFL" && <ComingSoon />}
      {board && view === "milestones" && (
        <MilestonesView
          file={milestones}
          games={board.games}
          sport={milestoneSport}
          gameId={milestoneGame}
          slipIds={slipIds}
          onSport={(sport) => { setMilestoneSport(sport); setMilestoneGame(null); }}
          onGame={setMilestoneGame}
          onSlip={toggleSlip}
          onOpen={openPlayer}
          onInjury={openInjury}
        />
      )}
      {board && view === "news" && <NewsView file={news} games={board.games} focusId={newsFocus} />}
      {board && receipts && view === "receipts" && <ReceiptsView receipts={receipts} backtest={backtest} />}
      {board && view === "top" && (
        <div className="shell">
          <main>
            <TopTen
              slateDate={board.meta.slateDate}
              picks={picks}
              published={koatFile}
              draft={draft}
              onDraft={setDraft}
              koatMode={koatMode}
              openId={openId}
              slipIds={slipIds}
              onToggleOpen={(id) => setOpenId((current) => (current === id ? null : id))}
              onToggleSlip={toggleSlip}
              onPublished={setKoatFile}
              pool={board.catalog?.length ? board.catalog : picks}
              onOpenPlayer={openPlayer}
            />
            <p className="fine">Research only. Not a sportsbook. Bot ranks and Koat's list are tracked separately on Receipts.</p>
          </main>
          <aside className="slip-dock">
            <h2 style={{ margin: "0 0 4px", fontFamily: "Syne, Outfit, sans-serif", letterSpacing: "-0.04em" }}>Slip</h2>
            <SlipBody
              legs={legs}
              stake={stake}
              onStake={setStake}
              onRemove={toggleSlip}
              onCopy={() => void onCopy()}
              copied={copied}
              bookId={bookId}
              onBook={(id) => { setBookId(id); saveBook(id); }}
            />
          </aside>
        </div>
      )}
      {board && (view === "NBA" || view === "NHL") && (
        <div className="shell">
          <main>
            <div className="scroller games" role="group" aria-label="Games">
              <button type="button" className="chip" aria-pressed={!gameId} onClick={() => setGameId(null)}>All</button>
              {games.map((game) => (
                <button key={game.id} type="button" className="chip" aria-pressed={gameId === game.id} onClick={() => setGameId(game.id)}>
                  {game.label}
                </button>
              ))}
            </div>
            {gameId && games.some((game) => game.id === gameId) ? (
              <GameView
                game={games.find((game) => game.id === gameId) ?? games[0]}
                props={(board.catalog ?? picks).filter((pick) => pick.gameId === gameId)}
                openId={openId}
                slipIds={slipIds}
                onBack={() => setGameId(null)}
                onToggleOpen={(id) => setOpenId((current) => (current === id ? null : id))}
                onToggleSlip={toggleSlip}
                pinned={(id) => draft.picks.some((entry) => entry.id === id)}
                onPin={koatMode ? pinPick : undefined}
                onOpenPlayer={openPlayer}
                stats={gameId ? logs?.games[gameId] : undefined}
                statsLoading={logsState === "idle" || logsState === "loading"}
                statsError={logsState === "error"}
                onOpenStat={openStat}
                propFilter={propFilter[view]}
                onPropFilter={(id) => setPropFilter((current) => ({ ...current, [view]: id }))}
                milestones={milestones?.ladders}
                onInjury={openInjury}
              />
            ) : (
            <>
            <Filters
              sport={view}
              tier={tier}
              side={side}
              stat={stat}
              query={query}
              onTier={setTier}
              onSide={setSide}
              onStat={setStat}
              onQuery={setQuery}
            />
            <div className="board-meta">
              <span>{visible.length} {visible.length === 1 ? "play" : "plays"}</span>
              <span>{games.length} games{firstTip ? ` · first ${firstTip}` : ""}</span>
            </div>
            {!board.meta.odds.enabled && (
              <p className="note">
                Odds marked Est. are model prices with about 4.5% vig, not a FanDuel quote. Lines are model benchmarks until a book feed is connected.
              </p>
            )}
            {notice && <p className="alert" role="status">{notice.text}</p>}
            {visible.length === 0 ? (
              <div className="empty">
                <strong>{sportPicks.length ? "No matches" : "No qualified plays"}</strong>
                <p>
                  {sportPicks.length
                    ? "Nothing on the board matches these filters."
                    : board.meta.sports[view]?.note ||
                      "Nothing on this slate cleared the model gates. The board does not pad with filler."}
                </p>
              </div>
            ) : (
              <div className="list">
                {visible.map((pick) => (
                  <PropCard
                    key={pick.id}
                    pick={pick}
                    open={openId === pick.id}
                    inSlip={slipIds.includes(pick.id)}
                    onToggleOpen={() => setOpenId((current) => (current === pick.id ? null : pick.id))}
                    onToggleSlip={() => toggleSlip(pick)}
                    pinned={draft.picks.some((entry) => entry.id === pick.id)}
                    onPin={koatMode ? () => pinPick(pick) : undefined}
                    onOpenPlayer={() => openPlayer(pick)}
                    onInjury={openInjury}
                  />
                ))}
              </div>
            )}
            <details className="how">
              <summary>How a number is built</summary>
              <p>
                {board.meta.model?.summary} Hit rate is how often the last 5 and last 10 games would have won at the posted line.
                Play up to is the last line, or the shortest price, where that edge remains.
                {board.meta.odds.enabled
                  ? " American odds on these cards are the best line among the books that posted one."
                  : " American odds marked Est. apply about 4.5% vig to the model’s win chance. They are not a live quote."}
              </p>
            </details>
            <p className="fine">Research only. Not a sportsbook. Every play on the board is visible.</p>
            </>
            )}
          </main>
          <aside className="slip-dock">
            <h2 style={{ margin: "0 0 4px", fontFamily: "Syne, Outfit, sans-serif", letterSpacing: "-0.04em" }}>Slip</h2>
            <SlipBody
              legs={legs}
              stake={stake}
              onStake={setStake}
              onRemove={toggleSlip}
              onCopy={() => void onCopy()}
              copied={copied}
              bookId={bookId}
              onBook={(id) => { setBookId(id); saveBook(id); }}
            />
          </aside>
        </div>
      )}

      <div className="slip-bar">
        <div className="slip-summary">
          <strong>{legs.length ? `${legs.length} leg${legs.length === 1 ? "" : "s"}` : "Slip"}</strong>
          <span className={sameGame(legs) ? "flag" : undefined}>
            {legs.length
              ? `${formatAmerican(parlayPrice(legs).american)} · ${money(stake * parlayPrice(legs).decimal)}${sameGame(legs) ? " · same game" : ""}`
              : "Add up to 6 legs"}
          </span>
        </div>
        <button type="button" className="bar-btn" disabled={!legs.length} onClick={() => setDrawer(true)}>
          Review
        </button>
        <button type="button" className="copy-btn" disabled={!legs.length} onClick={() => void onCopy()}>
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      {drawer && (
        <>
          <button type="button" className="scrim" aria-label="Close slip" onClick={() => setDrawer(false)} />
          <div className="drawer" role="dialog" aria-label="Slip">
            <div className="handle" />
            <SlipBody
              legs={legs}
              stake={stake}
              onStake={setStake}
              onRemove={toggleSlip}
              onCopy={() => void onCopy()}
              copied={copied}
              bookId={bookId}
              onBook={(id) => { setBookId(id); saveBook(id); }}
            />
          </div>
        </>
      )}
      {sheet && (
        <PlayerSheet
          key={`${sheet.sport}:${sheet.playerId}:${sheet.stat}`}
          request={sheet}
          record={logs?.players[`${sheet.sport}:${sheet.playerId}`]}
          loading={logsState === "idle" || logsState === "loading"}
          error={logsState === "error"}
          onClose={() => setSheet(null)}
          rungs={(milestones?.ladders ?? []).filter((rung) => rung.sport === sheet.sport && rung.playerId === sheet.playerId)}
          slipIds={slipIds}
          onSlip={toggleSlip}
          onInjury={openInjury}
        />
      )}
    </div>
  );
}

function readSlip(): string[] {
  try {
    const raw = localStorage.getItem(SLIP_KEY);
    const parsed = raw ? (JSON.parse(raw) as unknown) : [];
    return Array.isArray(parsed) ? parsed.filter((item): item is string => typeof item === "string").slice(0, 6) : [];
  } catch {
    return [];
  }
}
