# Referencia de la API HTTP (beta)

Base: `http://<IP-del-servidor>:8765` (configurable con `SISTEMA_VENTAS_PUERTO`).
Respuestas en JSON salvo los endpoints de exportación/respaldo.

## Autenticación y cabeceras

- `Authorization: Bearer <token>` — token de sesión de 7 días (devuelto por `/api/login`
  o registrado desde el dispositivo al sincronizar).
- `X-Dispositivo-Id` y `X-Dispositivo-Token` — credencial del dispositivo,
  exigida en `/api/sync/*` y `/api/sesion/registrar`.

## Endpoints

| Método | Ruta | Permiso | Descripción |
|--------|------|---------|-------------|
| GET | `/api/salud` | público | Comprobación de estado del servidor |
| POST | `/api/login` | público | `{"usuario","contrasena","dispositivo_id"?}` → token + datos de usuario |
| POST | `/api/logout` | sesión | Revoca el token actual |
| GET | `/api/yo` | sesión | Datos del usuario autenticado |
| POST | `/api/cambiar-clave` | sesión | `{"nueva_contrasena"}` |
| POST | `/api/dispositivos/registrar` | dispositivo o sesión vigente | Registra/actualiza un dispositivo (y su sesión si es nuevo) |
| POST | `/api/sesion/registrar` | dispositivo | Da de alta una sesión abierta offline |
| GET | `/api/dispositivos` | sesión | Lista dispositivos registrados |
| POST | `/api/sync/push` | dispositivo + sesión | `{"operaciones":[{operacion_id,entidad,datos}]}` → confirmados |
| GET | `/api/sync/pull?desde=ISO` | dispositivo + sesión | Cambios confirmados filtrados por rol |
| GET | `/api/catalogo` | sesión | Productos, categorías y propietarios |
| POST | `/api/productos`, `/api/categorias`, `/api/propietarios` | `administrar_productos` | Crear elementos del catálogo |
| PUT | `/api/productos/<id>` | `administrar_productos` | Actualizar producto |
| GET/POST | `/api/usuarios` | `gestionar_cuentas` | Listar / crear cuentas |
| POST | `/api/usuarios/<id>/activo` | `gestionar_cuentas` | Activar/desactivar cuenta |
| GET/POST | `/api/ventas` | `registrar_ventas` / consulta según rol | Listar (filtros `desde`, `hasta`, `trabajador_id`, `propietario_id`, `tipo_venta`) / registrar y cerrar |
| GET | `/api/ventas/<id>` | sesión | Detalle completo de una venta |
| POST | `/api/ventas/<id>/observaciones` | `observar_ventas` | Agregar nota sin editar la venta |
| POST | `/api/pagos/<id>/verificar` | `verificar_pagos` | `{"estado":"pendiente|verificado|no_realizado"}` |
| GET | `/api/apartado-personal` | `apartado_personal` | Solo datos no financieros del subadministrador |
| POST | `/api/finanzas/movimientos` | `informacion_financiera` | Registrar inversión/ingreso/gasto/egreso |
| POST | `/api/finanzas/entregas` | `informacion_financiera` | Entrega completa o parcial a propietario |
| GET | `/api/finanzas/cuentas` | `informacion_financiera` | Ventas, entregas y saldo pendiente por propietario |
| GET | `/api/finanzas/cierre?fecha=YYYY-MM-DD` | `informacion_financiera` | Cierre diario |
| POST | `/api/inventario/ajustes` | `ajustes_diarios` | Ajuste del resumen diario |
| POST | `/api/inventario/devoluciones` | `devoluciones` | Registrar devolución |
| GET | `/api/informes?periodo=dia|semana|quincena|mes|ano` | `informes` | Datos de informe operativo |
| GET | `/api/informes/bebidas-sin-ventas` | `informes` | Días sin ventas por bebida |
| GET | `/api/informes/descargar?formato=pdf|csv` | `informes` | Descarga PDF o CSV (Excel) |
| GET | `/api/auditoria` | `auditoria` | Últimos 100 registros de auditoría |
| GET | `/api/respaldo` | `admin_general` | Descarga SQLite consistente de la base central |

Códigos de error: `400` validación/JSON, `401` sesión o dispositivo inválido,
`403` permiso denegado, `404` ruta/recurso inexistente, `409` conflicto de integridad.
