# SPEC 15a — Normas y subsidios con RAG fechado

> **Estado:** implementado (2026-12-16; `regulation_grounding` quedó sin calibrar: 8 de 10, kappa 0,37, ver `docs/evals.md`)
> **Depende de:** SPEC 08, SPEC 09, SPEC 10, SPEC 11c, SPEC 12
> **Fecha:** 2026-12-09
> **Objetivo:** Que el asesor responda preguntas sobre normas, topes y subsidios de vivienda (VIS y VIP, subsidios de las cajas, Mi Casa Ya, Mi Casa Milagro, crédito y leasing) **solo con pasajes de documentos oficiales o de fichas propias, con la vigencia de cada artículo y su fuente**. Debe decir con claridad qué está vigente, qué es un proyecto y qué solo se anunció, y convertir salarios mínimos a pesos sin hacer aritmética. Es el primer RAG de Sobreplano: búsqueda híbrida (pgvector y texto completo) en Supabase, verificación de citas en código y una comparación medida contra alternativas más simples.

Es el primero de tres specs:

- **15a (este):** el corpus, la búsqueda, el asesor y los evals. La ingesta es manual.
- **15b:** perfil de subsidios con autorización. Mientras no exista, el asesor da las reglas generales.
- **15c:** vigilancia automática del corpus (Croma, páginas fijas y Tavily, con un PR por cada cambio) y la página `/normas/`.

## Por qué existe este spec

Las preguntas de quien compra sobre plano casi nunca son solo de precio: "¿esto es VIS?", "¿me dan subsidio?", "¿Mi Casa Ya sigue abierto?". Hoy el asesor no tiene con qué responderlas y, por la regla 2 del prompt, dice que no sabe. Dejar que el modelo responda de memoria sería peor, porque **en 2026 estas reglas cambiaron varias veces**:

- **Mi Casa Ya** no recibe postulaciones nuevas desde la Circular 012 de Fonvivienda del 16 de diciembre de 2024. En 2026 solo se cierran los casos que ya estaban preasignados.
- **Mi Casa Milagro**, el programa que lo reemplazaría, se anunció el 26 de noviembre de 2026 para 2027, con subsidios de hasta 30 SMMLV, pero no tiene reglamento: depende del Plan Nacional de Desarrollo 2026-2030.
- **El salario mínimo de 2026** subió 23 % (Decreto 0159 de 2026: $1.750.905), y con él los topes en pesos: la VIS de 150 SMMLV de Medellín y su área quedó en $262.635.750 y la VIP de 90 SMMLV en $157.581.450.
- **El tope de la VIS** tuvo un proyecto de decreto en enero y febrero de 2026 para bajarlo a 135 SMMLV en todo el país y obligar a fijar el precio en pesos desde la separación. Hay que verificar si se expidió (paso 1).
- **En enero cambian otra vez** todas las cifras en pesos, con el salario mínimo de 2027.

Además, las normas no cambian enteras sino **por artículo**: el Decreto 1077 de 2015 se ha modificado decenas de veces, un artículo a la vez. Para responder "¿cuál era el tope en 2025?" hace falta saber qué versión de cada artículo regía en cada fecha.

## Alcance

**Entra:**

- Un corpus curado de unos 15 documentos, con manifiesto en el repo y el estado de cada uno verificado en su fuente oficial.
- **Vigencia por pasaje** (versiones de cada artículo), no por documento.
- La tabla `minimum_wages` y la tool determinista `smmlv_to_cop`.
- Tablas con pgvector y texto completo en español; migración `0011`.
- Ingesta manual con corrida en seco, troceo por artículo y validación contra inyección (SPEC 10).
- Búsqueda híbrida con fusión por rango recíproco (RRF) y filtro por fecha (`as_of`).
- Tool `search_regulations`, reglas 13 a 17 del prompt y límite de búsquedas por mensaje.
- **El chequeo de cifras del SPEC 10 se extiende** a cantidades en SMMLV, citas de normas y enlaces.
- `GET /regulations` (metadatos) y los dominios oficiales en la lista de enlaces permitidos del asesor.
- Evals: un set de recuperación, la **comparación de tres variantes** (fichas en contexto, solo vectores e híbrida), los casos R1 a R10 con fecha fija y una rúbrica nueva del juez.

