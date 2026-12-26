"use strict";

const $ = (id) => document.getElementById(id);
const CLAVE_TOKEN = "acuarios.adminToken";

const estado = {
  categorias: [], // [{id, nombre}]
  productos: [],
};

$("token").value = sessionStorage.getItem(CLAVE_TOKEN) || "";
$("token").addEventListener("input", (e) => {
  sessionStorage.setItem(CLAVE_TOKEN, e.target.value);
  // Sin token, el aviso de intentos o de bloqueo del token anterior ya no aplica (RF-27 CA8).
  if (!e.target.value.trim()) avisarToken();
});
// El inventario completo (con inactivos) exige el token: se recarga al terminar de escribirlo.
$("token").addEventListener("change", () => {
  cargarTodo().catch((err) => mostrarError(err));
  if (!$("panel-pedidos").hidden) cargarPedidos();
  cargarVendedor();
});

/**
 * Sin ADMIN_TOKEN en el servidor, toda la administración da 403 (RF-5 CA2). El aviso queda fijo
 * arriba (el toast se va solo) y ningún formulario se vacía: lo escrito se conserva (RF-5 CA3).
 */
function avisarAdminCerrada(mensaje = "") {
  const aviso = $("aviso-admin");
  aviso.hidden = !mensaje;
  // Se vacía y se vuelve a escribir para que el lector de pantalla lo anuncie en cada intento.
  aviso.textContent = "";
  if (mensaje) requestAnimationFrame(() => (aviso.textContent = mensaje));
}

/**
 * Token incorrecto o IP bloqueada (RF-27 CA8). Solo se cuentan los tokens incorrectos distintos,
 * así que recargar con el mismo no gasta intentos. Sin la cabecera (el servidor no puede limitar
 * por IP) no se inventa un número.
 */
function mensajeToken(err) {
  if (err.status === 429) {
    const segundos = Number(err.cabeceras?.get("Retry-After"));
    if (!(segundos > 0)) return err.message;
    const minutos = Math.ceil(segundos / 60);
    return `Demasiados tokens incorrectos desde esta conexión: la administración queda bloqueada ` +
      `${minutos} minuto${minutos === 1 ? "" : "s"} más, también con el token correcto.`;
  }
  const valor = err.cabeceras?.get("X-Intentos-Restantes");
  if (valor === null || valor === undefined || valor === "") return "El token no es correcto. Revísalo.";
  const n = Number(valor);
  if (n <= 0) {
    return "El token no es correcto y no quedan intentos: la administración queda bloqueada 15 minutos " +
      "desde esta conexión, también con el token correcto.";
  }
  return `El token no es correcto. Quedan ${n} intento${n === 1 ? "" : "s"} con otros tokens antes ` +
    "de un bloqueo de 15 minutos (repetir este no gasta intentos).";
}

/** Fijo arriba, como #aviso-admin; se vacía en cuanto una petición con token sale bien. */
function avisarToken(mensaje = "") {
  const aviso = $("aviso-token");
  if (aviso.hidden && !mensaje) return;
  aviso.hidden = !mensaje;
  aviso.textContent = "";
  if (mensaje) requestAnimationFrame(() => (aviso.textContent = mensaje));
}

/** Un 403, un 401 o un 429 del token ya están en un aviso fijo y visible: no se repiten en un toast. */
function mostrarError(err) {
  if (err.avisoToken) return; // ya está en #aviso-token (RF-27 CA8)
  if (err.status !== 403) mostrarToast(err.message, "error");
}

async function adminApi(url, opciones = {}) {
  const token = $("token").value.trim();
  try {
    const datos = await api(url, {
      ...opciones,
      headers: token ? { "X-Admin-Token": token } : {},
    });
    avisarAdminCerrada();
    avisarToken();
    return datos;
  } catch (err) {
    if (err.status === 403) avisarAdminCerrada(err.message);
    if (token && (err.status === 401 || err.status === 429)) {
      err.message = mensajeToken(err);
      err.avisoToken = true;
      avisarToken(err.message);
    }
    throw err;
  }
}

const CAMPO_TABLA = "campo campo-sm";

const BOTON_TABLA = "btn btn-sm";

const SVG_MENU = '<svg class="size-5" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><circle cx="10" cy="4" r="1.5"/><circle cx="10" cy="10" r="1.5"/><circle cx="10" cy="16" r="1.5"/></svg>';

const SVG_LAPIZ = '<svg class="size-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5ZM15 5l4 4"/></svg>';

// ---------- Pestañas (RF-15) ----------

const pestanas = [...document.querySelectorAll("[data-pestana]")];

/** Los paneles solo se ocultan: sus formularios y tablas siguen en el documento. */
function activarPestana(activa) {
  for (const pestana of pestanas) {
    const esActiva = pestana === activa;
    pestana.setAttribute("aria-selected", String(esActiva));
    pestana.tabIndex = esActiva ? 0 : -1;
    $(pestana.dataset.pestana).hidden = !esActiva;
  }
  if (activa.id === "pestana-pedidos") cargarPedidos();
}

for (const [indice, pestana] of pestanas.entries()) {
  pestana.addEventListener("click", () => activarPestana(pestana));
  pestana.addEventListener("keydown", (e) => {
    const paso = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!paso) return;
    e.preventDefault();
    const siguiente = pestanas[(indice + paso + pestanas.length) % pestanas.length];
    activarPestana(siguiente);
    siguiente.focus();
  });
}

function opcionesCategorias(seleccionada) {
  return estado.categorias
    .map((c) => `<option value="${c.id}" ${c.id === seleccionada ? "selected" : ""}>${escaparHTML(c.nombre)}</option>`)
    .join("");
}

// ---------- Carga ----------

async function cargarTodo() {
  estado.categorias = await api("/api/categorias");
  renderSelectNuevo(); // público: el formulario se puede rellenar aunque el inventario dé 403 (RF-5 CA3)
  estado.productos = await adminApi("/api/productos?incluir_inactivos=true");
  renderInventario();
  renderCategorias();
  if ($("dialogo-fotos").open) renderDialogoFotos();
}

function renderSelectNuevo() {
  const select = $("select-categoria");
  const actual = Number(select.value) || null;
  select.innerHTML = opcionesCategorias(actual);
}

/** Miniatura de la fila (foto principal y contador): abre el diálogo de edición (RF-22 CA4). */
function htmlBotonFotos(p) {
  return `<button type="button" data-fotos class="group relative shrink-0 cursor-pointer" title="Editar"
            aria-label="Editar ${escaparHTML(p.nombre)} y sus fotos (${p.imagenes.length})">
            ${htmlFoto(p, { clase: `miniatura w-14 max-w-none ${p.activo ? "" : "opacity-50"}`, alt: "" })}
            <span class="velo absolute inset-0 grid place-items-center rounded-[6px] text-white opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100">${SVG_LAPIZ}</span>
            ${p.imagenes.length > 1 ? `<span class="contador-fotos num">${p.imagenes.length}</span>` : ""}
          </button>`;
}

/** Repinta solo la miniatura de una fila (RF-19 CA6): no toca lo que se esté editando en la tabla. */
function actualizarMiniaturaFila(p) {
  const boton = document.querySelector(`#tabla tr[data-id="${p.id}"] [data-fotos]`);
  if (boton) boton.outerHTML = htmlBotonFotos(p);
}

/** Nombre de la fila: enlace a la tienda en otra pestaña; texto en las inactivas, que allí dan 404 (RF-22). */
function htmlNombre(p) {
  const nombre = escaparHTML(p.nombre);
  if (!p.activo) return `<span data-nombre-producto class="meta min-w-40 wrap-anywhere font-semibold">${nombre}</span>`;
  return `<a data-nombre-producto href="/producto/${p.id}" target="_blank" rel="noopener"
            class="enlace-nombre min-w-40 wrap-anywhere font-semibold" aria-label="${nombre} (se abre en otra pestaña)">${nombre}</a>`;
}

