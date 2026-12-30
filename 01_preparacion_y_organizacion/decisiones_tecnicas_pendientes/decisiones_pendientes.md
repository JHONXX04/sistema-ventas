# Decisiones pendientes — Sistema de ventas

Documento de trabajo para cerrar decisiones antes de programar.  
**Estado:** pendiente de revisión. (Rellena la columna "Respuesta" y cambia el estado a "Confirmado" cuando lo decidas.)

## A. Decisiones de negocio (responde el dueño del negocio)

| # | Decisión | Opciones / contexto | Respuesta | Estado |
|---|---|---|---|---|
| N-01 | ¿Qué información **no financiera** podrá ver el subadministrador en su apartado limitado? | Ej.: sus productos, cantidades vendidas, ventas donde aparece (sin montos globales/ganancias). Debe NO exponer ingresos, egresos, saldos, ganancias ni cuentas financieras. |  | Pendiente |
| N-02 | ¿Cómo se ajustan las **cantidades diarias** (pedidos extra) sin modificar ventas cerradas? | Diferenciar “venta individual cerrada” vs “resumen diario de cantidades”. La venta cerrada no se edita. |  | Pendiente |
| N-03 | ¿Qué datos exactos del recibo se mostrarán en pantalla? | Logo/nombre negocio, fecha, productos, total, método de pago, etc. Impresión opcional. |  | Pendiente |
| N-04 | ¿Qué categorías de gastos/inversiones/egresos se usarán al inicio? | Ej.: insumos, servicios, transporte, mantenimiento, otros. |  | Pendiente |
| N-05 | Confirmar medios de transferencia activos | Nequi, Daviplata, Bancolombia, NuBank (y si se agrega otro). |  | Pendiente |
| N-06 | Política ante errores en venta cerrada | Confirmado: no editar; solo observación posterior. ¿Quién puede crear la observación (trabajador/admin/ambos)? |  | Pendiente |
| N-07 | ¿Qué datos mínimos tendrá un producto en el MVP? | Propuesta: nombre, precio, propietario, activo/inactivo. (Categoría/imagen después.) |  | Pendiente |
| N-08 | ¿Se necesita venta “interna/externa” desde el MVP o se deja para después? | El plan lo contempla (Fase 8). Para el MVP se puede simplificar. |  | Pendiente |

## B. Decisiones técnicas (definir en diseño / Fase 2-3)

| # | Decisión | Notas | Respuesta | Estado |
|---|---|---|---|---|
| T-01 | Arquitectura para Windows + Android y base de datos local | Debe soportar offline-first. |  | Pendiente |
| T-02 | Mecanismo de sincronización por internet (auth, cifrado, reintentos, conflictos) | PC Windows como servidor principal cuando esté encendido. |  | Pendiente |
| T-03 | Ubicación del servidor principal / acceso remoto seguro / nube (si aplica) | No seleccionado. |  | Pendiente |
| T-04 | Estrategia de copias de seguridad, periodicidad, retención y restauración | Definir costos/alternativas. |  | Pendiente |
| T-05 | Compresión de fotos: conservar originales 30 días y luego comprimir (probar calidad/tamaño) | No borrar ventas/notas. |  | Pendiente |
| T-06 | Formatos de informes (PDF y/o Excel) y plantillas | Previsualización requerida. |  | Pendiente |
| T-07 | Modelo exacto de gastos, inversiones, cierres y categorías contables | Acorde al módulo financiero. |  | Pendiente |
| T-08 | Modelo de datos y atribución producto/propietario/línea de venta/pago | Evitar confundir vendedor con propietario. |  | Pendiente |

## C. Criterios para iniciar la programación (checklist)
- [ ] Requisitos funcionales y reglas de permisos aprobados.
- [ ] Definido qué información no financiera verá el subadministrador.
- [ ] Definido cómo se ajustan cantidades diarias sin modificar ventas cerradas.
- [ ] Modelo de datos diseñado (incluye atribución por propietario).
- [ ] Opciones técnicas evaluadas (Windows, Android, almacenamiento local, sincronización).
- [ ] Entorno de desarrollo y estrategia de pruebas definidos.

## D. Registro de acuerdos
| Fecha | Decisión | Responsable | Observación |
|---|---|---|---|
| 2026-12-30 | Documentos base de requisitos y plan v1.0 creados | Equipo | PDFs guardados en `01_preparacion_y_organizacion/documentacion_requisitos/` |
