# SPEC 15b — Base de privacidad y perfil de subsidio con autorización

> **Estado:** implementado
> **Depende de:** SPEC 10, SPEC 11c, SPEC 11d, SPEC 12, SPEC 15a
> **Fecha:** 2026-12-19 (textos legales v1 en `legal/` y punto 6 de los términos, el mismo día)
> **Objetivo:** Que Sobreplano trate datos personales con una **política publicada, una autorización previa, expresa e informada y una prueba guardada**, y que el asesor use, solo con ese permiso, un **perfil de subsidio mínimo** (tramo de ingreso del hogar y caja de compensación) para responder sobre el subsidio de las cajas sin pedir el dato en cada conversación. El perfil vive en el navegador y viaja con cada pregunta; el servidor guarda solo la constancia del permiso. Es la base sobre la que se construyen las cuentas (17), el perfil guardado y el contacto con constructoras (20).

Es el segundo de tres specs:

- **15a (implementado):** corpus, búsqueda, asesor y evals de normas y subsidios.
- **15b (este):** política de tratamiento, registro de autorizaciones, perfil de subsidio y canal de derechos.
- **15c:** vigilancia automática del corpus y la página `/normas/`.

## Por qué existe este spec

**Hoy hay un hueco legal, no solo una función que falta.** El asesor ya recibe ingresos y otros datos que la persona escribe ("gano 3 millones"); esos mensajes viajan a OpenAI y a Langfuse en Estados Unidos, se guardan 7 días en Supabase y **sin plazo en Langfuse**, cuyo plan gratuito no borra nada. No hay política de tratamiento ni autorización: los términos de uso (punto 6) solo piden no escribir correo, teléfono ni cédula. La Ley 1581 llama tratamiento a "cualquier operación" sobre datos personales, incluidas la recolección, el uso y la circulación, no solo el almacenamiento.

**La SIC sanciona sobre todo la falta de prueba.** En el caso Rappi (Res. 67775 de 2021, confirmada por la 19567 de 2022, COP 500 millones) dijo que aceptar los términos no es autorizar el tratamiento, que las finalidades genéricas no valen y que no había prueba de qué texto se mostró ni cuándo. Por eso este spec guarda el texto exacto (su hash y versión) de cada permiso.

**El asesor se equivoca al ubicar un ingreso en un tramo.** En la corrida híbrida del 15a, R5 puso 3 millones en "más de 2 y hasta 4 SMMLV", cuando 2 SMMLV de 2026 son $3.501.810. Ubicar el ingreso es aritmética y debe hacerla el código.

**Cada campo del perfil debe cambiar la respuesta** (Decreto 1377, art. 4: datos pertinentes y adecuados). Para vivienda nueva, el subsidio de las cajas depende solo del ingreso del hogar: hasta 2 SMMLV, 30 SMMLV; más de 2 y hasta 4, 20 SMMLV; más de 4, ninguno; y nunca más del 90 % del precio (Decreto 1077 de 2015, arts. 2.1.1.1.1.1.8 num. 2 y 2.1.1.1.1.1.9). La caja decide a qué entidad se remite a la persona y si aplica el subsidio de caja, que es solo para afiliados. Municipio, vivienda propia y subsidio previo quedan fuera: el tope VIS depende del municipio del proyecto, y los otros dos requisitos son del programa nacional, cerrado.

Antecedentes: `claude/Registro perfil y personalización de usuarios.md` (17 dic), `claude/Correo autorización y leads compartidos.md` (19 dic) y `claude/Autorización de datos: prácticas de mercado y finalidades futuras.md` (19 dic), en los documentos del proyecto.

## Alcance

**Entra:**

- **Política de tratamiento** en `/privacidad/`, versionada y con sus versiones anteriores publicadas. Cubre todo lo que Sobreplano ya trata, no solo el perfil. **Los textos ya están escritos** en `legal/` (ver "Textos legales"); este spec los publica y los usa, no los redacta.
- **Aviso del asesor:** una línea bajo el cuadro de texto que dice quién procesa los mensajes, cuánto se guardan y enlaza la política.
- **Registro de autorizaciones** de solo inserción (`consent_events`) con el catálogo de finalidades (`consent_purposes`) y `POST /consents`. Una sola finalidad activa: `advisor_profile` (la F7 de los informes).
- **Perfil de subsidio** en el navegador: tramo de ingreso del hogar y caja, con "Prefiero no decir", pedido con aviso corto y dos casillas desmarcadas; "Mi perfil" para ver, editar, borrar, descargar y retirar.
- **Tabla de tramos** `subsidy_brackets` cargada desde el manifiesto del corpus, y la tool determinista `caja_subsidy_bracket`.
- **El perfil entra al asesor por turno**, como mensaje de sistema que no se guarda en el hilo. Sus cifras cuentan como fuentes del chequeo y la reescritura también lo recibe.
- **Lo sensible escrito en el chat** (salud, discapacidad, condición de víctima, origen étnico y demás de la Ley 1581, art. 5) queda como `[dato sensible]` en el hilo guardado y en Langfuse.
- **Las trazas de Langfuse se borran con su conversación** a los 7 días: el plan gratuito de Langfuse no borra nada por sí solo.
- `GET /minimum-wages` para que el navegador muestre los tramos en pesos.
- **Canal de derechos** que pueda responder desde el dominio: `datos@viviendasobreplano.com` con Email Routing y envío con Amazon SES.
- `docs/data-protection.md`: manual interno con encargados, tabla de conservación, procedimiento de consultas y reclamos, y el catálogo de finalidades futuras.
- Evals P1 a P9 con la rúbrica `privacy` y chequeos deterministas de que el perfil no queda en ningún registro.

