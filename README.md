# Sistema de ventas — Versión beta (Python)

Sistema de ventas **offline-first** pensado para un negocio de alimentos y bebidas:
funciona sin internet en cada dispositivo (Windows o Android con Python) y sincroniza
los registros con el **computador principal con Windows** cuando hay conexión.

Todo está escrito en **Python puro (biblioteca estándar)** para que sea fácil de leer,
aprender y modificar, sin instalar paquetes externos ni bases de datos de servidor.

---

## 1. Requisitos

- **Python 3.10 o superior** (recomendado **Python 3.12**). En esta PC ya se instaló
  Python 3.12.10 en `C:\Users\jhojt\AppData\Local\Programs\Python\Python312\python.exe`.
  Si una terminal antigua muestra el aviso de Microsoft Store al escribir `python`,
  **abra una terminal nueva** (o use la ruta completa); los `.bat` ya detectan
  automáticamente esa instalación.
- No se necesita `pip install`: `app/requirements.txt` documenta que no hay dependencias.
- Para Windows: cualquier PC con Python (incluye interfaz gráfica `Tkinter`).
- Para Android: Python vía **Termux** o **Pydroid 3** (consola; la interfaz Tkinter
  requiere soporte gráfico adicional no incluido en esta beta).

---

## 2. Encender el servidor con UN botón (recomendado)

El **computador del negocio es el servidor** (sin nube y sin mensualidad).
Haz doble clic en el acceso directo del Escritorio
**`Sistema de Ventas - Servidor`** (o en `panel_servidor.bat`) y presiona el
botón verde **▶ ENCENDER SERVIDOR**.

El panel deja las **19 tablas listas**, guarda los datos en
`data/servidor/sistema_ventas.db` y hace un **respaldo automático diario** en
`data/servidor/respaldos/`. Cerrar el panel no apaga el servidor; usa el botón
rojo para apagarlo. Ver
`13_operacion_local_y_sincronizacion/servidor_principal_windows/servidor_un_clic.md`.

También hay un acceso directo **`Sistema de Ventas - App`** en el Escritorio
para abrir la ventana de ventas.

### Alternativa por terminal

Abrir PowerShell, Warp o Git Bash en la carpeta del proyecto:

```powershell
cd "C:\Users\jhojt\Documents\Default Project\SistemaVentas"
```

**Terminal 1 — Servidor principal** (se queda corriendo):

```powershell
python -m app.servidor
```

O hacer doble clic en `iniciar_servidor.bat`.

**Terminal 2 — Aplicación con interfaz gráfica** (en el mismo PC o en otro dispositivo):

```powershell
python -m app.interfaz
```

O hacer doble clic en `iniciar_app.bat`. Si se prefiere consola:
`python -m app.cliente` o `iniciar_consola.bat`.

### Cuentas de prueba (cambiarlas antes de uso real)

| Usuario      | Contraseña       | Rol                 | Permisos principales |
|--------------|------------------|---------------------|----------------------|
| `admin`      | `Admin1234!`     | `admin_general`     | Todo: cuentas, productos, ventas, finanzas, informes, respaldos |
| `vendedor1`  | `Vendedor1234!`  | `trabajador`        | Registrar y consultar **sus propias** ventas, agregar observaciones |
| `propietario1` | `Propietario1234!` | `subadministrador` | **Solo** apartado personal sin datos financieros (RB-03) |

> Las contraseñas **nunca** se guardan en texto plano: se almacena un hash
> `pbkdf2_sha256` con 200 000 iteraciones y sal aleatoria (`app/seguridad.py`).

---

## 3. Conectar otro dispositivo (Android / otra PC)

1. En el computador principal, averiguar la IP local (por ejemplo `192.168.1.10`)
   y dejar corriendo `python -m app.servidor`.
2. En el otro dispositivo, dentro de la app elegir **«7) Configurar URL del servidor»**
   y escribir, por ejemplo: `http://192.168.1.10:8765`.
3. Iniciar sesión y registrar ventas **incluso sin internet**.
4. Elegir **«5) Sincronizar con servidor»** cuando haya conexión.
   La app registra el dispositivo, envía los pendientes y descarga los cambios
   confirmados. Ningún registro local se elimina antes de la confirmación.

Variables de entorno opcionales del servidor:
`SISTEMA_VENTAS_HOST` (default `0.0.0.0`), `SISTEMA_VENTAS_PUERTO` (default `8765`),
`SISTEMA_VENTAS_DATA` (carpeta de bases de datos), `SISTEMA_VENTAS_URL` (URL inicial).

