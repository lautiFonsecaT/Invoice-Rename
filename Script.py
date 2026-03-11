import re
import sys
from pathlib import Path
from PyPDF2 import PdfReader

# Patrón: 3 letras (SCN|SOI) + 9 dígitos
RE_CODE = re.compile(r"\b(?:SCN|SOI)\d{9}\b")

def extract_header_text_first_page(pdf_path: Path, max_lines: int = 5) -> str:
    """
    Extrae texto de la primera página y devuelve solo las primeras 'max_lines' líneas,
    para aproximar la 'cabecera/encabezado'.
    """
    reader = PdfReader(str(pdf_path))

    if reader.is_encrypted:
        # Si está cifrado y no se puede abrir, esto fallará o devolverá vacío
        try:
            reader.decrypt("")  # intenta contraseña vacía
        except Exception:
            return ""

    if not reader.pages:
        return ""

    page0_text = reader.pages[0].extract_text() or ""
    # Normaliza saltos y se queda con las primeras líneas
    lines = [ln.strip() for ln in page0_text.splitlines() if ln.strip()]
    return "\n".join(lines[:max_lines])

def find_code_in_header(header_text: str) -> str | None:
    """
    Encuentra el primer código (SCN/SOI + 9 dígitos) en el encabezado.
    """
    m = RE_CODE.search(header_text)
    return m.group(0).upper() if m else None

def build_nonconflicting_target(folder: Path, code: str, ext: str = ".pdf") -> Path:
    """
    Devuelve un Path no conflictivo según regla:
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

def explain_not_found(pdf_path: Path):
    print(f"[NO ENCONTRADO] {pdf_path.name}")
    print("  Posibles causas:")
    print("  1) PDF escaneado (imagen): PyPDF2 no extrae texto si no hay capa OCR.")
    print("  2) Encabezado con formato raro: el código no está en las primeras líneas.")
    print("  3) El código no cumple exactamente SCN/SOI + 9 dígitos.")
    print("  4) PDF protegido/cifrado y no se pudo leer.")
    print("  5) La extracción de texto del PDF devuelve vacío por estructura interna.\n")

def process_pdfs_in_folder(target_folder: str | Path):
    """
    Procesa todos los archivos PDF en la carpeta especificada,
    extrayendo su código y moviéndolos a una subcarpeta 'Clean Files'.
    """
    folder = Path(target_folder).expanduser().resolve()

    if not folder.is_dir():
        print(f"Error: no es una carpeta válida: {folder}")
        return

    pdfs = sorted(folder.glob("*.pdf"))
    if not pdfs:
        print(f"No se encontraron PDFs en la carpeta: {folder}")
        return

    # Crear subcarpeta para los archivos procesados en la misma ruta
    # Si quieres que se cree al lado de la carpeta en lugar de adentro, 
    # usarías output_folder = folder.parent / "Clean Files"
    output_folder = folder / "Clean Files"
    output_folder.mkdir(exist_ok=True)

    ok, fail = 0, 0

    for pdf in pdfs:
        try:
            header_text = extract_header_text_first_page(pdf, max_lines=5)
            code = find_code_in_header(header_text)

            if not code:
                explain_not_found(pdf)
                fail += 1
                continue

            target = build_nonconflicting_target(output_folder, code, ext=pdf.suffix.lower())
            if pdf.resolve() == target.resolve():
                print(f"[OK] {pdf.name} (ya tiene el nombre correcto en destino)")
            else:
                pdf.rename(target)
                print(f"[OK] {pdf.name} -> {output_folder.name}/{target.name}")
            ok += 1

        except Exception as e:
            print(f"[ERROR] {pdf.name}: {e}")
            fail += 1

    print(f"\nResumen: OK={ok} | NO ENCONTRADO/ERROR={fail}")

def main():
    # Por defecto, la carpeta a procesar es el directorio actual
    # Pero puedes cambiar esta variable, ej: folder_path = "C:/Ruta/A/Tu/Carpeta"
    folder_path = r"c:\Users\lafonsec\OneDrive - Amplifon S.p.A\FRANCE\Shared Service (BCN) - France - AP - DIRECT\PRODITION-INTERACOUSTICS _ DEMANT\2026\20260131\PRODITION\PDF TO BOOK"
    
    # Opcional: permitir pasar carpeta por argumento desde la consola
    if len(sys.argv) > 1:
        folder_path = sys.argv[1]

    process_pdfs_in_folder(folder_path)

if __name__ == "__main__":
    main()
