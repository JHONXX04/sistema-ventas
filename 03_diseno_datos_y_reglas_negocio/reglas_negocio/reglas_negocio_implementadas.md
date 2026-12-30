# Reglas de negocio implementadas en la beta

Referencia: `Requisitos del sistema.pdf` (v1.0) y `app/seguridad.py`,
`app/repositorio.py`, `app/db.py`, `app/sincronizacion.py`.

| Código | Regla | Implementación | Prueba |
|--------|-------|----------------|--------|
| RB-01 | **Un único administrador general**, no desactivable | `idx_unico_admin_general` en `usuarios`; validación en `crear_usuario` y `activar_usuario` | `test_unico_administrador_general` |
| RB-02 | Solo el administrador crea/gestiona cuentas | `requiere_permiso(rol, "gestionar_cuentas")` | `test_rol_y_permisos` |
| RB-03 | Subadministrador **sin datos financieros**, sin administrar ni vender | Matriz `PERMISOS` + `apartado_personal_subadministrador` solo devuelve nombres y cantidades | `test_apartado_subadministrador_sin_datos_financieros` |
| RB-04 | Cada persona tiene su propia cuenta y contraseña | Tabla `usuarios`, `pbkdf2_sha256` con sal por usuario | `test_hash_y_verificacion` |
| RB-05 | Sesión del trabajador vigente **7 días** | `DIAS_VIGENCIA_SESION = 7`, `expira_en_iso`, `sesion_vigente`, `tokens.revocado` | `test_sesion_vence_a_los_siete_dias` |
| RB-06 | Todo producto tiene un **propietario** | `productos.propietario_id NOT NULL REFERENCES propietarios(id)` | Esquema + `crear_producto` |
| RB-07 | **Sin comisión**: al propietario corresponde el valor completo de sus productos | `cuentas_por_propietario` suma `venta_detalles.subtotal` sin descuentos | `test_cuentas_y_entregas_parciales` |
| RB-08 | Una venta puede incluir productos de **varios propietarios** | Cada detalle guarda su propio `propietario_id`; `cuentas_por_propietario` agrupa por dueño | `test_venta_con_varios_propietarios_y_pago_basico` |
| RB-09 | Venta cerrada **no se edita ni se elimina**; errores se documentan con observación | Triggers `trg_venta_no_editar` / `trg_venta_no_borrar` + `agregar_observacion` | `test_venta_no_se_edita_ni_se_elimina` |
| RB-10 | Máximo **3 fotografías** por venta, nota opcional | `MAX_FOTOS_POR_VENTA = 3` + trigger `trg_max_tres_fotos` | `test_maximo_tres_fotografias` |
| RB-11 | Efectivo y transferencias (Nequi, Daviplata, Bancolombia, NuBank) y **pagos combinados** | `METODOS_PAGO`, `registrar_venta` acepta lista `pagos`, calcula `recibido`/`cambio` | `test_venta_con_varios_propietarios_y_pago_basico` |
| RB-12 | Validación total vs. pagos; verificación **solo del administrador** (verificado / pendiente / transferencia no realizada) | `conciliacion` (`cuadrada`/`faltante`/`excedente`) y `verificar_pago` con permiso `verificar_pagos` | `test_validacion_de_pagos_faltantes`, `test_verificacion_solo_administrador` |
| RB-13 | Ventas **internas y externas** | `ventas.tipo CHECK ('interna','externa')`, filtro en `listar_ventas` | `registrar_venta` + `listar_ventas` |
| RB-14 | Finanzas, inversiones, gastos, cierre diario: **exclusivo del administrador** | `informacion_financiera` en `PERMISOS`; `cierre_diario`, `registrar_movimiento_financiero` | `test_rol_y_permisos`, `test_informes_y_exportacion` |
| RB-15 | **Entregas parciales** y saldos pendientes por propietario | `entregas_propietario` + `cuentas_por_propietario` | `test_cuentas_y_entregas_parciales` |
| RB-16 | Informes por **semana, quincena y mes** (también día/año) | `inicio_de_periodo` + `informe_operativo` + `exportar` PDF/CSV | `test_informes_y_exportacion`, `test_02_admin_...` |
| RB-17 | Registro diario de alimentos por **cantidades**; bebidas con **días sin ventas** | `ajustes_diarios` + `bebidas_sin_ventas` | `test_ajuste_diario_bloqueado_para_dias_anteriores` |
| RB-18 | Devoluciones, ajuste diario **bloqueado al día siguiente**, auditoría | `devoluciones`, `trg_ajuste_dia_bloqueado`, `registro_auditoria`, `historial_auditoria` | `test_ajuste_diario_bloqueado_para_dias_anteriores` |

## Requisitos complementarios de la especificación

- **8.1-8.5**: el ajuste diario es un resumen por producto y fecha; **nunca** cambia
  el `subtotal` ni el `total` de una venta individual cerrada.
- **9.5**: el cierre diario calcula total de ventas, gastos/egresos, ingresos extra,
  inversión y ganancia neta estimada. No incluye conteo de efectivo físico en caja
  (no especificado en los requisitos v1.0).
- **10.1**: consulta de ventas por trabajador, propietario, tipo y rango de fechas.
- **11.1-11.4**: operación sin internet y sincronización con confirmación, reintentos
  y sin duplicados (ver `13_operacion_local_y_sincronizacion/.../sincronizacion_tecnica.md`).
- **13.3**: tabla `auditoria` registra inicio de sesión, creación/cambio de cuentas,
  productos, ventas, pagos, entregas y movimientos financieros.

## Supuestos documentados (decisiones pendientes)

Los temas marcados como pendientes en
`01_preparacion_y_organizacion/decisiones_tecnicas_pendientes/decisiones_pendientes.md`
se resolvieron así **solo para la beta**, y el usuario podrá ajustarlos:

- **N-01 / N-02**: se adopta Windows + Android con Python y SQLite local; el servidor
  escucha en `0.0.0.0:8765` dentro de la red local/Internet según se configure.
- **N-06**: la validación de pagos se deja en `pendiente` hasta que el administrador
  ejecute `verificar_pago`; no se bloquea el cierre de la venta por transferencia
  pendiente, pero queda marcada para revisión.
- **T-06**: exportación en **PDF y CSV** (CSV abre directamente en Excel).
- **T-08**: en la beta un dispositivo nuevo se registra junto con una sesión vigente
  (arranque de confianza). Para producción se recomienda aprobación explícita del
  administrador y HTTPS/TLS.
