"""En copia temporal, ejecutar uv run --with playwright tests/ensayo_tienda.py desde la raíz."""
import json
import os
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path.cwd()))
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

temporal = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
ruta = Path(temporal.name)
for nombre in list(os.environ):
    if nombre.startswith("PEDIDOS_V1_"):
        del os.environ[nombre]
os.environ.update(DATABASE_URL=f"sqlite:///{ruta / 'ensayo.db'}", MEDIA_DIR=str(ruta / "media"),
                  ADMIN_TOKEN="token-de-prueba", WHATSAPP_NUMBER="", URL_PUBLICA="")

from app import capacidad, intenciones
from app.main import app
from app.limites import PEDIDOS


def probar(navegador, cliente, modo, movil, fallo):
    intenciones.fase = intenciones.Fase.TIENDA if modo else intenciones.Fase.TRADICIONAL
    ventana = capacidad.Ventana(100, 200, 300)
    capacidad.presupuesto = capacidad.Presupuesto(ventana, ventana, ventana, 400, 500, 1)
    capacidad.archivo_marcas = ruta / f"marcas-{modo}-{movil}-{fallo}.db"
    PEDIDOS.vaciar()
    contexto = navegador.new_context(is_mobile=movil, has_touch=movil,
        viewport={"width": 390, "height": 844} if movil else {"width": 1366, "height": 768})
    contexto.set_default_timeout(5000)
    errores, altas, mensajes = [], [], []
    contexto.on("weberror", lambda e: errores.append(str(e.error)))
    contexto.add_init_script("""window.open = () => ({
      close(){}, location: {set href(url){ window.navegaciones = (window.navegaciones||0)+1 }}
    });""")
    retenidas, consultas, creados = [], [], []
    retener_catalogo = False

    def red(route):
        req = route.request
        url = urlsplit(req.url)
        if url.netloc != "localhost":
            return route.abort()
        if retener_catalogo and url.path == "/api/productos" and req.frame.page == a:
            retenidas.append(route)
            return
        if url.path.endswith("/consultar"):
            consultas.append(req)
            if fallo == "protocolo" and len(consultas) == 1:
                return route.abort()
            if fallo == "protocolo_429" and len(consultas) == 1:
                return route.fulfill(status=429, headers={"Retry-After": "600"}, body="{}")
            if fallo == "reinicio" and len(consultas) == 2:
                return route.abort()
        if fallo == "politica" and url.path == "/" and req.resource_type == "fetch":
            return route.fulfill(status=200, body='<html data-pedidos="1" data-politica="nueva">')
        contenido = req.post_data_buffer
        if url.path == "/api/pedidos":
            altas.append(req)
            if fallo == "recuperar" and len(altas) == 3:
                # El navegador valida el patrón. Simular validación adicional del servidor.
                contenido = json.dumps(req.post_data_json | {"telefono": "0"}).encode()
            if fallo in ("espera", "fecha", "foco"):
                valor = "999999999999" if fallo == "espera" else "Thu, 01 Jan 2099 00:00:00 GMT"
                return route.fulfill(status=503, headers={"Retry-After": valor}, body="{}")
            if fallo == "cerrar":
                retenidas.append(req)
                return route.abort()
            if fallo in ("ausente", "consentimiento") and len(altas) == 1:
                return route.abort()
        r = cliente.request(req.method, url.path + "?" + url.query, content=contenido,
            headers={k: v for k, v in req.headers.items() if k.startswith(("x-pedido", "idempotency", "content-type"))})
        if url.path == "/api/pedidos":
            mensajes.append(r.status_code)
            if fallo in ("recompra", "agotada") and r.status_code == 201:
                creados.append(r.json())
                if len(creados) == 2:
                    return route.abort()
            if fallo == "url":
                contenido = r.json()
                contenido["whatsapp_url"] = "https://wa.me.example.org/?text=x"
                return route.fulfill(status=201, headers=dict(r.headers), body=json.dumps(contenido))
            if fallo in ("perdida", "directa_perdida", "directa_espera", "pausa") and len(altas) == 1:
                creados.append(r.json())
                return route.abort()
            if fallo in ("carrera", "reinicio"):
                retenidas.append((route, r))
                return
        route.fulfill(status=r.status_code, headers=dict(r.headers), body=r.content)

    if fallo == "bloqueo":
        contexto.add_init_script("indexedDB.open = () => {throw Error()}")
    if fallo == "denegado":
        contexto.add_init_script("""Storage.prototype.getItem = () => {
            throw new DOMException("Acceso denegado", "SecurityError")
        }""")
    if fallo in ("corrupto", "nulo", "invalido"):
        basura = {"corrupto": "{", "nulo": "null", "invalido": '{"1":{"id":1,"cantidad":"2"}}'}
        contexto.add_init_script(
            f"if(location.origin==='http://localhost') localStorage.setItem('acuarios.carrito', {json.dumps(basura[fallo])})"
        )
    if fallo in ("carrera", "foco"):
        contexto.add_init_script("window.BroadcastChannel = undefined")
    contexto.route("**/*", red)
    origen = "http://localhost/"
    producto = next(p for p in cliente.get("/api/productos").json() if p["stock"] >= 2)
    id = producto["id"]
    if fallo == "agotada":
        cambio = cliente.patch(f"/api/productos/{id}", json={"stock": 2},
                               headers={"X-Admin-Token": "token-de-prueba"})
        assert cambio.status_code == 200
        producto = cambio.json()

    def stock():
        return cliente.get(f"/api/productos/{id}").json()["stock"]

    def abrir(nombre):
        p = contexto.new_page()
        if fallo == "protocolo_429":
            p.clock.install()
        p.goto(origen)
        p.wait_for_function("estado.productos.length > 0")
        if nombre == "Uno":
            p.evaluate(f"agregarAlCarrito(estado.productos.find(p=>p.id==={id}))")
        p.evaluate("mostrarEnPanel(false); abrirCarrito(true)")
        if fallo == "protocolo":
            p.get_by_text("Reintentar verificación").click()
        if fallo == "protocolo_429":
            p.get_by_text("Espera a que se habilite", exact=False).first.wait_for()
            boton = p.get_by_text("Reintentar verificación", exact=True)
            assert boton.is_disabled() and p.is_disabled("#btn-finalizar")
            p.clock.fast_forward(590_000)
            assert boton.is_disabled()
            boton.dispatch_event("click")
            p.clock.fast_forward(11_000)
            assert len(consultas) == 1 and boton.is_enabled() and not altas
            boton.click()
        p.wait_for_function("!document.getElementById('btn-finalizar').disabled")
        if fallo in ("protocolo", "protocolo_429"):
            assert len(consultas) == 2
        p.fill('[name=cliente]', nombre)
        p.fill('[name=telefono]', "0000000")
        p.check('[name=autoriza_datos]')
        return p

    print(modo, movil, fallo, flush=True)
    try:
        if fallo == "tope":
            a = contexto.new_page()
            a.add_init_script(f"""localStorage.setItem("acuarios.carrito",
                JSON.stringify({{ {id}: {{ id: {id}, cantidad: 100 }} }}))""")
            assert cliente.patch(f"/api/productos/{id}", json={"stock": 120},
                                 headers={"X-Admin-Token": "token-de-prueba"}).is_success
            a.goto(origen)
            a.wait_for_function("itemsCarrito()[0]?.stock===120")
            assert a.is_disabled('[data-accion="sumar"]') and a.is_disabled("#btn-finalizar")
            return
        if fallo == "legado":
            a = contexto.new_page()
            a.add_init_script(f"""localStorage.setItem("acuarios.carrito",
                JSON.stringify({{ {id}: {{ id: {id}, cantidad: 2 }} }}));
                Storage.prototype.removeItem = () => {{throw Error()}};""")
            a.goto(origen)
            a.wait_for_function("itemsCarrito()[0]?.cantidad===2")
            a.evaluate(f"cambiarCantidad({id}, -1)")
            a.wait_for_function("itemsCarrito()[0]?.cantidad===1")
            a.reload()
            a.wait_for_function("itemsCarrito()[0]?.cantidad===1")
            assert not altas and not errores
            return
        if fallo == "bloqueo":
            a = contexto.new_page()
            a.goto(origen)
            a.wait_for_function("document.querySelector('#intentos').textContent.includes('almacenamiento')")
            assert a.is_disabled("#btn-finalizar") and not altas
            return
        a = abrir("Uno")
        if fallo == "nombre_unicode":
            a.fill('[name=cliente]', " 😀 ")
            a.click("#btn-finalizar")
            a.wait_for_function("document.querySelector('#intentos').textContent.includes('Revisa el nombre')")
            assert not altas and not leer_estado(a)["activa"]
            assert a.evaluate("itemsCarrito()[0].cantidad===1") and a.is_enabled("#btn-finalizar")
            a.fill('[name=cliente]', "😀A")
        if fallo in ("nombre_espacios", "telefono_espacios"):
            if fallo == "nombre_espacios":
                a.fill('[name=cliente]', "\u0085A\u0085")
            else:
                a.fill('[name=telefono]', "0000000\ufeff")
            a.click("#btn-finalizar")
            a.wait_for_function("document.querySelector('#intentos').textContent.includes('Revisa el nombre')")
            assert not altas and not leer_estado(a)["activa"]
            assert a.evaluate("itemsCarrito()[0].cantidad===1") and a.is_enabled("#btn-finalizar")
            # PedidoIn conserva U+FEFF en el nombre y U+0085 en el interior.
            a.fill('[name=cliente]', "\u0085\ufeffA\u0085B\ufeff\u0085")
            a.fill('[name=telefono]', "\u0085000\u00850000\u0085")
        if fallo == "antigua":
            intenciones.fase = intenciones.Fase.OBLIGATORIA
            a.click("#btn-finalizar")
            a.wait_for_function("document.body.textContent.includes('Recarga la tienda')")
            assert mensajes == [422] and stock() == producto["stock"] and not errores
            return
        if fallo == "recargas":
            for _ in range(21):
                a.reload()
                a.evaluate("mostrarEnPanel(false); abrirCarrito(true)")
                a.wait_for_function("!document.getElementById('btn-finalizar').disabled")
            assert len(consultas) == 22 and not altas
            a.fill('[name=cliente]', "Uno")
            a.fill('[name=telefono]', "0000000")
            a.check('[name=autoriza_datos]')
        if fallo == "revision":
            b = abrir("Dos")
            retener_catalogo = True
            b.evaluate(f"cambiarCantidad({id}, 1)")
            a.wait_for_function("itemsCarrito()[0]?.cantidad===2")
            b.evaluate(f"cambiarCantidad({id}, -1)")
            a.wait_for_function("itemsCarrito()[0]?.cantidad===1")
            a.evaluate("document.querySelector('form').requestSubmit()")
            assert "Tus datos no se enviaron" in a.locator("#intentos").text_content()
            assert not altas and not errores
            retener_catalogo = False
            for solicitud in retenidas:
                solicitud.abort()
            return
        if fallo == "foco":
            b = abrir("Dos")
        if fallo in ("denegado", "corrupto", "nulo", "invalido"):
            assert "carrito anterior" in a.locator("#intentos").text_content()
        if fallo in ("directa_perdida", "directa_espera", "recompra", "agotada", "pausa"):
            a.click("#cerrar-carrito")
            a.evaluate(f"abrirDetalle({id}, false, false)")
            a.click("[data-comprar-ahora]")
        elif fallo == "directa":
            a.evaluate(f"comprarAhora(estado.productos.find(p=>p.id==={id}))")
        if fallo == "carrera":
            b = abrir("Dos")
        if fallo == "retirada":
            a.evaluate("""() => {
                const put = IDBObjectStore.prototype.put;
                IDBObjectStore.prototype.put = function(v, ...args) {
                    if (v.activa && !v.activa.alta) {
                        IDBObjectStore.prototype.put = put;
                        document.querySelector('[name=autoriza_datos]').click();
                    }
                    return put.call(this, v, ...args);
                };
            }""")
        if fallo == "rechazo":
            cambio = cliente.patch(f"/api/productos/{id}", json={"stock": 0},
                                   headers={"X-Admin-Token": "token-de-prueba"})
            assert cambio.status_code == 200
        if fallo == "reinicio":
            with a.expect_request("**/api/pedidos"):
                a.evaluate("document.querySelector('form').requestSubmit()")
            a.reload()
            solicitud, _ = retenidas.pop()
            solicitud.abort()
            a.wait_for_function("document.body.innerText.includes('Resultado incierto')")
            assert len(consultas) == 2
            a.wait_for_function("document.body.innerText.includes('Recuperar WhatsApp')", timeout=9000)
            assert a.get_by_text("Recuperar WhatsApp").is_enabled()
            assert len(altas) == 1 and not errores
            return
        a.evaluate("document.querySelector('form').requestSubmit()")
        if fallo == "foco":
            a.wait_for_function("document.body.innerText.includes('Resultado incierto')")
            b.evaluate("window.dispatchEvent(new Event('focus'))")
            b.wait_for_function("document.body.innerText.includes('Consultar')")
            consultar = b.get_by_text("Consultar", exact=True)
            assert consultar.is_disabled()
            a.close()
            b.wait_for_function("""[...document.querySelectorAll('#intentos button')]
                .some(b => b.textContent === 'Consultar' && !b.disabled)""", timeout=8000)
            assert len(consultas) == 2 and not errores
            return
        if fallo == "retirada":
            a.wait_for_function("!estado.enviando")
            assert not altas and not a.is_checked('[name=autoriza_datos]')
            assert not leer_estado(a)["activa"] and a.evaluate("itemsCarrito()[0].cantidad===1")
            assert not errores
            return
        if fallo in ("recompra", "agotada"):
            titulo = a.locator("#confirmacion-titulo")
            enlace = a.locator("#confirmacion-whatsapp")
            a.wait_for_function("window.navegaciones===1 && !estado.enviando")
            assert titulo.text_content() == f"Pedido #{creados[0]['id']} guardado"
            assert enlace.get_attribute("href") == creados[0]["whatsapp_url"]
            a.click("#confirmacion-otra")
            a.fill("#form-pedido [name=cliente]", "Dos")
            a.fill("#form-pedido [name=telefono]", "0000000")
            a.check("#form-pedido [name=autoriza_datos]")
            a.click("#btn-finalizar")
            a.wait_for_function("""[...document.querySelectorAll('#intentos button')]
                .filter(b => b.textContent === 'Recuperar WhatsApp').length === 2""", timeout=9000)
            a.click("#cerrar-carrito")
            if fallo == "agotada":
                a.wait_for_function("document.querySelector('[data-comprar-ahora]').disabled")
                assert stock() == 0 and a.is_visible("[data-ver-pedido]")
                a.click("[data-ver-pedido]")
                assert not a.locator("#intentos").get_by_text("Comprar otra vez").count()
            else:
                a.click("[data-comprar-ahora]")
            assert a.is_disabled("#btn-finalizar") and mensajes == [201, 201]
            assert not titulo.text_content() and enlace.get_attribute("href") is None
            assert a.locator("#intentos").text_content().count("última compra directa") == 1
            a.get_by_text("Recuperar WhatsApp", exact=True).last.click()
            a.fill("dialog [name=cliente]", "Dos")
            a.fill("dialog [name=telefono]", "0000000")
            a.check("dialog [name=autoriza_datos]")
            a.get_by_text("Recuperar enlace").click()
            a.wait_for_function("document.querySelector('#confirmacion-whatsapp').hasAttribute('href')")
            assert titulo.text_content() == f"Pedido #{creados[1]['id']} guardado"
            assert enlace.get_attribute("href") == creados[1]["whatsapp_url"]
            assert mensajes == [201, 201, 200] and len(creados) == 2
            assert altas[2].headers["idempotency-key"] == altas[1].headers["idempotency-key"]
            assert stock() == producto["stock"] - 2 and not errores
            if fallo == "agotada":
                assert "hidden" in a.get_attribute("#confirmacion-otra", "class").split()
                assert a.is_disabled("[data-comprar-ahora]")
                return
            a.click("#cerrar-carrito")
            a.click("[data-ver-pedido]")
            a.get_by_text("Recuperar WhatsApp", exact=True).first.click()
            a.fill("dialog [name=cliente]", "Uno")
            a.fill("dialog [name=telefono]", "0000000")
            a.check("dialog [name=autoriza_datos]")
            a.get_by_text("Recuperar enlace").click()
            a.wait_for_function("url => document.querySelector('#confirmacion-whatsapp').href === url",
                                arg=creados[0]["whatsapp_url"])
            assert titulo.text_content() == f"Pedido #{creados[0]['id']} guardado"
            a.click("#cerrar-carrito")
            a.click("[data-ver-pedido]")
            assert titulo.text_content() == f"Pedido #{creados[1]['id']} guardado"
            assert enlace.get_attribute("href") == creados[1]["whatsapp_url"]
            assert mensajes == [201, 201, 200, 200] and len(creados) == 2
            assert stock() == producto["stock"] - 2 and not errores
            return
        if fallo in ("directa_perdida", "directa_espera", "pausa"):
            if fallo == "directa_espera":
                a.wait_for_function("document.body.innerText.includes('Resultado incierto')")
                a.click("#cerrar-carrito")
                a.click("[data-comprar-ahora]")
                assert a.is_disabled("#btn-finalizar")
            a.wait_for_function("document.body.innerText.includes('Recuperar WhatsApp')", timeout=9000)
            assert a.evaluate("!estado.directa") and a.is_disabled("#btn-finalizar")
            assert len(altas) == 1 and not errores
            assert stock() == producto["stock"] - 1
            if fallo == "pausa":
                intenciones.fase = intenciones.Fase.PAUSA
                for pagina in (origen, f"{origen}producto/{id}"):
                    if a.url != pagina:
                        a.goto(pagina, wait_until="networkidle")
                    antes = len(consultas)
                    a.reload(wait_until="networkidle")
                    print(a.url, "consultas", len(consultas) - antes, "v1",
                          a.locator("html").get_attribute("data-pedidos"), "recuperar",
                          a.get_by_text("Recuperar WhatsApp").count(), flush=True)
                    assert len(consultas) > antes and a.locator("html").get_attribute("data-pedidos") == "1"
                    if pagina == origen:
                        a.evaluate("mostrarEnPanel(false); abrirCarrito(true)")
                    else:
                        assert a.is_disabled("[data-comprar-ahora]")
                        a.click("[data-ver-pedido]")
                    assert "en pausa" in a.locator("#intentos").text_content()
                    assert a.is_disabled("#btn-finalizar")
                    a.get_by_text("Recuperar WhatsApp").click()
                    a.fill("dialog [name=cliente]", "Uno")
                    a.fill("dialog [name=telefono]", "0000000")
                    a.check("dialog [name=autoriza_datos]")
                    a.get_by_text("Recuperar enlace").click()
                    a.wait_for_function(f"estado.confirmaciones[{id}]")
                    assert a.locator("#confirmacion-whatsapp").get_attribute("href") == creados[0]["whatsapp_url"]
                    assert stock() == producto["stock"] - 1 and a.evaluate("!window.navegaciones")
                assert mensajes == [201, 200, 200] and not errores
                intenciones.fase = intenciones.Fase.TIENDA
                a.goto(origen)
                a.wait_for_function("!document.querySelector('#btn-finalizar').disabled")
                assert stock() == producto["stock"] - 1 and not errores
                return
            a.click("#cerrar-carrito")
            a.click("[data-comprar-ahora]")
            a.evaluate("document.querySelector('#btn-finalizar').click()")
            a.wait_for_function("!estado.enviando")
            assert a.is_disabled("#btn-finalizar") and not a.evaluate("estado.directa")
            assert len(altas) == 1 and stock() == producto["stock"] - 1
            a.locator("#intentos").get_by_text("Comprar otra vez", exact=True).click()
            a.wait_for_function("!document.querySelector('#btn-finalizar').disabled")
            a.click("#btn-finalizar")
            a.wait_for_function("window.navegaciones===1")
            assert mensajes.count(201) == len(altas) == 2 and not errores
            assert stock() == producto["stock"] - 2
            return
        if fallo == "politica":
            a.wait_for_function("document.querySelector('#intentos').textContent.includes('política')")
            assert not altas and a.input_value("[name=cliente]") == "Uno"
            assert a.evaluate("!window.navegaciones && itemsCarrito().length===1 && !estado.enviando")
            return
        if fallo in ("espera", "fecha"):
            a.wait_for_function("document.body.innerText.includes('Resultado incierto')")
            activa = leer_estado(a)["activa"]
            assert activa["demora"] == (2147483 if fallo == "espera" else 4)
            if fallo == "fecha":
                a.wait_for_function("document.body.innerText.includes('Aún no consta')", timeout=9000)
                assert not {"demora", "esperarHasta"}.intersection(leer_estado(a)["activa"])
            return
        if fallo == "rechazo":
            a.wait_for_function("itemsCarrito()[0]?.stock===0 && !estado.enviando")
            assert mensajes == [400] and a.is_disabled("#btn-finalizar")
            assert a.evaluate("itemsCarrito()[0].cantidad===1 && !window.navegaciones")
            return
        if fallo == "consentimiento":
            a.uncheck('[name=autoriza_datos]')
            a.check('[name=autoriza_datos]')
            a.wait_for_function("document.body.innerText.includes('Aún no consta')", timeout=9000)
            assert not a.get_by_text("Reintentar con los datos originales").count()
            assert len(altas) == 1 and stock() == producto["stock"]
            return
        if fallo == "carrera":
            b.evaluate("document.querySelector('form').requestSubmit()")
            a.wait_for_function("document.body.innerText.includes('Consultar')")
            a.evaluate(f"agregarAlCarrito(estado.productos.find(p=>p.id==={id}))")
            a.wait_for_function("itemsCarrito().length === 1")
            restar = a.locator('[data-accion="restar"]')
            if restar.is_disabled():
                retenidas.pop()[0].abort()
                raise AssertionError("La pestaña emisora bloqueó una unidad extra")
            restar.click()
            a.wait_for_function("itemsCarrito().length === 0")
            b.evaluate(f"agregarAlCarrito(estado.productos.find(p=>p.id==={id}))")
            b.wait_for_function("itemsCarrito().length === 1")
            b.get_by_text("Consultar", exact=True).click()
            b.wait_for_function("document.body.innerText.includes('Recuperar WhatsApp')")
            a.fill("#form-pedido [name=cliente]", "Borrador")
            route, r = retenidas.pop()
            route.fulfill(status=r.status_code, headers=dict(r.headers), body=r.content)
            a.wait_for_function("!estado.enviando")
            assert a.evaluate("!window.navegaciones && itemsCarrito()[0].cantidad===1")
            assert a.input_value("#form-pedido [name=cliente]") == "Borrador"
        elif fallo == "recuperar":
            a.wait_for_function("window.navegaciones===1")
            a.reload()
            a.evaluate("mostrarEnPanel(false); abrirCarrito(true)")
            a.fill("#form-pedido [name=cliente]", "Borrador")
            recuperar = a.get_by_text("Recuperar WhatsApp", exact=True)
            for nombre, codigo in (("Otro", 409), ("Uno", 422), ("Uno", 200)):
                recuperar.click()
                antes = len(consultas)
                assert a.get_by_role("dialog", name="Recuperar enlace de WhatsApp").is_visible()
                a.fill("dialog [name=cliente]", nombre)
                a.fill("dialog [name=telefono]", "123")
                assert not a.locator("dialog [name=telefono]").evaluate("e => e.checkValidity()")
                a.fill("dialog [name=telefono]", "0000000")
                a.check("dialog [name=autoriza_datos]")
                a.get_by_text("Recuperar enlace").click()
                if codigo != 200:
                    a.wait_for_timeout(4500)
                    assert len(consultas) == antes + 1 and recuperar.is_enabled()
                else:
                    a.wait_for_function("estado.confirmaciones.carrito")
                assert mensajes[-1] == codigo
                assert not {"demora", "esperarHasta"}.intersection(leer_estado(a)["guardadas"][0])
                assert a.input_value("#form-pedido [name=cliente]") == "Borrador"
            assert mensajes == [201, 409, 422, 200]
        elif fallo == "cerrar":
            a.wait_for_function("document.body.innerText.includes('Resultado incierto')")
            a.reload()
            a.evaluate("mostrarEnPanel(false); abrirCarrito(true)")
            a.wait_for_function("document.body.innerText.includes('Aún no consta')", timeout=9000)
            assert not a.get_by_text("Reintentar con los datos originales").count()
            a.on("dialog", lambda d: d.accept())
            a.get_by_text("Cerrar intento").click()
            a.wait_for_function("itemsCarrito().length===1")
            tarde = retenidas.pop()
            r = cliente.post("/api/pedidos", content=tarde.post_data_buffer, headers={
                k: v for k, v in tarde.headers.items()
                if k.startswith(("x-pedido", "idempotency", "content-type"))
            })
            assert r.status_code == 409 and stock() == producto["stock"]
            return
        elif fallo == "url":
            a.wait_for_function("document.body.innerText.includes('Resultado incierto')")
            assert a.evaluate("!window.navegaciones && !estado.confirmaciones.carrito")
        elif fallo == "perdida":
            a.wait_for_function("document.body.innerText.includes('Resultado incierto')")
            a.reload()
            a.wait_for_function("document.body.innerText.includes('Recuperar WhatsApp')", timeout=9000)
            a.reload()
            a.evaluate("mostrarEnPanel(false); abrirCarrito(true)")
            a.get_by_text("Recuperar WhatsApp").click()
            a.fill("dialog [name=cliente]", "Uno")
            a.fill("dialog [name=telefono]", "0000000")
            a.check("dialog [name=autoriza_datos]")
            a.get_by_text("Recuperar enlace").click()
            a.wait_for_function("estado.confirmaciones.carrito")
            assert mensajes == [201, 200] and a.evaluate("!window.navegaciones")
            persistido = a.evaluate("""async () => {
                const db = await new Promise(resolve => {
                    indexedDB.open("acuarios.pedidos").onsuccess = e => resolve(e.target.result);
                });
                const filas = await new Promise(resolve => {
                    db.transaction("tienda").objectStore("tienda").getAll().onsuccess =
                        e => resolve(e.target.result);
                });
                db.close();
                return JSON.stringify([filas, localStorage, sessionStorage]);
            }""")
            assert all(dato not in persistido for dato in ("Uno", "0000000", "wa.me", "telefono"))
            b = contexto.new_page()
            b.goto(origen)
            b.evaluate("mostrarEnPanel(false); abrirCarrito(true)")
            b.get_by_text("Descartar enlace").click()
            a.wait_for_function("!estado.confirmaciones.carrito")
            assert not a.locator("#confirmacion-whatsapp").get_attribute("href")
        elif fallo == "ausente":
            a.get_by_text("Reintentar con los datos originales").click(timeout=9000)
            a.wait_for_function("estado.confirmaciones.carrito")
            assert altas[0].post_data == altas[1].post_data
            assert altas[0].headers["idempotency-key"] == altas[1].headers["idempotency-key"]
        else:
            a.wait_for_function("window.navegaciones === 1")
            assert a.evaluate("itemsCarrito().length") == int(fallo == "directa")
        if fallo == "telefono_espacios":
            a.reload()
            a.evaluate("mostrarEnPanel(false); abrirCarrito(true)")
            a.get_by_text("Recuperar WhatsApp", exact=True).click()
            a.fill("dialog [name=cliente]", "\ufeffA\u0085B\ufeff")
            telefono = a.locator("dialog [name=telefono]")
            telefono.fill("0000000\ufeff")
            assert not telefono.evaluate("e => e.checkValidity()")
            telefono.fill("000\u00850000")
            a.check("dialog [name=autoriza_datos]")
            a.get_by_text("Recuperar enlace").click()
            a.wait_for_function("estado.confirmaciones.carrito")
            assert mensajes == [201, 200] and a.evaluate("!window.navegaciones")
        assert stock() == producto["stock"] - 1
        assert mensajes.count(201) == 1
        assert not errores, errores
    except Exception:
        print(errores, mensajes, "" if a.is_closed() else a.locator("#intentos").text_content())
        raise
    finally:
        contexto.unroute_all(behavior="wait")
        contexto.close()


