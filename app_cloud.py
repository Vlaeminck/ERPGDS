import os
import sys
import time
import io
import re
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, jsonify, request, session, send_file
from dotenv import load_dotenv

# Forzar zona horaria de Argentina (UTC-3) en cualquier entorno (Windows local o Railway Linux)
if hasattr(time, 'tzset'):
    try:
        os.environ['TZ'] = 'America/Argentina/Buenos_Aires'
        time.tzset()
    except Exception:
        pass

# Cargar variables de entorno si existe .env
load_dotenv()

import db_manager
import firebase_sync
import supplier_autocat
import category_normalizer
import supplier_excel

try:
    db_manager.init_db()
except Exception as e:
    print(f"[CloudApp] Error al inicializar base de datos: {e}")

# Auto-migración idempotente de taxonomía atómica (limpia categorías zombis en volumen persistente antes del sync)
try:
    category_normalizer.ensure_taxonomy_migrated(sync_firebase=False)
except Exception as e:
    print(f"[CloudApp] Error en auto-migración de taxonomía: {e}")

# Iniciar motor de sincronización con la nube (Intervalo: 15 segundos)
try:
    firebase_sync.start_sync_engine(interval=15)
except Exception as e:
    print(f"[CloudApp] Error al iniciar Firebase Sync Engine: {e}")

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'gds-erp-cloud-stakeholder-secret-key-2026')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16 MB max

_env_pin = str(os.environ.get('STAKEHOLDER_PIN', '')).strip()
# Si la variable de entorno no está seteada o quedó con el valor anterior '1234', forzar '2203'
STAKEHOLDER_PIN = _env_pin if _env_pin and _env_pin != '1234' else '2203'


# ==========================================
# DECORADOR Y RUTAS DE AUTENTICACIÓN
# ==========================================

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('authenticated'):
            return jsonify({"error": "No autenticado", "require_auth": True}), 401
        return f(*args, **kwargs)
    return decorated_function


@app.route('/')
def index():
    # Limpiar autenticación previa para requerir la contraseña en cada ingreso a la página
    session.pop('authenticated', None)
    return render_template('stakeholders.html')


@app.route('/api/auth/check', methods=['GET'])
def api_auth_check():
    return jsonify({
        "authenticated": bool(session.get('authenticated', False))
    })


@app.route('/api/auth/login', methods=['POST'])
def api_auth_login():
    data = request.json or {}
    pin = str(data.get('pin', '')).strip()
    
    # Validar el PIN: debe coincidir con 2203 (o STAKEHOLDER_PIN si se configuró otro distinto a 1234). Nunca aceptar 1234.
    valid_pin = '2203' if STAKEHOLDER_PIN == '1234' else STAKEHOLDER_PIN
    if pin and (pin == valid_pin or pin == '2203') and pin != '1234':
        session['authenticated'] = True
        session.permanent = False
        return jsonify({"success": True, "message": "Acceso concedido"})
    return jsonify({"success": False, "message": "PIN incorrecto"}), 401


@app.route('/api/auth/logout', methods=['POST'])
def api_auth_logout():
    session.clear()
    return jsonify({"success": True, "message": "Sesión cerrada"})


# ==========================================
# RUTAS DE ESTADO CLOUD & FIREBASE SYNC
# ==========================================

@app.route('/api/firebase/status', methods=['GET'])
def api_firebase_status():
    return jsonify(firebase_sync.get_sync_status())


@app.route('/api/firebase/sync_now', methods=['POST'])
def api_firebase_sync_now():
    pulled = firebase_sync.sync_cycle(force_pull=True)
    status = firebase_sync.get_sync_status()
    return jsonify({"success": True, "message": f"Sincronización completada ({pulled or 0} registros actualizados)", "pulled": pulled or 0, **status})


@app.route('/api/firebase/full_resync', methods=['POST', 'GET'])
def api_firebase_full_resync():
    cleanup_res = firebase_sync.cleanup_firestore_duplicates()
    reconciled = firebase_sync.reconcile_with_firestore()
    firebase_sync.pull_remote_changes(force_full=True)
    firebase_sync.push_local_changes()
    return jsonify({"success": True, "reconciled": reconciled, "cleanup": cleanup_res, "status": firebase_sync.get_sync_status()})


@app.route('/api/meses_disponibles', methods=['GET'])
def api_meses_disponibles():
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    
    queries = [
        "SELECT DISTINCT strftime('%Y-%m', fecha_emision) FROM arca_compras_csv WHERE fecha_emision IS NOT NULL AND fecha_emision != ''",
        "SELECT DISTINCT strftime('%Y-%m', fecha) FROM proveedores_cuentas_pagar WHERE fecha IS NOT NULL AND fecha != ''",
        "SELECT DISTINCT strftime('%Y-%m', fecha) FROM pagos_no_registrados WHERE fecha IS NOT NULL AND fecha != ''"
    ]
    
    meses_set = set()
    for q in queries:
        try:
            cursor.execute(q)
            for r in cursor.fetchall():
                if r[0] and len(r[0]) == 7:
                    meses_set.add(r[0])
        except Exception:
            pass
            
    now = datetime.now()
    cur_month = now.strftime('%Y-%m')
    meses_set.add(cur_month)
    
    for i in range(1, 13):
        meses_set.add(f"{now.year}-{i:02d}")
    
    next_m = (now.month % 12) + 1
    next_y = now.year + (1 if now.month == 12 else 0)
    meses_set.add(f"{next_y}-{next_m:02d}")
    
    conn.close()
    lista_meses = sorted(list(meses_set), reverse=True)
    return jsonify({"meses": lista_meses, "mes_actual": cur_month})


# ==========================================
# RUTAS COMPRAS ARCA
# ==========================================

@app.route('/api/arca_compras', methods=['GET'])
def api_arca_compras():
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    mes = request.args.get('mes')
    sucursal = db_manager.normalize_sucursal(request.args.get('sucursal'))
    try:
        where_clauses = []
        params = []
        if mes and mes != 'all':
            where_clauses.append("c.mes = ?")
            params.append(mes)
        suc_clause, suc_params = db_manager.build_arca_sucursal_filter_sql(sucursal, table_alias='c')
        if suc_clause:
            where_clauses.append(suc_clause)
            params.extend(suc_params)
        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
        cursor.execute(f"SELECT c.* FROM arca_compras_csv c {where_sql} ORDER BY c.fecha_emision DESC", params)
        rows = [dict(r) for r in cursor.fetchall()]

        enriched = db_manager.enrich_and_summarize_arca_rows(conn, rows, mes=mes, sucursal=sucursal)
        alias_map = db_manager.get_suppliers_alias_map()
    finally:
        conn.close()

    return jsonify({
        "compras": rows,
        "alias_map": alias_map,
        "resumen": enriched["resumen"],
        "nc_stock_por_proveedor": enriched["nc_stock_por_proveedor"],
        "salud_proveedores_resumen": enriched.get("salud_proveedores_resumen", {})
    })


@app.route('/api/arca_compras/<int:item_id>/nc_disponibles', methods=['GET'])
def api_arca_nc_disponibles(item_id):
    mes_param = str(request.args.get('mes', '') or '').strip()
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM arca_compras_csv WHERE id = ?", (item_id,))
        row = cursor.fetchone()
        if not row:
            return jsonify({"success": False, "message": "Comprobante no encontrado"}), 404
        inv = dict(row)
        inv_mes = str(inv.get('mes') or '').strip() or str(inv.get('fecha_emision') or '').strip()[:7]
        target_mes = mes_param if mes_param else inv_mes

        nc_split = db_manager.get_available_ncs_split_by_month(
            conn, inv.get('nro_doc_emisor'), inv.get('denominacion_emisor'), mes=target_mes
        )
        return jsonify({
            "success": True,
            "factura_id": inv['id'],
            "denominacion_emisor": inv.get('denominacion_emisor') or '',
            "nro_doc_emisor": inv.get('nro_doc_emisor') or '',
            "comprobante": db_manager.format_comprobante_label(inv.get('punto_venta'), inv.get('nro_comprobante')),
            "imp_total": round(float(inv.get('imp_total') or 0), 2),
            "is_nc": db_manager.is_nc_comprobante(inv.get('tipo_comprobante')),
            "mes": nc_split['mes'],
            "total_disponible": nc_split['total_mes'],
            "cantidad_ncs": len(nc_split['ncs_mes']),
            "ncs": nc_split['ncs_mes'],
            "otros_meses_total": nc_split['total_otros_meses'],
            "otros_meses_cantidad": len(nc_split['ncs_otros_meses']),
            "ncs_otros_meses": nc_split['ncs_otros_meses'],
            "total_disponible_todos": nc_split['total_todos'],
            "cantidad_ncs_todos": len(nc_split['ncs_priorizadas'])
        })
    finally:
        conn.close()


@app.route('/api/arca_compras/<int:item_id>/liquidacion_proveedor', methods=['GET'])
def api_arca_liquidacion_proveedor(item_id):
    mes = str(request.args.get('mes', '') or '').strip()
    sucursal = db_manager.normalize_sucursal(request.args.get('sucursal'))
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM arca_compras_csv WHERE id = ?", (item_id,))
        row = cursor.fetchone()
        if not row:
            return jsonify({"success": False, "message": "Comprobante no encontrado"}), 404
        inv = dict(row)
        inv_mes = str(inv.get('mes') or '').strip() or str(inv.get('fecha_emision') or '').strip()[:7]
        target_mes = mes if mes else inv_mes

        total_pendiente, facturas = db_manager.get_pending_invoices_for_provider(
            conn,
            inv.get('nro_doc_emisor'),
            inv.get('denominacion_emisor'),
            mes=target_mes,
            sucursal=sucursal
        )
        nc_split = db_manager.get_available_ncs_split_by_month(
            conn,
            inv.get('nro_doc_emisor'),
            inv.get('denominacion_emisor'),
            mes=target_mes
        )
        ncs_mes = nc_split['ncs_mes']
        ncs_otros = nc_split['ncs_otros_meses']
        exact_matches = db_manager.find_exact_nc_invoice_matches(facturas, ncs_mes)
        exact_matches_todos = db_manager.find_exact_nc_invoice_matches(facturas, nc_split['ncs_priorizadas'])

        # Resolver alias y sucursal asignada del proveedor
        prov_alias = ''
        prov_sucursal = ''
        cuit_clean = db_manager.normalize_cuit(inv.get('nro_doc_emisor'))
        denom_clean = str(inv.get('denominacion_emisor') or '').strip()
        try:
            cursor.execute("""
                SELECT nombre, cuit, alias, sucursal FROM proveedores
                WHERE is_deleted = 0
            """)
            for pr in cursor.fetchall():
                if (cuit_clean and db_manager.normalize_cuit(pr['cuit']) == cuit_clean) or (
                    denom_clean and str(pr['nombre'] or '').strip().lower() == denom_clean.lower()
                ):
                    if not prov_alias and str(pr['alias'] or '').strip():
                        prov_alias = str(pr['alias']).strip()
                    if not prov_sucursal and db_manager.normalize_sucursal(pr['sucursal']):
                        prov_sucursal = db_manager.normalize_sucursal(pr['sucursal'])
        except Exception:
            pass

        return jsonify({
            "success": True,
            "factura_origen_id": inv['id'],
            "denominacion_emisor": denom_clean,
            "alias": prov_alias,
            "nro_doc_emisor": inv.get('nro_doc_emisor') or '',
            "proveedor_sucursal": prov_sucursal,
            "mes": target_mes or 'all',
            "sucursal": sucursal,
            "facturas": facturas,
            "cantidad_facturas": len(facturas),
            "total_pendiente": total_pendiente,
            "ncs": ncs_mes,
            "cantidad_ncs": len(ncs_mes),
            "nc_stock_total": nc_split['total_mes'],
            "ncs_otros_meses": ncs_otros,
            "otros_meses_nc_cantidad": len(ncs_otros),
            "otros_meses_nc_total": nc_split['total_otros_meses'],
            "nc_stock_total_todos": nc_split['total_todos'],
            "exact_matches": exact_matches,
            "exact_matches_todos": exact_matches_todos
        })
    finally:
        conn.close()