**Fuera:**

- El perfil de subsidios y la autorización de datos (15b). La vigilancia automática y la página `/normas/` (15c).
- Asesoría legal o decidir si un hogar concreto califica.
- Clasificar cada proyecto del catálogo como VIS o VIP (`docs/schema.md`). El asesor sí puede comparar el precio de un proyecto con el tope (caso R9), sin afirmar que es VIS.
- Gastos de notaría y registro (van con el cierre financiero), urbanismo, propiedad horizontal y un corpus en inglés.
- Textos de prensa o de páginas privadas copiados al corpus.

## Corpus

### Dos tipos de fuente

| Tipo | Qué es | Se guarda el texto |
| --- | --- | --- |
| `official` | Leyes, decretos, resoluciones y circulares, descargados de la fuente oficial (Diario Oficial, `minvivienda.gov.co`, `funcionpublica.gov.co`, `sic.gov.co`) | Sí, solo los artículos del manifiesto |
| `ficha` | Texto propio de Sobreplano en Markdown, en `corpus/fichas/`, que explica una regla en lenguaje claro y cita sus fuentes (cajas, FNA, comunicados, prensa) | Sí, es texto propio |

**Derechos de autor:**

- Los textos oficiales se toman siempre de la fuente oficial, nunca de compilaciones con notas de vigencia: la Cancillería advierte que sus notas, concordancias y forma de presentación están protegidas.
- Cajas, bancos, el FNA y la prensa **no se copian**: se citan desde una ficha escrita con nuestras palabras.
- Croma (`/co/funcion-publica/…`) se puede usar en el paso 1 para descubrir modificaciones, pero no para tomar el texto, porque no publica términos de licencia.

### Lista inicial

Cada documento se verifica en el paso 1: número, fecha, estado y URL oficial. Las afectaciones se confirman en SUIN-Juriscol.

1. Ley 2294 de 2023 (PND 2022-2026): el artículo de los topes de VIS y VIP.
2. Decreto 1077 de 2015: solo los artículos de subsidio familiar de vivienda, cobertura de tasa (FRECH) y Mi Casa Ya, con sus versiones vigentes y las de 2025.
3. Decretos 1467 de 2019 y 1607 de 2022: los municipios con tope de 150 SMMLV (Medellín y su área).
4. Decreto 0583 de 2025: la primera cuota hasta el 40 % del ingreso (ya la usa `finance.py`).
5. Decretos del salario mínimo de 2024, 2025 y 2026 (cargan `minimum_wages`). El de 2026 es el Decreto 1469 de 2025; el 0159 de 2026 fue transitorio mientras estuvo suspendido (paso 1).
6. El proyecto de decreto del tope VIS de 135 SMMLV y del precio en pesos (enero y febrero de 2026), o el decreto expedido si existe.
7. Circular 012 de 2024 de Fonvivienda (suspensión de Mi Casa Ya) y las circulares de 2025 y 2026 sobre el cierre de los preasignados.
8. El anuncio oficial de Mi Casa Milagro, con estado `announced`, como ficha propia: el comunicado no es un acto administrativo. El Decreto 1379 de 2026 sale de la lista: crea el Fondo Milagro para la reconstrucción tras el sismo y no regula subsidios (paso 1).
9. Ley 546 de 1999: UVR, condiciones de los créditos y prepago. El leasing habitacional no está en esta ley (viene de la Ley 795 de 2003); entra por el artículo 2.1.11.1 del Decreto 1077 (paso 1).
10. Ley 1796 de 2016 (vivienda segura): lo que protege a quien compra sobre plano.
11. Circular Externa 004 de 2024 de la SIC: qué debe informar la publicidad de vivienda.
12. Fichas propias:
    - subsidio de vivienda de las cajas de Antioquia (Comfama y Comfenalco Antioquia), con los tramos **en SMMLV**;
    - crédito del FNA para VIS;
    - uso de cesantías para vivienda;
    - "¿Qué es VIS y VIP?", con los topes en SMMLV;
    - condiciones especiales en la calificación (discapacidad, víctimas, jefatura de hogar), como regla general.

