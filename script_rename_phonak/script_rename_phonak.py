import re
from pathlib import Path
from urllib.parse import urlparse, unquote
from PyPDF2 import PdfReader, PdfWriter
import pandas as pd

# ============================================================
# CONFIGURACIÓN
# ============================================================
# Puedes poner:
# 1) Ruta local Windows: r"C:\Facturas\Pendientes"
# 2) Ruta de red: r"\\servidor\carpeta\facturas"
# 3) URL file:// : "file:///C:/Facturas/Pendientes"
#
# IMPORTANTE:
# Si pones una URL http/https (por ejemplo SharePoint/OneDrive web),
# este script NO podrá listar archivos directamente sin autenticación/API.
CARPETA_URL = r"c:\Users\lafonsec\OneDrive - Amplifon S.p.A\FRANCE\Shared Service (BCN) - France - AP - DIRECT\SONOVA - EX PHONAK\202602\PDF To book/"

# Texto identificador del número de factura (Facture o Avoir para credit memos)
PALABRAS_CLAVE = ["Facture", "Avoir"]

# Extensión a procesar
EXTENSION = ".pdf"


# ============================================================
# FUNCIONES
# ============================================================
def resolver_carpeta(valor: str) -> Path:
    """
    Convierte una ruta o file:// URL a Path.
    Soporta:
      - C:\\...
      - \\\\servidor\\...
      - file:///C:/...
    No soporta http/https para listar carpetas remotas.
    """
    valor = valor.strip()

    if valor.lower().startswith("file://"):
        parsed = urlparse(valor)
        ruta = unquote(parsed.path)

        # En Windows, file:///C:/ruta -> /C:/ruta
        if re.match(r"^/[A-Za-z]:", ruta):
            ruta = ruta[1:]

        return Path(ruta)

    if valor.lower().startswith("http://") or valor.lower().startswith("https://"):
        raise ValueError(
            "La variable CARPETA_URL apunta a una URL web http/https. "
            "Para este script necesitas una ruta local, ruta de red o file:// URL. "
            "Si quieres SharePoint/OneDrive, te preparo una versión con API/autenticación."
        )

    return Path(valor)


