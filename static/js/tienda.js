"use strict";

const CLAVE_CARRITO = "acuarios.carrito";

const estado = {
  categoria: "",
  busqueda: "",
  productos: [],
  cargado: false, // ya llegó algún listado: hasta entonces se ven tarjetas vacías (RF-31 CA1)
  categorias: null, // nombres, de /api/categorias
  conProductos: null, // nombres con algún producto, de la primera carga completa (RF-31 CA3)
  // id -> { id, nombre, precio, stock, imagen_url, cantidad }
  carrito: cargarCarrito(),
  whatsapp: "", // número de la tienda (RF-14), solo dígitos; vacío si no está configurado
  configuracion: null, // respuesta de /api/configuracion, para el pie de página (RF-24)
};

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
  const item = estado.carrito[producto.id];
  const actual = item?.cantidad ?? 0;
  if (actual >= producto.stock) {
    mostrarToast(`Solo hay ${producto.stock} unidades de ${producto.nombre}`, "error");
    return;
  }
  estado.carrito[producto.id] = { ...producto, cantidad: actual + 1 };
  verConfirmacion(false); // empieza otro pedido
  guardarCarrito();
  mostrarToast(`${producto.nombre} agregado al carrito`);
}

function cambiarCantidad(id, delta) {
  const item = estado.carrito[id];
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
 */
function sincronizarCarrito(productos, catalogoCompleto) {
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

function renderCarrito() {
  const items = itemsCarrito();
  const unidades = items.reduce((n, i) => n + i.cantidad, 0);
  const subtotal = items.reduce((s, i) => s + i.precio * i.cantidad, 0);

  $("contador-carrito").textContent = unidades;
  $("subtotal").textContent = cop(subtotal);
  $("btn-finalizar").disabled = items.length === 0;
  pintarInsignias();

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
        <div class="mt-2 flex items-center justify-between gap-2">
          <div class="cantidad">
            <button type="button" data-accion="restar" data-id="${i.id}" aria-label="Restar una unidad">−</button>
            <span>${i.cantidad}</span>
            <button type="button" data-accion="sumar" data-id="${i.id}" aria-label="Sumar una unidad"
              ${i.cantidad >= i.stock ? "disabled" : ""}>+</button>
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

function abrirCarrito(abrir) {
  $("carrito").classList.toggle("translate-x-full", !abrir);
  $("carrito").setAttribute("aria-hidden", String(!abrir));
  $("overlay").classList.toggle("opacity-0", !abrir);
  $("overlay").classList.toggle("pointer-events-none", !abrir);
  actualizarBloqueoFondo();
}

/** El catálogo no se desplaza con el carrito o el detalle abiertos (RF-21). Solo en <html>: bloquear
    también body rompería el encabezado sticky. */
function actualizarBloqueoFondo() {
  const carritoAbierto = !$("carrito").classList.contains("translate-x-full");
  document.documentElement.classList.toggle("overflow-hidden", carritoAbierto || detalleAbierto());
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
  if (!completa && !estado.conProductos && !completasEnCurso) pedirProductos("").catch(() => {});
  // Al filtrar o buscar se conserva lo que ya se ve hasta que llegue lo nuevo (RF-31 CA1).
  if (!estado.cargado) $("catalogo").innerHTML = HTML_ESQUELETO.repeat(8);
  try {
    const productos = await pedirProductos(consulta);
    if (id !== peticionActual) return; // llegó una respuesta más nueva
    estado.productos = productos;
    estado.cargado = true;
    sincronizarCarrito(productos, completa);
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
        <p class="descripcion-tarjeta mt-1">${escaparHTML(p.descripcion)}</p>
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

const DURACION_MS = 240; // nominal: con el arranque y el último cuadro no pasa de 300
const CURVA = "cubic-bezier(.2, 0, 0, 1)";
const LIMITE_TRANSICION_MS = 80; // si el navegador tarda más en empezar, se abre o cierra sin animar
let transicion = null; // la que está en curso
let movimientos = []; // uno por pieza (moverPiezas)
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

/** Los nombres partidos en trozos vuelven a ser un solo texto. */
function unirNombres() {
  for (const nombre of document.querySelectorAll("[data-partido]")) {
    nombre.textContent = nombre.textContent;
    delete nombre.dataset.partido;
  }
}

/** Aplica el cambio pendiente y salta la animación: lo último que se pidió manda. */
function terminarTransicion() {
  cambioPendiente?.();
  transicion?.skipTransition();
  transicion = null;
  for (const movimiento of movimientos) movimiento.cancel();
  movimientos = [];
  quitarNombres();
  unirNombres();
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
  const aplicar = () => {
    if (cambioPendiente !== aplicar) return; // ya se aplicó
    cambioPendiente = null;
    clearTimeout(limite);
    return cambiar(true);
  };
  cambioPendiente = aplicar;
  const actual = document.startViewTransition(aplicar);
  transicion = actual;
  // Si la transición no arranca a tiempo, se abre o cierra ya, sin animar.
  limite = setTimeout(() => {
    aplicar();
    actual.skipTransition();
  }, LIMITE_TRANSICION_MS);
  actual.ready.catch(() => {}); // se rechaza al saltarla
  actual.finished.finally(() => {
    if (transicion === actual) terminarTransicion();
  });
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
 * Parte los dos nombres en los mismos trozos: palabras seguidas que van en una sola línea tanto en la
 * tarjeta como en la ficha. Cada trozo viaja por su cuenta y no se ve doble ni se corta distinto.
 */
function partirNombres(tarjeta) {
  const nombres = [tarjeta.querySelector(".nombre-producto"), $("detalle-nombre")];
  const texto = nombres[0].textContent;
  const trozos = [];
  if (nombres[1].textContent === texto) { // el catálogo puede tener un nombre anterior
    const rango = document.createRange();
    const lineas = nombres.map((nombre) => nombre.firstChild);
    let ultima;
    // También tras guiones y barras, donde el navegador puede cortar.
    for (const { index, 0: palabra } of texto.matchAll(/[^\s\-‐–—/]+[\-‐–—/]*|[\-‐–—/]+/g)) {
      const linea = lineas.map((nodo) => {
        rango.setStart(nodo, index);
        rango.setEnd(nodo, index + palabra.length);
        // Si empieza línea sin espacio antes, el rango trae también un rectángulo vacío de la línea anterior.
        return Math.round([...rango.getClientRects()].find(({ width }) => width)?.top ?? 0);
      }).join();
      if (linea === ultima) trozos.at(-1).fin = index + palabra.length;
      else trozos.push({ inicio: index, fin: index + palabra.length });
      ultima = linea;
    }
  }
  for (const nombre of nombres) {
    nombre.dataset.partido = "";
    if (!trozos.length) continue;
    let hasta = 0;
    nombre.innerHTML = trozos.map(({ inicio, fin }) => {
      const antes = texto.slice(hasta, inicio);
      hasta = fin;
      return `${escaparHTML(antes)}<span>${escaparHTML(texto.slice(inicio, fin))}</span>`;
    }).join("") + escaparHTML(texto.slice(hasta));
  }
}

/** Lo que viaja, por el nombre que comparten la tarjeta y la ficha. La caja va debajo de lo demás. */
function piezasDeTarjeta(tarjeta) {
  const pieza = (selector) => tarjeta.querySelector(selector);
  const titulo = pieza("h3");
  const trozos = [...pieza(".nombre-producto").children];
  const fin = titulo.getBoundingClientRect().bottom - 2; // lo que sigue lo oculta el line-clamp
  return {
    "ficha-caja": tarjeta,
    "foto-fondo": pieza(".imagen-producto"),
    "foto-producto": pieza(".imagen-producto :is(img, svg)"),
    "texto-categoria": pieza(".meta"),
    "texto-descripcion": pieza(".descripcion-tarjeta"),
    "texto-precio": pieza(".precio"),
    "texto-stock": pieza(".stock"),
    ...Object.fromEntries(trozos.map((trozo, i) =>
      [`nombre-${i}`, trozo.getBoundingClientRect().top < fin ? trozo : null])),
    "tarjeta-boton": pieza("[data-agregar]"),
  };
}

function piezasDeFicha() {
  const pieza = (selector) => $("detalle-contenido").querySelector(selector);
  return {
    "ficha-caja": $("detalle-contenido"),
    "foto-fondo": $("galeria-foto"),
    "foto-producto": pieza("#galeria-foto > :last-child :is(img, svg)"),
    "texto-categoria": pieza('[data-dato="categoria"]'),
    "texto-descripcion": pieza('[data-dato="descripcion"]'),
    "texto-precio": pieza('[data-dato="precio"]'),
    "texto-stock": pieza('[data-dato="stock"]'),
    ...Object.fromEntries([...$("detalle-nombre").children].map((trozo, i) => [`nombre-${i}`, trozo])),
    "ficha-anterior": pieza('[data-galeria="-1"]'),
    "ficha-siguiente": pieza('[data-galeria="1"]'),
    "ficha-indicador": $("galeria-indicador"),
    "ficha-cerrar": pieza("[data-cerrar-detalle]"),
  };
}

/** Nombra las piezas y devuelve dónde está cada una y qué parte de la caja se ve, entre `techo` y `piso`. */
function marcarPiezas(piezas, techo = -Infinity) {
  const visibles = Object.entries(piezas).filter(([, elemento]) => {
    const tramos = [...(elemento?.getClientRects() ?? [])];
    return tramos.length && tramos.every(({ top }) => top === tramos[0].top); // en dos líneas no se puede animar
  });
  const cajas = new Map(visibles.map(([nombre, elemento]) => [nombre, elemento.getBoundingClientRect()]));
  for (const [nombre, elemento] of visibles) nombrar(elemento, nombre);
  const caja = cajas.get("ficha-caja");
  return {
    cajas,
    techo: Math.max(techo, caja.top),
    piso: caja.bottom,
    esquinas: parseFloat(getComputedStyle(piezas["ficha-caja"]).borderTopLeftRadius),
  };
}

function marcarTarjeta(tarjeta) {
  return marcarPiezas(piezasDeTarjeta(tarjeta), bordeEncabezado());
}

function marcarFicha() {
  return marcarPiezas(piezasDeFicha());
}

// Lo que solo está en un extremo se mueve pegado a un punto (0 a 1, de izquierda a derecha y de arriba
// abajo) de algo que sí viaja: así no sale de la caja.
const ANCLAS = {
  "tarjeta-boton": ["foto-fondo", 1, 1],
  "ficha-anterior": ["foto-fondo", 0, 0.5],
  "ficha-siguiente": ["foto-fondo", 1, 0.5],
  "ficha-indicador": ["foto-fondo", 0.5, 1],
  "ficha-cerrar": ["ficha-caja", 1, 0],
};

/** Valor en `p` (0 a 1) de una línea quebrada [[p, valor], …]; en un salto, `despues` elige el lado. */
function valorEn(linea, p, despues = false) {
  let i = linea.findIndex(([q]) => q >= p);
  if (despues) while (linea[i + 1]?.[0] === p) i++;
  const [q1, v1] = linea[i];
  if (q1 === p || !i) return v1;
  const [q0, v0] = linea[i - 1];
  return v0 + (v1 - v0) * (p - q0) / (q1 - q0);
}

const LADOS = ["left", "top", "width", "height"];

/**
 * Mueve todas las piezas. Cada una lleva una sola animación, y todas van por el hilo principal: si unas
 * fueran por el compositor, en un equipo cargado se separarían de la caja (la X llegaba a salirse).
 */
function moverPiezas(desde, hasta) {
  const extremos = [desde, hasta];
  const [tarjeta, ficha] = fichaAbierta ? extremos : [hasta, desde];
  const nombres = [...new Set([...desde.cajas.keys(), ...hasta.cajas.keys()])];
  const propias = new Map(nombres.map((nombre) => [nombre, hasta.cajas.get(nombre) ?? desde.cajas.get(nombre)]));
  const soloFicha = colocarSinPareja(nombres, tarjeta, ficha);
  const desvios = desviarTextos(nombres, tarjeta, ficha, soloFicha);
  for (const nombre of nombres) {
    const cajas = extremos.map((e) => e.cajas.get(nombre));
    const { x = [], y = [], opacidad } = desvios.get(nombre) ?? {};
    const lineas = [...x, ...y, ...(opacidad ? [opacidad] : [])];
    const tapada = cajas.some((caja, i) => caja.top < extremos[i].techo - 0.5 || caja.top + caja.height > extremos[i].piso + 0.5);
    const propia = propias.get(nombre);
    const cuadros = [];
    for (const p of [...new Set([0, 1, ...lineas.flat().map(([q]) => q)])].sort((q, r) => q - r)) {
      const salta = lineas.some((linea) => linea.filter(([q]) => q === p).length > 1);
      for (const despues of salta ? [false, true] : [false]) {
        const entre = (inicio, fin) => inicio + (fin - inicio) * p;
        const [left, top, width, height] = LADOS.map((lado) => entre(cajas[0][lado], cajas[1][lado]));
        const dx = left - propia.left + x.reduce((suma, linea) => suma + valorEn(linea, p, despues), 0);
        const dy = top - propia.top + y.reduce((suma, linea) => suma + valorEn(linea, p, despues), 0);
        // outline-offset no se ve: es lo que obliga a que esta animación vaya por el hilo principal.
        const cuadro = { offset: p, outlineOffset: `${p}px` };
        // Sin último cuadro si termina en su sitio: así sigue a lo que cambie entretanto (un precio nuevo).
        if (p < 1 || propia !== cajas[1]) {
          cuadro.translate = `${dx}px ${dy}px`;
          if (cajas[0].width !== cajas[1].width || cajas[0].height !== cajas[1].height) {
            Object.assign(cuadro, { width: `${width}px`, height: `${height}px` });
          }
        }
        if (opacidad) cuadro.opacity = valorEn(opacidad, p, despues);
        if (tapada) {
          const arriba = entre(desde.techo, hasta.techo) - propia.top - dy;
          const abajo = propia.top + dy + height - entre(desde.piso, hasta.piso);
          cuadro.clipPath = `inset(${arriba}px -40px ${abajo - (nombre === "ficha-caja" ? 40 : 0)}px)`; // 40: la sombra
        }
        if (nombre === "ficha-caja") cuadro.borderRadius = `${entre(desde.esquinas, hasta.esquinas)}px`;
        cuadros.push(cuadro);
      }
    }
    // Se cancela al terminar, o contaría en la siguiente transición.
    movimientos.push(document.documentElement.animate(cuadros, {
      duration: DURACION_MS, easing: CURVA, fill: "both", pseudoElement: `::view-transition-group(${nombre})`,
    }));
  }
}

/**
 * Da sitio en el otro extremo a lo que solo está en uno. Los trozos del nombre que la tarjeta no muestra,
 * porque no caben en sus dos líneas, van respecto al primero y a la escala de su letra. Los devuelve.
 */
function colocarSinPareja(nombres, tarjeta, ficha) {
  const soloFicha = new Set();
  const [primero, destino] = [ficha.cajas.get("nombre-0"), tarjeta.cajas.get("nombre-0")];
  for (const nombre of nombres) {
    if (tarjeta.cajas.has(nombre) && ficha.cajas.has(nombre)) continue;
    const [con, sin] = tarjeta.cajas.has(nombre) ? [tarjeta, ficha] : [ficha, tarjeta];
    const { left, top, width, height } = con.cajas.get(nombre);
    if (nombre.startsWith("nombre-") && con === ficha && primero && destino) {
      const escala = destino.height / primero.height;
      tarjeta.cajas.set(nombre, {
        left: destino.left + (left - primero.left) * escala,
        top: destino.top + (top - primero.top) * escala,
        width: width * escala,
        height: height * escala,
      });
      soloFicha.add(nombre);
      continue;
    }
    const [ancla, x, y] = ANCLAS[nombre] ?? ["ficha-caja", 0, 0];
    const [desde, hasta] = [con, sin].map((e) => {
      const caja = e.cajas.get(ancla) ?? e.cajas.get("ficha-caja");
      // La X va en la esquina que se ve, aunque el encabezado tape la de la tarjeta.
      return [caja.left + x * caja.width, Math.max(caja.top + y * caja.height, nombre === "ficha-cerrar" ? e.techo : -Infinity)];
    });
    sin.cajas.set(nombre, { left: left + hasta[0] - desde[0], top: top + hasta[1] - desde[1], width, height });
  }
  return soloFicha;
}

/** Desvíos de la línea recta para que los textos no se crucen entre sí ni con la foto: { x, y, opacidad }. */
function desviarTextos(nombres, tarjeta, ficha, soloFicha) {
  const desvios = new Map();
  const [desde, hasta] = fichaAbierta ? [tarjeta, ficha] : [ficha, tarjeta];
  const trozos = nombres.filter((nombre) => nombre.startsWith("nombre-") && tarjeta.cajas.has("nombre-0"));
  for (const nombre of soloFicha) {
    // Solo se ven con la ficha casi a su tamaño: antes no caben.
    desvios.set(nombre, { x: [], y: [], opacidad: fichaAbierta ? [[0, 0], [0.85, 0], [0.97, 1], [1, 1]] : [[0, 1], [0.1, 0], [1, 0]] });
  }

  // Desde el primer trozo que cambia de línea, se cruzarían: se van de su sitio y aparecen en el otro.
  let cambia = false;
  const salto = 0.45;
  for (const nombre of trozos.slice(1).filter((trozo) => !soloFicha.has(trozo))) {
    const cajas = [desde, hasta].map((e) => e.cajas.get(nombre));
    const altos = cajas.map(({ height }) => height);
    // Distancia al primer trozo, en cada extremo.
    const [x, y] = ["left", "top"].map((lado) => [desde, hasta].map((e, i) => cajas[i][lado] - e.cajas.get("nombre-0")[lado]));
    cambia ||= Math.abs(y[1] - y[0]) > altos[0] / 2;
    if (!cambia) continue;
    // Conserva la distancia del extremo en que está, a la escala que la letra tiene en ese momento.
    const enSalto = ([antes, despues]) => antes * (1 - salto) + despues * salto;
    const linea = (d) => [[0, 0], ...[0, 1].map((i) => [salto, d[i] * enSalto(altos) / altos[i] - enSalto(d)]), [1, 0]];
    desvios.set(nombre, { x: [linea(x)], y: [linea(y)], opacidad: [[0, 1], [0.3, 0], [0.6, 0], [0.9, 1], [1, 1]] });
  }

  // Con la foto a la izquierda (escritorio), los textos salen de debajo de ella antes de subir.
  const textos = [...trozos, ...nombres.filter((nombre) => nombre.startsWith("texto-"))];
  const [foto, categoria, stock] = ["foto-fondo", "texto-categoria", "texto-stock"].map((nombre) => ficha.cajas.get(nombre));
  if (!foto || !categoria || !stock || !trozos.length || categoria.left < foto.left + foto.width) return desvios;
  const en = (nombre, lado, p) => tarjeta.cajas.get(nombre)[lado] * (1 - p) + ficha.cajas.get(nombre)[lado] * p;
  const borde = (nombre, lado, tamano, p) => en(nombre, lado, p) + en(nombre, tamano, p);
  // Un trozo puede estar en el sitio que tiene en la tarjeta o en el de la ficha: cuenta el más ancho.
  const finTrozo = (nombre, p) => en("nombre-0", "left", p) + en(nombre, "width", p) + Math.max(...[tarjeta, ficha].map(({ cajas }) =>
    (cajas.get(nombre).left - cajas.get("nombre-0").left) * en(nombre, "height", p) / cajas.get(nombre).height));
  // Suben cuando ya caben a la derecha de la foto; con un nombre largo, algo más tarde.
  let p;
  let x;
  for (p of [0.6, 0.7, 0.8]) {
    const visibles = trozos.filter((trozo) => !soloFicha.has(trozo));
    const derecha = Math.max(...visibles.map((trozo) => finTrozo(trozo, p)),
      ...["texto-categoria", "texto-precio", "texto-stock"].filter((n) => textos.includes(n)).map((n) => borde(n, "left", "width", p)));
    const falta = borde("foto-fondo", "left", "width", p) + 12 - en("texto-categoria", "left", p);
    x = Math.min(falta, borde("ficha-caja", "left", "width", p) - 12 - derecha);
    if (x >= falta - 60) break;
  }
  const y = Math.min(borde("foto-fondo", "top", "height", p) + 12 - en("texto-categoria", "top", p),
    borde("ficha-caja", "top", "height", p) - 12 - borde("texto-stock", "top", "height", p));
  const rodeo = (maximo) => [[0, 0], [fichaAbierta ? p : 1 - p, Math.max(0, maximo)], [1, 0]];
  for (const nombre of textos) {
    const { x: lineasX = [], y: lineasY = [], opacidad } = desvios.get(nombre) ?? {};
    desvios.set(nombre, { x: [...lineasX, rodeo(x)], y: [...lineasY, rodeo(y)], opacidad });
  }
  return desvios;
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
    // Maquetada ya, sin verse: hace falta para partir el nombre, y su foto se va preparando.
    $("detalle").style.visibility = "hidden";
    $("detalle").classList.replace("hidden", "flex");
    partirNombres(tarjeta);
    desde = marcarTarjeta(tarjeta);
  }, (animado) => {
    quitarNombres();
    soltarTarjeta();
    $("detalle").style.visibility = "";
    $("detalle").classList.replace("hidden", "flex");
    actualizarBloqueoFondo();
    $("detalle-contenido").scrollTop = 0; // la X es sticky: enfocarla ya no devuelve el panel arriba
    $("detalle-contenido").querySelector("[data-cerrar-detalle]").focus();
    if (!animado || !tarjeta) return;
    tarjeta.dataset.enFicha = "";
    const hasta = marcarFicha();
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
    for (const { name } of [...actual.attributes]) {
      if (name === "style" || name === "data-transicion" || name === "data-partido") continue; // en plena transición
      if (!nuevo.hasAttribute(name)) actual.removeAttribute(name);
    }
    for (const { name, value } of nuevo.attributes) actual.setAttribute(name, value);
    // Repintar el nombre partido en trozos cortaría la animación: solo si cambió.
    const igual = "partido" in actual.dataset ? "textContent" : "innerHTML";
    if (actual[igual] !== nuevo[igual]) actual.innerHTML = nuevo.innerHTML;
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
    partirNombres(tarjeta);
    desde = marcarFicha();
  }, (animado) => {
    quitarNombres();
    soltarTarjeta();
    $("detalle").classList.replace("flex", "hidden");
    actualizarBloqueoFondo();
    if (!animado || !tarjeta) return;
    const hasta = marcarTarjeta(tarjeta);
    transicion?.ready.then(() => moverPiezas(desde, hasta), () => {});
  });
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

/** Lo marcado con data-dato se puede poner al día sin repintar la ficha (actualizarDetalle). */
function renderDetalle(destino = $("detalle-contenido")) {
  const p = productoEnDetalle;
  const agotado = p.stock <= 0;
  const whatsapp = urlWhatsappProducto(p);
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
      <div class="flex flex-col gap-3 p-5 sm:p-6 sm:pt-14">
        <p data-dato="categoria" class="meta text-xs">${escaparHTML(p.categoria)}</p>
        <h2 id="detalle-nombre" data-dato="nombre" class="text-2xl font-bold leading-tight">${escaparHTML(p.nombre)}</h2>
        <p data-dato="descripcion" class="meta whitespace-pre-line text-sm">${escaparHTML(p.descripcion)}</p>
        <div class="pt-2">
          <p data-dato="precio" class="precio text-2xl">${cop(p.precio)}</p>
          <p data-dato="stock" class="stock mt-1 ${agotado ? "agotado" : "disponible"}">
            ${agotado ? "Agotado" : textoStock(p)}
          </p>
        </div>
        <button type="button" data-dato="agregar" data-agregar-detalle ${agotado ? "disabled" : ""} class="btn btn-primario btn-lg">
          ${agotado ? "Agotado" : `${SVG_CARRITO}Agregar al carrito`}
        </button>
        <div class="acciones-ficha grid gap-2">
          <button type="button" data-compartir class="btn btn-secundario">${SVG_COMPARTIR}Compartir</button>
          <a data-dato="whatsapp" href="${escaparHTML(whatsapp)}" target="_blank" rel="noopener" class="btn btn-secundario">
            ${SVG_WHATSAPP}<span>Preguntar por WhatsApp</span>
          </a>
        </div>
        <button type="button" data-ver-carrito class="enlace cursor-pointer text-sm">Ver carrito</button>
      </div>
    </div>
    <footer data-dato="pie" class="pie pie-detalle">
      ${pie && `<div class="pie-grupos">${pie}</div>`}
      ${document.querySelector("#pie .pie-legal").outerHTML}
    </footer>`;
}

let fichaPreparada = false;

/**
 * Pinta una vez la ficha, oculta y sin foto, con el primer catálogo: Tailwind crea los estilos al ver las
 * clases, y si lo hiciera al abrirla, la primera apertura saldría tarde y con la ficha a medio maquetar.
 */
function prepararFicha() {
  if (fichaPreparada || productoEnDetalle || !estado.productos.length) return;
  fichaPreparada = true;
  productoEnDetalle = { ...estado.productos[0], imagen_url: "", imagenes: [] };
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

/** Alterna, dentro del panel, la confirmación con la lista y el formulario. renderCarrito no la toca. */
function verConfirmacion(ver) {
  $("confirmacion").classList.toggle("hidden", !ver);
  $("items-carrito").classList.toggle("hidden", ver);
  $("form-pedido").classList.toggle("hidden", ver);
  if (!ver) $("confirmacion-whatsapp").removeAttribute("href"); // lleva el nombre y el teléfono
}

/**
 * Pedido guardado (RF-9 CA4). Vive solo en la página: no se guarda en localStorage ni sessionStorage,
 * porque whatsapp_url contiene el nombre y el teléfono del cliente.
 */
function mostrarConfirmacion(pedido) {
  $("confirmacion-titulo").textContent = `Pedido #${pedido.id} guardado`;
  $("confirmacion-items").innerHTML = pedido.items.map((i) => `
    <li class="flex justify-between gap-3 py-2 text-sm">
      <span class="min-w-0">${escaparHTML(i.nombre)}</span>
      <span class="num shrink-0 font-semibold">× ${i.cantidad}</span>
    </li>`).join("");
  $("confirmacion-total").textContent = cop(pedido.total);
  $("confirmacion-whatsapp").href = pedido.whatsapp_url;
  verConfirmacion(true);
  abrirCarrito(true); // pudo cerrarse mientras se guardaba el pedido
  $("confirmacion-titulo").focus({ preventScroll: true }); // el botón que tenía el foco ya no se ve
}

async function finalizarPedido(evento) {
  evento.preventDefault();
  const form = evento.target;
  const error = $("error-pedido");
  error.classList.add("hidden");

  const items = itemsCarrito().map((i) => ({ producto_id: i.id, cantidad: i.cantidad }));
  if (!items.length) return;
  if (!form.reportValidity()) return;

  // Se abre la pestaña antes del fetch para que el navegador no la bloquee como popup. Si aun así la
  // bloquea (null), la tienda no navega: el cliente usa el enlace de la confirmación.
  const ventana = window.open("", "_blank");
  const boton = $("btn-finalizar");
  boton.disabled = true;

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

    estado.carrito = {};
    guardarCarrito();
    form.reset();
    mostrarConfirmacion(pedido);
    cargarProductos(); // refresca el stock
  } catch (err) {
    ventana?.close();
    error.textContent = err.message;
    error.classList.remove("hidden");
    cargarProductos();
  } finally {
    boton.disabled = itemsCarrito().length === 0;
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

$("abrir-carrito").addEventListener("click", () => abrirCarrito(true));
$("cerrar-carrito").addEventListener("click", () => abrirCarrito(false));
$("overlay").addEventListener("click", () => abrirCarrito(false));
document.addEventListener("keydown", (e) => {
  const carritoAbierto = !$("carrito").classList.contains("translate-x-full");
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
  verConfirmacion(false);
  abrirCarrito(false);
  $("abrir-carrito").focus();
});

$("detalle").addEventListener("click", (e) => {
  // El segundo clic de un doble clic sobre la tarjeta cae en el fondo: no cierra lo recién abierto.
  const fondo = e.target === e.currentTarget && e.detail < 2;
  if (fondo || e.target.closest("[data-cerrar-detalle]")) return cerrarDetalle();
  if (!productoEnDetalle) return; // se está cerrando
  const flecha = e.target.closest("[data-galeria]");
  if (flecha) return moverGaleria(Number(flecha.dataset.galeria));
  if (e.target.closest("[data-agregar-detalle]")) return agregarAlCarrito(productoEnDetalle);
  if (e.target.closest("[data-compartir]")) return compartirProducto();
  if (e.target.closest("[data-ver-carrito]")) {
    abrirCarrito(true); // antes de cerrar: con el carrito abierto, el cierre no anima la foto sobre él
    cerrarDetalle();
  }
});

// "Atrás" y "Adelante" abren o cierran el detalle según la URL.
window.addEventListener("popstate", (e) => {
  volviendo = false;
  const id = idProductoEnRuta();
  const animar = !e.hasUAVisualTransition; // el gesto de "Atrás" del navegador ya trae la suya
  if (id !== null) abrirDetalle(id, false, animar);
  else ocultarDetalle(animar);
});

renderCarrito();
cargarConfiguracion().catch(() => {});
cargarProductos();
if (idProductoEnRuta() !== null) abrirDetalle(idProductoEnRuta(), false, false); // entrada directa
