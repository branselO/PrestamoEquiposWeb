"""Foto del R503.

El módulo entrega 192×192 píxeles. Por UART cada byte trae dos píxeles de 4 bits.
"""

from __future__ import annotations

ANCHO = 192
ALTO = 192


def decodificar_imagen(crudo: bytes, ancho: int = ANCHO, alto: int = ALTO) -> bytes | None:
    cantidad = ancho * alto
    if len(crudo) >= cantidad:
        return bytes(crudo[:cantidad])
    if len(crudo) < cantidad // 2:
        return None
    pixeles = bytearray(cantidad)
    origen = crudo[: cantidad // 2]
    destino = 0
    for valor in origen:
        pixeles[destino] = (valor >> 4) * 17
        pixeles[destino + 1] = (valor & 0x0F) * 17
        destino += 2
    return bytes(pixeles)
