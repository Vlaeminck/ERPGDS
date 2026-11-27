import os
import re
import json
import shutil
import time
import datetime
import threading
import pdfplumber
import pypdfium2 as pdfium
from PIL import Image
from config import OUTPUT_FOLDER, UNRECOGNIZED_FOLDER
import config

# ---------------------------------------------------------------------------
# Sincronización Thread-Safe de Archivos en Proceso (Prevención de Carreras)
# ---------------------------------------------------------------------------
_active_files_lock = threading.Lock()
_active_processing_files = set()

def mark_file_processing(file_path):
    if not file_path:
        return
    with _active_files_lock:
        _active_processing_files.add(os.path.abspath(file_path).lower())

def unmark_file_processing(file_path):
    if not file_path:
        return
    with _active_files_lock:
        _active_processing_files.discard(os.path.abspath(file_path).lower())

def is_file_processing(file_path):
    if not file_path:
        return False
    with _active_files_lock:
        return os.path.abspath(file_path).lower() in _active_processing_files

def safe_move_file(src, dst, max_retries=5, delay=0.4):
    """
    Mueve un archivo en Windows de manera segura, reintentando si
    algún lector o subproceso mantiene un lock temporal.
    """
    for attempt in range(max_retries):
        try:
            if not os.path.exists(src):
                raise FileNotFoundError(f"Archivo origen no encontrado: {src}")
            ensure_dir(os.path.dirname(dst))
            shutil.move(src, dst)
            return True
        except (PermissionError, OSError) as e:
            if attempt < max_retries - 1:
                time.sleep(delay)
            else:
                raise e

MONTHS_ES = {
    1: "Enero", 2: "Febrero", 3: "Marzo", 4: "Abril", 5: "Mayo", 6: "Junio",
    7: "Julio", 8: "Agosto", 9: "Septiembre", 10: "Octubre", 11: "Noviembre", 12: "Diciembre"
}

# Evitar contención de hilos OpenMP en Tesseract en Windows (acelera OCR ~2x)
os.environ.setdefault("OMP_THREAD_LIMIT", "1")

# Ruta al ejecutable de Tesseract (instalado en Windows)
TESSERACT_PATH = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

def get_tesseract():
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_PATH
    return pytesseract

def extract_text_via_ocr_image(image_path):
    """Aplica OCR a un archivo de imagen directamente."""
    img = None
    try:
        pytesseract = get_tesseract()
        img = Image.open(image_path)
        gray_img = img.convert('L')
        text = pytesseract.image_to_string(gray_img, lang='spa', config='--oem 1 --psm 6')
        return text.lower()
    except Exception as e:
        print(f"Error haciendo OCR en la imagen {image_path}: {e}", flush=True)
        log_system_error(f"OCR de imagen {image_path} falló", str(e))
        return ""
    finally:
        if img:
            img.close()

def extract_text_via_ocr_pdf(pdf_path):
    """Convierte páginas de PDF a imagen y aplica OCR."""
    text_parts = []
    doc = None
    try:
        pytesseract = get_tesseract()
        doc = pdfium.PdfDocument(pdf_path)
        for idx, page in enumerate(doc):
            # Renderizar a 200 DPI (scale=200/72) y convertir a escala de grises (1 canal)
            bitmap = page.render(scale=200/72)
            pil_img = bitmap.to_pil().convert('L')
            text = pytesseract.image_to_string(pil_img, lang='spa', config='--oem 1 --psm 6')
            text_parts.append(text)
            # Si en la primera página ya se detectó CAE (14 dígitos) o CUIT + N° de comprobante, evitar OCR en anexos
            if idx == 0 and len(doc) > 1:
                has_cae = bool(re.search(r'\b\d{14}\b', text))
                has_inv = bool(re.search(r'\b\d{4,5}[\s-]+\d{8}\b', text))
                has_cuit = bool(extract_cuits_from_text(text.lower()))
                if has_cae or (has_inv and has_cuit):
                    break
    except Exception as e:
        print(f"Error haciendo OCR en el PDF {pdf_path}: {e}", flush=True)
        log_system_error(f"OCR de PDF {pdf_path} falló", str(e))
    finally:
        if doc:
            doc.close()
    return "\n".join(text_parts).lower()

def extract_text_from_pdf(pdf_path):
    """Extrae texto directamente de la capa de texto del PDF."""
    text = ""
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                extracted = page.extract_text()
                if extracted:
                    text += extracted + "\n"
    except Exception as e:
        print(f"Error leyendo PDF {pdf_path}: {e}", flush=True)
        log_system_error(f"Extracción nativa de PDF {pdf_path} falló", str(e))
    return text.lower()

def extract_text(file_path):
    """Selecciona el método de extracción según el tipo de archivo."""
    _, ext = os.path.splitext(file_path)
    ext = ext.lower()

    if ext == '.pdf':
        # 1. Intentar extracción directa de texto
        text = extract_text_from_pdf(file_path)
        if text.strip():
            return text
        # 2. Si no hay texto, aplicar OCR al PDF renderizado
        print("PDF sin capa de texto. Aplicando OCR local (Tesseract)...", flush=True)
        return extract_text_via_ocr_pdf(file_path)
    else:
        # Es un archivo de imagen directo (.png, .jpg, etc.)
        print("Imagen detectada. Aplicando OCR local (Tesseract)...", flush=True)
        return extract_text_via_ocr_image(file_path)

# ---------------------------------------------------------------------------
# Patrones y funciones para Documentos No Fiscales / Remitos / Presupuestos
# ---------------------------------------------------------------------------

NON_FISCAL_PATTERNS = [
    # 1. Leyendas de Invalidez Fiscal (Alertas Rojas)
    r'\bdocumento\s+no\s+v[aá]lido\s+como\s+factura\b',
    r'\bcomprobante\s+no\s+v[aá]lido\s+como\s+factura\b',
    r'\bno\s+v[aá]lido\s+como\s+factura\b',
    r'\bno\s+v[aá]lido\s+como\s+comprobante\s+de\s+compra\b',
    r'\bdocumento\s+no\s+fiscal\b',
    r'\btik\s+no\s+fiscal\b',
    r'\bticket\s+no\s+fiscal\b',
    r'\bcomprobante\s+provisorio\b',
    r'\brecibo\s+provisorio\b',
    
    # 2. Documentos Comerciales No Fiscales
    r'\bpresupuesto\b',
    r'\bcotizaci[oó]n\b',
    r'\bnota\s+de\s+pedido\b',
    r'\borden\s+de\s+compra\b',
    r'\bfactura\s+proforma\b',
    r'\bproforma\b',
    r'\borden\s+de\s+trabajo\b',
    r'\borden\s+de\s+servicio\b',
    r'\bsolicitud\s+de\s+pedido\b',
    
    # 3. Documentos de Logística y Entrega Específicos
    r'\bremito\s+no\s+v[aá]lido\s+como\s+factura\b',
    r'\bremito\s+provisorio\b',
    r'\bremito\s+interno\b',
    r'\bhoja\s+de\s+ruta\b',
    r'\bgu[ií]a\s+de\s+transporte\b',
    r'\bremisi[oó]n\b',
    
    # 4. Recibos y Comprobantes Provisorios
    r'\bvale\s+de\s+caja\b',
    r'\bvale\s+de\s+mercader[ií]a\b',
    r'\bcomprobante\s+de\s+recepci[oó]n\b',
    
    # 5. Leyendas de Destino o Condición
    r'\bsin\s+valor\s+comercial\b',
    r'\buso\s+interno\b',
    r'\bpara\s+uso\s+interno\b',
    r'\bmuestra\s+sin\s+valor\b',
]

def is_non_fiscal_document(text):
    if not text:
        return False
    text_lower = text.lower()

    # ---------------------------------------------------------------------------
    # REGLA SISTÉMICA DE EXCLUSIÓN FISCAL (PRIORIDAD ABSOLUTA)
    # Si el comprobante posee elementos característicos de una Factura Fiscal de AFIP/ARCA,
    # NUNCA puede ser considerado un Remito o Documento No Fiscal.
    # ---------------------------------------------------------------------------

    # 1. Condición Fiscal (IVA Responsable Inscripto, Exento, Monotributo)
    if any(re.search(p, text_lower) for p in [
        r'\biva\s+responsable\s+inscripto\b',
        r'\bresponsable\s+inscripto\b',
        r'\bresp\.?\s*inscripto\b',
        r'\bcondici[oó]n\s+frente\s+al\s+iva\s*:\s*responsable\s+inscripto\b',
        r'\biva\s*:\s*responsable\s+inscripto\b',
        r'\biva\s+exento\b',
        r'\bresponsable\s+monotributo\b'
    ]):
        return False

    # 2. Encabezados y Tipo de Comprobante Oficial AFIP (ej. "Factura / Invoice", "Código 01/06/11", Letra fiscal + N°)
    if any(re.search(p, text_lower) for p in [
        r'\bfactura\s*/?\s*invoice\b',
        r'\bfactura\s+[abcm]\b',
        r'\btique\s+factura\b',
        r'\bc[oó]digo\s+0?1\b',   # Código 01 = Factura A
        r'\bc[oó]digo\s+0?6\b',   # Código 06 = Factura B
        r'\bc[oó]digo\s+11\b',   # Código 11 = Factura C
        r'\bc[oó]digo\s+51\b',   # Código 51 = Factura M
        r'\bc[oó]d\.?\s*0?[16]|11|51\b',
        r'\b[abcm]\s*-\s*0*\d{1,5}\s*-\s*\d{8}\b'
    ]):
        return False

    # 3. Código CAE / CAEA Oficial de AFIP/ARCA
    if re.search(r'\bc\.?a\.?e\.?\s*[:\s#]*\d{14}\b', text_lower) or re.search(r'\bc[oó]d(?:igo)?\s+de\s+autorizaci[oó]n\s*[:\s#]*\d{14}\b', text_lower):
        return False

    # 4. Desglose de Impuestos (Importe Neto Gravado, IVA 21%, Importe Total)
    if re.search(r'\bneto\s+gravado\b', text_lower) and (re.search(r'\biva\s+21%\b', text_lower) or re.search(r'\bimporte\s*total\b', text_lower)):
        return False

    # ---------------------------------------------------------------------------
    # EVALUACIÓN DE PATRONES NO FISCALES (Solo si NO es una Factura Fiscal)
    # ---------------------------------------------------------------------------
    for pattern in NON_FISCAL_PATTERNS:
        if re.search(pattern, text_lower):
            return True

    return False

def move_to_remitos(file_path, supplier_name, new_filename):
    from config import REMITOS_FOLDER
    today = datetime.date.today()
    year = str(today.year)
    month_name = MONTHS_ES[today.month]

    remito_dir = os.path.join(REMITOS_FOLDER, year, month_name, supplier_name)
    ensure_dir(remito_dir)

    unique_filename = generate_unique_filename(remito_dir, new_filename)
    dest_path = os.path.join(remito_dir, unique_filename)

    try:
        shutil.move(file_path, dest_path)
        print(f"  [REMITO] Documento no fiscal/remito movido a: {dest_path}", flush=True)
        # Assuming log_scan_time exists and works, check its definition.
        # log_scan_time(file_path, dest_path, "Remito / Documento No Fiscal", unique_filename)
    except Exception as e:
        print(f"Error moviendo remito: {e}", flush=True)

# ---------------------------------------------------------------------------
# Motor de matching: CUIT primero, keywords como fallback
# ---------------------------------------------------------------------------

