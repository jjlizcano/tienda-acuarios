"use strict";

const $ = (id) => document.getElementById(id);
const CLAVE_TOKEN = "acuarios.adminToken";

const estado = {
  categorias: [], // [{id, nombre}]
  productos: [],
};

$("token").value = sessionStorage.getItem(CLAVE_TOKEN) || "";
$("token").addEventListener("input", (e) => sessionStorage.setItem(CLAVE_TOKEN, e.target.value));
// El inventario completo (con inactivos) exige el token: se recarga al terminar de escribirlo.
$("token").addEventListener("change", () => cargarTodo().catch((err) => mostrarToast(err.message, "error")));

function adminApi(url, opciones = {}) {
  const token = $("token").value.trim();
  return api(url, {
    ...opciones,
    headers: token ? { "X-Admin-Token": token } : {},
  });
}

const CAMPO_TABLA = "campo campo-sm";

const BOTON_TABLA = "btn btn-sm";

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
  estado.productos = await adminApi("/api/productos?incluir_inactivos=true");
  renderSelectNuevo();
  renderInventario();
  renderCategorias();
  if ($("dialogo-fotos").open) renderDialogoFotos();
}

function renderSelectNuevo() {
  const select = $("select-categoria");
  const actual = Number(select.value) || null;
  select.innerHTML = opcionesCategorias(actual);
}

function renderInventario() {
  $("tabla").innerHTML = estado.productos.map((p) => `
    <tr data-id="${p.id}" data-nombre="${escaparHTML(p.nombre)}">
      <td>
        <div class="flex items-center gap-3">
          <button type="button" data-fotos class="group relative shrink-0 cursor-pointer" title="Fotos"
            aria-label="Fotos de ${escaparHTML(p.nombre)} (${p.imagenes.length})">
            ${htmlFoto(p, { clase: `miniatura w-14 max-w-none ${p.activo ? "" : "opacity-50"}`, alt: "" })}
            <span class="velo absolute inset-0 grid place-items-center rounded-[6px] text-xs font-semibold text-white opacity-0 group-hover:opacity-100">Fotos</span>
            ${p.imagenes.length > 1 ? `<span class="contador-fotos num">${p.imagenes.length}</span>` : ""}
          </button>
          <span class="min-w-40 font-semibold ${p.activo ? "" : "meta"}">${escaparHTML(p.nombre)}</span>
          ${p.activo ? "" : '<span class="etiqueta agotado">Inactivo</span>'}
        </div>
      </td>
      <td>
        <select name="categoria_id" aria-label="Categoría de ${escaparHTML(p.nombre)}" class="${CAMPO_TABLA} w-44">${opcionesCategorias(p.categoria_id)}</select>
      </td>
      <td><input name="precio" type="number" min="1" step="1" value="${p.precio}" aria-label="Precio de ${escaparHTML(p.nombre)}" class="${CAMPO_TABLA} w-28"></td>
      <td><input name="stock" type="number" min="0" step="1" value="${p.stock}" aria-label="Stock de ${escaparHTML(p.nombre)}" class="${CAMPO_TABLA} w-20"></td>
      <td class="whitespace-nowrap text-right">
        <button type="button" data-guardar class="${BOTON_TABLA} btn-secundario">Guardar</button>
        ${p.activo
          ? `<button type="button" data-eliminar class="${BOTON_TABLA} btn-peligro">Eliminar</button>`
          : `<button type="button" data-reactivar class="${BOTON_TABLA} btn-secundario disponible">Reactivar</button>`}
      </td>
    </tr>`).join("");
}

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

async function eliminarProducto(fila, boton) {
  const nombre = fila.dataset.nombre;
  if (!confirm(`¿Eliminar "${nombre}"?\n\nDejará de verse en la tienda. Los pedidos anteriores no cambian y podrás reactivarlo desde aquí.`)) return;
  boton.disabled = true;
  try {
    await adminApi(`/api/productos/${fila.dataset.id}`, { method: "DELETE" });
    mostrarToast(`"${nombre}" eliminado de la tienda`);
    await cargarTodo();
  } catch (err) {
    mostrarToast(err.message, "error");
    boton.disabled = false;
  }
}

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
    mostrarToast(err.message, "error");
    boton.disabled = false;
  }
}

