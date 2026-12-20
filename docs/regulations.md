# Regulations corpus

The advisor answers questions about VIS and VIP caps, housing subsidies, credit and buyer protection only from this corpus (SPEC 15a). The list lives in [`corpus/manifest.yaml`](../corpus/manifest.yaml), the text of every official passage version in [`corpus/texts/`](../corpus/texts/) and our own explanations in [`corpus/fichas/`](../corpus/fichas/). This page records where every text comes from, how it was verified, and what is still open.

Everything below was checked by hand on **2026-12-08**.

## Source and licence policy

- **Official texts** (laws, decrees, resolutions, circulars) are free to reproduce under article 41 of Ley 23 de 1982. They are taken only from the issuing authority or an official gazette: `minvivienda.gov.co`, `funcionpublica.gov.co`, `sedeelectronica.sic.gov.co`, and `alcaldiabogota.gov.co` (the district's official compilation) for dates and the 2026 minimum wage.
- **Never compilations with their own notes**: the Cancillería normograma declares its notes, concordances and presentation protected. Croma may be used to discover amendments, not to take text.
- **Everything else is cited, not copied**: cajas, the FNA, banks, the press, and also the Ministry's own press releases, which are not administrative acts. They enter through a ficha written in our words that links to them.
- **Amounts stay in SMMLV**, as in the norm. No ficha carries pesos; the advisor converts with `smmlv_to_cop` and the `minimum_wages` table.

## Documents

| Slug | What | Status (verified) | Source |
| --- | --- | --- | --- |
| `ley-2294-2023` | Art. 293: VIS 135 SMMLV, VIP 90, 150 where already set, 175/110 in urban renewal | in force | [Función Pública](https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=209510) |
| `decreto-1077-2015` | Arts. 2.1.9.1, 2.1.11.1, 2.1.1.1.1.1.8 (num. 2), 2.1.1.4.1.2.1, 2.1.1.4.1.3.1, 2.1.1.4.1.4.2, 2.1.1.4.2.3 | in force, versions below | each version from its own decree |
| `circular-fonvivienda-0012-2024` | Coverage quotas exhausted; VIP pre-assignment closed; new Mi Casa Ya applications suspended | in force | [MinVivienda](https://www.minvivienda.gov.co/sites/default/files/normativa/circular-0012-16-12-2024.pdf) |
| `circular-fonvivienda-0005-2026` | Last dates for the 2026 pre-assigned households (15 Oct, 22 Oct, 23 Nov 2026) | in force, its dates have passed | [MinVivienda](https://minvivienda.gov.co/sites/default/files/normativa/circular-0005-2026.pdf) |
| `proyecto-decreto-tope-vis-2026` | Draft: 135 SMMLV nationwide, price fixed in pesos from the reservation, repeal of the 150 SMMLV lists | draft, not issued | [MinVivienda (.doc)](https://www.minvivienda.gov.co/system/files/consultasp/decreto-tope-general-valor-vis-9-01-2026-limpio-5-pm-8-articulos.doc) |
| `ley-546-1999` | Arts. 17 (loan conditions, prepayment without penalty; numeral 3 as modified by Ley 2079 de 2021) and 21 (duty to inform). Art. 3 (UVR) is out: part of it was struck down (C-955 de 2000) and the compilation does not mark which | in force | [Función Pública](https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=180) |
| `ley-1796-2016` | Arts. 6 (occupancy certificate), 8 and 9 (cover for the buyer's patrimonial damages) | in force | [Función Pública](https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=78234) |
| `circular-externa-sic-004-2024` | Num. 2.16.1 and 2.16.2: what housing advertising and sales must disclose; price in pesos | in force since 2025-02-12 | [SIC](https://sedeelectronica.sic.gov.co/sites/default/files/normativa/Circular%20Externa%20No.%20004%20del%2012%20de%20noviembre%20de%202024%20%281%29.pdf) |
| 6 fichas | VIS and VIP, caja subsidy, credit and FNA, cesantías, special conditions, Mi Casa Milagro | see each ficha | `corpus/fichas/` |

### Versions of Decreto 1077 de 2015

Each version takes its text from the decree that wrote it, because Función Pública's compiled 1077 does not include the 2025 changes (Decretos 0583, 0584 and 0775) and drops content: its article 2.1.9.1 lists eight municipalities for "Medellín (9 municipios)" and leaves out Medellín itself, and the caja tables of 2.1.1.1.1.1.8 are missing.

| Article | Version | In force | Written by |
| --- | --- | --- | --- |
| 2.1.9.1 (150 SMMLV municipalities) | 1 | 2022-08-05 to 2025-05-29 | Decreto 1607 de 2022 |
| | 2 | from 2025-05-30 | Decreto 0584 de 2025, art. 1 (same nine municipalities, adds San Andrés rural VIS at 280 SMMLV) |
| 2.1.11.1 (financing share, first payment) | 1 | 2021-03-09 to 2025-05-29 | Decreto 257 de 2021 (first payment 40 % for VIS, 30 % otherwise) |
| | 2 | from 2025-05-30 | Decreto 0583 de 2025, art. 1 (40 % for all) |
| 2.1.1.1.1.1.8, num. 2 (caja subsidy caps) | 1 | from 2019-08-26 | Decreto 1533 de 2019; Decreto 0775 de 2025, art. 3, restated it unchanged (30 and 20 SMMLV for new homes). `amended_by` and the ficha name both decrees |
| 2.1.1.4.1.2.1 (Mi Casa Ya amount) | 1 | 2023-04-04 to 2025-07-08 | Decreto 490 de 2023, art. 1 |
| | 2 | from 2025-07-09 | Decreto 0775 de 2025, art. 8 (adds used homes for special groups) |
| 2.1.1.4.1.3.1 (beneficiaries) | 1 | 2023-04-04 to 2025-07-08 | Decreto 490 de 2023, art. 3 |
| | 2 | from 2025-07-09 | Decreto 0775 de 2025, art. 11 (adds parágrafos 3 and 4) |
| 2.1.1.4.1.4.2 (home value) | 1 | 2023-04-04 to 2025-07-08 | Decreto 490 de 2023, art. 5 |
| | 2 | from 2025-07-09 | Decreto 0775 de 2025, art. 15 (drops the definition of a new home) |
| 2.1.1.4.2.3 (coverage subject to availability) | 1 | from 2025-07-09 | Decreto 0775 de 2025, art. 19 |

Decreto 0775 de 2025 was published in Diario Oficial 53.175 on 2025-07-08 and applies from the next day; Decretos 0583 and 0584 de 2025 in Diario Oficial 53.132 on 2025-05-29, also from the next day.

Barbosa was on the 150 SMMLV list of Decreto 1467 de 2019 and left it with Decreto 1607 de 2022; the 2019 version is not in the corpus.

## Minimum wages

| Year | SMMLV | Decree | Source |
| --- | --- | --- | --- |
| 2024 | 1.300.000 | Decreto 2292 de 2023 | [Función Pública](https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=227530) |
| 2025 | 1.423.500 | Decreto 1572 de 2024 (Diario Oficial 52.980, 2024-12-24) | [Función Pública](https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=257156) |
| 2026 | 1.750.905 | Decreto 1469 de 2025 (Diario Oficial 53.350, 2025-12-29) | [Alcaldía de Bogotá](https://www.alcaldiabogota.gov.co/sisjur/normas/Norma1.jsp?i=191925) |

The 2026 decree was suspended by the Consejo de Estado on 2026-02-12. The transitory Decreto 0159 de 2026 (2026-02-19) kept the same amount, and the Consejo de Estado revoked the suspension in July 2026, so Decreto 1469 de 2025 governs again. The validity of the 23 % raise is still awaiting a final ruling. The amount was the same throughout the year.

## Caja subsidy brackets (SPEC 15b)

`subsidy_brackets:` in `corpus/manifest.yaml`, in SMMLV, each row with the document and heading
of the passage behind it (Decreto 1077 de 2015, art. 2.1.1.1.1.1.8, numeral 2):

| Bracket | Household income | Maximum caja subsidy | Share of the price |
| --- | --- | --- | --- |
| `up_to_2` | up to 2 SMMLV | 30 SMMLV | at most 90 % (art. 2.1.1.1.1.1.9) |
| `over_2_up_to_4` | more than 2 and up to 4 SMMLV | 20 SMMLV | at most 90 % |

`ingest_regulations` loads them like the minimum wages (dry run by default, `--apply` to write)
and stops with a problem when the cited passage is not in the corpus for the bracket's whole
validity. Over 4 SMMLV there is no row: `caja_subsidy_bracket` says so.

## What changed from the spec's initial list

- **2026 minimum wage decree:** it is Decreto 1469 de 2025, not 0159 de 2026 (that one was transitory).
- **VIS cap:** article 293 of Ley 2294 already sets 135 SMMLV as the general rule; 150 SMMLV survives only where it had been set before (parágrafo primero). The January 2026 draft would have removed the 150 SMMLV exception. It is **not** among the decrees the Ministry issued in 2026 (its decree list, read on 2026-12-08, runs to Decreto 1493 of 2026-10-06), so it stays a `draft`.
- **150 SMMLV list:** the current version is Decreto 0584 de 2025, art. 1, not 1607 de 2022 (which now gives version 1).
- **Mi Casa Ya in 2025:** Decreto 0775 de 2025 rewrote almost every Mi Casa Ya and coverage article; it is the source of the current versions. The program is now called "Programa de Promoción de Acceso a la Vivienda de Interés Social (antes Mi Casa Ya)".
- **Circulars of 2025 and 2026:** Circular 0005 de 2026 closed the 2026 pre-assignments (last date 2026-11-23). No 2025 circular on the closing was found; Circular 0016 de 2025 (a call for new VIS and VIP projects, modified by Circular 0004 de 2026) is pending review.
- **Decreto 1379 de 2026 is out:** it creates the Fondo Milagro for the reconstruction after the 2026-08-10 earthquake (Caldas, Chocó, Quindío, Risaralda, Valle del Cauca), and does not mention housing subsidies. Mi Casa Milagro enters as an `announcement` ficha written in our words: the official announcement gives no amounts, no requirements and no regulation, and says it depends on the 2026-2030 development plan. The "30 SMMLV" figure comes from the press only.
- **FRECH coverage:** Resolutions 0695, 0696, 0927 and 0928 de 2026 only adjust the coverages of 2012-2022 cohorts. No new coverage is open; Circular 0012 de 2024 states the Mi Casa Ya coverages ran out. No FRECH resolution enters the corpus.
- **Ley 546 de 1999 has no leasing article:** leasing habitacional comes from Ley 795 de 2003 and Decreto 2555 de 2010. The corpus covers leasing through article 2.1.11.1 (its paragraph applies the 40 % cap to leasing); Ley 795 is left out.

## How texts enter (decided in step 4)

- **Reviewed transcriptions.** Several official PDFs are scans with bad OCR (Decreto 0583 de 2025 loses whole words, Decreto 0775 de 2025 damages article numbers, the SIC circular drops accents), and Función Pública's compiled texts drop words too (its Decreto 490 de 2023 reads "Para todos los el valor la vivienda el establecido…"). So the text of every version is a file in `corpus/texts/<document>/<heading>.v<version>.txt`, transcribed from the cleanest copy available (the Diario Oficial pages hosted by the Rama Judicial, the Alcaldía de Bogotá's compilation, the born-digital PDFs) and reviewed against the official source. Notes of the compilations (vigencias, "Ver…", "Declarado EXEQUIBLE…") and footnotes are left out.
- **Word check.** The ingestion downloads each official source, keeps its fingerprint and fails if fewer than 90 % of a transcription's words (three letters or more, without accents) appear in its source plus the sources of the article's earlier versions. Two sources cannot be compared and are listed on every dry run, so their transcriptions are reviewed by eye: the ministry's PDF of Decreto 490 de 2023 (a scan without a text layer) and the VIS draft (a Word file).
- **Passage validation.** `validate_passage` keeps the SPEC 10 rules (no markup, links or e-mails) but matches injection by phrase, because legal text says "sistema" and "instrucciones" plainly.
- **TLS.** `www.minvivienda.gov.co` does not send the GlobalSign GCC R46 AlphaSSL CA 2025 intermediate, and `www.funcionpublica.gov.co` sends a Sectigo intermediate for a Let's Encrypt certificate. Both public intermediates are in `src/sobreplano/infrastructure/regulations/intermediates.pem` (with their origin, fingerprint and expiry) and are added to certifi for the ingestion only. When a host renews its certificate under another intermediate, the ingestion fails with `CERTIFICATE_VERIFY_FAILED` and the bundle needs that intermediate.
- **Full text.** `tsv` weighs the heading (A) above the text (B): `ts_rank` has no IDF, so without the weight a ficha that repeats "Decreto 1077" outranks the article whose heading is the number asked for (step 9).
- **Parts.** A version longer than about 400 tokens is stored in parts (`part` 1, 2, …) cut between paragraphs, each opening with the last sentence of the one before.

## Open points

- **Dates to confirm against the Diario Oficial:** Decreto 1607 de 2022 (assumed 2022-08-05) and Decreto 1533 de 2019 (assumed 2019-08-26); both apply from their publication.
- **Circular 0016 de 2025** (a call for subsidies in new VIS and VIP projects, modified by Circular 0004 de 2026) is not in the corpus yet.

## Ingesting

```bash
uv run --env-file .env python -m sobreplano.interface.cli.ingest_regulations            # dry run
uv run --env-file .env python -m sobreplano.interface.cli.ingest_regulations --apply    # write
uv run --env-file .env python -m sobreplano.interface.cli.ingest_regulations --check    # sources and reviews
```

For the cloud database use `--env-file .env --env-file .env.cloud`: `.env.cloud` sets the database and `.env` the `OPENAI_API_KEY` that `--apply` needs (the later file wins). The cloud corpus was first loaded on 2026-12-09 (85 passages, 23,476 tokens). The dry run downloads every official source
(user agent `SobreplanoBot/0.1`, `robots.txt`, 2 s between requests), checks every transcription
against its source, lists the sources it cannot compare word by word, and prints the plan: new
passages, passages whose text changes, passages whose dates or origin change, passages that get
`valid_to`, and what is deleted. It writes nothing and embeds nothing. `--apply` writes the same
plan and embeds only new or changed text (title and heading included), so a second `--apply`
embeds nothing. `--check` exits 1 when a source's fingerprint changed since the last ingestion or
a document reached its `review_by`.

### Adding a document

1. Find the official source (the issuing authority or the Diario Oficial) and check its status,
   number, date and amendments (SUIN-Juriscol; Croma only to discover amendments).
2. Add the document to `corpus/manifest.yaml` with the articles that enter.
3. Write each version's transcription in `corpus/texts/<slug>/<heading>.v<version>.txt`: the
   article as published, without the compilations' notes or footnotes, compared by eye with the
   official text. Amounts stay in SMMLV.
4. Run the dry run; fix whatever it reports; read the plan; then `--apply`.

### A new version of an article

Add the version to the passage in the manifest with its `valid_from`, `amended_by` and the
`source_url` of the amending norm (its text comes from that norm: "el artículo X quedará así"),
give the previous version a `valid_to` equal to the new `valid_from`, and write the new
transcription. The dry run shows the old version under "gets valid_to".

### A ficha

Write it in `corpus/fichas/` with its front matter (sources with their consultation date) and
list it in the manifest. Our own words, amounts in SMMLV, never in pesos; each `## ` section is a
passage.

### January: the new minimum wage

As soon as the decree of the year's minimum wage is published (usually in the last days of
December), add its row to `minimum_wages` in the manifest (year, amount, decree, official
`source_url`) and run the dry run and `--apply` against the cloud database. Until then
`smmlv_to_cop` answers that the year's wage is not loaded, and the advisor gives no peso amounts
for the new year. SPEC 15c automates the detection.

## Stack checks

- **Embeddings:** `text-embedding-3-small` remains OpenAI's cheapest embedding model, at 0,02 USD per million tokens (0,01 with the Batch API), 1.536 dimensions.
- **pgvector:** the local Supabase image (Postgres 17.11) ships `vector` 0.8.2 and `unaccent` 1.1. The cloud project is checked before the migration (step 11).

## robots.txt

`minvivienda.gov.co` allows `/sites/default/files/` and `/normativa`; `funcionpublica.gov.co` allows everything; `sedeelectronica.sic.gov.co` allows `/sites/default/files/normativa/`.