def extract_cuits_from_text(text):
    """
    Extrae todos los CUITs encontrados en el texto, tolerando guiones con posibles espacios intermedios,
    puntos, y prefijos ruidosos de OCR (como 'n2', 'no', 'cuit', etc.).
    Soporta formato con guiones (ej. 30 - 70721038 - 5, n230-53785301-4) y sin guiones (30707210385).
    Devuelve lista de strings de 11 dígitos, en orden de aparición.
    """
    found = []
    seen = set()

    # 1. Formato con guiones tolerante a prefijos pegados (ej. n230-53785301-4)
    for m in re.finditer(r'(?:^|[^\d])(20|23|24|27|30|33|34)\s*[-.\s]*\s*(\d{8})\s*[-.\s]*\s*(\d)\b', text):
        digits = m.group(1) + m.group(2) + m.group(3)
        if digits not in seen:
            found.append(digits)
            seen.add(digits)

    # 2. Formato con guiones estándar general: XX - XXXXXXXX - X
    for m in re.finditer(r'\b(\d{2})\s*-\s*(\d{8})\s*-\s*(\d)\b', text):
        digits = m.group(1) + m.group(2) + m.group(3)
        if digits not in seen:
            found.append(digits)
            seen.add(digits)

    # 3. Formato sin guiones: 11 dígitos con prefijo válido de CUIT argentino
    for m in re.finditer(r'\b((?:20|23|24|27|30|33|34)\d{9})\b', text):
        digits = m.group(1)
        if digits not in seen:
            found.append(digits)
            seen.add(digits)

    try:
        from config import MY_CUIT
        my_cuit_digits = re.sub(r'\D', '', MY_CUIT) if MY_CUIT else ""
        if my_cuit_digits:
            found = [c for c in found if c != my_cuit_digits]
    except Exception:
        pass
        
    return found

def load_arca_csvs():
    """
    Construye índices de compras ARCA consultando primero la base de datos SQLite
    (Única Fuente de Verdad) y suplementando con archivos CSV de la carpeta CSV ARCA si existen.
    """
    cae_index = {}
    arca_cuit_index = {}
    arca_invoice_index = {}
    arca_cuit_invoices = {}

    # 1. Cargar desde la base de datos SQLite (control_interno.db)
    try:
        from config import REGISTROS_FOLDER
        db_path = os.path.join(REGISTROS_FOLDER, "control_interno.db")
        if os.path.exists(db_path):
            import sqlite3
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()
            cur.execute("""
                SELECT id, fecha_emision, punto_venta, nro_comprobante, nro_doc_emisor, 
                       denominacion_emisor, imp_total, cae, factura_recibida 
                FROM arca_compras_csv
            """)
            for row in cur.fetchall():
                cuit = re.sub(r'\D', '', str(row['nro_doc_emisor'] or ''))
                name = str(row['denominacion_emisor'] or '').strip()
                cae = str(row['cae'] or '').strip()
                pv = str(row['punto_venta'] or '').strip()
                num = str(row['nro_comprobante'] or '').strip()
                total = row['imp_total']
                date_val = str(row['fecha_emision'] or '').strip()

                info_dict = {
                    "id": row['id'],
                    "cuit": cuit,
                    "name": name,
                    "pv": pv,
                    "num": num,
                    "total": total,
                    "date": date_val,
                    "cae": cae,
                    "recibida": row['factura_recibida']
                }

                if cae and len(cae) >= 10:
                    if cae not in cae_index:
                        cae_index[cae] = []
                    cae_index[cae].append(info_dict)
                if cuit and name:
                    arca_cuit_index[cuit] = name
                if cuit:
                    if cuit not in arca_cuit_invoices:
                        arca_cuit_invoices[cuit] = []
                    arca_cuit_invoices[cuit].append(info_dict)
                if pv and num:
                    try:
                        inv_key = f"{int(pv)}-{int(num)}"
                        arca_invoice_index[inv_key] = info_dict
                    except Exception:
                        pass
            conn.close()
    except Exception as e_db:
        print(f"Aviso al cargar arca desde DB en processor: {e_db}", flush=True)

    # 2. Suplementar desde archivos CSV si existen comprobantes no sincronizados en DB
    from config import BASE_DIR
    csv_folder = os.path.join(BASE_DIR, "CSV ARCA")
    if os.path.exists(csv_folder):
        import csv
        import io

        csv_files = [os.path.join(csv_folder, f) for f in os.listdir(csv_folder) if f.lower().endswith('.csv')]
        for file_path in csv_files:
            try:
                content = None
                encodings = ['utf-8', 'latin-1', 'cp1252', 'utf-8-sig']
                for encoding in encodings:
                    try:
                        with open(file_path, mode='r', encoding=encoding) as f:
                            content = f.read()
                        break
                    except UnicodeDecodeError:
                        continue
                
                if content is None:
                    continue

                reader = csv.reader(io.StringIO(content), delimiter=';')
                rows = list(reader)
                if not rows:
                    continue

                header = [col.strip().replace('"', '') for col in rows[0]]
                try:
                    cuit_idx = header.index("Nro. Doc. Emisor")
                    name_idx = header.index("Denominación Emisor")
                    cae_idx = header.index("Cód. Autorización")
                    pv_idx = header.index("Punto de Venta")
                    num_idx = header.index("Número Desde")
                    total_idx = header.index("Imp. Total")
                    date_idx = header.index("Fecha de Emisión")
                except ValueError:
                    cuit_idx = 7
                    name_idx = 8
                    cae_idx = 5
                    pv_idx = 2
                    num_idx = 3
                    total_idx = 29
                    date_idx = 0

                for row in rows[1:]:
                    if len(row) <= max(cuit_idx, name_idx, cae_idx, pv_idx, num_idx, total_idx, date_idx):
                        continue
                    
                    cuit = re.sub(r'\D', '', row[cuit_idx].strip().replace('"', ''))
                    name = row[name_idx].strip().replace('"', '')
                    cae = row[cae_idx].strip().replace('"', '')
                    pv = row[pv_idx].strip().replace('"', '')
                    num = row[num_idx].strip().replace('"', '')
                    total = row[total_idx].strip().replace('"', '')
                    date_val = row[date_idx].strip().replace('"', '') if len(row) > date_idx else None

                    info_dict = {
                        "cuit": cuit,
                        "name": name,
                        "pv": pv,
                        "num": num,
                        "total": total,
                        "date": date_val,
                        "cae": cae
                    }

                    if cae:
                        if cae not in cae_index:
                            cae_index[cae] = []
                        cae_index[cae].append(info_dict)
                    if cuit and name and cuit not in arca_cuit_index:
                        arca_cuit_index[cuit] = name
                    if cuit:
                        if cuit not in arca_cuit_invoices:
                            arca_cuit_invoices[cuit] = []
                        arca_cuit_invoices[cuit].append(info_dict)
                    if pv and num:
                        try:
                            inv_key = f"{int(pv)}-{int(num)}"
                            if inv_key not in arca_invoice_index:
                                arca_invoice_index[inv_key] = info_dict
                        except Exception:
                            pass
            except Exception as e:
                print(f"Error procesando CSV {os.path.basename(file_path)}: {e}", flush=True)

    return cae_index, arca_cuit_index, arca_invoice_index, arca_cuit_invoices

def normalize_string(s):
    """Normaliza un texto para comparaciones de keywords robustas."""
    s = s.lower()
    s = re.sub(r'[^\w\s]', ' ', s)
    s = re.sub(r'\s+', ' ', s)
    return s.strip()

def build_cuit_to_supplier_map():
    """
    Construye un mapa {cuit_digits: supplier_name} consultando:
    1. La tabla proveedores en SQLite (400+ proveedores oficiales).
    2. Los keywords configurados en suppliers.json.
    3. Los CSVs de ARCA cruzando denominación con proveedores.
    """
    cuit_map = {}

    # 1. Cargar desde la tabla proveedores de SQLite
    try:
        from config import REGISTROS_FOLDER
        db_path = os.path.join(REGISTROS_FOLDER, "control_interno.db")
        if os.path.exists(db_path):
            import sqlite3
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()
            cur.execute("SELECT nombre, cuit, keywords FROM proveedores")
            for row in cur.fetchall():
                name = str(row['nombre'] or '').strip()
                cuit = re.sub(r'\D', '', str(row['cuit'] or ''))
                if len(cuit) == 11 and name:
                    cuit_map[cuit] = name
                kw_raw = row['keywords']
                if kw_raw:
                    try:
                        kws = json.loads(kw_raw) if isinstance(kw_raw, str) else kw_raw
                        for kw in kws:
                            d = re.sub(r'\D', '', str(kw))
                            if len(d) == 11 and d not in cuit_map:
                                cuit_map[d] = name
                    except Exception:
                        pass
            conn.close()
    except Exception as e_db:
        print(f"Aviso al cargar proveedores desde DB en processor: {e_db}", flush=True)

    # 2. Cargar CUITs declarados explícitamente en config.SUPPLIERS
    for supplier_name, data in config.SUPPLIERS.items():
        for kw in data.get("keywords", []):
            digits = re.sub(r'\D', '', kw)
            if len(digits) == 11 and digits not in cuit_map:
                cuit_map[digits] = supplier_name

    # 3. Cruzar con nombres de proveedores existentes
    kw_to_supplier = {}
    for supplier_name, data in config.SUPPLIERS.items():
        kw_to_supplier[normalize_string(supplier_name)] = supplier_name
        for kw in data.get("keywords", []):
            kw_norm = normalize_string(kw)
            if not kw_norm.isdigit():
                kw_to_supplier[kw_norm] = supplier_name
                
    checked_csv_cuits = set()
    from config import BASE_DIR
    csv_folder = os.path.join(BASE_DIR, "CSV ARCA")
    if os.path.exists(csv_folder):
        import csv
        import io
        csv_files = [os.path.join(csv_folder, f) for f in os.listdir(csv_folder) if f.lower().endswith('.csv')]
        for file_path in csv_files:
            try:
                content = None
                encodings = ['utf-8', 'latin-1', 'cp1252', 'utf-8-sig']
                for encoding in encodings:
                    try:
                        with open(file_path, mode='r', encoding=encoding) as f:
                            content = f.read()
                        break
                    except UnicodeDecodeError:
                        continue
                if content is None:
                    continue
                
                reader = csv.reader(io.StringIO(content), delimiter=';')
                rows = list(reader)
                if len(rows) < 2:
                    continue
                
                header = [col.strip().replace('"', '') for col in rows[0]]
                try:
                    cuit_idx = header.index("Nro. Doc. Emisor")
                    name_idx = header.index("Denominación Emisor")
                except ValueError:
                    cuit_idx = 7
                    name_idx = 8
                    
                for row in rows[1:]:
                    if len(row) <= max(cuit_idx, name_idx):
                        continue
                    cuit = re.sub(r'\D', '', row[cuit_idx].strip().replace('"', ''))
                    if len(cuit) != 11 or cuit in cuit_map or cuit in checked_csv_cuits:
                        continue
                    checked_csv_cuits.add(cuit)
                    name = row[name_idx].strip().replace('"', '')
                    
                    if True:
                        name_norm = normalize_string(name)
                        if name_norm in kw_to_supplier:
                            cuit_map[cuit] = kw_to_supplier[name_norm]
                        else:
                            for kw_norm, supplier_name in kw_to_supplier.items():
                                if len(name_norm) > 4 and (name_norm in kw_norm or kw_norm in name_norm):
                                    cuit_map[cuit] = supplier_name
                                    break
            except Exception as e:
                pass
                
    return cuit_map

# Índices globales construidos al importar
_CUIT_INDEX = build_cuit_to_supplier_map()
_CAE_INDEX, _ARCA_CUIT_INDEX, _ARCA_INVOICE_INDEX, _ARCA_CUIT_INVOICES = load_arca_csvs()

def reload_indices():
    """Recarga todos los índices en memoria desde la base de datos."""
    global _CUIT_INDEX, _CAE_INDEX, _ARCA_CUIT_INDEX, _ARCA_INVOICE_INDEX, _ARCA_CUIT_INVOICES
    _CUIT_INDEX = build_cuit_to_supplier_map()
    _CAE_INDEX, _ARCA_CUIT_INDEX, _ARCA_INVOICE_INDEX, _ARCA_CUIT_INVOICES = load_arca_csvs()

