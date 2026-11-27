"use strict";

const $ = (id) => document.getElementById(id);
const CLAVE_TOKEN = "acuarios.adminToken";

$("token").value = sessionStorage.getItem(CLAVE_TOKEN) || "";
$("token").addEventListener("input", (e) => sessionStorage.setItem(CLAVE_TOKEN, e.target.value));

function adminApi(url, opciones = {}) {
  const token = $("token").value.trim();
  return api(url, {
    ...opciones,
    headers: token ? { "X-Admin-Token": token } : {},
  });
}

const CAMPO_TABLA =
  "w-32 rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-sm tabular-nums focus:border-cyan-500 focus:outline-none";

async function cargarInventario() {
  const productos = await api("/api/productos");
  $("tabla").innerHTML = productos.map((p) => `
    <tr data-id="${p.id}" class="hover:bg-slate-900/50">
      <td class="px-4 py-3">
        <div class="flex items-center gap-3">
          <img src="${escaparHTML(p.imagen_url)}" alt="" class="size-10 rounded-md object-cover bg-slate-800">
          <span class="font-medium text-white">${escaparHTML(p.nombre)}</span>
        </div>
      </td>
      <td class="px-4 py-3 text-slate-400">${escaparHTML(p.categoria)}</td>
      <td class="px-4 py-3"><input name="precio" type="number" min="1" step="1" value="${p.precio}" class="${CAMPO_TABLA}"></td>
      <td class="px-4 py-3"><input name="stock" type="number" min="0" step="1" value="${p.stock}" class="${CAMPO_TABLA} w-20"></td>
      <td class="px-4 py-3 text-right">
        <button type="button" data-guardar class="rounded-md bg-slate-800 px-3 py-1.5 text-xs font-semibold text-cyan-300 hover:bg-cyan-500 hover:text-slate-950">Guardar</button>
      </td>
    </tr>`).join("");
}

$("tabla").addEventListener("click", async (e) => {
  const boton = e.target.closest("[data-guardar]");
  if (!boton) return;
  const fila = boton.closest("tr");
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