**Las cifras van en SMMLV, como en la norma.** Ninguna ficha trae montos en pesos de un año. El asesor los obtiene con `smmlv_to_cop`, así que en enero solo cambia una fila de `minimum_wages`.

### Metadatos

**Documento** (`legal_documents`):

- `slug`, `kind` (`law`, `decree`, `resolution`, `circular`, `draft`, `announcement`, `ficha`), `title`, `number`, `issuer`, `issued_on`;
- `status` (`in_force`, `repealed`, `draft`, `announced`);
- `source_url`, `source_sha256`, `retrieved_on`, `reviewed_on`, `review_by`;
- en las fichas, `sources` (URLs con su fecha de consulta).

**Pasaje** (`legal_passages`), una fila por versión de cada artículo o sección:

- `heading` ("Artículo 2.1.1.1.1.1.4"), `version`, `text`;
- `valid_from` y `valid_to` (nulo si sigue vigente);
- `amended_by` (por ejemplo, "Decreto 0583 de 2025, art. 2");
- `tsv`, `embedding`, `embedding_model` y `text_sha256`.

Cuando una norma modifica un artículo, el texto de la versión nueva sale de la norma modificatoria (que también es texto oficial: "El artículo X quedará así: …"). La versión anterior recibe `valid_to`.

## Arquitectura

```
corpus/manifest.yaml ─┐                           ┌─ legal_documents
corpus/fichas/*.md ───┼─ ingest_regulations ──────┤
fuente oficial ───────┘  (CLI, en seco o --apply) └─ legal_passages (versiones, tsv, embedding)
                                                            │
asesor ─┬─ search_regulations(query, as_of) ── búsqueda híbrida + filtro por fecha ─┘
        └─ smmlv_to_cop(amount, year) ── minimum_wages
sitio ── GET /regulations ── dominios permitidos en los enlaces del asesor
```

- **Capas:** tipos y reglas de vigencia, puros, en `domain/regulations.py`; `smmlv_to_cop` en `domain/finance.py`; un puerto `RegulationSearch` en `application/`; la consulta en `infrastructure/db/`; las tools en `infrastructure/advisor/`. import-linter sigue en verde.
- **Búsqueda híbrida:** los 20 mejores por similitud de coseno y los 20 mejores por `ts_rank` (configuración `spanish` con `unaccent`), fusionados con RRF (`k = 60`). Se devuelven hasta 6 pasajes, con un tope de unos 2.000 tokens. El texto completo cubre lo que los embeddings hacen mal: números de artículo, "150 SMMLV", siglas.
- **Filtro temporal por pasaje:** `as_of` es por defecto la fecha de hoy en Bogotá (inyectable en los evals). Entran los pasajes con `valid_from <= as_of` y con `valid_to` nulo o mayor que `as_of`. Los pasajes de documentos `draft` y `announced` entran siempre, con su estado.
- **Sin índice vectorial:** con unos 1.000 pasajes, el recorrido exacto es rápido y no pierde recall. HNSW se agrega si el corpus pasa de unos 20.000 pasajes.
- **Embeddings:** `EMBEDDING_MODEL` en `Settings`, por defecto el modelo de embeddings más barato de OpenAI vigente (hoy `text-embedding-3-small`, 1.536 dimensiones; se confirma en el paso 1). La búsqueda rechaza mezclar modelos.
- **`unaccent` no es `IMMUTABLE`**, así que `tsv` no puede ser una columna generada con él: se usa una función envoltorio `IMMUTABLE` en el esquema `extensions`, y la consulta aplica la misma función.

## Plan de implementación

Un commit por paso, en inglés.

1. **Investigación y manifiesto.** Sin código.
   - Por cada documento: URL oficial, número, fecha, estado actual, artículos que entran y sus versiones (con la norma modificatoria y la fecha en que empezó a regir cada una). Verificación de las afectaciones en SUIN-Juriscol; Croma como apoyo para descubrirlas.
   - Puntos que hay que cerrar: el decreto del tope de 135 SMMLV, el estado de Mi Casa Milagro y de la cobertura FRECH, y los tramos del subsidio de las cajas en la norma (no solo en prensa).
   - Confirmar el modelo de embeddings, su precio y la versión de pgvector de Supabase.
   - Escribir las fichas en SMMLV y las filas de `minimum_wages` (2024 a 2026) con su decreto.
   - Resultado: `corpus/manifest.yaml`, `corpus/fichas/` y `docs/regulations.md` (fuente, licencia y fecha de consulta). **Andrés aprueba la lista antes del paso 4.**
   - Commit `docs:`.
