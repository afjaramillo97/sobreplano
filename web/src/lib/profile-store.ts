/**
 * The subsidy profile in the browser (SPEC 15b): the household's income bracket and its caja,
 * two codes and their day in one versioned localStorage key. It goes with each question to the
 * advisor only while the permission is in force; our servers keep it only if the person saves it in
 * their account (SPEC 17b).
 */
import { readJson, removeKey, writeJson } from "./browser-storage";

export const PROFILE_KEY = "sobreplano.perfil.v1";

export const INCOME_BRACKETS = ["up_to_2", "over_2_up_to_4", "over_4", "undisclosed"] as const;
export const CAJAS = ["comfama", "comfenalco_antioquia", "other", "none", "undisclosed"] as const;

export type IncomeBracket = (typeof INCOME_BRACKETS)[number];
export type Caja = (typeof CAJAS)[number];
export type StoredProfile = { incomeBracket: IncomeBracket; caja: Caja };

export const INCOME_LABELS: Record<IncomeBracket, string> = {
  up_to_2: "Hasta 2 salarios mínimos",
  over_2_up_to_4: "Más de 2 y hasta 4 salarios mínimos",
  over_4: "Más de 4 salarios mínimos",
  undisclosed: "Prefiero no decir",
};

export const CAJA_LABELS: Record<Caja, string> = {
  comfama: "Comfama",
  comfenalco_antioquia: "Comfenalco Antioquia",
  other: "Otra caja",
  none: "No estoy afiliado a una caja",
  undisclosed: "Prefiero no decir",
};

/** The saved profile, or null without one or with codes this version does not know. */
export function readProfile(storage: Storage | null): StoredProfile | null {
  const data = readJson(storage, PROFILE_KEY);
  if (typeof data !== "object" || data === null || Array.isArray(data)) return null;
  const { incomeBracket, caja } = data as Record<string, unknown>;
  if (!INCOME_BRACKETS.includes(incomeBracket as IncomeBracket)) return null;
  if (!CAJAS.includes(caja as Caja)) return null;
  return { incomeBracket: incomeBracket as IncomeBracket, caja: caja as Caja };
}

/** Save the profile; false when the storage is missing or full. */
export function writeProfile(storage: Storage | null, profile: StoredProfile, now: Date = new Date()): boolean {
  const { incomeBracket, caja } = profile;
  return writeJson(storage, PROFILE_KEY, { incomeBracket, caja, updatedAt: now.toISOString() });
}

/** When it was last saved here; null without a profile, or with one from before SPEC 17b. */
export function profileUpdatedAt(storage: Storage | null): string | null {
  const data = readJson(storage, PROFILE_KEY) as { updatedAt?: unknown } | null;
  const at = data?.updatedAt;
  return typeof at === "string" && !Number.isNaN(Date.parse(at)) ? at : null;
}

/** "Borrar perfil"; false when the storage could not be reached. */
export function clearProfile(storage: Storage | null): boolean {
  return removeKey(storage, PROFILE_KEY);
}

/** The profile as the API takes it. */
export function profileForApi(profile: StoredProfile): { income_bracket: IncomeBracket; caja: Caja } {
  return { income_bracket: profile.incomeBracket, caja: profile.caja };
}

/**
 * The bracket an income falls in, as a suggestion from the calculator's saved income. Upper
 * limits included: exactly 2 minimum wages is still "hasta 2". Only in the browser.
 */
export function suggestBracket(incomeCop: number, minimumWageCop: number): IncomeBracket {
  if (incomeCop <= 2 * minimumWageCop) return "up_to_2";
  if (incomeCop <= 4 * minimumWageCop) return "over_2_up_to_4";
  return "over_4";
}

const pesos = new Intl.NumberFormat("es-CO", { maximumFractionDigits: 0 });

/** The bracket in pesos of a year's minimum wage: "hasta $ 3.501.810 al mes". */
export function bracketInPesos(bracket: IncomeBracket, minimumWageCop: number): string | null {
  const two = `$ ${pesos.format(2 * minimumWageCop)}`;
  const four = `$ ${pesos.format(4 * minimumWageCop)}`;
  if (bracket === "up_to_2") return `hasta ${two} al mes`;
  if (bracket === "over_2_up_to_4") return `más de ${two} y hasta ${four} al mes`;
  if (bracket === "over_4") return `más de ${four} al mes`;
  return null;
}
