# Sincronización offline-first y relación de dispositivos (beta)

Código: `app/sincronizacion.py`, `app/cliente.py` (`ClienteLocal.sincronizar`),
`app/servidor.py` (rutas `/api/dispositivos/*`, `/api/sesion/registrar`, `/api/sync/*`).

## Modelo de relación

El computador principal con Windows ejecuta `python -m app.servidor` y mantiene
la base central (`data/servidor/sistema_ventas.db`). Cada dispositivo (otra PC o
Android) ejecuta `python -m app.cliente` o `python -m app.interfaz` y mantiene su
propia base (`data/local/cliente.db`).

Cada dispositivo genera al primer arranque:
- `dispositivo_id` (UUID)
- `dispositivo_token` (secreto aleatorio de 64 hex)
- `dispositivo_nombre` (nombre del equipo + sistema operativo)

Estos tres valores se guardan en la tabla `config` del dispositivo. El servidor
guarda `SHA-256(dispositivo_token)` en `dispositivos.token_hash`; el token en
texto plano **nunca** se almacena en la base de datos.

### Registro del dispositivo y de la sesión

`POST /api/dispositivos/registrar`:
- Si el dispositivo **ya existe**, se valida `X-Dispositivo-Id` +
  `X-Dispositivo-Token` y se actualizan nombre/tipo/última sincronización.
- Si es **nuevo**, se acepta junto con `usuario_id`, `sesion_token` y
  `sesion_expira_en` de una sesión abierta offline en ese dispositivo. El servidor
  verifica que el usuario exista y que la sesión no haya vencido (máx. 7 días),
  registra el dispositivo y da de alta el `token_hash` de esa sesión.
  > Esta es una decisión de beta (arranque de confianza / TOFU). En producción
  > debe exigirse aprobación del administrador y conexión HTTPS/TLS.

`POST /api/sesion/registrar` registra la sesión de un usuario que inicia sesión
posteriormente en un dispositivo ya conocido, usando las credenciales del dispositivo.

## Protocolo de sincronización

`ClienteLocal.sincronizar()` ejecuta, en este orden:

1. Registrar/actualizar el dispositivo y registrar la sesión activa.
2. Obtener todas las filas con `sync_state = 'pendiente'` en orden de dependencia
   (`TABLAS_SINCRONIZABLES`: categorías → propietarios → productos → ventas →
   detalles → pagos → fotos → observaciones → finanzas → entregas → ajustes →
   devoluciones).
3. Enviar lotes de hasta 50 operaciones a `POST /api/sync/push` con
   `operacion_id` = UUID de la fila, `entidad` = tabla, `datos` = fila completa.
4. El servidor valida permisos por rol y contradicciones (por ejemplo, un
   trabajador no puede enviar movimientos financieros ni verificar pagos ni
   registrar ventas a nombre de otro) y aplica `INSERT OR IGNORE` usando el UUID.
   Devuelve la lista de `confirmados`.
5. **Solo** tras recibir la confirmación, el cliente ejecuta
   `confirmar_operaciones_locales`, que cambia `sync_state` a `sincronizada`.
   Si hay corte de red o error, la fila sigue `pendiente` y se reintenta.
6. `GET /api/sync/pull?desde=<fecha>` descarga los registros confirmados en el
   servidor desde la última sincronización, filtrados por rol:
   - `trabajador`: catálogo + sus propias ventas y documentos asociados.
   - `subadministrador`: **solo** nombres de sus productos (sin precios ni montos).
   - `admin_general`: todas las tablas.
7. `aplicar_cambios_descargados` inserta con `INSERT OR IGNORE` sin sobrescribir
   registros cerrados existentes.

## Garantías

| Situación | Comportamiento |
|-----------|----------------|
| Sin internet al registrar una venta | Se guarda localmente con `sync_state='pendiente'`; la app sigue funcionando |
| Corte de red durante el envío | Ninguna fila se marca como enviada; se reintenta en el próximo sync |
| Reenvío del mismo lote | `INSERT OR IGNORE` por UUID → **no se duplican** ventas, pagos ni detalles |
| Dispositivo perdido o formateado | Al regenerar identidad se registra como dispositivo nuevo (requiere aprobación en producción) |
| Varios dispositivos sincronizando | Cada uno tiene UUID e identidad propia; el servidor es la referencia central |

## Limitaciones conocidas de la beta

- El transporte es **HTTP sin cifrar**: usar solo en red local confiable o detrás
  de un túnel/VPN mientras no se active HTTPS (decisión T-08).
- Las **fotos/comprobantes aún no se transfieren** por HTTP; la tabla `fotografias`
  y el límite de 3 por venta sí están implementados y validados. La carga binaria,
  el almacenamiento por 30 días y la compresión posterior quedan para la fase 14.
- La tabla `cola_sincronizacion` está creada para auditoría de reintentos; en esta
  beta el reintento se gestiona directamente desde `sync_state = 'pendiente'`,
  que es simple y seguro porque el envío es idempotente.
