# Follow and alerts

What changes in the catalog, what is told about it and what is held back (SPEC 17b).

## Every day

Two tasks of the maintenance Lambda, after the scrapers:

1. **`detect_changes`**, at 6:53, compares the catalog with its photo (`project_states`) and stores what changed
   (`project_changes`). Only the developers with a good run that day; one already photographed that day
   is left alone, or a single run would count as two. It also records which projects each saved search
   has started to find, never one seen for the first time that day nor one with a held change.
2. **`send_alerts`** at 9:23, Monday to Saturday and never on a holiday of Colombia
   (`domain/working_days.py`, with the `holidays` package). What changes on a Sunday or a holiday waits
   for the next working day. An email that covers several days tells the net change
   (`domain/digest.py`): a price that fell and came back is not told.

**Why 9:23** (chosen 2026-12-24, before the first email). Studies of marketing emails put most opens
between 9 and 11 in the morning ([MailerLite](https://www.mailerlite.com/blog/best-time-to-send-email),
2.1 million campaigns), with small differences between hours; none is about Colombia or property alerts.
Clicks may be higher in the evening, but Ley 2300 de 2023 ends the day at 19:00, and at 15:00 on Saturday.
We cannot measure it here: the emails have no pixel nor tracked links. The hour is in two places,
`infra/variables.tf` and `SEND_AT`, and a test compares them.

```
uv run --env-file .env python -m sobreplano.interface.cli.detect_changes          # print; --apply keeps
uv run --env-file .env python -m sobreplano.interface.cli.send_alerts             # print; --send sends
uv run --env-file .env python -m sobreplano.interface.cli.release_changes         # what is waiting
uv run --env-file .env python -m sobreplano.interface.cli.release_changes \
    --developer constructora-capital --day 2026-12-24 --release                   # or --discard
```

**In shadow for two weeks** (`ALERTS_MODE=shadow`, the default). The owner gets the emails of someone
who follows every project, and nobody else gets anything: "[Sombra]", the daily one, and on the first
working day of the week also "[Sombra semanal]", with the net change since the previous weekly one.
Each only if it has something to tell. With `ALERTS_MODE=live` each account gets its own.

**The site shows nothing of this meanwhile.** `PUBLIC_ALERTS_ENABLED`, a variable of the site's build,
stays off until the shadow ends and the policy's version 4, which covers the alerts, rules
(2027-01-08): a heart promises an email. Then, in this order: `ALERTS_MODE=live`,
`PUBLIC_ALERTS_ENABLED=true` and `deploy-web.yml`. What the site does is in `docs/frontend.md`.
The notice asked is `alerts` v2, seeded by migration `0020`: nobody was ever shown v1.

**Held changes** reach the owner the same day, with the two commands that decide. Released, they leave
in the next email; discarded, neither the wrong price nor its end is ever told.

What each one needs in AWS, and the order to turn it on: `docs/deploy.md`, "Alerts by email".

## The email

**Weekly unless the person asks for the daily one.** The weekly one leaves on the first working day of
the week. `AlertPreferences` is the only place with the defaults: an account that never chose has no row.

Who gets one: an account whose last answer to the `alerts` notice in force is yes, not paused, on its
day, and with something to tell. It covers from the latest of its last email, its permission, its
resuming and, for each project, the day it was followed. A search tells only what it still finds.

- **A price that comes back says so:** "Apartamento 68 m²: volvió a $ 435.700.000, el precio que tenía
  el 10 dic (estaba en $ 407.900.000, +6,8 %)", if that
  same unit type (or the project's "Desde") was already seen at that price before moving away from it.
  The day is the last one it was observed, from `price_observations` or `project_price_observations`,
  told or not. It is worked out when the change is read, so nothing more is stored.
- **Once a day.** The `alert_sends` row is committed before SES is called, so an email may be lost
  but never repeated. One that fails does not stop the others; the run ends in error and the alarm fires.
- **The way out.** `List-Unsubscribe` and `List-Unsubscribe-Post` (RFC 8058) for the mail client's own
  button, and a link to `/alertas/baja/` whose token goes after `#`, so no server logs it. The mailer
  writes the `List-*` headers whole: Python would fold a URL that long into an encoded word that mail
  clients do not read.
- **Bounces and complaints.** SES publishes them in SNS, which invokes the maintenance Lambda: a
  permanent bounce or a complaint pauses that account (`paused_reason`); a full mailbox does not.
  SES's own suppression list is off for these emails: it would stop the sign-in codes of that person
  too, and turning the alerts back on in `/cuenta/` would do nothing.
- **No tracking.** No image and no pixel. The project links carry nothing about the person, and the
  logs hold totals only.

| Variable | What for |
| --- | --- |
| `ALERTS_MODE` | `shadow` or `live` |
| `ALERT_LINK_KEY` | Signs the unsubscribe links. Never changed. Without it, live mode and the news send nothing |
| `ALERT_EMAIL_FROM` | `alertas@viviendasobreplano.com`, apart from the sign-in codes |
| `ALERT_CONFIGURATION_SET` | The SES configuration set that publishes bounces and complaints |

## News

About subsidies or the year's minimum wage, for who turned that topic on. A person writes each one
in `news/` (format in `news/README.md`); the corpus watch only says that something happened.

```
uv run --env-file .env python -m sobreplano.interface.cli.send_news 2027-01-08-wage   # print; --send sends
```

1. Merge the file to `main`; `deploy-api.yml` bakes `news/` into the maintenance image.
2. Run **`send-news.yml`** by hand with the file's name. The dry run writes how many would get it and
   mails the owner a sample, as someone who follows every project would see it.
3. Approve the `alerts` environment and it is sent. Without a required reviewer there, the workflow stops.

- **It needs no shadow period and ignores `ALERTS_MODE`:** the text is reviewed, not detected.
- **When.** On working days from 10:00 to 19:00, to 15:00 on Saturday: after the alerts of 9:23.
- **One email a day at most**, as the notice says. Who already got one that day is left for another:
  the workflow says how many, and running it again on another day reaches only them.
- **About the wage**, it adds which of the followed projects are under that year's VIS cap and which are
  not, by the lowest price already told. The year must be in `minimum_wages`, or nothing is sent. It says
  that only the developer can confirm that a project is VIS.
- **Never twice.** `alert_sends` keeps the file's name for each account, committed before the email
  leaves. A correction is a new file.

## The detector

`domain/changes.py` compares two photos of the catalog, one per project and per succeeded run of its
developer. It reuses the API's own statuses (`domain/listings.py`) and creates none.

| Change | When |
| --- | --- |
| `price_down`, `price_up` | A unit type against itself; or the project's own "Desde" when no unit type explains the move |
| `first_price` | A project that never had a price has one, or a launch without a current price publishes again, even the same price: the lowest |
| `new_unit` | A unit type never seen before, in a project that already had prices |
| `unit_sold` | A unit type turns `sold` |
| `on_sale` | `launch` turns `selling` |
| `sold_out`, `withdrawn` | The project's status. Told alone, without that day's prices |
| `back` | From `sold_out` or `withdrawn` to `current`. If its departure is still held, both are discarded |

**A price counts when two good runs in a row see it**, the same, for the four kinds that carry one.
`sold_out`, `unit_sold` and `back` need two runs too: a page misread on one day says nothing.
It is compared with **the last price told**, not with yesterday's, and a move under **0.5 %** is not
told: it stays compared with that price, so small moves add up. The photo remembers what was told
(`told_price_cop`, `told_from_price_cop`, `awaiting_price`, `told_sold`, `told_gone`). A held change counts as told, so it is
not found again every day. Discarding one (`discard` in `domain/changes.py`) puts the earlier price back
and remembers the refused one, so neither the failure nor its end is told.

**The saved searches see the prices already told** (`as_told`), not today's: a price of one day puts no
project in range. A project found when the search was saved is not told, unless it stops passing and
starts again: then it is, once. One that only lost its prices never stopped.

What is **not** told, on purpose:

- **`not_published`, and the return from it.** Nobody was told that the project had gone.
- **A rise of the "Desde" when the cheapest unit type was sold or lost its price.**
- **A new unit type with the area of one that has just disappeared:** a rename.
- **A run that failed:** it takes no photo, and the next good one is compared with the last.

### Held for the owner

| Reason | Rule |
| --- | --- |
| `big_move` | A price moved more than 25 % since the last one told |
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
| 2026-11-02 | 0 | 1 | 1 | 2 | 0 | 0 | 4 | 0 |
| 2026-11-09 | 3 | 3 | 0 | 0 | 0 | 0 | 6 | 0 |
| 2026-11-16 | 3 | 2 | 0 | 3 | 0 | 0 | 8 | 0 |
| 2026-11-23 | 0 | 4 | 0 | 1 | 0 | 0 | 5 | 0 |
| 2026-11-30 | 8 | 17 | 0 | 13 | 0 | 3 | 5 | 36 |
| 2026-12-07 | 2 | 3 | 0 | 1 | 0 | 0 | 6 | 0 |
| 2026-12-14 | 3 | 16 | 0 | 0 | 0 | 0 | 19 | 0 |
| 2026-12-21 | 1 | 0 | 1 | 0 | 8 | 0 | 2 | 8 |

The kinds count sent and held together. The replay takes every held change as released.

### Before and after the two-run rule

The first version told a price the day it was seen, against the previous photo.

| Week of | sent before | sent now | held before | held now |
| --- | ---: | ---: | ---: | ---: |
| 2026-10-26 | 0 | 0 | 0 | 0 |
| 2026-11-02 | 12 | 4 | 0 | 0 |
| 2026-11-09 | 12 | 6 | 0 | 0 |
| 2026-11-16 | 8 | 8 | 0 | 0 |
| 2026-11-23 | 10 | 5 | 0 | 0 |
| 2026-11-30 | 7 | 5 | 43 | 36 |
| 2026-12-07 | 9 | 6 | 0 | 0 |
| 2026-12-14 | 26 | 19 | 0 | 0 |
| 2026-12-21 | 1 | 2 | 8 | 8 |
| **Total** | **85** | **55** | **51** | **44** |

| | before | now |
| --- | ---: | ---: |
| Price changes sent | 76 | 46 |
| Of them, back to a price already seen | 25 | 13 |
| Pairs of project and day (one email each, for who follows only that project) | 67 | 42 |
| Projects with something sent | 27 | 22 |

### The cases the spec asks about

- **Velvet and Puerto Vallarta (18 Dec): no false alert.** They stopped printing a price per unit
  type, turned `not_published` on the 20th and came back on the 22nd with their own "Desde". Nothing is
  sent about Velvet: neither its leaving, nor its return, nor its $619.8 M "Desde" against the $576.3 M
  of its old unit type. Puerto Vallarta had its first price for one day (17 Dec), so its `first_price`
  is told on 23 Dec, when two runs have seen it.
- **Verdeventura (renamed in the 3 Dec run): no false alert.** "Tipo A" and "Tipo B" (46 m²) replace
  three unit types of 46 m² that disappear that day, so neither is new.
- **San Agustín (244.3, 208.8 and 244.3 on 13, 14 and 15 Dec): nothing is sent.** The first version
  sent two emails.
- **Reserva de los Bosques:** a launch, priced at $2,905.2 M until 3 Dec. Its next price will be a
  `first_price`, even if it is the same.

### What was held

- **1 Dec, Londoño Gómez, 20 changes** (`many_repriced`, 7 of 15 projects). The site after four days of
  failures, seen by its second good run.
- **4 Dec, Londoño Gómez, 13 changes** (`many_repriced`, 5 of 14).
- **2 Dec, three `withdrawn`** (`many_leaving`): Acuarela del Parque, Art City and Réflex Living. They
  were true, and would have been released.
- **23 Dec, eight `unit_sold`** (`many_leaving`, 3 projects). SPEC 16's scraper had just learned to
  read "Vendido": they had been sold for an unknown time.

### The limits, checked against this history

- **25 % stays.** It never fires. The largest moves sent are Tayrona (−19.9 % and then +24.9 %) and
  Puerto Sereno (−19.8 % and +24.5 %), all published by the developer. The limit is tighter for a price
  that comes back: a fall of 20 % needs a rise of 25 % to return. A larger offer would be sent, and its
  end held until the owner releases it.
- **30 % and 5 projects stay.** The two days held had 47 % and 36 %; the next busiest day of any
  developer has 16 % (4 of 25). The 4 Dec day is at the minimum of 5: with 6 it would have gone out.
- **3 projects leaving stays.** Two runs filter a one-day misreading; the limit is for a scraper that
  reads every page wrong, or suddenly right, and goes on doing it.
- **A mass day holds everything of that developer.** Holding only the prices of 1 Dec would have sent
  12 `new_unit`, three of them Verdeventura's.
- **`unit_sold` counts for `many_leaving`.** Without it, the eight of 23 Dec would have gone out.
- **`back` only from `sold_out` or `withdrawn`.** From `not_published` it would have sent 9 returns in
  these weeks, three of them Velvet's.

### What to know before sending

- **Capital's prices still come and go, more slowly.** 13 of the 46 price changes sent return to an
  earlier price after at least two runs: Bulevar Verde 68 m² has five (435.7, 412.6, 435.7, 407.9,
  435.7, 407.9). For Tayrona, Bulevar Verde and Puerto Sereno in December the stored pages were checked:
  their text changes that day, so it is what the developer publishes and not an extraction error.
- **`on_sale` is told the first time a run reads it**; `withdrawn` already takes three runs.

### Limits of the replay

`sale_status` was not stored before 2026-12-22, so today's is used for every day: `sold_out`, `on_sale`
and `back` cannot be measured here, only tested (`tests/unit/domain/test_changes.py`).
`last_listed_on` keeps only the last day, so a project that left the listing and came back would not
show.
