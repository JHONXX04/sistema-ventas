"""Aplicación local offline-first (Windows / Android vía Python).

Guarda todo en SQLite local y sincroniza por HTTP con el servidor principal
cuando hay conexión. Nunca elimina registros locales antes de la confirmación.

Ejecutar:
    python -m app.cliente
"""

from __future__ import annotations

import json
import os
import platform
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from . import config, db, exportar, repositorio as repo, seguridad, sincronizacion as sync


class ClienteLocal:
    """ Fachada de la app: opera sobre la base local y se comunica con el servidor."""

    def __init__(self, ruta_db: Path | str | None = None,
                 url_servidor: str | None = None):
        self.ruta_db = Path(ruta_db or config.DB_CLIENTE)
        db.inicializar(self.ruta_db, sembrar_datos=True)
        config.FOTOS_CLIENTE.mkdir(parents=True, exist_ok=True)
        self.conn = db.conectar(self.ruta_db)
        if url_servidor:
            self.establecer_url_servidor(url_servidor)
        self._asegurar_identidad_dispositivo()

    # --- Configuración local -----------------------------------------------
    def _config_valor(self, clave: str, defecto: str = "") -> str:
        fila = self.conn.execute("SELECT valor FROM config WHERE clave = ?", (clave,)).fetchone()
        return fila["valor"] if fila else defecto

    def _config_guardar(self, clave: str, valor: str) -> None:
        self.conn.execute(
            "INSERT INTO config(clave, valor) VALUES (?,?)"
            " ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor", (clave, valor)
        )
        self.conn.commit()

    def url_servidor(self) -> str:
        return self._config_valor("servidor_url", config.SERVIDOR_URL_PREDETERMINADA).rstrip("/")

    def establecer_url_servidor(self, url: str) -> None:
        self._config_guardar("servidor_url", url.strip().rstrip("/"))

    def _asegurar_identidad_dispositivo(self) -> None:
        if not self._config_valor("dispositivo_id"):
            self._config_guardar("dispositivo_id", str(uuid.uuid4()))
        if not self._config_valor("dispositivo_token"):
            self._config_guardar("dispositivo_token", seguridad.generar_token())
        if not self._config_valor("dispositivo_nombre"):
            self._config_guardar("dispositivo_nombre", f"{platform.node()}-{platform.system()}")

    def dispositivo(self) -> dict:
        return {
            "id": self._config_valor("dispositivo_id"),
            "token": self._config_valor("dispositivo_token"),
            "nombre": self._config_valor("dispositivo_nombre"),
            "tipo": "android" if "Android" in platform.system() or os.environ.get("ANDROID_ROOT") else "windows",
        }

    # --- Sesión (RB-05: vigencia de 7 días) ---------------------------------
    def iniciar_sesion(self, usuario: str, contrasena: str) -> dict:
        sesion = repo.autenticar(self.conn, usuario, contrasena,
                                 self._config_valor("dispositivo_id"))
        self._config_guardar("sesion_token", sesion["token"])
        self._config_guardar("sesion_usuario", json.dumps(sesion["usuario"], ensure_ascii=False))
        self._config_guardar("sesion_expira_en", sesion["expira_en"])
        return sesion["usuario"]

    def usuario_actual(self) -> dict | None:
        token = self._config_valor("sesion_token")
        expira = self._config_valor("sesion_expira_en")
        if not token or not seguridad.sesion_vigente(expira):
            self.cerrar_sesion()
            return None
        return json.loads(self._config_valor("sesion_usuario", "{}"))

    def cerrar_sesion(self) -> None:
        token = self._config_valor("sesion_token")
        if token:
            repo.cerrar_sesion(self.conn, token)
        for clave in ("sesion_token", "sesion_usuario", "sesion_expira_en"):
            self._config_guardar(clave, "")

    # --- Comunicación HTTP con el servidor ----------------------------------
    def _peticion(self, metodo: str, ruta: str, datos: dict | None = None,
                  params: dict | None = None, binario: bool = False):
        url = self.url_servidor() + ruta
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {
            "X-Dispositivo-Id": self._config_valor("dispositivo_id"),
            "X-Dispositivo-Token": self._config_valor("dispositivo_token"),
        }
        token = self._config_valor("sesion_token")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        cuerpo = None
        if datos is not None:
            cuerpo = json.dumps(datos, ensure_ascii=False, default=str).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=cuerpo, headers=headers, method=metodo)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                bruto = resp.read()
                return bruto if binario else json.loads(bruto.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            mensaje = exc.read().decode("utf-8", errors="replace")
            try:
                mensaje = json.loads(mensaje).get("error", mensaje)
            except json.JSONDecodeError:
                pass
            raise ConnectionError(f"Servidor respondió {exc.code}: {mensaje}") from exc
        except urllib.error.URLError as exc:
            raise ConnectionError(f"No se pudo contactar al servidor ({url}): {exc.reason}") from exc

    def sincronizar(self) -> dict:
        """Registra el dispositivo, envía pendientes y descarga cambios confirmados."""
        disp = self.dispositivo()
        usuario = self.usuario_actual()
        self._peticion("POST", "/api/dispositivos/registrar", {
            "nombre": disp["nombre"], "tipo": disp["tipo"],
            "dispositivo_id": disp["id"], "token": disp["token"],
            "usuario_id": usuario["id"] if usuario else None,
            "sesion_token": self._config_valor("sesion_token") or None,
            "sesion_expira_en": self._config_valor("sesion_expira_en") or None,
        })
        if usuario:
            self._peticion("POST", "/api/sesion/registrar", {
                "token": self._config_valor("sesion_token"),
                "usuario_id": usuario["id"],
                "expira_en": self._config_valor("sesion_expira_en"),
            })
        operaciones = sync.operaciones_pendientes(self.conn)
        confirmados: list[str] = []
        resultados: list[dict] = []
        for i in range(0, len(operaciones), 50):
            lote = operaciones[i:i + 50]
            respuesta = self._peticion("POST", "/api/sync/push", {"operaciones": lote})
            # Solo se marcan como sincronizadas las filas que el servidor confirmó.
            confirmados.extend(respuesta["confirmados"])
            resultados.extend(respuesta["resultados"])
        locales_actualizadas = sync.confirmar_operaciones_locales(self.conn, confirmados)

        desde = self._config_valor("ultima_sincronizacion", "1970-01-01T00:00:00")
        remoto = self._peticion("GET", "/api/sync/pull", params={"desde": desde})
        descargadas = sync.aplicar_cambios_descargados(
            self.conn, remoto["tablas"], usuario["rol"] if usuario else ""
        )
        self._config_guardar("ultima_sincronizacion", remoto["hasta"])
        return {
            "enviadas": len(operaciones),
            "confirmadas_servidor": len(confirmados),
            "filas_locales_actualizadas": locales_actualizadas,
            "filas_descargadas": descargadas,
            "resultados": resultados,
        }

    def estado_cola(self) -> dict:
        return sync.estado_cola(self.conn)

    # --- Atajos de negocio (usados por la CLI y la interfaz gráfica) --------
    def productos(self) -> list[dict]:
        return repo.listar_productos(self.conn)

    def ventas(self, **filtros) -> list[dict]:
        return repo.listar_ventas(self.conn, self._usuario_obligatorio(), **filtros)

    def registrar_venta(self, **kwargs) -> dict:
        kwargs.setdefault("dispositivo_id", self._config_valor("dispositivo_id"))
        return repo.registrar_venta(self.conn, self._usuario_obligatorio(), **kwargs)

    def _usuario_obligatorio(self) -> dict:
        u = self.usuario_actual()
        if u is None:
            raise PermissionError("La sesión venció o no hay sesión iniciada (RB-05).")
        return u


# ---------------------------------------------------------------------------
# Interfaz de consola (CLI) para probar y operar la beta
# ---------------------------------------------------------------------------

def _pedir(texto: str, defecto: str = "") -> str:
    return input(f"{texto}{' [' + defecto + ']' if defecto else ''}: ").strip() or defecto


def _monto(texto: str) -> float:
    while True:
        try:
            return float(input(texto).replace(",", "."))
        except ValueError:
            print("Ingrese un número válido.")


def menu() -> None:
    cliente = ClienteLocal()
    print("=" * 64)
    print("SISTEMA DE VENTAS - VERSION BETA (Python + SQLite offline-first)")
    print("=" * 64)
    print(f"Base local: {cliente.ruta_db}")
    print(f"Servidor  : {cliente.url_servidor()}")
    disp = cliente.dispositivo()
    print(f"Dispositivo: {disp['nombre']} ({disp['tipo']}) / {disp['id'][:8]}...")

    while True:
        usuario = cliente.usuario_actual()
        if usuario is None:
            print("\n--- INICIO DE SESIÓN ---")
            u = _pedir("Usuario (admin / vendedor1 / propietario1)")
            p = input("Contraseña: ").strip()
            try:
                ses = cliente.iniciar_sesion(u, p)
                print(f"Bienvenido, {ses['nombre']} ({ses['rol']}).")
            except ValueError as exc:
                print(f"Error: {exc}")
            continue

        rol = usuario["rol"]
        print(f"\n=== {usuario['nombre']} [{rol}] ===")
        opciones = ["1) Ver productos", "2) Registrar venta", "3) Consultar ventas",
                    "4) Agregar observación a venta", "5) Sincronizar con servidor",
                    "6) Estado de cola offline", "7) Configurar URL del servidor",
                    "8) Exportar informe (PDF/CSV)"]
        if rol == "admin_general":
            opciones += ["9) Administración (cuentas/productos/finanzas/informes)",
                         "10) Dispositivos y respaldo"]
        if rol == "subadministrador":
            opciones += ["11) Mi apartado personal (sin datos financieros)"]
        opciones += ["0) Cerrar sesión / salir"]
        for o in opciones:
            print("  " + o)
        op = _pedir("Opción")

        try:
            if op == "1":
                for p in cliente.productos():
                    print(f"  {p['id'][:8]} | {p['nombre']:<24} | ${p['precio']:,.0f} | "
                          f"prop: {p['propietario_nombre']}")

            elif op == "2":
                productos = cliente.productos()
                if not productos:
                    print("No hay productos. Sincronice o agregue productos primero.")
                    continue
                print("-- Productos --")
                for idx, p in enumerate(productos, 1):
                    print(f"  {idx}) {p['nombre']}  ${p['precio']:,.0f}  ({p['propietario_nombre']})")
                items = []
                while True:
                    sel = _pedir("Producto # (Enter para terminar)")
                    if not sel:
                        break
                    p = productos[int(sel) - 1]
                    cant = int(_pedir("Cantidad", "1"))
                    items.append({"producto_id": p["id"], "cantidad": cant})
                if not items:
                    continue
                tipo = _pedir("Tipo de venta (interna/externa)", "interna")
                print("-- Pagos (Enter para terminar) --")
                pagos = []
                while True:
                    metodo = _pedir("Método (efectivo/nequi/daviplata/bancolombia/nubank/otro)")
                    if not metodo:
                        break
                    monto = _monto("Monto: ")
                    nota = _pedir("Nota (opcional)")
                    recib = None
                    if metodo == "efectivo" and _pedir("¿Ingresó efectivo del cliente? (s/n)", "n") == "s":
                        recib = _monto("Recibido: ")
                    pagos.append({"metodo": metodo, "monto": monto,
                                  "recibido": recib, "nota": nota or None})
                if not pagos:
                    continue
                venta = cliente.registrar_venta(items=items, pagos=pagos, tipo_venta=tipo)
                print(f"Venta cerrada: {venta['id']} | Total ${venta['total']:,.0f} | "
                      f"Pagos ${venta['suma_pagos']:,.0f} | {venta['conciliacion']}")
                print("Guardada localmente. Use '5) Sincronizar' cuando haya conexión.")

            elif op == "3":
                ventas = cliente.ventas()
                if not ventas:
                    print("No hay ventas registradas.")
                for v in ventas[:25]:
                    print(f"  {v['id'][:8]} | {v['fecha']} | ${v['total']:,.0f} | "
                          f"{v['tipo']} | {v['conciliacion']} | {v['sync_state']}")

            elif op == "4":
                vid = _pedir("ID de la venta (o primer Fragmento)")
                fila = cliente.conn.execute(
                    "SELECT id FROM ventas WHERE id LIKE ? LIMIT 1", (f"%{vid}%",)
                ).fetchone()
                if not fila:
                    print("Venta no encontrada.")
                    continue
                nota = _pedir("Observación (no modifica la venta)")
                repo.agregar_observacion(cliente.conn, usuario, fila["id"], nota)
                print("Observación registrada.")

            elif op == "5":
                try:
                    res = cliente.sincronizar()
                    print("Sincronización completada:", json.dumps(
                        {k: v for k, v in res.items() if k != "resultados"}, ensure_ascii=False))
                except ConnectionError as exc:
                    print(f"Sin conexión: {exc}")
                    print("Los registros se conservan localmente y se reintentarán después.")

            elif op == "6":
                print(json.dumps(cliente.estado_cola(), ensure_ascii=False, indent=2))

            elif op == "7":
                cliente.establecer_url_servidor(_pedir("URL del servidor", cliente.url_servidor()))
                print("URL actualizada:", cliente.url_servidor())

            elif op == "8":
                informe = repo.informe_operativo(cliente.conn, usuario,
                                                 _pedir("Periodo (dia/semana/quincena/mes/ano)", "mes"))
                print(f"Ventas: {informe['cantidad_ventas']} | Total: {informe['total_vendido']}")
                ruta = Path("informe_beta." + _pedir("Formato (pdf/csv)", "pdf"))
                if ruta.suffix == ".csv":
                    exportar.a_csv([{"dia": k, "total": v}
                                    for k, v in informe["ventas_por_dia"].items()], ruta)
                else:
                    exportar.generar_pdf("Sistema de ventas - Informe",
                                         exportar.informe_a_lineas(informe), ruta)
                print("Archivo generado:", ruta.resolve())

            elif op == "9" and rol == "admin_general":
                _menu_administrador(cliente, usuario)

            elif op == "10" and rol == "admin_general":
                try:
                    print("Dispositivos:", cliente._peticion("GET", "/api/dispositivos"))
                    if _pedir("¿Descargar respaldo de la base del servidor? (s/n)", "n") == "s":
                        datos = cliente._peticion("GET", "/api/respaldo", binario=True)
                        ruta = Path("respaldo_sistema_ventas.db")
                        ruta.write_bytes(datos)
                        print("Respaldo guardado en:", ruta.resolve())
                except ConnectionError as exc:
                    print(f"Error: {exc}")

            elif op == "11" and rol == "subadministrador":
                print(json.dumps(repo.apartado_personal_subadministrador(cliente.conn, usuario),
                                 ensure_ascii=False, indent=2))

            elif op == "0":
                cliente.cerrar_sesion()
                print("Sesión cerrada.")
                break
            else:
                print("Opción no válida para este rol.")
        except (ValueError, PermissionError, sqlite3.Error, ConnectionError) as exc:
            print(f"Error: {exc}")


def _menu_administrador(cliente: ClienteLocal, usuario: dict) -> None:
    print("  a) Crear usuario   b) Crear propietario   c) Crear producto")
    print("  d) Crear categoría e) Movimiento financiero f) Entrega a propietario")
    print("  g) Cuentas por propietario   h) Cierre diario   i) Verificar pago")
    print("  j) Bebidas sin ventas   k) Historial de auditoría")
    op = _pedir("Subopción")
    try:
        if op == "a":
            print(repo.crear_usuario(
                cliente.conn, usuario, _pedir("Nombre"), _pedir("Usuario"),
                _pedir("Contraseña"), _pedir("Rol (trabajador/subadministrador/admin_general)"),
                _pedir("propietario_id (solo subadministrador)") or None))
        elif op == "b":
            print(repo.crear_propietario(cliente.conn, usuario, _pedir("Nombre del propietario")))
        elif op == "c":
            print(repo.crear_producto(
                cliente.conn, usuario, _pedir("Nombre"), _monto("Precio: "),
                _pedir("ID del propietario"), _pedir("ID categoría (opcional)") or None))
        elif op == "d":
            print(repo.crear_categoria(cliente.conn, usuario, _pedir("Nombre")))
        elif op == "e":
            print(repo.registrar_movimiento_financiero(
                cliente.conn, usuario, _pedir("Tipo (inversion/ingreso/gasto/egreso)"),
                _monto("Monto: "), _pedir("Categoría"), _pedir("Descripción")))
        elif op == "f":
            print(repo.registrar_entrega(cliente.conn, usuario,
                                         _pedir("ID propietario"), _monto("Monto: "),
                                         _pedir("Nota")))
        elif op == "g":
            for f in repo.cuentas_por_propietario(cliente.conn, usuario):
                print(f"  {f['propietario']}: vendido={f['total_vendido']} "
                      f"entregado={f['total_entregado']} pendiente={f['saldo_pendiente']}")
        elif op == "h":
            print(json.dumps(repo.cierre_diario(cliente.conn, usuario), ensure_ascii=False, indent=2))
        elif op == "i":
            pid = _pedir("ID del pago")
            estado = _pedir("Estado (pendiente/verificado/no_realizado)")
            print(repo.verificar_pago(cliente.conn, usuario, pid, estado))
        elif op == "j":
            print(repo.bebidas_sin_ventas(cliente.conn, usuario))
        elif op == "k":
            for a in repo.historial_auditoria(cliente.conn, usuario, 20):
                print(f"  {a['fecha']} | {a['accion']} | {a['entidad']} | {a['detalle']}")
    except (ValueError, PermissionError, sqlite3.Error) as exc:
        print(f"Error: {exc}")


if __name__ == "__main__":
    menu()
