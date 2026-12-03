"use strict";

const $ = (id) => document.getElementById(id);
const CLAVE_TOKEN = "acuarios.adminToken";

$("token").value = sessionStorage.getItem(CLAVE_TOKEN) || "";
$("token").addEventListener("input", (e) => sessionStorage.setItem(CLAVE_TOKEN, e.target.value));
// El inventario completo (con inactivos) exige el token: se recarga al terminar de escribirlo.
$("token").addEventListener("change", () => cargarInventario().catch((err) => mostrarToast(err.message, "error")));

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

async function cargarInventario() {
  const productos = await adminApi("/api/productos?incluir_inactivos=true");
  $("tabla").innerHTML = productos.map((p) => `
    <tr data-id="${p.id}" data-nombre="${escaparHTML(p.nombre)}" class="hover:bg-slate-900/50 ${p.activo ? "" : "opacity-60"}">
      <td class="px-4 py-3">
        <div class="flex items-center gap-3">
          <img src="${escaparHTML(p.imagen_url)}" alt="" class="size-10 rounded-md object-cover bg-slate-800">
          <span class="font-medium text-white">${escaparHTML(p.nombre)}</span>
          ${p.activo ? "" : '<span class="rounded-full border border-rose-700/60 px-2 py-0.5 text-xs text-rose-300">Inactivo</span>'}
        </div>
      </td>
      <td class="px-4 py-3 text-slate-400">${escaparHTML(p.categoria)}</td>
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

async function eliminarProducto(fila, boton) {
  const nombre = fila.dataset.nombre;
  if (!confirm(`¿Eliminar "${nombre}"?\n\nDejará de verse en la tienda. Los pedidos anteriores no cambian y podrás reactivarlo desde aquí.`)) return;
  boton.disabled = true;
  try {
    await adminApi(`/api/productos/${fila.dataset.id}`, { method: "DELETE" });
    mostrarToast(`"${nombre}" eliminado de la tienda`);
    await cargarInventario();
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
    await cargarInventario();
  } catch (err) {
    mostrarToast(err.message, "error");
    boton.disabled = false;
  }
}

$("tabla").addEventListener("click", async (e) => {
  const fila = e.target.closest("tr");
  const eliminar = e.target.closest("[data-eliminar]");
  if (eliminar) return eliminarProducto(fila, eliminar);
  const reactivar = e.target.closest("[data-reactivar]");
  if (reactivar) return reactivarProducto(fila, reactivar);

  const boton = e.target.closest("[data-guardar]");
  if (!boton) return;
  const precio = fila.querySelector('[name="precio"]');
  const stock = fila.querySelector('[name="stock"]');
  if (!precio.reportValidity() || !stock.reportValidity()) return;

  boton.disabled = true;
  try {
    const p = await adminApi(`/api/productos/${fila.dataset.id}`, {
      method: "PATCH",
      body: JSON.stringify({ precio: Number(precio.value), stock: Number(stock.value) }),
    });
    mostrarToast(`${p.nombre}: ${cop(p.precio)} · ${p.stock} en stock`);
  } catch (err) {
    mostrarToast(err.message, "error");
  } finally {
    boton.disabled = false;
  }
});

$("form-nuevo").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.target;
  const datos = Object.fromEntries(new FormData(form));
  datos.precio = Number(datos.precio);
  datos.stock = Number(datos.stock);
  if (!datos.imagen_url) delete datos.imagen_url;
  try {
    const p = await adminApi("/api/productos", { method: "POST", body: JSON.stringify(datos) });
    form.reset();
    mostrarToast(`Producto "${p.nombre}" creado`);
    cargarInventario();
  } catch (err) {
    mostrarToast(err.message, "error");
  }
});

(async () => {
  const categorias = await api("/api/categorias");
  $("select-categoria").innerHTML = categorias
    .map((c) => `<option value="${escaparHTML(c)}">${escaparHTML(c)}</option>`)
    .join("");
  await cargarInventario();
})().catch((err) => mostrarToast(err.message, "error"));