@app.route('/api/arca_compras/liquidar_proveedor', methods=['POST'])
def api_arca_liquidar_proveedor():
    data = request.json or {}
    factura_ids = data.get('factura_ids') or []
    usar_stock_nc = bool(data.get('usar_stock_nc', False))
    nc_ids_seleccionadas = data.get('nc_ids_seleccionadas', None)
    pagos = data.get('pagos') or []
    categoria_pago = str(data.get('categoria_pago', '')).strip()
    fecha_pago = str(data.get('fecha_pago', '')).strip() or datetime.now().strftime('%Y-%m-%d')
    fecha_acreditacion = str(data.get('fecha_acreditacion', '')).strip()
    incluir_otros_meses = bool(data.get('incluir_otros_meses', False))
    nc_mes = str(data.get('nc_mes', '') or '').strip()

    result = db_manager.liquidar_proveedor_arca(
        factura_ids=factura_ids,
        usar_stock_nc=usar_stock_nc,
        nc_ids_seleccionadas=nc_ids_seleccionadas,
        pagos_input=pagos,
        categoria_pago=categoria_pago,
        fecha_pago=fecha_pago,
        require_categoria=True,
        fecha_acreditacion=fecha_acreditacion,
        incluir_otros_meses=incluir_otros_meses,
        nc_mes=nc_mes
    )
    status_code = result.pop('status_code', 200)
    if result.get('success'):
        try:
            firebase_sync.sync_cycle()
        except Exception as e_sync:
            print(f"[Sync] Error sync tras liquidar_proveedor: {e_sync}")
    return jsonify(result), status_code


# ==========================================
# RUTAS PAGOS NO REGISTRADOS (Gastos Fuera de ARCA)
# ==========================================

@app.route('/api/pagos_no_registrados', methods=['GET'])
def api_get_pagos_no_registrados():
    mes = request.args.get('mes')
    sucursal = db_manager.normalize_sucursal(request.args.get('sucursal'))
    pagos = db_manager.get_pagos_no_registrados(mes, sucursal=sucursal)
    tot, cnt = db_manager.get_total_pagos_no_registrados(mes, sucursal=sucursal)
    return jsonify({
        "success": True,
        "pagos": pagos,
        "total_monto": round(tot, 2),
        "cantidad": cnt
    })

@app.route('/api/pagos_no_registrados', methods=['POST'])
def api_create_pago_no_registrado():
    data = request.get_json() or {}
    fecha = (data.get('fecha') or datetime.now().strftime('%Y-%m-%d')).strip()
    proveedor = (data.get('proveedor') or '').strip()
    try:
        monto = float(data.get('monto') or 0)
    except (ValueError, TypeError):
        monto = 0.0
    motivo = (data.get('motivo') or '').strip()
    categoria = (data.get('categoria') or '').strip()
    subcategoria = (data.get('subcategoria') or '').strip()
    sucursal = db_manager.normalize_sucursal(data.get('sucursal'))
    metodo_pago = (data.get('metodo_pago') or 'Efectivo').strip()

    if not proveedor:
        return jsonify({"success": False, "error": "El nombre del proveedor es obligatorio"}), 400
    if monto <= 0:
        return jsonify({"success": False, "error": "El monto debe ser mayor a 0"}), 400

    new_id, doc_uuid = db_manager.add_pago_no_registrado(fecha, proveedor, monto, motivo, categoria, metodo_pago, subcategoria, sucursal=sucursal)
    try:
        firebase_sync.sync_cycle()
    except Exception as e_sync:
        print(f"[Sync] Error sync tras agregar pago no registrado: {e_sync}")

    return jsonify({
        "success": True,
        "id": new_id,
        "uuid": doc_uuid,
        "message": "Pago no registrado guardado exitosamente"
    })

@app.route('/api/pagos_no_registrados/<int:item_id>', methods=['DELETE'])
def api_delete_pago_no_registrado(item_id):
    doc_uuid = db_manager.delete_pago_no_registrado(item_id)
    if doc_uuid:
        try:
            firebase_sync.delete_document('pagos_no_registrados', doc_uuid)
            firebase_sync.sync_cycle()
        except Exception as e_sync:
            print(f"[Sync] Error sync delete pago no registrado: {e_sync}")
    return jsonify({"success": True, "message": "Pago eliminado exitosamente"})

@app.route('/api/pagos_no_registrados/<int:item_id>', methods=['PUT'])
def api_update_pago_no_registrado(item_id):
    data = request.get_json() or {}
    fecha = (data.get('fecha') or datetime.now().strftime('%Y-%m-%d')).strip()
    proveedor = (data.get('proveedor') or '').strip()
    try:
        monto = float(data.get('monto') or 0)
    except (ValueError, TypeError):
        monto = 0.0
    motivo = (data.get('motivo') or '').strip()
    categoria = (data.get('categoria') or '').strip()
    subcategoria = (data.get('subcategoria') or '').strip()
    sucursal = db_manager.normalize_sucursal(data.get('sucursal')) if 'sucursal' in data else None
    metodo_pago = (data.get('metodo_pago') or 'Efectivo').strip()

    if not proveedor or monto <= 0:
        return jsonify({"success": False, "error": "Proveedor y monto válido son requeridos"}), 400

    doc_uuid = db_manager.update_pago_no_registrado(item_id, fecha, proveedor, monto, motivo, categoria, metodo_pago, subcategoria, sucursal=sucursal)
    try:
        firebase_sync.sync_cycle()
    except Exception as e_sync:
        print(f"[Sync] Error sync update pago no registrado: {e_sync}")

    return jsonify({"success": True, "uuid": doc_uuid, "message": "Pago actualizado exitosamente"})


@app.route('/api/arca_compras/<int:item_id>/marcar_pago', methods=['POST'])
def api_arca_marcar_pago(item_id):
    data = request.json or {}
    pagos = data.get('pagos')
    metodo = str(data.get('metodo_pago', '')).strip()
    categoria_pago = str(data.get('categoria_pago', '')).strip()
    fecha_pago = data.get('fecha_pago', datetime.now().strftime('%Y-%m-%d'))
    fecha_acreditacion = str(data.get('fecha_acreditacion', '')).strip()
    incluir_otros_meses = bool(data.get('incluir_otros_meses', False))
    nc_mes = str(data.get('nc_mes', '') or '').strip()

    result = db_manager.registrar_pago_arca(
        item_id,
        pagos_input=pagos,
        metodo_pago=metodo,
        categoria_pago=categoria_pago,
        fecha_pago=fecha_pago,
        require_categoria=True,
        fecha_acreditacion=fecha_acreditacion,
        incluir_otros_meses=incluir_otros_meses,
        nc_mes=nc_mes
    )
    status_code = result.pop('status_code', 200)
    if result.get('success'):
        try:
            firebase_sync.sync_cycle()
        except Exception as e_sync:
            print(f"[Sync] Error sync tras marcar_pago: {e_sync}")
    return jsonify(result), status_code


@app.route('/api/arca_compras/<int:item_id>/desmarcar_pago', methods=['POST'])
def api_arca_desmarcar_pago(item_id):
    result = db_manager.desmarcar_pago_arca(item_id)
    status_code = result.pop('status_code', 200)
    if result.get('success'):
        try:
            firebase_sync.sync_cycle()
        except Exception as e_sync:
            print(f"[Sync] Error sync tras desmarcar_pago: {e_sync}")
    return jsonify(result), status_code


@app.route('/api/arca_compras/<int:item_id>/descartar_nc', methods=['POST'])
def api_arca_descartar_nc(item_id):
    data = request.json or {}
    motivo = str(data.get('motivo', '')).strip()
    result = db_manager.descartar_nc_arca(item_id, motivo=motivo)
    status_code = result.pop('status_code', 200)
    if result.get('success'):
        try:
            firebase_sync.sync_cycle()
        except Exception as e_sync:
            print(f"[Sync] Error sync tras descartar_nc: {e_sync}")
    return jsonify(result), status_code


@app.route('/api/arca_compras/<int:item_id>/restaurar_nc', methods=['POST'])
def api_arca_restaurar_nc(item_id):
    result = db_manager.restaurar_nc_arca(item_id)
    status_code = result.pop('status_code', 200)
    if result.get('success'):
        try:
            firebase_sync.sync_cycle()
        except Exception as e_sync:
            print(f"[Sync] Error sync tras restaurar_nc: {e_sync}")
    return jsonify(result), status_code


@app.route('/api/arca_compras/<int:item_id>/deshacer_anulacion', methods=['POST'])
def api_arca_deshacer_anulacion(item_id):
    result = db_manager.deshacer_anulacion_arca(item_id)
    status_code = result.pop('status_code', 200)
    if result.get('success'):
        try:
            firebase_sync.sync_cycle()
        except Exception as e_sync:
            print(f"[Sync] Error sync tras deshacer_anulacion: {e_sync}")
    return jsonify(result), status_code


@app.route('/api/arca_compras/auto_cancelar_anulaciones', methods=['POST'])
def api_arca_auto_cancelar_anulaciones():
    data = request.json or {}
    mes = str(data.get('mes', '') or '').strip() or None
    result = db_manager.auto_cancelar_anulaciones_arca(mes=mes)
    if result.get('success') and result.get('anulaciones', 0) > 0:
        try:
            firebase_sync.sync_cycle()
        except Exception as e_sync:
            print(f"[Sync] Error sync tras auto_cancelar_anulaciones: {e_sync}")
    return jsonify(result)


@app.route('/api/arca_compras/<int:item_id>/marcar_recibida', methods=['POST'])
def api_arca_marcar_recibida(item_id):
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    now_iso = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    try:
        cursor.execute(
            "UPDATE arca_compras_csv SET factura_recibida=1, updated_at=?, sync_status=0 WHERE id=?",
            (now_iso, item_id)
        )
        conn.commit()
    finally:
        conn.close()
    firebase_sync.sync_cycle()
    return jsonify({"success": True})


@app.route('/api/test/marcar_mes_pagado', methods=['POST'])
def api_test_marcar_mes_pagado():
    data = request.json or {}
    mes = data.get('mes')
    categoria_pago = str(data.get('categoria_pago', '')).strip()
    metodo_pago = db_manager.normalize_payment_method(data.get('metodo_pago', 'Galicia')) or 'Galicia'
    fecha_pago = str(data.get('fecha_pago', '')).strip() or datetime.now().strftime('%Y-%m-%d')
    fecha_acreditacion = str(data.get('fecha_acreditacion', '')).strip()
    sucursal = db_manager.normalize_sucursal(data.get('sucursal'))
    
    if not mes:
        return jsonify({"success": False, "message": "Mes no proporcionado"}), 400
    
    if not categoria_pago or categoria_pago not in ['Pinamar', 'Leloir', 'Socios']:
        return jsonify({"success": False, "message": "Debe seleccionar una Categoría de Pago obligatoria (Pinamar, Leloir o Socios)."}), 400

    if metodo_pago == 'Cheque' and not re.match(r'^\d{4}-\d{2}-\d{2}$', fecha_acreditacion):
        return jsonify({"success": False, "message": "Para pagos con Cheque debe indicar obligatoriamente la Fecha de Acreditación al proveedor."}), 400
    if metodo_pago != 'Cheque':
        fecha_acreditacion = ''
        
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    now_iso = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    try:
        suc_clause, suc_params = db_manager.build_arca_sucursal_filter_sql(sucursal, table_alias='arca_compras_csv')
        extra_where = f" AND {suc_clause}" if suc_clause else ""
        cursor.execute(f'''
            UPDATE arca_compras_csv 
            SET estado = 'Pagado', metodo_pago = ?, categoria_pago = ?, fecha_pago = ?, fecha_acreditacion = ?, updated_at=?, sync_status=0
            WHERE mes = ? AND estado NOT IN ('Pagado', 'Anulada', 'Descartada') AND NOT {db_manager.SQL_IS_NC}{extra_where}
        ''', [metodo_pago, categoria_pago, fecha_pago, fecha_acreditacion, now_iso, mes] + suc_params)
        actualizados = cursor.rowcount
        conn.commit()
    finally:
        conn.close()
    firebase_sync.sync_cycle()
    suc_label = f" · Sucursal {sucursal}" if sucursal else ""
    acred_label = f" (Acred. {fecha_acreditacion})" if fecha_acreditacion else ""
    return jsonify({
        "success": True, 
        "actualizados": actualizados,
        "message": f"Se marcaron como pagadas {actualizados} facturas de {mes}{suc_label} ({categoria_pago}) con {metodo_pago}{acred_label}. Las Notas de Crédito se mantienen en stock."
    })


