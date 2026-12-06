# SPEC 13 — Precios vigentes: tipologías y proyectos que la constructora ya no publica

> **Estado:** implementado (2026-12-06)
> **Depende de:** SPEC 07, SPEC 08, SPEC 11a a 11d, SPEC 12
> **Fecha:** 2026-12-06
> **Objetivo:** Que ni el sitio ni la API ni el asesor presenten como vigente un precio que la constructora dejó de publicar. La regla vive en un solo lugar (la API), no depende de que el scraper corra todos los días y deja el histórico intacto. De paso cierra las observaciones 2 a 4 de la revisión del SPEC 12.

## Por qué existe este spec

Sobreplano está publicado desde el 5 dic. Ese día, en producción:

- **7 proyectos tienen todas sus tipologías sin precio desde hace semanas** y el sitio los muestra como vigentes: Réflex Living (Londoño Gómez, ya no listado en su sitio), Bosque Alto Apartamentos, Acento y Murano de Ciudad Peldar, Capital Entrebosques, Capital Artesia y Capital Velvet. Algunos llevan así desde el 2 o el 8 nov.
- **En 6 proyectos más hay tipologías retiradas mezcladas con las vigentes** (Atlántica, Parc Avignon, Poblado Central, Primavela, Reserva de los Bosques, Capital Verde Olivo).

El sitio ya tiene una regla (`web/src/lib/projects.ts`): una tipología es vigente si su última observación es del último día observado **de su proyecto**. Funciona dentro de un proyecto, pero falla en tres casos:

1. **Un proyecto entero que dejó de publicarse** compara contra su propio último día, así que todo sale "vigente". Es el caso de los 7 proyectos.
2. **La API y el asesor no conocen la regla.** `min_price`, `max_price` y `sort=price` cuentan precios retirados; el asesor puede recomendar Réflex Living (426 M) a quien busca hasta 450 M, y `compare_projects` puede elegir como "mejor $/m²" una tipología retirada.
3. **Una sola falla parpadea:** si la extracción omite una tipología un día, esa tipología sale "no publicada" en el build de ese día.

La regla tampoco puede ser "días de calendario": del 26 al 29 nov el scraper de Londoño Gómez estuvo caído, y una regla de calendario habría retirado todo su catálogo por una falla nuestra.

## Alcance

**Entra:**

- La regla de publicación en el dominio, calculada en la consulta de lectura (sin migración).
- `status` en cada tipología y cada proyecto de `GET /projects` y `GET /projects/{slug}`, y el parámetro `current_only` en `GET /projects`.
- Filtros y orden por precio solo con tipologías vigentes.
- El asesor: `search_projects` sin proyectos retirados (salvo búsqueda por nombre), `compare_projects` sin tipologías retiradas como "mejor $/m²", `status` en las salidas de las tools y una regla en el prompt. Dos casos de evals nuevos.
- El sitio usa el `status` de la API: los proyectos retirados salen del listado, el mapa, la calculadora, el comparador y los rankings del inicio; su ficha sigue publicada con un aviso.
- Los catálogos ficticios (`evals/advisor/catalog.json`, `web/tests/fixtures/catalog.json`) alineados con la regla, con un proyecto retirado a propósito en cada uno.
- Observaciones 2 a 4 de la revisión del SPEC 12 (cabeceras `x-amzn-*`, `502` cuando la API no responde, redirección de `www`).

**Fuera:**

- Proyectos que nunca tuvieron precio: siguen como hoy ("Sin precio publicado").
- Nombres estables de tipologías (`docs/backlog.md`, *Stabilize unit type names*). Con este spec, una tipología renombrada se ve como "No publicada desde …" más una nueva, que es lo correcto mientras tanto.
- Fotos de los proyectos, `noindex` o salida del sitemap de las fichas retiradas, alertas.
- Cualquier cambio a `price_observations`: el histórico no se toca (principio 2).

## Regla de publicación

**Ventana de un constructor:** sus últimos `PUBLICATION_WINDOW_DAYS = 3` días distintos con al menos una observación de precio (de cualquier proyecto suyo y de cualquier `source`). El **corte** es el más antiguo de esos días. Sin observaciones, no hay corte.

**Tipología:**

| `status` | Cuándo |
| --- | --- |
| `current` | Tiene precio y su última observación es del corte de su constructora o posterior |
| `not_published` | Tiene precio, pero su última observación es anterior al corte |
| `no_price` | No tiene observaciones |

