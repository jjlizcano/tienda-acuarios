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
  const resp = await fetch(url, {
    ...opciones,
    headers: { ...(json ? { "Content-Type": "application/json" } : {}), ...(opciones.headers || {}) },
  });
  const datos = await resp.json().catch(() => null);
  if (!resp.ok) {
    let mensaje = `Error ${resp.status}`;
    const detalle = datos?.detail;
    if (typeof detalle === "string") mensaje = detalle;
    else if (Array.isArray(detalle)) {
      mensaje = detalle.map((d) => d.msg.replace(/^Value error, /, "")).join(" · ");
    }
    throw new Error(mensaje);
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
