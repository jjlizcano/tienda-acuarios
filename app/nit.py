"""NIT del vendedor (RF-24 CA8): validación, forma guardada y forma que se muestra.

Ningún mensaje repite el NIT recibido ni dice cuál sería el dígito de verificación correcto.
"""

import re

# Dígito de verificación (módulo 11): Orden Administrativa 4 de 1989 de la DIAN, anexo sobre el DV.
# https://normograma.dian.gov.co/dian/compilacion/docs/orden_administrativa_dian_0004_1989.htm
# Los pesos van de derecha a izquierda. El ejemplo del anexo tiene 9 dígitos (pesos 3 a 41); el 43, para
# los NIT de 10 dígitos, es el siguiente primo de la serie.
PESOS = (3, 7, 13, 17, 19, 23, 29, 37, 41, 43)

NATURAL = "natural"
EMPRESA = "empresa"
_LARGOS = {
    NATURAL: (range(6, 11), "de una persona natural tiene de 6 a 10 dígitos"),
    EMPRESA: (range(9, 10), "de una empresa tiene 9 dígitos"),
}
# Dígitos seguidos o con puntos de miles, guion y dígito de verificación. [0-9] y no \d: solo ASCII.
_FORMA = re.compile(r"([0-9]+|[0-9]{1,3}(?:\.[0-9]{3})+)\s*-\s*([0-9])")


def digito_verificacion(numero: str) -> int:
    resto = sum(int(cifra) * peso for cifra, peso in zip(reversed(numero), PESOS)) % 11
    return resto if resto < 2 else 11 - resto


def normalizar_nit(texto: str, tipo: str) -> str:
    """`900.000.000-5` → `900000000-5`. Lanza ValueError con lo que hay que corregir."""
    partes = _FORMA.fullmatch(texto.strip())
    if not partes:
        raise ValueError(
            "El NIT no tiene la forma esperada: escribe el número, un guion y el dígito de verificación"
        )
    numero, digito = partes.group(1).replace(".", ""), int(partes.group(2))
    largos, descripcion = _LARGOS[tipo]
    if len(numero) not in largos:
        raise ValueError(f"El NIT {descripcion} antes del guion")
    if digito != digito_verificacion(numero):
        raise ValueError("El dígito de verificación del NIT no coincide: revisa el número y el dígito en el RUT")
    return f"{numero}-{digito}"


def formatear_nit(nit: str) -> str:
    """`900000000-5` → `900.000.000-5`; vacío o con otra forma, tal cual."""
    numero, guion, digito = nit.partition("-")
    if not numero.isdigit():
        return nit
    # Sobre el texto y no con int(), que perdería un cero inicial.
    return re.sub(r"(?<=[0-9])(?=(?:[0-9]{3})+$)", ".", numero) + guion + digito
