"""Lógica de negocio del Sistema de ventas (versión beta).

Todas las funciones reciben una conexión SQLite, por lo que el mismo código
sirve tanto para la base local del dispositivo como para la del servidor.
Las reglas de negocio se documentan con su código RB (ver requisitos v1.0).
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import date, datetime, timedelta, timezone

from . import config, seguridad
from .seguridad import PermisoDenegado, requiere_permiso, tiene_permiso


def fila_a_dict(fila: sqlite3.Row | None) -> dict | None:
    return dict(fila) if fila is not None else None


def filas_a_dicts(filas) -> list[dict]:
    return [dict(f) for f in filas]


def registro_auditoria(
    conn: sqlite3.Connection,
    entidad: str,
    entidad_id: str,
    accion: str,
    usuario_id: str | None,
    detalle: str = "",
) -> None:
    """Guarda rastro de las operaciones relevantes (13.3)."""
    conn.execute(
        """INSERT INTO auditoria (id, entidad, entidad_id, accion, usuario_id, detalle, fecha)
           VALUES (?,?,?,?,?,?,?)""",
        (str(uuid.uuid4()), entidad, entidad_id, accion, usuario_id, detalle,
         seguridad.ahora_iso()),
    )


# ---------------------------------------------------------------------------
# Autenticación, sesiones y cuentas (Fase 4 / RB-01..RB-05)
# ---------------------------------------------------------------------------

def autenticar(conn: sqlite3.Connection, usuario: str, contrasena: str,
               dispositivo_id: str | None = None) -> dict:
    """Verifica credenciales individuales y crea una sesión de 7 días (RB-05)."""
    fila = conn.execute(
        "SELECT * FROM usuarios WHERE usuario = ? AND activo = 1", (usuario,)
    ).fetchone()
    if fila is None or not seguridad.verificar_contrasena(contrasena, fila["password_hash"]):
        raise ValueError("Usuario o contraseña incorrectos.")
    token = seguridad.generar_token()
    ahora = seguridad.ahora_iso()
    expira = seguridad.expira_en_iso()
    conn.execute(
        """INSERT INTO tokens (token_hash, usuario_id, dispositivo_id, creado_en, expira_en)
           VALUES (?,?,?,?,?)""",
        (seguridad.sha256_hex(token), fila["id"], dispositivo_id, ahora, expira),
    )
    registro_auditoria(conn, "usuario", fila["id"], "inicio_sesion", fila["id"],
                       f"dispositivo={dispositivo_id or 'local'}")
    conn.commit()
    return {
        "token": token,
        "expira_en": expira,
        "usuario": {
            "id": fila["id"], "nombre": fila["nombre"], "usuario": fila["usuario"],
            "rol": fila["rol"], "propietario_id": fila["propietario_id"],
        },
    }


def usuario_por_token(conn: sqlite3.Connection, token: str) -> dict | None:
    """Devuelve el usuario si el token existe, no está revocado y no venció."""
    fila = conn.execute(
        """SELECT u.*, t.expira_en, t.dispositivo_id
           FROM tokens t JOIN usuarios u ON u.id = t.usuario_id
           WHERE t.token_hash = ? AND t.revocado = 0 AND u.activo = 1""",
        (seguridad.sha256_hex(token),),
    ).fetchone()
    if fila is None or not seguridad.sesion_vigente(fila["expira_en"]):
        return None
    return {
        "id": fila["id"], "nombre": fila["nombre"], "usuario": fila["usuario"],
        "rol": fila["rol"], "propietario_id": fila["propietario_id"],
        "expira_en": fila["expira_en"], "dispositivo_id": fila["dispositivo_id"],
    }


def cerrar_sesion(conn: sqlite3.Connection, token: str) -> None:
    conn.execute(
        "UPDATE tokens SET revocado = 1 WHERE token_hash = ?",
        (seguridad.sha256_hex(token),),
    )
    conn.commit()


def crear_usuario(conn: sqlite3.Connection, administrador: dict, nombre: str,
                  usuario: str, contrasena: str, rol: str,
                  propietario_id: str | None = None) -> dict:
    """Solo el administrador general crea cuentas (RB-02)."""
    requiere_permiso(administrador["rol"], "gestionar_cuentas")
    if rol not in config.ROLES:
        raise ValueError(f"Rol inválido: {rol}")
    if rol == "admin_general":
        existe = conn.execute(
            "SELECT 1 FROM usuarios WHERE rol = 'admin_general' AND activo = 1"
        ).fetchone()
        if existe:
            raise ValueError("Ya existe un único administrador general (RB-01).")
    if rol == "subadministrador" and not propietario_id:
        raise ValueError("Un subadministrador debe estar ligado a un propietario.")
    uid = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO usuarios
           (id, nombre, usuario, password_hash, rol, propietario_id, creado_en, creado_por)
           VALUES (?,?,?,?,?,?,?,?)""",
        (uid, nombre.strip(), usuario.strip().lower(),
         seguridad.hash_contrasena(contrasena), rol, propietario_id,
         seguridad.ahora_iso(), administrador["id"]),
    )
    registro_auditoria(conn, "usuario", uid, "crear", administrador["id"],
                       f"rol={rol}, usuario={usuario}")
    conn.commit()
    return {"id": uid, "nombre": nombre, "usuario": usuario, "rol": rol,
            "propietario_id": propietario_id}


