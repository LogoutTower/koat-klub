# Koat Klub

Daily prop research for the NBA, the NHL, the NFL, and college football. The board projects real public stats, ranks a short list of main plays and longshots, and grades those plays after the games end. Search, game pages, and the stat catalog list every qualified player in every stat the app carries. V1 runs with no API key and no recurring cost.

Every play on the board is visible. There is no paywall.

## Run it locally

Python 3.11+ (stdlib only) and Node 20+.

```bash
python3 -m pipeline.run_daily
npm install
npm run dev
```

The pipeline writes `public/data/picks.json`, `public/data/players.json`, `public/data/milestones.json`, `public/data/news.json`, `public/data/receipts.json`, and `public/data/backtest.json`. The site reads those files. `npm run build` typechecks and writes `dist/`. `npm run preview` serves that build.

```bash
python3 -m pipeline.run_daily --date 2026-12-16   # US Central slate date
python3 -m unittest pipeline.test_model
```

An off-day writes an empty board for that sport and exits 0. If NBA, NHL, NFL, and CFB all fail to fetch, the published JSON is left unchanged and the process exits 1. A sport that fails on its own keeps its last published block. Bot's Top 10, on the site and in Discord, includes only games that start on that Central Time slate date. The NFL and CFB tabs still show the full week or bowl window.

## What a card means

Each ranked play shows the player, matchup, US Central start time, prop, and OVER or UNDER. The projection is the model’s number. **Play up to** is the last half-point line where that edge still exists. On a probability prop (double-double, anytime goal, 2+ points) the same idea is the **shortest American price** that still has edge. L5 and L10 are how many of the last 5 and last 10 games would have won at the posted line, written as `4/5` and `8/10`. When the player has faced tonight's opponent, the card also shows `H2H 2/3 vs BOS · 26.3 avg`. The rationale is two sentences filled from those stats. Nothing on the card is written by a language model.

The **Top 10** tab ranks Bot's Top 10 across NBA and NHL. The first five include a short "Why it's top 5" list built from the projection, form, minutes, head-to-head, and opponent context. Koat's Top 10 is a separate public list in `public/data/koat_picks.json`. The hourly job never rewrites that file. The crown in the header opens Koat Mode on this phone: pin and order up to 10 plays, add a note on the first five, then publish with a fine-grained GitHub token that stays in this browser's local storage. Receipts keep a separate W–L for Bot's Top 10 and Koat's Top 10. Both stay 0–0 until real games finish. Koat Mode can fill that list from Bot's Top 10 in one tap, pin or unpin any card on the NBA and NHL tabs, and read a sportsbook screenshot in the browser. The image never leaves the phone.

NBA and NHL tabs list every game. A game page ranks that game's props by model edge, names the best prop on each team, and shows a moneyline, spread, and total (plus an NHL puck line) from team scoring, pace, home court or ice, and rest. Those prices say Model Odds. If a team's scoring is missing, the page says so and does not invent a number. Filter chips on that page (All, and only the categories that have a prop or a stat row) narrow the stats tables, the ranked props, and the best prop on each team. The last chip stays selected while you change games. The same page has a stats section by prop category. Season, last 5, last 10, and home or away averages come from the player's game log. A cell stays blank when that stat was not in the feed. Opponent rebounds, assists, threes, steals, blocks, and NHL player points allowed are not in the standings feed, so those ranks stay blank. Games with 0:00 or missing minutes are left out of those averages, the charts, and the model. An NBA appearance under 3 minutes is left out the same way. NHL keeps any time on ice above 0:00. Game logs live in `public/data/players.json`, which the hourly job publishes with the board. It still does not touch `koat_picks.json`.

A search box at the top filters every prop and milestone by player, team, or stat. Tapping a player name or a prop card opens a sheet with last-5, last-10, and head-to-head bars, plus that stat's milestone ladder when a rung is close to the projection. The dashed line is today's posted prop line. Bars are marked hit or miss only when that line exists.

The Milestones tab lists Top Milestones, at most 10 a sport, and the ladders for a selected game. A rung such as 20+ uses the same projection as the props. The page shows the model hit chance, last 5, last 10, head-to-head, and season rates, and Model Odds after about 4.5% vig. Game pages have a Milestones chip. Receipts track Top Milestones on their own and do not mix them into the board, Bot, or Koat records.

