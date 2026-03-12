import re
import sys
from pathlib import Path
from PyPDF2 import PdfReader

# =========================
# REGEX
# =========================
RE_SCN_SOI = re.compile(r"\b(?:SCN|SOI)\d{9}\b", re.IGNORECASE)

# "Facture 2141342473" (en tu ejemplo)
# - \s* para permitir Facture214... o Facture 214...
# - \s* también cubre saltos de línea
# - 8-12 dígitos para robustez, ajustable a 10 si confirmas que siempre son 10
RE_FACTURE_NUMBER = re.compile(r"\bFacture\s*([0-9]{8,12})\b", re.IGNORECASE)

# Detección proveedor Sonova/Phonak (en tu PDF aparecen ambos términos)
RE_VENDOR_PHONAK = re.compile(r"\b(phonak|sonova)\b", re.IGNORECASE)


# =========================
# EXTRACCIÓN TEXTO
# =========================
def extract_first_page_text(pdf_path: Path) -> str:
    """Extrae texto completo de la primera página."""
    reader = PdfReader(str(pdf_path))

    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            return ""

    if not reader.pages:
        return ""

    return reader.pages[0].extract_text() or ""


def build_header_zone(page_text: str, max_lines: int = 12, max_chars: int = 2000) -> str:
    """
    Construye una 'zona cabecera' robusta:
    - primeras max_lines líneas con contenido
    - + fallback por primeros max_chars caracteres
    """
    lines = [ln.strip() for ln in page_text.splitlines() if ln.strip()]
    by_lines = "\n".join(lines[:max_lines])
    by_chars = page_text[:max_chars]
    # Unimos ambos para aumentar probabilidad (sin irnos a todo el documento)
    return (by_lines + "\n" + by_chars).strip()


# =========================
# DETECCIÓN PROVEEDOR
# =========================
def detect_provider(first_page_text: str) -> str:
    """
    Detecta proveedor mirando TODA la primera página.
    Retorna: "PHONAK" | "SCN_SOI" | "UNKNOWN"
    """
    # Si aparece Phonak o Sonova en cualquier parte de la primera página -> PHONAK
    if RE_VENDOR_PHONAK.search(first_page_text):
        return "PHONAK"

    # Si aparece patrón SCN/SOI en la primera página -> SCN_SOI
    if RE_SCN_SOI.search(first_page_text):
        return "SCN_SOI"

    return "UNKNOWN"


# =========================
# EXTRACCIÓN SEGÚN PROVEEDOR (SOLO CABECERA)
# =========================
def extract_invoice_id(provider: str, header_zone: str) -> str | None:
    """
    Extrae el ID de factura SOLO desde la zona cabecera, según proveedor.
    """
    if provider == "PHONAK":
        # Requisito tuyo: buscar el número después de "Facture"
        m = RE_FACTURE_NUMBER.search(header_zone)
        return m.group(1) if m else None

    if provider == "SCN_SOI":
        m = RE_SCN_SOI.search(header_zone)
        return m.group(0).upper() if m else None

    return None


# =========================
# RENOMBRADO / DESTINO
# =========================
def build_nonconflicting_target(folder: Path, code: str, ext: str = ".pdf") -> Path:
    """
    CODE.pdf, CODE.1.pdf, CODE.2.pdf...
    """
    target = folder / f"{code}{ext}"
    if not target.exists():
        return target

    i = 1
    while True:
        candidate = folder / f"{code}.{i}{ext}"
        if not candidate.exists():
            return candidate
        i += 1


def explain_not_found(pdf_path: Path, provider: str):
    print(f"[NO ENCONTRADO] {pdf_path.name}")
    if provider == "PHONAK":
        print("  Proveedor detectado: PHONAK/SONOVA, pero no encontré 'Facture <número>' en cabecera.")
        print("  Posibles causas:")
        print("   - 'Facture' no está dentro de las primeras líneas/caracteres (sube max_lines/max_chars).")
        print("   - El PDF tiene extracción rara y separa letras/dígitos (habría que normalizar más).")
        print("   - El documento usa otra etiqueta (ej. Invoice/Rechnung) en lugar de 'Facture'.")
    elif provider == "SCN_SOI":
        print("  Proveedor detectado: SCN/SOI, pero no encontré SCN/SOI+9 dígitos en cabecera.")
        print("  Posibles causas:")
        print("   - El código no cae en las primeras líneas/caracteres (sube max_lines/max_chars).")
        print("   - Formato distinto al esperado.")
    else:
        print("  No pude detectar el proveedor en la primera página.")
        print("  Posibles causas:")
        print("   - No aparece 'Phonak/Sonova' ni SCN/SOI en el texto extraído.")
        print("   - PDF escaneado o sin capa de texto (necesitarías OCR).")
    print()


def process_pdfs_in_folder(target_folder: str | Path, header_lines: int = 12, header_chars: int = 2000):
    folder = Path(target_folder).expanduser().resolve()

    if not folder.is_dir():
        print(f"Error: no es una carpeta válida: {folder}")
        return

    pdfs = sorted(folder.glob("*.pdf"))
    if not pdfs:
        print(f"No se encontraron PDFs en la carpeta: {folder}")
        return

    output_folder = folder / "Clean Files"
    output_folder.mkdir(exist_ok=True)

    ok, fail = 0, 0

    for pdf in pdfs:
        try:
            first_page_text = extract_first_page_text(pdf)
            if not first_page_text.strip():
                print(f"[NO TEXTO] {pdf.name} (probable escaneado o extracción vacía)")
                fail += 1
                continue

            provider = detect_provider(first_page_text)
            header_zone = build_header_zone(first_page_text, max_lines=header_lines, max_chars=header_chars)

            invoice_id = extract_invoice_id(provider, header_zone)
            if not invoice_id:
                explain_not_found(pdf, provider)
                fail += 1
                continue

            target = build_nonconflicting_target(output_folder, invoice_id, ext=pdf.suffix.lower())
            pdf.rename(target)

            print(f"[OK] {pdf.name} -> {output_folder.name}/{target.name} (proveedor={provider})")
            ok += 1

        except Exception as e:
            print(f"[ERROR] {pdf.name}: {e}")
            fail += 1

    print(f"\nResumen: OK={ok} | NO ENCONTRADO/ERROR={fail}")


def main():
    folder_path = r"c:\\Users\\lafonsec\\OneDrive - Amplifon S.p.A\\FRANCE\\Shared Service (BCN) - France - AP - DIRECT\\SONOVA - EX PHONAK\\202602\\PDF To book/"  # por defecto carpeta actual
    if len(sys.argv) > 1:
        folder_path = sys.argv[1]

    # Puedes ajustar estos valores si "Facture" está más abajo en la cabecera:
    process_pdfs_in_folder(folder_path, header_lines=20, header_chars=4000)


if __name__ == "__main__":
    main()