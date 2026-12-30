# Resultado de pruebas — Beta 1.0

Comando (desde la raíz del proyecto):

```powershell
python -m unittest discover -s app/tests -v
```

**Resultado:** `Ran 17 tests ... OK` (Python 3.12.10, Windows).

## Cobertura

| Clase | Pruebas | Qué verifica |
|-------|---------|--------------|
| `PruebasSeguridad` | 5 | Hash PBKDF2, vigencia de 7 días, matriz de permisos por rol, unicidad del administrador general |
| `PruebasVentasYReglas` | 7 | Ventas multi-propietario, pagos combinados, inmutabilidad de venta cerrada + observación, validación de faltantes, límite de 3 fotos, verificación solo admin, bloqueo de ajuste de días anteriores |
| `PruebasFinanzasEInformes` | 3 | Entregas parciales y saldos sin comisión, apartado del subadministrador sin datos financieros, informes + generación de PDF/CSV |
| `PruebasSincronizacion` | 2 | Registro de dispositivo, cola pendiente, confirmación y **idempotencia ante reenvío**, rechazo de escrituras financieras de trabajador |
| `PruebasAPIHTTP` | 2 | Flujo completo cliente offline → HTTP → servidor (venta, sync push/pull, sin duplicados), registro de sesión, informes PDF/CSV y descarga de respaldo vía API |

## Verificación adicional

- `python -m compileall -q app` → sin errores de sintaxis.
- Se validó que el trigger de venta cerrada permita únicamente la actualización
  de `sync_state` y rechace cualquier cambio de los campos de negocio.
- Se validó la generación de PDF (`%PDF-1.4` / `%%EOF`) y CSV con BOM para Excel.
