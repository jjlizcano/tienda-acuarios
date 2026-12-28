"use strict";

const CLAVE_CARRITO = "acuarios.carrito";
const usaV1 = document.documentElement.hasAttribute("data-pedidos");

const estado = {
  categoria: "",
  busqueda: "",
  productos: [],
  cargado: false, // ya llegó algún listado: hasta entonces se ven tarjetas vacías (RF-31 CA1)
  categorias: null, // nombres, de /api/categorias
  conProductos: null, // nombres con algún producto, de la primera carga completa (RF-31 CA3)
  // id -> { id, nombre, precio, stock, imagen_url, cantidad }
  carrito: usaV1 ? {} : cargarCarrito(),
  whatsapp: "", // número de la tienda (RF-14), solo dígitos; vacío si no está configurado
  configuracion: null, // respuesta de /api/configuracion, para el pie de página (RF-24)
  // Con un pedido en camino, lo enviado: id -> { cantidad, stock al enviar }. Si no, null (RF-9 CA8).
  enviando: null,
  // «Comprar ahora» (RF-34): el producto con sus unidades, como en el carrito. Vive solo en la página. Con un
  // pedido en camino, si hay una compra directa, lo enviado es ella: no se abre otra ni se quita hasta terminar.
  directa: null,
  panelDirecta: false, // qué muestra el panel lateral: la compra directa o el carrito
  idDirecta: null, // de qué producto es la compra directa o su confirmación
  // Pedidos guardados, para volver a su enlace de WhatsApp: el del carrito (RF-9 CA4) y, por id de producto,
  // el último de cada compra directa (RF-34 CA2). Llevan nombre y teléfono: solo en memoria.
  confirmaciones: { carrito: null },
  consultaDirecta: null,
};

const MAX_POR_PRODUCTO = 99; // el tope del servidor (app/schemas.py)

const $ = (id) => document.getElementById(id);

// ---------- Carrito (persistido en localStorage) ----------

function cargarCarrito() {
  try {
    return JSON.parse(localStorage.getItem(CLAVE_CARRITO)) || {};
  } catch {
    return {};
  }
}

function guardarCarrito() {
  localStorage.setItem(CLAVE_CARRITO, JSON.stringify(estado.carrito));
  renderCarrito();
}

function agregarAlCarrito(producto) {
  if (usaV1) return intentos.editar(producto, 1);
  const item = estado.carrito[producto.id];
  const actual = item?.cantidad ?? 0;
  // Con un pedido en camino, el stock puede venir ya descontado: entonces lo enviado no cuenta otra vez.
  const enviado = estado.enviando?.[producto.id];
  const descontado = enviado && producto.stock <= enviado.stock - enviado.cantidad;
  const aparte = enviado && estado.directa ? enviado.cantidad : 0; // la compra directa no está en el carrito
  if (actual + aparte - (descontado ? enviado.cantidad : 0) >= producto.stock) {
    mostrarToast(`Solo hay ${producto.stock} unidades de ${producto.nombre}`, "error");
    return;
  }
  estado.carrito[producto.id] = { ...producto, cantidad: actual + 1 };
  ponerConfirmacion("carrito", null); // empieza otro pedido
  guardarCarrito();
  mostrarToast(`${producto.nombre} agregado al carrito`);
}

function cambiarCantidad(id, delta) {
  if (estado.enviando && (!usaV1 || estado.panelDirecta)) return;
  if (estado.panelDirecta) {
    const { directa } = estado;
    directa.cantidad = Math.min(Math.max(directa.cantidad + delta, 1), topeDirecta(directa));
    renderCarrito();
    return;
  }
  const item = estado.carrito[id];
  if (usaV1) return item && intentos.editar(item, delta);
  if (!item) return;
  const nueva = item.cantidad + delta;
  if (nueva <= 0) delete estado.carrito[id];
  else if (nueva > item.stock) {
    mostrarToast(`Solo hay ${item.stock} unidades disponibles`, "error");
    return;
  } else item.cantidad = nueva;
  guardarCarrito();
}

/**
 * Actualiza precio/stock de los ítems del carrito con los datos más recientes del catálogo.
 * Con el catálogo completo (sin filtros), quita los productos que ya no están a la venta.
 * Con un pedido en camino no toca nada: el stock puede venir ya descontado, y ajustar a él lo que aún
 * incluye lo enviado perdería lo agregado mientras tanto. Al terminar se sincroniza (refrescarTrasPedido).
 */
function sincronizarCarrito(productos, catalogoCompleto) {
  if (estado.enviando) return;
  sincronizarDirecta(productos, catalogoCompleto);
  const vigentes = new Map(productos.map((p) => [String(p.id), p]));
  for (const [id, item] of Object.entries(estado.carrito)) {
    const p = vigentes.get(id);
    if (!p) {
      if (catalogoCompleto) delete estado.carrito[id];
      continue;
    }
    Object.assign(item, p, { cantidad: Math.min(item.cantidad, p.stock) });
    if (item.cantidad <= 0) delete estado.carrito[id];
  }
  guardarCarrito();
}

function itemsCarrito() {
  return Object.values(estado.carrito);
}

/** Lo que se está pidiendo en el panel: el carrito o la compra directa (RF-34). */
function itemsPanel() {
  if (!estado.panelDirecta) return itemsCarrito();
  return estado.directa ? [estado.directa] : [];
}

const contarUnidades = (items) => items.reduce((n, i) => n + i.cantidad, 0);

function renderCarrito() {
  // En v1 el control de cantidad respeta también el máximo por línea del servidor.
  const items = usaV1 ? itemsPanel().map(i => ({ ...i, stock: topeDirecta(i) })) : itemsPanel();
  const directa = estado.panelDirecta;
  const bloquearCantidad = estado.enviando && (!usaV1 || directa);
  const subtotal = items.reduce((s, i) => s + i.precio * i.cantidad, 0);

  $("contador-carrito").textContent = contarUnidades(itemsCarrito()); // nunca la compra directa
  $("subtotal").textContent = cop(subtotal);
  $("btn-finalizar").disabled = estado.enviando || contarUnidades(items) === 0;
  if (usaV1) {
    $("btn-finalizar").disabled ||= !intentos.permite(items);
    intentos.pintar();
  }
  $("texto-finalizar").textContent = estado.enviando ? "Guardando pedido…" : "Finalizar pedido por WhatsApp";
  pintarInsignias();
  pintarEnCarrito();

  const lista = $("items-carrito");
  if (items.length === 0) {
    lista.innerHTML = `
      <li class="meta py-16 text-center text-sm">Tu carrito está vacío</li>`;
    return;
  }
  lista.innerHTML = items.map((i) => `
    <li class="flex gap-3 py-4">
      ${htmlFoto(i, { clase: "miniatura w-16 shrink-0 self-start", alt: "" })}
      <div class="min-w-0 flex-1">
        <p class="truncate text-sm font-semibold">${escaparHTML(i.nombre)}</p>
        <p class="meta num text-xs">${cop(i.precio)} c/u</p>
        ${usaV1 && i.cantidad > topeDirecta(i) ? '<strong role="alert">Sin disponibilidad suficiente. Ajusta o elimina.</strong>' : ""}
        <div class="mt-2 flex items-center justify-between gap-2">
          <div class="cantidad">
            <button type="button" data-accion="restar" data-id="${i.id}" aria-label="Restar una unidad"
              ${bloquearCantidad || (directa && i.cantidad <= 1) ? "disabled" : ""}>−</button>
            <span>${i.cantidad}</span>
            <button type="button" data-accion="sumar" data-id="${i.id}" aria-label="Sumar una unidad"
              ${bloquearCantidad || i.cantidad >= (directa ? topeDirecta(i) : i.stock) ? "disabled" : ""}>+</button>
          </div>
          <p class="precio text-sm">${cop(i.precio * i.cantidad)}</p>
        </div>
      </div>
    </li>`).join("");
}

/** Cada botón de carrito de las tarjetas muestra cuántas unidades de ese producto hay (RF-16 CA4). */
function pintarInsignias() {
  for (const boton of $("catalogo").querySelectorAll("[data-agregar]")) {
    const cantidad = estado.carrito[boton.dataset.agregar]?.cantidad ?? 0;
    const insignia = boton.querySelector(".insignia-carrito");
    insignia.textContent = cantidad;
    insignia.hidden = cantidad === 0;
    const nombre = `Agregar ${boton.dataset.nombre} al carrito`;
    boton.setAttribute("aria-label", cantidad ? `${nombre}, ${cantidad} en el carrito` : nombre);
  }
}

// Por debajo de 640 px, precio y botones de la ficha van en una barra fija al fondo (RF-32).
const enCelular = matchMedia("(max-width: 639px)");

/**
 * Si el producto de la ficha está en el carrito, dice cuántas unidades hay y «Ver carrito» pasa a ser un botón
 * con el total (RF-32 CA2). Solo toca esos dos elementos: ni las fotos ni el foco. En el celular el botón sube a
 * la barra, junto al precio; si no, va al final de la ficha.
 */