function renderInventario() {
  $("tabla").innerHTML = estado.productos.map((p) => `
    <tr data-id="${p.id}" data-nombre="${escaparHTML(p.nombre)}">
      <td>
        <div class="flex items-center gap-3">
          ${htmlBotonFotos(p)}
          ${htmlNombre(p)}
          ${p.activo ? "" : '<span class="etiqueta agotado">Inactivo</span>'}
        </div>
      </td>
      <td>
        <select name="categoria_id" aria-label="Categoría de ${escaparHTML(p.nombre)}" class="${CAMPO_TABLA} w-44">${opcionesCategorias(p.categoria_id)}</select>
      </td>
      <td><input name="precio" type="number" required min="1" step="1" value="${p.precio}" aria-label="Precio de ${escaparHTML(p.nombre)}" class="${CAMPO_TABLA} w-28"></td>
      <td><input name="stock" type="number" required min="0" step="1" value="${p.stock}" aria-label="Stock de ${escaparHTML(p.nombre)}" class="${CAMPO_TABLA} w-20"></td>
      <td>
        <div class="flex justify-end gap-2">
          <button type="button" data-guardar class="${BOTON_TABLA} btn-secundario">Guardar</button>
          <button type="button" popovertarget="menu-acciones-${p.id}" class="${BOTON_TABLA} btn-secundario"
            title="Más acciones" aria-label="Más acciones de ${escaparHTML(p.nombre)}">${SVG_MENU}</button>
        </div>
        <div id="menu-acciones-${p.id}" popover="auto" role="group" aria-label="Acciones de ${escaparHTML(p.nombre)}" class="menu-acciones">
          <button type="button" data-editar class="${BOTON_TABLA} btn-secundario">Editar</button>
          ${p.activo
            ? `<button type="button" data-desactivar class="${BOTON_TABLA} btn-peligro">Desactivar</button>`
            : `<button type="button" data-reactivar class="${BOTON_TABLA} btn-secundario disponible">Reactivar</button>
               <button type="button" data-eliminar-definitivo class="${BOTON_TABLA} btn-peligro-solido">Eliminar</button>`}
        </div>
      </td>
    </tr>`).join("");
}

/**
 * Lleva a la fila lo guardado en el diálogo (RF-22 CA5) sin repintar sus campos: los guardados muestran
 * el valor nuevo y los que tengan algo escrito lo conservan. Los intactos también se ponen al día, para
 * que el "Guardar" de la fila no devuelva un valor viejo (p. ej. el stock anterior a un pedido).
 */
function actualizarFila(p, guardados) {
  const fila = document.querySelector(`#tabla tr[data-id="${p.id}"]`);
  if (!fila) return;

  fila.dataset.nombre = p.nombre;
  fila.querySelector("[data-nombre-producto]").outerHTML = htmlNombre(p);
  for (const [selector, prefijo] of [
    ['[name="categoria_id"]', "Categoría de"],
    ['[name="precio"]', "Precio de"],
    ['[name="stock"]', "Stock de"],
    ["[popovertarget]", "Más acciones de"],
    [".menu-acciones", "Acciones de"],
  ]) {
    fila.querySelector(selector).setAttribute("aria-label", `${prefijo} ${p.nombre}`);
  }
  actualizarMiniaturaFila(p);

  const categoria = fila.querySelector('[name="categoria_id"]');
  const intacta = categoria.options[categoria.selectedIndex]?.defaultSelected;
  if (guardados.includes("categoria_id") || intacta) {
    for (const opcion of categoria.options) {
      opcion.defaultSelected = opcion.selected = Number(opcion.value) === p.categoria_id;
    }
  }
  for (const nombre of ["precio", "stock"]) {
    const campo = fila.querySelector(`[name="${nombre}"]`);
    const intacto = campo.value === campo.defaultValue && !campo.validity.badInput;
    if (guardados.includes(nombre) || intacto) campo.value = campo.defaultValue = p[nombre];
  }
}

// ---------- Menú de acciones de cada fila (RF-10 CA7) ----------
// popover="auto" lo pinta en la capa superior (la tabla no lo recorta) y da gratis Escape, el clic
// fuera y que solo haya uno abierto. Aquí solo se coloca junto a su botón y se cierra al moverse.

function cerrarMenuAcciones() {
  document.querySelector(".menu-acciones:popover-open")?.hidePopover();
}

/** Debajo del botón y alineado a su derecha; hacia arriba si no cabe. */
function colocarMenuAcciones(menu) {
  const boton = document.querySelector(`[popovertarget="${menu.id}"]`).getBoundingClientRect();
  const { offsetWidth: ancho, offsetHeight: alto } = menu;
  const margen = 4;
  const abajo = boton.bottom + margen + alto <= document.documentElement.clientHeight;
  const maximo = document.documentElement.clientWidth - ancho - margen;
  menu.style.top = `${abajo ? boton.bottom + margen : boton.top - margen - alto}px`;
  menu.style.left = `${Math.max(margen, Math.min(boton.right - ancho, maximo))}px`;
}

// "toggle" no burbujea: se escucha en la fase de bajada.
$("tabla").addEventListener("toggle", (e) => {
  if (e.target.matches(".menu-acciones") && e.newState === "open") colocarMenuAcciones(e.target);
}, true);

// Al salir del menú con Tab, se cierra.
$("tabla").addEventListener("focusout", (e) => {
  const menu = e.target.closest(".menu-acciones");
  const destino = e.relatedTarget;
  if (menu && destino && !menu.contains(destino) && destino.getAttribute("popovertarget") !== menu.id) {
    menu.hidePopover();
  }
});

// El menú es fijo: si la página o la tabla se desplazan, dejaría de estar junto a su botón.
window.addEventListener("scroll", cerrarMenuAcciones, true);
window.addEventListener("resize", cerrarMenuAcciones);

function renderCategorias() {
  const usos = {};
  for (const p of estado.productos) usos[p.categoria_id] = (usos[p.categoria_id] ?? 0) + 1;

  $("lista-categorias").innerHTML = estado.categorias.map((c) => {
    const n = usos[c.id] ?? 0;
    return `
    <li data-id="${c.id}" data-nombre="${escaparHTML(c.nombre)}" class="flex flex-wrap items-center gap-2 py-3">
      <input name="nombre" required minlength="2" maxlength="40" value="${escaparHTML(c.nombre)}"
        aria-label="Nombre de la categoría ${escaparHTML(c.nombre)}" class="${CAMPO_TABLA} w-full sm:w-64">
      <span class="meta num text-xs">${n} producto${n === 1 ? "" : "s"}</span>
      <div class="ml-auto flex gap-2">
        <button type="button" data-renombrar class="${BOTON_TABLA} btn-secundario">Renombrar</button>
        <button type="button" data-eliminar-categoria class="${BOTON_TABLA} btn-peligro">Eliminar</button>
      </div>
    </li>`;
  }).join("");
}

// ---------- Productos ----------

async function desactivarProducto(fila, boton) {
  const nombre = fila.dataset.nombre;
  boton.disabled = true;
  try {
    await adminApi(`/api/productos/${fila.dataset.id}`, { method: "DELETE" });
    mostrarToast(`"${nombre}" desactivado: ya no se ve en la tienda`);
    await cargarTodo();
  } catch (err) {
    mostrarError(err);
    boton.disabled = false;
  }
}

// ---------- Eliminación definitiva (RF-20) ----------

let productoAEliminar = null; // { id, nombre } del diálogo abierto
let eliminando = false; // con la petición en curso, el diálogo no se cierra

function abrirEliminarDefinitivo(fila) {
  productoAEliminar = { id: Number(fila.dataset.id), nombre: fila.dataset.nombre };
  $("dialogo-eliminar-nombre").textContent = productoAEliminar.nombre;
  $("dialogo-eliminar").showModal();
}

async function eliminarDefinitivo() {
  const { id, nombre } = productoAEliminar;
  const boton = $("confirmar-eliminar");
  eliminando = true;
  boton.disabled = true;
  try {
    await guardadoDeOrden; // que no quede un PUT de fotos pendiente de este producto
    await adminApi(`/api/productos/${id}/definitivo`, { method: "DELETE" });
    // Solo se quita su fila: no se pierde lo que se esté editando en las demás.
    estado.productos = estado.productos.filter((p) => p.id !== id);
    document.querySelector(`#tabla tr[data-id="${id}"]`)?.remove();
    renderCategorias(); // contadores de productos
    $("dialogo-eliminar").close();
    mostrarToast(`"${nombre}" eliminado definitivamente`);
  } catch (err) {
    $("dialogo-eliminar").close(); // el toast quedaría detrás del diálogo modal
    mostrarError(err);
    // 404: ya se eliminó desde otra pestaña.
    if (err.status === 404) await cargarTodo().catch((e) => mostrarError(e));
  } finally {
    eliminando = false;
    boton.disabled = false;
  }
}