def listar_usuarios(conn: sqlite3.Connection, administrador: dict) -> list[dict]:
    requiere_permiso(administrador["rol"], "gestionar_cuentas")
    return filas_a_dicts(conn.execute(
        """SELECT id, nombre, usuario, rol, propietario_id, activo, creado_en
           FROM usuarios ORDER BY rol, nombre"""
    ).fetchall())


def activar_usuario(conn: sqlite3.Connection, administrador: dict,
                    usuario_id: str, activo: bool) -> None:
    requiere_permiso(administrador["rol"], "gestionar_cuentas")
    fila = conn.execute("SELECT * FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
    if fila is None:
        raise ValueError("Usuario no encontrado.")
    if fila["rol"] == "admin_general" and not activo:
        raise ValueError("No se puede desactivar al administrador general (RB-01).")
    conn.execute("UPDATE usuarios SET activo = ? WHERE id = ?", (1 if activo else 0, usuario_id))
    if not activo:
        conn.execute("UPDATE tokens SET revocado = 1 WHERE usuario_id = ?", (usuario_id,))
    registro_auditoria(conn, "usuario", usuario_id,
                       "activar" if activo else "desactivar", administrador["id"])
    conn.commit()


def cambiar_clave(conn: sqlite3.Connection, usuario_id: str,
                  nueva_contrasena: str) -> None:
    if len(nueva_contrasena) < 8:
        raise ValueError("La contraseña debe tener al menos 8 caracteres.")
    conn.execute(
        "UPDATE usuarios SET password_hash = ? WHERE id = ?",
        (seguridad.hash_contrasena(nueva_contrasena), usuario_id),
    )
    registro_auditoria(conn, "usuario", usuario_id, "cambiar_clave", usuario_id)
    conn.commit()


# ---------------------------------------------------------------------------
# Catálogo: propietarios, categorías y productos (Fase 5 / RB-06, RB-08)
# ---------------------------------------------------------------------------

def crear_propietario(conn: sqlite3.Connection, administrador: dict,
                      nombre: str, usuario_id: str | None = None) -> dict:
    requiere_permiso(administrador["rol"], "administrar_productos")
    pid = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO propietarios (id, nombre, usuario_id, creado_en, sync_state)
           VALUES (?,?,?,?,'pendiente')""",
        (pid, nombre.strip(), usuario_id, seguridad.ahora_iso()),
    )
    registro_auditoria(conn, "propietario", pid, "crear", administrador["id"], nombre)
    conn.commit()
    return {"id": pid, "nombre": nombre, "usuario_id": usuario_id}


def listar_propietarios(conn: sqlite3.Connection) -> list[dict]:
    return filas_a_dicts(conn.execute(
        "SELECT * FROM propietarios WHERE activo = 1 ORDER BY nombre"
    ).fetchall())


def crear_categoria(conn: sqlite3.Connection, administrador: dict, nombre: str) -> dict:
    requiere_permiso(administrador["rol"], "administrar_productos")
    cid = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO categorias (id, nombre, creado_en, sync_state) VALUES (?,?,?,'pendiente')",
        (cid, nombre.strip(), seguridad.ahora_iso()),
    )
    conn.commit()
    return {"id": cid, "nombre": nombre}


def listar_categorias(conn: sqlite3.Connection) -> list[dict]:
    return filas_a_dicts(conn.execute("SELECT * FROM categorias ORDER BY nombre").fetchall())


def crear_producto(conn: sqlite3.Connection, administrador: dict, nombre: str,
                   precio: float, propietario_id: str, categoria_id: str | None = None,
                   imagen_path: str | None = None, dispositivo_id: str | None = None) -> dict:
    """Cada producto tiene un propietario asignado (RB-06)."""
    requiere_permiso(administrador["rol"], "administrar_productos")
    if precio < 0:
        raise ValueError("El precio no puede ser negativo.")
    if conn.execute("SELECT 1 FROM propietarios WHERE id = ?", (propietario_id,)).fetchone() is None:
        raise ValueError("El propietario indicado no existe.")
    pid = str(uuid.uuid4())
    ahora = seguridad.ahora_iso()
    conn.execute(
        """INSERT INTO productos
           (id, nombre, precio, categoria_id, propietario_id, imagen_path, activo,
            creado_en, actualizado_en, dispositivo_id, sync_state)
           VALUES (?,?,?,?,?,?,1,?,?,?,'pendiente')""",
        (pid, nombre.strip(), float(precio), categoria_id, propietario_id,
         imagen_path, ahora, ahora, dispositivo_id),
    )
    registro_auditoria(conn, "producto", pid, "crear", administrador["id"],
                       f"{nombre} / propietario={propietario_id}")
    conn.commit()
    return {"id": pid, "nombre": nombre, "precio": float(precio),
            "propietario_id": propietario_id, "categoria_id": categoria_id}


def listar_productos(conn: sqlite3.Connection, solo_activos: bool = True) -> list[dict]:
    sql = """SELECT p.*, pr.nombre AS propietario_nombre, c.nombre AS categoria_nombre
             FROM productos p
             LEFT JOIN propietarios pr ON pr.id = p.propietario_id
             LEFT JOIN categorias c ON c.id = p.categoria_id"""
    if solo_activos:
        sql += " WHERE p.activo = 1"
    sql += " ORDER BY p.nombre"
    return filas_a_dicts(conn.execute(sql).fetchall())


def actualizar_producto(conn: sqlite3.Connection, administrador: dict,
                        producto_id: str, **campos) -> dict:
    """Actualiza productos; nunca modifica registros de ventas ya cerradas."""
    requiere_permiso(administrador["rol"], "administrar_productos")
    permitidos = {"nombre", "precio", "categoria_id", "propietario_id", "imagen_path", "activo"}
    cambios = {k: v for k, v in campos.items() if k in permitidos}
    if not cambios:
        raise ValueError("No hay campos válidos para actualizar.")
    if "precio" in cambios and cambios["precio"] < 0:
        raise ValueError("El precio no puede ser negativo.")
    cambios["actualizado_en"] = seguridad.ahora_iso()
    cambios["sync_state"] = "pendiente"
    sets = ", ".join(f"{k} = ?" for k in cambios)
    conn.execute(f"UPDATE productos SET {sets} WHERE id = ?",
                 (*cambios.values(), producto_id))
    registro_auditoria(conn, "producto", producto_id, "actualizar",
                       administrador["id"], json.dumps(cambios, ensure_ascii=False))
    conn.commit()
    return fila_a_dict(conn.execute("SELECT * FROM productos WHERE id = ?", (producto_id,)).fetchone())


# ---------------------------------------------------------------------------
# Registro de ventas y pagos (Fases 6-8 / RB-08..RB-12, RB-17)
# ---------------------------------------------------------------------------

def registrar_venta(
    conn: sqlite3.Connection,
    usuario: dict,
    items: list[dict],
    pagos: list[dict],
    tipo_venta: str = "interna",
    fotos: list[dict] | None = None,
    nota_observacion: str | None = None,
    dispositivo_id: str | None = None,
    permitir_diferencia: bool = False,
) -> dict:
    """Registra y cierra una venta en el dispositivo, sin depender de internet.

    items: [{"producto_id": "...", "cantidad": 2}]
    pagos: [{"metodo": "efectivo", "monto": 7500, "recibido": 10000, "nota": "..."}]
    fotos: [{"archivo": "ruta_o_base64", "nota": "...", "pago_id": None}]
    """
    requiere_permiso(usuario["rol"], "registrar_ventas")
    if not items:
        raise ValueError("La venta debe incluir al menos un producto.")
    if not pagos:
        raise ValueError("La venta debe incluir al menos un pago.")
    if tipo_venta not in config.TIPOS_VENTA:
        raise ValueError(f"Tipo de venta inválido: {tipo_venta}")
    if fotos and len(fotos) > config.MAX_FOTOS_POR_VENTA:
        raise ValueError(f"Máximo {config.MAX_FOTOS_POR_VENTA} fotografías por venta (RB-10).")

    ahora = seguridad.ahora_iso()
    venta_id = str(uuid.uuid4())
    detalles_preparados: list[dict] = []
    total = 0.0

    for item in items:
        prod = conn.execute("SELECT * FROM productos WHERE id = ? AND activo = 1",
                            (item["producto_id"],)).fetchone()
        if prod is None:
            raise ValueError(f"Producto no encontrado o inactivo: {item['producto_id']}")
        cantidad = int(item["cantidad"])
        if cantidad <= 0:
            raise ValueError("La cantidad debe ser mayor a cero.")
        precio = float(prod["precio"])
        subtotal = round(precio * cantidad, 2)
        total = round(total + subtotal, 2)
        detalles_preparados.append({
            "id": str(uuid.uuid4()), "venta_id": venta_id,
            "producto_id": prod["id"], "propietario_id": prod["propietario_id"],
            "cantidad": cantidad, "precio_unitario": precio, "subtotal": subtotal,
            "creado_en": ahora,
        })

    suma_pagos = 0.0
    pagos_preparados: list[dict] = []
    for pago in pagos:
        metodo = pago["metodo"]
        if metodo not in config.METODOS_PAGO:
            raise ValueError(f"Método de pago no habilitado: {metodo}")
        monto = float(pago["monto"])
        if monto <= 0:
            raise ValueError("El monto del pago debe ser mayor a cero.")
        recibido = pago.get("recibido")
        cambio = None
        if recibido is not None:
            recibido = float(recibido)
            if recibido < monto:
                raise ValueError("El efectivo recibido no puede ser menor al pago.")
            cambio = round(recibido - monto, 2)
        suma_pagos = round(suma_pagos + monto, 2)
        pagos_preparados.append({
            "id": str(uuid.uuid4()), "venta_id": venta_id, "metodo": metodo,
            "monto": monto, "recibido": recibido, "cambio": cambio,
            "nota": pago.get("nota"), "estado_verificacion": "pendiente",
            "comprobante_path": pago.get("comprobante_path"),
            "creado_en": ahora, "dispositivo_id": dispositivo_id,
        })

    diferencia = round(suma_pagos - total, 2)
    if diferencia < 0:
        conciliacion = "faltante"
    elif diferencia > 0:
        conciliacion = "excedente"
    else:
        conciliacion = "cuadrada"
    if conciliacion != "cuadrada" and not permitir_diferencia:
        raise ValueError(
            f"Los pagos ({suma_pagos}) no coinciden con el total ({total}): "
            f"{conciliacion}. Revise o use permitir_diferencia=True."
        )

    conn.execute(
        """INSERT INTO ventas
           (id, tipo, usuario_id, total, conciliacion, estado, fecha, creado_en,
            dispositivo_id, sync_state)
           VALUES (?,?,?,?,?,'cerrada',?,?,?,'pendiente')""",
        (venta_id, tipo_venta, usuario["id"], total, conciliacion,
         ahora, ahora, dispositivo_id),
    )
    conn.executemany(
        """INSERT INTO venta_detalles
           (id, venta_id, producto_id, propietario_id, cantidad, precio_unitario,
            subtotal, creado_en, sync_state)
           VALUES (?,?,?,?,?,?,?,?,'pendiente')""",
        [(d["id"], d["venta_id"], d["producto_id"], d["propietario_id"],
          d["cantidad"], d["precio_unitario"], d["subtotal"], d["creado_en"])
         for d in detalles_preparados],
    )
    conn.executemany(
        """INSERT INTO pagos
           (id, venta_id, metodo, monto, recibido, cambio, nota, estado_verificacion,
            comprobante_path, creado_en, dispositivo_id, sync_state)
           VALUES (?,?,?,?,?,?,?,'pendiente',?,?,?,'pendiente')""",
        [(p["id"], p["venta_id"], p["metodo"], p["monto"], p["recibido"],
          p["cambio"], p["nota"], p["comprobante_path"], p["creado_en"],
          p["dispositivo_id"]) for p in pagos_preparados],
    )
    for foto in (fotos or []):
        conn.execute(
            """INSERT INTO fotografias
               (id, venta_id, pago_id, archivo, nota, usuario_id, creado_en, sync_state)
               VALUES (?,?,?,?,?,?,?,'pendiente')""",
            (str(uuid.uuid4()), venta_id, foto.get("pago_id"), foto["archivo"],
             foto.get("nota"), usuario["id"], ahora),
        )
    if nota_observacion:
        conn.execute(
            """INSERT INTO observaciones (id, venta_id, usuario_id, nota, creado_en, sync_state)
               VALUES (?,?,?,?,?,'pendiente')""",
            (str(uuid.uuid4()), venta_id, usuario["id"], nota_observacion, ahora),
        )
    registro_auditoria(conn, "venta", venta_id, "crear_y_cerrar", usuario["id"],
                       f"total={total}, tipo={tipo_venta}, conciliacion={conciliacion}")
    conn.commit()
    return {
        "id": venta_id, "total": total, "suma_pagos": suma_pagos,
        "conciliacion": conciliacion, "estado": "cerrada", "fecha": ahora,
        "detalles": detalles_preparados, "pagos": pagos_preparados,
        "sync_state": "pendiente",
    }


def agregar_observacion(conn: sqlite3.Connection, usuario: dict,
                        venta_id: str, nota: str) -> dict:
    """RB-09: documenta errores sin sobrescribir ni eliminar la venta cerrada."""
    requiere_permiso(usuario["rol"], "observar_ventas")
    if conn.execute("SELECT 1 FROM ventas WHERE id = ?", (venta_id,)).fetchone() is None:
        raise ValueError("Venta no encontrada.")
    oid = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO observaciones (id, venta_id, usuario_id, nota, creado_en, sync_state)
           VALUES (?,?,?,?,?,'pendiente')""",
        (oid, venta_id, usuario["id"], nota.strip(), seguridad.ahora_iso()),
    )
    registro_auditoria(conn, "observacion", oid, "crear", usuario["id"], venta_id)
    conn.commit()
    return {"id": oid, "venta_id": venta_id, "nota": nota}