# ==========================================
# RUTAS EXPORTACIÓN E IMPORTACIÓN EXCEL
# ==========================================

@app.route('/api/arca_compras/export_excel', methods=['GET'])
def api_arca_export_excel():
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    conn = db_manager.get_connection()
    cursor = conn.cursor()
    try:
        mes = request.args.get('mes')
        sucursal = db_manager.normalize_sucursal(request.args.get('sucursal'))
        where_clauses = []
        params = []
        if mes and mes != 'all':
            where_clauses.append("c.mes = ?")
            params.append(mes)
            filename_part = mes
        else:
            filename_part = "todas"
        suc_clause, suc_params = db_manager.build_arca_sucursal_filter_sql(sucursal, table_alias='c')
        if suc_clause:
            where_clauses.append(suc_clause)
            params.extend(suc_params)
            filename_part = f"{filename_part}_{sucursal}"
        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
        cursor.execute(f"SELECT c.* FROM arca_compras_csv c {where_sql} ORDER BY c.fecha_emision DESC", params)
        
        rows = [dict(r) for r in cursor.fetchall()]
    finally:
        conn.close()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"Compras ARCA ({filename_part})"[:31]

    header_font = Font(name='Segoe UI', size=11, bold=True, color='FFFFFF')
    header_fill = PatternFill(start_color='1E293B', end_color='1E293B', fill_type='solid')
    header_align = Alignment(horizontal='center', vertical='center', wrap_text=True)

    data_font = Font(name='Segoe UI', size=10)
    bold_font = Font(name='Segoe UI', size=10, bold=True)
    
    fill_pagado = PatternFill(start_color='DCFCE7', end_color='DCFCE7', fill_type='solid')
    font_pagado = Font(name='Segoe UI', size=10, bold=True, color='166534')
    fill_pendiente = PatternFill(start_color='FEF3C7', end_color='FEF3C7', fill_type='solid')
    font_pendiente = Font(name='Segoe UI', size=10, bold=True, color='92400E')

    thin_border_side = Side(style='thin', color='CBD5E1')
    cell_border = Border(left=thin_border_side, right=thin_border_side, top=thin_border_side, bottom=thin_border_side)

    headers = [
        ("ID", 8),
        ("Fecha Emisión", 14),
        ("Denominación Emisor", 38),
        ("CUIT Emisor", 16),
        ("Punto Venta", 13),
        ("Nro. Comprobante", 17),
        ("Tipo Comprobante", 17),
        ("CAE", 18),
        ("Total IVA ($)", 15),
        ("Imp. Total ($)", 16),
        ("Factura Recibida", 16),
        ("Estado", 14),
        ("Método de Pago", 20),
        ("Fecha Pago", 14),
        ("Fecha Acreditación", 18)
    ]

    for col_idx, (h_name, width) in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=h_name)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_align
        cell.border = cell_border
        col_letter = get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = width

    ws.row_dimensions[1].height = 28

    for row_idx, r in enumerate(rows, start=2):
        ws.row_dimensions[row_idx].height = 20
        estado_str = str(r.get('estado') or 'Pendiente').strip()
        recibida_str = "Sí" if r.get('factura_recibida') else "No"

        row_values = [
            r.get('id'),
            r.get('fecha_emision') or '',
            r.get('denominacion_emisor') or '',
            str(r.get('nro_doc_emisor') or ''),
            str(r.get('punto_venta') or ''),
            str(r.get('nro_comprobante') or ''),
            r.get('tipo_comprobante') or '',
            str(r.get('cae') or ''),
            float(r.get('total_iva') or 0),
            float(r.get('imp_total') or 0),
            recibida_str,
            estado_str,
            r.get('metodo_pago') or '',
            r.get('fecha_pago') or '',
            r.get('fecha_acreditacion') or ''
        ]

        for col_idx, val in enumerate(row_values, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=val)
            cell.font = data_font
            cell.border = cell_border

            if col_idx == 1:
                cell.alignment = Alignment(horizontal='center', vertical='center')
            elif col_idx == 2:
                cell.alignment = Alignment(horizontal='center', vertical='center')
            elif col_idx == 3:
                cell.alignment = Alignment(horizontal='left', vertical='center')
                cell.font = bold_font
            elif col_idx in (4, 5, 6, 7, 8):
                cell.alignment = Alignment(horizontal='center', vertical='center')
            elif col_idx in (9, 10):
                cell.alignment = Alignment(horizontal='right', vertical='center')
                cell.number_format = '$#,##0.00'
                cell.font = bold_font
            elif col_idx == 11:
                cell.alignment = Alignment(horizontal='center', vertical='center')
                if val == "Sí":
                    cell.font = Font(name='Segoe UI', size=10, bold=True, color='047857')
            elif col_idx == 12:
                cell.alignment = Alignment(horizontal='center', vertical='center')
                if estado_str == 'Pagado':
                    cell.fill = fill_pagado
                    cell.font = font_pagado
                else:
                    cell.fill = fill_pendiente
                    cell.font = font_pendiente
            elif col_idx in (13, 14, 15):
                cell.alignment = Alignment(horizontal='center', vertical='center')

    ws.freeze_panes = 'A2'
    if rows:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    filename = f"Compras_ARCA_{filename_part}_{timestamp}.xlsx"
    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=filename
    )