The News tab shows ESPN injury reports and headlines. Each headline links to the original story. The page stores the headline and a short blurb, not the article. If a feed fails, the last saved report stays up with its time. A pick or milestone shows a small injury badge when that player is listed or a high-usage teammate is out. Injuries and headlines live in `public/data/news.json`. Milestones live in `public/data/milestones.json`. The hourly job commits both and still does not touch `koat_picks.json`.

When `ODDS_API_KEY` is set, the pipeline pulls book lines once per Central day, at or after 2:00 PM CT, for NBA, NHL, NFL, and CFB together. The request uses the us region and asks only for the markets behind Bot's Top 10, then Koat's Top 10, then Top Alt Lines. `americanfootball_nfl` is included only when an NFL pick is in one of those lists, and `americanfootball_ncaaf` only when a CFB pick is, so an off day spends no football credits. `includeLinks` and `includeSids` ride on that same request. The published credit cost is markets times regions, so those flags do not add a credit. One region and a 15-credit daily cap keep a 500-credit month inside the plan: 30 days at that cap is 450, and the hard floor stops a 31-day month before it would fall under 40 credits left. Bot's Top 10 is not skipped by the monthly pace check. Only the floor (stop under 40 remaining) can block it. Later days keep about 9 credits a day for that list. A card that was requested and is not offered says `No book line yet`. A card that was not requested stays on `Model Odds`. A posted line says `Real line · FanDuel` (or whichever book had the best number). The saved pull lives in `public/data/odds_state.json` so the next hourly run does not call the API again. That file has no key. The slip holds 20 legs. Open in FanDuel or DraftKings builds a pre-filled slip when those legs have selection ids. Legs without an id are named, and the link opens the book instead.

## Discord

The hourly job can post to Discord with a webhook. No bot token and no extra host. Set `DISCORD_WEBHOOK_URL` to send every post to one channel. `DISCORD_WEBHOOK_BOT_TOP10`, `DISCORD_WEBHOOK_KOAT_TOP10`, and `DISCORD_WEBHOOK_RECEIPTS` override that channel for one post type and fall back to the shared URL. If none of those are set, the poster logs a line and exits 0.

Bot's Top 10 posts once per Central slate day, after the book pull, or once after 4:00 PM CT if the pull never happened. Those late cards say Model Odds. Koat's Top 10 posts when `koat_picks.json` has picks and its content changed. A graded slate posts once on Receipts. `public/data/discord_state.json` remembers what was already sent so the hourly run does not repeat it. `python -m pipeline.discord_poster --dry-run` prints the embed JSON and does not send. `--force-post bot_top10`, `koat_top10`, `receipts`, or `all` sends that post again.

## The model

`pipeline/model.py` is the whole formula. Model version is stored on the board.

- Counting props (points, rebounds, assists, threes, goals, shots) project a per-minute rate: 62% of the last 5 games and 38% of the season, times expected minutes (65% last-5 minutes, 35% season minutes). Games with 0:00 or missing minutes, and NBA games under 3 minutes, are not in that sample.
- That mean is then adjusted for home/away, opponent defense or pace, back-to-back or extra rest, a small bump when a high-usage teammate is out, and a head-to-head factor capped at ±4% when there are at least two meetings with tonight's opponent.
- The benchmark line is the season pace with the venue and opponent adjustments only. Recent form, rest, and injuries are the edge. The line snaps to the half point at or below that slow number (`23.8` becomes `23.5`).
- A play is OVER or UNDER only when the gap clears a minimum edge. Tiny unders (for example under 1.5 threes) are dropped. NHL unders at 0.5 goals, points, or assists are dropped.
- Main plays also need a real sample, a last-10 hit rate of at least 50%, and a model win probability of at least 56%.
- Longshots are double-doubles, anytime goals, and 2+ point props that are live but not strong enough to be a main play. A double-double at 62% or better can be a main play.
- The board caps the list (NBA 12 main / 8 longshot, NHL 10 main / 6 longshot, NFL and CFB 12 main / 8 longshot) so one game or one stat cannot fill it. The searchable catalog is separate: every qualified player on the slate, for every carried stat, including props that miss the board's win-probability gate. Those rows stay Model Odds unless the same pick is already in Bot's Top 10, Koat's Top 10, or Top Alt Lines.

Opponent factors and the exact gates live next to the code in `pipeline/model.py` and `pipeline/board.py`.

## FanDuel lines

