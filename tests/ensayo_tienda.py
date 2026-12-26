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
os.environ.update(DATABASE_URL=f"sqlite:///{ruta / 'ensayo.db'}", MEDIA_DIR=str(ruta / "media"),
                  ADMIN_TOKEN="token-de-prueba", WHATSAPP_NUMBER="", URL_PUBLICA="")

from app import intenciones
from app.main import app
from app.limites import PEDIDOS


def probar(navegador, cliente, modo, movil, fallo):
    intenciones.V1_HABILITADA = modo
    PEDIDOS.vaciar()
    contexto = navegador.new_context(is_mobile=movil, has_touch=movil,
        viewport={"width": 390, "height": 844} if movil else {"width": 1366, "height": 768})
    contexto.set_default_timeout(5000)
    errores, altas, mensajes = [], [], []
    contexto.on("weberror", lambda e: errores.append(str(e.error)))
    contexto.add_init_script("""window.open = () => ({
      close(){}, location: {set href(url){ window.navegaciones = (window.navegaciones||0)+1 }}
    });""")
    retenidas = []

    def red(route):
        req = route.request
        url = urlsplit(req.url)
        if url.netloc != "localhost":
            return route.abort()
        if url.path == "/api/pedidos":
            altas.append(req)
            if fallo == "cerrar":
                retenidas.append(req)
                return route.abort()
            if fallo in ("ausente", "consentimiento") and len(altas) == 1:
                return route.abort()
        r = cliente.request(req.method, url.path + "?" + url.query, content=req.post_data_buffer,
            headers={k: v for k, v in req.headers.items() if k.startswith(("x-pedido", "idempotency", "content-type"))})
        if url.path == "/api/pedidos":
            mensajes.append(r.status_code)
            if fallo == "url":
                contenido = r.json()
                contenido["whatsapp_url"] = "https://wa.me.example.org/?text=x"
                return route.fulfill(status=201, headers=dict(r.headers), body=json.dumps(contenido))
            if fallo == "perdida" and len(altas) == 1:
                return route.abort()
            if fallo == "carrera":
                retenidas.append((route, r))
                return
        route.fulfill(status=r.status_code, headers=dict(r.headers), body=r.content)

    if fallo == "bloqueo":
        contexto.add_init_script("indexedDB.open = () => {throw Error()}")
    if fallo == "carrera":
        contexto.add_init_script("window.BroadcastChannel = undefined")
    contexto.route("**/*", red)
    origen = "http://localhost/"
    producto = next(p for p in cliente.get("/api/productos").json() if p["stock"] >= 2)
    id = producto["id"]
    def stock():
        return cliente.get(f"/api/productos/{id}").json()["stock"]

    def abrir(nombre):
        p = contexto.new_page()
        p.goto(origen)
        p.wait_for_function("estado.productos.length > 0")
        if nombre == "Uno":
            p.evaluate(f"agregarAlCarrito(estado.productos.find(p=>p.id==={id}))")
        p.evaluate("mostrarEnPanel(false); abrirCarrito(true)")
        p.wait_for_function("!document.getElementById('btn-finalizar').disabled")
        p.fill('[name=cliente]', nombre)
        p.fill('[name=telefono]', "0000000")
        p.check('[name=autoriza_datos]')
        return p

    print(modo, movil, fallo, flush=True)
    try:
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
        if fallo == "directa":
            a.evaluate(f"comprarAhora(estado.productos.find(p=>p.id==={id}))")
        if fallo == "carrera":
            b = abrir("Dos")
        if fallo == "rechazo":
            cambio = cliente.patch(f"/api/productos/{id}", json={"stock": 0},
                                   headers={"X-Admin-Token": "token-de-prueba"})
            assert cambio.status_code == 200
        a.evaluate("document.querySelector('form').requestSubmit()")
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
            b.evaluate(f"agregarAlCarrito(estado.productos.find(p=>p.id==={id}))")
            b.wait_for_function("itemsCarrito().length === 1")
            b.get_by_text("Consultar", exact=True).click()
            b.wait_for_function("document.body.innerText.includes('Recuperar WhatsApp')")
            route, r = retenidas.pop()
            route.fulfill(status=r.status_code, headers=dict(r.headers), body=r.content)
            a.wait_for_function("!estado.enviando")
            assert a.evaluate("!window.navegaciones && itemsCarrito()[0].cantidad===1")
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
        assert stock() == producto["stock"] - 1
        assert mensajes.count(201) == 1
        assert not errores, errores
    except Exception:
        print(errores, mensajes, a.locator("#intentos").text_content())
        raise
    finally:
        contexto.close()


if __name__ == "__main__":
    with sync_playwright() as motor, TestClient(app) as cliente:
        navegador = motor.chromium.launch(executable_path=sys.argv[1] if len(sys.argv) > 1 else None)
        for modo in (False, True):
            for movil in (False, True):
                probar(navegador, cliente, modo, movil, "directa" if movil else "normal")
        for fallo in ("carrera", "perdida", "ausente", "cerrar", "url", "bloqueo", "legado",
                      "consentimiento", "rechazo"):
            probar(navegador, cliente, True, False, fallo)
        navegador.close()
