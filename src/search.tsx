import { pct } from "./format";
import { filterProps } from "./playerMath";
import type { Pick } from "./types";

export function GlobalSearch({
  query,
  picks,
  onQuery,
  onOpen,
}: {
  query: string;
  picks: Pick[];
  onQuery: (value: string) => void;
  onOpen: (pick: Pick) => void;
}) {
  const results = filterProps(picks, query).slice(0, 12);
  return (
    <div className="global-search">
      <label className="search-label">
        Search props and alt lines
        <span className="search-field">
          <input
            value={query}
            placeholder="Player, team, or stat"
            aria-label="Search props and alt lines"
            onChange={(event) => onQuery(event.target.value)}
          />
          {query && (
            <button type="button" className="search-clear" aria-label="Clear search" onClick={() => onQuery("")}>
              Clear
            </button>
          )}
        </span>
      </label>
      {query.trim() && (
        <div className="results" role="listbox" aria-label="Search results">
          {results.length === 0 ? (
            <p className="note">No props match.</p>
          ) : (
            results.map((pick) => (
              <button key={pick.id} type="button" className="result" role="option" onClick={() => { onOpen(pick); onQuery(""); }}>
                <strong>{pick.player}</strong>
                <span>
                  {pick.sport} · {pick.team} · Bot {pct(pick.prob)} · {pick.kind === "milestone" ? `${pick.anytime ? "Anytime goal" : `${pick.lineDisplay} ${pick.statLabel}`}` : `${pick.statLabel} ${pick.direction} ${pick.lineDisplay}`}
                </span>
              </button>
            ))
          )}
        </div>
      )}
    </div>
  );
}