def find_supplier(text):
    """
    Identifica el proveedor con la siguiente prioridad:
      1. CAE encontrado en el texto y coincidente en ARCA CSV
      2. CUIT encontrado en el texto  →  match exacto e inequívoco
      3. Keywords del diccionario     →  smart match (mayor longitud de keyword coincidente)
    Devuelve (supplier_name, match_method, csv_info) o (None, None, None).
    """
    # Normalizar el texto completo de la factura para matching de keywords
    normalized_text = normalize_string(text)

    # --- Tier 1: matching por CAE / CAEA ---
    # Un CAE/CAEA es un número de 14 dígitos en las facturas electrónicas argentinas
    caes_in_text = re.findall(r'\b\d{14}\b', text)
    for cae in caes_in_text:
        if cae in _CAE_INDEX:
            invoices_for_cae = _CAE_INDEX[cae]
            csv_info = None
            if len(invoices_for_cae) == 1:
                csv_info = invoices_for_cae[0]
            else:
                # Es un CAEA quincenal con múltiples facturas
                # Buscar si el número de comprobante coincide con alguna factura específica
                for inv in invoices_for_cae:
                    num_str = str(inv.get('num', ''))
                    if num_str and (num_str in text or f"{int(inv['pv']):04d}-{int(inv['num']):08d}" in text or f"{int(inv['pv']):05d}-{int(inv['num']):08d}" in text):
                        csv_info = inv
                        break
                if not csv_info:
                    csv_info = invoices_for_cae[0]

            cuit = csv_info["cuit"]
            if cuit in _CUIT_INDEX:
                supplier = _CUIT_INDEX[cuit]
                print(f"  [OK] Proveedor identificado por CAE/CAEA {cae} de ARCA: {supplier}", flush=True)
                return supplier, "CAE", csv_info

    # --- Tier 2: matching por CUIT ---
    cuits_in_text = extract_cuits_from_text(text)
    for cuit in cuits_in_text:
        if cuit in _CUIT_INDEX:
            supplier = _CUIT_INDEX[cuit]
            cuit_fmt = f"{cuit[:2]}-{cuit[2:10]}-{cuit[10]}"
            print(f"  [OK] Proveedor identificado por CUIT {cuit_fmt}: {supplier}", flush=True)
            return supplier, "CUIT", None

    # --- Tier 2.5: matching por Comprobante en ARCA (Punto de Venta + Número) ---
    # Si el CUIT no pudo ser leído por OCR, comprobamos si el número de comprobante
    # existe en los registros oficiales de ARCA Compras antes de recurrir a keywords.
    if _ARCA_INVOICE_INDEX:
        # Buscar números tipo 01030-00286035, 1030-286035, 0002-00001618
        inv_matches = re.findall(r'\b(\d{4,5})[\s-]+(\d{6,8})\b', text)
        for pv_c, num_c in inv_matches:
            try:
                inv_k = f"{int(pv_c)}-{int(num_c)}"
                if inv_k in _ARCA_INVOICE_INDEX:
                    arca_doc = _ARCA_INVOICE_INDEX[inv_k]
                    arca_cuit = arca_doc.get("cuit")
                    if arca_cuit and arca_cuit in _CUIT_INDEX:
                        supplier = _CUIT_INDEX[arca_cuit]
                        print(f"  [OK] Proveedor identificado por Comprobante Oficial ARCA {pv_c}-{num_c}: {supplier} (CUIT {arca_cuit})", flush=True)
                        return supplier, "ARCA_COMPROBANTE", arca_doc
            except Exception:
                pass

    # --- Tier 3: matching por keywords (smart match seleccionando la coincidencia más larga) ---
    best_supplier = None
    longest_keyword_len = 0
    matched_keyword = ""

    banned_generic = {
        'banco', 'buenos aires', 'la provincia', 'provincia', 'argentina', 
        'capital federal', 'comercial', 'transferencia', 'original', 'factura', 
        'total', 'iva', 'gastro market', 'gastro market s.r.l.', 'gastro market srl', 
        'gastro', 'paysandu', 'paysandu 958', 'ituzaingo'
    }
    try:
        from config import MY_CUIT
        if MY_CUIT:
            banned_generic.add(MY_CUIT)
            if len(MY_CUIT) == 11:
                banned_generic.add(f"{MY_CUIT[:2]}-{MY_CUIT[2:10]}-{MY_CUIT[10]}")
    except Exception:
        pass

    for supplier_name, data in config.SUPPLIERS.items():
        for kw in data.get("keywords", []):
            kw_normalized = normalize_string(kw)
            # Evitar que los CUITs o números interfieran en el matching textual
            if kw_normalized.isdigit() or re.match(r'^\d{2}\s\d{8}\s\d$', kw_normalized):
                continue
            if kw_normalized in banned_generic:
                continue
            # Descartar cualquier keyword que mencione al comprador (Gastro Market / Paysandú / Ituzaingó)
            if any(b in kw_normalized for b in ['gastro market', 'paysandu', 'ituzaingo']):
                continue
            if len(kw_normalized) < 4:
                continue
            
            # Para palabras de hasta 6 caracteres, requerir coincidencia como palabra completa con delimitador \b
            if len(kw_normalized) <= 6:
                if not re.search(r'\b' + re.escape(kw_normalized) + r'\b', normalized_text):
                    continue
            else:
                if kw_normalized not in normalized_text:
                    continue

            if len(kw_normalized) > longest_keyword_len:
                longest_keyword_len = len(kw_normalized)
                best_supplier = supplier_name
                matched_keyword = kw_normalized

    if best_supplier:
        print(f"  [OK] Proveedor identificado por keyword mas larga '{matched_keyword}' (largo={longest_keyword_len}): {best_supplier}", flush=True)
        return best_supplier, "keyword", None

    return None, None, None

def validate_invoice_date(date_obj):
    """
    Valida que la fecha de emisión de una factura sea válida:
    - No puede ser posterior a la fecha del día de hoy.
    - No puede ser de un año futuro (mayor al año actual).
    - No puede ser de un año lejano o irrazonable (menor a current_year - 5, p. ej. 2002).
    Acepta facturas legítimas de los últimos años (current_year - 5 hasta la fecha actual).
    """
    if not date_obj:
        return None
    today = datetime.date.today()
    current_year = today.year
    min_year = current_year - 5
    
    if isinstance(date_obj, datetime.date):
        if min_year <= date_obj.year <= current_year and date_obj <= today:
            return date_obj
    return None

def parse_valid_date(day_str, month_str, year_str):
    try:
        day = int(day_str)
        month = int(month_str)
        year = int(year_str)
        
        if year < 100:
            # Asumir siglo 21 (20XX) para años de 2 dígitos
            year += 2000
            
        if 1 <= month <= 12 and 1 <= day <= 31:
            candidate = datetime.date(year, month, day)
            return validate_invoice_date(candidate)
    except Exception:
        pass
    return None

def extract_date_from_text(text):
    """
    Intenta extraer la fecha de emisión del comprobante a partir del texto.
    Busca patrones de fechas y prioriza aquellas asociadas a palabras clave de fecha de emisión.
    Si no encuentra ninguna con palabras clave, devuelve la primera fecha válida del texto.
    """
    text_lower = text.lower()
    
    # 1. Buscar fechas explícitas asociadas a "fecha de emisión", "fecha", "emision", etc.
    keywords_patterns = [
        r'(?:fecha\s+de\s+emisión|fecha\s+de\s+emision|fecha\s+emisión|fecha\s+emision|f\.\s*emisión|f\.\s*emision|fecha\s+de\s+vto|fecha\s+vto|f\.\s*vto|f\.vto|vencimiento|vto\.|vto|fecha|fech|feha|feca|fea|fecna)\b.*?(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})',
        r'\b(?:emisión|emision)\b.*?(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})'
    ]
    
    for pattern in keywords_patterns:
        matches = re.finditer(pattern, text_lower, re.DOTALL)
        for m in matches:
            d, month, y = m.group(1), m.group(2), m.group(3)
            parsed_date = parse_valid_date(d, month, y)
            if parsed_date:
                return parsed_date

    # 2. Buscar cualquier fecha en formato DD/MM/AAAA o DD/MM/AA o YYYY-MM-DD
    general_patterns = [
        r'\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b',
        r'\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{2})\b',
        r'\b(\d{4})[/.-](\d{1,2})[/.-](\d{1,2})\b'
    ]
    
    for pattern in general_patterns:
        matches = re.finditer(pattern, text_lower)
        for m in matches:
            if pattern == r'\b(\d{4})[/.-](\d{1,2})[/.-](\d{1,2})\b':
                y, month, d = m.group(1), m.group(2), m.group(3)
            else:
                d, month, y = m.group(1), m.group(2), m.group(3)
            parsed_date = parse_valid_date(d, month, y)
            if parsed_date:
                return parsed_date
                
    return None