$("confirmar-eliminar").addEventListener("click", eliminarDefinitivo);

$("dialogo-eliminar").addEventListener("click", (e) => {
  // "Cancelar" o un clic en el fondo.
  const cancelar = e.target === e.currentTarget || e.target.closest("[data-cancelar-eliminar]");
  if (cancelar && !eliminando) $("dialogo-eliminar").close();
});

$("dialogo-eliminar").addEventListener("cancel", (e) => {
  if (eliminando) e.preventDefault();
});

async function reactivarProducto(fila, boton) {
  boton.disabled = true;
  try {
    const p = await adminApi(`/api/productos/${fila.dataset.id}`, {
      method: "PATCH",
      body: JSON.stringify({ activo: true }),
    });
    mostrarToast(`"${p.nombre}" vuelve a estar en la tienda`);
    await cargarTodo();
  } catch (err) {
    mostrarError(err);
    boton.disabled = false;
  }
}

/**
 * Campos de la fila que se cambiaron a mano. Los intactos no se envían: pueden mostrar un valor viejo
 * (p. ej. el stock anterior a un pedido, o a la cancelación o caducidad que ya lo devolvió).
 */
function cambiosDeFila(fila) {
  const cambios = {};
  for (const nombre of ["precio", "stock"]) {
    const campo = fila.querySelector(`[name="${nombre}"]`);
    if (campo.value !== campo.defaultValue) cambios[nombre] = Number(campo.value);
  }
  const categoria = fila.querySelector('[name="categoria_id"]');
  if (!categoria.options[categoria.selectedIndex]?.defaultSelected) cambios.categoria_id = Number(categoria.value);
  return cambios;
}

async function guardarProducto(fila, boton) {
  const precio = fila.querySelector('[name="precio"]');
  const stock = fila.querySelector('[name="stock"]');
  if (!precio.reportValidity() || !stock.reportValidity()) return;

  boton.disabled = true;
  try {
    const p = await adminApi(`/api/productos/${fila.dataset.id}`, {
      method: "PATCH",
      body: JSON.stringify(cambiosDeFila(fila)),
    });
    mostrarToast(`${p.nombre}: ${p.categoria} · ${cop(p.precio)} · ${p.stock} en stock`);
    await cargarTodo(); // los contadores de categorías pueden cambiar
  } catch (err) {
    mostrarError(err);
    boton.disabled = false;
  }
}

// ---------- Pedidos (RF-26) ----------

const ESTADOS_PEDIDO = {
  pendiente: "Pendiente",
  confirmado: "Confirmado",
  entregado: "Entregado",
  cancelado: "Cancelado",
  caducado: "Caducado",
  anterior: "Anterior",
};

// Botones de cada estado: los mismos cambios que admite la API (app/pedidos.py).
const ACCIONES_PEDIDO = {
  pendiente: [["cancelado", "Cancelar pedido", "btn-peligro"], ["confirmado", "Confirmar", "btn-primario"]],
  confirmado: [["cancelado", "Cancelar pedido", "btn-peligro"], ["entregado", "Marcar entregado", "btn-primario"]],
  caducado: [["confirmado", "Confirmar y volver a reservar", "btn-primario"]],
};

// RF-29: estados en los que se pueden borrar el nombre y el teléfono (ANONIMIZABLES en app/pedidos.py).
// Un pedido entregado es una venta y conserva sus datos.
const PEDIDO_ANONIMIZABLE = new Set(["cancelado", "caducado", "anterior"]);

const NOTAS_PEDIDO = {
  caducado: "Pasaron 12 horas sin confirmarlo y su stock volvió al inventario.",
  anterior: "Es anterior al control de estados: no caduca, no cambia de estado ni mueve el stock.",
};

let idPedidoAbierto = null;
let cambiandoPedido = false; // con un PATCH o un borrado de datos en curso, no se envía otro

const fechaHora = (iso) => new Date(iso).toLocaleString("es-CO", { dateStyle: "medium", timeStyle: "short" });

/** Cancelar o caducar cambia el stock: se ponen al día las filas sin borrar lo escrito en ellas. */
async function refrescarStock() {
  estado.productos = await adminApi("/api/productos?incluir_inactivos=true");
  for (const p of estado.productos) actualizarFila(p, []);
}

async function cargarPedidos() {
  try {
    const pedidos = await adminApi("/api/pedidos");
    $("lista-pedidos").innerHTML = pedidos.map((p) => `
      <li class="flex flex-wrap items-center gap-x-3 gap-y-1 py-3">
        <div class="w-full min-w-0 sm:w-auto sm:flex-1">
          <p class="wrap-anywhere font-semibold"><span class="num">#${p.id}</span> · ${escaparHTML(p.cliente)}</p>
          <p class="meta num text-xs">${fechaHora(p.creado_en)}${p.caduca_en ? ` · caduca ${fechaHora(p.caduca_en)}` : ""}</p>
        </div>
        <span class="num text-sm font-semibold">${cop(p.total)}</span>
        <span class="etiqueta">${ESTADOS_PEDIDO[p.estado]}</span>
        <button type="button" data-ver-pedido="${p.id}" class="${BOTON_TABLA} btn-secundario"
          aria-label="Ver el pedido ${p.id}">Ver</button>
      </li>`).join("");
    $("aviso-pedidos").textContent = pedidos.length ? "" : "Todavía no hay pedidos.";
    await refrescarStock();
  } catch (err) {
    $("lista-pedidos").innerHTML = "";
    $("aviso-pedidos").textContent = err.message;
  }
}

function mostrarErrorPedido(mensaje = "") {
  $("error-pedido-admin").textContent = mensaje;
  $("error-pedido-admin").hidden = !mensaje;
}

function renderPedido(p) {
  $("dialogo-pedido-titulo").textContent = `Pedido #${p.id} · ${ESTADOS_PEDIDO[p.estado]}`;
  const dato = (rotulo, valor) => `<p><span class="meta">${rotulo}:</span> ${valor}</p>`;
  $("detalle-pedido").innerHTML = `
    <div class="space-y-1 wrap-anywhere text-sm">
      ${p.anonimizado_en
        ? dato("Cliente", `Datos eliminados el ${fechaHora(p.anonimizado_en)}`)
        : `${dato("Cliente", escaparHTML(p.cliente))}${p.telefono ? dato("Teléfono", escaparHTML(p.telefono)) : ""}`}
      ${dato("Creado", fechaHora(p.creado_en))}
      ${p.caduca_en ? dato("Caduca", fechaHora(p.caduca_en)) : ""}
      ${dato("Autorización de datos", p.autorizacion_en
        ? `${fechaHora(p.autorizacion_en)} (versión ${escaparHTML(p.autorizacion_version)})`
        : "no registrada")}
    </div>
    ${NOTAS_PEDIDO[p.estado] ? `<p class="meta mt-3 text-sm">${NOTAS_PEDIDO[p.estado]}</p>` : ""}
    ${p.anonimizado_en ? `<p class="meta mt-3 text-sm">Se borraron el nombre y el teléfono del cliente; el pedido se conserva como registro y ya no cambia de estado.</p>` : ""}
    <ul class="lista separado mt-4 text-sm">
      ${p.items.map((i) => `
      <li class="flex justify-between gap-3 py-2">
        <span class="min-w-0 wrap-anywhere">${i.cantidad} × ${escaparHTML(i.nombre)}</span>
        <span class="num">${cop(i.subtotal)}</span>
      </li>`).join("")}
    </ul>
    <p class="separado num flex justify-between pt-3 font-bold"><span>Total</span><span>${cop(p.total)}</span></p>`;
  // Un pedido anonimizado ya no cambia de estado (RF-29 CA5): sin botones.
  const acciones = p.anonimizado_en ? [] : (ACCIONES_PEDIDO[p.estado] ?? []);
  $("acciones-pedido").innerHTML = [
    ...(!p.anonimizado_en && PEDIDO_ANONIMIZABLE.has(p.estado)
      ? ['<button type="button" data-anonimizar class="btn btn-peligro">Borrar datos del cliente</button>']
      : []),
    ...acciones.map(([nuevo, texto, clase]) =>
      `<button type="button" data-estado="${nuevo}" class="btn ${clase}">${texto}</button>`),
  ].join("");
}

/** Pide el pedido al servidor y lo pinta; una respuesta de otro pedido ya cerrado se descarta. */
async function recargarPedido(id) {
  const p = await adminApi(`/api/pedidos/${id}`);
  if (id === idPedidoAbierto) renderPedido(p);
}

