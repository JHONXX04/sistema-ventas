"""Base de datos SQLite: esquema, integridad y conexiones.

Se usa SQLite porque funciona sin servidor externo, en Windows y Android,
y permite conservar los registros localmente cuando no hay internet (11.1).
"""

from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path

from . import config, seguridad

ESQUEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS config (
    clave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS usuarios (
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    usuario TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    rol TEXT NOT NULL CHECK (rol IN ('admin_general','subadministrador','trabajador')),
    propietario_id TEXT,
    activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0,1)),
    creado_en TEXT NOT NULL,
    creado_por TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_unico_admin_general
    ON usuarios(rol) WHERE rol = 'admin_general' AND activo = 1;

CREATE TABLE IF NOT EXISTS tokens (
    token_hash TEXT PRIMARY KEY,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id),
    dispositivo_id TEXT,
    creado_en TEXT NOT NULL,
    expira_en TEXT NOT NULL,
    revocado INTEGER NOT NULL DEFAULT 0 CHECK (revocado IN (0,1))
);

CREATE TABLE IF NOT EXISTS dispositivos (
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    tipo TEXT NOT NULL CHECK (tipo IN ('windows','android','otro')),
    token_hash TEXT NOT NULL,
    registrado_en TEXT NOT NULL,
    ultima_sincronizacion TEXT,
    activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0,1))
);

CREATE TABLE IF NOT EXISTS propietarios (
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    usuario_id TEXT UNIQUE REFERENCES usuarios(id),
    activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0,1)),
    creado_en TEXT NOT NULL,
    sync_state TEXT NOT NULL DEFAULT 'sincronizada'
);

CREATE TABLE IF NOT EXISTS categorias (
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL UNIQUE,
    creado_en TEXT NOT NULL,
    sync_state TEXT NOT NULL DEFAULT 'sincronizada'
);

CREATE TABLE IF NOT EXISTS productos (
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    precio REAL NOT NULL CHECK (precio >= 0),
    categoria_id TEXT REFERENCES categorias(id),
    propietario_id TEXT NOT NULL REFERENCES propietarios(id),
    imagen_path TEXT,
    activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0,1)),
    creado_en TEXT NOT NULL,
    actualizado_en TEXT NOT NULL,
    dispositivo_id TEXT,
    sync_state TEXT NOT NULL DEFAULT 'pendiente'
);

CREATE TABLE IF NOT EXISTS ventas (
    id TEXT PRIMARY KEY,
    tipo TEXT NOT NULL DEFAULT 'interna' CHECK (tipo IN ('interna','externa')),
    usuario_id TEXT NOT NULL REFERENCES usuarios(id),
    total REAL NOT NULL CHECK (total >= 0),
    conciliacion TEXT NOT NULL DEFAULT 'cuadrada'
        CHECK (conciliacion IN ('cuadrada','faltante','excedente')),
    estado TEXT NOT NULL DEFAULT 'cerrada' CHECK (estado = 'cerrada'),
    fecha TEXT NOT NULL,
    creado_en TEXT NOT NULL,
    dispositivo_id TEXT,
    sync_state TEXT NOT NULL DEFAULT 'pendiente'
);

CREATE TABLE IF NOT EXISTS venta_detalles (
    id TEXT PRIMARY KEY,
    venta_id TEXT NOT NULL REFERENCES ventas(id),
    producto_id TEXT NOT NULL REFERENCES productos(id),
    propietario_id TEXT NOT NULL REFERENCES propietarios(id),
    cantidad INTEGER NOT NULL CHECK (cantidad > 0),
    precio_unitario REAL NOT NULL CHECK (precio_unitario >= 0),
    subtotal REAL NOT NULL CHECK (subtotal >= 0),
    creado_en TEXT,
    sync_state TEXT NOT NULL DEFAULT 'pendiente'
);
CREATE INDEX IF NOT EXISTS idx_detalle_venta ON venta_detalles(venta_id);
CREATE INDEX IF NOT EXISTS idx_detalle_propietario ON venta_detalles(propietario_id);

