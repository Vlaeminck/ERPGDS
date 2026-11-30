"""
Motor Fiscal y de Auditoría Impositiva Argentina (ERP GDS).

Procesa reportes de ARCA ("Mis Comprobantes Recibidos" en .csv / .xlsx),
cruce contra facturas procesadas por OCR, reglas por CUIT, conciliación
matemática por comprobante, resumen DDJJ, asiento contable y exportación
Excel multi-pestaña.
"""

import csv
import datetime
import io
import json
import os
import re
import unicodedata
import uuid

import db_manager

# ==========================================
# CATÁLOGO OFICIAL DE COMPROBANTES AFIP/ARCA
# ==========================================

AFIP_TIPO_INFO = {
    '1':   ('Factura A', 'A', False),
    '2':   ('Nota de Débito A', 'A', False),
    '3':   ('Nota de Crédito A', 'A', True),
    '4':   ('Recibo A', 'A', False),
    '5':   ('Nota de Venta al Contado A', 'A', False),
    '6':   ('Factura B', 'B', False),
    '7':   ('Nota de Débito B', 'B', False),
    '8':   ('Nota de Crédito B', 'B', True),
    '9':   ('Recibo B', 'B', False),
    '10':  ('Nota de Venta al Contado B', 'B', False),
    '11':  ('Factura C', 'C', False),
    '12':  ('Nota de Débito C', 'C', False),
    '13':  ('Nota de Crédito C', 'C', True),
    '15':  ('Recibo C', 'C', False),
    '19':  ('Factura de Exportación E', 'E', False),
    '20':  ('Nota de Débito E', 'E', False),
    '21':  ('Nota de Crédito E', 'E', True),
    '51':  ('Factura M', 'M', False),
    '52':  ('Nota de Débito M', 'M', False),
    '53':  ('Nota de Crédito M', 'M', True),
    '60':  ('Cta. Vta. y Líq. Prod. A', 'A', False),
    '61':  ('Cta. Vta. y Líq. Prod. B', 'B', False),
    '63':  ('Liquidación A', 'A', False),
    '64':  ('Liquidación B', 'B', False),
    '81':  ('Tique Factura A', 'A', False),
    '82':  ('Tique Factura B', 'B', False),
    '83':  ('Tique', 'B', False),
    '111': ('Tique Factura C', 'C', False),
    '112': ('Tique Nota de Crédito A', 'A', True),
    '113': ('Tique Nota de Crédito B', 'B', True),
    '114': ('Tique Nota de Crédito C', 'C', True),
    '201': ('FCE MiPyMEs A', 'A', False),
    '202': ('ND MiPyMEs A', 'A', False),
    '203': ('NC MiPyMEs A', 'A', True),
    '206': ('FCE MiPyMEs B', 'B', False),
    '207': ('ND MiPyMEs B', 'B', False),
    '208': ('NC MiPyMEs B', 'B', True),
    '211': ('FCE MiPyMEs C', 'C', False),
    '212': ('ND MiPyMEs C', 'C', False),
    '213': ('NC MiPyMEs C', 'C', True),
}

NC_CODES = {'3', '8', '13', '21', '53', '112', '113', '114', '203', '208', '213'}

# Columnas numéricas fiscales almacenadas en arca_compras_csv (siempre magnitud positiva en BD; signo -1 al calcular NC)
FISCAL_ARCA_NUMERIC_COLS = (
    'neto_grav_0',
    'neto_grav_2_5', 'iva_2_5',
    'neto_grav_5', 'iva_5',
    'neto_grav_10_5', 'iva_10_5',
    'neto_grav_21', 'iva_21',
    'neto_grav_27', 'iva_27',
    'neto_gravado_total',
    'neto_no_gravado',
    'op_exentas',
    'otros_tributos',
    'total_iva',
    'imp_total',
)

RECON_TOLERANCE = 0.05


def _strip_accents(text):
    if not text:
        return ''
    nfkd = unicodedata.normalize('NFKD', str(text))
    return ''.join(ch for ch in nfkd if not unicodedata.combining(ch))


def _norm_header(text):
    s = _strip_accents(str(text or '')).lower().strip()
    s = s.replace('"', '').replace("'", '')
    s = re.sub(r'\s+', ' ', s)
    return s


def parse_tipo_comprobante(raw_tipo):
    """
    Normaliza el campo 'Tipo de Comprobante' de ARCA (ej. '1', '01', '1 - Factura A', '203 - Nota de Crédito...').
    Retorna dict: {code, label, letra, is_nc, is_sin_credito_iva}.
    """
    s = str(raw_tipo or '').strip()
    m_code = re.match(r'^0*(\d+)', s)
    code = m_code.group(1) if m_code else ''
    if code in AFIP_TIPO_INFO:
        label, letra, is_nc = AFIP_TIPO_INFO[code]
    else:
        sl = _strip_accents(s).lower()
        is_nc = (
            code in NC_CODES
            or ('nota' in sl and ('credito' in sl or 'cred' in sl))
            or sl == 'nc'
        )
        letra = 'OTRO'
        if re.search(r'\ba\b', sl) or sl.endswith(' a'):
            letra = 'A'
        elif re.search(r'\bb\b', sl) or sl.endswith(' b'):
            letra = 'B'
        elif re.search(r'\bc\b', sl) or sl.endswith(' c'):
            letra = 'C'
        elif re.search(r'\bm\b', sl) or sl.endswith(' m'):
            letra = 'M'
        label = s if s else (f"Tipo {code}" if code else "Sin Tipo")

    is_sin_credito_iva = letra in ('B', 'C', 'E')
    return {
        'code': code or s,
        'label': label,
        'letra': letra,
        'is_nc': is_nc,
        'is_sin_credito_iva': is_sin_credito_iva,
    }


def parse_ar_float(raw_val):
    """
    Convierte números en formato argentino ('1.234,56', '26287,00'), internacional ('32330.98'),
    numéricos nativos (int/float) o ignora strings de formato corrupto (' * #,#0.0_-').
    Retorna (float_val, is_valid_number).
    """
    if raw_val is None:
        return 0.0, False
    if isinstance(raw_val, (int, float)):
        if raw_val != raw_val:  # NaN
            return 0.0, False
        return float(raw_val), True

    s = str(raw_val).strip().replace('"', '').replace("'", '')
    if not s or s in ('-', '--', 'N/A', 'nan', 'None'):
        return 0.0, False
    # Detectar máscaras de formato Excel corruptas (ej. " * #,#0.0_-")
    if '#' in s or '*' in s:
        return 0.0, False

    s = re.sub(r'[\$\s]', '', s)
    # Quitar letras de moneda si vinieron pegadas (ARS, USD)
    s = re.sub(r'[A-Za-z]', '', s)
    if not s:
        return 0.0, False

    # Si tiene punto y coma: el último separador indica el decimal
    if ',' in s and '.' in s:
        if s.rfind(',') > s.rfind('.'):
            s = s.replace('.', '').replace(',', '.')
        else:
            s = s.replace(',', '')
    elif ',' in s:
        # Ej: "26287,00" o "1,234,567"
        parts = s.split(',')
        if len(parts) == 2 and len(parts[1]) <= 4:
            s = s.replace(',', '.')
        else:
            s = s.replace(',', '')
    else:
        # Solo puntos: si hay múltiples puntos (ej. 1.234.567) son miles
        if s.count('.') > 1:
            s = s.replace('.', '')

    try:
        return float(s), True
    except Exception:
        return 0.0, False


def _parse_date_str(raw_val):
    if raw_val is None:
        return ''
    if isinstance(raw_val, (datetime.datetime, datetime.date)):
        return raw_val.strftime('%Y-%m-%d')
    s = str(raw_val).strip().replace('"', '')
    if not s:
        return ''
    # Si viene con hora (ej: 2026-06-01 00:00:00)
    s_date = s.split(' ')[0].split('T')[0]
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d', '%d/%m/%y'):
        try:
            return datetime.datetime.strptime(s_date, fmt).strftime('%Y-%m-%d')
        except Exception:
            continue
    return s_date


def _map_arca_headers(header_row):
    """
    Mapea dinámicamente encabezados de ARCA (CSV oficial con ';', CSV con ',' o Excel .xlsx)
    a índices de columna.
    """
    normed = [_norm_header(c) for c in header_row]

    def find_exact_or_contains(exact_list, contains_list=None, exclude_list=None):
        exclude_list = exclude_list or []
        for pat in exact_list:
            for idx, h in enumerate(normed):
                if h == pat:
                    return idx
        for pat in (contains_list or []):
            for idx, h in enumerate(normed):
                if pat in h and not any(ex in h for ex in exclude_list):
                    return idx
        return -1

    mapping = {
        'fecha_emision': find_exact_or_contains(
            ['fecha de emision', 'fecha', 'fecha emision'],
            ['fecha de emision', 'fecha emision', 'fecha'],
            exclude_list=['pago', 'venc', 'import']
        ),
        'tipo_comprobante': find_exact_or_contains(
            ['tipo de comprobante', 'tipo', 'tipo comprobante'],
            ['tipo de comprobante', 'tipo comprobante', 'tipo'],
            exclude_list=['doc', 'cambio']
        ),
        'punto_venta': find_exact_or_contains(
            ['punto de venta', 'punto venta', 'pto venta', 'pv'],
            ['punto de venta', 'punto venta', 'pto venta']
        ),
        'nro_comprobante': find_exact_or_contains(
            ['numero desde', 'nro. comprobante', 'nro comprobante', 'numero'],
            ['numero desde', 'nro comprobante', 'nro. comprobante', 'comprobante'],
            exclude_list=['tipo', 'hasta']
        ),
        'cae': find_exact_or_contains(
            ['cod. autorizacion', 'cod autorizacion', 'cae', 'codigo autorizacion'],
            ['autorizacion', 'cae']
        ),
        'nro_doc_emisor': find_exact_or_contains(
            ['nro. doc. emisor', 'nro doc emisor', 'cuit emisor', 'cuit'],
            ['doc. emisor', 'doc emisor', 'cuit']
        ),
        'denominacion_emisor': find_exact_or_contains(
            ['denominacion emisor', 'emisor', 'razon social', 'proveedor'],
            ['denominacion', 'emisor', 'razon social', 'proveedor'],
            exclude_list=['doc', 'cuit', 'tipo']
        ),
        'tipo_cambio': find_exact_or_contains(
            ['tipo cambio', 'tipo de cambio'],
            ['tipo cambio', 'tipo de cambio']
        ),
        'moneda': find_exact_or_contains(
            ['moneda'],
            ['moneda']
        ),
        'neto_grav_0': find_exact_or_contains(
            ['imp. neto gravado iva 0%', 'neto grav. iva 0%', 'neto gravado iva 0%'],
            ['0%']
        ),
        'iva_2_5': find_exact_or_contains(
            ['iva 2,5%', 'iva 2.5%'],
            ['iva 2,5%', 'iva 2.5%'],
            exclude_list=['neto', 'grav']
        ),
        'neto_grav_2_5': find_exact_or_contains(
            ['imp. neto gravado iva 2,5%', 'neto grav. iva 2,5%', 'neto gravado iva 2,5%', 'imp. neto gravado iva 2.5%', 'neto grav. iva 2.5%'],
            ['2,5%', '2.5%'],
            exclude_list=[]
        ),
        'iva_5': find_exact_or_contains(
            ['iva 5%'],
            ['iva 5%'],
            exclude_list=['neto', 'grav', '2,5', '2.5', '10,5', '10.5']
        ),
        'neto_grav_5': find_exact_or_contains(
            ['imp. neto gravado iva 5%', 'neto grav. iva 5%', 'neto gravado iva 5%'],
            ['iva 5%'],
            exclude_list=['2,5', '2.5', '10,5', '10.5']
        ),
        'iva_10_5': find_exact_or_contains(
            ['iva 10,5%', 'iva 10.5%'],
            ['10,5%', '10.5%'],
            exclude_list=['neto', 'grav']
        ),
        'neto_grav_10_5': find_exact_or_contains(
            ['imp. neto gravado iva 10,5%', 'neto grav. iva 10,5%', 'neto gravado iva 10,5%', 'imp. neto gravado iva 10.5%', 'neto grav. iva 10.5%'],
            ['10,5%', '10.5%']
        ),
        'iva_21': find_exact_or_contains(
            ['iva 21%'],
            ['21%'],
            exclude_list=['neto', 'grav']
        ),
        'neto_grav_21': find_exact_or_contains(
            ['imp. neto gravado iva 21%', 'neto grav. iva 21%', 'neto gravado iva 21%'],
            ['21%']
        ),
        'iva_27': find_exact_or_contains(
            ['iva 27%'],
            ['27%'],
            exclude_list=['neto', 'grav']
        ),
        'neto_grav_27': find_exact_or_contains(
            ['imp. neto gravado iva 27%', 'neto grav. iva 27%', 'neto gravado iva 27%'],
            ['27%']
        ),
        'neto_gravado_total': find_exact_or_contains(
            ['imp. neto gravado total', 'neto gravado total', 'imp. neto gravado', 'neto gravado'],
            ['neto gravado total', 'neto grav. total']
        ),
        'neto_no_gravado': find_exact_or_contains(
            ['imp. neto no gravado', 'neto no gravado', 'no gravado'],
            ['no gravado']
        ),
        'op_exentas': find_exact_or_contains(
            ['imp. op. exentas', 'op. exentas', 'operaciones exentas', 'exentas', 'exento'],
            ['exent']
        ),
        'otros_tributos': find_exact_or_contains(
            ['otros tributos', 'imp. otros tributos', 'percepciones'],
            ['otros tributos']
        ),
        'total_iva': find_exact_or_contains(
            ['total iva', 'iva total', 'total iva ($)', 'iva'],
            ['total iva', 'iva total']
        ),
        'imp_total': find_exact_or_contains(
            ['imp. total', 'importe total', 'imp total', 'imp. total ($)', 'total'],
            ['imp. total', 'importe total', 'imp total']
        ),
    }

    # Desambiguar neto_grav_* si cayó en la misma columna que iva_* (por contains)
    for rate in ('2_5', '5', '10_5', '21', '27'):
        nk = f'neto_grav_{rate}'
        ik = f'iva_{rate}'
        if mapping[nk] >= 0 and mapping[nk] == mapping[ik]:
            # Buscar una columna que contenga 'neto' o 'grav' junto con la tasa
            rate_tokens = [rate.replace('_', ','), rate.replace('_', '.')]
            found_neto = -1
            for idx, h in enumerate(normed):
                if idx == mapping[ik]:
                    continue
                if ('neto' in h or 'grav' in h) and any(f'{t}%' in h for t in rate_tokens):
                    found_neto = idx
                    break
            mapping[nk] = found_neto

    return mapping