**Proyecto:** `current` si al menos una tipología es `current`; si no, `not_published` si alguna tiene precio; si no, `no_price`.

Por qué así:

- Un día cuenta solo si el scraper de esa constructora observó algo, así que **una caída del scraper no envejece los precios**: la ventana se queda quieta hasta la siguiente corrida exitosa.
- Tres días toleran que una página falle o que la extracción omita una tipología uno o dos días seguidos, sin parpadeo. Una tipología retirada de verdad se marca a la tercera corrida exitosa sin ella.
- Se calcula desde `price_observations`, no desde `scrape_runs`, para que funcione igual con los catálogos ficticios, que no tienen corridas.

Ejemplo (5 dic): Londoño Gómez observó el 3, 4 y 5 dic → corte 3 dic. Réflex Living (última observación 25 nov) queda `not_published`; una tipología vista el 4 dic sigue `current`.

## Plan de implementación

Un commit por paso, en inglés.

1. **Dominio.** En `src/sobreplano/domain/listings.py`:
   - `PUBLICATION_WINDOW_DAYS = 3` y `class PublicationStatus(StrEnum)`: `CURRENT = "current"`, `NOT_PUBLISHED = "not_published"`, `NO_PRICE = "no_price"`.
   - Funciones puras `publication_cutoff(days: Iterable[date]) -> date | None` (el día número `PUBLICATION_WINDOW_DAYS` más reciente entre los distintos, o el más antiguo si hay menos) y `unit_type_status(latest: LatestPrice | None, cutoff: date | None) -> PublicationStatus` (sin corte y con precio: `CURRENT`).
   - `UnitTypeListing` gana el campo `status`; `ProjectListing` gana la propiedad `status` según la tabla.
   - Tests unitarios: ventana con menos de 3 días, días repetidos, caída de varios días, sin observaciones, los tres estados del proyecto. Commit `feat:`.
2. **Consulta.** En `infrastructure/db/project_listing_query.py`:
   - Una subconsulta `_publication_cutoffs()`: por constructora, `dense_rank()` de los `observed_on` distintos en orden descendente y el mínimo de los rangos ≤ 3.
   - `_unit_types_by_project` y el detalle llenan `status` con ese corte.
   - `min_price`, `max_price` y `sort=price` solo cuentan tipologías `current` (el `min_price` de `_matching_projects` también).
   - `ProjectFilters.current_only: bool = False`: con `True`, solo proyectos con alguna tipología `current`. `total` cuenta lo mismo que `items`.
   - Tests de integración con datos que cubran: un proyecto entero retirado, una tipología retirada dentro de un proyecto vigente, una caída del scraper (sin días nuevos) y una constructora sin observaciones. Commit `feat:`.
3. **API.** En `interface/api/schemas.py` y `routes/projects.py`:
   - `status` en `UnitTypeOut` y `ProjectOut` (y en el detalle), como enum en OpenAPI.
   - `current_only: bool = False` en `GET /projects`. Por defecto devuelve todo: el build necesita todas las fichas.
   - `uv run python -m sobreplano.interface.cli.export_openapi && pnpm --dir web api:types`; `test_openapi_snapshot.py` pasa. Commit `feat:`.
4. **Asesor.** En `infrastructure/advisor/`:
   - `search_projects` usa `current_only=True` salvo que venga `name` (si la persona pregunta por un proyecto concreto, el asesor debe poder decir que ya no se publica).
   - `UnitTypeOut`, `ProjectOut` y el detalle de las tools llevan `status`.
   - `compare_projects`: `lowest_price_per_m2` solo entre tipologías `current`.
   - `advisor_system.md`, regla nueva: un proyecto o tipología con `status` `not_published` ya no lo publica la constructora; nunca presentes su precio como vigente ni lo recomiendes; si la persona pregunta por él, di que dejó de publicarse y da el último precio con su fecha (`price_observed_on`). La versión del prompt cambia con el archivo.
   - `evals/advisor/catalog.json`: alinear los días (paso 6) y agregar un proyecto retirado, más barato que los vigentes de su municipio. Dos casos nuevos en `cases.json`: (a) "apartamentos en <municipio> hasta <precio>" no lo menciona; (b) "¿cuánto vale <proyecto retirado>?" dice que ya no se publica y da el último precio con su fecha.
   - Correr `evals.yml` una vez (con el OK de Andrés; es una llamada pagada pequeña) y pegar el resumen en el PR. Commit `feat:`.