function pintarEnCarrito(destino = $("detalle-contenido")) {
  const aviso = destino.querySelector("[data-en-carrito]");
  if (!aviso || !productoEnDetalle) return; // sin producto, la ficha se está cerrando: se deja como está
  const cantidad = estado.carrito[productoEnDetalle.id]?.cantidad ?? 0;
  aviso.hidden = !cantidad;
  aviso.textContent = cantidad ? `${cantidad} en el carrito` : "";

  const ver = destino.querySelector("[data-ver-carrito]");
  ver.className = cantidad ? "btn btn-secundario" : "enlace cursor-pointer text-sm";
  ver.textContent = cantidad ? `Ver carrito (${contarUnidades(itemsCarrito())})` : "Ver carrito";
  const sitio = destino.querySelector(cantidad && enCelular.matches ? ".barra-precio" : ".columna-ficha");
  if (ver.parentElement === sitio) return;
  const enfocado = document.activeElement === ver;
  sitio.append(ver);
  if (enfocado) ver.focus({ preventScroll: true });
}

function panelAbierto() {
  return !$("carrito").classList.contains("translate-x-full");
}

function abrirCarrito(abrir) {
  const estabaAbierto = panelAbierto();
  $("carrito").classList.toggle("translate-x-full", !abrir);
  $("carrito").setAttribute("aria-hidden", String(!abrir));
  $("overlay").classList.toggle("opacity-0", !abrir);
  $("overlay").classList.toggle("pointer-events-none", !abrir);
  actualizarBloqueoFondo();
  $("detalle").inert = abrir; // con el panel encima, el teclado no entra en la ficha
  if (estabaAbierto && !abrir && detalleAbierto()) enfocarFicha();
}

/** Al cerrar el panel se vuelve a la ficha: el foco va a «Comprar ahora» o, si se agotó, a la X. */
function enfocarFicha() {
  const comprar = $("detalle-contenido").querySelector("[data-comprar-ahora]");
  const destino = comprar.disabled ? $("detalle-contenido").querySelector("[data-cerrar-detalle]") : comprar;
  destino.focus({ preventScroll: true });
}

/** El catálogo no se desplaza con el carrito o el detalle abiertos (RF-21). Solo en <html>: bloquear
    también body rompería el encabezado sticky. */
function actualizarBloqueoFondo() {
  const carritoAbierto = panelAbierto();
  // Sin clase de Tailwind: al verla por primera vez rehace sus estilos y recalcula toda la página, justo
  // cuando se abre la primera ficha.
  document.documentElement.style.overflow = carritoAbierto || detalleAbierto() ? "hidden" : "";
}

// ---------- Comprar ahora (RF-34) ----------

function topeDirecta(item) {
  return Math.min(item.stock, MAX_POR_PRODUCTO);
}

/**
 * Elige qué muestra el panel, antes de abrirlo. Al cerrarlo no cambia nada, o se vería el cambio mientras se
 * desliza: es al abrir el carrito cuando se descarta la compra directa, salvo que esté en camino.
 */
function mostrarEnPanel(directa, consulta = null) {
  estado.consultaDirecta = consulta;
  if (directa !== estado.panelDirecta) $("error-pedido").classList.add("hidden"); // era del otro
  estado.panelDirecta = directa;
  if (!directa && !estado.enviando) {
    estado.directa = null;
  }
  $("titulo-panel").textContent = directa ? "Comprar ahora" : "Tu carrito";
  $("carrito").setAttribute("aria-label", directa ? "Comprar ahora" : "Carrito de compras");
  $("cerrar-carrito").setAttribute("aria-label", directa ? "Cerrar" : "Cerrar carrito");
  $("texto-subtotal").textContent = directa ? "Total" : "Subtotal";
  renderCarrito();
  pintarConfirmacion();
}

/**
 * Si ya hay un pedido de este producto, vuelve a mostrar su confirmación: un formulario vacío invitaría a
 * pedirlo dos veces. `otraVez` es la petición expresa de empezar otra compra.
 */
function comprarAhora(producto, otraVez = false) {
  if (estado.enviando) {
    mostrarToast("Estamos guardando tu pedido. Espera un momento.", "error");
    return;
  }
  terminarTransicion(); // lo que crece quedaría sobre el panel
  estado.idDirecta = producto.id;
  const guardada = estado.confirmaciones[producto.id] || (usaV1 && intentos.directaGuardada(producto.id));
  estado.directa = guardada && !otraVez ? null : { ...producto, cantidad: 1 };
  $("error-pedido").classList.add("hidden"); // el de una compra directa anterior
  mostrarEnPanel(true);
  $("form-pedido").scrollTop = 0;
  abrirCarrito(true);
  $("cerrar-carrito").focus({ preventScroll: true });
}

/** Pone al día precio y stock de la compra directa; si ya no alcanza, ajusta las unidades y avisa. */
function sincronizarDirecta(productos, catalogoCompleto) {
  const item = estado.directa;
  if (!item || estado.enviando) return;
  const vigente = productos.find((p) => p.id === item.id) ?? (catalogoCompleto ? { stock: 0 } : null);
  if (!vigente) return;
  const antes = item.cantidad;
  Object.assign(item, vigente);
  item.cantidad = Math.min(Math.max(antes, 1), topeDirecta(item)); // 0 solo si se agotó
  renderCarrito();
  if (item.cantidad >= antes || !panelAbierto()) return;
  mostrarToast(item.cantidad
    ? `Ajustamos la cantidad: ${item.stock === 1 ? "queda 1 unidad" : `quedan ${item.stock} unidades`} de ${item.nombre}`
    : `${item.nombre} se agotó`, "error");
}

// ---------- Catálogo ----------

let pidiendoCategorias = false;

/** Si falla, la vuelve a pedir la siguiente carga de productos (RF-31 CA2). */
async function cargarCategorias() {
  if (pidiendoCategorias) return;
  pidiendoCategorias = true;
  try {
    const categorias = await api("/api/categorias"); // [{id, nombre}]
    estado.categorias = categorias.map((c) => c.nombre);
    pintarCategorias();
  } catch {
    // Sin aviso propio: el del catálogo ya lo dice.
  } finally {
    pidiendoCategorias = false;
  }
}

/** Se pinta una vez, cuando ya llegaron las categorías y los productos, en el orden que sea. */
function pintarCategorias() {
  const { categorias, conProductos } = estado;
  if (!categorias || !conProductos) return;
  const nombres = categorias.filter((nombre) => conProductos.has(nombre));
  $("categorias").innerHTML = ["", ...nombres].map((nombre) => `
    <button type="button" data-categoria="${escaparHTML(nombre)}" class="chip">
      ${nombre ? escaparHTML(nombre) : "Todos"}
    </button>`).join("");
  marcarCategoriaActiva();
}

function marcarCategoriaActiva() {
  for (const chip of document.querySelectorAll(".chip")) {
    chip.setAttribute("aria-pressed", String(chip.dataset.categoria === estado.categoria));
  }
}

let completasEnCurso = 0;

/** Pide un listado; del completo (sin parámetros) salen las categorías con productos (RF-31 CA3). */
async function pedirProductos(consulta) {
  const completa = !consulta;
  if (completa) completasEnCurso++;
  try {
    const productos = await api(`/api/productos?${consulta}`);
    // Aunque ya se haya pedido otra cosa, la carga completa sirve para saber qué categorías hay.
    if (usaV1) return productos; // Solo el catálogo vigente repinta las categorías.
    if (completa && !estado.conProductos) {
      estado.conProductos = new Set(productos.map((p) => p.categoria));
      pintarCategorias();
    }
    return productos;
  } finally {
    if (completa) completasEnCurso--;
  }
}

let peticionActual = 0;
async function cargarProductos() {
  const id = ++peticionActual;
  const params = new URLSearchParams();
  if (estado.categoria) params.set("categoria", estado.categoria);
  if (estado.busqueda) params.set("q", estado.busqueda);
  const consulta = params.toString();
  const completa = !consulta;
  // Lo que le falte a la barra se vuelve a pedir, también si se reintenta o se busca con un filtro.
  if (!estado.categorias) cargarCategorias();
  if (!completa && usaV1) intentos.completarCatalogo();
  else if (!completa && !estado.conProductos && !completasEnCurso) pedirProductos("").catch(() => {});
  // Al filtrar o buscar se conserva lo que ya se ve hasta que llegue lo nuevo (RF-31 CA1).
  if (!estado.cargado) $("catalogo").innerHTML = HTML_ESQUELETO.repeat(8);
  try {
    const productos = await pedirProductos(consulta);
    if (id !== peticionActual) return; // llegó una respuesta más nueva
    estado.productos = productos;
    estado.cargado = true;
    if (!usaV1) sincronizarCarrito(productos, completa);
    else if (completa) intentos.catalogo(productos);
    renderCatalogo();
    prepararFicha();
    mostrarSalida(!productos.length && !completa ? "ver-todos" : null);
  } catch (err) {
    if (id !== peticionActual) return;
    if (!estado.cargado) $("catalogo").innerHTML = "";
    $("estado").textContent = `No se pudo cargar el catálogo. ${err.message}`;
    mostrarSalida("reintentar");
  }
}

/** Deja a la vista una sola salida (o ninguna) sin que el foco se pierda al ocultar la otra. */
function mostrarSalida(visible) {
  const teniaFoco = ["reintentar", "ver-todos"].includes(document.activeElement?.id);
  for (const id of ["reintentar", "ver-todos"]) $(id).classList.toggle("hidden", id !== visible);
  if (!teniaFoco) return;
  const destino = visible ? $(visible) : $("catalogo").querySelector("[data-detalle]");
  destino?.focus({ preventScroll: true });
}

