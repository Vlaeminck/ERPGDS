"""
supplier_excel.py — Exportación e Importación Masiva de Proveedores en Excel (.xlsx / .csv)

Fuente compartida para Portal Stakeholders (app_cloud.py) y ERP Desktop (app.py):
- Exporta la lista completa o filtrada de proveedores a un .xlsx con estilo ejecutivo,
  desplegables nativos de Excel para Sucursal y Categoría (Rubro) y una hoja de referencia
  "Catálogo Rubros" con la Taxonomía Atómica v2.
- Importa ediciones masivas y altas nuevas desde .xlsx / .csv con soporte de vista previa
  (dry_run=True), normalización automática vía category_normalizer (impide recrear rubros
  compuestos), alta automática de subcategorías nuevas, transacción atómica en SQLite y
  un único ciclo de sincronización con Firebase Firestore.
"""

import csv
import io
import re
import unicodedata
from datetime import datetime

import db_manager
import category_normalizer


def _strip_accents_lower(text):
    if text is None:
        return ""
    s = unicodedata.normalize("NFKD", str(text).strip().lower())
    return "".join(ch for ch in s if not unicodedata.combining(ch))


def _clean_str(val):
    if val is None:
        return ""
    s = str(val).strip()
    if s.lower() in ("nan", "none", "null"):
        return ""
    return re.sub(r"\s+", " ", s).strip()


def _format_cuit(raw_val):
    s = _clean_str(raw_val)
    if not s or s == "-":
        return ""
    digits = re.sub(r"\D", "", s)
    if len(digits) == 11:
        return f"{digits[:2]}-{digits[2:10]}-{digits[10]}"
    return s


def _parse_sucursal_cell(raw_val):
    """
    Retorna (normalized_sucursal, is_valid).
    Acepta '', '-', '-- Sin asignar --', 'Sin asignar', 'Pinamar' (con o sin emoji), 'Leloir' (con o sin emoji).
    """
    s = _clean_str(raw_val)
    norm = _strip_accents_lower(s)
    # Quitar emojis o símbolos iniciales
    norm_alpha = re.sub(r"[^a-z0-9\s]", "", norm).strip()
    if not norm_alpha or norm_alpha in ("sin asignar", "ninguna", "ninguno", "vacio", "todas", "na"):
        return "", True
    if "pinamar" in norm_alpha:
        return "Pinamar", True
    if "leloir" in norm_alpha:
        return "Leloir", True
    return "", False