def _find_header_row_index(rows, max_scan=12):
    """
    Detecta dinámicamente la fila de encabezados en archivos ARCA (.xlsx/.csv),
    saltando la fila 0 de título ("Mis Comprobantes Recibidos - CUIT ...").
    """
    best_idx = 0
    best_score = -1
    limit = min(len(rows), max_scan)
    for i in range(limit):
        row = rows[i]
        if not row:
            continue
        normed = [_norm_header(c) for c in row if c is not None and str(c).strip() != '']
        joined = ' | '.join(normed)
        score = 0
        if any(k in joined for k in ('fecha de emision', 'fecha emision', 'fecha')):
            score += 2
        if any(k in joined for k in ('denominacion emisor', 'denominacion', 'emisor')):
            score += 2
        if any(k in joined for k in ('nro. doc. emisor', 'nro doc emisor', 'cuit')):
            score += 2
        if any(k in joined for k in ('imp. total', 'importe total', 'total iva')):
            score += 2
        if any(k in joined for k in ('punto de venta', 'numero desde', 'otros tributos')):
            score += 2
        if score > best_score:
            best_score = score
            best_idx = i
    return best_idx if best_score >= 4 else 0


def parse_arca_file_bytes(file_bytes, filename=''):
    """
    Parsea un archivo de 'Mis Comprobantes Recibidos' de ARCA (.xlsx, .xls, .csv)
    y retorna una lista de dicts normalizados con TODAS las columnas fiscales.
    """
    fname = str(filename or '').lower()
    raw_rows = []

    if fname.endswith('.xlsx') or fname.endswith('.xls'):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
        ws = wb.active
        raw_rows = [list(r) for r in ws.iter_rows(values_only=True)]
    else:
        content = None
        for enc in ('utf-8-sig', 'utf-8', 'latin-1', 'cp1252'):
            try:
                content = file_bytes.decode(enc)
                break
            except Exception:
                continue
        if content is None:
            raise ValueError("No se pudo decodificar el archivo CSV (UTF-8 / Latin-1).")

        # Detectar delimitador ';' vs ',' sobre las primeras líneas
        sample_lines = [ln for ln in content.splitlines()[:10] if ln.strip()]
        sample_str = '\n'.join(sample_lines)
        semi_cnt = sample_str.count(';')
        comma_cnt = sample_str.count(',')
        delimiter = ';' if semi_cnt >= comma_cnt else ','
        reader = csv.reader(io.StringIO(content), delimiter=delimiter)
        raw_rows = list(reader)

    if not raw_rows or len(raw_rows) < 2:
        return [], {"header_row": 0, "has_fiscal_breakdown": False}

    header_idx = _find_header_row_index(raw_rows)
    header = raw_rows[header_idx]
    col_map = _map_arca_headers(header)

    has_fiscal_breakdown = any(
        col_map[k] >= 0 for k in ('neto_gravado_total', 'neto_grav_21', 'iva_21', 'otros_tributos', 'neto_no_gravado', 'op_exentas')
    )

    parsed_rows = []
    for row in raw_rows[header_idx + 1:]:
        if not row or not any(str(c or '').strip() for c in row):
            continue

        def get_raw(key):
            idx = col_map.get(key, -1)
            if idx < 0 or idx >= len(row):
                return ''
            return row[idx]

        fecha_em = _parse_date_str(get_raw('fecha_emision'))
        denom = str(get_raw('denominacion_emisor') or '').strip().replace('"', '')
        cuit_raw = str(get_raw('nro_doc_emisor') or '').strip().replace('"', '')
        # Limpiar notación científica o .0 si vino de Excel
        if re.match(r'^\d+\.0+$', cuit_raw):
            cuit_raw = cuit_raw.split('.')[0]
        cuit_digits = re.sub(r'\D', '', cuit_raw)

        if not fecha_em and not denom and not cuit_digits:
            continue
        # Ignorar filas de totales al pie de Excel
        if denom.lower() in ('total', 'totales', 'subtotal') and not cuit_digits:
            continue

        pv_raw = str(get_raw('punto_venta') or '').strip().replace('"', '')
        if re.match(r'^\d+\.0+$', pv_raw):
            pv_raw = pv_raw.split('.')[0]
        nro_raw = str(get_raw('nro_comprobante') or '').strip().replace('"', '')
        if re.match(r'^\d+\.0+$', nro_raw):
            nro_raw = nro_raw.split('.')[0]
        cae_raw = str(get_raw('cae') or '').strip().replace('"', '')
        if re.match(r'^\d+\.0+$', cae_raw):
            cae_raw = cae_raw.split('.')[0]

        tipo_raw = str(get_raw('tipo_comprobante') or '').strip().replace('"', '')
        if re.match(r'^\d+\.0+$', tipo_raw):
            tipo_raw = tipo_raw.split('.')[0]
        tipo_info = parse_tipo_comprobante(tipo_raw)

        moneda = str(get_raw('moneda') or '$').strip().replace('"', '') or '$'
        tc_val, tc_ok = parse_ar_float(get_raw('tipo_cambio'))
        tipo_cambio = tc_val if (tc_ok and tc_val > 0) else 1.0

        rec = {
            'fecha_emision': fecha_em,
            'mes': fecha_em[:7] if len(fecha_em) >= 7 else '',
            'tipo_comprobante': tipo_info['code'] or tipo_raw,
            'tipo_raw': tipo_raw,
            'punto_venta': pv_raw,
            'nro_comprobante': nro_raw,
            'cae': cae_raw,
            'nro_doc_emisor': cuit_digits or cuit_raw,
            'denominacion_emisor': denom,
            'moneda': moneda,
            'tipo_cambio': round(tipo_cambio, 6),
            'fiscal_detalle_cargado': 1 if has_fiscal_breakdown else 0,
        }

        for k in FISCAL_ARCA_NUMERIC_COLS:
            val, is_ok = parse_ar_float(get_raw(k))
            # Guardar magnitud positiva en BD (el motor fiscal multiplica NC por -1 en cálculos)
            rec[k] = round(abs(val), 2)
            if k == 'imp_total':
                rec['_imp_total_ok'] = is_ok

        # Si el archivo tenía formato corrupto en Imp. Total (ej: " * #,#0.0_-") pero trajo desglose, reconstruir Imp. Total
        if not rec.get('_imp_total_ok') and has_fiscal_breakdown:
            comp_sum = round(
                rec['neto_gravado_total'] + rec['neto_no_gravado'] + rec['op_exentas']
                + rec['total_iva'] + rec['otros_tributos'],
                2
            )
            if comp_sum > 0:
                rec['imp_total'] = comp_sum

        # Si neto_gravado_total vino vacío pero vinieron las bases individuales, calcularlo
        if rec['neto_gravado_total'] == 0 and has_fiscal_breakdown:
            sum_bases = round(
                rec['neto_grav_0'] + rec['neto_grav_2_5'] + rec['neto_grav_5']
                + rec['neto_grav_10_5'] + rec['neto_grav_21'] + rec['neto_grav_27'],
                2
            )
            if sum_bases > 0:
                rec['neto_gravado_total'] = sum_bases

        # Si total_iva vino vacío pero vinieron los IVA individuales, calcularlo
        if rec['total_iva'] == 0 and has_fiscal_breakdown:
            sum_ivas = round(
                rec['iva_2_5'] + rec['iva_5'] + rec['iva_10_5'] + rec['iva_21'] + rec['iva_27'],
                2
            )
            if sum_ivas > 0:
                rec['total_iva'] = sum_ivas

        parsed_rows.append(rec)

    return parsed_rows, {
        'header_row': header_idx,
        'has_fiscal_breakdown': has_fiscal_breakdown,
        'total_parsed': len(parsed_rows),
    }


def parse_arca_file_path(file_path):
    with open(file_path, 'rb') as f:
        data = f.read()
    return parse_arca_file_bytes(data, filename=os.path.basename(file_path))


def _norm_int_str(val):
    s = re.sub(r'\D', '', str(val or ''))
    return str(int(s)) if s else ''