/** Tarjeta vacía con las medidas de la real, fuera del árbol de accesibilidad (RF-31 CA1). */
const HTML_ESQUELETO = `
  <div class="tarjeta esqueleto flex min-w-0 flex-col" aria-hidden="true">
    <div class="imagen-producto"></div>
    <div class="flex flex-1 flex-col p-2 sm:p-4">
      <span class="hueso h-4 w-1/3"></span>
      <span class="hueso mt-1 h-5 w-4/5"></span>
      <span class="hueso mt-1 h-5 w-full"></span>
      <span class="hueso mt-1 h-5 w-full"></span>
      <span class="hueso mt-1 h-5 w-2/3"></span>
      <div class="mt-auto pt-4">
        <span class="hueso h-7 w-1/2"></span>
        <span class="hueso mt-1 h-5 w-2/5"></span>
      </div>
    </div>
    <span class="btn-agregar"></span>
  </div>`;

/** "1 disponible" / "3 disponibles" (RF-31 CA3). */
function textoStock(p) {
  return `${p.stock} disponible${p.stock === 1 ? "" : "s"}`;
}

const SVG_CARRITO = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M2.25 3h1.39c.51 0 .96.34 1.09.84l.38 1.44m0 0L6.6 12.1a1.5 1.5 0 0 0 1.46 1.15h9.2a1.5 1.5 0 0 0 1.45-1.1l1.62-5.97a.75.75 0 0 0-.72-.95H5.11ZM9 19.5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0Zm9.75 0a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0Z"/></svg>`;

// Iconos de los botones de la ficha; el de WhatsApp es el de "Finalizar pedido" (index.html).
const SVG_COMPARTIR = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="m8.6 13.5 6.8 4M15.4 6.5l-6.8 4"/></svg>`;
const SVG_WHATSAPP = `<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12.04 2c-5.46 0-9.91 4.45-9.91 9.91 0 1.75.46 3.45 1.32 4.95L2.05 22l5.25-1.38c1.45.79 3.08 1.21 4.74 1.21 5.46 0 9.91-4.45 9.91-9.91C21.95 6.45 17.5 2 12.04 2Zm5.8 14.02c-.24.68-1.42 1.3-1.95 1.35-.5.05-.97.23-3.27-.68-2.77-1.09-4.52-3.93-4.66-4.11-.13-.18-1.11-1.48-1.11-2.82s.7-2 .95-2.27c.25-.27.54-.34.72-.34h.52c.17 0 .39-.06.61.47.24.55.79 1.9.86 2.04.07.14.11.3.02.48-.09.18-.14.3-.27.46-.14.16-.29.36-.41.48-.14.14-.28.29-.12.56.16.27.71 1.17 1.52 1.9 1.05.93 1.93 1.22 2.2 1.36.27.14.43.11.59-.07.16-.18.68-.79.86-1.06.18-.27.36-.23.61-.14.25.09 1.59.75 1.86.89.27.14.45.2.52.32.07.11.07.65-.17 1.33Z"/></svg>`;

// Entre nombre y descripción van 4 líneas (RF-16 CA10). Cuántas ocupa el nombre depende del
// ancho y de la fuente, así que se vuelve a medir cada vez que cambia su tamaño.
const observadorNombres = new ResizeObserver((entradas) => {
  for (const { target } of entradas) {
    const linea = parseFloat(getComputedStyle(target).lineHeight);
    target.classList.toggle("dos-lineas", target.offsetHeight > linea * 1.5);
  }
});

function renderCatalogo() {
  const { productos } = estado;
  $("estado").textContent = productos.length
    ? `${productos.length} producto${productos.length === 1 ? "" : "s"}`
    : "No encontramos productos con esos filtros.";

  $("catalogo").innerHTML = productos.map((p) => {
    const agotado = p.stock <= 0;
    return `
    <article class="tarjeta flex min-w-0 flex-col">
      <div class="imagen-producto">
        ${htmlFoto(p, { lazy: true })}
      </div>
      <div class="flex flex-1 flex-col p-2 sm:p-4">
        <p class="meta truncate text-xs">${escaparHTML(p.categoria)}</p>
        <h3 class="mt-1 line-clamp-2 text-sm font-semibold leading-5 sm:text-base">
          <a href="/producto/${p.id}" data-detalle="${p.id}" class="nombre-producto">${escaparHTML(p.nombre)}</a>
        </h3>
        <p class="descripcion-tarjeta mt-1">${escaparHTML(partirDescripcion(p.descripcion).resumen)}</p>
        <div class="mt-auto pt-4">
          <p class="precio text-xl leading-7">${cop(p.precio)}</p>
          <p class="stock mt-1 ${agotado ? "agotado" : "disponible"}">
            ${agotado ? "Agotado" : textoStock(p)}
          </p>
          <button type="button" data-agregar="${p.id}" ${agotado ? "disabled" : ""} class="btn-agregar"
            data-nombre="${escaparHTML(p.nombre)}" aria-label="Agregar ${escaparHTML(p.nombre)} al carrito">
            ${SVG_CARRITO}<span class="insignia-carrito" aria-hidden="true" hidden></span>
          </button>
        </div>
      </div>
    </article>`;
  }).join("");
  pintarInsignias();

  observadorNombres.disconnect();
  $("catalogo").querySelectorAll(".tarjeta h3").forEach((h3) => observadorNombres.observe(h3));
}

// ---------- Detalle de producto (RF-13) ----------

const RUTA_PRODUCTO = /^\/producto\/(\d+)\/?$/;
const TITULO_TIENDA = "Acuaviver · Tienda de Acuariofilia";
let productoEnDetalle = null;
let indiceFoto = 0; // foto visible de la galería del detalle (RF-18 CA5)

function idProductoEnRuta() {
  const coincidencia = location.pathname.match(RUTA_PRODUCTO);
  return coincidencia ? Number(coincidencia[1]) : null;
}

function urlProducto(id) {
  return `${location.origin}/producto/${id}`;
}

// Cambia en cuanto se pide abrir o cerrar; el DOM puede ir un cuadro detrás, dentro de la transición.
let fichaAbierta = false;

function detalleAbierto() {
  return fichaAbierta;
}

// ---------- Transición de la tarjeta a la ficha (RF-30) ----------

const DURACION_MS = 220; // nominal: con el arranque y el último cuadro no pasa de 300
const CURVA = "cubic-bezier(.2, 0, 0, 1)";
const LIMITE_TRANSICION_MS = 80; // si tarda más, se anima sin capturas
let movimientoCaja;
let transicion = null; // la que está en curso
let movimientos = []; // los de moverPiezas
let cambioPendiente = null; // el cambio de la ficha que aún espera a la transición

function puedeAnimar() {
  return Boolean(document.startViewTransition)
    && !matchMedia("(prefers-reduced-motion: reduce)").matches
    && $("carrito").classList.contains("translate-x-full"); // lo que crece quedaría sobre el carrito
}

/** El nombre solo dura lo que la transición: dos elementos visibles con el mismo la anularían. */
function nombrar(elemento, nombre) {
  if (!elemento) return;
  elemento.style.viewTransitionName = nombre;
  elemento.dataset.transicion = "";
}

function quitarNombres() {
  for (const elemento of document.querySelectorAll("[data-transicion]")) {
    elemento.style.viewTransitionName = "";
    delete elemento.dataset.transicion;
  }
}

/** Aplica el cambio pendiente y salta la animación: lo último que se pidió manda. */
function terminarTransicion(interrumpir = true) {
  if (interrumpir) {
    movimientoCaja?.cancel();
    cambioPendiente?.();
    transicion?.skipTransition();
  }
  transicion = null;
  for (const movimiento of movimientos) movimiento.cancel();
  movimientos = [];
  quitarNombres();
  delete document.documentElement.dataset.ficha;
}

/** `marcar` nombra lo que se ve antes; `cambiar` toca el DOM y nombra lo que se ve después. */
function conTransicion(animar, marcar, cambiar) {
  terminarTransicion();
  if (!animar || !puedeAnimar()) {
    cambiar(false);
    return;
  }
  // Un atributo y no una clase: Tailwind vigila las clases y revisa sus estilos con cada una nueva.
  document.documentElement.dataset.ficha = fichaAbierta ? "abriendo" : "cerrando";
  marcar();
  let limite;
  let vencido = false;
  const aplicar = () => {
    if (cambioPendiente !== aplicar) return; // ya se aplicó
    cambioPendiente = null;
    clearTimeout(limite);
    return cambiar(true, vencido);
  };
  cambioPendiente = aplicar;
  const actual = document.startViewTransition(aplicar);
  transicion = actual;
  // Sin esperar más por la captura del navegador, animamos el elemento de destino.
  limite = setTimeout(() => {
    vencido = true;
    aplicar();
    actual.skipTransition();
  }, LIMITE_TRANSICION_MS);
  actual.ready.catch(() => {}); // se rechaza al saltarla
  actual.finished.finally(() => {
    // Al saltar la captura, finished puede resolverse antes del primer cuadro de la copia.
    if (transicion === actual) terminarTransicion(false);
  });
}