def export_suppliers_excel(sucursal="", categoria="", subcategoria="", q=""):
    """
    Genera un libro Excel (.xlsx) en memoria con dos hojas:
      1. 'Proveedores': padrón editable con ID, Razón Social, CUIT, Sucursal (lista),
         Categoría (lista), Subcategoría, Alias, Código CLAE y Rubro ARCA/Comercial.
      2. 'Catálogo Rubros': categorías raíz atómicas vigentes y sus subcategorías + guía de edición.
    Retorna (BytesIO, filename, count).
    """
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    suppliers = db_manager.get_all_unique_suppliers()
    tree = db_manager.get_categories_tree()

    # Aplicar filtros opcionales si el usuario pidió exportar la vista filtrada
    suc_f = _clean_str(sucursal)
    cat_f = _clean_str(categoria)
    sub_f = _clean_str(subcategoria)
    q_f = _strip_accents_lower(q)

    filtered = []
    for p in suppliers:
        p_suc = _clean_str(p.get("sucursal"))
        p_cat = _clean_str(p.get("categoria")) or "General"
        p_sub = _clean_str(p.get("subcategoria"))

        if suc_f and suc_f.lower() != "all":
            if suc_f.lower() == "sin_asignar":
                if p_suc != "":
                    continue
            elif p_suc.lower() != suc_f.lower():
                continue

        if cat_f and cat_f.lower() != "all":
            if p_cat.lower() != cat_f.lower():
                continue

        if sub_f and sub_f.lower() != "all":
            if sub_f == "__none__":
                if p_sub != "":
                    continue
            elif p_sub.lower() != sub_f.lower():
                continue

        if q_f:
            haystack = " ".join([
                _strip_accents_lower(p.get("nombre")),
                _strip_accents_lower(p.get("alias")),
                _strip_accents_lower(p.get("cuit")),
                _strip_accents_lower(p_cat),
                _strip_accents_lower(p_sub),
                _strip_accents_lower(p_suc or "sin asignar"),
            ])
            if q_f not in haystack:
                continue

        filtered.append(p)

    wb = openpyxl.Workbook()

    # Estilos ejecutivos Impeccable Light
    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    sub_header_fill = PatternFill(start_color="EFF6FF", end_color="EFF6FF", fill_type="solid")
    sub_header_font = Font(name="Calibri", size=10, bold=True, color="1D4ED8")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    id_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
    id_font = Font(name="Calibri", size=10, color="64748B")
    body_font = Font(name="Calibri", size=10, color="0F172A")
    bold_font = Font(name="Calibri", size=10, bold=True, color="0F172A")
    muted_font = Font(name="Calibri", size=10, color="475569")
    thin_side = Side(style="thin", color="E2E8F0")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    # ==========================================================
    # HOJA 1: Proveedores (Editable / Reporte)
    # ==========================================================
    ws = wb.active
    ws.title = "Proveedores"
    ws.views.sheetView[0].showGridLines = True

    headers = [
        "ID",
        "Razón Social Oficial",
        "CUIT",
        "Sucursal",
        "Categoría (Rubro)",
        "Subcategoría",
        "Nombre de Fantasía (Alias)",
        "Código CLAE",
        "Rubro ARCA / Comercial",
    ]
    ws.append(headers)
    ws.row_dimensions[1].height = 26

    for col_idx in range(1, len(headers) + 1):
        c = ws.cell(row=1, column=col_idx)
        c.fill = header_fill
        c.font = header_font
        c.alignment = Alignment(horizontal="center" if col_idx in (1, 3, 4, 8) else "left", vertical="center")
        c.border = cell_border

    for r_idx, p in enumerate(filtered, start=2):
        arca = p.get("arca_info") if isinstance(p.get("arca_info"), dict) else {}
        clae = _clean_str(arca.get("codigo_actividad_principal"))
        rubro_arca = _clean_str(arca.get("rubro_comercial") or arca.get("rubro_principal_arca"))

        row_vals = [
            int(p["id"]) if p.get("id") is not None else "",
            _clean_str(p.get("nombre")),
            _clean_str(p.get("cuit")),
            _clean_str(p.get("sucursal")),
            _clean_str(p.get("categoria")) or "General",
            _clean_str(p.get("subcategoria")),
            _clean_str(p.get("alias")),
            clae,
            rubro_arca,
        ]
        ws.append(row_vals)
        is_zebra = (r_idx % 2 == 0)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=r_idx, column=col_idx)
            cell.border = cell_border
            if col_idx == 1:
                cell.fill = id_fill
                cell.font = id_font
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx == 2:
                if is_zebra:
                    cell.fill = zebra_fill
                cell.font = bold_font
                cell.alignment = Alignment(horizontal="left", vertical="center")
            elif col_idx in (3, 4, 8):
                if is_zebra:
                    cell.fill = zebra_fill
                cell.font = body_font if col_idx != 8 else muted_font
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx == 9:
                if is_zebra:
                    cell.fill = zebra_fill
                cell.font = muted_font
                cell.alignment = Alignment(horizontal="left", vertical="center")
            else:
                if is_zebra:
                    cell.fill = zebra_fill
                cell.font = body_font
                cell.alignment = Alignment(horizontal="left", vertical="center")

    col_widths = {
        1: 9,
        2: 38,
        3: 16,
        4: 14,
        5: 20,
        6: 26,
        7: 26,
        8: 13,
        9: 48,
    }
    for col_idx, width in col_widths.items():
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    last_row = max(2, len(filtered) + 1)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:I{last_row}"

    # ==========================================================
    # HOJA 2: Catálogo Rubros (Fuente de desplegables + Guía)
    # ==========================================================
    ws_cat = wb.create_sheet(title="Catálogo Rubros")
    ws_cat.append(["Categoría Raíz", "Subcategorías Vigentes", "", "Guía rápida para Edición Masiva e Importación"])
    ws_cat.row_dimensions[1].height = 24
    for col_idx in (1, 2, 4):
        c = ws_cat.cell(row=1, column=col_idx)
        c.fill = header_fill if col_idx in (1, 2) else sub_header_fill
        c.font = header_font if col_idx in (1, 2) else sub_header_font
        c.alignment = Alignment(horizontal="left", vertical="center")
        c.border = cell_border

    cat_names_sorted = []
    for cat in sorted(tree, key=lambda x: _strip_accents_lower(x.get("nombre"))):
        c_nom = _clean_str(cat.get("nombre"))
        if not c_nom:
            continue
        subs = sorted(
            [_clean_str(s.get("nombre")) for s in (cat.get("subcategorias") or []) if _clean_str(s.get("nombre"))],
            key=_strip_accents_lower,
        )
        cat_names_sorted.append((c_nom, ", ".join(subs)))

    guide_lines = [
        "1. Editá las columnas Sucursal, Categoría (Rubro), Subcategoría o Nombre de Fantasía (Alias) en la hoja 'Proveedores'.",
        "2. No modifiques la columna ID en proveedores existentes (asegura coincidencia exacta al importar).",
        "3. Para dar de alta un proveedor nuevo, dejá ID vacío y completá Razón Social Oficial (+ CUIT/Sucursal/Rubro).",
        "4. Usá el desplegable de Categoría (raíces únicas de 1 palabra). Si escribís una categoría compuesta, el ERP la normalizará automáticamente.",
        "5. Las subcategorías nuevas válidas que escribas se crearán automáticamente en el ERP al confirmar la importación.",
        "6. Al subir el archivo en 'Importar Excel', verás primero una vista previa de cambios antes de guardar y sincronizar con Firebase.",
    ]

    total_cat_rows = max(len(cat_names_sorted), len(guide_lines))
    for i in range(total_cat_rows):
        row_num = i + 2
        if i < len(cat_names_sorted):
            c_nom, subs_str = cat_names_sorted[i]
            c1 = ws_cat.cell(row=row_num, column=1, value=c_nom)
            c2 = ws_cat.cell(row=row_num, column=2, value=subs_str)
            c1.font = bold_font
            c2.font = body_font
            c1.border = cell_border
            c2.border = cell_border
        if i < len(guide_lines):
            cg = ws_cat.cell(row=row_num, column=4, value=guide_lines[i])
            cg.font = muted_font

    ws_cat.column_dimensions["A"].width = 22
    ws_cat.column_dimensions["B"].width = 68
    ws_cat.column_dimensions["C"].width = 4
    ws_cat.column_dimensions["D"].width = 96
    ws_cat.freeze_panes = "A2"

    # Validaciones de datos desplegables en la hoja Proveedores (hasta 300 filas extra para altas)
    dv_end_row = max(last_row + 300, 500)
    dv_suc = DataValidation(type="list", formula1='"Pinamar,Leloir"', allow_blank=True)
    dv_suc.promptTitle = "Sucursal"
    dv_suc.prompt = "Elegí Pinamar, Leloir o dejá vacío (Sin asignar)"
    ws.add_data_validation(dv_suc)
    dv_suc.add(f"D2:D{dv_end_row}")

    if cat_names_sorted:
        cat_last_row = len(cat_names_sorted) + 1
        dv_cat = DataValidation(
            type="list",
            formula1=f"='Catálogo Rubros'!$A$2:$A${cat_last_row}",
            allow_blank=True,
        )
        dv_cat.promptTitle = "Categoría (Rubro)"
        dv_cat.prompt = "Elegí una categoría raíz canónica del catálogo"
        ws.add_data_validation(dv_cat)
        dv_cat.add(f"E2:E{dv_end_row}")

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    date_tag = datetime.now().strftime("%Y%m%d")
    filename = f"Proveedores_ERP_GDS_{date_tag}.xlsx"
    return buf, filename, len(filtered)


