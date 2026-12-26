import re
from datetime import UTC, datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

MAX_POR_PRODUCTO = 99  # unidades de un mismo producto en un pedido
MAX_DESCRIPCION = 2000  # caracteres de la descripción de un producto (RF-35); también en admin.js


def cabe_en_bd(numero: int) -> bool:
    """SQLite guarda enteros de 64 bits: fuera de ese rango, consultar da error."""
    return -(2**63) <= numero < 2**63


# Un id que no cabe en la BD no existe: pasa a 0, que tampoco (los ids empiezan en 1).
IdBD = Annotated[int, AfterValidator(lambda numero: numero if cabe_en_bd(numero) else 0)]


def con_minimo(campo: str, minimo: int):
    """Exige `minimo` caracteres (tras recortar espacios) con un mensaje en español (RF-27 CA7)."""

    def validar(valor: str) -> str:
        if len(valor) >= minimo:
            return valor
        if not valor:
            raise ValueError(f"{campo} no puede quedar en blanco")
        raise ValueError(f"{campo} debe tener al menos {minimo} caracteres")

    return AfterValidator(validar)


# En el producto el máximo va en el tipo, antes del validador: en un campo opcional, `Field(max_length=…)`
# se aplicaría después y el error pasaría de `string_too_long` a `too_long`.
NombreProducto = Annotated[
    str, StringConstraints(max_length=120), con_minimo("El nombre del producto", 2)
]


def _saltos_y_maximo(valor: str) -> str:
    """Deja los saltos de línea como `\\n` (así cada uno cuenta 1) y limita el largo, en español (RF-35)."""
    valor = valor.replace("\r\n", "\n").replace("\r", "\n")
    if len(valor) > MAX_DESCRIPCION:
        raise PydanticCustomError(
            "string_too_long",
            "La descripción del producto admite hasta 2.000 caracteres y tiene {largo}",
            {"largo": f"{len(valor):,}".replace(",", ".")},
        )
    return valor


# Los espacios y las líneas vacías de los extremos ya llegan recortados (`str_strip_whitespace`).
Descripcion = Annotated[
    str, AfterValidator(_saltos_y_maximo), con_minimo("La descripción del producto", 1)
]
NombreCategoria = Annotated[str, con_minimo("El nombre de la categoría", 2)]
NombreCliente = Annotated[str, con_minimo("El nombre del cliente", 2)]

class CategoriaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str


class CategoriaIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    nombre: NombreCategoria = Field(max_length=40)


class ImagenOut(BaseModel):
    """Una foto de la galería del producto (RF-18)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    url: str


class OrdenImagenes(BaseModel):
    """Orden nuevo de la galería (RF-19): los ids de todas las fotos del producto, la principal primero."""

    imagen_ids: list[int]


class ProductoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    categoria_id: int
    categoria: str  # nombre de la categoría
    descripcion: str
    precio: int
    stock: int
    imagen_url: str  # la foto principal: la primera de `imagenes`, o un placeholder (RF-18)
    imagenes: list[ImagenOut] = []  # en orden; vacía si el producto no tiene fotos propias
    activo: bool

    @field_validator("categoria", mode="before")
    @classmethod
    def _nombre_categoria(cls, valor):
        return getattr(valor, "nombre", valor)  # el modelo expone la relación Categoria


class ProductoCrear(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    nombre: NombreProducto
    categoria_id: IdBD
    descripcion: Descripcion
    precio: int = Field(gt=0, le=1_000_000_000)
    stock: int = Field(ge=0, le=100_000)
    imagen_url: str | None = Field(default=None, max_length=500)


class ProductoActualizar(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    nombre: NombreProducto | None = None
    categoria_id: IdBD | None = None
    descripcion: Descripcion | None = None
    precio: int | None = Field(default=None, gt=0, le=1_000_000_000)
    stock: int | None = Field(default=None, ge=0, le=100_000)
    imagen_url: str | None = Field(default=None, max_length=500)
    activo: bool | None = None  # True reactiva un producto eliminado (RF-10)


class ConfiguracionOut(BaseModel):
    """Ajustes públicos de la tienda; lo no configurado llega vacío.

    Los datos del vendedor no van aquí: ver VendedorOut.
    """

    whatsapp_numero: str = ""  # solo dígitos
    # Datos del negocio (RF-24): se muestran en el pie de página.
    direccion: str = ""
    horario: str = ""
    instagram_url: str = ""
    maps_url: str = ""
    correo: str = ""
    medios_pago: str = ""


class VendedorOut(BaseModel):
    """Quién vende (RF-24 CA9): solo sale de la API con token; las páginas legales lo leen en el servidor."""

    vendedor_tipo: Literal["natural", "empresa"] = "natural"
    vendedor_nombre: str = ""  # nombre completo o razón social
    vendedor_nit: str = ""  # guardado sin puntos; la API y las páginas lo devuelven con puntos y guion


# Largo máximo de cada dato del negocio (RF-24 CA3).
MAXIMOS_NEGOCIO = {
    "direccion": ("La dirección", 200),
    "horario": ("El horario", 200),
    "instagram_url": ("El enlace de Instagram", 500),
    "maps_url": ("El enlace de Google Maps", 500),
    "correo": ("El correo", 254),
    "vendedor_nombre": ("El nombre del vendedor", 200),
    "medios_pago": ("Los medios de pago", 200),
}


def es_url_https(valor: str) -> bool:
    """https con host; sin espacios, caracteres de control ni barras invertidas."""
    if any(c.isspace() or not c.isprintable() or c == "\\" for c in valor):
        return False
    try:
        partes = urlsplit(valor)
        return partes.scheme == "https" and bool(partes.hostname)
    except ValueError:
        return False


class ConfiguracionActualizar(BaseModel):
    """Solo cambian los campos enviados (RF-24 CA2)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    whatsapp_numero: str | None = Field(default=None, max_length=30)
    direccion: str | None = None
    horario: str | None = None
    instagram_url: str | None = None
    maps_url: str | None = None
    correo: str | None = None
    vendedor_tipo: str | None = None
    vendedor_nombre: str | None = None
    vendedor_nit: str | None = None  # se valida en el endpoint: depende del tipo, enviado o guardado
    medios_pago: str | None = None

    @model_validator(mode="after")
    def _algun_campo(self):
        """Un cuerpo vacío o un `null` no significan nada: se rechazan en vez de ignorarse."""
        if not self.model_fields_set or any(getattr(self, c) is None for c in self.model_fields_set):
            raise ValueError("Envía al menos un dato, sin valores nulos")
        return self

    @field_validator("vendedor_tipo")
    @classmethod
    def _tipo_de_vendedor(cls, v: str | None) -> str | None:
        if v is not None and v not in ("natural", "empresa"):
            raise ValueError("El tipo de vendedor debe ser persona natural o empresa")
        return v

    @field_validator("whatsapp_numero")
    @classmethod
    def _whatsapp(cls, v: str | None) -> str | None:
        """Acepta "+57 300 000-0000" y lo guarda como "573000000000" (formato de wa.me)."""
        if v is None:
            return v
        if not re.fullmatch(r"[\d\s+-]+", v):
            raise ValueError("Número de WhatsApp inválido: usa solo dígitos, espacios, + o guiones")
        digitos = re.sub(r"\D", "", v)
        if not 7 <= len(digitos) <= 15:
            raise ValueError("Número de WhatsApp inválido: usa entre 7 y 15 dígitos")
        return digitos

    @field_validator(*MAXIMOS_NEGOCIO)
    @classmethod
    def _dato_del_negocio(cls, v: str | None, info: ValidationInfo) -> str | None:
        if not v:  # "" borra el dato
            return v
        nombre, maximo = MAXIMOS_NEGOCIO[info.field_name]
        if len(v) > maximo:
            raise ValueError(f"{nombre} admite máximo {maximo} caracteres")
        if info.field_name.endswith("_url") and not es_url_https(v):
            raise ValueError(f"{nombre} debe ser una dirección que empiece por https://")
        if info.field_name == "correo" and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
            raise ValueError("El correo no es válido")
        return v