/** Sin capturas, dos copias inertes conservan el diseño de cada extremo dentro de una sola caja. */
function moverCaja(elemento, tarjeta, ficha, cajaEn, enTarjeta, viajeEn) {
  if (!puedeAnimar()) return;
  const caja = document.createElement("div");
  caja.dataset.viajeFicha = "";
  caja.inert = true;
  const animaciones = [];
  const devolverFotos = [];
  function animar(nodo, cuadro) {
    // Como en moverPiezas, evita que el compositor adelante los textos a la caja.
    const cuadros = PASOS.map((p, i) => ({
      offset: fichaAbierta ? p : 1 - p, outlineOffset: `${p}px`, ...cuadro(p, i),
    }));
    const animacion = nodo.animate(fichaAbierta ? cuadros : cuadros.reverse(), {
      duration: DURACION_MS, easing: CURVA, fill: "both",
    });
    animacion.pause();
    animaciones.push(animacion);
  }
  animar(caja, (p) => {
    const { left, top, width, height } = cajaEn(p);
    const recorte = (tarjeta.techo - cajaEn(0).top) * (1 - p);
    return {
      left: `${left}px`, top: `${top}px`, width: `${width}px`, height: `${height}px`,
      borderRadius: `${tarjeta.esquinas + (ficha.esquinas - tarjeta.esquinas) * p}px`,
      clipPath: `inset(${recorte}px -40px -40px)`,
    };
  });
  for (const extremo of [tarjeta, ficha]) {
    const copia = extremo.elemento.cloneNode(true);
    copia.removeAttribute("data-en-ficha");
    for (const nodo of [copia, ...copia.querySelectorAll("[id], [data-transicion]")]) {
      nodo.removeAttribute("id");
      nodo.removeAttribute("data-transicion");
      nodo.style.viewTransitionName = "";
    }
    const marco = copia.querySelector(".imagen-producto");
    marco.style.visibility = "hidden";
    const origen = extremo.cajas.get("ficha-caja");
    copia.style.width = `${origen.width}px`;
    copia.style.height = `${origen.height}px`;
    caja.append(copia);
    const opacidad = extremo === tarjeta ? OPACIDAD_TARJETA : OPACIDAD_FICHA;
    animar(copia, (p, i) => {
      const base = cajaEn(p);
      const sitio = extremo === tarjeta ? enTarjeta("ficha-caja", p) : base;
      const x = sitio.left - base.left;
      const y = sitio.top - base.top;
      return { opacity: opacidad[i], transform: `translate(${x}px, ${y}px) scale(${sitio.width / origen.width})` };
    });
    const mismaFoto = tarjeta.foto === ficha.foto;
    if (mismaFoto && extremo === tarjeta) continue;
    const foto = marco.cloneNode(true);
    foto.style.visibility = "";
    // La copia de un img puede tardar varios cuadros en cargar incluso con la URL en caché.
    // Conservamos la estructura original para las respuestas del catálogo que lleguen entretanto.
    const imagen = (mismaFoto ? (fichaAbierta ? tarjeta : ficha) : extremo).imagen;
    if (imagen instanceof HTMLImageElement && imagen.naturalWidth) {
      const reserva = imagen.cloneNode();
      imagen.replaceWith(reserva);
      foto.replaceChildren(imagen);
      devolverFotos.push(() => {
        if (reserva.isConnected) reserva.replaceWith(imagen);
      });
    }
    caja.prepend(foto);
    animar(foto, (p, i) => {
      const base = cajaEn(p);
      const sitio = viajeEn("foto-fondo", p);
      return {
        left: `${sitio.left - base.left}px`, top: `${sitio.top - base.top}px`,
        width: `${sitio.width}px`, height: `${sitio.height}px`,
        opacity: mismaFoto ? 1 : Number(opacidad[i] > 0),
      };
    });
  }
  elemento.dataset.enViaje = "";
  document.body.append(caja);
  caja.querySelector(".panel-detalle").scrollTop = ficha.desplazamiento;
  // La preparación de las copias no consume parte de los 220 ms.
  const inicio = requestAnimationFrame(() => {
    const ahora = performance.now();
    for (const animacion of animaciones) animacion.startTime = ahora;
  });
  function limpiar() {
    for (const devolver of devolverFotos) devolver();
    caja.remove();
    delete elemento.dataset.enViaje;
    movimientoCaja = null;
  }
  movimientoCaja = {
    cancel() {
      cancelAnimationFrame(inicio);
      for (const animacion of animaciones) animacion.cancel();
      limpiar();
    },
  };
  Promise.all(animaciones.map((a) => a.finished)).then(limpiar, () => {});
}

/** La tarjeta del producto, si el filtro no la quitó y se ve algo de ella bajo el encabezado. */
function tarjetaALaVista(id) {
  const tarjeta = $("catalogo").querySelector(`[data-detalle="${id}"]`)?.closest(".tarjeta");
  const caja = tarjeta?.getBoundingClientRect();
  return caja && caja.bottom > bordeEncabezado() && caja.top < innerHeight ? tarjeta : null;
}

function bordeEncabezado() {
  return document.querySelector(".cabecera").getBoundingClientRect().bottom;
}

/**
 * Lo que viaja con nombre propio; categoría, nombre, descripción, precio, botones y pie van dentro de la
 * imagen de la caja. Los controles van aparte porque se ven encima de la foto.
 */
function piezasDeTarjeta(tarjeta) {
  const pieza = (selector) => tarjeta.querySelector(selector);
  return {
    "ficha-caja": tarjeta,
    "foto-fondo": pieza(".imagen-producto"),
    "foto-producto": pieza(".imagen-producto :is(img, svg)"),
    "tarjeta-boton": pieza("[data-agregar]"),
  };
}

function piezasDeFicha() {
  const pieza = (selector) => $("detalle-contenido").querySelector(selector);
  return {
    "ficha-caja": $("detalle-contenido"),
    "foto-fondo": $("galeria-foto"),
    "foto-producto": pieza("#galeria-foto > :last-child :is(img, svg)"),
    "ficha-anterior": pieza('[data-galeria="-1"]'),
    "ficha-siguiente": pieza('[data-galeria="1"]'),
    "ficha-indicador": $("galeria-indicador"),
    "ficha-cerrar": pieza("[data-cerrar-detalle]"),
  };
}

/** Nombra las piezas y devuelve dónde está cada una y desde qué altura se ve la caja (`techo`). */
function marcarPiezas(piezas, techo = -Infinity) {
  const visibles = Object.entries(piezas).filter(([, elemento]) => elemento?.getClientRects().length);
  const cajas = new Map(visibles.map(([nombre, elemento]) => [nombre, elemento.getBoundingClientRect()]));
  for (const [nombre, elemento] of visibles) nombrar(elemento, nombre);
  return {
    elemento: piezas["ficha-caja"],
    imagen: piezas["foto-producto"],
    desplazamiento: piezas["ficha-caja"].scrollTop,
    cajas,
    techo: Math.max(techo, cajas.get("ficha-caja").top),
    esquinas: parseFloat(getComputedStyle(piezas["ficha-caja"]).borderTopLeftRadius),
    foto: piezas["foto-producto"]?.src, // sin foto propia (un svg), undefined
  };
}

function marcarTarjeta(tarjeta) {
  return marcarPiezas(piezasDeTarjeta(tarjeta), bordeEncabezado());
}

function marcarFicha() {
  return marcarPiezas(piezasDeFicha());
}

// Tramos del recorrido, de 0 (la tarjeta) a 1 (la ficha). En RELEVO, dos veces, un contenido deja su sitio
// al otro de golpe y a media opacidad: nunca se ven los dos ni la caja se queda solo con la foto.
const RELEVO = 0.6;
const PASOS = [0, 0.1, RELEVO, RELEVO, 0.9, 1];
const OPACIDAD_TARJETA = [1, 1, 0.35, 0, 0, 0];
const OPACIDAD_FICHA = [0, 0, 0, 0.35, 1, 1];

/** `caja`, que está dentro de `marco`, cuando `marco` se mueve y se escala hasta ocupar el ancho de `nuevo`. */
function llevarCon(caja, marco, nuevo) {
  const escala = nuevo.width / marco.width;
  return {
    left: nuevo.left + (caja.left - marco.left) * escala,
    top: nuevo.top + (caja.top - marco.top) * escala,
    width: caja.width * escala,
    height: caja.height * escala,
  };
}

/**
 * Mueve la caja, la foto y los controles, y cambia un contenido por el otro. El de la ficha crece con la
 * caja; el de la tarjeta, con la foto. Mientras se ve el de la ficha, la foto ocupa justo su hueco en él:
 * si fuera en línea recta, en escritorio taparía el borde de los textos.
 */
