import sys
import os
import time
import threading
import importlib
import re
import json
from datetime import datetime
from flask import Flask, render_template, jsonify, request, send_from_directory, send_file
from werkzeug.utils import secure_filename
from watcher import watcher_manager
from update_suppliers import update_config_suppliers
import doctor
import config
import license_manager
import db_manager
import firebase_sync

try:
    db_manager.init_db()
except Exception as e:
    print(f"Error al inicializar DB control interno: {e}")

try:
    firebase_sync.start_sync_engine(interval=15)
except Exception as e:
    print(f"Error al iniciar Firebase Sync Engine: {e}")

if getattr(sys, 'frozen', False):
    template_folder = os.path.join(sys._MEIPASS, 'templates')
    static_folder = os.path.join(sys._MEIPASS, 'static')
    app = Flask(__name__, template_folder=template_folder, static_folder=static_folder)
else:
    app = Flask(__name__)

@app.route('/api/firebase/status', methods=['GET'])
def api_firebase_status():
    return jsonify(firebase_sync.get_sync_status())

@app.route('/api/firebase/sync_now', methods=['POST'])
def api_firebase_sync_now():
    firebase_sync.sync_cycle(force_pull=True)
    status = firebase_sync.get_sync_status()
    return jsonify({"success": True, "message": "Sincronización forzada completada", **status})

@app.route('/api/firebase/full_resync', methods=['POST', 'GET'])
def api_firebase_full_resync():
    cleanup_res = firebase_sync.cleanup_firestore_duplicates()
    reconciled = firebase_sync.reconcile_with_firestore()
    firebase_sync.pull_remote_changes(force_full=True)
    firebase_sync.push_local_changes()
    return jsonify({"success": True, "reconciled": reconciled, "cleanup": cleanup_res, "status": firebase_sync.get_sync_status()})

app.config['UPLOAD_FOLDER'] = config.CSV_ARCA_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024 # 16 MB max

# Control de ciclo de vida (Auto-Apagado)
last_ping_time = time.time()

@app.before_request
def update_last_ping():
    global last_ping_time
    last_ping_time = time.time()

@app.route('/api/ping', methods=['POST'])
def ping():
    global last_ping_time
    last_ping_time = time.time()
    return jsonify({"status": "ok"})

@app.after_request
def add_header(response):
    if request.path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, post-check=0, pre-check=0, max-age=0'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '-1'
    return response

def count_files(directory):
    if not os.path.exists(directory):
        return 0
    valid_exts = tuple(config.ALLOWED_EXTENSIONS)
    return sum(1 for root, dirs, files in os.walk(directory) for f in files if f.lower().endswith(valid_exts))

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/status')
def status():
    pending = count_files(config.INPUT_FOLDER)
    processed = count_files(config.OUTPUT_FOLDER)
    unrecognized = count_files(config.UNRECOGNIZED_FOLDER)
    remitos = count_files(config.REMITOS_FOLDER)
    
    return jsonify({
        "watcher_running": watcher_manager.is_running,
        "stats": {
            "pending": pending,
            "processed": processed,
            "unrecognized": unrecognized,
            "remitos": remitos
        }
    })

@app.route('/api/suppliers')
def get_suppliers():
    import json
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT id, nombre, cuit, categoria, subcategoria, sucursal, alias, keywords, detalles FROM proveedores WHERE is_deleted = 0 ORDER BY nombre ASC")
        rows = cursor.fetchall()
    finally:
        conn.close()

    suppliers = []
    for r in rows:
        kw = json.loads(r['keywords']) if r['keywords'] else []
        det = json.loads(r['detalles']) if r['detalles'] else {}
        cat_val = r['categoria'] or 'General'
        suppliers.append({
            "id": r['id'],
            "name": r['nombre'],
            "nombre": r['nombre'],
            "cuit": r['cuit'] or '',
            "category": cat_val,
            "categoria": cat_val,
            "subcategoria": r['subcategoria'] or '',
            "sucursal": db_manager.normalize_sucursal(r['sucursal']),
            "alias": r['alias'] or '',
            "keywords": kw,
            "regex": det.get("invoice_regex", r"(\d{4,5}\s*-\s*\d{8})")
        })
    return jsonify(suppliers)

@app.route('/api/suppliers/stats')
def supplier_stats():
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM proveedores")
    total_suppliers = cursor.fetchone()[0] or 0
    conn.close()

    current_year = str(datetime.now().year)
    supplier_counts = {}
    total_invoices_ytd = 0
    valid_exts = tuple(config.ALLOWED_EXTENSIONS) if hasattr(config, 'ALLOWED_EXTENSIONS') else ('.pdf', '.png', '.jpg', '.jpeg', '.tiff', '.bmp')

    if os.path.exists(config.OUTPUT_FOLDER):
        for root, dirs, files in os.walk(config.OUTPUT_FOLDER):
            for file in files:
                if file.startswith('.') or not file.lower().endswith(valid_exts):
                    continue
                rel_path = os.path.relpath(os.path.join(root, file), config.OUTPUT_FOLDER)
                parts = rel_path.replace('\\', '/').split('/')
                if len(parts) >= 4:
                    year, month, supplier = parts[0], parts[1], parts[2]
                else:
                    year, month, supplier = "-", "-", "Desconocido"
                
                if year == current_year:
                    total_invoices_ytd += 1
                    supplier_counts[supplier] = supplier_counts.get(supplier, 0) + 1

    sorted_suppliers = sorted(supplier_counts.items(), key=lambda x: x[1], reverse=True)
    
    top_10 = []
    for rank, (supplier_name, count) in enumerate(sorted_suppliers[:10], 1):
        pct = round((count / total_invoices_ytd * 100), 1) if total_invoices_ytd > 0 else 0
        top_10.append({
            "rank": rank,
            "name": supplier_name,
            "count": count,
            "percentage": pct
        })
        
    return jsonify({
        "total_suppliers": total_suppliers,
        "current_year": current_year,
        "total_invoices_ytd": total_invoices_ytd,
        "top_suppliers": top_10
    })

@app.route('/api/progress')
def progress():
    return jsonify({
        "is_processing_batch": watcher_manager.is_processing_batch,
        "is_ai_processing": watcher_manager.is_ai_processing,
        "total": watcher_manager.total_files_to_process,
        "processed": watcher_manager.files_processed_so_far
    })

@app.route('/api/processed_invoices')
def processed_invoices():
    try:
        db_invs = db_manager.get_processed_invoices_from_db()
        if db_invs:
            result = []
            for r in db_invs:
                result.append({
                    "id": r.get('id'),
                    "filename": r['filename'],
                    "supplier": r['supplier'],
                    "date": f"{r['month']} {r['year']}",
                    "path": r['filepath'],
                    "cuit": r.get('cuit') or '',
                    "cae": r.get('cae') or '',
                    "total": r.get('total') or 0,
                    "arca_match": bool(r.get('arca_match')),
                    "arca_id": r.get('arca_id'),
                    "match_date": r.get('match_date') or '',
                    "match_metodo": r.get('match_metodo') or ''
                })
            return jsonify(result)
    except Exception as ex:
        print(f"Error consultando facturas en BD: {ex}")
        
    invoices = []
    if os.path.exists(config.OUTPUT_FOLDER):
        for root, dirs, files in os.walk(config.OUTPUT_FOLDER):
            for file in files:
                if file == '.gitkeep':
                    continue
                rel_path = os.path.relpath(os.path.join(root, file), config.OUTPUT_FOLDER)
                parts = rel_path.replace('\\', '/').split('/')
                if len(parts) >= 4:
                    year, month, supplier = parts[0], parts[1], parts[2]
                    filename = parts[-1]
                else:
                    year, month, supplier = "-", "-", "Desconocido"
                    filename = file
                    
                invoices.append({
                    "filename": filename,
                    "supplier": supplier,
                    "date": f"{month} {year}",
                    "path": rel_path.replace('\\', '/')
                })
    return jsonify(invoices)

def parse_error_log():
    log_path = os.path.join(config.REGISTROS_FOLDER, "errores_debug.txt")
    error_map = {}
    if not os.path.exists(log_path):
        return error_map
        
    try:
        with open(log_path, 'r', encoding='utf-8') as f:
            content = f.read()
            
        blocks = content.split("=========================================")
        for block in blocks:
            lines = [l.strip() for l in block.strip().split('\n') if l.strip()]
            if not lines:
                continue
            
            timestamp = ""
            filename = ""
            error_type = ""
            details = []
            in_details = False
            
            for line in lines:
                if line.startswith("Fecha/Hora:"):
                    timestamp = line.replace("Fecha/Hora:", "").strip()
                elif line.startswith("Archivo:"):
                    filename = line.replace("Archivo:", "").strip()
                elif line.startswith("Tipo de Error:"):
                    error_type = line.replace("Tipo de Error:", "").strip()
                elif line.startswith("Detalles:"):
                    in_details = True
                elif in_details:
                    details.append(line)
                    
            if filename:
                error_map[filename] = {
                    "timestamp": timestamp,
                    "error_type": error_type or "No reconocido",
                    "details": "\n".join(details) if details else "Sin detalles adicionales."
                }
    except Exception as e:
        print(f"Error parseando errores_debug.txt: {e}")
        
    return error_map

@app.route('/api/unrecognized_invoices')
def unrecognized_invoices():
    error_map = parse_error_log()
    invoices = []
    if os.path.exists(config.UNRECOGNIZED_FOLDER):
        for root, dirs, files in os.walk(config.UNRECOGNIZED_FOLDER):
            for file in files:
                if file == '.gitkeep':
                    continue
                rel_path = os.path.relpath(os.path.join(root, file), config.UNRECOGNIZED_FOLDER).replace('\\', '/')
                err_info = error_map.get(file, {
                    "timestamp": "-",
                    "error_type": "No reconocido",
                    "details": "El comprobante no pudo ser clasificado como factura fiscal ni remito."
                })
                invoices.append({
                    "filename": file,
                    "error_type": err_info["error_type"],
                    "details": err_info["details"],
                    "date": err_info["timestamp"],
                    "path": rel_path
                })
    return jsonify(invoices)

@app.route('/api/unrecognized_file/<path:filepath>')
def serve_unrecognized_file(filepath):
    return send_from_directory(config.UNRECOGNIZED_FOLDER, filepath)

@app.route('/api/processed_remitos')
def processed_remitos():
    remitos = []
    if os.path.exists(config.REMITOS_FOLDER):
        for root, dirs, files in os.walk(config.REMITOS_FOLDER):
            for file in files:
                if file == '.gitkeep':
                    continue
                rel_path = os.path.relpath(os.path.join(root, file), config.REMITOS_FOLDER)
                parts = rel_path.replace('\\', '/').split('/')
                if len(parts) >= 3:
                    year, month = parts[0], parts[1]
                    filename = parts[-1]
                else:
                    year, month = "-", "-"
                    filename = file
                    
                remitos.append({
                    "filename": filename,
                    "supplier": "Remito / Comprobante No Fiscal",
                    "date": f"{month} {year}",
                    "path": rel_path.replace('\\', '/')
                })
    return jsonify(remitos)

@app.route('/api/remito_file/<path:filepath>')
def serve_remito_file(filepath):
    return send_from_directory(config.REMITOS_FOLDER, filepath)

@app.route('/api/user_history', methods=['GET', 'DELETE'])
def handle_user_history():
    from processor import get_user_history, clear_user_history
    if request.method == 'DELETE':
        success = clear_user_history()
        return jsonify({"success": success, "message": "Historial limpiado correctamente"})
    else:
        return jsonify(get_user_history())

@app.route('/api/file/<path:filepath>')
def serve_file(filepath):
    return send_from_directory(config.OUTPUT_FOLDER, filepath)

import zipfile

@app.route('/api/upload_csv', methods=['POST'])
def upload_csv():
    try:
        if 'file' not in request.files:
            return jsonify({"success": False, "message": "No se envió ningún archivo"}), 400
        file = request.files['file']
        if not file or file.filename == '':
            return jsonify({"success": False, "message": "Ningún archivo seleccionado"}), 400
            
        raw_name = file.filename
        ext = os.path.splitext(raw_name)[1].lower()
        
        if ext in ['.csv', '.zip']:
            safe_name = secure_filename(raw_name)
            name_part, ext_part = os.path.splitext(safe_name)
            timestamp = time.strftime('%Y%m%d_%H%M%S')
            
            if not name_part or len(name_part) < 2:
                final_name = f"upload_{timestamp}{ext_part}"
            else:
                final_name = f"{name_part}_{timestamp}{ext_part}"
                
            os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], final_name)
            
            try:
                file.save(file_path)
            except PermissionError:
                import uuid
                fallback_name = f"upload_{timestamp}_{uuid.uuid4().hex[:6]}{ext_part}"
                file_path = os.path.join(app.config['UPLOAD_FOLDER'], fallback_name)
                file.save(file_path)
            
            if ext == '.zip':
                try:
                    with zipfile.ZipFile(file_path, 'r') as zip_ref:
                        for zip_info in zip_ref.infolist():
                            if zip_info.filename.lower().endswith('.csv'):
                                zip_info.filename = os.path.basename(zip_info.filename)
                                zip_ref.extract(zip_info, app.config['UPLOAD_FOLDER'])
                    os.remove(file_path)
                except Exception as e:
                    return jsonify({"success": False, "message": f"Error extrayendo ZIP: {e}"}), 500

            # Trigger update
            from update_suppliers import update_config_suppliers
            result = update_config_suppliers()
            
            # Reload processor indices and config so it recognizes new suppliers without restarting
            import processor
            processor.reload_config()
            
            if not result:
                result = {"success": True, "message": "Proceso finalizado correctamente."}
            elif isinstance(result, dict) and "success" not in result:
                result["success"] = True
            
            return jsonify(result)
            
        return jsonify({"success": False, "message": "Tipo de archivo inválido. Solo se admiten archivos CSV o ZIP."}), 400
    except Exception as e:
        print(f"Error en /api/upload_csv: {e}", flush=True)
        return jsonify({"success": False, "message": f"Error procesando archivo CSV: {str(e)}"}), 500

@app.route('/api/upload_invoice', methods=['POST'])
def upload_invoice():
    try:
        if 'file' not in request.files:
            return jsonify({"success": False, "message": "No se envió ningún archivo"}), 400
        file = request.files['file']
        if not file or file.filename == '':
            return jsonify({"success": False, "message": "Ningún archivo seleccionado"}), 400
            
        valid_exts = tuple(config.ALLOWED_EXTENSIONS)
        if file and file.filename.lower().endswith(valid_exts):
            raw_name = file.filename
            safe_name = secure_filename(raw_name)
            name, ext = os.path.splitext(raw_name)
            timestamp = time.strftime('%Y%m%d_%H%M%S')
            
            if not safe_name or len(safe_name) < 4:
                filename = f"factura_{timestamp}{ext.lower()}"
            else:
                s_name, s_ext = os.path.splitext(safe_name)
                filename = f"{s_name}_{timestamp}{s_ext}"
            
            file_path = os.path.join(config.INPUT_FOLDER, filename)
            file.save(file_path)
            
            # Iniciar el vigía automáticamente
            watcher_manager.start()
            
            return jsonify({"success": True, "message": "Factura cargada exitosamente"})
            
        return jsonify({"success": False, "message": "Tipo de archivo no permitido. Sube un PDF o Imagen."}), 400
    except Exception as e:
        print(f"Error en /api/upload_invoice: {e}", flush=True)
        return jsonify({"success": False, "message": f"Error al subir factura: {str(e)}"}), 500