def extraer_datos_factura(pdf_path: Path) -> dict:
    """
    Extrae toda la información requerida del PDF:
    - Número de factura
    - Código entre guiones (shop)
    - Lista de TVAs (porcentaje y monto), buscados SÓLO en la última hoja
    """
    datos = {
        "numero_factura": None,
        "codigo_guiones": None,
        "tvas": []
    }
    
    try:
        reader = PdfReader(str(pdf_path))
        texto_total = []
        texto_ultima_hoja = ""
        tiene_numeracion = False

        for page in reader.pages:
            texto = page.extract_text() or ""
            texto_total.append(texto)
            
            # Buscar patrón "X / Y" para identificar si es la última hoja (X == Y)
            matches = re.findall(r"(?<!\d)(?<!/)(\d{1,3})\s*/\s*(\d{1,3})(?!/)(?!\d)", texto)
            es_esta_la_ultima = False
            for m in matches:
                s_x, s_y = m[0], m[1]
                if (s_x.startswith('0') and len(s_x) > 1) or (s_y.startswith('0') and len(s_y) > 1):
                    continue
                x, y = int(s_x), int(s_y)
                if 1 <= x <= y and y < 1000:
                    tiene_numeracion = True
                    if x == y:
                        es_esta_la_ultima = True
            
            if es_esta_la_ultima:
                texto_ultima_hoja += texto + "\n"

        contenido = "\n".join(texto_total)
        # Normalizar espacios para facilitar la búsqueda
        contenido_normalizado = re.sub(r"\s+", " ", contenido)

        # 1. Extraer número de factura o abono (Credit Memo)
        palabras_regex = "|".join(re.escape(p) for p in PALABRAS_CLAVE)
        patron_factura = rf"(?:{palabras_regex})\s+(\d{{10}})\b"
        m_fact = re.search(patron_factura, contenido_normalizado, flags=re.IGNORECASE)
        if m_fact:
            datos["numero_factura"] = m_fact.group(1)

        # 2. Extraer código entre guiones (1 a 3 caracteres, al menos un número)
        m_codigo = re.search(r"-\s*((?=[A-Za-z0-9]*\d)[A-Za-z0-9]{1,3})\s*-", contenido_normalizado)
        if m_codigo:
            datos["codigo_guiones"] = m_codigo.group(1).strip()
            
        # Determinar en qué texto buscar los montos
        if tiene_numeracion:
            texto_para_montos = texto_ultima_hoja
        else:
            # Si no hay numeración en todo el PDF, asumimos que la última hoja del archivo actual es la que vale
            texto_para_montos = reader.pages[-1].extract_text() or ""
            
        # 3. Función auxiliar para extraer montos desde un texto específico
        def extraer_tvas(texto: str) -> list[dict]:
            tvas_encontrados = []
            # Extraer TVA normal (ahora permite espacios como separador de miles ej. "1 505,07")
            patron_monto = r"([\d\s,\.\-]+)"
            m_tvas_normales = re.finditer(rf"Montant hors taxes TVA\s+([\d,\.\-]+)%\s+{patron_monto}", texto)
            for m in m_tvas_normales:
                # Limpiamos el espacio adicional si capturó texto colindante por la derecha (ej: saltos de linea)
                # y removemos los espacios intermedios para un número limpio en el Excel
                monto_limpio = m.group(2).strip().replace(" ", "")
                tvas_encontrados.append({
                    "porcentaje": m.group(1),
                    "monto": monto_limpio
                })
                
            # Extraer TVA transporte (ahora permite espacios como separador de miles)
            m_tvas_transp = re.finditer(rf"Montant hors taxes TVA transp\.\s+([\d,\.\-]+)%\s+{patron_monto}", texto)
            for m in m_tvas_transp:
                monto_limpio = m.group(2).strip().replace(" ", "")
                tvas_encontrados.append({
                    "porcentaje": m.group(1),
                    "monto": monto_limpio
                })
            return tvas_encontrados

        # Intentar extraer TVAs desde el texto prioritario seleccionado
        tvas_extraidos = extraer_tvas(texto_para_montos)
        
        # EXCEPCIÓN: Si en la última página (o candidata a última) no hay montos, buscamos en TODO el documento
        if not tvas_extraidos and contenido_normalizado.strip():
            tvas_extraidos = extraer_tvas(contenido_normalizado)
            
        # Asignar los resultados (podría seguir vacío si en ninguna parte del PDF hay TVA)
        datos["tvas"] = tvas_extraidos

        return datos

    except Exception as e:
        print(f"[ERROR] No se pudo leer '{pdf_path.name}': {e}")
        return datos


def extraer_numero_factura(pdf_path: Path) -> str | None:
    # Mantenemos esta función por retrocompatibilidad interna
    datos = extraer_datos_factura(pdf_path)
    return datos["numero_factura"]


def obtener_nombre_unico(carpeta: Path, numero_base: str) -> Path:
    """
    Genera un nombre único SOLO CON NÚMEROS.

    Reglas:
    - Si no existe: 2141342473.pdf
    - Si ya existe: 2141342473.1.pdf
    - Si vuelve a existir: 2141342473.2.pdf
    - etc.

    De esta forma, el nombre sigue conteniendo solo dígitos.
    """
    destino = carpeta / f"{numero_base}{EXTENSION}"
    if not destino.exists():
        return destino

    contador = 1
    while True:
        # Sufijo numérico con punto (ej: 2141342473.1.pdf)
        candidato = carpeta / f"{numero_base}.{contador}{EXTENSION}"
        if not candidato.exists():
            return candidato
        contador += 1