---

## 4. ¿Dónde se guarda todo?

| Dato | Ruta por defecto |
|------|------------------|
| Base de datos principal (servidor Windows) | `data/servidor/sistema_ventas.db` |
| Base de datos de cada dispositivo | `data/local/cliente.db` |
| Fotos de comprobantes | `data/servidor/fotos/`, `data/local/fotos/` |
| Respaldo descargable | `respaldo_sistema_ventas.db` (solo administrador) |

`data/` y `*.db` están en `.gitignore`: **la base de datos real y las fotos de
comprobantes nunca se suben a GitHub**.

---

## 5. Qué incluye esta beta

- **Roles y sesiones**: administrador general único, subadministrador sin datos
  financieros, trabajador con sesión de **7 días** (RB-01..RB-05).
- **Catálogo**: propietarios, categorías y productos con propietario asignado (RB-06, RB-08).
- **Ventas**: múltiples productos de distintos propietarios en una misma venta,
  interna/externa, **cerrada e inmutable** (solo se añaden observaciones),
  pagos combinados (efectivo, Nequi, Daviplata, Bancolombia, NuBank, otro),
  validación total vs. pagos, cambio de efectivo, verificación de pagos solo
  del administrador, hasta **3 fotos** por venta (RB-07..RB-12).
- **Finanzas**: inversiones/ingresos/gastos/egresos, entregas parciales a
  propietarios, saldos pendientes sin comisión, cierre diario (RB-07, RB-14, RB-15).
- **Inventario e informes**: ajustes diarios bloqueados al día siguiente,
  devoluciones, informes diario/semanal/quincenal/mensual/anual, bebidas sin
  ventas, exportación **PDF y CSV (Excel)**, auditoría (RB-18).
- **Sincronización offline-first**: UUID en cada fila, cola local, confirmación
  del servidor, reintentos sin duplicados, registro de dispositivos (11.1-11.4).
- **Pruebas automáticas**: 17 pruebas (incluye flujo HTTP completo).

### Pendiente para versiones siguientes (documentado, no oculto)

- Aplicación **APK nativa para Android** y empaquetado instalador de Windows.
- Transmisión de archivos binarios de fotos y ciclo de vida 30 días → compresión.
- HTTPS/TLS y aprobación manual de dispositivos nuevos en producción.
- Gráficas visuales interactivas en pantalla (los datos ya se calculan y exportan).
- Definiciones de negocio todavía abiertas: ver
  `01_preparacion_y_organizacion/decisiones_tecnicas_pendientes/decisiones_pendientes.md`.

---

## 6. Pruebas

Desde la raíz del proyecto:

```powershell
python -m unittest discover -s app/tests -v
```

Resultado verificado en la beta: **17 pruebas, todas OK** (ver
`15_pruebas_seguridad_y_calidad/pruebas_funcionales/resultado_pruebas.md`).

---

## 7. Documentación y código

| Archivo / carpeta | Contenido |
|-------------------|-----------|
| `app/config.py` | Constantes, rutas y reglas configurables |
| `app/seguridad.py` | Contraseñas, tokens de 7 días y matriz de permisos |
| `app/db.py` | Esquema SQLite, integridad, triggers y datos de ejemplo |
| `app/repositorio.py` | Reglas de negocio (ventas, pagos, finanzas, informes) |
| `app/sincronizacion.py` | Dispositivos, cola, idempotencia y descargas |
| `app/servidor.py` | API HTTP del servidor principal |
| `app/panel.py` | Panel de un clic: enciende/apaga el servidor local y hace respaldos |
| `app/respaldos.py` | Respaldos consistentes y limpieza de copias antiguas |
| `app/cliente.py` | Lógica local offline-first + consola |
| `app/interfaz.py` | Interfaz gráfica Tkinter |
| `app/exportar.py` | Generador CSV y PDF |
| `app/tests/test_sistema.py` | Pruebas automáticas |
| `03_diseno_datos_y_reglas_negocio/` | Modelo de datos y reglas RB implementadas |
| `13_operacion_local_y_sincronizacion/` | Protocolo de sincronización y dispositivos |
| `16_publicacion_instalacion_y_mantenimiento/` | Manual de instalación y respaldos |
| `01_preparacion_y_organizacion/documentacion_requisitos/` | Requisitos y plan oficiales v1.0 |

Repositorio: `https://github.com/JHONXX04/sistema-ventas.git` (rama `main`).