def leer_estado(pagina):
    return pagina.evaluate("""async () => {
        const db = await new Promise(resolve => {
            indexedDB.open("acuarios.pedidos").onsuccess = e => resolve(e.target.result);
        });
        const fila = await new Promise(resolve => {
            db.transaction("tienda").objectStore("tienda").get("estado").onsuccess =
                e => resolve(e.target.result);
        });
        db.close();
        return fila;
    }""")


if __name__ == "__main__":
    with sync_playwright() as motor, TestClient(app) as cliente:
        navegador = motor.chromium.launch(executable_path=sys.argv[1] if len(sys.argv) > 1 else None)
        probar(navegador, cliente, False, False, "antigua")
        probar(navegador, cliente, True, False, "recargas")
        for modo in (False, True):
            for movil in (False, True):
                probar(navegador, cliente, modo, movil, "directa" if movil else "normal")
        for fallo in ("pausa", "retirada", "directa_perdida", "directa_espera", "recompra", "agotada", "carrera", "perdida", "ausente", "cerrar", "url", "bloqueo", "legado",
                      "consentimiento", "rechazo", "recuperar", "denegado", "corrupto", "nulo",
                      "invalido", "politica", "espera", "fecha", "protocolo", "tope",
                      "revision", "foco", "reinicio", "protocolo_429", "nombre_unicode",
                      "nombre_espacios", "telefono_espacios"):
            probar(navegador, cliente, True, False, fallo)
        navegador.close()
