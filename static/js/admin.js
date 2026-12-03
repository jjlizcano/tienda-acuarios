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

const CAMPO_TABLA =
  "w-32 rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-sm tabular-nums focus:border-cyan-500 focus:outline-none";

const BOTON_TABLA = "rounded-md bg-slate-800 px-3 py-1.5 text-xs font-semibold";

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
}

function renderSelectNuevo() {
  const select = $("select-categoria");
  const actual = Number(select.value) || null;
  select.innerHTML = opcionesCategorias(actual);
}

function renderInventario() {
  $("tabla").innerHTML = estado.productos.map((p) => `
    <tr data-id="${p.id}" data-nombre="${escaparHTML(p.nombre)}" class="hover:bg-slate-900/50 ${p.activo ? "" : "opacity-60"}">
      <td class="px-4 py-3">
        <div class="flex items-center gap-3">
          <label class="group relative shrink-0 cursor-pointer" title="Cambiar foto">
            <img src="${escaparHTML(p.imagen_url)}" alt="" class="size-10 rounded-md object-cover bg-slate-800">
            <span class="absolute inset-0 grid place-items-center rounded-md bg-slate-950/70 text-[10px] font-semibold text-cyan-300 opacity-0 group-hover:opacity-100">Foto</span>
            <input type="file" data-foto accept="image/jpeg,image/png,image/webp" class="sr-only"
              aria-label="Cambiar foto de ${escaparHTML(p.nombre)}">
          </label>
          <span class="font-medium text-white">${escaparHTML(p.nombre)}</span>
          ${p.activo ? "" : '<span class="rounded-full border border-rose-700/60 px-2 py-0.5 text-xs text-rose-300">Inactivo</span>'}
        </div>
      </td>
      <td class="px-4 py-3">
        <select name="categoria_id" aria-label="Categoría de ${escaparHTML(p.nombre)}" class="${CAMPO_TABLA} w-44">${opcionesCategorias(p.categoria_id)}</select>
      </td>
      <td class="px-4 py-3"><input name="precio" type="number" min="1" step="1" value="${p.precio}" class="${CAMPO_TABLA}"></td>
      <td class="px-4 py-3"><input name="stock" type="number" min="0" step="1" value="${p.stock}" class="${CAMPO_TABLA} w-20"></td>
      <td class="whitespace-nowrap px-4 py-3 text-right">
        <button type="button" data-guardar class="${BOTON_TABLA} text-cyan-300 hover:bg-cyan-500 hover:text-slate-950">Guardar</button>
        ${p.activo
          ? `<button type="button" data-eliminar class="${BOTON_TABLA} text-rose-300 hover:bg-rose-600 hover:text-white">Eliminar</button>`
          : `<button type="button" data-reactivar class="${BOTON_TABLA} text-emerald-300 hover:bg-emerald-500 hover:text-slate-950">Reactivar</button>`}
      </td>
    </tr>`).join("");
}

function renderCategorias() {
  const usos = {};
  for (const p of estado.productos) usos[p.categoria_id] = (usos[p.categoria_id] ?? 0) + 1;

  $("lista-categorias").innerHTML = estado.categorias.map((c) => {
    const n = usos[c.id] ?? 0;
    return `
    <li data-id="${c.id}" data-nombre="${escaparHTML(c.nombre)}" class="flex flex-wrap items-center gap-2 py-2">
      <input name="nombre" required minlength="2" maxlength="40" value="${escaparHTML(c.nombre)}"
        aria-label="Nombre de la categoría ${escaparHTML(c.nombre)}" class="${CAMPO_TABLA} w-56">
      <span class="w-24 text-xs text-slate-500">${n} producto${n === 1 ? "" : "s"}</span>
      <button type="button" data-renombrar class="${BOTON_TABLA} text-cyan-300 hover:bg-cyan-500 hover:text-slate-950">Renombrar</button>
      <button type="button" data-eliminar-categoria class="${BOTON_TABLA} text-rose-300 hover:bg-rose-600 hover:text-white">Eliminar</button>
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

// ---------- Fotos (RF-12) ----------

const MAX_BYTES_FOTO = 8 * 1024 * 1024; // el servidor responde 413 por encima

/** Sube la foto; el servidor la valida, la reduce a 1200 px y la guarda como WebP. */
function subirFoto(productoId, archivo) {
  if (archivo.size > MAX_BYTES_FOTO) {
    return Promise.reject(new Error("La imagen pesa más de 8 MB"));
  }
  const datos = new FormData();
  datos.append("archivo", archivo);
  return adminApi(`/api/productos/${productoId}/imagen`, { method: "POST", body: datos });
}

$("tabla").addEventListener("change", async (e) => {
  const campo = e.target.closest("[data-foto]");
  const archivo = campo?.files[0];
  if (!archivo) return;
  const fila = campo.closest("tr");
  campo.disabled = true;
  try {
    const p = await subirFoto(fila.dataset.id, archivo);
    mostrarToast(`Foto de "${p.nombre}" actualizada`);
    await cargarTodo();
  } catch (err) {
    mostrarToast(`No se pudo subir la foto: ${err.message}`, "error");
    campo.value = "";
    campo.disabled = false;
  }
});

$("tabla").addEventListener("click", (e) => {
  const fila = e.target.closest("tr");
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
  const foto = form.foto.files[0];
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
  // Primero se crea el producto y después se sube la foto: si falla, queda con su placeholder.
  try {
    if (foto) await subirFoto(p.id, foto);
    mostrarToast(`Producto "${p.nombre}" creado`);
  } catch (err) {
    mostrarToast(`Producto "${p.nombre}" creado, pero la foto no se subió: ${err.message}`, "error");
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