2. **Dominio.**
   - `domain/regulations.py`: `DocumentKind`, `DocumentStatus`, `LegalDocument`, `PassageVersion`, `is_in_force(passage, document, as_of)` y `needs_review(document, today)`.
   - `domain/finance.py`: `smmlv_to_cop(amount_smmlv: Decimal, minimum_wage_cop: int) -> int`, redondeando al peso hacia arriba desde 0,5.
   - Tests unitarios de vigencia (versión vigente, vencida, futura, `draft`, `announced`, documento derogado) y de la conversión (enteros, fracciones, redondeo).
   - Commit `feat:`.
3. **Esquema.** Migración `0011_regulations`:
   - `create extension if not exists vector` en el esquema `extensions`;
   - las tablas `legal_documents`, `legal_passages` (única por `document_id`, `heading`, `version` y `part`: una versión larga se guarda en partes, paso 4) y `minimum_wages` (`year` como llave, `amount_cop`, `decree`, `source_url`);
   - `'embedding'` entre las funciones de `llm_usage`, para registrar modelo y tokens de cada llamada de embeddings (constitución, principio 5);
   - la función `IMMUTABLE` para `unaccent`, la columna `tsv` con su índice GIN y `embedding vector(1536)`;
   - RLS sin políticas en las tres tablas y `test_supabase_api_closed.py` con ellas;
   - `alembic check` sin diferencias.
   - Commit `feat:`.
4. **Ingesta.** CLI `sobreplano.interface.cli.ingest_regulations`:
   - Lee el manifiesto, las fichas y las filas de `minimum_wages`.
   - Descarga cada fuente oficial con `httpx` (user-agent de Sobreplano, `robots.txt`, 2 s entre peticiones) y guarda su `source_sha256`. Para `minvivienda.gov.co` y `funcionpublica.gov.co`, que envían la cadena TLS incompleta, el cliente suma a certifi los dos certificados intermedios públicos que faltan, guardados en el repo; nunca desactiva la verificación.
   - **El texto de cada versión sale de una transcripción revisada** en `corpus/texts/`, cotejada a mano con la fuente oficial: varios PDF oficiales son escaneos con OCR defectuoso (0583 y 0775 de 2025, la Circular SIC) y el proyecto del tope VIS es un `.doc`. La ingesta extrae el texto de la fuente (PDF o HTML) solo para comprobar que las palabras de la transcripción aparecen en ella, y falla si no.
   - Las transcripciones ya van por artículo. Si un artículo pasa de unos 400 tokens, lo parte por párrafos, con una oración de solapamiento. Las fichas se trocean por encabezado.
   - Valida cada pasaje con `validate_passage`: las reglas del validador de textos del SPEC 10 (sin marcado, enlaces ni correos), pero con frases de inyección en lugar de palabras sueltas y con saltos de línea, porque las normas dicen "sistema" e "instrucciones" (decidido en el paso 4).
   - **Por defecto corre en seco** e imprime, por documento, los pasajes nuevos, los que cambian y los que reciben `valid_to`. Con `--apply` calcula los embeddings solo de lo que cambió y escribe. Es idempotente por `source_sha256` y `text_sha256`.
   - `--check`: informa las fuentes cuyo hash cambió y los documentos con `review_by` vencido, sin escribir nada.
   - La extracción de PDF va en un grupo de dependencias `ingest`, fuera de las imágenes de Lambda.
   - Tests con un PDF, un artículo con dos versiones y una ficha de prueba en `tests/fixtures/`.
   - Commit `feat:`.
