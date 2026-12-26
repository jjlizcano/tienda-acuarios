// Utilidades compartidas entre la tienda y el panel de administración.
"use strict";

const formatoCOP = new Intl.NumberFormat("es-CO", {
  style: "currency",
  currency: "COP",
  maximumFractionDigits: 0,
});

function cop(valor) {
  return formatoCOP.format(valor);
}

function escaparHTML(texto) {
  return String(texto ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

/**
 * fetch + JSON con mensajes de error legibles (incluye los 422 de FastAPI).
 * Con un FormData como body, el navegador pone el Content-Type multipart (subida de fotos).
 */
async function api(url, opciones = {}) {
  const json = !(opciones.body instanceof FormData);
  let resp;
  try {
    resp = await fetch(url, {
      ...opciones,
      headers: { ...(json ? { "Content-Type": "application/json" } : {}), ...(opciones.headers || {}) },
    });
  } catch {
    // Red caída: el mensaje del navegador ("Failed to fetch") no está en español (RF-31 CA2).
    throw new Error("No hay conexión con la tienda. Revisa tu internet.");
  }
  const datos = await resp.json().catch(() => null);
  if (!resp.ok) {
    let mensaje = `Error ${resp.status}`;
    const detalle = datos?.detail;
    if (typeof detalle === "string") mensaje = detalle;
    else if (Array.isArray(detalle)) {
      mensaje = detalle.map((d) => d.msg.replace(/^Value error, /, "")).join(" · ");
    }
    const error = new Error(mensaje);
    error.status = resp.status; // p. ej. para recargar los datos ante un 422 (RF-19)
    error.cabeceras = resp.headers; // p. ej. Retry-After o X-Intentos-Restantes (RF-27 CA8)
    throw error;
  }
  return datos;
}

let temporizadorToast;
function mostrarToast(mensaje, tipo = "ok") {
  const toast = document.getElementById("toast");
  if (!toast) return;
  toast.textContent = mensaje;
  toast.classList.toggle("border-rose-700/60", tipo === "error");
  toast.classList.toggle("border-cyan-800/60", tipo !== "error");
  toast.classList.remove("opacity-0", "translate-y-4");
  clearTimeout(temporizadorToast);
  temporizadorToast = setTimeout(() => toast.classList.add("opacity-0", "translate-y-4"), 3000);
}

// ---------- Pie de página (RF-24): tienda, detalle y páginas nuevas ----------

/**
 * Datos del negocio de /api/configuracion. Lo vacío no se muestra; sin nada, devuelve "".
 * Todo se escapa y solo hay enlaces https (el correo va como texto).
 */
function htmlPie(c) {
  if (!c) return "";
  const dato = (clave) => escaparHTML(c[clave] ?? "");
  const enlace = (url, texto) => /^https:\/\//i.test(url)
    ? `<a href="${escaparHTML(url)}" target="_blank" rel="noopener" class="enlace">${texto}</a>`
    : "";
  const campo = (clave, rotulo) => c[clave] ? `<span class="pie-rotulo">${rotulo}:</span> ${dato(clave)}` : "";
  const numero = /^\d+$/.test(c.whatsapp_numero) ? c.whatsapp_numero : "";
  return [
    ["Contacto", [
      numero && enlace(`https://wa.me/${numero}`, `WhatsApp +${numero}`),
      campo("correo", "Correo"),
      enlace(c.instagram_url, "Instagram"),
    ]],
    ["Visítanos", [
      dato("direccion"),
      campo("horario", "Horario"),
      enlace(c.maps_url, "Ver en Google Maps"),
    ]],
    ["Medios de pago", [
      dato("medios_pago"),
    ]],
  ].map(([titulo, lineas]) => {
    const visibles = lineas.filter(Boolean);
    return visibles.length
      ? `<section><h2>${titulo}</h2><ul>${visibles.map((l) => `<li>${l}</li>`).join("")}</ul></section>`
      : "";
  }).join("");
}

/** Solo rellena los datos del negocio: los enlaces legales del pie son fijos (RF-25 CA2). */
function pintarPie(pie, config) {
  const html = htmlPie(config);
  pie.querySelector("#pie-datos").innerHTML = html && `<div class="pie-grupos">${html}</div>`;
}

/** Para las páginas que no necesitan la configuración para nada más. */
function cargarPie() {
  api("/api/configuracion")
    .then((config) => pintarPie(document.getElementById("pie"), config))
    .catch(() => {}); // sin configuración, el pie queda solo con los enlaces legales
}

// ---------- Fotos de producto (RF-16 CA1 y CA2): tienda e inventario de /admin ----------

/**
 * La semilla y los productos creados sin foto guardan un placeholder de placehold.co (azul, con el nombre).
 * Se compara el host (placehold.co o un subdominio), así que da igual la ruta, la query, la extensión o las mayúsculas.
 */
function esPlaceholder(url) {
  if (!url) return true;
  try {
    const host = new URL(url, window.location.origin).hostname.toLowerCase();
    return host === "placehold.co" || host.endsWith(".placehold.co");
  } catch {
    return false; // URL imposible de interpretar: se intenta cargar y, si falla, actúa el listener "error"
  }
}

// Icono "fish" de Lucide (ISC), en línea con el resto de iconos.
const SVG_SIN_FOTO = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6.5 12c.94-3.46 4.94-6 8.5-6 3.56 0 6.06 2.54 7 6-.94 3.47-3.44 6-7 6s-7.56-2.53-8.5-6Z"/><path d="M18 12v.5"/><path d="M16 17.93a9.77 9.77 0 0 1 0-11.86"/><path d="M7 10.67C7 8 5.58 5.97 2.73 5.5c-1 1.5-1 5 .23 6.5-1.24 1.5-1.24 5-.23 6.5C5.58 18.03 7 16 7 13.33"/><path d="M10.46 7.26C10.2 5.88 9.17 4.24 8 3h5.8a2 2 0 0 1 1.98 1.67l.23 1.4"/><path d="m16.01 17.93-.23 1.4A2 2 0 0 1 13.8 21H9.5a5.4 5.4 0 0 0 1.13-1.31"/></svg>`;

function htmlSinFoto(clase = "") {
  return `<span class="sin-foto ${clase}" role="img" aria-label="Sin foto">${SVG_SIN_FOTO}</span>`;
}

/** Foto del producto, o el placeholder neutro si no tiene foto propia. Si la imagen falla, ver el listener "error". */
function htmlFoto(p, { clase = "", alt = p.nombre, lazy = false } = {}) {
  if (esPlaceholder(p.imagen_url)) return htmlSinFoto(clase);
  return `<img src="${escaparHTML(p.imagen_url)}" alt="${escaparHTML(alt)}" class="${clase}" data-foto-producto
    ${lazy ? 'loading="lazy"' : ""}>`;
}

// Una foto que no carga (borrada, URL rota) se cambia por el placeholder. "error" no burbujea: se escucha en captura.
document.addEventListener("error", (e) => {
  const img = e.target;
  if (img instanceof HTMLImageElement && img.hasAttribute("data-foto-producto")) {
    img.outerHTML = htmlSinFoto(img.className);
  }
}, true);
