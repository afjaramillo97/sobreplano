/**
 * What "Siguiendo" says of each followed project (SPEC 17b): its last change in two lines, and
 * the filter and the order of the list. The emails word the same changes in
 * application/alert_email.py.
 */
import { formatArea, formatChange, formatCop, formatDate } from "../format";
import { isOffered } from "../projects";
import type { SearchItem } from "../search";
import type { Follow } from "./api";
import { bogotaDay } from "../legal";

export type Followed = { follow: Follow; item: SearchItem };
export type ChangeText = { title: string; detail: string };

const GONE = "Ya no recibirás avisos, salvo que vuelva al catálogo.";

/** The two lines at the foot of a followed project's card. */
export function changeText({ follow, item }: Followed): ChangeText {
  const change = follow.last_change;
  if (item.status === "sold-out") return { title: "Vendido", detail: GONE };
  if (item.status === "withdrawn") return { title: "Ya no aparece en el sitio de la constructora", detail: GONE };
  if (change === null) {
    if (isOffered(item.status) && item.units.length === 0 && item.projectFrom === null) {
      const again = item.lastPrice ? "vuelva a tener" : "tenga";
      return { title: "Sin cambios", detail: `Te avisamos cuando ${again} precio.` };
    }
    return { title: "Sin cambios", detail: `Lo sigues desde el ${formatDate(bogotaDay(new Date(follow.followed_at)))}.` };
  }
  const on = `el ${formatDate(change.day)}`;
  const area = change.area_m2 === null ? null : formatArea(Number(change.area_m2));
  const price = change.new_price_cop === null ? "" : formatCop(change.new_price_cop);
  switch (change.kind) {
    case "price_up":
    case "price_down": {
      const before = change.old_price_cop ?? 0;
      const move = before > 0 ? ((change.new_price_cop ?? before) / before - 1) * 100 : 0;
      const who = area ? `El apartamento de ${area}` : change.unit ? `La tipología ${change.unit}` : "El precio desde";
      return { title: `${formatChange(move)} ${on}`, detail: `${who} pasó de ${formatCop(before)} a ${price}.` };
    }
    case "first_price":
      return { title: `Publicó su precio ${on}`, detail: `Desde ${price}.` };
    case "new_unit":
      return { title: `Nueva tipología ${on}`, detail: `${area ?? change.unit}, ${price}.` };
    case "unit_sold":
      return { title: `Se vendió una tipología ${on}`, detail: area ? `La de ${area}.` : `${change.unit}.` };
    case "on_sale":
      return { title: `Pasó de lanzamiento a venta ${on}`, detail: "" };
    // The project is on offer again, or its page is a day behind the change.
    case "sold_out":
      return { title: `La constructora lo dio por vendido ${on}`, detail: "" };
    case "withdrawn":
      return { title: `Salió del sitio de la constructora ${on}`, detail: "" };
    case "back":
      return { title: `Volvió al catálogo ${on}`, detail: "" };
  }
}

export type FollowedFilter = "todos" | "cambios" | "fuera";
export type FollowedOrder = "cambio" | "precio" | "nombre";

const FILTERS: Record<FollowedFilter, (followed: Followed) => boolean> = {
  todos: () => true,
  cambios: ({ follow }) => follow.last_change !== null,
  fuera: ({ item }) => !isOffered(item.status),
};

/** How many projects each option of "Mostrar" leaves. */
export function countFollowed(list: readonly Followed[]): Record<FollowedFilter, number> {
  return {
    todos: list.length,
    cambios: list.filter(FILTERS.cambios).length,
    fuera: list.filter(FILTERS.fuera).length,
  };
}

const priceOf = ({ item }: Followed) => (item.units[0] ?? item.projectFrom)?.priceCop ?? Number.POSITIVE_INFINITY;
const byName = (a: Followed, b: Followed) => a.item.name.localeCompare(b.item.name, "es-CO", { numeric: true });
/** The newest first; without a change, after those with one, the last followed first. */
const byChange = (a: Followed, b: Followed) =>
  (b.follow.last_change?.day ?? "").localeCompare(a.follow.last_change?.day ?? "") ||
  b.follow.followed_at.localeCompare(a.follow.followed_at);
const byPrice = (a: Followed, b: Followed) => {
  const [pa, pb] = [priceOf(a), priceOf(b)];
  return pa === pb ? byName(a, b) : pa - pb;
};
const ORDERS: Record<FollowedOrder, (a: Followed, b: Followed) => number> = {
  cambio: byChange,
  precio: byPrice,
  nombre: byName,
};

/** The list as the two selects ask for it. */
export function arrangeFollowed(list: readonly Followed[], filter: FollowedFilter, order: FollowedOrder): Followed[] {
  return list.filter(FILTERS[filter]).sort(ORDERS[order]);
}