def verificar_pago(conn: sqlite3.Connection, administrador: dict,
                   pago_id: str, estado: str) -> dict:
    """RB-12: la verificación es una acción administrativa explícita."""
    requiere_permiso(administrador["rol"], "verificar_pagos")
    if estado not in config.ESTADOS_VERIFICACION:
        raise ValueError(f"Estado inválido: {estado}")
    fila = conn.execute("SELECT * FROM pagos WHERE id = ?", (pago_id,)).fetchone()
    if fila is None:
        raise ValueError("Pago no encontrado.")
    ahora = seguridad.ahora_iso()
    conn.execute(
        """UPDATE pagos SET estado_verificacion = ?, verificado_por = ?,
           verificado_en = ?, sync_state = 'pendiente' WHERE id = ?""",
        (estado, administrador["id"], ahora, pago_id),
    )
    registro_auditoria(conn, "pago", pago_id, "verificar", administrador["id"],
                       f"estado={estado}")
    conn.commit()
    return {"id": pago_id, "estado_verificacion": estado, "verificado_en": ahora}


def obtener_venta(conn: sqlite3.Connection, venta_id: str,
                  incluir_financiero: bool = True) -> dict | None:
    venta = fila_a_dict(conn.execute("SELECT * FROM ventas WHERE id = ?", (venta_id,)).fetchone())
    if venta is None:
        return None
    detalles = filas_a_dicts(conn.execute(
        """SELECT d.*, p.nombre AS producto_nombre, pr.nombre AS propietario_nombre
           FROM venta_detalles d
           JOIN productos p ON p.id = d.producto_id
           JOIN propietarios pr ON pr.id = d.propietario_id
           WHERE d.venta_id = ?""", (venta_id,)).fetchall())
    if not incluir_financiero:
        # Apartado limitado: sin precios, totales ni datos económicos (RB-03).
        venta = {k: venta[k] for k in ("id", "tipo", "fecha", "estado")}
        detalles = [{k: d[k] for k in ("producto_nombre", "propietario_nombre", "cantidad")}
                    for d in detalles]
    venta["detalles"] = detalles
    if incluir_financiero:
        venta["pagos"] = filas_a_dicts(conn.execute(
            "SELECT * FROM pagos WHERE venta_id = ?", (venta_id,)).fetchall())
        venta["fotografias"] = filas_a_dicts(conn.execute(
            "SELECT * FROM fotografias WHERE venta_id = ?", (venta_id,)).fetchall())
    venta["observaciones"] = filas_a_dicts(conn.execute(
        """SELECT o.*, u.nombre AS usuario_nombre FROM observaciones o
           JOIN usuarios u ON u.id = o.usuario_id
           WHERE o.venta_id = ? ORDER BY o.creado_en""", (venta_id,)).fetchall())
    return venta


