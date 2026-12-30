"""Sistema de ventas — versión beta en Python (stdlib, sin dependencias externas).

Módulos:
    config          Constantes y rutas
    seguridad       Contraseñas pbkdf2, tokens y matriz de permisos
    db              Esquema SQLite, integridad y datos de ejemplo
    repositorio     Reglas de negocio (ventas, pagos, finanzas, informes)
    sincronizacion  Cola offline, idempotencia y sincronización entre dispositivos
    servidor        API HTTP del computador Windows (servidor principal)
    cliente         Aplicación local offline-first (CLI)
    interfaz        Interfaz gráfica Tkinter
    exportar        Exportación CSV y PDF
"""

__version__ = "beta-1.0"
