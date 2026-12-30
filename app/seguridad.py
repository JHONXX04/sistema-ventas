"""Seguridad: contraseñas, tokens de sesión y control de permisos por rol.

Se usa únicamente la biblioteca estándar de Python (pbkdf2_hmac, secrets, hmac).
Nunca se guarda una contraseña en texto plano ni un token sin cifrar.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from . import config

ITERACIONES_PBKDF2 = 200_000


def ahora_iso() -> str:
    """Fecha y hora actual en UTC, en formato ISO-8601 legible y ordenable."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def expira_en_iso(dias: int = config.DIAS_VIGENCIA_SESION) -> str:
    """Calcula la fecha de vencimiento de una sesión (7 días por defecto, RB-05)."""
    return (datetime.now(timezone.utc) + timedelta(days=dias)).isoformat(timespec="seconds")


def sha256_hex(valor: str) -> str:
    return hashlib.sha256(valor.encode("utf-8")).hexdigest()


def hash_contrasena(contrasena: str) -> str:
    """Devuelve pbkdf2_sha256$ITERACIONES$salt$hash."""
    salt = secrets.token_bytes(16)
    derivada = hashlib.pbkdf2_hmac(
        "sha256", contrasena.encode("utf-8"), salt, ITERACIONES_PBKDF2
    )
    return f"pbkdf2_sha256${ITERACIONES_PBKDF2}${salt.hex()}${derivada.hex()}"


def verificar_contrasena(contrasena: str, guardado: str) -> bool:
    """Compara en tiempo constante para evitar ataques de canal lateral."""
    try:
        algoritmo, iteraciones, salt_hex, hash_hex = guardado.split("$")
        if algoritmo != "pbkdf2_sha256":
            return False
        derivada = hashlib.pbkdf2_hmac(
            "sha256",
            contrasena.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iteraciones),
        )
        return hmac.compare_digest(derivada.hex(), hash_hex)
    except (ValueError, AttributeError):
        return False


def generar_token() -> str:
    """Token aleatorio de 32 bytes (64 caracteres hexadecimales)."""
    return secrets.token_hex(32)


def sesion_vigente(expira_en: str) -> bool:
    """True si la sesión aún no vence. Al vencer se pide login de nuevo (RB-05)."""
    try:
        return datetime.now(timezone.utc) < datetime.fromisoformat(expira_en)
    except ValueError:
        return False


# Matriz de permisos (sección 3 del documento de requisitos y RB-01..RB-03).
PERMISOS: dict[str, frozenset[str]] = {
    "admin_general": frozenset({
        "gestionar_cuentas",
        "administrar_productos",
        "registrar_ventas",
        "consultar_todas_ventas",
        "informacion_financiera",
        "verificar_pagos",
        "observar_ventas",
        "ajustes_diarios",
        "devoluciones",
        "informes",
        "exportar",
        "sincronizar",
        "auditoria",
        "historial_fotos",
        "respaldo",
    }),
    "subadministrador": frozenset({
        # Sin permisos financieros, sin administración, sin ventas (RB-03).
        "apartado_personal",
    }),
    "trabajador": frozenset({
        "registrar_ventas",
        "consultar_propias_ventas",
        "observar_ventas",
        "sincronizar",
    }),
}


def tiene_permiso(rol: str, permiso: str) -> bool:
    return permiso in PERMISOS.get(rol, frozenset())


def requiere_permiso(rol: str, permiso: str) -> None:
    if not tiene_permiso(rol, permiso):
        raise PermisoDenegado(
            f"El rol '{rol}' no tiene permiso para '{permiso}'."
        )


class PermisoDenegado(PermissionError):
    """Excepción de negocio para accesos no autorizados."""