def ingest_arca_fiscal_rows(parsed_rows, insert_missing=True, mark_sync=True):
    """
    Integra filas parseadas de ARCA en `arca_compras_csv`:
    - Si el comprobante ya existe (match por CAE o CUIT+PV+Nro+Tipo): actualiza SOLO los campos
      fiscales granulares SIN alterar estado de pago, método, categoría, fechas ni imputación manual.
    - Si no existe y `insert_missing=True`: inserta el nuevo comprobante y registra proveedor si falta.
    Retorna diccionario con métricas {actualizados, insertados, omitidos, total_procesados}.
    """
    if not parsed_rows:
        return {"actualizados": 0, "insertados": 0, "omitidos": 0, "total_procesados": 0}

    now_iso = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    actualizados = 0
    insertados = 0
    omitidos = 0
    sync_flag = 0 if mark_sync else 1

    try:
        # Índices rápidos en memoria sobre arca_compras_csv existente
        cursor.execute("""
            SELECT id, cae, nro_doc_emisor, punto_venta, nro_comprobante, tipo_comprobante,
                   fecha_emision, imp_total, total_iva, fiscal_detalle_cargado
            FROM arca_compras_csv
        """)
        by_cae = {}
        by_key = {}
        by_key_notype = {}
        for r in cursor.fetchall():
            rd = dict(r)
            cae_c = str(rd.get('cae') or '').strip()
            if cae_c:
                by_cae[cae_c] = rd
            cuit_c = db_manager.normalize_cuit(rd.get('nro_doc_emisor'))
            pv_c = _norm_int_str(rd.get('punto_venta'))
            nro_c = _norm_int_str(rd.get('nro_comprobante'))
            tipo_c = parse_tipo_comprobante(rd.get('tipo_comprobante'))['code']
            if cuit_c and pv_c and nro_c:
                by_key[(cuit_c, pv_c, nro_c, tipo_c)] = rd
                by_key_notype.setdefault((cuit_c, pv_c, nro_c), rd)

        for rec in parsed_rows:
            cae_c = str(rec.get('cae') or '').strip()
            cuit_c = db_manager.normalize_cuit(rec.get('nro_doc_emisor'))
            pv_c = _norm_int_str(rec.get('punto_venta'))
            nro_c = _norm_int_str(rec.get('nro_comprobante'))
            tipo_c = parse_tipo_comprobante(rec.get('tipo_comprobante'))['code']

            existing = None
            if cae_c and cae_c in by_cae:
                existing = by_cae[cae_c]
            elif cuit_c and pv_c and nro_c:
                existing = by_key.get((cuit_c, pv_c, nro_c, tipo_c)) or by_key_notype.get((cuit_c, pv_c, nro_c))

            if existing:
                # Actualizar campos fiscales granulares preservando 100% del estado de pagos
                upd_total_iva = rec['total_iva'] if rec['fiscal_detalle_cargado'] else (existing['total_iva'] or rec['total_iva'])
                upd_imp_total = existing['imp_total'] if (existing['imp_total'] and float(existing['imp_total']) > 0) else rec['imp_total']
                cursor.execute('''
                    UPDATE arca_compras_csv
                    SET neto_grav_0 = ?,
                        neto_grav_2_5 = ?,
                        iva_2_5 = ?,
                        neto_grav_5 = ?,
                        iva_5 = ?,
                        neto_grav_10_5 = ?,
                        iva_10_5 = ?,
                        neto_grav_21 = ?,
                        iva_21 = ?,
                        neto_grav_27 = ?,
                        iva_27 = ?,
                        neto_gravado_total = ?,
                        neto_no_gravado = ?,
                        op_exentas = ?,
                        otros_tributos = ?,
                        moneda = ?,
                        tipo_cambio = ?,
                        total_iva = ?,
                        imp_total = ?,
                        fiscal_detalle_cargado = ?,
                        updated_at = ?,
                        sync_status = ?
                    WHERE id = ?
                ''', (
                    rec['neto_grav_0'], rec['neto_grav_2_5'], rec['iva_2_5'],
                    rec['neto_grav_5'], rec['iva_5'], rec['neto_grav_10_5'], rec['iva_10_5'],
                    rec['neto_grav_21'], rec['iva_21'], rec['neto_grav_27'], rec['iva_27'],
                    rec['neto_gravado_total'], rec['neto_no_gravado'], rec['op_exentas'],
                    rec['otros_tributos'], rec['moneda'], rec['tipo_cambio'],
                    upd_total_iva, upd_imp_total, rec['fiscal_detalle_cargado'],
                    now_iso, sync_flag, existing['id']
                ))
                actualizados += 1
            elif insert_missing and rec.get('fecha_emision') and (rec.get('denominacion_emisor') or cuit_c):
                u_id = uuid.uuid4().hex
                cursor.execute('''
                    INSERT INTO arca_compras_csv (
                        fecha_emision, punto_venta, nro_doc_emisor, denominacion_emisor,
                        total_iva, imp_total, mes, cae, nro_comprobante, tipo_comprobante,
                        es_retroactiva, fecha_importacion,
                        neto_grav_0, neto_grav_2_5, iva_2_5, neto_grav_5, iva_5,
                        neto_grav_10_5, iva_10_5, neto_grav_21, iva_21, neto_grav_27, iva_27,
                        neto_gravado_total, neto_no_gravado, op_exentas, otros_tributos,
                        moneda, tipo_cambio, fiscal_detalle_cargado,
                        uuid, updated_at, sync_status
                    ) VALUES (
                        ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?,
                        0, ?,
                        ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?,
                        ?, ?, ?
                    )
                ''', (
                    rec['fecha_emision'], rec['punto_venta'], rec['nro_doc_emisor'], rec['denominacion_emisor'],
                    rec['total_iva'], rec['imp_total'], rec['mes'], rec['cae'], rec['nro_comprobante'], rec['tipo_comprobante'],
                    now_iso,
                    rec['neto_grav_0'], rec['neto_grav_2_5'], rec['iva_2_5'], rec['neto_grav_5'], rec['iva_5'],
                    rec['neto_grav_10_5'], rec['iva_10_5'], rec['neto_grav_21'], rec['iva_21'], rec['neto_grav_27'], rec['iva_27'],
                    rec['neto_gravado_total'], rec['neto_no_gravado'], rec['op_exentas'], rec['otros_tributos'],
                    rec['moneda'], rec['tipo_cambio'], rec['fiscal_detalle_cargado'],
                    u_id, now_iso, sync_flag
                ))
                new_id = cursor.lastrowid
                new_stub = {
                    'id': new_id, 'cae': cae_c, 'nro_doc_emisor': rec['nro_doc_emisor'],
                    'punto_venta': rec['punto_venta'], 'nro_comprobante': rec['nro_comprobante'],
                    'tipo_comprobante': rec['tipo_comprobante'], 'imp_total': rec['imp_total'],
                    'total_iva': rec['total_iva'], 'fiscal_detalle_cargado': rec['fiscal_detalle_cargado']
                }
                if cae_c:
                    by_cae[cae_c] = new_stub
                if cuit_c and pv_c and nro_c:
                    by_key[(cuit_c, pv_c, nro_c, tipo_c)] = new_stub
                    by_key_notype.setdefault((cuit_c, pv_c, nro_c), new_stub)
                insertados += 1
            else:
                omitidos += 1

        conn.commit()
    finally:
        conn.close()

    if insertados > 0:
        try:
            db_manager.auto_cancelar_anulaciones_arca()
        except Exception as ex_ac:
            print(f"[FiscalEngine] Aviso auto-cancelación tras import ARCA: {ex_ac}", flush=True)

    return {
        "actualizados": actualizados,
        "insertados": insertados,
        "omitidos": omitidos,
        "total_procesados": len(parsed_rows)
    }


def backfill_from_csv_folder(csv_folder, insert_missing=False, mark_sync=True):
    """
    Recorre los archivos .csv / .xlsx existentes en `CSV ARCA/` y completa las columnas fiscales
    en `arca_compras_csv` sin modificar estados de pago.
    """
    summary = {"archivos": 0, "actualizados": 0, "insertados": 0, "omitidos": 0}
    if not csv_folder or not os.path.isdir(csv_folder):
        return summary

    files = sorted(
        os.path.join(csv_folder, f)
        for f in os.listdir(csv_folder)
        if f.lower().endswith(('.csv', '.xlsx', '.xls'))
    )
    for fp in files:
        try:
            parsed, meta = parse_arca_file_path(fp)
            if not parsed or not meta.get('has_fiscal_breakdown'):
                continue
            res = ingest_arca_fiscal_rows(parsed, insert_missing=insert_missing, mark_sync=mark_sync)
            summary["archivos"] += 1
            summary["actualizados"] += res["actualizados"]
            summary["insertados"] += res["insertados"]
            summary["omitidos"] += res["omitidos"]
        except Exception as e:
            print(f"[fiscal_engine] Error backfill {os.path.basename(fp)}: {e}", flush=True)
    return summary


# ==========================================
# EXTRACCIÓN FISCAL DESDE TEXTO / OCR DE PDFs
# ==========================================

_AMOUNT_RE = re.compile(r'(?:\$\s*)?(-?\d{1,3}(?:[.,]\d{3})*[.,]\d{2}|-?\d+[.,]\d{2})')


def _extract_last_amount(line):
    matches = _AMOUNT_RE.findall(line)
    if not matches:
        return 0.0
    val, ok = parse_ar_float(matches[-1])
    return round(abs(val), 2) if ok else 0.0


def _detect_jurisdiccion(line_norm):
    if any(k in line_norm for k in ('arba', 'buenos aires', 'bs as', 'bs.as', 'pba', 'p.b.a', 'prov. bs', 'prov bs', '902')):
        return 'ARBA (Bs. As.)'
    if any(k in line_norm for k in ('agip', 'caba', 'c.a.b.a', 'cap. fed', 'capital federal', 'ciudad autonoma', '901')):
        return 'AGIP (CABA)'
    if any(k in line_norm for k in ('santa fe', 'api', '921')):
        return 'Santa Fe'
    if any(k in line_norm for k in ('cordoba', 'dgr cordoba', '904')):
        return 'Córdoba'
    if any(k in line_norm for k in ('mendoza', 'atm', '913')):
        return 'Mendoza'
    if any(k in line_norm for k in ('tucuman', '924')):
        return 'Tucumán'
    if any(k in line_norm for k in ('convenio multilateral', 'cm', 'sifere', 'sircreb')):
        return 'Convenio Multilateral'
    return 'IIBB General'


def extract_fiscal_breakdown_from_text(text):
    """
    Analiza texto extraído de una factura PDF (pdfplumber o Tesseract OCR) y extrae
    el desglose de Percepciones Recuperables vs Impuestos Internos / No Recuperables.
    """
    result = {
        'percep_iva': 0.0,
        'percep_iibb': 0.0,
        'percep_iibb_jurisdiccion': '',
        'percep_ganancias': 0.0,
        'imp_internos': 0.0,
        'neto_gravado': 0.0,
        'iva_21': 0.0,
        'iva_10_5': 0.0,
        'iva_27': 0.0,
        'otros_tributos_total': 0.0,
        'raw_matches': [],
    }
    if not text or not str(text).strip():
        return result

    jurisdicciones_found = []
    for raw_line in str(text).splitlines():
        line = raw_line.strip()
        if not line:
            continue
        ln = _strip_accents(line).lower()
        amt = _extract_last_amount(line)
        if amt <= 0:
            continue

        # 1. Percepción IVA (RG 2408 / RG 3337 / RG 2126)
        if (
            re.search(r'percep\w*\.?\s*(?:de\s+)?i\.?v\.?a\.?', ln)
            or re.search(r'i\.?v\.?a\.?\s+percep', ln)
            or re.search(r'rg\s*(?:afip\s*)?(?:2408|3337|2126|5329)', ln)
        ):
            result['percep_iva'] = round(result['percep_iva'] + amt, 2)
            result['raw_matches'].append({'tipo': 'percep_iva', 'monto': amt, 'linea': line[:110]})
            continue

        # 2. Percepción IIBB (ARBA, AGIP, Convenio Multilateral, Ingresos Brutos)
        if (
            re.search(r'percep\w*\.?\s*(?:de\s+)?(?:i\.?i\.?b\.?b\.?|ing(?:resos)?\.?\s*brutos|arba|agip|dgr|pba|caba|bs\.?\s*as)', ln)
            or re.search(r'(?:i\.?i\.?b\.?b\.?|ing(?:resos)?\.?\s*brutos|arba|agip)\s+percep', ln)
            or (re.search(r'\b(?:arba|agip|iibb)\b', ln) and not re.search(r'inscrip|nro|n°|cuit|inicio', ln))
        ):
            jur = _detect_jurisdiccion(ln)
            result['percep_iibb'] = round(result['percep_iibb'] + amt, 2)
            if jur not in jurisdicciones_found:
                jurisdicciones_found.append(jur)
            result['raw_matches'].append({'tipo': 'percep_iibb', 'jurisdiccion': jur, 'monto': amt, 'linea': line[:110]})
            continue

        # 3. Percepción Ganancias (RG 2281 / Ganancias)
        if re.search(r'percep\w*\.?\s*(?:de\s+)?ganancias', ln) or re.search(r'rg\s*(?:afip\s*)?2281', ln):
            result['percep_ganancias'] = round(result['percep_ganancias'] + amt, 2)
            result['raw_matches'].append({'tipo': 'percep_ganancias', 'monto': amt, 'linea': line[:110]})
            continue

        # 4. Impuestos Internos / Tasas / ICL / IDC (Costo No Recuperable)
        if (
            re.search(r'imp(?:uesto)?s?\.?\s*internos?', ln)
            or re.search(r'\b(?:i\.?c\.?l\.?|idc|ley\s*23\.?966|tasa\s+vial|tasa\s+municipal|contrib\w*\s+municipal|fondo\s+nacional)\b', ln)
        ):
            result['imp_internos'] = round(result['imp_internos'] + amt, 2)
            result['raw_matches'].append({'tipo': 'imp_internos', 'monto': amt, 'linea': line[:110]})
            continue

        # 5. Bases / IVA informativos de referencia OCR
        if re.search(r'iva\s*21', ln) and 'neto' not in ln:
            result['iva_21'] = max(result['iva_21'], amt)
        elif re.search(r'iva\s*10[.,]5', ln) and 'neto' not in ln:
            result['iva_10_5'] = max(result['iva_10_5'], amt)
        elif re.search(r'iva\s*27', ln) and 'neto' not in ln:
            result['iva_27'] = max(result['iva_27'], amt)
        elif re.search(r'(?:importe\s+)?neto\s+gravado|subtotal\s+gravado', ln):
            result['neto_gravado'] = max(result['neto_gravado'], amt)

    if jurisdicciones_found:
        result['percep_iibb_jurisdiccion'] = ' / '.join(jurisdicciones_found[:3])

    result['otros_tributos_total'] = round(
        result['percep_iva'] + result['percep_iibb'] + result['percep_ganancias'] + result['imp_internos'],
        2
    )
    return result