def extract_invoice_number_from_text(text, supplier_found=None, csv_info=None):
    """
    Extrae de forma robusta el número de factura/comprobante a partir del texto del documento,
    soportando puntos de venta de 4 o 5 dígitos, separadores por espacio o guion, y validando
    cruzadamente con los comprobantes de ARCA si están disponibles.
    Devuelve (invoice_number_str, updated_csv_info).
    """
    # 1. Si ya tenemos csv_info (por CAE), formatear directamente respetando padding
    if csv_info and csv_info.get('pv') and csv_info.get('num'):
        try:
            pv_i = int(csv_info['pv'])
            num_i = int(csv_info['num'])
            pv_len = len(str(csv_info.get('pv', '4')).strip())
            pv_fmt = f"{pv_i:05d}" if pv_len == 5 or pv_i > 9999 else f"{pv_i:04d}"
            return f"{pv_fmt}-{num_i:08d}", csv_info
        except Exception:
            pass

    data = config.SUPPLIERS.get(supplier_found, {}) if supplier_found else {}
    custom_regex = data.get("invoice_regex")

    # 2. FASE CONTEXTUAL: Buscar números precedidos por encabezados fiscales o sistemas SAP/B2B
    contextual_patterns = [
        # Prefijos ERP/SAP comunes: ZFVA FACTURA A N* 06744 00001702, ZB2B FACTURA A N*06744 00001503
        r'(?:(?:\b(?:zfva|zb2b)\s+)?(?:factura|tique\s+factura|fact|tique|comprobante|recibo|nota\s+de\s+d[eé]bito|nota\s+de\s+cr[eé]dito)\s*[abcm]?\s*(?:n[°*ºo\.]*|nro\.?|n[uú]mero)?\s*[:\s]*(\d{4,5})[\s-]+(\d{8}))',
        # Encabezado genérico N° / Nro / Número:
        r'\b(?:n[°*ºo]|nro\.?|n[uú]mero)\s*[:\s]*(\d{4,5})[\s-]+(\d{8})\b',
        # Punto de venta y comprobante rotulados por separado:
        r'(?:punto\s+de\s+venta|pto\.?\s*vta\.?)\s*[:\s]*(\d{1,5})\s*(?:comp\.?\s*nro\.?|comprobante|nro\.?|n[uú]mero)?\s*[:\s]*(\d{1,8})'
    ]

    for pat in contextual_patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            pv_str, num_str = m.group(1), m.group(2)
            try:
                pv_i = int(pv_str)
                num_i = int(num_str)
                inv_key = f"{pv_i}-{num_i}"
                if inv_key in _ARCA_INVOICE_INDEX:
                    arca_info = _ARCA_INVOICE_INDEX[inv_key]
                    pv_len = len(str(arca_info.get('pv', '4')).strip())
                    pv_fmt = f"{pv_i:05d}" if (len(pv_str) == 5 or pv_len == 5 or pv_i > 9999) else f"{pv_i:04d}"
                    print(f"  [OK] Numero contextual {pv_fmt}-{num_i:08d} validado con ARCA CSV", flush=True)
                    return f"{pv_fmt}-{num_i:08d}", arca_info
                
                pv_fmt = f"{pv_i:05d}" if len(pv_str) == 5 or pv_i > 9999 else f"{pv_i:04d}"
                return f"{pv_fmt}-{num_i:08d}", csv_info
            except Exception:
                pass

    # 3. FASE REGEX ESPECÍFICO DEL PROVEEDOR (si está configurado en suppliers.json)
    if custom_regex:
        m_custom = re.search(custom_regex, text, re.IGNORECASE)
        if m_custom:
            groups = [g for g in m_custom.groups() if g is not None]
            if len(groups) >= 2:
                pv_str, num_str = groups[0], groups[1]
                try:
                    pv_i, num_i = int(pv_str), int(num_str)
                    inv_key = f"{pv_i}-{num_i}"
                    if inv_key in _ARCA_INVOICE_INDEX:
                        arca_info = _ARCA_INVOICE_INDEX[inv_key]
                        pv_len = len(str(arca_info.get('pv', '4')).strip())
                        pv_fmt = f"{pv_i:05d}" if (len(pv_str) == 5 or pv_len == 5 or pv_i > 9999) else f"{pv_i:04d}"
                        return f"{pv_fmt}-{num_i:08d}", arca_info
                    pv_fmt = f"{pv_i:05d}" if len(pv_str) == 5 or pv_i > 9999 else f"{pv_i:04d}"
                    return f"{pv_fmt}-{num_i:08d}", csv_info
                except Exception:
                    pass
            elif len(groups) == 1:
                m_sub = re.search(r'(\d{4,5})[\s-]+(\d{8})', groups[0])
                if m_sub:
                    pv_str, num_str = m_sub.group(1), m_sub.group(2)
                    pv_i, num_i = int(pv_str), int(num_str)
                    inv_key = f"{pv_i}-{num_i}"
                    if inv_key in _ARCA_INVOICE_INDEX:
                        arca_info = _ARCA_INVOICE_INDEX[inv_key]
                        pv_len = len(str(arca_info.get('pv', '4')).strip())
                        pv_fmt = f"{pv_i:05d}" if (len(pv_str) == 5 or pv_len == 5 or pv_i > 9999) else f"{pv_i:04d}"
                        return f"{pv_fmt}-{num_i:08d}", arca_info
                    pv_fmt = f"{pv_i:05d}" if len(pv_str) == 5 or pv_i > 9999 else f"{pv_i:04d}"
                    return f"{pv_fmt}-{num_i:08d}", csv_info

    # 4. FASE CRUCE DIRECTO CON ARCA PARA EL PROVEEDOR
    if supplier_found and _ARCA_CUIT_INVOICES:
        sup_cuits = []
        for kw in data.get("keywords", []):
            d = re.sub(r'\D', '', kw)
            if len(d) == 11:
                sup_cuits.append(d)
        
        for c in sup_cuits:
            invoices_arca = _ARCA_CUIT_INVOICES.get(c, [])
            for inv in invoices_arca:
                num_int = int(inv['num'])
                num_8d = f"{num_int:08d}"
                # Comprobar si el número de 8 dígitos figura en el texto
                if num_8d in text:
                    pv_int = int(inv['pv'])
                    pv_len = len(str(inv.get('pv', '4')).strip())
                    # Si en el texto se detecta el PV de 5 dígitos (ej 06744), usar 5 dígitos
                    pv_5d = f"{pv_int:05d}"
                    has_5d = pv_5d in text or pv_len == 5 or pv_int > 9999
                    pv_fmt = pv_5d if has_5d else f"{pv_int:04d}"
                    print(f"  [OK] Factura {pv_fmt}-{num_8d} identificada por coincidencia cruzada con ARCA CSV", flush=True)
                    return f"{pv_fmt}-{num_8d}", inv

    # 5. FASE PATRÓN ESTÁNDAR CON DELIMITADOR DE PALABRA ESTRICTO \b
    candidates = re.findall(r'\b(\d{4,5})[\s-]+(\d{8})\b', text)
    if candidates:
        for pv_str, num_str in candidates:
            pv_i, num_i = int(pv_str), int(num_str)
            inv_key = f"{pv_i}-{num_i}"
            if inv_key in _ARCA_INVOICE_INDEX:
                arca_info = _ARCA_INVOICE_INDEX[inv_key]
                pv_len = len(str(arca_info.get('pv', '4')).strip())
                pv_fmt = f"{pv_i:05d}" if (len(pv_str) == 5 or pv_len == 5 or pv_i > 9999) else f"{pv_i:04d}"
                return f"{pv_fmt}-{num_i:08d}", arca_info
                
        pv_str, num_str = candidates[0]
        pv_i, num_i = int(pv_str), int(num_str)
        pv_fmt = f"{pv_i:05d}" if len(pv_str) == 5 or pv_i > 9999 else f"{pv_i:04d}"
        return f"{pv_fmt}-{num_i:08d}", csv_info

    return None, csv_info

def _update_in_memory_supplier(supplier_name, supplier_data, cuit=None):
    """Actualiza en memoria (<1ms) los índices de proveedores y CUIT sin re-parsear todos los CSV de ARCA."""
    global _CUIT_INDEX
    import config
    config.SUPPLIERS[supplier_name] = supplier_data
    if cuit:
        d = re.sub(r'\D', '', str(cuit))
        if len(d) == 11:
            _CUIT_INDEX[d] = supplier_name
    for kw in supplier_data.get("keywords", []):
        d = re.sub(r'\D', '', str(kw))
        if len(d) == 11:
            _CUIT_INDEX[d] = supplier_name

def learn_from_invoice(supplier_name, filename="", invoice_formatted=None, text="", cuit=None):
    """
    Auto-aprendizaje continuo del OCR:
    Cada identificación exitosa de factura retroalimenta y enriquece la base de conocimiento
    de proveedores en suppliers.json y en la base de datos SQLite para perfeccionar futuros escaneos.
    """
    if not supplier_name or supplier_name in ("Desconocido", "Proveedor Rescatado", "Remito / Documento No Fiscal", "Duplicada", "Error / No Reconocido"):
        return

    try:
        from config import SUPPLIERS_FILE
        import json, re

        suppliers = {}
        if os.path.exists(SUPPLIERS_FILE):
            with open(SUPPLIERS_FILE, 'r', encoding='utf-8') as f:
                suppliers = json.load(f)

        target_key = None
        for s_name in suppliers:
            if s_name.lower().strip() == supplier_name.lower().strip():
                target_key = s_name
                break

        if not target_key:
            return

        current_kws = list(suppliers[target_key].get("keywords", []))
        new_kws = []

        # 1. Aprender CUIT si vino en los datos
        if cuit:
            cuit_clean = re.sub(r'\D', '', str(cuit))
            if len(cuit_clean) == 11:
                cuit_fmt = f"{cuit_clean[:2]}-{cuit_clean[2:10]}-{cuit_clean[10]}"
                if cuit_clean not in current_kws:
                    new_kws.append(cuit_clean)
                if cuit_fmt not in current_kws:
                    new_kws.append(cuit_fmt)

        # 2. Aprender términos distintivos observados en el documento
        if text:
            norm_doc = normalize_string(text)
            # Buscar si partes de la razón social o marcas clave están en el documento
            parts = [p for p in normalize_string(target_key).split() if len(p) >= 4 and p not in {'sociedad', 'anonima', 'responsable', 'inscripto', 'grupo', 'comercial', 'buenos', 'aires', 'banco'}]
            for p in parts:
                if re.search(r'\b' + re.escape(p) + r'\b', norm_doc) and p not in current_kws and p not in new_kws:
                    new_kws.append(p)

        if new_kws:
            current_kws.extend(new_kws)
            current_kws = list(dict.fromkeys(current_kws))
            buyer_banned = {'gastro market', 'paysandu', 'ituzaingo', 'gastro'}
            current_kws = [k for k in current_kws if not any(b in k for b in buyer_banned) and k != '30714817767' and k != '30-71481776-7']
            suppliers[target_key]["keywords"] = current_kws
            with open(SUPPLIERS_FILE, 'w', encoding='utf-8') as f:
                json.dump(suppliers, f, indent=4, ensure_ascii=False)

            try:
                import db_manager
                cuit_db = cuit or ''
                db_manager.save_supplier(target_key, keywords=current_kws, cuit=str(cuit_db))
            except Exception:
                pass

            print(f"  [AUTO-APRENDIZAJE OCR] Huellas enriquecidas para '{target_key}': {new_kws}", flush=True)
            _update_in_memory_supplier(target_key, suppliers[target_key], cuit=cuit)
    except Exception as e:
        print(f"Aviso en auto-aprendizaje OCR: {e}", flush=True)

def wait_for_file_ready(file_path, timeout=10):
    start_time = time.time()
    while time.time() - start_time < timeout:
        if not os.path.exists(file_path):
            return False
        try:
            # Intentar renombrar el archivo a sí mismo para verificar si está bloqueado
            os.rename(file_path, file_path)
            return True
        except OSError:
            time.sleep(0.5)
    return False

def process_invoice(file_path):
    print(f"\nProcesando: {file_path}", flush=True)

    norm_path = os.path.abspath(file_path).lower()
    with _active_files_lock:
        if norm_path in _active_processing_files:
            print(f"  [CONCURRENCIA] El archivo {os.path.basename(file_path)} ya está siendo procesado por otro hilo. Saltando ejecución duplicada.", flush=True)
            return
        _active_processing_files.add(norm_path)

    try:
        _process_invoice_internal(file_path)
    finally:
        with _active_files_lock:
            _active_processing_files.discard(norm_path)

