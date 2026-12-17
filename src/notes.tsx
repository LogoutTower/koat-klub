import { useEffect, useState } from "react";
import { publishKoatNotes, readToken } from "./publish";
import type { KoatNotesFile, NoteDay, NoteItem, StoryItem } from "./types";

const PRIVATE_KEY = "koat-klub-private-notes-v1";

export function NotesView({
  days,
  slateDate,
  koatMode,
  publicNotes,
  onOpenPick,
  onOpenGame,
  onOpenPlayer,
  onPublished,
}: {
  days: NoteDay[];
  slateDate: string;
  koatMode: boolean;
  publicNotes: KoatNotesFile | null;
  onOpenPick: (id: string) => void;
  onOpenGame: (id: string) => void;
  onOpenPlayer: (note: NoteItem | StoryItem) => void;
  onPublished: (file: KoatNotesFile) => void;
}) {
  const today = days.filter((day) => day.slateDate === slateDate);
  const [privateNotes, setPrivateNotes] = useState<NoteItem[]>(() => readPrivate());
  useEffect(() => {
    localStorage.setItem(PRIVATE_KEY, JSON.stringify(privateNotes));
  }, [privateNotes]);
  return (
    <section className="notes">
      <h2>Bot's Notes</h2>
      <p className="note">Each line is a rule over the published numbers. An empty section means nothing cleared it.</p>
      {today.length === 0 ? <p className="note">No notes were published for this date.</p> : null}
      {today.map((day) => (
        <div key={day.sport}>
          <h3 className="section-label">{day.sport}</h3>
          {day.sections.map((section) => (
            <article key={section.id} className="note-block">
              <h4>{section.title}</h4>
              {section.notes.length === 0 ? <p className="note">Nothing cleared this rule.</p> : null}
              <ul>
                {section.notes.map((note) => (
                  <li key={note.id}>
                    <button type="button" onClick={() => openNote(note, onOpenPick, onOpenGame, onOpenPlayer)}>
                      {note.text}
                    </button>
                  </li>
                ))}
              </ul>
            </article>
          ))}
        </div>
      ))}
      <h2>Koat's Notes</h2>
      {(publicNotes?.notes ?? []).length === 0 ? <p className="note">No public notes yet.</p> : null}
      <ul>
        {(publicNotes?.notes ?? []).map((note) => (
          <li key={note.id}><p>{note.text}</p></li>
        ))}
      </ul>
      {koatMode && (
        <KoatEditor
          slateDate={slateDate}
          publicNotes={publicNotes}
          privateNotes={privateNotes}
          onPrivate={setPrivateNotes}
          onPublished={onPublished}
        />
      )}
    </section>
  );
}

function KoatEditor({
  slateDate,
  publicNotes,
  privateNotes,
  onPrivate,
  onPublished,
}: {
  slateDate: string;
  publicNotes: KoatNotesFile | null;
  privateNotes: NoteItem[];
  onPrivate: (notes: NoteItem[]) => void;
  onPublished: (file: KoatNotesFile) => void;
}) {
  const [text, setText] = useState("");
  const [target, setTarget] = useState("player");
  const [status, setStatus] = useState("");
  function add(visibility: "public" | "private") {
    const trimmed = text.trim();
    if (!trimmed) return;
    const note: NoteItem = {
      id: `koat-${Date.now()}`,
      text: trimmed,
      facts: [],
      pickId: null,
      playerId: null,
      gameId: null,
      sport: null,
      stat: null,
      target,
      slateDate,
      visibility,
    };
    if (visibility === "private") {
      onPrivate([note, ...privateNotes]);
      setText("");
      return;
    }
    const next: KoatNotesFile = {
      updatedAt: new Date().toISOString(),
      notes: [note, ...(publicNotes?.notes ?? [])],
    };
    const token = readToken();
    setStatus("Publishing…");
    publishKoatNotes(next, token)
      .then(() => {
        onPublished(next);
        setText("");
        setStatus("Published");
      })
      .catch((error: unknown) => setStatus(error instanceof Error ? error.message : "Publish failed"));
  }
  function exportNotes() {
    const blob = new Blob([JSON.stringify({ notes: privateNotes }, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "koat-private-notes.json";
    link.click();
    URL.revokeObjectURL(url);
  }
  function importNotes(file: File) {
    file.text().then((raw) => {
      const parsed = JSON.parse(raw) as { notes?: NoteItem[] };
      if (Array.isArray(parsed.notes)) onPrivate(parsed.notes);
    }).catch(() => setStatus("That file could not be read."));
  }
  return (
    <article className="note-block">
      <h4>Write a note</h4>
      <p className="note">Public notes go to the site. Private notes stay on this device.</p>
      <label>
        Attach to
        <select value={target} onChange={(event) => setTarget(event.target.value)} aria-label="Note target">
          <option value="player">Player</option>
          <option value="prop">Prop</option>
          <option value="game">Game</option>
        </select>
      </label>
      <textarea value={text} aria-label="Koat note" onChange={(event) => setText(event.target.value)} />
      <div className="card-actions">
        <button type="button" className="slip-btn on" onClick={() => add("public")}>Publish</button>
        <button type="button" className="ghost" onClick={() => add("private")}>Keep private</button>
        <button type="button" className="ghost" onClick={exportNotes}>Export</button>
        <label className="ghost file-label">
          Import
          <input type="file" accept="application/json" aria-label="Import private notes" onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) importNotes(file);
          }} />
        </label>
      </div>
      {status ? <p className="note">{status}</p> : null}
      <h4>On this device</h4>
      {privateNotes.length === 0 ? <p className="note">No private notes.</p> : null}
      <ul>
        {privateNotes.map((note) => (
          <li key={note.id}>
            <p>{note.text}</p>
            <button type="button" className="ghost" onClick={() => onPrivate(privateNotes.filter((item) => item.id !== note.id))}>Remove</button>
          </li>
        ))}
      </ul>
    </article>
  );
}

function openNote(
  note: NoteItem,
  onOpenPick: (id: string) => void,
  onOpenGame: (id: string) => void,
  onOpenPlayer: (note: NoteItem) => void,
) {
  if (note.pickId) onOpenPick(note.pickId);
  else if (note.playerId) onOpenPlayer(note);
  else if (note.gameId) onOpenGame(note.gameId);
}

function readPrivate(): NoteItem[] {
  try {
    const raw = localStorage.getItem(PRIVATE_KEY);
    const parsed = raw ? (JSON.parse(raw) as unknown) : [];
    return Array.isArray(parsed) ? parsed.filter((item) => item && typeof item.text === "string") : [];
  } catch {
    return [];
  }
}
