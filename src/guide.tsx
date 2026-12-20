const SEEN_KEY = "koat-klub-guide-seen";

export function guideSeen(): boolean {
  try {
    return localStorage.getItem(SEEN_KEY) === "1";
  } catch {
    return true;
  }
}

export function rememberGuide(): void {
  try {
    localStorage.setItem(SEEN_KEY, "1");
  } catch {
    /* private mode */
  }
}

export function Guide({ onClose }: { onClose: () => void }) {
  return (
    <div className="guide-backdrop" role="presentation" onClick={onClose}>
      <section
        className="guide"
        role="dialog"
        aria-modal="true"
        aria-labelledby="guide-title"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="guide-head">
          <div>
            <p className="guide-kicker">Koat Klub</p>
            <h2 id="guide-title">How to Use</h2>
          </div>
          <button type="button" className="guide-close" onClick={onClose} aria-label="Close How to Use">
            Close
          </button>
        </header>
        <ol className="guide-list">
          <li>
            <strong>Bot % and hit pills</strong>
            <p>Bot % is the model's win probability at the posted line. L5 and L10 are how often the last 5 and last 10 counted games cleared it. H2H appears only when the player has faced that opponent at least twice.</p>
          </li>
          <li>
            <strong>Real book lines vs Model Odds</strong>
            <p>From 2:00 PM CT on weekday evenings, or from 11:00 AM CT (as early as 10:00 AM CT before early games) on weekends, book pulls can attach FanDuel, DraftKings, or BetMGM numbers to Bot's Top 10, then Koat's Top 10, then Top Alt Lines. Everything else stays a fair Model Odds estimate.</p>
          </li>
          <li>
            <strong>Tabs and search</strong>
            <p>Board filters All, NBA, NHL, NFL, and CFB. Top 10 holds Bot's Top 10, Koat's Top 10, and Top 5 by stat. NFL and CFB hubs keep the full week or bowl window. Search finds every active player prop.</p>
          </li>
          <li>
            <strong>Alt-line slider and player sheet</strong>
            <p>Tap a player for L5, L10, and H2H charts and a stat switcher. Tap Alt line on yardage, receptions, or completions and the slider recalculates Bot %, Model Odds, and the hit rates live.</p>
          </li>
          <li>
            <strong>Slip builder and Receipts</strong>
            <p>Build up to 20 legs, then jump to FanDuel or DraftKings. Receipts grade the board after the games are final.</p>
          </li>
        </ol>
      </section>
    </div>
  );
}
