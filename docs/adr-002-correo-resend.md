# ADR 002 · Correo real con Resend y salida a internet solo para clients y orders

Estado: aceptado el 8 de diciembre de 2026, durante la evaluación 3. Reemplaza el correo simulado como comportamiento por defecto cuando hay una clave configurada.

## Contexto y alternativas

Hasta la versión 5 de la evaluación 3 el correo era un doble de prueba. clients y orders escribían el mensaje en la tabla `mensajes_simulados` y nadie lo enviaba. El registro, la verificación de correo (R01) y el envío de comprobantes (R04) solo se podían demostrar contra ese doble, y el registro y la verificación no tenían prueba de interfaz.

Alternativas:
1. Mantener el doble.
2. Un servidor SMTP de captura en Docker.
3. La API HTTP de Resend.

La tercera envía correos reales con una sola llamada HTTP, como las demás integraciones del proyecto. Además entrega un identificador de proveedor que se puede registrar como evidencia, y ofrece direcciones de prueba (`delivered@resend.dev`) que simulan una entrega exitosa sin escribir a personas reales.

## Decisión

- **Tabla `correos`.** clients y orders registran cada correo en esta tabla (estados `simulado`, `pendiente`, `enviado`, `fallido`). La tarea en segundo plano de cada servicio envía los pendientes a `POST https://api.resend.com/emails` con `Idempotency-Key` igual al ID del mensaje. Ese ID se reutiliza en cada reintento, así que un reintento no duplica el correo. Tras 5 fallos el correo queda `fallido`.
- **Clave.** La API key de Resend entra por Vault, como el resto de los secretos. `vault-init` la lee de `RESEND_API_KEY` al provisionar, y solo las identidades de clients y orders la reciben. Ningún log ni evidencia la contiene, y P23 la busca en todas las evidencias de cada serie.
- **Sin clave.** El correo queda `simulado`, como antes. La suite de servicios no sale a internet.
- **Red de salida.** La red `backend` sigue siendo `internal`. Se agrega la red `salida`, con acceso a internet, solo para clients y orders.
- **Destinatarios de prueba.** Los dominios de prueba (`fitexpress.test`, `example.com`, `example.org`, `example.net` y cualquier `.test`) se redirigen a `delivered@resend.dev`, para no generar rebotes ni escribir a terceros. El destinatario original y el real quedan registrados.
- **Remitente.** Es configurable con `RESEND_FROM`; por defecto `onboarding@resend.dev`. Para usar `bastianibanez.com` hay que verificar el dominio en Resend.
- **Correo de verificación.** Incluye el enlace `confirmar.html?cliente=…&codigo=…` (`FRONTEND_URL`). Las evidencias ocultan el código de un solo uso.

## Consecuencias

- R01 y R04 se demuestran con un proveedor real, con el límite de que los destinatarios de prueba se redirigen y no se comprueba la llegada a una bandeja.
- La clave de la evaluación es de solo envío: no permite consultar el estado posterior de entrega. Se registra la aceptación por Resend (`proveedor_id`), no la lectura por el destinatario.
- El plan gratuito de Resend tiene límites de envío por día; cada serie envía del orden de 40 correos.
- clients y orders ahora tienen salida a internet, y ese es el riesgo que se acepta: solo estos dos servicios la tienen, y solo la usan hacia Resend.