@app.route('/api/arca_compras/import_excel', methods=['POST'])
def api_arca_import_excel():
    import openpyxl

    if 'file' not in request.files:
        return jsonify({"success": False, "message": "No se seleccionó ningún archivo"}), 400
        
    file = request.files['file']
    if not file or not file.filename:
        return jsonify({"success": False, "message": "Archivo no válido"}), 400

    filename_lower = file.filename.lower()
    if not (filename_lower.endswith('.xlsx') or filename_lower.endswith('.xls')):
        return jsonify({"success": False, "message": "El formato del archivo debe ser Excel (.xlsx)"}), 400

    try:
        wb = openpyxl.load_workbook(file, data_only=True)
        ws = wb.active
    except Exception as e:
        return jsonify({"success": False, "message": f"Error al abrir el archivo Excel: {str(e)}"}), 400

    rows = list(ws.iter_rows(values_only=True))
    if not rows or len(rows) < 2:
        return jsonify({"success": False, "message": "El archivo Excel está vacío o no contiene filas de datos."}), 400

    raw_header = [str(col or '').strip().lower() for col in rows[0]]

    def find_col_idx(patterns):
        for pat in patterns:
            for idx, h in enumerate(raw_header):
                if pat in h:
                    return idx
        return -1

    idx_id = find_col_idx(['id', 'código', 'codigo'])
    idx_fecha = find_col_idx(['fecha emisión', 'fecha emision', 'fecha_emision', 'fecha'])
    idx_denom = find_col_idx(['denominación', 'denominacion', 'emisor', 'proveedor', 'razon social', 'razón social'])
    idx_cuit = find_col_idx(['cuit', 'nro doc', 'nro_doc', 'documento'])
    idx_pv = find_col_idx(['punto venta', 'punto_venta', 'pto venta', 'pto_venta', 'pv'])
    idx_nro_comp = find_col_idx(['nro. comprobante', 'nro comprobante', 'nro_comprobante', 'comprobante', 'factura', 'numero'])
    idx_tipo = find_col_idx(['tipo comprobante', 'tipo_comprobante', 'tipo'])
    idx_cae = find_col_idx(['cae', 'cód. autorización', 'cod autorizacion'])
    idx_iva = find_col_idx(['iva', 'total iva'])
    idx_total = find_col_idx(['imp. total', 'imp total', 'importe total', 'total'])
    idx_recibida = find_col_idx(['factura recibida', 'recibida', 'recibido'])
    idx_estado = find_col_idx(['estado', 'estado pago', 'estado_pago'])
    idx_metodo = find_col_idx(['método de pago', 'metodo de pago', 'metodo_pago', 'medio de pago', 'medio_pago', 'forma de pago'])
    idx_fecha_pago = find_col_idx(['fecha pago', 'fecha_pago', 'fecha de pago'])

    conn = db_manager.get_connection()
    cursor = conn.cursor()
    now_iso = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    today_iso = datetime.now().strftime('%Y-%m-%d')

    actualizados = 0
    nuevos = 0
    filas_ignoradas = 0

    try:
        cursor.execute("SELECT id, factura_numero, monto_total FROM proveedores_cuentas_pagar")
        cp_rows = cursor.fetchall()
        cp_map = []
        for cp in cp_rows:
            cp_fn = str(cp['factura_numero'])
            match = re.search(r'(\d+)\s*-\s*(\d+)', cp_fn)
            if match:
                cp_map.append({
                    'id': cp['id'],
                    'pv': int(match.group(1)),
                    'nro': int(match.group(2)),
                    'monto': cp['monto_total']
                })

        for row in rows[1:]:
            if not any(row):
                continue

            def get_cell(idx, default=''):
                if idx < 0 or idx >= len(row) or row[idx] is None:
                    return default
                return row[idx]

            raw_id = get_cell(idx_id)
            row_id = None
            if raw_id is not None:
                try:
                    row_id = int(raw_id)
                except (ValueError, TypeError):
                    row_id = None

            raw_fecha_em = get_cell(idx_fecha)
            fecha_em_str = ''
            if isinstance(raw_fecha_em, datetime):
                fecha_em_str = raw_fecha_em.strftime('%Y-%m-%d')
            elif hasattr(raw_fecha_em, 'strftime'):
                fecha_em_str = raw_fecha_em.strftime('%Y-%m-%d')
            elif raw_fecha_em:
                raw_s = str(raw_fecha_em).strip()
                for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d'):
                    try:
                        d = datetime.strptime(raw_s, fmt)
                        fecha_em_str = d.strftime('%Y-%m-%d')
                        break
                    except Exception:
                        pass
                if not fecha_em_str:
                    fecha_em_str = raw_s

            denom = str(get_cell(idx_denom, '')).strip()
            cuit = str(get_cell(idx_cuit, '')).strip()
            pv_val = str(get_cell(idx_pv, '')).strip()
            nro_comp_val = str(get_cell(idx_nro_comp, '')).strip()
            tipo_val = str(get_cell(idx_tipo, '')).strip()
            cae_val = str(get_cell(idx_cae, '')).strip()

            try:
                raw_iva = get_cell(idx_iva, 0)
                if isinstance(raw_iva, str):
                    raw_iva = raw_iva.replace('$', '').replace('.', '').replace(',', '.').strip()
                iva_val = float(raw_iva or 0)
            except Exception:
                iva_val = 0.0

            try:
                raw_tot = get_cell(idx_total, 0)
                if isinstance(raw_tot, str):
                    raw_tot = raw_tot.replace('$', '').replace('.', '').replace(',', '.').strip()
                tot_val = float(raw_tot or 0)
            except Exception:
                tot_val = 0.0

            raw_estado = str(get_cell(idx_estado, '')).strip().lower()
            if raw_estado in ('pagado', 'pagada', 'pago', 'si', 'sí', '1', 'true', 'ok', 's'):
                estado_norm = 'Pagado'
            elif raw_estado in ('pendiente', 'no', '0', 'false', 'debe', 'n', ''):
                estado_norm = 'Pendiente'
            else:
                estado_norm = 'Pagado' if 'pag' in raw_estado else 'Pendiente'

            raw_metodo = str(get_cell(idx_metodo, '')).strip()
            metodo_norm = ''
            if estado_norm == 'Pagado':
                met_lower = raw_metodo.lower()
                if any(x in met_lower for x in ('efect', 'caja', 'cash', 'm1')):
                    metodo_norm = 'Efectivo'
                elif any(x in met_lower for x in ('gali', 'banc', 'transf', 'cuenta')):
                    metodo_norm = 'Galicia'
                elif any(x in met_lower for x in ('mercado', 'mp', 'm2', 'digital')):
                    metodo_norm = 'Mercado Pago'
                elif any(x in met_lower for x in ('tarj', 'tc', 'cred', 'deb', 'visa', 'master')):
                    metodo_norm = 'Tarjeta crédito'
                elif any(x in met_lower for x in ('cheq', 'chq', 'echeq')):
                    metodo_norm = 'Cheque'
                elif raw_metodo:
                    metodo_norm = raw_metodo
                else:
                    metodo_norm = 'Efectivo'

            raw_fecha_pago = get_cell(idx_fecha_pago)
            fecha_pago_norm = ''
            if estado_norm == 'Pagado':
                if isinstance(raw_fecha_pago, datetime):
                    fecha_pago_norm = raw_fecha_pago.strftime('%Y-%m-%d')
                elif hasattr(raw_fecha_pago, 'strftime'):
                    fecha_pago_norm = raw_fecha_pago.strftime('%Y-%m-%d')
                elif raw_fecha_pago:
                    raw_p_s = str(raw_fecha_pago).strip()
                    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d'):
                        try:
                            d = datetime.strptime(raw_p_s, fmt)
                            fecha_pago_norm = d.strftime('%Y-%m-%d')
                            break
                        except Exception:
                            pass
                    if not fecha_pago_norm:
                        fecha_pago_norm = raw_p_s
                if not fecha_pago_norm:
                    fecha_pago_norm = today_iso

            raw_recibida = str(get_cell(idx_recibida, '')).strip().lower()
            if raw_recibida in ('sí', 'si', '1', 'true', 'recibida', 'recibido', 's', 'yes', 'y'):
                recibida_norm = 1
            elif raw_recibida in ('no', '0', 'false', 'pendiente', 'n', ''):
                recibida_norm = 0
            else:
                recibida_norm = 1 if 'recib' in raw_recibida or 'si' in raw_recibida else 0

            existing_row = None
            if row_id:
                cursor.execute("SELECT * FROM arca_compras_csv WHERE id = ?", (row_id,))
                existing_row = cursor.fetchone()

            if not existing_row and cae_val:
                cursor.execute("SELECT * FROM arca_compras_csv WHERE cae = ? AND cae != ''", (cae_val,))
                existing_row = cursor.fetchone()

            if not existing_row and cuit and pv_val and nro_comp_val:
                cursor.execute(
                    "SELECT * FROM arca_compras_csv WHERE nro_doc_emisor = ? AND punto_venta = ? AND nro_comprobante = ?",
                    (cuit, pv_val, nro_comp_val)
                )
                existing_row = cursor.fetchone()

            if not existing_row and fecha_em_str and denom and nro_comp_val:
                cursor.execute(
                    "SELECT * FROM arca_compras_csv WHERE fecha_emision = ? AND denominacion_emisor = ? AND nro_comprobante = ?",
                    (fecha_em_str, denom, nro_comp_val)
                )
                existing_row = cursor.fetchone()

            if existing_row:
                target_id = existing_row['id']
                cursor.execute('''
                    UPDATE arca_compras_csv
                    SET estado = ?, metodo_pago = ?, fecha_pago = ?, factura_recibida = ?, updated_at = ?, sync_status = 0
                    WHERE id = ?
                ''', (estado_norm, metodo_norm, fecha_pago_norm, recibida_norm, now_iso, target_id))
                actualizados += 1

                pv_curr = str(existing_row['punto_venta'] or pv_val).strip()
                nro_curr = str(existing_row['nro_comprobante'] or nro_comp_val).strip()
                if pv_curr.isdigit() and nro_curr.isdigit():
                    pv_i = int(pv_curr)
                    nro_i = int(nro_curr)
                    for cp in cp_map:
                        if cp['pv'] == pv_i and cp['nro'] == nro_i:
                            if estado_norm == 'Pagado':
                                cp_m = 'Caja Chica'
                                if 'Galicia' in metodo_norm or 'Banco' in metodo_norm:
                                    cp_m = 'Banco'
                                elif 'Mercado' in metodo_norm:
                                    cp_m = 'MercadoPago'
                                cursor.execute('''
                                    UPDATE proveedores_cuentas_pagar
                                    SET estado='Pagado', monto_pagado=monto_total, fecha_pago=?, medio_pago=?, updated_at=?, sync_status=0
                                    WHERE id=?
                                ''', (fecha_pago_norm, cp_m, now_iso, cp['id']))
                            else:
                                cursor.execute('''
                                    UPDATE proveedores_cuentas_pagar
                                    SET estado='Pendiente', monto_pagado=0, fecha_pago='', medio_pago='', updated_at=?, sync_status=0
                                    WHERE id=?
                                ''', (now_iso, cp['id']))
            else:
                if fecha_em_str and (denom or cuit):
                    mes_calc = fecha_em_str[:7] if len(fecha_em_str) >= 7 else ''
                    cursor.execute('''
                        INSERT INTO arca_compras_csv (
                            fecha_emision, punto_venta, nro_doc_emisor, denominacion_emisor,
                            total_iva, imp_total, mes, estado, factura_recibida,
                            metodo_pago, fecha_pago, cae, nro_comprobante, tipo_comprobante,
                            fecha_importacion
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ''', (
                        fecha_em_str, pv_val, cuit, denom,
                        iva_val, tot_val, mes_calc, estado_norm, recibida_norm,
                        metodo_norm, fecha_pago_norm, cae_val, nro_comp_val, tipo_val,
                        now_iso
                    ))
                    nuevos += 1
                else:
                    filas_ignoradas += 1

        conn.commit()
    finally:
        conn.close()

    try:
        db_manager.auto_cancelar_anulaciones_arca()
    except Exception as ex_ac:
        print(f"[Import Excel] Aviso auto-cancelación: {ex_ac}")

    firebase_sync.sync_cycle()

    msg_parts = []
    if actualizados > 0:
        msg_parts.append(f"{actualizados} comprobantes actualizados")
    if nuevos > 0:
        msg_parts.append(f"{nuevos} comprobantes nuevos importados")
    if not msg_parts:
        msg_parts.append("No se registraron cambios")

    return jsonify({
        "success": True,
        "actualizados": actualizados,
        "nuevos": nuevos,
        "filas_ignoradas": filas_ignoradas,
        "message": ", ".join(msg_parts) + "."
    })


# ==========================================
# RUTAS CUENTAS POR PAGAR & PROVEEDORES
# ==========================================

@app.route('/api/cuentas_por_pagar', methods=['GET'])
def api_cuentas_por_pagar():
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    mes = request.args.get('mes')
    sucursal = db_manager.normalize_sucursal(request.args.get('sucursal'))
    
    SQL_IS_NC_C = db_manager.SQL_IS_NC_C
    cp_where = []
    cp_params = []
    if mes and mes != 'all':
        cp_where.append("cp.fecha LIKE ?")
        cp_params.append(f"{mes}%")
    cp_suc_clause, cp_suc_params = db_manager.build_cuentas_sucursal_filter_sql(sucursal, table_alias='cp')
    if cp_suc_clause:
        cp_where.append(cp_suc_clause)
        cp_params.extend(cp_suc_params)
    cp_where_sql = ("WHERE " + " AND ".join(cp_where)) if cp_where else ""
    cursor.execute(f"SELECT cp.* FROM proveedores_cuentas_pagar cp {cp_where_sql} ORDER BY cp.id DESC", cp_params)
    raw_rows = [dict(r) for r in cursor.fetchall()]

    arca_where = ["c.estado != 'Descartada'"]
    arca_params = []
    if mes and mes != 'all':
        arca_where.append("c.mes = ?")
        arca_params.append(mes)
    arca_suc_clause, arca_suc_params = db_manager.build_arca_sucursal_filter_sql(sucursal, table_alias='c')
    if arca_suc_clause:
        arca_where.append(arca_suc_clause)
        arca_params.extend(arca_suc_params)
    arca_where_sql = "WHERE " + " AND ".join(arca_where)

    cursor.execute(f"SELECT SUM(CASE WHEN {SQL_IS_NC_C} THEN -c.imp_total ELSE c.imp_total END) FROM arca_compras_csv c {arca_where_sql}", arca_params)
    tot_fact = cursor.fetchone()[0] or 0
    cursor.execute(f"""
        SELECT SUM(CASE
            WHEN NOT {SQL_IS_NC_C} AND c.estado = 'Pagado' THEN (c.imp_total - COALESCE(c.nc_monto_aplicado, 0))
            WHEN {SQL_IS_NC_C} AND c.estado = 'Pagado' THEN -c.imp_total
            ELSE 0 END)
        FROM arca_compras_csv c {arca_where_sql}
    """, arca_params)
    tot_pag = cursor.fetchone()[0] or 0
    cursor.execute(f"SELECT SUM(c.imp_total) FROM arca_compras_csv c {arca_where_sql} AND c.estado NOT IN ('Pagado', 'Anulada', 'Descartada') AND NOT {SQL_IS_NC_C}", arca_params)
    pendiente = cursor.fetchone()[0] or 0

    from collections import defaultdict
    grouped = defaultdict(lambda: {
        "proveedor_nombre": "",
        "total_acumulado": 0.0,
        "total_pendiente": 0.0,
        "total_pagado": 0.0,
        "cantidad_facturas": 0,
        "fecha": "",
        "categoria_pago": "",
        "estado": "Pendiente",
        "facturas": []
    })

    for r in raw_rows:
        if r.get('estado') == 'Anulada':
            continue
        prov = r.get('proveedor_nombre') or 'Desconocido'
        g = grouped[prov]
        g['proveedor_nombre'] = prov
        monto = float(r.get('monto_total') or 0.0)
        pagado = float(r.get('monto_pagado') or 0.0)
        is_paid = r.get('estado') == 'Pagado'
        
        g['total_acumulado'] += monto
        if is_paid:
            g['total_pagado'] += monto
        else:
            g['total_pendiente'] += (monto - pagado if monto > pagado else monto)
            
        g['cantidad_facturas'] += 1
        if not g['fecha'] or str(r.get('fecha', '')) > str(g['fecha']):
            g['fecha'] = r.get('fecha') or ''
        if r.get('categoria_pago') and not g['categoria_pago']:
            g['categoria_pago'] = r.get('categoria_pago')
            
        g['facturas'].append({
            "id": r.get('id'),
            "factura_numero": r.get('factura_numero'),
            "fecha": r.get('fecha'),
            "monto_total": monto,
            "monto_pagado": pagado,
            "estado": r.get('estado', 'Pendiente'),
            "medio_pago": r.get('medio_pago', ''),
            "fecha_pago": r.get('fecha_pago', ''),
            "categoria_pago": r.get('categoria_pago', '')
        })

    proveedores_lista = []
    for prov, g in grouped.items():
        if g['cantidad_facturas'] > 0:
            if g['total_pendiente'] <= 0 and g['total_pagado'] > 0:
                g['estado'] = 'Pagado'
            elif g['total_pagado'] > 0 and g['total_pendiente'] > 0:
                g['estado'] = 'Parcial'
            else:
                g['estado'] = 'Pendiente'
        g['total_acumulado'] = round(g['total_acumulado'], 2)
        g['total_pendiente'] = round(g['total_pendiente'], 2)
        g['total_pagado'] = round(g['total_pagado'], 2)
        proveedores_lista.append(g)

    proveedores_lista.sort(key=lambda x: x['total_acumulado'], reverse=True)

    conn.close()
    return jsonify({
        "proveedores": proveedores_lista,
        "cuentas": raw_rows,
        "resumen": {
            "total_facturado": tot_fact,
            "total_pagado": tot_pag,
            "total_pendiente": pendiente
        }
    })