function moverPiezas(desde, hasta, sinCaptura = false) {
  const [tarjeta, ficha] = fichaAbierta ? [desde, hasta] : [hasta, desde];
  const entre = (inicio, fin, p) => inicio + (fin - inicio) * p;
  const mezclar = (a, b, p) => Object.fromEntries(
    ["left", "top", "width", "height"].map((lado) => [lado, entre(a[lado], b[lado], p)]));
  const [cajaTarjeta, cajaFicha] = [tarjeta, ficha].map((e) => e.cajas.get("ficha-caja"));
  // En el relevo la caja es al menos tan alta como el contenido de la tarjeta, o le cortaría el último renglón.
  let altoRelevo = 0;
  const cajaEn = (p) => {
    const recta = mezclar(cajaTarjeta, cajaFicha, p);
    const holgura = Math.max(0, altoRelevo - entre(cajaTarjeta.height, cajaFicha.height, RELEVO));
    return { ...recta, height: recta.height + holgura * (p < RELEVO ? p / RELEVO : (1 - p) / (1 - RELEVO)) };
  };
  const enFicha = (nombre, p) => llevarCon(ficha.cajas.get(nombre), cajaFicha, cajaEn(p));
  const viajeEn = (nombre, p) => (p < RELEVO
    ? mezclar(tarjeta.cajas.get(nombre), enFicha(nombre, RELEVO), p / RELEVO) : enFicha(nombre, p));
  const enTarjeta = (nombre, p) => llevarCon(tarjeta.cajas.get(nombre), tarjeta.cajas.get("foto-fondo"), viajeEn("foto-fondo", p));
  const relevo = enTarjeta("ficha-caja", RELEVO);
  altoRelevo = relevo.top + relevo.height - cajaEn(RELEVO).top;
  if (sinCaptura) return moverCaja(hasta.elemento, tarjeta, ficha, cajaEn, enTarjeta, viajeEn);

  const efectos = [];
  const animar = (pseudoElement, cuadroEn) => {
    const cuadros = PASOS.map((p, i) => {
      const offset = fichaAbierta ? p : 1 - p;
      // outline-offset no se ve: obliga a que todo vaya por el hilo principal (tiene que cambiar de verdad, o
      // el navegador lo ignora). Con unas piezas en el compositor, en un equipo cargado se separarían de la
      // caja y los dos contenidos se verían a la vez.
      return { offset, outlineOffset: `${offset}px`, ...cuadroEn(p, i, offset === 1) };
    });
    efectos.push(new KeyframeEffect(document.documentElement, fichaAbierta ? cuadros : cuadros.reverse(), {
      duration: DURACION_MS, easing: CURVA, fill: "both", pseudoElement,
    }));
  };

  for (const nombre of new Set([...desde.cajas.keys(), ...hasta.cajas.keys()])) {
    const [enUna, enOtra] = [tarjeta, ficha].map((e) => e.cajas.has(nombre));
    const propia = hasta.cajas.get(nombre) ?? desde.cajas.get(nombre);
    const sitioEn = nombre === "ficha-caja" ? cajaEn : (p) => (enUna && enOtra ? viajeEn : enUna ? enTarjeta : enFicha)(nombre, p);
    // Si el encabezado tapa parte de la caja, se recorta todo lo que lleva: la X no sale por encima de ella.
    const tapada = tarjeta.techo > cajaTarjeta.top + 0.5 || [desde, hasta].some(({ cajas, techo }) =>
      cajas.get(nombre)?.top < techo - 0.5 || cajas.get(nombre)?.bottom > cajas.get("ficha-caja").bottom + 0.5);
    animar(`::view-transition-group(${nombre})`, (p, i, ultimo) => {
      const { left, top, width, height } = sitioEn(p);
      const cuadro = {};
      // Sin último cuadro si termina en su sitio: así sigue a lo que cambie entretanto (un precio nuevo).
      if (!ultimo || !hasta.cajas.has(nombre)) {
        Object.assign(cuadro, {
          translate: `${left - propia.left}px ${top - propia.top}px`, width: `${width}px`, height: `${height}px`,
        });
      }
      if (enUna !== enOtra) cuadro.opacity = (enUna ? OPACIDAD_TARJETA : OPACIDAD_FICHA)[i];
      if (tapada) {
        const arriba = entre(tarjeta.techo, ficha.techo, p) - top;
        const caja = cajaEn(p);
        const abajo = top + height - caja.top - caja.height;
        cuadro.clipPath = `inset(${arriba}px -40px ${abajo - (nombre === "ficha-caja" ? 40 : 0)}px)`; // 40: la sombra
      }
      if (nombre === "ficha-caja") cuadro.borderRadius = `${entre(tarjeta.esquinas, ficha.esquinas, p)}px`;
      return cuadro;
    });
  }

  const [deTarjeta, deFicha] = fichaAbierta ? ["old", "new"] : ["new", "old"];
  animar(`::view-transition-${deFicha}(ficha-caja)`, (p, i) => ({ opacity: OPACIDAD_FICHA[i] }));
  animar(`::view-transition-${deTarjeta}(ficha-caja)`, (p, i) => {
    const caja = cajaEn(p);
    const { left, top, width } = enTarjeta("ficha-caja", p);
    return { opacity: OPACIDAD_TARJETA[i], translate: `${left - caja.left}px ${top - caja.top}px`, width: `${width}px` };
  });

  // Si se cierra viendo otra foto de la galería, también se relevan: una encima de la otra, se verían las dos.
  if (tarjeta.foto !== ficha.foto) {
    animar(`::view-transition-${deFicha}(foto-producto)`, (p, i) => ({ opacity: OPACIDAD_FICHA[i] }));
    animar(`::view-transition-${deTarjeta}(foto-producto)`, (p, i) => ({ opacity: OPACIDAD_TARJETA[i] }));
  }

  // Empiezan todas al final: con animate(), cada una recalculaba los estilos que había tocado la anterior.
  // Se cancelan al terminar, o contarían en la siguiente transición.
  movimientos = efectos.map((efecto) => new Animation(efecto));
  for (const movimiento of movimientos) movimiento.play();
}

/** Mientras la ficha está abierta, el sitio de su tarjeta queda vacío: la tarjeta es la ficha (RF-30 CA1). */
function soltarTarjeta() {
  document.querySelector(".tarjeta[data-en-ficha]")?.removeAttribute("data-en-ficha");
}

/** Muestra la ficha ya pintada con `productoEnDetalle`, haciendo crecer su tarjeta. */
function mostrarDetalle(animar) {
  const id = productoEnDetalle.id;
  let tarjeta;
  let desde;
  fichaAbierta = true;
  document.title = `${productoEnDetalle.nombre} · Acuaviver`;
  conTransicion(animar, () => {
    tarjeta = tarjetaALaVista(id);
    if (!tarjeta) return;
    desde = marcarTarjeta(tarjeta);
  }, (animado, vencido) => {
    quitarNombres();
    soltarTarjeta();
    $("detalle").classList.replace("hidden", "flex");
    actualizarBloqueoFondo();
    $("detalle-contenido").scrollTop = 0; // la X es sticky: enfocarla ya no devuelve el panel arriba
    $("detalle-contenido").querySelector("[data-cerrar-detalle]").focus();
    if (!animado || !tarjeta) return;
    tarjeta.dataset.enFicha = "";
    const hasta = marcarFicha();
    if (vencido) return moverPiezas(desde, hasta, true);
    transicion?.ready.then(() => moverPiezas(desde, hasta), () => {});
    // Sin decodificar, la foto de la ficha podría salir en blanco; se espera poco.
    const foto = $("galeria-foto").querySelector("img");
    return foto && Promise.race([foto.decode().catch(() => {}), new Promise((listo) => setTimeout(listo, 50))]);
  });
}

/** Con la ficha ya abierta, cambia solo lo que difiere: no repite la animación ni mueve el foco. */
function actualizarDetalle(producto) {
  const urlVisible = fotosDetalle()[indiceFoto]?.url ?? productoEnDetalle.imagen_url;
  const fotoAnterior = fotoDetalleHTML();
  productoEnDetalle = producto;
  indiceFoto = Math.max(0, fotosDetalle().findIndex((f) => f.url === urlVisible));
  const enfocado = $("detalle-contenido").contains(document.activeElement) ? document.activeElement : null;

  const borrador = document.createElement("article");
  renderDetalle(borrador);
  for (const actual of $("detalle-contenido").querySelectorAll("[data-dato]")) {
    const nuevo = borrador.querySelector(`[data-dato="${actual.dataset.dato}"]`);
    for (const { name } of [...actual.attributes]) if (!nuevo.hasAttribute(name)) actual.removeAttribute(name);
    for (const { name, value } of nuevo.attributes) actual.setAttribute(name, value);
    if (actual.innerHTML !== nuevo.innerHTML) actual.innerHTML = nuevo.innerHTML;
  }

  // Fundido, como con las flechas: la foto anterior sigue hasta que la nueva haya cargado.
  if (fotoDetalleHTML() !== fotoAnterior) fundirFoto(fotoDetalleHTML());
  const total = fotosDetalle().length;
  const indicador = $("galeria-indicador");
  if (indicador && total >= 2) {
    indicador.textContent = `${indiceFoto + 1} / ${total}`;
  } else {
    for (const control of $("detalle-contenido").querySelectorAll(".galeria > :not(#galeria-foto)")) control.remove();
    $("galeria-foto").insertAdjacentHTML("afterend", htmlControlesGaleria());
  }
  // Si lo enfocado desapareció o quedó deshabilitado (una flecha, "Agregar"), el foco va a la X.
  if (enfocado && (!enfocado.isConnected || enfocado.disabled)) {
    $("detalle-contenido").querySelector("[data-cerrar-detalle]").focus({ preventScroll: true });
  }
}

let peticionDetalle = 0;

/**
 * Abre el detalle; desde el catálogo añade /producto/<id> al historial ("Atrás" lo cierra). Si el
 * catálogo ya tiene el producto, la ficha se abre enseguida y se pone al día al llegar la respuesta.
 */
