// RF-30. Ejecutar en una tienda temporal con catálogo ficticio, antes de pulsar la tarjeta.
// Inyectar este archivo y llamar a probarCaptura(true) para finished inmediato o false para
// demorar la captura nativa. Pulsar la primera tarjeta y, tras 650 ms, ejecutar comprobarViaje().
// Volver con Escape o Atrás y repetir la comprobación. Recargar para restaurar la API.
function probarCaptura(inmediata) {
  const iniciar = document.startViewTransition.bind(document);
  document.startViewTransition = (aplicar) => {
    const demora = () => new Promise((resolver) => setTimeout(resolver, 150));
    let transicion;
    if (inmediata) {
      let terminar;
      const finished = new Promise((resolver) => { terminar = resolver; });
      transicion = { finished, ready: new Promise(() => {}), skipTransition: terminar };
      demora().then(aplicar);
    } else {
      transicion = iniciar(async () => { await demora(); return aplicar(); });
    }
    const inicio = performance.now();
    const cuadros = [];
    const registro = window.ultimoViaje = { cuadros, inmediata };
    transicion.finished.then(() => { registro.finCaptura = performance.now() - inicio; });
    const rect = (nodo) => {
      const { x, y, width, height } = nodo.getBoundingClientRect();
      return [x, y, width, height].map(Math.round);
    };
    const extremo = (nodo) => [rect(nodo), rect(nodo.querySelector(".imagen-producto"))];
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
    return transicion;
  };
}

function comprobarViaje() {
  const { cuadros, origen, destino, fin, inmediata, finCaptura, abre } = window.ultimoViaje;
  function exigir(condicion, mensaje) {
    if (!condicion) throw new Error(mensaje);
  }
  exigir(cuadros.length >= 3 && fin, "No terminó el recorrido");
  if (inmediata) exigir(finCaptura < cuadros[1].ms + 1, "finished no se resolvió al saltar la captura");
  const duracion = fin - cuadros[0].ms;
  exigir(duracion >= 200 && duracion <= 300, "Duración inesperada: " + duracion);
  const cerca = (a, b) => a.every((v, i) => Math.abs(v - b[i]) <= 2);
  exigir(cerca(cuadros[0].caja, origen[0]), "La caja saltó al empezar");
  for (const cuadro of cuadros) {
    exigir(cuadro.visible && cuadro.fotos.length === 1, "Se perdió o duplicó la foto");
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
  exigir(!document.querySelector("[data-viaje-ficha], [data-en-viaje]"), "Quedaron copias");
  return duracion;
}
