import type { StoryItem } from "./types";

export function StoryList({ items, onOpen }: { items: StoryItem[]; onOpen: (item: StoryItem) => void }) {
  return (
    <section className="stories">
      <h3 className="section-label">Milestones</h3>
      {items.length === 0 ? <p className="note">No storyline cleared the number rule for this slate.</p> : null}
      <ul>
        {items.slice(0, 12).map((item) => (
          <li key={item.id}>
            <button type="button" onClick={() => onOpen(item)}>{item.text}</button>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function StoryBadge({ item }: { item: StoryItem | undefined }) {
  if (!item) return null;
  return <span className="story-badge">{badgeText(item)}</span>;
}

export function badgeText(item: StoryItem): string {
  if (item.kind === "birthday") return "Birthday";
  if (item.kind === "debut") return "Debut";
  if (item.kind === "return") return "Return";
  if (item.kind === "streak") return `${item.target} straight`;
  if (item.need != null && item.target != null) return `${item.need} from ${item.target.toLocaleString()}`;
  return "Milestone";
}
