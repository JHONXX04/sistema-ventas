"""Exportación de informes en CSV (Excel) y PDF sin dependencias externas.

El formato final de reportes está marcado como decisión técnica T-06;
esta implementación beta entrega previsualización y descarga funcional.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path


def a_csv(filas: list[dict], ruta: Path | str | None = None) -> str:
    """Convierte una lista de diccionarios a CSV con BOM para abrir en Excel."""
    if not filas:
        texto = ""
    else:
        campos = list(filas[0].keys())
        buf = io.StringIO()
        escritor = csv.DictWriter(buf, fieldnames=campos, extrasaction="ignore")
        escritor.writeheader()
        escritor.writerows(filas)
        texto = "\ufeff" + buf.getvalue()
    if ruta:
        Path(ruta).write_text(texto, encoding="utf-8-sig")
    return texto


def _escapar_pdf(texto: str) -> bytes:
    """Convierte texto a bytes WinAnsi escapando paréntesis y barras."""
    limpio = (texto.replace("\r", "")
                   .replace("(", r"\(")
                   .replace(")", r"\)")
                   .replace("\\", r"\\"))
    return limpio.encode("cp1252", errors="replace")


def generar_pdf(titulo: str, lineas: list[str], ruta: Path | str | None = None) -> bytes:
    """Genera un PDF 1.4 simple con una página o varias si excede 52 líneas."""
    paginas: list[list[str]] = [[]]
    for linea in lineas:
        if len(paginas[-1]) >= 52:
            paginas.append([])
        # Dividir líneas muy largas para que no se salgan de la hoja.
        pedazos = [linea[i:i + 88] for i in range(0, max(len(linea), 1), 88)] or [""]
        for pedazo in pedazos:
            if len(paginas[-1]) >= 52:
                paginas.append([])
            paginas[-1].append(pedazo)

    objetos: list[bytes] = []
    # 1: catálogo, 2: páginas, 3: fuente Helvetica
    objetos.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{4 + i * 2} 0 R" for i in range(len(paginas)))
    objetos.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(paginas)} >>".encode())
    objetos.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica"
                   b" /Encoding /WinAnsiEncoding >>")

    for i, pagina in enumerate(paginas):
        num_pag = 4 + i * 2
        num_contenido = num_pag + 1
        objetos.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842]"
            f" /Resources << /Font << /F1 3 0 R >> >> /Contents {num_contenido} 0 R >>".encode()
        )
        comandos = [b"BT /F1 11 Tf 50 790 Td 15 TL"]
        encabezado = titulo if i == 0 else f"{titulo} (continuacion)"
        comandos.append(b"(" + _escapar_pdf(encabezado) + b") Tj T*")
        comandos.append(b"(" + _escapar_pdf("-" * 78) + b") Tj T*")
        for linea in pagina:
            comandos.append(b"(" + _escapar_pdf(linea) + b") Tj T*")
        comandos.append(b"ET")
        contenido = b"\n".join(comandos)
        objetos.append(
            f"<< /Length {len(contenido)} >>\nstream\n".encode()
            + contenido + b"\nendstream"
        )

    salida = bytearray(b"%PDF-1.4\n")
    desplazamientos = [0]
    for idx, obj in enumerate(objetos, start=1):
        desplazamientos.append(len(salida))
        salida.extend(f"{idx} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(salida)
    salida.extend(f"xref\n0 {len(objetos) + 1}\n".encode())
    salida.extend(b"0000000000 65535 f \n")
    for off in desplazamientos[1:]:
        salida.extend(f"{off:010d} 00000 n \n".encode())
    salida.extend(
        f"trailer\n<< /Size {len(objetos) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n".encode()
    )
    datos = bytes(salida)
    if ruta:
        Path(ruta).write_bytes(datos)
    return datos


def informe_a_lineas(informe: dict) -> list[str]:
    """Convierte el diccionario del informe en líneas legibles para el PDF."""
    lineas = [
        f"Periodo: {informe.get('periodo', '')}",
        f"Desde: {informe.get('desde', '')}  Hasta: {informe.get('hasta', '')}",
        f"Ventas: {informe.get('cantidad_ventas', 0)}   Total vendido: {informe.get('total_vendido', 0)}",
        "", "VENTAS POR DIA",
    ]
    for dia, total in (informe.get("ventas_por_dia") or {}).items():
        lineas.append(f"  {dia}: {total}")
    lineas.append("")
    lineas.append("PRODUCTOS MAS VENDIDOS")
    for f in informe.get("productos_mas_vendidos", []):
        lineas.append(f"  {f['producto']}: {f['cantidad']} und / {f['total']}")
    lineas.append("")
    lineas.append("RESULTADOS POR PROPIETARIO")
    for f in informe.get("por_propietario", []):
        lineas.append(f"  {f['propietario']}: {f['total']} ({f['unidades']} und)")
    return lineas