def unir_y_guardar_pdfs(archivos_origen: list[Path], destino_final: Path):
    """
    Toma una lista de rutas de PDFs (o un solo PDF) y extrae sus páginas.
    Identifica el número de hoja por el formato 'X/Y' para ordenar y evitar duplicados.
    Guarda el resultado en destino_final y elimina los originales.
    """
    writer = PdfWriter()
    paginas_unicas = {}
    fallback_index = 10000  # Para hojas sin numeración identificable
    
    try:
        for path in archivos_origen:
            reader = PdfReader(str(path))
            for page in reader.pages:
                texto = page.extract_text() or ""
                
                # Buscar patrón "X / Y" donde X y Y son números, ej: "1 / 3" o "1/3"
                # Se evitan capturas de fechas ignorando si tienen ceros a la izquierda
                matches = re.findall(r"(?<!\d)(?<!/)(\d{1,3})\s*/\s*(\d{1,3})(?!/)(?!\d)", texto)
                
                num_hoja = None
                for m in matches:
                    s_x, s_y = m[0], m[1]
                    # Ignorar si tiene un cero a la izquierda (indicio de que sea fecha, ej. "01/03")
                    if (s_x.startswith('0') and len(s_x) > 1) or (s_y.startswith('0') and len(s_y) > 1):
                        continue
                        
                    x, y = int(s_x), int(s_y)
                    # Validar que X <= Y y omitir valores ilógicos
                    if 1 <= x <= y and y < 1000:
                        num_hoja = x
                        # Nos quedamos con el último match (suele estar al final de la hoja)
                
                if num_hoja is not None:
                    # Guardar hoja si no existe ya para evitar repetir hojas
                    if num_hoja not in paginas_unicas:
                        paginas_unicas[num_hoja] = page
                else:
                    paginas_unicas[fallback_index] = page
                    fallback_index += 1
                    
        # Añadir las páginas al escritor en orden numérico
        for index in sorted(paginas_unicas.keys()):
            writer.add_page(paginas_unicas[index])
        
        with open(destino_final, "wb") as f_out:
            writer.write(f_out)
            
        # Eliminar originales si el proceso fue exitoso
        for path in archivos_origen:
            try:
                path.unlink()
            except Exception as e_unlink:
                print(f"  -> [ADVERTENCIA] No se pudo eliminar el archivo original '{path.name}': {e_unlink}")
            
    except Exception as e:
        print(f"  -> [ERROR GRAVE] Error procesando y uniendo PDFs hacia '{destino_final.name}': {e}")


