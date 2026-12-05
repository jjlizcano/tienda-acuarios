"use strict";

const CLAVE_CARRITO = "acuarios.carrito";
// Iconos de las 5 categorías base; las demás (sembradas o creadas desde /admin) usan el genérico.
const ICONOS = {
  "Iluminación": "💡", "Filtros": "🌀", "Sustratos": "🪨", "Acondicionadores": "💧", "Accesorios": "🧰",
};
const ICONO_POR_DEFECTO = "🐟";

function iconoCategoria(nombre) {
  return ICONOS[nombre] ?? ICONO_POR_DEFECTO;
}

const estado = {
  categoria: "",
  busqueda: "",
  productos: [],
  // id -> { id, nombre, precio, stock, imagen_url, cantidad }
  carrito: cargarCarrito(),
  whatsapp: "", // número de la tienda (RF-14), solo dígitos; vacío si no está configurado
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

  const lista = $("items-carrito");
  if (items.length === 0) {
    lista.innerHTML = `
      <li class="meta py-16 text-center text-sm">Tu carrito está vacío</li>`;
    return;
  }
  lista.innerHTML = items.map((i) => `
    <li class="flex gap-3 py-4">
      <img src="${escaparHTML(i.imagen_url)}" alt="" class="miniatura w-20 shrink-0 self-start">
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

function abrirCarrito(abrir) {
  $("carrito").classList.toggle("translate-x-full", !abrir);
  $("carrito").setAttribute("aria-hidden", String(!abrir));
  $("overlay").classList.toggle("opacity-0", !abrir);
  $("overlay").classList.toggle("pointer-events-none", !abrir);
  document.body.classList.toggle("overflow-hidden", abrir);
}

// ---------- Catálogo ----------

async function cargarCategorias() {
  const categorias = await api("/api/categorias"); // [{id, nombre}]
  const nav = $("categorias");
  nav.innerHTML = ["", ...categorias.map((c) => c.nombre)].map((nombre) => `
    <button type="button" data-categoria="${escaparHTML(nombre)}" class="chip">
      ${nombre ? `${iconoCategoria(nombre)} ${escaparHTML(nombre)}` : "Todos"}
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

function renderCatalogo() {
  const { productos } = estado;
  $("estado").textContent = productos.length
    ? `${productos.length} producto${productos.length === 1 ? "" : "s"}`
    : "No encontramos productos con esos filtros.";

  $("catalogo").innerHTML = productos.map((p) => {
    const agotado = p.stock <= 0;
    return `
    <article class="tarjeta flex min-w-0 flex-col">
      <a href="/producto/${p.id}" data-detalle="${p.id}" class="imagen-producto" tabindex="-1">
        <img src="${escaparHTML(p.imagen_url)}" alt="${escaparHTML(p.nombre)}" loading="lazy">
      </a>
      <div class="flex flex-1 flex-col p-3 sm:p-4">
        <p class="meta truncate text-xs">${escaparHTML(p.categoria)}</p>
        <h3 class="mt-1 line-clamp-2 text-sm font-semibold leading-snug sm:text-base">
          <a href="/producto/${p.id}" data-detalle="${p.id}" class="nombre-producto">${escaparHTML(p.nombre)}</a>
        </h3>
        <p class="meta mt-1 hidden text-sm sm:line-clamp-2">${escaparHTML(p.descripcion)}</p>
        <div class="mt-auto pt-3">
          <p class="precio text-base sm:text-lg">${cop(p.precio)}</p>
          <p class="num text-xs ${agotado ? "agotado" : "disponible"}">
            ${agotado ? "Agotado" : `${p.stock} disponibles`}
          </p>
          <button type="button" data-agregar="${p.id}" ${agotado ? "disabled" : ""} class="btn btn-primario mt-3 w-full">
            Agregar
          </button>
        </div>
      </div>
    </article>`;
  }).join("");
}

// ---------- Detalle de producto (RF-13) ----------

const RUTA_PRODUCTO = /^\/producto\/(\d+)\/?$/;
const TITULO_TIENDA = "Arrecife · Tienda de Acuariofilia";
let productoEnDetalle = null;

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

/** Abre el detalle; desde el catálogo añade /producto/<id> al historial ("Atrás" lo cierra). */
async function abrirDetalle(id, desdeCatalogo = false) {
  let producto;
  try {
    producto = await api(`/api/productos/${id}`); // stock y precio al día
  } catch (err) {
    mostrarToast(`Producto no disponible: ${err.message}`, "error");
    if (idProductoEnRuta() !== null) history.replaceState(null, "", "/");
    ocultarDetalle();
    return;
  }
  if (desdeCatalogo) history.pushState({ detalle: id }, "", `/producto/${id}`);
  productoEnDetalle = producto;
  renderDetalle();
  document.title = `${producto.nombre} · Arrecife`;
  $("detalle").classList.replace("hidden", "flex");
  document.body.classList.add("overflow-hidden");
  $("detalle-contenido").querySelector("[data-cerrar-detalle]").focus();
}

function ocultarDetalle() {
  productoEnDetalle = null;
  document.title = TITULO_TIENDA;
  $("detalle").classList.replace("flex", "hidden");
  const carritoAbierto = !$("carrito").classList.contains("translate-x-full");
  if (!carritoAbierto) document.body.classList.remove("overflow-hidden");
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
  const { whatsapp_numero } = await api("/api/configuracion");
  estado.whatsapp = whatsapp_numero;
  if (productoEnDetalle && detalleAbierto()) renderDetalle(); // el detalle pudo abrirse antes
}

function renderDetalle() {
  const p = productoEnDetalle;
  const agotado = p.stock <= 0;
  const whatsapp = urlWhatsappProducto(p);
  $("detalle-contenido").innerHTML = `
    <button type="button" data-cerrar-detalle aria-label="Cerrar detalle" class="btn-icono cerrar-flotante absolute right-3 top-3 z-10">
      <svg class="size-5" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><path d="M6.28 5.22a.75.75 0 0 0-1.06 1.06L8.94 10l-3.72 3.72a.75.75 0 1 0 1.06 1.06L10 11.06l3.72 3.72a.75.75 0 1 0 1.06-1.06L11.06 10l3.72-3.72a.75.75 0 0 0-1.06-1.06L10 8.94 6.28 5.22Z"/></svg>
    </button>
    <div class="grid sm:grid-cols-2 sm:items-center">
      <div class="imagen-producto sm:m-5 sm:mr-0 sm:rounded-[10px]">
        <img src="${escaparHTML(p.imagen_url)}" alt="${escaparHTML(p.nombre)}">
      </div>
      <div class="flex flex-col gap-3 p-5 sm:p-6 sm:pt-14">
        <p class="meta text-xs">${escaparHTML(p.categoria)}</p>
        <h2 id="detalle-nombre" class="text-2xl font-bold leading-tight">${escaparHTML(p.nombre)}</h2>
        <p class="meta whitespace-pre-line text-sm">${escaparHTML(p.descripcion)}</p>
        <div class="pt-2">
          <p class="precio text-2xl">${cop(p.precio)}</p>
          <p class="num text-sm ${agotado ? "agotado" : "disponible"}">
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
    </div>`;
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

async function finalizarPedido(evento) {
  evento.preventDefault();
  const form = evento.target;
  const error = $("error-pedido");
  error.classList.add("hidden");

  const items = itemsCarrito().map((i) => ({ producto_id: i.id, cantidad: i.cantidad }));
  if (!items.length) return;
  if (!form.reportValidity()) return;

  // Se abre la pestaña antes del fetch para que el navegador no la bloquee como popup.
  const ventana = window.open("", "_blank");
  const boton = $("btn-finalizar");
  boton.disabled = true;

  try {
    const pedido = await api("/api/pedidos", {
      method: "POST",
      body: JSON.stringify({
        cliente: form.cliente.value,
        telefono: form.telefono.value,
        items,
      }),
    });
    if (ventana) ventana.location.href = pedido.whatsapp_url;
    else window.location.href = pedido.whatsapp_url;

    estado.carrito = {};
    guardarCarrito();
    form.reset();
    abrirCarrito(false);
    mostrarToast(`Pedido #${pedido.id} registrado · Total ${cop(pedido.total)}`);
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
  if (e.key !== "Escape") return;
  const carritoAbierto = !$("carrito").classList.contains("translate-x-full");
  if (!carritoAbierto && detalleAbierto()) cerrarDetalle();
  else abrirCarrito(false);
});
$("form-pedido").addEventListener("submit", finalizarPedido);

$("detalle").addEventListener("click", (e) => {
  if (e.target === e.currentTarget || e.target.closest("[data-cerrar-detalle]")) return cerrarDetalle();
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