def _read_tabular_rows(file_bytes, filename=""):
    """Lee filas como lista de listas desde .xlsx/.xlsm o .csv."""
    fn_lower = str(filename or "").lower()
    if fn_lower.endswith(".csv"):
        text = None
        for enc in ("utf-8-sig", "utf-8", "latin-1", "cp1252"):
            try:
                text = file_bytes.decode(enc)
                break
            except Exception:
                continue
        if text is None:
            raise ValueError("No se pudo decodificar el archivo CSV.")
        sample = text[:4096]
        delim = ";" if sample.count(";") > sample.count(",") else ","
        reader = csv.reader(io.StringIO(text), delimiter=delim)
        return [list(r) for r in reader]

    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    ws = wb["Proveedores"] if "Proveedores" in wb.sheetnames else wb.active
    rows = []
    for r in ws.iter_rows(values_only=True):
        rows.append(list(r))
    return rows


def _detect_columns(rows):
    """
    Detecta la fila de encabezados (primeras 6 filas) y mapea índices de columnas:
    id, nombre, cuit, sucursal, categoria, subcategoria, alias.
    """
    aliases = {
        "id": {"id", "prov id", "proveedor id"},
        "nombre": {
            "razon social oficial", "razon social", "proveedor", "nombre",
            "denominacion", "denominacion emisor", "empresa",
        },
        "cuit": {"cuit", "nro doc", "nro doc emisor", "documento"},
        "sucursal": {"sucursal", "local", "sede"},
        "categoria": {"categoria (rubro)", "categoria", "rubro", "rubro principal", "categoria principal"},
        "subcategoria": {"subcategoria", "subrubro", "sub rubro", "sub categoria"},
        "alias": {"nombre de fantasia (alias)", "nombre de fantasia", "alias", "fantasia", "nombre comercial"},
    }

    for row_idx in range(min(6, len(rows))):
        raw_row = rows[row_idx]
        col_map = {}
        for c_idx, cell_val in enumerate(raw_row):
            h = _strip_accents_lower(cell_val)
            h_clean = re.sub(r"\s+", " ", h).strip()
            if not h_clean:
                continue
            for field, synonyms in aliases.items():
                if field in col_map:
                    continue
                if h_clean in synonyms:
                    col_map[field] = c_idx
                    break
        # Requiere al menos 'nombre' o 'id' más algún campo editable
        has_key = ("nombre" in col_map) or ("id" in col_map)
        has_editable = any(k in col_map for k in ("categoria", "subcategoria", "alias", "sucursal", "cuit"))
        if has_key and has_editable:
            return row_idx, col_map

    return -1, {}


