"""Páginas legales (RF-25).

Los textos resumen la Ley 1480 de 2011 (con los cambios de la Ley 2439 de 2024), la Ley 1581 de 2012 y el
Decreto 1377 de 2013 (compilado en el Decreto 1074 de 2015). Necesitan revisión legal antes de publicarse.
Los datos del vendedor salen de la configuración (RF-24): aquí no se escribe ningún dato del negocio.
"""

from html import escape

from . import pedidos
from .schemas import ConfiguracionOut, VendedorOut
from .seo import FAVICON, canonica

# Versión de la política de datos y de su autorización; se guarda en cada pedido (RF-25 CA6).
# Súbela cuando cambie el texto de la política o el de la casilla del carrito.
VERSION_PRIVACIDAD = "1"
# Fecha de entrada en vigencia de esa versión (D. 1377, art. 13 num. 6); cámbiala junto con la versión.
# La persona dueña la confirma o ajusta al publicar.
VIGENCIA_PRIVACIDAD = "16 de diciembre de 2026"

URL_SIC = "https://www.sic.gov.co/tema/proteccion-al-consumidor"

RUTA_CAMBIOS = "/cambios-devoluciones-garantia"
RUTA_PRIVACIDAD = "/privacidad"
RUTA_TERMINOS = "/terminos"
RUTAS_NOINDEX = (RUTA_TERMINOS,)  # la única que muestra el NIT (RF-25 CA11)
TITULOS = {
    RUTA_CAMBIOS: "Cambios, devoluciones y garantía",
    RUTA_PRIVACIDAD: "Privacidad y tratamiento de datos",
    RUTA_TERMINOS: "Términos y condiciones",
}

ENLACE_SIC = (
    f'<a href="{URL_SIC}" target="_blank" rel="noopener" class="enlace">'
    "Superintendencia de Industria y Comercio (SIC)</a>"
)



