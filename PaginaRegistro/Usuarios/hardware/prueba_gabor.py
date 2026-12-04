"""Minucias del R503.

La foto ya viene en 192×192. Aquí se extraen los puntos y se fusionan las tomas.
"""

from __future__ import annotations

import numpy as np

UMBRAL = 0.35
MIN_COMUNES = 8
GIROS = (-12.0, -6.0, 0.0, 6.0, 12.0)
DESPLAZAMIENTOS = (-24.0, -16.0, -8.0, 0.0, 8.0, 16.0, 24.0)


def a_uint8(imagen: np.ndarray) -> np.ndarray:
    if imagen.dtype == bool:
        return np.where(imagen, np.uint8(255), np.uint8(0))
    return np.asarray(imagen, dtype=np.uint8)


def extraer_minucias(img_gris: np.ndarray, verbose: bool = True) -> np.ndarray | None:
    import fingerprint_enhancer
    import fingerprint_feature_extractor

    if verbose:
        print("Procesando la foto...")
    realce = a_uint8(fingerprint_enhancer.enhance_fingerprint(img_gris, resize=False))
    terminaciones, bifurcaciones = fingerprint_feature_extractor.extract_minutiae_features(
        realce,
        spuriousMinutiaeThresh=10,
        invertImage=False,
        showResult=False,
        saveResult=False,
    )
    puntos = []
    for minutia, tipo in ((m, 1.0) for m in terminaciones):
        if not minutia.Orientation:
            continue
        angulo = float(minutia.Orientation[0])
        if angulo != angulo:
            continue
        puntos.append([float(minutia.locY), float(minutia.locX), np.deg2rad(angulo), tipo])
    for minutia in bifurcaciones:
        if not minutia.Orientation:
            continue
        angulo = float(minutia.Orientation[0])
        if angulo != angulo:
            continue
        puntos.append([float(minutia.locY), float(minutia.locX), np.deg2rad(angulo), 3.0])
    if not puntos:
        return None
    matriz = np.array(puntos, dtype=np.float32)
    matriz[:, 0] -= np.mean(matriz[:, 0])
    matriz[:, 1] -= np.mean(matriz[:, 1])
    return matriz


def _rotar(captura: np.ndarray, theta: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    coseno, seno = np.cos(theta), np.sin(theta)
    x_rot = captura[:, 0] * coseno - captura[:, 1] * seno
    y_rot = captura[:, 0] * seno + captura[:, 1] * coseno
    return x_rot, y_rot, captura[:, 2] + theta


def _coincidencias(
    captura: np.ndarray,
    guardada: np.ndarray,
    theta: float,
    dist_tol: float,
    ang_tol: float,
    tx: float = 0.0,
    ty: float = 0.0,
) -> tuple[float, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    x_rot, y_rot, angulo = _rotar(captura, theta)
    x_rot = x_rot + tx
    y_rot = y_rot + ty
    dx = x_rot[:, None] - guardada[None, :, 0]
    dy = y_rot[:, None] - guardada[None, :, 1]
    dist_sq = dx * dx + dy * dy
    diferencia = np.abs(
        np.arctan2(
            np.sin(angulo[:, None] - guardada[None, :, 2]),
            np.cos(angulo[:, None] - guardada[None, :, 2]),
        )
    )
    mismo_tipo = captura[:, 3][:, None] == guardada[None, :, 3]
    coincidencias = (dist_sq <= dist_tol ** 2) & (diferencia <= ang_tol) & mismo_tipo
    pares = int(np.sum(np.any(coincidencias, axis=1)))
    puntaje = (2.0 * pares) / (len(captura) + len(guardada))
    return puntaje, x_rot, y_rot, angulo, dist_sq, coincidencias


def _pose_mas_quieta(delta: float, tx: float, ty: float, otra_delta: float, otra_tx: float, otra_ty: float) -> bool:
    costo = abs(delta) + (tx * tx + ty * ty) ** 0.5
    otro = abs(otra_delta) + (otra_tx * otra_tx + otra_ty * otra_ty) ** 0.5
    return costo < otro


def _mejor_vista(
    captura: np.ndarray,
    guardada: np.ndarray,
    dist_tol: float = 14.0,
    ang_tol: float = 0.35,
) -> tuple[float, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    mejor = None
    pose = (0.0, 0.0, 0.0)
    for delta in GIROS:
        theta = np.deg2rad(delta)
        for tx in DESPLAZAMIENTOS:
            for ty in DESPLAZAMIENTOS:
                vista = _coincidencias(captura, guardada, theta, dist_tol, ang_tol, tx, ty)
                if mejor is None or vista[0] > mejor[0] + 1e-9 or (
                    abs(vista[0] - mejor[0]) <= 1e-9 and _pose_mas_quieta(delta, tx, ty, *pose)
                ):
                    mejor = vista
                    pose = (delta, tx, ty)
    assert mejor is not None
    return mejor


def comparar_rapido(captura: np.ndarray, guardada: np.ndarray, dist_tol: float = 14.0, ang_tol: float = 0.35) -> float:
    return float(_mejor_vista(captura, guardada, dist_tol, ang_tol)[0])


def fusionar_plantilla(
    tomas: list[np.ndarray],
    dist_tol: float = 14.0,
    ang_tol: float = 0.35,
) -> np.ndarray | None:
    """Deja una sola plantilla con las minucias que se repiten en las tomas."""
    if len(tomas) < 2:
        return None
    referencia_i = max(range(len(tomas)), key=lambda indice: len(tomas[indice]))
    referencia = tomas[referencia_i]
    observaciones: list[list[tuple[float, float, float]]] = [
        [(float(punto[0]), float(punto[1]), float(punto[2]))] for punto in referencia
    ]
    for indice, toma in enumerate(tomas):
        if indice == referencia_i:
            continue
        _puntaje, x_rot, y_rot, angulo, dist_sq, coincidencias = _mejor_vista(toma, referencia, dist_tol, ang_tol)
        candidatos = np.argwhere(coincidencias)
        if len(candidatos) == 0:
            continue
        orden = np.argsort(dist_sq[candidatos[:, 0], candidatos[:, 1]])
        usados_toma: set[int] = set()
        usados_ref: set[int] = set()
        for fila in orden:
            i = int(candidatos[fila, 0])
            j = int(candidatos[fila, 1])
            if i in usados_toma or j in usados_ref:
                continue
            usados_toma.add(i)
            usados_ref.add(j)
            observaciones[j].append((float(x_rot[i]), float(y_rot[i]), float(angulo[i])))
    puntos = []
    for j, grupo in enumerate(observaciones):
        if len(grupo) < 2:
            continue
        senos = sum(np.sin(punto[2]) for punto in grupo)
        cosenos = sum(np.cos(punto[2]) for punto in grupo)
        puntos.append(
            [
                float(np.mean([punto[0] for punto in grupo])),
                float(np.mean([punto[1] for punto in grupo])),
                float(np.arctan2(senos, cosenos)),
                float(referencia[j, 3]),
            ]
        )
    if len(puntos) < MIN_COMUNES:
        return None
    matriz = np.array(puntos, dtype=np.float32)
    matriz[:, 0] -= np.mean(matriz[:, 0])
    matriz[:, 1] -= np.mean(matriz[:, 1])
    return matriz