def _process_invoice_internal(file_path):
    start_scan_ts = None
    file_name = os.path.basename(file_path)
    match_esc = re.search(r"Escáner_(\d{8}_\d{6})", file_name)
    if match_esc:
        try:
            start_scan_ts = datetime.datetime.strptime(match_esc.group(1), "%Y%m%d_%H%M%S").timestamp()
        except Exception:
            pass
    if not start_scan_ts:
        try:
            start_scan_ts = os.path.getctime(file_path)
        except Exception:
            start_scan_ts = time.time()

    is_ready = wait_for_file_ready(file_path)
    if not is_ready:
        if not os.path.exists(file_path):
            print(f"El archivo desapareció antes de poder leerlo.", flush=True)
        else:
            print(f"El archivo sigue bloqueado después de 10 segundos. Saltando.", flush=True)
        return

    _, ext = os.path.splitext(file_path)
    ext = ext.lower()

    text = extract_text(file_path)

    if is_non_fiscal_document(text):
        print("  [REMITO] Documento detectado como Remito / Comprobante No Fiscal.", flush=True)
        supplier, _, _ = find_supplier(text)
        supplier_name = supplier if supplier else "PENDIENTE"
        move_to_remitos(file_path, supplier_name, os.path.basename(file_path))
        return

    # Si no se extrajo texto o es demasiado corto (<50 caracteres), activar IA directamente
    if not text.strip() or len(text.strip()) < 50:
        print("Texto insuficiente extraído por OCR. Activando rescate con IA (Gemini)...", flush=True)
        ai_data = extract_data_via_ai(file_path)
        if ai_data and ai_data.get('es_documento_no_fiscal'):
            print("  [REMITO] Documento clasificado por IA como Remito / Comprobante No Fiscal.", flush=True)
            supplier_name = ai_data.get('supplier', 'PENDIENTE')
            move_to_remitos(file_path, supplier_name, os.path.basename(file_path))
            return

        if ai_data and ai_data.get('supplier') and ai_data.get('numero_factura'):
            supplier_found = ai_data['supplier']
            invoice_number = ai_data['numero_factura']
            invoice_date = None
            if ai_data.get('fecha_emision'):
                try:
                    p_date = datetime.datetime.strptime(ai_data['fecha_emision'], "%Y-%m-%d").date()
                    invoice_date = validate_invoice_date(p_date)
                except Exception:
                    pass
            print(f"  [OK] Rescatado por IA con texto escaso: {supplier_found} - {invoice_number}", flush=True)
            log_system_error("IA_RESCATE_EXITOSO", f"Factura {invoice_number} de {supplier_found} (Original: {file_path})")
            save_ai_supplier(supplier_found, ai_data.get('cuit'), ai_data.get('keywords_optimizadas'))
            learn_from_invoice(supplier_found, file_name, invoice_number, text, ai_data.get('cuit'))
            invoice_formatted = invoice_number.replace('-', ' - ')
            new_filename = f"{invoice_formatted} (Rescatado IA){ext}"
            move_to_processed(
                file_path, supplier_found, new_filename, invoice_date, invoice_formatted,
                text=text, cuit=ai_data.get('cuit'), cae=ai_data.get('cae'), total=ai_data.get('total', 0)
            )
            return
        else:
            context_err = {
                "ocr_len": len(text),
                "ocr_snippet": text[:300],
                "ai_attempted": True,
                "ai_result": str(ai_data) if ai_data else "Sin respuesta"
            }
            log_error_to_file(file_path, "SIN TEXTO / ILEGIBLE", "No se pudo extraer texto legible ni rescatar información con IA.", context=context_err)
            move_to_unrecognized(file_path, f"Desconocido-sin-texto{ext}")
            return

    print(f"--- Texto detectado (primeros 200 caracteres) ---\n{text[:200]}...", flush=True)

    supplier_found, match_method, csv_info = find_supplier(text)
    invoice_number = None

    if supplier_found:
        invoice_number, csv_info = extract_invoice_number_from_text(text, supplier_found, csv_info)
        if invoice_number:
            print(f"  [OK] Numero de comprobante extraido: {invoice_number}", flush=True)

    # Si falta el proveedor O falta el número de factura: no dejar pasar al error, intervenir con IA
    if not supplier_found or not invoice_number:
        print(f"  [INFO] Identificación incompleta (Proveedor: '{supplier_found}', Nro: '{invoice_number}'). Activando rescate con IA (Gemini)...", flush=True)
        ai_data = extract_data_via_ai(file_path)
        if ai_data and ai_data.get('supplier') and ai_data.get('numero_factura'):
            supplier_found = ai_data['supplier']
            invoice_number = ai_data['numero_factura']
            cuit_hint = ai_data.get('cuit')
            cae_hint = ai_data.get('cae')
            total_hint = ai_data.get('total', 0)
            invoice_date = None
            if ai_data.get('fecha_emision'):
                try:
                    p_date = datetime.datetime.strptime(ai_data['fecha_emision'], "%Y-%m-%d").date()
                    invoice_date = validate_invoice_date(p_date)
                except Exception:
                    pass
            print(f"  [OK] ¡Rescate exitoso por IA!: {supplier_found} - {invoice_number}", flush=True)
            log_system_error("IA_RESCATE_EXITOSO", f"Factura {invoice_number} de {supplier_found} (Original: {file_path})")
            save_ai_supplier(supplier_found, cuit_hint, ai_data.get('keywords_optimizadas'))
            learn_from_invoice(supplier_found, file_name, invoice_number, text, cuit_hint)
            invoice_formatted = invoice_number.replace('-', ' - ')
            new_filename = f"{invoice_formatted} (Rescatado IA){ext}"
            move_to_processed(
                file_path, supplier_found, new_filename, invoice_date, invoice_formatted,
                text=text, cuit=cuit_hint, cae=cae_hint, total=total_hint
            )
            return

    # Si tenemos ambos datos (ya sea por OCR local o resueltos)
    if supplier_found and invoice_number:
        invoice_date = None
        cae_hint = None
        cuit_hint = None
        total_hint = 0
        if match_method == "CAE" and csv_info:
            cae_hint = csv_info.get("cae")
            cuit_hint = csv_info.get("cuit")
            total_hint = csv_info.get("total", 0)
            if csv_info.get("date"):
                try:
                    parsed_date = datetime.datetime.strptime(csv_info["date"], "%Y-%m-%d").date()
                    invoice_date = validate_invoice_date(parsed_date)
                    if invoice_date:
                        print(f"  [OK] Fecha obtenida de ARCA CSV: {invoice_date}", flush=True)
                except Exception:
                    pass
        
        if not invoice_date:
            invoice_date = extract_date_from_text(text)
            if invoice_date:
                print(f"  [OK] Fecha extraída del texto: {invoice_date}", flush=True)
            else:
                print(f"  [ADVERTENCIA] No se pudo extraer la fecha. Usando fecha actual.", flush=True)

        invoice_formatted = invoice_number.replace('-', ' - ')
        new_filename = f"{invoice_formatted}{ext}"
        move_to_processed(
            file_path, supplier_found, new_filename, invoice_date, invoice_formatted,
            text=text, cuit=cuit_hint, cae=cae_hint, total=total_hint
        )
        return

    # Si falló completamente tras intentar OCR local e IA: registrar diagnóstico detallado
    error_type = "SIN NUMERO DE FACTURA" if supplier_found else "PROVEEDOR NO RECONOCIDO"
    new_filename = f"{supplier_found or 'Desconocido'}-sin-reconocer{ext}"
    context_diag = {
        "ocr_len": len(text),
        "ocr_snippet": text[:300],
        "supplier_candidate": supplier_found,
        "match_method": match_method if 'match_method' in locals() else "N/A",
        "detected_cuits": extract_cuits_from_text(text),
        "invoice_number_attempt": invoice_number,
        "ai_attempted": True,
        "ai_result": "No se obtuvieron campos completos",
        "arca_status": "Verificado contra base de datos ARCA"
    }
    diagnosis = diagnose_error(text, file_path, supplier_found)
    log_error_to_file(file_path, error_type, details=diagnosis, context=context_diag)
    move_to_unrecognized(file_path, new_filename)

def diagnose_error(text, file_path, supplier_found=None, regex_used=None):
    if not text.strip():
        return "El archivo no contiene capa de texto legible ni fue posible extraer caracteres mediante OCR. Verifique si el archivo está dañado, si es una imagen totalmente en blanco o si Tesseract OCR está correctamente configurado."
        
    if not supplier_found:
        detected_cuits = extract_cuits_from_text(text)
        if not detected_cuits:
            return (
                "No se detectó ningún CUIT de 11 dígitos ni palabras clave de proveedores conocidos en el texto.\n"
                "Esto sugiere que:\n"
                "  1. El proveedor es totalmente nuevo (no está en el sistema ni en los CSV de ARCA).\n"
                "  2. El OCR tuvo dificultades de lectura debido a tipografías complejas o baja calidad de imagen.\n"
                "Acción recomendada: Verifique si el nombre comercial o CUIT son legibles en la imagen, agregue manualmente el proveedor en el sistema o coloque la consulta de ARCA en 'CSV ARCA' y ejecute la carga."
            )
            
        cuit_details = []
        for cuit in detected_cuits:
            csv_company_name = None
            from config import BASE_DIR
            csv_folder = os.path.join(BASE_DIR, "CSV ARCA")
            if os.path.exists(csv_folder):
                import csv
                import io
                csv_files = [os.path.join(csv_folder, f) for f in os.listdir(csv_folder) if f.lower().endswith('.csv')]
                for file_path_csv in csv_files:
                    try:
                        content = None
                        encodings = ['utf-8', 'latin-1', 'cp1252', 'utf-8-sig']
                        for encoding in encodings:
                            try:
                                with open(file_path_csv, mode='r', encoding=encoding) as f:
                                    content = f.read()
                                break
                            except UnicodeDecodeError:
                                continue
                        if content is None:
                            continue
                        reader = csv.reader(io.StringIO(content), delimiter=';')
                        rows = list(reader)
                        if len(rows) < 2:
                            continue
                        header = [col.strip().replace('"', '') for col in rows[0]]
                        try:
                            cuit_idx = header.index("Nro. Doc. Emisor")
                            name_idx = header.index("Denominación Emisor")
                        except ValueError:
                            cuit_idx = 7
                            name_idx = 8
                        for row in rows[1:]:
                            if len(row) <= max(cuit_idx, name_idx):
                                continue
                            row_cuit = re.sub(r'\D', '', row[cuit_idx].strip().replace('"', ''))
                            if row_cuit == cuit:
                                csv_company_name = row[name_idx].strip().replace('"', '')
                                break
                        if csv_company_name:
                            break
                    except Exception:
                        pass
            
            cuit_fmt = f"{cuit[:2]}-{cuit[2:10]}-{cuit[10]}"
            if csv_company_name:
                cuit_details.append(
                    f"CUIT {cuit_fmt} (Corresponde a '{csv_company_name}' según ARCA CSV).\n"
                    f"     Diagnóstico: El proveedor existe en los registros de ARCA pero no está dado de alta en el sistema.\n"
                    f"     Acción recomendada: Ejecute 'python update_suppliers.py' para registrarlo automáticamente en el sistema, o agréguelo de forma manual."
                )
            else:
                cuit_details.append(
                    f"CUIT {cuit_fmt} (No se encontró en los CSV de ARCA).\n"
                    f"     Diagnóstico: El CUIT no se encuentra en las bases de comprobantes de ARCA cargadas ni en el sistema.\n"
                    f"     Acción recomendada: Verifique si el OCR leyó con errores los números del CUIT o agregue manualmente el emisor."
                )
                
        return (
            "Se detectaron CUITs en la factura pero no coinciden con ningún proveedor activo en el sistema:\n  - " 
            + "\n  - ".join(cuit_details)
        )
        
    return (
        f"Se identificó al proveedor como '{supplier_found}', pero falló la extracción del número de factura.\n"
        f"Diagnóstico: La expresión regular configurada para este proveedor ('{regex_used}') no encontró coincidencias.\n"
        f"Acción recomendada:\n"
        f"  1. Verifique si el número de la factura es legible e impreso de manera estándar (ej: 0001-00012345).\n"
        f"  2. Si el formato es diferente, actualice la regla 'invoice_regex' de este proveedor en config.py.\n"
        f"  3. Revise si el OCR distorsionó el número de comprobante."
    )

def log_system_error(context, exception_details):
    try:
        from config import REGISTROS_FOLDER
        ensure_dir(REGISTROS_FOLDER)
        log_path = os.path.join(REGISTROS_FOLDER, "errores_debug.txt")
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"[{timestamp}] ERROR DE SISTEMA - {context}: {exception_details}\n")
    except:
        pass

def log_error_to_file(file_path, error_type, details=None, context=None):
    from config import REGISTROS_FOLDER
    ensure_dir(REGISTROS_FOLDER)
    log_path = os.path.join(REGISTROS_FOLDER, "errores_debug.txt")
    
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    file_name = os.path.basename(file_path) if file_path else "Desconocido"
    
    log_entry = f"=========================================\n"
    log_entry += f"Fecha/Hora: {timestamp}\n"
    log_entry += f"Archivo: {file_name}\n"
    if file_path:
        log_entry += f"Ruta origen: {file_path}\n"
    log_entry += f"Tipo de Evento/Error: {error_type}\n"
    
    if context and isinstance(context, dict):
        log_entry += "\n--- DIAGNÓSTICO DETALLADO DEL SISTEMA ---\n"
        if "ocr_len" in context:
            log_entry += f"  * Longitud texto extraído: {context['ocr_len']} caracteres\n"
        if "ocr_snippet" in context and context["ocr_snippet"]:
            snip = str(context['ocr_snippet']).replace('\n', ' ')[:250]
            log_entry += f"  * Muestra texto OCR: \"{snip}...\"\n"
        if "supplier_candidate" in context and context["supplier_candidate"]:
            log_entry += f"  * Proveedor candidato: {context['supplier_candidate']} (Método: {context.get('match_method', 'N/A')})\n"
        if "detected_cuits" in context and context["detected_cuits"]:
            log_entry += f"  * CUITs detectados: {context['detected_cuits']}\n"
        if "invoice_number_attempt" in context and context["invoice_number_attempt"]:
            log_entry += f"  * Comprobante intentado: {context['invoice_number_attempt']}\n"
        if "ai_attempted" in context:
            log_entry += f"  * Rescate IA (Gemini): {'Sí' if context['ai_attempted'] else 'No'}\n"
        if "ai_result" in context and context["ai_result"]:
            log_entry += f"  * Datos obtenidos por IA: {context['ai_result']}\n"
        if "arca_status" in context and context["arca_status"]:
            log_entry += f"  * Estado en ARCA Compras: {context['arca_status']}\n"
        if "existing_file" in context and context["existing_file"]:
            log_entry += f"  * Archivo previo existente: {context['existing_file']}\n"
        log_entry += "----------------------------------------\n\n"

    if details:
        log_entry += f"Detalles:\n{details}\n"
    log_entry += f"=========================================\n\n"
    
    try:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(log_entry)
        print(f"  [LOG] Registro guardado en: {log_path}", flush=True)
    except Exception as e:
        print(f"Error escribiendo en el log de errores: {e}", flush=True)