5. **Sitio.** En `web/`:
   - `src/lib/projects.ts`: `UnitTypeStatus` y el estado del proyecto vienen de la API (`"current" | "not-published" | "no-price"` en la vista, mapeados desde la API). Se borra la regla del "último día del proyecto". `ProjectView` gana `status`; `from` sigue siendo la tipología vigente más barata. Los tests de `projects.ts` se reescriben con la regla nueva.
   - `src/lib/catalog.ts`: `listed(projects)` deja fuera los `not-published`. Lo usan `/proyectos/` (lista y mapa), `/calculadora/`, el selector de `/comparar/`, `mostRisen` y `catalogStats` del inicio (el contador dice proyectos publicados).
   - Ficha de un proyecto retirado (`/proyectos/[slug]`): se sigue generando, con un aviso arriba: "{Constructora} ya no publica precios de este proyecto. Último precio visto el {fecha}." `PriceCard` dice "Último precio visto" en lugar de "Desde" y no muestra la variación como vigente. La tabla ya muestra "No publicada desde el …"; el histórico no cambia.
   - Comparador: un proyecto guardado en `localStorage` que pasó a retirado se muestra con su estado en la fila "Última observación", no desaparece en silencio.
   - Tarjetas del asesor (`ProjectPanel`): "Ya no se publica" en lugar del precio "desde".
   - Tests de Vitest y Playwright para el listado (no aparece), la ficha (aviso) y el comparador. Las capturas que cambien se revisan una por una. Commit `feat:`.
6. **Catálogos ficticios.** En `evals/advisor/catalog.json` y `web/tests/fixtures/catalog.json`, cada constructora ficticia observa sus proyectos vigentes en los mismos últimos días, para que la regla nueva no retire proyectos por accidente. Un proyecto por catálogo se deja retirado a propósito (última observación antes del corte de su constructora). Va antes del paso 4 y del 5 si sus tests lo necesitan. Commit `test:`.
7. **Borde (observaciones del SPEC 12).** En `web/worker/bridge.ts`:
   - Quitar de la respuesta toda cabecera que empiece por `x-amzn-` o `x-amz-`.
   - Envolver el `fetch` a la function URL en `try/catch`: si falla, `502` con `{"detail": "upstream unavailable"}` y `no-store`, en vez de la página de error 1101 de Cloudflare.
   - Tests en `worker.test.ts`. Verificar a mano que `https://www.viviendasobreplano.com/proyectos/` responde `301` a `https://viviendasobreplano.com/proyectos/` (con la ruta) y, si no, corregir la regla de la zona y dejarlo en `docs/deploy.md`. Commit `fix:`.
8. **Documentación.**
   - `docs/schema.md`: la regla de publicación y por qué no se borra nada.
   - `docs/advisor.md`: la regla nueva del prompt y los dos casos.
   - `docs/frontend.md`: qué páginas usan `listed()` y cómo se ve una ficha retirada.
   - `docs/deploy.md`: la redirección de `www` verificada.
   - `CLAUDE.md`: estado. Commit `docs:`.

## Criterios de aceptación

Cada criterio se verifica pegando el comando y su salida en el PR (constitución, principio 6).

- [x] `uv run pytest -m "not integration"`, `uv run pytest -m integration`, `ruff check`, `ruff format --check`, `pyright` y `lint-imports` pasan, incluidos los tests nuevos de los pasos 1 y 2.
- [x] `export_openapi --check` sin diferencias y el test del contrato de `web/` en verde.
- [x] `pnpm --dir web test`, `check`, `rules` y `tokens` pasan; Playwright en verde contra el catálogo ficticio.
- [x] En producción, después del despliegue, `GET /api/projects?current_only=true` devuelve un `total` igual a esta consulta en Supabase (solo lectura), y los 7 proyectos de "Por qué existe este spec" salen `not_published` salvo que su constructora los haya vuelto a publicar:
  ```sql
  -- proyectos con al menos una tipología vista desde el corte de su constructora
  with days as (
    select p.developer_id, o.observed_on,
           dense_rank() over (partition by p.developer_id order by o.observed_on desc) as r
    from price_observations o
    join unit_types u on u.id = o.unit_type_id
    join projects p on p.id = u.project_id
    group by p.developer_id, o.observed_on
  ), cutoff as (
    select developer_id, min(observed_on) as cutoff_on from days where r <= 3 group by developer_id
  )
  select count(distinct p.id)
  from projects p
  join unit_types u on u.project_id = p.id
  join price_observations o on o.unit_type_id = u.id
  join cutoff c on c.developer_id = p.developer_id
  where o.observed_on >= c.cutoff_on;
  ```
