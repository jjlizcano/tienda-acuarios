from app import intenciones
from app.legal import VERSION_PRIVACIDAD


def test_plantillas_solo_anuncian_v1_en_ensayos(client, monkeypatch):
    for habilitada in (False, True):
        monkeypatch.setattr(intenciones, "fase", intenciones.Fase.TIENDA if habilitada
                            else intenciones.Fase.TRADICIONAL)
        for ruta in ("/", "/producto/1"):
            pagina = client.get(ruta).text
            assert ('data-pedidos="1"' in pagina) == habilitada
            assert (f'data-politica="{VERSION_PRIVACIDAD}"' in pagina) == habilitada
            assert ('id="btn-finalizar" disabled' in pagina) == habilitada
            assert ("intentos.js" in pagina) == habilitada
            if habilitada:
                scripts = [pagina.index(f'<script src="/static/js/{nombre}.js?v=')
                           for nombre in ("comun", "intentos", "tienda")]
                assert scripts == sorted(scripts)
                assert client.get("/static/js/intentos.js").status_code == 200