def ensure_dir(path):
    if not os.path.exists(path):
        os.makedirs(path)

def generate_unique_filename(destination_dir, filename):
    name, ext = os.path.splitext(filename)
    counter = 1
    new_filename = filename
    while os.path.exists(os.path.join(destination_dir, new_filename)):
        new_filename = f"{name}_{counter}{ext}"
        counter += 1
    return new_filename

def move_to_processed(file_path, supplier, new_filename, invoice_date=None, invoice_formatted=None, text="", cuit=None, cae=None, total=0):
    if invoice_date is None:
        invoice_date = datetime.date.today()
    year = str(invoice_date.year)
    month_name = MONTHS_ES[invoice_date.month]

    supplier_dir = os.path.join(OUTPUT_FOLDER, year, month_name, supplier)
    ensure_dir(supplier_dir)

    if invoice_formatted:
        for existing_file in os.listdir(supplier_dir):
            if existing_file.startswith(invoice_formatted):
                print(f"  [AVISO] Factura ya registrada detectada: {invoice_formatted}. Se confirmará en ARCA.", flush=True)
                m_pv_num = re.search(r'(\d{1,5})\s*-\s*(\d{1,8})', invoice_formatted)
                pv_int = int(m_pv_num.group(1)) if m_pv_num else None
                num_int = int(m_pv_num.group(2)) if m_pv_num else None
                
                # Marcar factura como RECIBIDA en ARCA y asegurar registro en facturas_procesadas
                import db_manager
                rec_res = db_manager.marcar_factura_recibida_directa(
                    supplier_name=supplier, pv=pv_int, num=num_int, cae=cae, cuit=cuit,
                    total=total, fecha=str(invoice_date), filename=existing_file
                )
                
                dup_filename = f"DUPLICADA-{new_filename}"
                ensure_dir(UNRECOGNIZED_FOLDER)
                dest_dup = os.path.join(UNRECOGNIZED_FOLDER, generate_unique_filename(UNRECOGNIZED_FOLDER, dup_filename))
                try:
                    safe_move_file(file_path, dest_dup)
                except Exception as e_mv:
                    print(f"Aviso al mover archivo duplicado: {e_mv}", flush=True)
                
                msg_ok = f"Factura {invoice_formatted} ya existía en el archivo. Se confirmó y marcó como RECIBIDA en ARCA."
                log_scan_time(file_path, dest_dup, supplier, dup_filename, is_duplicate=True, message=msg_ok)
                
                log_error_to_file(
                    file_path, "FACTURA YA EXISTENTE (RECEPCIÓN CONFIRMADA EN ARCA)",
                    f"La factura {invoice_formatted} ya se encontraba procesada para '{supplier}'. "
                    f"Se confirmó su recepción física y se marcó automáticamente como RECIBIDA en ARCA (Resultado DB: {rec_res.get('rule', 'OK')}).",
                    context={
                        "supplier_candidate": supplier,
                        "invoice_number_attempt": invoice_formatted,
                        "arca_status": f"Recibida = 1 (ID ARCA: {rec_res.get('arca_id', 'Vinculado')})",
                        "existing_file": existing_file
                    }
                )
                return

    unique_filename = generate_unique_filename(supplier_dir, new_filename)
    dest_path = os.path.join(supplier_dir, unique_filename)

    try:
        safe_move_file(file_path, dest_path)
        print(f"¡Éxito! Movido a: {dest_path}", flush=True)
        log_scan_time(file_path, dest_path, supplier, new_filename)
        
        # Resolver CUIT y CAE si no vinieron explícitos
        if not cuit:
            if supplier in config.SUPPLIERS and config.SUPPLIERS[supplier].get("cuit"):
                cuit = config.SUPPLIERS[supplier]["cuit"]
            elif _CUIT_INDEX:
                for c_k, s_v in _CUIT_INDEX.items():
                    if s_v == supplier:
                        cuit = f"{c_k[:2]}-{c_k[2:10]}-{c_k[10]}"
                        break

        if not cae and text:
            m_cae = re.search(r'\b(?:CAE|C\.A\.E\.)[\s:]*(\d{14})\b', text, re.IGNORECASE)
            if m_cae:
                cae = m_cae.group(1)
            else:
                m_cae2 = re.search(r'\b(\d{14})\b', text)
                if m_cae2 and 'cae' in text.lower():
                    cae = m_cae2.group(1)

        try:
            import db_manager
            if cae:
                conn_chk = db_manager.get_connection()
                c_chk = conn_chk.cursor()
                c_chk.execute("SELECT supplier, filename FROM facturas_procesadas WHERE cae = ? AND supplier != ? LIMIT 1", (cae, supplier))
                prev_conflict = c_chk.fetchone()
                conn_chk.close()
                if prev_conflict:
                    print(f"  [ALERTA CONFLICTO CAE] El CAE {cae} ya estaba registrado bajo '{prev_conflict['supplier']}'. Queda habilitado en la interfaz para confirmar el correcto y eliminar el error de OCR.", flush=True)

            rel_p = os.path.relpath(dest_path, OUTPUT_FOLDER).replace('\\', '/')
            fiscal_ocr_str = ''
            try:
                import fiscal_engine
                ocr_tax = fiscal_engine.scan_ocr_pdf_fiscal(dest_path, allow_tesseract=False)
                if ocr_tax:
                    fiscal_ocr_str = json.dumps(ocr_tax, ensure_ascii=False)
            except Exception as ex_f:
                print(f"  [Fiscal OCR] Aviso extrayendo tributos de {unique_filename}: {ex_f}")
            inv_id = db_manager.save_processed_invoice(
                year=year,
                month=month_name,
                supplier=supplier,
                filename=unique_filename,
                filepath=rel_p,
                fecha=str(invoice_date),
                cuit=cuit or '',
                cae=cae or '',
                total=float(total or 0),
                arca_match=0,
                fiscal_ocr_json=fiscal_ocr_str
            )
        except Exception as ex_db:
            inv_id = None
            print(f"Error al registrar factura en BD: {ex_db}")

        # Auto-aprendizaje continuo de OCR para este proveedor
        try:
            learn_from_invoice(supplier, unique_filename, invoice_formatted, text=text, cuit=cuit)
        except Exception as ex_learn:
            print(f"Aviso en auto-aprendizaje: {ex_learn}")
        
        # Hook para conciliación automática con ARCA Compras (Stage de Espera bidireccional)
        try:
            import db_manager
            res_rec = db_manager.reconciliar_facturas_con_arca(factura_id=inv_id)
            if res_rec.get("vinculadas_nuevas", 0) > 0:
                print(f"  [ARCA] ¡Factura vinculada con éxito con Compras ARCA en la DB!", flush=True)
            else:
                print(f"  [ARCA Stage] Factura física colocada en 'Stage de Espera' (se vinculará automáticamente al sincronizar ARCA).", flush=True)
        except Exception as e_db:
            print(f"Error en conciliación ARCA de factura escaneada: {e_db}", flush=True)

    except Exception as e:
        print(f"Error moviendo archivo: {e}", flush=True)

def log_scan_time(original_file_path, dest_path, supplier_name, new_filename, is_duplicate=False, message=None, ocr_duration=None):
    try:
        import os, datetime, re
        file_name = os.path.basename(original_file_path)
        
        # Determinar origen y tiempo de inicio
        origen = "Vigía (Detección en carpeta)"
        match = re.search(r"Escáner_(\d{8}_\d{6})", file_name)
        if match:
            start_time = datetime.datetime.strptime(match.group(1), "%Y%m%d_%H%M%S")
            origen = "Botón Escanear"
        else:
            try:
                start_time = datetime.datetime.fromtimestamp(os.path.getctime(dest_path))
            except Exception:
                start_time = datetime.datetime.now()
            
        end_time = datetime.datetime.now()
        duration = int((end_time - start_time).total_seconds())
        if duration < 0:
            duration = 0
            
        fecha = end_time.strftime("%d/%m/%Y")
        hora = end_time.strftime("%H:%M:%S")
        
        used_ai = "(Rescatado IA)" in new_filename
        ia_text = "USO DE IA" if used_ai else "SIN IA"
        
        desglose = ""
        if origen == "Botón Escanear" and duration > 0:
            if ocr_duration is not None and ocr_duration > 0:
                ocr_sec = round(ocr_duration, 1)
                scan_sec = max(0, round(duration - ocr_sec, 1))
                desglose = f" [Escaneo físico Epson: {scan_sec}s | OCR/BD: {ocr_sec}s]"
            else:
                desglose = f" [Escaneo físico Epson: ~{max(0, duration-3)}s | OCR/BD: ~3s]"
        
        log_line = f"Fecha: {fecha} | Hora: {hora} | Proveedor: {supplier_name} | Origen: {origen} | Tiempo de procesamiento: {duration} segundos{desglose} ({ia_text})\n"
        
        from config import REGISTROS_FOLDER
        if not os.path.exists(REGISTROS_FOLDER):
            os.makedirs(REGISTROS_FOLDER)
            
        with open(os.path.join(REGISTROS_FOLDER, "tiempos_escaneo.txt"), "a", encoding="utf-8") as f:
            f.write(log_line)
            
        if is_duplicate:
            status_code = "ok"
            status_text = "Recibida (Ya escaneada)"
        else:
            status_code = "error" if ("No Reconocido" in supplier_name or "Duplicada" in supplier_name or "Error" in supplier_name) else ("remito" if "Remito" in supplier_name else "ok")
            status_text = "No Reconocida" if status_code == "error" else ("Remito" if status_code == "remito" else ("Procesada (IA)" if used_ai else "Procesada"))
        
        clean_inv_num = os.path.splitext(new_filename)[0].replace(" (Rescatado IA)", "").replace("DUPLICADA-", "")
        
        record_user_history(original_file_path, supplier_name, clean_inv_num, status_text, status_code, used_ai, duration, message=message)
    except Exception as e:
        # Emergency log to root dir so we can see what failed
        try:
            with open("DEBUG_LOG_CRASH.txt", "a") as f:
                f.write(f"Error in log_scan_time: {e}\n")
        except:
            pass

def move_to_unrecognized(file_path, new_filename):
    ensure_dir(UNRECOGNIZED_FOLDER)
    unique_filename = generate_unique_filename(UNRECOGNIZED_FOLDER, new_filename)
    dest_path = os.path.join(UNRECOGNIZED_FOLDER, unique_filename)

    try:
        safe_move_file(file_path, dest_path)
        print(f"No reconocido. Movido a: {dest_path}", flush=True)
        proveedor_log = "Error / No Reconocido"
        if new_filename.startswith("DUPLICADA-"):
            proveedor_log = "Duplicada"
            
        log_scan_time(file_path, dest_path, proveedor_log, new_filename)
    except Exception as e:
        print(f"Error moviendo archivo: {e}", flush=True)

