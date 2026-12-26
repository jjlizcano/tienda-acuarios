# RF-36 · Contrato del servidor durante la transición

**V1 está deshabilitado por defecto.** Las solicitudes v1 válidas a creación, consulta y cierre reciben 403 antes de acceder a los pedidos. No hay variable de entorno ni cabecera para habilitarlo. Solo las pruebas aisladas del protocolo cambian temporalmente la constante interna. La activación exige otra revisión después de proteger la capacidad. El 403 no acredita un cierre ni autoriza a reenviar sin clave.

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

## Operación pendiente antes del corte

- RF-27 limita los tres POST con el mismo contador por IP y proceso. No garantiza capacidad global ni disponibilidad de consulta si se agota. Faltan límites compartidos por clave, IP y global incluso sin IP, cupos diarios y totales transaccionales, reserva de espacio, alertas y pruebas de saturación. No exponer v1 a clientes nuevos hasta resolverlos.
- Ensayo local orientativo en SQLite vacío migrado, páginas de 4096 bytes, journal DELETE, dos transacciones de 10 000 cierres con huellas aleatorias y fechas ISO UTC. El archivo con índices creció de 73 728 a 1 351 680 y 2 625 536 bytes (unos 128 bytes por fila). Journal antes de cada commit de 16 928 y 488 888 bytes. No son máximos ni estimaciones de ventas. Copia mediante sqlite3.backup con igualdad de las 20 000 filas, integrity_check correcto y sin infracciones FK.
- Acordar capacidad, retención, consumidores externos y fecha. No purgar huellas. El downgrade se bloquea con filas. Una copia antigua pierde también los cierres sin venta. Para revertir, pausar escrituras, drenar y conservar toda la historia. Reconciliar antes de reabrir. Ensayar restauración operativa y verificar registros del proxy antes del corte.
- Quedan para otras etapas la persistencia y conciliación entre pestañas, recuperación manual, control de navegación y actualización de RF-9 y RF-34. No cambian la casilla ni la política de privacidad en esta etapa.