@app.route('/api/license/status')
def license_status():
    force = request.args.get('force', 'false').lower() == 'true'
    status = license_manager.check_license_status(force_network=force)
    return jsonify(status)

@app.route('/api/watcher/start', methods=['POST'])
def start_watcher():
    lic_status = license_manager.check_license_status()
    if not lic_status.get("valid"):
        return jsonify({"success": False, "message": f"Licencia inactiva: {lic_status.get('message')}"})
    
    import processor
    processor.reload_config()
    
    success, msg = watcher_manager.start()
    return jsonify({"success": success, "message": msg})

@app.route('/api/watcher/stop', methods=['POST'])
def stop_watcher():
    success, msg = watcher_manager.stop()
    return jsonify({"success": success, "message": msg})

@app.route('/api/settings/api_key', methods=['POST'])
def save_api_key():
    data = request.get_json()
    api_key = data.get('api_key', '').strip()
    
    if not api_key:
        return jsonify({"success": False, "message": "La API Key no puede estar vacía"}), 400
        
    try:
        db_manager.set_config('gemini_api_key', api_key)
        api_key_path = os.path.join(config.BASE_DIR, 'api_key.txt')
        obfuscated_key = config.obfuscate_key(api_key)
        with open(api_key_path, 'w', encoding='utf-8') as f:
            f.write(obfuscated_key)
        config.AI_API_KEY = api_key
        return jsonify({"success": True, "message": "API Key guardada correctamente en la base de datos"})
    except Exception as e:
        return jsonify({"success": False, "message": f"Error al guardar la clave: {e}"}), 500

@app.route('/api/settings/get_api_key', methods=['GET'])
def get_api_key():
    key = db_manager.get_config('gemini_api_key') or getattr(config, 'AI_API_KEY', '')
    if key == "TU_API_KEY_AQUI":
        key = ""
    return jsonify({"api_key": key})

@app.route('/api/settings/cuit', methods=['POST'])
def save_cuit():
    data = request.get_json()
    cuit = data.get('cuit', '').strip()
    
    import re
    cuit_digits = re.sub(r'\D', '', cuit)
    if len(cuit_digits) == 11:
        cuit_formatted = f"{cuit_digits[:2]}-{cuit_digits[2:10]}-{cuit_digits[10]}"
    else:
        cuit_formatted = cuit
    
    try:
        cuit_path = os.path.join(config.BASE_DIR, 'my_cuit.txt')
        with open(cuit_path, 'w', encoding='utf-8') as f:
            f.write(cuit_formatted)
        config.MY_CUIT = cuit_formatted
        
        # Recargar para que processor también se entere (por si acaso)
        import processor
        processor.reload_config()
        
        return jsonify({"success": True, "message": "CUIT guardado correctamente"})
    except Exception as e:
        return jsonify({"success": False, "message": f"Error al guardar CUIT: {e}"}), 500

@app.route('/api/settings/get_cuit', methods=['GET'])
def get_cuit():
    cuit = getattr(config, 'MY_CUIT', '')
    return jsonify({"cuit": cuit})

# --- Rutas Bot Sincronización ARCA ---
import arca_bot

@app.route('/api/settings/force-sync', methods=['POST'])
def force_sync():
    try:
        # Pull everything from Firebase
        import firebase_sync
        firebase_sync.pull_remote_changes(force_full=True)
        return jsonify({"success": True, "message": "Sincronización completa desde Firebase realizada."})
    except Exception as e:
        return jsonify({"success": False, "message": f"Error en sincronización: {e}"}), 500

@app.route('/api/arca/credentials', methods=['GET', 'POST'])
def arca_credentials():
    if request.method == 'GET':
        creds = arca_bot.get_arca_credentials()
        has_api_key = bool(config.AI_API_KEY and config.AI_API_KEY != "TU_API_KEY_AQUI")
        if creds:
            return jsonify({
                "configured": True,
                "cuit": creds.get("cuit", ""),
                "representada": creds.get("representada", ""),
                "has_clave": bool(creds.get("clave")),
                "has_api_key": has_api_key,
                "updated_at": creds.get("updated_at")
            })
        return jsonify({"configured": False, "cuit": "", "representada": "", "has_clave": False, "has_api_key": has_api_key})
    
    data = request.json or {}
    cuit = data.get("cuit", "")
    clave = data.get("clave", "")
    representada = data.get("representada", "")
    api_key = data.get("api_key", "").strip()

    if api_key:
        try:
            api_key_path = os.path.join(config.BASE_DIR, 'api_key.txt')
            obfuscated_key = config.obfuscate_key(api_key)
            with open(api_key_path, 'w', encoding='utf-8') as f:
                f.write(obfuscated_key)
            config.AI_API_KEY = api_key
        except Exception as e_key:
            print(f"Error guardando API Key en modal: {e_key}")

    try:
        arca_bot.save_arca_credentials(cuit, clave, representada)
        return jsonify({"success": True, "message": "Credenciales guardadas de forma segura."})
    except ValueError as ve:
        return jsonify({"success": False, "message": str(ve)}), 400
    except Exception as e:
        return jsonify({"success": False, "message": f"Error guardando credenciales: {e}"}), 500

@app.route('/api/arca/sync', methods=['POST'])
def arca_sync():
    lic_status = license_manager.check_license_status()
    if not lic_status.get("valid"):
        return jsonify({"success": False, "message": f"Licencia inactiva: {lic_status.get('message')}"})
    
    creds = arca_bot.get_arca_credentials()
    if not creds or not creds.get("cuit") or not creds.get("clave"):
        return jsonify({"success": False, "configured": False, "message": "Debes configurar tu CUIT y Clave Fiscal de ARCA antes de sincronizar."}), 400

    status = arca_bot.get_bot_status()
    if status.get("running"):
        return jsonify({"success": False, "message": "La sincronización con ARCA ya está en curso."})

    req_data = request.get_json(silent=True) or {}
    full_year = req_data.get("full_year", False)

    def run_async():
        res = arca_bot.run_arca_bot_sync(full_year=full_year)
        try:
            import processor
            processor.reload_config()
        except Exception as e_reload:
            print(f"Error reordenando configuración tras sync: {e_reload}")
        # Auto-importar compras ARCA a la DB después del sync
        try:
            res_imp = _import_arca_csv_to_db(config.CSV_ARCA_FOLDER, origen='ARCA Bot Sync')
            n_importados = res_imp.get('nuevas_importadas', 0) if isinstance(res_imp, dict) else res_imp
            print(f"[ARCA-SYNC] {n_importados} nuevas compras importadas a arca_compras_csv.", flush=True)
        except Exception as e_import:
            print(f"[ARCA-SYNC] Error importando compras a DB: {e_import}", flush=True)

    thread = threading.Thread(target=run_async)
    thread.start()
    return jsonify({"success": True, "message": "Iniciando sincronización automatizada con ARCA..."})

@app.route('/api/arca/status', methods=['GET'])
def arca_status():
    return jsonify(arca_bot.get_bot_status())

@app.route('/api/arca/logs', methods=['GET'])
def arca_logs():
    return jsonify({"logs": arca_bot.get_arca_logs()})

@app.route('/api/doctor/scan', methods=['GET'])
def doctor_scan():
    try:
        enable_ai = request.args.get('ai', 'true').lower() in ('true', '1', 'yes')
        anomalies = doctor.scan_database(enable_ai=enable_ai)
        return jsonify({"success": True, "anomalies": anomalies, "count": len(anomalies)})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500

@app.route('/api/doctor/fix', methods=['POST'])
def doctor_fix():
    try:
        data = request.json or {}
        enable_ai = data.get('enable_ai', True)
        result = doctor.fix_database(enable_ai=enable_ai)
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500

@app.route('/api/doctor/clear-report', methods=['POST'])
def doctor_clear_report():
    try:
        data = request.json or {}
        purge_unrec = data.get('purge_unrecognized', False)
        result = doctor.clear_all_anomalies(purge_unrecognized=purge_unrec)
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500

@app.route('/api/doctor/cure-single', methods=['POST'])
def doctor_cure_single():
    try:
        data = request.json or {}
        anomaly = data.get('anomaly')
        if not anomaly:
            return jsonify({"success": False, "message": "Falta objeto de anomalía"}), 400
        result = doctor.fix_single_anomaly(anomaly)
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500

import threading

scanning_lock = threading.Lock()

SCANNER_STATE = {
    "active": False,
    "phase": "idle",  # "idle", "scanning", "can_open_lid", "processing", "completed", "error"
    "can_open_lid": True,
    "message": "Listo para escanear.",
    "progress": 0,
    "start_time": 0,
    "elapsed": 0,
    "filename": None,
    "error": None,
    "result": None
}

@app.route('/api/scanner/status', methods=['GET'])
def api_scanner_status():
    global SCANNER_STATE
    st = dict(SCANNER_STATE)
    if st.get("active") and st.get("phase") == "scanning" and st.get("start_time"):
        elapsed = round(time.time() - st["start_time"], 1)
        st["elapsed"] = elapsed
        # Estimación suave del progreso durante el escaneo físico (típico 15s a 22s)
        calc_progress = min(68, int(15 + (elapsed / 20.0) * 50))
        st["progress"] = calc_progress
    elif st.get("start_time"):
        st["elapsed"] = round(time.time() - st["start_time"], 1)
    return jsonify(st)

@app.route('/api/scanner/diagnostics', methods=['GET'])
def api_scanner_diagnostics():
    from scanner_helper import check_scanner_status
    return jsonify(check_scanner_status())

@app.route('/api/open_scanner', methods=['POST'])
def open_scanner():
    global SCANNER_STATE
    lic_status = license_manager.check_license_status()
    if not lic_status.get("valid"):
        return jsonify({"success": False, "message": f"Licencia inactiva: {lic_status.get('message')}"})
        
    import subprocess
    import os
    import time
    from config import INPUT_FOLDER
    
    if not scanning_lock.acquire(blocking=False):
        return jsonify({"success": False, "message": "El escáner ya está en uso. Por favor espera a que termine el escaneo actual."})
        
    try:
        # Resetear el estado inmediatamente para que ninguna consulta devuelva la factura anterior
        SCANNER_STATE = {
            "active": True,
            "phase": "starting",
            "can_open_lid": False,
            "message": "Iniciando escáner... Conectando con el equipo.",
            "progress": 10,
            "start_time": time.time(),
            "elapsed": 0,
            "filename": None,
            "error": None,
            "result": None
        }

        # 1. Verificar y auto-recuperar IP del escáner en red antes de lanzar el proceso
        from scanner_helper import ensure_scanner_profile_valid
        sc_ok, sc_target, sc_msg = ensure_scanner_profile_valid()
        if not sc_ok:
            SCANNER_STATE["phase"] = "error"
            SCANNER_STATE["active"] = False
            SCANNER_STATE["message"] = sc_msg
            if scanning_lock.locked():
                scanning_lock.release()
            return jsonify({"success": False, "message": sc_msg})

        # Generar nombre de archivo único
        filename = f"Escáner_{time.strftime('%Y%m%d_%H%M%S')}.pdf"
        output_path = os.path.join(INPUT_FOLDER, filename)
        
        # Reservar inmediatamente el archivo en el registro de concurrencia para que el vigía lo ignore
        from processor import mark_file_processing, unmark_file_processing
        mark_file_processing(output_path)

        naps2_path = r"C:\Program Files\NAPS2\NAPS2.Console.exe"
        
        # Iniciar el vigía si no estaba corriendo (durará 5 min sin actividad)
        watcher_manager.start()
        
        SCANNER_STATE["phase"] = "scanning"
        SCANNER_STATE["filename"] = filename
        SCANNER_STATE["progress"] = 15
        SCANNER_STATE["message"] = "Escaneando hoja en el escáner... No abras la tapa todavía."
        
        def run_scanner():
            global SCANNER_STATE
            try:
                kwargs = {}
                if getattr(subprocess, 'CREATE_NO_WINDOW', None) is not None:
                    kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
                
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startupinfo.wShowWindow = 0
                kwargs['startupinfo'] = startupinfo
                
                from scanner_helper import get_default_profile_name
                def_profile = get_default_profile_name()
                cmd = [naps2_path]
                if def_profile:
                    cmd.extend(['-p', def_profile])
                cmd.extend(['--disableocr', '-v', '-o', output_path])

                naps_res = None
                max_attempts = 2
                for attempt in range(1, max_attempts + 1):
                    naps_res = subprocess.run(
                        cmd,
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                        text=True,
                        timeout=120,
                        **kwargs
                    )
                    
                    if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
                        break  # Escaneo físico exitoso
                    
                    err_attempt = (naps_res.stderr or naps_res.stdout or "").strip()
                    print(f"[SCANNER] Intento {attempt} de {max_attempts} finalizó sin archivo. Salida NAPS2: {err_attempt}", flush=True)
                    
                    if attempt < max_attempts:
                        # La impresora pudo estar dormida en reposo o el buffer eSCL se reinició: despertar y reintentar
                        from scanner_helper import invalidate_scanner_cache, ensure_scanner_profile_valid
                        invalidate_scanner_cache()
                        SCANNER_STATE["message"] = "Reintentando escaneo (despertando escáner)..."
                        SCANNER_STATE["progress"] = 25
                        ensure_scanner_profile_valid(force=True)
                        time.sleep(1.5)
                
                # Al terminar NAPS2, el escaneo físico terminó y la lámpara volvió a posición de descanso
                if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
                    SCANNER_STATE["phase"] = "can_open_lid"
                    SCANNER_STATE["can_open_lid"] = True
                    SCANNER_STATE["progress"] = 75
                    SCANNER_STATE["message"] = "¡Escaneo físico completado! Ya podés abrir la tapa del escáner."
                    
                    if scanning_lock.locked():
                        scanning_lock.release()
                        
                    # Procesar la factura digitalizada en segundo plano
                    if SCANNER_STATE.get("filename") == filename:
                        SCANNER_STATE["phase"] = "processing"
                        SCANNER_STATE["progress"] = 85
                        SCANNER_STATE["message"] = "Procesando documento (OCR / CAE / IA)..."
                    
                    from processor import process_invoice, get_user_history, unmark_file_processing
                    if os.path.exists(output_path):
                        # Liberar reserva previa para que process_invoice tome el lock interno
                        unmark_file_processing(output_path)
                        process_invoice(output_path)
                        
                    # Buscar el resultado en el historial
                    hist = get_user_history()
                    res_item = None
                    if hist:
                        for h in hist[:10]:
                            if filename in h.get('filename', '') or (res_item is None and h.get('status_code') in ('ok', 'remito', 'error')):
                                res_item = h
                                break
                                
                    if SCANNER_STATE.get("filename") == filename:
                        SCANNER_STATE["phase"] = "completed"
                        SCANNER_STATE["progress"] = 100
                        SCANNER_STATE["can_open_lid"] = True
                        SCANNER_STATE["active"] = False
                        SCANNER_STATE["result"] = res_item
                        
                        supp = res_item.get('supplier', 'Comprobante') if res_item else 'Comprobante'
                        num = res_item.get('invoice_number', '') if res_item else ''
                        msg_txt = f"¡{supp} {num} procesado y guardado!".strip()
                        SCANNER_STATE["message"] = msg_txt
                else:
                    from scanner_helper import invalidate_scanner_cache
                    invalidate_scanner_cache()
                    err_output = (naps_res.stderr or naps_res.stdout or "").strip()
                    print(f"[SCANNER] No se generó el archivo de salida tras {max_attempts} intentos. Salida NAPS2: {err_output}", flush=True)
                    SCANNER_STATE["phase"] = "error"
                    SCANNER_STATE["can_open_lid"] = True
                    SCANNER_STATE["progress"] = 100
                    SCANNER_STATE["active"] = False
                    if "timed out" in err_output.lower() or "timeout" in err_output.lower():
                        SCANNER_STATE["message"] = "Tiempo de espera agotado al conectar con el escáner. Verificá que esté encendido y conectado a la red."
                    elif "no scanned pages" in err_output.lower():
                        SCANNER_STATE["message"] = "El escáner no digitalizó la hoja. Verificá que la tapa esté cerrada, el papel colocado y que el equipo no esté ocupado."
                    elif err_output:
                        lines = [l.strip() for l in err_output.splitlines() if l.strip()]
                        SCANNER_STATE["message"] = f"Error en escáner: {lines[-1]}"
                    else:
                        SCANNER_STATE["message"] = "El escáner no generó el archivo de salida."
                    SCANNER_STATE["error"] = err_output or "Archivo no encontrado tras escaneo"
                    if scanning_lock.locked():
                        scanning_lock.release()
            except Exception as e:
                try:
                    from scanner_helper import invalidate_scanner_cache
                    invalidate_scanner_cache()
                except Exception:
                    pass
                print(f"Error durante el escaneo con NAPS2: {e}", flush=True)
                SCANNER_STATE["phase"] = "error"
                SCANNER_STATE["can_open_lid"] = True
                SCANNER_STATE["progress"] = 100
                SCANNER_STATE["active"] = False
                SCANNER_STATE["message"] = f"Error al escanear: {str(e)}"
                SCANNER_STATE["error"] = str(e)
                if scanning_lock.locked():
                    scanning_lock.release()
            finally:
                try:
                    from processor import unmark_file_processing
                    unmark_file_processing(output_path)
                except Exception:
                    pass
                if scanning_lock.locked():
                    scanning_lock.release()
                
        # Ejecutar de fondo sin bloquear el servidor web
        thread = threading.Thread(target=run_scanner)
        thread.start()
        
        return jsonify({
            "success": True, 
            "message": "Iniciando escaneo... ¡No abras la tapa del escáner todavía!",
            "filename": filename
        })
    except Exception as e:
        if scanning_lock.locked():
            scanning_lock.release()
        return jsonify({"success": False, "message": f"Error: {e}"})

