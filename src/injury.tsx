import type { InjuryFlag } from "./types";

export function InjuryBadge({
  injury,
  onOpen,
}: {
  injury: InjuryFlag;
  onOpen: (id: string | null) => void;
}) {
  const label = injury.status ?? "Teammate out";
  const detail = injury.teammatesOut.length ? `Teammate out: ${injury.teammatesOut.join(", ")}` : label;
  return (
    <button
      type="button"
      className={`injury-badge${injury.status ? ` status-${injury.status.toLowerCase().replace(/[^a-z]+/g, "-")}` : " teammate"}`}
      title={detail}
      onClick={(event) => {
        event.stopPropagation();
        onOpen(injury.newsId);
      }}
    >
      {label}
    </button>
  );
}