def plazo_reserva() -> str:
    """El plazo de los pedidos pendientes en palabras («12 horas»), leído de `PLAZO_PENDIENTE` (RF-26 CA9).

    Lo usan el aviso del carrito y `/terminos`, para que el texto no se desincronice si cambia el plazo.
    """
    segundos = int(pedidos.PLAZO_PENDIENTE.total_seconds())
    if segundos % 3600 == 0:
        cantidad, unidad = segundos // 3600, "hora"
    else:
        cantidad, unidad = -(-segundos // 60), "minuto"
    return f"{cantidad} {unidad}{'' if cantidad == 1 else 's'}"


# El mismo bloque está escrito en static/index.html (un test comprueba que coinciden).
ENLACES_PIE = (
    '<nav class="pie-legal" aria-label="Información legal">'
    + "".join(f'<a href="{ruta}" class="enlace">{titulo}</a>' for ruta, titulo in TITULOS.items())
    + ENLACE_SIC
    + "</nav>"
)

# Lo vacío lo rellena comun.js (RF-24); los enlaces legales no dependen de la configuración.
PIE = f'<footer id="pie" class="pie"><div id="pie-datos"></div>{ENLACES_PIE}</footer>'


def _lista(datos: list[tuple[str, str]]) -> str:
    """Lista "rótulo: valor" con los datos configurados, escapados; lo vacío no aparece."""
    lineas = "".join(
        f'<li><span class="pie-rotulo">{rotulo}:</span> {escape(valor)}</li>' for rotulo, valor in datos if valor
    )
    return f"<ul>{lineas}</ul>" if lineas else ""


def _vendedor(c: ConfiguracionOut, v: VendedorOut, con_nit: bool = False) -> str:
    """El NIT solo se pide desde «Términos y condiciones» (RF-25 CA1)."""
    return _lista([
        ("Razón social" if v.vendedor_tipo == "empresa" else "Nombre completo", v.vendedor_nombre),
        ("NIT", v.vendedor_nit if con_nit else ""),
        ("Dirección", c.direccion),
        ("Correo", c.correo),
        ("Teléfono (WhatsApp)", f"+{c.whatsapp_numero}" if c.whatsapp_numero else ""),
    ])


def _contacto(c: ConfiguracionOut) -> str:
    """Canales para preguntas y reclamos: los que estén configurados."""
    lineas = []
    if c.whatsapp_numero.isdigit():
        url = f"https://wa.me/{c.whatsapp_numero}"
        lineas.append(
            f'<li><a href="{url}" target="_blank" rel="noopener" class="enlace">WhatsApp +{c.whatsapp_numero}</a></li>'
        )
    for rotulo, valor in (("Correo", c.correo), ("En el local", c.direccion), ("Horario", c.horario)):
        if valor:
            lineas.append(f'<li><span class="pie-rotulo">{rotulo}:</span> {escape(valor)}</li>')
    return f"<ul>{''.join(lineas)}</ul>" if lineas else ""


def _cambios(c: ConfiguracionOut, _v: VendedorOut) -> str:
    return f"""
<p>En cambios, devoluciones y garantía aplicamos lo que exige la ley colombiana (Ley 1480 de 2011, Estatuto del
Consumidor, y Ley 2439 de 2024). No ofrecemos cambios ni garantías distintos de esos.</p>

<h2>Derecho de retracto (artículo 47)</h2>
<p>Se aplica a las ventas a distancia, como las que se hacen sin que tengas contacto directo con el producto (por
ejemplo, por comercio electrónico), de productos que por su naturaleza no deban consumirse antes de cinco días.
Si te retractas, el contrato se deshace y se te devuelve el dinero que hayas pagado.</p>
<ul>
  <li>Tienes <strong>cinco (5) días hábiles</strong> desde que recibes el producto.</li>
  <li>Debes devolver el producto por los mismos medios y en las mismas condiciones en que lo recibiste.</li>
  <li>El transporte y los demás costos de la devolución <strong>los pagas tú</strong>.</li>
  <li>La devolución del dinero no puede tardar más de <strong>quince (15) días calendario</strong> desde que
  ejerces el derecho y has entregado los datos completos para el reembolso y devuelto el producto.</li>
  <li>El dinero se devuelve por el medio de pago que prefieras.</li>
</ul>
<p>La ley exceptúa del retracto:</p>
<ol>
  <li>Los servicios cuya prestación haya comenzado con tu acuerdo.</li>
  <li>Los bienes o servicios cuyo precio dependa de fluctuaciones del mercado financiero que el productor no
  pueda controlar.</li>
  <li>Los bienes hechos según tus especificaciones o claramente personalizados.</li>
  <li>Los bienes que, por su naturaleza, no puedan ser devueltos o puedan deteriorarse o caducar con rapidez.</li>
  <li>Los servicios de apuestas y loterías.</li>
  <li>Los bienes perecederos.</li>
  <li>Los bienes de uso personal.</li>
</ol>

<h2>Si no hay producto o la entrega se incumple (artículo 50)</h2>
<p>Si el producto que pediste no está disponible, debemos avisarte de inmediato. Si no está disponible o la entrega
supera el plazo pactado o, si no se pactó, treinta (30) días calendario desde el día siguiente a tu pedido, puedes
terminar el contrato y recibir todo lo que pagaste, sin descuentos ni retenciones, en máximo quince (15) días
calendario.</p>

<h2>Garantía legal (artículos 7, 8, 11 y 16)</h2>
<p>Respondemos por la calidad, idoneidad, seguridad y buen estado y funcionamiento de los productos. La garantía
legal no tiene costo adicional.</p>
<ul>
  <li><strong>Término:</strong> el que fije la ley o la autoridad y, si no lo fijan, el que se anuncie. Si no se
  anuncia ninguno, es de un año para productos nuevos; en productos perecederos, llega hasta su fecha de
  vencimiento o expiración. Se cuenta desde la entrega.</li>
  <li><strong>Qué incluye:</strong> la reparación gratuita de los defectos, con su transporte si es necesario. Si
  el producto no admite reparación, se repone o se devuelve el dinero.</li>
  <li><strong>Si la falla se repite:</strong> según el producto y el defecto, tú eliges entre una nueva reparación,
  la devolución total o parcial del precio o el cambio total o parcial por otro de similares características.</li>
  <li><strong>No aplica</strong> cuando se demuestre que el defecto viene de fuerza mayor o caso fortuito, del
  hecho de un tercero, del uso indebido del producto o de no seguir las instrucciones de instalación, uso o
  mantenimiento entregadas en español.</li>
</ul>

<h2>Cómo reclamar (artículo 58)</h2>
<p>Escríbenos o acércate e indica qué producto es, cuándo lo compraste y qué pasa, con las pruebas que tengas.
Respondemos dentro de los <strong>quince (15) días hábiles</strong> siguientes a la recepción de tu
reclamación.</p>
{_contacto(c)}
<p>Si no quedas conforme, puedes acudir a la {ENLACE_SIC}.</p>
"""


def _privacidad(c: ConfiguracionOut, v: VendedorOut) -> str:
    duena = "La empresa" if v.vendedor_tipo == "empresa" else "La persona natural"
    return f"""
<p>Esta política explica cómo se tratan tus datos personales (Ley 1581 de 2012 y Decreto 1377 de 2013, compilado
en el Decreto 1074 de 2015).</p>

<h2>Responsable del tratamiento</h2>
<p>{duena} dueña de la tienda, que también atiende las consultas y los reclamos sobre datos
personales.</p>
{_vendedor(c, v)}

<h2>Qué datos se tratan y para qué</h2>
<p>El formulario de pedido pide tu <strong>nombre</strong> y tu <strong>teléfono</strong>. Con ellos se guardan los
productos pedidos, el valor, la fecha y la fecha y versión de tu autorización.</p>
<p>Se usan para gestionar tu pedido: contactarte, coordinar el pago y la entrega o recogida, y atender reclamos y
garantías. Dar la autorización es voluntario, pero sin ella no se puede registrar un pedido en esta página.</p>
<p>En la tienda, estos datos solo los ve la persona dueña.</p>

<h2>Servicios de terceros</h2>
<ul>
  <li><strong>WhatsApp:</strong> al finalizar el pedido se abre WhatsApp con un mensaje ya escrito que incluye tu
  nombre, tu teléfono y el pedido; al abrirse, WhatsApp recibe ese texto.</li>
  <li><strong>Google Fonts</strong> (tipografías) y <strong>jsDelivr</strong> (estilos de la tienda): tu navegador
  les pide esos archivos, así que reciben datos técnicos de la conexión, como tu dirección IP. La tienda no les
  envía tu nombre ni tu teléfono.</li>
  <li><strong>Proveedor del servidor:</strong> la tienda y su base de datos funcionan en un servidor de Oracle Cloud
  Infrastructure.</li>
</ul>
<p>Estos servicios tienen sus propias políticas y pueden tratar datos fuera de Colombia. El carrito se guarda solo
en tu navegador.</p>

<h2>Cuánto tiempo se conservan</h2>
<p>Plazos propuestos, que pueden cambiar:</p>
<ul>
  <li>Pedidos que no se concretan: 6 meses.</li>
  <li>Ventas: el tiempo que exijan las obligaciones legales; la Ley 1480 (artículo 50) pide conservar la prueba de
  la relación comercial por el mismo tiempo que los documentos de comercio.</li>
</ul>

<h2>Tus derechos (artículo 8 de la Ley 1581)</h2>
<ul>
  <li>Conocer, actualizar y rectificar tus datos.</li>
  <li>Pedir prueba de la autorización que diste.</li>
  <li>Saber qué uso se les ha dado.</li>
  <li>Revocar la autorización o pedir que se eliminen tus datos. No procede cuando tengas un deber legal o
  contractual de permanecer en la base de datos.</li>
  <li>Acceder gratis a tus datos.</li>
  <li>Presentar quejas ante la Superintendencia de Industria y Comercio.</li>
</ul>

<h2>Cómo ejercerlos</h2>
<p>Envía tu solicitud por uno de estos medios, con tu nombre, algo que permita comprobar tu identidad, lo que pides
y por qué, y a dónde responderte:</p>
{_contacto(c)}
<ul>
  <li><strong>Consultas:</strong> se responden en máximo diez (10) días hábiles. Si no es posible, te diremos el
  motivo y la nueva fecha, hasta cinco (5) días hábiles más.</li>
  <li><strong>Reclamos</strong> (corregir, actualizar, eliminar o revocar): se responden en máximo quince (15) días
  hábiles contados desde el día siguiente al recibo. Si no es posible, te diremos el motivo y la nueva fecha, hasta
  ocho (8) días hábiles más. Si falta información, se te pide dentro de los cinco días siguientes; si pasan dos
  meses sin que la envíes, se entiende que desististe.</li>
</ul>
<p>Antes de quejarte ante la <a href="https://www.sic.gov.co/" target="_blank" rel="noopener" class="enlace">SIC</a>
por tus datos, debes haber hecho la consulta o el reclamo a la tienda (artículo 16).</p>

<h2>Vigencia</h2>
<p>Versión {VERSION_PRIVACIDAD} de esta política, en vigencia desde el {VIGENCIA_PRIVACIDAD}. Los cambios importantes
se informarán antes de aplicarlos, y los datos se conservan según los plazos de arriba.</p>
"""


def _terminos(c: ConfiguracionOut, v: VendedorOut) -> str:
    quien = "una empresa" if v.vendedor_tipo == "empresa" else "una persona natural"
    local = _lista([("Dirección", c.direccion), ("Horario", c.horario)])
    medios = _lista([("Medios de pago", c.medios_pago)])
    return f"""
<h2>Quién vende</h2>
<p>Vende {quien}.</p>
{_vendedor(c, v, con_nit=True)}

<h2>Cómo se hace un pedido</h2>
<ol>
  <li>Agregas productos al carrito. Antes de finalizar puedes cambiar cantidades, quitar productos o dejar el
  pedido sin enviar.</li>
  <li>Escribes tu nombre y tu teléfono y autorizas el tratamiento de esos datos.</li>
  <li>Al pulsar «Finalizar pedido por WhatsApp», el pedido queda registrado y se abre WhatsApp con el resumen.</li>
</ol>
<p>Al registrar el pedido reservamos los productos durante {plazo_reserva()}. Si en ese tiempo no confirmamos el
pedido contigo por WhatsApp, el pedido caduca y los productos vuelven a estar disponibles para otros clientes.</p>
<p>Los precios están en pesos colombianos y cada producto muestra las unidades disponibles.</p>

<h2>Local y recogida</h2>
<p>Puedes comprar en el local y recoger allí tu pedido. El local abre también los festivos.</p>
{local}

<h2>Pago</h2>
<p>En los pedidos con envío, el pago se hace por Nequi o llave antes de enviar el pedido.</p>
{medios}

<h2>Cambios, garantía y datos personales</h2>
<p>Consulta <a href="{RUTA_CAMBIOS}" class="enlace">{TITULOS[RUTA_CAMBIOS]}</a> y
<a href="{RUTA_PRIVACIDAD}" class="enlace">{TITULOS[RUTA_PRIVACIDAD]}</a>.</p>

<h2>Preguntas y reclamos</h2>
{_contacto(c)}
<p>Autoridad de protección al consumidor: {ENLACE_SIC}.</p>
"""


_CUERPOS = {RUTA_CAMBIOS: _cambios, RUTA_PRIVACIDAD: _privacidad, RUTA_TERMINOS: _terminos}


def pagina_legal(ruta: str, config: ConfiguracionOut, vendedor: VendedorOut, url: str) -> str:
    titulo = TITULOS[ruta]
    robots = '<meta name="robots" content="noindex">\n' if ruta in RUTAS_NOINDEX else ""
    return f"""<!doctype html>
<html lang="es">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{titulo} · Acuaviver</title>
{robots}{canonica(url)}
{FAVICON}
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Plus+Jakarta+Sans:wght@700;800&display=swap">
<link rel="stylesheet" href="/static/css/tokens.css">
<link rel="stylesheet" href="/static/css/app.css"></head>
<body class="pagina-legal">
<header class="cabecera"><a href="/" class="marca">Acuaviver</a></header>
<main>
<h1>{titulo}</h1>
{_CUERPOS[ruta](config, vendedor)}
</main>
{PIE}
<script src="/static/js/comun.js"></script>
<script>cargarPie();</script>
</body>
</html>"""
