# RF-36 · Contrato del servidor durante la transición

**V1 está deshabilitado por defecto.** Sin variables `PEDIDOS_V1_`, la tienda sigue en modo tradicional. Las solicitudes v1 válidas a creación, consulta y cierre reciben 403 antes de acceder a los pedidos. La activación exige revisión humana. El 403 no acredita un cierre ni autoriza a reenviar sin clave.

## Configuración de arranque

El bloque comentado de `.env.example` contiene un ejemplo completo con cifras ficticias para aislamiento. Mantenerlo comentado hasta acordar el corte. Cada proceso lee el bloque al importar la aplicación, antes de migrar. Reiniciar todos los procesos con la misma configuración en cada cambio de fase.

- `PEDIDOS_V1_FASE` admite exactamente `PAUSA_PREVIA`, `OBLIGATORIA`, `TIENDA` y `PAUSA`. Ni `ENSAYO_OPCIONAL` ni `TRADICIONAL` son valores configurables.
- Los grupos `PEDIDOS_V1_NUEVAS`, `PEDIDOS_V1_CONSULTAS` y `PEDIDOS_V1_EXISTENTES` requieren cada uno los tres sufijos `_CLAVE`, `_IP` y `_GLOBAL`. Cada máximo se aplica por diez minutos. RF-27 conserva su límite independiente.
- `PEDIDOS_V1_DIARIO`, `PEDIDOS_V1_TOTAL` y `PEDIDOS_V1_RESERVA_BYTES` fijan los cupos de huellas del día UTC y de toda la historia y la reserva de disco en bytes.

Los doce límites admiten de 1 a 19 dígitos ASCII y valores entre 1 y 9223372036854775807. Una variable desconocida del bloque, un campo ausente o vacío o un valor inválido detienen el arranque. Para revertir tras publicar, conservar los límites y la base y cambiar la fase a `PAUSA` según la lista de corte. Quitar el bloque volvería a admitir altas tradicionales.

La migración 0012 añade una tabla vacía sobre 0011. Un pedido anterior conserva su historial y carece de clave. El carrito y «Comprar ahora» de RF-34 siguen usando el mismo POST sin cabeceras y sin protección frente a reintentos. La garantía exige una misma clave en una misma historia de la base. Una compra nueva, incluso idéntica, lleva otra clave.

Si se interrumpe la actualización de la versión después de crear la tabla, 0012 reconoce el DDL original y sus dos índices automáticos, verifica las referencias y conserva las filas. Un esquema distinto, incluso con objetos adicionales, detiene la migración para revisión sin borrar datos.

## Solicitudes en los ensayos de v1

En cada POST v1 enviar una sola vez cada cabecera.

| Cabecera | Valor |
|---|---|
| Idempotency-Key | UUIDv4 aleatoria criptográfica, canónica en minúsculas con guiones, estable por intento |
| X-Pedido-Version | 1 |
| X-Pedido-Referencia | Otra UUIDv4 con el mismo formato, nueva por solicitud |

La raíz admite omitir las tres durante la transición. Una combinación parcial, repetida o inválida produce 422. Perder las tres en un proxy puede degradar una creación a la ruta antigua. Antes de habilitar clientes nuevos se debe verificar el proxy y exigir v1 en todos los servidores. No enviar claves en la URL, no registrar cuerpos ni cabeceras sensibles en proxys o trazas.

Las respuestas procesadas con cabeceras válidas devuelven versión y referencia en cabeceras. Validación temprana, límites y fallos externos pueden carecer de correlación. Los resultados concluyentes v1 llevan además `version` numérica, `referencia`, `estado`, `recuperable` y `vence_en` en JSON. Solo cuando se puede recuperar hay vencimiento UTC, en los demás casos es nulo. Todas las respuestas de las tres rutas POST llevan `Cache-Control: no-store`.

| POST | Resultado |
|---|---|
| /api/pedidos | Cuerpo habitual con autorización verdadera. 201 creada con repetido falso o 200 creada con repetido verdadero. Incluye los campos de PedidoOut. creado_en y vence_en conservan la misma representación UTC en ambas respuestas. El 400 tradicional solo lleva detail. El 400 v1 también identifica el cierre. |
| /api/pedidos/consultar | Sin cuerpo. 200 ausente, cerrada o creada. Solo lectura. La ausencia sigue siendo incierta. |
| /api/pedidos/cerrar | Sin cuerpo. Requiere advertencia y confirmación expresa en el cliente porque puede impedir un envío en vuelo. 200 cerrada o creada. No cancela pedidos. |