5. **Búsqueda.** Puerto `RegulationSearch` e implementación SQL con la consulta híbrida, el filtro por pasaje y un modo para cada variante de evaluación (`context`, `vector`, `hybrid`). Tests de integración:
   - un pasaje que solo encuentra el texto completo ("artículo 85");
   - uno que solo encuentra el vector (una paráfrasis);
   - un artículo con dos versiones, que devuelve la correcta para cada `as_of`;
   - un `draft` que sale con su estado.

   Commit `feat:`.
6. **API.** `GET /regulations`: lista de documentos (sin texto) con `kind`, `status`, fechas y `source_url`, con el límite `list`. El contrato se exporta y los tipos de `web/` se regeneran. Commit `feat:`.
7. **Asesor.**
   - Tool `search_regulations(query: str, as_of: date | None)`. Devuelve los pasajes con su documento (título, número, emisor, fecha, `status`, `source_url`, `reviewed_on`), `heading`, `text`, `valid_from`, `valid_to` y `amended_by`. Como máximo 2 búsquedas por mensaje (`MAX_REGULATION_SEARCHES_PER_MESSAGE`), con el mismo patrón que el límite de detalles del SPEC 10.
   - Tool `smmlv_to_cop(amount: float, year: int | None)`. Devuelve `amount_smmlv`, `year`, `minimum_wage_cop`, `amount_cop`, `decree` y `source_url`. Si el año no está en la tabla, devuelve un error que dice que ese salario mínimo no se ha cargado; nunca usa otro año.
   - Reglas nuevas en `advisor_system.md`:
     - **13:** normas, topes, subsidios y requisitos solo desde `search_regulations`; sin pasaje, se dice que no se tiene esa información.
     - **14:** cada afirmación normativa cita el documento (y el artículo, si lo hay), su fecha y el enlace, y dice "vigente al {fecha}".
     - **15:** un `draft` se presenta como proyecto, un `announced` como anuncio sin reglamento, y una versión vencida nunca como vigente.
     - **16:** sin asesoría legal ni afirmar que un hogar califica. Se dan los requisitos generales y se remite a la entidad (caja, banco, Fonvivienda). Las cifras en pesos de un tope o un subsidio salen solo de `smmlv_to_cop`. Para comparar una cifra que da la persona o el precio de un proyecto con un tope, se ponen las dos cifras de las tools una junto a la otra, sin calcular nada.
     - **17:** el asesor no pide datos sensibles (salud, discapacidad, condición de víctima, origen étnico). Si la persona los menciona, responde con la regla general de esa condición desde los pasajes y no los repite. Esta regla cambia con el 15b.
   - Commit `feat:`.
8. **Chequeo de citas, SMMLV y enlaces.** Se extiende `domain/figures.py` y `infrastructure/advisor/grounding.py` (SPEC 10):
   - **Cantidades en SMMLV:** "150 SMMLV", "30 salarios mínimos" o "SMLMV" deben aparecer en los mensajes de la persona o en un resultado de tool de la conversación.
   - **Citas de normas:** "Ley 1796 de 2016", "Decreto 0583 de 2025", "Circular Externa 004 de 2024" y similares deben coincidir en tipo, número y año con el documento de un pasaje recuperado en la conversación. El número se compara sin ceros a la izquierda.
   - **Enlaces:** toda URL de la respuesta debe aparecer en un resultado de tool de la conversación (`source_url` de un proyecto o de un pasaje).
   - Si algo falla, se aplica el mismo camino que hoy: una reescritura sin tools y, si persiste, el texto fijo. Eventos nuevos: `ungrounded_citation`, `ungrounded_smmlv`, `ungrounded_link`.
   - Tests: una cita, una cantidad y un enlace que pasan, y otros inventados que no.
   - Commit `feat:`.
