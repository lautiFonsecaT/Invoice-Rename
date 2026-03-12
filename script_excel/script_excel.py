import os
import re
import sys
from datetime import datetime

from PyPDF2 import PdfReader
from openpyxl import Workbook


# ============================================================
# A) VARIABLE PRINCIPAL: ruta de la carpeta con PDFs
# ============================================================
FOLDER_PATH = r"c:\Users\lafonsec\OneDrive - Amplifon S.p.A\FRANCE\Shared Service (BCN) - France - AP - DIRECT\PRODITION-INTERACOUSTICS _ DEMANT\2026\20260228\PRODITION\PDF to book/"   

if len(sys.argv) > 1:
    FOLDER_PATH = sys.argv[1]


def extract_commande_from_pdf(pdf_path: str) -> str:
    """
    Extrae el valor de 8 caracteres alfanuméricos que sigue a:
    'Votre N° de commande:' (con tolerancia a variaciones de símbolo °/º/o).
    Si no lo encuentra, devuelve 'Dato no encontrado'.
    """
    try:
        reader = PdfReader(pdf_path)
        full_text_parts = []

        for page in reader.pages:
            page_text = page.extract_text() or ""
            if page_text:
                full_text_parts.append(page_text)

        full_text = "\n".join(full_text_parts)

        # Regex robusta:
        # - Tolera "N°", "Nº", "No" (a veces aparece sin símbolo)
        # - Tolera espacios variables
        # - Captura exactamente 8 caracteres alfanuméricos
        pattern = re.compile(
            r"Votre\s+N(?:[°ºo])\s+de\s+commande:\s*([A-Za-z0-9]{8})",
            re.IGNORECASE
        )

        match = pattern.search(full_text)
        if match:
            return match.group(1)

        # Variante adicional por si viene como "Votre N de commande:" (sin símbolo)
        pattern2 = re.compile(
            r"Votre\s+N\s+de\s+commande:\s*([A-Za-z0-9]{8})",
            re.IGNORECASE
        )
        match2 = pattern2.search(full_text)
        if match2:
            return match2.group(1)

        return "Dato no encontrado"

    except Exception:
        return "Dato no encontrado"


def main():
    # Validación de carpeta
    if not os.path.isdir(FOLDER_PATH):
        raise SystemExit(f"[ERROR] La carpeta no existe o no es válida: {FOLDER_PATH}")

    # Buscar PDFs SOI*.pdf
    pdf_files = [
        f for f in os.listdir(FOLDER_PATH)
        if f.upper().startswith("SOI") and f.lower().endswith(".pdf")
    ]

    if not pdf_files:
        raise SystemExit("[INFO] No se encontraron PDFs con patrón 'SOI*.pdf' en la carpeta indicada.")

    pdf_files.sort()

    # Crear Excel nuevo
    wb = Workbook()
    ws = wb.active
    ws.title = "Resultados"

    # Encabezados
    ws["A1"] = "Factura"
    ws["B1"] = "Votre N° de commande"

    # Procesar PDFs
    row = 2
    for filename in pdf_files:
        pdf_path = os.path.join(FOLDER_PATH, filename)
        invoice_name = os.path.splitext(filename)[0]  # sin .pdf

        commande_value = extract_commande_from_pdf(pdf_path)

        ws.cell(row=row, column=1, value=invoice_name)
        ws.cell(row=row, column=2, value=commande_value)
        row += 1

    # Ajuste simple de ancho de columnas
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 26

    # Guardar output (en carpeta actual o dentro de la carpeta objetivo)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_name = f"resultado_SOI_commande_{timestamp}.xlsx"
    output_path = os.path.join(os.getcwd(), output_name)

    wb.save(output_path)

    print(f"[OK] Procesados: {len(pdf_files)} PDFs")
    print(f"[OK] Excel generado: {output_path}")


if __name__ == "__main__":
    main()