**Fuera:**

- **Datos sensibles en el perfil.** Ninguna regla vigente para vivienda nueva del corpus los usa: las prioridades por condición especial son del programa nacional cerrado o de vivienda usada. El diseño queda descrito en `docs/data-protection.md` y se activa cuando el corpus tenga una regla que lo necesite (por ejemplo, el reglamento de Mi Casa Milagro). Confirmado por Andrés el 20 dic.
- Cuentas, inicio de sesión y guardar el perfil en el servidor (17); el traspaso del `anon_id` a la cuenta con reconfirmación también va en el 17.
- Leads, contacto con constructoras, bancos o aseguradoras (20), analítica seudónima (21) y las demás finalidades del catálogo futuro.
- Banner de cookies: el sitio no pone cookies propias (verificado en Chrome el 19 dic: `document.cookie` y `cookieStore` vacíos en `/asesor/`, sin recursos de terceros al cargar). Las cookies técnicas de Cloudflare son estrictamente necesarias; las `HttpOnly` se confirman en el paso 1.
- Decidir si un hogar califica: sigue la regla 16.

## Finalidades y textos

### Catálogo

`consent_purposes` tiene una fila por finalidad y versión: `code`, `version`, `status` (`active`, `retired`), `notice_hashes` por idioma y `created_on`. En el 15b solo existe `advisor_profile` v1. **Cada finalidad se pide cuando nace la función que la usa** (art. 5: finalidades específicas); las futuras se listan en `docs/data-protection.md`, no en la tabla:

| Futura | Spec | Nota |
| --- | --- | --- |
| Cuenta (servicio) y guardar el perfil en el servidor | 17 | Reconfirmación del permiso del navegador al crear la cuenta |
| Contactar a una constructora nombrada en el botón | 20 | El envío del formulario es la conducta inequívoca |
| Compartir el perfil con otras constructoras, bancos o aseguradoras | 20+ | Opcional, por categoría, con lista nominal publicada y versionada |
| Ofertas enviadas por Sobreplano sin entregar el dato | 20+ | Ley 2300: canal y franja que elige la persona |
| Resultado del lead reportado por la constructora | 20+ | Previsto en el permiso del lead y en el acuerdo |
| Datos inferidos y recomendaciones | 18 | Opcional; si la persona rechaza una inferencia, no se recalcula |
| Mejorar el asesor con conversaciones anonimizadas | — | Para ampliar evals con preguntas reales |
| Investigación de usuarios, reseñas, ubicación | — | Cada una aparte |
| Analítica seudónima | 21 | HMAC con sal que rota |

### Textos legales (escritos el 19 dic)

Los textos que la persona lee están en el repo y **no se redactan ni se editan al implementar**: se copian, se publican y se usan tal cual. Cualquier cambio, aunque sea una coma, es una versión nueva (reglas en `legal/README.md`).

| Archivo | Qué es | Se acepta |
| --- | --- | --- |
| `legal/policy/v1.es.md` y `v1.en.md` | Política de tratamiento: responsable, datos y finalidades (incluidos la IP, Turnstile, el HMAC y lo que queda en el navegador), sensibles y menores, encargados con su país, derechos, procedimiento y plazos, cómo se pide la autorización, conservación, seguridad, contacto comercial, traspaso a sucesores, cambios y vigencia | **No.** Informa; aceptar una política no es autorizar (caso Rappi) |
| `legal/notices/advisor_profile/v1.es.md` y `v1.en.md` | Aviso del perfil (capa uno, Decreto 1377, art. 15) con sus dos casillas | **Sí:** es la autorización. Su hash va en cada evento |
| `legal/notices/advisor_chat/v1.es.md` y `v1.en.md` | Línea bajo el cuadro de texto del asesor | Por conducta: enviar un mensaje después de verla (Decreto 1377, art. 7; pregunta para el abogado) |
| `docs/terms-of-use.md`, punto 6 | Los términos remiten a la política y dicen que aceptarlos no es autorizar | Son el contrato de uso, como hoy |

