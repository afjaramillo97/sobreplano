// The <meta> policy of every page with accounts on and off (SPEC 17a, "Worker y CSP").
import { afterEach, describe, expect, it, vi } from "vitest";

interface Csp {
  directives: string[];
  scriptDirective?: { resources: string[] };
  styleDirective?: { resources: string[] };
}

/** The policy astro.config.mjs builds with those variables; the file reads them when loaded. */
async function policy(
  enabled: string | undefined,
  supabaseUrl: string | undefined,
  alerts?: string,
  data?: string,
): Promise<Csp> {
  vi.resetModules();
  vi.stubEnv("PUBLIC_API_URL", "/api");
  vi.stubEnv("PUBLIC_ACCOUNTS_ENABLED", enabled);
  // Always set here: CI has both on for the whole job, and neither builds without accounts.
  vi.stubEnv("PUBLIC_ALERTS_ENABLED", alerts);
  vi.stubEnv("PUBLIC_ACCOUNT_DATA_ENABLED", data);
  vi.stubEnv("PUBLIC_SUPABASE_URL", supabaseUrl);
  vi.stubEnv("PUBLIC_SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test");
  const { default: config } = await import("../../astro.config.mjs");
  return config.security?.csp as Csp;
}

const directive = (csp: Csp, name: string) => csp.directives.filter((d) => d.startsWith(`${name} `));

afterEach(() => vi.unstubAllEnvs());

describe("the policy of every page", () => {
  it.each([undefined, "", "false"])("adds nothing with accounts off (%s)", async (enabled) => {
    const csp = await policy(enabled, "https://ref.supabase.co");
    expect(directive(csp, "connect-src")).toEqual(["connect-src 'self' https://tiles.openfreemap.org"]);
    expect(directive(csp, "frame-src")).toEqual([]);
    expect([csp.scriptDirective, csp.styleDirective]).toEqual([undefined, undefined]);
  });

  it("adds the origins of the sign-in, and only those, with accounts on", async () => {
    const csp = await policy("true", "https://ref.supabase.co/");
    expect(directive(csp, "connect-src")).toEqual([
      "connect-src 'self' https://tiles.openfreemap.org https://accounts.google.com/gsi/ https://ref.supabase.co",
    ]);
    expect(directive(csp, "frame-src")).toEqual([
      "frame-src https://accounts.google.com/gsi/ https://challenges.cloudflare.com",
    ]);
    expect(csp.scriptDirective?.resources).toEqual([
      "'self'",
      "https://accounts.google.com/gsi/client",
      "https://challenges.cloudflare.com",
    ]);
    expect(csp.styleDirective?.resources).toEqual(["'self'", "https://accounts.google.com/gsi/style"]);
  });

  it("does not build with accounts on and no Supabase project", async () => {
    await expect(policy("true", undefined)).rejects.toThrow("PUBLIC_SUPABASE_URL");
  });

  it("does not build with alerts or saving on and accounts off", async () => {
    await expect(policy("false", "https://ref.supabase.co", "true")).rejects.toThrow(
      "PUBLIC_ALERTS_ENABLED needs PUBLIC_ACCOUNTS_ENABLED",
    );
    await expect(policy("false", "https://ref.supabase.co", undefined, "true")).rejects.toThrow(
      "PUBLIC_ACCOUNT_DATA_ENABLED needs PUBLIC_ACCOUNTS_ENABLED",
    );
  });
});
