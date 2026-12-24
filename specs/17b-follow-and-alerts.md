# SPEC 17b — Seguir, avisar y guardar

> **Estado:** aprobado
> **Depende de:** SPEC 17a en producción, SES fuera del sandbox (las dos cosas, desde el 23 de diciembre)
> **Fecha:** 2026-12-22
> **Objetivo:** Que una persona siga proyectos y búsquedas y reciba un correo **solo cuando algo cambia**: un precio, una tipología vendida, un lanzamiento, una norma. Y que lo que guarda (perfil, simulación, respuestas del asesor) la acompañe en todos sus dispositivos.

Se implementa en dos partes, en este orden. **La parte A se publica sola**; la B puede esperar.

- **Parte A, seguir y avisar:** corazón, búsquedas guardadas, detector de cambios, correo semanal o diario, y noticias.
- **Parte B, guardar:** perfil de subsidio, simulación y respuestas del asesor en la cuenta, reunidos en la pestaña "Guardado".

## Por qué existe este spec

La persona no se registra por tener una cuenta, sino por lo que no consigue en otro lado. Finca Raíz, Ciencuadras, Zillow y Redfin ya ofrecen favoritos y alertas. Lo que Sobreplano tiene y ellos no, para vivienda nueva, es **el histórico diario de precios, el estado de venta de cada proyecto (SPEC 16) y la vigilancia de normas (SPEC 15c)**. Todo eso vale porque cambia, y hoy nadie se entera si no vuelve a entrar.

**Un aviso falso cuesta más que uno perdido.** El 18 de diciembre Constructora Capital cambió el formato de una página, y el 21 Velvet salió del catálogo sin estar vendido. Con alertas, ese error habría llegado al correo de quienes lo siguen. Por eso el detector retiene lo que parece un fallo del scraper y ninguna noticia sale sin que Andrés la apruebe.

## Alcance

**Entra:** lo de las dos partes de arriba, los avisos `alerts` y `account_sync`, la v2 de `advisor_profile`, las políticas v4 (parte A) y v5 (parte B), y dos filtros nuevos en el buscador ("Solo lanzamientos" y "Solo VIS"), porque sin ellos una búsqueda guardada no puede pedir lo que más interesa.

**Fuera:**

- **"Quedan pocas unidades":** ninguna de las dos constructoras publica cuántas unidades quedan. Decirlo sería inventar urgencia.
- Listas compartidas con la pareja y notas propias por proyecto: van después, con su spec.
- Avisos por WhatsApp, SMS o notificaciones del navegador.
- Publicidad, contenido pagado o proyectos recomendados dentro de los correos.
- Decirle a una constructora cuántas personas siguen su proyecto: sería un uso nuevo; va al abogado.
- Guardar la conversación completa del asesor.

## Contexto del código

- `src/sobreplano/domain/listings.py`: `ProjectStatus`, `PublicationStatus` y el corte de 3 días. El detector compara estos estados, no crea otros.
- `src/sobreplano/domain/catalog.py:53`: `exceeds_vis_cap`, para el correo de enero.
- `src/sobreplano/application/catalog_health.py`: patrón de "comparar contra la foto anterior y enviar por correo", con la foto guardada después del envío.
- `src/sobreplano/infrastructure/mail/ses_mailer.py`: un solo destinatario fijo y sin cabeceras propias; hay que ampliarlo.
- `src/sobreplano/interface/maintenance_handler.py`: tareas por evento, concurrencia 1 y 300 s.
- `infra/variables.tf:25` y `:26`: el scraper corre a las 6:00 y 6:15; `deploy-web.yml:19`: el sitio se reconstruye a las 7:37.
- `web/src/lib/search.ts`: `SearchState`, `parseSearch` y `matchProject`; la búsqueda corre **en el navegador**. Las reglas para comparar se repiten en Python con vectores compartidos, como `finance_vectors`.
- `web/src/lib/legal.ts`: `parseNotice` exige exactamente dos casillas.
- `web/src/lib/finances-store.ts` y `profile-store.ts`: lo que hoy vive solo en el navegador.

## Parte A — Seguir y avisar

### Seguir un proyecto

- Un corazón en las tarjetas, la ficha y el panel del asesor. Sin sesión abre la ventana del 17a con "Guarda {proyecto} y te avisamos si cambia su precio."; al terminar, el proyecto **queda seguido sin repetir el clic**.
- La primera vez, después de seguir:

> **¿Te avisamos por correo si {proyecto} cambia de precio o se vende?**
> *(aviso `alerts` v1, con una casilla sin marcar)*
> [ Sí, avísame ]  [ Solo guardarlo ]

- "Solo guardarlo" es una respuesta completa: no se vuelve a preguntar en cada corazón. Se cambia en `/cuenta/`.
- Bajo una respuesta del asesor que nombra proyectos: "Seguir estos 3 proyectos". Máximo 50 por cuenta.
- Se puede seguir también un proyecto vendido o retirado, por si vuelve.

### Búsquedas guardadas

- "Guardar esta búsqueda" junto a los filtros, con un nombre propuesto: "VIS en Bello, hasta $ 250 M". Máximo 10.
- Se guarda el estado normalizado (`SearchState`), **sin el orden ni la zona visible del mapa**, y la ventana lo dice.
- Al crearla se anotan los proyectos que ya cumplen: **solo se avisa de los que empiecen a cumplir después**, porque son nuevos, volvieron al catálogo o su precio entró en el rango. Uno que ya cumplía, deja de cumplir y vuelve también avisa: puede ser la bajada de precio que la persona espera. Cada proyecto avisa una vez por búsqueda.
- **Filtros nuevos:** `lanzamiento=1` (`sale_status = launch`) y `vis=1` (`housing_class` en `vis`, `vip` o `vis_vip`). El de VIS aclara: "Solo los que la constructora anuncia como VIS". Hoy son 11 de 54; el resto está sin clasificar, no descartado.
- **Lanzamientos sin precio vigente:** un proyecto `launch` en `no_price` o `not_published` entra al listado como **"Lanzamiento · sin precio publicado"**, al final del orden por precio y fuera de cualquier filtro de precio. Si alguna vez tuvo precio, la tarjeta lo dice con su fecha: "Último precio: $ 2.905.200.000, el 3 dic 2026". No dice "por publicar", porque Reserva de los Bosques, el único caso de hoy, sí publicó entre el 30 de octubre y el 3 de diciembre. Seguirlo sirve para saber cuándo vuelve a tener precio. El informe de salud lo reporta hasta que cumple 14 corridas sin precio y después calla.

### Detector de cambios

Después de las corridas, la tarea `detect_changes` compara el catálogo con la foto del día anterior (`project_states`) y escribe `project_changes`, de solo inserción.

