# News

The emails about housing subsidies and the year's minimum wage, for who turned that topic on
(SPEC 17b). **A person writes or reviews each one.** The corpus watch only says that something
happened (`docs/regulations.md`); nothing is sent by itself.

One file per email, in Spanish: `{date}-{topic}.es.md`, with the topic `subsidy` or `wage`. The
name is also what keeps it from reaching anyone twice, so a correction is a new file.

```markdown
---
title: "El asunto del correo, hasta 120 caracteres"
source: "Decreto 1469 de 2025, Ministerio del Trabajo"
source_url: https://www.example.gov.co/decreto.pdf
wage_year: 2026
---

Un párrafo, con **negrita** y [un enlace](https://viviendasobreplano.com/normas/).

- Una lista, si hace falta.
```

- `wage_year` goes only in `wage`, and that year must be in `minimum_wages`: the email adds which of
  the projects each person follows are under the VIS cap of that year. Merge the watch's wage PR first.
- A bracket that is not a link, or HTML, stops it: a gap like `[monto]` never leaves.
- Amounts only from the official text. Never the person's income nor caja: we do not use them here.

How to send one: `docs/alerts.md`.