def import_suppliers_excel(file_bytes, filename="", dry_run=False, sync_firebase=True):
    """
    Procesa un archivo Excel (.xlsx) o CSV de proveedores.
    - dry_run=True: calcula vista previa sin escribir en SQLite ni Firestore.
    - dry_run=False: aplica actualizaciones y altas en una transacción SQLite y dispara Firebase Sync.
    """
    if not file_bytes:
        return {"success": False, "message": "El archivo está vacío."}, 400

    try:
        rows = _read_tabular_rows(file_bytes, filename=filename)
    except Exception as e:
        return {"success": False, "message": f"No se pudo leer el archivo Excel/CSV: {e}"}, 400

    if not rows:
        return {"success": False, "message": "El archivo no contiene filas."}, 400

    header_idx, col_map = _detect_columns(rows)
    if header_idx < 0:
        return {
            "success": False,
            "message": (
                "No se reconocieron los encabezados esperados. Exportá primero la plantilla desde "
                "'Exportar Excel' o asegurate de incluir columnas como 'Razón Social Oficial', 'Categoría (Rubro)', 'Subcategoría', 'Sucursal' o 'Alias'."
            ),
        }, 400

    existing_suppliers = db_manager.get_all_unique_suppliers()
    by_id = {}
    by_name = {}
    by_cuit = {}
    for sup in existing_suppliers:
        sid = sup.get("id")
        if sid is not None:
            by_id[int(sid)] = sup
        snom = _clean_str(sup.get("nombre")).lower()
        if snom:
            by_name[snom] = sup
        cuit_digits = re.sub(r"\D", "", str(sup.get("cuit") or ""))
        if len(cuit_digits) == 11:
            by_cuit.setdefault(cuit_digits, []).append(sup)

    cat_tree = db_manager.get_categories_tree()
    existing_main_norms = {_strip_accents_lower(c.get("nombre")) for c in cat_tree if _clean_str(c.get("nombre"))}
    existing_sub_pairs = set()
    for c in cat_tree:
        cn = _strip_accents_lower(c.get("nombre"))
        for s in (c.get("subcategorias") or []):
            sn = _strip_accents_lower(s.get("nombre"))
            if cn and sn:
                existing_sub_pairs.add((cn, sn))

    def get_cell(row, field):
        idx = col_map.get(field)
        if idx is None or idx >= len(row):
            return None
        return row[idx]

    updates = []
    inserts = []
    warnings = []
    normalizations = []
    new_cats_needed = set()
    new_subs_needed = set()
    unchanged_count = 0
    total_data_rows = 0
    seen_ids = set()
    seen_new_names = set()

    for r_idx in range(header_idx + 1, len(rows)):
        row = rows[r_idx]
        excel_row_num = r_idx + 1
        # Saltar filas completamente vacías
        if not any(_clean_str(v) for v in row):
            continue
        total_data_rows += 1

        raw_id = _clean_str(get_cell(row, "id"))
        raw_name = _clean_str(get_cell(row, "nombre"))
        raw_cuit = get_cell(row, "cuit")
        raw_suc = get_cell(row, "sucursal")
        raw_cat = get_cell(row, "categoria")
        raw_sub = get_cell(row, "subcategoria")
        raw_alias = get_cell(row, "alias")

        # 1. Resolver proveedor existente (ID -> Razón Social -> CUIT único)
        matched = None
        if raw_id:
            try:
                id_int = int(float(raw_id))
                matched = by_id.get(id_int)
            except Exception:
                matched = None
        if not matched and raw_name:
            matched = by_name.get(raw_name.lower())
        if not matched and raw_cuit is not None:
            cdig = re.sub(r"\D", "", _clean_str(raw_cuit))
            if len(cdig) == 11 and len(by_cuit.get(cdig, [])) == 1:
                matched = by_cuit[cdig][0]

        # 2. Validar y normalizar campos entrantes
        cuit_clean = _format_cuit(raw_cuit) if "cuit" in col_map else None
        alias_clean = _clean_str(raw_alias) if "alias" in col_map else None

        suc_clean = None
        if "sucursal" in col_map:
            parsed_suc, suc_ok = _parse_sucursal_cell(raw_suc)
            if suc_ok:
                suc_clean = parsed_suc
            else:
                warnings.append(f"Fila {excel_row_num} ({raw_name or raw_id}): sucursal '{_clean_str(raw_suc)}' no válida (usar Pinamar, Leloir o vacío); se conservó el valor actual.")

        cat_provided = ("categoria" in col_map) and (_clean_str(raw_cat) != "")
        sub_provided = ("subcategoria" in col_map)

        if matched:
            pid = int(matched["id"])
            if pid in seen_ids:
                warnings.append(f"Fila {excel_row_num} ({matched['nombre']}): proveedor duplicado en el archivo; se omitió esta fila repetida.")
                continue
            seen_ids.add(pid)

            old_cuit = _clean_str(matched.get("cuit"))
            old_suc = _clean_str(matched.get("sucursal"))
            old_cat = _clean_str(matched.get("categoria")) or "General"
            old_sub = _clean_str(matched.get("subcategoria"))
            old_alias = _clean_str(matched.get("alias"))

            final_cuit = cuit_clean if (cuit_clean is not None and cuit_clean != "") else old_cuit
            final_suc = suc_clean if suc_clean is not None else old_suc
            final_alias = alias_clean if alias_clean is not None else old_alias

            if cat_provided:
                raw_cat_str = _clean_str(raw_cat)
                raw_sub_str = _clean_str(raw_sub) if sub_provided else old_sub
                if db_manager.is_generic_category(raw_cat_str):
                    final_cat = "General"
                    final_sub = ""
                else:
                    norm = category_normalizer.normalize_category_pair(raw_cat_str, raw_sub_str, existing_tree=cat_tree)
                    final_cat = norm["categoria"]
                    final_sub = norm["subcategoria"]
                    if norm["normalizado"] and norm["normalizado_desde"]:
                        normalizations.append(f"{matched['nombre']}: {norm['normalizado_desde']}")
            elif sub_provided:
                raw_sub_str = _clean_str(raw_sub)
                if raw_sub_str and not db_manager.is_generic_category(old_cat):
                    norm = category_normalizer.normalize_category_pair(old_cat, raw_sub_str, existing_tree=cat_tree)
                    final_cat = norm["categoria"]
                    final_sub = norm["subcategoria"]
                else:
                    final_cat = old_cat
                    final_sub = "" if raw_sub_str == "" else raw_sub_str
            else:
                final_cat = old_cat
                final_sub = old_sub

            if final_cat and not db_manager.is_generic_category(final_cat):
                fc_norm = _strip_accents_lower(final_cat)
                if fc_norm not in existing_main_norms:
                    new_cats_needed.add(final_cat)
                if final_sub:
                    fs_norm = _strip_accents_lower(final_sub)
                    if (fc_norm, fs_norm) not in existing_sub_pairs:
                        new_subs_needed.add((final_cat, final_sub))

            diffs = []
            if final_suc != old_suc:
                diffs.append(f"Sucursal: {old_suc or 'Sin asignar'} → {final_suc or 'Sin asignar'}")
            if final_cat != old_cat or final_sub != old_sub:
                o_lbl = f"{old_cat}{(' > ' + old_sub) if old_sub else ''}"
                n_lbl = f"{final_cat}{(' > ' + final_sub) if final_sub else ''}"
                diffs.append(f"Rubro: {o_lbl} → {n_lbl}")
            if final_alias != old_alias:
                diffs.append(f"Alias: {old_alias or '(vacío)'} → {final_alias or '(vacío)'}")
            if final_cuit != old_cuit:
                diffs.append(f"CUIT: {old_cuit or '-'} → {final_cuit}")

            if not diffs:
                unchanged_count += 1
                continue

            updates.append({
                "id": pid,
                "nombre": matched["nombre"],
                "cuit": final_cuit,
                "sucursal": final_suc,
                "categoria": final_cat,
                "subcategoria": final_sub,
                "alias": final_alias,
                "cat_changed": (final_cat != old_cat or final_sub != old_sub),
                "suc_changed": (final_suc != old_suc),
                "diffs": diffs,
            })
        else:
            # Alta de proveedor nuevo (requiere Razón Social Oficial)
            if not raw_name:
                warnings.append(f"Fila {excel_row_num}: sin ID válido ni Razón Social Oficial; fila omitida.")
                continue
            if raw_name.lower() in seen_new_names:
                warnings.append(f"Fila {excel_row_num} ({raw_name}): alta duplicada en el archivo; omitida.")
                continue
            seen_new_names.add(raw_name.lower())

            raw_cat_str = _clean_str(raw_cat) if cat_provided else "General"
            raw_sub_str = _clean_str(raw_sub) if sub_provided else ""
            if db_manager.is_generic_category(raw_cat_str):
                final_cat, final_sub = "General", ""
            else:
                norm = category_normalizer.normalize_category_pair(raw_cat_str, raw_sub_str, existing_tree=cat_tree)
                final_cat, final_sub = norm["categoria"], norm["subcategoria"]
                if norm["normalizado"] and norm["normalizado_desde"]:
                    normalizations.append(f"{raw_name} (nuevo): {norm['normalizado_desde']}")

            if final_cat and not db_manager.is_generic_category(final_cat):
                fc_norm = _strip_accents_lower(final_cat)
                if fc_norm not in existing_main_norms:
                    new_cats_needed.add(final_cat)
                if final_sub:
                    fs_norm = _strip_accents_lower(final_sub)
                    if (fc_norm, fs_norm) not in existing_sub_pairs:
                        new_subs_needed.add((final_cat, final_sub))

            inserts.append({
                "nombre": raw_name,
                "cuit": cuit_clean or "",
                "sucursal": suc_clean or "",
                "categoria": final_cat,
                "subcategoria": final_sub,
                "alias": alias_clean or "",
                "diffs": [
                    f"Nuevo proveedor · Rubro: {final_cat}{(' > ' + final_sub) if final_sub else ''}"
                    + (f" · Sucursal: {suc_clean}" if suc_clean else "")
                    + (f" · Alias: {alias_clean}" if alias_clean else "")
                ],
            })

    sample_changes = []
    for u in updates[:60]:
        sample_changes.append({"tipo": "actualizar", "nombre": u["nombre"], "detalle": " | ".join(u["diffs"])})
    for ins in inserts[:25]:
        sample_changes.append({"tipo": "nuevo", "nombre": ins["nombre"], "detalle": " | ".join(ins["diffs"])})

    summary = {
        "success": True,
        "dry_run": bool(dry_run),
        "total_filas": total_data_rows,
        "a_actualizar": len(updates),
        "nuevos": len(inserts),
        "sin_cambios": unchanged_count,
        "categorias_a_crear": sorted(new_cats_needed),
        "subcategorias_a_crear": [f"{c} > {s}" for c, s in sorted(new_subs_needed)],
        "normalizaciones": normalizations[:25],
        "normalizaciones_total": len(normalizations),
        "advertencias": warnings[:25],
        "advertencias_total": len(warnings),
        "cambios_muestra": sample_changes,
    }

    if dry_run or (len(updates) == 0 and len(inserts) == 0):
        if not dry_run:
            summary["message"] = "No se detectaron cambios para aplicar en el archivo."
        return summary, 200

    # ==========================================================
    # APLICACIÓN ATÓMICA EN SQLITE + FIREBASE SYNC
    # ==========================================================
    # 1. Asegurar categorías y subcategorías nuevas en categorias_gastos
    main_by_norm = {_strip_accents_lower(c.get("nombre")): c for c in cat_tree if _clean_str(c.get("nombre"))}
    for cat_nom in sorted(new_cats_needed):
        ico, clr = category_normalizer.CANONICAL_ROOT_ICONS_COLORS.get(cat_nom, ("fa-tag", "#2563eb"))
        saved_c = db_manager.save_category(cat_nom, padre_id=None, icono=ico, color=clr)
        main_by_norm[_strip_accents_lower(saved_c["nombre"])] = saved_c

    for cat_nom, sub_nom in sorted(new_subs_needed):
        p_obj = main_by_norm.get(_strip_accents_lower(cat_nom))
        if not p_obj:
            ico, clr = category_normalizer.CANONICAL_ROOT_ICONS_COLORS.get(cat_nom, ("fa-tag", "#2563eb"))
            p_obj = db_manager.save_category(cat_nom, padre_id=None, icono=ico, color=clr)
            main_by_norm[_strip_accents_lower(p_obj["nombre"])] = p_obj
        db_manager.save_category(
            sub_nom,
            padre_id=p_obj["id"],
            padre_nombre=p_obj["nombre"],
            icono="fa-tag",
            color="#64748b",
        )

    # 2. Actualizar e insertar proveedores en una sola transacción SQLite
    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    try:
        for u in updates:
            set_clauses = [
                "cuit = ?",
                "sucursal = ?",
                "categoria = ?",
                "subcategoria = ?",
                "alias = ?",
                "updated_at = ?",
                "sync_status = 0",
            ]
            params = [u["cuit"], u["sucursal"], u["categoria"], u["subcategoria"], u["alias"], now_iso]
            if u["cat_changed"]:
                set_clauses.append("categoria_updated_at = ?")
                params.append(now_iso)
            if u["suc_changed"]:
                set_clauses.append("sucursal_updated_at = ?")
                params.append(now_iso)
            params.append(u["id"])
            cursor.execute(f"UPDATE proveedores SET {', '.join(set_clauses)} WHERE id = ?", params)

        for ins in inserts:
            det_uuid = db_manager.get_deterministic_supplier_uuid(ins["nombre"])
            cat_ts = now_iso if not db_manager.is_generic_category(ins["categoria"]) else ""
            suc_ts = now_iso if ins["sucursal"] else ""
            cursor.execute(
                """
                INSERT INTO proveedores (
                    nombre, cuit, categoria, subcategoria, sucursal, alias,
                    keywords, detalles, is_deleted, uuid, updated_at,
                    categoria_updated_at, sucursal_updated_at, sync_status
                ) VALUES (?, ?, ?, ?, ?, ?, '[]', '{}', 0, ?, ?, ?, ?, 0)
                """,
                (
                    ins["nombre"],
                    ins["cuit"],
                    ins["categoria"],
                    ins["subcategoria"],
                    ins["sucursal"],
                    ins["alias"],
                    det_uuid,
                    now_iso,
                    cat_ts,
                    suc_ts,
                ),
            )

        conn.commit()
    finally:
        conn.close()

    # 3. Sincronizar con Firebase Firestore en un único ciclo
    if sync_firebase:
        try:
            import firebase_sync
            firebase_sync.sync_cycle(force_pull=False)
        except Exception as e_sync:
            print(f"[supplier_excel] Aviso sincronizando importación con Firebase: {e_sync}", flush=True)

    summary["message"] = (
        f"Importación completada: {len(updates)} proveedor(es) actualizado(s), "
        f"{len(inserts)} nuevo(s), {unchanged_count} sin cambios."
    )
    summary["categorias_tree"] = db_manager.get_categories_tree()
    return summary, 200
