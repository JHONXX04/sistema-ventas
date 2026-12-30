"""Panel de control de un clic para el servidor local (computador del negocio).

El servidor NO está en la nube: corre en esta misma PC. Al abrir este panel:
  1. Verifica/crea todas las tablas SQLite (sin borrar ni duplicar datos).
  2. Hace un respaldo automático una vez al día.
  3. Muestra un botón grande para ENCENDER o APAGAR el servidor.

Ejecutar:
    python -m app.panel
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tkinter as tk
import urllib.request
from pathlib import Path
from tkinter import messagebox, ttk

from . import config, db, respaldos, servidor

LOG_PATH = config.DATA_DIR / "servidor" / "servidor.log"
TABLAS = (
    "config", "usuarios", "tokens", "dispositivos", "propietarios", "categorias",
    "productos", "ventas", "venta_detalles", "pagos", "fotografias", "observaciones",
    "movimientos_financieros", "entregas_propietario", "ajustes_diarios",
    "devoluciones", "cola_sincronizacion", "sincronizaciones_recibidas", "auditoria",
)


def servidor_responde(puerto: int = config.PUERTO) -> bool:
    """True si el servidor local está atendiendo peticiones."""
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{puerto}/api/salud", timeout=1
        ) as resp:
            return resp.status == 200
    except (OSError, ValueError):
        return False


def pid_activo(pid: int) -> bool:
    """Comprueba si un PID sigue vivo en Windows."""
    try:
        salida = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
            capture_output=True, text=True, timeout=5,
        )
        return str(pid) in salida.stdout
    except (OSError, subprocess.SubprocessError):
        return False


class PanelServidor(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Sistema de ventas — Panel del servidor local")
        self.geometry("720x560")
        self.minsize(660, 500)
        self.configure(bg="#f4f6f8")
        self.proceso: subprocess.Popen | None = None
        self._preparar_base()
        self._construir()
        self._refrescar()

    # --- Preparación de la base (idempotente) -------------------------------
    def _preparar_base(self):
        db.inicializar(config.DB_SERVIDOR, sembrar_datos=True)
        config.FOTOS_SERVIDOR.mkdir(parents=True, exist_ok=True)
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.respaldo_hoy = respaldos.respaldo_diario(config.DB_SERVIDOR)

    def _resumen_base(self) -> str:
        conn = db.conectar(config.DB_SERVIDOR)
        try:
            tablas = [
                r["name"] for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
            ]
            totales = {}
            for t in TABLAS:
                if t in tablas:
                    totales[t] = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            size_mb = config.DB_SERVIDOR.stat().st_size / (1024 * 1024)
            return (
                f"Tablas listas: {len(tablas)} de {len(TABLAS)}   |   "
                f"Tamaño: {size_mb:.2f} MB\n"
                f"Usuarios: {totales.get('usuarios', 0)}   |   "
                f"Productos: {totales.get('productos', 0)}   |   "
                f"Ventas: {totales.get('ventas', 0)}   |   "
                f"Pagos: {totales.get('pagos', 0)}\n"
                f"Base: {config.DB_SERVIDOR}"
            )
        finally:
            conn.close()

    # --- Interfaz -----------------------------------------------------------
    def _construir(self):
        encabezado = tk.Frame(self, bg="#1f4e79", height=78)
        encabezado.pack(fill="x")
        tk.Label(encabezado, text="SISTEMA DE VENTAS — SERVIDOR LOCAL",
                 bg="#1f4e79", fg="white", font=("Segoe UI", 16, "bold")).pack(anchor="w", padx=20, pady=(14, 0))
        tk.Label(encabezado, text="Tu computador es el servidor · Sin nube · Sin costo mensual",
                 bg="#1f4e79", fg="#cfe2f3", font=("Segoe UI", 10)).pack(anchor="w", padx=20)

        marco = tk.Frame(self, bg="#f4f6f8", padx=20, pady=14)
        marco.pack(fill="both", expand=True)

        self.var_estado = tk.StringVar(value="APAGADO")
        fila_estado = ttk.LabelFrame(marco, text="Estado del servidor", padding=12)
        fila_estado.pack(fill="x")
        self.lbl_estado = tk.Label(fila_estado, textvariable=self.var_estado,
                                   fg="#a61c00", bg="#fce4d6", font=("Segoe UI", 14, "bold"),
                                   padx=14, pady=8)
        self.lbl_estado.pack(anchor="w")
        self.lbl_url = tk.Label(fila_estado, text="", justify="left", bg="#f4f6f8",
                                font=("Segoe UI", 10), anchor="w")
        self.lbl_url.pack(fill="x", pady=(8, 0))

        self.btn_encender = tk.Button(
            marco, text="▶  ENCENDER SERVIDOR", command=self._alternar,
            bg="#2e7d32", fg="white", activebackground="#1b5e20",
            font=("Segoe UI", 15, "bold"), cursor="hand2", pady=14,
        )
        self.btn_encender.pack(fill="x", pady=(14, 8))

        accesos = ttk.Frame(marco)
        accesos.pack(fill="x")
        ttk.Button(accesos, text="Abrir app de ventas",
                   command=self._abrir_app).pack(side="left", padx=(0, 8))
        ttk.Button(accesos, text="Hacer respaldo ahora",
                   command=self._respaldo_manual).pack(side="left", padx=(0, 8))
        ttk.Button(accesos, text="Abrir carpeta de datos",
                   command=self._abrir_datos).pack(side="left")

        ttk.Label(marco, text="Base de datos y tablas", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(14, 4))
        self.lbl_base = tk.Label(marco, text=self._resumen_base(), justify="left",
                                 anchor="w", bg="white", relief="solid", bd=1, padx=10, pady=8,
                                 font=("Consolas", 9))
        self.lbl_base.pack(fill="x")

        ttk.Label(marco, text="Registro del servidor (últimas líneas)",
                  font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(12, 4))
        marco_log = tk.Frame(marco, bg="white", bd=1, relief="solid")
        marco_log.pack(fill="both", expand=True)
        self.txt_log = tk.Text(marco_log, height=7, font=("Consolas", 9),
                               bg="#fafafa", fg="#333333", wrap="none")
        self.txt_log.pack(side="left", fill="both", expand=True, padx=4, pady=4)
        ttk.Scrollbar(marco_log, command=self.txt_log.yview).pack(side="right", fill="y")
        self.txt_log.configure(state="disabled")

        tk.Label(marco, text="Cerrar este panel NO apaga el servidor; usa el botón rojo para apagarlo.",
                 bg="#f4f6f8", fg="#666666", font=("Segoe UI", 9)).pack(anchor="w", pady=(8, 0))

    # --- Acciones -----------------------------------------------------------
    def _ejecutar_app(self, modulo: str):
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            subprocess.Popen([sys.executable, "-m", modulo], cwd=str(config.RAIZ),
                             creationflags=flags)
        except OSError as exc:
            messagebox.showerror("No se pudo abrir", str(exc))

    def _abrir_app(self):
        self._ejecutar_app("app.interfaz")

    def _abrir_datos(self):
        try:
            os.startfile(config.DATA_DIR / "servidor")
        except OSError as exc:
            messagebox.showerror("No se pudo abrir la carpeta", str(exc))

    def _respaldo_manual(self):
        try:
            ruta = respaldos.crear_respaldo(config.DB_SERVIDOR)
            messagebox.showinfo("Respaldo listo", f"Copia guardada en:\n{ruta}")
        except sqlite3.Error as exc:
            messagebox.showerror("Error al respaldar", str(exc))

    def _alternar(self):
        if servidor_responde():
            self._apagar()
        else:
            self._encender()

    def _encender(self):
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        try:
            log = open(LOG_PATH, "a", encoding="utf-8")
            self.proceso = subprocess.Popen(
                [sys.executable, "-m", "app.servidor"],
                cwd=str(config.RAIZ), stdout=log, stderr=subprocess.STDOUT,
                creationflags=flags,
            )
            log.close()
        except OSError as exc:
            messagebox.showerror("No se pudo encender", str(exc))
            return
        self.btn_encender.config(state="disabled", text="⏳  ENCENDIENDO...")
        self.after(1200, self._refrescar)

    def _apagar(self):
        pid_file = servidor.archivo_pid()
        pid = None
        if pid_file.exists():
            try:
                pid = int(pid_file.read_text(encoding="utf-8").strip())
            except ValueError:
                pid = None
        if pid and pid_activo(pid):
            try:
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                               capture_output=True, timeout=10)
            except (OSError, subprocess.SubprocessError) as exc:
                messagebox.showerror("No se pudo apagar", str(exc))
                return
        elif self.proceso and self.proceso.poll() is None:
            self.proceso.terminate()
        else:
            messagebox.showinfo(
                "Servidor iniciado fuera del panel",
                "Ese servidor se abrió en otra terminal. Ciérrala para apagarlo,\n"
                "o apaga este panel y vuelve a encenderlo desde aquí.",
            )
            return
        self.after(1000, self._refrescar)

    def _refrescar(self):
        activo = servidor_responde()
        if activo:
            self.var_estado.set("●  ENCENDIDO — listo para recibir ventas")
            self.lbl_estado.config(fg="#1b5e20", bg="#dcedc8")
            self.btn_encender.config(text="■  APAGAR SERVIDOR", bg="#c62828",
                                     activebackground="#8e0000", state="normal")
            ips = servidor.ips_locales()
            lineas = [f"PC y app en esta máquina: http://127.0.0.1:{config.PUERTO}"]
            lineas += [f"Celular (mismo Wi-Fi): http://{ip}:{config.PUERTO}" for ip in ips]
            self.lbl_url.config(text="\n".join(lineas))
        else:
            self.var_estado.set("○  APAGADO — presiona el botón verde")
            self.lbl_estado.config(fg="#a61c00", bg="#fce4d6")
            self.btn_encender.config(text="▶  ENCENDER SERVIDOR", bg="#2e7d32",
                                     activebackground="#1b5e20", state="normal")
            self.lbl_url.config(text=f"Puerto: {config.PUERTO} · Tablas y respaldo diario ya preparados")
        self._leer_log()
        self.after(1000, self._refrescar)

    def _leer_log(self):
        if not LOG_PATH.exists():
            return
        try:
            lineas = LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()[-12:]
        except OSError:
            return
        texto = "\n".join(lineas)
        self.txt_log.config(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.insert("1.0", texto)
        self.txt_log.config(state="disabled")


def main():
    PanelServidor().mainloop()


if __name__ == "__main__":
    main()