async function guardarProducto(fila, boton) {
  const precio = fila.querySelector('[name="precio"]');
  const stock = fila.querySelector('[name="stock"]');
  const categoria = fila.querySelector('[name="categoria_id"]');
  if (!precio.reportValidity() || !stock.reportValidity()) return;

  boton.disabled = true;
  try {
    const p = await adminApi(`/api/productos/${fila.dataset.id}`, {
      method: "PATCH",
      body: JSON.stringify({
        precio: Number(precio.value),
        stock: Number(stock.value),
        categoria_id: Number(categoria.value),
      }),
    });
    mostrarToast(`${p.nombre}: ${p.categoria} · ${cop(p.precio)} · ${p.stock} en stock`);
    await cargarTodo(); // los contadores de categorías pueden cambiar
  } catch (err) {
    mostrarToast(err.message, "error");
    boton.disabled = false;
  }
}

// ---------- Fotos (RF-12 y galería de RF-18) ----------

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

let idProductoFotos = null; // producto abierto en el diálogo de fotos

function abrirFotos(id) {
  idProductoFotos = id;
  renderDialogoFotos();
  $("dialogo-fotos").showModal();
}

/** Galería del producto: cada foto con "Eliminar"; "Agregar fotos" admite varias a la vez. */
function renderDialogoFotos() {
  const p = estado.productos.find((x) => x.id === idProductoFotos);
  if (!p) {
    $("dialogo-fotos").close();
    return;
  }
  const fotos = p.imagenes;
  const lleno = fotos.length >= MAX_FOTOS_PRODUCTO;
  $("dialogo-fotos-contenido").innerHTML = `
    <div class="separado-abajo flex items-center justify-between gap-3 px-5 py-4">
      <h2 id="dialogo-fotos-titulo" class="text-lg font-bold">Fotos de ${escaparHTML(p.nombre)}</h2>
      <button type="button" data-cerrar-fotos aria-label="Cerrar" class="btn-icono">
        <svg class="size-5" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><path d="M6.28 5.22a.75.75 0 0 0-1.06 1.06L8.94 10l-3.72 3.72a.75.75 0 1 0 1.06 1.06L10 11.06l3.72 3.72a.75.75 0 1 0 1.06-1.06L11.06 10l3.72-3.72a.75.75 0 0 0-1.06-1.06L10 8.94 6.28 5.22Z"/></svg>
      </button>
    </div>
    <div class="max-h-[60vh] overflow-y-auto px-5 py-4">
      <p class="meta mb-4 text-sm"><span class="num">${fotos.length} de ${MAX_FOTOS_PRODUCTO}</span> fotos. La primera es la principal: se ve en el catálogo, el carrito y al compartir.</p>
      ${fotos.length
        ? `<ul class="grid grid-cols-2 gap-3 sm:grid-cols-4">${fotos.map((f, i) => `
          <li class="flex flex-col gap-2">
            ${htmlFoto({ ...p, imagen_url: f.url }, { clase: "miniatura w-full", alt: `Foto ${i + 1} de ${p.nombre}` })}
            <span class="meta text-xs">${i === 0 ? "Principal" : `Foto ${i + 1}`}</span>
            <button type="button" data-eliminar-foto="${f.id}" class="${BOTON_TABLA} btn-peligro">Eliminar</button>
          </li>`).join("")}</ul>`
        : '<p class="meta text-sm">Este producto todavía no tiene fotos propias.</p>'}
    </div>
    <div class="flex items-center justify-end gap-3 px-5 pb-5">
      ${lleno
        ? '<p class="meta text-sm">Alcanzaste el máximo de fotos: elimina alguna para agregar otras.</p>'
        : `<label class="btn btn-primario cursor-pointer">
          Agregar fotos
          <input type="file" data-foto accept="image/jpeg,image/png,image/webp,image/avif" multiple class="sr-only"
            aria-label="Agregar fotos a ${escaparHTML(p.nombre)}">
        </label>`}
    </div>`;
}

