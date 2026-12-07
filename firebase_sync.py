import os
import sys
import time
import json
import uuid
import datetime
import threading
import base64
import db_manager
import config

# Forzar zona horaria de Argentina (UTC-3) en cualquier entorno (Windows local o Railway Linux)
if hasattr(time, 'tzset'):
    try:
        os.environ['TZ'] = 'America/Argentina/Buenos_Aires'
        time.tzset()
    except Exception:
        pass

SYNC_STATUS = {
    "enabled": False,
    "mode": "OFFLINE_LOCAL",
    "message": "Sin credenciales de Firebase (Modo Local Activo)",
    "last_sync": None,
    "synced_count": 0,
    "pending_count": 0,
    "error": None
}

_firestore_db = None
_sync_thread = None
_stop_event = threading.Event()
_sync_lock = threading.Lock()

SYNC_TABLES = [
    'recaudacion_diaria',
    'estacionamiento_diario',
    'estacionamiento_gastos',
    'caja_chica_movimientos',
    'caja_chica_arqueo',
    'gastos_fijos',
    'proveedores_cuentas_pagar',
    'arca_compras_csv',
    'categorias_gastos',
    'proveedores',
    'facturas_procesadas',
    'retiros_recaudacion',
    'pagos_no_registrados',
    'reglas_fiscales_proveedores'
]

def find_credentials_file():
    candidates = [
        getattr(config, 'FIREBASE_CREDENTIALS_PATH', None),
        os.path.join(os.getcwd(), 'firebase_credentials.json'),
        os.path.join(os.path.dirname(sys.executable), 'firebase_credentials.json') if getattr(sys, 'frozen', False) else None,
        os.path.join(os.path.dirname(os.path.abspath(__file__)), 'firebase_credentials.json'),
    ]
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return candidate

    search_dirs = [os.getcwd()]
    if getattr(sys, 'frozen', False):
        search_dirs.append(os.path.dirname(sys.executable))
    
    for s_dir in search_dirs:
        if os.path.exists(s_dir):
            for f in os.listdir(s_dir):
                if f.endswith('.json') and ('firebase' in f.lower() or 'adminsdk' in f.lower() or 'credentials' in f.lower() or 'service' in f.lower()):
                    fp = os.path.join(s_dir, f)
                    if os.path.isfile(fp):
                        return fp
    return None

def init_firebase():
    global _firestore_db, SYNC_STATUS

    env_creds = os.environ.get('FIREBASE_CREDENTIALS_JSON', '').strip()
    creds_path = None
    cred = None

    if env_creds:
        try:
            if env_creds.startswith('{'):
                creds_dict = json.loads(env_creds)
            else:
                decoded = base64.b64decode(env_creds).decode('utf-8')
                creds_dict = json.loads(decoded)
            
            import firebase_admin
            from firebase_admin import credentials, firestore
            cred = credentials.Certificate(creds_dict)
        except Exception as e:
            print(f"[FirebaseSync] Error procesando FIREBASE_CREDENTIALS_JSON: {e}", flush=True)

    if not cred:
        creds_path = find_credentials_file()

    if not cred and (not creds_path or not os.path.exists(creds_path)):
        SYNC_STATUS["enabled"] = False
        SYNC_STATUS["mode"] = "OFFLINE_LOCAL"
        SYNC_STATUS["message"] = "Coloque firebase_credentials.json o configure FIREBASE_CREDENTIALS_JSON"
        print("[FirebaseSync] Modo Local Activo (Sin credenciales de Firebase aún).", flush=True)
        return False

    try:
        import firebase_admin
        from firebase_admin import credentials, firestore

        if not firebase_admin._apps:
            if not cred:
                cred = credentials.Certificate(creds_path)
            firebase_admin.initialize_app(cred)

        _firestore_db = firestore.client()
        SYNC_STATUS["enabled"] = True
        SYNC_STATUS["mode"] = "ONLINE_SYNC"
        SYNC_STATUS["message"] = "Conectado a Firebase Cloud Sync Relay"
        source_name = "variable de entorno FIREBASE_CREDENTIALS_JSON" if env_creds else os.path.basename(creds_path)
        print(f"[FirebaseSync] Conectado exitosamente usando {source_name}!", flush=True)
        _setup_realtime_listener()
        return True
    except Exception as e:
        SYNC_STATUS["enabled"] = False
        SYNC_STATUS["mode"] = "ERROR"
        SYNC_STATUS["message"] = f"Error al inicializar Firebase: {str(e)}"
        SYNC_STATUS["error"] = str(e)
        print(f"[FirebaseSync] Error inicializando Firebase: {e}", flush=True)
        return False

CLIENT_INSTANCE_ID = uuid.uuid4().hex
_listener_registered = False
_last_routine_pull_ts = 0.0

def has_pending_local_changes():
    """Verifica en SQLite si existe al menos un registro pendiente por sincronizar (sync_status = 0)."""
    try:
        conn = db_manager.get_connection()
        cursor = conn.cursor()
        for tbl in SYNC_TABLES:
            try:
                cursor.execute(f"SELECT 1 FROM {tbl} WHERE sync_status = 0 LIMIT 1")
                if cursor.fetchone():
                    conn.close()
                    return True
            except Exception:
                pass
        conn.close()
    except Exception:
        pass
    return False

def count_pending_local_changes():
    """Retorna la cantidad total de registros pendientes de subida en SQLite local."""
    try:
        conn = db_manager.get_connection()
        cursor = conn.cursor()
        total = 0
        for tbl in SYNC_TABLES:
            try:
                cursor.execute(f"SELECT COUNT(*) FROM {tbl} WHERE sync_status = 0")
                row = cursor.fetchone()
                if row:
                    total += row[0]
            except Exception:
                pass
        conn.close()
        return total
    except Exception:
        return 0

def _setup_realtime_listener():
    global _listener_registered
    if not _firestore_db or _listener_registered:
        return
    try:
        def on_global_state_change(doc_snapshots, changes, read_time):
            if not _sync_lock.acquire(blocking=False):
                print("[FirebaseSync] Ya hay una sincronización en curso. Se pospone pull concurrente de realtime.", flush=True)
                return
            try:
                data = None
                if doc_snapshots and len(doc_snapshots) > 0:
                    snap = doc_snapshots[0]
                    if getattr(snap, 'exists', True):
                        data = snap.to_dict()
                elif changes and len(changes) > 0:
                    data = changes[0].document.to_dict()

                if not data:
                    return

                # Ignorar si el cambio fue emitido por esta misma instancia
                if data.get('sender_id') == CLIENT_INSTANCE_ID:
                    return

                remote_last = str(data.get('last_change') or '')
                remote_pruned = str(data.get('categories_pruned_at') or '')
                last_pulled = db_manager.get_config('last_pulled_global_state', '')
                local_pruned = db_manager.get_config('last_categories_pruned_at', '')
                cats_need_prune = bool(remote_pruned and remote_pruned > local_pruned)
                if remote_last and last_pulled and remote_last <= last_pulled and not cats_need_prune:
                    return

                print(f"[FirebaseSync] Novedad remota detectada en tiempo real ({remote_last}). Ejecutando Pull delta...", flush=True)
                pull_remote_changes(force_full=False, known_remote_change=remote_last, _already_locked=True)
            finally:
                _sync_lock.release()

        doc_ref = _firestore_db.collection('sync_metadata').document('global_state')
        doc_ref.on_snapshot(on_global_state_change)
        _listener_registered = True
        print("[FirebaseSync] Escuchador de eventos remotos en tiempo real (on_snapshot) activo.", flush=True)
    except Exception as e:
        _listener_registered = False
        print(f"[FirebaseSync] Aviso: Listener realtime no pudo iniciarse (se usará polling de global_state): {e}", flush=True)