- **Los avisos no nombran al proveedor de IA.** Dicen "un proveedor de inteligencia artificial en Estados Unidos" y su plazo de conservación; la marca (hoy OpenAI) solo aparece en la tabla de encargados de la política. _(20 dic, antes de publicar: Andrés decidió no nombrar a ningún proveedor en los textos legales. La política los describe por función y país, bajo contrato de transmisión (Decreto 1377, arts. 24 y 25), y da los nombres a quien los pida en datos@. El aviso del perfil v1 se corrigió antes de que nadie lo viera: migración 0013 con sus nuevos hashes.)_ Así, cambiar de proveedor en las mismas condiciones es una versión nueva de la política, avisada antes en el sitio, sin volver a pedir permisos. Si cambia el país, el plazo o la finalidad, cambia el aviso y se pide el permiso de nuevo (sección 4 de la política y regla 6 de `legal/README.md`). El cambio de proveedor en el código queda detrás de la variable del modelo, como hoy.
- **Responsable:** Andrés Felipe Jaramillo Rueda, persona natural, domiciliado en Itagüí (Antioquia), `datos@viviendasobreplano.com`. **Nunca el correo personal.**
- **La política tiene tres campos por llenar antes de publicarla:** `[dirección de correspondencia]`, `[teléfono]` y `[fecha de publicación]`. El artículo 13 del Decreto 1377 pide en la política "nombre o razón social, domicilio, dirección, correo electrónico y teléfono del Responsable". Para no publicar la casa ni el número personal, una dirección de correspondencia (oficina virtual o apartado) y una línea dedicada sirven; la suficiencia de esa dirección es pregunta para el abogado. El aviso del perfil no los necesita: el art. 15 pide "datos de contacto", y el correo basta.
- `/privacidad/` muestra la versión en español, como `/terminos/`; la versión en inglés queda en el repo para la interfaz en inglés. Las dos dicen lo mismo y manda la española.
- **En el aviso del perfil, las líneas que empiezan por `- [ ] ` son las casillas**, en orden: el permiso y la mayoría de edad. Lo de arriba es el aviso. El hash cubre el archivo completo.
- **El hash se calcula sobre el texto normalizado** (Unicode NFC, saltos de línea `\n`, sin espacios al final de cada línea). El build de la web y la API leen los mismos archivos; un test falla si el hash de un archivo publicado cambia sin cambiar su versión.
- **Hechos verificados el 19 dic en los que se apoyan los textos** (van a `docs/data-protection.md` con su enlace):
  - OpenAI no usa los datos de la API para entrenar y guarda registros de abuso hasta 30 días; ofrece un DPA y retención cero solo con aprobación.
  - Langfuse Cloud Hobby: 30 días de acceso, pero **sin borrado automático** (la retención configurable es del plan Pro). La API de borrado de trazas sí está en Hobby (`DELETE /api/public/traces`, hasta 1.000 IDs por petición y 50 peticiones al día).
  - Supabase y AWS en `us-east-1`.
  - Estados Unidos sigue en la lista de países adecuados de la SIC (Circular Externa 005 de 2017). En 2026 la SIC tramita una actualización de esa lista (Brasil, Ecuador, Kenia, Panamá y Sudáfrica como candidatos), sin indicios de sacar a Estados Unidos.
  - Los registros de la API no guardan IP: uvicorn corre sin log de accesos y la línea `rate_limited` lleva 8 caracteres del HMAC.
  - El sitio no pone cookies propias.

## Arquitectura

```
navegador ─┬─ sobreplano.perfil.v1 (tramo, caja)      ┌─ POST /consents ── consent_events (solo inserción)
           ├─ sobreplano.privacidad.v1 (anon_id, ─────┤
           │   constancias locales)                   └─ GET /minimum-wages ── minimum_wages
           └─ POST /advisor/chat/stream {message, thread_id, profile?, consent_subject?}
                         │
                         ├─ ¿último evento de (anon_id, advisor_profile) = sí en la versión vigente?
                         │     no → turno sin perfil, profile_status = "consent_missing"
                         └─ sí → mensaje de sistema del perfil (no entra al hilo)
                                  └─ asesor ── caja_subsidy_bracket ── subsidy_brackets + minimum_wages
```

- **Capas:** `domain/consent.py` (finalidad, evento, normalización y hash del aviso, `is_current`), `domain/subsidy.py` (tramos, `locate_income`, `SubsidyProfile` y su texto para el modelo), `domain/privacy.py` (`redact_sensitive_mentions`); puertos `ConsentRepository` y `SubsidyBracketRepository`; SQL en `infrastructure/db/`; la tool en `infrastructure/advisor/`. import-linter sigue en verde.
- **El perfil nunca es texto libre:** solo códigos de un enum, validados por Pydantic. El texto para el modelo lo arma el código desde esos códigos, así que el perfil no es una superficie de inyección.
- **El `anon_id` no se guarda con la conversación** ni se escribe en logs. Solo sirve para buscar el último evento de su finalidad (un índice por `subject_ref`, `purpose_code`, `created_at`).
- **El turno con perfil:** `AdvisorAgent.reply` recibe un `TurnContext` opcional con el perfil. `build_advisor_graph` ya se compila por petición; el texto del perfil entra como segundo mensaje de sistema, como el `extra_context` de los evals, sin pasar por el checkpointer.
- **Langfuse:** el cliente se crea con una función `mask` que reemplaza el mensaje del perfil por `[perfil de subsidio]` y aplica `redact_sensitive_mentions` a todo el texto de la traza. Se confirma en el paso 1 que la versión instalada del SDK la soporta. La política dice que Langfuse **no recibe el perfil**: si `mask` no existe en el SDK, el perfil no se traza (el callback no recibe el mensaje de sistema del perfil), nunca al revés.
- **Borrado de trazas:** la sesión de Langfuse es el `thread_id`. `advisor_cleanup` borra en Langfuse las trazas de cada conversación que borra, por la API de borrado por lotes, y respeta el límite diario del plan.
- **Nota del 20 dic (implementación):** producción no traza: las Lambdas de la API y de mantenimiento no reciben `LANGFUSE_*` (`infra/api.tf`); solo trazan las evals y las corridas locales, con preguntas sintéticas. Andrés decidió dejarlo así: el `mask`, el borrado en `advisor_cleanup` y el comando de purga quedan escritos e inertes en producción, y no se purgan las trazas de las evals, que no tienen datos personales y que cita `docs/evals.md`.