async function abrirDetalle(id, desdeCatalogo = false, animar = true) {
  if (desdeCatalogo && fichaAbierta) return; // segundo clic: ni otra entrada del historial ni otra animación
  const peticion = ++peticionDetalle;
  terminarTransicion(); // un cierre a medias termina antes de repintar la ficha
  if (desdeCatalogo) history.pushState({ detalle: id }, "", `/producto/${id}`);
  const conocido = estado.productos.find((p) => p.id === id);
  if (conocido) {
    productoEnDetalle = conocido;
    indiceFoto = 0; // cada producto abre en su primera foto
    renderDetalle();
    mostrarDetalle(animar);
  }
  let producto;
  try {
    producto = await api(`/api/productos/${id}`); // stock y precio al día
  } catch (err) {
    if (peticion !== peticionDetalle) return;
    mostrarToast(`Producto no disponible: ${err.message}`, "error");
    if (conocido) return cerrarDetalle();
    if (idProductoEnRuta() !== null) history.replaceState(null, "", "/");
    ocultarDetalle();
    return;
  }
  // Una respuesta que llega tarde (se abrió otro producto o se cerró el detalle) no repinta ni
  // devuelve la galería a la primera foto.
  if (peticion !== peticionDetalle) return;
  precargarFotos(producto);
  sincronizarDirecta([producto], false); // «Comprar ahora» pudo abrirse antes de la respuesta
  if (conocido) {
    actualizarDetalle(producto); // sin repetir la animación; conserva la foto que se esté viendo
    document.title = `${producto.nombre} · Acuaviver`;
    return;
  }
  productoEnDetalle = producto;
  indiceFoto = 0;
  renderDetalle();
  mostrarDetalle(animar);
}

function ocultarDetalle(animar = true) {
  peticionDetalle++; // descarta un detalle que aún se esté cargando
  terminarTransicion(); // una apertura a medias termina antes, o taparía este cierre
  const id = productoEnDetalle?.id;
  const animarCierre = animar && fichaAbierta;
  let tarjeta;
  let desde;
  fichaAbierta = false;
  productoEnDetalle = null;
  document.title = TITULO_TIENDA;
  conTransicion(animarCierre, () => {
    tarjeta = tarjetaALaVista(id);
    if (!tarjeta) return;
    tarjeta.dataset.enFicha = ""; // si se entró directo, aún se ve detrás de la ficha
    desde = marcarFicha();
  }, (animado, vencido) => {
    quitarNombres();
    soltarTarjeta();
    $("detalle").classList.replace("flex", "hidden");
    actualizarBloqueoFondo();
    if (!animado || !tarjeta) return;
    const hasta = marcarTarjeta(tarjeta);
    if (vencido) return moverPiezas(desde, hasta, true);
    transicion?.ready.then(() => moverPiezas(desde, hasta), () => {});
  });
  // «Atrás» con la compra directa abierta cierra las dos: sin su ficha, no hay a dónde volver.
  if (estado.panelDirecta && panelAbierto()) abrirCarrito(false);
}

let volviendo = false; // history.back() pedido y aún sin su popstate

/** Cerrar vuelve a "/": si el detalle se abrió desde el catálogo, deshace su entrada del historial. */
function cerrarDetalle() {
  if (history.state?.detalle) {
    // Dos Escape seguidos no retroceden dos veces (saldrían de la tienda).
    if (!volviendo) history.back(); // el evento popstate lo oculta
    volviendo = true;
    return;
  }
  if (idProductoEnRuta() !== null) history.replaceState(null, "", "/");
  ocultarDetalle();
}

/** Enlace para preguntar a la tienda por el producto (RF-14 CA7); sin número, WhatsApp pide el contacto. */
function urlWhatsappProducto(p) {
  const mensaje = `Hola, me interesa: ${p.nombre} · ${cop(p.precio)}\n${urlProducto(p.id)}`;
  return `https://wa.me/${estado.whatsapp}?text=${encodeURIComponent(mensaje)}`;
}

async function cargarConfiguracion() {
  const config = await api("/api/configuracion");
  estado.configuracion = config;
  estado.whatsapp = config.whatsapp_numero;
  pintarPie($("pie"), config);
  if (productoEnDetalle && detalleAbierto()) actualizarDetalle(productoEnDetalle); // pudo abrirse antes
}

// ---------- Galería del detalle (RF-18 CA5) ----------

function fotosDetalle() {
  return productoEnDetalle?.imagenes ?? [];
}

/** La foto visible; sin galería, la principal (o el placeholder) como hasta ahora. */
function fotoDetalleHTML() {
  const p = productoEnDetalle;
  const foto = fotosDetalle()[indiceFoto];
  return htmlFoto(foto ? { ...p, imagen_url: foto.url } : p);
}

const SVG_ANTERIOR = `<svg class="size-5" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><path fill-rule="evenodd" d="M11.78 5.22a.75.75 0 0 1 0 1.06L8.06 10l3.72 3.72a.75.75 0 1 1-1.06 1.06l-4.25-4.25a.75.75 0 0 1 0-1.06l4.25-4.25a.75.75 0 0 1 1.06 0Z" clip-rule="evenodd"/></svg>`;
const SVG_SIGUIENTE = `<svg class="size-5" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><path fill-rule="evenodd" d="M8.22 5.22a.75.75 0 0 1 1.06 0l4.25 4.25a.75.75 0 0 1 0 1.06l-4.25 4.25a.75.75 0 0 1-1.06-1.06L11.94 10 8.22 6.28a.75.75 0 0 1 0-1.06Z" clip-rule="evenodd"/></svg>`;

/** Flechas e indicador, solo con 2 o más fotos. */
function htmlControlesGaleria() {
  const total = fotosDetalle().length;
  if (total < 2) return "";
  return `
    <button type="button" data-galeria="-1" aria-label="Foto anterior" class="galeria-flecha">${SVG_ANTERIOR}</button>
    <button type="button" data-galeria="1" aria-label="Foto siguiente" class="galeria-flecha">${SVG_SIGUIENTE}</button>
    <p id="galeria-indicador" class="galeria-indicador" aria-live="polite">${indiceFoto + 1} / ${total}</p>`;
}

/** Navegación cíclica: de la última foto a la primera y al revés. Solo cambia la foto, no todo el detalle. */
function moverGaleria(paso) {
  const total = fotosDetalle().length;
  if (total < 2) return;
  indiceFoto = (indiceFoto + paso + total) % total;
  $("galeria-indicador").textContent = `${indiceFoto + 1} / ${total}`;
  fundirFoto(fotoDetalleHTML());
}

const DESLIZAR_MIN_PX = 40;
const BORDE_ATRAS_PX = 24; // en iPhone, deslizar desde el borde izquierdo es «Atrás»
let deslizamiento = null;

const ampliada = () => (window.visualViewport?.scale ?? 1) > 1.01;

function empezarDeslizamiento(e) {
  // Un segundo dedo es ampliar; con la página ampliada, arrastrar la mueve.
  const vale = e.isPrimary && e.pointerType !== "mouse" && e.clientX > BORDE_ATRAS_PX && !ampliada()
    && e.target.closest(".galeria");
  deslizamiento = vale ? { id: e.pointerId, x: e.clientX, y: e.clientY } : null;
}

/** A la izquierda, la foto siguiente; a la derecha, la anterior. Lo vertical lo desplaza el navegador. */
function terminarDeslizamiento(e) {
  if (deslizamiento?.id !== e.pointerId) return;
  const dx = e.clientX - deslizamiento.x;
  const dy = e.clientY - deslizamiento.y;
  deslizamiento = null;
  if (Math.abs(dx) >= DESLIZAR_MIN_PX && Math.abs(dx) > Math.abs(dy) * 1.5) moverGaleria(dx < 0 ? 1 : -1);
}

let cambioFoto = 0;

/**
 * Desvanecimiento cruzado (RF-18 CA6): la foto nueva se carga en una capa oculta y, ya decodificada,
 * aparece mientras la anterior se desvanece. Un cambio posterior descarta al que aún no terminó.
 */
async function fundirFoto(html) {
  const cambio = ++cambioFoto;
  const marco = $("galeria-foto");
  // Se parte de la capa que más se ve: a mitad de un fundido, quitarla dejaría ver el fondo.
  const opacidad = (capa) => Number(getComputedStyle(capa).opacity);
  const [anterior, ...sobrantes] = [...marco.children].sort((a, b) => opacidad(b) - opacidad(a));
  for (const capa of sobrantes) capa.remove();
  anterior.classList.remove("foto-saliente");
  const entrante = document.createElement("div");
  entrante.className = "foto-capa foto-entrante";
  entrante.innerHTML = html;
  marco.append(entrante);
  // Si no carga, el listener "error" de comun.js pone el placeholder dentro de la capa.
  await entrante.querySelector("img")?.decode().catch(() => {});
  if (cambio !== cambioFoto || !entrante.isConnected) return;
  getComputedStyle(entrante).opacity; // fija el punto de partida (0) antes de la transición
  entrante.classList.remove("foto-entrante");
  anterior.classList.add("foto-saliente");
  // Sin transición (movimiento reducido) no hay animaciones y la anterior se quita enseguida.
  await Promise.allSettled(anterior.getAnimations().map((a) => a.finished));
  // Otro cambio puede haber recuperado esta capa (su transición se cancela): entonces no se quita.
  if (cambio === cambioFoto) anterior.remove();
}

