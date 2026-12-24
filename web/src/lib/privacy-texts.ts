/**
 * The legal texts of legal/ for the build (SPEC 15b): read with import.meta.glob, so a new
 * version is a new file and nothing else. Server side only: it runs in the pages' front matter.
 */
import { marked } from "marked";

import {
  bogotaDay,
  latest,
  noticeHash,
  parseNotice,
  parsePolicy,
  type Policy,
  policyInForce,
  versionOf,
} from "./legal";

const profileNotices = import.meta.glob<string>("../../../legal/notices/advisor_profile/v*.es.md", {
  query: "?raw",
  import: "default",
  eager: true,
});
const accountNotices = import.meta.glob<string>("../../../legal/notices/account/v*.es.md", {
  query: "?raw",
  import: "default",
  eager: true,
});
const alertNotices = import.meta.glob<string>("../../../legal/notices/alerts/v*.es.md", {
  query: "?raw",
  import: "default",
  eager: true,
});
const syncNotices = import.meta.glob<string>("../../../legal/notices/account_sync/v*.es.md", {
  query: "?raw",
  import: "default",
  eager: true,
});
const chatNotices = import.meta.glob<string>("../../../legal/notices/advisor_chat/v*.es.md", {
  query: "?raw",
  import: "default",
  eager: true,
});
const policies = import.meta.glob<string>("../../../legal/policy/v*.es.md", {
  query: "?raw",
  import: "default",
  eager: true,
});

/** Markdown of our own files to HTML; inline for one line, blocks for the rest. */
function html(markdown: string, inline = false): string {
  return inline ? marked.parseInline(markdown, { async: false }) : marked.parse(markdown, { async: false });
}

/** Every published policy, newest first. Throws when one still has a placeholder. */
export function loadPolicies(): Policy[] {
  return Object.entries(policies)
    .map(([path, text]) => {
      const policy = parsePolicy(text);
      if (policy.version !== versionOf(path)) {
        throw new Error(`${path} says version ${policy.version}`);
      }
      return policy;
    })
    .sort((a, b) => b.version - a.version);
}

/** The policy that rules on the day of the build; the site is rebuilt every morning. */
export function currentPolicy(): Policy {
  return policyInForce(loadPolicies(), bogotaDay());
}

/** The policy as HTML. */
export function policyHtml(policy: Policy): string {
  return html(policy.body);
}

/** A notice, its hash, its text as HTML and its checkboxes. */
async function noticeOf(files: Record<string, string>) {
  const { version, text } = latest(files);
  const parsed = parseNotice(text);
  return { version, hash: await noticeHash(text), html: html(parsed.body), checkboxes: parsed.checkboxes };
}

/** A notice that also asks the age: the ones for someone who has no account yet. */
async function noticeWithAge(files: Record<string, string>) {
  const { checkboxes, ...notice } = await noticeOf(files);
  if (checkboxes.length !== 2) throw new Error("this notice must ask the age");
  return { ...notice, checkboxes };
}

/** The account's notice (SPEC 17a), with the policy in force; /cuenta/aviso.json serves it. */
export async function loadAccountNotice() {
  return { ...(await noticeWithAge(accountNotices)), policyVersion: currentPolicy().version };
}

/** The notice of the alert emails (SPEC 17b); /cuenta/aviso-correos.json serves it. */
export async function loadAlertNotice() {
  return { ...(await noticeOf(alertNotices)), policyVersion: currentPolicy().version };
}

/** The notice of what the account keeps (SPEC 17b); /cuenta/aviso-datos.json serves it. */
export async function loadSyncNotice() {
  return { ...(await noticeOf(syncNotices)), policyVersion: currentPolicy().version };
}

/** What the advisor's island needs: the profile notice with its hash, and the chat's line. */
export async function loadAdvisorTexts() {
  return {
    notice: await noticeWithAge(profileNotices),
    policyVersion: currentPolicy().version,
    chatNoticeHtml: html(latest(chatNotices).text.trim(), true),
  };
}