async function abrirPedido(id) {
  idPedidoAbierto = id;
  mostrarErrorPedido();
  $("dialogo-pedido-titulo").textContent = `Pedido #${id}`;
  $("detalle-pedido").innerHTML = "";
  $("acciones-pedido").innerHTML = "";
  $("dialogo-pedido").showModal();
  try {
    await recargarPedido(id);
  } catch (err) {
    if (id === idPedidoAbierto) mostrarErrorPedido(err.message);
  }
}

async function cambiarPedido(nuevo) {
  const id = idPedidoAbierto;
  if (cambiandoPedido) return;
  if (nuevo === "cancelado" && !confirm(`¿Cancelar el pedido #${id}? Su stock vuelve al inventario y no se puede deshacer.`)) return;
  if (nuevo === "anonimizar" && !confirm(
    `¿Borrar el nombre y el teléfono del cliente del pedido #${id}? El pedido se conserva sin sus datos. Esta acción no se puede deshacer.`,
  )) return;
  cambiandoPedido = true;
  mostrarErrorPedido();
  try {
    const p = nuevo === "anonimizar"
      ? await adminApi(`/api/pedidos/${id}/anonimizar`, { method: "POST" })
      : await adminApi(`/api/pedidos/${id}`, { method: "PATCH", body: JSON.stringify({ estado: nuevo }) });
    if (id === idPedidoAbierto) renderPedido(p);
  } catch (err) {
    if (id === idPedidoAbierto) mostrarErrorPedido(err.message);
    // 409: el pedido ya no está como se veía (p. ej. caducó); se repinta con lo actual.
    if (err.status === 409) await recargarPedido(id).catch(() => {});
  } finally {
    cambiandoPedido = false;
  }
  await cargarPedidos();
}

$("lista-pedidos").addEventListener("click", (e) => {
  const boton = e.target.closest("[data-ver-pedido]");
  if (boton) abrirPedido(Number(boton.dataset.verPedido));
});

$("dialogo-pedido").addEventListener("click", (e) => {
  if (e.target.closest("[data-cerrar-pedido]")) return $("dialogo-pedido").close();
  if (e.target.closest("[data-anonimizar]")) return cambiarPedido("anonimizar");
  const accion = e.target.closest("[data-estado]");
  if (accion) cambiarPedido(accion.dataset.estado);
});

$("dialogo-pedido").addEventListener("close", () => {
  idPedidoAbierto = null;
});

// ---------- Fotos (RF-12, galería de RF-18 y orden de RF-19) ----------

const MAX_BYTES_FOTO = 8 * 1024 * 1024; // el servidor responde 413 por encima
const MAX_FOTOS_PRODUCTO = 10; // el servidor responde 422 por encima

/** Añade las fotos a la galería; el servidor las valida (todas o ninguna), las reduce y las guarda como WebP. */
function subirFotos(productoId, archivos) {
  const grande = archivos.find((a) => a.size > MAX_BYTES_FOTO);
  if (grande) return Promise.reject(new Error(`${grande.name}: La imagen pesa más de 8 MB`));
  const datos = new FormData();
  for (const archivo of archivos) datos.append("archivos", archivo);
  return adminApi(`/api/productos/${productoId}/imagenes`, { method: "POST", body: datos });
}

// ---------- Lista ordenable (RF-19 CA4 y CA5) ----------
// Un solo componente para el diálogo de fotos y la vista previa de "Nuevo producto". La raíz contiene
// una lista [data-lista-orden] de <li data-orden-item> (pintados con htmlItemOrdenable) y una región
// [data-anuncio-orden] fuera de lo que se repinta. alMover(desde, hasta) reordena los datos y repinta.

const SVG_ASA = '<svg class="size-4" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><circle cx="7" cy="5" r="1.5"/><circle cx="13" cy="5" r="1.5"/><circle cx="7" cy="10" r="1.5"/><circle cx="13" cy="10" r="1.5"/><circle cx="7" cy="15" r="1.5"/><circle cx="13" cy="15" r="1.5"/></svg>';
const SVG_ANTES = '<svg class="size-4" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><path fill-rule="evenodd" d="M11.78 5.22a.75.75 0 0 1 0 1.06L8.06 10l3.72 3.72a.75.75 0 1 1-1.06 1.06l-4.25-4.25a.75.75 0 0 1 0-1.06l4.25-4.25a.75.75 0 0 1 1.06 0Z" clip-rule="evenodd"/></svg>';
const SVG_BASURERO = '<svg class="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6M10 11v5M14 11v5"/></svg>';
const SVG_DESPUES = '<svg class="size-4" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><path fill-rule="evenodd" d="M8.22 5.22a.75.75 0 0 1 1.06 0l4.25 4.25a.75.75 0 0 1 0 1.06l-4.25 4.25a.75.75 0 0 1-1.06-1.06L11.94 10 8.22 6.28a.75.75 0 0 1 0-1.06Z" clip-rule="evenodd"/></svg>';

function etiquetaPosicion(i) {
  return i === 0 ? "Principal" : `Foto ${i + 1}`;
}

/**
 * Una foto de una lista ordenable: asa para arrastrar (ratón o dedo) y botones para el teclado.
 * `esquina` va sobre la foto, frente al asa; `extra`, debajo de los botones.
 */
function htmlItemOrdenable(i, total, foto, extra = "", esquina = "") {
  return `
    <li data-orden-item class="item-ordenable flex flex-col gap-2">
      <div class="relative">
        ${foto}
        <span data-asa class="asa-arrastre" title="Arrastra para cambiar el orden" aria-hidden="true">${SVG_ASA}</span>
        ${esquina}
      </div>
      <div class="flex items-center justify-between gap-1">
        <span class="meta text-xs">${etiquetaPosicion(i)}</span>
        <span class="flex">
          <button type="button" data-mover="-1" class="btn-icono btn-mover" aria-label="Mover la foto ${i + 1} antes" ${i === 0 ? "disabled" : ""}>${SVG_ANTES}</button>
          <button type="button" data-mover="1" class="btn-icono btn-mover" aria-label="Mover la foto ${i + 1} después" ${i === total - 1 ? "disabled" : ""}>${SVG_DESPUES}</button>
        </span>
      </div>
      ${extra}
    </li>`;
}

/** Devuelve una copia de `lista` con el elemento de `desde` llevado a `hasta`. */
function moverEnLista(lista, desde, hasta) {
  const copia = [...lista];
  copia.splice(hasta, 0, ...copia.splice(desde, 1));
  return copia;
}

let arrastre = null; // arrastre en curso (solo puede haber uno)

function hacerOrdenable(raiz, alMover) {
  const items = () => [...raiz.querySelectorAll("[data-lista-orden] > [data-orden-item]")];

  function anunciar(hasta, total) {
    raiz.querySelector("[data-anuncio-orden]").textContent = `Foto movida a la posición ${hasta + 1} de ${total}`;
  }

  // Teclado y lectores de pantalla: "Mover antes" / "Mover después". El foco sigue a la foto movida.
  raiz.addEventListener("click", (e) => {
    const boton = e.target.closest("[data-mover]");
    if (!boton || !raiz.contains(boton)) return;
    const lista = items();
    const desde = lista.indexOf(boton.closest("[data-orden-item]"));
    const paso = Number(boton.dataset.mover);
    const hasta = desde + paso;
    if (desde < 0 || hasta < 0 || hasta >= lista.length) return;
    alMover(desde, hasta);
    const movido = items()[hasta];
    const mismo = movido?.querySelector(`[data-mover="${paso}"]`);
    (mismo && !mismo.disabled ? mismo : movido?.querySelector(`[data-mover="${-paso}"]`))?.focus();
    anunciar(hasta, lista.length);
  });

  // Ratón y dedo: Pointer Events desde el asa (touch-action: none solo en ella, así la lista se sigue
  // desplazando con el dedo fuera del asa). La API nativa de drag and drop no funciona en el celular.
  // El resto del arrastre se sigue en `window` (más abajo), aunque el puntero salga de la lista.
  raiz.addEventListener("pointerdown", (e) => {
    const asa = e.target.closest("[data-asa]");
    if (!asa || !raiz.contains(asa) || arrastre || e.button !== 0) return;
    e.preventDefault();
    const item = asa.closest("[data-orden-item]");
    const lista = items();
    if (lista.length < 2) return;
    const caja = item.getBoundingClientRect();
    const fantasma = item.cloneNode(true);
    fantasma.removeAttribute("data-orden-item");
    fantasma.classList.add("fantasma-arrastre");
    fantasma.setAttribute("aria-hidden", "true");
    fantasma.style.width = `${caja.width}px`;
    raiz.append(fantasma); // dentro de la raíz: en el diálogo modal queda en la capa superior
    item.classList.add("hueco-destino");
    arrastre = {
      raiz, item, fantasma, items, alMover, anunciar,
      pointerId: e.pointerId,
      desde: lista.indexOf(item),
      dx: e.clientX - caja.left,
      dy: e.clientY - caja.top,
      x: e.clientX,
      y: e.clientY,
      desplazable: item.closest("[data-desplazable]"),
      frame: 0,
    };
    moverFantasma();
    arrastre.frame = requestAnimationFrame(autodesplazar);
  });
}

