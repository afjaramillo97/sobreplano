import { describe, expect, it, vi } from "vitest";

import { fetchMinimumWage, postConsent } from "../../src/lib/advisor/consents";

const API = "http://localhost:8000/";
const ANSWER = {
  subjectRef: "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d",
  noticeVersion: 1,
  noticeHash: "74dbf30eefc2c20a4824e3968b7311f6f6b082858d3e504c0f37a6e6adfc1c2b",
  policyVersion: 1,
  granted: true,
  ageConfirmed: true,
};

function fetchAnswering(response: Response | Error) {
  const calls: { url: string; init: RequestInit | undefined }[] = [];
  const fetchImpl = vi.fn(async (url: string | URL | Request, init?: RequestInit) => {
    calls.push({ url: String(url), init });
    if (response instanceof Error) throw response;
    return response;
  });
  return { fetchImpl: fetchImpl as typeof fetch, calls };
}

describe("postConsent", () => {
  it("posts the event with a Turnstile token and returns the server's id and time", async () => {
    const { fetchImpl, calls } = fetchAnswering(
      Response.json({ id: "e1", created_at: "2026-12-20T15:00:00Z" }, { status: 201 }),
    );
    const result = await postConsent(API, ANSWER, async () => "token-1", fetchImpl);
    expect(result).toEqual({ ok: true, id: "e1", createdAt: "2026-12-20T15:00:00Z" });
    expect(calls[0]?.url).toBe("http://localhost:8000/consents");
    expect((calls[0]?.init?.headers as Record<string, string>)["x-turnstile-token"]).toBe("token-1");
    expect(JSON.parse(String(calls[0]?.init?.body))).toEqual({
      subject_ref: ANSWER.subjectRef,
      purpose_code: "advisor_profile",
      purpose_version: 1,
      notice_version: 1,
      notice_hash: ANSWER.noticeHash,
      policy_version: 1,
      granted: true,
      age_confirmed: true,
      channel: "web",
      locale: "es",
    });
  });

  it("sends nothing without a token", async () => {
    const { fetchImpl, calls } = fetchAnswering(Response.json({}, { status: 201 }));
    expect(await postConsent(API, ANSWER, async () => null, fetchImpl)).toEqual({ ok: false });
    expect(calls).toHaveLength(0);
  });

  it.each([
    ["a refused event", Response.json({ detail: "the notice hash is not the published one" }, { status: 422 })],
    ["a network failure", new TypeError("offline")],
  ])("fails on %s", async (_, response) => {
    const { fetchImpl } = fetchAnswering(response);
    expect(await postConsent(API, ANSWER, null, fetchImpl)).toEqual({ ok: false });
  });
});

describe("fetchMinimumWage", () => {
  it("finds the year's wage", async () => {
    const { fetchImpl } = fetchAnswering(
      Response.json([
        { year: 2025, amount_cop: 1_423_500, decree: "D", source_url: "https://x" },
        { year: 2026, amount_cop: 1_750_905, decree: "D", source_url: "https://x" },
      ]),
    );
    expect(await fetchMinimumWage(API, 2026, fetchImpl)).toBe(1_750_905);
  });

  it("is null without the year or without the API", async () => {
    expect(await fetchMinimumWage(API, 2027, fetchAnswering(Response.json([])).fetchImpl)).toBeNull();
    expect(await fetchMinimumWage(API, 2026, fetchAnswering(new TypeError("offline")).fetchImpl)).toBeNull();
  });
});
