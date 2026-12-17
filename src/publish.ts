import type { KoatFile, KoatNotesFile } from "./types";

const TOKEN_KEY = "koat-klub-github-token";
const REPO = "LogoutTower/koat-klub";
const FILE_PATH = "public/data/koat_picks.json";
const NOTES_PATH = "public/data/koat_notes.json";

export function readToken(): string {
  try {
    return localStorage.getItem(TOKEN_KEY) ?? "";
  } catch {
    return "";
  }
}

export function saveToken(token: string): void {
  const trimmed = token.trim();
  if (!trimmed) localStorage.removeItem(TOKEN_KEY);
  else localStorage.setItem(TOKEN_KEY, trimmed);
}

export function forgetToken(): void {
  localStorage.removeItem(TOKEN_KEY);
}

function encodeJson(value: unknown): string {
  const bytes = new TextEncoder().encode(`${JSON.stringify(value, null, 2)}\n`);
  let binary = "";
  bytes.forEach((byte) => {
    binary += String.fromCharCode(byte);
  });
  return btoa(binary);
}

export async function publishKoatNotes(payload: KoatNotesFile, token: string): Promise<void> {
  await publishJson(NOTES_PATH, payload, token, "Publish Koat's Notes");
}

export async function publishKoatFile(payload: KoatFile, token: string): Promise<void> {
  await publishJson(FILE_PATH, payload, token, "Publish Koat's Top 10");
}

async function publishJson(path: string, payload: unknown, token: string, message: string): Promise<void> {
  const trimmed = token.trim();
  if (!trimmed) throw new Error("Add a GitHub token on this phone before publishing.");
  const headers = {
    Authorization: `Bearer ${trimmed}`,
    Accept: "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
  };
  const url = `https://api.github.com/repos/${REPO}/contents/${path}`;
  const existing = await fetch(`${url}?ref=main`, { headers });
  let sha: string | undefined;
  if (existing.ok) {
    const body = (await existing.json()) as { sha?: string };
    sha = body.sha;
  } else if (existing.status !== 404) {
    throw new Error(`GitHub could not read the current file (${existing.status}).`);
  }
  const response = await fetch(url, {
    method: "PUT",
    headers: { ...headers, "Content-Type": "application/json" },
    body: JSON.stringify({
      message,
      content: encodeJson(payload),
      branch: "main",
      sha,
    }),
  });
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as { message?: string };
    throw new Error(body.message || `GitHub publish failed (${response.status}).`);
  }
}
