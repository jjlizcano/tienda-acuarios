"use strict";

const CLAVE_CARRITO = "acuarios.carrito";

const estado = {
  categoria: "",
  busqueda: "",
  productos: [],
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

async function cargarCategorias() {
  const categorias = await api("/api/categorias"); // [{id, nombre}]
  const nav = $("categorias");
  nav.innerHTML = ["", ...categorias.map((c) => c.nombre)].map((nombre) => `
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

let peticionActual = 0;
async function cargarProductos() {
  const id = ++peticionActual;
  const params = new URLSearchParams();
  if (estado.categoria) params.set("categoria", estado.categoria);
  if (estado.busqueda) params.set("q", estado.busqueda);
  try {
    const productos = await api(`/api/productos?${params}`);
    if (id !== peticionActual) return; // llegó una respuesta más nueva
    estado.productos = productos;
    sincronizarCarrito(productos, !estado.categoria && !estado.busqueda);
    renderCatalogo();
  } catch (err) {
    $("estado").textContent = `No se pudo cargar el catálogo: ${err.message}`;
  }
}

const SVG_CARRITO = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M2.25 3h1.39c.51 0 .96.34 1.09.84l.38 1.44m0 0L6.6 12.1a1.5 1.5 0 0 0 1.46 1.15h9.2a1.5 1.5 0 0 0 1.45-1.1l1.62-5.97a.75.75 0 0 0-.72-.95H5.11ZM9 19.5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0Zm9.75 0a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0Z"/></svg>`;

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
            ${agotado ? "Agotado" : `${p.stock} disponibles`}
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

function detalleAbierto() {
  return !$("detalle").classList.contains("hidden");
}

let peticionDetalle = 0;

/** Abre el detalle; desde el catálogo añade /producto/<id> al historial ("Atrás" lo cierra). */
async function abrirDetalle(id, desdeCatalogo = false) {
  const peticion = ++peticionDetalle;
  let producto;
  try {
    producto = await api(`/api/productos/${id}`); // stock y precio al día
  } catch (err) {
    if (peticion !== peticionDetalle) return;
    mostrarToast(`Producto no disponible: ${err.message}`, "error");
    if (idProductoEnRuta() !== null) history.replaceState(null, "", "/");
    ocultarDetalle();
    return;
  }
  // Una respuesta que llega tarde (se abrió otro producto o se cerró el detalle) no repinta ni
  // devuelve la galería a la primera foto.
  if (peticion !== peticionDetalle) return;
  if (desdeCatalogo) history.pushState({ detalle: id }, "", `/producto/${id}`);
  productoEnDetalle = producto;
  indiceFoto = 0; // cada producto abre en su primera foto
  renderDetalle();
  precargarFotos(producto);
  document.title = `${producto.nombre} · Acuaviver`;
  $("detalle").classList.replace("hidden", "flex");
  actualizarBloqueoFondo();
  $("detalle-contenido").scrollTop = 0; // la X es sticky: enfocarla ya no devuelve el panel arriba
  $("detalle-contenido").querySelector("[data-cerrar-detalle]").focus();
}

function ocultarDetalle() {
  peticionDetalle++; // descarta un detalle que aún se esté cargando
  productoEnDetalle = null;
  document.title = TITULO_TIENDA;
  $("detalle").classList.replace("flex", "hidden");
  actualizarBloqueoFondo();
}

/** Cerrar vuelve a "/": si el detalle se abrió desde el catálogo, deshace su entrada del historial. */
function cerrarDetalle() {
  if (history.state?.detalle) {
    history.back(); // el evento popstate lo oculta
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
  if (productoEnDetalle && detalleAbierto()) renderDetalle(); // el detalle pudo abrirse antes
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

function renderDetalle() {
  const p = productoEnDetalle;
  const agotado = p.stock <= 0;
  const whatsapp = urlWhatsappProducto(p);
  const pie = htmlPie(estado.configuracion); // el detalle tapa la tienda: lleva su propio pie (RF-24)
  $("detalle-contenido").innerHTML = `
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
        <p class="meta text-xs">${escaparHTML(p.categoria)}</p>
        <h2 id="detalle-nombre" class="text-2xl font-bold leading-tight">${escaparHTML(p.nombre)}</h2>
        <p class="meta whitespace-pre-line text-sm">${escaparHTML(p.descripcion)}</p>
        <div class="pt-2">
          <p class="precio text-2xl">${cop(p.precio)}</p>
          <p class="stock mt-1 ${agotado ? "agotado" : "disponible"}">
            ${agotado ? "Agotado" : `${p.stock} disponibles`}
          </p>
        </div>
        <button type="button" data-agregar-detalle ${agotado ? "disabled" : ""} class="btn btn-primario btn-lg">
          ${agotado ? "Agotado" : "Agregar al carrito"}
        </button>
        <div class="grid grid-cols-2 gap-2">
          <button type="button" data-compartir class="btn btn-secundario">Compartir</button>
          <a href="${escaparHTML(whatsapp)}" target="_blank" rel="noopener" class="btn btn-secundario">
            Preguntar por WhatsApp
          </a>
        </div>
        <button type="button" data-ver-carrito class="enlace cursor-pointer text-sm">Ver carrito</button>
      </div>
    </div>
    <footer class="pie pie-detalle">
      ${pie && `<div class="pie-grupos">${pie}</div>`}
      ${document.querySelector("#pie .pie-legal").outerHTML}
    </footer>`;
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
  if (e.target === e.currentTarget || e.target.closest("[data-cerrar-detalle]")) return cerrarDetalle();
  const flecha = e.target.closest("[data-galeria]");
  if (flecha) return moverGaleria(Number(flecha.dataset.galeria));
  if (e.target.closest("[data-agregar-detalle]")) return agregarAlCarrito(productoEnDetalle);
  if (e.target.closest("[data-compartir]")) return compartirProducto();
  if (e.target.closest("[data-ver-carrito]")) {
    cerrarDetalle();
    abrirCarrito(true);
  }
});

// "Atrás" y "Adelante" abren o cierran el detalle según la URL.
window.addEventListener("popstate", () => {
  const id = idProductoEnRuta();
  if (id !== null) abrirDetalle(id);
  else ocultarDetalle();
});

renderCarrito();
cargarCategorias().catch(() => {});
cargarConfiguracion().catch(() => {});
cargarProductos();
if (idProductoEnRuta() !== null) abrirDetalle(idProductoEnRuta());