def procesar_carpeta():
    print("[INFO] Iniciando el proceso de renombrado y unión de archivos PDF...")
    carpeta = resolver_carpeta(CARPETA_URL)

    if not carpeta.exists():
        print(f"[ERROR] La carpeta no existe: {carpeta}")
        return

    if not carpeta.is_dir():
        print(f"[ERROR] La ruta no es una carpeta válida: {carpeta}")
        return

    # Crear la carpeta "Clean File" dentro de la carpeta actual
    carpeta_destino = carpeta / "Clean File"
    carpeta_destino.mkdir(exist_ok=True)
    print(f"[INFO] Se ha asegurado la existencia de la carpeta destino: '{carpeta_destino}'")

    # Buscar todos los archivos con la extensión especificada en la carpeta de origen
    # Usamos listado ordenado para procesar páginas en orden alfabetico/numerico predecible
    archivos_pdf = sorted(list(carpeta.glob(f"*{EXTENSION}")))
    
    if not archivos_pdf:
        print(f"[INFO] No se encontraron archivos '{EXTENSION}' en la ruta: {carpeta}")
        return

    print(f"[INFO] Se ha(n) encontrado {len(archivos_pdf)} archivo(s) '{EXTENSION}' para procesar.")

    archivos_sin_cambios = 0
    agrupacion_facturas = {}
    info_facturas = {}
    
    # PRIMERA PASADA: Identificar a qué factura pertenece cada PDF
    for pdf_path in archivos_pdf:
        print(f"[INFO] Leyendo archivo: '{pdf_path.name}'")
        datos = extraer_datos_factura(pdf_path)
        numero_factura = datos["numero_factura"]

        if numero_factura:
            if numero_factura not in agrupacion_facturas:
                agrupacion_facturas[numero_factura] = []
                info_facturas[numero_factura] = {
                    "shop": datos["codigo_guiones"],
                    "tvas": []
                }
            
            # Actualizar shop si no se había hallado antes
            if not info_facturas[numero_factura]["shop"] and datos["codigo_guiones"]:
                info_facturas[numero_factura]["shop"] = datos["codigo_guiones"]
                
            # Agregar TVAs encontrados (provenientes de la última hoja o fallback)
            if datos["tvas"]:
                info_facturas[numero_factura]["tvas"].extend(datos["tvas"])
            
            agrupacion_facturas[numero_factura].append(pdf_path)
            print(f"  -> Perteneciente a la factura: {numero_factura} | Código: {datos['codigo_guiones']}")
        else:
            print(f"  -> [ADVERTENCIA] No se pudo encontrar un número en '{pdf_path.name}'. Archivo omitido.")
            archivos_sin_cambios += 1
            
    # Preparar los datos a exportar a Excel recopilados de las últimas hojas
    datos_excel = []
    for num_fact, info in info_facturas.items():
        shop_val = info["shop"] if info["shop"] else "No encontrado"
        if info["tvas"]:
            for tva in info["tvas"]:
                datos_excel.append({
                    "invoice": num_fact, 
                    "shop": shop_val,
                    "porcentaje": tva["porcentaje"],
                    "monto": tva["monto"]
                })
        else:
            datos_excel.append({
                "invoice": num_fact, 
                "shop": shop_val,
                "porcentaje": "0,00",
                "monto": "0,00"
            })

    #  SEGUNDA PASADA: Unir o Mover los archivos a "Clean File"
    print("\n[INFO] Procediendo a ordenar, verificar y guardar archivos...")
    facturas_procesadas = 0

    for numero_factura, paths_lista in agrupacion_facturas.items():
        nuevo_destino = obtener_nombre_unico(carpeta_destino, numero_factura)
        
        if len(paths_lista) == 1:
            print(f"[INFO] Filtrando e indexando páginas para archivo único de la factura {numero_factura}...")
            unir_y_guardar_pdfs(paths_lista, nuevo_destino)
            print(f"[ÉXITO] Guardado en: '{nuevo_destino.name}'")
            facturas_procesadas += 1
        else:
            # Si hay más de 1 archivo, se ordenan y fusionan evitando duplicados
            print(f"[INFO] Fusionando y ordenando {len(paths_lista)} archivos para la factura {numero_factura}...")
            unir_y_guardar_pdfs(paths_lista, nuevo_destino)
            print(f"[ÉXITO] Archivos procesados y guardados en: '{nuevo_destino.name}'")
            facturas_procesadas += 1

    # TERCERA PASADA: Crear archivo Excel con los datos recolectados
    if datos_excel:
        df = pd.DataFrame(datos_excel)
        excel_path = carpeta / "Resumen_Facturas.xlsx"
        try:
            df.to_excel(excel_path, index=False)
            print(f"\n[INFO] Archivo Excel guardado exitosamente en: '{excel_path.name}'")
        except Exception as e:
            print(f"\n[ERROR] No se pudo guardar el archivo Excel: {e}")

    print("\n============================================================")
    print(f"[RESUMEN] Proceso finalizado.")
    print(f"          - Facturas procesadas exitosamente (únicas/fusionadas): {facturas_procesadas}")
    print(f"          - Archivos omitidos o con error: {archivos_sin_cambios}")
    print(f"          - Registros exportados a Excel: {len(datos_excel)}")
    print("============================================================")

if __name__ == "__main__":
    procesar_carpeta()