# ---------------------------------------------------------------------------
# Historial Simplificado de Procesamiento para el Usuario
# ---------------------------------------------------------------------------

def record_user_history(filename, supplier, invoice_number, status, status_code, used_ai, elapsed_seconds, message=None):
    """
    Registra una entrada simplificada en el historial de usuario en registros/user_history.json.
    """
    try:
        from config import REGISTROS_FOLDER
        user_history_file = os.path.join(REGISTROS_FOLDER, "user_history.json")
        now = datetime.datetime.now()
        entry = {
            "timestamp": now.strftime("%d/%m/%Y %H:%M:%S"),
            "time_str": now.strftime("%H:%M:%S"),
            "filename": os.path.basename(filename),
            "supplier": supplier or "Desconocido",
            "invoice_number": invoice_number or "-",
            "status": status,
            "status_code": status_code, # 'ok', 'remito', 'error'
            "used_ai": bool(used_ai),
            "elapsed_seconds": round(float(elapsed_seconds), 1)
        }
        if message:
            entry["message"] = message

        history = get_user_history()
        history.insert(0, entry)
        history = history[:100]

        os.makedirs(REGISTROS_FOLDER, exist_ok=True)
        with open(user_history_file, "w", encoding="utf-8") as f:
            json.dump(history, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Error guardando historial de usuario: {e}", flush=True)

def sync_user_history_from_disk():
    """
    Sincroniza el historial de usuario inspeccionando las carpetas de salida
    (Facturas_Procesadas, Remitos, Facturas_No_Reconocidas) si el historial está vacío.
    """
    entries = []
    
    # 1. Facturas Procesadas
    from config import OUTPUT_FOLDER, REMITOS_FOLDER, UNRECOGNIZED_FOLDER
    if os.path.exists(OUTPUT_FOLDER):
        for root, dirs, files in os.walk(OUTPUT_FOLDER):
            for file in files:
                if file.lower().endswith(('.pdf', '.png', '.jpg', '.jpeg', '.tiff', '.bmp')):
                    fpath = os.path.join(root, file)
                    rel = os.path.relpath(fpath, OUTPUT_FOLDER)
                    parts = rel.replace('\\', '/').split('/')
                    # Estructura: YYYY / Mes / Proveedor / Archivo
                    supplier = parts[2] if len(parts) >= 4 else "Proveedor"
                    used_ai = "(Rescatado IA)" in file
                    
                    clean_name = os.path.splitext(file)[0].replace(" (Rescatado IA)", "")
                    
                    try:
                        mtime = os.path.getmtime(fpath)
                        if mtime <= 0:
                            mtime = time.time()
                    except Exception:
                        mtime = time.time()
                    
                    try:
                        dt = datetime.datetime.fromtimestamp(mtime)
                    except Exception:
                        dt = datetime.datetime.now()
                    entries.append({
                        "mtime": mtime,
                        "timestamp": dt.strftime("%d/%m/%Y %H:%M:%S"),
                        "time_str": dt.strftime("%H:%M:%S"),
                        "filename": file,
                        "supplier": supplier,
                        "invoice_number": clean_name,
                        "status": "Procesada (IA)" if used_ai else "Procesada",
                        "status_code": "ok",
                        "used_ai": used_ai,
                        "elapsed_seconds": 1.5 if not used_ai else 4.2
                    })

    # 2. Remitos / No Fiscales
    if os.path.exists(REMITOS_FOLDER):
        for root, dirs, files in os.walk(REMITOS_FOLDER):
            for file in files:
                if file.lower().endswith(('.pdf', '.png', '.jpg', '.jpeg', '.tiff', '.bmp')):
                    fpath = os.path.join(root, file)
                    try:
                        mtime = os.path.getmtime(fpath)
                        if mtime <= 0:
                            mtime = time.time()
                    except Exception:
                        mtime = time.time()
                    try:
                        dt = datetime.datetime.fromtimestamp(mtime)
                    except Exception:
                        dt = datetime.datetime.now()
                    entries.append({
                        "mtime": mtime,
                        "timestamp": dt.strftime("%d/%m/%Y %H:%M:%S"),
                        "time_str": dt.strftime("%H:%M:%S"),
                        "filename": file,
                        "supplier": "Remito / No Fiscal",
                        "invoice_number": os.path.splitext(file)[0],
                        "status": "Remito",
                        "status_code": "remito",
                        "used_ai": False,
                        "elapsed_seconds": 1.0
                    })

    # 3. No Reconocidas
    if os.path.exists(UNRECOGNIZED_FOLDER):
        for file in os.listdir(UNRECOGNIZED_FOLDER):
            if file.lower().endswith(('.pdf', '.png', '.jpg', '.jpeg', '.tiff', '.bmp')):
                fpath = os.path.join(UNRECOGNIZED_FOLDER, file)
                try:
                    mtime = os.path.getmtime(fpath)
                    if mtime <= 0:
                        mtime = time.time()
                except Exception:
                    mtime = time.time()
                try:
                    dt = datetime.datetime.fromtimestamp(mtime)
                except Exception:
                    dt = datetime.datetime.now()
                entries.append({
                    "mtime": mtime,
                    "timestamp": dt.strftime("%d/%m/%Y %H:%M:%S"),
                    "time_str": dt.strftime("%H:%M:%S"),
                    "filename": file,
                    "supplier": "No Reconocido",
                    "invoice_number": os.path.splitext(file)[0],
                    "status": "No Reconocida",
                    "status_code": "error",
                    "used_ai": False,
                    "elapsed_seconds": 1.0
                })

    # Ordenar por mtime descendente (más recientes primero)
    entries.sort(key=lambda x: x["mtime"], reverse=True)
    
    final_entries = []
    for e in entries[:100]:
        item = dict(e)
        item.pop("mtime", None)
        final_entries.append(item)
        
    return final_entries

def get_user_history():
    try:
        from config import REGISTROS_FOLDER
        user_history_file = os.path.join(REGISTROS_FOLDER, "user_history.json")
        if os.path.exists(user_history_file):
            with open(user_history_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return data
    except Exception:
        pass
    return sync_user_history_from_disk()

def clear_user_history():
    try:
        from config import REGISTROS_FOLDER
        user_history_file = os.path.join(REGISTROS_FOLDER, "user_history.json")
        os.makedirs(REGISTROS_FOLDER, exist_ok=True)
        with open(user_history_file, "w", encoding="utf-8") as f:
            json.dump([], f)
        return True
    except Exception as e:
        print(f"Error limpiando historial de usuario: {e}", flush=True)
        return False

def resolve_ai_data_with_arca_and_db(data, file_path=None, text=""):
    """
    Cruza exhaustivamente la información retornada por Gemini con la base de datos de ARCA y Proveedores:
    - Normaliza PV y Número de Comprobante (ej: '10-93032' -> '0010-00093032')
    - Resuelve el Proveedor oficial a partir de CUIT, Nombre o CAE
    - Recupera Número de Comprobante desde ARCA si la IA detectó CUIT e Importe/Fecha
    - Recupera Proveedor y CUIT desde ARCA si la IA detectó el Número de Comprobante
    """
    if not data or not isinstance(data, dict):
        return None

    cuit_raw = re.sub(r'\D', '', str(data.get('cuit') or ''))
    cae_raw = re.sub(r'\D', '', str(data.get('cae_o_caea') or ''))
    nombre_raw = str(data.get('nombre_emisor') or '').strip()
    inv_raw = str(data.get('numero_factura') or '').strip()
    total_val = float(data.get('monto_total') or 0)
    fecha_val = str(data.get('fecha_emision') or '').strip()

    # Ignorar CUIT propio (de la empresa receptora) si Gemini lo tomó por error
    from config import MY_CUIT
    my_cuit_digits = re.sub(r'\D', '', MY_CUIT) if MY_CUIT else ""
    if cuit_raw and cuit_raw == my_cuit_digits:
        cuit_raw = ""

    # 1. Cruzar por CAE si está presente
    if cae_raw and len(cae_raw) >= 10 and cae_raw in _CAE_INDEX:
        arca_cands = _CAE_INDEX[cae_raw]
        arca_info = arca_cands[0]
        cuit_raw = cuit_raw or arca_info.get('cuit')
        nombre_raw = arca_info.get('name') or nombre_raw
        if not inv_raw:
            try:
                pv_i = int(arca_info['pv'])
                num_i = int(arca_info['num'])
                pv_len = len(str(arca_info.get('pv', '4')).strip())
                pv_fmt = f"{pv_i:05d}" if pv_len == 5 or pv_i > 9999 else f"{pv_i:04d}"
                inv_raw = f"{pv_fmt}-{num_i:08d}"
            except Exception:
                pass
        fecha_val = fecha_val or arca_info.get('date')
        if not total_val and arca_info.get('total'):
            try:
                total_val = float(str(arca_info['total']).replace(',', '.'))
            except Exception:
                pass

    # 2. Formatear y verificar inv_raw
    parsed_pv, parsed_num = None, None
    if inv_raw:
        m = re.search(r'(\d{1,5})\s*[-/]\s*(\d{1,8})', inv_raw)
        if m:
            parsed_pv = int(m.group(1))
            parsed_num = int(m.group(2))
        else:
            m_single = re.search(r'\b(\d{5,8})\b', inv_raw)
            if m_single:
                parsed_num = int(m_single.group(1))

    # 3. Si tenemos parsed_pv y parsed_num, buscar en _ARCA_INVOICE_INDEX
    if parsed_pv is not None and parsed_num is not None:
        inv_key = f"{parsed_pv}-{parsed_num}"
        if inv_key in _ARCA_INVOICE_INDEX:
            arca_info = _ARCA_INVOICE_INDEX[inv_key]
            cuit_raw = cuit_raw or arca_info.get('cuit')
            nombre_raw = arca_info.get('name') or nombre_raw
            cae_raw = cae_raw or arca_info.get('cae')
            fecha_val = fecha_val or arca_info.get('date')
            if not total_val and arca_info.get('total'):
                try:
                    total_val = float(str(arca_info['total']).replace(',', '.'))
                except Exception:
                    pass

    # 4. Resolver Proveedor oficial a partir de CUIT o Nombre
    resolved_supplier = None
    if cuit_raw and cuit_raw in _CUIT_INDEX:
        resolved_supplier = _CUIT_INDEX[cuit_raw]
    elif cuit_raw and cuit_raw in _ARCA_CUIT_INDEX:
        resolved_supplier = _ARCA_CUIT_INDEX[cuit_raw]

    if not resolved_supplier and nombre_raw:
        norm_nom = normalize_string(nombre_raw)
        for c_k, s_name in _CUIT_INDEX.items():
            norm_s = normalize_string(s_name)
            if norm_nom == norm_s or (len(norm_nom) > 4 and (norm_nom in norm_s or norm_s in norm_nom)):
                resolved_supplier = s_name
                cuit_raw = cuit_raw or c_k
                break
        if not resolved_supplier:
            for s_name in config.SUPPLIERS.keys():
                norm_s = normalize_string(s_name)
                if norm_nom == norm_s or (len(norm_nom) > 4 and (norm_nom in norm_s or norm_s in norm_nom)):
                    resolved_supplier = s_name
                    break

    # Protección de marcas notorias: Coca-Cola FEMSA (Punto de Venta 0611 / 0610 o mención de Coca-Cola / FEMSA)
    norm_check = (norm_nom if 'norm_nom' in locals() else '') + " " + str(nombre_raw).lower()
    if 'coca' in norm_check or 'femsa' in norm_check or (parsed_pv in (611, 610)):
        resolved_supplier = "Coca Cola Femsa De Buenos Aires S A"
        cuit_raw = cuit_raw or "30525390086"

    if not resolved_supplier and nombre_raw:
        resolved_supplier = nombre_raw.replace('/', '-')

    # 5. Si no tenemos número de factura pero tenemos CUIT, buscar en facturas ARCA de ese CUIT
    if (parsed_num is None or parsed_pv is None) and cuit_raw and cuit_raw in _ARCA_CUIT_INVOICES:
        cands = _ARCA_CUIT_INVOICES[cuit_raw]
        for cand in cands:
            c_date = str(cand.get('date') or '').strip()
            c_tot = float(cand.get('total') or 0)
            if (fecha_val and c_date and fecha_val == c_date) or (total_val > 0 and c_tot > 0 and abs(total_val - c_tot) <= 0.5):
                parsed_pv = int(cand['pv'])
                parsed_num = int(cand['num'])
                cae_raw = cae_raw or cand.get('cae')
                fecha_val = fecha_val or c_date
                total_val = total_val or c_tot
                break
        if parsed_num is None and len(cands) == 1:
            cand = cands[0]
            parsed_pv = int(cand['pv'])
            parsed_num = int(cand['num'])
            cae_raw = cae_raw or cand.get('cae')
            fecha_val = fecha_val or str(cand.get('date') or '')
            total_val = total_val or float(cand.get('total') or 0)

    # 6. Formatear número final
    final_inv_number = None
    if parsed_pv is not None and parsed_num is not None:
        pv_fmt = f"{parsed_pv:05d}" if parsed_pv > 9999 else f"{parsed_pv:04d}"
        final_inv_number = f"{pv_fmt}-{parsed_num:08d}"

    return {
        "es_documento_no_fiscal": data.get('es_documento_no_fiscal', False),
        "supplier": resolved_supplier,
        "nombre_emisor": resolved_supplier or nombre_raw,
        "numero_factura": final_inv_number,
        "cuit": cuit_raw,
        "cae": cae_raw,
        "fecha_emision": fecha_val,
        "total": total_val,
        "keywords_optimizadas": data.get('keywords_optimizadas', [])
    }

def extract_data_via_ai(file_path):
    from config import AI_API_KEY
    import json
    
    watcher_manager = None
    try:
        from watcher import watcher_manager
    except Exception:
        pass

    if not AI_API_KEY or AI_API_KEY == "TU_API_KEY_AQUI":
        print("  [INFO] Clave de API de IA no configurada. Saltando fallback.", flush=True)
        return None
        
    try:
        if watcher_manager:
            watcher_manager.is_ai_processing = True
            
        import google.generativeai as genai
        import pypdfium2 as pdfium
        import PIL.Image
        
        genai.configure(api_key=AI_API_KEY)
        model = genai.GenerativeModel('gemini-2.5-flash-lite')
        
        _, ext = os.path.splitext(file_path)
        ext = ext.lower()
        
        # Leemos el archivo en memoria para no bloquearlo en Windows
        with open(file_path, 'rb') as f:
            file_data = f.read()
            
        import io
        if ext in ['.png', '.jpg', '.jpeg']:
            img = PIL.Image.open(io.BytesIO(file_data))
            contents = [img]
        elif ext == '.pdf':
            doc = pdfium.PdfDocument(file_data)
            bitmap = doc[0].render(scale=200/72)
            img = bitmap.to_pil()
            contents = [img]
        else:
            return None
            
        today_obj = datetime.date.today()
        today_str = today_obj.strftime('%Y-%m-%d')
        current_year = today_obj.year
        
        prompt = f"""
        Eres un asistente experto en analizar documentos comerciales y facturas de Argentina. La fecha actual es {today_str} (Año actual: {current_year}).
        Analiza detenidamente la imagen y extrae la información contable. Devuelve ÚNICAMENTE un objeto JSON válido con este formato exacto:
        {{
            "es_documento_no_fiscal": false,
            "cuit": "el CUIT del EMISOR/VENDEDOR que emite la factura (11 digitos sin guiones)",
            "nombre_emisor": "el nombre o razón social del emisor",
            "numero_factura": "el número COMPLETO de la factura, incluyendo el Punto de Venta (4 o 5 dígitos) y el Número de Comprobante (8 dígitos), unidos por un guion. Ejemplo: 0611-00307609 o 0010-00093032",
            "fecha_emision": "la fecha de emisión en formato YYYY-MM-DD",
            "cae_o_caea": "el código de autorización de 14 dígitos CAE o CAEA si figura en el comprobante",
            "monto_total": "el importe total final a pagar en número flotante o null",
            "keywords_optimizadas": ["palabra1", "palabra2", "palabra3", "palabra4", "palabra5"]
        }}
        Si no encuentras alguno de los datos, coloca null en su valor sin comillas.

        REGLAS CRÍTICAS PARA FACTURAS DE ARGENTINA:
        1. EMISOR vs CLIENTE:
           - El CUIT y nombre a extraer DEBE SER SIEMPRE EL DEL EMISOR/PROVEEDOR (quien vende y emite el documento, ubicado en el encabezado superior).
           - NUNCA uses el CUIT ni nombre del cliente/comprador (como Gastro Market SRL o CUIT 30-714817767).
        2. FECHA DE EMISIÓN:
           - En Argentina las fechas se escriben SIEMPRE como DIA.MES.AÑO (DD.MM.YYYY o DD/MM/YYYY).
           - Ejemplo: '03.09.2026' representa el 3 de SEPTIEMBRE de 2026 -> DEBES DEVOLVER '2026-09-03' (NUNCA 2026-03-09).
           - La fecha de emisión NUNCA puede ser posterior a hoy ({today_str}) ni pertenecer a un año futuro (mayor a {current_year}).
        3. COMPROBANTE FISCAL VÁLIDO:
           - Si el documento indica "FACTURA A", "FACTURA B", "FACTURA C", "FACTURA M", "LIQUIDACIÓN", o contiene "C.A.E." / "C.A.E.A." o "IVA Responsable Inscripto", ES UN COMPROBANTE FISCAL VÁLIDO -> "es_documento_no_fiscal" DEBE SER false.
           - Solo coloca true si es explícitamente un remito de entrega, presupuesto, orden de compra o comprobante sin valor fiscal.
        4. NÚMERO DE FACTURA:
           - Extrae el Punto de Venta exacto (ej. 0611, 0010 o 0002) y el Número correlativo (ej. 00307609 o 00093032).
        NO devuelvas explicaciones, texto extra ni bloques markdown, ÚNICAMENTE el JSON en texto plano.
        """
        contents.append(prompt)
        
        response = model.generate_content(contents)
        raw_text = response.text.strip()
        
        # Extracción segura de JSON
        json_match = re.search(r'\{.*\}', raw_text, re.DOTALL)
        if json_match:
            data = json.loads(json_match.group(0))
        else:
            clean_text = raw_text.replace("```json", "").replace("```", "").strip()
            data = json.loads(clean_text)
        
        if isinstance(data, dict):
            raw_str = json.dumps(data).lower()
            if any(re.search(pat, raw_str) for pat in [r'\biva\s+responsable\s+inscripto\b', r'\bresponsable\s+inscripto\b', r'\bresp\.?\s*inscripto\b', r'\bcaea?\b', r'\bfactura\b']):
                data['es_documento_no_fiscal'] = False
                
            resolved = resolve_ai_data_with_arca_and_db(data, file_path=file_path)
            return resolved
            
        return None
            
    except Exception as e:
        print(f"Error usando IA de Gemini: {e}", flush=True)
        log_system_error(f"Llamada Gemini falló en {os.path.basename(file_path)}", str(e))
    finally:
        if watcher_manager:
            watcher_manager.is_ai_processing = False
        
    return None

def save_ai_supplier(nombre, cuit, keywords):
    import os
    import json
    import re
    from config import BASE_DIR, SUPPLIERS_FILE
    from update_suppliers import clean_supplier_name, format_cuit, get_base_keywords
    
    if not nombre or nombre == "Proveedor Rescatado":
        return
        
    try:
        clean_name = clean_supplier_name(nombre)
        suppliers = {}
        if os.path.exists(SUPPLIERS_FILE):
            with open(SUPPLIERS_FILE, 'r', encoding='utf-8') as f:
                suppliers = json.load(f)
                
        cuit_digits = re.sub(r'\D', '', str(cuit)) if cuit else ""
        if len(cuit_digits) != 11:
            cuit_digits = ""
        cuit_fmt = format_cuit(cuit_digits) if cuit_digits else ""
        
        target_key = clean_name
        # Buscar si ya existe en suppliers.json por nombre limpio (case-insensitive) o por CUIT
        for s_name, s_data in suppliers.items():
            if s_name.lower().strip() == clean_name.lower().strip():
                target_key = s_name
                break
            if cuit_digits:
                for kw in s_data.get("keywords", []):
                    kw_digits = re.sub(r'\D', '', str(kw))
                    if len(kw_digits) == 11 and kw_digits == cuit_digits:
                        target_key = s_name
                        break
                if target_key != clean_name:
                    break
                    
        final_keywords = get_base_keywords(target_key)
        final_keywords.extend(get_base_keywords(clean_name))
        
        if cuit_digits:
            final_keywords.extend([cuit_digits, cuit_fmt])
            
        if isinstance(keywords, list):
            for k in keywords:
                if k and isinstance(k, str):
                    k_clean = k.lower().strip()
                    if k_clean and len(k_clean) > 2:
                        final_keywords.append(k_clean)
                        
        # Normalizar y deduplicar keywords
        final_keywords = list(dict.fromkeys([k.lower().strip() for k in final_keywords if k]))
        
        # Filtrar términos del comprador / cliente para evitar contaminación cruzada
        buyer_banned = {'gastro market', 'paysandu', 'ituzaingo', 'gastro'}
        final_keywords = [
            k for k in final_keywords 
            if not any(b in k for b in buyer_banned) and k != '30714817767' and k != '30-71481776-7'
        ]

        # Si el proveedor no es Coca-Cola ni Femsa, nunca permitir keywords de Coca/Femsa
        target_norm = target_key.lower()
        if 'coca' not in target_norm and 'femsa' not in target_norm:
            final_keywords = [k for k in final_keywords if 'coca' not in k and 'femsa' not in k]
        
        if target_key not in suppliers:
            suppliers[target_key] = {
                "keywords": final_keywords,
                "invoice_regex": r"(\d{4,5}\s*-\s*\d{8})"
            }
            action_msg = "guardado"
        else:
            existing_kws = suppliers[target_key].get("keywords", [])
            for k in final_keywords:
                if k not in existing_kws:
                    existing_kws.append(k)
            suppliers[target_key]["keywords"] = existing_kws
            action_msg = "actualizado"
            
        # Guardar en SUPPLIERS_FILE (relativo a BASE_DIR del ejecutable .exe)
        with open(SUPPLIERS_FILE, 'w', encoding='utf-8') as f:
            json.dump(suppliers, f, indent=4, ensure_ascii=False)
            
        try:
            import db_manager
            db_manager.save_supplier(target_key, keywords=final_keywords, cuit=cuit_fmt)
        except Exception as ex_sup:
            print(f"Error guardando proveedor en BD: {ex_sup}")
            
        print(f"  [IA] Proveedor '{target_key}' {action_msg} en suppliers.json con huella digital optimizada para futuros escaneos OCR.", flush=True)
        
        _update_in_memory_supplier(target_key, suppliers[target_key], cuit=cuit_fmt)
    except Exception as e:
        print(f"Error guardando proveedor de IA: {e}", flush=True)


def reload_config():
    global _CUIT_INDEX, _CAE_INDEX, _ARCA_CUIT_INDEX, _ARCA_INVOICE_INDEX, _ARCA_CUIT_INVOICES
    import config
    import importlib
    importlib.reload(config)
    _CUIT_INDEX = build_cuit_to_supplier_map()
    _CAE_INDEX, _ARCA_CUIT_INDEX, _ARCA_INVOICE_INDEX, _ARCA_CUIT_INVOICES = load_arca_csvs()