window.addEventListener("pointermove", (e) => {
  if (!arrastre || e.pointerId !== arrastre.pointerId) return;
  arrastre.x = e.clientX;
  arrastre.y = e.clientY;
  moverFantasma();
  actualizarDestino();
});
window.addEventListener("pointerup", (e) => {
  if (arrastre && e.pointerId === arrastre.pointerId) terminarArrastre(true);
});
window.addEventListener("pointercancel", (e) => {
  if (arrastre && e.pointerId === arrastre.pointerId) terminarArrastre(false);
});

function moverFantasma() {
  const { fantasma, x, y, dx, dy } = arrastre;
  fantasma.style.left = `${x - dx}px`;
  fantasma.style.top = `${y - dy}px`;
}

/** Lleva el hueco a la posición de la foto que está bajo el puntero. */
function actualizarDestino() {
  const { item, items, x, y } = arrastre;
  const lista = items();
  const destino = lista.find((otro) => {
    if (otro === item) return false;
    const r = otro.getBoundingClientRect();
    return x >= r.left && x <= r.right && y >= r.top && y <= r.bottom;
  });
  if (!destino) return;
  const antes = lista.indexOf(item) > lista.indexOf(destino);
  destino.parentElement.insertBefore(item, antes ? destino : destino.nextElementSibling);
}

/** Cerca del borde superior o inferior de la zona desplazable, la desplaza sola mientras se arrastra. */
function autodesplazar() {
  if (!arrastre) return;
  const zona = 48;
  const contenedor = arrastre.desplazable ?? document.scrollingElement;
  const r = arrastre.desplazable ? arrastre.desplazable.getBoundingClientRect() : { top: 0, bottom: window.innerHeight };
  const paso = arrastre.y < r.top + zona ? -10 : arrastre.y > r.bottom - zona ? 10 : 0;
  if (paso) {
    contenedor.scrollBy(0, paso);
    actualizarDestino();
  }
  arrastre.frame = requestAnimationFrame(autodesplazar);
}

function terminarArrastre(aplicar) {
  const { raiz, item, fantasma, items, alMover, anunciar, desde, frame } = arrastre;
  arrastre = null;
  const teniaFoco = raiz.contains(document.activeElement);
  cancelAnimationFrame(frame);
  fantasma.remove();
  item.classList.remove("hueco-destino");
  // El clic que sigue a soltar no debe llegar a nadie (p. ej. al fondo del diálogo, que lo cerraría).
  const bloquear = (e) => { e.stopPropagation(); e.preventDefault(); };
  window.addEventListener("click", bloquear, true); // en fase de captura: antes que nadie
  setTimeout(() => window.removeEventListener("click", bloquear, true), 0);

  const lista = items();
  const hasta = lista.indexOf(item);
  if (!aplicar || hasta === desde) {
    // Cancelado (Escape o pointercancel) o sin cambios: el hueco vuelve a su sitio.
    const resto = lista.filter((otro) => otro !== item);
    resto[0].parentElement.insertBefore(item, resto[desde] ?? null);
    return;
  }
  // Quien usa la lista reordena sus datos y la repinta entera: el DOM movido a mano se descarta.
  alMover(desde, hasta);
  anunciar(hasta, lista.length);
  // Si el foco estaba en la lista y se perdió al repintar, pasa a un botón de la foto movida.
  if (teniaFoco && !raiz.contains(document.activeElement)) {
    items()[hasta]?.querySelector("[data-mover]:not([disabled])")?.focus();
  }
}

// Escape cancela el arrastre sin cerrar el diálogo.
window.addEventListener("keydown", (e) => {
  if (!arrastre || e.key !== "Escape") return;
  e.preventDefault();
  e.stopPropagation();
  terminarArrastre(false);
}, true);

// ---------- Descripción en dos partes (RF-35): alta y edición ----------

const MAX_DESCRIPCION = 2000; // igual que en app/schemas.py
const MAX_RESUMEN = 95; // más caracteres ocupan más de 2 líneas en la ficha

/**
 * Cuenta lo que se guardaría: sin espacios ni líneas vacías en los extremos y por caracteres, no por
 * unidades UTF-16 (un emoji cuenta 1, como en el servidor). El cuadro no lleva `maxlength`, que
 * cortaría en silencio un texto pegado.
 */
function actualizarCuentaDescripcion(campo) {
  const texto = campo.value.trim();
  const total = [...texto].length;
  const resumen = [...texto.split("\n")[0].trim()].length;
  const miles = (n) => n.toLocaleString("es-CO", { useGrouping: "always" });
  const caja = campo.closest("[data-descripcion]");
  caja.querySelector("[data-cuenta]").textContent =
    `Primer párrafo: ${miles(resumen)} ${resumen === 1 ? "carácter" : "caracteres"} · Total: ${miles(total)} de ${miles(MAX_DESCRIPCION)}`;
  // Sin cifras y solo si cambia: el lector de pantalla lo lee al pasar el límite, no en cada tecla.
  const avisos = [];
  if (resumen > MAX_RESUMEN) avisos.push(`El primer párrafo pasa de ${MAX_RESUMEN} caracteres: ocupará más de 2 líneas en la ficha.${total > MAX_DESCRIPCION ? "" : " Puedes guardarlo así."}`);
  if (total > MAX_DESCRIPCION) avisos.push(`La descripción pasa de ${miles(MAX_DESCRIPCION)} caracteres: acórtala para poder guardar.`);
  const aviso = caja.querySelector("[data-aviso]");
  if (aviso.textContent !== avisos.join(" ")) aviso.textContent = avisos.join(" ");
  aviso.classList.toggle("agotado", total > MAX_DESCRIPCION);
}

for (const id of ["form-nuevo", "form-editar"]) {
  const campo = $(id).elements.descripcion;
  campo.addEventListener("input", () => actualizarCuentaDescripcion(campo));
  // "reset" llega antes de que el formulario se vacíe.
  $(id).addEventListener("reset", () => setTimeout(() => actualizarCuentaDescripcion(campo)));
  actualizarCuentaDescripcion(campo);
}

// ---------- Diálogo de edición de un producto (RF-22) y sus fotos ----------

const CAMPOS_EDITABLES = ["nombre", "descripcion", "categoria_id", "precio", "stock"];
const CAMPOS_NUMERICOS = ["categoria_id", "precio", "stock"];

let idProductoFotos = null; // producto abierto en el diálogo
let valoresIniciales = {}; // lo que mostraba el formulario al abrir: solo se envía lo que cambie
let abiertoDesdeFoto = false; // para devolver el foco al cerrar
let guardandoEdicion = false; // con el PATCH en curso, el diálogo no se cierra

function valoresFormulario() {
  const campos = $("form-editar").elements;
  return Object.fromEntries(CAMPOS_EDITABLES.map((nombre) => [nombre, campos[nombre].value]));
}

function camposModificados() {
  const campos = $("form-editar").elements;
  const actuales = valoresFormulario();
  // badInput: un número a medio escribir tiene value "", pero es algo escrito.
  return CAMPOS_EDITABLES.filter((n) => actuales[n] !== valoresIniciales[n] || campos[n].validity.badInput);
}

/** Error dentro del diálogo: el toast quedaría detrás de la ventana modal. Sin texto, lo oculta. */
function mostrarErrorEdicion(mensaje = "") {
  $("error-edicion").textContent = mensaje;
  $("error-edicion").hidden = !mensaje;
}

