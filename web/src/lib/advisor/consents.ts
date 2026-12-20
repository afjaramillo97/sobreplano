/**
 * The browser's calls for the subsidy profile (SPEC 15b): POST /consents, with a Turnstile
 * token like every POST, and GET /minimum-wages, to show the brackets in pesos. Plain fetch,
 * like the stream: the advisor's bundle carries no API client.
 */
import type { components } from "../api/schema";
import type { TokenSource } from "./stream";
import { TURNSTILE_HEADER } from "./stream";

type ConsentIn = components["schemas"]["ConsentIn"];
type MinimumWageOut = components["schemas"]["MinimumWageOut"];

export const ADVISOR_PROFILE = "advisor_profile";

export type ConsentAnswer = {
  subjectRef: string;
  noticeVersion: number;
  noticeHash: string;
  policyVersion: number;
  granted: boolean;
  ageConfirmed: boolean;
};

export type RecordedConsent = { ok: true; id: string; createdAt: string } | { ok: false };

/** Record one consent event; never rejects. Without a token (when one is needed) nothing goes. */
export async function postConsent(
  baseUrl: string,
  answer: ConsentAnswer,
  token: TokenSource | null,
  fetchImpl: typeof fetch = (...args) => fetch(...args),
): Promise<RecordedConsent> {
  const body: ConsentIn = {
    subject_ref: answer.subjectRef,
    purpose_code: ADVISOR_PROFILE,
    purpose_version: answer.noticeVersion,
    notice_version: answer.noticeVersion,
    notice_hash: answer.noticeHash,
    policy_version: answer.policyVersion,
    granted: answer.granted,
    age_confirmed: answer.ageConfirmed,
    channel: "web",
    locale: "es",
  };
  const headers: Record<string, string> = { "content-type": "application/json" };
  if (token) {
    const value = await token();
    if (!value) return { ok: false };
    headers[TURNSTILE_HEADER] = value;
  }
  try {
    const response = await fetchImpl(`${baseUrl.replace(/\/+$/, "")}/consents`, {
      method: "POST",
      headers,
      body: JSON.stringify(body),
    });
    if (response.status !== 201) return { ok: false };
    const data = (await response.json()) as { id?: unknown; created_at?: unknown };
    if (typeof data.id !== "string" || typeof data.created_at !== "string") return { ok: false };
    return { ok: true, id: data.id, createdAt: data.created_at };
  } catch {
    return { ok: false };
  }
}

/** The minimum wage of a year, or null when the API does not have it or cannot be reached. */
export async function fetchMinimumWage(
  baseUrl: string,
  year: number,
  fetchImpl: typeof fetch = (...args) => fetch(...args),
): Promise<number | null> {
  try {
    const response = await fetchImpl(`${baseUrl.replace(/\/+$/, "")}/minimum-wages`);
    if (!response.ok) return null;
    const wages = (await response.json()) as MinimumWageOut[];
    const wage = Array.isArray(wages) ? wages.find((w) => w.year === year) : undefined;
    return wage && Number.isInteger(wage.amount_cop) && wage.amount_cop > 0 ? wage.amount_cop : null;
  } catch {
    return null;
  }
}