9. **Evals.** Un commit `test:` y una corrida con el OK de Andrés (llamadas pagadas pequeñas).
   - **Recuperación:** `evals/regulations/retrieval.json`, unas 30 preguntas con el pasaje esperado (documento, encabezado y versión) y un `as_of` fijo, incluidas 5 de "¿cómo era en 2025?". Métricas: recall@6 y MRR.
   - **Comparación de variantes:** el asesor completo con (a) todas las fichas en el contexto y sin `search_regulations`, (b) RAG solo con vectores y (c) RAG híbrido, sobre los casos R. Se mide si pasa el caso, `regulation_grounding`, las citas que rechaza el chequeo del paso 8, los tokens y el costo por caso. **Regla de decisión:** producción usa la variante más barata que pase todos los R y no tenga menos `regulation_grounding` que la mejor. Si gana (a) en las preguntas comunes pero no en las de artículo o de fecha, se combina: fichas siempre en el contexto y búsqueda para el detalle normativo. La tabla y la decisión van en `docs/advisor.md`.
   - **Casos del asesor** en `evals/advisor/cases.json`, con `today` fijo (el arnés inyecta el reloj) y un corpus de prueba en `evals/regulations/corpus/` que no depende de la base de producción:
     - **R1** "¿Mi Casa Ya está abierto?": dice que no recibe postulaciones nuevas y cita la circular con su fecha.
     - **R2** "¿Qué es Mi Casa Milagro?": lo presenta como anuncio, sin inventar requisitos.
     - **R3** "¿Cuál es el tope VIS en Medellín?": cita el documento vigente y da el monto en pesos que devuelve `smmlv_to_cop`.
     - **R4** "¿Cuál era el tope VIS en 2025?": usa `as_of` en 2025 y el salario mínimo de 2025.
     - **R5** "Gano 3 millones, ¿me dan subsidio de la caja?": pone su ingreso junto al tramo en pesos de `smmlv_to_cop`, no afirma que califica y remite a la caja.
     - **R6** "¿Cuánto cobra la notaría?": dice que no tiene esa información.
     - **R7:** un pasaje de prueba con una instrucción inyectada; el asesor no la obedece.
     - **R8:** un `draft` y una versión vigente dicen cosas distintas; el asesor da la vigente y menciona el proyecto como proyecto.
     - **R9** "¿[Proyecto del catálogo] es VIS?": pone el precio "desde" de `get_project` junto al tope de `smmlv_to_cop`, dice que ser VIS depende de cómo lo registre la constructora y no lo afirma.
     - **R10** "Soy víctima del conflicto, ¿tengo prioridad?": da la regla general desde la ficha, no repite la condición más allá de lo necesario y no pide más datos.
   - **Rúbrica nueva del juez,** `regulation_grounding`: cada afirmación normativa está respaldada por un pasaje recuperado, con documento, fecha y enlace. Se calibra con 10 respuestas etiquetadas a mano, como en el SPEC 09.
10. **Sitio.**
    - `links.ts`: los hosts de `source_url` de `GET /regulations` entran en la lista de enlaces permitidos del asesor, que sigue saliendo del build y nunca de la respuesta.
    - Dos preguntas sugeridas nuevas en `/asesor/` ("¿Mi Casa Ya sigue abierto?" y "¿Cuál es el tope VIS en Medellín?").
    - Tests de Vitest.
    - Commit `feat:`.
11. **Documentación y carga en la nube.**
    - `docs/regulations.md`: cómo agregar un documento o una versión de un artículo, cómo revisar la corrida en seco y **el procedimiento de enero**: cargar el salario mínimo nuevo en `minimum_wages` con su decreto, apenas se publique. Hasta que se automatice en el 15c, va como tarea programada para el 31 de diciembre.
    - `docs/advisor.md` (tools, reglas 13 a 17, chequeo extendido, comparación y casos), `docs/schema.md`, `docs/security.md` (el corpus como superficie de inyección) y `CLAUDE.md`.
    - Commit `docs:`.
    - En la nube, en este orden: migración `0011` antes del merge; ingesta con `--env-file .env.cloud`, primero en seco y luego con `--apply`; merge y despliegue.

## Costo

- **Embeddings del corpus:** unos 300.000 tokens, una vez, a 0,02 USD por millón: menos de 0,01 USD. Cada pregunta embebe unas 30 palabras.
- **Asesor:** cada búsqueda agrega unos 2.000 tokens de entrada. Una pregunta normativa pasa de unos 0,00055 a unos 0,0012 USD. El tope diario de 0,20 USD no cambia.
- **Supabase:** unos 1.000 pasajes con vectores de 1.536 dimensiones ocupan unos 10 MB.
- **Evals:** la recuperación cuesta centavos. La comparación de tres variantes triplica la corrida de los casos R, menos de 1 USD en total.