def parse_pv_nro_from_filename(filename):
    """Extrae (pv_int_str, nro_int_str) desde nombres de PDF tipo '0007 - 00003375.pdf'."""
    if not filename:
        return '', ''
    m = re.search(r'(\d{1,5})\s*[-_]\s*(\d{1,8})', str(filename))
    if not m:
        return '', ''
    return _norm_int_str(m.group(1)), _norm_int_str(m.group(2))


def scan_ocr_pdf_fiscal(file_path, allow_tesseract=False):
    """
    Extrae desglose impositivo de un PDF procesado.
    Por defecto usa pdfplumber (instantáneo); si `allow_tesseract=True` recurre a Tesseract OCR.
    """
    if not file_path or not os.path.isfile(file_path):
        return None
    text = ''
    try:
        import pdfplumber
        with pdfplumber.open(file_path) as pdf:
            text = '\n'.join((pg.extract_text() or '') for pg in pdf.pages)
    except Exception:
        text = ''

    if not text.strip() and allow_tesseract:
        try:
            import processor
            text = processor.extract_text(file_path) or ''
        except Exception:
            text = ''

    if not text.strip():
        return None
    return extract_fiscal_breakdown_from_text(text)


def cross_check_ocr_invoices(mes=None, scan_pdfs=True, allow_tesseract=False):
    """
    Cruza `facturas_procesadas` contra `arca_compras_csv` por:
      1) arca_id directo
      2) CAE exacto
      3) CUIT Emisor + Punto de Venta + Número de Comprobante
    Además intenta extraer `fiscal_ocr_json` de PDFs locales que aún no lo tengan.
    """
    try:
        import config
        output_folder = getattr(config, 'OUTPUT_FOLDER', '')
    except Exception:
        output_folder = ''

    now_iso = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    linked = 0
    ocr_scanned = 0
    ocr_with_taxes = 0

    try:
        where_arca = "WHERE mes = ?" if (mes and mes != 'all') else ""
        params_arca = (mes,) if (mes and mes != 'all') else ()
        cursor.execute(f"SELECT id, cae, nro_doc_emisor, punto_venta, nro_comprobante, factura_recibida FROM arca_compras_csv {where_arca}", params_arca)
        arca_rows = [dict(r) for r in cursor.fetchall()]

        arca_by_id = {r['id']: r for r in arca_rows}
        arca_by_cae = {}
        arca_by_key = {}
        for r in arca_rows:
            cae = str(r.get('cae') or '').strip()
            if cae:
                arca_by_cae[cae] = r
            cuit = db_manager.normalize_cuit(r.get('nro_doc_emisor'))
            pv = _norm_int_str(r.get('punto_venta'))
            nro = _norm_int_str(r.get('nro_comprobante'))
            if cuit and pv and nro:
                arca_by_key[(cuit, pv, nro)] = r

        cursor.execute("SELECT * FROM facturas_procesadas WHERE COALESCE(is_deleted, 0) = 0")
        fp_rows = [dict(r) for r in cursor.fetchall()]

        for fp in fp_rows:
            matched_arca = None
            match_method = fp.get('match_metodo') or ''

            if fp.get('arca_id') and fp['arca_id'] in arca_by_id:
                matched_arca = arca_by_id[fp['arca_id']]
            if not matched_arca and fp.get('cae'):
                cae_fp = str(fp['cae']).strip()
                if cae_fp in arca_by_cae:
                    matched_arca = arca_by_cae[cae_fp]
                    match_method = 'CAE'
            if not matched_arca:
                cuit_fp = db_manager.normalize_cuit(fp.get('cuit'))
                pv_fp, nro_fp = parse_pv_nro_from_filename(fp.get('filename'))
                if cuit_fp and pv_fp and nro_fp and (cuit_fp, pv_fp, nro_fp) in arca_by_key:
                    matched_arca = arca_by_key[(cuit_fp, pv_fp, nro_fp)]
                    match_method = 'CUIT+PV+NRO'

            # Actualizar vínculo arca_id si faltaba
            if matched_arca and (not fp.get('arca_id') or fp['arca_id'] != matched_arca['id']):
                cursor.execute("""
                    UPDATE facturas_procesadas
                    SET arca_match = 1, arca_id = ?, match_metodo = ?, match_date = ?, updated_at = ?, sync_status = 0
                    WHERE id = ?
                """, (matched_arca['id'], match_method or 'CUIT+PV+NRO', now_iso, now_iso, fp['id']))
                if not matched_arca.get('factura_recibida'):
                    cursor.execute(
                        "UPDATE arca_compras_csv SET factura_recibida = 1, updated_at = ?, sync_status = 0 WHERE id = ?",
                        (now_iso, matched_arca['id'])
                    )
                linked += 1

            # Extraer desglose fiscal OCR del PDF si aún no está cacheado
            if scan_pdfs and matched_arca and not (fp.get('fiscal_ocr_json') or '').strip():
                rel_path = str(fp.get('filepath') or '').strip()
                full_path = os.path.join(output_folder, rel_path) if (output_folder and rel_path and not os.path.isabs(rel_path)) else rel_path
                if full_path and os.path.isfile(full_path) and full_path.lower().endswith('.pdf'):
                    ocr_res = scan_ocr_pdf_fiscal(full_path, allow_tesseract=allow_tesseract)
                    if ocr_res is not None:
                        ocr_scanned += 1
                        if ocr_res.get('otros_tributos_total', 0) > 0:
                            ocr_with_taxes += 1
                        cursor.execute("""
                            UPDATE facturas_procesadas
                            SET fiscal_ocr_json = ?, updated_at = ?, sync_status = 0
                            WHERE id = ?
                        """, (json.dumps(ocr_res, ensure_ascii=False), now_iso, fp['id']))

        conn.commit()
    finally:
        conn.close()

    return {
        "vinculados_nuevos": linked,
        "pdfs_escaneados": ocr_scanned,
        "pdfs_con_percepciones": ocr_with_taxes
    }


# ==========================================
# REGLAS FISCALES POR CUIT (NIVEL 2)
# ==========================================

def _apply_cuit_rules(otros_abs, neto_grav_abs, rules_list):
    """
    Aplica reglas fiscales configuradas para un CUIT proveedor sobre `otros_abs`.
    Cada regla puede ser:
      - modo='porcentaje_otros': porcentaje (0..100) de `otros_tributos`
      - modo='alicuota_neto': porcentaje sobre `neto_gravado_total` (ej. 3% Percep. IVA, 5% Percep. IIBB)
    Tipos soportados: 'percep_iva', 'percep_iibb', 'percep_ganancias', 'imp_internos_no_recup'.
    """
    out = {
        'percep_iva': 0.0,
        'percep_iibb': 0.0,
        'percep_iibb_jurisdiccion': '',
        'percep_ganancias': 0.0,
        'imp_internos_no_recup': 0.0,
    }
    if otros_abs <= 0.009 or not rules_list:
        return out

    remaining = otros_abs
    jurisdicciones = []

    for rule in rules_list:
        if remaining <= 0.009:
            break
        tipo = str(rule.get('tipo') or '').strip()
        if tipo not in ('percep_iva', 'percep_iibb', 'percep_ganancias', 'imp_internos_no_recup'):
            continue
        modo = str(rule.get('modo') or 'porcentaje_otros').strip()
        try:
            pct = float(rule.get('porcentaje') or rule.get('alicuota') or 0)
        except (ValueError, TypeError):
            pct = 0.0
        if pct <= 0:
            continue

        if modo == 'alicuota_neto':
            if neto_grav_abs <= 0:
                continue
            calc = round(neto_grav_abs * (pct / 100.0), 2)
        else:
            calc = round(otros_abs * (pct / 100.0), 2)

        # Ajustar si queda dentro de $0.50 del remanente (redondeo de percepción)
        if abs(remaining - calc) <= 0.50:
            allocated = round(remaining, 2)
        else:
            allocated = round(min(calc, remaining), 2)

        if allocated <= 0:
            continue
        out[tipo] = round(out[tipo] + allocated, 2)
        remaining = round(remaining - allocated, 2)

        if tipo == 'percep_iibb':
            jur = str(rule.get('jurisdiccion') or 'ARBA (Bs. As.)').strip()
            if jur and jur not in jurisdicciones:
                jurisdicciones.append(jur)

    if jurisdicciones:
        out['percep_iibb_jurisdiccion'] = ' / '.join(jurisdicciones)
    return out


# ==========================================
# MOTOR PRINCIPAL DE CÁLCULO FISCAL
# ==========================================