/** Error de las fotos del producto `id`: en su diálogo si sigue abierto y, si no, en un toast. */
function avisarErrorFotos(id, mensaje, tipo = "error") {
  if (idProductoFotos === id && $("dialogo-fotos").open) mostrarErrorEdicion(mensaje);
  else mostrarToast(mensaje, tipo);
}

function abrirEdicion(id, desdeFoto = false) {
  const p = estado.productos.find((x) => x.id === id);
  if (!p) return;
  idProductoFotos = id;
  abiertoDesdeFoto = desdeFoto;
  const campos = $("form-editar").elements;
  campos.categoria_id.innerHTML = opcionesCategorias(p.categoria_id);
  for (const nombre of CAMPOS_EDITABLES) campos[nombre].value = p[nombre];
  // Se lee del formulario: el cuadro de texto normaliza los saltos de línea, y eso no es un cambio.
  valoresIniciales = valoresFormulario();
  actualizarCuentaDescripcion(campos.descripcion);
  $("dialogo-fotos-titulo").textContent = `Editar ${p.nombre}`;
  mostrarErrorEdicion();
  renderDialogoFotos();
  $("dialogo-fotos").showModal();
  $("dialogo-fotos").querySelector("[data-desplazable]").scrollTop = 0;
}

/** X, Escape o fondo: con cambios sin guardar, pide confirmación (RF-22 CA10). */
function intentarCerrarEdicion() {
  if (guardandoEdicion) return;
  if (camposModificados().length && !confirm("Hay cambios sin guardar. ¿Cerrar sin guardarlos?")) return;
  $("dialogo-fotos").close();
}

async function guardarEdicion(e) {
  e.preventDefault();
  if (guardandoEdicion) return;
  const id = idProductoFotos;
  const campos = camposModificados();
  if (!campos.length) return $("dialogo-fotos").close();

  const valores = valoresFormulario();
  const cambios = Object.fromEntries(
    campos.map((n) => [n, CAMPOS_NUMERICOS.includes(n) ? Number(valores[n]) : valores[n]]),
  );
  guardandoEdicion = true;
  $("guardar-edicion").disabled = true;
  mostrarErrorEdicion();
  try {
    const actualizado = await adminApi(`/api/productos/${id}`, { method: "PATCH", body: JSON.stringify(cambios) });
    const p = estado.productos.find((x) => x.id === id);
    // Las fotos no: la respuesta podría pisar un orden que aún se está guardando.
    const { imagenes, imagen_url, ...datos } = actualizado;
    Object.assign(p, datos);
    actualizarFila(p, campos);
    if (campos.includes("categoria_id")) renderCategorias(); // contadores de productos
    $("dialogo-fotos").close();
    mostrarToast(`Cambios de "${p.nombre}" guardados`);
  } catch (err) {
    mostrarErrorEdicion(err.message); // el formulario no se toca: no se pierde lo escrito
  } finally {
    guardandoEdicion = false;
    $("guardar-edicion").disabled = false;
  }
}

$("form-editar").addEventListener("submit", guardarEdicion);

// El foco vuelve a la fila: la miniatura puede haberse repintado mientras el diálogo estaba abierto.
$("dialogo-fotos").addEventListener("close", () => {
  const selector = abiertoDesdeFoto ? "[data-fotos]" : "[popovertarget]";
  document.querySelector(`#tabla tr[data-id="${idProductoFotos}"] ${selector}`)?.focus();
});

/** Galería del producto: cada foto con "Eliminar"; se ordena arrastrando; "Agregar fotos" admite varias a la vez. */
function renderDialogoFotos() {
  const p = estado.productos.find((x) => x.id === idProductoFotos);
  if (!p) {
    $("dialogo-fotos").close();
    return;
  }
  const fotos = p.imagenes;
  const lleno = fotos.length >= MAX_FOTOS_PRODUCTO;
  $("dialogo-fotos-contenido").innerHTML = `
    <p class="meta mb-4 mt-1 text-sm"><span class="num">${fotos.length} de ${MAX_FOTOS_PRODUCTO}</span> fotos. La primera es la principal: se ve en el catálogo, el carrito y al compartir.${fotos.length > 1 ? " Arrastra una foto por su asa, o usa las flechas, para cambiar el orden: se guarda solo." : ""}</p>
    ${fotos.length
      ? `<ul data-lista-orden class="grid grid-cols-2 gap-3 sm:grid-cols-4">${fotos.map((f, i) => htmlItemOrdenable(
          i,
          fotos.length,
          htmlFoto({ ...p, imagen_url: f.url }, { clase: "miniatura w-full", alt: `Foto ${i + 1} de ${p.nombre}` }),
          `<button type="button" data-eliminar-foto="${f.id}" class="${BOTON_TABLA} btn-peligro">Eliminar</button>`,
        )).join("")}</ul>`
      : '<p class="meta text-sm">Este producto todavía no tiene fotos propias.</p>'}
    <div class="mt-4 flex items-center justify-end gap-3">
      ${lleno
        ? '<p class="meta text-sm">Alcanzaste el máximo de fotos: elimina alguna para agregar otras.</p>'
        : `<label class="btn btn-secundario cursor-pointer">
        Agregar fotos
        <input type="file" data-foto accept="image/jpeg,image/png,image/webp,image/avif" multiple class="sr-only"
          aria-label="Agregar fotos a ${escaparHTML(p.nombre)}">
      </label>`}
    </div>`;
}

/** Tras subir o eliminar: cambia solo las fotos, en el diálogo y en su fila (RF-22 CA9). */
function aplicarFotos(id, { imagenes, imagen_url }) {
  const p = estado.productos.find((x) => x.id === id);
  if (!p) return;
  Object.assign(p, { imagenes, imagen_url });
  actualizarMiniaturaFila(p);
  if (idProductoFotos === id && $("dialogo-fotos").open) renderDialogoFotos();
}

/** Relee las fotos del producto. De la lista de admin: el GET público da 404 si está inactivo. */
async function recargarFotos(id) {
  const productos = await adminApi("/api/productos?incluir_inactivos=true");
  const actual = productos.find((x) => x.id === id);
  if (actual) aplicarFotos(id, actual);
}

// Guardado automático del orden (RF-19 CA6): el diálogo cambia al momento (optimista) y los PUT van
// de uno en uno; mientras uno está en curso, los movimientos se acumulan y solo se envía el último orden.
const ordenesPendientes = new Set(); // ids de productos con un orden sin enviar
// id de producto → { imagenes, imagen_url } del último orden que el servidor guardó, para deshacer si falla.
const ordenesConfirmados = new Map();
let guardadoDeOrden = Promise.resolve(); // se espera antes de subir o eliminar fotos
let guardandoOrden = false;

function moverFotoDelDialogo(desde, hasta) {
  const p = estado.productos.find((x) => x.id === idProductoFotos);
  if (!ordenesConfirmados.has(p.id)) ordenesConfirmados.set(p.id, { imagenes: p.imagenes, imagen_url: p.imagen_url });
  p.imagenes = moverEnLista(p.imagenes, desde, hasta);
  renderDialogoFotos();
  ordenesPendientes.add(p.id);
  if (!guardandoOrden) guardadoDeOrden = guardarOrdenes();
}

async function guardarOrdenes() {
  guardandoOrden = true;
  try {
    while (ordenesPendientes.size) {
      const [id] = ordenesPendientes;
      ordenesPendientes.delete(id);
      const p = estado.productos.find((x) => x.id === id);
      if (!p) continue;
      try {
        const actualizado = await adminApi(`/api/productos/${id}/imagenes/orden`, {
          method: "PUT",
          body: JSON.stringify({ imagen_ids: p.imagenes.map((f) => f.id) }),
        });
        // Lo guardado pasa a ser el punto al que volver, aunque ya haya otro orden en cola:
        // si el siguiente PUT falla, se vuelve a este, que es el que tiene el servidor.
        ordenesConfirmados.set(id, { imagenes: actualizado.imagenes, imagen_url: actualizado.imagen_url });
        if (ordenesPendientes.has(id)) continue; // ya hay otro orden: se envía en la siguiente vuelta
        ordenesConfirmados.delete(id);
        // Solo las fotos: la respuesta puede ser anterior a un "Guardar cambios" y traer datos viejos.
        Object.assign(p, { imagenes: actualizado.imagenes, imagen_url: actualizado.imagen_url });
        actualizarMiniaturaFila(p);
      } catch (err) {
        ordenesPendientes.delete(id);
        Object.assign(p, ordenesConfirmados.get(id) ?? {});
        ordenesConfirmados.delete(id);
        avisarErrorFotos(id, `No se pudo guardar el orden de las fotos: ${err.message}`, "error");
        actualizarMiniaturaFila(p);
        if (idProductoFotos === id && $("dialogo-fotos").open) renderDialogoFotos();
        // 422: la galería cambió en otra pestaña; se relee solo este producto, para no borrar lo escrito.
        if (err.status === 422) await recargarFotos(id).catch((e) => avisarErrorFotos(id, e.message));
      }
    }
  } finally {
    guardandoOrden = false;
  }
}

