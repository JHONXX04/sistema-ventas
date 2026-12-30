"""Sincronización offline-first entre dispositivos y el servidor principal.

Principio clave (11.1 / 11.4): el dispositivo NUNCA borra un registro local
antes de recibir la confirmación del servidor. Cada fila tiene un UUID único
y el servidor usa INSERT OR IGNORE para impedir duplicados (reintentos seguros).
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import date

from . import config, seguridad
from .repositorio import filas_a_dicts

# Orden de dependencia: primero padres, luego hijos (claves foráneas).
TABLAS_SINCRONIZABLES = (
    "categorias",
    "propietarios",
    "productos",
    "ventas",
    "venta_detalles",
    "pagos",
    "fotografias",
    "observaciones",
    "movimientos_financieros",
    "entregas_propietario",
    "ajustes_diarios",
    "devoluciones",
)

TABLAS_ESCRITURA_TRABAJADOR = frozenset({
    "ventas", "venta_detalles", "pagos", "fotografias", "observaciones",
})


def columnas_tabla(conn: sqlite3.Connection, tabla: str) -> list[str]:
    if tabla not in TABLAS_SINCRONIZABLES:
        raise ValueError(f"Tabla no sincronizable: {tabla}")
    return [f["name"] for f in conn.execute(f"PRAGMA table_info({tabla})")]


def registrar_dispositivo(conn: sqlite3.Connection, nombre: str,
                          tipo: str = "windows", dispositivo_id: str | None = None,
                          token: str | None = None) -> dict:
    """Registra un dispositivo (Windows/Android) y le entrega una credencial propia.

    Si el cliente propone id/token (generados offline), se registran tal cual para
    que la sincronización funcione incluso tras varios días sin conexión.
    """
    if tipo not in ("windows", "android", "otro"):
        raise ValueError("Tipo de dispositivo inválido.")
    did = dispositivo_id or str(uuid.uuid4())
    token = token or seguridad.generar_token()
    conn.execute(
        """INSERT INTO dispositivos
           (id, nombre, tipo, token_hash, registrado_en, ultima_sincronizacion, activo)
           VALUES (?,?,?,?,?,?,1)
           ON CONFLICT(id) DO UPDATE SET
               nombre = excluded.nombre,
               tipo = excluded.tipo,
               ultima_sincronizacion = excluded.ultima_sincronizacion,
               activo = 1""",
        (did, nombre.strip(), tipo, seguridad.sha256_hex(token),
         seguridad.ahora_iso(), seguridad.ahora_iso()),
    )
    conn.commit()
    return {"id": did, "nombre": nombre, "tipo": tipo, "token": token}


def dispositivo_valido(conn: sqlite3.Connection, dispositivo_id: str | None,
                       token: str | None) -> bool:
    if not dispositivo_id or not token:
        return False
    fila = conn.execute(
        "SELECT 1 FROM dispositivos WHERE id = ? AND token_hash = ? AND activo = 1",
        (dispositivo_id, seguridad.sha256_hex(token)),
    ).fetchone()
    return fila is not None


def marcar_sincronizacion(conn: sqlite3.Connection, dispositivo_id: str) -> None:
    conn.execute(
        "UPDATE dispositivos SET ultima_sincronizacion = ? WHERE id = ?",
        (seguridad.ahora_iso(), dispositivo_id),
    )
    conn.commit()


def listar_dispositivos(conn: sqlite3.Connection) -> list[dict]:
    return filas_a_dicts(conn.execute(
        "SELECT id, nombre, tipo, registrado_en, ultima_sincronizacion, activo"
        " FROM dispositivos ORDER BY registrado_en"
    ).fetchall())


def operaciones_pendientes(conn: sqlite3.Connection, limite: int = 200) -> list[dict]:
    """Recopila las filas locales pendientes en orden de dependencia."""
    operaciones: list[dict] = []
    for tabla in TABLAS_SINCRONIZABLES:
        cols = columnas_tabla(conn, tabla)
        filas = conn.execute(
            f"SELECT * FROM {tabla} WHERE sync_state = 'pendiente' LIMIT ?",
            (limite,),
        ).fetchall()
        for fila in filas:
            operaciones.append({
                "operacion_id": fila["id"],
                "entidad": tabla,
                "datos": {c: fila[c] for c in cols},
            })
    return operaciones


def aplicar_operacion(
    conn: sqlite3.Connection,
    usuario: dict,
    entidad: str,
    datos: dict,
    dispositivo_id: str | None = None,
) -> str:
    """Aplica una operación recibida de forma idempotente y valida permisos.

    Devuelve 'insertada', 'duplicada' u 'omitida'.
    """
    rol = usuario["rol"]
    if rol == "subadministrador":
        raise PermissionError("Un subadministrador no envía operaciones de escritura.")
    if rol == "trabajador" and entidad not in TABLAS_ESCRITURA_TRABAJADOR:
        raise PermissionError(f"Un trabajador no puede escribir en '{entidad}'.")

    cols = columnas_tabla(conn, entidad)
    if "id" not in datos or not datos["id"]:
        raise ValueError("Toda operación debe tener un identificador UUID.")

    # Un trabajador solo puede enviar ventas a su nombre y no verificar pagos (RB-12).
    if rol == "trabajador":
        if entidad == "ventas" and datos.get("usuario_id") != usuario["id"]:
            raise PermissionError("El trabajador solo registra ventas a su propio nombre.")
        if entidad == "pagos" and datos.get("estado_verificacion", "pendiente") != "pendiente":
            raise PermissionError("Solo el administrador puede verificar pagos.")
        if entidad in ("venta_detalles", "pagos", "fotografias", "observaciones"):
            venta_id = datos.get("venta_id")
            venta = conn.execute(
                "SELECT usuario_id FROM ventas WHERE id = ?", (venta_id,)
            ).fetchone()
            if venta is None or venta["usuario_id"] != usuario["id"]:
                raise PermissionError("La venta relacionada no pertenece al trabajador.")

    limpios = {c: datos[c] for c in cols if c in datos}
    # Todo lo que llega al servidor queda confirmado; se conserva el sync_state del servidor.
    limpios["sync_state"] = "sincronizada"
    nombres = list(limpios.keys())
    marcadores = ", ".join("?" for _ in nombres)
    sql = (f"INSERT OR IGNORE INTO {entidad} ({', '.join(nombres)}) "
           f"VALUES ({marcadores})")
    cursor = conn.execute(sql, tuple(limpios.values()))
    estado = "insertada" if cursor.rowcount else "duplicada"

    conn.execute(
        """INSERT OR IGNORE INTO sincronizaciones_recibidas
           (operacion_id, entidad, dispositivo_id, recibido_en)
           VALUES (?,?,?,?)""",
        (datos["id"], entidad, dispositivo_id, seguridad.ahora_iso()),
    )
    conn.commit()
    return estado


def confirmar_operaciones_locales(conn: sqlite3.Connection, ids_confirmados: list[str]) -> int:
    """Marca como sincronizadas SOLO las filas confirmadas por el servidor."""
    confirmados = 0
    ahora = seguridad.ahora_iso()
    for oid in ids_confirmados:
        for tabla in TABLAS_SINCRONIZABLES:
            cursor = conn.execute(
                f"UPDATE {tabla} SET sync_state = 'sincronizada' WHERE id = ?"
                " AND sync_state = 'pendiente'", (oid,)
            )
            confirmados += cursor.rowcount
    conn.commit()
    return confirmados


def cambios_para_descargar(conn: sqlite3.Connection, usuario: dict,
                           desde: str = "1970-01-01T00:00:00") -> dict:
    """Entrega los registros confirmados en el servidor desde una fecha dada."""
    rol = usuario["rol"]
    resultado: dict[str, list[dict]] = {t: [] for t in TABLAS_SINCRONIZABLES}

    if rol == "subadministrador":
        # Nunca exponer precios, ventas, pagos ni datos financieros (RB-03, 10).
        pid = usuario.get("propietario_id")
        if pid:
            filas = conn.execute(
                "SELECT id, nombre, activo FROM productos"
                " WHERE propietario_id = ? AND activo = 1", (pid,)
            ).fetchall()
            resultado["productos"] = [dict(f) for f in filas]
        return {"desde": desde, "hasta": seguridad.ahora_iso(), "tablas": resultado}

    if rol == "trabajador":
        permitidas = ("categorias", "propietarios", "productos",
                      "ventas", "venta_detalles", "pagos", "fotografias", "observaciones")
    else:
        permitidas = TABLAS_SINCRONIZABLES

    for tabla in permitidas:
        columna_fecha = "actualizado_en" if tabla == "productos" else "creado_en"
        sql = (f"SELECT * FROM {tabla} WHERE sync_state = 'sincronizada' "
               f"AND COALESCE({columna_fecha}, '1970-01-01T00:00:00') >= ?")
        params: list = [desde]
        if rol == "trabajador":
            if tabla in ("ventas", "venta_detalles", "pagos", "fotografias", "observaciones"):
                sql += " AND venta_id IN (SELECT id FROM ventas WHERE usuario_id = ?)" \
                    if tabla != "ventas" else " AND usuario_id = ?"
                params.append(usuario["id"])
        resultado[tabla] = filas_a_dicts(conn.execute(sql, params).fetchall())
    return {"desde": desde, "hasta": seguridad.ahora_iso(), "tablas": resultado}


def aplicar_cambios_descargados(conn: sqlite3.Connection, tablas: dict,
                                rol: str) -> int:
    """Inserta cambios remotos sin sobrescribir registros cerrados locales."""
    total = 0
    for tabla in TABLAS_SINCRONIZABLES:
        filas = tablas.get(tabla, [])
        if not filas:
            continue
        cols = columnas_tabla(conn, tabla)
        for datos in filas:
            limpios = {c: datos[c] for c in cols if c in datos}
            if "id" not in limpios:
                continue
            limpios["sync_state"] = "sincronizada"
            nombres = list(limpios.keys())
            marcadores = ", ".join("?" for _ in nombres)
            cursor = conn.execute(
                f"INSERT OR IGNORE INTO {tabla} ({', '.join(nombres)}) VALUES ({marcadores})",
                tuple(limpios.values()),
            )
            total += cursor.rowcount
    conn.commit()
    return total


def estado_cola(conn: sqlite3.Connection) -> dict:
    """Resumen de pendientes para mostrar en pantalla (11.4)."""
    pendientes = 0
    por_tabla = {}
    for tabla in TABLAS_SINCRONIZABLES:
        n = conn.execute(
            f"SELECT COUNT(*) FROM {tabla} WHERE sync_state = 'pendiente'"
        ).fetchone()[0]
        if n:
            por_tabla[tabla] = n
            pendientes += n
    return {"pendientes": pendientes, "por_tabla": por_tabla,
            "ultima_sincronizacion": conn.execute(
                "SELECT valor FROM config WHERE clave = 'ultima_sincronizacion'"
            ).fetchone()}
