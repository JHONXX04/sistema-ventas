"""Servidor principal (computador con Windows) — API HTTP del Sistema de ventas.

Usa solo la biblioteca estándar de Python. El servidor mantiene la base de datos
central (SQLite) y atiende a los dispositivos Android/Windows por red.

Ejecutar:
    python -m app.servidor

Variables de entorno opcionales:
    SISTEMA_VENTAS_HOST (por defecto 0.0.0.0)
    SISTEMA_VENTAS_PUERTO (por defecto 8765)
    SISTEMA_VENTAS_DATA (carpeta donde se guardan bases de datos y fotos)
"""

from __future__ import annotations

import json
import os
import socket
import sqlite3
import tempfile
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import config, db, exportar, repositorio as repo, respaldos, seguridad, sincronizacion as sync
from .seguridad import PermisoDenegado


class APIError(Exception):
    def __init__(self, codigo: int, mensaje: str):
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje


class Manejador(BaseHTTPRequestHandler):
    """Enrutador HTTP/JSON. Cada método delega en app/repositorio.py."""

    servidor_db: Path = config.DB_SERVIDOR

    # --- Utilidades de respuesta -------------------------------------------
    def _enviar(self, codigo: int, datos=None, tipo: str = "application/json; charset=utf-8"):
        if datos is None:
            cuerpo = b""
        elif isinstance(datos, (bytes, bytearray)):
            cuerpo = bytes(datos)
        else:
            cuerpo = json.dumps(datos, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers",
                         "Authorization, Content-Type, X-Dispositivo-Id, X-Dispositivo-Token")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
        self.end_headers()
        if cuerpo:
            self.wfile.write(cuerpo)

    def _cuerpo(self) -> dict:
        largo = int(self.headers.get("Content-Length", "0"))
        if largo == 0:
            return {}
        try:
            return json.loads(self.rfile.read(largo).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise APIError(400, f"JSON inválido: {exc}") from exc

    def _usuario_autenticado(self, conn: sqlite3.Connection) -> dict:
        auth = self.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            raise APIError(401, "Se requiere un token de sesión (Bearer).")
        usuario = repo.usuario_por_token(conn, auth[7:].strip())
        if usuario is None:
            raise APIError(401, "Sesión inexistente o vencida (vuelva a iniciar sesión).")
        return usuario

    def _dispositivo_autenticado(self, conn: sqlite3.Connection) -> str | None:
        did = self.headers.get("X-Dispositivo-Id")
        dtok = self.headers.get("X-Dispositivo-Token")
        if not sync.dispositivo_valido(conn, did, dtok):
            raise APIError(401, "Dispositivo no registrado o credencial inválida.")
        return did

    def _ejecutar(self, metodo: str):
        url = urlparse(self.path)
        ruta = url.path.rstrip("/") or "/"
        params = {k: v[0] for k, v in parse_qs(url.query).items()}
        cuerpo = self._cuerpo() if metodo in ("POST", "PUT") else {}
        conn = db.conectar(self.servidor_db)
        try:
            if metodo == "OPTIONS":
                return self._enviar(204)
            resultado = self._despachar(metodo, ruta, params, cuerpo, conn)
            if isinstance(resultado, tuple):
                return self._enviar(200, resultado[0], resultado[1])
            return self._enviar(200, resultado)
        except APIError as exc:
            return self._enviar(exc.codigo, {"error": exc.mensaje})
        except (PermisoDenegado, PermissionError) as exc:
            return self._enviar(403, {"error": str(exc)})
        except ValueError as exc:
            return self._enviar(400, {"error": str(exc)})
        except sqlite3.IntegrityError as exc:
            return self._enviar(409, {"error": f"Conflicto de integridad: {exc}"})
        except KeyError as exc:
            return self._enviar(400, {"error": f"Falta el campo {exc}"})
        finally:
            conn.close()

    def do_GET(self):
        self._ejecutar("GET")

    def do_POST(self):
        self._ejecutar("POST")

    def do_PUT(self):
        self._ejecutar("PUT")

    def do_OPTIONS(self):
        self._ejecutar("OPTIONS")

    def log_message(self, formato: str, *args):
        print(f"[API] {self.address_string()} {formato % args}")

    # --- Enrutamiento ------------------------------------------------------
    def _despachar(self, metodo: str, ruta: str, params: dict,
                   cuerpo: dict, conn: sqlite3.Connection):
        partes = [p for p in ruta.split("/") if p]

        # Salud y autenticación
        if metodo == "GET" and ruta == "/api/salud":
            return {"estado": "ok", "servicio": "Sistema de ventas beta",
                    "fecha": seguridad.ahora_iso()}
        if metodo == "POST" and ruta == "/api/login":
            return repo.autenticar(conn, cuerpo["usuario"], cuerpo["contrasena"],
                                   cuerpo.get("dispositivo_id"))
        if metodo == "POST" and ruta == "/api/logout":
            auth = self.headers.get("Authorization", "")
            if auth.startswith("Bearer "):
                repo.cerrar_sesion(conn, auth[7:].strip())
            return {"ok": True}
        if metodo == "GET" and ruta == "/api/yo":
            return self._usuario_autenticado(conn)
        if metodo == "POST" and ruta == "/api/cambiar-clave":
            u = self._usuario_autenticado(conn)
            repo.cambiar_clave(conn, u["id"], cuerpo["nueva_contrasena"])
            return {"ok": True}
        if metodo == "POST" and ruta == "/api/dispositivos/registrar":
            # Un dispositivo nuevo se da a conocer junto con la sesión abierta
            # offline en él (arranque de confianza en la beta; ver documentación).
            # Un dispositivo ya registrado solo puede refrescar sus datos con su token.
            did = cuerpo.get("dispositivo_id")
            dtok = cuerpo.get("token")
            existe = sync.dispositivo_valido(conn, did, dtok)
            if not existe:
                if did and conn.execute(
                    "SELECT 1 FROM dispositivos WHERE id = ?", (did,)
                ).fetchone():
                    raise APIError(401, "El dispositivo existe con otra credencial.")
                uid = cuerpo.get("usuario_id")
                stok = cuerpo.get("sesion_token")
                expira = cuerpo.get("sesion_expira_en", "")
                fila = conn.execute(
                    "SELECT 1 FROM usuarios WHERE id = ? AND activo = 1", (uid,)
                ).fetchone()
                if fila is None or not stok or not seguridad.sesion_vigente(expira):
                    raise APIError(401, "Se requiere un dispositivo registrado o una sesión vigente.")
                expira = min(expira, seguridad.expira_en_iso())
                conn.execute(
                    """INSERT OR IGNORE INTO tokens
                       (token_hash, usuario_id, dispositivo_id, creado_en, expira_en)
                       VALUES (?,?,?,?,?)""",
                    (seguridad.sha256_hex(stok), uid, did, seguridad.ahora_iso(), expira),
                )
            sync.registrar_dispositivo(
                conn, cuerpo["nombre"], cuerpo.get("tipo", "android"), did, dtok
            )
            return {"id": did, "nombre": cuerpo["nombre"], "tipo": cuerpo.get("tipo", "android")}
        if metodo == "POST" and ruta == "/api/sesion/registrar":
            # El dispositivo abre sesión offline y la registra aquí al conectarse,
            # para poder usar el resto de la API con el mismo token (RB-05: máx. 7 días).
            did = self._dispositivo_autenticado(conn)
            token = cuerpo["token"]
            uid = cuerpo["usuario_id"]
            fila = conn.execute(
                "SELECT 1 FROM usuarios WHERE id = ? AND activo = 1", (uid,)
            ).fetchone()
            if fila is None:
                raise APIError(404, "Usuario no encontrado o inactivo.")
            expira = min(cuerpo.get("expira_en") or "", seguridad.expira_en_iso())
            if not seguridad.sesion_vigente(expira):
                raise APIError(400, "La sesión enviada ya venció; inicie sesión de nuevo.")
            conn.execute(
                """INSERT OR IGNORE INTO tokens
                   (token_hash, usuario_id, dispositivo_id, creado_en, expira_en)
                   VALUES (?,?,?,?,?)""",
                (seguridad.sha256_hex(token), uid, did, seguridad.ahora_iso(), expira),
            )
            conn.commit()
            return {"ok": True, "expira_en": expira}

        # A partir de aquí se exige sesión vigente
        usuario = self._usuario_autenticado(conn)

        # Dispositivos y sincronización (11.2-11.4)
        if metodo == "GET" and ruta == "/api/dispositivos":
            return sync.listar_dispositivos(conn)
        if metodo == "POST" and ruta == "/api/sync/push":
            did = self._dispositivo_autenticado(conn)
            confirmados, resultados = [], []
            for op in cuerpo.get("operaciones", []):
                estado = sync.aplicar_operacion(
                    conn, usuario, op["entidad"], op["datos"], did
                )
                confirmados.append(op["operacion_id"])
                resultados.append({"operacion_id": op["operacion_id"], "estado": estado})
            sync.marcar_sincronizacion(conn, did)
            return {"confirmados": confirmados, "resultados": resultados,
                    "fecha": seguridad.ahora_iso()}
        if metodo == "GET" and ruta == "/api/sync/pull":
            self._dispositivo_autenticado(conn)
            return sync.cambios_para_descargar(conn, usuario,
                                               params.get("desde", "1970-01-01T00:00:00"))

        # Catálogo y cuentas
        if metodo == "GET" and ruta == "/api/catalogo":
            return {"productos": repo.listar_productos(conn),
                    "categorias": repo.listar_categorias(conn),
                    "propietarios": repo.listar_propietarios(conn)}
        if metodo == "POST" and ruta == "/api/productos":
            return repo.crear_producto(conn, usuario, **cuerpo)
        if metodo.startswith("PUT") and partes[:2] == ["api", "productos"] and len(partes) == 3:
            return repo.actualizar_producto(conn, usuario, partes[2], **cuerpo)
        if metodo == "POST" and ruta == "/api/categorias":
            return repo.crear_categoria(conn, usuario, cuerpo["nombre"])
        if metodo == "POST" and ruta == "/api/propietarios":
            return repo.crear_propietario(conn, usuario, cuerpo["nombre"],
                                          cuerpo.get("usuario_id"))
        if metodo == "GET" and ruta == "/api/usuarios":
            return repo.listar_usuarios(conn, usuario)
        if metodo == "POST" and ruta == "/api/usuarios":
            return repo.crear_usuario(conn, usuario, **cuerpo)
        if metodo == "POST" and len(partes) == 4 and partes[:2] == ["api", "usuarios"] \
                and partes[3] == "activo":
            repo.activar_usuario(conn, usuario, partes[2], bool(cuerpo.get("activo", True)))
            return {"ok": True}

        # Ventas, pagos y fotos
        if metodo == "POST" and ruta == "/api/ventas":
            return repo.registrar_venta(conn, usuario, **cuerpo)
        if metodo == "GET" and ruta == "/api/ventas":
            return repo.listar_ventas(
                conn, usuario, desde=params.get("desde"), hasta=params.get("hasta"),
                trabajador_id=params.get("trabajador_id"),
                propietario_id=params.get("propietario_id"),
                tipo_venta=params.get("tipo_venta"),
            )
        if metodo == "GET" and len(partes) == 3 and partes[:2] == ["api", "ventas"]:
            venta = repo.obtener_venta(conn, partes[2])
            if venta is None:
                raise APIError(404, "Venta no encontrada.")
            return venta
        if metodo == "POST" and len(partes) == 4 and partes[:2] == ["api", "ventas"] \
                and partes[3] == "observaciones":
            return repo.agregar_observacion(conn, usuario, partes[2], cuerpo["nota"])
        if metodo == "POST" and len(partes) == 4 and partes[:2] == ["api", "pagos"] \
                and partes[3] == "verificar":
            return repo.verificar_pago(conn, usuario, partes[2], cuerpo["estado"])

        # Apartado limitado del subadministrador (sin información financiera)
        if metodo == "GET" and ruta == "/api/apartado-personal":
            return repo.apartado_personal_subadministrador(conn, usuario)

        # Finanzas
        if metodo == "POST" and ruta == "/api/finanzas/movimientos":
            return repo.registrar_movimiento_financiero(conn, usuario, **cuerpo)
        if metodo == "POST" and ruta == "/api/finanzas/entregas":
            return repo.registrar_entrega(conn, usuario, **cuerpo)
        if metodo == "GET" and ruta == "/api/finanzas/cuentas":
            return repo.cuentas_por_propietario(conn, usuario,
                                                params.get("desde"), params.get("hasta"))
        if metodo == "GET" and ruta == "/api/finanzas/cierre":
            return repo.cierre_diario(conn, usuario, params.get("fecha"))

        # Inventario y devoluciones
        if metodo == "POST" and ruta == "/api/inventario/ajustes":
            return repo.ajustar_cantidad_diaria(conn, usuario, **cuerpo)
        if metodo == "POST" and ruta == "/api/inventario/devoluciones":
            return repo.registrar_devolucion(conn, usuario, **cuerpo)

        # Informes y exportación
        if metodo == "GET" and ruta == "/api/informes":
            return repo.informe_operativo(conn, usuario, params.get("periodo", "mes"),
                                          params.get("desde"), params.get("hasta"))
        if metodo == "GET" and ruta == "/api/informes/bebidas-sin-ventas":
            return repo.bebidas_sin_ventas(conn, usuario)
        if metodo == "GET" and ruta == "/api/informes/descargar":
            informe = repo.informe_operativo(conn, usuario, params.get("periodo", "mes"),
                                             params.get("desde"), params.get("hasta"))
            formato = params.get("formato", "pdf")
            if formato == "csv":
                return exportar.a_csv(filas_csv(informe)).encode("utf-8-sig"), "text/csv; charset=utf-8"
            pdf = exportar.generar_pdf(
                "Sistema de ventas - Informe operativo",
                exportar.informe_a_lineas(informe),
            )
            return pdf, "application/pdf"
        if metodo == "GET" and ruta == "/api/auditoria":
            return repo.historial_auditoria(conn, usuario)

        # Respaldo de la base de datos (copia consistente con sqlite3.backup)
        if metodo == "GET" and ruta == "/api/respaldo":
            return self._respaldo(conn, usuario)

        raise APIError(404, f"Ruta no encontrada: {metodo} {ruta}")

    def _respaldo(self, conn: sqlite3.Connection, usuario: dict):
        if usuario["rol"] != "admin_general":
            raise PermisoDenegado("Solo el administrador general puede descargar respaldos.")
        with tempfile.TemporaryDirectory() as tmp:
            copia = Path(tmp) / "respaldo.db"
            destino = db.conectar(copia)
            try:
                conn.backup(destino)
            finally:
                destino.close()
            return copia.read_bytes(), "application/octet-stream"


def filas_csv(informe: dict) -> list[dict]:
    filas = []
    for dia, total in informe["ventas_por_dia"].items():
        filas.append({"seccion": "ventas_por_dia", "nombre": dia, "cantidad": "", "total": total})
    for p in informe["productos_mas_vendidos"]:
        filas.append({"seccion": "producto", "nombre": p["producto"],
                      "cantidad": p["cantidad"], "total": p["total"]})
    for p in informe["por_propietario"]:
        filas.append({"seccion": "propietario", "nombre": p["propietario"],
                      "cantidad": p["unidades"], "total": p["total"]})
    return filas


def ips_locales() -> list[str]:
    """Direcciones IPv4 del equipo para conectarse desde el celular por Wi-Fi."""
    found = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith(("127.", "169.254.")):
                found.add(ip)
    except OSError:
        pass
    return sorted(found)


def archivo_pid() -> Path:
    return Path(os.environ.get("SISTEMA_VENTAS_PID", str(config.DATA_DIR / "servidor" / "servidor.pid")))


def iniciar(archivo_db: Path | str | None = None, puerto: int | None = None) -> None:
    """Prepara tablas, hace respaldo diario y deja el servidor escuchando.

    Es seguro ejecutarlo muchas veces: nunca borra ni duplica los datos existentes.
    """
    ruta = Path(archivo_db or config.DB_SERVIDOR)
    db.inicializar(ruta, sembrar_datos=True)
    config.FOTOS_SERVIDOR.mkdir(parents=True, exist_ok=True)
    respaldo = respaldos.respaldo_diario(ruta)
    Manejador.servidor_db = ruta
    puerto = puerto or config.PUERTO
    servidor = ThreadingHTTPServer((config.HOST, puerto), Manejador)
    pid_file = archivo_pid()
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    pid_file.write_text(str(os.getpid()), encoding="utf-8")
    print(f"Servidor del Sistema de ventas en http://{config.HOST}:{puerto}")
    for ip in ips_locales():
        print(f"  Desde el celular (mismo Wi-Fi): http://{ip}:{puerto}")
    print(f"Base de datos: {ruta}")
    if respaldo:
        print(f"Respaldo automático del día: {respaldo}")
    print("Cuentas de prueba: admin / Admin1234!  |  vendedor1 / Vendedor1234!  |  "
          "propietario1 / Propietario1234!")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor detenido.")
    finally:
        servidor.server_close()
        try:
            pid_file.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    iniciar()