def build_fiscal_dashboard_data(conn, mes=None, sucursal=None, tipo_filtro=None, estado_conciliacion=None, search_query=None):
    """
    Construye el conjunto completo de auditoría impositiva para el período/sucursal:
      - Comprobantes auditados con signo (-1 en NC), bases/alícuotas IVA, desglose de Otros Tributos
        (Manual -> Nivel 1 OCR -> Nivel 2 Regla CUIT -> Pendiente), conciliación matemática (±$0.05) y alertas.
      - KPIs ejecutivos (Crédito Fiscal IVA + mini-desglose, Percepciones Recuperables IVA/IIBB/Ganancias,
        Costo Neto Deducible, Total Facturado Bruto/Neto, % Conciliación OCR, Alertas).
      - Datos para gráficos (Carga Fiscal por Alícuota/Tributo y Top Proveedores por Crédito Fiscal & Percepciones).
      - Asiento Contable Resumen cuadrado (DEBE == HABER).
      - Lista de reglas CUIT activas y tipos disponibles.
    """
    cursor = conn.cursor()

    where_clauses = ["COALESCE(c.estado, 'Pendiente') != 'Descartada'"]
    params = []
    if mes and mes != 'all':
        where_clauses.append("c.mes = ?")
        params.append(mes)
    suc_clause, suc_params = db_manager.build_arca_sucursal_filter_sql(sucursal, table_alias='c')
    if suc_clause:
        where_clauses.append(suc_clause)
        params.extend(suc_params)
    where_sql = "WHERE " + " AND ".join(where_clauses)

    cursor.execute(f"SELECT c.* FROM arca_compras_csv c {where_sql} ORDER BY c.fecha_emision DESC, c.id DESC", params)
    raw_rows = [dict(r) for r in cursor.fetchall()]

    # Mapa de alias y sucursal de proveedores
    alias_map = db_manager.get_suppliers_alias_map()
    prov_suc_by_cuit = {}
    prov_suc_by_name = {}
    try:
        cursor.execute("SELECT nombre, cuit, sucursal FROM proveedores WHERE is_deleted = 0")
        for pr in cursor.fetchall():
            suc_n = db_manager.normalize_sucursal(pr['sucursal'])
            if suc_n:
                c_d = db_manager.normalize_cuit(pr['cuit'])
                n_l = str(pr['nombre'] or '').strip().lower()
                if c_d:
                    prov_suc_by_cuit.setdefault(c_d, suc_n)
                if n_l:
                    prov_suc_by_name.setdefault(n_l, suc_n)
    except Exception:
        pass

    # Cargar facturas procesadas (OCR) para Nivel 1
    fp_by_arca_id = {}
    fp_by_cae = {}
    fp_by_key = {}
    try:
        cursor.execute("""
            SELECT id, supplier, filename, filepath, total, cuit, cae, fecha, arca_id, arca_match, match_metodo, fiscal_ocr_json
            FROM facturas_procesadas
            WHERE COALESCE(is_deleted, 0) = 0
        """)
        for fp in cursor.fetchall():
            fpd = dict(fp)
            if fpd.get('arca_id'):
                fp_by_arca_id[fpd['arca_id']] = fpd
            cae_fp = str(fpd.get('cae') or '').strip()
            if cae_fp:
                fp_by_cae[cae_fp] = fpd
            cuit_fp = db_manager.normalize_cuit(fpd.get('cuit'))
            pv_fp, nro_fp = parse_pv_nro_from_filename(fpd.get('filename'))
            if cuit_fp and pv_fp and nro_fp:
                fp_by_key[(cuit_fp, pv_fp, nro_fp)] = fpd
    except Exception:
        pass

    # Cargar Reglas Fiscales por CUIT (Nivel 2)
    rules_by_cuit = {}
    all_rules = []
    try:
        cursor.execute("""
            SELECT id, cuit, proveedor_nombre, reglas_json, notas, updated_at
            FROM reglas_fiscales_proveedores
            WHERE COALESCE(is_deleted, 0) = 0
            ORDER BY proveedor_nombre ASC, cuit ASC
        """)
        for rr in cursor.fetchall():
            rrd = dict(rr)
            try:
                parsed_r = json.loads(rrd.get('reglas_json') or '[]')
                if not isinstance(parsed_r, list):
                    parsed_r = []
            except Exception:
                parsed_r = []
            rrd['reglas'] = parsed_r
            cuit_k = db_manager.normalize_cuit(rrd.get('cuit'))
            if cuit_k:
                rules_by_cuit[cuit_k] = rrd
            all_rules.append(rrd)
    except Exception:
        pass

    # Tipos disponibles para el selector de filtro
    tipos_disponibles_map = {}

    # Procesar cada comprobante
    all_computed = []
    for r in raw_rows:
        t_info = parse_tipo_comprobante(r.get('tipo_comprobante'))
        tipos_disponibles_map[t_info['label']] = t_info['code']

        sign = -1.0 if t_info['is_nc'] else 1.0
        cuit_clean = db_manager.normalize_cuit(r.get('nro_doc_emisor'))
        pv_str = _norm_int_str(r.get('punto_venta'))
        nro_str = _norm_int_str(r.get('nro_comprobante'))
        cae_str = str(r.get('cae') or '').strip()
        denom = str(r.get('denominacion_emisor') or '').strip()
        alias = alias_map.get(denom) or alias_map.get(denom.upper()) or alias_map.get(denom.lower()) or ''
        prov_suc = prov_suc_by_cuit.get(cuit_clean) or prov_suc_by_name.get(denom.lower()) or ''
        cat_pago = str(r.get('categoria_pago') or '').strip()
        suc_efectiva = cat_pago if cat_pago in ('Pinamar', 'Leloir') else ('' if cat_pago == 'Socios' else prov_suc)

        detalle_cargado = int(r.get('fiscal_detalle_cargado') or 0) == 1

        # Magnitudes positivas crudas de ARCA
        imp_total_abs = round(abs(float(r.get('imp_total') or 0)), 2)
        total_iva_abs = round(abs(float(r.get('total_iva') or 0)), 2)

        if detalle_cargado:
            n0_abs = round(abs(float(r.get('neto_grav_0') or 0)), 2)
            n25_abs = round(abs(float(r.get('neto_grav_2_5') or 0)), 2)
            i25_abs = round(abs(float(r.get('iva_2_5') or 0)), 2)
            n5_abs = round(abs(float(r.get('neto_grav_5') or 0)), 2)
            i5_abs = round(abs(float(r.get('iva_5') or 0)), 2)
            n105_abs = round(abs(float(r.get('neto_grav_10_5') or 0)), 2)
            i105_abs = round(abs(float(r.get('iva_10_5') or 0)), 2)
            n21_abs = round(abs(float(r.get('neto_grav_21') or 0)), 2)
            i21_abs = round(abs(float(r.get('iva_21') or 0)), 2)
            n27_abs = round(abs(float(r.get('neto_grav_27') or 0)), 2)
            i27_abs = round(abs(float(r.get('iva_27') or 0)), 2)
            ng_tot_abs = round(abs(float(r.get('neto_gravado_total') or 0)), 2)
            nng_abs = round(abs(float(r.get('neto_no_gravado') or 0)), 2)
            ex_abs = round(abs(float(r.get('op_exentas') or 0)), 2)
            otros_abs = round(abs(float(r.get('otros_tributos') or 0)), 2)
        else:
            # Fallback para filas previas al backfill de CSV ARCA completo
            n0_abs = n25_abs = i25_abs = n5_abs = i5_abs = 0.0
            n105_abs = i105_abs = n21_abs = i21_abs = n27_abs = i27_abs = 0.0
            nng_abs = ex_abs = otros_abs = 0.0
            if t_info['is_sin_credito_iva']:
                ng_tot_abs = 0.0
                total_iva_abs = 0.0
            else:
                ng_tot_abs = round(max(0.0, imp_total_abs - total_iva_abs), 2)
                if total_iva_abs > 0:
                    i21_abs = total_iva_abs
                    n21_abs = ng_tot_abs

        # Comprobantes Tipo B / C / E: el total va directo a Costo sin Crédito Fiscal IVA
        is_bc = t_info['is_sin_credito_iva']
        if is_bc:
            credito_iva_abs = 0.0
            comp_bc_abs = round(max(0.0, imp_total_abs - otros_abs), 2) if detalle_cargado else imp_total_abs
        else:
            credito_iva_abs = total_iva_abs
            comp_bc_abs = 0.0

        # Cruce Nivel 1: OCR (`facturas_procesadas`)
        matched_fp = (
            fp_by_arca_id.get(r['id'])
            or (fp_by_cae.get(cae_str) if cae_str else None)
            or (fp_by_key.get((cuit_clean, pv_str, nro_str)) if (cuit_clean and pv_str and nro_str) else None)
        )
        has_ocr_match = matched_fp is not None
        ocr_parsed = None
        if matched_fp and (matched_fp.get('fiscal_ocr_json') or '').strip():
            try:
                ocr_parsed = json.loads(matched_fp['fiscal_ocr_json'])
            except Exception:
                ocr_parsed = None

        # Parseo de edición manual guardada en arca_compras_csv.otros_tributos_detalle_json
        manual_det = None
        raw_manual = (r.get('otros_tributos_detalle_json') or '').strip()
        if raw_manual:
            try:
                parsed_m = json.loads(raw_manual)
                if isinstance(parsed_m, dict):
                    manual_det = parsed_m
            except Exception:
                manual_det = None

        # Resolución de Otros Tributos en 3 niveles (Manual > OCR > Regla CUIT > Pendiente)
        percep_iva_abs = 0.0
        percep_iibb_abs = 0.0
        percep_iibb_jur = ''
        percep_gan_abs = 0.0
        imp_int_abs = 0.0
        otros_pend_abs = 0.0
        otros_origen = 'ninguno' if otros_abs <= 0.009 else 'pendiente'
        otros_notas = ''

        if otros_abs > 0.009 or manual_det:
            if manual_det:
                percep_iva_abs = round(abs(float(manual_det.get('percep_iva') or 0)), 2)
                percep_iibb_abs = round(abs(float(manual_det.get('percep_iibb') or 0)), 2)
                percep_iibb_jur = str(manual_det.get('percep_iibb_jurisdiccion') or '').strip()
                percep_gan_abs = round(abs(float(manual_det.get('percep_ganancias') or 0)), 2)
                imp_int_abs = round(abs(float(manual_det.get('imp_internos_no_recup') or 0)), 2)
                otros_notas = str(manual_det.get('notas') or '').strip()
                asignado = round(percep_iva_abs + percep_iibb_abs + percep_gan_abs + imp_int_abs, 2)
                rem = round(otros_abs - asignado, 2)
                otros_pend_abs = rem if rem > 0.05 else 0.0
                otros_origen = 'manual'
            elif ocr_parsed and float(ocr_parsed.get('otros_tributos_total') or 0) > 0.009:
                p_iva = round(abs(float(ocr_parsed.get('percep_iva') or 0)), 2)
                p_iibb = round(abs(float(ocr_parsed.get('percep_iibb') or 0)), 2)
                p_gan = round(abs(float(ocr_parsed.get('percep_ganancias') or 0)), 2)
                p_int = round(abs(float(ocr_parsed.get('imp_internos') or 0)), 2)
                ocr_sum = round(p_iva + p_iibb + p_gan + p_int, 2)
                # Solo aplicar OCR directamente si no excede groseramente el total ARCA
                if ocr_sum <= otros_abs + 1.0:
                    percep_iva_abs = p_iva
                    percep_iibb_abs = p_iibb
                    percep_iibb_jur = str(ocr_parsed.get('percep_iibb_jurisdiccion') or '').strip()
                    percep_gan_abs = p_gan
                    imp_int_abs = p_int
                    rem = round(otros_abs - ocr_sum, 2)
                    otros_pend_abs = rem if rem > 0.05 else 0.0
                    otros_origen = 'ocr'
                else:
                    otros_pend_abs = otros_abs
                    otros_origen = 'pendiente'
            elif cuit_clean in rules_by_cuit and rules_by_cuit[cuit_clean].get('reglas'):
                applied = _apply_cuit_rules(otros_abs, ng_tot_abs, rules_by_cuit[cuit_clean]['reglas'])
                percep_iva_abs = applied['percep_iva']
                percep_iibb_abs = applied['percep_iibb']
                percep_iibb_jur = applied['percep_iibb_jurisdiccion']
                percep_gan_abs = applied['percep_ganancias']
                imp_int_abs = applied['imp_internos_no_recup']
                asignado = round(percep_iva_abs + percep_iibb_abs + percep_gan_abs + imp_int_abs, 2)
                rem = round(otros_abs - asignado, 2)
                otros_pend_abs = rem if rem > 0.05 else 0.0
                otros_origen = 'regla_cuit' if asignado > 0.009 else 'pendiente'
            else:
                otros_pend_abs = otros_abs
                otros_origen = 'pendiente'

        percep_recup_abs = round(percep_iva_abs + percep_iibb_abs + percep_gan_abs, 2)

        # Costo Neto Deducible:
        # - Para Tipo B/C: importe total sin percepciones recuperables (comp_bc_abs + imp_int_abs)
        # - Para Tipo A/M: Neto Gravado Total + No Gravado + Op. Exentas + Impuestos Internos No Recuperables
        if is_bc:
            costo_neto_abs = round(comp_bc_abs + imp_int_abs, 2)
        else:
            costo_neto_abs = round(ng_tot_abs + nng_abs + ex_abs + imp_int_abs, 2)

        # Fórmula de Conciliación Matemática (ARCA):
        # Neto Gravado Total + Neto No Gravado + Op. Exentas + Total IVA + Otros Tributos == Imp. Total (± $0,05)
        if detalle_cargado:
            suma_arca_abs = round(ng_tot_abs + nng_abs + ex_abs + total_iva_abs + otros_abs, 2)
            # Para Facturas B/C donde ARCA suele exportar Neto=0, NoGrav=0, Exento=0, IVA=0 e Imp.Total > 0 (con o sin Otros Tributos):
            # no marcar falso desvío matemático
            if is_bc and (ng_tot_abs + nng_abs + ex_abs + total_iva_abs) == 0 and imp_total_abs >= otros_abs and imp_total_abs > 0:
                diff_mat = 0.0
                conciliacion_ok = True
            else:
                diff_mat = round(imp_total_abs - suma_arca_abs, 2)
                conciliacion_ok = abs(diff_mat) <= RECON_TOLERANCE
        else:
            diff_mat = 0.0
            conciliacion_ok = True

        # Alertas de auditoría
        alertas = []
        if imp_total_abs <= 0.009:
            alertas.append({
                'codigo': 'IMPORTE_CERO',
                'nivel': 'error',
                'mensaje': 'Comprobante con Importe Total $ 0,00 — verificar anulación o carga.'
            })
        if not conciliacion_ok:
            alertas.append({
                'codigo': 'DESVIO_MATEMATICO',
                'nivel': 'error',
                'mensaje': f'Desvío de conciliación ARCA de $ {diff_mat:,.2f} (tolerancia ±$0,05).'
            })
        if otros_pend_abs > 0.05:
            alertas.append({
                'codigo': 'OTROS_PENDIENTE',
                'nivel': 'warning',
                'mensaje': f'$ {otros_pend_abs:,.2f} en Otros Tributos pendiente de clasificar (Percepción vs Costo).'
            })
        if not detalle_cargado:
            alertas.append({
                'codigo': 'SIN_DETALLE_ARCA',
                'nivel': 'info',
                'mensaje': 'Comprobante sin columnas detalladas de alícuotas — importar CSV/Excel de ARCA.'
            })

        has_critical_alert = any(a['nivel'] == 'error' for a in alertas)
        has_any_alert = any(a['nivel'] in ('error', 'warning') for a in alertas)

        if imp_total_abs <= 0.009:
            estado_badge = 'Revisar $0'
            estado_code = 'alerta'
        elif not conciliacion_ok:
            estado_badge = 'Desvío Matemático'
            estado_code = 'alerta'
        elif has_ocr_match:
            estado_badge = 'Conciliado OCR'
            estado_code = 'ocr'
        elif otros_origen == 'manual':
            estado_badge = 'Auditado Manual'
            estado_code = 'manual'
        elif otros_origen == 'regla_cuit':
            estado_badge = 'Regla CUIT'
            estado_code = 'regla'
        else:
            estado_badge = 'Solo ARCA'
            estado_code = 'arca'

        # Aplicar signo (-1 para Notas de Crédito) a todos los montos fiscales expuestos
        item = {
            'id': r['id'],
            'fecha_emision': r.get('fecha_emision') or '',
            'mes': r.get('mes') or '',
            'tipo_code': t_info['code'],
            'tipo_label': t_info['label'],
            'letra': t_info['letra'],
            'is_nc': t_info['is_nc'],
            'is_bc': is_bc,
            'sign': sign,
            'punto_venta': r.get('punto_venta') or '',
            'nro_comprobante': r.get('nro_comprobante') or '',
            'comprobante_fmt': db_manager.format_comprobante_label(r.get('punto_venta'), r.get('nro_comprobante')),
            'cae': cae_str,
            'cuit': r.get('nro_doc_emisor') or '',
            'cuit_clean': cuit_clean,
            'denominacion_emisor': denom,
            'alias': alias,
            'display_name': alias or denom,
            'sucursal_efectiva': suc_efectiva,
            'moneda': r.get('moneda') or '$',
            'tipo_cambio': float(r.get('tipo_cambio') or 1.0),
            'fiscal_detalle_cargado': detalle_cargado,
            # Importes con signo (-1 en NC)
            'neto_grav_0': round(sign * n0_abs, 2),
            'neto_grav_2_5': round(sign * n25_abs, 2),
            'iva_2_5': round(sign * i25_abs, 2),
            'neto_grav_5': round(sign * n5_abs, 2),
            'iva_5': round(sign * i5_abs, 2),
            'neto_grav_10_5': round(sign * n105_abs, 2),
            'iva_10_5': round(sign * i105_abs, 2),
            'neto_grav_21': round(sign * n21_abs, 2),
            'iva_21': round(sign * i21_abs, 2),
            'neto_grav_27': round(sign * n27_abs, 2),
            'iva_27': round(sign * i27_abs, 2),
            'neto_gravado_total': round(sign * ng_tot_abs, 2),
            'neto_no_gravado': round(sign * nng_abs, 2),
            'op_exentas': round(sign * ex_abs, 2),
            'comprobante_b_c': round(sign * comp_bc_abs, 2),
            'total_iva': round(sign * credito_iva_abs, 2),
            'total_iva_arca': round(sign * total_iva_abs, 2),
            'otros_tributos': round(sign * otros_abs, 2),
            'otros_tributos_abs': otros_abs,
            'percep_iva': round(sign * percep_iva_abs, 2),
            'percep_iibb': round(sign * percep_iibb_abs, 2),
            'percep_iibb_jurisdiccion': percep_iibb_jur,
            'percep_ganancias': round(sign * percep_gan_abs, 2),
            'percep_recuperables': round(sign * percep_recup_abs, 2),
            'imp_internos_no_recup': round(sign * imp_int_abs, 2),
            'otros_pendiente_clasificar': round(sign * otros_pend_abs, 2),
            'otros_origen': otros_origen,
            'otros_notas': otros_notas,
            'costo_neto_deducible': round(sign * costo_neto_abs, 2),
            'imp_total': round(sign * imp_total_abs, 2),
            'diff_matematica': round(sign * diff_mat, 2),
            'conciliacion_ok': conciliacion_ok,
            'has_ocr_match': has_ocr_match,
            'ocr_info': {
                'fp_id': matched_fp['id'],
                'filename': matched_fp.get('filename') or '',
                'filepath': matched_fp.get('filepath') or '',
                'total': matched_fp.get('total') or 0,
                'fecha': matched_fp.get('fecha') or '',
                'match_metodo': matched_fp.get('match_metodo') or '',
                'fiscal_ocr': ocr_parsed,
            } if matched_fp else None,
            'manual_detalle': manual_det,
            'tiene_regla_cuit': cuit_clean in rules_by_cuit,
            'estado_badge': estado_badge,
            'estado_code': estado_code,
            'alertas': alertas,
            'has_critical_alert': has_critical_alert,
            'has_any_alert': has_any_alert,
        }
        all_computed.append(item)

    # Aplicar filtros de la barra impositiva (tipo, estado_conciliacion, búsqueda)
    filtered = all_computed
    if tipo_filtro and tipo_filtro != 'all':
        tf_low = tipo_filtro.strip().lower()
        filtered = [
            x for x in filtered
            if x['tipo_label'].lower() == tf_low or x['tipo_code'].lower() == tf_low
        ]

    if estado_conciliacion and estado_conciliacion != 'all':
        ec = estado_conciliacion.strip().lower()
        if ec == 'con_ocr':
            filtered = [x for x in filtered if x['has_ocr_match']]
        elif ec == 'solo_arca':
            filtered = [x for x in filtered if not x['has_ocr_match']]
        elif ec == 'con_alertas':
            filtered = [x for x in filtered if x['has_any_alert']]
        elif ec == 'pendiente_otros':
            filtered = [x for x in filtered if abs(x['otros_pendiente_clasificar']) > 0.05]

    if search_query and search_query.strip():
        q = _strip_accents(search_query.strip()).lower()
        filtered = [
            x for x in filtered
            if q in _strip_accents(x['denominacion_emisor']).lower()
            or q in _strip_accents(x['alias']).lower()
            or q in x['cuit_clean']
            or q in x['comprobante_fmt'].lower()
            or q in x['cae'].lower()
        ]

    # Agregación de KPIs, alícuotas, percepciones por jurisdicción y top proveedores
    kpis = {
        'cantidad_comprobantes': len(filtered),
        'cantidad_facturas': sum(1 for x in filtered if not x['is_nc']),
        'cantidad_nc': sum(1 for x in filtered if x['is_nc']),
        'cantidad_con_ocr': sum(1 for x in filtered if x['has_ocr_match']),
        'cantidad_detalle_arca': sum(1 for x in filtered if x['fiscal_detalle_cargado']),
        'cantidad_alertas': sum(1 for x in filtered if x['has_any_alert']),
        'cantidad_alertas_criticas': sum(1 for x in filtered if x['has_critical_alert']),
        'cantidad_otros_pendientes': sum(1 for x in filtered if abs(x['otros_pendiente_clasificar']) > 0.05),
        'pct_conciliacion_ocr': round((sum(1 for x in filtered if x['has_ocr_match']) / len(filtered) * 100), 1) if filtered else 0.0,
        'pct_detalle_arca': round((sum(1 for x in filtered if x['fiscal_detalle_cargado']) / len(filtered) * 100), 1) if filtered else 0.0,
        # IVA Crédito Fiscal
        'credito_fiscal_iva_total': round(sum(x['total_iva'] for x in filtered), 2),
        'iva_2_5': round(sum(x['iva_2_5'] for x in filtered), 2),
        'iva_5': round(sum(x['iva_5'] for x in filtered), 2),
        'iva_10_5': round(sum(x['iva_10_5'] for x in filtered), 2),
        'iva_21': round(sum(x['iva_21'] for x in filtered), 2),
        'iva_27': round(sum(x['iva_27'] for x in filtered), 2),
        # Bases Netas
        'neto_grav_0': round(sum(x['neto_grav_0'] for x in filtered), 2),
        'neto_grav_2_5': round(sum(x['neto_grav_2_5'] for x in filtered), 2),
        'neto_grav_5': round(sum(x['neto_grav_5'] for x in filtered), 2),
        'neto_grav_10_5': round(sum(x['neto_grav_10_5'] for x in filtered), 2),
        'neto_grav_21': round(sum(x['neto_grav_21'] for x in filtered), 2),
        'neto_grav_27': round(sum(x['neto_grav_27'] for x in filtered), 2),
        'neto_gravado_total': round(sum(x['neto_gravado_total'] for x in filtered), 2),
        'neto_no_gravado': round(sum(x['neto_no_gravado'] for x in filtered), 2),
        'op_exentas': round(sum(x['op_exentas'] for x in filtered), 2),
        'comprobantes_b_c': round(sum(x['comprobante_b_c'] for x in filtered), 2),
        # Otros Tributos & Percepciones
        'otros_tributos_total': round(sum(x['otros_tributos'] for x in filtered), 2),
        'percep_iva': round(sum(x['percep_iva'] for x in filtered), 2),
        'percep_iibb': round(sum(x['percep_iibb'] for x in filtered), 2),
        'percep_ganancias': round(sum(x['percep_ganancias'] for x in filtered), 2),
        'percep_recuperables_total': round(sum(x['percep_recuperables'] for x in filtered), 2),
        'imp_internos_no_recup': round(sum(x['imp_internos_no_recup'] for x in filtered), 2),
        'otros_pendiente_clasificar': round(sum(x['otros_pendiente_clasificar'] for x in filtered), 2),
        # Totales ejecutivos
        'costo_neto_deducible': round(sum(x['costo_neto_deducible'] for x in filtered), 2),
        'total_facturado_bruto': round(sum(x['imp_total'] for x in filtered if not x['is_nc']), 2),
        'total_nc': round(sum(abs(x['imp_total']) for x in filtered if x['is_nc']), 2),
        'total_facturado_neto': round(sum(x['imp_total'] for x in filtered), 2),
    }

    # Percepciones IIBB por jurisdicción
    iibb_por_jurisdiccion = {}
    for x in filtered:
        if abs(x['percep_iibb']) > 0.009:
            jur = x['percep_iibb_jurisdiccion'] or 'IIBB General'
            iibb_por_jurisdiccion[jur] = round(iibb_por_jurisdiccion.get(jur, 0.0) + x['percep_iibb'], 2)

    # Top Proveedores por Crédito Fiscal IVA + Percepciones
    prov_agg = {}
    for x in filtered:
        pk = x['cuit_clean'] or x['denominacion_emisor'].lower()
        if pk not in prov_agg:
            prov_agg[pk] = {
                'cuit': x['cuit'],
                'cuit_clean': x['cuit_clean'],
                'nombre': x['display_name'],
                'razon_social': x['denominacion_emisor'],
                'iva': 0.0,
                'percepciones': 0.0,
                'otros_pendiente': 0.0,
                'total_fiscal': 0.0,
                'imp_total': 0.0,
                'comprobantes': 0,
            }
        pa = prov_agg[pk]
        pa['iva'] = round(pa['iva'] + x['total_iva'], 2)
        pa['percepciones'] = round(pa['percepciones'] + x['percep_recuperables'], 2)
        pa['otros_pendiente'] = round(pa['otros_pendiente'] + x['otros_pendiente_clasificar'], 2)
        pa['imp_total'] = round(pa['imp_total'] + x['imp_total'], 2)
        pa['comprobantes'] += 1
        pa['total_fiscal'] = round(pa['iva'] + pa['percepciones'] + pa['otros_pendiente'], 2)

    top_proveedores_fiscal = sorted(
        [p for p in prov_agg.values() if abs(p['total_fiscal']) > 0.01],
        key=lambda p: p['total_fiscal'],
        reverse=True
    )[:12]

    # Gráfico de Distribución de Carga Fiscal (Costo Puro vs Impuestos Recuperables vs No Clasificado)
    carga_fiscal_chart = {
        'labels': [
            'Costo Neto Deducible',
            'IVA Crédito Fiscal 21%',
            'IVA Crédito Fiscal 10,5%',
            'IVA Crédito Fiscal 27% / Otros',
            'Percepciones Recuperables',
            'Otros Tributos a Clasificar'
        ],
        'values': [
            round(max(0.0, kpis['costo_neto_deducible']), 2),
            round(max(0.0, kpis['iva_21']), 2),
            round(max(0.0, kpis['iva_10_5']), 2),
            round(max(0.0, kpis['iva_27'] + kpis['iva_5'] + kpis['iva_2_5']), 2),
            round(max(0.0, kpis['percep_recuperables_total']), 2),
            round(max(0.0, kpis['otros_pendiente_clasificar']), 2),
        ]
    }

    asiento = build_asiento_contable(kpis, iibb_por_jurisdiccion, mes=mes, sucursal=sucursal)

    return {
        'success': True,
        'kpis': kpis,
        'iibb_por_jurisdiccion': iibb_por_jurisdiccion,
        'carga_fiscal_chart': carga_fiscal_chart,
        'top_proveedores_fiscal': top_proveedores_fiscal,
        'comprobantes': filtered,
        'inconsistencias': [x for x in filtered if x['has_any_alert']],
        'asiento_contable': asiento,
        'reglas_cuit': all_rules,
        'tipos_disponibles': sorted(tipos_disponibles_map.keys()),
        'filtros': {
            'mes': mes or 'all',
            'sucursal': sucursal or 'all',
            'tipo': tipo_filtro or 'all',
            'estado': estado_conciliacion or 'all',
            'q': search_query or ''
        }
    }


