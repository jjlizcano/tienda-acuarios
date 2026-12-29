// RF-30. Ejecutar en una tienda temporal con catálogo ficticio, antes de pulsar la tarjeta.
// Inyectar este archivo y llamar a probarCaptura(true) o probarCaptura(false). Abrir la primera
// tarjeta. Ejecutar comprobarViaje() al terminar y repetir tras cerrar con Escape o Atrás.
function probarCaptura(inmediata) {
  // Simular los dos fallos anteriores. El movimiento debe ser independiente de ambos.
  document.startViewTransition = (aplicar) => {
    window.usoCaptura = true;
    const demora = new Promise((resolver) => setTimeout(resolver, 150)).then(aplicar);
    return { ready: demora, finished: inmediata ? Promise.resolve() : demora, skipTransition() {} };
  };
  const iniciar = conTransicion;
  conTransicion = (...args) => {
    const inicio = performance.now();
    const cuadros = [];
    const registro = window.ultimoViaje = { cuadros, inmediata };

    const rect = (nodo) => {
      const { x, y, width, height } = nodo.getBoundingClientRect();
      return [x, y, width, height].map(Math.round);
    };
    const extremo = (nodo) => {
      const caja = rect(nodo);
      // La cabecera sticky oculta el borde superior, pero la foto conserva su posición.
      if (nodo.matches(".tarjeta")) {
        const techo = Math.round(document.querySelector(".cabecera").getBoundingClientRect().bottom);
        const recorte = Math.max(0, techo - caja[1]);
        caja[1] += recorte;
        caja[3] -= recorte;
      }
      return [caja, rect(nodo.querySelector(".imagen-producto"))];
    };
    const tarjeta = document.querySelector("#catalogo .tarjeta");
    const ficha = document.querySelector("#detalle-contenido");
    const abre = !ficha.getClientRects().length;
    registro.abre = abre;
    registro.origen = extremo(abre ? tarjeta : ficha);
    function medir() {
      if (registro !== window.ultimoViaje) return;
      const caja = document.querySelector("[data-viaje-ficha]");
      const ms = Math.round(performance.now() - inicio);
      if (caja) {
        if (!cuadros.length) {
          const efectos = caja.getAnimations({ subtree: true }).map((a) => a.effect);
          registro.tiempos = efectos.map((e) => e.getTiming());
          registro.propiedades = efectos.flatMap((e) => e.getKeyframes().flatMap(Object.keys));
        }
        const fotos = [...caja.querySelectorAll(":scope > .imagen-producto")].filter(
          (foto) => Number(getComputedStyle(foto).opacity) > 0);
        const textos = [".tarjeta", ".panel-detalle"].map((selector) =>
          Number(getComputedStyle(caja.querySelector(selector)).opacity));
        const imagen = fotos[0]?.querySelector("img, svg");
        const visible = imagen && getComputedStyle(imagen).visibility === "visible" &&
          (!(imagen instanceof HTMLImageElement) || imagen.naturalWidth > 0);
        cuadros.push({ ms, caja: rect(caja), fotos: fotos.map(rect), visible, textos });
      } else if (cuadros.length || ms > 1000) {
        registro.fin = ms;
        registro.destino = extremo(abre ? ficha : tarjeta);
        return;
      }
      requestAnimationFrame(medir);
    }
    requestAnimationFrame(medir);
    return iniciar(...args);
  };
}

function comprobarViaje() {
  const { cuadros, origen, destino, fin, tiempos, propiedades, abre } = window.ultimoViaje;
  function exigir(condicion, mensaje) {
    if (!condicion) throw new Error(mensaje);
  }
  exigir(cuadros.length >= 3 && fin, "No terminó el recorrido");
  exigir(cuadros[0].ms < 100, "La animación tardó en empezar");
  exigir(!window.usoCaptura, "Se usó una captura nativa");
  const nominal = abre ? 300 : 200;
  exigir(tiempos.length >= 4 && tiempos.every((t) => t.duration === nominal &&
    t.easing.replaceAll(" ", "") === "cubic-bezier(0.05,0.7,0.1,1)"), "Tiempo o curva incorrectos");
  exigir(propiedades.every((p) => ["offset", "computedOffset", "easing", "composite", "transform", "opacity"].includes(p)),
    "El recorrido anima propiedades de diseño");
  const duracion = fin - cuadros[0].ms;
  exigir(duracion >= nominal - 20 && duracion <= nominal + 100, "Duración observada inesperada: " + duracion);
  const cerca = (a, b) => a.every((v, i) => Math.abs(v - b[i]) <= 2);
  exigir(cerca(cuadros[0].caja, origen[0]), "La caja saltó al empezar");
  for (const cuadro of cuadros) {
    exigir(cuadro.visible && cuadro.fotos.length === 1, "Se perdió o duplicó la foto");
    exigir(Math.abs(cuadro.fotos[0][2] - cuadro.fotos[0][3]) <= 2, "Foto deformada");
    exigir(cuadro.textos.filter((v) => v > 0).length === 1, "Relevo incorrecto");
  }
  exigir(cerca(cuadros[0].fotos[0], origen[1]), "La foto saltó al empezar");
  exigir(cuadros.some(({ caja, fotos }) =>
    !cerca(caja, origen[0]) && !cerca(caja, destino[0]) &&
    !cerca(fotos[0], origen[1]) && !cerca(fotos[0], destino[1])), "Sin cuadro intermedio");
  exigir(cuadros.some((c) => c.textos[0]) && cuadros.some((c) => c.textos[1]), "Falta contenido");
  exigir(cuadros[0].textos[abre ? 0 : 1] > 0, "Contenido inicial incorrecto");
  exigir(cuadros.at(-1).textos[abre ? 1 : 0] > 0, "Contenido final incorrecto");
  exigir(Boolean(document.querySelector("#detalle-contenido").offsetWidth) === abre, "Ficha incoherente");
  if (abre) exigir(document.activeElement.matches("[data-cerrar-detalle]"), "La X perdió el foco");
  exigir(!document.querySelector("[data-viaje-ficha], [data-en-viaje], [data-velo-viaje]"), "Quedaron copias");
  return duracion;
}
