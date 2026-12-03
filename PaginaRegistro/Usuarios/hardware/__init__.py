"""Lector R503 usado por registro, login y préstamos.

Django importa este paquete. El zip del kiosco copia el lector sin el índice
biométrico, que se queda en el servidor.
"""

from .contrato import VERSION_AGENTE, VERSION_CONTRATO
from .hardware import (
    TOMA_TOTAL,
    apagar_led_sensor,
    capturar_minucias_en_vivo,
    capturar_toma_para_pantalla,
    comparar_minucias_fast,
    deserializar_template,
    encontrar_puerto,
    estado_sensor,
    fusionar_plantilla,
    get_sensor,
    minucias_desde_texto,
    publicar_estado,
    serializar_template,
)

__all__ = [
    "TOMA_TOTAL",
    "VERSION_AGENTE",
    "VERSION_CONTRATO",
    "apagar_led_sensor",
    "capturar_minucias_en_vivo",
    "capturar_toma_para_pantalla",
    "comparar_minucias_fast",
    "deserializar_template",
    "encontrar_puerto",
    "estado_sensor",
    "fusionar_plantilla",
    "get_sensor",
    "minucias_desde_texto",
    "publicar_estado",
    "serializar_template",
]
