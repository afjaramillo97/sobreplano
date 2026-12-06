# SPEC 14 — Imágenes, recorridos y videos de las constructoras, sin copiarlos

> **Estado:** borrador
> **Depende de:** SPEC 06, SPEC 07, SPEC 11a a 11d, SPEC 12, SPEC 13 (se implementa después: toca los mismos archivos)
> **Fecha:** 2026-12-06
> **Objetivo:** Mostrar en el sitio las fotos, renders, recorridos 3D y videos que cada constructora publica en su ficha, cargados desde su origen sin descargar ni guardar ninguna imagen, con crédito, leyenda de referencia y retiro a pedido.

## Por qué existe este spec

Hoy todas las fichas muestran nuestro dibujo (`web/src/components/ProjectImage.tsx:1-24`) con el texto "Aún no tenemos fotos de este proyecto" (`web/src/pages/proyectos/[slug].astro:83-90`). Las fotos son lo primero que mira quien busca vivienda sobre plano, y las constructoras ya las publican.

El doc del proyecto *Estrategia de imágenes de las constructoras* (6 dic.) define el marco legal y lo resume así:

- **Copiar una foto o un render** (descargarlo, guardarlo en S3 o Cloudflare, optimizarlo con `astro:assets`, dibujarlo en el og:image) es reproducción sin autorización. La Ley 1915 de 2018 incluye la copia temporal, y el Decreto 370 de 2026 fija entre 10 y 50 SMMLV **por obra** sin probar el daño. Este spec no copia nada.
- **Cargar la imagen desde el servidor de la constructora** (`<img src>` a su URL), con crédito y enlace, no está prohibido de forma expresa en Colombia. La DNDA ha dicho que enlazar contenido ya publicado no es una nueva comunicación pública. En la UE solo se exige permiso si se eluden medidas técnicas contra el enmarcado. Por eso aquí nunca se elude un bloqueo.
- **Los renders son publicidad:** la Circular 004 de 2024 de la SIC aplica a quien publicite vivienda. Sobreplano repite la leyenda de "imágenes de referencia" y mantiene precio, área y ubicación en la misma vista.
- **Las constructoras deben ver a Sobreplano como vitrina**, no como amenaza: crédito visible, enlace a su sitio, una página para ellas y retiro en 48 horas si lo piden. La licencia "Vitrina" (copias optimizadas, recorridos embebidos) es otro spec.

Estado del código (`main` en `20065ee`):

- `src/sobreplano/domain/scraping.py:69-80`: `ParsedProjectPage` trae URL canónica, municipio, slug, ubicación y texto limpio; nada de medios.
- `src/sobreplano/infrastructure/scraping/constructora_capital.py:104-144` y `londono_gomez.py:85-124`: cada `parse_project` lee la ubicación antes de `clean_text`, que borra los enlaces del árbol. Los medios se leen en el mismo punto.
- `src/sobreplano/application/scrape_developer.py:201-237`: `_scrape_page` guarda el HTML crudo, extrae y registra precios. No pide ninguna URL más allá de la ficha.
- `src/sobreplano/infrastructure/scraping/http_fetcher.py:86-108`: el robots.txt de cada origen ya se lee y se guarda en caché por origen.
- `web/astro.config.mjs:33-48`: CSP con `img-src 'self' data: blob:`. `Astro.csp.insertDirective` fusiona los valores de una directiva existente (`node_modules/astro/dist/core/csp/runtime.js:9-17`), y `/asesor/` ya la usa para Turnstile (`web/src/pages/asesor/index.astro:15-19`).
- `web/DESIGN.md:112` dice que la imagen del proyecto "nunca" será una foto realista. Este spec cambia esa regla.

HTML crudo revisado (Capital, 4 nov., 27 fichas):