@app.route('/api/cuentas_por_pagar/registrar_pago', methods=['POST'])
def api_registrar_pago_proveedor():
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    data = request.json or {}
    cuenta_id = data.get('id')
    medio_pago = db_manager.normalize_payment_method(data.get('medio_pago', 'Galicia')) or 'Galicia'
    categoria_pago = str(data.get('categoria_pago', '')).strip()
    fecha_pago = data.get('fecha_pago', datetime.now().strftime('%Y-%m-%d'))
    fecha_acreditacion = str(data.get('fecha_acreditacion', '')).strip()
    now_iso = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    
    if not cuenta_id:
        conn.close()
        return jsonify({"error": "Datos inválidos"}), 400

    if not categoria_pago or categoria_pago not in ['Pinamar', 'Leloir', 'Socios']:
        conn.close()
        return jsonify({"error": "Debe seleccionar una Categoría de Pago obligatoria (Pinamar, Leloir o Socios)."}), 400

    if medio_pago == 'Cheque' and not re.match(r'^\d{4}-\d{2}-\d{2}$', fecha_acreditacion):
        conn.close()
        return jsonify({"error": "Para pagos con Cheque debe indicar obligatoriamente la Fecha de Acreditación al proveedor."}), 400
    if medio_pago != 'Cheque':
        fecha_acreditacion = ''
        
    cursor.execute("SELECT * FROM proveedores_cuentas_pagar WHERE id = ?", (cuenta_id,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "Cuenta no encontrada"}), 404
        
    monto_pago = row['monto_total']
    
    cursor.execute('''
        UPDATE proveedores_cuentas_pagar
        SET monto_pagado = ?, estado = 'Pagado', fecha_pago = ?, medio_pago = ?, categoria_pago = ?, fecha_acreditacion = ?, updated_at = ?, sync_status = 0
        WHERE id = ?
    ''', (monto_pago, fecha_pago, medio_pago, categoria_pago, fecha_acreditacion, now_iso, cuenta_id))
    
    # Sincronizar pago con ARCA
    match = re.search(r'(\d+)\s*-\s*(\d+)', str(row['factura_numero']))
    if match:
        pv = int(match.group(1))
        nro = int(match.group(2))
        arca_metodo = db_manager.normalize_payment_method(medio_pago) or 'Galicia'

        cursor.execute('''
            UPDATE arca_compras_csv 
            SET estado='Pagado', metodo_pago=?, categoria_pago=?, fecha_pago=?, fecha_acreditacion=?, updated_at=?, sync_status=0
            WHERE CAST(punto_venta AS INTEGER) = ? AND CAST(nro_comprobante AS INTEGER) = ?
        ''', (arca_metodo, categoria_pago, fecha_pago, fecha_acreditacion, now_iso, pv, nro))

    conn.commit()
    conn.close()
    firebase_sync.sync_cycle()
    return jsonify({"success": True})


@app.route('/api/suppliers', methods=['GET'])
def api_suppliers():
    rows = db_manager.get_all_unique_suppliers()
    return jsonify({"suppliers": rows})


@app.route('/api/categorias', methods=['GET', 'POST'])
def api_categorias():
    if request.method == 'POST':
        data = request.json or {}
        nombre = str(data.get('nombre', '')).strip()
        padre_id = data.get('padre_id')
        icono = str(data.get('icono', 'fa-tag')).strip()
        color = str(data.get('color', '#3b82f6')).strip()

        if not nombre:
            return jsonify({"success": False, "message": "El nombre de la categoría es obligatorio"}), 400

        existing_tree = db_manager.get_categories_tree()
        has_parent = bool(padre_id and str(padre_id).isdigit() and int(padre_id) > 0)
        msg = f"Categoría '{nombre}' creada exitosamente"

        if not has_parent:
            norm = category_normalizer.normalize_category_pair(nombre, "", existing_tree=existing_tree)
            canon_cat = norm["categoria"]
            derived_sub = norm["subcategoria"]
            if derived_sub:
                p_icon, p_color = category_normalizer.CANONICAL_ROOT_ICONS_COLORS.get(canon_cat, (icono, color))
                parent_res = db_manager.save_category(canon_cat, None, p_icon, p_color)
                res = db_manager.save_category(derived_sub, parent_res["id"], "fa-tag", "#64748b", padre_nombre=parent_res["nombre"])
                msg = f"Normalizado como subcategoría '{derived_sub}' dentro de '{canon_cat}' (evita categorías duplicadas)."
            else:
                res = db_manager.save_category(canon_cat, None, icono, color)
                if canon_cat.lower() != nombre.lower():
                    msg = f"Categoría normalizada a raíz canónica '{canon_cat}'."
        else:
            parent_obj = next((c for c in existing_tree if c.get("id") == int(padre_id)), None)
            if parent_obj:
                norm = category_normalizer.normalize_category_pair(parent_obj["nombre"], nombre, existing_tree=existing_tree)
                clean_sub = norm["subcategoria"] or nombre
                res = db_manager.save_category(clean_sub, int(padre_id), icono, color, padre_nombre=parent_obj["nombre"])
                msg = f"Subcategoría '{clean_sub}' creada exitosamente en '{parent_obj['nombre']}'"
            else:
                res = db_manager.save_category(nombre, padre_id, icono, color)

        firebase_sync.sync_cycle()
        return jsonify({"success": True, "categoria": res, "message": msg})
    else:
        tree = db_manager.get_categories_tree()
        flat = db_manager.get_categories_flat()
        return jsonify({"tree": tree, "flat": flat, "categorias": tree})


@app.route('/api/categorias/<int:cat_id>', methods=['DELETE'])
def api_delete_categoria(cat_id):
    db_manager.delete_category(cat_id)
    firebase_sync.sync_cycle()
    return jsonify({"success": True, "message": "Categoría eliminada exitosamente"})


@app.route('/api/categorias/consolidar/preview', methods=['GET'])
def api_categorias_consolidar_preview():
    return jsonify(category_normalizer.preview_consolidation())


@app.route('/api/categorias/consolidar/aplicar', methods=['POST'])
def api_categorias_consolidar_aplicar():
    res = category_normalizer.execute_consolidation(sync_firebase=True)
    return jsonify(res)


@app.route('/api/proveedores/<int:prov_id>/categoria', methods=['POST'])
def api_update_proveedor_categoria(prov_id):
    data = request.json or {}
    raw_cat = data.get('categoria')
    categoria = str(raw_cat).strip() if raw_cat is not None else None
    raw_sub = data.get('subcategoria')
    subcategoria = str(raw_sub).strip() if raw_sub is not None else ''
    allow_reset = bool(data.get('allow_reset_categoria', False))
    sucursal = data.get('sucursal') if 'sucursal' in data else None
    allow_reset_suc = bool(data.get('allow_reset_sucursal', False))

    if categoria is not None and not db_manager.is_generic_category(categoria):
        norm = category_normalizer.normalize_category_pair(categoria, subcategoria, existing_tree=db_manager.get_categories_tree())
        categoria = norm["categoria"]
        subcategoria = norm["subcategoria"]

    updated = db_manager.update_supplier_meta(
        prov_id,
        categoria=categoria,
        subcategoria=subcategoria,
        allow_reset_categoria=allow_reset,
        sucursal=str(sucursal).strip() if sucursal is not None else None,
        allow_reset_sucursal=allow_reset_suc
    )
    if not updated:
        return jsonify({"success": False, "message": f"Proveedor #{prov_id} no encontrado"}), 404
    try:
        firebase_sync.sync_cycle()
    except Exception as e_sync:
        print(f"[Sync] Error sync tras actualizar categoría de proveedor: {e_sync}")
    return jsonify({"success": True, "proveedor": updated, "message": "Categoría de proveedor actualizada exitosamente"})


@app.route('/api/proveedores/alias', methods=['GET', 'POST'])
def api_proveedores_alias():
    if request.method == 'POST':
        data = request.json or {}
        prov_id = data.get('id')
        nombre = str(data.get('nombre', '')).strip()
        alias = data.get('alias')
        categoria = data.get('categoria')
        subcategoria = data.get('subcategoria')
        sucursal = data.get('sucursal') if 'sucursal' in data else None
        es_contrafactura = data.get('es_contrafactura') if 'es_contrafactura' in data else None
        allow_reset = bool(data.get('allow_reset_categoria', False))
        allow_reset_suc = bool(data.get('allow_reset_sucursal', False))

        target_ref = prov_id if (prov_id is not None and str(prov_id).strip().isdigit()) else nombre
        if not target_ref:
            return jsonify({"success": False, "message": "El identificador o nombre del proveedor es obligatorio"}), 400

        clean_cat = str(categoria).strip() if categoria is not None else None
        clean_sub = str(subcategoria).strip() if subcategoria is not None else None
        if clean_cat is not None and not db_manager.is_generic_category(clean_cat):
            norm = category_normalizer.normalize_category_pair(clean_cat, clean_sub or '', existing_tree=db_manager.get_categories_tree())
            clean_cat = norm["categoria"]
            if clean_sub is not None or norm["subcategoria"]:
                clean_sub = norm["subcategoria"]

        updated = db_manager.update_supplier_meta(
            target_ref,
            alias=str(alias).strip() if alias is not None else None,
            categoria=clean_cat,
            subcategoria=clean_sub,
            allow_reset_categoria=allow_reset,
            sucursal=str(sucursal).strip() if sucursal is not None else None,
            allow_reset_sucursal=allow_reset_suc,
            es_contrafactura=es_contrafactura
        )
        if not updated and nombre and target_ref != nombre:
            updated = db_manager.update_supplier_meta(
                nombre,
                alias=str(alias).strip() if alias is not None else None,
                categoria=clean_cat,
                subcategoria=clean_sub,
                allow_reset_categoria=allow_reset,
                sucursal=str(sucursal).strip() if sucursal is not None else None,
                allow_reset_sucursal=allow_reset_suc,
                es_contrafactura=es_contrafactura
            )
        if not updated:
            return jsonify({"success": False, "message": f"Proveedor '{nombre or prov_id}' no encontrado"}), 404

        try:
            firebase_sync.sync_cycle()
        except Exception as e_sync:
            print(f"[Sync] Error sync tras guardar alias/categoría de proveedor: {e_sync}")
        return jsonify({"success": True, "proveedor": updated, "message": f"Datos guardados correctamente para {updated['nombre']}"})
    else:
        rows = db_manager.get_all_unique_suppliers()
        return jsonify({"proveedores": rows})


