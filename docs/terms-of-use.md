# Terms of use / Términos de uso

> Draft reviewed by the project owner, not by a lawyer. / Borrador revisado por el dueño del
> proyecto, no por un abogado.

## English

Sobreplano (https://viviendasobreplano.com) is a search engine for new off-plan housing in the
Aburrá Valley, Colombia. By using the site, the API or the advisor you accept these terms.

1. **Prices are "from" prices.** Each price is the one a developer published on its own website
   on the date shown, usually the lowest of a unit type. It is not an offer, and it can change
   or be out of date. Confirm it with the developer before deciding anything.
2. **This is not financial advice.** Mortgage, affordability and down payment simulations are
   approximate: they leave out insurance, closing costs and each bank's conditions. The advisor
   is an automated assistant and can make mistakes.
3. **No automated extraction.** Do not copy the catalog or the price history in bulk, and do not
   use bots, scrapers or many addresses to get around the request limits. The history is the
   product of daily observation work; reading a project the way a person does is welcome.
4. **Fair use.** Requests are limited per client. Clients that go over the limits get a `429`
   with a `Retry-After` header, and may be blocked if they keep doing it.
5. **Our own scraping.** Sobreplano reads developers' websites once a day, with a user agent
   that identifies the project, respecting each site's `robots.txt` and terms, and without
   collecting personal data.
6. **Your data.** How Sobreplano processes personal data, who receives it, how long it is kept
   and how to exercise your rights is in the
   [data protection policy](https://viviendasobreplano.com/privacidad/). Accepting these terms
   is not permission to process your data: when Sobreplano needs it, it asks for it separately.
   Do not write personal data (email, phone, ID number) in the chat: it is redacted before it is
   processed or stored, and the server deletes conversations after 7 days without messages. The
   advisor page keeps the list of your conversations in your own browser (localStorage): it
   deletes them after 7 days without activity unless you turn on "Conservar mis conversaciones
   en este navegador", and "Borrar mis conversaciones" deletes them at once.
7. **The map.** The search map comes from OpenFreeMap, with data from OpenStreetMap
   (© OpenStreetMap contributors) and OpenMapTiles. To draw it, your browser asks OpenFreeMap
   for the zone you look at, so OpenFreeMap receives your IP address and that zone.
8. **The calculator and the comparison.** The interest rate they start with is a reference: the
   average banks lent at for housing in one week, from the Superintendencia Financiera's open
   data (datos.gov.co, CC BY-SA 4.0). Your bank may offer you another one. The income and
   savings you write stay in your own browser (localStorage) and are not sent to us; "Olvidar
   mis datos" deletes them. If you open the search from the calculator, the maximum price goes
   in the page address, as any search filter does.
9. **The bot check.** When you send a message to the advisor, Cloudflare Turnstile checks,
   without a puzzle, that a person sent it. To do so it reads signals from your browser and
   your IP address. Its use is covered by Cloudflare's
   [Turnstile Privacy Addendum](https://www.cloudflare.com/turnstile-privacy-policy/). The site
   is served by Cloudflare, which also sees your IP address to deliver it.
10. **Project images.** Photos, renders, floor plans, virtual tours and videos belong to each
    developer. Sobreplano never copies them: it keeps only their address, and your browser loads
    each image from the developer's own website, which receives your IP address to send it. They
    are reference images published by the developer and may not match the finished project. Tours
    open on the developer's website. Videos use YouTube's player on `youtube-nocookie.com`, which
    loads only when you click it; from then on YouTube receives your IP address. A developer can
    ask for its images to be taken down at contacto@viviendasobreplano.com: they stop showing
    within 48 hours. More at [/constructoras/](https://viviendasobreplano.com/constructoras/).

## Español

Sobreplano (https://viviendasobreplano.com) es un buscador de vivienda nueva sobre plano en el
Valle de Aburrá, Colombia. Al usar el sitio, la API o el asesor aceptas estos términos.

1. **Los precios son "desde".** Cada precio es el que una constructora publicó en su propio
   sitio en la fecha indicada, normalmente el menor de una tipología. No es una oferta y puede
   cambiar o estar desactualizado. Confírmalo con la constructora antes de decidir.
2. **No es asesoría financiera.** Las simulaciones de crédito, capacidad de compra y cuota
   inicial son aproximadas: no incluyen seguros, gastos de escrituración ni las condiciones de
   cada banco. El asesor es un asistente automático y puede equivocarse.
3. **No se permite la extracción automatizada.** No copies en masa el catálogo ni el histórico
   de precios, y no uses bots, scrapers ni muchas direcciones para saltarte los límites de
   peticiones. El histórico es el resultado de observar los precios todos los días; consultar un
   proyecto como lo haría una persona es bienvenido.
4. **Uso razonable.** Las peticiones tienen un límite por cliente. Quien lo supera recibe un
   `429` con la cabecera `Retry-After`, y puede ser bloqueado si insiste.
5. **Nuestro propio raspado.** Sobreplano lee los sitios de las constructoras una vez al día,
   con un user-agent que identifica el proyecto, respetando el `robots.txt` y los términos de
   cada sitio, y sin recoger datos personales.
6. **Tus datos.** Cómo trata Sobreplano los datos personales, quién los recibe, cuánto tiempo
   se guardan y cómo ejercer tus derechos está en la
   [política de tratamiento de datos](https://viviendasobreplano.com/privacidad/). Aceptar estos
   términos no es autorizar el tratamiento de tus datos: cuando Sobreplano lo necesita, pide la
   autorización aparte. No escribas datos personales (correo, teléfono, cédula) en el chat: se
   redactan antes de procesarse o guardarse, y el servidor borra las conversaciones tras 7 días
   sin mensajes. La página del asesor guarda la lista de tus conversaciones en tu propio
   navegador (localStorage): las borra a los 7 días sin actividad, salvo que actives "Conservar
   mis conversaciones en este navegador", y "Borrar mis conversaciones" las borra de inmediato.
7. **El mapa.** El mapa de la búsqueda viene de OpenFreeMap, con datos de OpenStreetMap
   (© colaboradores de OpenStreetMap) y OpenMapTiles. Para dibujarlo, tu navegador le pide a
   OpenFreeMap la zona que miras, así que OpenFreeMap recibe tu dirección IP y esa zona.
8. **La calculadora y el comparador.** La tasa de interés con la que arrancan es de referencia:
   el promedio al que prestaron los bancos para vivienda en una semana, según los datos abiertos
   de la Superintendencia Financiera (datos.gov.co, CC BY-SA 4.0). Tu banco puede darte otra.
   El ingreso y el ahorro que escribes se quedan en tu propio navegador (localStorage) y no se
   nos envían; "Olvidar mis datos" los borra. Si abres la búsqueda desde la calculadora, el
   precio máximo va en la dirección de la página, como cualquier filtro de la búsqueda.
9. **La verificación contra bots.** Cuando le envías un mensaje al asesor, Cloudflare Turnstile
   comprueba, sin acertijos, que lo envió una persona. Para hacerlo lee señales de tu navegador
   y tu dirección IP. Su uso se rige por el
   [Turnstile Privacy Addendum](https://www.cloudflare.com/turnstile-privacy-policy/) de
   Cloudflare. El sitio lo sirve Cloudflare, que también ve tu dirección IP para entregarlo.
10. **Imágenes de los proyectos.** Las fotos, renders, plantas, recorridos virtuales y videos son
    de cada constructora. Sobreplano nunca los copia: solo guarda su dirección, y tu navegador
    carga cada imagen desde el sitio de la constructora, que recibe tu dirección IP para
    enviarla. Son imágenes de referencia publicadas por la constructora y pueden no corresponder
    al proyecto terminado. Los recorridos se abren en el sitio de la constructora. Los videos
    usan el reproductor de YouTube en `youtube-nocookie.com`, que solo se carga cuando haces
    clic; desde ese momento YouTube recibe tu dirección IP. Una constructora puede pedir el
    retiro de sus imágenes en contacto@viviendasobreplano.com: dejan de mostrarse en menos de 48
    horas. Más en [/constructoras/](https://viviendasobreplano.com/constructoras/).
