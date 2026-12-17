import { bookHref } from "./books";
import type { BookQuote, Pick } from "./types";

export const SLIP_CAP = 20;

export function canAddLeg(count: number): boolean {
  return count < SLIP_CAP;
}

export interface BetslipPlan {
  href: string;
  missing: string[];
  prefilled: boolean;
}

export function betslipPlan(bookId: string, legs: Pick[]): BetslipPlan {
  const fallback = bookHref(bookId, [...new Set(legs.map((leg) => leg.sport))]);
  if (!legs.length) return { href: fallback, missing: [], prefilled: false };
  const paired = legs.map((leg) => ({ leg, quote: quoteFor(leg, bookId) }));
  const missing = paired.filter((item) => !usable(bookId, item.quote)).map((item) => item.leg.player);
  const ready = paired.filter((item) => usable(bookId, item.quote));
  if (!ready.length) return { href: fallback, missing, prefilled: false };

  if (bookId === "fanduel") {
    if (ready.length === 1 && ready[0].quote?.link) {
      return { href: ready[0].quote.link, missing, prefilled: missing.length === 0 };
    }
    const query = ready
      .map((item, index) => {
        const quote = item.quote as BookQuote;
        return `marketId[${index}]=${encodeURIComponent(quote.marketSid ?? "")}&selectionId[${index}]=${encodeURIComponent(quote.sid ?? "")}`;
      })
      .join("&");
    return { href: `https://sportsbook.fanduel.com/addToBetslip?${query}`, missing, prefilled: missing.length === 0 };
  }

  if (bookId === "draftkings") {
    const eventSid = ready[0].quote?.eventSid;
    const same = Boolean(eventSid) && ready.every((item) => item.quote?.eventSid === eventSid);
    if (!same || !eventSid) {
      return { href: fallback, missing: legs.map((leg) => leg.player), prefilled: false };
    }
    const outcomes = ready.map((item) => String(item.quote?.sid ?? "").replaceAll("#", "%23")).join("+");
    return {
      href: `https://sportsbook.draftkings.com/event/${encodeURIComponent(eventSid)}?outcomes=${outcomes}`,
      missing,
      prefilled: missing.length === 0,
    };
  }

  if (bookId === "williamhill_us" && ready.every((item) => item.quote?.sid)) {
    const ids = ready.map((item) => item.quote?.sid).join(",");
    return {
      href: `https://sportsbook.caesars.com/us/nj/bet/?selectionIds=${ids}`,
      missing,
      prefilled: missing.length === 0,
    };
  }

  if (ready.length === 1 && ready[0].quote?.link) {
    return { href: ready[0].quote.link, missing, prefilled: missing.length === 0 };
  }
  return { href: fallback, missing: legs.map((leg) => leg.player), prefilled: false };
}

export function applyBookLine(pick: Pick, overlay?: Partial<Pick> | null): Pick {
  if (!overlay) return pick;
  return { ...pick, ...overlay, id: pick.id };
}

function quoteFor(leg: Pick, bookId: string): BookQuote | undefined {
  return leg.bookQuotes?.find(
    (quote) => quote.book === bookId && quote.line != null && Math.abs(quote.line - leg.line) < 0.01,
  );
}

function usable(bookId: string, quote: BookQuote | undefined): boolean {
  if (!quote) return false;
  if (bookId === "fanduel") return Boolean((quote.sid && quote.marketSid) || quote.link);
  if (bookId === "draftkings") return Boolean(quote.sid && quote.eventSid);
  if (bookId === "williamhill_us") return Boolean(quote.sid);
  return Boolean(quote.link);
}