class ItemPedidoIn(BaseModel):
    producto_id: int
    cantidad: int = Field(ge=1)  # el máximo se aplica a la suma por producto


class PedidoIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    cliente: NombreCliente = Field(max_length=100)
    telefono: str = Field(max_length=30)
    items: list[ItemPedidoIn] = Field(min_length=1, max_length=50)
    # Autorización del tratamiento de datos (RF-25). El default se valida para que falte o sea
    # distinta de `true` dé el mismo mensaje en español.
    autoriza_datos: bool = Field(default=False, validate_default=True)

    @field_validator("autoriza_datos", mode="before")
    @classmethod
    def _autorizacion(cls, v: object) -> bool:
        if v is not True:
            raise ValueError("Para hacer el pedido debes autorizar el tratamiento de tus datos")
        return v

    @model_validator(mode="after")
    def _maximo_por_producto(self):
        """Las líneas repetidas suman: el tope es por producto, no por línea (RF-27 CA6)."""
        totales: dict[int, int] = {}
        for item in self.items:
            totales[item.producto_id] = totales.get(item.producto_id, 0) + item.cantidad
        if any(total > MAX_POR_PRODUCTO for total in totales.values()):
            raise ValueError(f"Puedes pedir máximo {MAX_POR_PRODUCTO} unidades de cada producto")
        return self

    @field_validator("telefono")
    @classmethod
    def _telefono(cls, v: str) -> str:
        if not re.fullmatch(r"[\d\s+()-]+", v) or not 7 <= len(re.sub(r"\D", "", v)) <= 15:
            raise ValueError("Teléfono inválido: usa entre 7 y 15 dígitos")
        return v


class PedidoItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    producto_id: int
    nombre: str
    cantidad: int
    precio_unitario: int
    subtotal: int


class PedidoOut(BaseModel):
    id: int
    cliente: str
    telefono: str
    items: list[PedidoItemOut]
    total: int
    creado_en: datetime
    whatsapp_url: str


class CambioEstadoIn(BaseModel):
    """`pendiente`, `caducado` y `anterior` no se pueden pedir desde /admin (RF-26 CA3)."""

    estado: Literal["confirmado", "entregado", "cancelado"]


class PedidoResumenOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    cliente: str
    telefono: str
    total: int
    estado: str
    creado_en: datetime
    caduca_en: datetime | None = None  # solo en los pendientes
    anonimizado_en: datetime | None = None  # RF-29: sin nombre ni teléfono desde esa fecha

    @field_validator(
        "creado_en", "caduca_en", "autorizacion_en", "anonimizado_en", mode="after", check_fields=False
    )
    @classmethod
    def _en_utc(cls, v: datetime | None) -> datetime | None:
        """SQLite no guarda la zona: sin marcarla, el navegador la tomaría como hora local."""
        return v.replace(tzinfo=UTC) if v is not None and v.tzinfo is None else v


class PedidoDetalleOut(PedidoResumenOut):
    items: list[PedidoItemOut]
    autorizacion_en: datetime | None
    autorizacion_version: str | None