@app.route('/api/proveedores/export_excel', methods=['GET'])
def api_proveedores_export_excel():
    sucursal = request.args.get('sucursal', '')
    categoria = request.args.get('categoria', '')
    subcategoria = request.args.get('subcategoria', '')
    q = request.args.get('q', '')
    try:
        buf, filename, _ = supplier_excel.export_suppliers_excel(
            sucursal=sucursal,
            categoria=categoria,
            subcategoria=subcategoria,
            q=q,
        )
        return send_file(
            buf,
            as_attachment=True,
            download_name=filename,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
    except Exception as e:
        return jsonify({"success": False, "message": f"Error exportando proveedores a Excel: {e}"}), 500


@app.route('/api/proveedores/import_excel', methods=['POST'])
def api_proveedores_import_excel():
    if 'file' not in request.files:
        return jsonify({"success": False, "message": "No se adjuntó ningún archivo Excel/CSV."}), 400
    f = request.files['file']
    if not f or not f.filename:
        return jsonify({"success": False, "message": "Archivo inválido o vacío."}), 400
    dry_run_raw = str(request.args.get('dry_run', request.form.get('dry_run', '0'))).strip().lower()
    dry_run = dry_run_raw in ('1', 'true', 'yes', 'si')
    file_bytes = f.read()
    res, status_code = supplier_excel.import_suppliers_excel(
        file_bytes,
        filename=f.filename,
        dry_run=dry_run,
        sync_firebase=True,
    )
    return jsonify(res), status_code


@app.route('/api/proveedores/auto_categoria/status', methods=['GET'])
def api_proveedores_auto_categoria_status():
    return jsonify(supplier_autocat.get_autocat_status())


@app.route('/api/proveedores/<int:prov_id>/auto_categoria', methods=['POST'])
def api_proveedores_auto_categoria(prov_id):
    res = supplier_autocat.analyze_supplier(prov_id)
    status_code = res.pop('status_code', 200 if res.get('success') else 400)
    return jsonify(res), status_code


@app.route('/api/proveedores/auto_categoria/aplicar', methods=['POST'])
def api_proveedores_auto_categoria_aplicar():
    data = request.json or {}
    items = data.get('items') or []
    res = supplier_autocat.apply_auto_categories(items)
    if not res.get('success'):
        return jsonify(res), 400
    try:
        firebase_sync.sync_cycle()
    except Exception as e_sync:
        print(f"[Sync] Error sync tras aplicar auto categoría: {e_sync}")
    return jsonify(res)


@app.route('/api/settings/api_key', methods=['POST'])
@login_required
def api_cloud_save_gemini_key():
    data = request.json or {}
    api_key = str(data.get('api_key', '')).strip()
    if not api_key or len(api_key) < 15:
        return jsonify({"success": False, "message": "Ingresá una API Key de Gemini válida"}), 400
    try:
        db_manager.set_config('gemini_api_key', api_key)
        return jsonify({"success": True, "message": "API Key de Gemini guardada correctamente"})
    except Exception as e:
        return jsonify({"success": False, "message": f"Error al guardar la API Key: {e}"}), 500


@app.route('/api/dashboard/stats', methods=['GET'])
def api_dashboard_stats():
    mes = request.args.get('mes', '').strip()
    sucursal_filtro = db_manager.normalize_sucursal(request.args.get('sucursal', ''))
    categoria_filtro = request.args.get('categoria', '').strip()
    subcategoria_filtro = request.args.get('subcategoria', '').strip()
    metodo_filtro = request.args.get('metodo_pago', '').strip()
    estado_filtro = request.args.get('estado', '').strip()

    conn = db_manager.get_connection()
    cursor = conn.cursor()

    SQL_IS_NC_C = db_manager.SQL_IS_NC_C
    arca_suc_clause, arca_suc_params = db_manager.build_arca_sucursal_filter_sql(sucursal_filtro, table_alias='c')
    pnr_suc_clause, pnr_suc_params = db_manager.build_pnr_sucursal_filter_sql(sucursal_filtro, table_alias='pnr')

    # 1. Evolución mensual global (respetando sucursal global si aplica, excluyendo NC descartadas)
    evol_where = ["c.mes IS NOT NULL", "c.mes != ''", "c.estado != 'Descartada'"]
    evol_params = []
    if arca_suc_clause:
        evol_where.append(arca_suc_clause)
        evol_params.extend(arca_suc_params)
    cursor.execute(f'''
        SELECT c.mes, 
               SUM(CASE WHEN {SQL_IS_NC_C} THEN -c.imp_total ELSE c.imp_total END) as total_facturado,
               SUM(CASE WHEN NOT {SQL_IS_NC_C} THEN c.imp_total ELSE 0 END) as total_bruto,
               SUM(CASE WHEN {SQL_IS_NC_C} THEN c.imp_total ELSE 0 END) as total_nc,
               SUM(CASE
                   WHEN NOT {SQL_IS_NC_C} AND c.estado = 'Pagado' THEN (c.imp_total - COALESCE(c.nc_monto_aplicado, 0))
                   WHEN {SQL_IS_NC_C} AND c.estado = 'Pagado' THEN -c.imp_total
                   ELSE 0 END) as total_pagado,
               SUM(CASE WHEN NOT {SQL_IS_NC_C} AND c.estado NOT IN ('Pagado', 'Anulada', 'Descartada') THEN c.imp_total ELSE 0 END) as total_pendiente
        FROM arca_compras_csv c
        WHERE {" AND ".join(evol_where)}
        GROUP BY c.mes
        ORDER BY c.mes ASC
    ''', evol_params)
    evolucion_rows = cursor.fetchall()
    evolucion_mensual = {
        "meses": [r['mes'] for r in evolucion_rows],
        "facturado": [round(float(r['total_facturado'] or 0), 2) for r in evolucion_rows],
        "bruto": [round(float(r['total_bruto'] or 0), 2) for r in evolucion_rows],
        "nc": [round(float(r['total_nc'] or 0), 2) for r in evolucion_rows],
        "pagado": [round(float(r['total_pagado'] or 0), 2) for r in evolucion_rows],
        "pendiente": [round(float(r['total_pendiente'] or 0), 2) for r in evolucion_rows]
    }

    # Construcción dinámica de filtros WHERE (excluyendo siempre NC descartadas del registro contable)
    where_clauses = ["c.estado != 'Descartada'"]
    params = []

    if mes and mes != 'all':
        where_clauses.append("c.mes = ?")
        params.append(mes)

    if arca_suc_clause:
        where_clauses.append(arca_suc_clause)
        params.extend(arca_suc_params)

    if categoria_filtro and categoria_filtro != 'all':
        where_clauses.append("COALESCE(NULLIF(TRIM(p.categoria), ''), 'General') = ? COLLATE NOCASE")
        params.append(categoria_filtro)

    if subcategoria_filtro and subcategoria_filtro != 'all':
        where_clauses.append("COALESCE(NULLIF(TRIM(p.subcategoria), ''), 'Sin Subcategoría') = ? COLLATE NOCASE")
        params.append(subcategoria_filtro)

    if metodo_filtro and metodo_filtro != 'all':
        where_clauses.append("(c.metodo_pago LIKE ? OR c.pagos_detalle_json LIKE ?)")
        params.extend([f"%{metodo_filtro}%", f"%{metodo_filtro}%"])

    if estado_filtro and estado_filtro != 'all':
        if estado_filtro == 'Pagado':
            where_clauses.append("c.estado = 'Pagado'")
        elif estado_filtro == 'Pendiente':
            where_clauses.append(f"(NOT {SQL_IS_NC_C} AND c.estado NOT IN ('Pagado', 'Anulada', 'Descartada'))")
        elif estado_filtro == 'Aplicada':
            where_clauses.append(f"({SQL_IS_NC_C} AND c.estado IN ('Aplicada', 'Parcial'))")
        elif estado_filtro == 'Anulada':
            where_clauses.append("c.estado = 'Anulada'")

    where_sql = "WHERE " + " AND ".join(where_clauses)

    # Where clause para mes + sucursal global (excluyendo descartadas)
    mes_only_clauses = ["c.estado != 'Descartada'"]
    params_mes_only = []
    if mes and mes != 'all':
        mes_only_clauses.append("c.mes = ?")
        params_mes_only.append(mes)
    if arca_suc_clause:
        mes_only_clauses.append(arca_suc_clause)
        params_mes_only.extend(arca_suc_params)
    where_mes_only = "WHERE " + " AND ".join(mes_only_clauses)

    # 2. Desglose por Rubro / Categoría Principal (para el mes y sucursal seleccionados)
    cursor.execute(f'''
        SELECT COALESCE(NULLIF(TRIM(p.categoria), ''), 'General') as rubro,
               SUM(CASE WHEN {SQL_IS_NC_C} THEN -c.imp_total ELSE c.imp_total END) as total,
               COUNT(c.id) as comprobantes_count
        FROM arca_compras_csv c
        LEFT JOIN proveedores p ON p.is_deleted = 0 AND (
            (c.nro_doc_emisor IS NOT NULL AND c.nro_doc_emisor != '' AND REPLACE(p.cuit, '-', '') = REPLACE(c.nro_doc_emisor, '-', ''))
            OR (TRIM(c.denominacion_emisor) = TRIM(p.nombre) COLLATE NOCASE)
        )
        {where_mes_only}
        GROUP BY rubro
        ORDER BY total DESC
    ''', params_mes_only)
    rubro_rows = cursor.fetchall()
    gastos_rubro = {r['rubro']: round(float(r['total'] or 0), 2) for r in rubro_rows}

    # Incorporar gastos no registrados al rubro (respetando mes y sucursal)
    pnr_mes_clauses = ["1=1"]
    pnr_mes_param = []
    if mes and mes != 'all':
        pnr_mes_clauses.append("pnr.fecha LIKE ?")
        pnr_mes_param.append(f"{mes}%")
    if pnr_suc_clause:
        pnr_mes_clauses.append(pnr_suc_clause)
        pnr_mes_param.extend(pnr_suc_params)
    pnr_mes_where = "WHERE " + " AND ".join(pnr_mes_clauses)

    cursor.execute(f'''
        SELECT COALESCE(NULLIF(TRIM(pnr.categoria), ''), 'General') as rubro,
               SUM(pnr.monto) as total
        FROM pagos_no_registrados pnr
        {pnr_mes_where}
        GROUP BY rubro
    ''', pnr_mes_param)
    for pr in cursor.fetchall():
        r_nom = pr['rubro']
        gastos_rubro[r_nom] = round(gastos_rubro.get(r_nom, 0) + float(pr['total'] or 0), 2)

    # 3. Desglose por Subcategoría (para el mes seleccionado o categoría filtrada)
    subcat_where_sql = "WHERE " + " AND ".join(where_clauses) if categoria_filtro and categoria_filtro != 'all' else where_mes_only
    subcat_params = params if categoria_filtro and categoria_filtro != 'all' else params_mes_only

    cursor.execute(f'''
        SELECT COALESCE(NULLIF(TRIM(p.categoria), ''), 'General') as rubro,
               COALESCE(NULLIF(TRIM(p.subcategoria), ''), 'Sin Subcategoría') as subrubro,
               SUM(CASE WHEN {SQL_IS_NC_C} THEN -c.imp_total ELSE c.imp_total END) as total,
               COUNT(c.id) as comprobantes_count
        FROM arca_compras_csv c
        LEFT JOIN proveedores p ON p.is_deleted = 0 AND (
            (c.nro_doc_emisor IS NOT NULL AND c.nro_doc_emisor != '' AND REPLACE(p.cuit, '-', '') = REPLACE(c.nro_doc_emisor, '-', ''))
            OR (TRIM(c.denominacion_emisor) = TRIM(p.nombre) COLLATE NOCASE)
        )
        {subcat_where_sql}
        GROUP BY rubro, subrubro
        ORDER BY total DESC
    ''', subcat_params)
    subcat_rows = cursor.fetchall()
    gastos_subrubro = {}
    for r in subcat_rows:
        label = f"{r['rubro']} > {r['subrubro']}" if r['subrubro'] != 'Sin Subcategoría' else r['rubro']
        gastos_subrubro[label] = round(float(r['total'] or 0), 2)

    # Incorporar gastos no registrados a subcategorías
    pnr_sub_where = pnr_mes_where
    pnr_sub_param = list(pnr_mes_param)
    if categoria_filtro and categoria_filtro != 'all':
        pnr_sub_where += " AND COALESCE(NULLIF(TRIM(pnr.categoria), ''), 'General') = ? COLLATE NOCASE"
        pnr_sub_param.append(categoria_filtro)

    cursor.execute(f'''
        SELECT COALESCE(NULLIF(TRIM(pnr.categoria), ''), 'General') as rubro,
               COALESCE(NULLIF(TRIM(pnr.subcategoria), ''), 'Sin Subcategoría') as subrubro,
               SUM(pnr.monto) as total
        FROM pagos_no_registrados pnr
        {pnr_sub_where}
        GROUP BY rubro, subrubro
    ''', tuple(pnr_sub_param))
    for pr in cursor.fetchall():
        lbl = f"{pr['rubro']} > {pr['subrubro']}" if pr['subrubro'] != 'Sin Subcategoría' else pr['rubro']
        gastos_subrubro[lbl] = round(gastos_subrubro.get(lbl, 0) + float(pr['total'] or 0), 2)

    # 4. Desglose por Categoría de Pago (Pinamar / Leloir / Socios)
    cursor.execute(f'''
        SELECT COALESCE(NULLIF(c.categoria_pago, ''), 'Sin Categorizar') as cat,
               SUM(CASE
                   WHEN NOT {SQL_IS_NC_C} THEN (c.imp_total - COALESCE(c.nc_monto_aplicado, 0))
                   ELSE -c.imp_total END) as total
        FROM arca_compras_csv c
        LEFT JOIN proveedores p ON p.is_deleted = 0 AND (
            (c.nro_doc_emisor IS NOT NULL AND c.nro_doc_emisor != '' AND REPLACE(p.cuit, '-', '') = REPLACE(c.nro_doc_emisor, '-', ''))
            OR (TRIM(c.denominacion_emisor) = TRIM(p.nombre) COLLATE NOCASE)
        )
        {where_sql} AND c.estado = 'Pagado'
        GROUP BY cat
    ''', params)
    cat_rows = cursor.fetchall()
    gastos_categoria = {r['cat']: round(float(r['total'] or 0), 2) for r in cat_rows}

    # 5. Desglose por Método de Pago (con soporte de pagos múltiples y Nota de Crédito)
    cursor.execute(f'''
        SELECT c.tipo_comprobante, c.estado, c.metodo_pago, c.imp_total, c.pagos_detalle_json
        FROM arca_compras_csv c
        LEFT JOIN proveedores p ON p.is_deleted = 0 AND (
            (c.nro_doc_emisor IS NOT NULL AND c.nro_doc_emisor != '' AND REPLACE(p.cuit, '-', '') = REPLACE(c.nro_doc_emisor, '-', ''))
            OR (TRIM(c.denominacion_emisor) = TRIM(p.nombre) COLLATE NOCASE)
        )
        {where_sql} AND c.estado = 'Pagado'
    ''', params)
    gastos_metodo_acc = {}
    for mr in cursor.fetchall():
        mrd = dict(mr)
        if db_manager.is_nc_comprobante(mrd.get('tipo_comprobante')):
            # NC legacy en estado 'Pagado' (Ene-Jul 2026)
            m_norm = db_manager.normalize_payment_method(mrd.get('metodo_pago')) or 'Sin Definir'
            if m_norm != 'Nota de Crédito':
                gastos_metodo_acc[m_norm] = gastos_metodo_acc.get(m_norm, 0.0) - float(mrd.get('imp_total') or 0)
        else:
            det = db_manager.parse_pagos_detalle(mrd)
            if det:
                for p_line in det:
                    m_norm = db_manager.normalize_payment_method(p_line.get('metodo')) or 'Sin Definir'
                    gastos_metodo_acc[m_norm] = gastos_metodo_acc.get(m_norm, 0.0) + float(p_line.get('monto') or 0)
            else:
                m_norm = db_manager.normalize_payment_method(mrd.get('metodo_pago')) or 'Sin Definir'
                gastos_metodo_acc[m_norm] = gastos_metodo_acc.get(m_norm, 0.0) + float(mrd.get('imp_total') or 0)
    gastos_metodo = {k: round(v, 2) for k, v in gastos_metodo_acc.items() if abs(v) > 0.009}

    # 6. Totales y KPIs en el filtro actual
    cursor.execute(f'''
        SELECT SUM(CASE WHEN {SQL_IS_NC_C} THEN -c.imp_total ELSE c.imp_total END) as gran_total,
               SUM(CASE WHEN NOT {SQL_IS_NC_C} THEN c.imp_total ELSE 0 END) as total_bruto,
               SUM(CASE WHEN {SQL_IS_NC_C} THEN c.imp_total ELSE 0 END) as total_nc,
               SUM(CASE WHEN {SQL_IS_NC_C} THEN 1 ELSE 0 END) as notas_credito_count,
               SUM(CASE
                   WHEN NOT {SQL_IS_NC_C} AND c.estado = 'Pagado' THEN (c.imp_total - COALESCE(c.nc_monto_aplicado, 0))
                   WHEN {SQL_IS_NC_C} AND c.estado = 'Pagado' THEN -c.imp_total
                   ELSE 0 END) as total_pagado,
               SUM(CASE WHEN NOT {SQL_IS_NC_C} AND c.estado = 'Pagado' THEN COALESCE(c.nc_monto_aplicado, 0) ELSE 0 END) as pagados_con_nc,
               SUM(CASE WHEN NOT {SQL_IS_NC_C} AND c.estado NOT IN ('Pagado', 'Anulada', 'Descartada') THEN c.imp_total ELSE 0 END) as total_pendiente,
               COUNT(c.id) as total_comprobantes,
               COUNT(DISTINCT c.denominacion_emisor) as total_proveedores
        FROM arca_compras_csv c
        LEFT JOIN proveedores p ON p.is_deleted = 0 AND (
            (c.nro_doc_emisor IS NOT NULL AND c.nro_doc_emisor != '' AND REPLACE(p.cuit, '-', '') = REPLACE(c.nro_doc_emisor, '-', ''))
            OR (TRIM(c.denominacion_emisor) = TRIM(p.nombre) COLLATE NOCASE)
        )
        {where_sql}
    ''', params)
    tot_row = cursor.fetchone()
    gran_total = float(tot_row['gran_total'] or 0)
    total_bruto = float(tot_row['total_bruto'] or 0)
    total_nc = float(tot_row['total_nc'] or 0)
    notas_credito_count = int(tot_row['notas_credito_count'] or 0)
    total_pagado = float(tot_row['total_pagado'] or 0)
    pagados_con_nc = float(tot_row['pagados_con_nc'] or 0)
    total_pendiente = float(tot_row['total_pendiente'] or 0)
    total_comprobantes = int(tot_row['total_comprobantes'] or 0)
    total_proveedores_unicos = int(tot_row['total_proveedores'] or 0)

    # 7. Ranking de Proveedores con Mayor Facturación / Consumo
    cursor.execute(f'''
        SELECT c.denominacion_emisor,
               c.nro_doc_emisor,
               MAX(p.nombre) as prov_nombre,
               MAX(p.alias) as prov_alias,
               MAX(p.sucursal) as prov_sucursal,
               COALESCE(
                   NULLIF(MAX(CASE WHEN LOWER(TRIM(COALESCE(p.categoria, ''))) NOT IN ('', 'general') THEN TRIM(p.categoria) END), ''),
                   NULLIF(TRIM(MAX(p.categoria)), ''),
                   'General'
               ) as categoria,
               COALESCE(NULLIF(MAX(TRIM(p.subcategoria)), ''), '') as subcategoria,
               SUM(CASE WHEN {SQL_IS_NC_C} THEN -c.imp_total ELSE c.imp_total END) as total,
               SUM(CASE WHEN NOT {SQL_IS_NC_C} THEN c.imp_total ELSE 0 END) as total_bruto,
               SUM(CASE WHEN {SQL_IS_NC_C} THEN c.imp_total ELSE 0 END) as total_nc,
               COUNT(c.id) as comprobantes_count
        FROM arca_compras_csv c
        LEFT JOIN proveedores p ON p.is_deleted = 0 AND (
            (c.nro_doc_emisor IS NOT NULL AND c.nro_doc_emisor != '' AND REPLACE(p.cuit, '-', '') = REPLACE(c.nro_doc_emisor, '-', ''))
            OR (TRIM(c.denominacion_emisor) = TRIM(p.nombre) COLLATE NOCASE)
        )
        {where_sql}
        GROUP BY c.denominacion_emisor
        ORDER BY total DESC
    ''', params)
    ranking_rows = cursor.fetchall()

    ranking_completo = []
    for idx, r in enumerate(ranking_rows):
        razon = r['denominacion_emisor'] or 'Desconocido'
        alias = (r['prov_alias'] or '').strip()
        cuit = r['nro_doc_emisor'] or ''
        monto_neto = round(float(r['total'] or 0), 2)
        monto_bruto = round(float(r['total_bruto'] or 0), 2)
        monto_nc = round(float(r['total_nc'] or 0), 2)
        pct = round((monto_neto / gran_total * 100), 1) if gran_total > 0 and monto_neto > 0 else 0.0

        ranking_completo.append({
            "rank": idx + 1,
            "razon_social": razon,
            "cuit": cuit,
            "alias": alias,
            "sucursal": db_manager.normalize_sucursal(r['prov_sucursal']),
            "display_name": alias if alias else razon,
            "categoria": r['categoria'],
            "subcategoria": r['subcategoria'],
            "total": monto_neto,
            "total_neto": monto_neto,
            "total_bruto": monto_bruto,
            "total_nc": monto_nc,
            "comprobantes_count": int(r['comprobantes_count'] or 0),
            "porcentaje": pct
        })

    top_proveedores = ranking_completo[:10]

    # 8. Mapa de Calor y Análisis de Recepción de Facturas por Día
    cursor.execute(f'''
        SELECT CAST(strftime('%w', SUBSTR(c.fecha_emision, 1, 10)) AS INTEGER) as dow,
               COUNT(c.id) as cantidad,
               SUM(CASE WHEN {SQL_IS_NC_C} THEN -c.imp_total ELSE c.imp_total END) as total_monto
        FROM arca_compras_csv c
        LEFT JOIN proveedores p ON p.is_deleted = 0 AND (
            (c.nro_doc_emisor IS NOT NULL AND c.nro_doc_emisor != '' AND REPLACE(p.cuit, '-', '') = REPLACE(c.nro_doc_emisor, '-', ''))
            OR (TRIM(c.denominacion_emisor) = TRIM(p.nombre) COLLATE NOCASE)
        )
        {where_sql} AND c.fecha_emision IS NOT NULL AND LENGTH(c.fecha_emision) >= 10
        GROUP BY dow
        ORDER BY dow ASC
    ''', params)
    dow_rows = cursor.fetchall()

    dias_semana_info = [
        {"dow": 1, "nombre": "Lunes"},
        {"dow": 2, "nombre": "Martes"},
        {"dow": 3, "nombre": "Miércoles"},
        {"dow": 4, "nombre": "Jueves"},
        {"dow": 5, "nombre": "Viernes"},
        {"dow": 6, "nombre": "Sábado"},
        {"dow": 0, "nombre": "Domingo"}
    ]

    dow_map = {int(r['dow']): (int(r['cantidad'] or 0), round(float(r['total_monto'] or 0), 2)) for r in dow_rows if r['dow'] is not None}
    total_facturas_mapa = sum(v[0] for v in dow_map.values())
    max_dow_cant = max((v[0] for v in dow_map.values()), default=0)

    heatmap_dias_semana = []
    dia_pico_nombre = "-"
    dia_pico_cant = 0

    for d in dias_semana_info:
        cant, monto = dow_map.get(d['dow'], (0, 0.0))
        pct = round((cant / total_facturas_mapa * 100), 1) if total_facturas_mapa > 0 else 0.0
        is_pico = (cant == max_dow_cant and cant > 0)
        if is_pico and dia_pico_nombre == "-":
            dia_pico_nombre = d['nombre']
            dia_pico_cant = cant

        heatmap_dias_semana.append({
            "dow": d['dow'],
            "nombre": d['nombre'],
            "cantidad": cant,
            "monto": monto,
            "porcentaje": pct,
            "es_pico": is_pico
        })

    # Consulta por fecha individual para la cuadrícula calendario
    cursor.execute(f'''
        SELECT SUBSTR(c.fecha_emision, 1, 10) as fecha,
               CAST(strftime('%w', SUBSTR(c.fecha_emision, 1, 10)) AS INTEGER) as dow,
               CAST(strftime('%d', SUBSTR(c.fecha_emision, 1, 10)) AS INTEGER) as dia_num,
               COUNT(c.id) as cantidad,
               SUM(CASE WHEN {SQL_IS_NC_C} THEN -c.imp_total ELSE c.imp_total END) as total_monto
        FROM arca_compras_csv c
        LEFT JOIN proveedores p ON p.is_deleted = 0 AND (
            (c.nro_doc_emisor IS NOT NULL AND c.nro_doc_emisor != '' AND REPLACE(p.cuit, '-', '') = REPLACE(c.nro_doc_emisor, '-', ''))
            OR (TRIM(c.denominacion_emisor) = TRIM(p.nombre) COLLATE NOCASE)
        )
        {where_sql} AND c.fecha_emision IS NOT NULL AND LENGTH(c.fecha_emision) >= 10
        GROUP BY SUBSTR(c.fecha_emision, 1, 10)
        ORDER BY fecha ASC
    ''', params)
    fechas_rows = cursor.fetchall()

    heatmap_fechas = []
    fecha_record = "-"
    fecha_record_cant = 0
    for r in fechas_rows:
        cnt = int(r['cantidad'] or 0)
        if cnt > fecha_record_cant:
            fecha_record_cant = cnt
            fecha_record = r['fecha']
        heatmap_fechas.append({
            "fecha": r['fecha'],
            "dow": int(r['dow']) if r['dow'] is not None else 0,
            "dia_num": int(r['dia_num']) if r['dia_num'] is not None else 0,
            "cantidad": cnt,
            "monto": round(float(r['total_monto'] or 0), 2)
        })

    mapa_calor = {
        "total_facturas": total_facturas_mapa,
        "dias_semana": heatmap_dias_semana,
        "fechas": heatmap_fechas,
        "dia_pico": {
            "nombre": dia_pico_nombre,
            "cantidad": dia_pico_cant
        },
        "fecha_record": {
            "fecha": fecha_record,
            "cantidad": fecha_record_cant
        }
    }

    cursor.execute(f"SELECT SUM(pnr.monto), COUNT(*) FROM pagos_no_registrados pnr {pnr_mes_where}", pnr_mes_param)
    pnr_r = cursor.fetchone()
    pnr_tot = float(pnr_r[0] or 0) if pnr_r else 0.0
    pnr_cnt = int(pnr_r[1] or 0) if pnr_r else 0
    total_consolidado = gran_total + pnr_tot

    rubro_analytics = db_manager.compute_dashboard_rubro_analytics(
        cursor,
        mes=mes,
        sucursal_filtro=sucursal_filtro,
        categoria_filtro=categoria_filtro,
    )

    conn.close()
    tree = db_manager.get_categories_tree()

    return jsonify({
        "evolucion_mensual": evolucion_mensual,
        "gastos_categoria": gastos_categoria,
        "gastos_metodo": gastos_metodo,
        "gastos_rubro": gastos_rubro,
        "gastos_subrubro": gastos_subrubro,
        "rubros_detalle": rubro_analytics["rubros_detalle"],
        "subrubros_detalle": rubro_analytics["subrubros_detalle"],
        "top_categorias": rubro_analytics["top_categorias"],
        "rubros_insights": rubro_analytics["rubros_insights"],
        "top_proveedores": top_proveedores,
        "ranking_proveedores": ranking_completo,
        "mapa_calor": mapa_calor,
        "resumen": {
            "total_facturado": round(gran_total, 2),
            "total_neto": round(gran_total, 2),
            "total_bruto": round(total_bruto, 2),
            "total_nc": round(total_nc, 2),
            "notas_credito": notas_credito_count,
            "total_no_registrados": round(pnr_tot, 2),
            "cantidad_no_registrados": pnr_cnt,
            "total_consolidado": round(total_consolidado, 2),
            "total_pagado": round(total_pagado, 2),
            "pagados_con_nc": round(pagados_con_nc, 2),
            "total_pendiente": round(total_pendiente, 2),
            "total_comprobantes": total_comprobantes,
            "total_proveedores": total_proveedores_unicos
        },
        "categorias_tree": tree,
        "filtros_activos": {
            "mes": mes or 'all',
            "sucursal": sucursal_filtro or 'all',
            "categoria": categoria_filtro or 'all',
            "subcategoria": subcategoria_filtro or 'all',
            "metodo_pago": metodo_filtro or 'all',
            "estado": estado_filtro or 'all'
        }
    })


# ==========================================
# RUTAS APARTADO IMPOSITIVO (IVA, PERCEPCIONES & AUDITORÍA FISCAL)
# ==========================================

@app.route('/api/impositivo/resumen', methods=['GET'])
def api_impositivo_resumen():
    import fiscal_engine
    mes = request.args.get('mes', '').strip()
    sucursal = db_manager.normalize_sucursal(request.args.get('sucursal', ''))
    tipo_filtro = request.args.get('tipo', '').strip()
    estado_conc = request.args.get('estado', '').strip()
    q = request.args.get('q', '').strip()

    conn = db_manager.get_connection()
    try:
        payload = fiscal_engine.build_fiscal_dashboard_data(
            conn,
            mes=mes,
            sucursal=sucursal,
            tipo_filtro=tipo_filtro,
            estado_conciliacion=estado_conc,
            search_query=q
        )
    finally:
        conn.close()
    return jsonify(payload)


@app.route('/api/impositivo/import_arca', methods=['POST'])
def api_impositivo_import_arca():
    import fiscal_engine
    if 'file' not in request.files:
        return jsonify({"success": False, "message": "No se seleccionó ningún archivo ARCA (.xlsx / .csv)."}), 400
    f = request.files['file']
    if not f or not f.filename:
        return jsonify({"success": False, "message": "Archivo inválido."}), 400
    fname_low = f.filename.lower()
    if not fname_low.endswith(('.xlsx', '.xls', '.csv')):
        return jsonify({"success": False, "message": "Formato no soportado. Suba un archivo .xlsx, .xls o .csv de ARCA."}), 400

    try:
        raw_bytes = f.read()
        parsed_rows, meta = fiscal_engine.parse_arca_file_bytes(raw_bytes, filename=f.filename)
        if not parsed_rows:
            return jsonify({"success": False, "message": "No se encontraron comprobantes válidos en el archivo."}), 400
        ing_res = fiscal_engine.ingest_arca_fiscal_rows(parsed_rows, insert_missing=True, mark_sync=True)
        ocr_res = fiscal_engine.cross_check_ocr_invoices(mes=None, scan_pdfs=True, allow_tesseract=False)
        try:
            firebase_sync.sync_cycle()
        except Exception as e_sync:
            print(f"[Sync] Error sync tras import ARCA impositivo: {e_sync}")
        return jsonify({
            "success": True,
            "meta": meta,
            "ingesta": ing_res,
            "cruce_ocr": ocr_res,
            "message": (
                f"ARCA procesado: {ing_res['actualizados']} comprobantes enriquecidos con alícuotas IVA/Otros Tributos, "
                f"{ing_res['insertados']} nuevos importados, {ocr_res['vinculados_nuevos']} nuevos cruces OCR."
            )
        })
    except Exception as e:
        return jsonify({"success": False, "message": f"Error procesando archivo ARCA: {str(e)}"}), 400


@app.route('/api/impositivo/cruzar_ocr', methods=['POST'])
def api_impositivo_cruzar_ocr():
    import fiscal_engine
    data = request.get_json(silent=True) or {}
    mes = str(data.get('mes') or '').strip()
    usar_ocr = bool(data.get('usar_ocr_imagenes', False))
    backfill_csv = bool(data.get('backfill_csv_local', True))

    bf_res = {"archivos": 0, "actualizados": 0, "insertados": 0}
    if backfill_csv:
        csv_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "CSV ARCA")
        if os.path.isdir(csv_dir):
            bf_res = fiscal_engine.backfill_from_csv_folder(csv_dir, insert_missing=False, mark_sync=True)

    ocr_res = fiscal_engine.cross_check_ocr_invoices(
        mes=mes if (mes and mes != 'all') else None,
        scan_pdfs=True,
        allow_tesseract=usar_ocr
    )
    try:
        firebase_sync.sync_cycle()
    except Exception as e_sync:
        print(f"[Sync] Error sync tras cruce OCR impositivo: {e_sync}")

    return jsonify({
        "success": True,
        "backfill_csv": bf_res,
        "cruce_ocr": ocr_res,
        "message": (
            f"Cruce completado: {ocr_res['vinculados_nuevos']} comprobantes vinculados a OCR, "
            f"{ocr_res['pdfs_escaneados']} PDFs analizados ({ocr_res['pdfs_con_percepciones']} con percepciones)"
            + (f" · {bf_res['actualizados']} registros actualizados desde CSV ARCA." if bf_res.get('actualizados') else ".")
        )
    })