def listar_ventas(
    conn: sqlite3.Connection,
    usuario: dict,
    desde: str | None = None,
    hasta: str | None = None,
    trabajador_id: str | None = None,
    propietario_id: str | None = None,
    tipo_venta: str | None = None,
) -> list[dict]:
    """Consultas por trabajador, propietario, tipo y periodo (10.1)."""
    if not tiene_permiso(usuario["rol"], "consultar_todas_ventas"):
        requiere_permiso(usuario["rol"], "consultar_propias_ventas")
        trabajador_id = usuario["id"]
    sql = "SELECT DISTINCT v.* FROM ventas v"
    joins = []
    where = ["1 = 1"]
    params: list = []
    if propietario_id:
        joins.append("JOIN venta_detalles d ON d.venta_id = v.id")
        where.append("d.propietario_id = ?")
        params.append(propietario_id)
    sql += (" " + " ".join(joins)) if joins else ""
    if trabajador_id:
        where.append("v.usuario_id = ?")
        params.append(trabajador_id)
    if tipo_venta:
        where.append("v.tipo = ?")
        params.append(tipo_venta)
    if desde:
        where.append("v.fecha >= ?")
        params.append(desde)
    if hasta:
        where.append("v.fecha <= ?")
        params.append(hasta)
    sql += " WHERE " + " AND ".join(where) + " ORDER BY v.fecha DESC"
    return filas_a_dicts(conn.execute(sql, params).fetchall())