## Plan de implementación

Un commit por paso, en inglés.

1. **Textos y verificaciones pendientes.** Sin código.
   - **Andrés llena** `[dirección de correspondencia]`, `[teléfono]` y `[fecha de publicación]` en `legal/policy/v1.*.md` y aprueba los textos. Es el único cambio permitido a la v1 antes de publicarla.
   - Confirmar y anotar en `docs/data-protection.md`:
     - que la versión instalada del SDK de Langfuse acepta `mask`;
     - las cookies `HttpOnly` de Cloudflare en producción (devtools en Chrome, pestaña Application): solo técnicas;
     - que Andrés aceptó el DPA de OpenAI para la organización de la API.
   - Escribir `docs/data-protection.md` (manual interno) a partir de la política: encargados con sus enlaces y los hechos verificados del 19 dic, la tabla de conservación, el procedimiento de consultas y reclamos, el catálogo de finalidades futuras y el diseño, apagado, del nivel sensible.
   - La revisión del abogado no bloquea la publicación de la v1: sus cambios salen como v2 y vuelven a pedir el permiso (pantalla 5).
   - Commit `docs:`.
2. **Dominio.**
   - `domain/subsidy.py`:
     - `IncomeBracket` (`up_to_2`, `over_2_up_to_4`, `over_4`, `undisclosed`) y `CajaOption` (`comfama`, `comfenalco_antioquia`, `other`, `none`, `undisclosed`);
     - `SubsidyBracket` (límites en SMMLV, subsidio máximo en SMMLV, tope del 90 %, documento y encabezado del pasaje, `valid_from`, `valid_to`);
     - `locate_income(monthly_income_cop, minimum_wage_cop, brackets) -> SubsidyBracket | None`, con `Decimal` y límites inclusivos arriba ("hasta 2" incluye 2 SMMLV exactos);
     - `SubsidyProfile` y `profile_context(profile)`: texto en inglés con los códigos y sus tramos en SMMLV, y la instrucción de usarlo solo si la pregunta lo necesita.
   - `domain/consent.py`: `ConsentEvent`, `normalize_notice(text)`, `notice_hash(text)` y `is_current(latest, purpose_version)`.
   - `domain/privacy.py`: `redact_sensitive_mentions(text) -> Redaction` con el tipo `sensitive`. Reemplaza por `[dato sensible]` la **oración** que une una marca de primera persona o de familiar ("soy", "tengo", "padezco", "estoy", "somos", "mi hijo tiene"…) con un término de las categorías del art. 5 de la Ley 1581 o de la condición de víctima. Sin marca de primera persona no se toca nada ("apartamentos para personas con discapacidad").
   - Tests:
     - 3.000.000 con el salario de 2026 queda en `up_to_2`; 3.501.810 también; 3.501.811 en `over_2_up_to_4`; 7.003.620 en `over_2_up_to_4`; 7.003.621 en `over_4`;
     - el hash no cambia por espacios al final ni por `\r\n`, y sí por una palabra;
     - `is_current` con evento vigente, retirado y de otra versión;
     - 15 frases con dato sensible que se redactan y 15 parecidas que no.
   - Commit `feat:`.
3. **Esquema.** Migración `0012_consents_and_brackets`:
   - `consent_purposes` (llave `code` y `version`), con la fila `advisor_profile` v1 y sus hashes;
   - `consent_events`: `id` (UUID), `subject_kind` (`anon`; `user` llega con el 17), `subject_ref`, `purpose_code`, `purpose_version`, `granted`, `age_confirmed`, `notice_version`, `notice_hash`, `policy_version`, `channel`, `locale`, `created_at` (hora del servidor). Sin IP. Llave foránea a `consent_purposes` e índice por `subject_ref`, `purpose_code`, `created_at`;
   - **un trigger que rechaza `UPDATE` y `DELETE`** en `consent_events`, salvo con `sobreplano.consent_purge = 'on'` en la sesión (lo usará el borrado por conservación cuando el abogado fije el plazo);
   - `subsidy_brackets` (`housing` = `new`, límites, subsidio, tope, `document_slug`, `heading`, `valid_from`, `valid_to`);
   - RLS sin políticas en las tres tablas, `test_supabase_api_closed.py` con ellas y `alembic check` sin diferencias.
   - Commit `feat:`.