def build_asiento_contable(kpis, iibb_por_jurisdiccion=None, mes=None, sucursal=None):
    """
    Genera el Asiento Contable Resumen de Compras del período, garantizando cuadre DEBE == HABER.
    """
    iibb_por_jurisdiccion = iibb_por_jurisdiccion or {}
    lineas = []

    def add_line(codigo, cuenta, detalle, monto, es_haber=False):
        m = round(float(monto or 0), 2)
        if abs(m) <= 0.009:
            return
        # Si el monto neto es negativo (ej. mes con más NC que facturas), invierte DEBE/HABER
        if not es_haber:
            debe = m if m > 0 else 0.0
            haber = abs(m) if m < 0 else 0.0
        else:
            haber = m if m > 0 else 0.0
            debe = abs(m) if m < 0 else 0.0
        lineas.append({
            'codigo': codigo,
            'cuenta': cuenta,
            'detalle': detalle,
            'debe': round(debe, 2),
            'haber': round(haber, 2),
        })

    # DEBE: Costos y Compras Deducibles
    neto_grav = round(kpis.get('neto_gravado_total', 0), 2)
    no_grav_ex = round(kpis.get('neto_no_gravado', 0) + kpis.get('op_exentas', 0), 2)
    comp_bc = round(kpis.get('comprobantes_b_c', 0), 2)
    imp_int = round(kpis.get('imp_internos_no_recup', 0), 2)

    add_line('5.1.01', 'Compras / Mercaderías y Gastos Gravados', 'Base imponible neta (Comprobantes A/M)', neto_grav)
    add_line('5.1.02', 'Gastos No Gravados y Exentos', 'Conceptos no gravados y operaciones exentas', no_grav_ex)
    add_line('5.1.03', 'Compras a Monotributistas / Comp. Tipo B y C', 'Gasto deducible sin crédito fiscal IVA', comp_bc)
    add_line('5.1.04', 'Impuestos Internos y Tasas No Recuperables', 'Imp. internos, tasas viales/municipales, ICL', imp_int)

    # DEBE: Créditos Fiscales y Percepciones (Saldos a Favor / Pagos a Cuenta)
    iva_tot = round(kpis.get('credito_fiscal_iva_total', 0), 2)
    iva_det = f"21%: ${kpis.get('iva_21', 0):,.2f} | 10,5%: ${kpis.get('iva_10_5', 0):,.2f} | 27%: ${kpis.get('iva_27', 0):,.2f}"
    add_line('1.1.04.01', 'IVA Crédito Fiscal', iva_det, iva_tot)
    add_line('1.1.04.02', 'Percepciones IVA a Favor (RG 2408/3337)', 'Saldo a favor de libre disponibilidad', kpis.get('percep_iva', 0))

    if iibb_por_jurisdiccion:
        for idx, (jur, val) in enumerate(sorted(iibb_por_jurisdiccion.items()), start=1):
            add_line(f'1.1.04.03.{idx}', f'Percepciones IIBB — {jur}', 'Pago a cuenta Ingresos Brutos', val)
    else:
        add_line('1.1.04.03', 'Percepciones Ingresos Brutos (IIBB)', 'Pago a cuenta Ingresos Brutos', kpis.get('percep_iibb', 0))

    add_line('1.1.04.04', 'Percepciones Imp. a las Ganancias', 'Pago a cuenta Impuesto a las Ganancias', kpis.get('percep_ganancias', 0))
    add_line('1.1.04.99', 'Otros Tributos Pendientes de Clasificar', 'Partida transitoria hasta cruce OCR / regla CUIT', kpis.get('otros_pendiente_clasificar', 0))

    # HABER: Proveedores (Total Facturado Neto de NC)
    tot_prov = round(kpis.get('total_facturado_neto', 0), 2)
    add_line('2.1.01.01', 'Proveedores (Compras del Período)', 'Neto de Notas de Crédito', tot_prov, es_haber=True)

    tot_debe = round(sum(l['debe'] for l in lineas), 2)
    tot_haber = round(sum(l['haber'] for l in lineas), 2)
    diferencia = round(tot_debe - tot_haber, 2)

    # Si existe una diferencia residual por desvíos matemáticos de ARCA, exponerla en línea de ajuste para auditar
    if abs(diferencia) > 0.01:
        if diferencia > 0:
            lineas.append({
                'codigo': '5.9.99',
                'cuenta': 'Diferencias de Redondeo / Desvíos ARCA',
                'detalle': 'Ajuste por comprobantes con desvío de conciliación',
                'debe': 0.0,
                'haber': abs(diferencia),
            })
        else:
            lineas.append({
                'codigo': '5.9.99',
                'cuenta': 'Diferencias de Redondeo / Desvíos ARCA',
                'detalle': 'Ajuste por comprobantes con desvío de conciliación',
                'debe': abs(diferencia),
                'haber': 0.0,
            })
        tot_debe = round(sum(l['debe'] for l in lineas), 2)
        tot_haber = round(sum(l['haber'] for l in lineas), 2)
        diferencia = round(tot_debe - tot_haber, 2)

    return {
        'periodo': mes or 'Todos los períodos',
        'sucursal': sucursal or 'Todas las sucursales',
        'lineas': lineas,
        'total_debe': tot_debe,
        'total_haber': tot_haber,
        'diferencia': diferencia,
        'cuadrado': abs(diferencia) <= 0.05,
    }