hacerOrdenable($("dialogo-fotos"), moverFotoDelDialogo);

// Escape pasa por la confirmación. Se frena ya en "keydown": Chrome no deja cancelar dos "cancel"
// seguidos sin otra interacción. Durante un arrastre, Escape solo lo cancela (listener de window).
// En `document`: al repintar la galería, el foco puede quedar en el <body>.
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || !$("dialogo-fotos").open) return;
  e.preventDefault();
  if (!e.repeat) intentarCerrarEdicion();
});
// El resto de peticiones de cierre del navegador (p. ej. "Atrás" en Android).
$("dialogo-fotos").addEventListener("cancel", (e) => {
  e.preventDefault();
  if (!arrastre) intentarCerrarEdicion();
});

$("dialogo-fotos").addEventListener("change", async (e) => {
  const campo = e.target.closest("[data-foto]");
  const archivos = [...(campo?.files ?? [])];
  if (!archivos.length) return;
  const id = idProductoFotos;
  campo.disabled = true;
  mostrarErrorEdicion();
  try {
    await guardadoDeOrden; // primero el orden pendiente, para no pisarlo con la respuesta
    const p = await subirFotos(id, archivos);
    mostrarToast(`${archivos.length === 1 ? "Foto agregada" : `${archivos.length} fotos agregadas`} a "${p.nombre}"`);
    aplicarFotos(id, p);
  } catch (err) {
    avisarErrorFotos(id, `No se pudieron subir las fotos: ${err.message}`);
    campo.value = "";
    campo.disabled = false;
  }
});

async function eliminarFoto(boton) {
  const p = estado.productos.find((x) => x.id === idProductoFotos);
  if (!confirm(`¿Eliminar esta foto de "${p.nombre}"?\n\nSi es la principal, la siguiente pasa a ser la principal.`)) return;
  boton.disabled = true;
  mostrarErrorEdicion();
  try {
    await guardadoDeOrden; // primero el orden pendiente, para no pisarlo al recargar
    await adminApi(`/api/productos/${p.id}/imagenes/${boton.dataset.eliminarFoto}`, { method: "DELETE" });
    mostrarToast(`Foto de "${p.nombre}" eliminada`);
    await recargarFotos(p.id); // el DELETE no devuelve nada
  } catch (err) {
    avisarErrorFotos(p.id, err.message);
    boton.disabled = false;
  }
}

// Un arrastre para seleccionar texto que termina fuera no es un clic en el fondo.
let pulsadoEnFondo = false;
$("dialogo-fotos").addEventListener("pointerdown", (e) => {
  pulsadoEnFondo = e.target === e.currentTarget;
});

$("dialogo-fotos").addEventListener("click", (e) => {
  // Un clic en el fondo (fuera del contenido) también cierra el diálogo.
  const fondo = e.target === e.currentTarget && pulsadoEnFondo;
  if (fondo || e.target.closest("[data-cerrar-fotos]")) return intentarCerrarEdicion();
  const eliminar = e.target.closest("[data-eliminar-foto]");
  if (eliminar) return eliminarFoto(eliminar);
});

$("tabla").addEventListener("click", (e) => {
  const fila = e.target.closest("tr");
  if (e.target.closest("[data-fotos]")) return abrirEdicion(Number(fila.dataset.id), true);
  // Elegir una acción cierra el menú y devuelve el foco a su botón (también al cerrar el diálogo).
  const menu = e.target.closest(".menu-acciones");
  if (menu && e.target.closest("button")) {
    menu.hidePopover();
    fila.querySelector("[popovertarget]").focus();
  }
  if (e.target.closest("[data-editar]")) return abrirEdicion(Number(fila.dataset.id));
  const desactivar = e.target.closest("[data-desactivar]");
  if (desactivar) return desactivarProducto(fila, desactivar);
  if (e.target.closest("[data-eliminar-definitivo]")) return abrirEliminarDefinitivo(fila);
  const reactivar = e.target.closest("[data-reactivar]");
  if (reactivar) return reactivarProducto(fila, reactivar);
  const guardar = e.target.closest("[data-guardar]");
  if (guardar) return guardarProducto(fila, guardar);
});

// ---------- Nuevo producto: vista previa ordenable (RF-19 CA7 y CA8) ----------

// FileList es de solo lectura: el orden elegido vive aquí. Cada `url` es un blob: que se libera al cambiar.
let fotosNuevas = []; // [{ archivo, url }]

function limpiarVistaPrevia() {
  for (const foto of fotosNuevas) URL.revokeObjectURL(foto.url);
  fotosNuevas = [];
  renderVistaPrevia();
}

function renderVistaPrevia() {
  const vista = $("vista-previa-fotos");
  vista.hidden = !fotosNuevas.length;
  vista.classList.remove("sr-only");
  vista.querySelector("[data-anuncio-orden]").textContent = ""; // que un aviso igual al anterior se vuelva a leer
  const demasiadas = fotosNuevas.length > MAX_FOTOS_PRODUCTO;
  vista.querySelector("[data-aviso-fotos]").textContent = demasiadas
    ? `Elegiste ${fotosNuevas.length} fotos: el máximo es ${MAX_FOTOS_PRODUCTO}.`
    : fotosNuevas.length > 1 ? "Arrastra una foto por su asa, o usa las flechas, para cambiar el orden." : "";
  vista.querySelector("[data-aviso-fotos]").classList.toggle("agotado", demasiadas);
  vista.querySelector("[data-lista-orden]").innerHTML = fotosNuevas.map(({ archivo, url }, i) => htmlItemOrdenable(
    i,
    fotosNuevas.length,
    htmlFoto({ nombre: archivo.name, imagen_url: url }, { clase: "miniatura w-full", alt: `Foto ${i + 1}: ${archivo.name}` }),
    "",
    `<button type="button" data-quitar-foto class="btn-quitar-foto" aria-label="Quitar la foto ${i + 1}">${SVG_BASURERO}</button>`,
  )).join("");
}

/** Quita una foto elegida antes de crear el producto (RF-19 CA10): sin confirmación, aún no se ha subido. */
function quitarFotoNueva(indice) {
  const [foto] = fotosNuevas.splice(indice, 1);
  URL.revokeObjectURL(foto.url);

  // El selector nativo sigue contando la selección original: se le deja solo lo que queda.
  const selector = $("form-nuevo").foto;
  const quedan = new DataTransfer();
  for (const { archivo } of fotosNuevas) quedan.items.add(archivo);
  selector.files = quedan.files;

  renderVistaPrevia();
  const vista = $("vista-previa-fotos");
  if (!fotosNuevas.length) {
    // Oculta a la vista, pero no con `hidden`: así la región aria-live puede anunciar la última.
    vista.hidden = false;
    vista.classList.add("sr-only");
  }
  const basureros = vista.querySelectorAll("[data-quitar-foto]");
  (basureros[Math.min(indice, basureros.length - 1)] ?? selector).focus();
  vista.querySelector("[data-anuncio-orden]").textContent = `Foto ${indice + 1} quitada. Quedan ${fotosNuevas.length}.`;
}

$("vista-previa-fotos").addEventListener("click", (e) => {
  const boton = e.target.closest("[data-quitar-foto]");
  if (!boton || arrastre) return; // repintar a mitad de un arrastre lo dejaría sin su foto
  quitarFotoNueva([...e.currentTarget.querySelectorAll("[data-quitar-foto]")].indexOf(boton));
});

hacerOrdenable($("vista-previa-fotos"), (desde, hasta) => {
  fotosNuevas = moverEnLista(fotosNuevas, desde, hasta);
  renderVistaPrevia();
});

// Una selección nueva reemplaza la anterior, como el selector nativo.
$("form-nuevo").foto.addEventListener("change", (e) => {
  for (const foto of fotosNuevas) URL.revokeObjectURL(foto.url);
  fotosNuevas = [...e.target.files].map((archivo) => ({ archivo, url: URL.createObjectURL(archivo) }));
  renderVistaPrevia();
});