# ---------------------------------------------------------------------------
# Apartado limitado del subadministrador (Fase 10 / RB-03)
# ---------------------------------------------------------------------------

def apartado_personal_subadministrador(conn: sqlite3.Connection, usuario: dict) -> dict:
    """Solo información no financiera de sus propios productos.

    Nunca devuelve precios, totales, pagos, saldos ni ganancias.
    """
    requiere_permiso(usuario["rol"], "apartado_personal")
    if not usuario.get("propietario_id"):
        raise ValueError("El subadministrador no tiene un propietario asociado.")
    pid = usuario["propietario_id"]
    productos = filas_a_dicts(conn.execute(
        """SELECT id, nombre, activo FROM productos
           WHERE propietario_id = ? AND activo = 1 ORDER BY nombre""", (pid,)
    ).fetchall())
    cantidades = filas_a_dicts(conn.execute(
        """SELECT p.nombre AS producto, SUM(d.cantidad) AS cantidad_vendida,
                  COUNT(DISTINCT d.venta_id) AS cantidad_ventas
           FROM venta_detalles d JOIN productos p ON p.id = d.producto_id
           WHERE d.propietario_id = ?
           GROUP BY p.id, p.nombre ORDER BY p.nombre""", (pid,)
    ).fetchall())
    return {"propietario": usuario["nombre"], "productos": productos,
            "cantidades_vendidas": cantidades}


