# Follow and alerts

What changes in the catalog, what is told about it and what is held back (SPEC 17b). For now, the
detector and what it says about the stored history; the email, the tables and the routes arrive with
their steps.

## The detector

`domain/changes.py` compares two photos of the catalog, one per project and per succeeded run of its
developer. It reuses the API's own statuses (`domain/listings.py`) and creates none.

| Change | When |
| --- | --- |
| `price_down`, `price_up` | A unit type against itself, seen in today's run; or the project's own "Desde" when no unit type explains the move |
| `first_price` | A project that never had any price has one: the lowest |
| `new_unit` | A unit type never seen before, in a project that already had prices |
| `unit_sold` | A unit type turns `sold` |
| `on_sale` | `launch` turns `selling` |
| `sold_out`, `withdrawn` | The project's status. Told alone, without that day's prices |
| `back` | From `sold_out` or `withdrawn` to `current` |

What is **not** told, on purpose:

- **`not_published`, and the return from it.** Nobody was told that the project had gone.
- **A rise of the "Desde" when the cheapest unit type was sold or lost its price.**
- **A new unit type with the area of one that has just disappeared:** a rename.
- **A run that failed:** it takes no photo, and the next good one is compared with the last.

### Held for the owner

| Reason | Rule |
| --- | --- |
| `big_move` | A price moved more than 25 % |
| `many_repriced` | More than 30 % of a developer's current projects changed price on one day, and at least 5 |
| `many_leaving` | 3 or more projects of a developer turned `sold_out` or `withdrawn`, or sold a unit type, on one day |

The two mass rules hold **every** change of that developer that day, whatever its kind.

## The history, replayed

Read only (the transaction is `READ ONLY`):

```bash
uv run --env-file .env.cloud python -m sobreplano.interface.cli.replay_changes
uv run --env-file .env.cloud python -m sobreplano.interface.cli.replay_changes --project capital-velvet
```

Run on 2026-12-24 over production: 5,640 unit type prices from 2026-10-28 and 78 project prices from
2026-12-22; 51 good runs of Constructora Capital and 52 of Londoño Gómez.

| Week of | price_down | price_up | first_price | new_unit | unit_sold | withdrawn | sent | held |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2026-10-26 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2026-11-02 | 5 | 4 | 1 | 2 | 0 | 0 | 12 | 0 |
| 2026-11-09 | 5 | 6 | 0 | 1 | 0 | 0 | 12 | 0 |
| 2026-11-16 | 4 | 2 | 0 | 2 | 0 | 0 | 8 | 0 |
| 2026-11-23 | 3 | 6 | 0 | 1 | 0 | 0 | 10 | 0 |
| 2026-11-30 | 14 | 20 | 0 | 13 | 0 | 3 | 7 | 43 |
| 2026-12-07 | 5 | 3 | 0 | 1 | 0 | 0 | 9 | 0 |
| 2026-12-14 | 6 | 19 | 1 | 0 | 0 | 0 | 26 | 0 |
| 2026-12-21 | 0 | 1 | 0 | 0 | 8 | 0 | 1 | 8 |

The kinds count sent and held together. In all, 85 sent and 51 held. The 85 fall on 67 pairs of
project and day, in 27 projects: about 2.5 emails per project in eight weeks, and none for the rest.

### The cases the spec asks about

- **Velvet and Puerto Vallarta (18 Dec): no false alert.** They stopped printing a price per unit
  type, turned `not_published` on the 20th and came back on the 22nd with their own "Desde". Nothing is
  sent: neither their leaving, nor their return, nor Velvet's $619.8 M "Desde" against the $576.3 M of
  its old unit type. The only alert about Puerto Vallarta is a true `first_price` on 17 Dec.
- **Verdeventura (renamed in the 3 Dec run): no false alert.** "Tipo A" and "Tipo B" (46 m²) replace
  three unit types of 46 m² that disappear that day, so neither is new.

### What was held

- **30 Nov, Londoño Gómez, 25 changes** (`many_repriced`, 9 of 15 projects). The first good run after
  four days of failures.
- **3 Dec, Londoño Gómez, 15 changes** (`many_repriced`, 5 of 14).
- **2 Dec, three `withdrawn`** (`many_leaving`): Acuarela del Parque, Art City and Réflex Living. They
  were true, and would have been released.
- **22 Dec, eight `unit_sold`** (`many_leaving`, 3 projects). SPEC 16's scraper had just learned to
  read "Vendido": they had been sold for an unknown time.

### What the history adjusted

- **25 % stays, with little margin.** It never fired. The largest true moves are 24.9 % (Tayrona,
  16 Dec) and 24.5 % (Puerto Sereno, 18 Dec), so a lower threshold would hold real prices.
- **A mass day holds everything of that developer.** Holding only the prices of 30 Nov would have sent
  12 `new_unit`, three of them Verdeventura's.
- **`unit_sold` counts for `many_leaving`.** Without it, the eight of 22 Dec would have gone out.
- **`back` only from `sold_out` or `withdrawn`.** From `not_published` it would have sent 9 returns in
  these weeks, three of them Velvet's.

### What to know before sending

- **Capital's prices come and go.** 25 of the 76 price changes sent return to a price already seen for
  that unit type, all of them Capital's (Bulevar Verde 68 m²: 435.7, 412.6, 435.7, 407.9, 435.7,
  407.9). For Tayrona, Bulevar Verde and Puerto Sereno in December the stored pages were checked: their
  text changes that day, so it is what the developer publishes and not an extraction error.
- **Many moves are tiny.** 20 of the 76 are under 0.5 %, and 3 of those under 0.1 %.

### Limits of the replay

`sale_status` was not stored before 2026-12-22, so today's is used for every day: `sold_out`, `on_sale`
and `back` cannot be measured here, only tested (`tests/unit/domain/test_changes.py`).
`last_listed_on` keeps only the last day, so a project that left the listing and came back would not
show.