def push_local_changes(_already_locked=False):
    """Sube registros nuevos o actualizados (sync_status = 0) desde SQLite a Firebase."""
    if not _firestore_db:
        return 0

    if not has_pending_local_changes():
        return 0

    if not _already_locked:
        if not _sync_lock.acquire(timeout=60):
            print("[FirebaseSync] Timeout esperando sync_lock en push_local_changes.", flush=True)
            return 0
    try:
        total_pushed = 0
        conn = db_manager.get_connection()
        cursor = conn.cursor()
        try:
            now_iso = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

            for table in SYNC_TABLES:
                try:
                    cursor.execute(f"SELECT * FROM {table} WHERE sync_status = 0")
                    rows = cursor.fetchall()
                    if not rows:
                        continue

                    batch_size = 400
                    for i in range(0, len(rows), batch_size):
                        chunk = rows[i:i + batch_size]
                        batch = _firestore_db.batch()
                        updated_ids = []

                        for row in chunk:
                            r_dict = dict(row)
                            record_uuid = r_dict.get('uuid')

                            if table == 'proveedores' and r_dict.get('nombre'):
                                det_u = db_manager.get_deterministic_supplier_uuid(r_dict['nombre'])
                                if record_uuid != det_u:
                                    record_uuid = det_u
                                    cursor.execute("UPDATE proveedores SET uuid = ? WHERE id = ?", (record_uuid, r_dict['id']))
                                    r_dict['uuid'] = record_uuid
                                if not db_manager.is_generic_category(r_dict.get('categoria')) and not r_dict.get('categoria_updated_at'):
                                    cat_ts = r_dict.get('updated_at') or now_iso
                                    cursor.execute("UPDATE proveedores SET categoria_updated_at = ? WHERE id = ?", (cat_ts, r_dict['id']))
                                    r_dict['categoria_updated_at'] = cat_ts
                                if db_manager.normalize_sucursal(r_dict.get('sucursal')) and not r_dict.get('sucursal_updated_at'):
                                    suc_ts = r_dict.get('updated_at') or now_iso
                                    cursor.execute("UPDATE proveedores SET sucursal_updated_at = ? WHERE id = ?", (suc_ts, r_dict['id']))
                                    r_dict['sucursal_updated_at'] = suc_ts
                                if int(r_dict.get('es_contrafactura') or 0) and not r_dict.get('contrafactura_updated_at'):
                                    cf_ts = r_dict.get('updated_at') or now_iso
                                    cursor.execute("UPDATE proveedores SET contrafactura_updated_at = ? WHERE id = ?", (cf_ts, r_dict['id']))
                                    r_dict['contrafactura_updated_at'] = cf_ts
                            elif table == 'categorias_gastos' and r_dict.get('padre_id') and not r_dict.get('padre_nombre'):
                                cursor.execute("SELECT nombre FROM categorias_gastos WHERE id = ?", (r_dict['padre_id'],))
                                prow = cursor.fetchone()
                                if prow and prow['nombre']:
                                    pnom = prow['nombre'].strip()
                                    cursor.execute("UPDATE categorias_gastos SET padre_nombre = ? WHERE id = ?", (pnom, r_dict['id']))
                                    r_dict['padre_nombre'] = pnom

                            if not record_uuid:
                                record_uuid = uuid.uuid4().hex
                                cursor.execute(f"UPDATE {table} SET uuid = ? WHERE id = ?", (record_uuid, r_dict['id']))
                                r_dict['uuid'] = record_uuid

                            # Asegurar que updated_at refleje la fecha/hora exacta del push a Firebase
                            if not r_dict.get('updated_at') or str(r_dict.get('updated_at')) < now_iso:
                                cursor.execute(f"UPDATE {table} SET updated_at = ? WHERE id = ?", (now_iso, r_dict['id']))
                                r_dict['updated_at'] = now_iso

                            doc_data = {k: v for k, v in r_dict.items() if k != 'id'}
                            doc_data['sync_status'] = 1

                            doc_ref = _firestore_db.collection(table).document(record_uuid)
                            batch.set(doc_ref, doc_data, merge=True)
                            updated_ids.append(r_dict['id'])

                        batch.commit()

                        placeholders = ",".join(["?"] * len(updated_ids))
                        cursor.execute(f"UPDATE {table} SET sync_status = 1 WHERE id IN ({placeholders})", updated_ids)
                        conn.commit()
                        total_pushed += len(updated_ids)
                except Exception as ex:
                    err_str = str(ex)
                    if 'SERVICE_DISABLED' in err_str or 'Cloud Firestore API' in err_str:
                        SYNC_STATUS["mode"] = "ERROR"
                        SYNC_STATUS["message"] = "Habilite Firestore Database en su consola de Firebase"
                    print(f"[FirebaseSync] Error push tabla {table}: {ex}", flush=True)

            if total_pushed > 0:
                try:
                    now_iso = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                    # 1. Notificar a Firestore sync_metadata/global_state para despertar al listener de la otra instancia
                    _firestore_db.collection('sync_metadata').document('global_state').set({
                        'last_change': now_iso,
                        'sender_id': CLIENT_INSTANCE_ID
                    }, merge=True)
                    # 2. Registrar en la BD local que ya estamos al día con este cambio
                    cursor.execute('''
                        INSERT INTO configuraciones (clave, valor) VALUES (?, ?)
                        ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor
                    ''', ('last_pulled_global_state', now_iso))
                    conn.commit()
                except Exception as e_meta:
                    print(f"[FirebaseSync] Aviso actualizando global_state tras push: {e_meta}", flush=True)

            return total_pushed
        finally:
            conn.close()
    finally:
        if not _already_locked:
            _sync_lock.release()

def delete_document(table, doc_uuid):
    """
    Elimina permanentemente un documento de Firestore por colección y UUID.
    Actualiza el global_state para notificar a otras instancias.
    """
    global _firestore_db
    if not _firestore_db:
        if not init_firebase():
            return False
    if not doc_uuid:
        return False
    try:
        _firestore_db.collection(table).document(str(doc_uuid)).delete()
        print(f"[FirebaseSync] Documento {doc_uuid} eliminado de Firebase ({table})", flush=True)
        try:
            now_iso = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            _firestore_db.collection('sync_metadata').document('global_state').set({
                'last_change': now_iso,
                'sender_id': CLIENT_INSTANCE_ID
            }, merge=True)
            db_manager.set_config('last_pulled_global_state', now_iso)
        except Exception:
            pass
        return True
    except Exception as e:
        print(f"[FirebaseSync] Error eliminando documento {doc_uuid} de {table}: {e}", flush=True)
        return False

def delete_documents_batch(table, doc_uuids):
    """
    Elimina en lote documentos específicos de Firestore por colección y lista de UUIDs.
    Retorna la cantidad de documentos eliminados.
    """
    global _firestore_db
    if not doc_uuids:
        return 0
    if not _firestore_db:
        if not init_firebase():
            return 0
    deleted = 0
    try:
        unique_uuids = [str(u).strip() for u in dict.fromkeys(doc_uuids) if str(u or '').strip()]
        for i in range(0, len(unique_uuids), 400):
            chunk = unique_uuids[i:i + 400]
            batch = _firestore_db.batch()
            for u in chunk:
                batch.delete(_firestore_db.collection(table).document(u))
            batch.commit()
            deleted += len(chunk)
        if deleted > 0:
            print(f"[FirebaseSync] Eliminados {deleted} documentos en lote de Firebase ({table})", flush=True)
            try:
                now_iso = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                _firestore_db.collection('sync_metadata').document('global_state').set({
                    'last_change': now_iso,
                    'sender_id': CLIENT_INSTANCE_ID
                }, merge=True)
                db_manager.set_config('last_pulled_global_state', now_iso)
            except Exception:
                pass
    except Exception as e:
        print(f"[FirebaseSync] Error eliminando documentos en lote de {table}: {e}", flush=True)
    return deleted


def cleanup_malformed_arca_in_firestore(known_uuids=None):
    """
    Purga de Firestore (colección arca_compras_csv) los documentos corruptos provenientes de CSVs mal parseados.
    Si known_uuids está provisto, los borra directamente sin escanear toda la colección;
    además consulta los documentos con mes == '' para limpiar cualquier remanente remoto.
    """
    global _firestore_db
    if not _firestore_db:
        if not init_firebase():
            return 0
    to_delete = set(str(u).strip() for u in (known_uuids or []) if str(u or '').strip())
    try:
        try:
            from google.cloud.firestore_v1.base_query import FieldFilter
            q = _firestore_db.collection('arca_compras_csv').where(filter=FieldFilter('mes', '==', ''))
        except Exception:
            q = _firestore_db.collection('arca_compras_csv').where('mes', '==', '')
        for doc in q.stream():
            d = doc.to_dict() or {}
            if db_manager.is_malformed_arca_row(d):
                to_delete.add(doc.id)
    except Exception as e:
        print(f"[FirebaseSync] Aviso buscando arca_compras_csv malformados en Firestore: {e}", flush=True)
    return delete_documents_batch('arca_compras_csv', list(to_delete))


_table_pull_timestamps = {}


