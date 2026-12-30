"""Pruebas automáticas de la versión beta (stdlib unittest).

Ejecutar desde la raíz del proyecto:
    python -m unittest discover -s app/tests -v
"""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import db, exportar, repositorio as repo, seguridad, sincronizacion as sync


class BasePrueba(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ruta_servidor = Path(self.tmp.name) / "servidor.db"
        self.ruta_cliente = Path(self.tmp.name) / "cliente.db"
        db.inicializar(self.ruta_servidor, sembrar_datos=True)
        db.inicializar(self.ruta_cliente, sembrar_datos=True)
        self.servidor = db.conectar(self.ruta_servidor)
        self.cliente = db.conectar(self.ruta_cliente)
        self.admin = repo.autenticar(self.servidor, "admin", "Admin1234!")["usuario"]
        self.vendedor = repo.autenticar(self.servidor, "vendedor1", "Vendedor1234!")["usuario"]
        self.sub = repo.autenticar(self.servidor, "propietario1", "Propietario1234!")["usuario"]
        self.productos = {p["nombre"]: p for p in repo.listar_productos(self.servidor)}

    def tearDown(self):
        self.servidor.close()
        self.cliente.close()
        self.tmp.cleanup()

    def _insertar_venta(self, conn, usuario, items=None, pagos=None):
        items = items or [{"producto_id": self.productos["Empanada"]["id"], "cantidad": 2}]
        total = 2 * 7000.0 if items[0]["cantidad"] == 2 else 7000.0
        pagos = pagos or [{"metodo": "efectivo", "monto": total, "recibido": total + 3000}]
        return repo.registrar_venta(conn, usuario, items, pagos)


class PruebasSeguridad(BasePrueba):
    def test_hash_y_verificacion(self):
        h = seguridad.hash_contrasena("ClaveSegura123!")
        self.assertTrue(seguridad.verificar_contrasena("ClaveSegura123!", h))
        self.assertFalse(seguridad.verificar_contrasena("otra", h))

    def test_sesion_vence_a_los_siete_dias(self):
        sesion = repo.autenticar(self.servidor, "vendedor1", "Vendedor1234!")
        self.assertIsNotNone(repo.usuario_por_token(self.servidor, sesion["token"]))
        vencida = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")
        self.servidor.execute("UPDATE tokens SET expira_en = ?", (vencida,))
        self.servidor.commit()
        self.assertIsNone(repo.usuario_por_token(self.servidor, sesion["token"]))

    def test_rol_y_permisos(self):
        self.assertTrue(seguridad.tiene_permiso("admin_general", "informacion_financiera"))
        self.assertFalse(seguridad.tiene_permiso("subadministrador", "informacion_financiera"))
        self.assertFalse(seguridad.tiene_permiso("trabajador", "gestionar_cuentas"))
        with self.assertRaises(seguridad.PermisoDenegado):
            repo.crear_usuario(self.servidor, self.vendedor, "Otro", "otro", "Clave1234!", "trabajador")
        with self.assertRaises(seguridad.PermisoDenegado):
            repo.cuentas_por_propietario(self.servidor, self.sub)

    def test_unico_administrador_general(self):
        with self.assertRaises(ValueError):
            repo.crear_usuario(self.servidor, self.admin, "Otro admin", "admin2",
                               "Clave1234!", "admin_general")


class PruebasVentasYReglas(BasePrueba):
    def test_venta_con_varios_propietarios_y_pago_basico(self):
        items = [
            {"producto_id": self.productos["Empanada"]["id"], "cantidad": 2},
            {"producto_id": self.productos["Producto de tercero"]["id"], "cantidad": 1},
        ]
        pagos = [{"metodo": "nequi", "monto": 19000.0}]
        venta = repo.registrar_venta(self.servidor, self.vendedor, items, pagos)
        self.assertEqual(venta["total"], 19000.0)
        self.assertEqual(venta["conciliacion"], "cuadrada")
        self.assertEqual(venta["estado"], "cerrada")
        completa = repo.obtener_venta(self.servidor, venta["id"])
        propietarios = {d["propietario_nombre"] for d in completa["detalles"]}
        self.assertEqual(propietarios, {"Negocio principal", "Propietario externo"})

    def test_venta_no_se_edita_ni_se_elimina(self):
        venta = self._insertar_venta(self.servidor, self.vendedor)
        with self.assertRaises(sqlite3.IntegrityError):
            self.servidor.execute("UPDATE ventas SET total = 1 WHERE id = ?", (venta["id"],))
        with self.assertRaises(sqlite3.IntegrityError):
            self.servidor.execute("DELETE FROM ventas WHERE id = ?", (venta["id"],))
        repo.agregar_observacion(self.servidor, self.vendedor, venta["id"], "Error de digitación")
        completa = repo.obtener_venta(self.servidor, venta["id"])
        self.assertEqual(completa["total"], 14000.0)
        self.assertEqual(len(completa["observaciones"]), 1)

    def test_validacion_de_pagos_faltantes(self):
        items = [{"producto_id": self.productos["Empanada"]["id"], "cantidad": 2}]
        with self.assertRaises(ValueError):
            repo.registrar_venta(self.servidor, self.vendedor, items,
                                 [{"metodo": "efectivo", "monto": 5000.0}])
        venta = repo.registrar_venta(self.servidor, self.vendedor, items,
                                     [{"metodo": "efectivo", "monto": 5000.0}],
                                     permitir_diferencia=True)
        self.assertEqual(venta["conciliacion"], "faltante")

    def test_maximo_tres_fotografias(self):
        venta = self._insertar_venta(self.servidor, self.vendedor)
        for i in range(3):
            self.servidor.execute(
                """INSERT INTO fotografias (id, venta_id, archivo, usuario_id, creado_en)
                   VALUES (?,?,?,?,?)""",
                (str(uuid.uuid4()), venta["id"], f"foto{i}.jpg",
                 self.vendedor["id"], seguridad.ahora_iso()),
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.servidor.execute(
                """INSERT INTO fotografias (id, venta_id, archivo, usuario_id, creado_en)
                   VALUES (?,?,?,?,?)""",
                (str(uuid.uuid4()), venta["id"], "foto4.jpg",
                 self.vendedor["id"], seguridad.ahora_iso()),
            )

    def test_verificacion_solo_administrador(self):
        venta = self._insertar_venta(self.servidor, self.vendedor)
        pago_id = venta["pagos"][0]["id"]
        with self.assertRaises(seguridad.PermisoDenegado):
            repo.verificar_pago(self.servidor, self.vendedor, pago_id, "verificado")
        res = repo.verificar_pago(self.servidor, self.admin, pago_id, "verificado")
        self.assertEqual(res["estado_verificacion"], "verificado")

    def test_ajuste_diario_bloqueado_para_dias_anteriores(self):
        p = self.productos["Empanada"]
        with self.assertRaises(ValueError):
            repo.ajustar_cantidad_diaria(self.servidor, self.admin, "2020-01-01", p["id"], 10)
        # Verificación a nivel de base de datos (trigger) si se intenta editar un día cerrado.
        aid = str(uuid.uuid4())
        self.servidor.execute(
            """INSERT INTO ajustes_diarios
               (id, fecha, producto_id, cantidad_ajustada, usuario_id, creado_en)
               VALUES (?,?,?,?,?,?)""",
            (aid, "2020-01-01", p["id"], 10, self.admin["id"], seguridad.ahora_iso()),
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.servidor.execute(
                "UPDATE ajustes_diarios SET cantidad_ajustada = 20 WHERE id = ?", (aid,)
            )


class PruebasFinanzasEInformes(BasePrueba):
    def test_cuentas_y_entregas_parciales(self):
        self._insertar_venta(self.servidor, self.vendedor)  # 2 empanadas = $14.000
        repo.registrar_entrega(self.servidor, self.admin,
                               self.productos["Empanada"]["propietario_id"], 5000.0)
        cuentas = repo.cuentas_por_propietario(self.servidor, self.admin)
        casa = next(c for c in cuentas if c["propietario"] == "Negocio principal")
        self.assertEqual(casa["total_vendido"], 14000.0)
        self.assertEqual(casa["total_entregado"], 5000.0)
        self.assertEqual(casa["saldo_pendiente"], 9000.0)

    def test_apartado_subadministrador_sin_datos_financieros(self):
        apartado = repo.apartado_personal_subadministrador(self.servidor, self.sub)
        self.assertEqual(apartado["productos"][0]["nombre"], "Producto de tercero")
        texto = str(apartado)
        self.assertNotIn("precio", texto)
        self.assertNotIn("total", texto.lower())

    def test_informes_y_exportacion(self):
        self._insertar_venta(self.servidor, self.vendedor)
        informe = repo.informe_operativo(self.servidor, self.admin, "mes")
        self.assertEqual(informe["total_vendido"], 14000.0)
        pdf = exportar.generar_pdf("Prueba", exportar.informe_a_lineas(informe))
        self.assertTrue(pdf.startswith(b"%PDF-1.4"))
        self.assertIn(b"%%EOF", pdf)
        self.assertIn("Empanada", exportar.a_csv(informe["productos_mas_vendidos"]))


class PruebasSincronizacion(BasePrueba):
    def test_dispositivo_y_sincronizacion_idempotente(self):
        disp = sync.registrar_dispositivo(self.cliente, "Celular prueba", "android")
        sync.registrar_dispositivo(self.servidor, disp["nombre"], disp["tipo"],
                                   disp["id"], disp["token"])
        self.assertTrue(sync.dispositivo_valido(self.servidor, disp["id"], disp["token"]))

        # Venta registrada sin internet en el cliente y en sesión local válida.
        sesion_local = repo.autenticar(self.cliente, "vendedor1", "Vendedor1234!")
        self.assertEqual(sesion_local["usuario"]["id"], self.vendedor["id"])
        venta = self._insertar_venta(self.cliente, sesion_local["usuario"])
        self.assertEqual(venta["sync_state"], "pendiente")
        ops = sync.operaciones_pendientes(self.cliente)
        self.assertGreaterEqual(len(ops), 3)  # venta + detalle + pago

        # Primer envío: se aplican en el servidor.
        confirmados = []
        for op in ops:
            estado = sync.aplicar_operacion(self.servidor, self.vendedor,
                                            op["entidad"], op["datos"], disp["id"])
            self.assertEqual(estado, "insertada")
            confirmados.append(op["operacion_id"])
        actualizadas = sync.confirmar_operaciones_locales(self.cliente, confirmados)
        self.assertEqual(actualizadas, len(ops))
        self.assertEqual(sync.estado_cola(self.cliente)["pendientes"], 0)

        # Reintento del mismo lote: no crea duplicados.
        for op in ops:
            estado = sync.aplicar_operacion(self.servidor, self.vendedor,
                                            op["entidad"], op["datos"], disp["id"])
            self.assertEqual(estado, "duplicada")
        self.assertEqual(self.servidor.execute("SELECT COUNT(*) FROM ventas").fetchone()[0], 1)

    def test_trabajador_no_puede_sincronizar_cambios_financieros(self):
        with self.assertRaises(PermissionError):
            sync.aplicar_operacion(
                self.servidor, self.vendedor, "movimientos_financieros",
                {"id": str(uuid.uuid4()), "tipo": "ingreso", "monto": 100,
                 "fecha": "2026-12-30", "usuario_id": self.admin["id"],
                 "creado_en": seguridad.ahora_iso()},
            )


class PruebasAPIHTTP(unittest.TestCase):
    """Prueba de extremo a extremo: cliente offline -> HTTP -> servidor."""

    @classmethod
    def setUpClass(cls):
        import threading
        from http.server import ThreadingHTTPServer
        from app import cliente, servidor

        cls.tmp = tempfile.TemporaryDirectory()
        cls.ruta_serv = Path(cls.tmp.name) / "servidor_http.db"
        cls.ruta_cli = Path(cls.tmp.name) / "cliente_http.db"
        db.inicializar(cls.ruta_serv, sembrar_datos=True)
        db.inicializar(cls.ruta_cli, sembrar_datos=True)

        class ManejadorPrueba(servidor.Manejador):
            servidor_db = cls.ruta_serv

        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), ManejadorPrueba)
        cls.url = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls.hilo = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.hilo.start()
        cls.cliente = cliente.ClienteLocal(cls.ruta_cli, cls.url)

    @classmethod
    def tearDownClass(cls):
        cls.cliente.conn.close()
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.hilo.join(timeout=5)
        cls.tmp.cleanup()

    def test_01_venta_offline_se_sincroniza_por_http_sin_duplicados(self):
        self.cliente.iniciar_sesion("vendedor1", "Vendedor1234!")
        productos = self.cliente.productos()
        empanada = next(p for p in productos if p["nombre"] == "Empanada")
        venta = self.cliente.registrar_venta(
            items=[{"producto_id": empanada["id"], "cantidad": 2}],
            pagos=[{"metodo": "efectivo", "monto": 14000.0}],
        )
        self.assertEqual(self.cliente.sincronizar()["enviadas"], 3)
        self.assertEqual(self.cliente.estado_cola()["pendientes"], 0)

        conn_serv = db.conectar(self.ruta_serv)
        try:
            self.assertEqual(conn_serv.execute("SELECT COUNT(*) FROM ventas").fetchone()[0], 1)
            self.assertEqual(conn_serv.execute("SELECT COUNT(*) FROM pagos").fetchone()[0], 1)
        finally:
            conn_serv.close()

        # Un segundo intento (reintento por corte de red) no duplica nada.
        rep = self.cliente.sincronizar()
        self.assertEqual(rep["filas_descargadas"], 0)
        conn_serv = db.conectar(self.ruta_serv)
        try:
            self.assertEqual(conn_serv.execute("SELECT COUNT(*) FROM ventas").fetchone()[0], 1)
        finally:
            conn_serv.close()
        self.assertEqual(venta["total"], 14000.0)

    def test_02_admin_usa_api_con_token_registrado_y_descarga_reportes(self):
        self.cliente.cerrar_sesion()
        self.cliente.iniciar_sesion("admin", "Admin1234!")
        self.cliente.sincronizar()  # registra la sesión del administrador en el servidor

        self.assertEqual(self.cliente._peticion("GET", "/api/salud")["estado"], "ok")
        informe = self.cliente._peticion("GET", "/api/informes", params={"periodo": "mes"})
        self.assertEqual(informe["cantidad_ventas"], 1)
        pdf = self.cliente._peticion("GET", "/api/informes/descargar",
                                     params={"formato": "pdf"}, binario=True)
        self.assertTrue(pdf.startswith(b"%PDF-1.4"))
        csv_bytes = self.cliente._peticion("GET", "/api/informes/descargar",
                                           params={"formato": "csv"}, binario=True)
        self.assertIn(b"Empanada", csv_bytes)
        respaldo = self.cliente._peticion("GET", "/api/respaldo", binario=True)
        self.assertIn(b"SQLite format 3", respaldo[:16])
        dispositivos = self.cliente._peticion("GET", "/api/dispositivos")
        self.assertGreaterEqual(len(dispositivos), 1)


if __name__ == "__main__":
    unittest.main()
