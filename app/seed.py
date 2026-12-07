from urllib.parse import quote_plus, urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Categoria, Configuracion, Producto


def imagen_placeholder(nombre: str) -> str:
    return f"https://placehold.co/600x400/0c4a6e/e0f2fe/png?text={quote_plus(nombre)}"


def es_placeholder(imagen_url: str | None) -> bool:
    """True si el producto no tiene foto propia: URL vacía o de placehold.co (o un subdominio).

    Es la misma regla que `esPlaceholder` de static/js/comun.js (RF-16 CA2).
    """
    if not imagen_url:
        return True
    try:
        host = (urlsplit(imagen_url.strip()).hostname or "").lower()
    except ValueError:
        return False
    return host == "placehold.co" or host.endswith(".placehold.co")


# Precios de referencia en COP (aproximados; editables desde /admin).
PRODUCTOS_INICIALES = [
    {
        "nombre": "Chihiros WRGB II 60",
        "categoria": "Iluminación",
        "descripcion": "Lámpara LED full-spectrum RGB para acuarios plantados de 60 cm, con control por app Bluetooth.",
        "precio": 1_250_000,
        "stock": 6,
    },
    {
        "nombre": "Week Aqua M600 Pro",
        "categoria": "Iluminación",
        "descripcion": "Panel LED full-spectrum con modos amanecer/atardecer, ideal para aquascaping de 60 cm.",
        "precio": 690_000,
        "stock": 8,
    },
    {
        "nombre": "Fluval 307 Filtro Canister",
        "categoria": "Filtros",
        "descripcion": "Filtro externo de 4 etapas para acuarios de hasta 330 L, silencioso y de fácil mantenimiento.",
        "precio": 890_000,
        "stock": 5,
    },
    {
        "nombre": "AquaClear 50 Filtro de Mochila",
        "categoria": "Filtros",
        "descripcion": "Filtro colgante (HOB) para acuarios de 75 a 190 L con caudal regulable.",
        "precio": 260_000,
        "stock": 12,
    },
    {
        "nombre": "ADA Aqua Soil Amazonia 9 L",
        "categoria": "Sustratos",
        "descripcion": "Sustrato nutritivo que acidifica el agua y potencia el crecimiento de las plantas.",
        "precio": 280_000,
        "stock": 15,
    },
    {
        "nombre": "Seachem Flourite Black 7 kg",
        "categoria": "Sustratos",
        "descripcion": "Grava de arcilla porosa negra, rica en hierro, que no altera el pH.",
        "precio": 195_000,
        "stock": 10,
    },
    {
        "nombre": "Seachem Prime 250 ml",
        "categoria": "Acondicionadores",
        "descripcion": "Acondicionador concentrado que elimina cloro y cloraminas y desintoxica el amoníaco.",
        "precio": 75_000,
        "stock": 30,
    },
    {
        "nombre": "Kit de Pinzas y Tijeras para Aquascaping",
        "categoria": "Accesorios",
        "descripcion": "Set en acero inoxidable con pinzas rectas, pinzas curvas y tijeras para podar plantas.",
        "precio": 85_000,
        "stock": 20,
    },
]


def sembrar_productos(db: Session) -> None:
    """Precarga el catálogo solo si la tabla está vacía, para no pisar cambios hechos desde /admin.

    Las categorías las siembra la migración 0003; si alguna ya no existe, se omiten sus productos.
    """
    if db.scalar(select(func.count()).select_from(Producto)):
        return
    ids = {nombre: id_ for nombre, id_ in db.execute(select(Categoria.nombre, Categoria.id))}
    db.add_all(
        Producto(
            **{k: v for k, v in datos.items() if k != "categoria"},
            categoria_id=ids[datos["categoria"]],
            imagen_url=imagen_placeholder(datos["nombre"]),
        )
        for datos in PRODUCTOS_INICIALES
        if datos["categoria"] in ids
    )
    db.commit()


CLAVE_WHATSAPP = "whatsapp_numero"


def sembrar_configuracion(db: Session, whatsapp_inicial: str) -> None:
    """Crea los ajustes que falten (RF-14); nunca pisa los guardados desde /admin.

    El número de WhatsApp parte de `WHATSAPP_NUMBER` (vacío si no está definida).
    """
    if db.get(Configuracion, CLAVE_WHATSAPP) is None:
        db.add(Configuracion(clave=CLAVE_WHATSAPP, valor=whatsapp_inicial))
        db.commit()