Leave `ODDS_API_KEY` unset and every line is a model benchmark. Each card still shows American odds: `Est. -112` is the model’s win chance after about 4.5% vig, labeled `Model Odds`, and it is not a sportsbook quote. The pipeline says so in `picks.json` (`meta.odds.enabled: false`, `oddsSource: "model"`). When the key is set, a requested card with a posted number uses `oddsSource: "book"` and `lineLabel` `Real line · {Book}`.

Set the key from [The Odds API](https://the-odds-api.com/) in the environment, or as a GitHub Actions secret with the same name. Copy `.env.example`. The hourly job already passes `secrets.ODDS_API_KEY`. The pull is one afternoon session, not one request per game. Expected use if Bot is about 9 credits and the other lists take about 4 is roughly 13 credits a day, about 390 in a 30-day month, with about 110 left. The worst Bot slate is about 10 credits (10 games, 10 different markets) and still stops at the 40-credit floor. A bad key does not crash the board. The key is redacted from warnings and is never written into `public/data`.

Markets used when the key is present:

- NBA: points, rebounds, assists, threes, double-double
- NHL: points, goals, assists, shots on goal, anytime goal

## Grading

`pipeline/run_daily` grades logged picks from final NBA and NHL box scores before it publishes the new board.

- `WIN`, `LOSS`, or `PUSH` when the player has a final stat line. A push is an exact tie with the line.
- `VOID` when the player did not play or is missing from a final box. Voids are not wins and are not in ROI.
- `PENDING` until the game is final. Today’s board is pending. The site shows an em dash for hit rate and ROI until something settles.

The ledger is `public/data/receipts.json`: overall record, NBA, NHL, main plays, and longshots. Main plays are 1 unit. Longshots are 0.5 units. Hit rate is wins / (wins + losses). ROI uses a stored book price when one exists. A model-line main play with no book price is settled at an assumed -110, and the ledger says that -110 was not a quoted line. Longshots without a book price stay in the hit rate and out of ROI.

Publishing today’s board replaces today’s pending rows. Graded rows are kept. The pipeline does not invent results.

`public/data/backtest.json` is a separate walk-forward check: prior games for players on today’s slate, using only games already played, with opponent and injury factors turned off, at a hypothetical flat 1 unit and -110. It is labeled on the Receipts tab and is not the live record.

## Data sources

No key required:

- NBA schedule, standings, injuries, rosters, game logs, and box scores from ESPN’s public site API
- NHL schedule, club stats, skater game logs, standings, and box scores from `https://api-web.nhle.com/v1`
- NHL injuries from ESPN’s public NHL injury feed, matched by player name

Requests time out at 25 seconds and retry. Responses are cached under `pipeline/.cache` (not committed). Game times are stored in UTC and shown in US Central.

## Daily automation

`.github/workflows/daily-update.yml` runs every hour (`0 * * * *` UTC) and whenever you start it by hand. That job grades, rebuilds the board, commits `public/data/picks.json`, `receipts.json`, and `backtest.json` only when they changed, builds the site, and deploys GitHub Pages. It does not stage `public/data/koat_picks.json`. A push of that file to `main` runs a second job that only builds and deploys Pages, so a published Koat list goes live without waiting for the next hourly model run. Scheduled runs only start after this file is on the default branch. GitHub’s scheduler uses UTC.

One-time GitHub Pages setup:

1. Push the repository, including the workflow, to the default branch.
2. In the repository settings, open Pages and set the source to **GitHub Actions**.
3. Optional: add a repository secret named `ODDS_API_KEY`. Leave it unset to keep model benchmarks.
4. Run the workflow once with **Run workflow** so the first board and the Pages site exist. Later runs are on the cron.

The workflow commits as `Koat Klub`. The hourly job stages the board files only, never `koat_picks.json`.

### Vercel or Cloudflare Pages, still $0

Point either host at this repository. Build command `npm run build`. Output directory `dist`. The site uses relative asset paths, so it works at a project subpath or a domain root. Keep the GitHub Action if you want the JSON to refresh every day; a push of `public/data` is what triggers the host rebuild. You can delete the Pages deploy steps in the workflow if you are not using GitHub Pages. The data commit should stay.

## Layout

```
pipeline/          fetch, model, odds slot, grader, backtest
public/data/       picks, receipts, backtest, and Koat's published list
src/               Vite + React board
.github/workflows/ daily grade, commit, and Pages deploy
```

## Honesty

Stats on the cards come from the feeds above. If a fetch fails, that sport keeps its previous same-day board or shows the off-day note. The walk-forward file is a model check on players who are active today, not a promise about future bets. This is research, not a sportsbook.