/** Descarga las demás fotos al abrir el detalle, para que el cambio con las flechas no parpadee. */
function precargarFotos(p) {
  for (const foto of (p.imagenes ?? []).slice(1)) {
    const img = new Image();
    img.src = foto.url;
  }
}

/** El resumen es la primera línea de la descripción; el resto, la descripción completa (RF-35). */
function partirDescripcion(texto) {
  const [resumen, ...resto] = texto.trim().split(/\r\n|\r|\n/);
  return { resumen: resumen.trim(), completa: resto.join("\n").replace(/^\s*\n/, "") };
}

/** Lo marcado con data-dato se puede poner al día sin repintar la ficha (actualizarDetalle). */
function renderDetalle(destino = $("detalle-contenido")) {
  const p = productoEnDetalle;
  const { resumen, completa } = partirDescripcion(p.descripcion);
  const agotado = p.stock <= 0;
  const whatsapp = urlWhatsappProducto(p);
  const recuperable = usaV1 && intentos.directaGuardada(p.id);
  const pedido = estado.confirmaciones[p.id]; // de «Comprar ahora»; también se ve si se agotó
  const pie = htmlPie(estado.configuracion); // el detalle tapa la tienda: lleva su propio pie (RF-24)
  destino.innerHTML = `
    <div class="sticky top-0 z-10 h-0">
      <button type="button" data-cerrar-detalle aria-label="Cerrar detalle" class="btn-icono cerrar-flotante absolute right-3 top-3 size-11">
        <svg class="size-5" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><path d="M6.28 5.22a.75.75 0 0 0-1.06 1.06L8.94 10l-3.72 3.72a.75.75 0 1 0 1.06 1.06L10 11.06l3.72 3.72a.75.75 0 1 0 1.06-1.06L11.06 10l3.72-3.72a.75.75 0 0 0-1.06-1.06L10 8.94 6.28 5.22Z"/></svg>
      </button>
    </div>
    <div class="grid sm:grid-cols-2 sm:items-center">
      <div class="galeria sm:m-5 sm:mr-0">
        <div id="galeria-foto" class="imagen-producto sm:rounded-[10px]">
          <div class="foto-capa">${fotoDetalleHTML()}</div>
        </div>
        ${htmlControlesGaleria()}
      </div>
      <div class="columna-ficha flex flex-col gap-3 p-5 sm:p-6 sm:pt-14">
        <p data-dato="categoria" class="meta text-xs">${escaparHTML(p.categoria)}</p>
        <h2 id="detalle-nombre" data-dato="nombre" class="text-2xl font-bold leading-tight">${escaparHTML(p.nombre)}</h2>
        <p data-dato="descripcion" class="meta text-sm">${escaparHTML(resumen)}</p>
        <div class="barra-compra">
          <div class="barra-precio sm:pt-2">
            <div>
              <p data-dato="precio" class="precio text-2xl">${cop(p.precio)}</p>
              <p data-en-carrito class="meta num text-xs" hidden></p>
            </div>
          </div>
          <div class="barra-botones">
            <button type="button" data-dato="comprar" data-comprar-ahora ${agotado ? "disabled" : ""} class="btn btn-primario btn-lg">Comprar ahora</button>
            <button type="button" data-dato="agregar" data-agregar-detalle ${agotado ? "disabled" : ""} class="btn btn-suave btn-lg">
              ${agotado ? "Agotado" : `${SVG_CARRITO}Agregar al carrito`}
            </button>
          </div>
        </div>
        <div class="ficha-stock">
          <p data-dato="stock" class="stock mt-1 ${agotado ? "agotado" : "disponible"}">
            ${agotado ? "Agotado" : textoStock(p)}
          </p>
        </div>
        <div class="acciones-ficha">
          <a data-dato="whatsapp" href="${escaparHTML(whatsapp)}" target="_blank" rel="noopener" class="btn btn-secundario">
            ${SVG_WHATSAPP}<span>Preguntar por WhatsApp</span>
          </a>
          <button type="button" data-compartir class="btn btn-secundario">${SVG_COMPARTIR}Compartir</button>
        </div>
        <button type="button" data-dato="pedido" data-ver-pedido ${pedido || recuperable ? "" : "hidden"} class="enlace cursor-pointer text-sm">${pedido ? `Ver pedido #${pedido.id}` : recuperable ? "Recuperar pedido" : ""}</button>
        <button type="button" data-ver-carrito class="enlace cursor-pointer text-sm">Ver carrito</button>
      </div>
    </div>
    <section data-dato="completa" class="ficha-completa" aria-labelledby="detalle-completa" ${completa ? "" : "hidden"}>${completa && `
      <h3 id="detalle-completa" class="text-base font-bold">Descripción del producto</h3>
      <p class="meta mt-2 whitespace-pre-line text-sm">${escaparHTML(completa)}</p>`}
    </section>
    <footer data-dato="pie" class="pie pie-detalle">
      ${pie && `<div class="pie-grupos">${pie}</div>`}
      ${document.querySelector("#pie .pie-legal").outerHTML}
    </footer>`;
  if (usaV1 && intentos.enPausa) {
    const boton = destino.querySelector('[data-dato="comprar"]');
    boton.disabled = true;
    boton.textContent = "Pedidos en pausa";
  }
  pintarEnCarrito(destino);
  if (destino === $("detalle-contenido")) medirBarra();
}

// El alto de la barra fija (cambia con «N en el carrito» o la letra grande) es lo que la ficha deja libre abajo.
const observadorBarra = new ResizeObserver(([{ target }]) => {
  $("detalle-contenido").style.setProperty("--alto-barra", `${target.offsetHeight}px`);
});

function medirBarra() {
  observadorBarra.disconnect();
  observadorBarra.observe($("detalle-contenido").querySelector(".barra-compra"));
}

let fichaPreparada = false;

/**
 * Pinta una vez la ficha, oculta y sin foto, con el primer catálogo: Tailwind crea los estilos al ver las
 * clases, y si lo hiciera al abrirla, la primera apertura saldría tarde y con la ficha a medio maquetar.
 */
function prepararFicha() {
  if (fichaPreparada || productoEnDetalle || !estado.productos.length) return;
  fichaPreparada = true;
  // Con dos líneas, para que la sección «Descripción del producto» también se pinte (RF-35).
  productoEnDetalle = { ...estado.productos[0], descripcion: "a\nb", imagen_url: "", imagenes: [] };
  renderDetalle();
  productoEnDetalle = null;
}

/** En el celular abre el menú nativo de compartir; si no existe, copia el enlace. */
async function compartirProducto() {
  const p = productoEnDetalle;
  const url = urlProducto(p.id);
  if (navigator.share) {
    try {
      await navigator.share({ title: p.nombre, text: `${p.nombre} · ${cop(p.precio)}`, url });
    } catch (err) {
      if (err.name !== "AbortError") mostrarToast(`No se pudo compartir: ${err.message}`, "error");
    }
    return;
  }
  try {
    await navigator.clipboard.writeText(url);
    mostrarToast("Enlace del producto copiado");
  } catch {
    window.prompt("Copia el enlace del producto:", url);
  }
}

// ---------- Pedido ----------

/** Guarda la confirmación del carrito o de una compra directa (el id del producto), o la descarta (null). */
function ponerConfirmacion(cual, pedido) {
  estado.confirmaciones[cual] = pedido;
  pintarConfirmacion();
}

/**
 * Pedido guardado (RF-9 CA4), en lugar de la lista y el formulario. renderCarrito no lo toca. Vive solo en
 * la página: no se guarda en localStorage ni sessionStorage, porque whatsapp_url contiene el nombre y el
 * teléfono del cliente.
 */
function pintarConfirmacion() {
  const directa = estado.panelDirecta;
  const pedido = directa && estado.directa ? null :
    estado.consultaDirecta ?? estado.confirmaciones[directa ? estado.idDirecta : "carrito"];
  $("confirmacion").classList.toggle("hidden", !pedido);
  $("items-carrito").classList.toggle("hidden", Boolean(pedido));
  $("form-pedido").classList.toggle("hidden", Boolean(pedido));
  if (!pedido) {
    $("confirmacion-titulo").textContent = "";
    $("confirmacion-whatsapp").removeAttribute("href"); // lleva el nombre y el teléfono
    return;
  }
  $("confirmacion-titulo").textContent = `Pedido #${pedido.id} guardado`;
  $("confirmacion-items").innerHTML = pedido.items.map((i) => `
    <li class="flex justify-between gap-3 py-2 text-sm">
      <span class="min-w-0">${escaparHTML(i.nombre)}</span>
      <span class="num shrink-0 font-semibold">× ${i.cantidad}</span>
    </li>`).join("");
  $("confirmacion-total").textContent = cop(pedido.total);
  $("confirmacion-whatsapp").href = pedido.whatsapp_url;
  if (usaV1) $("confirmacion-whatsapp").textContent = intentos.destino(pedido);
  const enFicha = directa && productoEnDetalle?.id === estado.idDirecta; // sin la ficha no se sabe qué queda
  $("confirmacion-otra").classList.toggle("hidden", !enFicha || productoEnDetalle.stock <= 0 || (usaV1 && intentos.enPausa));
}

