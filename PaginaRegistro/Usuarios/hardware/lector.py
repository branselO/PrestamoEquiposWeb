"""Enlace UART del R503.

La foto es de 192×192. Por el puerto viaja en 4 bits: dos píxeles por byte.
El anillo se controla con el comando 0x35.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

CABECERA = b"\xEF\x01"
DIRECCION_FABRICA = 0xFFFFFFFF
BAUD_FABRICA = 57600
BAUDS_CONOCIDOS = (57600, 115200, 38400, 19200, 9600)

COMANDO = 0x01
ACK = 0x07
PAQUETE_DATOS = 0x02
PAQUETE_FIN = 0x08

VERIFICAR_PASSWORD = 0x13
CAPTURAR_IMAGEN = 0x01
SUBIR_IMAGEN = 0x0A
AURA_LED = 0x35

COLOR_ROJO = 0x01
COLOR_AZUL = 0x02
COLOR_MORADO = 0x03
COLOR_VERDE = 0x04
COLOR_AMARILLO = 0x05
COLOR_CIAN = 0x06
COLOR_BLANCO = 0x07
AURA_RESPIRAR = 0x01
AURA_PARPADEAR = 0x02
AURA_FIJO = 0x03
AURA_APAGADO = 0x04

ANCHO = 192
ALTO = 192
BYTES_IMAGEN = (ANCHO * ALTO) // 2
TIEMPO_DESCARGA = 25.0


class SinRespuesta(Exception):
    def __init__(self, recibidos: bytes) -> None:
        super().__init__("el sensor no contestó")
        self.recibidos = recibidos


class RespuestaInvalida(Exception):
    def __init__(self, crudo: bytes) -> None:
        super().__init__("la trama no es un acuse del lector")
        self.crudo = crudo


@dataclass
class Paquete:
    tipo: int
    datos: bytes
    crudo: bytes


def construir_paquete(tipo: int, datos: bytes = b"", direccion: int = DIRECCION_FABRICA) -> bytes:
    longitud = len(datos) + 2
    trama = bytes(
        [
            0xEF,
            0x01,
            (direccion >> 24) & 0xFF,
            (direccion >> 16) & 0xFF,
            (direccion >> 8) & 0xFF,
            direccion & 0xFF,
            tipo & 0xFF,
            (longitud >> 8) & 0xFF,
            longitud & 0xFF,
        ]
    ) + datos
    suma = sum(trama[6:]) & 0xFFFF
    return trama + bytes([(suma >> 8) & 0xFF, suma & 0xFF])


def construir_comando(instruccion: int, datos: bytes = b"", direccion: int = DIRECCION_FABRICA) -> bytes:
    return construir_paquete(COMANDO, bytes([instruccion]) + datos, direccion)


def imagen_completa(largo: int) -> bool:
    """La descarga del R503 cabe en 18432 bytes, con holgura de un paquete."""
    return BYTES_IMAGEN <= largo < BYTES_IMAGEN + 256


class Lector:
    def __init__(self, serie, direccion: int = DIRECCION_FABRICA, verbose: bool = False) -> None:
        self.serie = serie
        self.direccion = direccion
        self.verbose = verbose
        self.ultimo_ruido = b""
        self.checksums_malos = 0
        self.pendiente = bytearray()
        self._sin_aura = False

    def vaciar_entrada(self) -> None:
        self.pendiente.clear()
        reset = getattr(self.serie, "reset_input_buffer", None)
        if reset:
            reset()

    def cambiar_baud(self, baud: int) -> None:
        if getattr(self.serie, "baudrate", None) != baud:
            self.serie.baudrate = baud
            time.sleep(0.05)
        self.vaciar_entrada()

    def comando(self, instruccion: int, datos: bytes = b"", timeout: float = 1.0) -> Paquete:
        trama = construir_comando(instruccion, datos, self.direccion)
        self.vaciar_entrada()
        self.serie.write(trama)
        flush = getattr(self.serie, "flush", None)
        if flush:
            flush()
        respuesta = self.leer_paquete(timeout)
        if respuesta is None:
            raise SinRespuesta(self.ultimo_ruido)
        if respuesta.tipo != ACK or not respuesta.datos:
            raise RespuestaInvalida(respuesta.crudo)
        return respuesta

    def aura(self, color: int, modo: int, velocidad: int = 0x80, ciclos: int = 0, timeout: float = 0.4) -> bool:
        """Anillo del R503. Si el módulo no contesta, las llamadas siguientes no esperan."""
        if self._sin_aura:
            return False
        datos = bytes([modo & 0xFF, velocidad & 0xFF, color & 0xFF, ciclos & 0xFF])
        try:
            respuesta = self.comando(AURA_LED, datos, timeout=timeout)
        except (SinRespuesta, RespuestaInvalida):
            self._sin_aura = True
            return False
        return bool(respuesta.datos) and respuesta.datos[0] == 0x00

    def leer_paquete(self, timeout: float) -> Paquete | None:
        limite = time.monotonic() + timeout
        while time.monotonic() < limite:
            paquete = self._extraer(self.pendiente)
            if paquete is not None:
                self.ultimo_ruido = bytes(self.pendiente)
                return paquete
            en_espera = getattr(self.serie, "in_waiting", 0) or 0
            chunk = self.serie.read(en_espera or 1)
            if chunk:
                self.pendiente.extend(chunk)
            else:
                time.sleep(0.01)
        self.ultimo_ruido = bytes(self.pendiente)
        return None

    def bajar_imagen(self, timeout: float) -> tuple[int | None, bytes | None]:
        try:
            respuesta = self.comando(SUBIR_IMAGEN, timeout=min(3.0, timeout))
        except (SinRespuesta, RespuestaInvalida):
            return None, None
        if not respuesta.datos:
            return None, None
        codigo = respuesta.datos[0]
        if codigo != 0x00:
            return codigo, None
        partes: list[bytes] = []
        limite = time.monotonic() + timeout
        while time.monotonic() < limite:
            paquete = self.leer_paquete(min(0.6, max(0.05, limite - time.monotonic())))
            if paquete is None:
                crudo = b"".join(partes)
                if imagen_completa(len(crudo)):
                    return 0x00, crudo
                return 0x00, None
            if paquete.tipo in (PAQUETE_DATOS, PAQUETE_FIN):
                partes.append(paquete.datos)
                if paquete.tipo == PAQUETE_FIN:
                    crudo = b"".join(partes)
                    if imagen_completa(len(crudo)):
                        return 0x00, crudo
                    return 0x00, None
        crudo = b"".join(partes)
        if imagen_completa(len(crudo)):
            return 0x00, crudo
        return 0x00, None

    def _extraer(self, buf: bytearray) -> Paquete | None:
        while True:
            inicio = buf.find(CABECERA)
            if inicio < 0:
                if len(buf) > 1:
                    del buf[:-1]
                return None
            if inicio:
                del buf[:inicio]
            if len(buf) < 9:
                return None
            longitud = (buf[7] << 8) | buf[8]
            if longitud < 2 or longitud > 1024:
                del buf[0]
                continue
            total = 9 + longitud
            if len(buf) < total:
                return None
            trama = bytes(buf[:total])
            calculada = sum(trama[6:-2]) & 0xFFFF
            recibida = (trama[-2] << 8) | trama[-1]
            if calculada != recibida:
                self.checksums_malos += 1
                del buf[:2]
                continue
            del buf[:total]
            return Paquete(tipo=trama[6], datos=trama[9:-2], crudo=trama)


def _texto_puerto(puerto) -> str:
    partes = [
        getattr(puerto, "device", "") or "",
        getattr(puerto, "name", "") or "",
        getattr(puerto, "description", "") or "",
        getattr(puerto, "manufacturer", "") or "",
        getattr(puerto, "product", "") or "",
        getattr(puerto, "hwid", "") or "",
    ]
    return " ".join(partes).upper()


def puntaje_puerto(puerto) -> int:
    texto = _texto_puerto(puerto)
    dispositivo = str(getattr(puerto, "device", "") or "")
    if dispositivo.startswith("/dev/ttyS"):
        return -5
    puntaje = 0
    if "CP210" in texto or "SILICON LABS" in texto:
        puntaje += 10
    for clave in ("CH340", "CH341", "FTDI", "FT232", "PL2303"):
        if clave in texto:
            puntaje += 4
    for clave in ("USB TO UART", "USB SERIAL", "USB-SERIAL", "UART"):
        if clave in texto:
            puntaje += 2
    dispositivo = dispositivo.upper()
    if any(marca in dispositivo for marca in ("TTYUSB", "TTYACM", "USBSERIAL", "USBMODEM")) or dispositivo.startswith("COM"):
        puntaje += 1
    return puntaje


def elegir_puerto(puertos) -> str | None:
    """Elige el adaptador del sensor. El CP210x gana aunque cambie el número de puerto."""
    if not puertos:
        return None
    clasificados = sorted(puertos, key=puntaje_puerto, reverse=True)
    mejor = clasificados[0]
    mejor_puntaje = puntaje_puerto(mejor)
    if mejor_puntaje < 2:
        if len(clasificados) == 1 and mejor_puntaje >= 0:
            return mejor.device
        return None
    empatados = [puerto for puerto in clasificados if puntaje_puerto(puerto) == mejor_puntaje]
    if len(empatados) == 1:
        return mejor.device
    cp210 = [puerto for puerto in empatados if "CP210" in _texto_puerto(puerto) or "SILICON LABS" in _texto_puerto(puerto)]
    if cp210:
        return cp210[0].device
    return None


def buscar_baud(sensor: Lector, bauds: list[int], password: int, timeout: float, *, avisar=None):
    clave = password.to_bytes(4, "big")
    ruido = b""
    for baud in bauds:
        if avisar:
            avisar(f"Probando {baud} baudios...")
        sensor.checksums_malos = 0
        sensor.ultimo_ruido = b""
        try:
            sensor.cambiar_baud(baud)
        except (OSError, ValueError):
            continue
        try:
            respuesta = sensor.comando(VERIFICAR_PASSWORD, clave, timeout=timeout)
        except (SinRespuesta, RespuestaInvalida):
            if sensor.ultimo_ruido and not ruido:
                ruido = sensor.ultimo_ruido
            continue
        return baud, respuesta
    sensor.ultimo_ruido = ruido
    return None


def afirmar_baud(sensor: Lector, baud: int) -> None:
    """En Windows, abrir el puerto puede dejar el adaptador en 9600."""
    if getattr(sensor.serie, "baudrate", None) == baud:
        try:
            sensor.serie.baudrate = 9600
        except (OSError, ValueError):
            pass
    sensor.cambiar_baud(baud)


def acordar_baud(
    sensor: Lector,
    baud: int,
    pausa: float = 0.15,
    timeout: float = 1.0,
    timeout_barrido: float = 0.45,
    avisar=None,
):
    afirmar_baud(sensor, baud)
    if avisar:
        avisar(f"Comprobando el lector a {baud} baudios...")
    for intento in range(3):
        encontrado = buscar_baud(sensor, [baud], 0, timeout, avisar=avisar)
        if encontrado:
            return encontrado
        if intento < 2:
            time.sleep(pausa)
    otros = [otro for otro in BAUDS_CONOCIDOS if otro != baud]
    if avisar:
        avisar(f"Sin respuesta a {baud}. Probando otras velocidades...")
    encontrado = buscar_baud(sensor, otros, 0, timeout_barrido, avisar=avisar)
    if encontrado is None:
        raise SinRespuesta(sensor.ultimo_ruido)
    return encontrado
