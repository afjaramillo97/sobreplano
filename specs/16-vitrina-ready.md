# SPEC 16 — Vitrina lista: catálogo fiel a la constructora y clics medidos

> **Estado:** implementado (2026-12-22; los trece criterios verificados en producción, PR #88)
> **Depende de:** SPEC 12, SPEC 13, SPEC 14, SPEC 15b
> **Fecha:** 2026-12-21
> **Objetivo:** Que lo que Sobreplano publica de cada proyecto coincida con lo que la constructora publica hoy (en venta, vendido, sin precio por tipología, retirado, VIS o no) y que se pueda **demostrar con datos cuántas personas llegan a cada proyecto y cuántas siguen hacia la constructora**, sin cookies ni datos personales. Con eso Andrés escribe a Capital y Londoño Gómez para pedir la autorización de la fase 2 de imágenes (programa Vitrina) con un reporte mensual en la mano.

Se implementa en dos partes que pueden ir en paralelo:

- **16a, catálogo fiel:** estado de venta, precio "desde" del proyecto, retiros, ubicación, VIS, errores de datos y un informe semanal de salud del catálogo. Scraper, API y sitio.
- **16b, clics medidos:** eventos agregados sin cookies, botón de WhatsApp con atribución y reporte mensual por constructora. Migración, endpoint, Worker y Lambda de mantenimiento.

## Por qué existe este spec

**Auditoría del 21 de diciembre de 2026** de los 55 proyectos de la API contra la página de cada constructora:

| Hallazgo | Proyectos | Qué pasa hoy | Causa |
| --- | --- | --- | --- |
| **Vendidos que aparecen "Sin precio publicado"** | Londoño Gómez: Mokana, Graz, Florencia, Ferrara, Costa Azul, Cristtali, Vittrio y Hacienda Niquía | Salen en el listado con "Sin precio publicado" | La página dice "Completamente vendido" en la cabecera; el scraper no lo lee. La hipótesis del 8 dic de que Hacienda Niquía perdía su precio era falsa: los precios de esa página son de otros proyectos ("También te puede interesar"), que el scraper ya descarta bien |
| **En venta pero retirados** | Capital: **Velvet** (Itagüí, "Desde $619.800.000") y **Puerto Vallarta** (Bello, "Desde $267.200.000") | Fuera del listado desde el 21 dic; última observación el 17 dic | Capital dejó de poner precio en cada tipología ("Consultar precios…") y solo muestra el "Desde" del proyecto. Sin precio por tipología no hay observación, y la regla del SPEC 13 los retiró |
| **Vendidos ya retirados** | Capital: Villa Vento y Acento ("Totalmente vendido."); por verificar en Londoño Gómez: Bosque Alto y Reserva de los Bosques (Réflex Living ya no está en el sitio) | Fuera del listado; la ficha dice que la constructora ya no publica precio | Correcto en el listado, pero la ficha no dice "Vendido" |
| **No es vivienda o ya no tiene contenido** | Vivaltta | En el listado, sin municipio ni barrio | Su página existe pero está vacía; antes era de oficinas y consultorios |
| **Ya no están en el sitio** | Acuarela del Parque, Art City | En el listado "Sin precio"; su enlace lleva al listado general de Medellín | El sitio nuevo no los tiene; nunca tuvieron precio, así que el SPEC 13 no los retira |
| **Sin ubicación** | Mazzi, Ventto del Río, Vittrio, Vivaltta, Ezzenti | Fuera del mapa y de la búsqueda por cercanía | Sus páginas solo traen un enlace corto (`maps.app.goo.gl`) y un Waze por `venue_id`, sin coordenadas; Ezzenti no publica mapa |
| **Tipologías partidas por renombre** | Verdeventura (6 tipologías de 52 m²: 2 vigentes y 4 que la constructora renombró el 2 dic) | La ficha mezcla las vigentes con las antiguas | La constructora renombró las tipologías y todas tienen la misma área, así que el emparejamiento por área no sirve |
| **Habitaciones sin leer** | Primavela (6 de 6 sin habitaciones) | La ficha y los filtros no muestran habitaciones | La página dice "2 habitaciones" y "1 o 2 habitaciones"; la extracción devuelve nulo en todas |
| **Galerías cortas** | Mazzi (8 fotos), Verdeventura (9), Trópico (10); el resto tiene 15 a 19 | Galería incompleta | Por verificar en el registro de la corrida (`media URL dropped`); Mazzi sirve parte de su galería desde `lh3.googleusercontent.com`, que no está permitido |
| **Planos por tipología escasos** | Parc Avignon (1 de 10), River Park (2 de 6), Poblado Central (2 de 5), Ezzenti (3 de 7), Linz (0 de 1) | Pocas tipologías con plano | Por verificar: Londoño Gómez no pone el plano dentro de la tarjeta de la tipología |
| **VIS sin clasificar** | Todos | La calculadora pide a la persona que diga si es VIS (SPEC 11d, que lo dejó para este spec) | Las páginas sí lo dicen ("Apartamentos con VIS y VIP", "Venta de Apartamentos VIS", "precio en pesos en VIS") |

**El fallo de Velvet es el más grave y el más silencioso:** un cambio de formato de la constructora sacó del catálogo un proyecto en venta, y nada avisó. Por eso este spec suma un informe semanal de salud del catálogo.

**Sin clics medidos no hay programa Vitrina.** La estrategia de imágenes (6 dic) pide unas 4 semanas de datos antes de escribir a las constructoras, y hoy no se mide nada. Con este spec en producción a principios de enero, el primer reporte estaría hacia principios de febrero.

## Alcance

**Entra:**

- 16a:
  - estado de venta del proyecto (`sale_status`) leído de la página, y "Vendido" por tipología;
  - precio "desde" del proyecto en una tabla de solo inserción, y un proyecto con "desde" vigente cuenta como vigente;
  - retiro por ausencia del listado de la constructora, tenga o no precio;
  - estados del proyecto `sold_out` y `withdrawn`, fuera del listado, el mapa y el asesor;
  - coordenadas desde enlaces cortos de Google Maps y un archivo de ubicaciones a mano;
  - VIS y VIP por proyecto;
  - arreglos de datos: habitaciones de Primavela, galerías cortas, tipologías renombradas en la ficha, Vivaltta;
  - informe semanal de salud del catálogo por correo.
- 16b:
  - `POST /events` con totales diarios por proyecto y tipo, sin IP ni cookies;
  - botón de WhatsApp de la sala de ventas con un mensaje que menciona a Sobreplano;
  - UTM en todos los enlaces de salida;
  - reporte mensual por constructora, por correo y en S3;
  - política de tratamiento v2 con un párrafo sobre la medición agregada;
  - datos estructurados (JSON-LD) en las fichas.

**Fuera:**

- Fecha de entrega: ninguna de las dos constructoras la publica de forma estructurada.
- Un dashboard con inicio de sesión (va después de las cuentas, SPEC 17).
- Pedir la autorización de la fase 2: es un correo de Andrés con el primer reporte.
- Una tercera constructora (Conaltura, Coninsa): el precio "desde" del proyecto la facilita, pero va en su propio spec.
- Contar personas: sin identificadores solo se cuentan vistas y clics.

## 16a — Catálogo fiel

### Estado de venta

| `sale_status` | Londoño Gómez (etiqueta de la cabecera, después del tipo) | Constructora Capital | En el sitio |
| --- | --- | --- | --- |
| `launch` | "Lanzamiento" | — | Listado, con la etiqueta "Lanzamiento" |
| `selling` | "En venta", "Construcción y venta", "Entrega inmediata" | Por defecto | Listado |
| `sold_out` | "Completamente vendido" | "Totalmente vendido." en la presentación | Fuera del listado, el mapa y el asesor; la ficha dice **"Vendido"** y conserva el histórico |
| `not_housing` | Página sin tipologías ni tipo "Apartamentos", o tipo de oficinas, consultorios o lotes | Tipo no residencial | Fuera del catálogo; la ficha responde 410 |
| `unknown` | Sin etiqueta | — | Como hoy |

- Lo lee el **parser determinista**, no el LLM: es una etiqueta fija de la plantilla.
- Por tipología, Londoño Gómez escribe "Vendido" en la tarjeta. La extracción suma `sold: bool` y una tipología vendida que ya existe pasa a `sold` en vez de esperar 3 días para `not_published`. La ficha la muestra como "Vendida".

### Precio "desde" del proyecto

- Tabla nueva `project_price_observations` (de solo inserción, una por proyecto y día en Bogotá, como `price_observations`) con `price_cop` y `observed_on`. Capital lo publica en la cabecera ("Desde $619,800,000", con su equivalente en dólares, que se descarta).
- **Un proyecto es `current` si tiene una tipología vigente o un "desde" observado dentro del corte de su constructora** (la misma regla de 3 días del SPEC 13).
- En el listado y la ficha: "Desde $619.800.000 · precio del proyecto; las tipologías no publican precio". El asesor lo cita como precio "desde" del proyecto, nunca como precio de una tipología; el $/m² y las simulaciones por tipología lo ignoran.
- Esto devuelve Velvet y Puerto Vallarta al catálogo con su precio real.

### Retiros

- `projects.last_listed_on`: el último día en que el proyecto apareció en el listado de su constructora.
- **`withdrawn`** si no aparece en el listado durante 3 días con corrida de su constructora, tenga o no precio. Así salen Acuarela del Parque y Art City.
- El estado del proyecto pasa a ser: `sold_out` > `withdrawn` > `current` > `not_published` > `no_price`. Los dos primeros salen del listado, el mapa y el asesor (salvo búsqueda por nombre), como los retirados del SPEC 13. Nada se borra.
- La ficha de un retirado no enlaza a "Ver en el sitio" si su `source_url` lleva al listado general (Acuarela del Parque, Art City).

### Ubicación

- Un enlace `maps.app.goo.gl` de la página se resuelve con una sola petición que sigue la redirección **solo hacia `www.google.com/maps`**, y se leen las coordenadas de `@lat,lon` o de `/place/lat+lon`. Mismo user-agent, `robots.txt` y espera de 2 s.
- Si no hay enlace utilizable (Ezzenti), `data/locations.yaml` guarda coordenadas puestas a mano, con la fuente (dirección publicada por la constructora) y la fecha. Las coordenadas leídas de la página nunca pisan las de ese archivo.
- Las ubicaciones siguen sin sobrescribirse solas (regla del 30 nov): un punto nuevo solo se registra en el log.

### VIS y VIP

- `projects.housing_class` (`vis`, `vip`, `vis_vip`, `no_vis`, `unknown`), leído por el parser de lo que la página declara: título, meta descripción y cabecera ("VIS", "VIP", "vivienda de interés social"). Sin declaración, `unknown`.
- **Chequeo contra el tope:** si un proyecto dice VIS y una tipología vigente pasa el tope del año (150 SMMLV en el Valle de Aburrá con `minimum_wages`), queda en el informe de salud; no se corrige solo.
- La calculadora del SPEC 11d usa `housing_class` como valor inicial; la persona lo puede cambiar. El asesor lo usa solo como "la constructora lo anuncia como VIS".

### Arreglos de datos

1. **Primavela:** las habitaciones de "2 habitaciones" se leen como 2, y "1 o 2 habitaciones" queda nulo, con su caso en el golden set de extracción. Revisar en `page_extractions` por qué hoy salen todas nulas.
2. **Galerías cortas:** en el paso 1 se cuentan las líneas `media URL dropped` de Mazzi, Verdeventura y Trópico en la última corrida. `lh3.googleusercontent.com` **no** se permite (como Pantheon el 10 dic: es un host de Google, no de la constructora). Si la causa es otra (carga diferida, selector), se arregla el selector.
3. **Planos por tipología:** en el paso 1 se revisa en el HTML guardado si Londoño Gómez publica el plano de cada tipología en otro lugar de la página. Si no lo publica, se documenta como hueco conocido.
4. **Tipologías que ya no se publican:** la ficha las agrupa debajo de las vigentes, plegadas, bajo "Tipologías que ya no se publican", con su histórico. Unir historias de tipologías renombradas sigue en el backlog ("Nombres estables de tipologías").
5. **Vivaltta** queda `not_housing`.

### Informe de salud del catálogo

Cada lunes, después de la corrida, la Lambda de mantenimiento arma el informe y lo envía a Andrés por SES. El correo va a una dirección verificada, así que funciona aun con SES en sandbox. Incluye:

- **proyectos que siguen en el listado de su constructora sin observación de precio** (por tipología o del proyecto) en 2 días o más: el caso de Velvet;
- cambios de `sale_status` y de `housing_class` de la semana;
- galerías que bajaron más de la mitad frente a la semana anterior;
- proyectos sin ubicación, tipologías vigentes sin área o sin habitaciones;
- proyectos que dicen VIS con una tipología por encima del tope.

Si no hay nada que reportar, el correo dice "Sin novedades" en una línea. Además se publica la métrica `CatalogAnomalies`.

## 16b — Clics medidos

### Qué se mide

| `kind` | Cuándo |
| --- | --- |
| `view` | La ficha del proyecto se muestra (una vez por sesión del navegador) |
| `site` | Clic en "Ver en el sitio de la constructora" |
| `whatsapp` | Clic en "Escribir por WhatsApp" |
| `tour` | Clic en un recorrido 3D o 360° |
| `video` | Clic que carga un video |
| `plan` | Apertura de un plano |
| `advisor_link` | Clic en un enlace a una ficha desde una respuesta del asesor |

- **Solo totales:** tabla `project_events_daily` (`day`, `project_id`, `kind`, `count`), que se incrementa con un upsert. **Sin IP, user-agent, referer, cookies ni identificador.** No es un dato personal, así que no hace falta autorización.
- **Duplicados:** el navegador manda cada par (proyecto, tipo) una sola vez por sesión, con una marca en `sessionStorage`, y solo con la pestaña visible.
- **Envío:** `navigator.sendBeacon` a `POST /api/events` con `{ "project": slug, "kind": … }` (máx. 256 bytes).
- **Worker:** `/events` entra en `isAllowed` **sin Turnstile** (un beacon no puede resolverlo). El cuerpo se valida (slug con su formato, `kind` del enum), se descartan los user-agents de bots conocidos y se aplica un grupo de límite propio, `events` (60 por minuto y 1.000 por día por IP, con el HMAC del SPEC 10). El límite es la única protección contra el inflado; el reporte lo dice.
- El sitio sigue sin cookies.

### WhatsApp con atribución

- El scraper lee el enlace de WhatsApp de la sala de ventas de cada proyecto, si lo publica (Londoño Gómez lo pone en la ficha; Capital, en "Capital te contacta"), y guarda **solo el número**, en `projects.whatsapp_number`.
- La ficha muestra "Escribir por WhatsApp", que abre `https://wa.me/{número}?text=` con "Hola, vi el proyecto {nombre} en Sobreplano (viviendasobreplano.com) y quiero más información." **Así la constructora ve en su propio chat que el contacto viene de Sobreplano**, sin seguimiento.
- Es un número comercial de la constructora publicado por ella, no un dato personal.

### UTM

Todos los enlaces de salida llevan `utm_source=sobreplano`, `utm_medium=referral`, `utm_campaign={slug}` y `utm_content={kind}`: sitio, recorridos, videos, planos, fotos y WhatsApp (en el texto, no en la URL). La constructora ve los mismos clics en su Analytics.

### Reporte mensual

- El día 1 de cada mes a las 7:17 a. m., la Lambda de mantenimiento arma un reporte **por constructora** del mes anterior:
  - vistas y clics por proyecto y tipo, con la variación frente al mes anterior;
  - los proyectos con más clics hacia la constructora;
  - lo que Sobreplano registró de su catálogo: proyectos publicados, precios observados y cambios de precio;
  - una nota de método: "Conteos agregados sin cookies ni datos personales; una persona puede sumar varios clics".
- Se guarda como HTML y CSV en un bucket privado de S3, y llega a Andrés por SES con los HTML adjuntos, listo para reenviar.
- CLI `report_developer_clicks --developer capital --month 2027-01` para generar cualquier mes a pedido.
- **Decisión de Andrés del 21 dic: la opción recomendada.** Un correo mensual automático en vez de un dashboard, porque un dashboard necesita inicio de sesión (SPEC 17) o exponer datos de las constructoras en una página pública.

### Política v2

`legal/policy/v2.es.md` y `v2.en.md`: la v1 más un párrafo en la sección 2: "Contamos cuántas veces se ve cada proyecto y cuántos clics llevan a la constructora, en totales por día, sin cookies ni datos que te identifiquen". No cambia ninguna finalidad, así que **no se vuelve a pedir ningún permiso** (regla 4 de `legal/README.md`). Los avisos no cambian.

### JSON-LD

Cada ficha suma datos estructurados `schema.org/ApartmentComplex` con nombre, dirección, coordenadas, constructora (`Organization`) y enlace a la página oficial. Sin `Offer` ni precios: el precio "desde" no es una oferta de Sobreplano. Andrés registra el dominio en Google Search Console; sin tráfico, el reporte llegaría vacío.

## Enmiendas del paso 1 (21 dic 2026)

Lo que mostró el HTML guardado y las decisiones que cambian lo escrito arriba. El detalle está en `docs/scrapers/*.md`.

- **Coordenadas _(Andrés)_:** se lee primero `!3d…!4d…`, que es el punto del lugar. `@lat,lon` es el centro de la vista y queda unos 285 m corrido; pasa a ser el último respaldo. La redirección se lee de la cabecera `Location`, sin pedir la página de Google.
- **Rangos de habitaciones _(Andrés)_:** "1 o 2 habitaciones" es 1, el mínimo, como en el resto del golden set. No queda nulo.
- **Primavela:** la extracción ya trae las habitaciones. Faltaban porque las tipologías se crearon cuando la página no las daba. El scraper llena una habitación o un baño guardado como nulo; nunca pisa uno que ya existe.
- **Graz** no dice "Completamente vendido", pero sus 6 tipologías dicen "Vendido". Si todas las tarjetas de una página de Londoño Gómez están vendidas, el proyecto es `sold_out`.
- **Bosque Alto** está vendido; **Reserva de los Bosques** no (lanzamiento, 0 de 5 vendidas).
- **Vivaltta** salió del listado el 3 de diciembre y el scraper ya no la visita: la migración `0014` la marca `not_housing`.
- **Ezzenti** ya publica un enlace de mapa: no necesita entrada en `data/locations.yaml`.
- **Galerías cortas:** Mazzi, Verdeventura y Trópico publican esas fotos y ninguna se descarta. No hay nada que arreglar.
- **Planos:** cada tarjeta trae el suyo. Se perdían al emparejar solo por área; ahora manda el nombre de la tarjeta (con un área a menos de 1 m²) y, sin él, el área.

## Enmiendas de la implementación

- **"Desde" del proyecto (paso 4):** lo lee el parser de `#p_landing`, no el LLM. Es una etiqueta fija y así ninguna extracción puede cambiarlo.
- **`sold` (paso 4):** el sitio nuevo de Londoño Gómez escribe "Vendido" antes del nombre, y en el texto limpio parecía el final de la tipología anterior: el modelo no marcó ninguna de las 7 vendidas de Atlántica. El parser mueve la marca detrás del nombre y el eval pasa a 100 % de campos.

- **Calculadora (paso 6):** la ficha pasa la clase a la calculadora con `/calculadora/?vivienda=vis|no-vis`. No se guarda hasta que la persona cambie algo.
- **Informe de salud (paso 7):** no revisa el área porque el esquema ya obliga a tener una. Incluye los proyectos listados que nunca han tenido precio. La métrica sale en el log (embedded metric format), sin permiso nuevo.
- **Prompt del asesor (paso 5):** además de la regla 20, la regla 12 fija cómo se dice un último precio, y la 20 pide comparar con el tope VIS cuando la página no declara nada (`docs/evals.md`).
- **Eventos (paso 8):** si los contadores del límite están caídos, `/events` responde 503 y no cuenta. A un bot se le responde 204 sin contar.
- **UTM (paso 9):** los llevan los enlaces al sitio, los recorridos y los planos, y los del asesor a la página de un proyecto. No los llevan las imágenes ni el reproductor de YouTube, que no son visitas a la constructora.
- **WhatsApp (paso 9):** el botón sale solo en proyectos en venta.
- **Reporte (paso 10):** "clics hacia la constructora" son sitio, WhatsApp y recorrido. Sin `--send`, el CLI guarda los archivos y no manda el correo.
- **JSON-LD (paso 11):** `ApartmentComplex` no tiene un campo para la constructora; va como `publisher` (`Organization`) de la página oficial, en `subjectOf`.
- **Política v2 (paso 11):** dice que rige desde el 22 de diciembre de 2026. Si se publica otro día, hay que cambiar la fecha antes de fusionar.

## Plan de implementación

Un commit por paso, en inglés. 16a son los pasos 1 a 7; 16b, los 8 a 12; las migraciones de 16a y 16b son `0014` y `0015`, en el orden en que se fusionen (quien fusione segundo reapunta `down_revision`).

1. **Verificaciones.** Sin código. Anotar en `docs/scrapers/*.md`:
   - **Velvet y Puerto Vallarta:** en `scrape_runs` y `page_extractions` del 18 al 21 dic, confirmar que la extracción devolvió tipologías sin precio y que no hubo un error;
   - el selector de la etiqueta de estado de Londoño Gómez en 5 páginas (Mokana, Atlántica, Mazzi, Verdeventura, Vittrio) y "Totalmente vendido." en Capital (Villa Vento, Acento);
   - el selector del "Desde" de la cabecera de Capital y del enlace de WhatsApp en las dos constructoras;
   - las líneas `media URL dropped` de Mazzi, Verdeventura y Trópico; los planos de Parc Avignon en el HTML guardado; la extracción de Primavela;
   - los enlaces `maps.app.goo.gl` de Mazzi, Ventto del Río y Vittrio, resueltos a mano una vez, y la dirección publicada de Ezzenti;
   - dónde declara cada página VIS o VIP.
   - Commit `docs:`.
2. **Dominio.** `domain/scraping.py`: `SaleStatus`, `HousingClass`, `sold` en `ExtractedUnitType`, el "desde" del proyecto en `ExtractedProject`. `domain/catalog.py`: el estado del proyecto con el orden nuevo y el "desde" vigente; `exceeds_vis_cap(price, wage, municipality)`. Tests de cada estado y de los bordes del corte. Commit `feat:`.
3. **Esquema.** Migración `0014_catalog_status`: `projects.sale_status`, `housing_class`, `last_listed_on`, `whatsapp_number`; `unit_types.sold_on`; `project_price_observations` (de solo inserción, con el mismo trigger que `price_observations`); RLS sin políticas; `test_supabase_api_closed.py`. Commit `feat:`.
4. **Scrapers.**
   - Londoño Gómez: etiqueta de estado, "Vendido" por tipología, WhatsApp, VIS, `maps.app.goo.gl`.
   - Capital: "Desde" del proyecto, "Totalmente vendido.", WhatsApp, VIS.
   - Los dos: `last_listed_on` desde el listado, `data/locations.yaml`, `not_housing`.
   - El prompt de extracción sube de versión por `sold` y las habitaciones; el golden set suma Primavela, una tipología vendida de Atlántica y una de Capital con "Consultar precios…". La reutilización por llave (texto, modelo y versión del prompt) vuelve a extraer una sola vez.
   - Tests con HTML guardados de las páginas del paso 1.
   - Commit `feat:` y `test:`.
5. **API y asesor.** `ProjectOut` suma `sale_status`, `housing_class`, `from_price` (con fecha) y los estados `sold_out` y `withdrawn`; los filtros y `current_only` siguen el orden nuevo. Las tools del asesor tratan `from_price` como precio del proyecto y excluyen `sold_out` y `withdrawn` (salvo búsqueda por nombre). Caso nuevo del asesor: "¿cuánto cuesta Velvet?" responde con el "desde" del proyecto y su fecha, sin inventar tipologías. Contrato exportado y tipos de `web/` regenerados. Commit `feat:`.
6. **Sitio.** Listado y mapa sin `sold_out` ni `withdrawn`; etiqueta "Lanzamiento"; "Desde … · precio del proyecto"; ficha con "Vendido", tipologías vendidas, "Tipologías que ya no se publican" plegadas y sin "Ver en el sitio" para un enlace muerto; la calculadora toma `housing_class` como valor inicial. Tests de Vitest y Playwright. Commit `feat:`.
7. **Informe de salud.** Evento `{"task": "catalog_health"}` en la Lambda de mantenimiento, programado los lunes a las 7:47 a. m. (después de la corrida y del build), correo por SES a la dirección verificada de Andrés, métrica `CatalogAnomalies`. Terraform con el OK de Andrés. Tests con una base de prueba que reproduce Velvet. Commit `feat:`.
8. **Eventos.** Migración `0015_project_events`; `POST /events` con su validación y el grupo `events`; el Worker lo permite sin Turnstile y filtra bots; `lib/events.ts` con `sendBeacon`, `sessionStorage` y visibilidad. Tests de la API (incremento, `kind` inválido, slug inexistente sin crear filas), del Worker y de Vitest. Commit `feat:`.
9. **WhatsApp y UTM.** Botón en la ficha con el texto de atribución; `utm_content` en todos los enlaces de salida; eventos de cada clic. Commit `feat:`.
10. **Reporte mensual.** Evento `{"task": "developer_report", "month": …}`, bucket privado de S3 con cifrado y bloqueo público, Scheduler del día 1, correo con adjuntos y CLI. Terraform con el OK de Andrés. Commit `feat:`.
11. **Política v2 y JSON-LD.** `legal/policy/v2.*.md`, `/privacidad/` muestra la v2 y `/privacidad/v1/` sigue publicada; JSON-LD validado con el validador de schema.org en el paso de verificación. Commit `feat:`.
12. **Documentación.** `docs/schema.md`, `docs/scrapers/*.md`, `docs/advisor.md`, `docs/deploy.md` (eventos, Lambda, bucket), `docs/security.md` (endpoint sin Turnstile y su límite), `docs/data-protection.md` (por qué los eventos no son datos personales), `docs/backlog.md` y `CLAUDE.md`. Commit `docs:`.

## Costo

- **Supabase:** unas 55 × 7 filas por día como máximo en `project_events_daily`; nada medible.
- **Lambda y SES:** un informe semanal y un reporte mensual; centavos.
- **S3:** unos KB por reporte.
- **Extracción:** una sola reextracción de las 55 páginas por la versión nueva del prompt: unos 0,01 USD.

## Criterios de aceptación

Cada criterio se verifica pegando el comando y su salida en el PR (constitución, principio 6), y se marca aquí.

- [x] Las verificaciones del paso 1 están en `docs/scrapers/*.md`, con la causa confirmada de Velvet y Puerto Vallarta. _(Las páginas dejaron de publicar el precio por tipología el 18 dic; `docs/scrapers/constructora-capital.md`.)_
- [x] Tests unitarios y de integración, ruff, pyright y lint-imports en verde; `alembic check` sin diferencias; `test_supabase_api_closed.py` cubre las tablas nuevas. _(CI de #87; en local, 1.599 unitarios y 248 de integración.)_
- [x] Tras la primera corrida en producción: los 8 vendidos de Londoño Gómez de la auditoría son `sold_out`, Vivaltta es `not_housing`, Acuarela del Parque y Art City son `withdrawn` (tras 3 días), y Velvet y Puerto Vallarta vuelven a `current` con su "desde". _(Corridas del 22 dic: 51 páginas, 0 fallas. Los 8 son `sold_out`; Acuarela del Parque, Art City y Réflex Living ya son `withdrawn`, porque su último listado es del 25 nov; Velvet desde 619,8 M y Puerto Vallarta desde 267,2 M.)_
- [x] El listado de `/proyectos/` ya no muestra "Sin precio publicado" en ningún proyecto vendido o retirado. _(Revisado en Chrome.)_ _(22 dic: 39 proyectos, ninguno "Sin precio publicado".)_
- [x] Mazzi, Ventto del Río y Ezzenti tienen ubicación y salen en el mapa. _(El mapa cuenta 39 de 39.)_
- [x] Primavela tiene habitaciones en sus tipologías de "2 habitaciones"; el golden set de extracción no empeora. _(Sus 6 tipologías las tienen en producción; eval de extracción: precios 116/116, recall 98,3 %, campos 100 %.)_
- [x] Cada proyecto tiene `housing_class`; los que la página declara VIS están marcados. _(54 de 54; 10 `vis` y 1 `vis_vip`, el resto `unknown`.)_
- [x] El primer informe de salud llega por correo, y una prueba con un proyecto listado sin observación lo reporta. _(Enviado desde la Lambda el 22 dic con 4 hallazgos y recibido por Andrés; reporta Reserva de los Bosques, listado y con 14 corridas sin precio.)_
- [x] En producción, una vista y un clic de prueba suman 1 en `project_events_daily`, sin ninguna columna con IP, user-agent ni identificador; un segundo clic en la misma sesión no suma. _(Mazzi, 22 dic: `view` 1 y `site` 1, iguales tras el segundo clic. Columnas: `project_id`, `day`, `kind`, `count`.)_
- [x] "Escribir por WhatsApp" abre el chat con el texto de atribución en un proyecto de cada constructora. _(Andrés lo abrió en Mazzi y Velvet el 22 dic.)_
- [x] El reporte de prueba de diciembre (`--month 2026-12`) se genera, llega por correo y queda en S3. _(Generado por la Lambda el 22 dic: 4 archivos en S3 y correo recibido por Andrés.)_
- [x] `/privacidad/` muestra la v2 y `/privacidad/v1/` sigue publicada; el JSON-LD de una ficha pasa el validador. _(validator.schema.org sobre Mazzi: 0 errores, 0 advertencias.)_
- [x] `ci.yml`, `web.yml`, `deploy-api.yml`, `deploy-web.yml` y `deploy-scraper.yml` en verde. _(`ci` y `web` en #87; los tres despliegues en `main` tras la fusión.)_

## Decisiones tomadas y descartadas

- **Sí:** los vendidos salen del listado, el mapa y el asesor, con ficha e histórico. **No:** dejarlos con una etiqueta "Vendido" en el listado. _(Andrés, 21 dic.)_
- **Sí:** reporte mensual por correo y en S3. **No:** dashboard, que necesitaría inicio de sesión o exponer datos de las constructoras. _(Andrés, 21 dic: la opción recomendada.)_
- **Sí:** precio "desde" del proyecto en una tabla propia. **No:** asignarlo a la tipología más barata: no se sabe a cuál corresponde.
- **Sí:** el estado de venta por el parser. **No:** por el LLM: es una etiqueta fija de la plantilla.
- **Sí:** retiro por ausencia del listado, tenga o no precio. **No:** esperar a que una página sin precio "pierda" un precio que nunca tuvo.
- **Sí:** totales agregados sin identificadores. **No:** contar personas: haría falta un identificador, y con él un dato personal y una autorización.
- **Sí:** `/events` sin Turnstile, con límite por IP y filtro de bots. **No:** Turnstile en un beacon, que no puede resolverlo.
- **Sí:** atribución en el texto de WhatsApp. **No:** un número intermedio de Sobreplano.
- **Sí:** `lh3.googleusercontent.com` sigue sin permiso. **No:** abrir el CSP a un host de Google para una galería.
- **No:** unir historias de tipologías renombradas en este spec: va con "Nombres estables de tipologías".

## Riesgos identificados

| Riesgo | Mitigación |
| --- | --- |
| Una constructora cambia su plantilla y el estado de venta deja de leerse | `unknown` como estado neutro y el informe semanal de salud (cambios de estado y proyectos sin observación) |
| Inflado de clics con un script | Límite `events` por IP, filtro de bots, una vez por sesión, y la nota de método del reporte |
| Un "desde" del proyecto se confunde con el precio de una tipología | Texto explícito en el sitio y en el asesor, y un caso de eval |
| Un enlace corto de Google lleva a otro sitio | Solo se sigue la redirección hacia `www.google.com/maps`; si no, `data/locations.yaml` |
| El reporte llega vacío por falta de tráfico | JSON-LD, Search Console, y enlazar el sitio en la página personal y LinkedIn |
| SES sigue en sandbox | El informe y el reporte van a la dirección verificada de Andrés, que el sandbox permite |