- `og:image` en todas, con ruta relativa `web_datas/…webp`.
- Galería en `#p_imagenes`, enlaces `a[rel^="shadowbox[galeria"]` a las imágenes grandes.
- Plantas en `#p_plantas`.
- Recorridos: enlaces a `my.matterport.com/show/?m=…` y a su propio `/360/{nombre}.html`.
- YouTube en `#p_avances`.

Londoño Gómez (WordPress desde el 26 nov., revisado en vivo el 6 dic.):

- `og:image` de Yoast e imágenes en `/wp-content/uploads/AAAA/MM/`.
- 360 en `visualid-arq.com` y `onelinkapps.com`.
- Miniaturas de YouTube (`img.youtube.com/vi/{id}/…`).
- Los selectores de su galería se fijan en el paso 1.

## Alcance

**Entra:**

- El scraper lee de cada ficha, sin pedir ninguna URL adicional, hasta 8 imágenes (portada primero), hasta 3 recorridos y hasta 2 videos de YouTube. Guarda **solo las URLs**, validadas en el dominio.
- Tabla `project_media` y columna `developers.media_allowed` (migración `0010`).
- La API: `cover_image_url` en el listado; `media` (imágenes, recorridos y videos) en el detalle. Un proyecto `not_published` (SPEC 13) o de una constructora con `media_allowed = false` no devuelve medios.
- El sitio carga las imágenes desde el origen de la constructora en:
  - la galería de la ficha;
  - las tarjetas del listado, del inicio y del popup del mapa;
  - el panel y las tarjetas del asesor;
  - la cabecera de cada columna del comparador.
- Si una imagen no carga, se ve nuestro dibujo, sin reintentos.
- Recorridos 3D como botones que abren el sitio original en otra pestaña. Videos de YouTube con el reproductor de `youtube-nocookie.com`, que solo se carga al hacer clic.
- Crédito, enlace con UTM y leyenda de referencia junto a la galería.
- CSP: `img-src` con los orígenes de medios del catálogo y `frame-src https://www.youtube-nocookie.com` solo en la ficha.
- Página `/constructoras/`, enlace en el pie, cláusula nueva en los términos y correo `contacto@viviendasobreplano.com` con Cloudflare Email Routing (gratis), reenviado al correo de Andrés.
- La constitución pasa a 1.2.0: el principio 3 prohíbe descargar, guardar o transformar imágenes de las constructoras.
- Catálogo ficticio con medios propios servidos en local para Playwright y Lighthouse.

**Fuera (para otros specs):**

- La licencia "Vitrina": copias optimizadas (AVIF, tamaños por dispositivo), og:image con foto, recorridos de Matterport o 360 embebidos, reporte mensual de clics por constructora.
- Plantas por tipología y su lectura con visión (`docs/backlog.md:10-22`). Las imágenes de `#p_plantas` no entran a la galería.
- Lightbox o zoom en la galería.
- Un chequeo automático de hotlink: se verifica a mano una vez por constructora (paso 1) y el `onerror` del navegador cubre el resto.
- Logos de las constructoras: se nombran como texto.
- Medios en las tools del asesor: el modelo no recibe URLs de imágenes.
- Formulario de contacto en el sitio.

## Modelo de datos

Migración `migrations/versions/0010_project_media.py`:

```sql
CREATE TYPE media_kind AS ENUM ('image', 'tour', 'video');

CREATE TABLE project_media (
  id uuid PRIMARY KEY,
  project_id uuid NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
  kind media_kind NOT NULL,
  url text NOT NULL CHECK (length(url) <= 500 AND url LIKE 'https://%'),
  position smallint NOT NULL CHECK (position >= 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (project_id, kind, url),
  UNIQUE (project_id, kind, position)
);
CREATE INDEX ix_project_media_project_id ON project_media (project_id);
ALTER TABLE project_media ENABLE ROW LEVEL SECURITY;   -- mismo patrón que 0009_security.py:43-44
REVOKE ALL ON project_media FROM anon, authenticated;

ALTER TABLE developers ADD COLUMN media_allowed boolean NOT NULL DEFAULT true;
```

