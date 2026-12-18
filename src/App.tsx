import { useEffect, useMemo, useState } from "react";
import { bookById, readBook, saveBook } from "./books";
import { CfbHub } from "./cfb";
import { BottomNav, Filters, Header, PropCard, ReceiptsView, SlipBody } from "./components";
import { Guide, guideSeen, rememberGuide } from "./guide";
import { SoftestList } from "./dvpView";
import type { DvpFile } from "./dvp";
import { copyText, formatAmerican, money, parlayPrice, sameGame, slipText } from "./format";
import { GameView } from "./game";
import { NflHub } from "./nfl";
import { MilestonesView } from "./milestones";
import { NewsView } from "./news";
import { NotesView } from "./notes";
import { InstallHint } from "./pwa";
import { GlobalSearch } from "./search";
import { ShareCard } from "./share";
import { PlayerSheet } from "./sheet";
import { StoryList } from "./story";
import { applyBookLine, canAddLeg, SLIP_CAP } from "./slip";
import { DRAFT_KEY, TopTen, readDraft, togglePin } from "./top10";
import type { BacktestFile, BoardFile, KoatFile, KoatNotesFile, MilestonesFile, NewsFile, NotesFile, Pick, PlayerRecord, PlayersFile, ReceiptsFile, SheetRequest, StatRow, StoryFile, StoryItem } from "./types";

const SLIP_KEY = "koat-klub-slip-v1";
const EXTRA_KEY = "koat-klub-slip-extras-v1";

type View = "NBA" | "NHL" | "NFL" | "CFB" | "milestones" | "notes" | "news" | "top" | "receipts";
type BoardSport = "ALL" | "NBA" | "NHL" | "NFL" | "CFB";
type League = "NBA" | "NHL" | "NFL" | "CFB";

function isLeague(sport: string): sport is League {
  return sport === "NBA" || sport === "NHL" || sport === "NFL" || sport === "CFB";
}

function hubFor(sport: string): View {
  if (sport === "NHL" || sport === "NFL" || sport === "CFB") return sport;
  return "NBA";
}

