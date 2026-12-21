# SPEC 15c — Vigilancia del corpus de normas y página `/normas/`

> **Estado:** implementado (2026-12-21; los diez criterios verificados en producción, PR #83)
> **Depende de:** SPEC 12, SPEC 15a, SPEC 15b
> **Fecha:** 2026-12-20
> **Objetivo:** Que un cambio en las fuentes del corpus (el salario mínimo nuevo, un decreto que modifica un artículo, una circular de Fonvivienda, el reglamento de Mi Casa Milagro, la página de subsidios de una caja) **se detecte solo, con una frecuencia acorde a lo que de verdad cambia**, y llegue a Andrés como un issue con lo que hay que revisar o, si es un dato estructurado como el salario mínimo, como un PR listo. Cuando el corpus cambia en `main`, la ingesta en la nube corre sola con una aprobación. Y una página pública, `/normas/`, muestra qué normas usa el asesor, su vigencia y cuándo se revisaron.

Es el tercero de tres specs:

- **15a (implementado):** corpus fechado, búsqueda, asesor y evals de normas y subsidios.
- **15b (implementado):** política de tratamiento, autorizaciones y perfil de subsidio.
- **15c (este):** vigilancia del corpus, ingesta automática con aprobación y `/normas/`.

## Por qué existe este spec

**El corpus envejece en silencio.** Hoy lo detecta `ingest_regulations --check`, a mano, por dos vías: la huella de una fuente que cambió o un `review_by` vencido. Pero `--check` solo mira las fuentes que ya están en el corpus. No ve normas nuevas, como el decreto que fije el salario de 2027, una circular de Fonvivienda o el reglamento de Mi Casa Milagro, ni los cambios en las páginas de las cajas.

**El salario mínimo es el caso más urgente y el más predecible.** La ley obliga al Gobierno a fijarlo a más tardar el 30 de diciembre; el de 2026 salió el 29 de diciembre de 2025 (Decreto 1469). Hasta que se carga, `smmlv_to_cop` responde que el salario del año no está, y el asesor no da montos en pesos de 2027. Y puede cambiar fuera de calendario: en febrero de 2026 el Consejo de Estado suspendió el decreto y el Gobierno expidió el 0159 de 2026.

**Casi todo lo que publica MinVivienda es ruido para el corpus.** Su lista de normativa iba en la Resolución 1058 el 18 de diciembre de 2026: unas 20 resoluciones por semana, la mayoría asignaciones de subsidios a hogares. Las que importan son pocas al año: algunos decretos que tocan el Decreto 1077 y unas 15 circulares. Sin filtro, la vigilancia sería otra bandeja que nadie lee.

**Las transcripciones no se automatizan.** El 15a decidió transcribir cada versión a mano y compararla con la fuente oficial, porque los PDF oficiales tienen OCR dañado. Un PR con un texto generado por un LLM invitaría a aprobar sin leer. Por eso este spec automatiza la **detección** y deja la **transcripción** a una persona (o a Claude Code con su revisión), salvo los datos estructurados que se pueden verificar contra dos fuentes.

## Frecuencia de la revisión

La frecuencia sale de cuánto cambia cada fuente y de cuánto daño hace enterarse tarde. Un cambio que el asesor no conoce lo hace responder con la norma anterior, pero el 15a ya fecha cada pasaje y cita su vigencia; una semana de retraso es aceptable para todo, **salvo el salario mínimo en su ventana**, porque sin él el asesor no da montos en pesos.

| Fuente | Qué tan seguido cambia de verdad | Revisión |
| --- | --- | --- |
| **Salario mínimo** | Una vez al año, a más tardar el 30 de diciembre (2025: el 29). Excepcional: una decisión judicial (febrero de 2026) | **Diaria del 15 de diciembre al 20 de enero**, hasta encontrar el decreto del año; semanal el resto del año |
| Decretos de vivienda que modifican el Decreto 1077 (topes VIS y VIP, subsidios, crédito) | Pocos al año (en el corpus: 0490 de 2023, 0583, 0584 y 0775 de 2025) | Semanal |
| Circulares y resoluciones de Fonvivienda y MinVivienda | Unas 1.000 resoluciones y 15 circulares al año; relevantes, pocas | Semanal, con filtro de asignaciones |
| Proyectos de decreto en consulta pública | Varios al año; cada uno queda abierto unos 15 días | Semanal: alcanza a verlos mientras están abiertos |
| Mi Casa Milagro | Anunciado el 26 de noviembre de 2026; el reglamento depende del Plan Nacional de Desarrollo 2026-2030 | Semanal (sala de prensa y búsqueda web) |
| Páginas de subsidio de Comfama y Comfenalco Antioquia | Montos en pesos cada enero; requisitos y convocatorias, pocas veces al año | Semanal; diaria en la ventana de enero. Comfama, solo por Tavily: su sitio responde a los bots con un desafío antibots (enmienda del 20 dic) |
| Página de crédito del FNA | Condiciones y tasas, varias veces al año | Semanal |
| Leyes del corpus (546 de 1999, 1796 de 2016, 2294 de 2023, Código Sustantivo del Trabajo) y circular de la SIC | Casi nunca | Mensual (primer lunes): modificaciones registradas en Función Pública |
| Huellas de las fuentes oficiales y `review_by` | Rara vez | Semanal (`ingest_regulations --check`) |

**En resumen: una corrida semanal los lunes a las 6:17 a. m. de Bogotá, una diaria del 15 de diciembre al 20 de enero y la revisión de leyes el primer lunes de cada mes.** El lunes recoge lo que MinVivienda y el Diario Oficial publican en la semana (MinVivienda publica sobre todo de 6 a 9 p. m.). Además se puede correr a mano.

## Alcance

**Entra:**

- CLI `watch_regulations` con fuentes, filtro, clasificación, estado y acciones; modos `weekly`, `daily` y `monthly`, y `--dry-run`.
- Fuentes: Croma (Gestor Normativo de Función Pública), la lista de normativa de MinVivienda, páginas fijas (cajas, FNA, sala de prensa de MinVivienda, consultas públicas), Tavily como respaldo y `ingest_regulations --check`.
- Filtro determinista de ruido y clasificación con un LLM barato, con un set etiquetado y un backtest de diciembre de 2025 a febrero de 2026.
- **Acciones:** un issue por candidato relevante, con lo que cambia y qué documento del corpus toca; un **PR** con el salario mínimo del año nuevo, verificado contra dos fuentes.
- Workflow `regulation-watch.yml` (programado y manual) y rama `regulation-watch` con el estado.
- **Ingesta tras el merge:** el corpus entra en la imagen de mantenimiento; el workflow `regulations-ingest.yml` corre la ingesta en seco en la Lambda por OIDC, espera la aprobación de Andrés y aplica.
- **`/normas/`:** lista pública de las normas y fichas del corpus, con su vigencia, enlace oficial y fecha de la última revisión.
- El enlace al decreto del salario mínimo en el asesor (backlog del 16 dic) y confirmar qué decreto rige el salario de 2026.

**Fuera:**

- Transcribir textos con un LLM o ingerir sin aprobación.
- Vigilar fuentes fuera del corpus (por ejemplo, tasas de los bancos o el IPC).
- Avisar a los usuarios de un cambio de norma (va con cuentas y alertas).
- Monitoreo de las páginas de las constructoras (eso es de los scrapers).

## Arquitectura

```
GitHub Actions (cron)                                         rama regulation-watch
  watch_regulations ── fuentes ──► elementos ──► filtro ──► nuevos ──► LLM ──► acciones
    │  Croma (Función Pública)                     │        (estado)          │
    │  lista de normativa de MinVivienda           │                          ├─ issue por candidato
    │  páginas fijas (huella del texto)            │                          └─ PR del salario mínimo
    │  Tavily (respaldo)                           └─ asignaciones, duplicados
    │  ingest_regulations --check
    └─ escribe state.json en la rama regulation-watch

merge en main con cambios en corpus/**
  deploy-api (imagen con corpus/) ──► regulations-ingest: Lambda de mantenimiento por OIDC
       en seco ──► resumen del plan ──► aprobación (environment corpus) ──► --apply ──► deploy-web
```

- **Capas:** `domain/watch.py` (elementos, reglas de ruido, ventanas del calendario, lectura del monto del salario), `application/watch_regulations.py` (orquestación), puertos `WatchSource`, `Classifier`, `WatchState`, `WatchActions`; fuentes y clientes en `infrastructure/watch/`; CLI en `interface/cli/`. import-linter sigue en verde.
- **El watcher no toca la base de datos ni la nube:** corre en GitHub con sus propias llaves. Solo la ingesta, aprobada, escribe en Supabase.
- **Lo que llega de las fuentes es dato, no instrucciones.** Al LLM entra solo el título, el número, la fecha, la entidad y un extracto; su salida es un esquema cerrado (relevante, documentos afectados, tipo de cambio, resumen de 2 frases). Ninguna salida del LLM ejecuta nada: a lo sumo abre un issue.

## Plan de implementación

Un commit por paso, en inglés.

1. **Verificaciones.** Sin código. Anotar en `docs/regulations.md`:
   - **qué decreto rige el salario de 2026**: la compilación de Cancillería anota el Decreto 1469 de 2025 como "derogado con la publicación del Decreto 159 de 2026", y la bitácora del 17 dic dice que la suspensión se revocó en julio. Corregir `minimum_wages` si hace falta, con su fuente;
   - las URL exactas de las páginas de subsidio de vivienda de Comfama y Comfenalco Antioquia, de crédito del FNA y de consultas públicas de MinVivienda, con su `robots.txt`;
   - la estructura de la lista de `minvivienda.gov.co/normativa` (filtros por tipo y fecha, paginación; no tiene RSS);
   - en Croma: crear la llave del plan gratuito (1.500 créditos al mes; una consulta de dataset cuesta 1); probar `/co/funcion-publica/norms-search/v1` con `issued_from`, `document_type` y `entity`, y anotar su `as_of` (qué tan al día está). **Si va más de 7 días atrasado, la fuente principal de decretos pasa a ser la lista de MinVivienda**, y Croma queda para modificaciones (`amendments[]`);
   - Tavily: llave del plan gratuito (1.000 créditos al mes; una búsqueda básica cuesta 1).
   - Commit `docs:`.
2. **Dominio.** `domain/watch.py`:
   - `WatchItem` (fuente, id externo, tipo, número, fecha, entidad, título, URL, extracto) y su llave de deduplicación;
   - `is_noise(item)`: asignaciones, renuncias, revocatorias y legalizaciones de subsidios a hogares, encargos de funciones y nombramientos, por patrones del título ("por la cual se asigna", "subsidio familiar de vivienda asignado a", "se acepta la renuncia", etc.). Ante la duda, no es ruido;
   - `PageSnapshot` y `page_fingerprint(text)`: el texto principal normalizado (sin fechas de "actualizado", contadores ni menús, según selectores por página) y su SHA-256;
   - `windows(today)`: qué corre hoy (`daily` del 15 de diciembre al 20 de enero; `monthly` el primer lunes);
   - `read_minimum_wage(text, year)`: el monto en pesos del decreto ("fíjese … en la suma de $…"), o nada si hay más de un monto candidato.
   - Tests: 40 títulos reales de MinVivienda (20 ruido, 20 no ruido), ventanas en los bordes (14 y 15 de diciembre, 20 y 21 de enero, primer lunes en día 1 y en día 7), el monto de los decretos 1469 de 2025 y 0159 de 2026 y de 2023 y 2024.
   - Commit `feat:`.
3. **Fuentes.** `infrastructure/watch/`:
   - `CromaSource`: decretos, resoluciones y circulares desde la última corrida (`issued_from`), de las entidades del corpus (Ministerio de Vivienda, Ministerio del Trabajo, Presidencia, Fonvivienda), y las `amendments[]` de cada documento del manifiesto en la corrida mensual;
   - `MinViviendaNormativaSource`: las páginas de la lista de normativa hasta la fecha de la última corrida (mismo `SobreplanoBot/0.1`, `robots.txt` y 2 s entre peticiones que la ingesta);
   - `PageWatchSource`: las páginas fijas del paso 1; un cambio de huella es un elemento con el diff del texto (máx. 2.000 caracteres); _(la de consultas públicas pasó a leerse por filas en el paso 5)_
   - `TavilySource`: 4 búsquedas básicas por semana (`topic: news`, últimos 7 días): "Mi Casa Milagro", "subsidio de vivienda caja de compensación Antioquia", "decreto vivienda de interés social", "salario mínimo decreto"; solo resultados de dominios `.gov.co` y de las cajas pasan como elementos; el resto se descarta;
   - `CheckSource`: `ingest_regulations --check` como biblioteca: huellas cambiadas y `review_by` vencidos.
   - Una fuente que falla no tumba la corrida: queda en el reporte y en el estado; **tres fallas seguidas abren un issue** "fuente caída".
   - Tests con respuestas grabadas (sin red) de cada fuente.
   - Commit `feat:`.
4. **Clasificación.** `infrastructure/watch/classifier.py` con `openai:gpt-6-luna` y salida estructurada: `relevant` (`yes`, `no`, `unsure`), `affects` (slugs del manifiesto o `new`), `change` (`new_norm`, `amendment`, `repeal`, `minimum_wage`, `program`, `page_update`, `draft`), `summary` (2 frases) y `confidence`. Recibe el índice del manifiesto (slug, título y artículos). `unsure` se trata como `yes`.
   - **Set etiquetado** `evals/watch/items.jsonl`: 60 elementos reales de 2025 y 2026 (decretos 0490, 0583, 0584, 0775, 1469 y 0159; circulares 0012 de 2024, 0005 y 0016 de 2026; el proyecto del tope VIS; el anuncio de Mi Casa Milagro; 40 de ruido variado).
   - **Meta: recall 100 % de los relevantes** (perderse una norma es peor que un issue de más) y precisión reportada; el filtro y el LLM juntos dejan pasar como máximo 5 issues falsos por cada 100 elementos.
   - Commit `feat:` y `test:`.
5. **Orquestación y estado.** `watch_regulations --mode weekly|daily|monthly [--dry-run] [--since YYYY-MM-DD]`:
   - lee el estado de la rama `regulation-watch` (`state.json`: última corrida por fuente, llaves vistas, huellas de páginas, fallas seguidas, año del salario ya propuesto);
   - junta, filtra, deduplica contra el estado y contra los issues abiertos o cerrados con el marcador `<!-- watch-key: … -->`, clasifica y ejecuta las acciones;
   - escribe un reporte JSON (fuentes, conteos, candidatos, costo) en el resumen del job;
   - `--since` permite el **backtest**: corrido en seco sobre el 1 de diciembre de 2025 al 28 de febrero de 2026, debe proponer el Decreto 1469 de 2025, el proyecto del tope VIS (9 de enero de 2026), la Circular 0005 de 2026 y el Decreto 0159 de 2026, y nada de ruido por encima de la meta del paso 4.
     _Enmienda del 20 dic: la Circular 0005 de 2026 es del 25 de agosto de 2026, fuera del rango; Andrés amplió el backtest al 31 de agosto de 2026. La tabla de consultas de MinVivienda se lee por filas con su fecha de publicación (no como página fija), así el backtest ve los proyectos pasados; las páginas fijas y `--check` no corren en un backtest (no tienen pasado). `--max-classified` sube el tope de llamadas al modelo de una corrida._
   - Commit `feat:`.
6. **Acciones.**
   - **Issue por candidato**, con la etiqueta `corpus-watch`: título "Normas: {tipo} {número} de {año} — {entidad}", enlace oficial, fecha, resumen del LLM, documentos del corpus que toca, qué hacer (los pasos de `docs/regulations.md` que aplican) y el marcador. Uno por norma, aunque varias fuentes la encuentren.
   - **PR del salario mínimo**: cuando aparece el decreto del año siguiente, `read_minimum_wage` lee el monto del PDF del Diario Oficial en el SIDN de la Rama Judicial **y** del normograma de Cancillería (solo el monto, no su texto). Si coinciden, el PR agrega la fila a `minimum_wages` con `source_url` del SIDN (el paso 10 permite ese host) y pasa la corrida en seco de la ingesta. Si no coinciden o no se puede leer, es un issue. **El PR nunca se fusiona solo.**
     _Enmienda del 20 dic (paso 1): el spec pedía leer el monto de Función Pública y usarla como `source_url`, pero Función Pública (y Croma, que la copia) no tiene el Decreto 1469 de 2025 ni el 0159 de 2026; con esa regla el PR nunca se abriría. Decisión de Andrés: SIDN más Cancillería. El número del decreto sale de Croma o de Tavily. Detalle en `docs/regulations.md`._
   - El PR y los commits de estado usan un **token de grano fino** (`WATCH_BOT_TOKEN`: solo este repositorio; contenido, PR e issues) porque un PR abierto con el `GITHUB_TOKEN` del workflow no dispara el CI. Vence al año; `docs/deploy.md` dice cómo rotarlo. _(Enmienda del 20 dic: Andrés lo creó sin vencimiento; se rota a mano si se filtra.)_
   - Commit `feat:`.
7. **Workflow de vigilancia.** `.github/workflows/regulation-watch.yml`:
   - `cron: "17 11 * * 1"` (semanal; el primer lunes del mes corre también `monthly`), `cron: "17 11 15-31 12 *"` y `cron: "17 11 1-20 1 *"` (diaria en la ventana; se salta sola cuando el salario del año ya está propuesto), y `workflow_dispatch` con modo y `since`;
   - secretos `CROMA_API_KEY`, `TAVILY_API_KEY`, `OPENAI_API_KEY` (ya existe para las evals) y `WATCH_BOT_TOKEN`; `concurrency` para que no se pisen dos corridas;
   - un job fallido avisa por el correo de GitHub;
   - el commit semanal del estado en `regulation-watch` también cuenta como actividad del repo (GitHub desactiva los cron de un repo público tras 60 días sin actividad).
   - Commit `ci:`.
8. **Ingesta tras el merge.**
   - `Dockerfile.api`: el target de mantenimiento copia `corpus/` (y `legal/` no); `deploy-api` también se dispara con cambios en `corpus/**`.
   - `maintenance_handler`: el evento `{"task": "ingest_regulations", "apply": false|true}` corre la ingesta y devuelve el plan; sin `task`, sigue haciendo las limpiezas diarias. La Lambda de mantenimiento recibe `OPENAI_API_KEY` por SSM (para los embeddings de `--apply`) y su timeout sube a 900 s solo si la corrida en seco lo necesita (medirlo). _(Medido el 20 dic: 59 s en la imagen; el timeout se queda en 300 s.)_
   - Terraform: el rol de despliegue de GitHub puede invocar solo la Lambda de mantenimiento. **`terraform apply` con el OK de Andrés.**
   - `.github/workflows/regulations-ingest.yml`: con `workflow_run` de `deploy-api` exitoso en `main` y cambios en `corpus/**`, invoca la corrida en seco y pone el plan en el resumen; espera la aprobación del environment `corpus` (revisor requerido: Andrés); invoca `--apply`; dispara `deploy-web` para que `/normas/` y los enlaces del asesor se actualicen.
   - Tests del handler con el evento nuevo y el viejo.
   - Commit `feat:` y `ci:`.
9. **`/normas/`.**
   - Página estática desde `GET /regulations` y `GET /minimum-wages` en el build: cada documento con su tipo, estado (vigente, proyecto, anuncio), fecha, artículos que usa el asesor con su vigencia, enlace oficial y fecha de verificación; las fichas, con sus fuentes; los salarios mínimos con su decreto.
   - "Fuentes revisadas por última vez el {fecha}", leída en el build del `state.json` de la rama `regulation-watch`, y la frecuencia de la revisión en una línea.
   - Enlace en el pie de página ("Normas que usa el asesor") y desde la respuesta del asesor cuando cita una norma.
   - Commit `feat:`.
10. **Enlace del salario mínimo.** Los hosts de `source_url` de `GET /minimum-wages` entran a `allowedHostsFrom` en `/asesor/`, y el salario de 2026 apunta a una fuente de Función Pública si la tiene. Cierra el punto del backlog. Commit `fix:`.
11. **Documentación.** `docs/regulations.md` (la frecuencia, cómo atender un issue de `corpus-watch`, el PR del salario, el backtest), `docs/deploy.md` (secretos, token, environment `corpus`, invocación de la Lambda), `docs/security.md` (contenido externo al LLM, alcance del token), `docs/backlog.md` y `CLAUDE.md`. Commit `docs:`.

## Costo

| Recurso | Uso | Costo |
| --- | --- | --- |
| Croma, plan gratuito (1.500 créditos al mes) | Unas 20 consultas por semana, unas 30 el primer lunes y unas 3 por día en la ventana: menos de 200 en el peor mes | 0 USD |
| Tavily, plan gratuito (1.000 créditos al mes) | 4 búsquedas básicas por semana: unas 18 al mes | 0 USD |
| OpenAI (clasificación) | Solo lo que pasa el filtro: unas 10 a 30 llamadas cortas por semana | Menos de 0,10 USD al mes |
| GitHub Actions | Repositorio público | 0 USD |
| Lambda e ingesta | Unas pocas corridas al año; embeddings solo del texto nuevo | Centavos |

## Criterios de aceptación

Cada criterio se verifica pegando el comando y su salida en el PR (constitución, principio 6), y se marca aquí.

- [x] Las verificaciones del paso 1 están en `docs/regulations.md`, incluida la decisión sobre el decreto del salario de 2026. _(Rige el Decreto 1469 de 2025: la sentencia del 9 jul 2026 levantó la suspensión; `minimum_wages` no cambia.)_
- [x] Tests unitarios y de integración, ruff, pyright y lint-imports en verde. _(CI de #72, #75, #76, #80 y #82; 1.671 tests en local como el CI el 20 dic.)_
- [x] El clasificador logra recall 100 % sobre los relevantes del set etiquetado, con la precisión reportada y el ruido dentro de la meta. _(Prompt `938c4f0dd886`: recall 100 %, precisión 95,2 %, 1,7 issues falsos por 100; `docs/evals.md`.)_
- [x] El backtest del 1 de diciembre de 2025 al 28 de febrero de 2026 propone los cuatro elementos esperados. _(Ampliado al 31 ago 2026 por la enmienda del paso 5: 1469, tope VIS, Circular 0005 y 0159; 4,1 candidatos por 100.)_
- [x] Una corrida manual semanal en GitHub termina en verde, escribe el estado y no repite issues al correr dos veces. _(21 dic: runs 50801138252 y 50805377239; issues #73 y #74 una sola vez; rama `regulation-watch` creada.)_
- [x] Un PR de prueba del salario (con un decreto pasado y `--since`) se abre con el token y dispara el CI. _(#81, salario de 2023 con el Decreto 2613 de 2022, abierto por la repetición del 5 ene 2023 de #76; run 50816314579.)_
- [x] Un cambio de prueba en `corpus/` fusionado en `main` corre la ingesta en seco en la Lambda, espera la aprobación y aplica. _(Merge de #81: run 50819522124, plan «+ minimum wage 2023», aprobado en `corpus`, aplicado y `deploy-web`.)_
- [x] `/normas/` carga en producción con la fecha de la última revisión, y el pie de página la enlaza. _(Revisado en Chrome el 21 dic: «Fuentes revisadas por última vez el 21 dic 2026».)_
- [x] El asesor muestra como enlace el decreto del salario mínimo. _(21 dic, en Chrome: «¿Cuál es el tope VIS en Medellín?» → «Decreto 1469 de 2025 (fuente)» enlaza a alcaldiabogota.gov.co.)_
- [x] `ci.yml`, `web.yml`, `deploy-api.yml`, `deploy-web.yml`, `regulation-watch.yml` y `regulations-ingest.yml` en verde.

## Decisiones tomadas y descartadas

- **Sí:** semanal más una ventana diaria para el salario. **No:** diaria todo el año: multiplica el ruido y los créditos sin cambiar nada para fuentes que se mueven unas pocas veces al año.
- **Sí:** issue por candidato y PR solo para el salario. **No:** PR con transcripciones de un LLM (los PDF oficiales tienen OCR dañado; el 15a exige comparar con la fuente).
- **Sí:** filtro determinista antes del LLM. **No:** clasificar cada resolución con el LLM: unas 1.000 al año, casi todas asignaciones.
- **Sí:** recall antes que precisión, y `unsure` como relevante. **No:** optimizar para menos issues a costa de perder una norma.
- **Sí:** el watcher en GitHub Actions, sin acceso a la base. **No:** correrlo en la Lambda: necesitaría las llaves de Croma y Tavily en AWS y no aporta nada.
- **Sí:** estado en una rama propia. **No:** caché de Actions (se borra tras 7 días sin uso) ni una tabla en Supabase (daría al watcher acceso a la base).
- **Sí:** ingesta en la Lambda por OIDC con aprobación. **No:** la URL de la base en los secretos de GitHub.
- **Sí:** token de grano fino para los PR del bot. **No:** el `GITHUB_TOKEN`, cuyos PR no disparan el CI.
- **Sí:** Croma como fuente principal de decretos si está al día, con la lista de MinVivienda de respaldo. **No:** depender solo de una fuente.

## Riesgos identificados

| Riesgo | Mitigación |
| --- | --- |
| Una fuente cambia su HTML y la vigilancia deja de ver cosas sin fallar | Tests con respuestas grabadas, conteo de elementos por fuente en el reporte, issue "fuente caída" tras 3 fallas, y una alerta si una fuente que siempre trae elementos trae cero 3 semanas seguidas |
| Demasiados issues falsos y Andrés deja de leerlos | Filtro de asignaciones, meta de ruido, deduplicación por norma y el reporte semanal con los conteos |
| El LLM pierde una norma relevante | Recall 100 % en el set, `unsure` como `yes` y `review_by` en cada documento |
| Croma va atrasado o cambia sus condiciones | `as_of` en el reporte, la lista de MinVivienda como respaldo, sin dependencia de un plan pago |
| Inyección desde una página o un resultado web | Al LLM solo entran campos acotados; su salida es un esquema cerrado; nada se ejecuta por su salida |
| GitHub desactiva los cron por inactividad | El commit semanal del estado y el aviso de GitHub por correo |
| El token del bot vence o se filtra | Creado sin vencimiento (enmienda del 20 dic) y con alcance mínimo; se rota a mano según `docs/deploy.md`; un job que falla por el token avisa |
| Se ingiere algo no revisado | Ingesta solo desde `main`, con la corrida en seco visible y la aprobación del environment |

## Enmiendas

Las enmiendas anteriores al 21 de diciembre están escritas en el texto, donde aplican.

| Fecha | Ajuste |
| --- | --- |
| 2026-12-21 | La vigilancia abrió dos issues falsos, #73 y #74, porque el clasificador solo veía el epígrafe de la lista de MinVivienda. El #73 era la Circular 0015 de 2026, de la convocatoria del sismo. El #74 era la Resolución 1048 de 2026, de un solo hogar. Ahora, antes de clasificar una resolución o circular, la corrida descarga su PDF con las reglas de la ingesta y toma la primera página y la parte resolutiva, desde «RESUELVE». Ese texto es el excerpt, con el mismo límite de 2.000 caracteres, y vuelve a pasar `is_noise`. `is_noise` suma dos patrones para actos que identifican a una persona («identificada con cédula… nro.») o a un hogar («el hogar con ID»), así sus datos no llegan al modelo. Un PDF que no se lee deja el resumen y queda en el reporte. Una enmienda o derogatoria cuyo único documento afectado es `new` lleva en el issue los pasos de una norma nueva. Set de 62 casos: recall 100 %, precisión 95,2 %, 1,6 issues falsos por cada 100 y el mismo prompt (`938c4f0dd886`). Backtest del 1 dic 2025 al 31 ago 2026: los cuatro esperados y 34 candidatos, antes 51. |

## Fuentes

Consultadas el 20 de diciembre de 2026.

- [Decreto 1469 de 2025 (Alcaldía de Bogotá): el Gobierno fija el salario mínimo "a más tardar el treinta (30) de diciembre"](https://www.alcaldiabogota.gov.co/sisjur/normas/Norma1.jsp?dt=S&i=191925)
- [Decreto 0159 de 2026 (Cancillería)](https://cancilleria.gov.co/normograma/compilacion/docs/decreto_0159_2026.htm) y [Decreto 1469 de 2025 con su nota de vigencia (Cancillería)](https://cancilleria.gov.co/normograma/compilacion/docs/decreto_1469_2025.htm)
- [MinVivienda, normativa](https://www.minvivienda.gov.co/normativa)
- [Croma, precios](https://usecroma.com/pricing), [créditos](https://docs.usecroma.com/credits) y [guía de Función Pública](https://docs.usecroma.com/guides/colombia/funcion-publica.md)
- [Tavily, créditos](https://docs.tavily.com/documentation/api-credits)