# ==========================================
# RUTAS DE CONTROL INTERNO (PLANILLAS ERP)
# ==========================================

@app.route('/api/recaudacion', methods=['GET', 'POST', 'DELETE'])
def api_recaudacion():
    conn = db_manager.get_connection()
    cursor = conn.cursor()

    if request.method == 'DELETE':
        fecha = request.args.get('fecha')
        if not fecha:
            return jsonify({"error": "Fecha es requerida"}), 400
        cursor.execute("DELETE FROM recaudacion_diaria WHERE fecha = ?", (fecha,))
        conn.commit()
        conn.close()
        return jsonify({"success": True})

    if request.method == 'POST':
        data = request.json or {}
        fecha = data.get('fecha')
        if not fecha:
            return jsonify({"error": "Fecha es requerida"}), 400
            
        nave_real = float(data.get('nave_real', 0))
        nave_maxi = float(data.get('nave_maxi', 0))
        diff_nave = nave_real - nave_maxi
        
        efectivo_real = float(data.get('efectivo_real', 0))
        efectivo_maxi = float(data.get('efectivo_maxi', 0))
        diff_efectivo = efectivo_real - efectivo_maxi
        
        py_real = float(data.get('py_real', 0))
        py_maxi = float(data.get('py_maxi', 0))
        diff_py = py_real - py_maxi
        
        mp_real = float(data.get('mp_real', 0))
        mp_maxi = float(data.get('mp_maxi', 0))
        diff_mp = mp_real - mp_maxi
        
        banco_real = float(data.get('banco_real', 0))
        banco_maxi = float(data.get('banco_maxi', 0))
        diff_banco = banco_real - banco_maxi
        
        total_diario = nave_real + efectivo_real + py_real + mp_real + banco_real
        diferencia_total = diff_nave + diff_efectivo + diff_py + diff_mp + diff_banco
        proyeccion = float(data.get('proyeccion_recaudacion', 0))
        diff_proy = total_diario - proyeccion
        lotes_json = data.get('lotes_json', '')
        es_feriado = 1 if data.get('es_feriado') in [True, 1, '1', 'true'] else 0
        
        cursor.execute('''
            INSERT INTO recaudacion_diaria (
                fecha, dia_nombre, efectivo_cub, cubiertos,
                nave_real, nave_maxi, diff_nave,
                efectivo_real, efectivo_maxi, diff_efectivo,
                py_real, py_maxi, diff_py,
                mp_real, mp_maxi, diff_mp,
                banco_real, banco_maxi, diff_banco,
                total_diario, diferencia_total, proyeccion_recaudacion, comentario, diff_proyeccion,
                lotes_json, es_feriado
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(fecha) DO UPDATE SET
                dia_nombre=excluded.dia_nombre,
                efectivo_cub=excluded.efectivo_cub,
                cubiertos=excluded.cubiertos,
                nave_real=excluded.nave_real,
                nave_maxi=excluded.nave_maxi,
                diff_nave=excluded.diff_nave,
                efectivo_real=excluded.efectivo_real,
                efectivo_maxi=excluded.efectivo_maxi,
                diff_efectivo=excluded.diff_efectivo,
                py_real=excluded.py_real,
                py_maxi=excluded.py_maxi,
                diff_py=excluded.diff_py,
                mp_real=excluded.mp_real,
                mp_maxi=excluded.mp_maxi,
                diff_mp=excluded.diff_mp,
                banco_real=excluded.banco_real,
                banco_maxi=excluded.banco_maxi,
                diff_banco=excluded.diff_banco,
                total_diario=excluded.total_diario,
                diferencia_total=excluded.diferencia_total,
                proyeccion_recaudacion=excluded.proyeccion_recaudacion,
                comentario=excluded.comentario,
                diff_proyeccion=excluded.diff_proyeccion,
                lotes_json=excluded.lotes_json,
                es_feriado=excluded.es_feriado,
                updated_at=excluded.updated_at,
                sync_status=0
        ''', (
            fecha, data.get('dia_nombre', ''), int(data.get('efectivo_cub', 0)), int(data.get('cubiertos', 0)),
            nave_real, nave_maxi, diff_nave,
            efectivo_real, efectivo_maxi, diff_efectivo,
            py_real, py_maxi, diff_py,
            mp_real, mp_maxi, diff_mp,
            banco_real, banco_maxi, diff_banco,
            total_diario, diferencia_total, proyeccion, data.get('comentario', ''), diff_proy,
            lotes_json, es_feriado,
            datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        ))
        conn.commit()
        conn.close()
        return jsonify({"success": True})
        
    mes = request.args.get('mes')
    if mes and mes != 'all':
        cursor.execute("SELECT * FROM recaudacion_diaria WHERE fecha LIKE ? ORDER BY fecha ASC", (f"{mes}%",))
    else:
        cursor.execute("SELECT * FROM recaudacion_diaria ORDER BY fecha ASC")
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return jsonify(rows)