def _merge_proveedor_from_remote(cursor, remote_data, rec_uuid, valid_cols, force_overwrite=False):
    """
    Integra un documento remoto de 'proveedores' en SQLite protegiendo estrictamente la categoría principal,
    subcategoría y alias contra degradaciones a 'General' provenientes de clientes antiguos o documentos duplicados.
    Retorna True si modificó o insertó un registro local.
    """
    import re as _re
    rem_nombre = str(remote_data.get('nombre') or '').strip()
    if not rem_nombre:
        return False

    now_iso = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    det_uuid = db_manager.get_deterministic_supplier_uuid(rem_nombre)
    rem_updated = str(remote_data.get('updated_at') or '').strip()
    rem_cat_raw = str(remote_data.get('categoria') or '').strip()
    raw_rem_is_gen = db_manager.is_generic_category(rem_cat_raw)
    rem_cat = db_manager.normalize_category_name(cursor, rem_cat_raw) if not raw_rem_is_gen else 'General'
    rem_subcat = str(remote_data.get('subcategoria') or '').strip()
    rem_suc = db_manager.normalize_sucursal(remote_data.get('sucursal'))
    rem_suc_ts = str(remote_data.get('sucursal_updated_at') or '').strip()
    rem_cf = 1 if int(remote_data.get('es_contrafactura') or 0) else 0
    rem_cf_ts = str(remote_data.get('contrafactura_updated_at') or '').strip()
    rem_alias = str(remote_data.get('alias') or '').strip()
    rem_cuit = str(remote_data.get('cuit') or '').strip()
    rem_cat_ts = str(remote_data.get('categoria_updated_at') or '').strip()
    rem_cuit_digits = _re.sub(r'\D', '', rem_cuit)

    # Si el documento remoto trae subcategoría pero categoría 'General', inferir categoría padre
    inferred_from_remote_sub = False
    if rem_subcat and db_manager.is_generic_category(rem_cat):
        inf = db_manager.infer_parent_category(cursor, rem_subcat)
        if inf:
            rem_cat = inf
            inferred_from_remote_sub = True

    # Buscar fila local por UUID canónico, UUID remoto, nombre normalizado o CUIT
    local_row = None
    cursor.execute("SELECT * FROM proveedores WHERE uuid = ?", (det_uuid,))
    local_row = cursor.fetchone()
    if not local_row and rec_uuid and rec_uuid != det_uuid:
        cursor.execute("SELECT * FROM proveedores WHERE uuid = ?", (rec_uuid,))
        local_row = cursor.fetchone()
    if not local_row:
        cursor.execute("SELECT * FROM proveedores WHERE LOWER(TRIM(nombre)) = ?", (rem_nombre.lower(),))
        local_row = cursor.fetchone()
    if not local_row and len(rem_cuit_digits) == 11:
        cursor.execute("""
            SELECT * FROM proveedores
            WHERE is_deleted = 0 AND REPLACE(REPLACE(COALESCE(cuit, ''), '-', ''), ' ', '') = ?
            ORDER BY CASE WHEN LOWER(TRIM(COALESCE(categoria, ''))) NOT IN ('', 'general') THEN 0 ELSE 1 END ASC, id ASC
            LIMIT 1
        """, (rem_cuit_digits,))
        local_row = cursor.fetchone()

    if local_row:
        loc_d = dict(local_row)
        loc_id = loc_d['id']
        loc_nombre = (loc_d.get('nombre') or rem_nombre).strip()
        loc_det_uuid = db_manager.get_deterministic_supplier_uuid(loc_nombre)
        loc_updated = str(loc_d.get('updated_at') or '').strip()
        loc_cat_raw = str(loc_d.get('categoria') or '').strip()
        loc_cat = loc_cat_raw if not db_manager.is_generic_category(loc_cat_raw) else 'General'
        loc_subcat = str(loc_d.get('subcategoria') or '').strip()
        loc_suc = db_manager.normalize_sucursal(loc_d.get('sucursal'))
        loc_suc_ts = str(loc_d.get('sucursal_updated_at') or '').strip()
        loc_cf = 1 if int(loc_d.get('es_contrafactura') or 0) else 0
        loc_cf_ts = str(loc_d.get('contrafactura_updated_at') or '').strip()
        loc_alias = str(loc_d.get('alias') or '').strip()
        loc_cuit = str(loc_d.get('cuit') or '').strip()
        loc_kw = loc_d.get('keywords') or '[]'
        loc_det = loc_d.get('detalles') or '{}'
        loc_cat_ts = str(loc_d.get('categoria_updated_at') or '').strip()
        loc_sync_status = loc_d.get('sync_status', 1)

        loc_is_gen = db_manager.is_generic_category(loc_cat)
        rem_is_gen = db_manager.is_generic_category(rem_cat)

        # 1. Arbitraje protegido de categoría principal
        needs_heal_push = False
        final_cat = loc_cat
        final_cat_ts = loc_cat_ts

        if not loc_is_gen and rem_is_gen:
            # NUNCA degradar una categoría real local a 'General' salvo que remoto tenga
            # un categoria_updated_at explícitamente más nuevo (reset manual del usuario).
            if rem_cat_ts and rem_cat_ts > max(loc_cat_ts, loc_updated):
                final_cat = 'General'
                final_cat_ts = rem_cat_ts
            else:
                final_cat = loc_cat
                final_cat_ts = loc_cat_ts or loc_updated or now_iso
                # Si el documento canónico en Firestore está degradado a 'General', sanearlo de vuelta
                if rec_uuid == loc_det_uuid:
                    needs_heal_push = True
        elif loc_is_gen and not rem_is_gen:
            # Recuperar categoría real remota salvo que local haya hecho un reset explícito más reciente
            loc_explicitly_reset = bool(loc_cat_ts and loc_cat_ts > max(rem_cat_ts, rem_updated))
            if not loc_explicitly_reset:
                final_cat = rem_cat
                final_cat_ts = rem_cat_ts or rem_updated or now_iso
        elif not loc_is_gen and not rem_is_gen:
            if rem_cat.lower() != loc_cat.lower():
                rem_eff = rem_cat_ts or rem_updated
                loc_eff = loc_cat_ts or loc_updated
                if rem_eff > loc_eff or (force_overwrite and rem_eff >= loc_eff):
                    final_cat = rem_cat
                    final_cat_ts = rem_eff
                else:
                    final_cat = loc_cat
                    final_cat_ts = loc_eff
            else:
                final_cat_ts = max(loc_cat_ts, rem_cat_ts)
        else:
            final_cat = 'General'
            final_cat_ts = max(loc_cat_ts, rem_cat_ts)

        # Si Firestore tenía el documento canónico degradado a 'General' (aun si inferimos localmente por subcategoría),
        # marcar para re-empujar y sanear Firestore.
        if raw_rem_is_gen and not db_manager.is_generic_category(final_cat) and rec_uuid == loc_det_uuid:
            needs_heal_push = True

        # 2. Arbitraje protegido de subcategoría
        rem_eff_meta = rem_cat_ts or rem_updated
        loc_eff_meta = loc_cat_ts or loc_updated
        if rem_subcat and not loc_subcat:
            if not (loc_cat_ts and loc_cat_ts > max(rem_cat_ts, rem_updated)):
                final_subcat = rem_subcat
            else:
                final_subcat = loc_subcat
        elif loc_subcat and not rem_subcat:
            # Solo vaciar subcategoría local si el remoto trajo un cambio manual de categoría más reciente
            if rem_cat_ts and rem_cat_ts > max(loc_cat_ts, loc_updated):
                final_subcat = ''
            else:
                final_subcat = loc_subcat
                if rec_uuid == loc_det_uuid and rem_updated >= loc_updated:
                    needs_heal_push = True
        elif rem_subcat and loc_subcat and rem_subcat.lower() != loc_subcat.lower():
            final_subcat = rem_subcat if (rem_eff_meta > loc_eff_meta or (force_overwrite and rem_eff_meta >= loc_eff_meta)) else loc_subcat
        else:
            final_subcat = loc_subcat

        # Inferencia de seguridad: nunca quedar con subcategoría válida y categoría 'General'
        if final_subcat and db_manager.is_generic_category(final_cat):
            inf_cat = db_manager.infer_parent_category(cursor, final_subcat)
            if inf_cat:
                final_cat = inf_cat
                final_cat_ts = max(final_cat_ts, now_iso)
                needs_heal_push = True

        # 3. Arbitraje protegido de sucursal
        final_suc = loc_suc
        final_suc_ts = loc_suc_ts
        loc_suc_ref = loc_suc_ts or loc_updated
        rem_suc_ref = rem_suc_ts or rem_updated
        if loc_suc and not rem_suc:
            # NUNCA borrar sucursal local por un cliente antiguo sin ese campo, salvo reset explícito más nuevo
            if rem_suc_ts and rem_suc_ts > loc_suc_ref:
                final_suc = ''
                final_suc_ts = rem_suc_ts
            else:
                final_suc = loc_suc
                final_suc_ts = loc_suc_ts or loc_updated or now_iso
                if rec_uuid == loc_det_uuid:
                    needs_heal_push = True
        elif not loc_suc and rem_suc:
            loc_suc_reset = bool(loc_suc_ts and loc_suc_ts > rem_suc_ref)
            if not loc_suc_reset:
                final_suc = rem_suc
                final_suc_ts = rem_suc_ts or rem_updated or now_iso
        elif loc_suc and rem_suc:
            if loc_suc.lower() != rem_suc.lower():
                if rem_suc_ref > loc_suc_ref or (force_overwrite and rem_suc_ref >= loc_suc_ref):
                    final_suc = rem_suc
                    final_suc_ts = rem_suc_ref
                else:
                    final_suc = loc_suc
                    final_suc_ts = loc_suc_ref
            else:
                final_suc_ts = max(loc_suc_ts, rem_suc_ts)
        else:
            final_suc = ''
            final_suc_ts = max(loc_suc_ts, rem_suc_ts)

        # 3B. Arbitraje protegido de es_contrafactura
        final_cf = loc_cf
        final_cf_ts = loc_cf_ts
        loc_cf_ref = loc_cf_ts or loc_updated
        rem_cf_ref = rem_cf_ts or rem_updated
        if loc_cf == 1 and rem_cf == 0:
            # No desmarcar por culpa de un cliente antiguo sin el campo, salvo cambio explícito más reciente
            if rem_cf_ts and rem_cf_ts > loc_cf_ref:
                final_cf = 0
                final_cf_ts = rem_cf_ts
            else:
                final_cf = 1
                final_cf_ts = loc_cf_ts or loc_updated or now_iso
                if rec_uuid == loc_det_uuid:
                    needs_heal_push = True
        elif loc_cf == 0 and rem_cf == 1:
            loc_cf_unchecked = bool(loc_cf_ts and loc_cf_ts > rem_cf_ref)
            if not loc_cf_unchecked:
                final_cf = 1
                final_cf_ts = rem_cf_ts or rem_updated or now_iso
        else:
            final_cf_ts = max(loc_cf_ts, rem_cf_ts)

        # 4. Arbitraje protegido de alias
        if rem_alias and not loc_alias:
            final_alias = rem_alias
        elif loc_alias and not rem_alias:
            # No borrar alias por culpa de un documento duplicado antiguo
            if rec_uuid == loc_det_uuid and rem_cat_ts and rem_cat_ts > max(loc_cat_ts, loc_updated):
                final_alias = ''
            else:
                final_alias = loc_alias
                if rec_uuid == loc_det_uuid and rem_updated >= loc_updated:
                    needs_heal_push = True
        elif rem_alias and loc_alias and rem_alias != loc_alias:
            final_alias = rem_alias if (rem_updated > loc_updated or (force_overwrite and rem_updated >= loc_updated)) else loc_alias
        else:
            final_alias = loc_alias

        # 5. Campos técnicos (solo actualizar si el remoto es más reciente o complementa vacíos)
        is_rem_newer = bool(rem_updated and rem_updated > loc_updated)
        final_cuit = rem_cuit if (rem_cuit and (not loc_cuit or is_rem_newer)) else loc_cuit
        rem_kw = remote_data.get('keywords')
        rem_det = remote_data.get('detalles')
        final_kw = rem_kw if (rem_kw and rem_kw != '[]' and (loc_kw == '[]' or is_rem_newer)) else loc_kw
        final_det = rem_det if (rem_det and rem_det != '{}' and (loc_det == '{}' or is_rem_newer)) else loc_det
        final_deleted = loc_d.get('is_deleted', 0)
        if is_rem_newer and 'is_deleted' in remote_data and remote_data['is_deleted'] is not None:
            final_deleted = remote_data['is_deleted']

        final_updated = max(loc_updated, rem_updated)
        if needs_heal_push:
            final_updated = max(final_updated, now_iso)
            final_sync_status = 0
        elif loc_sync_status == 0 and not is_rem_newer:
            final_sync_status = 0
        else:
            final_sync_status = 1

        changed = (
            final_cat != loc_cat or
            final_subcat != loc_subcat or
            final_suc != loc_suc or
            final_suc_ts != loc_suc_ts or
            final_cf != loc_cf or
            final_cf_ts != loc_cf_ts or
            final_alias != loc_alias or
            final_cuit != loc_cuit or
            final_kw != loc_kw or
            final_det != loc_det or
            final_cat_ts != loc_cat_ts or
            final_deleted != loc_d.get('is_deleted', 0) or
            loc_d.get('uuid') != loc_det_uuid or
            final_sync_status != loc_sync_status or
            (needs_heal_push and final_updated != loc_updated)
        )

        if changed:
            cursor.execute('''
                UPDATE proveedores
                SET cuit = ?, categoria = ?, subcategoria = ?, sucursal = ?, alias = ?,
                    es_contrafactura = ?, contrafactura_updated_at = ?,
                    keywords = ?, detalles = ?, is_deleted = ?,
                    uuid = ?, updated_at = ?, categoria_updated_at = ?, sucursal_updated_at = ?, sync_status = ?
                WHERE id = ?
            ''', (
                final_cuit, final_cat, final_subcat, final_suc, final_alias,
                final_cf, final_cf_ts,
                final_kw, final_det, final_deleted,
                loc_det_uuid, final_updated, final_cat_ts, final_suc_ts, final_sync_status, loc_id
            ))
            return True
        return False

    # Insertar nuevo proveedor desde remoto con UUID determinista
    insert_cat_ts = rem_cat_ts or (rem_updated if not db_manager.is_generic_category(rem_cat) else '')
    insert_suc_ts = rem_suc_ts or (rem_updated if rem_suc else '')
    insert_cf_ts = rem_cf_ts or (rem_updated if rem_cf else '')
    insert_sync = 0 if (rec_uuid != det_uuid or inferred_from_remote_sub) else 1
    try:
        cursor.execute('''
            INSERT INTO proveedores (nombre, cuit, categoria, subcategoria, sucursal, alias, es_contrafactura, contrafactura_updated_at, keywords, detalles, is_deleted, uuid, updated_at, categoria_updated_at, sucursal_updated_at, sync_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            rem_nombre,
            rem_cuit,
            rem_cat,
            rem_subcat,
            rem_suc,
            rem_alias,
            rem_cf,
            insert_cf_ts,
            remote_data.get('keywords') or '[]',
            remote_data.get('detalles') or '{}',
            remote_data.get('is_deleted', 0) or 0,
            det_uuid,
            rem_updated or now_iso,
            insert_cat_ts,
            insert_suc_ts,
            insert_sync
        ))
        return True
    except Exception:
        return False


def _merge_categoria_from_remote(cursor, remote_data, rec_uuid, valid_cols):
    """
    Integra un documento remoto de 'categorias_gastos' resolviendo siempre el padre_id LOCAL
    a partir de padre_nombre (portable), SUBCAT_PARENT_MAP o LEGACY_PADRE_ID_MAP.
    Si el documento remoto trae is_deleted == 1 (tombstone), elimina la fila local correspondiente.
    """
    nom = str(remote_data.get('nombre') or '').strip()
    raw_pid = remote_data.get('padre_id')
    raw_pnom = str(remote_data.get('padre_nombre') or '').strip()
    is_sub = (raw_pid is not None) or bool(raw_pnom)

    # Propagación real de borrados: si Firestore indica is_deleted = 1, eliminar de SQLite local
    if int(remote_data.get('is_deleted') or 0) == 1:
        deleted_any = False
        if rec_uuid:
            cursor.execute("DELETE FROM categorias_gastos WHERE uuid = ?", (rec_uuid,))
            if cursor.rowcount > 0:
                deleted_any = True
        if nom:
            if not is_sub:
                cursor.execute(
                    "DELETE FROM categorias_gastos WHERE LOWER(TRIM(nombre)) = ? AND padre_id IS NULL AND COALESCE(TRIM(padre_nombre), '') = ''",
                    (nom.lower(),)
                )
            elif raw_pnom:
                cursor.execute(
                    "DELETE FROM categorias_gastos WHERE LOWER(TRIM(nombre)) = ? AND LOWER(TRIM(COALESCE(padre_nombre, ''))) = ?",
                    (nom.lower(), raw_pnom.lower())
                )
            if cursor.rowcount > 0:
                deleted_any = True
        return deleted_any

    if not nom:
        return False

    now_iso = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    rem_updated = str(remote_data.get('updated_at') or '').strip()
    icono = str(remote_data.get('icono') or 'fa-tag').strip()
    color = str(remote_data.get('color') or '#3b82f6').strip()

    if not is_sub:
        det_uuid = db_manager.get_deterministic_category_uuid(nom, None)
        cursor.execute(
            "SELECT * FROM categorias_gastos WHERE (LOWER(TRIM(nombre)) = ? AND padre_id IS NULL) OR uuid = ? LIMIT 1",
            (nom.lower(), det_uuid)
        )
        loc = cursor.fetchone()
        if loc:
            loc_updated = str(loc['updated_at'] or '')
            if (rem_updated and rem_updated > loc_updated) or loc['uuid'] != det_uuid or int(loc['is_deleted'] or 0) != 0:
                cursor.execute(
                    "UPDATE categorias_gastos SET nombre = ?, icono = ?, color = ?, uuid = ?, is_deleted = 0, updated_at = ?, sync_status = 1 WHERE id = ?",
                    (nom, icono or loc['icono'], color or loc['color'], det_uuid, max(rem_updated, loc_updated) or now_iso, loc['id'])
                )
                return True
            return False
        try:
            cursor.execute('''
                INSERT INTO categorias_gastos (nombre, padre_id, padre_nombre, icono, color, uuid, updated_at, sync_status, is_deleted)
                VALUES (?, NULL, '', ?, ?, ?, ?, 1, 0)
            ''', (nom, icono, color, det_uuid, rem_updated or now_iso))
            return True
        except Exception:
            return False

    # Subcategoría: resolver padre local
    resolved_pid = None
    resolved_pnom = ''

    # 1. Por padre_nombre explícito
    if raw_pnom:
        cursor.execute("SELECT id, nombre FROM categorias_gastos WHERE padre_id IS NULL AND COALESCE(is_deleted, 0) = 0 AND LOWER(TRIM(nombre)) = ? LIMIT 1", (raw_pnom.lower(),))
        pr = cursor.fetchone()
        if pr:
            resolved_pid = pr['id']
            resolved_pnom = pr['nombre'].strip()

    # 2. Por mapa canónico de subcategorías
    if resolved_pid is None:
        nom_norm = db_manager._strip_accents_lower(nom)
        mapped_p = db_manager.SUBCAT_PARENT_MAP.get(nom_norm)
        if mapped_p:
            cursor.execute("SELECT id, nombre FROM categorias_gastos WHERE padre_id IS NULL AND COALESCE(is_deleted, 0) = 0 AND LOWER(TRIM(nombre)) = ? LIMIT 1", (mapped_p.lower(),))
            pr = cursor.fetchone()
            if pr:
                resolved_pid = pr['id']
                resolved_pnom = pr['nombre'].strip()

    # 3. Por mapa legacy de padre_id
    if resolved_pid is None and raw_pid in db_manager.LEGACY_PADRE_ID_MAP:
        mapped_p = db_manager.LEGACY_PADRE_ID_MAP[raw_pid]
        cursor.execute("SELECT id, nombre FROM categorias_gastos WHERE padre_id IS NULL AND COALESCE(is_deleted, 0) = 0 AND LOWER(TRIM(nombre)) = ? LIMIT 1", (mapped_p.lower(),))
        pr = cursor.fetchone()
        if pr:
            resolved_pid = pr['id']
            resolved_pnom = pr['nombre'].strip()

    # 4. Último recurso: si raw_pid existe localmente como categoría principal
    if resolved_pid is None and raw_pid is not None:
        cursor.execute("SELECT id, nombre FROM categorias_gastos WHERE id = ? AND padre_id IS NULL AND COALESCE(is_deleted, 0) = 0 LIMIT 1", (raw_pid,))
        pr = cursor.fetchone()
        if pr:
            resolved_pid = pr['id']
            resolved_pnom = pr['nombre'].strip()

    if resolved_pid is None:
        resolved_pid = raw_pid
        resolved_pnom = raw_pnom

    det_uuid = db_manager.get_deterministic_category_uuid(nom, resolved_pnom) if resolved_pnom else rec_uuid

    cursor.execute("""
        SELECT * FROM categorias_gastos
        WHERE uuid = ?
           OR (LOWER(TRIM(nombre)) = ? AND (padre_id = ? OR (padre_nombre != '' AND LOWER(TRIM(padre_nombre)) = ?)))
        LIMIT 1
    """, (det_uuid, nom.lower(), resolved_pid, resolved_pnom.lower()))
    loc = cursor.fetchone()
    if loc:
        loc_d = dict(loc)
        loc_pid = loc_d.get('padre_id')
        loc_pnom = (loc_d.get('padre_nombre') or '').strip()
        final_pid = resolved_pid if resolved_pnom else (loc_pid if loc_pid is not None else resolved_pid)
        final_pnom = resolved_pnom or loc_pnom
        final_uuid = db_manager.get_deterministic_category_uuid(nom, final_pnom) if final_pnom else loc_d.get('uuid')
        changed = (
            final_pid != loc_pid or
            final_pnom != loc_pnom or
            final_uuid != loc_d.get('uuid') or
            int(loc_d.get('is_deleted') or 0) != 0
        )
        if changed:
            cursor.execute(
                "UPDATE categorias_gastos SET padre_id = ?, padre_nombre = ?, uuid = ?, is_deleted = 0, updated_at = ?, sync_status = 1 WHERE id = ?",
                (final_pid, final_pnom, final_uuid, max(rem_updated, str(loc_d.get('updated_at') or '')) or now_iso, loc_d['id'])
            )
            return True
        return False

    try:
        cursor.execute('''
            INSERT INTO categorias_gastos (nombre, padre_id, padre_nombre, icono, color, uuid, updated_at, sync_status, is_deleted)
            VALUES (?, ?, ?, ?, ?, ?, ?, 1, 0)
        ''', (nom, resolved_pid, resolved_pnom, icono, color, det_uuid, rem_updated or now_iso))
        return True
    except Exception:
        return False


def cleanup_firestore_duplicates(_already_locked=False):
    """
    Limpia y consolida documentos duplicados en Firestore para 'proveedores' y 'categorias_gastos':
    - Unifica duplicados de 'proveedores' bajo su UUID determinista preservando siempre categorías reales, subcategorías y alias.
    - Elimina documentos huérfanos/duplicados con UUIDs aleatorios antiguos para que nunca vuelvan a sobreescribir categorías a 'General'.
    - Normaliza 'categorias_gastos' en Firestore asegurando padre_nombre portable y sin duplicados.
    """
    if not _firestore_db:
        if not init_firebase():
            return {"proveedores_cleaned": 0, "categorias_cleaned": 0, "recovered": 0}

    if not _already_locked:
        if not _sync_lock.acquire(timeout=60):
            print("[FirebaseSync] Timeout esperando sync_lock en cleanup_firestore_duplicates.", flush=True)
            return {"proveedores_cleaned": 0, "categorias_cleaned": 0, "recovered": 0}

    provs_deleted = 0
    cats_deleted = 0
    recovered_cats = 0
    try:
        conn = db_manager.get_connection()
        cursor = conn.cursor()
        try:
            now_iso = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

            # 1. Consolidar categorias_gastos locales primero
            cursor.execute("PRAGMA table_info(categorias_gastos)")
            cat_valid_cols = {col['name'] for col in cursor.fetchall()}
            cat_docs = list(_firestore_db.collection('categorias_gastos').stream())

            # Integrar primero categorías principales y luego subcategorías desde Firestore
            cat_items = [(d.id, d.to_dict() or {}) for d in cat_docs]
            cat_items.sort(key=lambda x: (0 if (x[1].get('padre_id') is None and not x[1].get('padre_nombre')) else 1, str(x[1].get('updated_at') or '')))
            for doc_id, c_data in cat_items:
                _merge_categoria_from_remote(cursor, c_data, doc_id, cat_valid_cols)
            conn.commit()
        finally:
            conn.close()

        # Ejecutar reparación local de categorías y proveedores
        db_manager.cleanup_and_repair_categories_and_suppliers()

        conn = db_manager.get_connection()
        cursor = conn.cursor()
        try:
            now_iso = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

            # Subir las categorías canónicas activas y marcar/borrar duplicados en Firestore
            cursor.execute("SELECT * FROM categorias_gastos WHERE COALESCE(is_deleted, 0) = 0")
            local_cats = [dict(r) for r in cursor.fetchall()]
            canonical_cat_uuids = set()
            batch = _firestore_db.batch()
            ops = 0
            for lc in local_cats:
                u = lc.get('uuid')
                if not u:
                    continue
                canonical_cat_uuids.add(u)
                doc_data = {k: v for k, v in lc.items() if k != 'id'}
                doc_data['sync_status'] = 1
                doc_data['is_deleted'] = 0
                batch.set(_firestore_db.collection('categorias_gastos').document(u), doc_data, merge=True)
                ops += 1
                if ops >= 350:
                    batch.commit()
                    batch = _firestore_db.batch()
                    ops = 0
            for doc_id, c_data in cat_items:
                if doc_id not in canonical_cat_uuids:
                    if int(c_data.get('is_deleted') or 0) != 1:
                        batch.set(
                            _firestore_db.collection('categorias_gastos').document(doc_id),
                            {'uuid': doc_id, 'is_deleted': 1, 'updated_at': now_iso, 'sync_status': 1},
                            merge=True,
                        )
                        cats_deleted += 1
                        ops += 1
                        if ops >= 350:
                            batch.commit()
                            batch = _firestore_db.batch()
                            ops = 0
            if ops > 0:
                batch.commit()
            cursor.execute("UPDATE categorias_gastos SET sync_status = 1 WHERE COALESCE(is_deleted, 0) = 0")
            conn.commit()

            # 2. Consolidar proveedores en Firestore (fusionar los duplicados con UUID viejo en el UUID determinista)
            cursor.execute("PRAGMA table_info(proveedores)")
            prov_valid_cols = {col['name'] for col in cursor.fetchall()}
            prov_docs = list(_firestore_db.collection('proveedores').stream())

            # Agrupar por nombre normalizado
            groups = {}
            for d in prov_docs:
                d_dict = d.to_dict() or {}
                nom = str(d_dict.get('nombre') or '').strip()
                if not nom:
                    continue
                groups.setdefault(nom.lower(), []).append((d.id, d_dict))

            ids_to_delete_fs = []
            for nom_l, items in groups.items():
                # Ordenar para que los documentos con categoría real y más recientes se integren con prioridad
                items.sort(key=lambda x: (
                    1 if not db_manager.is_generic_category(x[1].get('categoria')) else 0,
                    str(x[1].get('categoria_updated_at') or ''),
                    str(x[1].get('updated_at') or '')
                ))
                # Integrar todos los duplicados al registro canónico local en SQLite (merge protegido)
                for doc_id, p_data in items:
                    before_cat = None
                    cursor.execute("SELECT categoria FROM proveedores WHERE LOWER(TRIM(nombre)) = ?", (nom_l,))
                    br = cursor.fetchone()
                    if br:
                        before_cat = br['categoria']
                    _merge_proveedor_from_remote(cursor, p_data, doc_id, prov_valid_cols, force_overwrite=False)
                    cursor.execute("SELECT categoria FROM proveedores WHERE LOWER(TRIM(nombre)) = ?", (nom_l,))
                    ar = cursor.fetchone()
                    if br and ar and db_manager.is_generic_category(before_cat) and not db_manager.is_generic_category(ar['categoria']):
                        recovered_cats += 1

                # Determinar UUID canónico y marcar cualquier doc ID no canónico para eliminación en Firestore
                canon_nombre = items[-1][1].get('nombre') or nom_l
                det_uuid = db_manager.get_deterministic_supplier_uuid(canon_nombre)
                for doc_id, _ in items:
                    if doc_id != det_uuid:
                        ids_to_delete_fs.append(doc_id)

            conn.commit()

            # Empujar todos los registros canónicos que difieran o necesiten sanearse + borrar duplicados de Firestore
            cursor.execute("SELECT * FROM proveedores")
            local_provs = [dict(r) for r in cursor.fetchall()]
            remote_by_id = {d.id: (d.to_dict() or {}) for d in prov_docs}

            batch = _firestore_db.batch()
            ops = 0
            for lp in local_provs:
                u = db_manager.get_deterministic_supplier_uuid(lp['nombre'])
                if lp.get('uuid') != u:
                    cursor.execute("UPDATE proveedores SET uuid = ? WHERE id = ?", (u, lp['id']))
                    lp['uuid'] = u
                rem = remote_by_id.get(u)
                needs_write = (
                    rem is None or
                    lp.get('sync_status') == 0 or
                    str(rem.get('categoria') or '') != str(lp.get('categoria') or '') or
                    str(rem.get('subcategoria') or '') != str(lp.get('subcategoria') or '') or
                    str(rem.get('alias') or '') != str(lp.get('alias') or '') or
                    str(rem.get('categoria_updated_at') or '') != str(lp.get('categoria_updated_at') or '') or
                    int(rem.get('es_contrafactura') or 0) != int(lp.get('es_contrafactura') or 0)
                )
                if needs_write:
                    doc_data = {k: v for k, v in lp.items() if k != 'id'}
                    doc_data['sync_status'] = 1
                    batch.set(_firestore_db.collection('proveedores').document(u), doc_data, merge=True)
                    ops += 1
                    if ops >= 350:
                        batch.commit()
                        batch = _firestore_db.batch()
                        ops = 0

            for bad_id in ids_to_delete_fs:
                batch.delete(_firestore_db.collection('proveedores').document(bad_id))
                provs_deleted += 1
                ops += 1
                if ops >= 350:
                    batch.commit()
                    batch = _firestore_db.batch()
                    ops = 0

            if ops > 0:
                batch.commit()

            cursor.execute("UPDATE proveedores SET sync_status = 1")
            if provs_deleted > 0 or cats_deleted > 0 or recovered_cats > 0:
                meta_payload = {
                    'last_change': now_iso,
                    'sender_id': CLIENT_INSTANCE_ID
                }
                if cats_deleted > 0:
                    meta_payload['categories_pruned_at'] = now_iso
                _firestore_db.collection('sync_metadata').document('global_state').set(meta_payload, merge=True)
                cursor.execute('''
                    INSERT INTO configuraciones (clave, valor) VALUES (?, ?)
                    ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor
                ''', ('last_pulled_global_state', now_iso))
            conn.commit()
            print(f"[FirebaseSync] Limpieza Firestore completada: {provs_deleted} duplicados de proveedores eliminados, {cats_deleted} duplicados de categorías eliminados, {recovered_cats} categorías recuperadas.", flush=True)
        finally:
            conn.close()

        return {
            "proveedores_cleaned": provs_deleted,
            "categorias_cleaned": cats_deleted,
            "recovered": recovered_cats
        }
    finally:
        if not _already_locked:
            _sync_lock.release()


def _prune_obsolete_local_categories(cursor, active_remote_items):
    """
    Elimina de SQLite local cualquier categoría ya sincronizada (sync_status = 1) que ya no exista
    como documento activo (is_deleted != 1) en Firestore. Nunca toca filas pendientes locales (sync_status = 0).
    """
    if not active_remote_items:
        return 0
    active_uuids = set()
    active_main_names = set()
    active_sub_pairs = set()
    for doc_id, r_data in active_remote_items:
        if int(r_data.get('is_deleted') or 0) == 1:
            continue
        if doc_id:
            active_uuids.add(doc_id)
        nom = str(r_data.get('nombre') or '').strip()
        pnom = str(r_data.get('padre_nombre') or '').strip()
        is_sub = (r_data.get('padre_id') is not None) or bool(pnom)
        if nom:
            det_u = db_manager.get_deterministic_category_uuid(nom, pnom if is_sub else None)
            active_uuids.add(det_u)
            if not is_sub:
                active_main_names.add(nom.lower())
            elif pnom:
                active_sub_pairs.add((pnom.lower(), nom.lower()))

    if not active_uuids:
        return 0

    pruned = 0
    cursor.execute("SELECT id, nombre, padre_id, padre_nombre, uuid, sync_status, is_deleted FROM categorias_gastos")
    for loc in cursor.fetchall():
        if int(loc['is_deleted'] or 0) == 1:
            cursor.execute("DELETE FROM categorias_gastos WHERE id = ?", (loc['id'],))
            pruned += 1
            continue
        if loc['sync_status'] == 0:
            continue
        u = loc['uuid'] or ''
        nom_l = (loc['nombre'] or '').strip().lower()
        pnom_l = (loc['padre_nombre'] or '').strip().lower()
        is_sub = (loc['padre_id'] is not None) or bool(pnom_l)
        in_remote = (
            (u in active_uuids)
            or (not is_sub and nom_l in active_main_names)
            or (is_sub and pnom_l and (pnom_l, nom_l) in active_sub_pairs)
        )
        if not in_remote:
            cursor.execute("DELETE FROM categorias_gastos WHERE id = ?", (loc['id'],))
            pruned += 1
    return pruned


def reconcile_with_firestore(table=None, _already_locked=False):
    """
    Compara los UUIDs existentes en Firestore con los de SQLite:
    - Para 'proveedores' y 'categorias_gastos' usa merge protegido (nunca borra categorías asignadas ni rompe padre_id).
    - Para el resto de tablas mantiene la reconciliación por UUID.
    """
    if not _firestore_db:
        if not init_firebase():
            return 0

    if not _already_locked:
        if not _sync_lock.acquire(timeout=60):
            print("[FirebaseSync] Timeout esperando sync_lock en reconcile_with_firestore.", flush=True)
            return 0
    try:
        tables_to_check = [table] if table else SYNC_TABLES
        total_reconciled = 0

        conn = db_manager.get_connection()
        cursor = conn.cursor()
        try:
            for tbl in tables_to_check:
                try:
                    docs = list(_firestore_db.collection(tbl).stream())
                    cursor.execute(f"PRAGMA table_info({tbl})")
                    valid_cols = {col['name'] for col in cursor.fetchall()}

                    if tbl == 'proveedores':
                        items = [(doc.id, doc.to_dict() or {}) for doc in docs]
                        items.sort(key=lambda x: (
                            1 if not db_manager.is_generic_category(x[1].get('categoria')) else 0,
                            str(x[1].get('categoria_updated_at') or ''),
                            str(x[1].get('updated_at') or '')
                        ))
                        for doc_id, r_data in items:
                            if _merge_proveedor_from_remote(cursor, r_data, doc_id, valid_cols, force_overwrite=False):
                                total_reconciled += 1
                        conn.commit()
                        continue

                    if tbl == 'categorias_gastos':
                        items = [(doc.id, doc.to_dict() or {}) for doc in docs]
                        active_items = [it for it in items if int(it[1].get('is_deleted') or 0) != 1]
                        deleted_items = [it for it in items if int(it[1].get('is_deleted') or 0) == 1]
                        active_items.sort(key=lambda x: (
                            0 if (x[1].get('padre_id') is None and not x[1].get('padre_nombre')) else 1,
                            str(x[1].get('updated_at') or '')
                        ))
                        for doc_id, r_data in active_items:
                            if _merge_categoria_from_remote(cursor, r_data, doc_id, valid_cols):
                                total_reconciled += 1
                        for doc_id, r_data in deleted_items:
                            if _merge_categoria_from_remote(cursor, r_data, doc_id, valid_cols):
                                total_reconciled += 1
                        # Podar de SQLite cualquier categoría sincronizada ausente en Firestore activo
                        total_reconciled += _prune_obsolete_local_categories(cursor, active_items)
                        conn.commit()
                        continue

                    remote_docs_map = {doc.id: doc.to_dict() for doc in docs}
                    remote_uuids = set(remote_docs_map.keys())

                    cursor.execute(f"SELECT id, uuid, updated_at, sync_status FROM {tbl}")
                    local_rows = cursor.fetchall()
                    local_uuids = set()

                    # 1. Eliminar de SQLite los registros sincronizados que fueron borrados en Firestore o duplicados locales
                    for r in local_rows:
                        loc_id = r['id']
                        loc_uuid = r['uuid']
                        if r['sync_status'] == 0 and loc_uuid and loc_uuid not in local_uuids:
                            local_uuids.add(loc_uuid)
                            continue
                        if not loc_uuid or loc_uuid not in remote_uuids or loc_uuid in local_uuids:
                            cursor.execute(f"DELETE FROM {tbl} WHERE id = ?", (loc_id,))
                            total_reconciled += 1
                        else:
                            local_uuids.add(loc_uuid)

                    # 2. Insertar documentos que están en Firestore
                    for r_uuid, r_data in remote_docs_map.items():
                        if tbl == 'arca_compras_csv' and db_manager.is_malformed_arca_row(r_data):
                            if r_uuid in local_uuids:
                                cursor.execute("DELETE FROM arca_compras_csv WHERE uuid = ?", (r_uuid,))
                                total_reconciled += 1
                            continue
                        if r_uuid not in local_uuids:
                            r_data['uuid'] = r_uuid
                            r_data['sync_status'] = 1
                            keys = [k for k in r_data.keys() if k != 'id' and k in valid_cols]
                            cols_str = ", ".join(keys)
                            placeholders = ", ".join(["?"] * len(keys))
                            vals = [r_data[k] for k in keys]
                            try:
                                cursor.execute(f"INSERT INTO {tbl} ({cols_str}) VALUES ({placeholders})", vals)
                                total_reconciled += 1
                                local_uuids.add(r_uuid)
                            except Exception:
                                pass

                    conn.commit()
                except Exception as e:
                    print(f"[FirebaseSync] Error en reconciliación de {tbl}: {e}", flush=True)
        finally:
            conn.close()

        if total_reconciled > 0:
            SYNC_STATUS["last_remote_update"] = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S.%f')
        return total_reconciled
    finally:
        if not _already_locked:
            _sync_lock.release()

def pull_remote_changes(force_full=False, known_remote_change=None, _already_locked=False, bypass_global_check=False, force_tables=None):
    """Descarga e integra deltas por tabla desde Firebase a SQLite local de forma ultra-optimizada."""
    if not _firestore_db:
        if not init_firebase():
            return 0

    if not _already_locked:
        if not _sync_lock.acquire(timeout=60):
            print("[FirebaseSync] Timeout esperando sync_lock en pull_remote_changes.", flush=True)
            return 0

    try:
        # Comprobar si la base local está vacía para forzar hidratación completa
        if not force_full:
            try:
                conn_chk = db_manager.get_connection()
                cur_chk = conn_chk.cursor()
                cur_chk.execute("SELECT COUNT(*) FROM arca_compras_csv")
                cnt_chk = cur_chk.fetchone()[0]
                conn_chk.close()
                if cnt_chk == 0:
                    print("[FirebaseSync] arca_compras_csv vacía localmente. Forzando carga completa (force_full=True)...", flush=True)
                    force_full = True
            except Exception:
                force_full = True

        remote_last_change = known_remote_change
        remote_cats_pruned_at = ''
        if not force_full and not bypass_global_check and not remote_last_change:
            try:
                g_doc = _firestore_db.collection('sync_metadata').document('global_state').get()
                if g_doc.exists:
                    g_dict = g_doc.to_dict() or {}
                    remote_last_change = str(g_dict.get('last_change') or '')
                    remote_cats_pruned_at = str(g_dict.get('categories_pruned_at') or '')
                    remote_sender = str(g_dict.get('sender_id') or '')

                    # Si el último cambio lo emitió esta misma instancia, no hay nada nuevo que traer
                    if remote_sender == CLIENT_INSTANCE_ID and remote_last_change:
                        return 0

                    last_pulled = db_manager.get_config('last_pulled_global_state', '')
                    local_cats_pruned = db_manager.get_config('last_categories_pruned_at', '')
                    cats_need_prune = bool(remote_cats_pruned_at and remote_cats_pruned_at > local_cats_pruned)
                    if remote_last_change and last_pulled and remote_last_change <= last_pulled and not cats_need_prune:
                        # Nada cambió en Firestore desde nuestra última descarga. Consumo: 1 lectura sola.
                        return 0
            except Exception as e:
                print(f"[FirebaseSync] Aviso comprobando global_state: {e}", flush=True)
        else:
            try:
                g_doc = _firestore_db.collection('sync_metadata').document('global_state').get()
                if g_doc.exists:
                    g_dict = g_doc.to_dict() or {}
                    if not remote_last_change:
                        remote_last_change = str(g_dict.get('last_change') or '')
                    remote_cats_pruned_at = str(g_dict.get('categories_pruned_at') or '')
            except Exception:
                pass

        total_pulled = 0
        conn = db_manager.get_connection()
        cursor = conn.cursor()

        current_pull_time = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        force_tables_set = set(force_tables or [])
        local_cats_pruned = db_manager.get_config('last_categories_pruned_at', '')
        should_prune_cats = bool(force_full or (remote_cats_pruned_at and remote_cats_pruned_at > local_cats_pruned))
        if should_prune_cats:
            force_tables_set.add('categorias_gastos')

        for table in SYNC_TABLES:
            try:
                cursor.execute(f"PRAGMA table_info({table})")
                valid_cols = {col['name'] for col in cursor.fetchall()}

                # Comprobar si esta tabla en particular está vacía en SQLite local
                cursor.execute(f"SELECT COUNT(*) FROM {table}")
                cnt_tbl = cursor.fetchone()[0]

                tbl_force_full = force_full or (table in force_tables_set)

                # Obtener la fecha del registro más reciente en la base SQLite local como punto de partida confiable
                cursor.execute(f"SELECT MAX(updated_at) as max_u FROM {table}")
                r_max = cursor.fetchone()
                max_local = str(r_max['max_u']) if (r_max and r_max['max_u']) else ''

                if tbl_force_full or cnt_tbl == 0 or not max_local:
                    last_ts = ''
                else:
                    # Ventana de seguridad (lookback):
                    # En sync manual (bypass_global_check), miramos 2 horas hacia atrás desde max_local
                    # para asegurar recuperar cualquier delta rezagado sin importar variaciones de reloj o demoras de push.
                    # En sync periódico normal, usamos 15 minutos de holgura.
                    lookback_mins = 120 if bypass_global_check else 15
                    try:
                        clean_ts = max_local[:19]
                        dt = datetime.datetime.strptime(clean_ts, '%Y-%m-%d %H:%M:%S')
                        last_ts = (dt - datetime.timedelta(minutes=lookback_mins)).strftime('%Y-%m-%d %H:%M:%S')
                    except Exception:
                        last_ts = max_local

                query = _firestore_db.collection(table)
                if last_ts:
                    try:
                        from google.cloud.firestore_v1.base_query import FieldFilter
                        query = query.where(filter=FieldFilter('updated_at', '>', last_ts))
                    except Exception:
                        query = query.where('updated_at', '>', last_ts)

                docs = list(query.stream())
                max_remote_seen = max_local

                if table == 'categorias_gastos':
                    doc_items = [(doc.id or (doc.to_dict() or {}).get('uuid'), doc.to_dict() or {}) for doc in docs]
                    active_doc_items = [it for it in doc_items if int(it[1].get('is_deleted') or 0) != 1]
                    deleted_doc_items = [it for it in doc_items if int(it[1].get('is_deleted') or 0) == 1]
                    active_doc_items.sort(key=lambda x: (
                        0 if (x[1].get('padre_id') is None and not x[1].get('padre_nombre')) else 1,
                        str(x[1].get('updated_at') or '')
                    ))
                    for rec_uuid, data in active_doc_items:
                        if not rec_uuid:
                            continue
                        remote_updated = str(data.get('updated_at', ''))
                        if remote_updated and remote_updated > max_remote_seen:
                            max_remote_seen = remote_updated
                        if _merge_categoria_from_remote(cursor, data, rec_uuid, valid_cols):
                            total_pulled += 1
                    for rec_uuid, data in deleted_doc_items:
                        if not rec_uuid:
                            continue
                        remote_updated = str(data.get('updated_at', ''))
                        if remote_updated and remote_updated > max_remote_seen:
                            max_remote_seen = remote_updated
                        if _merge_categoria_from_remote(cursor, data, rec_uuid, valid_cols):
                            total_pulled += 1
                    if should_prune_cats and not last_ts:
                        total_pulled += _prune_obsolete_local_categories(cursor, active_doc_items)
                        if remote_cats_pruned_at:
                            cursor.execute('''
                                INSERT INTO configuraciones (clave, valor) VALUES ('last_categories_pruned_at', ?)
                                ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor
                            ''', (remote_cats_pruned_at,))
                elif table == 'proveedores':
                    doc_items = [(doc.id or (doc.to_dict() or {}).get('uuid'), doc.to_dict() or {}) for doc in docs]
                    doc_items.sort(key=lambda x: (
                        1 if not db_manager.is_generic_category(x[1].get('categoria')) else 0,
                        str(x[1].get('categoria_updated_at') or ''),
                        str(x[1].get('updated_at') or '')
                    ))
                    for rec_uuid, data in doc_items:
                        if not rec_uuid:
                            continue
                        remote_updated = str(data.get('updated_at', ''))
                        if remote_updated and remote_updated > max_remote_seen:
                            max_remote_seen = remote_updated
                        if _merge_proveedor_from_remote(cursor, data, rec_uuid, valid_cols, force_overwrite=tbl_force_full):
                            total_pulled += 1
                else:
                    for doc in docs:
                        data = doc.to_dict()
                        rec_uuid = doc.id or data.get('uuid')
                        if not rec_uuid:
                            continue

                        if table == 'arca_compras_csv' and db_manager.is_malformed_arca_row(data):
                            cursor.execute("DELETE FROM arca_compras_csv WHERE uuid = ?", (rec_uuid,))
                            continue

                        remote_updated = str(data.get('updated_at', ''))
                        if remote_updated and remote_updated > max_remote_seen:
                            max_remote_seen = remote_updated

                        cursor.execute(f"SELECT id, updated_at FROM {table} WHERE uuid = ?", (rec_uuid,))
                        local_row = cursor.fetchone()

                        if local_row:
                            local_updated = str(local_row['updated_at'] or '')
                            if (remote_updated and remote_updated > local_updated) or tbl_force_full:
                                set_cols = [k for k in data.keys() if k not in ('id', 'uuid') and k in valid_cols]
                                if set_cols:
                                    set_clause = ", ".join([f"{k} = ?" for k in set_cols])
                                    values = [data[k] for k in set_cols]
                                    values.extend([1, rec_uuid])
                                    cursor.execute(f"UPDATE {table} SET {set_clause}, sync_status = ? WHERE uuid = ?", values)
                                    total_pulled += 1
                        else:
                            existing_match = None
                            if table == 'arca_compras_csv' and data.get('nro_doc_emisor') and data.get('punto_venta') and data.get('nro_comprobante'):
                                cursor.execute(
                                    "SELECT id, updated_at FROM arca_compras_csv WHERE nro_doc_emisor = ? AND punto_venta = ? AND nro_comprobante = ?",
                                    (str(data['nro_doc_emisor']), str(data['punto_venta']), str(data['nro_comprobante']))
                                )
                                existing_match = cursor.fetchone()
                            elif table == 'reglas_fiscales_proveedores' and data.get('cuit'):
                                cursor.execute(
                                    "SELECT id, updated_at FROM reglas_fiscales_proveedores WHERE cuit = ?",
                                    (str(data['cuit']),)
                                )
                                existing_match = cursor.fetchone()

                            if existing_match:
                                loc_m_upd = str(existing_match['updated_at'] or '')
                                if (remote_updated and remote_updated > loc_m_upd) or tbl_force_full:
                                    set_cols = [k for k in data.keys() if k not in ('id', 'uuid') and k in valid_cols]
                                    if set_cols:
                                        set_clause = ", ".join([f"{k} = ?" for k in set_cols])
                                        values = [data[k] for k in set_cols]
                                        values.extend([rec_uuid, 1, existing_match['id']])
                                        cursor.execute(f"UPDATE {table} SET {set_clause}, uuid = ?, sync_status = ? WHERE id = ?", values)
                                        total_pulled += 1
                            else:
                                data['uuid'] = rec_uuid
                                data['sync_status'] = 1
                                keys = [k for k in data.keys() if k != 'id' and k in valid_cols]
                                cols_str = ", ".join(keys)
                                placeholders = ", ".join(["?"] * len(keys))
                                vals = [data[k] for k in keys]
                                try:
                                    cursor.execute(f"INSERT INTO {table} ({cols_str}) VALUES ({placeholders})", vals)
                                    total_pulled += 1
                                except Exception:
                                    pass

                cursor.execute('''
                    INSERT INTO configuraciones (clave, valor) VALUES (?, ?)
                    ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor
                ''', (f'last_pull_{table}', max_remote_seen if max_remote_seen else current_pull_time))
                conn.commit()
            except Exception as ex:
                err_str = str(ex)
                if 'Quota exceeded' in err_str or 'RESOURCE_EXHAUSTED' in err_str or '429' in err_str:
                    SYNC_STATUS["mode"] = "ERROR"
                    SYNC_STATUS["message"] = "Cuota de Firebase en proceso de actualización / propagación"
                print(f"[FirebaseSync] Error pull tabla {table}: {ex}", flush=True)

        state_val = remote_last_change if remote_last_change else current_pull_time
        cursor.execute('''
            INSERT INTO configuraciones (clave, valor) VALUES (?, ?)
            ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor
        ''', ('last_pulled_global_state', state_val))
        conn.commit()

        if total_pulled > 0 or bypass_global_check:
            SYNC_STATUS["last_remote_update"] = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S.%f')
            print(f"[FirebaseSync] Integrados {total_pulled} registros desde la nube a SQLite local.", flush=True)

        conn.commit()
        conn.close()
        return total_pulled
    finally:
        if not _already_locked:
            _sync_lock.release()

def check_initial_hydration():
    """
    Si la base SQLite local está vacía (común en Railway tras un nuevo despliegue sin volumen persistente),
    descarga inmediatamente todos los registros desde Firebase para que la pantalla no quede en blanco.
    """
    if not _firestore_db:
        return
    try:
        conn = db_manager.get_connection()
        cursor = conn.cursor()
        total_local = 0
        for t in ('arca_compras_csv', 'proveedores', 'recaudacion_diaria', 'gastos_fijos'):
            try:
                cursor.execute(f"SELECT COUNT(*) FROM {t}")
                total_local += cursor.fetchone()[0]
            except Exception:
                pass
        conn.close()

        if total_local == 0:
            print("[FirebaseSync] Base de datos local vacía (nuevo contenedor/despliegue). Hidratando registros desde Firebase...", flush=True)
            pull_remote_changes(force_full=True)
            print("[FirebaseSync] Hidratación inicial completada exitosamente.", flush=True)
    except Exception as e:
        print(f"[FirebaseSync] Error en hidratación inicial: {e}", flush=True)

def sync_cycle(force_pull=False, force_tables=None, _caller='auto'):
    """
    Un ciclo completo e inteligente de sincronización:
    - Push: Solo si existen registros locales pendientes (sync_status = 0) verificados en SQLite local.
    - Pull: Solo si se solicita expresamente (force_pull=True), si pasaron >= 30 min (heartbeat de seguridad con realtime activo),
            o si pasaron >= 2 min en caso de que el listener en tiempo real haya fallado (fallback).
    """
    global _last_routine_pull_ts
    if not _firestore_db:
        if not init_firebase():
            return
    if not _sync_lock.acquire(timeout=60):
        print("[FirebaseSync] Timeout esperando sync_lock en sync_cycle.", flush=True)
        return
    try:
        # 1. PUSH local changes: Solo si realmente hay datos pendientes en SQLite
        pushed = 0
        if has_pending_local_changes():
            pushed = push_local_changes(_already_locked=True)

        # 2. PULL remote changes:
        # Si force_pull=True (p.ej. botón manual en UI), se fuerza pull con bypass_global_check=True
        # En reposo nocturno o inactividad diurna con listener activo: 0 lecturas innecesarias.
        now = time.time()
        should_pull = force_pull
        if not should_pull:
            if not _listener_registered:
                # Fallback sin listener: polling cada 2 minutos
                if now - _last_routine_pull_ts >= 120:
                    should_pull = True
            else:
                # Listener en tiempo real activo: latido preventivo esporádico cada 30 minutos
                if now - _last_routine_pull_ts >= 1800:
                    should_pull = True

        pulled = 0
        if should_pull:
            bypass = force_pull
            pulled = pull_remote_changes(force_full=False, _already_locked=True, bypass_global_check=bypass, force_tables=force_tables)
            _last_routine_pull_ts = now
            # Si el pull detectó categorías protegidas que deben sanearse de vuelta en Firestore, subirlas inmediatamente
            if has_pending_local_changes():
                push_local_changes(_already_locked=True)

        SYNC_STATUS["last_sync"] = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        if SYNC_STATUS["mode"] == "ERROR" and "Cuota" in str(SYNC_STATUS.get("message", "")):
            SYNC_STATUS["mode"] = "ONLINE_SYNC"
            SYNC_STATUS["message"] = "Conectado a Firebase Cloud Sync Relay"
        return pulled
    except Exception as e:
        SYNC_STATUS["error"] = str(e)
        return 0
    finally:
        _sync_lock.release()

def _sync_worker_loop(interval=15):
    print(f"[FirebaseSync] Hilo de sincronización inteligente iniciado (Intervalo de sondeo local: {interval}s).", flush=True)
    if not _firestore_db:
        init_firebase()
    if _firestore_db:
        check_initial_hydration()

    while not _stop_event.is_set():
        if not _firestore_db:
            init_firebase()
        if _firestore_db:
            try:
                sync_cycle(force_pull=False)
            except Exception as e:
                print(f"[FirebaseSync] Error en ciclo de sincronización: {e}", flush=True)
        time.sleep(interval)

def start_sync_engine(interval=15):
    global _sync_thread
    init_firebase()
    if _sync_thread is None or not _sync_thread.is_alive():
        _stop_event.clear()
        _sync_thread = threading.Thread(target=_sync_worker_loop, args=(interval,), daemon=True)
        _sync_thread.start()

def get_sync_status():
    if not _firestore_db:
        init_firebase()

    conn = db_manager.get_connection()
    cursor = conn.cursor()
    total = 0
    pending = 0
    synced = 0
    for table in SYNC_TABLES:
        try:
            cursor.execute(f"SELECT COUNT(*), SUM(CASE WHEN sync_status = 1 THEN 1 ELSE 0 END) FROM {table}")
            t_cnt, s_cnt = cursor.fetchone()
            t_cnt = t_cnt or 0
            s_cnt = s_cnt or 0
            total += t_cnt
            synced += s_cnt
            pending += (t_cnt - s_cnt)
        except Exception:
            pass
    conn.close()

    percent = round((synced / total) * 100, 1) if total > 0 else 100.0

    SYNC_STATUS["total_count"] = total
    SYNC_STATUS["synced_count"] = synced
    SYNC_STATUS["pending_count"] = pending
    SYNC_STATUS["progress_percent"] = percent
    return SYNC_STATUS