// form.reset() (tras crear) y cualquier otro reinicio del formulario vacían la vista previa.
$("form-nuevo").addEventListener("reset", limpiarVistaPrevia);

$("form-nuevo").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.target;
  if (fotosNuevas.length > MAX_FOTOS_PRODUCTO) {
    mostrarToast(`Un producto admite como máximo ${MAX_FOTOS_PRODUCTO} fotos: elige menos.`, "error");
    return;
  }
  const datos = Object.fromEntries(new FormData(form));
  const fotos = fotosNuevas.map((f) => f.archivo); // en el orden de la vista previa
  delete datos.foto;
  datos.precio = Number(datos.precio);
  datos.stock = Number(datos.stock);
  datos.categoria_id = Number(datos.categoria_id);
  if (!datos.imagen_url) delete datos.imagen_url;
  let p;
  try {
    p = await adminApi("/api/productos", { method: "POST", body: JSON.stringify(datos) });
  } catch (err) {
    mostrarError(err);
    return;
  }
  form.reset();
  // Primero se crea el producto y después se suben las fotos: si fallan, queda con su placeholder.
  try {
    if (fotos.length) await subirFotos(p.id, fotos);
    mostrarToast(`Producto "${p.nombre}" creado`);
  } catch (err) {
    mostrarToast(`Producto "${p.nombre}" creado, pero las fotos no se subieron: ${err.message}`, "error");
  }
  await cargarTodo().catch((err) => mostrarError(err));
});

// ---------- Categorías ----------

async function renombrarCategoria(item, boton) {
  const campo = item.querySelector('[name="nombre"]');
  if (!campo.reportValidity()) return;
  boton.disabled = true;
  try {
    const c = await adminApi(`/api/categorias/${item.dataset.id}`, {
      method: "PATCH",
      body: JSON.stringify({ nombre: campo.value }),
    });
    mostrarToast(`Categoría renombrada a "${c.nombre}"`);
    await cargarTodo();
  } catch (err) {
    mostrarError(err);
    boton.disabled = false;
  }
}

async function eliminarCategoria(item, boton) {
  const nombre = item.dataset.nombre;
  if (!confirm(`¿Eliminar la categoría "${nombre}"?\n\nSolo se puede si no tiene productos, ni activos ni inactivos.`)) return;
  boton.disabled = true;
  try {
    await adminApi(`/api/categorias/${item.dataset.id}`, { method: "DELETE" });
    mostrarToast(`Categoría "${nombre}" eliminada`);
    await cargarTodo();
  } catch (err) {
    mostrarError(err);
    boton.disabled = false;
  }
}

$("lista-categorias").addEventListener("click", (e) => {
  const item = e.target.closest("li");
  const renombrar = e.target.closest("[data-renombrar]");
  if (renombrar) return renombrarCategoria(item, renombrar);
  const eliminar = e.target.closest("[data-eliminar-categoria]");
  if (eliminar) return eliminarCategoria(item, eliminar);
});

$("form-categoria").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.target;
  try {
    const c = await adminApi("/api/categorias", {
      method: "POST",
      body: JSON.stringify({ nombre: form.nombre.value }),
    });
    form.reset();
    mostrarToast(`Categoría "${c.nombre}" creada`);
    await cargarTodo();
  } catch (err) {
    mostrarError(err);
  }
});

// ---------- Configuración (RF-14 y RF-24) ----------

/** Lo que hay guardado, para enviar solo lo que cambie (RF-24 CA6). */
let negocioGuardado = {};

const CAMPOS_VENDEDOR = ["vendedor_tipo", "vendedor_nombre", "vendedor_nit"];

/** Los campos públicos del formulario; los del vendedor van aparte (RF-24 CA6). */
function camposNegocio() {
  return [...$("form-negocio").querySelectorAll("input")].filter((c) => !CAMPOS_VENDEDOR.includes(c.name));
}

function camposVendedor() {
  return CAMPOS_VENDEDOR.map((nombre) => $("form-negocio").elements[nombre]);
}

// Lo guardado del vendedor; null mientras no se haya podido leer, y entonces ni se edita ni se envía.
let vendedorGuardado = null;
let peticionVendedor = 0; // una respuesta tardía (de otro token) se descarta

function rotularVendedor() {
  const empresa = $("form-negocio").elements.vendedor_tipo.value === "empresa";
  $("rotulo-vendedor-nombre").textContent = empresa ? "Razón social" : "Nombre completo";
}

$("form-negocio").elements.vendedor_tipo.addEventListener("change", rotularVendedor);

/** Lee la ruta privada. Conserva lo escrito sin guardar, salvo en los campos de `guardados`. */
async function cargarVendedor(guardados = []) {
  const peticion = ++peticionVendedor;
  const aviso = $("aviso-vendedor");
  try {
    const vendedor = await adminApi("/api/configuracion/vendedor");
    if (peticion !== peticionVendedor) return;
    for (const campo of camposVendedor()) {
      const intacto = !vendedorGuardado || campo.value.trim() === vendedorGuardado[campo.name];
      if (intacto || guardados.includes(campo.name)) campo.value = vendedor[campo.name];
      campo.disabled = false;
    }
    vendedorGuardado = vendedor;
    aviso.hidden = true;
  } catch (err) {
    if (peticion !== peticionVendedor) return;
    vendedorGuardado = null;
    for (const campo of camposVendedor()) {
      campo.value = campo.name === "vendedor_tipo" ? "natural" : "";
      campo.disabled = true;
    }
    // Sin ADMIN_TOKEN en el servidor (403) tampoco se guarda lo demás: el motivo ya está en #aviso-admin.
    aviso.textContent = err.status === 403
      ? "No se pueden ver ni editar los datos del vendedor: la administración está cerrada."
      : `No se pueden ver ni editar los datos del vendedor: ${err.message.replace(/\.$/, "")}. Los demás datos se guardan igual.`;
    aviso.hidden = false;
  }
  rotularVendedor();
}

async function cargarConfiguracion() {
  const config = await api("/api/configuracion");
  $("whatsapp-numero").value = config.whatsapp_numero;
  for (const campo of camposNegocio()) campo.value = config[campo.name];
  negocioGuardado = config;
  // Se habilita al cargar: con el formulario en blanco por un fallo no se debe guardar.
  $("form-negocio").querySelector("button").disabled = false;
}

$("form-negocio").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.target;
  const modificados = (campos, guardado) => campos.filter((campo) => campo.value.trim() !== guardado[campo.name]);
  const cambios = Object.fromEntries(
    [
      ...modificados(camposNegocio(), negocioGuardado),
      ...(vendedorGuardado ? modificados(camposVendedor(), vendedorGuardado) : []),
    ].map((campo) => [campo.name, campo.value.trim()]),
  );
  if (!Object.keys(cambios).length) return mostrarToast("No hay cambios en los datos del negocio");
  const boton = form.querySelector("button");
  boton.disabled = true;
  try {
    negocioGuardado = await adminApi("/api/configuracion", { method: "PATCH", body: JSON.stringify(cambios) });
    for (const campo of camposNegocio()) {
      if (campo.name in cambios) campo.value = negocioGuardado[campo.name];
    }
    mostrarToast("Datos del negocio guardados");
    // El PATCH no los devuelve: se releen para mostrar el NIT con puntos y guion.
    const delVendedor = CAMPOS_VENDEDOR.filter((nombre) => nombre in cambios);
    if (delVendedor.length) await cargarVendedor(delVendedor);
  } catch (err) {
    mostrarError(err);
  } finally {
    boton.disabled = false;
  }
});

$("form-configuracion").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.target;
  if (!form.reportValidity()) return;
  const boton = form.querySelector("button");
  boton.disabled = true;
  try {
    const c = await adminApi("/api/configuracion", {
      method: "PATCH",
      body: JSON.stringify({ whatsapp_numero: form.whatsapp_numero.value }),
    });
    $("whatsapp-numero").value = c.whatsapp_numero; // normalizado por el servidor
    mostrarToast(`WhatsApp de la tienda: ${c.whatsapp_numero}`);
  } catch (err) {
    mostrarError(err);
  } finally {
    boton.disabled = false;
  }
});

cargarTodo().catch((err) => mostrarError(err));
cargarConfiguracion().catch((err) => mostrarError(err));
cargarVendedor();