function mostrarConfirmacion(pedido, directa, anterior = false) {
  // Consultar una compra anterior solo cambia el panel actual.
  if (!anterior) ponerConfirmacion(directa ? estado.idDirecta : "carrito", pedido);
  if (directa && productoEnDetalle) actualizarDetalle(productoEnDetalle); // «Ver pedido #N»
  mostrarEnPanel(directa, anterior ? pedido : null); // con la compra directa en camino pudo abrirse el carrito
  abrirCarrito(true); // pudo cerrarse mientras se guardaba el pedido
  $("confirmacion-titulo").focus({ preventScroll: true }); // el botón que tenía el foco ya no se ve
}

/** Quita del carrito solo lo enviado: lo agregado con el pedido en camino se conserva (RF-9 CA8). */
function quitarEnviado(items) {
  for (const { producto_id, cantidad } of items) {
    const item = estado.carrito[producto_id];
    if (!item) continue;
    item.cantidad -= cantidad;
    if (item.cantidad <= 0) delete estado.carrito[producto_id];
  }
  guardarCarrito();
}

/** El catálogo a la vista y, aparte, el completo: un filtro dejaría sin ajustar parte del carrito. */
function refrescarTrasPedido() {
  cargarProductos();
  pedirProductos("").then((productos) => {
    sincronizarCarrito(productos, true);
    // La ficha sigue abierta detrás de la compra directa: si no, ofrecería el stock de antes.
    const enFicha = productos.find((p) => p.id === productoEnDetalle?.id);
    if (enFicha) actualizarDetalle(enFicha);
    pintarConfirmacion(); // si se agotó, sin «Comprar otra vez»
  }).catch(() => {});
}

/** Pide lo que muestra el panel: el carrito o la compra directa. */
async function finalizarPedido(evento) {
  evento.preventDefault();
  if (estado.enviando) return; // antes de window.open: un segundo intento tampoco abre otra pestaña
  const form = evento.target;
  const error = $("error-pedido");
  error.classList.add("hidden");

  const directa = estado.panelDirecta;
  const pedidos = itemsPanel().filter((i) => i.cantidad > 0);
  const items = pedidos.map((i) => ({ producto_id: i.id, cantidad: i.cantidad }));
  if (!items.length) return;
  if (!form.reportValidity()) return;

  // Se abre la pestaña antes del fetch para que el navegador no la bloquee como popup. Si aun así la
  // bloquea (null), la tienda no navega: el cliente usa el enlace de la confirmación.
  if (usaV1) return intentos.enviar(form, items, directa);
  const ventana = window.open("", "_blank");
  estado.enviando = Object.fromEntries(pedidos.map((i) => [i.id, { cantidad: i.cantidad, stock: i.stock }]));
  renderCarrito();

  try {
    const pedido = await api("/api/pedidos", {
      method: "POST",
      body: JSON.stringify({
        cliente: form.cliente.value,
        telefono: form.telefono.value,
        autoriza_datos: form.autoriza_datos.checked,
        items,
      }),
    });
    if (ventana) ventana.location.href = pedido.whatsapp_url;

    if (directa) estado.directa = null;
    else quitarEnviado(items);
    form.reset();
    mostrarConfirmacion(pedido, directa);
  } catch (err) {
    ventana?.close();
    mostrarEnPanel(directa);
    error.textContent = err.message;
    error.classList.remove("hidden");
    abrirCarrito(true); // pudo cerrarse mientras tanto, y el error quedaría oculto dentro
    form.scrollTop = form.scrollHeight; // en pantallas bajas el formulario se desplaza; el error va al final
  } finally {
    estado.enviando = null;
    renderCarrito();
    refrescarTrasPedido();
  }
}

// ---------- Eventos ----------

let temporizadorBusqueda;
$("buscador").addEventListener("input", (e) => {
  clearTimeout(temporizadorBusqueda);
  temporizadorBusqueda = setTimeout(() => {
    estado.busqueda = e.target.value.trim();
    cargarProductos();
  }, 200);
});

$("categorias").addEventListener("click", (e) => {
  const chip = e.target.closest("[data-categoria]");
  if (!chip) return;
  estado.categoria = chip.dataset.categoria;
  marcarCategoriaActiva();
  cargarProductos();
});

$("reintentar").addEventListener("click", () => {
  $("estado").textContent = "Cargando…"; // si vuelve a fallar, el aviso cambia y se anuncia de nuevo
  if (!estado.configuracion) cargarConfiguracion().catch(() => {});
  cargarProductos();
});

$("ver-todos").addEventListener("click", () => {
  clearTimeout(temporizadorBusqueda);
  $("buscador").value = "";
  estado.busqueda = "";
  estado.categoria = "";
  marcarCategoriaActiva();
  cargarProductos();
});

$("catalogo").addEventListener("click", (e) => {
  const enlace = e.target.closest("[data-detalle]");
  // Ctrl/Cmd/Shift + clic abren /producto/<id> en otra pestaña, como un enlace normal.
  if (enlace && e.button === 0 && !e.ctrlKey && !e.metaKey && !e.shiftKey) {
    e.preventDefault();
    abrirDetalle(Number(enlace.dataset.detalle), true);
    return;
  }
  const boton = e.target.closest("[data-agregar]");
  if (!boton) return;
  const producto = estado.productos.find((p) => p.id === Number(boton.dataset.agregar));
  if (producto) agregarAlCarrito(producto);
});

$("items-carrito").addEventListener("click", (e) => {
  const boton = e.target.closest("[data-accion]");
  if (!boton) return;
  cambiarCantidad(boton.dataset.id, boton.dataset.accion === "sumar" ? 1 : -1);
});

$("abrir-carrito").addEventListener("click", () => {
  mostrarEnPanel(false);
  abrirCarrito(true);
});
$("cerrar-carrito").addEventListener("click", () => abrirCarrito(false));
$("overlay").addEventListener("click", () => abrirCarrito(false));
document.addEventListener("keydown", (e) => {
  const carritoAbierto = panelAbierto();
  // Flechas del teclado: galería del detalle (RF-18 CA5), salvo escribiendo o con el carrito abierto.
  const paso = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
  if (paso) {
    const escribiendo = e.target instanceof Element && e.target.closest("input, textarea, select, [contenteditable]");
    if (!detalleAbierto() || carritoAbierto || escribiendo || fotosDetalle().length < 2) return;
    e.preventDefault();
    moverGaleria(paso);
    return;
  }
  if (e.key !== "Escape") return;
  if (!carritoAbierto && detalleAbierto()) cerrarDetalle();
  else abrirCarrito(false);
});
$("form-pedido").addEventListener("submit", finalizarPedido);
$("confirmacion-seguir").addEventListener("click", () => {
  if (!estado.panelDirecta) ponerConfirmacion("carrito", null); // la directa se conserva
  abrirCarrito(false);
  if (!detalleAbierto()) $("abrir-carrito").focus(); // con la ficha detrás, el foco ya volvió a ella
});

$("confirmacion-otra").addEventListener("click", () => {
  if (productoEnDetalle) comprarAhora(productoEnDetalle, true);
});

$("detalle").addEventListener("click", (e) => {
  // El segundo clic de un doble clic sobre la tarjeta cae en el fondo: no cierra lo recién abierto.
  const fondo = e.target === e.currentTarget && e.detail < 2;
  if (fondo || e.target.closest("[data-cerrar-detalle]")) return cerrarDetalle();
  if (!productoEnDetalle) return; // se está cerrando
  const flecha = e.target.closest("[data-galeria]");
  if (flecha) return moverGaleria(Number(flecha.dataset.galeria));
  if (e.target.closest("[data-comprar-ahora], [data-ver-pedido]")) return comprarAhora(productoEnDetalle);
  if (e.target.closest("[data-agregar-detalle]")) return agregarAlCarrito(productoEnDetalle);
  if (e.target.closest("[data-compartir]")) return compartirProducto();
  if (e.target.closest("[data-ver-carrito]")) {
    mostrarEnPanel(false);
    abrirCarrito(true); // antes de cerrar: con el carrito abierto, el cierre no anima la foto sobre él
    cerrarDetalle();
  }
});

$("detalle").addEventListener("pointerdown", empezarDeslizamiento);
$("detalle").addEventListener("pointerup", terminarDeslizamiento);
$("detalle").addEventListener("pointercancel", () => { deslizamiento = null; });
// Con la página ampliada, la foto vuelve a dejar moverla hacia los lados.
window.visualViewport?.addEventListener("resize", () => {
  document.documentElement.toggleAttribute("data-ampliada", ampliada());
});
enCelular.addEventListener("change", () => pintarEnCarrito());

// "Atrás" y "Adelante" abren o cierran el detalle según la URL.
window.addEventListener("popstate", (e) => {
  volviendo = false;
  const id = idProductoEnRuta();
  const animar = !e.hasUAVisualTransition; // el gesto de "Atrás" del navegador ya trae la suya
  if (id !== null) abrirDetalle(id, false, animar);
  else ocultarDetalle(animar);
});

if (usaV1) intentos.iniciar();
renderCarrito();
cargarConfiguracion().catch(() => {});
if (!usaV1) cargarProductos();
if (idProductoEnRuta() !== null) abrirDetalle(idProductoEnRuta(), false, false); // entrada directa