Consultar y cerrar omiten identidad, ID de pedido, líneas, clave y enlace. Creada indica existencia histórica incluso después de anonimizar. Solo un pendiente de menos de 12 horas según el servidor es recuperable. Una repetición exige nombre y teléfono idénticos después del recorte exterior, incluidos espacios internos y formato, autorización verdadera y las mismas cantidades sumadas por producto en cualquier orden. Usa líneas y precios históricos, conserva la autorización original y construye el enlace con el destinatario actual, que puede estar vacío. Abrir WhatsApp no acredita envío.

Solo un 400 v1 íntegro y correlacionado con estado cerrada acredita rechazo definitivo sin pedido. El 409 es común a diferencias, cierre y pedidos no recuperables. Ante 409, 422, 429, 503, otro error, JSON incompleto o respuesta perdida, conservar la clave y consultar con espera progresiva respetando Retry-After. No reconstruir un formulario perdido para crear. Si se sabe que hubo pedido y desaparece, contactar con la tienda sin reenviar.

## Capacidad y retención en los ensayos de la etapa 3

- La transición y el ensayo opcional mantienen el contador original de RF-27. Con clave obligatoria, RF-27 protege el POST raíz (20 por IP cada diez minutos) y se replica entre procesos para solicitudes v1 válidas. Una consulta de protocolo al recargar deja intacto el presupuesto de altas. H3 comprueba la carga inicial, 21 recargas y una compra en Chrome. El límite por IP de la raíz sigue afectando a las repeticiones, que podrán consultar mientras esperan.
- En `app/capacidad.py` cada grupo tiene límites independientes por huella, por IP identificable y global, en ventanas deslizantes de diez minutos. Los grupos son escrituras nuevas, consultas de ausentes y operaciones de existentes. La clasificación usa la PK y solo decide tráfico. La operación posterior resuelve cualquier carrera en la base principal. Un 429 indica la espera en segundos.
- Todos los procesos deben compartir en disco local la misma SQLite y su archivo auxiliar `<base>.limites.db`, con permisos restringidos, relojes sincronizados y el mismo presupuesto. La transacción inmediata serializa las marcas incluso sin IP. Contienen hora, grupo e identificador técnico (incluido el resumen de IP, que se debe tratar como dato sensible). La siguiente admisión limpia marcas vencidas. No borrar ni rotar el archivo durante la ventana. Su indisponibilidad también puede dar 503 al consultar. La consulta no escribe en la BD de pedidos.
- 0013 cuenta las huellas existentes una vez. Cada inserción posterior, incluso un cierre o un rechazo comercial, consume una unidad diaria UTC y total en la misma transacción. El cambio de día se aplica en la siguiente inserción aceptada. Los avisos de capacidad salen por el registro del servidor al alcanzar el 80 % o la reserva de disco. Sin espacio medible, al alcanzar la reserva o agotar un cupo, una huella nueva revierte con 503 y Retry-After. Consultar y recuperar existentes no consume esos cupos. La reserva es un umbral de admisión, sin preasignación física. Presupuestar también la escritura en curso, índices, diarios, marcas, copias y otros usuarios del volumen. Un disco realmente lleno puede impedir toda escritura.
- Medición ficticia 0013 con páginas de 4096 bytes y journal DELETE. Dos lotes de 10 000 huellas aleatorias, fecha SQLite con seis decimales, sin pedido, actualizando el contador por lote. BD con índices de 77 824 a 1 286 144 y 2 498 560 bytes (120,83 y 121,24 bytes por fila). Journal antes de confirmar de 21 032 y 484 784 bytes. `integrity_check` correcto y búsqueda con índice primario. No incluye marcas ni pedidos. Repetir con carga representativa antes de fijar valores.
- Ensayo local orientativo en SQLite vacío migrado, páginas de 4096 bytes, journal DELETE, dos transacciones de 10 000 cierres con huellas aleatorias y fechas ISO UTC. El archivo con índices creció de 73 728 a 1 351 680 y 2 625 536 bytes (unos 128 bytes por fila). Journal antes de cada commit de 16 928 y 488 888 bytes. No son máximos ni estimaciones de ventas. Copia mediante sqlite3.backup con igualdad de las 20 000 filas, integrity_check correcto y sin infracciones FK.

## Lista de corte pendiente de autorización

