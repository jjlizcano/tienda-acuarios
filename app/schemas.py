import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .config import CATEGORIAS


def _validar_categoria(valor: str | None) -> str | None:
    if valor is not None and valor not in CATEGORIAS:
        raise ValueError(f"Categoría inválida. Opciones: {', '.join(CATEGORIAS)}")
    return valor


class ProductoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    categoria: str
    descripcion: str
    precio: int
    stock: int
    imagen_url: str
    activo: bool


class ProductoCrear(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    nombre: str = Field(min_length=2, max_length=120)
    categoria: str
    descripcion: str = Field(min_length=1, max_length=300)
    precio: int = Field(gt=0, le=1_000_000_000)
    stock: int = Field(ge=0, le=100_000)
    imagen_url: str | None = Field(default=None, max_length=500)

    _categoria = field_validator("categoria")(_validar_categoria)


class ProductoActualizar(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    nombre: str | None = Field(default=None, min_length=2, max_length=120)
    categoria: str | None = None
    descripcion: str | None = Field(default=None, min_length=1, max_length=300)
    precio: int | None = Field(default=None, gt=0, le=1_000_000_000)
    stock: int | None = Field(default=None, ge=0, le=100_000)
    imagen_url: str | None = Field(default=None, max_length=500)
    activo: bool | None = None  # True reactiva un producto eliminado (RF-10)

    _categoria = field_validator("categoria")(_validar_categoria)


class ItemPedidoIn(BaseModel):
    producto_id: int
    cantidad: int = Field(ge=1, le=99)


class PedidoIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    cliente: str = Field(min_length=2, max_length=100)
    telefono: str = Field(max_length=30)
    items: list[ItemPedidoIn] = Field(min_length=1, max_length=50)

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