`project_media` no es append-only: refleja lo que la ficha muestra hoy y se reemplaza en cada lectura de la ficha. El histórico sigue siendo solo de precios.

Dominio (`src/sobreplano/domain/media.py`, puro):

```python
class MediaKind(StrEnum):
    IMAGE = "image"
    TOUR = "tour"
    VIDEO = "video"

MAX_IMAGES, MAX_TOURS, MAX_VIDEOS = 8, 3, 2
MAX_MEDIA_URL_LENGTH = 500
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".avif")

@dataclass(frozen=True)
class ProjectMedia:
    kind: MediaKind
    url: str        # ya normalizada y validada
    position: int   # orden dentro de su kind; la imagen 0 es la portada

@dataclass(frozen=True)
class MediaPolicy:
    image_hosts: frozenset[str]   # por sitio, p. ej. {"www.constructoracapital.com"}
    tour_hosts: frozenset[str]    # p. ej. {"my.matterport.com", "visualid-arq.com"}

def media_from_candidates(candidates: Iterable[tuple[MediaKind, str]], policy: MediaPolicy) -> tuple[ProjectMedia, ...]
```

`ParsedProjectPage` gana `media: tuple[ProjectMedia, ...] = ()`. `Developer` gana `media_allowed: bool = True`.

**Reglas de las URLs** (en el dominio, con tests; una URL que no cumple se descarta y se registra en el log):

- `https`, sin usuario ni contraseña, sin puerto, sin espacios ni `"'<>`, hasta 500 caracteres, sin fragmento.
- Imagen: host en `image_hosts`; la ruta termina en una de `IMAGE_EXTENSIONS` (sin distinguir mayúsculas). `capital…jpg.webp` cuenta como `.webp`.
- Recorrido:
  - host en `tour_hosts`;
  - Matterport se normaliza a `https://my.matterport.com/show/?m={id}` con `id` de 11 caracteres `[A-Za-z0-9]`;
  - los demás se guardan sin query string.
- Video: id de YouTube `[A-Za-z0-9_-]{11}` sacado de `youtube.com/embed/{id}`, `youtube.com/watch?v={id}`, `youtu.be/{id}` o `img.youtube.com/vi/{id}/…`. Se guarda como `https://www.youtube.com/watch?v={id}`.
- Sin repetidos, en el orden de la página. La portada es el `og:image` si es válido; si no, la primera de la galería.
- Si la página tiene `<meta name="robots">` con `noimageindex` o `none`, no se guardan imágenes; los recorridos y videos sí.
- Una imagen cuyo robots.txt no permita a `SobreplanoBot` no se guarda. `PageFetcher` gana `allows(url) -> bool`, que reutiliza el robots en caché y nunca descarga la URL.

API (`src/sobreplano/interface/api/schemas.py`):

```python
class MediaOut(BaseModel):
    kind: MediaKind
    url: str

class ProjectOut(ProjectBase):        # :129
    cover_image_url: str | None       # null sin imágenes, si está retirado (SPEC 13) o con media_allowed = false

class ProjectDetailOut(ProjectBase):  # :142
    media: list[MediaOut]             # imágenes, luego recorridos, luego videos, cada uno por position
```

Sitio (`web/src/lib/media.ts`):

```ts
export type ProjectMediaView = { images: string[]; tours: string[]; videoIds: string[] };
export function safeMediaUrl(url: string, allowedHosts: ReadonlySet<string>): string | null; // https (o loopback en pruebas), host permitido
export function youtubeId(url: string): string | null;
export function mediaHostsFrom(projects: readonly { coverImageUrl: string | null; media?: ProjectMediaView }[]): string[];
```

- `ProjectView` (`web/src/lib/projects.ts:38-53`) gana `coverImageUrl: string | null`.
- La vista de la ficha gana `media: ProjectMediaView`.
- `SearchItem` (`web/src/lib/search.ts:23-36`) gana `coverImageUrl: string | null`. Es lo que usan el listado, el mapa, el asesor y el comparador.