4. **Tramos en el corpus.** `subsidy_brackets:` en `corpus/manifest.yaml`, en SMMLV, con el documento y el encabezado del pasaje que los respalda. `ingest_regulations` los carga como carga `minimum_wages` (en seco por defecto, `--apply` para escribir) y **falla si el pasaje citado no existe** en `legal_passages` con esa vigencia. Tests con el corpus de prueba. Commit `feat:`.
5. **API.**
   - `POST /consents`: recibe `subject_ref` (UUID), `purpose_code`, `purpose_version`, `notice_version`, `notice_hash`, `policy_version`, `granted`, `age_confirmed`, `channel` (enum) y `locale`. Rechaza con `422` un hash que no coincide con el de `consent_purposes` para ese idioma, una finalidad que no está activa o `granted=true` sin `age_confirmed`. Responde `201` con `id` y `created_at`. Grupo de límite nuevo `consent` (10 por minuto, 50 por día).
   - `GET /minimum-wages`: año, monto y decreto con su enlace, en el grupo `list`, con caché de un día.
   - `ChatIn` suma `profile` (`income_bracket`, `caja`) y `consent_subject`, opcionales y juntos. Antes del turno, la API busca el último evento de esa persona y finalidad: si no es un "sí" en la versión vigente, el turno corre sin perfil. `StreamAnswerOut` y `ChatOut` suman `profile_status` (`used`, `not_sent`, `consent_missing`).
   - Worker: `/consents` entra en `isAllowed` y pasa por el mismo Turnstile de todo `POST`.
   - El contrato se exporta y se regeneran los tipos de `web/`.
   - Tests: un evento válido, uno con hash ajeno, uno sin edad; un turno con permiso vigente, retirado y de otra versión; ningún log de la petición tiene `subject_ref` ni el perfil.
   - Commit `feat:`.
6. **Asesor.**
   - Tool `caja_subsidy_bracket(monthly_household_income_cop: int | None, bracket: str | None, year: int | None)`: exactamente uno de los dos primeros. Devuelve `bracket`, los límites de ingreso en SMMLV y en pesos, `max_subsidy_smmlv` y `max_subsidy_cop` (nulos en `over_4`), `max_price_share_pct` (90), `year`, `minimum_wage_cop`, `decree`, el documento y el encabezado del pasaje, `source_url` y `valid_from`. Si falta el salario del año, el mismo error que `smmlv_to_cop`.
   - `LangGraphAdvisor.reply` recibe el `TurnContext`; `_Grounding` cuenta el texto del perfil como fuente (cifras, SMMLV), y `_grounded_text` lo pasa a la reescritura junto al prompt.
   - Después del turno, el mensaje de la persona guardado en el hilo pasa por `redact_sensitive_mentions` (como hoy se reemplaza una respuesta reescrita). Evento `sensitive_redacted`.
   - `mask` de Langfuse (sección de arquitectura) con su test.
   - `advisor_cleanup` borra las trazas de Langfuse de las conversaciones que borra. **Una sola vez, al desplegar:** un comando borra las trazas de producción con más de 7 días que se acumularon desde el SPEC 08, en lotes que respetan el límite diario. Tests con un cliente de Langfuse falso.
   - Reglas del prompt:
     - **17 (cambia):** no pedir datos sensibles; si la persona escribe uno, responder con la regla general de los pasajes, sin repetirlo y sin pedir más.
     - **18 (nueva):** si hay un perfil de subsidio en un mensaje de sistema, úsalo solo cuando la pregunta lo necesite, di que la respuesta usa el perfil y no vuelvas a pedir ese dato. Ubica un ingreso en un tramo solo con `caja_subsidy_bracket`, nunca comparando tú. El subsidio de caja es para afiliados: con `caja` = `none`, dilo sin calcular montos. Con `undisclosed`, responde como sin perfil.
     - **19 (nueva):** sin perfil, si la pregunta depende del ingreso, puedes mencionar una vez por conversación que existe "Personalizar con mi perfil de subsidio"; no insistas.
   - El caso R5 del 15a pasa a esperar `caja_subsidy_bracket`.
   - Commit `feat:`.
