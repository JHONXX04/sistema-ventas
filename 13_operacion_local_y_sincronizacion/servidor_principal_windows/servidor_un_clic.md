# Servidor local listo para encender con un botón

La computadora del negocio **es el servidor** (no hay servidor en la nube ni costo
mensual). Todo se guarda en `data/servidor/sistema_ventas.db`.

## Cómo encenderlo

**Doble clic en el acceso directo del Escritorio:**
`Sistema de Ventas - Servidor` → abre el panel → presiona el botón verde
**▶ ENCENDER SERVIDOR**.

También puedes abrir `panel_servidor.bat` dentro de la carpeta del proyecto,
o ejecutar `python -m app.panel`.

## Qué hace el panel automáticamente

1. **Prepara la base de datos**: crea las 19 tablas, índices, triggers y datos de
   ejemplo si aún no existen. Si ya existen, **no borra ni duplica nada**.
2. **Respaldo diario**: al arrancar hace una copia en
   `data/servidor/respaldos/respaldo_AAAAMMDD_HHMMSS.db` (una vez al día) y
   conserva los últimos 7 días. También tiene el botón *Hacer respaldo ahora*.
3. **Botón único** para encender / apagar el servidor, mostrar la IP para el
   celular y el registro de actividad (`data/servidor/servidor.log`).
4. **Botón Abrir app de ventas** para lanzar la interfaz en esta misma PC.

> Cerrar la ventana del panel **no apaga** el servidor: sigue atendiendo a los
> celulares. Para apagarlo usa el botón rojo **■ APAGAR SERVIDOR**.

## Acceso directo para la app de ventas

En el Escritorio también queda `Sistema de Ventas - App` (`iniciar_app.bat`)
para abrir la ventana de registro de ventas sin pasar por el panel.

## Arranque manual (si se prefiere terminal)

```powershell
python -m app.servidor
python -m app.interfaz
```

`app/servidor.py` en cada arranque llama a `db.inicializar(...)` y
`respaldos.respaldo_diario(...)`, por lo que la información siempre se carga,
se guarda y queda protegida incluso si se inicia por consola.

## Estado inicial verificado

- Base creada en `data/servidor/sistema_ventas.db` con las 19 tablas del modelo.
- Respaldo diario activo en `data/servidor/respaldos/`.
- `data/`, `*.db` y `*.log` excluidos de GitHub: nunca se suben datos reales.