CREATE TABLE IF NOT EXISTS pagos (
    id TEXT PRIMARY KEY,
    venta_id TEXT NOT NULL REFERENCES ventas(id),
    metodo TEXT NOT NULL CHECK (metodo IN ('efectivo','nequi','daviplata','bancolombia','nubank','otro')),
    monto REAL NOT NULL CHECK (monto > 0),
    recibido REAL,
    cambio REAL,
    nota TEXT,
    estado_verificacion TEXT NOT NULL DEFAULT 'pendiente'
        CHECK (estado_verificacion IN ('pendiente','verificado','no_realizado')),
    comprobante_path TEXT,
    verificado_por TEXT REFERENCES usuarios(id),
    verificado_en TEXT,
    creado_en TEXT NOT NULL,
    dispositivo_id TEXT,
    sync_state TEXT NOT NULL DEFAULT 'pendiente'
);
CREATE INDEX IF NOT EXISTS idx_pago_venta ON pagos(venta_id);

CREATE TABLE IF NOT EXISTS fotografias (
    id TEXT PRIMARY KEY,
    venta_id TEXT NOT NULL REFERENCES ventas(id),
    pago_id TEXT REFERENCES pagos(id),
    archivo TEXT NOT NULL,
    nota TEXT,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id),
    creado_en TEXT NOT NULL,
    sync_state TEXT NOT NULL DEFAULT 'pendiente'
);
CREATE INDEX IF NOT EXISTS idx_foto_venta ON fotografias(venta_id);

CREATE TABLE IF NOT EXISTS observaciones (
    id TEXT PRIMARY KEY,
    venta_id TEXT NOT NULL REFERENCES ventas(id),
    usuario_id TEXT NOT NULL REFERENCES usuarios(id),
    nota TEXT NOT NULL,
    creado_en TEXT NOT NULL,
    sync_state TEXT NOT NULL DEFAULT 'pendiente'
);

CREATE TABLE IF NOT EXISTS movimientos_financieros (
    id TEXT PRIMARY KEY,
    tipo TEXT NOT NULL CHECK (tipo IN ('inversion','ingreso','gasto','egreso')),
    monto REAL NOT NULL CHECK (monto > 0),
    categoria TEXT,
    descripcion TEXT,
    fecha TEXT NOT NULL,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id),
    creado_en TEXT NOT NULL,
    sync_state TEXT NOT NULL DEFAULT 'pendiente'
);

CREATE TABLE IF NOT EXISTS entregas_propietario (
    id TEXT PRIMARY KEY,
    propietario_id TEXT NOT NULL REFERENCES propietarios(id),
    monto REAL NOT NULL CHECK (monto > 0),
    fecha TEXT NOT NULL,
    nota TEXT,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id),
    creado_en TEXT NOT NULL,
    sync_state TEXT NOT NULL DEFAULT 'pendiente'
);

CREATE TABLE IF NOT EXISTS ajustes_diarios (
    id TEXT PRIMARY KEY,
    fecha TEXT NOT NULL,
    producto_id TEXT NOT NULL REFERENCES productos(id),
    cantidad_ajustada INTEGER NOT NULL CHECK (cantidad_ajustada >= 0),
    nota TEXT,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id),
    creado_en TEXT NOT NULL,
    sync_state TEXT NOT NULL DEFAULT 'pendiente',
    UNIQUE(fecha, producto_id)
);

CREATE TABLE IF NOT EXISTS devoluciones (
    id TEXT PRIMARY KEY,
    venta_id TEXT REFERENCES ventas(id),
    producto_id TEXT NOT NULL REFERENCES productos(id),
    cantidad INTEGER NOT NULL CHECK (cantidad > 0),
    nota TEXT NOT NULL,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id),
    fecha TEXT NOT NULL,
    creado_en TEXT NOT NULL,
    sync_state TEXT NOT NULL DEFAULT 'pendiente'
);

