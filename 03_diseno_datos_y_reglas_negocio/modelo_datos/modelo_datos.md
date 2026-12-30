# Modelo de datos — Versión beta (SQLite)

El sistema usa **una base SQLite por dispositivo** (`data/local/cliente.db`) y
**una base SQLite central** en el computador Windows (`data/servidor/sistema_ventas.db`).
Ambas comparten exactamente el mismo esquema definido en `app/db.py` (`ESQUEMA_SQL`),
por lo que el mismo código (`app/repositorio.py`) funciona en todas partes.

## Principios

1. **UUID como clave primaria** (`TEXT PRIMARY KEY`, generado con `uuid.uuid4()`).
   Permite que un dispositivo cree registros sin internet y que el servidor los
   reciba sin colisiones ni necesidad de consecutivos compartidos.
2. **Columna `sync_state`** en toda tabla sincronizable:
   `pendiente` → `sincronizada`. Solo se pasa a `sincronizada` cuando el servidor
   confirma la operación.
3. **Integridad en la base de datos**: claves foráneas (`PRAGMA foreign_keys = ON`),
   `CHECK`, `UNIQUE` y **triggers** que impiden violar reglas de negocio incluso
   si alguien escribe SQL directamente.
4. **Trazabilidad**: `creado_en` / `actualizado_en` en UTC ISO-8601 y tabla
   `auditoria` para acciones relevantes (requisito 13.3).

## Tablas

| Tabla | Función | Relaciones clave |
|-------|---------|------------------|
| `config` | Ajustes locales (URL del servidor, identidad del dispositivo, última sincronización, versión del esquema) | — |
| `usuarios` | Cuentas individuales, hash de contraseña, rol, `propietario_id` opcional | `propietario_id → propietarios.id`; índice único garantiza **un solo admin activo** (RB-01) |
| `tokens` | Sesiones con `token_hash` (SHA-256 del token), vencimiento en 7 días y revocación | `usuario_id → usuarios.id`, `dispositivo_id → dispositivos.id` |
| `dispositivos` | Relación de dispositivos Windows/Android registrados, credencial propia y última sincronización | `token_hash` verificado en cada petición de sync |
| `propietarios` | Dueños de productos; opcionalmente vinculados a un `usuario_id` (subadministrador) | `usuario_id → usuarios.id` |
| `categorias` | Categorías de productos (Fritos, Arepas, Bebidas, etc.) | — |
| `productos` | Catálogo con `precio`, `categoria_id` y **propietario obligatorio** (RB-06) | `propietario_id → propietarios.id`, `categoria_id → categorias.id` |
| `ventas` | Venta **cerrada** con `tipo` (interna/externa), `total`, `conciliacion` (cuadrada/faltante/excedente) | `usuario_id → usuarios.id` |
| `venta_detalles` | Líneas de producto de cada venta; guarda `propietario_id` y `precio_unitario` **congelados al momento de la venta** | `venta_id → ventas.id`, `producto_id → productos.id`, `propietario_id → propietarios.id` |
| `pagos` | Pagos (puede haber varios por venta), método, monto, `recibido`/`cambio`, `estado_verificacion` | `venta_id → ventas.id`, `verificado_por → usuarios.id` |
| `fotografias` | Hasta 3 fotos por venta, con nota opcional y `pago_id` opcional | `venta_id → ventas.id`, `pago_id → pagos.id`, `usuario_id → usuarios.id` |
| `observaciones` | Notas sobre una venta cerrada sin modificarla (RB-09) | `venta_id → ventas.id`, `usuario_id → usuarios.id` |
| `movimientos_financieros` | Inversiones, ingresos, gastos y egresos (solo admin) | `usuario_id → usuarios.id` |
| `entregas_propietario` | Entregas totales o parciales a propietarios (RB-15) | `propietario_id → propietarios.id`, `usuario_id → usuarios.id` |
| `ajustes_diarios` | Resumen diario por producto (`UNIQUE(fecha, producto_id)`), bloqueado al día siguiente (8.5) | `producto_id → productos.id` |
| `devoluciones` | Devoluciones con nota obligatoria | `venta_id → ventas.id` (opcional), `producto_id → productos.id` |
| `cola_sincronizacion` | Estructura preparada para registro explícito de reintentos por operación | — |
| `sincronizaciones_recibidas` | Registro de `operacion_id` recibidos por el servidor (idempotencia) | — |
| `auditoria` | Rastro de acciones con fecha, usuario y detalle | — |

## Triggers de protección

- `trg_venta_no_editar`: impide modificar cualquier campo de negocio de una
  venta cerrada (RB-09). **Permite únicamente** actualizar `sync_state` tras la
  confirmación del servidor.
- `trg_venta_no_borrar`: las ventas nunca se eliminan.
- `trg_pago_no_borrar` y `trg_detalle_no_borrar`: pagos y detalles son inmutables.
- `trg_max_tres_fotos`: aborta un cuarto insert en `fotografias` para la misma venta (RB-10).
- `trg_ajuste_dia_bloqueado`: impide editar un `ajuste_diarios` de fecha anterior (8.5).

## Decisiones asumidas en la beta

- Los montos se guardan en `REAL` (pesos colombianos, sin centavos en la interfaz).
  Para producción se recomienda migrar a enteros en centavos para evitar errores
  de coma flotante (decisión técnica T-04).
- `venta_detalles` guarda el `propietario_id` y el `precio_unitario` vigentes al
  cerrar la venta: si después cambia el precio del catálogo, las ventas antiguas
  no se alteran.
- Los horarios se guardan en UTC; los informes agrupan por la fecha ISO del campo
  `fecha` (decisión N-04 sobre zona horaria pendiente de confirmar).