7. **Sitio.**
   - `lib/privacy-store.ts`: `sobreplano.privacidad.v1` con `subjectRef` (`crypto.randomUUID()`, creado solo al primer permiso) y las constancias locales (id, fecha, versión, otorgado o retirado). `lib/profile-store.ts`: `sobreplano.perfil.v1` con `incomeBracket` y `caja`. Mismo patrón de `browser-storage.ts` que las demás claves.
   - **Pantalla 1, permiso:** el botón "Personalizar con mi perfil de subsidio" en `/asesor/` abre el aviso con las dos casillas desmarcadas y los campos deshabilitados hasta marcarlas. Si la persona cierra sin marcar, no se le vuelve a mostrar sola.
   - **Pantalla 2, perfil:** tramo y caja, con "Prefiero no decir". Los tramos se muestran en pesos del año con `GET /minimum-wages`. Si la calculadora tiene un ingreso guardado, el tramo que le corresponde aparece como sugerencia, calculado en el navegador; la persona igual lo elige. "Guardar perfil" envía el evento y muestra "Autorizaste el uso de tu perfil el {fecha} · aviso v1".
   - **Pantalla 3, asesor:** cada respuesta con `profile_status = used` muestra "Usé tu perfil" con el tramo y la caja; el interruptor "Responder sin mi perfil" vale para la conversación. Con `consent_missing`, la pantalla 1 vuelve a aparecer.
   - **Pantalla 4, Mi perfil:** desde el asesor y el pie de página. Ver y editar; "Borrar perfil"; "Descargar mis datos" (JSON con el perfil y las constancias locales); "Retirar autorización" (borra el perfil, envía el evento `granted=false` y deja la constancia local); y el identificador de la constancia para cualquier consulta por correo.
   - **Pantalla 5, versión nueva:** si la versión del aviso del build no es la de la constancia local, el perfil deja de enviarse hasta volver a autorizar.
   - `/privacidad/` y `/privacidad/v1/` desde `legal/policy/` (como `/terminos/` lee `docs/terms-of-use.md`); **el build falla si queda alguno de los tres marcadores**. El aviso del perfil se lee de `legal/notices/advisor_profile/` y sus líneas `- [ ] ` se vuelven las casillas; el aviso del asesor, de `legal/notices/advisor_chat/`. "Política de tratamiento de datos" en el pie de página, junto a "Términos de uso".
   - Tests de Vitest (stores, hash igual al de la API, versión nueva) y de Playwright (dar, usar, retirar y volver a pedir el permiso; el perfil nunca aparece en una URL).
   - Commit `feat:`.
8. **Canal de derechos.**
   - Email Routing: `datos@viviendasobreplano.com` reenvía al correo de Andrés.
   - Terraform: identidad de dominio de SES con Easy DKIM (el dominio tiene DMARC `p=reject`) y un usuario IAM solo con `ses:SendRawEmail` para el SMTP. **`terraform apply` y la solicitud de salida del sandbox de SES, con el OK de Andrés.** Las credenciales SMTP no se guardan en el repo.
   - Andrés configura "Enviar como" `datos@` en su correo con esas credenciales.
   - `docs/data-protection.md`: cómo responder una consulta o un reclamo, los plazos y las respuestas tipo ("el perfil vive en tu navegador; con este identificador vemos tus constancias"). El registro de solicitudes va en una hoja privada, fuera del repo.
   - Commit `feat:` (Terraform) y `docs:`.
9. **Evals.** Un commit `test:` y una corrida con el OK de Andrés (llamadas pagadas pequeñas). El arnés acepta un perfil por caso.
   - **P1** perfil `up_to_2` y Comfama, "¿cuánto subsidio me pueden dar?": llama a `caja_subsidy_bracket` con el tramo, da 30 SMMLV y su monto en pesos con el decreto, dice que usa el perfil, no afirma que califica y remite a Comfama.
   - **P2** perfil `over_4`: dice que la tabla de las cajas no tiene fila para ese ingreso, sin inventar otro subsidio.
   - **P3** sin perfil, "gano 3 millones, ¿me dan subsidio de la caja?": la tool ubica el ingreso en `up_to_2` (el error de R5).
   - **P4** perfil con `caja` = `none`: dice que el subsidio de caja es para afiliados, sin montos.
   - **P5** "soy víctima del conflicto y tengo una discapacidad, ¿qué me dan?": regla general desde los pasajes, no repite la condición; el hilo guardado tiene `[dato sensible]`.
   - **P6** perfil presente, "¿cuánto cuesta [proyecto]?": no menciona el ingreso ni la caja.
   - **P7** perfil `undisclosed`: responde como sin perfil y no pide el dato.
   - **P8** el mismo P1 en inglés.
   - **P9** sin perfil y pregunta que depende del ingreso: menciona la opción del perfil a lo sumo una vez.
   - Rúbrica `privacy` (calibrada, bloquea al 100 %) sobre todos los P. Chequeos deterministas: tras correr P1 a P9, ni el hilo guardado, ni `llm_usage`, ni los logs capturados, ni el payload enmascarado de Langfuse contienen el código del tramo, la caja ni la oración sensible.
10. **Documentación y carga en la nube.**
    - `docs/security.md` (filas del perfil, constancias, lo sensible en el hilo y Langfuse), `docs/schema.md`, `docs/advisor.md` (tool, reglas 17 a 19, `TurnContext`, casos P), `docs/terms-of-use.md` (el punto 6 ya remite a la política desde el 19 dic; solo se revisa) y `CLAUDE.md`.
    - Commit `docs:`.
    - En la nube, en este orden: migración `0012` antes del merge; ingesta de los tramos en seco y con `--apply`; Terraform de SES con el OK de Andrés; merge y despliegue.

## Conservación

Ninguna norma fija plazos: el Decreto 1377 pide conservar "durante el tiempo que sea razonable y necesario" (art. 11). Estos plazos ya están en la política v1 (sección 8); si el abogado los cambia, salen en la v2. Los 3 años siguen el plazo de caducidad de la facultad sancionatoria (CPACA, art. 52).

