/** The permissions of an account, as GET /me lists them: every answer, oldest first (SPEC 17b). */
import type { Permission } from "./api";

/** The last answer to a permission, a yes or a withdrawal; null when it was never asked. */
export function lastAnswer(permissions: readonly Permission[], purpose: string): Permission | null {
  return permissions.findLast((event) => event.purpose_code === purpose) ?? null;
}
