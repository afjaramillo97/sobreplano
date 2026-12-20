/**
 * The browser's side of the permissions (SPEC 15b): the random id that names this browser in
 * the consent records, created only at the first permission, and a local copy of each record
 * (id, day, notice version, given or withdrawn). The server keeps the proof; this copy lets
 * "Mi perfil" show it and lets the person quote the id by email.
 */
import { readJson, removeKey, writeJson } from "./browser-storage";

export const PRIVACY_KEY = "sobreplano.privacidad.v1";

export type ConsentRecord = {
  /** The server's id of the event. */
  id: string;
  /** ISO instant of the server's time. */
  at: string;
  /** Version of the notice it answered. */
  version: number;
  granted: boolean;
};

export type StoredPrivacy = {
  /** Created by crypto.randomUUID() at the first permission; null before. */
  subjectRef: string | null;
  /** Oldest first. */
  records: ConsentRecord[];
  /** The notice was closed without checking: it does not open by itself again. */
  promptDismissed: boolean;
};

export const EMPTY_PRIVACY: StoredPrivacy = { subjectRef: null, records: [], promptDismissed: false };

export function readPrivacy(storage: Storage | null): StoredPrivacy {
  const data = readJson(storage, PRIVACY_KEY);
  if (typeof data !== "object" || data === null || Array.isArray(data)) return EMPTY_PRIVACY;
  const saved = data as Record<string, unknown>;
  const subjectRef = typeof saved["subjectRef"] === "string" && saved["subjectRef"] ? saved["subjectRef"] : null;
  const records = Array.isArray(saved["records"]) ? saved["records"].filter(isRecord) : [];
  return { subjectRef, records, promptDismissed: saved["promptDismissed"] === true };
}

export function writePrivacy(storage: Storage | null, privacy: StoredPrivacy): boolean {
  return writeJson(storage, PRIVACY_KEY, privacy);
}

export function clearPrivacy(storage: Storage | null): boolean {
  return removeKey(storage, PRIVACY_KEY);
}

/** The privacy state with a subject id, created now if there was none. */
export function withSubject(privacy: StoredPrivacy, newId: () => string = () => crypto.randomUUID()): StoredPrivacy {
  return privacy.subjectRef ? privacy : { ...privacy, subjectRef: newId() };
}

export function addRecord(privacy: StoredPrivacy, record: ConsentRecord): StoredPrivacy {
  return { ...privacy, records: [...privacy.records, record] };
}

export function latestRecord(privacy: StoredPrivacy): ConsentRecord | null {
  return privacy.records.at(-1) ?? null;
}

/**
 * Whether the last record is a "yes" to the notice this build shows. A yes to an older version
 * does not count: the profile stops going until the person authorizes again (pantalla 5).
 */
export function isAuthorized(privacy: StoredPrivacy, noticeVersion: number): boolean {
  const latest = latestRecord(privacy);
  return latest !== null && latest.granted && latest.version === noticeVersion && privacy.subjectRef !== null;
}

/** Whether the person said yes to an older notice than this build's: they must be asked again. */
export function needsNewPermission(privacy: StoredPrivacy, noticeVersion: number): boolean {
  const latest = latestRecord(privacy);
  return latest !== null && latest.granted && latest.version !== noticeVersion;
}

/** What "Descargar mis datos" saves: the profile and the local records, as they are stored. */
export function exportData(privacy: StoredPrivacy, profile: unknown, now: Date): string {
  return JSON.stringify(
    {
      exportedAt: now.toISOString(),
      subjectRef: privacy.subjectRef,
      profile,
      consentRecords: privacy.records,
    },
    null,
    2,
  );
}

function isRecord(value: unknown): value is ConsentRecord {
  if (typeof value !== "object" || value === null) return false;
  const { id, at, version, granted } = value as Record<string, unknown>;
  return (
    typeof id === "string" &&
    typeof at === "string" &&
    !Number.isNaN(Date.parse(at)) &&
    typeof version === "number" &&
    Number.isInteger(version) &&
    version >= 1 &&
    typeof granted === "boolean"
  );
}