| Cambio | Cuándo | En el correo |
| --- | --- | --- |
| `price_down`, `price_up` | El precio de **una misma tipología**, o el "desde" propio del proyecto | "Apartamento 62 m²: bajó de $ 310.000.000 a $ 298.000.000 (−3,9 %)" |
| `first_price` | Un proyecto que nunca tuvo precio publica el primero, o un lanzamiento sin precio vigente vuelve a publicarlo, aunque sea el mismo de antes | "Ya tiene precio: desde $ 280.000.000" |
| `new_unit` | Una tipología nueva | "Nueva tipología: 71 m², $ 345.000.000" |
| `unit_sold` | Una tipología pasa a `sold` | "Se vendió la tipología de 62 m²" |
| `on_sale` | `launch` pasa a `selling` | "Pasó de lanzamiento a venta" |
| `sold_out`, `withdrawn` | El estado del proyecto | "La constructora lo da por vendido" / "Ya no aparece en el sitio de la constructora" |
| `back` | De `sold_out` o `withdrawn` vuelve a `current`. Si su salida sigue retenida, se descartan las dos | "Volvió al catálogo" |

- **Nunca se anuncia una subida del "desde" del proyecto como subida de precio** si lo que pasó es que se vendió la tipología más barata: se comparan tipologías consigo mismas.
- `not_published` no avisa, ni al irse ni al volver: es ambiguo (un renombre lo produce, como en Verdeventura). La única excepción es la vuelta de un lanzamiento (`first_price`).
- **Un precio se avisa cuando se ve dos corridas buenas seguidas**, y se compara con **el último precio avisado**, no con el de ayer. San Agustín bajó de $ 244,3 M a $ 208,8 M solo el 14 de diciembre: sin esta regla salían dos avisos seguidos, "bajó 14,5 %" y "subió 17 %". El costo es un día de demora.
- **"Vendido" (proyecto o tipología) y "volvió al catálogo" también necesitan dos corridas:** una página mal leída un día no dice nada. `withdrawn` ya espera tres.
- **Un movimiento de menos de 0,5 % no se avisa.** Como se compara con el último avisado, varias subidas pequeñas sí se suman y avisan al pasar de 0,5 %.
- **Si el precio vuelve a uno ya visto, el correo lo dice:** "Volvió a $ 435.700.000, el precio que tenía el 10 dic". Constructora Capital sube y baja entre los mismos precios, y es lo que publica, no un error: son 13 de los 46 cambios de precio de la historia. La fecha es la del último día en que se observó ese precio y sale de `price_observations` (o `project_price_observations`), no de los avisos.
- Si la corrida de una constructora falló, ese día no se detecta nada de ella.
- **Retención automática.** Un cambio queda `held` y no se envía si:
  - un precio se movió más de 25 % en un día;
  - más de 30 % de los proyectos vigentes de una constructora cambiaron de precio el mismo día (con un mínimo de 5);
  - 3 o más proyectos de una constructora pasaron a `sold_out` o `withdrawn` el mismo día.
- Los dos últimos casos retienen **todo** lo de esa constructora ese día, y una tipología vendida cuenta para el límite de 3 proyectos.
- Lo retenido llega a Andrés en un correo ese mismo día. `release_changes --developer … --day …` lo libera o lo descarta. **Una subida general de una constructora es real y pasará**: por eso se retiene y no se borra. Al descartar un precio se recuerda, para que no se vuelva a encontrar cada día ni se avise cuando termine.
- **Las búsquedas guardadas comparan con los precios ya avisados**, no con los de hoy: un precio de un día no mete a nadie en un rango.

### El correo

- **Uno al día como máximo, y solo si hay algo.** **Semanal (por defecto), los lunes, o diario.** Si el lunes es festivo, el resumen llega el siguiente día hábil.
- **El semanal cuenta el cambio neto:** compara el precio del envío anterior con el de hoy. Uno que subió y volvió a su valor en la semana no aparece.
- Sale a las 9:23, de lunes a sábado y nunca en festivo; lo del domingo o festivo llega el siguiente día hábil. Es el horario de la Ley 2300 de 2023, aunque un aviso que la persona pidió quizá no lo exija.
- Desde `alertas@viviendasobreplano.com`. Asunto con el dato, no con un gancho: "Velvet bajó a $ 605.000.000" o "3 cambios en tus proyectos".
- Cuerpo: cada proyecto con su cambio, precio anterior y nuevo, fecha y enlace a la ficha; después, los que empezaron a cumplir cada búsqueda. **Una línea fija:** "Precios que publica la constructora. Confírmalos con su sala de ventas."
- Texto plano y HTML sin imágenes ni píxel de apertura. Los enlaces no llevan nada que identifique a la persona.
- Los nombres vienen de páginas ajenas: se escapan, como en el informe de salud.

### Noticias

Dos temas que se activan aparte en `/cuenta/` y en un botón "Avísame" donde vienen al caso:

| Tema | Botón "Avísame" | Qué llega |
| --- | --- | --- |
| `subsidy` | `/normas/` y respuestas del asesor sobre subsidios | Que abrió o cambió un programa, como Mi Casa Milagro |
| `wage` | Calculadora y `/normas/`, en diciembre y enero | Qué cambió con el salario mínimo del año: tope VIS y subsidio de caja en pesos. **Más un bloque propio:** cuáles de los proyectos que sigue quedan bajo el tope nuevo y cuáles no (`exceeds_vis_cap`) |