1. Inventariar consumidores del POST, versiones, responsables y respuestas pendientes. Acordar fecha, presupuestos, vigilancia de avisos y capacidad de restauración. No purgar huellas, tampoco tras anonimizar o cerrar sin venta. Una futura purga exige un protocolo que invalide claves anteriores de forma verificable.
2. Pausar altas y cierres en el ingreso, drenar todas las instancias y retirar las antiguas. Hacer copia consistente con SQLite backup y restaurarla en aislamiento. Comparar pedidos, líneas, stock, huellas y contadores, revisar integridad y FK. Migrar una vez y verificar la revisión 0013. No reimportar escrituras legadas.
3. Antes de publicar, ensayar `Fase.PAUSA_PREVIA` con el presupuesto aprobado. Permitir consultar y responder 503 a escrituras. Por cada proxy y servidor comprobar una consulta sin venta con clave nueva y referencia distinta, estado ausente y correlación en cabeceras y JSON. Quitar cada cabecera debe dar 422. Verificar no-store y que registros y trazas omiten claves, cuerpos y parámetros. El ensayo local simula pérdidas de cabecera, no acredita el proxy real.
4. Exigir `Fase.OBLIGATORIA` en todos los servidores antes de publicar la interfaz. El POST sin señales da 422 y pide recargar y revisar una posible compra anterior. Advertir a clientes con pestañas antiguas que deben verificar cualquier respuesta perdida antes del corte. Publicar `Fase.TIENDA` con recursos versionados RF-33, comprobar portada y ficha, y solo entonces reabrir el ingreso. `ENSAYO_OPCIONAL` solo sirve para pruebas de transición.
5. Para revertir tras publicar, pasar a `Fase.PAUSA` y drenar incluso pedidos en vuelo. Mantener accesibles la consulta y el POST raíz para recuperar pedidos. La aplicación bloquea altas y cierres con 503. En la portada y la ficha se conserva el cliente IndexedDB. Con los datos originales y autorización, una reserva vigente devuelve 200 y el enlace manual sin modificar el pedido ni el stock. Se mantiene RF-27. Conservar la historia final. Una copia anterior puede perder cierres sin venta. No bajar el esquema con huellas ni volver a la interfaz tradicional. Solo reabrir con una versión compatible con huellas e IndexedDB después de reconciliar toda la historia o invalidar verificablemente las claves anteriores.

## Ensayo de tienda de la etapa 2

En la fase TIENDA la portada y la ficha cargan `intentos.js`. El envío empieza deshabilitado. Una consulta válida de un intento existente acredita el protocolo. Sin ella ni intento activo se comprueba una clave aleatoria. Si falla la comprobación, el carrito permite reintentar. Un intento incierto mantiene su consulta progresiva. Antes de enviar datos se verifica la versión de la política publicada.

La primera fila de IndexedDB marca la importación única. Si el navegador deniega el acceso a localStorage con SecurityError o la cesta anterior está dañada, se avisa y se empieza con una cesta vacía, sin borrar ni volver a importar la entrada anterior. Otros errores de lectura abortan la transacción para poder reintentar al recargar. Si falla IndexedDB no se envían pedidos.

El campo `vence` conserva el vencimiento comunicado por el servidor para trazabilidad. Solo el servidor decide si la reserva sigue vigente.

En el mismo origen, perfil y partición del navegador, una fila de IndexedDB serializa la importación única de la cesta antigua, la revisión, las cantidades editables, un intento activo y las referencias de reservas. El aviso entre pestañas solo pide releer. El bloqueo de IndexedDB impide enviar. Borrar almacenamiento, cambiar de dispositivo o usar pestañas antiguas rompe la coordinación. En un equipo compartido otros usuarios del perfil pueden consultar el estado, descartar referencias o cerrar un intento. Las claves son sensibles. El enlace contiene datos personales y puede quedar en el historial del navegador.

- Durante el envío del carrito se muestran aparte las líneas congeladas. Agregar unidades deja extras editables. Un cierre sin pedido suma las cantidades originales a los extras. Una creación consume solo las originales. «Comprar ahora» nunca resta ni reintegra líneas del carrito.
- Si se pierde la respuesta, abre el carrito para consultar. Solo la pestaña que conserva la copia original en memoria permite reintentar tras comprobar ausencia. Cambiar la autorización o recargar elimina esa opción. El cierre explícito puede impedir un alta retrasada.
- Para recuperar un pedido vuelve a escribir los datos exactos y autoriza el tratamiento. Ante un 409 o 422 puedes corregirlos enseguida, sin consultas automáticas. Tras recuperar, el enlace de confirmación muestra el destino actual o pide elegir contacto antes de abrir WhatsApp manualmente. Descartarlo elimina la referencia compartida y mantiene el pedido en el servidor.

En una copia temporal limpia con Chromium de Playwright disponible, ejecuta `uv run pytest` y `uv run --with playwright tests/ensayo_tienda.py`. Se admite la ruta al ejecutable Chromium como argumento opcional. El ensayo crea su propia SQLite y directorio de fotos, conecta el navegador a TestClient y bloquea tráfico externo. Sustituye la apertura de ventanas por un contador de navegaciones. Comprueba la lógica de escritorio y móvil emulado sin cargar Tailwind externo. La prueba visual y los bloqueadores reales de ventanas requieren una revisión aparte.