# ---------------------------------------------------------------------------
# Finanzas, entregas y cierre diario (Fase 11 / RB-07, RB-14, RB-15)
# ---------------------------------------------------------------------------

def registrar_movimiento_financiero(conn: sqlite3.Connection, administrador: dict,
                                    tipo: str, monto: float, categoria: str = "",
                                    descripcion: str = "", fecha: str | None = None) -> dict:
    requiere_permiso(administrador["rol"], "informacion_financiera")
    if tipo not in ("inversion", "ingreso", "gasto", "egreso"):
        raise ValueError("Tipo de movimiento inválido.")
    if monto <= 0:
        raise ValueError("El monto debe ser mayor a cero.")
    mid = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO movimientos_financieros
           (id, tipo, monto, categoria, descripcion, fecha, usuario_id, creado_en, sync_state)
           VALUES (?,?,?,?,?,?,?,'pendiente')""",
        (mid, tipo, float(monto), categoria, descripcion,
         fecha or date.today().isoformat(), administrador["id"], seguridad.ahora_iso()),
    )
    registro_auditoria(conn, "movimiento_financiero", mid, "crear",
                       administrador["id"], f"{tipo}: {monto}")
    conn.commit()
    return {"id": mid, "tipo": tipo, "monto": monto}


def registrar_entrega(conn: sqlite3.Connection, administrador: dict,
                      propietario_id: str, monto: float,
                      nota: str = "", fecha: str | None = None) -> dict:
    """Entregas completas o parciales a propietarios (RB-15)."""
    requiere_permiso(administrador["rol"], "informacion_financiera")
    if monto <= 0:
        raise ValueError("El monto debe ser mayor a cero.")
    eid = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO entregas_propietario
           (id, propietario_id, monto, fecha, nota, usuario_id, creado_en, sync_state)
           VALUES (?,?,?,?,?,?,?,'pendiente')""",
        (eid, propietario_id, float(monto), fecha or date.today().isoformat(),
         nota, administrador["id"], seguridad.ahora_iso()),
    )
    registro_auditoria(conn, "entrega", eid, "crear", administrador["id"],
                       f"propietario={propietario_id}, monto={monto}")
    conn.commit()
    return {"id": eid, "propietario_id": propietario_id, "monto": monto}


def cuentas_por_propietario(conn: sqlite3.Connection, administrador: dict,
                            desde: str | None = None, hasta: str | None = None) -> list[dict]:
    """Sin comisión (RB-07): corresponde el valor completo de sus productos."""
    requiere_permiso(administrador["rol"], "informacion_financiera")
    where = ["1 = 1"]
    params: list = []
    if desde:
        where.append("v.fecha >= ?")
        params.append(desde)
    if hasta:
        where.append("v.fecha <= ?")
        params.append(hasta)
    vendido = filas_a_dicts(conn.execute(
        f"""SELECT pr.id AS propietario_id, pr.nombre AS propietario,
                   COALESCE(SUM(d.subtotal), 0) AS total_vendido
            FROM propietarios pr
            LEFT JOIN venta_detalles d ON d.propietario_id = pr.id
            LEFT JOIN ventas v ON v.id = d.venta_id AND {' AND '.join(where)}
            WHERE pr.activo = 1
            GROUP BY pr.id, pr.nombre""", params
    ).fetchall())
    entregado = {
        r["propietario_id"]: r["total_entregado"]
        for r in conn.execute(
            "SELECT propietario_id, COALESCE(SUM(monto), 0) AS total_entregado"
            " FROM entregas_propietario GROUP BY propietario_id"
        ).fetchall()
    }
    resultado = []
    for fila in vendido:
        entregas = float(entregado.get(fila["propietario_id"], 0.0))
        pendiente = round(float(fila["total_vendido"]) - entregas, 2)
        resultado.append({
            "propietario_id": fila["propietario_id"],
            "propietario": fila["propietario"],
            "total_vendido": float(fila["total_vendido"]),
            "total_entregado": entregas,
            "saldo_pendiente": pendiente,
        })
    return resultado