export function App() {
  const [board, setBoard] = useState<BoardFile | null>(null);
  const [receipts, setReceipts] = useState<ReceiptsFile | null>(null);
  const [backtest, setBacktest] = useState<BacktestFile | null>(null);
  const [error, setError] = useState("");
  const [view, setView] = useState<View>("NBA");
  const [boardSport, setBoardSport] = useState<BoardSport>("ALL");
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
  const [extras, setExtras] = useState<Record<string, Pick>>(() => readExtras());
  const [day, setDay] = useState<"today" | "tomorrow">("today");
  const [sort, setSort] = useState<"edge" | "l10" | "bot">("edge");
  const [needLogs, setNeedLogs] = useState(false);
  const [dvp, setDvp] = useState<DvpFile | null>(null);
  const [notesFile, setNotesFile] = useState<NotesFile | null>(null);
  const [stories, setStories] = useState<StoryFile | null>(null);
  const [koatNotes, setKoatNotes] = useState<KoatNotesFile | null>(null);
  const [gameId, setGameId] = useState<string | null>(null);
  const [bookId, setBookId] = useState(readBook);
  const [find, setFind] = useState("");
  const [logs, setLogs] = useState<PlayersFile | null>(null);
  const [logsState, setLogsState] = useState<"idle" | "loading" | "ready" | "error">("idle");
  const [sheet, setSheet] = useState<SheetRequest | null>(null);
  const [propFilter, setPropFilter] = useState<Record<string, string>>({ NBA: "all", NHL: "all", NFL: "all", CFB: "all" });
  const [guideOpen, setGuideOpen] = useState(false);
  const [milestones, setMilestones] = useState<MilestonesFile | null>(null);
  const [news, setNews] = useState<NewsFile | null>(null);
  const [newsFocus, setNewsFocus] = useState<string | null>(null);
  const [milestoneSport, setMilestoneSport] = useState<League>("NBA");
  const [milestoneGame, setMilestoneGame] = useState<string | null>(null);

  useEffect(() => {
    if (!guideSeen()) setGuideOpen(true);
  }, []);

  function closeGuide() {
    rememberGuide();
    setGuideOpen(false);
  }

  useEffect(() => {
    const openHash = () => {
      if (window.location.hash === "#receipts") setView("receipts");
    };
    openHash();
    window.addEventListener("hashchange", openHash);
    return () => window.removeEventListener("hashchange", openHash);
  }, []);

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
    fetch(`${base}data/dvp.json`)
      .then((response) => (response.ok ? (response.json() as Promise<DvpFile>) : null))
      .then((file) => setDvp(file))
      .catch(() => setDvp(null));
    fetch(`${base}data/notes.json`)
      .then((response) => (response.ok ? (response.json() as Promise<NotesFile>) : null))
      .then((file) => setNotesFile(file))
      .catch(() => setNotesFile(null));
    fetch(`${base}data/storylines.json`)
      .then((response) => (response.ok ? (response.json() as Promise<StoryFile>) : null))
      .then((file) => setStories(file))
      .catch(() => setStories(null));
    fetch(`${base}data/koat_notes.json`)
      .then((response) => (response.ok ? (response.json() as Promise<KoatNotesFile>) : null))
      .then((file) => setKoatNotes(file))
      .catch(() => setKoatNotes(null));
  }, []);

  useEffect(() => {
    localStorage.setItem(SLIP_KEY, JSON.stringify(slipIds));
  }, [slipIds]);

  useEffect(() => {
    localStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
  }, [draft]);

  useEffect(() => {
    localStorage.setItem(EXTRA_KEY, JSON.stringify(extras));
  }, [extras]);

  const early = day === "tomorrow" ? board?.tomorrow : null;
  const picks = early?.picks ?? board?.picks ?? [];
  const catalog = early?.catalog ?? board?.catalog ?? [];
  const allGames = early?.games ?? board?.games ?? [];
  const slateDate = early?.slateDate ?? board?.meta.slateDate ?? "";
  const pool = useMemo(() => {
    const map = new Map<string, Pick>();
    const add = (pick?: Pick | null) => {
      if (!pick?.id) return;
      map.set(pick.id, applyBookLine(pick, board?.meta.bookLines?.[pick.id]));
    };
    for (const pick of picks) add(pick);
    for (const pick of board?.catalog ?? []) add(pick);
    for (const pick of board?.tomorrow?.picks ?? []) add(pick);
    for (const pick of board?.tomorrow?.catalog ?? []) add(pick);
    for (const row of milestones?.ladders ?? []) add(row as unknown as Pick);
    for (const entry of koatFile?.picks ?? []) add(entry.pick);
    for (const pick of Object.values(extras)) add(pick);
    return map;
  }, [board, extras, koatFile, milestones, picks]);

  const legs = useMemo(
    () => slipIds.map((id) => pool.get(id)).filter((pick): pick is Pick => Boolean(pick)),
    [pool, slipIds],
  );

  useEffect(() => {
    if (!board) return;
    setSlipIds((current) => current.filter((id) => pool.has(id)).slice(0, SLIP_CAP));
  }, [board, pool]);

  const visible = useMemo(() => {
    if (view !== "NBA" && view !== "NHL") return [];
    const source = boardSport === "NFL" || boardSport === "CFB" ? (board?.picks ?? []) : picks;
    const needle = query.trim().toLowerCase();
    return source.filter((pick) => {
      if (boardSport !== "ALL" && pick.sport !== boardSport) return false;
      if (tier === "main" && pick.tier !== "main") return false;
      if (tier === "longshot" && pick.tier !== "longshot") return false;
      if (side !== "all" && pick.direction !== side) return false;
      if (stat && pick.stat !== stat) return false;
      if (!needle) return true;
      const blob = `${pick.player} ${pick.team} ${pick.opponent} ${pick.teamName} ${pick.opponentName}`.toLowerCase();
      return blob.includes(needle);
    }).sort((a, b) => {
      if (sort === "bot") return (b.prob ?? 0) - (a.prob ?? 0);
      if (sort === "l10") return rateOf(b.l10) - rateOf(a.l10);
      return (b.edgeScore ?? 0) - (a.edgeScore ?? 0);
    });
  }, [board, boardSport, picks, query, side, sort, stat, tier, view]);

  useEffect(() => {
    if (!gameId && !sheet && !needLogs) return;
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
  }, [gameId, sheet, needLogs, logs, logsState]);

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
    if (!canAddLeg(slipIds.length)) {
      setNotice({ text: "Slip holds 20 legs.", at: Date.now() });
      return;
    }
    setNotice(null);
    setSlipIds([...slipIds, pick.id]);
  }

  function openPlayer(pick: Pick) {
    if (!isLeague(pick.sport)) return;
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
      projection: pick.projection,
      std: pick.std,
      projectionKind: pick.projectionKind,
      slateDate: pick.slateDate,
      source: pick,
    });
  }

  function openStat(row: StatRow, stat: string) {
    if (view !== "NBA" && view !== "NHL" && view !== "NFL" && view !== "CFB") return;
    const game = (board?.games ?? []).find((item) => item.id === gameId);
    if (!game || !isLeague(game.sport)) return;
    setSheet({
      sport: game.sport,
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

  function openStory(item: StoryItem) {
    if (!isLeague(item.sport)) return;
    setView(hubFor(item.sport));
    setNeedLogs(true);
    setSheet({
      sport: item.sport,
      playerId: item.playerId,
      stat: item.stat || "points",
      line: null,
      direction: null,
      player: item.player,
      team: item.team,
      opponent: item.opponent ?? "",
      slateDate: item.slateDate,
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

  const onBoard = view === "NBA" || view === "NHL";
  const boardPicks = boardSport === "NFL" || boardSport === "CFB" ? (board?.picks ?? []) : picks;
  const boardGames = boardSport === "NFL" || boardSport === "CFB" ? (board?.games ?? []) : allGames;
  const sportPicks = onBoard ? boardPicks.filter((pick) => boardSport === "ALL" || pick.sport === boardSport) : [];
  const games = onBoard ? boardGames.filter((game) => boardSport === "ALL" || game.sport === boardSport) : [];
  const dayStories = (stories?.items ?? []).filter((item) => (boardSport === "ALL" || item.sport === boardSport) && (item.slateDate === (board?.meta.slateDate ?? slateDate) || item.sport === "NFL" || item.sport === "CFB"));
  const streaks = sportPicks.filter((pick) => pick.streak);
  const firstTip = games[0]?.startTimeCt;

  return (
    <div className="page">
      <Header
        meta={board?.meta ?? null}
        koatMode={koatMode}
        onKoatMode={() => { setKoatMode((on) => !on); setView("top"); }}
        onGuide={() => setGuideOpen(true)}
      />
      {guideOpen && <Guide onClose={closeGuide} />}
      <InstallHint />
      <BottomNav
        view={view}
        boardSport={view === "NHL" ? "NHL" : "NBA"}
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
          picks={[
            ...(catalog.length ? catalog : picks),
            ...(day === "tomorrow" ? (board.catalog ?? []).filter((row) => row.sport === "NFL" || row.sport === "CFB") : []),
            ...(milestones?.ladders ?? []).filter((row) => row.slateDate === slateDate || row.sport === "NFL" || row.sport === "CFB"),
          ]}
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
      {board && view === "NFL" && (
        <NflHub
          games={board.games.filter((game) => game.sport === "NFL")}
          picks={board.picks.filter((pick) => pick.sport === "NFL")}
          catalog={(board.catalog ?? []).filter((pick) => pick.sport === "NFL")}
          leaders={board.leaders ?? []}
          weekLabel={board.meta.nfl?.label ?? ""}
          week={board.meta.nfl?.week ?? null}
          slateDate={board.meta.slateDate}
          openId={openId}
          slipIds={slipIds}
          gameId={gameId}
          onGame={setGameId}
          onToggleOpen={(id) => setOpenId((current) => (current === id ? null : id))}
          onToggleSlip={toggleSlip}
          onOpenPlayer={openPlayer}
          pinned={(id) => draft.picks.some((entry) => entry.id === id)}
          onPin={koatMode ? pinPick : undefined}
          logs={logs}
          logsState={logsState}
          propFilter={propFilter.NFL ?? "all"}
          onPropFilter={(id) => setPropFilter((current) => ({ ...current, NFL: id }))}
          milestones={(milestones?.ladders ?? []).filter((row) => row.sport === "NFL")}
          dvp={dvp}
          notes={(notesFile?.days ?? []).find((day) => day.sport === "NFL" && day.slateDate === board.meta.slateDate) ?? null}
          onInjury={openInjury}
        />
      )}
      {board && view === "CFB" && (
        <CfbHub
          games={board.games.filter((game) => game.sport === "CFB")}
          picks={board.picks.filter((pick) => pick.sport === "CFB")}
          catalog={(board.catalog ?? []).filter((pick) => pick.sport === "CFB")}
          leaders={board.leaders ?? []}
          windowLabel={board.meta.cfb?.label ?? ""}
          slateDate={board.meta.slateDate}
          openId={openId}
          slipIds={slipIds}
          gameId={gameId}
          onGame={setGameId}
          onToggleOpen={(id) => setOpenId((current) => (current === id ? null : id))}
          onToggleSlip={toggleSlip}
          onOpenPlayer={openPlayer}
          pinned={(id) => draft.picks.some((entry) => entry.id === id)}
          onPin={koatMode ? pinPick : undefined}
          logs={logs}
          logsState={logsState}
          propFilter={propFilter.CFB ?? "all"}
          onPropFilter={(id) => setPropFilter((current) => ({ ...current, CFB: id }))}
          milestones={(milestones?.ladders ?? []).filter((row) => row.sport === "CFB")}
          dvp={dvp}
          notes={(notesFile?.days ?? []).find((day) => day.sport === "CFB" && day.slateDate === board.meta.slateDate) ?? null}
          onInjury={openInjury}
        />
      )}
      {board && view === "milestones" && (
        <MilestonesView
          file={milestones ? { ...milestones, ladders: milestones.ladders.filter((row) => row.sport === "NFL" || row.sport === "CFB" || row.slateDate === slateDate) } : null}
          games={allGames.filter((game) => game.sport === milestoneSport)}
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
      {board && view === "notes" && (
        <NotesView
          days={notesFile?.days ?? []}
          slateDate={board.meta.slateDate}
          koatMode={koatMode}
          publicNotes={koatNotes}
          onPublished={setKoatNotes}
          onOpenPick={(id) => {
            const pick = (board.catalog ?? board.picks).find((row) => row.id === id) ?? board.picks.find((row) => row.id === id);
            if (pick) openPlayer(pick);
          }}
          onOpenGame={(id) => {
            const game = board.games.find((row) => row.id === id);
            if (game && isLeague(game.sport)) {
              setView(hubFor(game.sport));
              setGameId(id);
            }
          }}
          onOpenPlayer={(note) => {
            const sport = note.sport && isLeague(note.sport) ? note.sport : null;
            if (!note.playerId || !sport) return;
            setSheet({
              sport,
              playerId: note.playerId,
              stat: note.stat || "points",
              line: null,
              direction: null,
              player: "player" in note ? note.player : "",
              team: "",
              opponent: "",
            });
          }}
        />
      )}
      {board && view === "news" && <NewsView file={news} games={board.games} focusId={newsFocus} />}
      {board && receipts && view === "receipts" && (
        <>
          <ShareCard title="Daily record" date={board.meta.slateDate} record={receipts.record} />
          <ReceiptsView receipts={receipts} backtest={backtest} />
        </>
      )}
      {board && view === "top" && (
        <div className="shell">
          <main>
            <div className="scroller" role="group" aria-label="Slate day">
              <button type="button" className="chip" aria-pressed={day === "today"} onClick={() => setDay("today")}>Today</button>
              <button type="button" className="chip" aria-pressed={day === "tomorrow"} onClick={() => setDay("tomorrow")}>Tomorrow</button>
            </div>
            <ShareCard
              title="Bot's Top 10"
              date={slateDate}
              rows={picks.filter((pick) => typeof pick.botRank === "number").sort((a, b) => (a.botRank ?? 99) - (b.botRank ?? 99))}
            />
            <TopTen
              slateDate={slateDate}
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
              bookLines={board.meta.bookLines}
              leaders={board.leaders ?? []}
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
                props={catalog.filter((pick) => pick.gameId === gameId)}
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
                propFilter={propFilter[games.find((game) => game.id === gameId)?.sport ?? "NBA"] ?? "all"}
                onPropFilter={(id) => {
                  const sport = games.find((game) => game.id === gameId)?.sport ?? "NBA";
                  setPropFilter((current) => ({ ...current, [sport]: id }));
                }}
                milestones={(milestones?.ladders ?? []).filter((row) => row.gameId === gameId && (row.sport === "NFL" || row.sport === "CFB" || row.slateDate === slateDate))}
                dvp={dvp}
                onInjury={openInjury}
              />
            ) : (
            <>
            <Filters
              sport={boardSport}
              day={day}
              sort={sort}
              tier={tier}
              side={side}
              stat={stat}
              query={query}
              onSport={(next) => {
                setBoardSport(next);
                setView(next === "NHL" ? "NHL" : "NBA");
                setGameId(null);
                setStat("");
              }}
              onDay={setDay}
              onSort={setSort}
              onTier={setTier}
              onSide={setSide}
              onStat={setStat}
              onQuery={setQuery}
            />
            {day === "tomorrow" && <p className="note">{board.tomorrow?.note ?? "Early read. These picks are not graded until this date is the board."}</p>}
            <div className="board-meta">
              <span>{visible.length} {visible.length === 1 ? "play" : "plays"}</span>
              <span>{games.length} games{firstTip ? ` · first ${firstTip}` : ""}</span>
            </div>
            {!board.meta.odds.enabled && (
              <p className="note">
                Prices marked Est. are Model Odds: the model's win chance after about 4.5% vig. A requested line with no posted number says No book line yet.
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
                    slipIds={slipIds}
                    record={playerRecord(logs, pick)}
                    story={dayStories.find((item) => item.playerId === pick.playerId)}
                    onNeedLogs={() => setNeedLogs(true)}
                    onToggleOpen={() => setOpenId((current) => (current === pick.id ? null : pick.id))}
                    onToggleSlip={toggleSlip}
                    pinned={draft.picks.some((entry) => entry.id === pick.id)}
                    onPin={koatMode ? () => pinPick(pick) : undefined}
                    onOpenPlayer={() => openPlayer(pick)}
                    onInjury={openInjury}
                  />
                ))}
              </div>
            )}
            <StoryList items={dayStories} onOpen={(item) => openStory(item)} />
            {(boardSport === "ALL" ? (["NBA", "NHL", "NFL", "CFB"] as const) : [boardSport]).map((sport) => (
              <SoftestList key={sport} file={dvp} date={board?.meta.slateDate ?? slateDate} sport={sport} title={sport === "NFL" ? "Softest NFL matchups" : sport === "CFB" ? "Softest CFB matchups" : undefined} />
            ))}
            {streaks.length > 0 && (
              <section className="softest">
                <h3 className="section-label">Streaks</h3>
                <ul>
                  {streaks.slice(0, 8).map((pick) => (
                    <li key={pick.id}>
                      <button type="button" onClick={() => openPlayer(pick)}>
                        {pick.player} {pick.streak?.label} at {pick.lineDisplay} {pick.statLabel}
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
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
              : "Add up to 20 legs"}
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
            <div className="slip-scroll">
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
          </div>
        </>
      )}
      {sheet && (
        <PlayerSheet
          key={`${sheet.sport}:${sheet.playerId}:${sheet.stat}`}
          request={sheet}
          record={logs?.players[`${sheet.sport}:${sheet.playerId}:${sheet.slateDate ?? slateDate}`] ?? logs?.players[`${sheet.sport}:${sheet.playerId}`]}
          loading={logsState === "idle" || logsState === "loading"}
          error={logsState === "error"}
          onClose={() => setSheet(null)}
          rungs={(milestones?.ladders ?? []).filter((rung) => rung.sport === sheet.sport && rung.playerId === sheet.playerId && rung.slateDate === (sheet.slateDate ?? slateDate))}
          dvp={dvp}
          story={stories?.items.find((item) => item.playerId === sheet.playerId && item.slateDate === (sheet.slateDate ?? slateDate))}
          slipIds={slipIds}
          onSlip={toggleSlip}
          onInjury={openInjury}
        />
      )}
    </div>
  );
}

function playerRecord(logs: PlayersFile | null, pick: Pick): PlayerRecord | undefined {
  if (!logs) return undefined;
  return logs.players[`${pick.sport}:${pick.playerId}:${pick.slateDate}`] ?? logs.players[`${pick.sport}:${pick.playerId}`];
}

function rateOf(text: string): number {
  const [hits, games] = text.split("/").map(Number);
  if (!games || Number.isNaN(hits)) return -1;
  return hits / games;
}

function readExtras(): Record<string, Pick> {
  try {
    const raw = localStorage.getItem(EXTRA_KEY);
    const parsed = raw ? (JSON.parse(raw) as unknown) : {};
    if (!parsed || typeof parsed !== "object") return {};
    return parsed as Record<string, Pick>;
  } catch {
    return {};
  }
}

function readSlip(): string[] {
  try {
    const raw = localStorage.getItem(SLIP_KEY);
    const parsed = raw ? (JSON.parse(raw) as unknown) : [];
    return Array.isArray(parsed) ? parsed.filter((item): item is string => typeof item === "string").slice(0, SLIP_CAP) : [];
  } catch {
    return [];
  }
}