$("dialogo-fotos").addEventListener("change", async (e) => {
  const campo = e.target.closest("[data-foto]");
  const archivos = [...(campo?.files ?? [])];
  if (!archivos.length) return;
  campo.disabled = true;
  try {
    const p = await subirFotos(idProductoFotos, archivos);
    mostrarToast(`${archivos.length === 1 ? "Foto agregada" : `${archivos.length} fotos agregadas`} a "${p.nombre}"`);
    await cargarTodo(); // repinta la fila y el diálogo
  } catch (err) {
    mostrarToast(`No se pudieron subir las fotos: ${err.message}`, "error");
    campo.value = "";
    campo.disabled = false;
  }
});

async function eliminarFoto(boton) {
  const p = estado.productos.find((x) => x.id === idProductoFotos);
  if (!confirm(`¿Eliminar esta foto de "${p.nombre}"?\n\nSi es la principal, la siguiente pasa a ser la principal.`)) return;
  boton.disabled = true;
  try {
    await adminApi(`/api/productos/${p.id}/imagenes/${boton.dataset.eliminarFoto}`, { method: "DELETE" });
    mostrarToast(`Foto de "${p.nombre}" eliminada`);
    await cargarTodo();
  } catch (err) {
    mostrarToast(err.message, "error");
    boton.disabled = false;
  }
}

$("dialogo-fotos").addEventListener("click", (e) => {
  // Un clic en el fondo (fuera del contenido) también cierra el diálogo.
  if (e.target === e.currentTarget || e.target.closest("[data-cerrar-fotos]")) return $("dialogo-fotos").close();
  const eliminar = e.target.closest("[data-eliminar-foto]");
  if (eliminar) return eliminarFoto(eliminar);
});

$("tabla").addEventListener("click", (e) => {
  const fila = e.target.closest("tr");
  if (e.target.closest("[data-fotos]")) return abrirFotos(Number(fila.dataset.id));
  const eliminar = e.target.closest("[data-eliminar]");
  if (eliminar) return eliminarProducto(fila, eliminar);
  const reactivar = e.target.closest("[data-reactivar]");
  if (reactivar) return reactivarProducto(fila, reactivar);
  const guardar = e.target.closest("[data-guardar]");
  if (guardar) return guardarProducto(fila, guardar);
});

$("form-nuevo").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.target;
  const datos = Object.fromEntries(new FormData(form));
  const fotos = [...form.foto.files];
  delete datos.foto;
  datos.precio = Number(datos.precio);
  datos.stock = Number(datos.stock);
  datos.categoria_id = Number(datos.categoria_id);
  if (!datos.imagen_url) delete datos.imagen_url;
  let p;
  try {
    p = await adminApi("/api/productos", { method: "POST", body: JSON.stringify(datos) });
  } catch (err) {
    mostrarToast(err.message, "error");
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
  await cargarTodo().catch((err) => mostrarToast(err.message, "error"));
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
    mostrarToast(err.message, "error");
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
    mostrarToast(err.message, "error");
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
    mostrarToast(err.message, "error");
  }
});

// ---------- Configuración (RF-14) ----------

async function cargarConfiguracion() {
  const { whatsapp_numero } = await api("/api/configuracion");
  $("whatsapp-numero").value = whatsapp_numero;
}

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
    mostrarToast(err.message, "error");
  } finally {
    boton.disabled = false;
  }
});

cargarTodo().catch((err) => mostrarToast(err.message, "error"));
cargarConfiguracion().catch((err) => mostrarToast(err.message, "error"));
