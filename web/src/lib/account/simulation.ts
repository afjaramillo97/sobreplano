/** A simulation in the account and in words: the API's names, and what the windows and "Guardado" say. */
import { maxAffordablePrice } from "../finance";
import { rateEaPct, type StoredFinances } from "../finances-store";
import { formatDecimalInput } from "../finance-fields";
import { formatCop, formatDate } from "../format";
import { bogotaDay } from "../legal";
import { CAJA_LABELS, INCOME_LABELS, type StoredProfile } from "../profile-store";
import type { ReferenceRate } from "../reference-rate";
import type { SavedProfile, SavedSimulation, Simulation } from "./api";
import type { Kept } from "./kept";

export function simulationForApi(finances: StoredFinances): Simulation {
  return {
    income_cop: finances.incomeCop,
    savings_cop: finances.savingsCop,
    vis: finances.housing === "vis",
    months_to_delivery: finances.monthsToDelivery,
    rate_ea_pct: finances.rate.source === "custom" ? finances.rate.eaPct : null,
    years: finances.years,
    down_payment_pct: finances.downPaymentPct,
  };
}

export function simulationFrom(saved: SavedSimulation): Kept<StoredFinances> {
  return {
    savedAt: saved.saved_at,
    value: {
      incomeCop: saved.income_cop,
      savingsCop: saved.savings_cop,
      housing: saved.vis ? "vis" : "no-vis",
      monthsToDelivery: saved.months_to_delivery,
      // The API writes its decimals as text.
      rate:
        saved.rate_ea_pct === null ? { source: "reference" } : { source: "custom", eaPct: Number(saved.rate_ea_pct) },
      years: saved.years,
      downPaymentPct: Number(saved.down_payment_pct),
      updatedAt: saved.saved_at,
    },
  };
}

export function profileFrom(saved: SavedProfile): Kept<StoredProfile> {
  return { savedAt: saved.saved_at, value: { incomeBracket: saved.income_bracket, caja: saved.caja } };
}

/** "24 dic 2026", the day in Bogotá. */
export const dayOf = (iso: string) => formatDate(bogotaDay(new Date(iso)));

/** "Puedes comprar hasta", with today's rate: it is never kept. Null without both amounts. */
export function maxPriceCop(finances: StoredFinances, reference: ReferenceRate): number | null {
  const { incomeCop, savingsCop, years, downPaymentPct } = finances;
  if (incomeCop === null || savingsCop === null) return null;
  const rate = rateEaPct(finances, reference);
  return maxAffordablePrice({ monthlyIncomeCop: incomeCop, savingsCop, rateEaPct: rate, years, downPaymentPct })
    .maxPriceCop;
}

// Every decimal: two versions may differ only in one.
const pct = (value: number) => `${formatDecimalInput(value)}\u00a0%`;
const pesos = (value: number | null) => (value === null ? "Sin escribir" : formatCop(value));
const housing = (finances: StoredFinances) => (finances.housing === "vis" ? "VIS" : "No VIS");
const months = (count: number) => `${count} ${count === 1 ? "mes" : "meses"}`;

export type Row = readonly [label: string, value: string];

/** The rows of "Tu simulación" in "Guardado". */
export function simulationRows(finances: StoredFinances, reference: ReferenceRate): Row[] {
  const { rate, monthsToDelivery } = finances;
  const credit = [`${finances.years} años`, `${pct(finances.downPaymentPct)} de cuota inicial`];
  if (rate.source === "custom") credit.push(`tasa del ${pct(rate.eaPct)} E.A.`);
  return [
    ["Ingreso del hogar", pesos(finances.incomeCop)],
    ["Ahorro", pesos(finances.savingsCop)],
    ["Vivienda", housing(finances)],
    ["Crédito", credit.join(", ")],
    ...(monthsToDelivery === null ? [] : [["Entrega", `En ${months(monthsToDelivery)}`] as const]),
    ["Puedes comprar hasta", pesos(maxPriceCop(finances, reference))],
  ];
}

export function profileRows(profile: StoredProfile): Row[] {
  return [
    ["Ingresos del hogar", INCOME_LABELS[profile.incomeBracket]],
    ["Caja", CAJA_LABELS[profile.caja]],
  ];
}

/** One of the two cards of the window. */
export type Version = { title: string; day: string | null; newest: boolean; rows: Row[] };
/** "Tienes dos simulaciones distintas": the two versions, and what is the same in both. */
export type Versions = { title: string; account: Version; browser: Version; equal: string | null; choose: string };

/** `changedAt` is null when the browser does not know when: then neither is said to be newer. */
function cards(savedAt: string, changedAt: string | null, account: Row[], browser: Row[]) {
  const later = changedAt !== null && Date.parse(changedAt) > Date.parse(savedAt);
  return {
    account: { title: "En tu cuenta", day: dayOf(savedAt), newest: changedAt !== null && !later, rows: account },
    browser: { title: "En este navegador", day: changedAt && dayOf(changedAt), newest: later, rows: browser },
  };
}

const list = new Intl.ListFormat("es-CO", { type: "conjunction" });

export function simulationVersions(
  kept: Kept<StoredFinances>,
  here: StoredFinances,
  changedAt: string | null,
  reference: ReferenceRate,
): Versions {
  // What may differ apart from the amounts: its row, and how the line under the cards says it when
  // both have the same (null: nothing worth saying).
  const rest: { label: string; value: (f: StoredFinances) => string; same: (f: StoredFinances) => string | null }[] = [
    { label: "Vivienda", value: housing, same: housing },
    { label: "Plazo", value: (f) => `${f.years} años`, same: (f) => `${f.years} años` },
    {
      label: "Cuota inicial",
      value: (f) => pct(f.downPaymentPct),
      same: (f) => `${pct(f.downPaymentPct)} de cuota inicial`,
    },
    {
      label: "Tasa",
      value: (f) => (f.rate.source === "custom" ? `${pct(f.rate.eaPct)} E.A.` : "La de referencia"),
      same: (f) => (f.rate.source === "custom" ? `tasa del ${pct(f.rate.eaPct)} E.A.` : null),
    },
    {
      label: "Entrega",
      value: (f) => (f.monthsToDelivery === null ? "Sin escribir" : `En ${months(f.monthsToDelivery)}`),
      same: (f) => (f.monthsToDelivery === null ? null : `entrega en ${months(f.monthsToDelivery)}`),
    },
  ];
  const differs = rest.filter(({ value }) => value(kept.value) !== value(here));
  const equal = rest.flatMap((field) => (differs.includes(field) ? [] : (field.same(here) ?? [])));
  const rows = (f: StoredFinances): Row[] => [
    ["Ingreso", pesos(f.incomeCop)],
    ["Ahorro", pesos(f.savingsCop)],
    ...differs.map(({ label, value }) => [label, value(f)] as const),
    ["Puedes comprar hasta", pesos(maxPriceCop(f, reference))],
  ];
  return {
    title: "Tienes dos simulaciones distintas",
    ...cards(kept.savedAt, changedAt, rows(kept.value), rows(here)),
    equal: equal.length > 0 ? `Lo demás es igual: ${list.format(equal)}.` : null,
    choose: "Usar esta simulación",
  };
}

export function profileVersions(kept: Kept<StoredProfile>, here: StoredProfile, changedAt: string | null): Versions {
  return {
    title: "Tienes dos perfiles distintos",
    ...cards(kept.savedAt, changedAt, profileRows(kept.value), profileRows(here)),
    equal: null,
    choose: "Usar este perfil",
  };
}
