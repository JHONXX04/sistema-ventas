# MVP (Primera versión funcional) — Sistema de ventas

**Estado:** borrador/propuesta original (histórico). La **versión beta implementada**
avanzó más allá de este MVP e incluye pagos combinados, subadministradores,
finanzas, informes PDF/CSV y sincronización entre dispositivos. Ver `README.md` y
`03_diseno_datos_y_reglas_negocio/reglas_negocio/reglas_negocio_implementadas.md`
para el alcance real de la beta.

**Objetivo del MVP:** tener el flujo mínimo de ventas funcionando de punta a punta, antes de agregar módulos administrativos/financieros avanzados.

> Regla del plan: “Construir primero una versión mínima funcional del flujo de ventas y después ampliar el sistema con los módulos administrativos y financieros”.

## 1) Alcance propuesto del MVP (CONFIRMAR)

| # | Función | Propuesta MVP | Notas |
|---|---|---:|---|
| 1 | Inicio de sesión (administrador general y trabajador) | Sí | Credenciales individuales. |
| 2 | Roles y permisos básicos (bloquear acceso no autorizado) | Sí | Mínimo: admin y trabajador. |
| 3 | Catálogo básico de productos (nombre, precio, propietario) | Sí | Datos mínimos; imagen/categorías avanzadas después. |
| 4 | Registrar venta (varios productos/cantidades, total) | Sí | Flujo rápido, pocas pantallas. |
| 5 | Cerrar venta (no editable) + observación posterior | Sí | Regla RB-09. Venta cerrada no se modifica. |
| 6 | Pago básico (efectivo o una transferencia) con monto | Sí | Validar total vs pagos. Pago combinado completo se puede ampliar después. |
| 7 | Comprobante fotográfico (hasta 3 fotos) | No (fase 2) | Requiere cámara/galería; dejar listo el campo pero implementar después. |
| 8 | Guardado local (funciona sin internet) | Sí | Prioridad offline-first. |
| 9 | Lista/consulta de ventas registradas (básica) | Sí | Para verificar registros. |
| 10 | Sesión de trabajador con vigencia de 7 días | Sí | Regla RB-05. |
| 11 | Subadministrador (apartado limitado) | No | Fase posterior (requiere decisión N-01). |
| 12 | Finanzas (ingresos/egresos/gastos/ganancias/entregas) | No | Fase posterior. |
| 13 | Informes/gráficas/exportación PDF-Excel | No | Fase posterior. |
| 14 | Sincronización por internet entre dispositivos | No | Después de validar local. |
| 15 | Copias de seguridad / compresión de fotos | No | Fase posterior (probar antes). |

## 2) Flujo mínimo del MVP (paso a paso)
1. **Inicio de sesión**: el usuario entra con su cuenta (admin o trabajador).
2. **Inicio**: ve opciones según su rol (Trabajador: "Nueva venta" / "Mis ventas"; Admin: además "Productos" / "Ventas").
3. **Nueva venta**: selecciona productos y cantidades.
4. **Resumen**: revisa subtotal/total.
5. **Pago**: registra método e importe (valida que cuadre con el total).
6. **Cerrar venta**: se guarda localmente con fecha/hora y usuario. Ya no se edita.
7. **Observación (opcional, posterior)**: se agrega nota sin cambiar el registro original.
8. **Consulta**: el usuario autorizado ve la lista y el detalle de ventas.

## 3) Resultado esperado del MVP
- Un trabajador puede iniciar sesión y registrar una venta real.
- La venta queda guardada localmente con fecha/hora, usuario, productos y pago.
- Una venta cerrada no se edita; solo admite observación posterior.
- El administrador puede ver las ventas registradas y el catálogo.

## 4) Fuera del MVP (para después)
- Fotos/comprobantes, pagos combinados avanzados.
- Apartado limitado de subadministradores.
- Módulo financiero completo y cierre diario.
- Informes avanzados y exportaciones.
- Sincronización multi-dispositivo por internet.
- Política de compresión de fotos y respaldos automáticos.

## 5) Criterios para dar el MVP por aprobado
- [ ] Se probó el flujo completo: login → crear venta → cerrar → consultar.
- [ ] No se pierde la venta al cerrar la app / sin internet (guardado local).
- [ ] Los permisos básicos impiden accesos no autorizados.
- [ ] Se validó con datos de ejemplo reales del negocio.
- [ ] Se documentaron los ajustes necesarios antes de la siguiente fase.
