"""Respaldos automáticos de la base de datos local del servidor.

Usa sqlite3.Connection.backup(), que genera una copia consistente incluso
mientras el servidor está atendiendo peticiones. Los archivos se guardan en
data/servidor/respaldos/ y nunca se suben a GitHub (.gitignore).
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path

from . import config, db

CARPETA_RESPALDOS = config.DATA_DIR / "servidor" / "respaldos"
DIAS_A_CONSERVAR = 7


def crear_respaldo(ruta_db: Path | str | None = None,
                   carpeta: Path | str | None = None,
                   etiqueta: str = "respaldo") -> Path:
    """Crea una copia con fecha/hora y devuelve la ruta del archivo generado."""
    origen = Path(ruta_db or config.DB_SERVIDOR)
    destino_dir = Path(carpeta or CARPETA_RESPALDOS)
    destino_dir.mkdir(parents=True, exist_ok=True)
    nombre = f"{etiqueta}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
    destino = destino_dir / nombre

    orig = db.conectar(origen)
    try:
        copia = db.conectar(destino)
        try:
            orig.backup(copia)
        finally:
            copia.close()
    finally:
        orig.close()
    return destino


def respaldo_diario(ruta_db: Path | str | None = None,
                    conservar: int = DIAS_A_CONSERVAR) -> Path | None:
    """Hace un respaldo al día al arrancar el servidor y limpia los antiguos.

    Devuelve la ruta si creó uno nuevo, o None si hoy ya existe.
    """
    origen = Path(ruta_db or config.DB_SERVIDOR)
    if not origen.exists():
        return None
    destino_dir = CARPETA_RESPALDOS
    hoy = date.today().isoformat().replace("-", "")
    ya_hay = sorted(destino_dir.glob(f"respaldo_{hoy}_*.db")) if destino_dir.exists() else []
    if ya_hay:
        return None
    nuevo = crear_respaldo(origen, destino_dir, "respaldo")

    # Conservar solo los últimos 'conservar' archivos para no llenar el disco.
    todos = sorted(destino_dir.glob("respaldo_*.db"), reverse=True)
    for viejo in todos[conservar:]:
        try:
            viejo.unlink()
        except OSError:
            pass
    return nuevo


def listar_respaldos(carpeta: Path | str | None = None) -> list[Path]:
    d = Path(carpeta or CARPETA_RESPALDOS)
    if not d.exists():
        return []
    return sorted(d.glob("respaldo_*.db"), reverse=True)
