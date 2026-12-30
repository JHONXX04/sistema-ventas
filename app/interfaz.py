"""Interfaz gráfica de escritorio (Tkinter, incluida con Python en Windows).

Versión beta: permite iniciar sesión, registrar ventas sin internet, consultar
catálogo y ventas, sincronizar y verificar el estado de la cola offline.

Ejecutar:
    python -m app.interfaz
"""

from __future__ import annotations

import json
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from . import exportar, repositorio as repo
from .cliente import ClienteLocal


class Aplicacion(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Sistema de ventas — Beta (Python + SQLite)")
        self.geometry("980x640")
        self.minsize(860, 560)
        self.cliente = ClienteLocal()
        self.usuario = None
        self._construir_login()

    # --- Pantalla de inicio de sesión ---------------------------------------
    def _limpiar(self):
        for hijo in self.winfo_children():
            hijo.destroy()

    def _construir_login(self):
        self._limpiar()
        marco = ttk.Frame(self, padding=40)
        marco.pack(expand=True)
        ttk.Label(marco, text="SISTEMA DE VENTAS", font=("Segoe UI", 22, "bold")).pack(pady=(0, 4))
        ttk.Label(marco, text="Versión beta · Funciona sin internet",
                  font=("Segoe UI", 11)).pack(pady=(0, 24))
        ttk.Label(marco, text="Usuario").pack(anchor="w")
        self.ent_usuario = ttk.Entry(marco, width=32)
        self.ent_usuario.pack(pady=(2, 12))
        self.ent_usuario.focus()
        ttk.Label(marco, text="Contraseña").pack(anchor="w")
        self.ent_clave = ttk.Entry(marco, width=32, show="*")
        self.ent_clave.pack(pady=(2, 16))
        self.ent_clave.bind("<Return>", lambda _: self._ingresar())
        ttk.Button(marco, text="Ingresar", command=self._ingresar).pack(pady=6)
        ttk.Label(marco, text="Prueba: admin / Admin1234! · vendedor1 / Vendedor1234!",
                  foreground="gray").pack(pady=(24, 0))
        ttk.Label(marco, text=f"Servidor: {self.cliente.url_servidor()} · "
                              f"Base local: {self.cliente.ruta_db.name}",
                  foreground="gray").pack()

    def _ingresar(self):
        try:
            self.usuario = self.cliente.iniciar_sesion(
                self.ent_usuario.get().strip(), self.ent_clave.get()
            )
            self._construir_principal()
        except ValueError as exc:
            messagebox.showerror("Acceso denegado", str(exc))

    # --- Ventana principal --------------------------------------------------
    def _construir_principal(self):
        self._limpiar()
        self.title(f"Sistema de ventas — Beta · {self.usuario['nombre']} ({self.usuario['rol']})")
        barra = ttk.Frame(self, padding=(10, 6))
        barra.pack(fill="x")
        ttk.Label(barra, text=f"Sesión vigente 7 días · Rol: {self.usuario['rol']}").pack(side="left")
        ttk.Button(barra, text="Cerrar sesión", command=self._construir_login).pack(side="right")

        self.estado = tk.StringVar(value="Listo · Los registros se guardan primero en este dispositivo.")
        ttk.Label(self, textvariable=self.estado, relief="sunken", anchor="w",
                  padding=(8, 4)).pack(fill="x", side="bottom")

        self.tabs = ttk.Notebook(self)
        self.tabs.pack(expand=True, fill="both", padx=10, pady=6)
        self._tab_venta()
        self._tab_productos()
        self._tab_ventas()
        self._tab_sincronizacion()
        if self.usuario["rol"] == "admin_general":
            self._tab_administracion()
        elif self.usuario["rol"] == "subadministrador":
            self._tab_apartado_personal()

    def _mensaje(self, texto: str):
        self.estado.set(texto)

    def _tab_venta(self):
        tab = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(tab, text="Nueva venta")
        ttk.Label(tab, text="Seleccione productos y cantidades", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        marco = ttk.Frame(tab)
        marco.pack(fill="both", expand=True, pady=8)
        columnas = ("id", "nombre", "precio", "propietario", "cantidad")
        self.tree_carrito = ttk.Treeview(marco, columns=columnas, show="headings", height=10)
        for c, ancho in zip(columnas, (60, 240, 100, 180, 90)):
            self.tree_carrito.heading(c, text=c.capitalize())
            self.tree_carrito.column(c, width=ancho)
        self.tree_carrito.pack(side="left", fill="both", expand=True)
        ttk.Scrollbar(marco, orient="vertical",
                      command=self.tree_carrito.yview).pack(side="right", fill="y")
        self.tree_carrito.configure(yscrollcommand=lambda *a: None)

        fila = ttk.Frame(tab)
        fila.pack(fill="x", pady=6)
        ttk.Label(fila, text="Cantidad:").pack(side="left")
        self.spin_cant = ttk.Spinbox(fila, from_=1, to=999, width=6)
        self.spin_cant.set("1")
        self.spin_cant.pack(side="left", padx=6)
        ttk.Button(fila, text="Agregar seleccionado",
                   command=self._agregar_al_carrito).pack(side="left", padx=6)
        ttk.Button(fila, text="Quitar seleccionado",
                   command=self._quitar_del_carrito).pack(side="left")

        self.var_total = tk.StringVar(value="Total: $0")
        ttk.Label(tab, textvariable=self.var_total, font=("Segoe UI", 14, "bold")).pack(anchor="w")

        pagos = ttk.LabelFrame(tab, text="Pago", padding=10)
        pagos.pack(fill="x", pady=6)
        ttk.Label(pagos, text="Método:").pack(side="left")
        self.cbo_metodo = ttk.Combobox(pagos, values=("efectivo", "nequi", "daviplata",
                                                     "bancolombia", "nubank", "otro"),
                                       state="readonly", width=16)
        self.cbo_metodo.current(0)
        self.cbo_metodo.pack(side="left", padx=6)
        ttk.Label(pagos, text="Monto:").pack(side="left")
        self.ent_monto = ttk.Entry(pagos, width=12)
        self.ent_monto.pack(side="left", padx=6)
        ttk.Label(pagos, text="Recibido (efectivo, opcional):").pack(side="left", padx=(12, 4))
        self.ent_recibido = ttk.Entry(pagos, width=12)
        self.ent_recibido.pack(side="left")
        ttk.Button(tab, text="Guardar y cerrar venta",
                   command=self._guardar_venta).pack(pady=8)

        self._cargar_carrito()

    def _cargar_carrito(self):
        for fila in self.tree_carrito.get_children():
            self.tree_carrito.delete(fila)
        for p in self.cliente.productos():
            self.tree_carrito.insert("", "end", iid=p["id"],
                                     values=(p["id"][:8], p["nombre"],
                                             f"${p['precio']:,.0f}",
                                             p["propietario_nombre"], 0))
        self._actualizar_total()

    def _actualizar_total(self):
        total = 0.0
        for iid in self.tree_carrito.get_children():
            v = self.tree_carrito.item(iid, "values")
            prod = next((p for p in self.cliente.productos() if p["id"].startswith(v[0])), None)
            if prod:
                total += float(prod["precio"]) * int(v[4])
        self.var_total.set(f"Total: ${total:,.0f}")
        self.ent_monto.delete(0, "end")
        self.ent_monto.insert(0, f"{total:.0f}")

    def _agregar_al_carrito(self):
        sel = self.tree_carrito.selection()
        if not sel:
            return
        try:
            cant = max(1, int(self.spin_cant.get()))
        except ValueError:
            return
        v = list(self.tree_carrito.item(sel[0], "values"))
        v[4] = str(int(v[4]) + cant)
        self.tree_carrito.item(sel[0], values=v)
        self._actualizar_total()

    def _quitar_del_carrito(self):
        sel = self.tree_carrito.selection()
        if not sel:
            return
        v = list(self.tree_carrito.item(sel[0], "values"))
        v[4] = "0"
        self.tree_carrito.item(sel[0], values=v)
        self._actualizar_total()

    def _guardar_venta(self):
        items = []
        for iid in self.tree_carrito.get_children():
            v = self.tree_carrito.item(iid, "values")
            if int(v[4]) > 0:
                items.append({"producto_id": iid, "cantidad": int(v[4])})
        if not items:
            messagebox.showwarning("Venta vacía", "Agregue al menos un producto.")
            return
        try:
            pago = {"metodo": self.cbo_metodo.get(),
                    "monto": float(self.ent_monto.get().replace(",", "."))}
            recibido = self.ent_recibido.get().strip()
            if recibido:
                pago["recibido"] = float(recibido.replace(",", "."))
            venta = self.cliente.registrar_venta(items=items, pagos=[pago], tipo_venta="interna")
            messagebox.showinfo("Venta guardada",
                                f"ID: {venta['id']}\nTotal: ${venta['total']:,.0f}\n"
                                f"Guardada localmente (pendiente de sincronizar).")
            self._mensaje(f"Venta {venta['id'][:8]} cerrada localmente.")
            self._cargar_carrito()
            self.ent_recibido.delete(0, "end")
        except (ValueError, PermissionError) as exc:
            messagebox.showerror("No se pudo guardar", str(exc))

    def _tab_productos(self):
        tab = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(tab, text="Productos")
        cols = ("id", "nombre", "precio", "categoria", "propietario", "sync")
        tree = ttk.Treeview(tab, columns=cols, show="headings", height=16)
        for c, ancho in zip(cols, (60, 220, 100, 120, 180, 120)):
            tree.heading(c, text=c.capitalize())
            tree.column(c, width=ancho)
        tree.pack(fill="both", expand=True)
        for p in self.cliente.productos():
            tree.insert("", "end", values=(p["id"][:8], p["nombre"],
                                           f"${p['precio']:,.0f}",
                                           p["categoria_nombre"] or "",
                                           p["propietario_nombre"], p["sync_state"]))

    def _tab_ventas(self):
        tab = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(tab, text="Ventas")
        cols = ("id", "fecha", "total", "tipo", "conciliacion", "sync")
        tree = ttk.Treeview(tab, columns=cols, show="headings", height=16)
        for c, ancho in zip(cols, (90, 190, 110, 90, 120, 120)):
            tree.heading(c, text=c.capitalize())
            tree.column(c, width=ancho)
        tree.pack(fill="both", expand=True)
        for v in self.cliente.ventas()[:100]:
            tree.insert("", "end", values=(v["id"][:8], v["fecha"][:19],
                                           f"${v['total']:,.0f}", v["tipo"],
                                           v["conciliacion"], v["sync_state"]))

    def _tab_sincronizacion(self):
        tab = ttk.Frame(self.tabs, padding=16)
        self.tabs.add(tab, text="Sincronización")
        ttk.Label(tab, text="Registros pendientes en este dispositivo",
                  font=("Segoe UI", 12, "bold")).pack(anchor="w")
        self.lbl_cola = ttk.Label(tab, text="")
        self.lbl_cola.pack(anchor="w", pady=8)
        ttk.Button(tab, text="Sincronizar ahora",
                   command=self._sincronizar).pack(pady=6)
        ttk.Label(tab, text="Primero se guarda en el dispositivo; al sincronizar, "
                           "el servidor confirma cada registro antes de marcarlo como enviado.",
                  wraplength=700, foreground="gray").pack(pady=12)
        self._actualizar_cola()

    def _actualizar_cola(self):
        estado = self.cliente.estado_cola()
        self.lbl_cola.config(text=json.dumps(estado, ensure_ascii=False, indent=2))

    def _sincronizar(self):
        try:
            res = self.cliente.sincronizar()
            self._mensaje(f"Sincronización OK · enviadas={res['enviadas']} · "
                          f"confirmadas={res['confirmadas_servidor']} · "
                          f"descargadas={res['filas_descargadas']}")
            self._actualizar_cola()
            messagebox.showinfo("Sincronización", self.estado.get())
        except ConnectionError as exc:
            self._mensaje(f"Sin conexión: {exc}")
            messagebox.showwarning("Sin conexión",
                                   "Los datos siguen guardados localmente y se reintentarán.")

    def _tab_administracion(self):
        tab = ttk.Frame(self.tabs, padding=16)
        self.tabs.add(tab, text="Administración")
        ttk.Label(tab, text="Herramientas del administrador general",
                  font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(0, 12))
        ttk.Button(tab, text="Exportar informe PDF", command=self._exportar_pdf).pack(pady=4, fill="x")
        ttk.Button(tab, text="Exportar informe CSV (Excel)",
                   command=self._exportar_csv).pack(pady=4, fill="x")
        ttk.Button(tab, text="Ver cuentas por propietario",
                   command=self._mostrar_cuentas).pack(pady=4, fill="x")
        ttk.Button(tab, text="Ver cierre diario",
                   command=self._mostrar_cierre).pack(pady=4, fill="x")

    def _exportar_pdf(self):
        try:
            informe = self.cliente._peticion("GET", "/api/informes", params={"periodo": "mes"})
            ruta = Path("informe_mensual.pdf")
            exportar.generar_pdf("Sistema de ventas - Informe mensual",
                                 exportar.informe_a_lineas(informe), ruta)
            messagebox.showinfo("Informe", f"PDF generado: {ruta.resolve()}")
        except (ConnectionError, ValueError) as exc:
            # Si no hay servidor, se usa la base local del administrador.
            informe = repo.informe_operativo(self.cliente.conn, self.usuario, "mes")
            ruta = Path("informe_mensual_local.pdf")
            exportar.generar_pdf("Sistema de ventas - Informe mensual (local)",
                                 exportar.informe_a_lineas(informe), ruta)
            messagebox.showinfo("Informe local", f"PDF generado: {ruta.resolve()} ({exc})")

    def _exportar_csv(self):
        informe = repo.informe_operativo(self.cliente.conn, self.usuario, "mes")
        ruta = Path("informe_mensual.csv")
        filas = [{"dia": k, "total": v} for k, v in informe["ventas_por_dia"].items()]
        exportar.a_csv(filas, ruta)
        messagebox.showinfo("Informe", f"CSV generado: {ruta.resolve()}")

    def _mostrar_cuentas(self):
        try:
            cuentas = self.cliente._peticion("GET", "/api/finanzas/cuentas")
            texto = "\n".join(
                f"{c['propietario']}: vendido ${c['total_vendido']:,.0f} | "
                f"entregado ${c['total_entregado']:,.0f} | "
                f"pendiente ${c['saldo_pendiente']:,.0f}" for c in cuentas
            )
            messagebox.showinfo("Cuentas por propietario", texto or "Sin datos")
        except ConnectionError as exc:
            messagebox.showwarning("Servidor no disponible", str(exc))

    def _mostrar_cierre(self):
        try:
            cierre = self.cliente._peticion("GET", "/api/finanzas/cierre")
            messagebox.showinfo("Cierre diario", json.dumps(cierre, ensure_ascii=False, indent=2))
        except ConnectionError as exc:
            messagebox.showwarning("Servidor no disponible", str(exc))

    def _tab_apartado_personal(self):
        tab = ttk.Frame(self.tabs, padding=16)
        self.tabs.add(tab, text="Mi apartado")
        ttk.Label(tab, text="Información no financiera (sin montos ni saldos)",
                  font=("Segoe UI", 12, "bold")).pack(anchor="w")
        datos = repo.apartado_personal_subadministrador(self.cliente.conn, self.usuario)
        texto = "\n".join(f"  {c['producto']}: {c['cantidad_vendida']} unidades"
                          for c in datos["cantidades_vendidas"]) or "  Sin ventas registradas"
        ttk.Label(tab, text=f"Propietario: {datos['propietario']}\n\n{texto}",
                  justify="left").pack(anchor="w", pady=12)


def main():
    Aplicacion().mainloop()


if __name__ == "__main__":
    main()