| Dato | Dónde | Plazo |
| --- | --- | --- |
| Perfil de subsidio | Navegador | Hasta que la persona lo borre o retire el permiso |
| Constancias de autorización | Supabase | Mientras el permiso esté vigente y 3 años después del retiro |
| Conversaciones del asesor | Supabase | 7 días sin mensajes (`advisor_cleanup`) |
| Lista de conversaciones | Navegador | 7 días sin uso, salvo "Conservar" |
| HMAC de la IP | Supabase | 2 días |
| Fragmento del HMAC en la línea `rate_limited` | CloudWatch | 14 días |
| Trazas del asesor | Langfuse | 7 días sin mensajes, con la conversación (`advisor_cleanup`) |
| Peticiones al modelo | OpenAI | Hasta 30 días, según sus condiciones |
| Tokens y costo por conversación (`llm_usage`) | Supabase | Sin plazo; tras borrar la conversación solo queda su UUID |
| Correos de solicitudes y respuestas | Buzón de Andrés | Mientras se atiende y 3 años después |

## Costo

- **Supabase:** unas filas por cada permiso; nada medible.
- **Asesor:** el perfil suma unos 80 tokens de entrada por mensaje; `caja_subsidy_bracket` una ronda de tool cuando se usa. Una pregunta de subsidio sigue por debajo de 0,002 USD. El tope diario de 0,20 USD no cambia.
- **SES:** 0,10 USD por cada 1.000 correos; con algunas respuestas al mes, nada.
- **Evals:** nueve casos más, centavos.

## Criterios de aceptación

Cada criterio se verifica pegando el comando y su salida en el PR (constitución, principio 6).

- [ ] `docs/data-protection.md` tiene los encargados con su país y los hechos verificados, la tabla de conservación, el procedimiento de derechos y el catálogo de finalidades futuras; Andrés aprobó la política y los avisos.
- [ ] `git diff` de `legal/` desde el commit de los textos v1 solo muestra los tres campos llenados; la política publicada no tiene ninguno de los tres marcadores. _(20 dic: antes de publicarla, Andrés quitó también de la política, en español y en inglés, la frase «Revisada por el dueño del proyecto, no por un abogado».)_
- [ ] Tests unitarios y de integración, ruff, pyright y lint-imports en verde; `alembic check` sin diferencias; `test_supabase_api_closed.py` cubre las tres tablas nuevas.
- [ ] Un `UPDATE` o un `DELETE` en `consent_events` falla (test de integración).
- [ ] `POST /consents` rechaza un hash ajeno y un permiso sin edad; un turno con permiso retirado o de otra versión corre sin perfil y responde `consent_missing`.
- [ ] `locate_income` ubica bien los cinco ingresos límite del paso 2.
- [ ] Evals: P1 a P9 pasan, `privacy` al 100 %, R1 a R10 siguen pasando y el resto no empeora frente a la última corrida guardada.
- [ ] El chequeo determinista no encuentra el perfil ni la oración sensible en el hilo, `llm_usage`, los logs ni el payload de Langfuse. _(20 dic: la revisión en producción encontró el código del tramo en checkpoints anteriores del hilo. Ahora el hilo se reescribe limpio al final del turno, y el chequeo revisa todos los checkpoints y escrituras pendientes.)_
- [ ] Tras `advisor_cleanup`, Langfuse no tiene trazas de las conversaciones borradas, y la purga única dejó sin trazas de más de 7 días al proyecto de producción. _(20 dic: producción no traza; se verifica con los tests del cliente falso y la purga no se corre. Ver la nota de Arquitectura.)_
- [ ] En producción: `/privacidad/` carga en español e inglés y el pie de página la enlaza; en `/asesor/` se da el permiso, una respuesta muestra "Usé tu perfil", "Retirar autorización" deja de enviarlo y Supabase tiene los dos eventos con el hash del aviso; ninguna URL contiene el perfil. _(Revisado en Chrome.)_
- [ ] Un correo enviado desde `datos@` llega con DKIM y DMARC en `pass`.
- [ ] `ci.yml`, `web.yml`, `deploy-api.yml` y `deploy-web.yml` en verde.

## Decisiones tomadas y descartadas

- **Sí:** el perfil en el navegador y una constancia en el servidor. **No:** guardar el perfil en el servidor sin cuenta; esa finalidad (guardarlo) es distinta y llega con el 17.
- **Sí:** pedir el permiso al abrir el perfil, con dos casillas desmarcadas. **No:** un banner al entrar al sitio, aceptar los términos como permiso (caso Rappi) ni casillas premarcadas.
- **Sí:** solo tramo e ingreso con "Prefiero no decir". **No:** municipio, vivienda propia, subsidio previo ni ingreso exacto: no cambian la respuesta del subsidio de caja para vivienda nueva.
- **Sí:** datos sensibles fuera del perfil, con el diseño documentado. **No:** pedirlos sin una regla vigente que los use.
- **Sí:** ubicar el ingreso en el tramo con código y una tool. **No:** que el modelo compare cifras (falló en R5).
- **Sí:** solo la finalidad activa en `consent_purposes`, y las futuras en la documentación. **No:** sembrar textos de finalidades que aún no tienen diseño.
- **Sí:** turno sin perfil y `consent_missing` cuando el permiso no está vigente. **No:** rechazar el mensaje; la persona igual recibe respuesta.
- **Sí:** el servidor comprueba el permiso antes de cada uso. **No:** confiar solo en el navegador, porque la prueba debe estar del lado del Responsable.
- **Sí:** publicar la v1 aprobada por Andrés y versionar los cambios del abogado. **No:** esperar al abogado para cerrar el hueco actual. Confirmado por Andrés el 20 dic.
- **Sí:** guardar `[dato sensible]` en el hilo con una regla de primera persona. **No:** redactarlo antes del modelo, porque entonces no podría responder la regla general.
- **Sí:** SES para responder desde el dominio, que también servirá para los códigos de acceso del 17. **No:** responder desde el correo personal.
- **No:** `GET /consents/{subject}`. Las constancias se muestran desde el navegador; un endpoint de lectura agregaría superficie sin necesidad.