@app.route('/api/recaudacion/retiros', methods=['GET', 'POST', 'DELETE'])
def api_recaudacion_retiros():
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    
    if request.method == 'DELETE':
        item_id = request.args.get('id')
        if not item_id:
            conn.close()
            return jsonify({"error": "ID es requerido"}), 400
        cursor.execute("DELETE FROM retiros_recaudacion WHERE id = ?", (item_id,))
        conn.commit()
        conn.close()
        return jsonify({"success": True})

    if request.method == 'POST':
        data = request.json or {}
        item_id = data.get('id')
        fecha = data.get('fecha', datetime.now().strftime('%Y-%m-%d'))
        monto = float(data.get('monto', 0))
        medio_pago = data.get('medio_pago', 'Efectivo')
        motivo = data.get('motivo', '')
        responsable = data.get('responsable', '')
        comentario = data.get('comentario', '')
        origen = data.get('origen', 'Recaudación')
        now_iso = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        
        if item_id:
            cursor.execute('''
                UPDATE retiros_recaudacion
                SET fecha=?, monto=?, medio_pago=?, motivo=?, responsable=?, comentario=?, origen=?, updated_at=?, sync_status=0
                WHERE id=?
            ''', (fecha, monto, medio_pago, motivo, responsable, comentario, origen, now_iso, item_id))
        else:
            cursor.execute('''
                INSERT INTO retiros_recaudacion (fecha, monto, medio_pago, motivo, responsable, comentario, origen, updated_at, sync_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
            ''', (fecha, monto, medio_pago, motivo, responsable, comentario, origen, now_iso))
        conn.commit()
        conn.close()
        return jsonify({"success": True})
        
    mes = request.args.get('mes')
    origen = request.args.get('origen')
    
    where_clauses = []
    params = []
    
    if mes and mes != 'all':
        where_clauses.append("fecha LIKE ?")
        params.append(f"{mes}%")
        
    if origen:
        if origen == 'Recaudación':
            where_clauses.append("(origen = 'Recaudación' OR origen IS NULL OR origen = '')")
        else:
            where_clauses.append("origen = ?")
            params.append(origen)
            
    where_str = (" WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
    
    cursor.execute(f"SELECT * FROM retiros_recaudacion{where_str} ORDER BY fecha DESC, id DESC", params)
    rows = [dict(r) for r in cursor.fetchall()]
    
    cursor.execute(f"SELECT SUM(monto) FROM retiros_recaudacion{where_str}", params)
    total_monto = cursor.fetchone()[0] or 0
    conn.close()
    return jsonify({
        "retiros": rows,
        "total": total_monto
    })


@app.route('/api/estacionamiento', methods=['GET', 'POST', 'DELETE'])
def api_estacionamiento():
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    if request.method == 'DELETE':
        data = request.json or {}
        fecha = data.get('fecha')
        if fecha:
            cursor.execute("DELETE FROM estacionamiento_diario WHERE fecha = ?", (fecha,))
            conn.commit()
        conn.close()
        return jsonify({"success": True})

    if request.method == 'POST':
        data = request.json or {}
        fecha = data.get('fecha')
        if not fecha:
            return jsonify({"error": "Fecha requerida"}), 400
            
        caja_tc = float(data.get('caja_ticketcontrol', 0))
        cash = float(data.get('controlado_cash', 0))
        mp = float(data.get('controlado_mp', 0))
        total = cash + mp
        diferencia = total - caja_tc
        
        now_iso = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        cursor.execute('''
            INSERT INTO estacionamiento_diario (fecha, dia_nombre, caja_ticketcontrol, controlado_cash, controlado_mp, total, diferencia, comentario, updated_at, sync_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            ON CONFLICT(fecha) DO UPDATE SET
                dia_nombre=excluded.dia_nombre,
                caja_ticketcontrol=excluded.caja_ticketcontrol,
                controlado_cash=excluded.controlado_cash,
                controlado_mp=excluded.controlado_mp,
                total=excluded.total,
                diferencia=excluded.diferencia,
                comentario=excluded.comentario,
                updated_at=excluded.updated_at,
                sync_status=0
        ''', (fecha, data.get('dia_nombre', ''), caja_tc, cash, mp, total, diferencia, data.get('comentario', ''), now_iso))
        conn.commit()
        conn.close()
        return jsonify({"success": True})
        
    mes = request.args.get('mes')
    if mes and mes != 'all':
        cursor.execute("SELECT * FROM estacionamiento_diario WHERE fecha LIKE ? ORDER BY fecha ASC", (f"{mes}%",))
        rows = [dict(r) for r in cursor.fetchall()]
        cursor.execute("SELECT SUM(controlado_cash), SUM(controlado_mp), SUM(total), SUM(diferencia) FROM estacionamiento_diario WHERE fecha LIKE ?", (f"{mes}%",))
    else:
        cursor.execute("SELECT * FROM estacionamiento_diario ORDER BY fecha ASC")
        rows = [dict(r) for r in cursor.fetchall()]
        cursor.execute("SELECT SUM(controlado_cash), SUM(controlado_mp), SUM(total), SUM(diferencia) FROM estacionamiento_diario")
        
    tot_cash, tot_mp, tot_total, tot_diff = cursor.fetchone()
    tot_cash = tot_cash or 0
    tot_mp = tot_mp or 0
    tot_total = tot_total or 0
    tot_diff = tot_diff or 0
    
    # Gastos fijos propios del estacionamiento
    cursor.execute("SELECT SUM(monto) FROM estacionamiento_gastos")
    gasto_fijo_est = cursor.fetchone()[0] or 0
    
    # Retiros de estacionamiento
    if mes and mes != 'all':
        cursor.execute("SELECT SUM(monto) FROM retiros_recaudacion WHERE origen = 'Estacionamiento' AND fecha LIKE ?", (f"{mes}%",))
    else:
        cursor.execute("SELECT SUM(monto) FROM retiros_recaudacion WHERE origen = 'Estacionamiento'")
    gasto_retiros_est = cursor.fetchone()[0] or 0
    
    gasto_operativo = gasto_fijo_est + gasto_retiros_est
    ganancia_neta_estacionamiento = tot_total - gasto_operativo
    
    conn.close()
    return jsonify({
        "registros": rows,
        "totales": {
            "total_cash": tot_cash,
            "total_mp": tot_mp,
            "total_ganancia": tot_total,
            "total_diferencia": tot_diff,
            "gasto_operativo": gasto_operativo,
            "gasto_fijo": gasto_fijo_est,
            "gasto_retiros": gasto_retiros_est,
            "ganancia_neta": ganancia_neta_estacionamiento
        }
    })


@app.route('/api/estacionamiento/gastos', methods=['GET', 'POST', 'DELETE'])
def api_estacionamiento_gastos():
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    if request.method == 'POST':
        data = request.json or {}
        concepto = data.get('concepto')
        monto = float(data.get('monto', 0))
        if not concepto:
            return jsonify({"error": "Concepto requerido"}), 400
            
        now_iso = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        cursor.execute('''
            INSERT INTO estacionamiento_gastos (concepto, monto, updated_at, sync_status)
            VALUES (?, ?, ?, 0)
            ON CONFLICT(concepto) DO UPDATE SET monto=excluded.monto, updated_at=excluded.updated_at, sync_status=0
        ''', (concepto, monto, now_iso))
        conn.commit()
        conn.close()
        return jsonify({"success": True})
        
    elif request.method == 'DELETE':
        data = request.json or {}
        concepto = data.get('concepto')
        if concepto:
            cursor.execute("DELETE FROM estacionamiento_gastos WHERE concepto = ?", (concepto,))
            conn.commit()
        conn.close()
        return jsonify({"success": True})
        
    cursor.execute("SELECT * FROM estacionamiento_gastos ORDER BY id ASC")
    rows = [dict(r) for r in cursor.fetchall()]
    cursor.execute("SELECT SUM(monto) FROM estacionamiento_gastos")
    total_gasto = cursor.fetchone()[0] or 0
    conn.close()
    return jsonify({"gastos": rows, "total": total_gasto})


@app.route('/api/caja_chica/movimientos', methods=['GET', 'POST', 'DELETE'])
def api_caja_chica_movimientos():
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    if request.method == 'DELETE':
        mov_id = request.args.get('id')
        if not mov_id:
            return jsonify({"error": "ID es requerido"}), 400
        cursor.execute("DELETE FROM caja_chica_movimientos WHERE id = ?", (mov_id,))
        conn.commit()
        conn.close()
        return jsonify({"success": True})

    if request.method == 'POST':
        data = request.json or {}
        fecha = data.get('fecha', datetime.now().strftime('%Y-%m-%d'))
        retirado = float(data.get('monto_retirado', 0))
        ingresado = float(data.get('monto_ingresado', 0))
        motivo = data.get('motivo', '')
        responsable = data.get('responsable', 'Admin')
        categoria = data.get('categoria', 'General')
        now_iso = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        
        cursor.execute('''
            INSERT INTO caja_chica_movimientos (fecha, monto_retirado, monto_ingresado, motivo, responsable, categoria, updated_at, sync_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, 0)
        ''', (fecha, retirado, ingresado, motivo, responsable, categoria, now_iso))
        conn.commit()
        conn.close()
        return jsonify({"success": True})
        
    mes = request.args.get('mes')
    if mes and mes != 'all':
        cursor.execute("SELECT * FROM caja_chica_movimientos WHERE fecha LIKE ? ORDER BY id DESC", (f"{mes}%",))
        rows = [dict(r) for r in cursor.fetchall()]
        cursor.execute("SELECT SUM(monto_ingresado), SUM(monto_retirado) FROM caja_chica_movimientos WHERE fecha LIKE ?", (f"{mes}%",))
    else:
        cursor.execute("SELECT * FROM caja_chica_movimientos ORDER BY id DESC")
        rows = [dict(r) for r in cursor.fetchall()]
        cursor.execute("SELECT SUM(monto_ingresado), SUM(monto_retirado) FROM caja_chica_movimientos")
        
    tot_ing, tot_egr = cursor.fetchone()
    tot_ing = tot_ing or 0
    tot_egr = tot_egr or 0
    fondo_total = tot_ing - tot_egr
    pct_caja = round((tot_egr / tot_ing * 100), 2) if tot_ing > 0 else 0
    
    conn.close()
    return jsonify({
        "movimientos": rows,
        "resumen": {
            "ingresado_acumulado": tot_ing,
            "gasto_total": tot_egr,
            "fondo_total": fondo_total,
            "porcentaje_caja": pct_caja
        }
    })


@app.route('/api/caja_chica/arqueo', methods=['GET', 'POST'])
def api_caja_chica_arqueo():
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    if request.method == 'POST':
        data = request.json or {}
        fecha = data.get('fecha', datetime.now().strftime('%Y-%m-%d'))
        b20k = int(data.get('b_20000', 0))
        b10k = int(data.get('b_10000', 0))
        b2k = int(data.get('b_2000', 0))
        b1k = int(data.get('b_1000', 0))
        b500 = int(data.get('b_500', 0))
        b200 = int(data.get('b_200', 0))
        b100 = int(data.get('b_100', 0))
        b50 = int(data.get('b_50', 0))
        b20 = int(data.get('b_20', 0))
        
        total_contado = (b20k * 20000) + (b10k * 10000) + (b2k * 2000) + (b1k * 1000) + \
                        (b500 * 500) + (b200 * 200) + (b100 * 100) + (b50 * 50) + (b20 * 20)
                        
        cursor.execute("SELECT SUM(monto_ingresado) - SUM(monto_retirado) FROM caja_chica_movimientos")
        fondo_sistema = cursor.fetchone()[0] or 0
        diff_arqueo = total_contado - fondo_sistema
        
        cursor.execute('''
            INSERT INTO caja_chica_arqueo (fecha, b_20000, b_10000, b_2000, b_1000, b_500, b_200, b_100, b_50, b_20, total_efectivo_contado, diferencia_arqueo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(fecha) DO UPDATE SET
                b_20000=excluded.b_20000, b_10000=excluded.b_10000, b_2000=excluded.b_2000,
                b_1000=excluded.b_1000, b_500=excluded.b_500, b_200=excluded.b_200,
                b_100=excluded.b_100, b_50=excluded.b_50, b_20=excluded.b_20,
                total_efectivo_contado=excluded.total_efectivo_contado, diferencia_arqueo=excluded.diferencia_arqueo
        ''', (fecha, b20k, b10k, b2k, b1k, b500, b200, b100, b50, b20, total_contado, diff_arqueo))
        conn.commit()
        conn.close()
        return jsonify({"success": True, "total_contado": total_contado, "diferencia": diff_arqueo})
        
    cursor.execute("SELECT * FROM caja_chica_arqueo ORDER BY fecha DESC LIMIT 1")
    row = cursor.fetchone()
    conn.close()
    return jsonify(dict(row) if row else {})


@app.route('/api/gastos_fijos', methods=['GET', 'POST'])
def api_gastos_fijos():
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    mes = request.args.get('mes') or datetime.now().strftime('%Y-%m')

    if request.method == 'POST':
        data = request.json or {}
        action = data.get('action', 'upsert')  # upsert | delete | copiar_mes_anterior
        
        if action == 'copiar_mes_anterior':
            # Copiar estructura del mes anterior al mes actual
            mes_dest = data.get('mes_destino', datetime.now().strftime('%Y-%m'))
            cursor.execute(
                "SELECT DISTINCT mes FROM gastos_fijos WHERE mes != ? ORDER BY mes DESC LIMIT 1",
                (mes_dest,)
            )
            r = cursor.fetchone()
            if not r:
                conn.close()
                return jsonify({"error": "No hay datos de meses anteriores para copiar"}), 404
            mes_src = r[0]
            cursor.execute("SELECT concepto, monto_mensual FROM gastos_fijos WHERE mes = ?", (mes_src,))
            src_rows = cursor.fetchall()
            # Borrar el mes destino antes de copiar
            cursor.execute("DELETE FROM gastos_fijos WHERE mes = ?", (mes_dest,))
            for row in src_rows:
                cursor.execute(
                    "INSERT INTO gastos_fijos (concepto, monto_mensual, mes) VALUES (?, ?, ?)",
                    (row[0], row[1], mes_dest)
                )
            conn.commit()
            conn.close()
            return jsonify({"success": True, "copiados": len(src_rows), "desde": mes_src})
        
        elif action == 'delete':
            item_id = data.get('id')
            if not item_id:
                conn.close()
                return jsonify({"error": "ID requerido"}), 400
            cursor.execute("DELETE FROM gastos_fijos WHERE id = ?", (item_id,))
            conn.commit()
            conn.close()
            return jsonify({"success": True})
        
        else:  # upsert (agregar o editar)
            concepto = data.get('concepto', '').strip()
            monto = float(data.get('monto_mensual', 0))
            mes_target = data.get('mes', mes)
            item_id = data.get('id')
            
            if not concepto:
                conn.close()
                return jsonify({"error": "Concepto requerido"}), 400
            
            if item_id:
                # Editar existente
                cursor.execute(
                    "UPDATE gastos_fijos SET concepto=?, monto_mensual=? WHERE id=?",
                    (concepto, monto, item_id)
                )
            else:
                # Nuevo concepto
                cursor.execute(
                    "INSERT INTO gastos_fijos (concepto, monto_mensual, mes) VALUES (?, ?, ?)",
                    (concepto, monto, mes_target)
                )
            conn.commit()
            conn.close()
            return jsonify({"success": True})

    # GET: filtrar por mes
    if mes and mes != 'all':
        cursor.execute("SELECT * FROM gastos_fijos WHERE mes = ? ORDER BY id ASC", (mes,))
    else:
        cursor.execute("SELECT * FROM gastos_fijos ORDER BY mes DESC, id ASC")
    rows = [dict(r) for r in cursor.fetchall()]
    total_gasto = sum(r['monto_mensual'] for r in rows)
    conn.close()
    return jsonify({"gastos": rows, "total": total_gasto})


@app.route('/api/cuentas_por_pagar', methods=['GET'])
def api_cuentas_por_pagar():
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    
    # 1. Sincronizar facturas procesadas de config.OUTPUT_FOLDER si aún no están en DB
    if os.path.exists(config.OUTPUT_FOLDER):
        for root, dirs, files in os.walk(config.OUTPUT_FOLDER):
            for file in files:
                if file.startswith('.') or not file.lower().endswith(('.pdf', '.png', '.jpg', '.jpeg')):
                    continue
                rel_path = os.path.relpath(os.path.join(root, file), config.OUTPUT_FOLDER)
                parts = rel_path.replace('\\', '/').split('/')
                if len(parts) >= 4:
                    year, month, supplier = parts[0], parts[1], parts[2]
                else:
                    supplier = "Desconocido"
                    
                cursor.execute("SELECT COUNT(*) FROM proveedores_cuentas_pagar WHERE factura_numero = ?", (file,))
                if cursor.fetchone()[0] == 0:
                    cursor.execute('''
                        INSERT INTO proveedores_cuentas_pagar (proveedor_nombre, factura_numero, fecha, monto_total, estado, monto_pagado)
                        VALUES (?, ?, ?, ?, 'Pendiente', 0)
                    ''', (supplier, file, datetime.now().strftime('%Y-%m-%d'), 0))
        conn.commit()
        
    mes = request.args.get('mes')
    sucursal = db_manager.normalize_sucursal(request.args.get('sucursal'))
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
    rows = [dict(r) for r in cursor.fetchall()]

    arca_where = []
    arca_params = []
    if mes and mes != 'all':
        arca_where.append("c.mes = ?")
        arca_params.append(mes)
    arca_suc_clause, arca_suc_params = db_manager.build_arca_sucursal_filter_sql(sucursal, table_alias='c')
    if arca_suc_clause:
        arca_where.append(arca_suc_clause)
        arca_params.extend(arca_suc_params)
    arca_where_sql = ("WHERE " + " AND ".join(arca_where)) if arca_where else ""
    arca_paid_sql = (arca_where_sql + " AND c.estado = 'Pagado'") if arca_where_sql else "WHERE c.estado = 'Pagado'"

    cursor.execute(f"SELECT SUM(c.imp_total) FROM arca_compras_csv c {arca_where_sql}", arca_params)
    tot_fact = cursor.fetchone()[0] or 0
    cursor.execute(f"SELECT SUM(c.imp_total) FROM arca_compras_csv c {arca_paid_sql}", arca_params)
    tot_pag = cursor.fetchone()[0] or 0
        
    # Cruzar montos de facturas con arca_compras_csv si vienen con 0 o None
    for r in rows:
        if not r['monto_total'] or r['monto_total'] == 0:
            match = re.search(r'(\d+)\s*-\s*(\d+)', str(r['factura_numero']))
            if match:
                pv = int(match.group(1))
                nro = int(match.group(2))
                cursor.execute("""
                    SELECT imp_total, fecha_emision, denominacion_emisor 
                    FROM arca_compras_csv 
                    WHERE CAST(punto_venta AS INTEGER) = ? AND CAST(nro_comprobante AS INTEGER) = ?
                    ORDER BY id DESC LIMIT 1
                """, (pv, nro))
                arca_r = cursor.fetchone()
                if arca_r:
                    monto = float(arca_r['imp_total'] or 0)
                    fecha = arca_r['fecha_emision'] or r['fecha']
                    r['monto_total'] = monto
                    r['fecha'] = fecha
                    cursor.execute("UPDATE proveedores_cuentas_pagar SET monto_total = ?, fecha = ? WHERE id = ?", (monto, fecha, r['id']))
    conn.commit()

    # Agrupar por Proveedor para mostrar Totales Acumulados y Desglose
    prov_map = {}
    for r in rows:
        p_name = r['proveedor_nombre'] or "Desconocido"
        if p_name not in prov_map:
            prov_map[p_name] = {
                "proveedor_nombre": p_name,
                "total_acumulado": 0.0,
                "total_pendiente": 0.0,
                "cantidad_facturas": 0,
                "fecha": r['fecha'],
                "categoria_pago": r.get('categoria_pago', ''),
                "estado": "Pagado",
                "facturas": []
            }
        monto_val = float(r.get('monto_total') or 0.0)
        prov_map[p_name]["total_acumulado"] += monto_val
        if r['estado'] != 'Pagado':
            prov_map[p_name]["total_pendiente"] += monto_val
            prov_map[p_name]["estado"] = "Pendiente"
        prov_map[p_name]["cantidad_facturas"] += 1
        prov_map[p_name]["facturas"].append(r)
        if r.get('categoria_pago'):
            prov_map[p_name]["categoria_pago"] = r['categoria_pago']
        if r.get('fecha') and str(r['fecha']) > str(prov_map[p_name]["fecha"]):
            prov_map[p_name]["fecha"] = r['fecha']

    proveedores_list = list(prov_map.values())
    proveedores_list.sort(key=lambda x: x['total_acumulado'], reverse=True)

    pendiente = tot_fact - tot_pag
    conn.close()
    return jsonify({
        "cuentas": rows,
        "proveedores": proveedores_list,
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
    try:
        data = request.json or {}
        cuenta_id = data.get('id')
        medio_pago = db_manager.normalize_payment_method(data.get('medio_pago', 'Caja Chica')) or 'Caja Chica'
        categoria_pago = str(data.get('categoria_pago', '')).strip()
        fecha_pago = data.get('fecha_pago', datetime.now().strftime('%Y-%m-%d'))
        fecha_acreditacion = str(data.get('fecha_acreditacion', '')).strip()
        now_iso = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        if not cuenta_id:
            return jsonify({"error": "Datos inválidos"}), 400
        if medio_pago == 'Cheque' and not re.match(r'^\d{4}-\d{2}-\d{2}$', fecha_acreditacion):
            return jsonify({"error": "Para pagos con Cheque debe indicar obligatoriamente la Fecha de Acreditación al proveedor."}), 400
        if medio_pago != 'Cheque':
            fecha_acreditacion = ''

        cursor.execute("SELECT * FROM proveedores_cuentas_pagar WHERE id = ?", (cuenta_id,))
        row = cursor.fetchone()
        if not row:
            return jsonify({"error": "Cuenta no encontrada"}), 404

        monto_pago = row['monto_total']
        cursor.execute('''
            UPDATE proveedores_cuentas_pagar
            SET monto_pagado = ?, estado = 'Pagado', fecha_pago = ?, fecha_acreditacion = ?, medio_pago = ?, categoria_pago = COALESCE(NULLIF(?, ''), categoria_pago), updated_at = ?, sync_status = 0
            WHERE id = ?
        ''', (monto_pago, fecha_pago, fecha_acreditacion, medio_pago, categoria_pago, now_iso, cuenta_id))

        match = re.search(r'(\d+)\s*-\s*(\d+)', str(row['factura_numero'] or ''))
        if match:
            pv = int(match.group(1))
            nro = int(match.group(2))
            arca_metodo = db_manager.normalize_payment_method(medio_pago) or 'Efectivo'
            cursor.execute('''
                UPDATE arca_compras_csv 
                SET estado='Pagado', metodo_pago=?, fecha_pago=?, fecha_acreditacion=?, categoria_pago=COALESCE(NULLIF(?, ''), categoria_pago), updated_at=?, sync_status=0 
                WHERE CAST(punto_venta AS INTEGER) = ? AND CAST(nro_comprobante AS INTEGER) = ?
            ''', (arca_metodo, fecha_pago, fecha_acreditacion, categoria_pago, now_iso, pv, nro))

        if str(data.get('medio_pago', '')).strip() == 'Caja Chica':
            cursor.execute('''
                INSERT INTO caja_chica_movimientos (fecha, monto_retirado, monto_ingresado, motivo, responsable, categoria, updated_at, sync_status)
                VALUES (?, ?, 0, ?, 'Sistema', 'Proveedor', ?, 0)
            ''', (fecha_pago, monto_pago, f"Pago a Proveedor: {row['proveedor_nombre']} ({row['factura_numero']})", now_iso))

        conn.commit()
    finally:
        conn.close()
    try:
        import firebase_sync
        firebase_sync.sync_cycle()
    except Exception:
        pass
    return jsonify({"success": True})

@app.route('/api/dashboard/empresa', methods=['GET'])
def api_dashboard_empresa():
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    mes = request.args.get('mes')
    
    if mes and mes != 'all':
        filter_rec = "WHERE fecha LIKE ?"
        filter_est = "WHERE fecha LIKE ?"
        filter_gf = "WHERE mes = ?"
        filter_arca = "WHERE mes = ?"
        filter_caja = "WHERE fecha LIKE ?"
        param_rec = (f"{mes}%",)
        param_est = (f"{mes}%",)
        param_gf = (mes,)
        param_arca = (mes,)
        param_caja = (f"{mes}%",)
    else:
        filter_rec = ""
        filter_est = ""
        filter_gf = ""
        filter_arca = ""
        filter_caja = ""
        param_rec = ()
        param_est = ()
        param_gf = ()
        param_arca = ()
        param_caja = ()
        mes = 'all'

    # INGRESOS
    cursor.execute(f"SELECT SUM(total_diario) FROM recaudacion_diaria {filter_rec}", param_rec)
    ingreso_recaudacion = cursor.fetchone()[0] or 0
    
    cursor.execute(f"SELECT SUM(total), SUM(controlado_cash), SUM(controlado_mp) FROM estacionamiento_diario {filter_est}", param_est)
    row_est = cursor.fetchone()
    ingreso_estacionamiento = row_est[0] or 0
    estacionamiento_cash = row_est[1] or 0
    estacionamiento_mp = row_est[2] or 0
    
    total_ingresos = ingreso_recaudacion + ingreso_estacionamiento

    # CUBIERTOS
    cursor.execute(f"SELECT SUM(cubiertos), COUNT(CASE WHEN cubiertos > 0 THEN 1 END) FROM recaudacion_diaria {filter_rec}", param_rec)
    row_cub = cursor.fetchone()
    total_cubiertos = row_cub[0] or 0
    dias_con_cubiertos = row_cub[1] or 0
    
    cubierto_promedio_diario = round(total_cubiertos / dias_con_cubiertos, 1) if dias_con_cubiertos > 0 else 0
    ticket_promedio = round(ingreso_recaudacion / total_cubiertos, 2) if total_cubiertos > 0 else 0
    
    # Mejor día de cubiertos
    cursor.execute(f"SELECT fecha, dia_nombre, cubiertos, total_diario FROM recaudacion_diaria {filter_rec} ORDER BY cubiertos DESC, total_diario DESC LIMIT 1", param_rec)
    row_best_cub = cursor.fetchone()
    mejor_dia_cubierto = dict(row_best_cub) if row_best_cub and row_best_cub['cubiertos'] > 0 else None

    # Registros diarios para gráfico de tendencia
    cursor.execute(f"SELECT fecha, dia_nombre, total_diario, cubiertos FROM recaudacion_diaria {filter_rec} ORDER BY fecha ASC", param_rec)
    diario_list = [dict(r) for r in cursor.fetchall()]

    # EGRESOS
    cursor.execute(f"SELECT SUM(monto_mensual) FROM gastos_fijos {filter_gf}", param_gf)
    egreso_fijos = cursor.fetchone()[0] or 0
    
    cursor.execute(f"SELECT SUM(imp_total) FROM arca_compras_csv {filter_arca}", param_arca)
    egreso_arca = cursor.fetchone()[0] or 0
    
    if filter_arca:
        cursor.execute("SELECT SUM(imp_total) FROM arca_compras_csv WHERE mes = ? AND estado != 'Pagado'", (mes,))
    else:
        cursor.execute("SELECT SUM(imp_total) FROM arca_compras_csv WHERE estado != 'Pagado'")
    pendiente_proveedores = cursor.fetchone()[0] or 0
    
    cursor.execute(f"SELECT SUM(monto_retirado) FROM caja_chica_movimientos {filter_caja}", param_caja)
    egreso_caja = cursor.fetchone()[0] or 0
    
    cursor.execute(f"SELECT SUM(monto) FROM retiros_recaudacion {filter_caja}", param_caja)
    egreso_retiros = cursor.fetchone()[0] or 0
    
    total_egresos = egreso_fijos + egreso_arca + egreso_caja + egreso_retiros
    ganancia_neta = total_ingresos - total_egresos
    margen_rentabilidad = round((ganancia_neta / total_ingresos * 100), 2) if total_ingresos > 0 else 0
    
    conn.close()
    return jsonify({
        "mes": mes,
        "ingresos": {
            "recaudacion": ingreso_recaudacion,
            "estacionamiento": ingreso_estacionamiento,
            "estacionamiento_cash": estacionamiento_cash,
            "estacionamiento_mp": estacionamiento_mp,
            "total": total_ingresos
        },
        "egresos": {
            "fijos": egreso_fijos,
            "proveedores": egreso_arca,
            "caja_chica": egreso_caja,
            "retiros_recaudacion": egreso_retiros,
            "total": total_egresos
        },
        "pendientes": {
            "proveedores": pendiente_proveedores
        },
        "ganancia_neta": ganancia_neta,
        "margen_rentabilidad": margen_rentabilidad,
        "cubiertos": {
            "total": total_cubiertos,
            "dias_activos": dias_con_cubiertos,
            "promedio_diario": cubierto_promedio_diario,
            "ticket_promedio": ticket_promedio,
            "mejor_dia": mejor_dia_cubierto
        },
        "diario": diario_list
    })


@app.route('/api/dashboard/resumen', methods=['GET'])
def api_dashboard_resumen():
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    
    mes = request.args.get('mes')
    if mes and mes != 'all':
        cursor.execute("SELECT SUM(total_diario) FROM recaudacion_diaria WHERE fecha LIKE ?", (f"{mes}%",))
        tot_rec = cursor.fetchone()[0] or 0
        
        cursor.execute("SELECT SUM(total) FROM estacionamiento_diario WHERE fecha LIKE ?", (f"{mes}%",))
        tot_est = cursor.fetchone()[0] or 0
        
        cursor.execute("SELECT SUM(monto_retirado) FROM caja_chica_movimientos WHERE fecha LIKE ?", (f"{mes}%",))
        gasto_caja = cursor.fetchone()[0] or 0
        
        cursor.execute("SELECT SUM(monto) FROM retiros_recaudacion WHERE fecha LIKE ?", (f"{mes}%",))
        gasto_retiros = cursor.fetchone()[0] or 0

        cursor.execute("SELECT SUM(monto_mensual) FROM gastos_fijos WHERE mes = ?", (mes,))
        gasto_fijo = cursor.fetchone()[0] or 0
    else:
        cursor.execute("SELECT SUM(total_diario) FROM recaudacion_diaria")
        tot_rec = cursor.fetchone()[0] or 0
        
        cursor.execute("SELECT SUM(total) FROM estacionamiento_diario")
        tot_est = cursor.fetchone()[0] or 0
        
        cursor.execute("SELECT SUM(monto_retirado) FROM caja_chica_movimientos")
        gasto_caja = cursor.fetchone()[0] or 0
        
        cursor.execute("SELECT SUM(monto) FROM retiros_recaudacion")
        gasto_retiros = cursor.fetchone()[0] or 0

        cursor.execute("SELECT SUM(monto_mensual) FROM gastos_fijos")
        gasto_fijo = cursor.fetchone()[0] or 0
        
    ganancia_bruta = tot_rec + tot_est
    ganancia_neta = ganancia_bruta - gasto_caja - gasto_fijo - gasto_retiros
    
    conn.close()
    return jsonify({
        "ganancia_bruta": ganancia_bruta,
        "gasto_caja": gasto_caja,
        "gasto_fijo": gasto_fijo,
        "gasto_retiros": gasto_retiros,
        "ganancia_neta": ganancia_neta,
        "recaudacion_total": tot_rec,
        "estacionamiento_total": tot_est
    })


@app.route('/api/dashboard/stats', methods=['GET'])
def api_dashboard_stats():
    mes = request.args.get('mes')
    sucursal_filtro = db_manager.normalize_sucursal(request.args.get('sucursal', ''))
    categoria = request.args.get('categoria')
    subcategoria = request.args.get('subcategoria')
    metodo_pago = request.args.get('metodo_pago')
    estado = request.args.get('estado')
    
    conn = db_manager.get_connection()
    cursor = conn.cursor()

    arca_suc_clause, arca_suc_params = db_manager.build_arca_sucursal_filter_sql(sucursal_filtro, table_alias='c')

    # 1. Evolución mensual (respetando sucursal global si aplica)
    evol_where = ["c.mes IS NOT NULL", "c.mes != ''"]
    evol_params = []
    if arca_suc_clause:
        evol_where.append(arca_suc_clause)
        evol_params.extend(arca_suc_params)
    cursor.execute(f'''
        SELECT c.mes, 
               SUM(c.imp_total) as total_facturado,
               SUM(CASE WHEN c.estado = 'Pagado' THEN c.imp_total ELSE 0 END) as total_pagado,
               SUM(CASE WHEN c.estado != 'Pagado' THEN c.imp_total ELSE 0 END) as total_pendiente
        FROM arca_compras_csv c
        WHERE {" AND ".join(evol_where)}
        GROUP BY c.mes
        ORDER BY c.mes ASC
    ''', evol_params)
    evolucion_rows = cursor.fetchall()
    evolucion_mensual = {
        "meses": [r['mes'] for r in evolucion_rows],
        "facturado": [round(float(r['total_facturado'] or 0), 2) for r in evolucion_rows],
        "pagado": [round(float(r['total_pagado'] or 0), 2) for r in evolucion_rows],
        "pendiente": [round(float(r['total_pendiente'] or 0), 2) for r in evolucion_rows]
    }

    # Dynamic WHERE filters
    where_clauses = ["1=1"]
    params = []

    if mes and mes != 'all':
        where_clauses.append("c.mes = ?")
        params.append(mes)
    if arca_suc_clause:
        where_clauses.append(arca_suc_clause)
        params.extend(arca_suc_params)
    if categoria and categoria != 'all':
        where_clauses.append("COALESCE(NULLIF(p.categoria, ''), 'General') = ?")
        params.append(categoria)
    if subcategoria and subcategoria != 'all':
        where_clauses.append("COALESCE(NULLIF(p.subcategoria, ''), 'General') = ?")
        params.append(subcategoria)
    if metodo_pago and metodo_pago != 'all':
        where_clauses.append("c.metodo_pago = ?")
        params.append(metodo_pago)
    if estado and estado != 'all':
        where_clauses.append("c.estado = ?")
        params.append(estado)

    where_str = " AND ".join(where_clauses)

    base_join = '''
        FROM arca_compras_csv c
        LEFT JOIN proveedores p ON p.is_deleted = 0 AND (
            (c.nro_doc_emisor IS NOT NULL AND c.nro_doc_emisor != '' AND REPLACE(REPLACE(c.nro_doc_emisor, '-', ''), ' ', '') = REPLACE(REPLACE(p.cuit, '-', ''), ' ', ''))
            OR (TRIM(c.denominacion_emisor) = TRIM(p.nombre) COLLATE NOCASE)
        )
    '''

    # Resumen General / KPIs
    cursor.execute(f'''
        SELECT 
            COUNT(*) as cant_comprobantes,
            COUNT(DISTINCT c.denominacion_emisor) as cant_proveedores,
            SUM(c.imp_total) as total_facturado,
            SUM(CASE WHEN c.estado = 'Pagado' THEN c.imp_total ELSE 0 END) as total_pagado,
            SUM(CASE WHEN c.estado != 'Pagado' THEN c.imp_total ELSE 0 END) as total_pendiente
        {base_join}
        WHERE {where_str}
    ''', tuple(params))
    res_row = cursor.fetchone()
    resumen = {
        "cant_comprobantes": res_row['cant_comprobantes'] or 0,
        "cant_proveedores": res_row['cant_proveedores'] or 0,
        "total_facturado": round(float(res_row['total_facturado'] or 0), 2),
        "total_pagado": round(float(res_row['total_pagado'] or 0), 2),
        "total_pendiente": round(float(res_row['total_pendiente'] or 0), 2)
    }

    # Desglose por Rubro / Categoría
    cursor.execute(f'''
        SELECT COALESCE(NULLIF(p.categoria, ''), 'General') as rubro,
               SUM(c.imp_total) as total
        {base_join}
        WHERE {where_str}
        GROUP BY rubro
        ORDER BY total DESC
    ''', tuple(params))
    rubro_rows = cursor.fetchall()
    gastos_rubro = {r['rubro']: round(float(r['total'] or 0), 2) for r in rubro_rows}

    # Desglose por Subrubro / Subcategoría
    cursor.execute(f'''
        SELECT COALESCE(NULLIF(p.subcategoria, ''), 'General') as subrubro,
               SUM(c.imp_total) as total
        {base_join}
        WHERE {where_str}
        GROUP BY subrubro
        ORDER BY total DESC
    ''', tuple(params))
    subrubro_rows = cursor.fetchall()
    gastos_subrubro = {r['subrubro']: round(float(r['total'] or 0), 2) for r in subrubro_rows}

    # Desglose por Categoría de Pago
    cursor.execute(f'''
        SELECT COALESCE(NULLIF(c.categoria_pago, ''), 'Sin Categorizar') as cat,
               SUM(c.imp_total) as total
        {base_join}
        WHERE {where_str} AND c.estado = 'Pagado'
        GROUP BY cat
    ''', tuple(params))
    cat_rows = cursor.fetchall()
    gastos_categoria = {r['cat']: round(float(r['total'] or 0), 2) for r in cat_rows}

    # Desglose por Método de Pago
    cursor.execute(f'''
        SELECT COALESCE(NULLIF(c.metodo_pago, ''), 'Sin Definir') as metodo,
               SUM(c.imp_total) as total
        {base_join}
        WHERE {where_str} AND c.estado = 'Pagado'
        GROUP BY metodo
    ''', tuple(params))
    metodo_rows = cursor.fetchall()
    gastos_metodo = {r['metodo']: round(float(r['total'] or 0), 2) for r in metodo_rows}

    # Ranking completo de Proveedores por Consumo / Facturación
    cursor.execute(f'''
        SELECT 
            c.denominacion_emisor as razon_social,
            c.nro_doc_emisor as cuit,
            COALESCE(
                NULLIF(MAX(CASE WHEN LOWER(TRIM(COALESCE(p.categoria, ''))) NOT IN ('', 'general') THEN TRIM(p.categoria) END), ''),
                NULLIF(TRIM(MAX(p.categoria)), ''),
                'General'
            ) as rubro,
            COALESCE(NULLIF(MAX(TRIM(p.subcategoria)), ''), '') as subcategoria,
            COALESCE(NULLIF(MAX(TRIM(p.alias)), ''), c.denominacion_emisor) as display_name,
            COUNT(*) as cant_facturas,
            SUM(c.imp_total) as total,
            SUM(CASE WHEN c.estado != 'Pagado' THEN c.imp_total ELSE 0 END) as pendiente
        {base_join}
        WHERE {where_str}
        GROUP BY c.denominacion_emisor, c.nro_doc_emisor
        ORDER BY total DESC
    ''', tuple(params))
    ranking_rows = cursor.fetchall()

    tot_fact = resumen['total_facturado'] or 1.0
    ranking_proveedores = []
    for idx, r in enumerate(ranking_rows, 1):
        tot_prov = round(float(r['total'] or 0), 2)
        pct = round((tot_prov / tot_fact) * 100, 2) if tot_fact > 0 else 0
        ranking_proveedores.append({
            "ranking": idx,
            "razon_social": r['razon_social'] or 'Desconocido',
            "cuit": r['cuit'] or '',
            "display_name": r['display_name'] or r['razon_social'] or 'Desconocido',
            "rubro": r['rubro'],
            "subcategoria": r['subcategoria'],
            "cant_facturas": r['cant_facturas'],
            "total": tot_prov,
            "porcentaje": pct,
            "pendiente": round(float(r['pendiente'] or 0), 2)
        })

    # Top 10 para compatibilidad con gráficos existentes
    top_proveedores = ranking_proveedores[:10]

    conn.close()

    return jsonify({
        "resumen": resumen,
        "evolucion_mensual": evolucion_mensual,
        "gastos_categoria": gastos_categoria,
        "gastos_metodo": gastos_metodo,
        "gastos_rubro": gastos_rubro,
        "gastos_subrubro": gastos_subrubro,
        "ranking_proveedores": ranking_proveedores,
        "top_proveedores": top_proveedores,
        "filtros_aplicados": {
            "mes": mes or 'all',
            "sucursal": sucursal_filtro or 'all',
            "categoria": categoria or 'all',
            "subcategoria": subcategoria or 'all',
            "metodo_pago": metodo_pago or 'all',
            "estado": estado or 'all'
        }
    })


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

        res = db_manager.save_category(nombre, padre_id, icono, color)
        try:
            import firebase_sync
            firebase_sync.sync_cycle()
        except Exception:
            pass
        return jsonify({"success": True, "categoria": res, "message": f"Categoría '{nombre}' creada exitosamente"})
    else:
        tree = db_manager.get_categories_tree()
        flat = db_manager.get_categories_flat()
        return jsonify({"tree": tree, "flat": flat, "categorias": tree})


@app.route('/api/categorias/<int:cat_id>', methods=['DELETE'])
def api_delete_categoria(cat_id):
    db_manager.delete_category(cat_id)
    try:
        import firebase_sync
        firebase_sync.sync_cycle()
    except Exception:
        pass
    return jsonify({"success": True, "message": "Categoría eliminada exitosamente"})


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
        import firebase_sync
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
        allow_reset = bool(data.get('allow_reset_categoria', False))
        allow_reset_suc = bool(data.get('allow_reset_sucursal', False))

        target_ref = prov_id if (prov_id is not None and str(prov_id).strip().isdigit()) else nombre
        if not target_ref:
            return jsonify({"success": False, "message": "El identificador o nombre del proveedor es obligatorio"}), 400

        updated = db_manager.update_supplier_meta(
            target_ref,
            alias=str(alias).strip() if alias is not None else None,
            categoria=str(categoria).strip() if categoria is not None else None,
            subcategoria=str(subcategoria).strip() if subcategoria is not None else None,
            allow_reset_categoria=allow_reset,
            sucursal=str(sucursal).strip() if sucursal is not None else None,
            allow_reset_sucursal=allow_reset_suc
        )
        if not updated and nombre and target_ref != nombre:
            updated = db_manager.update_supplier_meta(
                nombre,
                alias=str(alias).strip() if alias is not None else None,
                categoria=str(categoria).strip() if categoria is not None else None,
                subcategoria=str(subcategoria).strip() if subcategoria is not None else None,
                allow_reset_categoria=allow_reset,
                sucursal=str(sucursal).strip() if sucursal is not None else None,
                allow_reset_sucursal=allow_reset_suc
            )
        if not updated:
            return jsonify({"success": False, "message": f"Proveedor '{nombre or prov_id}' no encontrado"}), 404

        try:
            import firebase_sync
            firebase_sync.sync_cycle()
        except Exception as e_sync:
            print(f"[Sync] Error sync tras guardar alias/categoría de proveedor: {e_sync}")
        return jsonify({"success": True, "proveedor": updated, "message": f"Datos guardados correctamente para {updated['nombre']}"})
    else:
        rows = db_manager.get_all_unique_suppliers()
        return jsonify({"proveedores": rows})


@app.route('/api/meses_disponibles', methods=['GET'])
def api_meses_disponibles():
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    
    queries = [
        "SELECT DISTINCT strftime('%Y-%m', fecha) FROM recaudacion_diaria WHERE fecha IS NOT NULL AND fecha != ''",
        "SELECT DISTINCT strftime('%Y-%m', fecha) FROM estacionamiento_diario WHERE fecha IS NOT NULL AND fecha != ''",
        "SELECT DISTINCT strftime('%Y-%m', fecha) FROM caja_chica_movimientos WHERE fecha IS NOT NULL AND fecha != ''",
        "SELECT DISTINCT strftime('%Y-%m', fecha) FROM proveedores_cuentas_pagar WHERE fecha IS NOT NULL AND fecha != ''",
        "SELECT DISTINCT strftime('%Y-%m', fecha_emision) FROM arca_compras_csv WHERE fecha_emision IS NOT NULL AND fecha_emision != ''",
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
    
    # Agregar todos los meses del año actual
    for i in range(1, 13):
        meses_set.add(f"{now.year}-{i:02d}")
    
    # Agregar mes siguiente (ej. 2026-08) si estamos en Diciembre
    next_m = (now.month % 12) + 1
    next_y = now.year + (1 if now.month == 12 else 0)
    meses_set.add(f"{next_y}-{next_m:02d}")
    
    conn.close()
    
    lista_meses = sorted(list(meses_set), reverse=True)
    return jsonify({"meses": lista_meses, "mes_actual": cur_month})


# ==========================================
# RUTAS COMPRAS ARCA CSV
# ==========================================

def _crear_snapshot_arca(conn, origen='Refrescar CSV'):
    """Toma un snapshot del estado actual de arca_compras_csv antes de una importación o actualización."""
    import json
    import datetime
    cursor = conn.cursor()
    
    cursor.execute("SELECT COUNT(*) FROM arca_compras_csv")
    total_pre = cursor.fetchone()[0] or 0
    
    cursor.execute("SELECT mes, MAX(fecha_emision) FROM arca_compras_csv WHERE mes IS NOT NULL AND mes != '' GROUP BY mes")
    max_mes = { r[0]: r[1] for r in cursor.fetchall() if r[0] and r[1] }
    
    cursor.execute("SELECT mes || '_' || nro_doc_emisor, MAX(fecha_emision) FROM arca_compras_csv WHERE mes IS NOT NULL AND nro_doc_emisor IS NOT NULL GROUP BY mes, nro_doc_emisor")
    max_prov = { r[0]: r[1] for r in cursor.fetchall() if r[0] and r[1] }
    
    now_str = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    
    cursor.execute('''
        INSERT INTO arca_compras_snapshots (timestamp, origen, total_compras_pre, max_fechas_mes_json, max_fechas_proveedor_json)
        VALUES (?, ?, ?, ?, ?)
    ''', (now_str, origen, total_pre, json.dumps(max_mes), json.dumps(max_prov)))
    
    snapshot_id = cursor.lastrowid
    conn.commit()
    
    return {
        "id": snapshot_id,
        "total_pre": total_pre,
        "max_mes": max_mes,
        "max_prov": max_prov
    }


def _import_arca_csv_to_db(csv_folder, origen='Refrescar CSV'):
    """Parsea CSVs de Compras de ARCA en la carpeta y los guarda en arca_compras_csv evaluando snapshots y retroactivos."""
    import csv as csv_mod
    import io
    import datetime

    conn = db_manager.get_connection()
    cursor = conn.cursor()

    # 1. Snapshot previo a la carga
    snapshot = _crear_snapshot_arca(conn, origen=origen)
    max_mes_snapshot = snapshot["max_mes"]
    max_prov_snapshot = snapshot["max_prov"]

    today_str = datetime.date.today().strftime('%Y-%m-%d')
    now_str = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    total_nuevos = 0
    retroactivas_nuevas = 0

    # Cargar deduplicación con clave compuesta exacta (CUIT, PV, NroComprobante, TipoComprobante)
    cursor.execute("SELECT nro_doc_emisor, punto_venta, nro_comprobante, tipo_comprobante, fecha_emision, denominacion_emisor, cae FROM arca_compras_csv")
    existentes = set()
    for r in cursor.fetchall():
        cuit_r = str(r[0] or '').strip()
        pv_r = str(r[1] or '').strip()
        comp_r = str(r[2] or '').strip()
        tipo_r = str(r[3] or '').strip()
        fecha_r = str(r[4] or '').strip()
        denom_r = str(r[5] or '').strip()
        cae_r = str(r[6] or '').strip()

        if cuit_r and pv_r and comp_r:
            existentes.add(('CUIT_PV_COMP', cuit_r, pv_r, comp_r))
        if cae_r and pv_r and comp_r:
            existentes.add(('CAE_PV_COMP', cae_r, pv_r, comp_r))
        if fecha_r and denom_r and comp_r:
            existentes.add(('FECHA_DENOM_COMP', fecha_r, denom_r, comp_r))

    csv_files = [os.path.join(csv_folder, f) for f in os.listdir(csv_folder) if f.lower().endswith('.csv')]
    
    max_mes_running = dict(max_mes_snapshot)
    max_prov_running = dict(max_prov_snapshot)

    for fp in csv_files:
        encodings = ['utf-8-sig', 'latin-1', 'cp1252', 'utf-8']
        content = None
        for enc in encodings:
            try:
                with open(fp, 'r', encoding=enc) as f:
                    content = f.read()
                break
            except Exception:
                continue
        if not content:
            continue

        reader = csv_mod.reader(io.StringIO(content), delimiter=';')
        rows = list(reader)
        if not rows:
            continue
        header = [col.strip().replace('\"', '').strip() for col in rows[0]]

        def find_col(names):
            for n in names:
                for i, h in enumerate(header):
                    if n.lower() in h.lower():
                        return i
            return -1

        idx_fecha = find_col(['Fecha de Emisión', 'Fecha de emision', 'Fecha Emision'])
        idx_pv = find_col(['Punto de Venta', 'Pto Venta'])
        idx_nro = find_col(['Nro. Doc. Emisor', 'Nro Doc Emisor', 'Nro. Documento'])
        idx_nombre = find_col(['Denominación Emisor', 'Denominacion Emisor', 'Emisor'])
        idx_iva = find_col(['Total IVA', 'IVA'])
        idx_total = find_col(['Imp. Total', 'Importe Total', 'Total'])
        idx_cae = find_col(['Cód. Autorización', 'Cod Autorizacion', 'CAE'])
        idx_comp = find_col(['Número Desde', 'Numero Desde', 'Nro. Comprobante', 'Nro Comprobante'])
        idx_tipo = find_col(['Tipo de Comprobante', 'Tipo Comprobante', 'Tipo'])

        for row in rows[1:]:
            def get_val(idx, default=''):
                if idx < 0 or idx >= len(row):
                    return default
                return row[idx].strip().replace('"', '').strip()

            fecha_em = get_val(idx_fecha)
            if not fecha_em:
                continue

            mes = ''
            for fmt in ('%d/%m/%Y', '%Y-%m-%d', '%d-%m-%Y'):
                try:
                    d = datetime.datetime.strptime(fecha_em, fmt)
                    mes = d.strftime('%Y-%m')
                    fecha_em = d.strftime('%Y-%m-%d')
                    break
                except Exception:
                    continue

            pv = get_val(idx_pv)
            nro = get_val(idx_nro)
            nombre = get_val(idx_nombre)
            cae = get_val(idx_cae)
            comp = get_val(idx_comp)
            tipo_comp = get_val(idx_tipo)

            k_cuit = ('CUIT_PV_COMP', nro, pv, comp) if nro and pv and comp else None
            k_cae = ('CAE_PV_COMP', cae, pv, comp) if cae and pv and comp else None
            k_fecha = ('FECHA_DENOM_COMP', fecha_em, nombre, comp)

            if (k_cuit and k_cuit in existentes) or (k_cae and k_cae in existentes) or (k_fecha in existentes):
                continue

            try:
                iva = float(get_val(idx_iva, '0').replace(',', '.') or 0)
            except Exception:
                iva = 0
            try:
                total = float(get_val(idx_total, '0').replace(',', '.') or 0)
            except Exception:
                total = 0

            # Clasificación de retroactividad
            es_retro = 0
            key_prov = f"{mes}_{nro}"

            if key_prov in max_prov_snapshot and max_prov_snapshot[key_prov]:
                if fecha_em < max_prov_snapshot[key_prov]:
                    es_retro = 1
            elif mes in max_mes_snapshot and max_mes_snapshot[mes]:
                if fecha_em < max_mes_snapshot[mes]:
                    es_retro = 1

            import hashlib
            u_id = hashlib.md5(f"arca:{nro}:{pv}:{comp}:{tipo_comp}".encode()).hexdigest()

            cursor.execute('''
                INSERT INTO arca_compras_csv (fecha_emision, punto_venta, nro_doc_emisor, denominacion_emisor, total_iva, imp_total, mes, cae, nro_comprobante, tipo_comprobante, es_retroactiva, fecha_importacion, uuid, updated_at, sync_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            ''', (fecha_em, pv, nro, nombre, iva, total, mes, cae, comp, tipo_comp, es_retro, now_str, u_id, now_str))

            total_nuevos += 1
            if es_retro:
                retroactivas_nuevas += 1

            if k_cuit:
                existentes.add(k_cuit)
            if k_cae:
                existentes.add(k_cae)
            existentes.add(k_fecha)

            if mes not in max_mes_running or fecha_em > max_mes_running[mes]:
                max_mes_running[mes] = fecha_em
            if key_prov not in max_prov_running or fecha_em > max_prov_running[key_prov]:
                max_prov_running[key_prov] = fecha_em

    conn.commit()
    conn.close()

    try:
        import fiscal_engine
        fiscal_engine.backfill_from_csv_folder(csv_folder, insert_missing=False, mark_sync=True)
    except Exception as ex_bf:
        print(f"[ARCA-IMPORT] Aviso enriqueciendo detalle fiscal: {ex_bf}", flush=True)

    # Disparar conciliación retroactiva automática con facturas en Stage de Espera
    vinculadas_rec = 0
    try:
        rec_res = db_manager.reconciliar_facturas_con_arca()
        vinculadas_rec = rec_res.get("vinculadas_nuevas", 0)
        if vinculadas_rec > 0:
            print(f"[ARCA-IMPORT] ¡{vinculadas_rec} facturas en Stage de Espera fueron vinculadas automáticamente!", flush=True)
    except Exception as ex_rec:
        print(f"[ARCA-IMPORT] Error en conciliación retroactiva: {ex_rec}", flush=True)

    return {
        "nuevas_importadas": total_nuevos,
        "retroactivas_nuevas": retroactivas_nuevas,
        "vinculadas_recibidas": vinculadas_rec,
        "snapshot_id": snapshot["id"]
    }


@app.route('/api/arca_compras', methods=['GET'])
def api_arca_compras():
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    mes = request.args.get('mes')
    sucursal = db_manager.normalize_sucursal(request.args.get('sucursal'))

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
    cursor.execute(f"SELECT SUM(c.imp_total), SUM(c.total_iva) FROM arca_compras_csv c {where_sql}", params)
    
    tot_imp, tot_iva = cursor.fetchone()
    tot_imp = tot_imp or 0
    tot_iva = tot_iva or 0
    
    AFIP_NC_CODES = {'3', '8', '13', '15', '53', '03', '08', '003', '008', '013', '053', '112', '113', '114'}
    def _is_nc(tipo):
        t = str(tipo or '').strip().lower()
        return t in AFIP_NC_CODES or ('nota' in t and ('cr' in t or 'credito' in t)) or t == 'nc'

    prov_suc_by_cuit, prov_suc_by_name = db_manager.get_suppliers_sucursal_maps(conn)
    for r in rows:
        r['is_nc'] = _is_nc(r.get('tipo_comprobante'))
        c_cuit_d = re.sub(r'\D', '', str(r.get('nro_doc_emisor') or ''))
        c_nom_l = str(r.get('denominacion_emisor') or '').strip().lower()
        prov_suc = prov_suc_by_cuit.get(c_cuit_d) or prov_suc_by_name.get(c_nom_l) or ''
        r['proveedor_sucursal'] = prov_suc
        cat_pago_clean = str(r.get('categoria_pago') or '').strip()
        r['sucursal_efectiva'] = cat_pago_clean if cat_pago_clean in ('Pinamar', 'Leloir') else ('' if cat_pago_clean == 'Socios' else prov_suc)

    # Totales Neto, Bruto y Notas de Crédito
    total_bruto = sum(float(r.get('imp_total') or 0) for r in rows if not r.get('is_nc'))
    total_nc = sum(float(r.get('imp_total') or 0) for r in rows if r.get('is_nc'))
    total_neto = total_bruto - total_nc

    total_iva_bruto = sum(float(r.get('total_iva') or 0) for r in rows if not r.get('is_nc'))
    total_iva_nc = sum(float(r.get('total_iva') or 0) for r in rows if r.get('is_nc'))
    total_iva_neto = total_iva_bruto - total_iva_nc

    # Contar pendientes, pagados, retroactivas y notas de crédito (netos de NC)
    pendientes = sum(1 for r in rows if r.get('estado') == 'Pendiente')
    pagados_count = sum(1 for r in rows if r.get('estado') == 'Pagado')
    
    pagados_bruto = sum(float(r.get('imp_total') or 0) for r in rows if r.get('estado') == 'Pagado' and not r.get('is_nc'))
    pagados_nc = sum(float(r.get('imp_total') or 0) for r in rows if r.get('estado') == 'Pagado' and r.get('is_nc'))
    pagados_total = pagados_bruto - pagados_nc

    pendientes_bruto = sum(float(r.get('imp_total') or 0) for r in rows if r.get('estado') != 'Pagado' and not r.get('is_nc'))
    pendientes_nc = sum(float(r.get('imp_total') or 0) for r in rows if r.get('estado') != 'Pagado' and r.get('is_nc'))
    pendientes_total = pendientes_bruto - pendientes_nc

    retroactivas_count = sum(1 for r in rows if r.get('es_retroactiva') == 1)
    nc_count = sum(1 for r in rows if r.get('is_nc'))

    # Métricas por método de pago
    pagos_por_metodo = {
        "Efectivo": sum(float(r.get('imp_total') or 0) * (-1 if r.get('is_nc') else 1) for r in rows if r.get('estado') == 'Pagado' and 'Efectivo' in str(r.get('metodo_pago', ''))),
        "Galicia": sum(float(r.get('imp_total') or 0) * (-1 if r.get('is_nc') else 1) for r in rows if r.get('estado') == 'Pagado' and 'Galicia' in str(r.get('metodo_pago', ''))),
        "Mercado Pago": sum(float(r.get('imp_total') or 0) * (-1 if r.get('is_nc') else 1) for r in rows if r.get('estado') == 'Pagado' and 'Mercado' in str(r.get('metodo_pago', ''))),
        "Tarjeta crédito": sum(float(r.get('imp_total') or 0) * (-1 if r.get('is_nc') else 1) for r in rows if r.get('estado') == 'Pagado' and 'Tarjeta' in str(r.get('metodo_pago', ''))),
        "Cheque": sum(float(r.get('imp_total') or 0) * (-1 if r.get('is_nc') else 1) for r in rows if r.get('estado') == 'Pagado' and 'cheq' in str(r.get('metodo_pago', '')).lower())
    }

    # Métricas por categoría de pago
    pagos_por_categoria = {
        "Pinamar": sum(float(r.get('imp_total') or 0) * (-1 if r.get('is_nc') else 1) for r in rows if r.get('estado') == 'Pagado' and r.get('categoria_pago') == 'Pinamar'),
        "Leloir": sum(float(r.get('imp_total') or 0) * (-1 if r.get('is_nc') else 1) for r in rows if r.get('estado') == 'Pagado' and r.get('categoria_pago') == 'Leloir'),
        "Socios": sum(float(r.get('imp_total') or 0) * (-1 if r.get('is_nc') else 1) for r in rows if r.get('estado') == 'Pagado' and r.get('categoria_pago') == 'Socios'),
        "Sin Categorizar": sum(float(r.get('imp_total') or 0) * (-1 if r.get('is_nc') else 1) for r in rows if r.get('estado') == 'Pagado' and not r.get('categoria_pago'))
    }

    # Totales de Pagos No Registrados (Gastos no facturados, respetando mes y sucursal)
    pnr_where = []
    pnr_params = []
    if mes and mes != 'all':
        pnr_where.append("pnr.fecha LIKE ?")
        pnr_params.append(f"{mes}%")
    pnr_suc_clause, pnr_suc_params = db_manager.build_pnr_sucursal_filter_sql(sucursal, table_alias='pnr')
    if pnr_suc_clause:
        pnr_where.append(pnr_suc_clause)
        pnr_params.extend(pnr_suc_params)
    pnr_where_sql = ("WHERE " + " AND ".join(pnr_where)) if pnr_where else ""
    cursor.execute(f"SELECT SUM(pnr.monto), COUNT(*) FROM pagos_no_registrados pnr {pnr_where_sql}", pnr_params)
    pnr_row = cursor.fetchone()
    total_no_registrados = float(pnr_row[0] or 0) if pnr_row else 0.0
    cantidad_no_registrados = int(pnr_row[1] or 0) if pnr_row else 0
    total_consolidado = total_neto + total_no_registrados

    alias_map = db_manager.get_suppliers_alias_map()
    conn.close()
    return jsonify({
        "compras": rows,
        "alias_map": alias_map,
        "resumen": {
            "total_compras": len(rows),
            "total_importe": round(total_neto, 2),
            "total_neto": round(total_neto, 2),
            "total_bruto": round(total_bruto, 2),
            "total_nc": round(total_nc, 2),
            "total_no_registrados": round(total_no_registrados, 2),
            "cantidad_no_registrados": cantidad_no_registrados,
            "total_consolidado": round(total_consolidado, 2),
            "total_iva": round(total_iva_neto, 2),
            "total_iva_neto": round(total_iva_neto, 2),
            "total_iva_bruto": round(total_iva_bruto, 2),
            "total_iva_nc": round(total_iva_nc, 2),
            "pendientes": pendientes,
            "pendientes_total": round(pendientes_total, 2),
            "pagados": pagados_count,
            "pagados_total": round(pagados_total, 2),
            "retroactivas": retroactivas_count,
            "notas_credito": nc_count,
            "pagos_por_metodo": pagos_por_metodo,
            "pagos_por_categoria": pagos_por_categoria
        }
    })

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
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    try:
        data = request.json or {}
        metodo = db_manager.normalize_payment_method(data.get('metodo_pago', ''))
        categoria_pago = str(data.get('categoria_pago', '')).strip()
        fecha_pago = data.get('fecha_pago', datetime.now().strftime('%Y-%m-%d'))
        fecha_acreditacion = str(data.get('fecha_acreditacion', '')).strip()
        now_iso = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        if metodo == 'Cheque' and not re.match(r'^\d{4}-\d{2}-\d{2}$', fecha_acreditacion):
            return jsonify({"success": False, "message": "Para pagos con Cheque debe indicar obligatoriamente la Fecha de Acreditación al proveedor."}), 400
        if metodo != 'Cheque':
            fecha_acreditacion = ''

        cursor.execute("SELECT * FROM arca_compras_csv WHERE id=?", (item_id,))
        arca_row = cursor.fetchone()

        cursor.execute(
            "UPDATE arca_compras_csv SET estado='Pagado', metodo_pago=?, categoria_pago=COALESCE(NULLIF(?, ''), categoria_pago), fecha_pago=?, fecha_acreditacion=?, updated_at=?, sync_status=0 WHERE id=?",
            (metodo, categoria_pago, fecha_pago, fecha_acreditacion, now_iso, item_id)
        )

        # Sincronizar pago con Cuentas por Pagar (Archivos procesados)
        if arca_row:
            pv_str = str(arca_row['punto_venta']).strip()
            nro_str = str(arca_row['nro_comprobante']).strip()
            pv = int(pv_str) if pv_str.isdigit() else 0
            nro = int(nro_str) if nro_str.isdigit() else 0
            if pv > 0 and nro > 0:
                cp_metodo = 'Caja Chica'
                if 'Banco' in metodo or 'Galicia' in metodo: cp_metodo = 'Banco'
                elif 'Mercado' in metodo: cp_metodo = 'MercadoPago'
                elif 'Tarjeta' in metodo: cp_metodo = 'Tarjeta'
                elif metodo == 'Cheque': cp_metodo = 'Cheque'

                cursor.execute("SELECT id, factura_numero FROM proveedores_cuentas_pagar")
                for cp_row in cursor.fetchall():
                    cp_fn = str(cp_row['factura_numero'])
                    match = re.search(r'(\d+)\s*-\s*(\d+)', cp_fn)
                    if match and int(match.group(1)) == pv and int(match.group(2)) == nro:
                        cursor.execute('''
                            UPDATE proveedores_cuentas_pagar
                            SET estado='Pagado', monto_pagado=monto_total, fecha_pago=?, fecha_acreditacion=?, medio_pago=?, categoria_pago=COALESCE(NULLIF(?, ''), categoria_pago), updated_at=?, sync_status=0
                            WHERE id=?
                        ''', (fecha_pago, fecha_acreditacion, cp_metodo, categoria_pago, now_iso, cp_row['id']))
        conn.commit()
    finally:
        conn.close()
    try:
        firebase_sync.sync_cycle()
    except Exception:
        pass
    return jsonify({"success": True, "fecha_acreditacion": fecha_acreditacion})


@app.route('/api/arca_compras/<int:item_id>/desmarcar_pago', methods=['POST'])
def api_arca_desmarcar_pago(item_id):
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    now_iso = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    cursor.execute("SELECT * FROM arca_compras_csv WHERE id=?", (item_id,))
    arca_row = cursor.fetchone()

    cursor.execute(
        "UPDATE arca_compras_csv SET estado='Pendiente', metodo_pago='', fecha_pago='', fecha_acreditacion='', updated_at=?, sync_status=0 WHERE id=?",
        (now_iso, item_id)
    )
    
    # Sincronizar desmarcar pago con Cuentas por Pagar
    if arca_row:
        import re
        pv_str = str(arca_row['punto_venta']).strip()
        nro_str = str(arca_row['nro_comprobante']).strip()
        pv = int(pv_str) if pv_str.isdigit() else 0
        nro = int(nro_str) if nro_str.isdigit() else 0
        if pv > 0 and nro > 0:
            cursor.execute("SELECT id, factura_numero FROM proveedores_cuentas_pagar")
            for cp_row in cursor.fetchall():
                cp_fn = str(cp_row['factura_numero'])
                match = re.search(r'(\d+)\s*-\s*(\d+)', cp_fn)
                if match and int(match.group(1)) == pv and int(match.group(2)) == nro:
                    cursor.execute('''
                        UPDATE proveedores_cuentas_pagar
                        SET estado='Pendiente', monto_pagado=0, fecha_pago='', medio_pago='', updated_at=?, sync_status=0
                        WHERE id=?
                    ''', (now_iso, cp_row['id']))
                    
    conn.commit()
    conn.close()
    return jsonify({"success": True})


@app.route('/api/arca_compras/<int:item_id>/marcar_recibida', methods=['POST'])
def api_arca_marcar_recibida(item_id):
    """Marca la factura del proveedor como recibida fisicamente (desde el escáner o manualmente)."""
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    now_iso = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    cursor.execute(
        "UPDATE arca_compras_csv SET factura_recibida=1, updated_at=?, sync_status=0 WHERE id=?",
        (now_iso, item_id)
    )
    conn.commit()
    conn.close()
    try:
        import firebase_sync
        firebase_sync.sync_cycle()
    except Exception:
        pass
    return jsonify({"success": True})


@app.route('/api/arca_compras/sync_from_csv', methods=['POST'])
def api_arca_sync_from_csv():
    """Importa/refresca las compras del CSV de ARCA a la tabla arca_compras_csv con snapshot de inserción secuencial."""
    try:
        res = _import_arca_csv_to_db(config.CSV_ARCA_FOLDER, origen='Refrescar CSV')
        n = res.get("nuevas_importadas", 0)
        r_nuevas = res.get("retroactivas_nuevas", 0)
        v_rec = res.get("vinculadas_recibidas", 0)
        
        msg = f"{n} facturas nuevas importadas desde CSV."
        if r_nuevas > 0:
            msg += f" {r_nuevas} facturas retroactivas detectadas."
        if v_rec > 0:
            msg += f" {v_rec} facturas en espera vinculadas automáticamente."
            
        return jsonify({
            "success": True, 
            "importados": n, 
            "retroactivas_nuevas": r_nuevas,
            "vinculadas_recibidas": v_rec,
            "message": msg
        })
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/arca/reconciliar', methods=['POST'])
def api_arca_reconciliar():
    """Ejecuta la conciliación bajo demanda entre facturas escaneadas y compras ARCA."""
    try:
        res = db_manager.reconciliar_facturas_con_arca()
        return jsonify({"success": True, "resultado": res})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/cae_conflicts', methods=['GET'])
def api_get_cae_conflicts():
    """Retorna la lista de conflictos detectados donde el mismo CAE fue asignado a distintos proveedores."""
    try:
        conflicts = db_manager.get_cae_conflicts()
        return jsonify({"success": True, "conflicts": conflicts, "total": len(conflicts)})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/cae_conflicts/resolve', methods=['POST'])
def api_resolve_cae_conflict():
    """Permite al usuario confirmar el proveedor correcto y eliminar de inmediato el error de OCR."""
    try:
        data = request.get_json(silent=True) or {}
        cae = str(data.get('cae') or '').strip()
        keep_id = data.get('keep_id')
        delete_id = data.get('delete_id')
        if not cae or keep_id is None:
            return jsonify({"success": False, "message": "Faltan parámetros requeridos (cae, keep_id)."}), 400

        del_arg = None
        if delete_id is not None:
            if isinstance(delete_id, list):
                del_arg = [int(x) for x in delete_id if str(x).isdigit()]
            elif str(delete_id).isdigit():
                del_arg = int(delete_id)

        res = db_manager.resolve_cae_conflict(cae, int(keep_id), del_arg)
        return jsonify(res)
    except Exception as e:
        print(f"[API] Error en /api/cae_conflicts/resolve: {e}", flush=True)
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/arca_compras/export_excel', methods=['GET'])
def api_arca_export_excel():
    """Genera y descarga un archivo Excel (.xlsx) con las compras ARCA y su estado actual."""
    import io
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

    # Estilos
    header_font = Font(name='Segoe UI', size=11, bold=True, color='FFFFFF')
    header_fill = PatternFill(start_color='1E293B', end_color='1E293B', fill_type='solid') # Navy slate
    header_align = Alignment(horizontal='center', vertical='center', wrap_text=True)

    data_font = Font(name='Segoe UI', size=10)
    bold_font = Font(name='Segoe UI', size=10, bold=True)
    
    fill_pagado = PatternFill(start_color='DCFCE7', end_color='DCFCE7', fill_type='solid') # Light green
    font_pagado = Font(name='Segoe UI', size=10, bold=True, color='166534')
    fill_pendiente = PatternFill(start_color='FEF3C7', end_color='FEF3C7', fill_type='solid') # Light amber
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

    # Escribir cabecera
    for col_idx, (h_name, width) in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=h_name)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_align
        cell.border = cell_border
        col_letter = get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = width

    ws.row_dimensions[1].height = 28

    # Escribir filas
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

            # Formatos de alineación y número según columna
            if col_idx == 1: # ID
                cell.alignment = Alignment(horizontal='center', vertical='center')
            elif col_idx == 2: # Fecha Emisión
                cell.alignment = Alignment(horizontal='center', vertical='center')
            elif col_idx == 3: # Denominación
                cell.alignment = Alignment(horizontal='left', vertical='center')
                cell.font = bold_font
            elif col_idx in (4, 5, 6, 7, 8): # CUIT, PV, Nro, Tipo, CAE
                cell.alignment = Alignment(horizontal='center', vertical='center')
            elif col_idx in (9, 10): # IVA, Total
                cell.alignment = Alignment(horizontal='right', vertical='center')
                cell.number_format = '$#,##0.00'
                cell.font = bold_font
            elif col_idx == 11: # Factura Recibida
                cell.alignment = Alignment(horizontal='center', vertical='center')
                if val == "Sí":
                    cell.font = Font(name='Segoe UI', size=10, bold=True, color='047857')
            elif col_idx == 12: # Estado
                cell.alignment = Alignment(horizontal='center', vertical='center')
                if estado_str == 'Pagado':
                    cell.fill = fill_pagado
                    cell.font = font_pagado
                else:
                    cell.fill = fill_pendiente
                    cell.font = font_pendiente
            elif col_idx in (13, 14): # Método Pago, Fecha Pago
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
    """Importa o actualiza compras ARCA desde un archivo Excel (.xlsx o .xls)."""
    import io
    import re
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

    # Analizar cabecera (Fila 1)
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
        # Pre-cargar cuentas por pagar para agilizar sincronización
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
            # Verificar si la fila no está completamente vacía
            if not any(row):
                continue

            def get_cell(idx, default=''):
                if idx < 0 or idx >= len(row) or row[idx] is None:
                    return default
                return row[idx]

            # 1. Obtener ID si existe
            raw_id = get_cell(idx_id)
            row_id = None
            if raw_id is not None:
                try:
                    row_id = int(raw_id)
                except (ValueError, TypeError):
                    row_id = None

            # 2. Datos del comprobante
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

            # IVA y Total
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

            # Estado
            raw_estado = str(get_cell(idx_estado, '')).strip().lower()
            if raw_estado in ('pagado', 'pagada', 'pago', 'si', 'sí', '1', 'true', 'ok', 's'):
                estado_norm = 'Pagado'
            elif raw_estado in ('pendiente', 'no', '0', 'false', 'debe', 'n', ''):
                estado_norm = 'Pendiente'
            else:
                estado_norm = 'Pagado' if 'pag' in raw_estado else 'Pendiente'

            # Método de Pago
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

            # Fecha de Pago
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

            # Factura Recibida
            raw_recibida = str(get_cell(idx_recibida, '')).strip().lower()
            if raw_recibida in ('sí', 'si', '1', 'true', 'recibida', 'recibido', 's', 'yes', 'y'):
                recibida_norm = 1
            elif raw_recibida in ('no', '0', 'false', 'pendiente', 'n', ''):
                recibida_norm = 0
            else:
                recibida_norm = 1 if 'recib' in raw_recibida or 'si' in raw_recibida else 0

            # Buscar comprobante en BD
            existing_row = None
            if row_id:
                cursor.execute("SELECT * FROM arca_compras_csv WHERE id = ?", (row_id,))
                existing_row = cursor.fetchone()

            if not existing_row and cae_val and pv_val and nro_comp_val:
                cursor.execute("SELECT * FROM arca_compras_csv WHERE cae = ? AND punto_venta = ? AND nro_comprobante = ?", (cae_val, pv_val, nro_comp_val))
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

                # Sincronizar con cuentas por pagar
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
                # Si no existía y tiene datos mínimos válidos, insertarlo como nuevo registro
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


@app.route('/api/test/marcar_mes_pagado', methods=['POST'])
def api_test_marcar_mes_pagado():
    data = request.json or {}
    mes = data.get('mes')
    categoria_pago = str(data.get('categoria_pago', '')).strip()
    metodo_pago = db_manager.normalize_payment_method(data.get('metodo_pago', 'M1')) or 'Efectivo'
    fecha_pago = str(data.get('fecha_pago', '')).strip() or datetime.now().strftime('%Y-%m-%d')
    fecha_acreditacion = str(data.get('fecha_acreditacion', '')).strip()
    sucursal = db_manager.normalize_sucursal(data.get('sucursal'))
    if not mes:
        return jsonify({"success": False, "message": "Mes no proporcionado"}), 400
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
        if categoria_pago:
            cursor.execute(f'''
                UPDATE arca_compras_csv 
                SET estado = 'Pagado', metodo_pago = ?, categoria_pago = ?, fecha_pago = ?, fecha_acreditacion = ?, updated_at=?, sync_status=0
                WHERE mes = ? AND estado != 'Pagado'{extra_where}
            ''', [metodo_pago, categoria_pago, fecha_pago, fecha_acreditacion, now_iso, mes] + suc_params)
        else:
            cursor.execute(f'''
                UPDATE arca_compras_csv 
                SET estado = 'Pagado', metodo_pago = ?, fecha_pago = ?, fecha_acreditacion = ?, updated_at=?, sync_status=0
                WHERE mes = ? AND estado != 'Pagado'{extra_where}
            ''', [metodo_pago, fecha_pago, fecha_acreditacion, now_iso, mes] + suc_params)
        actualizados = cursor.rowcount
        conn.commit()
    finally:
        conn.close()
    
    try:
        firebase_sync.sync_cycle()
    except Exception:
        pass
    return jsonify({"success": True, "actualizados": actualizados})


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
            conn, mes=mes, sucursal=sucursal,
            tipo_filtro=tipo_filtro, estado_conciliacion=estado_conc, search_query=q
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
    if not f.filename.lower().endswith(('.xlsx', '.xls', '.csv')):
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
        csv_dir = os.path.join(getattr(config, 'BASE_DIR', os.path.dirname(os.path.abspath(__file__))), "CSV ARCA")
        if os.path.isdir(csv_dir):
            bf_res = fiscal_engine.backfill_from_csv_folder(csv_dir, insert_missing=False, mark_sync=True)

    ocr_res = fiscal_engine.cross_check_ocr_invoices(
        mes=mes if (mes and mes != 'all') else None,
        scan_pdfs=True, allow_tesseract=usar_ocr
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
            conn, mes=mes, sucursal=sucursal,
            tipo_filtro=tipo_filtro, estado_conciliacion=estado_conc, search_query=q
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

@app.route('/api/configuraciones/<clave>', methods=['GET', 'POST'])
def api_configuraciones(clave):
    if request.method == 'GET':
        val = db_manager.get_config(clave)
        return jsonify({"success": True, "clave": clave, "valor": val})
    else:
        data = request.get_json() or {}
        val = data.get('valor', '')
        db_manager.set_config(clave, val)
        return jsonify({"success": True, "clave": clave, "valor": val})


if __name__ == '__main__':
    import webbrowser
    from threading import Timer
    import config
    import sys
    import os
    import subprocess

    def check_and_install_dependencies():
        tesseract_path = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
        naps2_path = r"C:\Program Files\NAPS2\NAPS2.Console.exe"
        
        missing = []
        if not os.path.exists(tesseract_path):
            missing.append(("Tesseract OCR", "UB-Mannheim.TesseractOCR"))
        if not os.path.exists(naps2_path):
            missing.append(("NAPS2", "NAPS2.NAPS2"))
            
        if missing:
            names = ", ".join([name for name, _ in missing])
            try:
                import ctypes
                msg = f"GDSERP necesita instalar componentes adicionales para funcionar correctamente:\n\n{names}\n\nSe abrirá una ventana de consola (pantalla negra) mostrando el progreso de la descarga e instalación. ¡NO LA CIERRES!\nPor favor, acepta los permisos de administrador (UAC) si Windows te los pide.\n\nEl programa se abrirá automáticamente al terminar. ¡Gracias por tu paciencia!"
                ctypes.windll.user32.MessageBoxW(0, msg, "Instalando Dependencias de GDSERP", 0x40 | 0x0)
            except Exception:
                pass
            
            print("\n" + "="*65)
            print("⏳ [Instalación Automática] Descargando dependencias del sistema")
            print("="*65)
            for name, pkg_id in missing:
                print(f"Descargando e instalando {name} (por favor espere)...")
                try:
                    creationflags = 0
                    if hasattr(subprocess, 'CREATE_NEW_CONSOLE'):
                        creationflags = subprocess.CREATE_NEW_CONSOLE
                        
                    subprocess.run(["winget", "install", "--id", pkg_id, "-e", "--accept-package-agreements", "--accept-source-agreements"], check=True, creationflags=creationflags)
                    print(f"[✔] {name} instalado correctamente.")
                except Exception as e:
                    print(f"[X] Error instalando {name}. Puede que requiera instalación manual. Error: {e}")
            print("="*65 + "\n")

    check_and_install_dependencies()

    print("\nIniciando la aplicación web...")

    def open_browser():
        webbrowser.open_new('http://127.0.0.1:5000/')

    Timer(1, open_browser).start()

    app.run(debug=False, port=5000, use_reloader=False, threaded=True)