# ==========================================
# EXPORTACIÓN EXCEL MULTI-PESTAÑA (4 HOJAS)
# ==========================================

def generate_fiscal_excel_bytes(fiscal_data):
    """
    Genera un archivo Excel (.xlsx) multi-pestaña de auditoría impositiva:
      1. Resumen DDJJ (KPIs + Alícuotas + Percepciones + Asiento Contable Resumen)
      2. Libro IVA Compras (detalle completo con signo -1 en NC)
      3. Detalle Percepciones (comprobantes con Otros Tributos > 0)
      4. Inconsistencias (desvíos matemáticos, $0, pendientes de clasificar)
    """
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()

    hdr_font = Font(name='Segoe UI', size=10, bold=True, color='FFFFFF')
    hdr_fill = PatternFill(start_color='1E293B', end_color='1E293B', fill_type='solid')
    sec_font = Font(name='Segoe UI', size=11, bold=True, color='0F172A')
    sec_fill = PatternFill(start_color='E2E8F0', end_color='E2E8F0', fill_type='solid')
    tot_font = Font(name='Segoe UI', size=10, bold=True, color='0F172A')
    tot_fill = PatternFill(start_color='EFF6FF', end_color='EFF6FF', fill_type='solid')
    data_font = Font(name='Segoe UI', size=10, color='0F172A')
    nc_font = Font(name='Segoe UI', size=10, bold=True, color='DC2626')
    err_fill = PatternFill(start_color='FEE2E2', end_color='FEE2E2', fill_type='solid')
    warn_fill = PatternFill(start_color='FEF3C7', end_color='FEF3C7', fill_type='solid')
    ok_fill = PatternFill(start_color='DCFCE7', end_color='DCFCE7', fill_type='solid')

    thin = Side(style='thin', color='CBD5E1')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    cur_fmt = '$#,##0.00;-$#,##0.00;$0.00'

    kpis = fiscal_data['kpis']
    comprobantes = fiscal_data['comprobantes']
    inconsistencias = fiscal_data['inconsistencias']
    asiento = fiscal_data['asiento_contable']
    iibb_jur = fiscal_data.get('iibb_por_jurisdiccion') or {}
    filtros = fiscal_data.get('filtros') or {}

    def style_header_row(ws, row_idx, headers_widths):
        ws.row_dimensions[row_idx].height = 26
        for idx, (h_text, width) in enumerate(headers_widths, start=1):
            c = ws.cell(row=row_idx, column=idx, value=h_text)
            c.font = hdr_font
            c.fill = hdr_fill
            c.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            c.border = border
            ws.column_dimensions[get_column_letter(idx)].width = width

    # ------------------------------------------
    # HOJA 1: RESUMEN DDJJ + ASIENTO CONTABLE
    # ------------------------------------------
    ws1 = wb.active
    ws1.title = 'Resumen DDJJ'
    ws1.column_dimensions['A'].width = 38
    ws1.column_dimensions['B'].width = 22
    ws1.column_dimensions['C'].width = 22
    ws1.column_dimensions['D'].width = 42

    ws1['A1'] = f"RESUMEN IMPOSITIVO & DDJJ IVA COMPRAS — Período: {filtros.get('mes', 'Todos')} | Sucursal: {filtros.get('sucursal', 'Todas')}"
    ws1['A1'].font = Font(name='Segoe UI', size=13, bold=True, color='0F172A')
    ws1.merge_cells('A1:D1')
    ws1.row_dimensions[1].height = 28

    # Bloque 1: KPIs Principales
    ws1['A3'] = '1. RESUMEN EJECUTIVO FISCAL'
    ws1['A3'].font = sec_font
    ws1['A3'].fill = sec_fill
    ws1.merge_cells('A3:D3')
    style_header_row(ws1, 4, [('Concepto Fiscal', 38), ('Importe ($)', 22), ('Referencia', 22), ('Observación', 42)])

    resumen_rows = [
        ('Crédito Fiscal IVA Total', kpis['credito_fiscal_iva_total'], f"{kpis['cantidad_comprobantes']} comp.", 'Neto de Notas de Crédito (signo -1)'),
        ('Percepciones Recuperables (Saldo a Favor)', kpis['percep_recuperables_total'], 'IVA + IIBB + Gan.', 'Pagos a cuenta / saldo a favor'),
        ('Costo Neto Deducible', kpis['costo_neto_deducible'], 'Base + B/C + Int.', 'Neto gravado + Exento/No grav. + Comp. B/C + Imp. Internos'),
        ('Otros Tributos Pendientes de Clasificar', kpis['otros_pendiente_clasificar'], f"{kpis['cantidad_otros_pendientes']} comp.", 'Sin OCR ni regla CUIT asignada'),
        ('Total Facturado Bruto (sin NC)', kpis['total_facturado_bruto'], f"{kpis['cantidad_facturas']} facturas", 'Suma comprobantes positivos'),
        ('Notas de Crédito Recibidas (-)', -kpis['total_nc'], f"{kpis['cantidad_nc']} NC", 'Descontadas automáticamente'),
        ('Total Facturado Neto (ARCA)', kpis['total_facturado_neto'], f"{kpis['pct_conciliacion_ocr']}% OCR", f"{kpis['cantidad_con_ocr']} comprobantes conciliados con OCR"),
    ]
    r_idx = 5
    for label, val, ref, obs in resumen_rows:
        ws1.cell(row=r_idx, column=1, value=label).font = tot_font if 'Total Facturado Neto' in label or 'Crédito Fiscal' in label else data_font
        c_val = ws1.cell(row=r_idx, column=2, value=val)
        c_val.number_format = cur_fmt
        c_val.font = tot_font
        c_val.alignment = Alignment(horizontal='right')
        ws1.cell(row=r_idx, column=3, value=ref).font = data_font
        ws1.cell(row=r_idx, column=4, value=obs).font = data_font
        for col in range(1, 5):
            ws1.cell(row=r_idx, column=col).border = border
        r_idx += 1

    # Bloque 2: Discriminación por Alícuota IVA
    r_idx += 1
    ws1.cell(row=r_idx, column=1, value='2. DISCRIMINACIÓN DE BASES Y ALÍCUOTAS IVA').font = sec_font
    ws1.cell(row=r_idx, column=1).fill = sec_fill
    ws1.merge_cells(start_row=r_idx, start_column=1, end_row=r_idx, end_column=4)
    r_idx += 1
    style_header_row(ws1, r_idx, [('Alícuota / Concepto', 38), ('Base Imponible ($)', 22), ('IVA Crédito Fiscal ($)', 22), ('Tratamiento', 42)])
    r_idx += 1

    alic_rows = [
        ('IVA 21%', kpis['neto_grav_21'], kpis['iva_21'], 'Alícuota general'),
        ('IVA 10,5%', kpis['neto_grav_10_5'], kpis['iva_10_5'], 'Alícuota reducida (alimentos/bienes de capital)'),
        ('IVA 27%', kpis['neto_grav_27'], kpis['iva_27'], 'Servicios públicos / telecomunicaciones'),
        ('IVA 5%', kpis['neto_grav_5'], kpis['iva_5'], 'Alícuota diferencial'),
        ('IVA 2,5%', kpis['neto_grav_2_5'], kpis['iva_2_5'], 'Alícuota diferencial'),
        ('Neto Gravado 0%', kpis['neto_grav_0'], 0.0, 'Gravado tasa 0%'),
        ('Neto No Gravado', kpis['neto_no_gravado'], 0.0, 'Costo deducible sin IVA'),
        ('Operaciones Exentas', kpis['op_exentas'], 0.0, 'Costo deducible sin IVA'),
        ('Comprobantes Tipo B / C (sin IVA disc.)', kpis['comprobantes_b_c'], 0.0, 'Gasto directo sin crédito fiscal'),
    ]
    for lbl, base_v, iva_v, trat in alic_rows:
        ws1.cell(row=r_idx, column=1, value=lbl).font = data_font
        cb = ws1.cell(row=r_idx, column=2, value=base_v)
        cb.number_format = cur_fmt
        cb.alignment = Alignment(horizontal='right')
        ci = ws1.cell(row=r_idx, column=3, value=iva_v)
        ci.number_format = cur_fmt
        ci.alignment = Alignment(horizontal='right')
        ws1.cell(row=r_idx, column=4, value=trat).font = data_font
        for col in range(1, 5):
            ws1.cell(row=r_idx, column=col).border = border
        r_idx += 1

    # Bloque 3: Desglose Otros Tributos
    r_idx += 1
    ws1.cell(row=r_idx, column=1, value='3. DESGLOSE DE OTROS TRIBUTOS (RECUPERABLE VS COSTO)').font = sec_font
    ws1.cell(row=r_idx, column=1).fill = sec_fill
    ws1.merge_cells(start_row=r_idx, start_column=1, end_row=r_idx, end_column=4)
    r_idx += 1
    style_header_row(ws1, r_idx, [('Concepto', 38), ('Importe ($)', 22), ('Naturaleza', 22), ('Jurisdicción / Detalle', 42)])
    r_idx += 1
    otros_rows = [
        ('Percepción IVA', kpis['percep_iva'], 'Recuperable', 'Saldo a favor IVA'),
        ('Percepción IIBB (Total)', kpis['percep_iibb'], 'Recuperable', ', '.join(f"{k}: ${v:,.2f}" for k, v in iibb_jur.items()) or 'Sin jurisdicción detallada'),
        ('Percepción Ganancias', kpis['percep_ganancias'], 'Recuperable', 'Pago a cuenta Imp. a las Ganancias'),
        ('Impuestos Internos / Tasas / ICL', kpis['imp_internos_no_recup'], 'Costo No Recuperable', 'Imputado a Costo Neto Deducible'),
        ('Pendiente de Clasificar', kpis['otros_pendiente_clasificar'], 'Pendiente Auditoría', 'No contamina crédito fiscal'),
    ]
    for lbl, val, nat, det in otros_rows:
        ws1.cell(row=r_idx, column=1, value=lbl).font = data_font
        cv = ws1.cell(row=r_idx, column=2, value=val)
        cv.number_format = cur_fmt
        cv.alignment = Alignment(horizontal='right')
        ws1.cell(row=r_idx, column=3, value=nat).font = data_font
        ws1.cell(row=r_idx, column=4, value=det).font = data_font
        for col in range(1, 5):
            ws1.cell(row=r_idx, column=col).border = border
        r_idx += 1

    # Bloque 4: Asiento Contable Resumen
    r_idx += 1
    ws1.cell(row=r_idx, column=1, value='4. ASIENTO CONTABLE RESUMEN DEL PERÍODO').font = sec_font
    ws1.cell(row=r_idx, column=1).fill = sec_fill
    ws1.merge_cells(start_row=r_idx, start_column=1, end_row=r_idx, end_column=4)
    r_idx += 1
    style_header_row(ws1, r_idx, [('Cuenta Contable', 38), ('DEBE ($)', 22), ('HABER ($)', 22), ('Detalle / Imputación', 42)])
    r_idx += 1
    for ln in asiento['lineas']:
        ws1.cell(row=r_idx, column=1, value=f"[{ln['codigo']}] {ln['cuenta']}").font = data_font
        cd = ws1.cell(row=r_idx, column=2, value=ln['debe'])
        cd.number_format = cur_fmt
        cd.alignment = Alignment(horizontal='right')
        ch = ws1.cell(row=r_idx, column=3, value=ln['haber'])
        ch.number_format = cur_fmt
        ch.alignment = Alignment(horizontal='right')
        ws1.cell(row=r_idx, column=4, value=ln['detalle']).font = data_font
        for col in range(1, 5):
            ws1.cell(row=r_idx, column=col).border = border
        r_idx += 1

    ws1.cell(row=r_idx, column=1, value='TOTALES ASIENTO').font = tot_font
    td = ws1.cell(row=r_idx, column=2, value=asiento['total_debe'])
    td.number_format = cur_fmt
    td.font = tot_font
    td.alignment = Alignment(horizontal='right')
    th = ws1.cell(row=r_idx, column=3, value=asiento['total_haber'])
    th.number_format = cur_fmt
    th.font = tot_font
    th.alignment = Alignment(horizontal='right')
    ws1.cell(row=r_idx, column=4, value='CUADRADO OK' if asiento['cuadrado'] else f"DIFERENCIA: ${asiento['diferencia']:,.2f}").font = tot_font
    for col in range(1, 5):
        ws1.cell(row=r_idx, column=col).fill = tot_fill
        ws1.cell(row=r_idx, column=col).border = border

    # ------------------------------------------
    # HOJA 2: LIBRO IVA COMPRAS
    # ------------------------------------------
    ws2 = wb.create_sheet('Libro IVA Compras')
    h2 = [
        ('Fecha', 12), ('Tipo Comprobante', 22), ('Letra', 7), ('Comprobante', 16),
        ('Emisor', 34), ('CUIT', 15), ('Sucursal', 11),
        ('Neto 0%', 13), ('Neto 2,5%', 13), ('IVA 2,5%', 12),
        ('Neto 5%', 13), ('IVA 5%', 12), ('Neto 10,5%', 14), ('IVA 10,5%', 13),
        ('Neto 21%', 15), ('IVA 21%', 14), ('Neto 27%', 14), ('IVA 27%', 13),
        ('Neto Grav. Total', 16), ('No Gravado', 14), ('Op. Exentas', 14),
        ('Otros Tributos', 15), ('Total IVA', 15), ('Imp. Total', 16),
        ('Estado Auditoría', 18)
    ]
    style_header_row(ws2, 1, h2)
    for idx, x in enumerate(comprobantes, start=2):
        vals = [
            x['fecha_emision'], x['tipo_label'], x['letra'], x['comprobante_fmt'],
            x['denominacion_emisor'], x['cuit'], x['sucursal_efectiva'] or '-',
            x['neto_grav_0'], x['neto_grav_2_5'], x['iva_2_5'],
            x['neto_grav_5'], x['iva_5'], x['neto_grav_10_5'], x['iva_10_5'],
            x['neto_grav_21'], x['iva_21'], x['neto_grav_27'], x['iva_27'],
            x['neto_gravado_total'], x['neto_no_gravado'], x['op_exentas'],
            x['otros_tributos'], x['total_iva'], x['imp_total'],
            x['estado_badge']
        ]
        for col_i, val in enumerate(vals, start=1):
            cell = ws2.cell(row=idx, column=col_i, value=val)
            cell.border = border
            cell.font = nc_font if x['is_nc'] else data_font
            if 8 <= col_i <= 24:
                cell.number_format = cur_fmt
                cell.alignment = Alignment(horizontal='right')
            elif col_i in (1, 3, 4, 6, 7, 25):
                cell.alignment = Alignment(horizontal='center')
    ws2.freeze_panes = 'A2'
    if comprobantes:
        ws2.auto_filter.ref = f"A1:{get_column_letter(len(h2))}{len(comprobantes) + 1}"

    # ------------------------------------------
    # HOJA 3: DETALLE PERCEPCIONES & OTROS TRIBUTOS
    # ------------------------------------------
    ws3 = wb.create_sheet('Detalle Percepciones')
    h3 = [
        ('Fecha', 12), ('Tipo', 20), ('Comprobante', 16), ('Emisor', 34), ('CUIT', 15),
        ('Otros Tributos ARCA', 18), ('Origen Imputación', 18),
        ('Percep. IVA', 15), ('Percep. IIBB', 15), ('Jurisdicción IIBB', 20),
        ('Percep. Ganancias', 16), ('Imp. Internos (Costo)', 18), ('Pendiente Clasificar', 18),
        ('Notas', 28)
    ]
    style_header_row(ws3, 1, h3)
    otros_items = [x for x in comprobantes if abs(x['otros_tributos']) > 0.009 or x['otros_origen'] == 'manual']
    for idx, x in enumerate(otros_items, start=2):
        vals = [
            x['fecha_emision'], x['tipo_label'], x['comprobante_fmt'], x['denominacion_emisor'], x['cuit'],
            x['otros_tributos'], x['otros_origen'].upper(),
            x['percep_iva'], x['percep_iibb'], x['percep_iibb_jurisdiccion'] or '-',
            x['percep_ganancias'], x['imp_internos_no_recup'], x['otros_pendiente_clasificar'],
            x['otros_notas']
        ]
        for col_i, val in enumerate(vals, start=1):
            cell = ws3.cell(row=idx, column=col_i, value=val)
            cell.border = border
            cell.font = nc_font if x['is_nc'] else data_font
            if col_i in (6, 8, 9, 11, 12, 13):
                cell.number_format = cur_fmt
                cell.alignment = Alignment(horizontal='right')
            elif col_i in (1, 3, 5, 7, 10):
                cell.alignment = Alignment(horizontal='center')
            if col_i == 13 and abs(x['otros_pendiente_clasificar']) > 0.05:
                cell.fill = warn_fill
    ws3.freeze_panes = 'A2'
    if otros_items:
        ws3.auto_filter.ref = f"A1:{get_column_letter(len(h3))}{len(otros_items) + 1}"

    # ------------------------------------------
    # HOJA 4: INCONSISTENCIAS Y ALERTAS
    # ------------------------------------------
    ws4 = wb.create_sheet('Inconsistencias')
    h4 = [
        ('Fecha', 12), ('Tipo', 20), ('Comprobante', 16), ('Emisor', 34), ('CUIT', 15),
        ('Imp. Total ($)', 16), ('Desvío Matemático ($)', 18), ('Otros Pendiente ($)', 18),
        ('Severidad', 14), ('Detalle de Alertas', 52)
    ]
    style_header_row(ws4, 1, h4)
    for idx, x in enumerate(inconsistencias, start=2):
        sev = 'CRÍTICA' if x['has_critical_alert'] else 'ADVERTENCIA'
        msg = ' | '.join(a['mensaje'] for a in x['alertas'])
        vals = [
            x['fecha_emision'], x['tipo_label'], x['comprobante_fmt'], x['denominacion_emisor'], x['cuit'],
            x['imp_total'], x['diff_matematica'], x['otros_pendiente_clasificar'],
            sev, msg
        ]
        for col_i, val in enumerate(vals, start=1):
            cell = ws4.cell(row=idx, column=col_i, value=val)
            cell.border = border
            cell.font = data_font
            if col_i in (6, 7, 8):
                cell.number_format = cur_fmt
                cell.alignment = Alignment(horizontal='right')
            elif col_i in (1, 3, 5, 9):
                cell.alignment = Alignment(horizontal='center')
            if col_i == 9:
                cell.fill = err_fill if sev == 'CRÍTICA' else warn_fill
                cell.font = tot_font
    ws4.freeze_panes = 'A2'
    if inconsistencias:
        ws4.auto_filter.ref = f"A1:{get_column_letter(len(h4))}{len(inconsistencias) + 1}"

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
