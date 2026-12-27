"use strict";

// RF-36. Solo se carga en las plantillas de ensayo. La única autoridad local
// es la fila compartida. Los formularios y enlaces no pasan por esa fila.
const intentos = (() => {
  let bd, canal, vista, copia, aviso = "", bloqueado = false, listo = false;
  let productos = new Map(), actualizado = false, serie = 0;
  let directaPendiente;
  const directasGuardadas = new Map();
  let hidratando = true, consentimiento = 0;
  const politica = document.documentElement.dataset.politica;
  const enPausa = document.documentElement.dataset.pausa === "1";
  const esperando = new Set();
  const maxEspera = 2147483; // Segundos, con margen para los 100 ms del temporizador.
  let repintado, verificando = false, verificarDesde = 0;
  const errorProtocolo = "No se pudo verificar el protocolo de pedidos.";
  const uuid = () => crypto.randomUUID();
  const mismo = (a, b) => a && b && a.clave === b.clave && a.generacion === b.generacion;
  const buscar = (s, i) => mismo(s.activa, i) ? s.activa : s.guardadas.find(g => mismo(g, i));

  function bloquear() {
    copia = null;
    bloqueado = true;
    bd?.close();
    aviso = "No podemos comprobar el almacenamiento de pedidos. Cierra las demás pestañas y recarga.";
    renderCarrito();
  }

  function abrir() {
    return new Promise((resolve, reject) => {
      const solicitud = indexedDB.open("acuarios.pedidos", 1);
      solicitud.onupgradeneeded = () => solicitud.result.createObjectStore("tienda");
      solicitud.onblocked = solicitud.onerror = reject;
      solicitud.onsuccess = () => {
        bd = solicitud.result;
        bd.onversionchange = bd.onclose = bloquear;
        if (bloqueado) bd.close();
        resolve();
      };
    });
  }

  function importar() {
    const inicial = { revision: 0, lineas: {}, activa: null, guardadas: [], importada: false };
    let texto;
    try {
      texto = localStorage.getItem(CLAVE_CARRITO);
    } catch (error) {
      if (error.name !== "SecurityError") throw error;
      aviso = "El navegador bloqueó el acceso al carrito anterior. Revisa tu nueva cesta antes de enviar.";
      return inicial;
    }
    try {
      const anterior = JSON.parse(texto ?? "{}");
      if (!anterior || typeof anterior !== "object" || Array.isArray(anterior)) throw Error();
      const lineas = {};
      for (const [clave, { id, cantidad }] of Object.entries(anterior)) {
        if (!Number.isSafeInteger(id) || id <= 0 || String(id) !== clave ||
            !Number.isSafeInteger(cantidad) || cantidad <= 0) throw Error();
        lineas[id] = cantidad;
      }
      return { ...inicial, lineas, importada: true };
    } catch {
      aviso = "El carrito anterior contiene datos dañados. Revisa tu nueva cesta antes de enviar.";
      return inicial;
    }
  }

  // El callback es síncrono. No publicar ni hacer peticiones hasta complete.
  async function operar(cambiar = () => false) {
    try {
      return await new Promise((resolve, reject) => {
        const tx = bd.transaction("tienda", "readwrite", { durability: "strict" });
        const tabla = tx.objectStore("tienda");
        const lectura = tabla.get("estado");
        let s, cambio;
        lectura.onsuccess = () => {
          try {
            s = lectura.result ?? importar();
            cambio = cambiar(s);
            if (cambio === true) s.revision++;
            if (cambio || !lectura.result) tabla.put(s, "estado");
          } catch {
            tx.abort();
          }
        };
        tx.onabort = reject;
        tx.oncomplete = () => {
          resolve({ s, cambio });
          if (cambio === true) canal?.postMessage("actualizar");
        };
      });
    } catch {
      bloquear();
      throw Error("Almacenamiento no disponible");
    }
  }

  function reconstruir() {
    estado.carrito = {};
    for (const [id, cantidad] of Object.entries(vista.lineas)) {
      const producto = productos.get(+id) ?? {
        id: +id, nombre: "Producto no disponible #" + id, precio: 0, stock: 0, imagen_url: "",
      };
      estado.carrito[id] = { ...producto, cantidad };
    }
    renderCarrito();
  }

  async function completarCatalogo() {
    const turno = ++serie;
    try {
      const lista = await pedirProductos("");
      if (turno === serie) catalogo(lista);
    } catch {
      if (turno === serie) informar("Recarga para actualizar la disponibilidad.");
    }
  }

  function catalogo(lista) {
    serie++;
    if (!vista) return;
    productos = new Map(lista.map(p => [p.id, p]));
    estado.conProductos = new Set(lista.map(p => p.categoria));
    pintarCategorias();
    actualizado = true;
    reconstruir();
    sincronizarDirecta(lista, true);
    if (productoEnDetalle && detalleAbierto()) {
      const vigente = productos.get(productoEnDetalle.id);
      actualizarDetalle(vigente ?? { ...productoEnDetalle, stock: 0 });
      pintar();
      pintarConfirmacion();
    }
  }

  function aplicar(s, forzar = false) {
    if (vista && vista.revision > s.revision) return;
    const cambio = forzar || vista?.revision !== s.revision;
    vista = s;
    if (directaPendiente && !mismo(directaPendiente, s.activa)) {
      const guardada = s.guardadas.find(g => mismo(g, directaPendiente));
      if (guardada) {
        const id = guardada.items[0].producto_id;
        directasGuardadas.set(id, guardada);
        // La consulta confirma la recompra sin devolver su enlace ni su número.
        if (estado.confirmaciones[id] && !mismo(estado.confirmaciones[id], guardada)) {
          ponerConfirmacion(id, null);
          if (productoEnDetalle?.id === id && detalleAbierto()) actualizarDetalle(productoEnDetalle);
        }
        // Al reabrir la ficha durante la consulta pudo cambiar el borrador.
        if (estado.directa?.id === id) estado.directa = null;
      }
      directaPendiente = null;
    }
    for (const [id, referencia] of directasGuardadas) {
      if (!s.guardadas.some(g => mismo(g, referencia))) directasGuardadas.delete(id);
    }
    if (estado.consultaDirecta && !s.guardadas.some(g => mismo(g, estado.consultaDirecta) && !g.dudosa)) {
      estado.consultaDirecta = null;
      pintarConfirmacion();
    }
    if (!mismo(copia, s.activa)) copia = null;
    for (const [id, pedido] of Object.entries(estado.confirmaciones)) {
      if (pedido && !s.guardadas.some(g => mismo(g, pedido) && !g.dudosa)) {
        ponerConfirmacion(id, null);
        if (productoEnDetalle?.id === +id && detalleAbierto()) actualizarDetalle(productoEnDetalle);
      }
    }
    if (!cambio || hidratando) return renderCarrito();
    if (enPausa && productoEnDetalle && detalleAbierto()) actualizarDetalle(productoEnDetalle);
    actualizado = false;
    serie++;
    reconstruir();
    cargarProductos();
  }

  async function editar(producto, delta) {
    if (!vista || bloqueado) return mostrarToast("Espera a que se cargue el carrito.", "error");
    const { s, cambio } = await operar(s => {
      const id = producto.id;
      const cantidad = (s.lineas[id] || 0) + delta;
      if (delta > 0 && cantidad > topeDirecta(productos.get(id) ?? producto)) return false;
      if (cantidad > 0) s.lineas[id] = cantidad;
      else delete s.lineas[id];
      return true;
    });
    if (cambio) ponerConfirmacion("carrito", null);
    aplicar(s);
    if (!cambio) mostrarToast("No hay más unidades disponibles.", "error");
    else if (delta > 0) mostrarToast(producto.nombre + " agregado al carrito");
  }

  function permite(items) {
    return !enPausa && listo && actualizado && !bloqueado && !vista.activa && items.length <= 50 &&
      items.every(i => i.cantidad > 0 && i.cantidad <= topeDirecta(productos.get(i.id) ?? { stock: 0 }));
  }

  function destino(pedido) {
    const numero = new URL(pedido.whatsapp_url).pathname.slice(1);
    return numero ? "Abrir WhatsApp con +" + numero : "Abrir WhatsApp y elegir contacto";
  }

  // PedidoIn recorta White_Space en los extremos. A diferencia de trim(),
  // elimina U+0085 y conserva U+FEFF.
  function recortarExtremos(valor) {
    return valor.replace(/^\p{White_Space}+|\p{White_Space}+$/gu, "");
  }

  function pedidoValido(p, datos) {
    const url = new URL(p.whatsapp_url);
    const entero = n => Number.isSafeInteger(n) && n > 0;
    const cantidades = new Map(datos.items.map(i => [i.producto_id, i.cantidad]));
    return entero(p.id) && p.cliente === recortarExtremos(datos.cliente) &&
      p.telefono === recortarExtremos(datos.telefono) &&
      typeof p.creado_en === "string" && Number.isFinite(Date.parse(p.creado_en)) &&
      /^https:\/\/wa\.me\/(?:\d{7,15})?\?text=/.test(p.whatsapp_url) &&
      url.origin === "https://wa.me" && !!url.searchParams.get("text") && !url.hash &&
      Array.isArray(p.items) && p.items.length === cantidades.size && p.items.every(i =>
        typeof i.nombre === "string" && i.nombre && entero(i.cantidad) &&
        cantidades.get(i.producto_id) === i.cantidad && cantidades.delete(i.producto_id) &&
        entero(i.precio_unitario) && i.subtotal === i.precio_unitario * i.cantidad) &&
      entero(p.total) && p.items.reduce((n, i) => n + i.subtotal, 0) === p.total;
  }

  // Volver a leer la versión publicada sin enviar el formulario ni la clave.
  async function politicaVigente(recuperando = false) {
    const pagina = await fetch("/", { cache: "no-store", redirect: "error", signal: AbortSignal.timeout(10000) });
    const html = await pagina.text();
    const raiz = html.match(/<html\b[^>]*>/i)?.[0];
    return pagina.ok && raiz?.includes('data-pedidos="1"') &&
      (recuperando || !raiz.includes('data-pausa="1"')) && raiz.includes('data-politica="' + politica + '"');
  }

  async function solicitar(i, accion, referencia, cuerpo) {
    const respuesta = await fetch("/api/pedidos" + (cuerpo ? "" : "/" + accion), {
      method: "POST", cache: "no-store", redirect: "error", signal: AbortSignal.timeout(15000),
      headers: { "Idempotency-Key": i.clave, "X-Pedido-Version": "1",
        "X-Pedido-Referencia": referencia, "Content-Type": "application/json" },
      body: cuerpo,
    });
    if (accion === "recuperar" && [409, 422].includes(respuesta.status)) {
      throw Object.assign(Error(), { corregir: true });
    }
    const valor = respuesta.headers.get("Retry-After");
    const espera = /^\d+$/.test(valor) ? Math.min(Number(valor), maxEspera) : 0;
    if (espera > 0) throw Object.assign(Error(), { espera });
    const p = await respuesta.json();
    if (respuesta.headers.get("X-Pedido-Version") !== "1" ||
        respuesta.headers.get("X-Pedido-Referencia") !== referencia ||
        p.version !== 1 || p.referencia !== referencia) throw Error();
    const creada = p.estado === "creada";
    if (p.recuperable === true) {
      if (!creada || typeof p.vence_en !== "string" || !/(Z|\+00:00)$/.test(p.vence_en) ||
          !Number.isFinite(Date.parse(p.vence_en))) throw Error();
    } else if (p.recuperable !== false || p.vence_en !== null) throw Error();
    const codigo = respuesta.status;
    if (!cuerpo) {
      if (codigo === 200 && (creada || p.estado === "cerrada" ||
          (accion === "consultar" && p.estado === "ausente"))) return p;
    } else if (accion !== "recuperar" && codigo === 400 && p.estado === "cerrada" && typeof p.detail === "string") {
      return p;
    } else if ((codigo === 200 || (codigo === 201 && accion !== "recuperar")) &&
        p.repetido === (codigo === 200) && p.recuperable && pedidoValido(p, JSON.parse(cuerpo))) return p;
    throw Error();
  }
  function informar(mensaje) {
    if (bloqueado) return;
    aviso = mensaje;
    pintar();
  }

  function programar(i, segundos) {
    setTimeout(() => {
      const actual = buscar(vista, i);
      if (actual?.esperarHasta && !bloqueado) ejecutar(actual, "consultar");
    }, Math.min(segundos, maxEspera) * 1000 + 100);
  }

  // Una referencia por operación permite que una consulta gane al alta
  // sin invalidar el alta cuando la consulta aún devuelve ausencia.
  async function ejecutar(i, accion, cuerpo, ventana, autorizacion = consentimiento) {
    const referencia = uuid();
    const operacion = cuerpo ? "alta" : accion;
    const turno = i.clave + operacion;
    if ((enPausa && !["consultar", "recuperar"].includes(accion)) ||
        esperando.has(turno) || bloqueado || (!listo && accion !== "consultar")) {
      ventana?.close();
      return;
    }
    esperando.add(turno);
    let navegar = false;
    try {
      if (cuerpo && accion !== "crear") {
        if (!await politicaVigente(accion === "recuperar").catch(() => false)) {
          copia = null;
          informar("Recarga y revisa la política antes de continuar.");
          return;
        }
      }
      const inicio = await operar(s => {
        const actual = buscar(s, i);
        if (!actual || actual.esperarHasta > Date.now() ||
            (s.activa !== actual && !["consultar", "recuperar"].includes(accion)) ||
            (accion === "recuperar" && (actual === s.activa || actual.dudosa)) ||
            (accion === "reintentar" && (!actual.ausente || copia?.cuerpo !== cuerpo ||
              !$("form-pedido").autoriza_datos.checked))) return false;
        actual[operacion] = referencia;
        if (operacion !== "consultar") {
          actual.ausente = false;
          delete actual.consultar;
        }
        return "metadatos";
      });
      aplicar(inicio.s);
      if (!inicio.cambio) return;
      let p, espera, corregir;
      try {
        // IndexedDB puede terminar después de que se retire la autorización.
        if (["crear", "reintentar"].includes(accion) &&
            (autorizacion !== consentimiento || !$("form-pedido").autoriza_datos.checked)) {
          if (accion === "crear") {
            // Nunca salió el primer POST. Devolver solo las unidades congeladas.
            p = { estado: "cerrada", detail: "La autorización cambió. Tus datos no se enviaron." };
          } else {
            // El envío anterior aún podría llegar.
            p = { estado: "ausente" };
          }
        } else {
          p = await solicitar(i, accion, referencia, cuerpo);
        }
      } catch (error) {
        espera = error.espera;
        corregir = error.corregir;
      }
      let mensaje, manual = false, segundos;
      const { s, cambio } = await operar(s => {
        const actual = buscar(s, i);
        if (!actual) return false;
        // Una consulta pudo conciliar la creación antes del 201. Solo se
        // permite mostrar el enlace manual de esa misma alta, nunca navegar.
        if (actual !== s.activa && accion === "crear" && p?.recuperable &&
            actual.origen === referencia && !actual.dudosa) {
          delete actual.origen;
          manual = true;
          return "metadatos";
        }
        if (actual[operacion] !== referencia) return false;
        delete actual[operacion];
        const activa = actual === s.activa;
        if (p || corregir) {
          delete actual.demora;
          delete actual.esperarHasta;
        }
        if (corregir) {
          mensaje = "Verifica el nombre y el teléfono exactos. Si el problema continúa, contacta con la tienda.";
          return "metadatos";
        }
        if (!p) {
          segundos = Math.max(espera || 0, Math.min(120, (actual.demora || 2) * 2));
          actual.demora = segundos;
          actual.esperarHasta = Date.now() + segundos * 1000;
          mensaje = activa ? "Resultado incierto. Consultaremos de nuevo. No repitas la compra." :
            "No se pudo recuperar. Verifica los datos exactos o contacta con la tienda.";
          return true;
        }
        if (!activa) {
          if (p.estado !== "creada") {
            actual.dudosa = true;
            delete actual.alta;
            mensaje = "El pedido ya constaba creado. Contacta con la tienda antes de volver a comprar.";
            return true;
          }
          if (p.recuperable) {
            manual = !!cuerpo && !actual.dudosa;
            return "metadatos";
          }
          s.guardadas.splice(s.guardadas.indexOf(actual), 1);
          mensaje = "La reserva ya no se puede recuperar. Contacta con la tienda.";
          return true;
        }
        if (p.estado === "ausente") {
          actual.ausente = true;
          mensaje = "Aún no consta el pedido. Puede seguir en camino.";
          return true;
        }
        s.activa = null;
        if (p.estado === "cerrada") {
          if (!i.directa) for (const { producto_id: id, cantidad } of i.items) {
            s.lineas[id] = (s.lineas[id] || 0) + cantidad;
          }
          mensaje = p.detail || "Intento cerrado sin pedido. Revisa las cantidades.";
        } else if (p.recuperable) {
          s.guardadas.push({ clave: i.clave, generacion: i.generacion, directa: i.directa,
            items: i.items, vence: p.vence_en, origen: actual.alta });
          mensaje = "Pedido guardado. Abrir WhatsApp no envía el mensaje.";
          navegar = accion === "crear" && !p.repetido;
          manual = !!cuerpo;
        } else mensaje = "Pedido registrado sin reserva vigente. Contacta con la tienda.";
        return true;
      });
      aplicar(s);
      if (!cambio) return;
      if (p && accion === "consultar") {
        listo = true;
        if (aviso === errorProtocolo) aviso = "";
        renderCarrito();
      }
      if (mensaje) informar(mensaje);
      if (segundos) programar(i, segundos);
      if (manual && !bloqueado) {
        // Incluye descartes y expiraciones de otras pestañas, incluso sin canal.
        const { s: ultima } = await operar();
        aplicar(ultima);
        if (!ultima.guardadas.some(g => mismo(i, g) && !g.dudosa)) return;
        if (i.directa) {
          estado.idDirecta = i.items[0].producto_id;
          estado.directa = null;
        }
        const form = $("form-pedido");
        if (navegar && datos(form, i.items) === cuerpo) form.reset();
        const reciente = i.directa && directasGuardadas.get(estado.idDirecta);
        mostrarConfirmacion({ ...p, clave: i.clave, generacion: i.generacion }, i.directa,
          reciente && !mismo(i, reciente));
        if (navegar && ventana) {
          ventana.opener = null;
          ventana.location.href = p.whatsapp_url;
          ventana = null;
        }
      }
      return p;
    } finally {
      ventana?.close();
      esperando.delete(turno);
      pintar();
    }
  }

  function datos(form, items) {
    return JSON.stringify({ cliente: form.cliente.value, telefono: form.telefono.value,
      autoriza_datos: form.autoriza_datos.checked, items });
  }

  async function enviar(form, items, directa) {
    if (estado.enviando) return;
    if (!permite(itemsPanel())) return informar("Tus datos no se enviaron. Revisa el carrito compartido.");
    const revision = vista.revision;
    const autorizacion = consentimiento;
    const cuerpo = datos(form, items);
    const telefono = recortarExtremos(form.telefono.value);
    if ([...recortarExtremos(form.cliente.value)].length < 2 ||
        !/^[\d\p{White_Space}+()-]{7,30}$/u.test(telefono) ||
        !/^\d{7,15}$/.test(telefono.replace(/\D/g, ""))) {
      informar("Revisa el nombre y el teléfono (7 a 15 dígitos).");
      return;
    }
    estado.enviando = true;
    let ventana = window.open("", "_blank");
    renderCarrito();
    try {
      // Verificar antes de congelar la cesta para no dejar una intención sin enviar.
      if (!await politicaVigente().catch(() => false)) {
        informar("No se pudo comprobar la política. Tus datos no se enviaron. Revisa la política antes de continuar.");
        return;
      }
      if (autorizacion !== consentimiento || !form.autoriza_datos.checked) {
        informar("La autorización cambió. Tus datos no se enviaron.");
        return;
      }
      const { s, cambio } = await operar(s => {
        if (s.activa || s.revision !== revision) return false;
        s.activa = { clave: uuid(), generacion: revision + 1, items, directa };
        if (!directa) s.lineas = {};
        return true;
      });
      aplicar(s);
      if (!cambio) {
        informar("Tus datos no se enviaron. Revisa el carrito compartido.");
        return;
      }
      if (autorizacion === consentimiento && form.autoriza_datos.checked) {
        copia = Object.freeze({ ...s.activa, cuerpo });
      }
      if (directa) directaPendiente = s.activa;
      const envio = ejecutar(s.activa, "crear", cuerpo, ventana, autorizacion);
      ventana = null;
      await envio;
    } finally {
      ventana?.close();
      estado.enviando = false;
      renderCarrito();
    }
  }

  async function recuperar(i) {
    const dialogo = document.createElement("dialog");
    dialogo.setAttribute("aria-label", "Recuperar enlace de WhatsApp");
    dialogo.className = "m-auto p-5 rounded-xl";
    dialogo.innerHTML = '<form class="space-y-3"><p>Repite el nombre y el teléfono exactos, incluidos espacios y signos.</p></form>';
    const form = dialogo.querySelector("form");
    for (const label of $("form-pedido").querySelectorAll("label")) form.append(label.cloneNode(true));
    form.reset();
    form.telefono.maxLength = 30;
    form.telefono.pattern = String.raw`(?=(?:\D*\d){7,15}\D*$)[\d\p{White_Space}+\(\)\-]+`;
    form.telefono.title = "Usa de 7 a 15 dígitos";
    form.insertAdjacentHTML("beforeend", '<button class="btn btn-primario">Recuperar enlace</button> <button type="button" class="btn">Cancelar</button>');
    form.lastElementChild.onclick = () => dialogo.close();
    dialogo.onclose = () => dialogo.remove();
    form.onsubmit = async evento => {
      evento.preventDefault();
      const cuerpo = datos(form, i.items);
      dialogo.close();
      const respuesta = await ejecutar(i, "consultar");
      if (respuesta?.recuperable) await ejecutar(i, "recuperar", cuerpo);
    };
    document.body.append(dialogo);
    dialogo.showModal();
  }

  function pintar() {
    const panel = $("intentos");
    panel.textContent = aviso;
    if (vista && Object.keys(vista.lineas).length > 50) {
      panel.textContent = [aviso, "Reduce el carrito a 50 productos distintos."].filter(Boolean).join(" ");
    }
    if (enPausa) panel.prepend("Pedidos en pausa. Puedes consultar y recuperar reservas vigentes. ");
    panel.hidden = !panel.textContent && !vista?.activa && !vista?.guardadas.length;
    if (!vista || bloqueado) return;
    clearTimeout(repintado);
    const ahora = Date.now();
    const fechas = [vista.activa, ...vista.guardadas].map(i => i?.esperarHasta);
    if (!listo) fechas.push(verificarDesde);
    const proxima = Math.min(...fechas.filter(fecha => fecha > ahora));
    if (Number.isFinite(proxima)) {
      repintado = setTimeout(pintar, Math.min(proxima - Date.now(), maxEspera * 1000) + 50);
    }
    function boton(texto, accion, deshabilitado = false) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "btn enlace mr-2";
      b.textContent = texto;
      b.onclick = accion;
      b.disabled = deshabilitado;
      panel.append(b);
    }
    function resumen(i, texto) {
      const linea = document.createElement("p");
      linea.textContent = texto + (i.directa ? " · Comprar ahora · " : " · Carrito · ") +
        i.items.map(x => (productos.get(x.producto_id)?.nombre || "#" + x.producto_id) + " × " + x.cantidad).join(", ");
      panel.append(linea);
    }
    const i = vista.activa;
    if (!listo && !hidratando && !i) {
      const enEspera = verificarDesde > ahora;
      if (enEspera) panel.append(" Espera a que se habilite el botón para volver a verificar. ");
      boton("Reintentar verificación", verificar, verificando || enEspera);
    }
    if (i) {
      resumen(i, "En verificación. Los extras tienen disponibilidad provisional");
      const pausa = i.esperarHasta > Date.now();
      boton("Consultar", () => ejecutar(i, "consultar"), pausa);
      if (!enPausa && i.ausente && mismo(copia, i) && $("form-pedido").autoriza_datos.checked) {
        boton("Reintentar con los datos originales", () => ejecutar(i, "reintentar", copia.cuerpo), pausa || !!estado.enviando);
      }
      if (!enPausa) boton("Cerrar intento", () => {
        if (confirm("Puede impedir que se guarde un envío en curso. No cancela un pedido ya creado. ¿Cerrar intento?")) ejecutar(i, "cerrar");
      }, pausa || !listo);
    }
    for (const g of vista.guardadas) {
      const ultima = g.directa && mismo(g, directasGuardadas.get(g.items[0].producto_id));
      const texto = ultima ? "Pedido guardado (última compra directa de este producto en esta página)" : "Pedido guardado";
      resumen(g, g.dudosa ? "Contacta con la tienda" : texto);
      if (!g.dudosa) boton("Recuperar WhatsApp", () => recuperar(g), !listo || g.esperarHasta > Date.now());
      const producto = productoEnDetalle;
      if (!enPausa && estado.panelDirecta && !estado.directa && producto?.stock > 0 &&
          producto.id === estado.idDirecta && !estado.confirmaciones[producto.id] &&
          ultima && g.items[0].producto_id === producto.id) {
        boton("Comprar otra vez", () => comprarAhora(producto, true), !!i || !listo);
      }
      boton("Descartar enlace", async () => {
        const { s } = await operar(s => {
          s.guardadas = s.guardadas.filter(x => !mismo(x, g));
          return true;
        });
        aplicar(s);
        informar("Referencia eliminada de este navegador.");
      });
    }
  }

  async function releer(consultar = false) {
    if (!bd || bloqueado) return;
    const { s } = await operar();
    aplicar(s);
    if (!consultar) return;
    for (const i of [s.activa, ...s.guardadas]) {
      if (!i || i.dudosa) continue;
      if (i.esperarHasta > Date.now()) programar(i, (i.esperarHasta - Date.now()) / 1000);
      else await ejecutar(i, "consultar");
    }
  }

  async function verificar() {
    if (verificando || bloqueado || listo || Date.now() < verificarDesde) return;
    verificando = true;
    pintar();
    try {
      const prueba = await solicitar({ clave: uuid() }, "consultar", uuid());
      if (prueba.estado !== "ausente") throw Error();
      listo = true;
      if (aviso === errorProtocolo) aviso = "";
    } catch (error) {
      if (error.espera) verificarDesde = Date.now() + error.espera * 1000;
      if (!aviso) aviso = errorProtocolo;
    } finally {
      verificando = false;
      renderCarrito();
    }
  }

  async function iniciar() {
    try {
      await abrir();
      const { s } = await operar();
      if (s.importada) {
        try { localStorage.removeItem(CLAVE_CARRITO); } catch { /* La fila ya existe. */ }
      }
      try {
        canal = new BroadcastChannel("acuarios.pedidos");
        canal.onmessage = () => releer();
      } catch { /* También se relee al recuperar el foco y en cada escritura. */ }
      window.addEventListener("focus", () => releer());
      window.addEventListener("pageshow", e => releer(e.persisted));
      $("form-pedido").autoriza_datos.addEventListener("change", () => {
        consentimiento++;
        copia = null;
        pintar();
      });
      if (!politica || document.documentElement.dataset.pedidos !== "1") return bloquear();
      aplicar(s);
      await releer(true);
      hidratando = false;
      aplicar(vista, true);
      // Una consulta correlacionada ya prueba el protocolo. Si la activa falla,
      // su propio sondeo mantiene el aviso y habilita el envío cuando vuelva.
      if (!vista.activa && !listo) await verificar();
    } catch {
      if (!bd || !vista) {
        bloquear();
        cargarProductos();
      }
      else informar("No se pudo verificar el protocolo. Recarga antes de hacer un pedido.");
    }
  }

  function directaGuardada(id) {
    if (!enPausa) return directasGuardadas.has(id);
    return vista?.guardadas.some(g => g.directa && !g.dudosa && g.items[0].producto_id === id);
  }

  return { enPausa, directaGuardada, iniciar, enviar, editar, pintar, permite, catalogo, completarCatalogo, destino };
})();