def cierre_diario(conn: sqlite3.Connection, administrador: dict,
                  fecha: str | None = None) -> dict:
    """Resumen del día con cálculos (9.5), sin control de efectivo físico en caja."""
    requiere_permiso(administrador["rol"], "informacion_financiera")
    fecha = fecha or date.today().isoformat()
    inicio, fin = f"{fecha}T00:00:00", f"{fecha}T23:59:59"
    ventas = conn.execute(
        "SELECT COUNT(*) AS cantidad, COALESCE(SUM(total),0) AS total"
        " FROM ventas WHERE fecha >= ? AND fecha <= ?", (inicio, fin)
    ).fetchone()
    movimientos = filas_a_dicts(conn.execute(
        "SELECT tipo, COALESCE(SUM(monto),0) AS total FROM movimientos_financieros"
        " WHERE fecha = ? GROUP BY tipo", (fecha,)
    ).fetchall())
    por_tipo = {m["tipo"]: float(m["total"]) for m in movimientos}
    return {
        "fecha": fecha,
        "cantidad_ventas": ventas["cantidad"],
        "total_ventas": float(ventas["total"]),
        "gastos": por_tipo.get("gasto", 0.0) + por_tipo.get("egreso", 0.0),
        "ingresos_extra": por_tipo.get("ingreso", 0.0),
        "inversion": por_tipo.get("inversion", 0.0),
        "ganancia_neta_estimada": round(
            float(ventas["total"]) + por_tipo.get("ingreso", 0.0)
            - por_tipo.get("gasto", 0.0) - por_tipo.get("egreso", 0.0)
            - por_tipo.get("inversion", 0.0), 2),
        "movimientos": movimientos,
    }


# ---------------------------------------------------------------------------
# Inventario diario, devoluciones e informes (Fase 12 / 8.1-8.5, RB-18)
# ---------------------------------------------------------------------------

def ajustar_cantidad_diaria(conn: sqlite3.Connection, usuario: dict,
                            fecha: str, producto_id: str, cantidad: int,
                            nota: str = "") -> dict:
    """Ajustes del resumen diario; NO modifica una venta individual cerrada (8.5)."""
    requiere_permiso(usuario["rol"], "ajustes_diarios")
    if fecha < date.today().isoformat():
        raise ValueError("El registro diario de días anteriores está bloqueado (8.5).")
    if cantidad < 0:
        raise ValueError("La cantidad no puede ser negativa.")
    aid = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO ajustes_diarios
           (id, fecha, producto_id, cantidad_ajustada, nota, usuario_id, creado_en)
           VALUES (?,?,?,?,?,?,?)""",
        (aid, fecha, producto_id, cantidad, nota, usuario["id"], seguridad.ahora_iso()),
    )
    conn.commit()
    return {"id": aid, "fecha": fecha, "producto_id": producto_id,
            "cantidad_ajustada": cantidad}


def registrar_devolucion(conn: sqlite3.Connection, usuario: dict,
                         producto_id: str, cantidad: int, nota: str,
                         venta_id: str | None = None) -> dict:
    requiere_permiso(usuario["rol"], "devoluciones")
    did = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO devoluciones
           (id, venta_id, producto_id, cantidad, nota, usuario_id, fecha, creado_en)
           VALUES (?,?,?,?,?,?,?,?)""",
        (did, venta_id, producto_id, cantidad, nota.strip(), usuario["id"],
         date.today().isoformat(), seguridad.ahora_iso()),
    )
    conn.commit()
    return {"id": did, "producto_id": producto_id, "cantidad": cantidad, "nota": nota}


