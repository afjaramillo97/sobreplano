import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import ProjectCard, { type CardProject } from "../../src/components/ProjectCard";

const reserva: CardProject = {
  slug: "reserva-de-los-bosques",
  name: "Reserva de los Bosques",
  developer: { name: "Constructora Ejemplo" },
  municipality: "envigado",
  neighborhood: null,
  status: "price-pending",
  launch: true,
};

/** The text of a card, with its hard spaces as plain ones. */
const textOf = (project: CardProject, size: "md" | "sm") =>
  renderToStaticMarkup(createElement(ProjectCard, { project, size }))
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ");

describe.each(["md", "sm"] as const)("the %s card of a launch without a price", (size) => {
  it("says so, with its last price and the day", () => {
    const lastPrice = { priceCop: 2_905_200_000, observedOn: "2026-12-03" };
    const text = textOf({ ...reserva, lastPrice }, size);
    expect(text).toContain("Lanzamiento · sin precio publicado");
    expect(text).toContain("Último precio: $ 2.905,2 millones, el 3 dic 2026");
    expect(text).not.toContain("desde");
  });

  it("names no price if it never had one", () => {
    const text = textOf({ ...reserva, lastPrice: null }, size);
    expect(text).toContain("Lanzamiento · sin precio publicado");
    expect(text).not.toContain("Último precio");
  });
});
