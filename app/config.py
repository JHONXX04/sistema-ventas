"""Configuración general del Sistema de ventas (versión beta).

Todas las rutas son relativas a la raíz del proyecto para que el sistema
funcione igual en Windows y en Android (Termux / Pydroid) sin cambiar código.
"""

from __future__ import annotations

import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("SISTEMA_VENTAS_DATA", str(RAIZ / "data")))

DB_SERVIDOR = DATA_DIR / "servidor" / "sistema_ventas.db"
DB_CLIENTE = DATA_DIR / "local" / "cliente.db"
FOTOS_SERVIDOR = DATA_DIR / "servidor" / "fotos"
FOTOS_CLIENTE = DATA_DIR / "local" / "fotos"

PUERTO = int(os.environ.get("SISTEMA_VENTAS_PUERTO", "8765"))
HOST = os.environ.get("SISTEMA_VENTAS_HOST", "0.0.0.0")
SERVIDOR_URL_PREDETERMINADA = os.environ.get(
    "SISTEMA_VENTAS_URL", f"http://127.0.0.1:{PUERTO}"
)

# Reglas de negocio confirmadas en la especificación de requisitos v1.0 (RB-05, RB-10).
DIAS_VIGENCIA_SESION = int(os.environ.get("SISTEMA_VENTAS_SESION_DIAS", "7"))
MAX_FOTOS_POR_VENTA = 3
METODOS_PAGO = ("efectivo", "nequi", "daviplata", "bancolombia", "nubank", "otro")
ESTADOS_VERIFICACION = ("pendiente", "verificado", "no_realizado")
TIPOS_VENTA = ("interna", "externa")
ROLES = ("admin_general", "subadministrador", "trabajador")

# Tamaño máximo de un archivo adjunto codificado en base64 (8 MB por foto).
MAX_FOTO_BYTES = 8 * 1024 * 1024