@app.route('/api/impositivo/comprobante/<int:arca_id>/otros_tributos', methods=['POST'])
def api_impositivo_update_otros_tributos(arca_id):
    data = request.get_json() or {}
    reset = bool(data.get('reset', False))
    res = db_manager.update_arca_otros_tributos_manual(arca_id, detalle_dict=data, reset=reset)
    code = res.pop('status_code', 200)
    if res.get('success'):
        try:
            firebase_sync.sync_cycle()
        except Exception as e_sync:
            print(f"[Sync] Error sync tras editar otros_tributos: {e_sync}")
    return jsonify(res), code


@app.route('/api/impositivo/reglas_cuit', methods=['GET', 'POST'])
def api_impositivo_reglas_cuit():
    if request.method == 'GET':
        return jsonify({"success": True, "reglas": db_manager.get_reglas_fiscales_proveedores()})

    data = request.get_json() or {}
    res = db_manager.save_regla_fiscal_proveedor(
        cuit=data.get('cuit', ''),
        proveedor_nombre=data.get('proveedor_nombre', ''),
        reglas_list=data.get('reglas', []),
        notas=data.get('notas', '')
    )
    if not res.get('success'):
        return jsonify(res), 400
    try:
        firebase_sync.sync_cycle()
    except Exception as e_sync:
        print(f"[Sync] Error sync tras guardar regla CUIT: {e_sync}")
    return jsonify(res)