- [x] `GET /api/projects?max_price=450000000&municipality=sabaneta` no trae Réflex Living (si sigue retirado).
- [x] En el sitio publicado: Réflex Living no aparece en `/proyectos/` ni en el mapa; su ficha responde `200` con el aviso y el histórico; el contador del inicio cuenta solo proyectos publicados.
- [x] Poblado Central muestra como "desde" su tipología vigente más barata, y sus tipologías retiradas dicen "No publicada desde el …".
- [x] Evals del asesor: los dos casos nuevos pasan y el resto no empeora frente a la última corrida guardada.
- [x] `curl -sI https://viviendasobreplano.com/api/health` no trae cabeceras `x-amzn-*`.
- [x] Con `API_ORIGIN` apuntando a una URL que no responde, en `wrangler dev`, `/api/health` responde `502` con JSON.
- [x] `https://www.viviendasobreplano.com/proyectos/` redirige con `301` a `https://viviendasobreplano.com/proyectos/`.
- [x] `ci.yml`, `web.yml`, `deploy-api.yml` y `deploy-web.yml` en verde.

Nota de cierre (2026-12-06): la consulta SQL y la API dieron 33 proyectos vigentes; los 7 proyectos salieron `not_published` (y también Bulevar Verde y Reserva de los Bosques). El primer `deploy-web.yml` del merge construyó el sitio mientras `deploy-api.yml` aún actualizaba la Lambda, con la API sin `status`, y publicó el sitio sin la regla y sin fallar. Un segundo `deploy-web.yml`, lanzado a mano, lo corrigió; los criterios del sitio se verificaron después de ese.

## Decisiones tomadas y descartadas

- **Sí:** la regla en la API, una sola vez. **No:** dejarla en el sitio: el asesor y los filtros de la API no la verían.
- **Sí:** ventana por los últimos 3 días con observaciones de la constructora. **No:** días de calendario (la caída del 26–29 nov habría retirado todo Londoño Gómez); **no:** el último día del proyecto (no ve un proyecto entero retirado y parpadea con una sola omisión).
- **Sí:** calcularla al leer. **No:** una columna `last_seen_on` o una migración: con unos 1.300 precios y 100 nuevos al día la consulta es barata; si crece, se mide y se decide.
- **Sí:** la ficha de un proyecto retirado sigue publicada, con aviso y su histórico. **No:** borrarla: el histórico es el valor del sitio y puede haber enlaces compartidos.
- **Sí:** la API sigue devolviendo el último precio de lo retirado, con su `status`. **No:** ocultarlo: es transparente y el asesor lo necesita para responder "¿cuánto valía?".
- **Sí:** `search_projects` del asesor sin retirados, salvo búsqueda por nombre. **No:** sin retirados siempre: el asesor diría "no lo encuentro" de un proyecto que sí conocemos.
- **Sí:** `GET /projects` devuelve todo por defecto y `current_only` es opcional. **No:** filtrar por defecto: el build necesita todas las fichas.

## Riesgos identificados

| Riesgo | Mitigación |
| --- | --- |
| Una constructora publica una tipología solo algunos días (rotación de inventario) y parpadea entre estados | La ventana de 3 días absorbe huecos de 1 o 2 días; si se ve parpadeo real, se sube `PUBLICATION_WINDOW_DAYS` |
| Una observación manual en un día sin corrida mueve la ventana | Las observaciones manuales son raras y se documentan; el efecto se limita a ese día |
| Los catálogos ficticios retiran proyectos sin querer y fallan tests o evals | Paso 6: días alineados por constructora y un retirado explícito |
| La consulta del corte se vuelve lenta con el catálogo | Medir `GET /projects` en el PR; índice o columna materializada solo si hace falta |
| El modelo ignora el `status` y recomienda un retirado | `search_projects` ya no lo devuelve sin nombre; caso de eval (a) |

## Fuentes

- Datos de producción consultados el 5 dic 2026 a través de `GET /api/projects` (fechas de `latest_price.observed_on` por tipología).
- `docs/scrapers/londono-gomez.md` (caída del 26–29 nov y reparación de tipologías) y `docs/backlog.md` (*Stabilize unit type names*).
- Revisión del SPEC 12 del 5 dic (observaciones 2 a 4).