- El texto es un archivo revisado, `news/{fecha}-{tema}.es.md`, con su fuente oficial. **La vigilancia del 15c detecta; Andrés redacta o aprueba; nada sale solo.** El clasificador ya tuvo dos falsos positivos (#73 y #74).
- `send-news.yml` corre primero en seco (cuántos lo recibirían y una muestra a Andrés) y envía con la aprobación del environment `alerts`.
- El correo no menciona el ingreso ni la caja de la persona.
- **Sale en día hábil de 10:00 a 19:00, y el sábado hasta las 15:00:** después de los avisos de las 9:23. El aviso promete máximo un correo al día, así que a quien ya recibió uno le llega otro día, al volver a correr `send-news.yml`. _(24 dic.)_

### Darse de baja

- Cada correo lleva `List-Unsubscribe` y `List-Unsubscribe-Post: List-Unsubscribe=One-Click` (RFC 8058), y al pie "No quiero más avisos" y "Elegir qué me llega".
- El enlace lleva un token firmado (HMAC del id y el alcance, con `ALERT_LINK_KEY`), sin correo y sin vencimiento. **Funciona sin iniciar sesión.**
- `POST /api/alerts/unsubscribe` da de baja en el acto. Abrir el enlace (`/alertas/baja/`) solo muestra un botón: los filtros de correo abren los enlaces solos y no deben dar de baja a nadie.
- La baja registra `alerts` con `granted=false`. Lo seguido se conserva; solo se callan los correos.
- **Rebotes y quejas:** un configuration set de SES los publica en SNS, y la Lambda de mantenimiento apaga los avisos de esa cuenta (`paused_reason`). `/cuenta/` lo explica y deja reactivarlos.

## Parte B — Guardar en la cuenta

| Qué | Cómo | Límite |
| --- | --- | --- |
| Perfil de subsidio | Rango de ingresos y caja, en `account_profiles` | 1 |
| Simulación | Ingreso, ahorro y crédito de la calculadora, en `account_finances` | 1 |
| Respuestas del asesor | Botón "Guardar esta respuesta": solo la respuesta, con su fecha y sus proyectos, en `advisor_notes` | 50 |

- **Es un permiso nuevo.** La política dice que el ingreso y el ahorro "nunca salen de tu navegador". Guardarlos exige el aviso `account_sync` v1, que se pide solo cuando la persona toca "Guardar en mi cuenta" y todavía no lo ha dado. "Ahora no" no guarda nada.
- **Nada se sincroniza solo**, ni al registrarse ni después de dar el permiso: cada cambio sube con un toque. La línea de guardado de la calculadora y la de "Mi perfil", en el asesor, tienen los mismos tres estados: _(maqueta, 24 dic)_

| Estado | Qué dice | Qué ofrece |
| --- | --- | --- |
| Sin guardar | "Tu simulación está solo en este navegador. Si la guardas en tu cuenta, la tienes en todos tus dispositivos." | "Guardar en mi cuenta" y "Olvidar mis datos" |
| Guardada | "Guardada en tu cuenta el 24 dic 2026" | "Olvidar mis datos" |
| Cambió después de guardarla | "Cambiaste tu simulación después de guardarla. Tu cuenta todavía tiene la del 24 dic 2026." | "Actualizar en mi cuenta" y "Olvidar mis datos" |

- **"Olvidar mis datos" borra solo la copia del navegador**, y lo dice cuando hay una guardada: "La de tu cuenta se borra en Guardado". _(Maqueta, 24 dic.)_
- **Sin sesión,** "Guardar en mi cuenta" abre el ingreso con el motivo `sync`, y "Guardar esta respuesta", con `save_note`.
- Si la cuenta y el navegador tienen datos distintos, se muestran los dos con su fecha, ninguno viene marcado, y la persona elige. "Decidir después" no cambia ninguno. Ninguno pisa al otro solo. El perfil usa la misma ventana.
- **Pestaña "Guardado"** en `/cuenta/`, entre Avisos y Permisos y datos: la simulación, el perfil y las respuestas, cada uno con su fecha y su "Borrar". El aviso `account_sync` promete verlos y borrarlos en "Mi cuenta". Sin datos, cada bloque dice cómo guardarlos. _(Maqueta, 24 dic.)_
- **Un navegador sin datos** muestra los de la cuenta solo en memoria: en un computador compartido no queda nada al cerrar sesión. Se escriben en el navegador cuando la persona los cambia o los elige. _(24 dic.)_
- **La ventana de dos versiones** sale al abrir la calculadora y, para el perfil, al abrir "Mi perfil", nunca encima de la conversación. "Decidir después" la deja para la próxima visita. Un cambio sobre una versión que este navegador ya vio no es otra versión: es "Cambió después de guardarla". _(24 dic.)_
- "Puedes comprar hasta" se calcula en el navegador con la tasa del día; no se guarda.
- **Retirar `account_sync`** borra la simulación y el perfil del servidor en el acto, y deja lo del navegador y las respuestas guardadas.
- **El asesor:** guardar el perfil no autoriza a usarlo. Con sesión, `advisor_profile` se registra a nombre de la cuenta y vale en todos los dispositivos; si ya lo dio en este navegador, se le pide confirmarlo una vez. Con sesión manda la última respuesta de la cuenta; mientras no haya ninguna, sigue valiendo el permiso dado en ese navegador. El perfil sigue viajando por turno y nunca entra al hilo.
- **Las respuestas no piden otro permiso:** el aviso `account` v1 ya dice que la cuenta guarda "lo que tú decidas guardar". Se guarda la respuesta, nunca la pregunta. Una respuesta guardada dice "Respuesta del 22 dic 2026. Los precios pueden haber cambiado", con enlaces a las fichas o a la norma. No se actualiza ni se vuelve a mandar al modelo.
- **Permisos y datos** suma "Guardar tus datos en tu cuenta" y "Usar tu perfil con el asesor", cada uno con su fecha, la versión de su aviso y qué pasa al retirarlo.
- Ingreso y ahorro nunca van en logs, trazas, correos ni en el informe de los lunes.

## Diseño visual

Las mismas reglas del 17a: manda el kit Estatery, se cambia solo lo necesario, y cada parte empieza con una maqueta junto a la pantalla del kit que Andrés aprueba antes de programar. **La de la parte A está aprobada** _(Andrés, 24 dic)_: [Sobreplano: seguir y avisar](https://claude.ai/artifact/1TQDany542N1wx3mCtYzA7), con las cuatro pantallas y la pregunta de permiso, en computador y celular. **La de la parte B está aprobada** _(Andrés, 24 dic)_: 13 pantallas con su nota, fuera del repo porque es solo una referencia visual; se construye con los componentes y tokens del sitio. Donde una maqueta y este texto difieran, manda este texto; si la diferencia es nueva, se pregunta.

| Pieza | Pantalla del kit | Se toma | Se cambia y por qué |
| --- | --- | --- | --- |
| Corazón en la tarjeta | *Dashboard Renter - Favorited Properties*, *Login* (web) | Círculo blanco de 48 px con borde, **dentro de la tarjeta, a la derecha del precio**; contorno morado sin seguir, relleno rojo al seguir | "Desde" pasa encima del precio: con el corazón al lado, "$ 1.645,7 millones" no cabe en una línea. El corazón no compite con "Comparar", que ya ocupa la esquina de la foto. Lleva `aria-pressed` y un nombre ("Seguir Velvet"), para no depender del color |
| Corazón en la ficha | *View Property Details* | El corazón | El mismo círculo de las tarjetas, junto al precio, y no el botón "Favorite" de la cabecera: la misma acción se ve igual en todo el sitio, y la ficha no lleva los otros dos botones de esa fila |
| Siguiendo | *Favorited Properties v1* | Barra con filtro y orden sobre las tarjetas; una columna en el celular | Dos columnas y no tres: el menú de `/cuenta/` ocupa la izquierda. Cada tarjeta termina con su último cambio y su fecha, en lugar de la cinta de cambio. Sin "Remove all" ni cambio de vista: un borrado masivo no hace falta. Sin páginas: se ven todos. Lleva título y cuántos sigues, porque la cabecera no lo dice, y el fondo lavanda de `/cuenta/`. Bajo el precio van la tipología y su fecha, como en el buscador |
| "Guardar esta búsqueda" | — | Botón `outline` | A la derecha de los filtros activos; en el celular, debajo de ellos y a todo el ancho |
| Búsquedas guardadas | El kit no trae; ancla en la lista de *Dashboard Property Manager - Notification* | Fila con título, fecha y borde | El título es el nombre de la búsqueda; debajo, los filtros en los chips del buscador y cuántos proyectos cumplen hoy |
| Avisos | *Settings - Notifications* | Interruptor general, grupos con casillas y separadores, opciones de radio al final | Radio: "Semanal", primero y marcado, y "Diario". Es una pestaña de `/cuenta/`. Al encender, el aviso y su casilla se abren ahí mismo, y lo demás queda atenuado hasta autorizar. Cada opción lleva una línea que la explica, y bajo la frecuencia, cuándo llega. El título mide 18 px y no 20, como en las otras pestañas; las casillas sin marcar llevan borde morado, porque el lavanda del kit no llega a 3:1 (`web/DESIGN.md`) |
| Preguntas de permiso | La ventana del 17a | — | Dos botones: principal y `outline` |
| Línea de guardado (B) | — | El texto y los botones que ya están bajo la calculadora | "Guardar en mi cuenta" es `outline` y "Olvidar mis datos", de texto. Guardada, un ícono de verificación junto a la fecha. En "Mi perfil" es la misma pieza, y ahí "Olvidar mis datos" reemplaza a "Borrar perfil" |
| Dos versiones (B) | La ventana del 17a | Dos tarjetas de opción, lado a lado en computador y una sobre otra en el celular | Cada una con su fecha y sus cifras, y "Más reciente" en la que lo sea. Ninguna marcada, y "Usar esta simulación" apagado hasta elegir. Lo que es igual en las dos va en una línea debajo |
| "Guardar esta respuesta" (B) | — | Botón `outline` con un marcador | Junto a "Seguir estos proyectos". Al guardar, lo reemplaza "Respuesta guardada. Ver" con el marcador relleno. El marcador es dibujo propio: el kit no trae ninguno |
| Guardado (B) | Las tarjetas de `/cuenta/` | Simulación y perfil en dos columnas; las respuestas, debajo y a todo el ancho | En el celular, una columna. Cada respuesta empieza por su fecha; el título lleva la cuenta: "2 de 50". "Borrar" es de texto y en el color de borrar |
| Permisos y datos (B) | La lista del 17a | Una fila por permiso, con "Retirar" | Dos filas nuevas. "Retirar" sigue debajo del texto, como en las filas del 17a, y no a la derecha como en la maqueta |
| "Lanzamiento · sin precio publicado" | La etiqueta de venta que ya existe (SPEC 16) | — | El texto va donde iría el precio, en `text-secondary` |

- **Frente a la maqueta de la parte B**, los botones `outline` y de texto llevan el texto oscuro y no morado, y los títulos de las ventanas son los del 17a, más grandes: son los componentes del sitio. En "Guardado", las tablas de una respuesta se ven como en el asesor, con las cifras a la izquierda. _(24 dic.)_
- **El rojo del corazón es el del kit** y es el único uso nuevo de ese color fuera de borrar y de los errores. No contradice la regla 4 de `web/DESIGN.md`: el cambio de precio sigue en el morado del kit, nunca en verde ni rojo. Se agrega su par a `contrast-pairs.json` (3:1).
- **Navegación:** "Siguiendo", "Búsquedas" y, en la parte B, "Guardado" van en el menú del usuario y como pestañas de `/cuenta/`, no en la cabecera principal, que sigue igual para quien no tiene cuenta.
- **Los correos** usan los colores y radios del kit en HTML simple, con la letra del sistema: los clientes de correo no cargan Plus Jakarta Sans de forma fiable.

## Datos y rutas

Migraciones `0018_follow_and_alerts` (parte A) con `0019_alerts_notice_v1`, que siembra el aviso (parte A), y `0020_account_data` (parte B). Todas las tablas de la persona tienen FK a `accounts` con `ON DELETE CASCADE`; RLS sin políticas, como siempre.

- **A:** `followed_projects`, `saved_searches`, `saved_search_matches`, `alert_preferences`, `alert_sends` (única por cuenta, tipo y referencia), `project_states`, `project_changes` (única por proyecto, día, tipo y tipología).
- **B:** `account_profiles`, `account_finances`, `advisor_notes`.
- **Rutas:** `/me/follows/{slug}` (PUT, DELETE), `/me/searches` (GET, POST, DELETE), `/me/alerts` (GET, PUT), `/me/profile`, `/me/finances` (GET, PUT, DELETE), `/me/notes` (GET, POST, DELETE), `/me/permissions/{purpose}` (PUT da el permiso `account_sync` o `advisor_profile`; DELETE lo retira) y `/alerts/unsubscribe` (POST, sin sesión ni Turnstile, con el grupo `consent`).
- `GET /me/export` y `DELETE /me` del 17a cubren todo lo nuevo, y un test falla si una tabla con FK a `accounts` no está en el export.
- **Envío sin duplicados:** la fila de `alert_sends` se confirma **antes** de llamar a SES. Si el proceso muere en medio, ese correo se pierde y no se repite; el cambio sigue visible en `/cuenta/`.

`/cuenta/` suma: Siguiendo (con el último cambio de cada proyecto), Búsquedas, Avisos y, en la parte B, Guardado.

## Textos legales

`parseNotice` pasa a aceptar una casilla o dos: la mayoría de edad ya quedó confirmada en la cuenta, y el evento la copia. Los textos en español; el paso legal escribe su versión en inglés.

**`legal/notices/alerts/v1.es.md`**, publicada, sin que nadie la aceptara. La v2 _(24 dic)_ dice lo mismo con la línea del Responsable al final, justo antes de la casilla, y es la que se muestra al encender los avisos.

> **Avisos por correo (opcional)**
>
> Responsable: Andrés Felipe Jaramillo Rueda · datos@viviendasobreplano.com
>
> Usaremos tu correo y lo que sigues en tu cuenta **solo para avisarte de lo que elijas**: cambios en los proyectos y búsquedas que guardes, y noticias sobre subsidios o el salario mínimo si las activas. Recibirás un resumen semanal de tus cambios o, si lo eliges, máximo un correo al día, de lunes a sábado. No incluyen publicidad, y las constructoras no saben que sigues sus proyectos.
>
> Es voluntario: tu cuenta funciona igual sin avisos. Puedes cambiarlos en "Mi cuenta" o darte de baja con un clic en cada correo. Más en la [Política de tratamiento de datos](/privacidad/).
>
> - [ ] Autorizo que Sobreplano me envíe por correo los avisos que elija, en los términos anteriores.

**`legal/notices/account_sync/v1.es.md`**

> **Guardar tus datos en tu cuenta (opcional)**
>
> Hoy tu perfil de subsidio (rango de ingresos y caja de compensación) y tu simulación (ingreso, ahorro y datos del crédito) viven solo en este navegador. Si lo autorizas, guardaremos en tu cuenta los que elijas, en servidores en Estados Unidos, **solo para que los tengas en todos tus dispositivos**. No los usamos para nada más ni los compartimos con constructoras, bancos ni otras empresas.
>
> Es voluntario y todo funciona sin guardarlos. Puedes verlos, cambiarlos, descargarlos o borrarlos en "Mi cuenta"; si retiras este permiso, los borramos de inmediato. Más en la [Política de tratamiento de datos](/privacidad/).
>
> Responsable de tus datos: Andrés Felipe Jaramillo Rueda · datos@viviendasobreplano.com
>
> - [ ] Autorizo que Sobreplano guarde en mi cuenta los datos que elija de mi perfil de subsidio y mi simulación, en los términos anteriores.

**`legal/notices/advisor_profile/v2.{es,en}.md`** _(24 dic)_

La v1 publicada dice que los datos "se quedan en tu navegador" y que "Sobreplano no los guarda en sus servidores". Deja de ser cierto para quien guarda su perfil en la cuenta, así que la v1 no se toca y sale una v2:

- Los datos se quedan en el navegador **y, si se autorizó aparte, en la cuenta**. Este permiso no autoriza a guardarlos.
- Dado con una cuenta, vale en todos los dispositivos donde la persona ingrese.
- Se retira en "Mi perfil" o en "Mi cuenta".
- Empieza por qué datos usamos y para qué. El Responsable, con su nombre y su correo, va al final, justo antes de las casillas, como en `account_sync` v1.
- La finalidad, el proveedor de inteligencia artificial en Estados Unidos y los 30 días quedan iguales.

Una versión nueva vuelve a pedir el permiso a todos (`legal/README.md`, regla 2): quien dio la v1 la confirma una vez y, mientras tanto, el asesor responde sin su perfil. Muestra siempre sus dos casillas, también al confirmarla con una cuenta: la constancia guarda la huella del texto completo. _(Texto aprobado por Andrés, 24 dic.)_

**Política v5** _(24 dic)_: la v4 con lo de la parte B.

- Sección 2: la simulación y las respuestas guardadas; el perfil, en el navegador y, si se autoriza, en la cuenta; y "Datos que nunca salen de tu navegador" pasa a "Datos que se quedan en tu navegador, salvo que los guardes en tu cuenta". La comparación y la lista de conversaciones nunca se envían.
- Secciones 4, 6, 7 y 8: qué guarda la base de datos, cómo se ven y se borran en "Guardado", el cuarto permiso y los plazos.
- Rige desde el 22 de enero de 2027, dos semanas después de la v4; se anuncia 3 días antes en el pie, y nada de la parte B se enciende antes de que rija.

**Política v4:** la v3 con lo seguido, los avisos y los datos sincronizados en las secciones 2, 6 y 8; "Datos que nunca salen de tu navegador" pasa a "salvo que los guardes en tu cuenta"; y la sección 10 distingue los avisos que la persona pide de la publicidad, que sigue sin existir. **Se anuncia 3 días antes en el pie:** la v3 pudo regir el mismo día porque no existía ninguna cuenta; ahora ya las hay. Si la parte B sale después, sus párrafos van en una v5. _(24 dic: la v4 cubre solo la parte A, porque la B no existe todavía; lo sincronizado y el cambio de "Datos que nunca salen de tu navegador" van en la v5. Rige desde el 8 de enero de 2027, cuando la sombra ya puede haber terminado. Mientras no se fusione, la fecha se puede mover.)_

## Plan de implementación

Un commit por paso, en inglés.

**Parte A**

1. **Detector contra la historia, antes de enviar nada.** `domain/changes.py` y un CLI de solo lectura que lo corre sobre todas las observaciones guardadas desde la primera. En `docs/alerts.md`: cuántos cambios de cada tipo por semana, cuáles se habrían retenido, y si Velvet y Puerto Vallarta (18 dic) y los renombres de Verdeventura (2 dic) habrían generado un aviso falso. **Los umbrales de retención se ajustan con esos datos.** Commit `feat:`. _(Hecho el 24 dic, con las reglas de las dos corridas, el 0,5 % y la vuelta de un lanzamiento: 55 cambios enviados y 44 retenidos en ocho semanas, sin avisos falsos en los tres casos ni en San Agustín. Antes de esas reglas eran 85 y 51.)_ `project_states` guarda lo ya avisado de cada proyecto y tipología.
2. **Reglas de búsqueda en Python**, con vectores compartidos con `search.ts`; filtros `lanzamiento` y `vis`; lanzamientos sin precio en el listado. Commit `feat:`.
3. **Esquema `0018`** y repositorios. Commit `feat:`.
4. **API** de seguir, búsquedas y avisos; contrato exportado. Los motivos nuevos (`follow`, `saved_search`, `topic`, y en la parte B `save_note` y `sync`) van en tres sitios a la vez: `PromptReason`, la restricción de `site_events_daily` y `PROMPT_REASONS` del Worker. De paso, `SupabaseTokenVerifier` sigue usando, hasta 24 horas, las claves que ya tiene si el JWKS no responde al refrescarlas: hoy una caída corta de Supabase da 503 a quien tiene un token válido. Commit `feat:`.
5. **Tareas** `detect_changes` y `send_alerts`, festivos de Colombia (dependencia `holidays`, solo en la imagen de mantenimiento) y `release_changes`. **Dos semanas en sombra:** detecta y le manda a Andrés el correo que habría salido, sin enviar a nadie más. **Van las dos copias:** la diaria y, el primer día hábil de la semana, también la semanal, que es la que recibirá casi todo el mundo. Commit `feat:`.
6. **Correo:** `SesMailer` con destinatario y cabeceras por mensaje, plantillas, baja y rebotes. Commit `feat:`.
7. **Sitio:** corazón, búsquedas, avisos en `/cuenta/`, `/alertas/baja/`, y los motivos `follow`, `saved_search` y `topic` en `auth_prompt`. Maqueta aprobada antes de programar, y capturas junto al kit en el PR. Commit `feat:`.
8. **Legal:** aviso `alerts` v1 en dos idiomas y política v4. Commit `feat:`.
9. **Noticias:** `news/`, `send-news.yml` y la tarea `send_news`. Commit `feat:`.
10. **Infraestructura:** programación, remitente, configuration set, SNS, `ALERT_LINK_KEY` y alarma de quejas. `terraform apply` con el OK de Andrés. Commit `feat:`. Dos ajustes por lo visto en el 17a:
    - `sobreplano-ses-sends` avisa con 100 correos por hora **de toda la cuenta**: con 100 personas recibiendo avisos a las 9:23 sonaría cada mañana. Los avisos llevan su configuration set y la alarma de los códigos deja de contarlos.
    - **Outlook dejó el código en no deseado** (`docs/backlog.md`). Antes de encender los avisos se agrega el MAIL FROM propio, que ayuda pero no garantiza nada con Outlook, y se repite la prueba en Gmail y Outlook. Si los avisos caen ahí, no se encienden: su reputación es la del mismo dominio que los códigos.
    - **La lista de supresión de SES queda apagada para los avisos.** Viene activa en la cuenta: una queja por un aviso dejaría a esa persona también sin códigos de ingreso, y reactivar los avisos en `/cuenta/` no serviría. La pausa la lleva nuestra base. _(24 dic.)_
    - **La Lambda de mantenimiento pasa de 1 a 2 ejecuciones a la vez**, para que un rebote que llega durante el envío no choque con él. _(24 dic.)_

**Parte B**

11. **Esquema `0020`, API** y `advisor_profile` a nombre de la cuenta. Siembra los avisos `account_sync` v1, `advisor_profile` v2 y `alerts` v2, con sus textos ya aprobados, y retira las versiones anteriores. Commit `feat:`. Andrés lo revisa antes del paso 12. **La `0020` se aplica en la nube junto con la fusión, no antes:** desde ese momento el permiso `advisor_profile` v1 deja de valer y el sitio tiene que mostrar la v2.
12. **Sitio** (maqueta aprobada)**:** guardar perfil, simulación y respuestas, con los tres estados; elegir entre dos versiones; la pestaña Guardado; los dos permisos nuevos; motivos `save_note` y `sync`. Capturas junto a la maqueta en el PR. Commit `feat:`.

**Al cerrar cada parte:** `docs/alerts.md`, `security.md`, `data-protection.md`, `deploy.md`, `schema.md`, `backlog.md` y `CLAUDE.md`. Commit `docs:`.

### El salario de enero

El salario de 2027 se acordó el 15 de diciembre: **$ 1.927.746** (+10,1 %), desde el 1 de enero. Al 23 de diciembre falta el decreto. Con esa cifra, el tope VIS de 150 SMMLV pasa de $ 262.635.750 a **$ 289.161.900** y el VIP de 90 SMMLV, de $ 157.581.450 a **$ 173.497.140**. Estas cifras no se publican ni se cargan en `minimum_wages` hasta que salga el decreto y se fusione el PR de la vigilancia.

El correo de `wage` se envía cuando el tema exista, durante enero, y no necesita las dos semanas de sombra: es un texto revisado, no el detector. **No se adelanta ningún paso por él:** el sitio aún no se ha divulgado y las cuentas que constan son las de prueba. Si para el 31 de enero no está, se deja para 2028.

## Costo

- **SES:** en el caso más caro, 500 cuentas con correo diario, unos 13.000 al mes: entre 1 y 3 USD según la tarifa de la cuenta. Se confirma en la consola en el paso 10.
- **Lambda, SNS y Scheduler:** centavos.
- **LLM:** 0 USD. Ningún aviso lo escribe un modelo.

## Criterios de aceptación

Cada criterio se verifica pegando el comando y su salida en el PR (constitución, principio 6), y se marca aquí.

**Parte A**

- [x] `docs/alerts.md` tiene el detector corrido sobre toda la historia, con los casos de Velvet, Puerto Vallarta y Verdeventura resueltos sin aviso falso. _(24 dic: `uv run --env-file .env.cloud python -m sobreplano.interface.cli.replay_changes`, solo lectura → 55 enviados y 44 retenidos, igual que en `docs/alerts.md`. De Velvet no sale nada desde el 14 dic; de Puerto Vallarta solo su `first_price` del 23, que es cierto; de Verdeventura no sale nada sin retener.)_
- [x] Tests, ruff, pyright y lint-imports en verde; `alembic check` sin diferencias; tablas nuevas cerradas al API de Supabase. _(24 dic, parte A hasta el paso 6: `pytest -m "not integration"` → `1840 passed, 2 skipped`; `pytest -m integration` → `409 passed`, con `test_supabase_api_closed.py`; `ruff check` → `All checks passed!`; `pyright` → `0 errors`; `lint-imports` → `2 kept, 0 broken`; `alembic check` → `No new upgrade operations detected`. Se repite al cerrar la parte A.)_
- [x] Los mismos vectores de búsqueda pasan en Vitest y en pytest. _(24 dic: `uv run pytest tests/unit/domain/test_search.py` → `36 passed`; `pnpm --dir web exec vitest run tests/unit/search-vectors.test.ts` → `26 passed`; `search_vectors --check` → `up to date`.)_
- [x] Tocar el corazón sin sesión, registrarse y volver deja el proyecto seguido sin otro clic. _(24 dic: `playwright test following accounts` → `77 passed`; el caso "without a session signs in, follows without another click" pasa en Chromium y en WebKit. Con Supabase y la API simulados: con el correo y el Google reales se prueba al encender.)_
- [x] El corazón, Siguiendo y Avisos están comparados con su pantalla del kit en escritorio y celular, y cada diferencia está en "Diseño visual". _(24 dic: capturas a 1440 y 375 px junto al kit y a la maqueta. El corazón es igual: 48 px, el mismo dibujo y el mismo rojo. En Avisos y en la barra de Siguiendo el sitio se había apartado de los dos, y se corrigió.)_
- [x] Vender la tipología más barata no produce un `price_up`. _(24 dic: `uv run --env-file .env pytest tests/unit/domain/test_changes.py -k "cheapest"` → `2 passed`.)_
- [x] Un salto de 26 % queda retenido y llega a Andrés; al liberarlo sale en el correo siguiente. _(24 dic: `uv run --env-file .env pytest tests/unit/domain/test_changes.py tests/integration/test_send_alerts.py tests/integration/test_detect_changes.py -k "jump or released"` → `4 passed`. Con un buzón de prueba; el correo real a Andrés se ve en la sombra.)_
- [x] Una cuenta nueva con avisos queda en "Semanal". Un precio que cambió y volvió en la misma semana no aparece en su resumen. _(24 dic: `uv run --env-file .env pytest tests/integration/test_send_alerts.py tests/unit/domain/test_digest.py -k "never_chose or returned_in_the_week or came_back"` → `3 passed`.)_
- [x] Correr `send_alerts` dos veces el mismo día envía un solo correo. En domingo y en festivo no envía ninguno. _(24 dic: `uv run --env-file .env pytest tests/integration/test_send_alerts.py -k "claimed or holiday_and_it_waits"` → `2 passed`.)_
- [x] Sin el permiso `alerts` no sale ningún correo a esa cuenta, aunque siga proyectos. _(24 dic: `uv run --env-file .env pytest tests/integration/test_send_alerts.py tests/integration/test_api_alerts.py -k "only_who_said or never_turns"` → `2 passed`.)_
- [ ] Un correo real en Gmail muestra "Cancelar suscripción", con DKIM que cubre las dos cabeceras de baja; un clic apaga los avisos. Abrir el enlace sin tocar el botón no da de baja.
- [x] El corazón, los avisos y la baja se prueban también en Safari (WebKit): en el 17a el botón de Google fallaba solo en iPhone y Playwright corre Chromium. _(24 dic: `playwright.config.ts` corre `following.spec.ts` también en WebKit, aquí y en CI → `22 passed`. Encontró dos fallas de foco que Chromium no muestra, corregidas. Un iPhone de verdad se prueba al encender.)_
- [ ] El aviso llega a la bandeja de entrada en Gmail y en Outlook, y el envío de la mañana no dispara `sobreplano-ses-sends`.
- [ ] Un rebote y una queja del simulador de SES apagan los avisos de su cuenta.
- [ ] El periodo en sombra de dos semanas termina sin un aviso falso, ni en la copia diaria ni en la semanal (tabla en el PR).
- [x] Un precio que vuelve a uno ya observado lo dice en el correo, con la fecha en que se vio por última vez. _(24 dic: `uv run --env-file .env pytest tests/integration/test_detect_changes.py tests/unit/application/test_alert_email.py tests/unit/domain/test_digest.py -k "comes_back or last_observation or own_history or seen_before"` → `5 passed`.)_
- [x] Con el JWKS caído y claves guardadas hace menos de 24 horas, un token válido entra; sin claves, con claves más viejas o con una clave desconocida, 503. _(24 dic: `uv run pytest tests/unit/infrastructure/test_token_verifier.py -k "outage or without_the_keys"` → `7 passed`.)_
- [x] Reserva de los Bosques aparece como "Lanzamiento · sin precio publicado", con su último precio y fecha, y no con filtros de precio. Si vuelve a publicar, aunque sea el mismo precio, avisa una vez. _(24 dic: `uv run pytest tests/unit/domain/test_changes.py -k reserva` y `pnpm --dir web exec vitest run tests/unit/projects.test.ts tests/unit/project-card.test.ts`, en verde. Con la respuesta real de la API, la tarjeta dice "Lanzamiento · sin precio publicado" y "Último precio: $ 2.905,2 millones, el 3 dic 2026", y no sale con precio mínimo ni máximo. En producción se verá al publicar el sitio.)_
- [x] El 14 y el 15 de diciembre de San Agustín no producen ningún aviso; tres subidas de 0,2 %, vistas dos días cada una, producen uno. _(24 dic: `uv run pytest tests/unit/domain/test_changes.py -k "san_agustin or two_tenths or small_moves"` → `3 passed`.)_

**Parte B**

- [x] Registrarse no sube nada del navegador; sin `account_sync`, `PUT /me/finances` y `PUT /me/profile` dan 403. _(24 dic: la corrida completa de Playwright → `280 passed, 19 skipped`, 34 de `saved.spec.ts` en Chromium y WebKit; caso "signing up uploads nothing". El 403, `uv run --env-file .env pytest tests/integration/test_api_account_data.py -k "without_the_permission or every_route"` → `12 passed`.)_
- [x] Con el permiso dado, cambiar la simulación o el perfil no envía nada hasta tocar "Actualizar en mi cuenta". _(24 dic: la misma corrida; casos "goes up only with another tap" y "changing it there goes up with a tap".)_
- [x] "Olvidar mis datos" borra la copia del navegador y deja la de la cuenta; "Borrar", en Guardado, hace lo contrario. _(24 dic: la misma corrida; caso "“Olvidar mis datos” clears the browser and leaves the account".)_
- [x] Con datos distintos en la cuenta y en el navegador, ninguna versión viene marcada y "Decidir después" no cambia ninguna. _(24 dic: la misma corrida; casos "with two versions none comes chosen" y "two profiles use the same window".)_
- [x] Un permiso `advisor_profile` v1 ya no deja usar el perfil: el asesor responde sin él hasta que se acepta la v2. Dada con la cuenta, la v2 vale en otro navegador. _(24 dic: `uv run --env-file .env pytest tests/integration/test_api_account_data.py tests/integration/test_api_me.py -k "old_notice or any_device"` → `2 passed`.)_
- [x] Guardar una respuesta no guarda la pregunta. _(24 dic: la misma corrida; caso "is saved without its question", que busca la pregunta en todo lo enviado; y `uv run --env-file .env pytest tests/integration/test_api_account_data.py -k no_place_for_the_question` → `1 passed`.)_
- [x] Los archivos publicados de `legal/` no cambian: solo hay versiones nuevas. _(24 dic: `git diff --name-status origin/main -- legal/` → ocho archivos `A` y `M legal/README.md`, el índice.)_
- [x] Las pantallas están comparadas con la maqueta en escritorio y celular, y cada diferencia está en "Diseño visual". _(24 dic: capturas a 1280 y 390 px de las pantallas de la maqueta, vistas junto a ella.)_
- [x] Retirar `account_sync` borra las filas de la simulación y del perfil, y deja las respuestas (consulta pegada en el PR). _(24 dic: `uv run --env-file .env pytest tests/integration/test_api_account_data.py tests/integration/test_api_me.py -k "withdrawing_deletes"` → `1 passed`; cuenta las filas de las tres tablas antes y después, también las de otra cuenta.)_
- [x] Perfil y simulación guardados en un celular aparecen en otro navegador tras ingresar. _(24 dic: la misma corrida; casos "shows on another device after signing in" y "works in another browser". Con la cuenta simulada: con dos aparatos de verdad se prueba al encender.)_
- [x] El ingreso y el ahorro no aparecen en logs, trazas ni correos (búsqueda en los tests). _(24 dic: `uv run --env-file .env pytest tests/integration/test_api_account_data.py tests/unit/test_account_data_places.py -k "no_log or failed_statement or own_code or never_goes"` → `4 passed`. Ningún módulo de correos, informes ni del asesor lee esas tablas.)_
- [x] El export trae todas las tablas de la cuenta y el borrado las vacía. _(24 dic: `uv run --env-file .env pytest tests/integration/test_api_account_data.py tests/integration/test_api_me.py -k "download or deleting_leaves"` → `4 passed`.)_

## Decisiones tomadas y descartadas

- **Sí:** el kit Estatery como referencia visual principal, sin limitarse a él. _(Andrés, 22 dic.)_
- **Sí:** alertas en el 17b y no en el 17a. _(Andrés, 22 dic.)_
- **Sí:** un resumen semanal por defecto, o diario si la persona lo elige. _(Andrés, 24 dic.)_ **No:** un correo por cada cambio: los precios se observan una vez al día.
- **Sí:** retener lo sospechoso y sombra de dos semanas. **No:** confiar en el scraper: Velvet mostró que falla en silencio.
- **Sí:** noticias escritas y aprobadas por una persona. **No:** correos automáticos desde el clasificador del 15c.
- **Sí:** seguir y recibir correos son dos permisos distintos. **No:** activar los avisos al tocar el corazón.
- **Sí:** guardar solo la respuesta elegida. **No:** la conversación, que trae lo que la persona escribió.
- **Sí:** una pestaña "Guardado" que reúne simulación, perfil y respuestas. **No:** una solo para las respuestas: el aviso promete ver y borrar todo en "Mi cuenta". _(Andrés, 24 dic.)_
- **Sí:** cada cambio se guarda con un toque. **No:** sincronizar solo después de dar el permiso. _(Andrés, 24 dic.)_
- **Sí:** "Olvidar mis datos" borra solo la copia del navegador. **No:** borrar también la de la cuenta desde la calculadora. _(Andrés, 24 dic.)_
- **Sí:** `advisor_profile` v2, aunque haya que volver a pedir el permiso. **No:** dejar la v1, que diría algo falso. _(Andrés, 24 dic.)_
- **Sí:** los avisos nuevos identifican al Responsable con su nombre y su correo (artículo 12 de la Ley 1581 y artículo 15 del Decreto 1377); "persona natural", el domicilio, la dirección y el teléfono quedan en la política enlazada. Los avisos ya publicados (`account` v1 y `advisor_profile` v1) no se tocan. _(Andrés, 24 dic.)_
- **Sí:** en `account_sync` v1, `advisor_profile` v2 y `alerts` v2, esa línea va al final del aviso, justo antes de las casillas: "Responsable de tus datos: …". **No:** abrir con ella, como la maqueta: el aviso empieza por qué guardamos y para qué. _(Andrés, 24 dic.)_
- **Sí:** las dos casillas de `advisor_profile` v2 siempre. **No:** una sola al confirmar con la cuenta, como la maqueta. _(Andrés, 24 dic.)_
- **No:** píxel de apertura ni enlaces con seguimiento. Se mide cuántos correos salen y cuántas bajas hay.
- **Sí:** los lanzamientos sin precio vigente entran al listado. **No:** solo los que nunca lo tuvieron: hoy no habría ninguno.
- **Sí:** un interruptor aparte para el sitio, `PUBLIC_ALERTS_ENABLED`, apagado hasta que termine la sombra: un corazón promete un correo que todavía no sale. _(24 dic.)_
- **Sí:** otro interruptor del sitio, `PUBLIC_ACCOUNT_DATA_ENABLED`, apagado hasta que rija la política v5 (22 de enero de 2027). **No:** usar el de los avisos: cada parte espera una política distinta. _(24 dic.)_
- **Sí:** la política v5 sale antes, en un PR aparte, y la parte B se fusiona el 22 de enero de 2027. **No:** fusionarla antes con el interruptor apagado: el aviso `advisor_profile` v2 diría que el permiso vale en todos los dispositivos sin ser cierto todavía. _(Andrés, 24 dic.)_ _(Al final las dos se fusionaron el 24 de diciembre, y la `0020` se aplicó minutos después. El interruptor sigue esperando al 22 de enero; mientras tanto el aviso dice de más.)_
- **Sí:** el permiso se consulta antes de enviar una cifra, además del 403 de la API. **No:** enviar y esperar el rechazo: el ingreso ya habría salido del navegador. _(24 dic.)_
- **Sí:** la confirmación de `advisor_profile` se pide una vez por navegador y cuenta; "Ahora no" cuenta como preguntada. _(24 dic.)_
- **Sí:** "Retirar" y "Borrar" sin una segunda pregunta, como en la parte A: lo del navegador se queda. _(24 dic.)_
- **Sí:** "Solo guardarlo" es un no y queda registrado; cerrar la ventana no es una respuesta, y otra página vuelve a preguntar. _(24 dic.)_
- **Sí:** "Desde" encima del precio en todas las tarjetas, también sin corazón, para que no haya dos versiones de la misma tarjeta. _(24 dic.)_
- **Sí:** los avisos salen a las 9:23 y las noticias desde las 10:00. **No:** a las 8:23, como al principio: los estudios ponen el pico de aperturas entre las 9 y las 11, aunque con poca diferencia. **No:** de noche: el horario de la Ley 2300 termina a las 7 p. m. (`docs/alerts.md`). _(Andrés, 24 dic.)_
- **Sí:** esperar dos corridas para avisar un precio. En ocho semanas de historia, esta regla y la del 0,5 % bajan los avisos de precio de 76 a 46.

## Riesgos identificados

| Riesgo | Mitigación |
| --- | --- |
| Un aviso falso daña la confianza | Retención, sombra, comparación por tipología y la línea "Confírmalos con su sala de ventas" |
| Pocos cambios: el catálogo tiene 39 proyectos vigentes y los avisos llegan poco | El paso 1 mide cuántos cambios hay por semana; si son muy pocos, pesa más sumar constructoras que construir más alertas |
| Quejas de spam que afecten también a los códigos de ingreso | Remitentes separados, baja de un clic, apagado por queja y alarma |
| Una cuenta ajena recibe avisos de otra persona | El correo sale de `auth.users`, verificado por código o por Google |
| Se filtran ingresos y ahorros | Solo con permiso, tablas cerradas, ingreso reciente para descargar, nunca en logs |

## Preguntas para el abogado

1. ¿Los avisos que la persona pide caben en la excepción del artículo 8 de la Ley 2300, o aplican los horarios y la frecuencia?
2. ¿Un correo de noticias sobre subsidios, sin publicidad, es información solicitada o comunicación comercial?
3. ¿Se puede decir a una constructora cuántas personas siguen su proyecto, desde un mínimo de personas y sin identificar a nadie?
4. ¿Basta con que el teléfono del Responsable esté en la política enlazada, o el artículo 12 de la Ley 1581 pide que esté también en el aviso?