## Plan de implementación

Un commit por paso, en inglés.

1. **Revisión de los dos sitios (sin código).**
   - Con el HTML crudo más reciente de S3 de cada constructora (sin visitar el sitio), fijar los selectores de imágenes, recorridos y videos. Escribirlos en `docs/scrapers/constructora-capital.md` y `docs/scrapers/londono-gomez.md`, en la tabla *Selectors*.
   - Verificar el hotlink a mano, una vez por constructora, con una imagen de una ficha: `curl -sI -A 'Mozilla/5.0' -H 'Referer: https://viviendasobreplano.com/proyectos/x/' <url>`. Anotar el código. Si es `403`, esa constructora sale de este spec y queda anotada.
   - Commit `docs:`.
2. **Constitución 1.2.0.** En `docs/constitution.md`, el principio 3 agrega: "Las imágenes de las constructoras nunca se descargan, guardan ni transforman: solo se guarda su URL y el navegador las pide a su origen." Verificación en el paso 4: el test de que el scraper nunca pide una URL de medios. Entrada en el changelog. Commit `docs:`.
3. **Dominio.**
   - `domain/media.py` con lo del modelo de datos.
   - `ParsedProjectPage.media` y `Developer.media_allowed`.
   - `PageFetcher.allows` en `domain/ports.py:63-66`.
   - Tests unitarios de todas las reglas de URL: `javascript:`, `http:`, host ajeno, puerto, credenciales, extensión, Matterport con id corto, los cuatro formatos de YouTube, repetidos, topes, portada sin `og:image`, `noimageindex`.
   - Commit `feat:`.
4. **Scraper.**
   - `infrastructure/scraping/media_links.py` (como `geo_links.py`): `media_candidates(soup, base_url, selectors)`. No modifica el árbol.
   - Cada sitio declara su `MediaPolicy` y sus selectores, y llena `media` en `parse_project` antes de `clean_text`. El texto limpio no cambia, así que el hash se mantiene y no hay extracciones nuevas.
   - `HttpFetcher.allows(url)` usa `_robots_for`, que solo pide el robots.txt de un origen que aún no tiene.
   - `ScrapeDeveloper._scrape_page` llama a `CatalogRepository.replace_project_media(project_id, media)`, que borra e inserta en la misma transacción. Si la ficha queda sin medios cuando antes tenía, se registra un warning. `ScrapeReport` gana `media_saved`.
   - Fixtures **escritos a mano** (nunca HTML raspado), uno por sitio, con galería, `og:image`, Matterport, 360 y YouTube.
   - Tests del sitio, del caso de uso y uno con un fetcher falso que falla si se le pide una URL de medios.
   - Commit `feat:`.
5. **Base de datos.**
   - Migración `0010` (revisada a mano, `alembic check` limpio).
   - `ProjectMediaRow` y `DeveloperRow.media_allowed` en `infrastructure/db/models.py:88-95`.
   - `SqlCatalogRepository.replace_project_media`.
   - `SqlProjectListingQuery`:
     - `cover_image_url` en `list_projects` (`project_listing_query.py:50`): imagen de `position = 0`;
     - `media` en `get_project` (`:102`);
     - en ambos, nada si `media_allowed` es falso o el proyecto está `not_published`.
   - Tests de integración, incluido `test_supabase_api_closed.py` con la tabla nueva.
   - Seed: `interface/cli/seed_schema.py` acepta `media` por proyecto (lista de `{kind, url}`). Para el catálogo ficticio permite `http://127.0.0.1:4410/…` y nada más fuera de `https`.
   - Migrar Supabase antes del merge, fuera de 5:45–6:45.
   - Commit `feat:`.
6. **API.**
   - `MediaOut`, `cover_image_url` y `media` en `schemas.py:116-145`.
   - `export_openapi`, `pnpm --dir web api:types` y la instantánea de OpenAPI.
   - Commit `feat:`.
