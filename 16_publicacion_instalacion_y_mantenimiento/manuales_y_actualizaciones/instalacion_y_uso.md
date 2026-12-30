# Manual de instalación, uso y respaldos (beta)

## A. Instalación en Windows (servidor principal y puesto de venta)

1. **Python**: si aún no está, instalar Python 3.12 desde https://www.python.org/downloads/
   (marcar *Add Python to PATH*). En el equipo de desarrollo ya quedó instalado
   `Python 3.12.10`. Verificar en una terminal nueva:
   ```powershell
   python --version
   ```
   > Si aparece el aviso de Microsoft Store, use la ruta completa:
   > `& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" --version`
2. **Descargar el proyecto**: `git clone https://github.com/JHONXX04/sistema-ventas.git`
   o abrir la carpeta `SistemaVentas` ya existente.
3. **No hay dependencias que instalar**: todo usa la biblioteca estándar de Python.
4. **Arrancar el servidor** en el PC principal:
   ```powershell
   python -m app.servidor
   ```
   (o doble clic en `iniciar_servidor.bat`). La primera vez crea
   `data/servidor/sistema_ventas.db` con cuentas y productos de ejemplo.
5. **Arrancar la app** en el mismo PC o en otro:
   ```powershell
   python -m app.interfaz
   ```
   (o doble clic en `iniciar_app.bat`). Para modo consola: `python -m app.cliente`.

## B. Uso diario

1. Iniciar sesión con la cuenta individual (7 días de vigencia; al vencer se pide
   ingresar de nuevo).
2. En **Nueva venta**: seleccionar producto, indicar cantidad, elegir método y
   monto del pago, y pulsar *Guardar y cerrar venta*.
   - Para **pagos combinados** o **ventas externas**, usar la consola
     (`python -m app.cliente`, opción 2), que permite añadir varios pagos y
     elegir tipo de venta.
   - La venta queda **cerrada**: para corregir un error se agrega una observación
     (opción 4 de la consola), nunca se borra ni se edita.
3. En **Sincronización**: pulsar *Sincronizar ahora* (o consola opción 5) al
   recuperar conexión. El estado de la cola se consulta en la misma pestaña.
4. Solo el **administrador general** tiene: gestión de cuentas/productos,
   verificación de pagos, finanzas, entregas a propietarios, informes,
   exportación PDF/CSV, dispositivos y respaldo (consola opciones 9 y 10).

## C. Conectar Android (Termux o Pydroid 3)

Esta beta entrega la aplicación en Python (consola), **no un APK instalable**:

```bash
pkg update && pkg install python
cd <carpeta-del-proyecto>
python -m app.cliente
```

Dentro de la app:
- Opción **7** → URL del servidor, por ejemplo `http://192.168.1.10:8765`.
- Iniciar sesión y operar sin internet; sincronizar con la opción **5**.

Para que otro equipo alcance al servidor, el PC Windows debe estar encendido y
ejecutando `python -m app.servidor`, con el firewall permitiendo el puerto 8765
en la red local.

## D. Respaldos y restauración

- **Descargar respaldo**: administrador → consola opción 10 → *¿Descargar
  respaldo?* `s`. Se genera `respaldo_sistema_ventas.db` mediante
  `sqlite3.Connection.backup()` (copia consistente, sin corromper la base en uso).
- **Copia manual**: con el servidor detenido, copiar `data/servidor/sistema_ventas.db`.
- **Restaurar**: detener el servidor, reemplazar `data/servidor/sistema_ventas.db`
  por el respaldo y volver a iniciar. No sobrescribir una base activa sin antes
  hacer una copia de la actual.

## E. Solución de problemas

| Síntoma | Causa probable | Solución |
|---------|----------------|----------|
| `No se pudo contactar al servidor` | Servidor apagado, IP o puerto incorrectos | Verificar `python -m app.servidor` y la URL en opción 7 |
| `Sesión inexistente o vencida` | Pasaron 7 días o se cambió la contraseña | Iniciar sesión de nuevo y sincronizar |
| `Los pagos no coinciden con el total` | Falta dinero o hay excedente | Revisar montos; la consola permite registrar la diferencia con `permitir_diferencia=True` |
| `Una venta cerrada no puede editarse` | Intento de modificar una venta finalizada | Agregar una observación en lugar de editar (RB-09) |
| `Máximo 3 fotografías por venta` | Se intentó adjuntar una cuarta foto | Respetar el límite RB-10 |

## F. Seguridad antes de uso real

- Cambiar cuanto antes las contraseñas de prueba (`admin`, `vendedor1`,
  `propietario1`) desde la opción de cambiar clave o recreando cuentas.
- No subir `data/`, `*.db`, fotos reales ni contraseñas a GitHub (`.gitignore` ya
  los excluye).
- Para acceso desde Internet, coloc HTTPS/TLS y aprobación de dispositivos nuevos
  antes de productionizar (ver `sincronizacion_tecnica.md`).
