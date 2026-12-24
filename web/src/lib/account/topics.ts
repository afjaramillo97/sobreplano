/** When the news about the minimum wage is offered (SPEC 17b): the site is rebuilt every morning. */
import { bogotaDay } from "../legal";

/** December, when it is agreed, and January, when it starts. */
export function isWageSeason(now: Date = new Date()): boolean {
  const month = bogotaDay(now).slice(5, 7);
  return month === "12" || month === "01";
}