7. **Sitio: componentes.**
   - `web/src/lib/media.ts` con tests de Vitest (hosts, loopback solo en pruebas, ids de YouTube).
   - `ProjectImage.tsx` gana `src?`, `alt` y `onError`. Sin `src`, o si falla, muestra el dibujo con `alt=""`. Nunca reintenta ni cambia de URL.
   - Las fotos llevan `referrerPolicy="strict-origin-when-cross-origin"`, `width`, `height`, `loading`, `decoding` y `object-cover` en las tarjetas.
   - `ProjectGallery.tsx`:
     - fila con scroll-snap y `object-contain`, hasta 8, sin descarga ni marca de agua;
     - `alt` "Imagen {n} de {proyecto}, publicada por {constructora}";
     - debajo, "Imágenes: {constructora} · Ver el proyecto en su sitio ↗" (enlace a `sourceUrl` con `utm_source=sobreplano&utm_medium=referral&utm_campaign={slug}`, `rel="noopener"`);
     - y la leyenda "Imágenes y renders de referencia publicados por la constructora. Pueden no corresponder al inmueble final; confírmalo con ella."
   - `TourLinks.astro`: botones "Recorrido virtual" (con "1 de N" si hay varios), `target="_blank" rel="noopener"`.
   - `YouTubeFacade.tsx`: un botón con el estilo del kit, ícono de reproducir y "Ver video de avance de obra". Sin miniatura de YouTube, para que nada vaya a Google antes del clic. Al hacer clic monta el iframe de `https://www.youtube-nocookie.com/embed/{id}?autoplay=1`, con `title` y `referrerPolicy="strict-origin-when-cross-origin"`.
   - Commit `feat:`.
8. **Sitio: páginas y CSP.**
   - Ficha (`[slug].astro:83-90`): la galería reemplaza la figura. Sin imágenes, queda el dibujo con el texto actual. Debajo, recorridos y videos. Inserta `img-src` con `mediaHostsFrom` y `frame-src https://www.youtube-nocookie.com`.
   - `ProjectCard.tsx:83`: la portada. Así se cubren el listado, el inicio (`mostRisen`), el popup del mapa (`ResultsMap.tsx:426`) y las tarjetas del asesor.
   - `ProjectPanel.tsx:76`: la portada del proyecto en contexto.
   - `Comparison.tsx`: miniatura de 16:9 en la cabecera de cada columna.
   - Inicio, `/proyectos/`, `/asesor/` y `/comparar/` insertan `img-src` con los hosts del catálogo. El dibujo grande del inicio (`index.astro:123`) se queda: no es de un proyecto.
   - Test e2e: ninguna página dispara `securitypolicyviolation`.
   - Commit `feat:`.
9. **Pruebas con medios propios.**
   - `web/tests/fixtures/media/`: tres imágenes **generadas por nosotros** (gradientes del kit hechos con un script en `web/scripts/`, nunca del kit ni fotos).
   - Se sirven con `python -m http.server 4410` en el `webServer` de `web/playwright.config.ts:23-29` y en `.github/workflows/web.yml` antes de Playwright y de Lighthouse (`:125-132`).
   - `web/tests/fixtures/catalog.json`: medios en varios proyectos, uno con una URL que responde 404 (prueba el dibujo de respaldo) y uno con un video.
   - Playwright:
     - galería, crédito y leyenda visibles;
     - el respaldo cuando la imagen falla;
     - YouTube sin ninguna petición a `youtube*` antes del clic;
     - recorridos con `target="_blank"`.
   - Las capturas que cambien se revisan una por una.
   - Commit `test:`.
