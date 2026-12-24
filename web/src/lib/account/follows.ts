/**
 * The page's one FollowStore (SPEC 17b). Every heart loads this module at once, so the API's client
 * comes with import(), only for whoever is signed in; what a click does lives in following.ts.
 */
import { FollowStore } from "./follow-store";

export const follows = new FollowStore(async () => (await import("./api")).accountClient());