@app.route('/api/impositivo/reglas_cuit/<int:rule_id>', methods=['DELETE'])
def api_impositivo_delete_regla_cuit(rule_id):
    doc_uuid = db_manager.delete_regla_fiscal_proveedor(rule_id)
    if doc_uuid is None:
        return jsonify({"success": False, "message": "Regla no encontrada."}), 404
    try:
        firebase_sync.sync_cycle()
    except Exception as e_sync:
        print(f"[Sync] Error sync tras eliminar regla CUIT: {e_sync}")
    return jsonify({"success": True, "message": "Regla fiscal eliminada."})


@app.route('/api/impositivo/export_excel', methods=['GET'])
def api_impositivo_export_excel():
    import fiscal_engine
    mes = request.args.get('mes', '').strip()
    sucursal = db_manager.normalize_sucursal(request.args.get('sucursal', ''))
    tipo_filtro = request.args.get('tipo', '').strip()
    estado_conc = request.args.get('estado', '').strip()
    q = request.args.get('q', '').strip()

    conn = db_manager.get_connection()
    try:
        payload = fiscal_engine.build_fiscal_dashboard_data(
            conn,
            mes=mes,
            sucursal=sucursal,
            tipo_filtro=tipo_filtro,
            estado_conciliacion=estado_conc,
            search_query=q
        )
    finally:
        conn.close()

    output = fiscal_engine.generate_fiscal_excel_bytes(payload)
    part_mes = mes if (mes and mes != 'all') else 'todos'
    part_suc = f"_{sucursal}" if sucursal else ''
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    filename = f"Auditoria_Impositiva_IVA_{part_mes}{part_suc}_{ts}.xlsx"
    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=filename
    )


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)

