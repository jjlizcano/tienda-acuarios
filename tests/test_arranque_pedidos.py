"""RF-36. Cada reinicio usa un proceso nuevo y la misma historia temporal."""
import os
import subprocess
import sys
from uuid import uuid4

import pytest

from app import capacidad, intenciones


CONFIGURACION = {
    "PEDIDOS_V1_FASE": "TIENDA",
    "PEDIDOS_V1_NUEVAS_CLAVE": "11",
    "PEDIDOS_V1_NUEVAS_IP": "12",
    "PEDIDOS_V1_NUEVAS_GLOBAL": "13",
    "PEDIDOS_V1_CONSULTAS_CLAVE": "21",
    "PEDIDOS_V1_CONSULTAS_IP": "22",
    "PEDIDOS_V1_CONSULTAS_GLOBAL": "23",
    "PEDIDOS_V1_EXISTENTES_CLAVE": "31",
    "PEDIDOS_V1_EXISTENTES_IP": "32",
    "PEDIDOS_V1_EXISTENTES_GLOBAL": "33",
    "PEDIDOS_V1_DIARIO": "41",
    "PEDIDOS_V1_TOTAL": "42",
    "PEDIDOS_V1_RESERVA_BYTES": "43",
}


def test_presupuesto_completo():
    assert intenciones.configuracion_inicial({}) == (intenciones.Fase.TRADICIONAL, None)
    assert intenciones.configuracion_inicial(CONFIGURACION) == (
        intenciones.Fase.TIENDA,
        capacidad.Presupuesto(capacidad.Ventana(11, 12, 13), capacidad.Ventana(21, 22, 23),
                              capacidad.Ventana(31, 32, 33), 41, 42, 43),
    )
    with pytest.raises(ValueError, match="desconocida"):
        intenciones.configuracion_inicial(CONFIGURACION | {"PEDIDOS_V1_EXTRA": "1"})


@pytest.mark.parametrize("campo", CONFIGURACION)
def test_no_admite_campos_ausentes_o_vacios(campo):
    parcial = CONFIGURACION.copy()
    del parcial[campo]
    for entorno in (parcial, parcial | {campo: ""}):
        with pytest.raises(ValueError, match=campo):
            intenciones.configuracion_inicial(entorno)


@pytest.mark.parametrize("valor", ["0", "-1", "+1", " 1", "1.5", "1_0", "１", str(2**63), "9" * 5000])
def test_limite_invalido(valor):
    with pytest.raises(ValueError, match="PEDIDOS_V1_TOTAL"):
        intenciones.configuracion_inicial(CONFIGURACION | {"PEDIDOS_V1_TOTAL": valor})


def test_reinicios_y_reversion(tmp_path):
    bd = tmp_path / "reinicios.db"
    entorno = dict(os.environ, DATABASE_URL=f"sqlite:///{bd}", MEDIA_DIR=str(tmp_path / "media"))
    clave = str(uuid4())
    for fase in ("ENSAYO_OPCIONAL", "TRADICIONAL", "tienda", "PAUSA_PREVIA", "OBLIGATORIA",
                 "TIENDA", "PAUSA"):
        proceso = subprocess.run(
            ["uv", "run", "--no-sync", "python", "-m", "tests.test_arranque_pedidos", fase, clave],
            env=entorno | CONFIGURACION | {"PEDIDOS_V1_FASE": fase},
            capture_output=True, timeout=45,
        )
        if fase in ("ENSAYO_OPCIONAL", "TRADICIONAL", "tienda"):
            assert proceso.returncode != 0 and b"ValueError: PEDIDOS_V1_FASE" in proceso.stderr
            assert not bd.exists()
        else:
            assert proceso.returncode == 0, proceso.stderr


def comprobar_arranque(fase, clave):
    from fastapi.testclient import TestClient
    from app.main import app

    def cabeceras(k):
        return {"Idempotency-Key": k, "X-Pedido-Version": "1", "X-Pedido-Referencia": str(uuid4())}

    datos = {"cliente": "Prueba", "telefono": "000 0000", "autoriza_datos": True,
             "items": [{"producto_id": 1, "cantidad": 1}]}
    ruta = "/api/pedidos"
    with TestClient(app) as cliente:
        assert intenciones.fase.name == fase
        html = cliente.get("/").text
        assert ("intentos.js" in html) == (fase in ("TIENDA", "PAUSA"))
        assert ('data-pausa="1"' in html) == (fase == "PAUSA")
        consulta = cliente.post(ruta + "/consultar", headers=cabeceras(clave))
        assert consulta.json()["estado"] == ("creada" if fase == "PAUSA" else "ausente")
        if fase == "OBLIGATORIA":
            assert cliente.post(ruta, json=datos).status_code == 422
        if fase in ("PAUSA_PREVIA", "PAUSA"):
            assert cliente.post(ruta, headers=cabeceras(str(uuid4())), json=datos).status_code == 503
            assert cliente.post(ruta + "/cerrar", headers=cabeceras(str(uuid4()))).status_code == 503
        if fase in ("TIENDA", "PAUSA"):
            respuesta = cliente.post(ruta, headers=cabeceras(clave), json=datos)
            assert respuesta.status_code == (201 if fase == "TIENDA" else 200)
            assert respuesta.json()["repetido"] == (fase == "PAUSA")


if __name__ == "__main__":
    comprobar_arranque(*sys.argv[1:])