10. **Para las constructoras.**
    - `web/src/pages/constructoras.astro`:
      - qué hace Sobreplano (lee una vez al día, cita y enlaza);
      - que las imágenes se cargan desde su sitio y nunca se copian;
      - cómo pedir el retiro (`contacto@viviendasobreplano.com`, 48 horas);
      - que pronto habrá una forma de mostrarlas mejor con su autorización.
    - Enlace "Para constructoras" en `SiteFooter.astro:18-22`.
    - Cláusula 10, "Imágenes de los proyectos", en `docs/terms-of-use.md` y en `/terminos/` (español e inglés).
    - Cloudflare Email Routing para `contacto@` hacia el correo de Andrés: pasos a mano en `docs/deploy.md`, costo 0.
    - Commit `feat:`.
11. **Documentación.**
    - `docs/schema.md`: `project_media`, `media_allowed` y por qué no es append-only.
    - `docs/security.md`, filas nuevas:
      - URL de medios maliciosa (validación en el dominio, hosts por sitio, CSP);
      - iframe de YouTube (solo tras el clic, `frame-src` acotado).
    - `docs/frontend.md`: medios, CSP, servidor de pruebas.
    - `docs/deploy.md`: cómo retirar los medios de una constructora (`UPDATE developers SET media_allowed = false WHERE slug = …`, luego `deploy-web.yml` a mano) y Email Routing.
    - `web/DESIGN.md:111-112`: la imagen del proyecto es la de la constructora, cargada desde su origen; el dibujo queda de respaldo; nunca se guardan fotos en el repo ni en el build.
    - `docs/backlog.md:10-22`: la lectura de plantas no guarda imágenes en S3.
    - `CLAUDE.md`: estado.
    - Commit `docs:`.

## Criterios de aceptación

Cada criterio se verifica pegando el comando y su salida en el PR (constitución, principio 6).

- [ ] `uv run pytest -m "not integration"`, `uv run pytest -m integration`, `ruff check`, `ruff format --check`, `pyright` y `lint-imports` pasan, incluidos los tests de los pasos 3 a 5.
- [ ] `uv run --env-file .env alembic upgrade head && uv run --env-file .env alembic check` sin diferencias; `test_supabase_api_closed.py` incluye `project_media`.
- [ ] `export_openapi --check` sin diferencias; `pnpm --dir web test`, `check`, `rules` y `tokens` pasan; Playwright y Lighthouse CI en verde con el catálogo ficticio.
- [ ] `grep -rn "astro:assets\|getImage\|<Image" web/src` no encuentra usos con URLs remotas, y ninguna ruta del scraper escribe imágenes (test del paso 4).
- [ ] La primera corrida programada después del despliegue termina `succeeded` en las dos constructoras con `extractions_new` igual a lo que habría sido sin este spec (el texto limpio no cambió), y `media_saved > 0`.
- [ ] En producción, `GET /api/projects?limit=50` trae `cover_image_url` no nulo en al menos el 80 % de los proyectos vigentes de cada constructora con hotlink permitido (paso 1); todas empiezan por `https://` y su host es el de la constructora.
- [ ] En el sitio publicado, en una ficha de cada constructora: la galería carga desde el dominio de la constructora (pestaña Red: `Referer` de `viviendasobreplano.com`), se ven el crédito y la leyenda, el enlace lleva el UTM y la consola no muestra violaciones de CSP.
- [ ] En una ficha con video, ninguna petición va a `youtube.com`, `youtube-nocookie.com` ni `ytimg.com` antes del clic; después del clic el video reproduce.
- [ ] Con `UPDATE developers SET media_allowed = false` en la base local, el detalle de sus proyectos trae `media: []` y `cover_image_url: null`, y el build muestra el dibujo.
- [ ] Un correo de prueba a `contacto@viviendasobreplano.com` llega al buzón de Andrés.
- [ ] `/constructoras/` responde `200` y está enlazada desde el pie; `/terminos/` tiene la cláusula 10.
- [ ] `ci.yml`, `web.yml`, `deploy-api.yml` y `deploy-web.yml` en verde.

## Decisiones tomadas y descartadas