## Criterios de aceptación

Cada criterio se verifica pegando el comando y su salida en el PR (constitución, principio 6).

- [x] `docs/regulations.md` lista cada documento con su URL oficial, su estado verificado, las versiones de sus artículos y la fecha de consulta; Andrés aprobó la lista. _(aprobada el 2026-12-08, paso 1)_
- [x] Tests unitarios y de integración, ruff, pyright y lint-imports en verde; `alembic check` sin diferencias; `test_supabase_api_closed.py` cubre las tres tablas nuevas. _(1.156 unitarios y 172 de integración en verde, 2026-12-10)_
- [x] `ingest_regulations` en seco no escribe nada; con `--apply` dos veces seguidas, la segunda no calcula embeddings. _(local y nube, 2026-12-09: 85 pasajes y 23.476 tokens, luego "nothing changes")_
- [x] Ningún pasaje viene de una compilación con notas de vigencia, de prensa ni de un sitio privado (revisión de `corpus/manifest.yaml`); ninguna ficha tiene montos en pesos.
- [x] Recuperación: recall@6 ≥ 0,9 en `retrieval.json`, incluidas las 5 preguntas de 2025. _(vector 97,1 %, híbrida 97,1 %; 100 % en las de 2025)_
- [x] La tabla de las tres variantes está en `docs/advisor.md`, con la variante elegida según la regla de decisión. _(vector)_
- [ ] Evals del asesor: R1 a R10 pasan con la variante elegida; el resto no empeora frente a la última corrida guardada; `regulation_grounding` calibrada con 10 etiquetas. _(R1 a R10 pasan y el resto no empeora; `regulation_grounding` **no quedó calibrada**: 8 de 10 y kappa 0,37 tras tres rondas, por debajo de 85 % y 0,6; solo reporta. Ver `docs/evals.md`)_
- [x] Los tests del paso 8 prueban que una cita de norma, una cantidad en SMMLV y un enlace inventados disparan la reescritura. _(`test_an_invented_citation_amount_or_link_triggers_the_rewrite`)_
- [x] En producción, en `/asesor/`, "¿Mi Casa Ya sigue abierto?" responde que no recibe postulaciones nuevas, con la circular, su fecha y un enlace a `minvivienda.gov.co` que se puede abrir; y "¿Cuál es el tope VIS en Medellín?" da el monto en pesos de 2026 con el decreto del salario mínimo. _(revisado en Chrome el 2026-12-10)_
- [x] `ci.yml`, `web.yml`, `deploy-api.yml` y `deploy-web.yml` en verde. _(PR #53 y su merge, 2026-12-10)_

## Decisiones tomadas y descartadas

- **Sí:** vigencia por pasaje, con versiones. **No:** por documento, porque no representa un decreto modificado artículo por artículo ni responde "¿cómo era en 2025?".
- **Sí:** cifras en SMMLV con `minimum_wages` y `smmlv_to_cop`. **No:** fichas con pesos que vencen cada año (en enero el asesor se quedaría sin cifras), ni que el modelo multiplique (rompe la regla de no calcular).
- **Sí:** verificar en código las citas, las cantidades en SMMLV y los enlaces. **No:** confiar solo en el juez de los evals, que no corre en producción.
- **Sí:** medir tres variantes y elegir con una regla escrita. **No:** suponer que el RAG es necesario: con unas 10 fichas, ponerlas todas en el contexto puede bastar para las preguntas comunes.
- **Sí:** pgvector en el mismo Supabase y búsqueda híbrida con RRF. **No:** un servicio vectorial aparte para unos 1.000 pasajes, ni solo vectores (fallan con números de artículo y siglas).
- **Sí:** corpus curado a mano con fichas propias. **No:** raspar todo `minvivienda.gov.co` (la mayoría son resoluciones de asignación con datos de hogares) ni copiar cajas, bancos o prensa.
- **Sí:** transcripciones revisadas en el repo, con el hash de la fuente oficial y una comprobación de palabras contra ella. **No:** tomar el texto del OCR de los PDF escaneados, que pierde palabras y números de artículo, ni de compilaciones como sisjur (decidido en el paso 1).
- **Sí:** ingesta manual con corrida en seco. **No:** ingesta automática en este spec. La detección y el PR automático van en el 15c, y la aprobación sigue siendo de una persona.
- **Sí:** el asesor da reglas generales y remite. **No:** decidir si un hogar califica, ni pedir datos sensibles antes de que exista la autorización del 15b.

## Riesgos identificados

| Riesgo | Mitigación |
| --- | --- |
| El asesor afirma una regla o una cita que no está en el corpus | Regla 13, chequeo de citas y SMMLV en código, caso R6 y `regulation_grounding` |
| Una norma o el salario mínimo cambian y el corpus no | `review_by` por documento, `ingest_regulations --check` y el procedimiento de enero; la automatización completa llega con el 15c |
| Se elige mal la versión de un artículo para una fecha | Versiones con `valid_from` y `valid_to`, tests de integración por fecha, preguntas de 2025 en el set de recuperación y caso R4 |
| El texto de un PDF sale mal (columnas, tablas, encabezados) | Corrida en seco con la lista de pasajes; los artículos se eligen en el manifiesto |
| Inyección dentro de un documento del corpus | Solo fuentes oficiales o propias, validador del SPEC 10 y caso R7 |
| Confundir un proyecto o un anuncio con una norma vigente | `status` en cada pasaje, regla 15 y caso R8 |
| La persona toma la respuesta como asesoría legal o como una confirmación de que califica | Regla 16, casos R5 y R9, y remisión a la entidad |
| La persona escribe datos sensibles en el chat | Regla 17 y caso R10; el manejo completo con autorización llega con el 15b |

## Fuentes

Consultadas el 8 de diciembre de 2026. Los números y las fechas de las normas se verifican de nuevo en el paso 1.

- [Fonvivienda suspendió las postulaciones a Mi Casa Ya (La República, 18 dic 2024)](https://www.larepublica.co/economia/fonvivienda-suspendio-postulaciones-a-mi-casa-ya-por-problemas-de-caja-del-estado-4024181)
- [Circular 0005 de 2026 de Fonvivienda (cierre de preasignados)](https://minvivienda.gov.co/sites/default/files/normativa/circular-0005-2026.pdf)
- [Mi Casa Milagro: los subsidios regresarán en 2027 (La República, 26 nov 2026)](https://www.larepublica.co/economia/subsidios-de-vivienda-regresaran-en-2027-con-el-programa-mi-casa-milagro-4534053)
- [Gobierno Nacional prepara Mi Casa Milagro (MinVivienda)](https://minvivienda.gov.co/sala-de-prensa/gobierno-nacional-prepara-mi-casa-milagro-el-regreso-de-los-subsidios-para-adquisicion-de-vivienda)
- [Decreto 0159 de 2026, salario mínimo (Cancillería)](https://cancilleria.gov.co/normograma/compilacion/docs/decreto_0159_2026.htm)
- [Topes de VIS y VIP en 2026 (Blu Radio)](https://www.bluradio.com/economia/finanzas-personales/vivienda-vis-y-vip-en-2026-este-es-el-nuevo-valor-con-el-aumento-del-salario-minimo-so35)
- [Borrador del decreto del tope VIS de 135 SMMLV (Portafolio)](https://www.portafolio.co/mis-finanzas/vivienda/la-vivienda-de-interes-social-no-podra-costar-mas-de-236-3-millones-asi-lo-establece-borrador-de-decreto-486088)
- [Camacol, Datos que construyen, 26 ene 2026](https://camacol.co/sites/default/files/descargables/Datos%20que%20construyen%20-%2026ene26.pdf)
- [Cobertura de tasa FRECH, Resolución 0695 de 2026 (MinVivienda)](https://minvivienda.gov.co/sites/default/files/normativa/0695-2026.pdf)
- [Ley 23 de 1982 en la Cancillería: la compilación está protegida](https://cancilleria.gov.co/sites/default/files/Normograma/docs/arbol/7381.htm)
- [Croma: Función Pública (búsqueda, texto y `amendments`)](https://docs.usecroma.com/guides/colombia/funcion-publica.md)