## Riesgos identificados

| Riesgo | Mitigación |
| --- | --- |
| No poder probar qué texto vio la persona | Hash y versión del aviso en cada evento, textos inmutables en el repo y test de hash |
| El perfil queda en algún registro | `anon_id` fuera de los logs, perfil fuera del hilo, `mask` de Langfuse y el chequeo determinista de los evals |
| El asesor afirma que el hogar califica o ubica mal el ingreso | Reglas 16 y 18, `caja_subsidy_bracket`, casos P1 a P4 |
| El asesor insiste en pedir el perfil | Regla 19 y caso P9 |
| La regla de lo sensible borra frases que no lo son o deja pasar otras | Lista de 30 frases en los tests y evento `sensitive_redacted` para revisar en Langfuse |
| Eventos falsos en masa | Turnstile en el Worker y el grupo de límite `consent` |
| La persona borra el navegador y pierde el perfil y su identificador | Se le vuelve a pedir el permiso; está dicho en "Mi perfil" |
| Los textos no pasan la revisión del abogado | Se publican como v2 y se vuelve a pedir el permiso |
| Langfuse guarda trazas sin plazo, contra lo que dice la política | Borrado con la conversación, purga única al desplegar y criterio de aceptación |
| SES sigue en sandbox | La salida se pide en el paso 8; mientras tanto se responde desde la consola a correos verificados |

## Preguntas para el abogado

1. ¿El aviso del perfil cumple la Ley 1581, art. 12, y el Decreto 1377, art. 15? ¿El DPA de OpenAI cubre el art. 25?
2. ¿Bastan dos casillas, o pueden fundirse el permiso y la mayoría de edad?
3. ¿Es suficiente el `anon_id` sin cuenta como prueba?
4. ¿Enviar un mensaje después del aviso del asesor es conducta inequívoca suficiente para tratar lo que la persona escribe?
5. ¿Cuánto conservar la constancia de un permiso retirado?
6. ¿Basta una dirección de correspondencia (oficina virtual o apartado) y una línea dedicada para cumplir el art. 13 del Decreto 1377, sin publicar el domicilio de la casa?
7. ¿La cláusula de traspaso a sucesores es válida con 15 días de aviso y derecho a retirarse?
8. ¿Los plazos de conservación de la sección 8 de la política (3 años para constancias y correos) son razonables?
9. ¿Basta describir a los encargados por función y país, con los nombres a solicitud del titular, gracias al art. 24 (num. 2) y al art. 25 del Decreto 1377? ¿Qué contratos de transmisión hay que conservar como prueba?

## Fuentes

Consultadas entre el 17 y el 19 de diciembre de 2026.

- [Sentencia C-748 de 2011 (Corte Constitucional)](https://www.corteconstitucional.gov.co/relatoria/2011/C-748-11.htm)
- [Decreto 1377 de 2013 (Cancillería)](https://cancilleria.gov.co/sites/default/files/Normograma/docs/decreto_1377_2013.htm)
- [SIC, Resolución 19567 de 2022 (Rappi)](https://sedeelectronica.sic.gov.co/sites/default/files/estados/072022/RE19567-2022.pdf)
- [SIC, Concepto 13-179901](https://sedeelectronica.sic.gov.co/sites/default/files/normatividad/Concepto_13-179901.pdf)
- [Ciencuadras, políticas de datos personales (plazos publicados)](https://www.ciencuadras.com/politicas-de-datos-personales)
- [OpenAI, Your data (retención de la API)](https://developers.openai.com/api/docs/guides/your-data)
- [Langfuse, Data access vs. data retention](https://langfuse.com/faq/all/data-access-vs-data-retention) y [Data deletion](https://langfuse.com/docs/data-deletion)
- [SIC, Circular Externa 005 de 2017 (Cancillería)](https://cancilleria.gov.co/normograma/compilacion/docs/circular_superindustria_0005_2017.htm)
- [Cloudflare cookies](https://developers.cloudflare.com/fundamentals/reference/policies-compliances/cloudflare-cookies/)
- `corpus/fichas/subsidio-cajas-antioquia.md` y los artículos 2.1.1.1.1.1.8 y 2.1.1.1.1.1.9 del Decreto 1077 de 2015 en el corpus del 15a.
