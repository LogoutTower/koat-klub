export interface BookLink {
  id: string;
  name: string;
  home: string;
  NBA: string;
  NHL: string;
  NFL?: string;
  CFB?: string;
}

export const BOOKS: BookLink[] = [
  {
    id: "fanduel",
    name: "FanDuel",
    home: "https://sportsbook.fanduel.com/",
    NBA: "https://sportsbook.fanduel.com/basketball",
    NHL: "https://sportsbook.fanduel.com/hockey",
    NFL: "https://sportsbook.fanduel.com/football",
    CFB: "https://sportsbook.fanduel.com/football",
  },
  {
    id: "draftkings",
    name: "DraftKings",
    home: "https://sportsbook.draftkings.com/",
    NBA: "https://sportsbook.draftkings.com/leagues/basketball/nba",
    NHL: "https://sportsbook.draftkings.com/leagues/hockey/nhl",
    NFL: "https://sportsbook.draftkings.com/leagues/football/nfl",
    CFB: "https://sportsbook.draftkings.com/leagues/football/ncaaf",
  },
  {
    id: "betmgm",
    name: "BetMGM",
    home: "https://sports.betmgm.com/en/sports",
    NBA: "https://sports.betmgm.com/en/sports/basketball-7",
    NHL: "https://sports.betmgm.com/en/sports/hockey-12",
  },
  {
    id: "williamhill_us",
    name: "Caesars",
    home: "https://sportsbook.caesars.com/us/nj/bet/",
    NBA: "https://sportsbook.caesars.com/us/nj/bet/basketball",
    NHL: "https://sportsbook.caesars.com/us/nj/bet/hockey",
  },
  {
    id: "fanatics",
    name: "Fanatics",
    home: "https://sportsbook.fanatics.com/",
    NBA: "https://sportsbook.fanatics.com/",
    NHL: "https://sportsbook.fanatics.com/",
  },
  {
    id: "bet365",
    name: "bet365",
    home: "https://www.bet365.com/",
    NBA: "https://www.bet365.com/",
    NHL: "https://www.bet365.com/",
  },
  {
    id: "espnbet",
    name: "ESPN BET",
    home: "https://espnbet.com/",
    NBA: "https://espnbet.com/",
    NHL: "https://espnbet.com/",
  },
];

export const BOOK_KEY = "koat-klub-book";

export function readBook(): string {
  try {
    const saved = localStorage.getItem(BOOK_KEY);
    if (saved && BOOKS.some((book) => book.id === saved)) return saved;
  } catch {
    /* private mode */
  }
  return "fanduel";
}

export function saveBook(id: string): void {
  localStorage.setItem(BOOK_KEY, id);
}

export function bookById(id: string): BookLink {
  return BOOKS.find((book) => book.id === id) ?? BOOKS[0];
}

export function bookHref(id: string, sports: string[]): string {
  const book = bookById(id);
  if (sports.length === 1 && sports[0] === "NFL") return book.NFL ?? book.home;
  if (sports.length === 1 && sports[0] === "CFB") return book.CFB ?? book.NFL ?? book.home;
  if (sports.length === 1 && (sports[0] === "NBA" || sports[0] === "NHL")) return book[sports[0]];
  return book.home;
}