CREATE TABLE IF NOT EXISTS cola_sincronizacion (
    id TEXT PRIMARY KEY,
    entidad TEXT NOT NULL,
    entidad_id TEXT NOT NULL,
    payload TEXT NOT NULL,
    estado TEXT NOT NULL DEFAULT 'pendiente'
        CHECK (estado IN ('pendiente','enviando','confirmada','error')),
    intentos INTEGER NOT NULL DEFAULT 0,
    creado_en TEXT NOT NULL,
    ultimo_error TEXT,
    confirmado_en TEXT
);

CREATE TABLE IF NOT EXISTS sincronizaciones_recibidas (
    operacion_id TEXT PRIMARY KEY,
    entidad TEXT NOT NULL,
    dispositivo_id TEXT,
    recibido_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auditoria (
    id TEXT PRIMARY KEY,
    entidad TEXT NOT NULL,
    entidad_id TEXT NOT NULL,
    accion TEXT NOT NULL,
    usuario_id TEXT,
    detalle TEXT,
    fecha TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_auditoria_fecha ON auditoria(fecha);

-- RB-09: una venta finalizada nunca se edita ni se elimina.
-- Se permite únicamente actualizar sync_state tras la confirmación del servidor.
CREATE TRIGGER IF NOT EXISTS trg_venta_no_editar
BEFORE UPDATE ON ventas
WHEN OLD.estado = 'cerrada' AND (
    NEW.tipo IS NOT OLD.tipo OR
    NEW.usuario_id IS NOT OLD.usuario_id OR
    NEW.total IS NOT OLD.total OR
    NEW.conciliacion IS NOT OLD.conciliacion OR
    NEW.estado IS NOT OLD.estado OR
    NEW.fecha IS NOT OLD.fecha OR
    NEW.creado_en IS NOT OLD.creado_en OR
    NEW.dispositivo_id IS NOT OLD.dispositivo_id
)
BEGIN
    SELECT RAISE(ABORT, 'Una venta cerrada no puede editarse (RB-09)');
END;

CREATE TRIGGER IF NOT EXISTS trg_venta_no_borrar
BEFORE DELETE ON ventas
BEGIN
    SELECT RAISE(ABORT, 'Las ventas no se eliminan; se documentan con observaciones (RB-09)');
END;

CREATE TRIGGER IF NOT EXISTS trg_pago_no_borrar
BEFORE DELETE ON pagos
BEGIN
    SELECT RAISE(ABORT, 'Los pagos registrados no se eliminan');
END;

CREATE TRIGGER IF NOT EXISTS trg_detalle_no_borrar
BEFORE DELETE ON venta_detalles
BEGIN
    SELECT RAISE(ABORT, 'Los detalles de venta registrados no se eliminan');
END;

-- RB-10: máximo 3 fotografías por venta.
CREATE TRIGGER IF NOT EXISTS trg_max_tres_fotos
BEFORE INSERT ON fotografias
WHEN (SELECT COUNT(*) FROM fotografias WHERE venta_id = NEW.venta_id) >= 3
BEGIN
    SELECT RAISE(ABORT, 'Máximo 3 fotografías por venta (RB-10)');
END;

-- Requisito 8.5: al pasar al día siguiente el registro diario queda bloqueado.
CREATE TRIGGER IF NOT EXISTS trg_ajuste_dia_bloqueado
BEFORE UPDATE ON ajustes_diarios
WHEN OLD.fecha < date('now')
BEGIN
    SELECT RAISE(ABORT, 'El registro diario de días anteriores está bloqueado (8.5)');
END;
"""


def conectar(ruta: Path | str) -> sqlite3.Connection:
    """Abre una conexión SQLite con claves foráneas activadas y filas por nombre."""
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(ruta), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def inicializar(ruta: Path | str, sembrar_datos: bool = False) -> None:
    """Crea el esquema completo. Si sembrar_datos=True crea cuentas de prueba."""
    conn = conectar(ruta)
    try:
        conn.executescript(ESQUEMA_SQL)
        conn.execute(
            "INSERT OR IGNORE INTO config(clave, valor) VALUES (?, ?)",
            ("esquema_version", "beta-1.0"),
        )
        conn.execute(
            "INSERT OR IGNORE INTO config(clave, valor) VALUES (?, ?)",
            ("servidor_url", config.SERVIDOR_URL_PREDETERMINADA),
        )
        if sembrar_datos:
            _sembrar(conn)
        conn.commit()
    finally:
        conn.close()


def _id_estable(etiqueta: str) -> str:
    """UUID determinista para datos de ejemplo (evita duplicados al sincronizar)."""
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"sistema-ventas-beta/{etiqueta}"))


def _sembrar(conn: sqlite3.Connection) -> None:
    """Datos de ejemplo para probar la beta (cambiar contraseñas antes de uso real)."""
    if conn.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] > 0:
        return
    ahora = seguridad.ahora_iso()
    admin_id = _id_estable("usuario/admin")
    trabajador_id = _id_estable("usuario/vendedor1")
    sub_id = _id_estable("usuario/propietario1")
    prop_casa = _id_estable("propietario/casa")
    prop_tercero = _id_estable("propietario/tercero")

    usuarios = [
        (admin_id, "Administrador General", "admin",
         seguridad.hash_contrasena("Admin1234!"), "admin_general", None, ahora, None),
        (trabajador_id, "Vendedor de prueba", "vendedor1",
         seguridad.hash_contrasena("Vendedor1234!"), "trabajador", None, ahora, admin_id),
        (sub_id, "Propietario de prueba", "propietario1",
         seguridad.hash_contrasena("Propietario1234!"), "subadministrador", prop_tercero, ahora, admin_id),
    ]
    conn.executemany(
        """INSERT INTO usuarios
           (id, nombre, usuario, password_hash, rol, propietario_id, creado_en, creado_por)
           VALUES (?,?,?,?,?,?,?,?)""",
        usuarios,
    )
    conn.executemany(
        """INSERT INTO propietarios (id, nombre, usuario_id, creado_en, sync_state)
           VALUES (?,?,?,?,'sincronizada')""",
        [(prop_casa, "Negocio principal", None, ahora),
         (prop_tercero, "Propietario externo", sub_id, ahora)],
    )
    cats = {nombre: _id_estable(f"categoria/{nombre}")
            for nombre in ("Fritos", "Arepas", "Bebidas", "Otros")}
    conn.executemany(
        "INSERT OR IGNORE INTO categorias (id, nombre, creado_en, sync_state)"
        " VALUES (?,?,?,'sincronizada')",
        [(v, k, ahora) for k, v in cats.items()],
    )
    productos = [
        ("Empanada", 7000.0, cats["Fritos"], prop_casa),
        ("Arepa de huevo", 4000.0, cats["Arepas"], prop_casa),
        ("Gaseosa", 3000.0, cats["Bebidas"], prop_casa),
        ("Producto de tercero", 5000.0, cats["Otros"], prop_tercero),
    ]
    conn.executemany(
        """INSERT OR IGNORE INTO productos
           (id, nombre, precio, categoria_id, propietario_id, activo, creado_en,
            actualizado_en, sync_state)
           VALUES (?,?,?,?,?,1,?,?,'sincronizada')""",
        [(_id_estable(f"producto/{p[0]}"), p[0], p[1], p[2], p[3], ahora, ahora)
         for p in productos],
    )
    conn.execute(
        "INSERT INTO auditoria (id, entidad, entidad_id, accion, usuario_id, detalle, fecha)"
        " VALUES (?,?,?,?,?,?,?)",
        (str(uuid.uuid4()), "sistema", "beta", "inicializacion", admin_id,
         "Datos de ejemplo creados para la versión beta", ahora),
    )