- **Sí:** guardar solo URLs y que el navegador pida la imagen a su origen. **No:** copiar, cachear u optimizar (S3, Cloudflare Images, `astro:assets`, satori). Es reproducción sin autorización, con indemnización preestablecida por obra.
- **Sí:** respaldo silencioso con nuestro dibujo cuando una imagen falla. **No:** proxy ni `Referer` falsificado ante un `403`. Eludir una medida técnica es justo lo que convierte el enlace en infracción en la jurisprudencia europea, y en Colombia podría tratarse como elusión de una medida tecnológica.
- **Sí:** leer los medios del HTML que ya se descarga, sin pedidos nuevos. **No:** visitar las imágenes ni hacer un chequeo diario automático (regla de una visita por sitio al día).
- **Sí:** recorridos de Matterport y 360 como enlaces. **No:** iframe: los términos de Matterport (ago. 2026) no autorizan expresamente a terceros y prohíben "deep link". Queda para la licencia.
- **Sí:** YouTube embebido detrás de un botón propio, sin miniatura. **No:** el iframe al cargar la página (cookies y peticiones a Google sin clic); **no:** la miniatura de `ytimg.com` (también llama a Google antes del clic).
- **Sí:** `media_allowed` en la API, un solo lugar, efectivo con un `UPDATE` y un build. **No:** borrar en el scraper (un error de configuración borraría datos que mañana se querrían).
- **Sí:** reemplazar los medios del proyecto en cada lectura. **No:** append-only con `first_seen` y `last_seen`: no hay histórico que proteger y lo que la constructora quitó no debe seguir visible.
- **Sí:** sin medios para proyectos `not_published` (SPEC 13). **No:** mostrarlos: la constructora ya no los publica y sus URLs suelen romperse.
- **Sí:** las tools del asesor sin URLs de medios. **No:** dárselas al modelo: no las necesita para responder y son texto no confiable.
- **Sí:** correo con Cloudflare Email Routing. **No:** el correo personal publicado, ni un formulario (endpoint nuevo, Turnstile y almacenamiento de datos personales).
- **Sí:** imágenes de prueba generadas por nosotros y servidas en local. **No:** fotos reales o del kit en el repo (licencia UI8, `DESIGN.md:111`).

## Riesgos identificados

| Riesgo | Mitigación |
| --- | --- |
| Una constructora activa protección anti-hotlink | Respaldo con el dibujo; el paso 1 lo detecta al inicio; se habla con ella (licencia) |
| Una constructora pide retirar sus imágenes | `media_allowed = false` y `deploy-web.yml` a mano: menos de 48 horas |
| Rediseño del sitio: los selectores dejan de encontrar medios | Warning cuando una ficha que tenía medios queda sin ellos; el criterio de 80 % en el PR; se revisa con el scraper |
| Imágenes pesadas del origen bajan el LCP | `loading="lazy"` salvo la primera, medidas fijas, Lighthouse CI; si empeora, la licencia permite optimizar |
| Una URL de medios maliciosa (otro host, `javascript:`, rastreo) | Validación en el dominio, hosts por sitio, CSP `img-src` solo con los hosts del catálogo |
| La CSP bloquea imágenes de un host nuevo (CDN) | `mediaHostsFrom` sale del mismo catálogo del build; test e2e sin violaciones |
| Zona gris legal sin jurisprudencia colombiana | Crédito, enlace, leyenda, sin copias, retiro rápido; concepto de la DNDA o abogado antes de monetizar (doc de estrategia) |

## Fuentes

- Doc del proyecto *Estrategia de imágenes de las constructoras* (6 dic. 2026), con el marco legal y sus fuentes: Ley 1915 de 2018, Decreto 370 de 2026, Circular 004 de 2024 de la SIC, términos de Matterport y de YouTube, TJUE VG Bild-Kunst.
- HTML crudo de Constructora Capital del 4 nov. (`data/raw/`, no versionado) y la ficha de Parc Avignon de Londoño Gómez, revisada en vivo el 6 dic.
- `node_modules/astro/dist/core/csp/runtime.js:9-17` (Astro 7.4.13): cómo se fusionan las directivas insertadas.