def inicio_de_periodo(periodo: str, referencia: date | None = None) -> str:
    """Devuelve la fecha de inicio ISO para dia/semana/quincena/mes/año (RB-18)."""
    ref = referencia or date.today()
    if periodo == "dia":
        inicio = ref
    elif periodo == "semana":
        inicio = ref - timedelta(days=ref.weekday())
    elif periodo == "quincena":
        inicio = ref.replace(day=1 if ref.day <= 15 else 16)
    elif periodo == "mes":
        inicio = ref.replace(day=1)
    elif periodo == "ano":
        inicio = ref.replace(month=1, day=1)
    else:
        raise ValueError(f"Periodo inválido: {periodo}")
    return f"{inicio.isoformat()}T00:00:00"


def informe_operativo(conn: sqlite3.Connection, administrador: dict,
                      periodo: str = "mes", desde: str | None = None,
                      hasta: str | None = None) -> dict:
    """Informes por semana, quincena y mes, con gráficas de datos (10.2)."""
    requiere_permiso(administrador["rol"], "informes")
    desde = desde or inicio_de_periodo(periodo)
    hasta = hasta or datetime.now(timezone.utc).isoformat(timespec="seconds")
    ventas = filas_a_dicts(conn.execute(
        "SELECT * FROM ventas WHERE fecha >= ? AND fecha <= ? ORDER BY fecha",
        (desde, hasta),
    ).fetchall())
    por_dia: dict[str, float] = {}
    for v in ventas:
        dia = v["fecha"][:10]
        por_dia[dia] = round(por_dia.get(dia, 0.0) + float(v["total"]), 2)
    mas_vendidos = filas_a_dicts(conn.execute(
        """SELECT p.nombre AS producto, SUM(d.cantidad) AS cantidad,
                  SUM(d.subtotal) AS total
           FROM venta_detalles d JOIN productos p ON p.id = d.producto_id
           JOIN ventas v ON v.id = d.venta_id
           WHERE v.fecha >= ? AND v.fecha <= ?
           GROUP BY p.id, p.nombre ORDER BY cantidad DESC LIMIT 20""", (desde, hasta)
    ).fetchall())
    por_propietario = filas_a_dicts(conn.execute(
        """SELECT pr.nombre AS propietario, SUM(d.subtotal) AS total,
                  SUM(d.cantidad) AS unidades
           FROM venta_detalles d
           JOIN propietarios pr ON pr.id = d.propietario_id
           JOIN ventas v ON v.id = d.venta_id
           WHERE v.fecha >= ? AND v.fecha <= ?
           GROUP BY pr.id, pr.nombre ORDER BY total DESC""", (desde, hasta)
    ).fetchall())
    por_metodo = filas_a_dicts(conn.execute(
        """SELECT pg.metodo, COUNT(*) AS cantidad, SUM(pg.monto) AS total,
                  SUM(CASE WHEN pg.estado_verificacion='pendiente' THEN 1 ELSE 0 END)
                    AS pendientes_verificacion
           FROM pagos pg JOIN ventas v ON v.id = pg.venta_id
           WHERE v.fecha >= ? AND v.fecha <= ?
           GROUP BY pg.metodo""", (desde, hasta)
    ).fetchall())
    return {
        "periodo": periodo, "desde": desde, "hasta": hasta,
        "cantidad_ventas": len(ventas),
        "total_vendido": round(sum(float(v["total"]) for v in ventas), 2),
        "ventas_por_dia": por_dia,
        "productos_mas_vendidos": mas_vendidos,
        "por_propietario": por_propietario,
        "por_metodo_pago": por_metodo,
    }


def bebidas_sin_ventas(conn: sqlite3.Connection, administrador: dict) -> list[dict]:
    """Requisito 8.3: días transcurridos desde la última venta de cada bebida."""
    requiere_permiso(administrador["rol"], "informes")
    hoy = date.today()
    filas = conn.execute(
        """SELECT p.id, p.nombre, MAX(v.fecha) AS ultima_venta
           FROM productos p
           LEFT JOIN categorias c ON c.id = p.categoria_id
           LEFT JOIN venta_detalles d ON d.producto_id = p.id
           LEFT JOIN ventas v ON v.id = d.venta_id
           WHERE p.activo = 1 AND LOWER(COALESCE(c.nombre,'')) LIKE '%bebida%'
           GROUP BY p.id, p.nombre"""
    ).fetchall()
    resultado = []
    for f in filas:
        dias = None
        if f["ultima_venta"]:
            dias = (hoy - date.fromisoformat(f["ultima_venta"][:10])).days
        resultado.append({"producto": f["nombre"], "ultima_venta": f["ultima_venta"],
                          "dias_sin_ventas": dias})
    return resultado


def historial_auditoria(conn: sqlite3.Connection, administrador: dict,
                        limite: int = 100) -> list[dict]:
    requiere_permiso(administrador["rol"], "auditoria")
    return filas_a_dicts(conn.execute(
        "SELECT * FROM auditoria ORDER BY fecha DESC LIMIT ?", (limite,)
    ).fetchall())
