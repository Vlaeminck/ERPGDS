import sqlite3
import os
import json
import config

DB_PATH = os.path.join(config.REGISTROS_FOLDER, "control_interno.db")

def get_connection():
    conn = sqlite3.connect(DB_PATH, timeout=60.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=60000")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.row_factory = sqlite3.Row
    return conn

def init_db(seed_samples=False):
    conn = get_connection()
    cursor = conn.cursor()

    # Tabla 1: Recaudación Diaria & Conciliación POS (Maxirest vs Plataforma)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS recaudacion_diaria (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fecha TEXT UNIQUE,
        dia_nombre TEXT,
        efectivo_cub INTEGER DEFAULT 0,
        cubiertos INTEGER DEFAULT 0,
        nave_real REAL DEFAULT 0,
        nave_maxi REAL DEFAULT 0,
        diff_nave REAL DEFAULT 0,
        efectivo_real REAL DEFAULT 0,
        efectivo_maxi REAL DEFAULT 0,
        diff_efectivo REAL DEFAULT 0,
        py_real REAL DEFAULT 0,
        py_maxi REAL DEFAULT 0,
        diff_py REAL DEFAULT 0,
        mp_real REAL DEFAULT 0,
        mp_maxi REAL DEFAULT 0,
        diff_mp REAL DEFAULT 0,
        banco_real REAL DEFAULT 0,
        banco_maxi REAL DEFAULT 0,
        diff_banco REAL DEFAULT 0,
        total_diario REAL DEFAULT 0,
        diferencia_total REAL DEFAULT 0,
        proyeccion_recaudacion REAL DEFAULT 0,
        comentario TEXT DEFAULT '',
        diff_proyeccion REAL DEFAULT 0,
        lotes_json TEXT DEFAULT '',
        es_feriado INTEGER DEFAULT 0
    )
    ''')

    try:
        cursor.execute("ALTER TABLE recaudacion_diaria ADD COLUMN lotes_json TEXT DEFAULT ''")
    except Exception:
        pass

    try:
        cursor.execute("ALTER TABLE recaudacion_diaria ADD COLUMN es_feriado INTEGER DEFAULT 0")
    except Exception:
        pass

    # Tabla 2: Estacionamiento Diario
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS estacionamiento_diario (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fecha TEXT UNIQUE,
        dia_nombre TEXT,
        caja_ticketcontrol REAL DEFAULT 0,
        controlado_cash REAL DEFAULT 0,
        controlado_mp REAL DEFAULT 0,
        total REAL DEFAULT 0,
        diferencia REAL DEFAULT 0,
        comentario TEXT DEFAULT ''
    )
    ''')

    # Tabla 3: Gastos Operativos de Estacionamiento
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS estacionamiento_gastos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        concepto TEXT UNIQUE,
        monto REAL DEFAULT 0
    )
    ''')

    # Tabla 4: Caja Chica / Alivios Movimientos
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS caja_chica_movimientos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fecha TEXT,
        monto_retirado REAL DEFAULT 0,
        monto_ingresado REAL DEFAULT 0,
        motivo TEXT,
        responsable TEXT,
        categoria TEXT DEFAULT 'General'
    )
    ''')

    # Tabla 5: Arqueo Físico de Billetes
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS caja_chica_arqueo (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fecha TEXT UNIQUE,
        b_20000 INTEGER DEFAULT 0,
        b_10000 INTEGER DEFAULT 0,
        b_2000 INTEGER DEFAULT 0,
        b_1000 INTEGER DEFAULT 0,
        b_500 INTEGER DEFAULT 0,
        b_200 INTEGER DEFAULT 0,
        b_100 INTEGER DEFAULT 0,
        b_50 INTEGER DEFAULT 0,
        b_20 INTEGER DEFAULT 0,
        total_efectivo_contado REAL DEFAULT 0,
        diferencia_arqueo REAL DEFAULT 0
    )
    ''')

    # Tabla 6: Gastos Fijos (por mes organizacional)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS gastos_fijos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        concepto TEXT,
        monto_mensual REAL DEFAULT 0,
        mes TEXT DEFAULT ''
    )
    ''')
    # Migración: Agregar columna 'mes' y remover UNIQUE si existe
    try:
        cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='gastos_fijos'")
        schema_row = cursor.fetchone()
        if schema_row and 'UNIQUE' in schema_row[0].upper():
            # Migrar tabla para quitar el constraint UNIQUE
            cursor.execute("ALTER TABLE gastos_fijos RENAME TO gastos_fijos_old")
            cursor.execute('''
            CREATE TABLE gastos_fijos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                concepto TEXT,
                monto_mensual REAL DEFAULT 0,
                mes TEXT DEFAULT ''
            )
            ''')
            # Copiar datos. Verificamos si la tabla vieja tenía la columna mes
            cursor.execute("PRAGMA table_info(gastos_fijos_old)")
            cols = [r['name'] for r in cursor.fetchall()]
            if 'mes' in cols:
                cursor.execute("INSERT INTO gastos_fijos (id, concepto, monto_mensual, mes) SELECT id, concepto, monto_mensual, mes FROM gastos_fijos_old")
            else:
                cursor.execute("INSERT INTO gastos_fijos (id, concepto, monto_mensual, mes) SELECT id, concepto, monto_mensual, '' FROM gastos_fijos_old")
            cursor.execute("DROP TABLE gastos_fijos_old")
        else:
            # Solo intentar agregar la columna si no migramos
            cursor.execute("ALTER TABLE gastos_fijos ADD COLUMN mes TEXT DEFAULT ''")
    except Exception:
        pass  # Ya existe la columna o la migración ya se hizo

    # Tabla 8: Compras ARCA (del CSV de 'Mis Comprobantes Recibidos')
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS arca_compras_csv (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fecha_emision TEXT,
        punto_venta TEXT DEFAULT '',
        nro_doc_emisor TEXT DEFAULT '',
        denominacion_emisor TEXT DEFAULT '',
        total_iva REAL DEFAULT 0,
        imp_total REAL DEFAULT 0,
        mes TEXT DEFAULT '',
        estado TEXT DEFAULT 'Pendiente',
        factura_recibida INTEGER DEFAULT 0,
        metodo_pago TEXT DEFAULT '',
        fecha_pago TEXT DEFAULT '',
        cae TEXT DEFAULT '',
        nro_comprobante TEXT DEFAULT '',
        tipo_comprobante TEXT DEFAULT '',
        es_retroactiva INTEGER DEFAULT 0,
        fecha_importacion TEXT DEFAULT '',
        categoria_pago TEXT DEFAULT ''
    )
    ''')
    try:
        cursor.execute("ALTER TABLE arca_compras_csv ADD COLUMN cae TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE arca_compras_csv ADD COLUMN nro_comprobante TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE arca_compras_csv ADD COLUMN tipo_comprobante TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE arca_compras_csv ADD COLUMN es_retroactiva INTEGER DEFAULT 0")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE arca_compras_csv ADD COLUMN fecha_importacion TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE arca_compras_csv ADD COLUMN categoria_pago TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE arca_compras_csv ADD COLUMN pagos_detalle_json TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE arca_compras_csv ADD COLUMN monto_aplicado REAL DEFAULT 0")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE arca_compras_csv ADD COLUMN nc_monto_aplicado REAL DEFAULT 0")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE arca_compras_csv ADD COLUMN motivo_descarte TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE arca_compras_csv ADD COLUMN fecha_acreditacion TEXT DEFAULT ''")
    except Exception:
        pass
    # Columnas fiscales detalladas de ARCA (Mis Comprobantes Recibidos) y desglose manual de Otros Tributos
    for _col_def in (
        "neto_grav_0 REAL DEFAULT 0",
        "neto_grav_2_5 REAL DEFAULT 0",
        "iva_2_5 REAL DEFAULT 0",
        "neto_grav_5 REAL DEFAULT 0",
        "iva_5 REAL DEFAULT 0",
        "neto_grav_10_5 REAL DEFAULT 0",
        "iva_10_5 REAL DEFAULT 0",
        "neto_grav_21 REAL DEFAULT 0",
        "iva_21 REAL DEFAULT 0",
        "neto_grav_27 REAL DEFAULT 0",
        "iva_27 REAL DEFAULT 0",
        "neto_gravado_total REAL DEFAULT 0",
        "neto_no_gravado REAL DEFAULT 0",
        "op_exentas REAL DEFAULT 0",
        "otros_tributos REAL DEFAULT 0",
        "moneda TEXT DEFAULT '$'",
        "tipo_cambio REAL DEFAULT 1",
        "fiscal_detalle_cargado INTEGER DEFAULT 0",
        "otros_tributos_detalle_json TEXT DEFAULT ''",
    ):
        try:
            cursor.execute(f"ALTER TABLE arca_compras_csv ADD COLUMN {_col_def}")
        except Exception:
            pass

    # Deduplicación automática de comprobantes ARCA
    try:
        cursor.execute('''
            DELETE FROM arca_compras_csv 
            WHERE id NOT IN (
                SELECT MIN(id) 
                FROM arca_compras_csv 
                WHERE uuid IS NOT NULL AND uuid != ''
                GROUP BY uuid
            ) AND (uuid IS NOT NULL AND uuid != '')
        ''')
    except Exception:
        pass
    try:
        cursor.execute('''
            DELETE FROM arca_compras_csv 
            WHERE id NOT IN (
                SELECT MIN(id) 
                FROM arca_compras_csv 
                GROUP BY nro_doc_emisor, punto_venta, nro_comprobante, tipo_comprobante
            )
        ''')
    except Exception:
        pass

    # Tabla 8.1: Snapshots de Compras ARCA (previos a cargas/actualizaciones)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS arca_compras_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT,
        origen TEXT DEFAULT 'Refrescar CSV',
        total_compras_pre INTEGER DEFAULT 0,
        max_fechas_mes_json TEXT DEFAULT '{}',
        max_fechas_proveedor_json TEXT DEFAULT '{}'
    )
    ''')

    # Tabla 7: Cuentas por Pagar (Proveedores)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS proveedores_cuentas_pagar (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        proveedor_nombre TEXT,
        factura_numero TEXT,
        fecha TEXT,
        monto_total REAL DEFAULT 0,
        estado TEXT DEFAULT 'Pendiente',
        monto_pagado REAL DEFAULT 0,
        fecha_pago TEXT DEFAULT '',
        medio_pago TEXT DEFAULT '',
        categoria_pago TEXT DEFAULT ''
    )
    ''')
    try:
        cursor.execute("ALTER TABLE proveedores_cuentas_pagar ADD COLUMN categoria_pago TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE proveedores_cuentas_pagar ADD COLUMN fecha_acreditacion TEXT DEFAULT ''")
    except Exception:
        pass

    
    # Tabla 9: Configuraciones del Sistema (Clave - Valor)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS configuraciones (
        clave TEXT PRIMARY KEY,
        valor TEXT
    )
    ''')

    # Tabla 10: Proveedores Registrados
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS proveedores (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nombre TEXT UNIQUE,
        cuit TEXT DEFAULT '',
        categoria TEXT DEFAULT 'General',
        keywords TEXT DEFAULT '[]',
        detalles TEXT DEFAULT '{}',
        alias TEXT DEFAULT '',
        subcategoria TEXT DEFAULT '',
        sucursal TEXT DEFAULT '',
        sucursal_updated_at TEXT DEFAULT '',
        es_contrafactura INTEGER DEFAULT 0,
        contrafactura_updated_at TEXT DEFAULT '',
        is_deleted INTEGER DEFAULT 0
    )
    ''')
    try:
        cursor.execute("ALTER TABLE proveedores ADD COLUMN alias TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE proveedores ADD COLUMN subcategoria TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE proveedores ADD COLUMN is_deleted INTEGER DEFAULT 0")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE proveedores ADD COLUMN categoria_updated_at TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE proveedores ADD COLUMN sucursal TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE proveedores ADD COLUMN sucursal_updated_at TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE proveedores ADD COLUMN es_contrafactura INTEGER DEFAULT 0")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE proveedores ADD COLUMN contrafactura_updated_at TEXT DEFAULT ''")
    except Exception:
        pass

    # Tabla 11: Facturas Procesadas
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS facturas_procesadas (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year TEXT DEFAULT '',
        month TEXT DEFAULT '',
        supplier TEXT DEFAULT '',
        filename TEXT DEFAULT '',
        filepath TEXT DEFAULT '',
        total REAL DEFAULT 0,
        cuit TEXT DEFAULT '',
        cae TEXT DEFAULT '',
        fecha TEXT DEFAULT '',
        fecha_procesado TEXT DEFAULT ''
    )
    ''')
    for _fp_col in (
        "arca_match INTEGER DEFAULT 0",
        "arca_id INTEGER DEFAULT NULL",
        "match_date TEXT DEFAULT ''",
        "match_metodo TEXT DEFAULT ''",
        "fiscal_ocr_json TEXT DEFAULT ''",
    ):
        try:
            cursor.execute(f"ALTER TABLE facturas_procesadas ADD COLUMN {_fp_col}")
        except Exception:
            pass

    # Tabla 12: Retiros Directos de Recaudación / Estacionamiento
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS retiros_recaudacion (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fecha TEXT,
        monto REAL DEFAULT 0,
        medio_pago TEXT DEFAULT 'Efectivo',
        motivo TEXT DEFAULT '',
        responsable TEXT DEFAULT '',
        comentario TEXT DEFAULT '',
        origen TEXT DEFAULT 'Recaudación'
    )
    ''')

    # Tabla 13: Categorías y Subcategorías de Gastos (Rubros)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS categorias_gastos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nombre TEXT NOT NULL,
        padre_id INTEGER DEFAULT NULL,
        padre_nombre TEXT DEFAULT '',
        icono TEXT DEFAULT 'fa-tag',
        color TEXT DEFAULT '#3b82f6',
        uuid TEXT UNIQUE,
        updated_at TEXT,
        sync_status INTEGER DEFAULT 0,
        is_deleted INTEGER DEFAULT 0
    )
    ''')
    try:
        cursor.execute("ALTER TABLE categorias_gastos ADD COLUMN padre_nombre TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE categorias_gastos ADD COLUMN is_deleted INTEGER DEFAULT 0")
    except Exception:
        pass
    try:
        cursor.execute("SELECT COUNT(*) FROM categorias_gastos WHERE COALESCE(is_deleted, 0) = 0")
        if cursor.fetchone()[0] == 0:
            import datetime as dt_mod
            now_iso = dt_mod.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            default_cats = [
                ("Carnes", None, "fa-drumstick-bite", "#ef4444"),
                ("Verdulería", None, "fa-carrot", "#10b981"),
                ("Limpieza", None, "fa-pump-soap", "#06b6d4"),
                ("Descartables", None, "fa-box-open", "#8b5cf6"),
                ("Bebidas", None, "fa-wine-bottle", "#ec4899"),
                ("Lácteos", None, "fa-cheese", "#f59e0b"),
                ("Panadería", None, "fa-bread-slice", "#d97706"),
                ("Servicios", None, "fa-wrench", "#6366f1"),
                ("Impuestos", None, "fa-landmark", "#64748b"),
                ("General", None, "fa-tags", "#94a3b8")
            ]
            for cat_nom, p_id, icon, clr in default_cats:
                det_uuid = get_deterministic_category_uuid(cat_nom, None)
                cursor.execute('''
                    INSERT OR IGNORE INTO categorias_gastos (nombre, padre_id, padre_nombre, icono, color, uuid, updated_at, sync_status, is_deleted)
                    VALUES (?, ?, '', ?, ?, ?, ?, 0, 0)
                ''', (cat_nom, p_id, icon, clr, det_uuid, now_iso))
    except Exception as e:
        print(f"[db_manager] Error inicializando categorias_gastos: {e}")

    # Tabla 14: Pagos No Registrados (Gastos no facturados / en negro fuera de circuito ARCA)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS pagos_no_registrados (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fecha TEXT NOT NULL,
        proveedor TEXT NOT NULL,
        monto REAL DEFAULT 0,
        motivo TEXT DEFAULT '',
        categoria TEXT DEFAULT '',
        metodo_pago TEXT DEFAULT 'Efectivo',
        uuid TEXT UNIQUE,
        updated_at TEXT,
        sync_status INTEGER DEFAULT 0
    )
    ''')

    # Migración de columnas de pagos_no_registrados si no existen
    cursor.execute("PRAGMA table_info(pagos_no_registrados)")
    pnr_cols = [r[1] for r in cursor.fetchall()]
    if 'subcategoria' not in pnr_cols:
        try: cursor.execute("ALTER TABLE pagos_no_registrados ADD COLUMN subcategoria TEXT DEFAULT ''")
        except Exception: pass
    if 'sucursal' not in pnr_cols:
        try: cursor.execute("ALTER TABLE pagos_no_registrados ADD COLUMN sucursal TEXT DEFAULT ''")
        except Exception: pass

    # Migración de columna origen si no existe
    cursor.execute("PRAGMA table_info(retiros_recaudacion)")
    cols = [r[1] for r in cursor.fetchall()]
    if 'origen' not in cols:
        cursor.execute("ALTER TABLE retiros_recaudacion ADD COLUMN origen TEXT DEFAULT 'Recaudación'")

    # Tabla 15: Reglas Fiscales por CUIT Proveedor (Nivel 2 - Otros Tributos: Percepciones vs Costo)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS reglas_fiscales_proveedores (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cuit TEXT UNIQUE NOT NULL,
        proveedor_nombre TEXT DEFAULT '',
        reglas_json TEXT DEFAULT '[]',
        notas TEXT DEFAULT '',
        uuid TEXT UNIQUE,
        updated_at TEXT DEFAULT '',
        sync_status INTEGER DEFAULT 0,
        is_deleted INTEGER DEFAULT 0
    )
    ''')

    # Migración de columnas de Sincronización Nube (Firebase Sync Relay)
    sync_tables = [
        'recaudacion_diaria', 'estacionamiento_diario', 'estacionamiento_gastos',
        'caja_chica_movimientos', 'caja_chica_arqueo', 'gastos_fijos',
        'proveedores_cuentas_pagar', 'arca_compras_csv', 'proveedores',
        'facturas_procesadas', 'retiros_recaudacion', 'categorias_gastos',
        'pagos_no_registrados', 'reglas_fiscales_proveedores'
    ]
    import uuid as uuid_mod
    import datetime as dt_mod

    for table in sync_tables:
        cursor.execute(f"PRAGMA table_info({table})")
        cols = [r[1] for r in cursor.fetchall()]
        if 'uuid' not in cols:
            try: cursor.execute(f"ALTER TABLE {table} ADD COLUMN uuid TEXT DEFAULT ''")
            except Exception: pass
        if 'updated_at' not in cols:
            try: cursor.execute(f"ALTER TABLE {table} ADD COLUMN updated_at TEXT DEFAULT ''")
            except Exception: pass
        if 'sync_status' not in cols:
            try: cursor.execute(f"ALTER TABLE {table} ADD COLUMN sync_status INTEGER DEFAULT 0")
            except Exception: pass
        if 'is_deleted' not in cols:
            try: cursor.execute(f"ALTER TABLE {table} ADD COLUMN is_deleted INTEGER DEFAULT 0")
            except Exception: pass

        # Asignar UUID y updated_at a registros existentes que tengan uuid vacío
        cursor.execute(f"SELECT id FROM {table} WHERE uuid IS NULL OR uuid = ''")
        rows_to_update = cursor.fetchall()
        for r in rows_to_update:
            u_id = uuid_mod.uuid4().hex
            now_iso = dt_mod.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            cursor.execute(f"UPDATE {table} SET uuid = ?, updated_at = ? WHERE id = ?", (u_id, now_iso, r[0]))

    conn.commit()
    conn.close()
    try:
        cleanup_and_repair_categories_and_suppliers()
    except Exception as e:
        print(f"[db_manager] Error en cleanup_and_repair: {e}")

    try:
        malformed_res = cleanup_malformed_arca_rows()
        if malformed_res and malformed_res.get("deleted", 0) > 0:
            print(f"[db_manager] Saneadas {malformed_res['deleted']} fila(s) CSV malformada(s) en arca_compras_csv.")
    except Exception as e:
        print(f"[db_manager] Error en cleanup_malformed_arca_rows: {e}")

    try:
        auto_res = auto_cancelar_anulaciones_arca()
        if auto_res and auto_res.get("anulaciones", 0) > 0:
            print(f"[db_manager] Auto-cancelación 1:1 detectó {auto_res['anulaciones']} par(es) FC <-> NC en estado 'Anulada'.")
    except Exception as e:
        print(f"[db_manager] Error en auto_cancelar_anulaciones_arca: {e}")

    if seed_samples:
        seed_initial_data()

def seed_initial_data():
    conn = get_connection()
    cursor = conn.cursor()

    # Seed Gastos Fijos si no existen registros para el mes actual
    now_mes = __import__('datetime').datetime.now().strftime('%Y-%m')
    cursor.execute("SELECT COUNT(*) FROM gastos_fijos WHERE mes = ?", (now_mes,))
    if cursor.fetchone()[0] == 0:
        # Verificar si hay datos de meses anteriores para copiar
        cursor.execute("SELECT concepto, monto_mensual FROM gastos_fijos ORDER BY id DESC")
        existing = cursor.fetchall()
        if existing:
            # Copiar del mes más reciente
            seen = set()
            for row in existing:
                if row[0] not in seen:
                    cursor.execute(
                        "INSERT INTO gastos_fijos (concepto, monto_mensual, mes) VALUES (?, ?, ?)",
                        (row[0], row[1], now_mes)
                    )
                    seen.add(row[0])
        else:
            # Seed inicial con valores por defecto
            gf_defaults = [
                ("Alquiler", 2330700, now_mes),
                ("Ramon", 743600, now_mes),
                ("Monotributo", 70000, now_mes),
                ("Electricidad", 50000, now_mes),
                ("Tomi Salgado", 480000, now_mes),
                ("Arba", 294135, now_mes),
                ("Municipal", 68412, now_mes),
            ]
            cursor.executemany(
                "INSERT INTO gastos_fijos (concepto, monto_mensual, mes) VALUES (?, ?, ?)",
                gf_defaults
            )

    # Seed Estacionamiento Diario sample data (from image 2) if empty
    cursor.execute("SELECT COUNT(*) FROM estacionamiento_diario")
    if cursor.fetchone()[0] == 0:
        est_data = [
            ('2026-07-01', 'miércoles', 142500, 67500, 75000, 142500, 0, 'Sin diferencias'),
            ('2026-07-02', 'jueves', 225000, 76000, 150000, 226000, 1000, 'Diferencia en positivo'),
            ('2026-07-03', 'viernes', 215000, 85000, 130000, 215000, 0, 'Sin diferencias'),
            ('2026-07-04', 'sábado', 252500, 77500, 175000, 252500, 0, 'Sin diferencias'),
            ('2026-07-05', 'domingo', 192000, 67500, 125000, 192500, 500, 'Diferencia en positivo'),
            ('2026-07-06', 'lunes', 145000, 75000, 70000, 145000, 0, 'Sin diferencias'),
            ('2026-07-07', 'martes', 30000, 25000, 5000, 30000, 0, 'Sin diferencias'),
            ('2026-07-08', 'miércoles', 400000, 183000, 217500, 400500, 500, 'Diferencia en positivo'),
            ('2026-07-09', 'jueves', 277500, 193500, 80000, 273500, -4000, 'Diferencia en efectivo. Ticket cliente'),
            ('2026-07-10', 'viernes', 245000, 27500, 107500, 255000, 10000, 'Diferencias. Retiro antes del cierre'),
            ('2026-07-11', 'sábado', 132500, 81000, 50000, 131000, -1500, 'Diferencias. Retiro de caja'),
            ('2026-07-12', 'domingo', 120000, 65000, 55000, 120000, 0, 'Sin diferencias'),
            ('2026-07-13', 'lunes', 47500, 12500, 37500, 50000, 25000, 'Diferencia en positivo'),
            ('2026-07-14', 'martes', 160000, 63000, 97500, 160500, 500, 'Diferencia en positivo'),
            ('2026-07-15', 'miércoles', 42500, 20000, 22500, 42500, 0, 'Sin diferencias'),
            ('2026-07-16', 'jueves', 170000, 100500, 70000, 170500, 500, 'Diferencia en positivo'),
            ('2026-07-17', 'viernes', 155000, 62500, 92500, 155000, 0, 'Sin diferencias'),
            ('2026-07-18', 'sábado', 170000, 92500, 77500, 170000, 0, 'Sin diferencias'),
            ('2026-07-19', 'domingo', 17500, 7500, 10000, 17500, 0, 'Sin diferencias'),
            ('2026-07-20', 'lunes', 262500, 87500, 175000, 262500, 0, 'Sin diferencias'),
            ('2026-07-21', 'martes', 255000, 175000, 80000, 255000, 0, 'Sin diferencias'),
            ('2026-07-22', 'miércoles', 225000, 127500, 102500, 230000, 5000, 'Diferencia en positivo'),
            ('2026-07-23', 'jueves', 262500, 144500, 122500, 267000, 4500, 'Diferencia en positivo'),
            ('2026-07-24', 'viernes', 120000, 40000, 80000, 120000, 0, 'Sin diferencias'),
            ('2026-07-25', 'sábado', 330000, 127500, 202500, 330000, 0, 'Sin diferencias'),
            ('2026-07-26', 'domingo', 155000, 60000, 85000, 145000, -10000, 'Diferencia en mercado pago'),
            ('2026-07-27', 'lunes', 157500, 47500, 110000, 157500, 0, 'Sin diferencias')
        ]
        cursor.executemany('''
            INSERT INTO estacionamiento_diario (fecha, dia_nombre, caja_ticketcontrol, controlado_cash, controlado_mp, total, diferencia, comentario)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', est_data)

    # Seed Caja Chica / Alivios Movimientos sample data (from image 4) if empty
    cursor.execute("SELECT COUNT(*) FROM caja_chica_movimientos")
    if cursor.fetchone()[0] == 0:
        movs = [
            ('2026-07-01', 100500, 100500, 'Diferencia encontrada 22-07', 'Tomás', 'Ajuste'),
            ('2026-07-02', 0, 67500, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-02', 30000, 0, 'Retiro para completar sueldo de Tomás Salgado', 'Tomás', 'Sueldos'),
            ('2026-07-02', 6800, 0, 'Pago Uber de capsulas', 'Tomás', 'Operativo'),
            ('2026-07-03', 0, 76000, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-06', 0, 85000, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-06', 0, 77500, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-06', 0, 67500, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-07', 336700, 0, 'Retiro Euge', 'Tomás', 'Retiro'),
            ('2026-07-07', 0, 75000, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-08', 0, 25000, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-08', 90000, 0, 'Retiro Euge', 'Tomás', 'Retiro'),
            ('2026-07-09', 0, 183000, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-10', 0, 193500, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-13', 0, 27500, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-13', 0, 81000, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-13', 0, 65000, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-13', 81000, 0, 'Retiro Euge', 'Tomás', 'Retiro'),
            ('2026-07-14', 0, 12500, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-14', 0, 63000, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-15', 15000, 0, 'Compra libreria', 'Tomás', 'Operativo'),
            ('2026-07-16', 0, 20000, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-16', 366000, 0, 'Correcion (Retiro de efectivo, pago Tomi Salgado, otros)', 'Tomás', 'Ajuste'),
            ('2026-07-20', 0, 62500, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-20', 0, 92500, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-20', 0, 7500, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-21', 0, 87500, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-22', 0, 175000, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-23', 0, 127500, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-24', 2900, 0, 'Cambio para salon', 'Tomás', 'Operativo'),
            ('2026-07-24', 0, 144500, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-24', 36000, 0, 'Compra de flores Stella', 'Tomás', 'Operativo'),
            ('2026-07-27', 0, 40000, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-27', 0, 127500, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-27', 0, 60000, 'Ingreso estacionamiento', 'Tomás', 'Estacionamiento'),
            ('2026-07-28', 319500, 0, 'Pago pachulo', 'Tomás', 'Operativo')
        ]
        cursor.executemany('''
            INSERT INTO caja_chica_movimientos (fecha, monto_retirado, monto_ingresado, motivo, responsable, categoria)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', movs)

    # Seed Recaudación Diaria sample data (from image 1) if empty
    cursor.execute("SELECT COUNT(*) FROM recaudacion_diaria")
    if cursor.fetchone()[0] == 0:
        rec_data = [
            ('2026-07-01', 'miércoles', 390000, 146, 2201400, 2201400, 0, 1372600, 1372530, -70, 342797, 347000, 4203, 6900, 6900, 0, 0, 0, 0, 3923697, 4133, 3294285, '', 629412),
            ('2026-07-02', 'jueves', 230000, 134, 2634699, 2634599, -100, 899000, 898141, -859, 331012, 333600, 2588, 186000, 186000, 0, 205000, 205000, 0, 4255711, 1629, 3240406, '', 1015305),
            ('2026-07-03', 'viernes', 440000, 170, 3523400, 3615390, 91990, 1598300, 1771945, 173645, 373111, 373800, 689, 128000, 128000, 0, 211500, 211500, 0, 5834311, 266324, 4124291, '', 1710020),
            ('2026-07-04', 'sábado', 312600, 232, 3399090, 3399090, 0, 2543700, 2635700, 92000, 389693, 394400, 4707, 228000, 228000, 0, 0, 0, 0, 6560483, 96707, 6255109, '', 305374),
            ('2026-07-05', 'domingo', 270000, 152, 2699400, 2699400, 0, 1944300, 1943555, -745, 180161, 171820, -8341, 225000, 225000, 0, 0, 0, 0, 5048861, -9086, 6228747, '', -1179886),
            ('2026-07-06', 'lunes', 329000, 106, 1483500, 1483500, 0, 880000, 878710, -1290, 447261, 449400, 2139, 0, 0, 0, 93000, 0, -93000, 2810761, -92151, 2349907, '', 460854),
            ('2026-07-07', 'martes', 300000, 48, 884200, 884260, 60, 571300, 816230, 244930, 261526, 264200, 2674, 21000, 61000, 40000, 132000, 132000, 0, 1870026, 207664, 2794800, '', -924774),
            ('2026-07-08', 'miércoles', 1598300, 120, 1739300, 1739300, 0, 363000, 1133025, 770025, 181971, 183200, 1229, 30000, 30000, 0, 0, 0, 0, 2314271, 771254, 3046226, '', -731955)
        ]
        cursor.executemany('''
            INSERT INTO recaudacion_diaria (
                fecha, dia_nombre, efectivo_cub, cubiertos,
                nave_real, nave_maxi, diff_nave,
                efectivo_real, efectivo_maxi, diff_efectivo,
                py_real, py_maxi, diff_py,
                mp_real, mp_maxi, diff_mp,
                banco_real, banco_maxi, diff_banco,
                total_diario, diferencia_total, proyeccion_recaudacion, comentario, diff_proyeccion
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', rec_data)

    
    # Seed Proveedores desde suppliers.json si la tabla está vacía
    cursor.execute("SELECT COUNT(*) FROM proveedores")
    if cursor.fetchone()[0] == 0:
        suppliers_file = os.path.join(config.BASE_DIR, "suppliers.json")
        if os.path.exists(suppliers_file):
            try:
                import json
                with open(suppliers_file, 'r', encoding='utf-8') as sf:
                    s_data = json.load(sf)
                    for s_name, s_info in s_data.items():
                        kw = s_info.get('keywords', [])
                        cuit = ''
                        for k in kw:
                            if len(k.replace('-', '')) == 11 and k.replace('-', '').isdigit():
                                cuit = k
                                break
                        det = {k: v for k, v in s_info.items() if k != 'keywords'}
                        cursor.execute(
                            "INSERT OR IGNORE INTO proveedores (nombre, cuit, keywords, detalles) VALUES (?, ?, ?, ?)",
                            (s_name, cuit, json.dumps(kw), json.dumps(det))
                        )
            except Exception as ex:
                print(f"Error al migrar suppliers.json a la BD: {ex}")

    # Seed Configuraciones iniciales desde archivos si existen
    try:
        api_key_path = os.path.join(config.BASE_DIR, 'api_key.txt')
        if os.path.exists(api_key_path):
            with open(api_key_path, 'r', encoding='utf-8') as f:
                val = f.read().strip()
                if val: cursor.execute("INSERT OR IGNORE INTO configuraciones (clave, valor) VALUES ('gemini_api_key', ?)", (val,))
        
        cuit_path = os.path.join(config.BASE_DIR, 'cuit.txt')
        if os.path.exists(cuit_path):
            with open(cuit_path, 'r', encoding='utf-8') as f:
                val = f.read().strip()
                if val: cursor.execute("INSERT OR IGNORE INTO configuraciones (clave, valor) VALUES ('empresa_cuit', ?)", (val,))

        arca_path = os.path.join(config.BASE_DIR, 'arca_credentials.json')
        if os.path.exists(arca_path):
            with open(arca_path, 'r', encoding='utf-8') as f:
                val = f.read().strip()
                if val: cursor.execute("INSERT OR IGNORE INTO configuraciones (clave, valor) VALUES ('arca_credentials_json', ?)", (val,))
    except Exception as ex:
        print(f"Error al migrar configuraciones a la BD: {ex}")

    conn.commit()
    conn.close()

if __name__ == '__main__':
    init_db()
    print("Base de datos inicializada correctamente.")


# --- Helper Functions for Configuraciones, Proveedores, Facturas ---

def get_config(clave, default=None):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT valor FROM configuraciones WHERE clave = ?", (clave,))
    row = cursor.fetchone()
    conn.close()
    return row['valor'] if row else default

def set_config(clave, valor):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO configuraciones (clave, valor) VALUES (?, ?)
        ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor
    ''', (clave, str(valor)))
    conn.commit()
    conn.close()

def get_all_suppliers_dict():
    import json
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT nombre, cuit, categoria, keywords, detalles FROM proveedores")
    rows = cursor.fetchall()
    conn.close()
    
    result = {}
    for r in rows:
        kw = json.loads(r['keywords']) if r['keywords'] else []
        det = json.loads(r['detalles']) if r['detalles'] else {}
        det['keywords'] = kw
        if r['cuit']: det['cuit'] = r['cuit']
        if r['categoria']: det['categoria'] = r['categoria']
        result[r['nombre']] = det
    return result

def get_deterministic_supplier_uuid(nombre):
    """Genera un UUID determinista para un proveedor basado en su nombre normalizado."""
    import hashlib
    return hashlib.md5(f"prov:{str(nombre).strip().lower()}".encode()).hexdigest()

def get_deterministic_category_uuid(nombre, padre_nombre=None):
    """Genera un UUID determinista para una categoría o subcategoría."""
    import hashlib
    nom = str(nombre).strip().lower()
    if padre_nombre:
        p_nom = str(padre_nombre).strip().lower()
        return hashlib.md5(f"subcat:{p_nom}:{nom}".encode()).hexdigest()
    return hashlib.md5(f"cat:{nom}".encode()).hexdigest()

def get_suppliers_alias_map():
    """Retorna un diccionario {clave_coincidencia: alias} con los alias configurados."""
    import json
    conn = get_connection()
    cursor = conn.cursor()
    alias_map = {}
    try:
        cursor.execute("SELECT nombre, alias, cuit, keywords FROM proveedores WHERE alias IS NOT NULL AND TRIM(alias) != ''")
        for r in cursor.fetchall():
            al = r['alias'].strip()
            nom = r['nombre'].strip()
            alias_map[nom] = al
            alias_map[nom.upper()] = al
            alias_map[nom.lower()] = al
            if r['cuit']:
                alias_map[r['cuit'].strip()] = al
            if r['keywords']:
                try:
                    kws = json.loads(r['keywords'])
                    for kw in kws:
                        if kw:
                            alias_map[str(kw).strip().upper()] = al
                            alias_map[str(kw).strip().lower()] = al
                except Exception:
                    pass
    except Exception:
        pass
    conn.close()
    return alias_map

GENERIC_CATEGORIES = {'', 'general', 'sin rubro', 'sin asignar', 'sin categorizar', 'ninguna', 'none'}

SUBCAT_PARENT_MAP = {
    'vacuno': 'Carnes',
    'pescados': 'Carnes',
    'fiambres': 'Carnes',
    'alcohol': 'Bebidas',
    'gaseosa': 'Bebidas',
    'azucar': 'Almacén',
    'mantenimiento': 'Servicios',
    'operativo': 'Servicios',
    'lavadero': 'Servicios',
    'seguros': 'Servicios',
    'fumigacion': 'Servicios',
    'leche': 'Lácteos',
    'quesos': 'Lácteos',
    'helado': 'Lácteos',
}

LEGACY_PADRE_ID_MAP = {
    1: 'Carnes',
    2: 'Verdulería',
    3: 'Limpieza',
    4: 'Descartables',
    5: 'Bebidas',
    6: 'Lácteos',
    7: 'Panadería',
    8: 'Servicios',
    9: 'Impuestos',
    10: 'General',
    30: 'Lácteos',
    32: 'Carnes',
    36: 'Servicios',
    37: 'Bebidas',
    43: 'Almacén',
}

def _strip_accents_lower(text):
    import unicodedata
    s = str(text or '').strip().lower()
    return ''.join(ch for ch in unicodedata.normalize('NFKD', s) if not unicodedata.combining(ch))

def is_generic_category(cat):
    """Retorna True si la categoría está vacía o es un valor genérico ('General', 'Sin Rubro', etc.)."""
    return str(cat or '').strip().lower() in GENERIC_CATEGORIES

def normalize_category_name(cursor, raw_cat):
    """Normaliza una categoría al nombre canónico en categorias_gastos (o 'General' si es genérica)."""
    cleaned = str(raw_cat or '').strip()
    if is_generic_category(cleaned):
        return 'General'
    try:
        cursor.execute(
            "SELECT nombre FROM categorias_gastos WHERE padre_id IS NULL AND COALESCE(is_deleted, 0) = 0 AND LOWER(TRIM(nombre)) = ? LIMIT 1",
            (cleaned.lower(),)
        )
        row = cursor.fetchone()
        if row and row['nombre']:
            return row['nombre'].strip()
    except Exception:
        pass
    return cleaned

def infer_parent_category(cursor, subcategoria):
    """Infiere la categoría principal a partir de una subcategoría usando categorias_gastos y mapa canónico."""
    sub_clean = str(subcategoria or '').strip()
    if not sub_clean or sub_clean.lower() in ('sin subcategoría', 'sin subcategoria', 'ninguna', '-'):
        return ''
    sub_l = sub_clean.lower()
    sub_norm = _strip_accents_lower(sub_clean)

    # 1. Buscar en categorias_gastos por padre_nombre (portable) o JOIN por padre_id
    try:
        cursor.execute("""
            SELECT COALESCE(NULLIF(TRIM(s.padre_nombre), ''), p.nombre) as padre_resuelto
            FROM categorias_gastos s
            LEFT JOIN categorias_gastos p ON s.padre_id = p.id AND COALESCE(p.is_deleted, 0) = 0
            WHERE COALESCE(s.is_deleted, 0) = 0
              AND LOWER(TRIM(s.nombre)) = ?
              AND (s.padre_id IS NOT NULL OR (s.padre_nombre IS NOT NULL AND TRIM(s.padre_nombre) != ''))
            ORDER BY CASE WHEN NULLIF(TRIM(s.padre_nombre), '') IS NOT NULL THEN 0 ELSE 1 END
            LIMIT 1
        """, (sub_l,))
        row = cursor.fetchone()
        if row and row['padre_resuelto'] and not is_generic_category(row['padre_resuelto']):
            return normalize_category_name(cursor, row['padre_resuelto'])
    except Exception:
        pass

    # 2. Fallback al mapa canónico insensible a acentos
    if sub_norm in SUBCAT_PARENT_MAP:
        return normalize_category_name(cursor, SUBCAT_PARENT_MAP[sub_norm])

    return ''

VALID_SUCURSALES = ('Leloir', 'Pinamar')

def normalize_sucursal(raw_sucursal):
    """Normaliza una sucursal válida ('Leloir' o 'Pinamar'); retorna '' para sin asignar o valores inválidos."""
    s = str(raw_sucursal or '').strip()
    sl = s.lower()
    if sl == 'pinamar':
        return 'Pinamar'
    if sl == 'leloir':
        return 'Leloir'
    return ''

def build_arca_sucursal_filter_sql(sucursal, table_alias='c'):
    """
    Construye la cláusula WHERE y parámetros para filtrar compras ARCA por sucursal efectiva:
    - Si la factura ya tiene categoria_pago ('Pinamar' o 'Leloir'), usa esa sede.
    - Si categoria_pago está vacío (pendiente o sin imputar), usa la sucursal asignada al proveedor.
    - Si categoria_pago es 'Socios', no coincide con Pinamar ni Leloir.
    Retorna (clause_sql, params_list).
    """
    suc = normalize_sucursal(sucursal)
    if not suc:
        return "", []
    a = table_alias
    prov_subq = (
        f"COALESCE((SELECT p_suc.sucursal FROM proveedores p_suc "
        f"WHERE p_suc.is_deleted = 0 AND ("
        f"({a}.nro_doc_emisor IS NOT NULL AND {a}.nro_doc_emisor != '' "
        f"AND REPLACE(REPLACE(COALESCE(p_suc.cuit, ''), '-', ''), ' ', '') = REPLACE(REPLACE({a}.nro_doc_emisor, '-', ''), ' ', '')) "
        f"OR (LOWER(TRIM({a}.denominacion_emisor)) = LOWER(TRIM(p_suc.nombre)))"
        f") ORDER BY CASE WHEN TRIM(COALESCE(p_suc.sucursal, '')) != '' THEN 0 ELSE 1 END ASC, p_suc.id ASC LIMIT 1), '')"
    )
    clause = (
        f"(LOWER(TRIM(COALESCE({a}.categoria_pago, ''))) = LOWER(?) "
        f"OR (TRIM(COALESCE({a}.categoria_pago, '')) = '' AND LOWER(TRIM({prov_subq})) = LOWER(?)))"
    )
    return clause, [suc, suc]

def build_cuentas_sucursal_filter_sql(sucursal, table_alias='cp'):
    """
    Cláusula WHERE para filtrar proveedores_cuentas_pagar por sucursal efectiva:
    categoria_pago si ya está seteada, o sucursal del proveedor cuando categoria_pago está vacío.
    """
    suc = normalize_sucursal(sucursal)
    if not suc:
        return "", []
    a = table_alias
    prov_subq = (
        f"COALESCE((SELECT p_suc.sucursal FROM proveedores p_suc "
        f"WHERE p_suc.is_deleted = 0 AND ("
        f"LOWER(TRIM({a}.proveedor_nombre)) = LOWER(TRIM(p_suc.nombre)) "
        f"OR (TRIM(COALESCE(p_suc.alias, '')) != '' AND LOWER(TRIM({a}.proveedor_nombre)) = LOWER(TRIM(p_suc.alias)))"
        f") ORDER BY CASE WHEN TRIM(COALESCE(p_suc.sucursal, '')) != '' THEN 0 ELSE 1 END ASC, p_suc.id ASC LIMIT 1), '')"
    )
    clause = (
        f"(LOWER(TRIM(COALESCE({a}.categoria_pago, ''))) = LOWER(?) "
        f"OR (TRIM(COALESCE({a}.categoria_pago, '')) = '' AND LOWER(TRIM({prov_subq})) = LOWER(?)))"
    )
    return clause, [suc, suc]

def build_pnr_sucursal_filter_sql(sucursal, table_alias='pnr'):
    """
    Cláusula WHERE para filtrar pagos_no_registrados por sucursal efectiva:
    usa sucursal propia del pago si está asignada, o la sucursal del proveedor como respaldo.
    """
    suc = normalize_sucursal(sucursal)
    if not suc:
        return "", []
    a = table_alias
    prov_subq = (
        f"COALESCE((SELECT p_suc.sucursal FROM proveedores p_suc "
        f"WHERE p_suc.is_deleted = 0 AND ("
        f"LOWER(TRIM({a}.proveedor)) = LOWER(TRIM(p_suc.nombre)) "
        f"OR (TRIM(COALESCE(p_suc.alias, '')) != '' AND LOWER(TRIM({a}.proveedor)) = LOWER(TRIM(p_suc.alias)))"
        f") ORDER BY CASE WHEN TRIM(COALESCE(p_suc.sucursal, '')) != '' THEN 0 ELSE 1 END ASC, p_suc.id ASC LIMIT 1), '')"
    )
    clause = (
        f"(LOWER(TRIM(COALESCE({a}.sucursal, ''))) = LOWER(?) "
        f"OR (TRIM(COALESCE({a}.sucursal, '')) = '' AND LOWER(TRIM({prov_subq})) = LOWER(?)))"
    )
    return clause, [suc, suc]

def update_supplier_meta(nombre_or_id, alias=None, categoria=None, subcategoria=None, allow_reset_categoria=False, sucursal=None, allow_reset_sucursal=False, cuit=None, detalles_merge=None, es_contrafactura=None):
    """
    Actualiza atómicamente el alias (nombre de fantasía), categoría, subcategoría, sucursal,
    CUIT (si faltaba), marca de pago contrafactura/crédito automático y metadatos JSON
    (como la ficha ARCA/AFIP en detalles) de un proveedor.
    Reglas de persistencia estrictas:
    - NUNCA degrada una categoría real asignada a 'General' o vacío salvo que allow_reset_categoria=True explícitamente.
    - NUNCA borra una sucursal asignada salvo que allow_reset_sucursal=True explícitamente.
    - Si se especifica subcategoría pero la categoría es 'General' o vacía, infiere la categoría padre.
    - Registra categoria_updated_at, sucursal_updated_at y contrafactura_updated_at para arbitraje determinista en Firebase Sync.
    Retorna el diccionario actualizado del proveedor (truthy) o None si no se encontró.
    """
    import datetime as dt_mod
    conn = get_connection()
    cursor = conn.cursor()
    try:
        now_iso = dt_mod.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        # Buscar proveedor actual por ID numérico o por nombre
        if isinstance(nombre_or_id, int) or str(nombre_or_id).strip().isdigit():
            cursor.execute("SELECT * FROM proveedores WHERE id = ?", (int(str(nombre_or_id).strip()),))
        else:
            cursor.execute("SELECT * FROM proveedores WHERE LOWER(TRIM(nombre)) = ?", (str(nombre_or_id).strip().lower(),))
        prov = cursor.fetchone()
        if not prov:
            return None

        prov_keys = prov.keys()
        current_alias = (prov['alias'] or '').strip()
        current_cuit = (prov['cuit'] or '').strip()
        current_cat = (prov['categoria'] or '').strip() or 'General'
        current_subcat = (prov['subcategoria'] or '').strip()
        current_cat_ts = (prov['categoria_updated_at'] or '') if 'categoria_updated_at' in prov_keys else ''
        current_suc = normalize_sucursal(prov['sucursal']) if 'sucursal' in prov_keys else ''
        current_suc_ts = (prov['sucursal_updated_at'] or '') if 'sucursal_updated_at' in prov_keys else ''
        current_cf = int(prov['es_contrafactura'] or 0) if 'es_contrafactura' in prov_keys else 0
        current_cf_ts = (prov['contrafactura_updated_at'] or '') if 'contrafactura_updated_at' in prov_keys else ''
        current_det_raw = (prov['detalles'] or '{}') if 'detalles' in prov_keys else '{}'
        prov_name = prov['nombre']

        final_alias = str(alias).strip() if alias is not None else current_alias
        final_subcat = str(subcategoria).strip() if subcategoria is not None else current_subcat

        if es_contrafactura is None:
            final_cf = current_cf
            final_cf_ts = current_cf_ts
        else:
            if isinstance(es_contrafactura, str):
                final_cf = 1 if es_contrafactura.strip().lower() in ('1', 'true', 'si', 'sí', 'yes', 'on') else 0
            else:
                final_cf = 1 if bool(es_contrafactura) else 0
            final_cf_ts = now_iso if (final_cf != current_cf) else current_cf_ts

        # Completar CUIT solo si estaba vacío (nunca sobrescribir un CUIT ya cargado)
        req_cuit = str(cuit).strip() if cuit is not None else ''
        final_cuit = current_cuit if current_cuit else req_cuit

        # Fusionar metadatos JSON en detalles preservando claves existentes (ej. invoice_regex)
        try:
            det_dict = json.loads(current_det_raw) if current_det_raw else {}
            if not isinstance(det_dict, dict):
                det_dict = {}
        except Exception:
            det_dict = {}

        if isinstance(detalles_merge, dict) and detalles_merge:
            for k, v in detalles_merge.items():
                det_dict[k] = v
        final_det_str = json.dumps(det_dict, ensure_ascii=False)

        # Determinar categoría final con protección contra degradación accidental a 'General'
        if categoria is None:
            final_cat = current_cat
        else:
            req_cat = str(categoria).strip()
            if is_generic_category(req_cat):
                if not is_generic_category(current_cat) and not allow_reset_categoria:
                    final_cat = current_cat
                else:
                    final_cat = 'General'
            else:
                final_cat = normalize_category_name(cursor, req_cat)

        # Inferencia inteligente de categoría padre si subcategoría está presente
        if final_subcat and is_generic_category(final_cat):
            inferred = infer_parent_category(cursor, final_subcat)
            if inferred:
                final_cat = inferred

        # Determinar sucursal final con protección contra borrado accidental
        if sucursal is None:
            final_suc = current_suc
        else:
            req_suc = normalize_sucursal(sucursal)
            if not req_suc:
                if current_suc and not allow_reset_sucursal:
                    final_suc = current_suc
                else:
                    final_suc = ''
            else:
                final_suc = req_suc

        # Asegurar marca temporal específica de categoría cuando la categoría se asigna o cambia explícitamente
        cat_changed = (final_cat.lower() != current_cat.lower())
        if cat_changed or (categoria is not None and (not is_generic_category(final_cat) or allow_reset_categoria)):
            final_cat_ts = now_iso
        else:
            final_cat_ts = current_cat_ts

        # Asegurar marca temporal específica de sucursal
        suc_changed = (final_suc.lower() != current_suc.lower())
        if suc_changed or (sucursal is not None and (bool(final_suc) or allow_reset_sucursal)):
            final_suc_ts = now_iso
        else:
            final_suc_ts = current_suc_ts

        # Asegurar UUID determinista
        det_uuid = get_deterministic_supplier_uuid(prov_name)

        cursor.execute('''
            UPDATE proveedores 
            SET alias = ?, cuit = ?, categoria = ?, subcategoria = ?, sucursal = ?, detalles = ?,
                es_contrafactura = ?, contrafactura_updated_at = ?,
                uuid = ?, updated_at = ?, categoria_updated_at = ?, sucursal_updated_at = ?, sync_status = 0
            WHERE id = ?
        ''', (final_alias, final_cuit, final_cat, final_subcat, final_suc, final_det_str,
              final_cf, final_cf_ts,
              det_uuid, now_iso, final_cat_ts, final_suc_ts, prov['id']))
        conn.commit()
        return {
            "id": prov['id'],
            "nombre": prov_name,
            "cuit": final_cuit,
            "alias": final_alias,
            "categoria": final_cat,
            "subcategoria": final_subcat,
            "sucursal": final_suc,
            "es_contrafactura": bool(final_cf),
            "contrafactura_updated_at": final_cf_ts,
            "arca_info": det_dict.get('arca_clasificacion'),
            "uuid": det_uuid,
            "updated_at": now_iso,
            "categoria_updated_at": final_cat_ts,
            "sucursal_updated_at": final_suc_ts
        }
    finally:
        conn.close()

def update_supplier_alias(nombre, alias):
    """Actualiza o asigna el alias (nombre de fantasía) para un proveedor."""
    return update_supplier_meta(nombre, alias=alias)

def update_supplier_category(nombre_or_id, categoria, subcategoria='', allow_reset_categoria=False):
    """Actualiza la categoría y subcategoría de un proveedor."""
    return update_supplier_meta(
        nombre_or_id,
        categoria=categoria,
        subcategoria=subcategoria,
        allow_reset_categoria=allow_reset_categoria
    )

def get_all_unique_suppliers():
    """
    Retorna los proveedores configurados sin duplicados de mayúsculas/minúsculas,
    priorizando siempre registros con categoría personalizada asignada.
    """
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT id, nombre, cuit, categoria, subcategoria, sucursal, alias, detalles,
                   COALESCE(es_contrafactura, 0) AS es_contrafactura, contrafactura_updated_at,
                   uuid, updated_at, categoria_updated_at, sucursal_updated_at
            FROM proveedores
            WHERE is_deleted = 0
            ORDER BY
                CASE WHEN LOWER(TRIM(COALESCE(categoria, ''))) NOT IN ('', 'general') THEN 0 ELSE 1 END ASC,
                CASE WHEN TRIM(COALESCE(sucursal, '')) != '' THEN 0 ELSE 1 END ASC,
                COALESCE(categoria_updated_at, '') DESC,
                COALESCE(updated_at, '') DESC,
                id ASC
        """)
        seen = set()
        rows = []
        for r in cursor.fetchall():
            key = (r['nombre'] or '').strip().lower()
            if key and key not in seen:
                seen.add(key)
                rd = dict(r)
                if is_generic_category(rd.get('categoria')):
                    rd['categoria'] = 'General'
                rd['sucursal'] = normalize_sucursal(rd.get('sucursal'))
                rd['es_contrafactura'] = bool(rd.get('es_contrafactura'))
                raw_det = rd.pop('detalles', None)
                arca_info = None
                if raw_det:
                    try:
                        det_obj = json.loads(raw_det)
                        if isinstance(det_obj, dict) and isinstance(det_obj.get('arca_clasificacion'), dict):
                            arca_info = det_obj['arca_clasificacion']
                    except Exception:
                        pass
                rd['arca_info'] = arca_info
                rows.append(rd)
        rows.sort(key=lambda x: (x.get('nombre') or '').lower())
        return rows
    finally:
        conn.close()

def get_categories_tree():
    """Retorna las categorías principales activas con sus subcategorías anidadas sin duplicados."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM categorias_gastos WHERE COALESCE(is_deleted, 0) = 0 ORDER BY nombre COLLATE NOCASE ASC")
        all_rows = [dict(r) for r in cursor.fetchall()]
    finally:
        conn.close()

    id_to_name = {r['id']: (r.get('nombre') or '').strip() for r in all_rows}

    seen_main = set()
    main_cats_map = {}
    sub_cats = []

    for r in all_rows:
        p_id = r.get('padre_id')
        p_nom = (r.get('padre_nombre') or '').strip()
        nom = (r.get('nombre') or '').strip()
        nom_lower = nom.lower()

        if not p_id and not p_nom:
            if nom_lower and nom_lower not in seen_main:
                seen_main.add(nom_lower)
                cat_dict = dict(r)
                cat_dict['subcategorias'] = []
                main_cats_map[nom_lower] = cat_dict
        else:
            sub_cats.append(dict(r))

    for sub in sub_cats:
        p_id = sub.get('padre_id')
        p_nom = (sub.get('padre_nombre') or '').strip().lower()
        sub_nom = (sub.get('nombre') or '').strip()
        sub_nom_lower = sub_nom.lower()
        sub_nom_norm = _strip_accents_lower(sub_nom)

        # 1. Resolver padre por padre_nombre (portable entre entornos)
        target_main = main_cats_map.get(p_nom) if p_nom else None

        # 2. Resolver padre por padre_id local
        if not target_main and p_id:
            parent_name = id_to_name.get(p_id, '').lower()
            if parent_name not in main_cats_map and p_id in id_to_name:
                parent_row = next((r for r in all_rows if r['id'] == p_id), None)
                if parent_row and parent_row.get('padre_id'):
                    grand_id = parent_row['padre_id']
                    parent_name = id_to_name.get(grand_id, '').lower()
            target_main = main_cats_map.get(parent_name)
            if not target_main:
                for m in main_cats_map.values():
                    if m['id'] == p_id:
                        target_main = m
                        break

        # 3. Fallback por mapa canónico o legacy padre_id
        if not target_main and sub_nom_norm in SUBCAT_PARENT_MAP:
            target_main = main_cats_map.get(SUBCAT_PARENT_MAP[sub_nom_norm].lower())
        if not target_main and p_id in LEGACY_PADRE_ID_MAP:
            target_main = main_cats_map.get(LEGACY_PADRE_ID_MAP[p_id].lower())

        if target_main:
            existing_subs = [s['nombre'].strip().lower() for s in target_main['subcategorias']]
            if sub_nom_lower and sub_nom_lower not in existing_subs:
                target_main['subcategorias'].append(sub)

    tree = list(main_cats_map.values())
    tree.sort(key=lambda x: x['nombre'].lower())
    for cat in tree:
        cat['subcategorias'].sort(key=lambda x: x['nombre'].lower())
    return tree

def get_categories_flat():
    """Retorna lista plana de todas las categorías y subcategorías activas sin duplicados."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM categorias_gastos WHERE COALESCE(is_deleted, 0) = 0 ORDER BY nombre COLLATE NOCASE ASC")
        rows = [dict(r) for r in cursor.fetchall()]
    finally:
        conn.close()
    
    seen = set()
    unique_rows = []
    for r in rows:
        key = ((r.get('nombre') or '').strip().lower(), (r.get('padre_nombre') or '').strip().lower() or r.get('padre_id'))
        if key not in seen:
            seen.add(key)
            unique_rows.append(r)
    return unique_rows

def save_category(nombre, padre_id=None, icono='fa-tag', color='#3b82f6', padre_nombre=None):
    """Crea o reactiva una categoría o subcategoría evitando duplicados y guardando padre_nombre portable."""
    import datetime as dt_mod
    conn = get_connection()
    cursor = conn.cursor()
    try:
        now_iso = dt_mod.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        p_id = int(padre_id) if padre_id and str(padre_id).isdigit() and int(padre_id) > 0 else None
        p_nom_clean = str(padre_nombre or '').strip()

        if p_id is not None and not p_nom_clean:
            cursor.execute("SELECT nombre FROM categorias_gastos WHERE id = ? AND COALESCE(is_deleted, 0) = 0", (p_id,))
            p_row = cursor.fetchone()
            if p_row:
                p_nom_clean = (p_row['nombre'] or '').strip()
        elif p_id is None and p_nom_clean:
            cursor.execute(
                "SELECT id, nombre FROM categorias_gastos WHERE LOWER(TRIM(nombre)) = ? AND padre_id IS NULL AND COALESCE(is_deleted, 0) = 0 LIMIT 1",
                (p_nom_clean.lower(),)
            )
            p_row = cursor.fetchone()
            if p_row:
                p_id = p_row['id']
                p_nom_clean = (p_row['nombre'] or '').strip()

        det_uuid = get_deterministic_category_uuid(nombre, p_nom_clean or None)

        if p_id is None:
            cursor.execute(
                "SELECT * FROM categorias_gastos WHERE (LOWER(TRIM(nombre)) = ? AND padre_id IS NULL) OR uuid = ?",
                (nombre.strip().lower(), det_uuid)
            )
        else:
            cursor.execute(
                "SELECT * FROM categorias_gastos WHERE (LOWER(TRIM(nombre)) = ? AND (padre_id = ? OR LOWER(TRIM(COALESCE(padre_nombre,''))) = ?)) OR uuid = ?",
                (nombre.strip().lower(), p_id, p_nom_clean.lower(), det_uuid)
            )
        existing = cursor.fetchone()
        if not existing:
            # Chequeo adicional insensible a tildes para evitar duplicados (ej. Fumigación vs Fumigacion)
            target_norm = _strip_accents_lower(nombre)
            if p_id is None:
                cursor.execute("SELECT * FROM categorias_gastos WHERE padre_id IS NULL AND COALESCE(is_deleted, 0) = 0")
                for cand_row in cursor.fetchall():
                    if _strip_accents_lower(cand_row['nombre']) == target_norm:
                        existing = cand_row
                        break
            else:
                p_norm = _strip_accents_lower(p_nom_clean)
                cursor.execute("SELECT * FROM categorias_gastos WHERE padre_id IS NOT NULL AND COALESCE(is_deleted, 0) = 0")
                for cand_row in cursor.fetchall():
                    same_parent = (cand_row['padre_id'] == p_id) or (p_norm and _strip_accents_lower(cand_row['padre_nombre']) == p_norm)
                    if same_parent and _strip_accents_lower(cand_row['nombre']) == target_norm:
                        existing = cand_row
                        break
        if existing:
            res = dict(existing)
            was_deleted = bool(res.get('is_deleted'))
            parent_changed = bool(p_id is not None and p_nom_clean and (res.get('padre_nombre') != p_nom_clean or res.get('padre_id') != p_id))
            name_changed = (res.get('nombre') or '').strip() != nombre.strip()
            if was_deleted or parent_changed or name_changed or res.get('uuid') != det_uuid:
                cursor.execute(
                    "UPDATE categorias_gastos SET nombre = ?, padre_id = ?, padre_nombre = ?, uuid = ?, is_deleted = 0, updated_at = ?, sync_status = 0 WHERE id = ?",
                    (nombre.strip(), p_id, p_nom_clean, det_uuid, now_iso, res['id'])
                )
                conn.commit()
                res['nombre'] = nombre.strip()
                res['padre_id'] = p_id
                res['padre_nombre'] = p_nom_clean
                res['uuid'] = det_uuid
                res['is_deleted'] = 0
            return res

        cursor.execute('''
            INSERT INTO categorias_gastos (nombre, padre_id, padre_nombre, icono, color, uuid, updated_at, sync_status, is_deleted)
            VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0)
        ''', (nombre.strip(), p_id, p_nom_clean, icono.strip() or 'fa-tag', color.strip() or '#3b82f6', det_uuid, now_iso))
        new_id = cursor.lastrowid
        conn.commit()
        return {"id": new_id, "nombre": nombre.strip(), "padre_id": p_id, "padre_nombre": p_nom_clean, "uuid": det_uuid, "icono": icono, "color": color}
    finally:
        conn.close()

def delete_category(category_id):
    """Elimina una categoría y sus subcategorías propagando tombstones (is_deleted = 1) en Firestore."""
    import datetime as dt_mod
    conn = get_connection()
    cursor = conn.cursor()
    
    deleted_rows = []
    try:
        cursor.execute("SELECT uuid, nombre, padre_nombre FROM categorias_gastos WHERE id = ? OR padre_id = ?", (category_id, category_id))
        deleted_rows = [dict(r) for r in cursor.fetchall() if r['uuid']]
        cursor.execute("DELETE FROM categorias_gastos WHERE padre_id = ?", (category_id,))
        cursor.execute("DELETE FROM categorias_gastos WHERE id = ?", (category_id,))
        conn.commit()
    finally:
        conn.close()

    if deleted_rows:
        try:
            import firebase_sync
            if not firebase_sync._firestore_db:
                firebase_sync.init_firebase()
            if firebase_sync._firestore_db:
                now_iso = dt_mod.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                batch = firebase_sync._firestore_db.batch()
                for dr in deleted_rows:
                    u = dr['uuid']
                    batch.set(
                        firebase_sync._firestore_db.collection('categorias_gastos').document(u),
                        {
                            'uuid': u,
                            'nombre': dr.get('nombre') or '',
                            'padre_nombre': dr.get('padre_nombre') or '',
                            'is_deleted': 1,
                            'updated_at': now_iso,
                            'sync_status': 1,
                        },
                        merge=True,
                    )
                batch.commit()
                try:
                    firebase_sync._firestore_db.collection('sync_metadata').document('global_state').set(
                        {
                            'last_change': now_iso,
                            'categories_pruned_at': now_iso,
                            'sender_id': firebase_sync.CLIENT_INSTANCE_ID,
                        },
                        merge=True,
                    )
                    set_config('last_pulled_global_state', now_iso)
                    set_config('last_categories_pruned_at', now_iso)
                except Exception:
                    pass
        except Exception as e:
            print(f"[db_manager] Error propagando borrado de categorías en Firestore: {e}")

    return True

def _json_semantically_equal(raw_a, raw_b, default_obj):
    import json
    try:
        obj_a = json.loads(raw_a) if raw_a else default_obj
    except Exception:
        obj_a = raw_a
    try:
        obj_b = json.loads(raw_b) if raw_b else default_obj
    except Exception:
        obj_b = raw_b
    return obj_a == obj_b

def save_supplier(nombre, keywords=None, cuit='', categoria=None, detalles=None, alias=''):
    """
    Guarda o actualiza un proveedor preservando estrictamente categorías personalizadas, subcategorías y alias.
    - NUNCA degrada una categoría personalizada a 'General' ni sobrescribe subcategorías.
    - Empareja por nombre (case-insensitive) y, como respaldo, por CUIT normalizado (11 dígitos) para evitar duplicados 'General'.
    - Solo marca sync_status = 0 si hubo cambios semánticos reales.
    """
    import json
    import re as _re
    import datetime as dt_mod
    conn = get_connection()
    cursor = conn.cursor()
    try:
        kw_str = json.dumps(keywords if keywords is not None else [], ensure_ascii=False)
        det_str = json.dumps(detalles if detalles is not None else {}, ensure_ascii=False)
        now_iso = dt_mod.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        clean_nombre = str(nombre).strip()
        if not clean_nombre:
            return
        u_id = get_deterministic_supplier_uuid(clean_nombre)

        cursor.execute("SELECT * FROM proveedores WHERE LOWER(TRIM(nombre)) = ?", (clean_nombre.lower(),))
        existing = cursor.fetchone()

        # Respaldo por CUIT de 11 dígitos para no crear filas duplicadas en 'General' si ARCA cambia puntuación/espacios
        cuit_digits = _re.sub(r'\D', '', str(cuit or ''))
        if not existing and len(cuit_digits) == 11:
            cursor.execute("""
                SELECT * FROM proveedores
                WHERE is_deleted = 0 AND REPLACE(REPLACE(COALESCE(cuit, ''), '-', ''), ' ', '') = ?
                ORDER BY CASE WHEN LOWER(TRIM(COALESCE(categoria, ''))) NOT IN ('', 'general') THEN 0 ELSE 1 END ASC, id ASC
                LIMIT 1
            """, (cuit_digits,))
            existing = cursor.fetchone()

        if not existing:
            insert_cat = normalize_category_name(cursor, categoria) if (categoria and not is_generic_category(categoria)) else 'General'
            insert_cat_ts = now_iso if not is_generic_category(insert_cat) else ''
            cursor.execute('''
                INSERT INTO proveedores (nombre, cuit, categoria, keywords, detalles, alias, uuid, updated_at, categoria_updated_at, sync_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            ''', (clean_nombre, cuit or '', insert_cat, kw_str, det_str, (alias or '').strip(), u_id, now_iso, insert_cat_ts))
        else:
            existing_u_id = get_deterministic_supplier_uuid(existing['nombre'])
            current_cuit = existing['cuit'] or ''
            current_kw = existing['keywords'] or '[]'
            current_det = existing['detalles'] or '{}'
            current_cat = (existing['categoria'] or '').strip() or 'General'
            current_alias = (existing['alias'] or '').strip()
            current_subcat = (existing['subcategoria'] or '').strip()
            current_cat_ts = (existing['categoria_updated_at'] or '') if 'categoria_updated_at' in existing.keys() else ''

            new_cuit = cuit if cuit else current_cuit
            new_kw = kw_str if (keywords is not None and kw_str != '[]') else current_kw
            new_det = det_str if (detalles is not None and det_str != '{}') else current_det

            # Preservar SIEMPRE la categoría personalizada si ya existe; solo enriquecer si era genérica
            new_cat = current_cat
            new_cat_ts = current_cat_ts
            if not is_generic_category(current_cat):
                new_cat = current_cat
            elif categoria and not is_generic_category(categoria):
                new_cat = normalize_category_name(cursor, categoria)
                new_cat_ts = now_iso
            elif current_subcat:
                inferred = infer_parent_category(cursor, current_subcat)
                if inferred:
                    new_cat = inferred
                    new_cat_ts = now_iso

            new_alias = alias.strip() if (alias and alias.strip()) else current_alias

            # Detectar cambios semánticos reales (evitar falsos positivos por formato JSON)
            kw_changed = not _json_semantically_equal(new_kw, current_kw, [])
            det_changed = not _json_semantically_equal(new_det, current_det, {})
            cat_changed = (new_cat.lower() != current_cat.lower())
            has_changes = (
                new_cuit != current_cuit or
                kw_changed or
                det_changed or
                cat_changed or
                new_alias != current_alias
            )

            if has_changes:
                cursor.execute('''
                    UPDATE proveedores
                    SET cuit = ?, categoria = ?, keywords = ?, detalles = ?, alias = ?, uuid = ?, updated_at = ?, categoria_updated_at = ?, sync_status = 0
                    WHERE id = ?
                ''', (new_cuit, new_cat, new_kw, new_det, new_alias, existing_u_id, now_iso, new_cat_ts, existing['id']))
            elif existing['uuid'] != existing_u_id:
                cursor.execute("UPDATE proveedores SET uuid = ?, sync_status = 0 WHERE id = ?", (existing_u_id, existing['id']))

        conn.commit()
    finally:
        conn.close()

def is_malformed_arca_row(row_dict):
    """
    Detecta filas corruptas de arca_compras_csv generadas por un CSV importado con delimitador incorrecto,
    donde toda la línea CSV (con múltiples comas) quedó guardada dentro de fecha_emision / denominacion_emisor.
    """
    if not row_dict:
        return False
    fecha = str(row_dict.get('fecha_emision') or '').strip()
    denom = str(row_dict.get('denominacion_emisor') or '').strip()
    if len(fecha) > 15 and fecha.count(',') >= 2:
        return True
    if len(fecha) > 15 and fecha == denom and ',' in fecha:
        return True
    return False


def cleanup_malformed_arca_rows():
    """
    Elimina de forma idempotente y segura filas corruptas de arca_compras_csv provenientes de líneas CSV
    sin parsear (fecha_emision con múltiples comas, mes vacío e importe 0).
    Retorna {"deleted": int, "uuids": list[str]}.
    """
    conn = get_connection()
    cursor = conn.cursor()
    deleted_uuids = []
    deleted_count = 0
    try:
        cursor.execute("""
            SELECT id, uuid, fecha_emision, denominacion_emisor, mes, imp_total, estado
            FROM arca_compras_csv
            WHERE length(COALESCE(fecha_emision, '')) > 15
              AND COALESCE(fecha_emision, '') LIKE '%,%,%'
        """)
        candidates = [dict(r) for r in cursor.fetchall()]
        if not candidates:
            return {"deleted": 0, "uuids": []}

        safe_ids = []
        for row in candidates:
            if not is_malformed_arca_row(row):
                continue
            # Protección adicional: solo purgar automáticamente filas sin pagos/importes reales ni vínculos OCR
            if abs(float(row.get('imp_total') or 0.0)) > 0.01:
                continue
            if str(row.get('estado') or 'Pendiente').strip() != 'Pendiente':
                continue
            cursor.execute("SELECT 1 FROM facturas_procesadas WHERE arca_id = ? LIMIT 1", (row['id'],))
            if cursor.fetchone():
                continue
            safe_ids.append(row['id'])
            if row.get('uuid'):
                deleted_uuids.append(str(row['uuid']))

        if safe_ids:
            placeholders = ",".join(["?"] * len(safe_ids))
            cursor.execute(f"DELETE FROM arca_compras_csv WHERE id IN ({placeholders})", safe_ids)
            deleted_count = cursor.rowcount if cursor.rowcount is not None else len(safe_ids)
            conn.commit()
    finally:
        conn.close()

    return {"deleted": deleted_count, "uuids": deleted_uuids}


def cleanup_and_repair_categories_and_suppliers():
    """
    Repara y normaliza las tablas categorias_gastos y proveedores de forma idempotente:
    1. Deduplica categorías principales y asigna UUIDs deterministas (sin tocar updated_at si no hubo cambios).
    2. Re-vincula subcategorías huérfanas (p. ej. padre_id extranjero) y persiste padre_nombre portable.
    3. Recupera la categoría principal para proveedores en 'General' que tienen subcategoría, alias conocido o historial en pagos_no_registrados.
    4. Backfill de categoria_updated_at para blindar categorías ya asignadas durante Firebase Sync.
    5. Garantiza UUIDs deterministas en todos los proveedores.
    """
    import datetime as dt_mod
    conn = get_connection()
    cursor = conn.cursor()
    try:
        now_iso = dt_mod.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        ALIAS_MAP = {
            'edenor': ('Servicios', 'Mantenimiento'),
            'papelera bayres': ('Descartables', 'Envases & Descartables'),
            'bolsas de vacio': ('Descartables', 'Bolsas & Packaging'),
            'don antonio "pan miga"': ('Panadería', 'Panificados'),
            'sueño verde': ('Verdulería', 'Frutas & Verduras'),
            'ruta verde': ('Verdulería', 'Frutas & Verduras'),
            'ruta verde (mercado central)': ('Verdulería', 'Frutas & Verduras'),
            'mozzaré': ('Lácteos', 'Quesos'),
            'mozzarí': ('Lácteos', 'Quesos'),
            'mozzari': ('Lácteos', 'Quesos'),
            'maricre': ('Lácteos', 'Quesos'),
            'alcohol "el burro"': ('Bebidas', 'Alcohol'),
            'hielo san martín': ('Congelados', 'Hielo'),
            'helado "latto"': ('Lácteos', 'Helado'),
            'ceamse': ('Servicios', 'Gestión de Residuos'),
            'librería "el estudio"': ('Librería', 'Librería & Papelería'),
            'iluminación castelar': ('Construcción', 'Electricidad & Iluminación'),
            'pedidosya': ('Logística', 'Delivery & Envíos'),
            'boragoshop iluminacion': ('Construcción', 'Electricidad & Iluminación'),
            'fase electricidad': ('Construcción', 'Electricidad & Iluminación'),
            'carnes franco': ('Carnes', 'Vacuno'),
        }

        # Limpiar cualquier fila marcada como borrada localmente
        cursor.execute("DELETE FROM categorias_gastos WHERE COALESCE(is_deleted, 0) = 1")

        # 1. Deduplicar categorías principales de forma segura
        cursor.execute("SELECT id, nombre, color, icono, uuid FROM categorias_gastos WHERE padre_id IS NULL AND COALESCE(TRIM(padre_nombre), '') = '' AND COALESCE(is_deleted, 0) = 0 ORDER BY id ASC")
        main_rows = cursor.fetchall()
        canonical_main = {}       # {nombre_lower: id_canonico}
        canonical_main_names = {} # {nombre_lower: nombre_original}
        canonical_id_to_name = {} # {id_canonico: nombre_original}

        for r in main_rows:
            nom = (r['nombre'] or '').strip()
            nom_l = nom.lower()
            if not nom_l:
                continue
            if nom_l not in canonical_main:
                canonical_main[nom_l] = r['id']
                canonical_main_names[nom_l] = nom
                canonical_id_to_name[r['id']] = nom
            else:
                dup_id = r['id']
                canon_id = canonical_main[nom_l]
                cursor.execute("UPDATE categorias_gastos SET padre_id = ?, padre_nombre = ? WHERE padre_id = ?", (canon_id, canonical_main_names[nom_l], dup_id))
                cursor.execute("DELETE FROM categorias_gastos WHERE id = ?", (dup_id,))

        # Asegurar UUIDs deterministas en categorías principales SOLO cuando difiera
        for nom_l, canon_id in canonical_main.items():
            det_uuid = get_deterministic_category_uuid(canonical_main_names[nom_l])
            cursor.execute("SELECT uuid FROM categorias_gastos WHERE id = ?", (canon_id,))
            row_u = cursor.fetchone()
            if row_u and row_u['uuid'] != det_uuid:
                cursor.execute("UPDATE categorias_gastos SET uuid = ?, updated_at = ?, sync_status = 0 WHERE id = ?", (det_uuid, now_iso, canon_id))

        # 2. Re-vincular y normalizar subcategorías (resolviendo padre_id extranjero y rellenando padre_nombre)
        cursor.execute("SELECT id, nombre, padre_id, padre_nombre, uuid FROM categorias_gastos WHERE padre_id IS NOT NULL OR COALESCE(TRIM(padre_nombre), '') != ''")
        sub_rows = cursor.fetchall()

        resolved_subs = []
        for s in sub_rows:
            s_id = s['id']
            s_nom = (s['nombre'] or '').strip()
            s_nom_l = s_nom.lower()
            s_nom_norm = _strip_accents_lower(s_nom)
            p_id = s['padre_id']
            p_nom_existing = (s['padre_nombre'] or '').strip()

            target_parent_id = None
            target_parent_name = ''

            # Prioridad A: padre_nombre ya almacenado
            if p_nom_existing and p_nom_existing.lower() in canonical_main:
                target_parent_id = canonical_main[p_nom_existing.lower()]
                target_parent_name = canonical_main_names[p_nom_existing.lower()]
            # Prioridad B: mapa canónico de subcategorías (insensible a acentos)
            elif s_nom_norm in SUBCAT_PARENT_MAP:
                target_l = SUBCAT_PARENT_MAP[s_nom_norm].lower()
                if target_l in canonical_main:
                    target_parent_id = canonical_main[target_l]
                    target_parent_name = canonical_main_names[target_l]
            # Prioridad C: padre_id válido en esta BD
            elif p_id in canonical_id_to_name:
                target_parent_id = p_id
                target_parent_name = canonical_id_to_name[p_id]
            # Prioridad D: padre_id apuntaba a otra fila existente
            elif p_id:
                cursor.execute("SELECT nombre FROM categorias_gastos WHERE id = ?", (p_id,))
                p_row = cursor.fetchone()
                if p_row and (p_row['nombre'] or '').strip().lower() in canonical_main:
                    pl = p_row['nombre'].strip().lower()
                    target_parent_id = canonical_main[pl]
                    target_parent_name = canonical_main_names[pl]
                elif p_id in LEGACY_PADRE_ID_MAP:
                    pl = LEGACY_PADRE_ID_MAP[p_id].lower()
                    if pl in canonical_main:
                        target_parent_id = canonical_main[pl]
                        target_parent_name = canonical_main_names[pl]

            if target_parent_id is None:
                target_parent_id = p_id
                target_parent_name = p_nom_existing

            resolved_subs.append({
                'id': s_id,
                'nombre': s_nom,
                'nombre_l': s_nom_l,
                'padre_id': target_parent_id,
                'padre_nombre': target_parent_name,
                'orig_padre_id': p_id,
                'orig_padre_nombre': p_nom_existing,
                'uuid': s['uuid']
            })

        # Agrupar subcategorías por (nombre_l, padre_id), eliminar duplicados y asignar det_uuid + padre_nombre
        grouped_subs = {}
        for s in resolved_subs:
            key = (s['nombre_l'], s['padre_id'])
            grouped_subs.setdefault(key, []).append(s)

        for (s_nom_l, p_id), items in grouped_subs.items():
            parent_nom = items[0]['padre_nombre'] or canonical_id_to_name.get(p_id, '')
            s_nom = items[0]['nombre']
            det_uuid = get_deterministic_category_uuid(s_nom, parent_nom) if parent_nom else (items[0].get('uuid') or get_deterministic_category_uuid(s_nom, f"orphan:{p_id}"))

            canon_item = next((it for it in items if it.get('uuid') == det_uuid), items[0])
            canon_id = canon_item['id']

            for it in items:
                if it['id'] != canon_id:
                    cursor.execute("DELETE FROM categorias_gastos WHERE id = ?", (it['id'],))

            needs_upd = (
                canon_item['uuid'] != det_uuid or
                canon_item['orig_padre_id'] != p_id or
                canon_item['orig_padre_nombre'] != parent_nom
            )
            if needs_upd:
                cursor.execute(
                    "UPDATE categorias_gastos SET padre_id = ?, padre_nombre = ?, uuid = ?, updated_at = ?, sync_status = 0 WHERE id = ?",
                    (p_id, parent_nom, det_uuid, now_iso, canon_id)
                )

        # 3. Reparar proveedores con subcategoría pero categoría 'General' o vacía
        cursor.execute("""
            SELECT id, nombre, categoria, subcategoria
            FROM proveedores
            WHERE subcategoria IS NOT NULL AND TRIM(subcategoria) != ''
              AND (categoria IS NULL OR TRIM(categoria) = '' OR LOWER(TRIM(categoria)) IN ('general', 'sin rubro', 'sin asignar', 'sin categorizar'))
        """)
        for p in cursor.fetchall():
            inf_cat = infer_parent_category(cursor, p['subcategoria'])
            if inf_cat and not is_generic_category(inf_cat):
                cursor.execute(
                    "UPDATE proveedores SET categoria = ?, updated_at = ?, categoria_updated_at = ?, sync_status = 0 WHERE id = ?",
                    (inf_cat, now_iso, now_iso, p['id'])
                )

        # 4. Asignar categorías y subcategorías a proveedores con alias conocidos que quedaron en 'General'
        for al, (cat, sub) in ALIAS_MAP.items():
            if sub:
                cursor.execute("""
                    UPDATE proveedores 
                    SET categoria = ?,
                        subcategoria = CASE WHEN TRIM(COALESCE(subcategoria, '')) = '' THEN ? ELSE subcategoria END,
                        updated_at = ?,
                        categoria_updated_at = ?,
                        sync_status = 0
                    WHERE LOWER(TRIM(alias)) = ?
                      AND (categoria IS NULL OR TRIM(categoria) = '' OR LOWER(TRIM(categoria)) = 'general')
                """, (cat, sub, now_iso, now_iso, al))
            else:
                cursor.execute("""
                    UPDATE proveedores 
                    SET categoria = ?, updated_at = ?, categoria_updated_at = ?, sync_status = 0
                    WHERE LOWER(TRIM(alias)) = ?
                      AND (categoria IS NULL OR TRIM(categoria) = '' OR LOWER(TRIM(categoria)) = 'general')
                """, (cat, now_iso, now_iso, al))

        # 5. Recuperar categorías desde pagos_no_registrados para proveedores que quedaron en 'General'
        try:
            cursor.execute("""
                SELECT proveedor, categoria, subcategoria
                FROM pagos_no_registrados
                WHERE categoria IS NOT NULL AND TRIM(categoria) != '' AND LOWER(TRIM(categoria)) != 'general'
                ORDER BY fecha DESC, id DESC
            """)
            for pnr in cursor.fetchall():
                pnr_prov = (pnr['proveedor'] or '').strip().lower()
                pnr_cat = normalize_category_name(cursor, pnr['categoria'])
                pnr_sub = (pnr['subcategoria'] or '').strip()
                if pnr_prov and not is_generic_category(pnr_cat):
                    cursor.execute("""
                        UPDATE proveedores
                        SET categoria = ?,
                            subcategoria = CASE WHEN TRIM(COALESCE(subcategoria, '')) = '' AND ? != '' THEN ? ELSE subcategoria END,
                            updated_at = ?,
                            categoria_updated_at = ?,
                            sync_status = 0
                        WHERE (LOWER(TRIM(nombre)) = ? OR (alias IS NOT NULL AND TRIM(alias) != '' AND LOWER(TRIM(alias)) = ?))
                          AND (categoria IS NULL OR TRIM(categoria) = '' OR LOWER(TRIM(categoria)) = 'general')
                    """, (pnr_cat, pnr_sub, pnr_sub, now_iso, now_iso, pnr_prov, pnr_prov))
        except Exception:
            pass

        # 6. Backfill de categoria_updated_at para blindar proveedores ya categorizados
        cursor.execute("""
            UPDATE proveedores
            SET categoria_updated_at = COALESCE(NULLIF(TRIM(updated_at), ''), ?),
                sync_status = 0
            WHERE categoria IS NOT NULL AND TRIM(categoria) != ''
              AND LOWER(TRIM(categoria)) NOT IN ('general', 'sin rubro', 'sin asignar', 'sin categorizar')
              AND (categoria_updated_at IS NULL OR TRIM(categoria_updated_at) = '')
        """, (now_iso,))

        # 7. Asegurar que todos los proveedores tengan UUIDs deterministas
        cursor.execute("SELECT id, nombre, uuid FROM proveedores")
        for prov in cursor.fetchall():
            correct_uuid = get_deterministic_supplier_uuid(prov['nombre'])
            if prov['uuid'] != correct_uuid:
                cursor.execute("UPDATE proveedores SET uuid = ?, sync_status = 0 WHERE id = ?", (correct_uuid, prov['id']))

        conn.commit()
        print("[db_manager] Limpieza y normalización de categorías y proveedores completada exitosamente.")
    finally:
        conn.close()

def save_processed_invoice(year, month, supplier, filename, filepath, total=0, cuit='', cae='', fecha='', fecha_procesado='', fiscal_ocr_json=''):
    import uuid as _uuid
    conn = get_connection()
    cursor = conn.cursor()
    now_iso = __import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    if not fecha_procesado:
        fecha_procesado = now_iso
    try:
        cursor.execute('''
            INSERT INTO facturas_procesadas (year, month, supplier, filename, filepath, total, cuit, cae, fecha, fecha_procesado, fiscal_ocr_json, uuid, updated_at, sync_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
        ''', (year, month, supplier, filename, filepath, total, cuit, cae, fecha, fecha_procesado, fiscal_ocr_json or '', _uuid.uuid4().hex, now_iso))
        conn.commit()
    finally:
        conn.close()

def get_processed_invoices_from_db():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM facturas_procesadas ORDER BY id DESC")
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def reset_db():
    if os.path.exists(DB_PATH):
        try:
            os.remove(DB_PATH)
            print(f"[OK] Base de datos '{DB_PATH}' eliminada.")
        except Exception as e:
            print(f"[!] Error eliminando base de datos: {e}")
    init_db(seed_samples=False)
    print("[OK] Base de datos reinicializada sin datos de muestra (100% vacía).")

# ========================================================
# GESTIÓN DE PAGOS NO REGISTRADOS (Gastos Fuera de ARCA)
# ========================================================

def ensure_supplier_exists(nombre, categoria=None, subcategoria='', sucursal=''):
    """Si el proveedor no existe en el catálogo, lo inserta automáticamente con UUID determinista y sin degradar categorías ni sucursal."""
    if not nombre or not str(nombre).strip():
        return
    nombre_clean = str(nombre).strip()
    suc_to_use = normalize_sucursal(sucursal)
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT id, nombre, categoria, subcategoria, sucursal, uuid, categoria_updated_at, sucursal_updated_at
            FROM proveedores
            WHERE LOWER(TRIM(nombre)) = LOWER(?) OR (alias != '' AND LOWER(TRIM(alias)) = LOWER(?))
        ''', (nombre_clean, nombre_clean))
        row = cursor.fetchone()

        import datetime as _dt
        now_iso = _dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        subcat_to_use = str(subcategoria or '').strip()
        if categoria and not is_generic_category(categoria):
            cat_to_use = normalize_category_name(cursor, categoria)
        elif subcat_to_use:
            inferred = infer_parent_category(cursor, subcat_to_use)
            cat_to_use = inferred if inferred else 'General'
        else:
            cat_to_use = 'General'

        if not row:
            prov_uuid = get_deterministic_supplier_uuid(nombre_clean)
            cat_ts = now_iso if not is_generic_category(cat_to_use) else ''
            suc_ts = now_iso if suc_to_use else ''
            cursor.execute('''
                INSERT INTO proveedores (nombre, categoria, subcategoria, sucursal, uuid, updated_at, categoria_updated_at, sucursal_updated_at, sync_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
            ''', (nombre_clean, cat_to_use, subcat_to_use, suc_to_use, prov_uuid, now_iso, cat_ts, suc_ts))
            conn.commit()
        else:
            row_keys = row.keys()
            cur_cat = (row['categoria'] or '').strip()
            cur_subcat = (row['subcategoria'] or '').strip()
            cur_suc = normalize_sucursal(row['sucursal']) if 'sucursal' in row_keys else ''
            cur_cat_ts = (row['categoria_updated_at'] or '') if 'categoria_updated_at' in row_keys else ''
            cur_suc_ts = (row['sucursal_updated_at'] or '') if 'sucursal_updated_at' in row_keys else ''
            should_update = False
            new_cat = cur_cat if not is_generic_category(cur_cat) else 'General'
            new_subcat = cur_subcat
            new_suc = cur_suc
            new_cat_ts = cur_cat_ts
            new_suc_ts = cur_suc_ts

            if is_generic_category(cur_cat) and not is_generic_category(cat_to_use):
                new_cat = cat_to_use
                new_cat_ts = now_iso
                should_update = True
            if (not cur_subcat or cur_subcat.lower() in ('sin subcategoría', 'sin subcategoria')) and subcat_to_use:
                new_subcat = subcat_to_use
                should_update = True
            if is_generic_category(new_cat) and new_subcat:
                inferred = infer_parent_category(cursor, new_subcat)
                if inferred:
                    new_cat = inferred
                    new_cat_ts = now_iso
                    should_update = True
            if not cur_suc and suc_to_use:
                new_suc = suc_to_use
                new_suc_ts = now_iso
                should_update = True

            det_uuid = get_deterministic_supplier_uuid(row['nombre'])
            if should_update or row['uuid'] != det_uuid:
                cursor.execute('''
                    UPDATE proveedores
                    SET categoria = ?, subcategoria = ?, sucursal = ?, uuid = ?, updated_at = ?, categoria_updated_at = ?, sucursal_updated_at = ?, sync_status = 0
                    WHERE id = ?
                ''', (new_cat, new_subcat, new_suc, det_uuid, now_iso, new_cat_ts, new_suc_ts, row['id']))
                conn.commit()
    except Exception as e:
        print(f"[db_manager] Error en ensure_supplier_exists: {e}", flush=True)
    finally:
        conn.close()

def get_pagos_no_registrados(mes=None, sucursal=None):
    """Obtiene los pagos no registrados ordenados por fecha descendente, filtrables por mes y sucursal."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        where_clauses = []
        params = []
        if mes and mes != 'all':
            where_clauses.append("pnr.fecha LIKE ?")
            params.append(f"{mes}%")
        suc_clause, suc_params = build_pnr_sucursal_filter_sql(sucursal, table_alias='pnr')
        if suc_clause:
            where_clauses.append(suc_clause)
            params.extend(suc_params)
        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
        cursor.execute(f"""
            SELECT pnr.*,
                   COALESCE(
                       NULLIF(TRIM(COALESCE(pnr.sucursal, '')), ''),
                       COALESCE((
                           SELECT p_suc.sucursal FROM proveedores p_suc
                           WHERE p_suc.is_deleted = 0 AND (
                               LOWER(TRIM(pnr.proveedor)) = LOWER(TRIM(p_suc.nombre))
                               OR (TRIM(COALESCE(p_suc.alias, '')) != '' AND LOWER(TRIM(pnr.proveedor)) = LOWER(TRIM(p_suc.alias)))
                           )
                           ORDER BY CASE WHEN TRIM(COALESCE(p_suc.sucursal, '')) != '' THEN 0 ELSE 1 END ASC, p_suc.id ASC
                           LIMIT 1
                       ), '')
                   ) AS sucursal_efectiva
            FROM pagos_no_registrados pnr
            {where_sql}
            ORDER BY pnr.fecha DESC, pnr.id DESC
        """, params)
        rows = []
        for r in cursor.fetchall():
            rd = dict(r)
            rd['sucursal'] = normalize_sucursal(rd.get('sucursal'))
            rd['sucursal_efectiva'] = normalize_sucursal(rd.get('sucursal_efectiva'))
            rows.append(rd)
        return rows
    finally:
        conn.close()

def get_total_pagos_no_registrados(mes=None, sucursal=None):
    """Retorna (suma_montos, cantidad) de pagos no registrados para un mes/sucursal o el histórico."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        where_clauses = []
        params = []
        if mes and mes != 'all':
            where_clauses.append("pnr.fecha LIKE ?")
            params.append(f"{mes}%")
        suc_clause, suc_params = build_pnr_sucursal_filter_sql(sucursal, table_alias='pnr')
        if suc_clause:
            where_clauses.append(suc_clause)
            params.extend(suc_params)
        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
        cursor.execute(f"SELECT SUM(pnr.monto), COUNT(*) FROM pagos_no_registrados pnr {where_sql}", params)
        row = cursor.fetchone()
        tot = float(row[0] or 0) if row else 0.0
        cnt = int(row[1] or 0) if row else 0
        return tot, cnt
    finally:
        conn.close()

def add_pago_no_registrado(fecha, proveedor, monto, motivo='', categoria='', metodo_pago='Efectivo', subcategoria='', sucursal=''):
    """Inserta un pago no registrado en SQLite y asegura que el proveedor quede guardado en el catálogo."""
    import uuid as _uuid
    import datetime as _dt
    now_iso = _dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    rec_uuid = _uuid.uuid4().hex
    
    prov_clean = (proveedor or '').strip()
    cat_clean = (categoria or '').strip()
    subcat_clean = (subcategoria or '').strip()
    suc_clean = normalize_sucursal(sucursal)
    mot_clean = (motivo or '').strip()
    if not mot_clean:
        mot_clean = subcat_clean or cat_clean

    if prov_clean:
        ensure_supplier_exists(prov_clean, categoria=cat_clean, subcategoria=subcat_clean, sucursal=suc_clean)
        
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO pagos_no_registrados (fecha, proveedor, monto, motivo, categoria, subcategoria, sucursal, metodo_pago, uuid, updated_at, sync_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
        ''', (fecha, prov_clean, float(monto or 0), mot_clean, cat_clean, subcat_clean, suc_clean, metodo_pago or 'Efectivo', rec_uuid, now_iso))
        conn.commit()
        new_id = cursor.lastrowid
        return new_id, rec_uuid
    finally:
        conn.close()

def delete_pago_no_registrado(pago_id):
    """Elimina un pago no registrado por ID y retorna su uuid para la sincronización remota."""
    conn = get_connection()
    cursor = conn.cursor()
    doc_uuid = None
    try:
        cursor.execute("SELECT uuid FROM pagos_no_registrados WHERE id = ?", (pago_id,))
        row = cursor.fetchone()
        if row:
            doc_uuid = row['uuid']
            cursor.execute("DELETE FROM pagos_no_registrados WHERE id = ?", (pago_id,))
            conn.commit()
        return doc_uuid
    finally:
        conn.close()

def update_pago_no_registrado(pago_id, fecha, proveedor, monto, motivo='', categoria='', metodo_pago='Efectivo', subcategoria='', sucursal=None):
    """Actualiza un pago no registrado existente."""
    import datetime as _dt
    now_iso = _dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    prov_clean = (proveedor or '').strip()
    cat_clean = (categoria or '').strip()
    subcat_clean = (subcategoria or '').strip()
    suc_clean = normalize_sucursal(sucursal) if sucursal is not None else None
    mot_clean = (motivo or '').strip()
    if not mot_clean:
        mot_clean = subcat_clean or cat_clean

    if prov_clean:
        ensure_supplier_exists(prov_clean, categoria=cat_clean, subcategoria=subcat_clean, sucursal=suc_clean or '')

    conn = get_connection()
    cursor = conn.cursor()
    try:
        if suc_clean is not None:
            cursor.execute('''
                UPDATE pagos_no_registrados
                SET fecha = ?, proveedor = ?, monto = ?, motivo = ?, categoria = ?, subcategoria = ?, sucursal = ?, metodo_pago = ?, updated_at = ?, sync_status = 0
                WHERE id = ?
            ''', (fecha, prov_clean, float(monto or 0), mot_clean, cat_clean, subcat_clean, suc_clean, metodo_pago or 'Efectivo', now_iso, pago_id))
        else:
            cursor.execute('''
                UPDATE pagos_no_registrados
                SET fecha = ?, proveedor = ?, monto = ?, motivo = ?, categoria = ?, subcategoria = ?, metodo_pago = ?, updated_at = ?, sync_status = 0
                WHERE id = ?
            ''', (fecha, prov_clean, float(monto or 0), mot_clean, cat_clean, subcat_clean, metodo_pago or 'Efectivo', now_iso, pago_id))
        conn.commit()
        cursor.execute("SELECT uuid FROM pagos_no_registrados WHERE id = ?", (pago_id,))
        row = cursor.fetchone()
        return row['uuid'] if row else None
    finally:
        conn.close()


# ========================================================
# MOTOR DE STOCK DE NOTAS DE CRÉDITO & PAGOS MÚLTIPLES
# ========================================================

AFIP_NC_CODES = {'3', '8', '13', '21', '53', '03', '08', '003', '008', '013', '021', '053', '112', '113', '114', '203', '208', '213'}

SQL_IS_NC = (
    "(tipo_comprobante IN ('3','8','13','21','53','03','08','003','008','013','021','053','112','113','114','203','208','213') "
    "OR LOWER(tipo_comprobante) LIKE '%credito%' "
    "OR LOWER(tipo_comprobante) LIKE '%nota%cr%' "
    "OR LOWER(tipo_comprobante) = 'nc')"
)

SQL_IS_NC_C = (
    "(c.tipo_comprobante IN ('3','8','13','21','53','03','08','003','008','013','021','053','112','113','114','203','208','213') "
    "OR LOWER(c.tipo_comprobante) LIKE '%credito%' "
    "OR LOWER(c.tipo_comprobante) LIKE '%nota%cr%' "
    "OR LOWER(c.tipo_comprobante) = 'nc')"
)

VALID_PAYMENT_METHODS = ('Efectivo', 'Galicia', 'Mercado Pago', 'Tarjeta crédito', 'Nota de Crédito')


def is_nc_comprobante(tipo):
    t = str(tipo or '').strip().lower()
    return t in AFIP_NC_CODES or ('nota' in t and ('cr' in t or 'credito' in t)) or t == 'nc'


def normalize_cuit(cuit):
    import re as _re
    return _re.sub(r'\D', '', str(cuit or ''))


def get_provider_key(nro_doc_emisor, denominacion_emisor=''):
    """Clave canónica del proveedor: CUIT sin guiones (prioritario) o denominación normalizada."""
    cuit_clean = normalize_cuit(nro_doc_emisor)
    if cuit_clean:
        return f"cuit:{cuit_clean}"
    return f"name:{str(denominacion_emisor or '').strip().upper()}"


def format_comprobante_label(punto_venta, nro_comprobante):
    import re as _re
    pv = _re.sub(r'\D', '', str(punto_venta or ''))
    nro = _re.sub(r'\D', '', str(nro_comprobante or ''))
    if not pv and not nro:
        return ''
    pv_p = pv.zfill(4) if pv else '0000'
    nro_p = nro.zfill(8) if nro else ''
    return f"{pv_p}-{nro_p}" if nro_p else pv_p


def normalize_payment_method(raw_metodo):
    m = str(raw_metodo or '').strip()
    ml = m.lower()
    if not ml:
        return ''
    if ml in ('nota de crédito', 'nota de credito', 'nc', 'nota credito', 'notas de crédito', 'notas de credito'):
        return 'Nota de Crédito'
    if 'cheq' in ml or 'chq' in ml or 'echeq' in ml:
        return 'Cheque'
    if 'efect' in ml or 'caja' in ml or ml == 'm1':
        return 'Efectivo'
    if 'gali' in ml or 'banc' in ml or 'transf' in ml:
        return 'Galicia'
    if 'mercado' in ml or ml in ('mp', 'm2'):
        return 'Mercado Pago'
    if 'tarj' in ml or 'cred' in ml or 'tc' in ml:
        return 'Tarjeta crédito'
    return m


def parse_pagos_detalle(row):
    """
    Devuelve la lista de líneas de pago de una factura.
    Para facturas pagadas en el esquema anterior (sin JSON), sintetiza una única línea.
    """
    import json as _json
    raw_json = row.get('pagos_detalle_json') if isinstance(row, dict) else (row['pagos_detalle_json'] if 'pagos_detalle_json' in row.keys() else '')
    if raw_json:
        try:
            parsed = _json.loads(raw_json)
            if isinstance(parsed, list):
                return parsed
        except Exception:
            pass
    # Fallback para facturas pagadas antes del sistema de pagos múltiples
    is_nc = is_nc_comprobante(row.get('tipo_comprobante') if isinstance(row, dict) else row['tipo_comprobante'])
    estado = row.get('estado') if isinstance(row, dict) else row['estado']
    if not is_nc and estado == 'Pagado':
        metodo = normalize_payment_method(row.get('metodo_pago') if isinstance(row, dict) else row['metodo_pago'])
        monto = float((row.get('imp_total') if isinstance(row, dict) else row['imp_total']) or 0)
        fecha_acred = (row.get('fecha_acreditacion') if isinstance(row, dict) else (row['fecha_acreditacion'] if 'fecha_acreditacion' in row.keys() else '')) or ''
        if metodo:
            entry = {"metodo": metodo, "monto": round(monto, 2)}
            if metodo == 'Cheque' and fecha_acred:
                entry["fecha_acreditacion"] = str(fecha_acred).strip()
            return [entry]
    return []


def get_nc_saldo_disponible(row):
    """Retorna el saldo disponible de una Nota de Crédito (0 si no es NC o ya está Aplicada/Pagado/Descartada/Anulada)."""
    tipo = row.get('tipo_comprobante') if isinstance(row, dict) else row['tipo_comprobante']
    if not is_nc_comprobante(tipo):
        return 0.0
    estado = str((row.get('estado') if isinstance(row, dict) else row['estado']) or 'Pendiente').strip()
    if estado in ('Aplicada', 'Pagado', 'Descartada', 'Anulada'):
        return 0.0
    imp = float((row.get('imp_total') if isinstance(row, dict) else row['imp_total']) or 0)
    aplicado = float((row.get('monto_aplicado') if isinstance(row, dict) else (row['monto_aplicado'] if 'monto_aplicado' in row.keys() else 0)) or 0)
    saldo = round(imp - aplicado, 2)
    return saldo if saldo > 0.009 else 0.0


def get_available_ncs_for_provider(conn, nro_doc_emisor, denominacion_emisor='', mes=None):
    """
    Busca Notas de Crédito disponibles exclusivamente del MISMO proveedor (emparejado por CUIT limpio
    o denominación), ordenadas FIFO (fecha_emision ASC, id ASC).
    - Si `mes` es un período específico ('YYYY-MM'), devuelve solo las NC de ese mes.
    - Si `mes` es None, '' o 'all', devuelve las NC disponibles de todos los meses.
    Excluye estrictamente las NC Aplicadas, Pagadas (históricas), Descartadas o Anuladas.
    Retorna (total_disponible, lista_de_ncs).
    """
    target_key = get_provider_key(nro_doc_emisor, denominacion_emisor)
    mes_clean = str(mes or '').strip()
    filter_by_mes = bool(mes_clean and mes_clean != 'all')
    cursor = conn.cursor()
    cursor.execute(f'''
        SELECT * FROM arca_compras_csv
        WHERE {SQL_IS_NC}
          AND estado NOT IN ('Aplicada', 'Pagado', 'Descartada', 'Anulada')
        ORDER BY fecha_emision ASC, id ASC
    ''')
    ncs = []
    total_stock = 0.0
    for r in cursor.fetchall():
        rd = dict(r)
        if get_provider_key(rd.get('nro_doc_emisor'), rd.get('denominacion_emisor')) != target_key:
            continue
        nc_mes_val = str(rd.get('mes') or '').strip() or str(rd.get('fecha_emision') or '').strip()[:7]
        if filter_by_mes and nc_mes_val != mes_clean:
            continue
        saldo = get_nc_saldo_disponible(rd)
        if saldo <= 0.009:
            continue
        imp = round(float(rd.get('imp_total') or 0), 2)
        aplicado = round(float(rd.get('monto_aplicado') or 0), 2)
        ncs.append({
            "id": rd['id'],
            "uuid": rd.get('uuid') or '',
            "fecha_emision": rd.get('fecha_emision') or '',
            "mes": nc_mes_val,
            "denominacion_emisor": rd.get('denominacion_emisor') or '',
            "nro_doc_emisor": rd.get('nro_doc_emisor') or '',
            "punto_venta": rd.get('punto_venta') or '',
            "nro_comprobante": rd.get('nro_comprobante') or '',
            "comprobante": format_comprobante_label(rd.get('punto_venta'), rd.get('nro_comprobante')),
            "tipo_comprobante": rd.get('tipo_comprobante') or '',
            "imp_total": imp,
            "monto_aplicado": aplicado,
            "saldo_disponible": saldo,
            "estado": rd.get('estado') or 'Pendiente'
        })
        total_stock = round(total_stock + saldo, 2)
    return total_stock, ncs


def get_available_ncs_split_by_month(conn, nro_doc_emisor, denominacion_emisor='', mes=None):
    """
    Obtiene el stock disponible de NC de un proveedor separado en:
      - `ncs_mes` / `total_mes`: NC pertenecientes al mes seleccionado (prioritarias por defecto)
      - `ncs_otros_meses` / `total_otros_meses`: NC de otros períodos (opcionales)
      - `ncs_priorizadas`: primero las del mes seleccionado (FIFO) y luego las de otros meses (FIFO)
    Si `mes` es vacío o 'all', todas las NC disponibles figuran en `ncs_mes` y `ncs_otros_meses` queda vacío.
    """
    mes_clean = str(mes or '').strip()
    total_todos, all_ncs = get_available_ncs_for_provider(conn, nro_doc_emisor, denominacion_emisor, mes=None)

    if not mes_clean or mes_clean == 'all':
        ncs_mes = [dict(nc, es_otro_mes=False) for nc in all_ncs]
        return {
            "mes": "all",
            "total_mes": total_todos,
            "ncs_mes": ncs_mes,
            "total_otros_meses": 0.0,
            "ncs_otros_meses": [],
            "total_todos": total_todos,
            "ncs_priorizadas": ncs_mes
        }

    ncs_mes = []
    ncs_otros = []
    total_mes = 0.0
    total_otros = 0.0
    for nc in all_ncs:
        nc_m = str(nc.get('mes') or '').strip() or str(nc.get('fecha_emision') or '').strip()[:7]
        if nc_m == mes_clean:
            ncs_mes.append(dict(nc, es_otro_mes=False))
            total_mes = round(total_mes + float(nc.get('saldo_disponible') or 0), 2)
        else:
            ncs_otros.append(dict(nc, es_otro_mes=True))
            total_otros = round(total_otros + float(nc.get('saldo_disponible') or 0), 2)

    return {
        "mes": mes_clean,
        "total_mes": total_mes,
        "ncs_mes": ncs_mes,
        "total_otros_meses": total_otros,
        "ncs_otros_meses": ncs_otros,
        "total_todos": total_todos,
        "ncs_priorizadas": ncs_mes + ncs_otros
    }


def get_pending_invoices_for_provider(conn, nro_doc_emisor, denominacion_emisor='', mes=None, sucursal=None):
    """
    Obtiene todas las facturas pendientes (no NC, no Pagadas, no Descartadas y con imp_total > 0)
    exclusivamente del MISMO proveedor (CUIT normalizado prioritario o denominación),
    filtradas opcionalmente por mes y sucursal, ordenadas estrictamente de más antigua a más actual
    (fecha_emision ASC, id ASC).
    Retorna (total_pendiente, lista_de_facturas).
    """
    target_key = get_provider_key(nro_doc_emisor, denominacion_emisor)
    cursor = conn.cursor()
    where_clauses = [
        f"NOT {SQL_IS_NC_C}",
        "COALESCE(c.estado, 'Pendiente') NOT IN ('Pagado', 'Descartada', 'Anulada')",
        "COALESCE(c.imp_total, 0) > 0.009"
    ]
    params = []
    mes_clean = str(mes or '').strip()
    if mes_clean and mes_clean != 'all':
        where_clauses.append("c.mes = ?")
        params.append(mes_clean)
    suc_clause, suc_params = build_arca_sucursal_filter_sql(sucursal, table_alias='c')
    if suc_clause:
        where_clauses.append(suc_clause)
        params.extend(suc_params)
    where_sql = " AND ".join(where_clauses)
    cursor.execute(f'''
        SELECT c.* FROM arca_compras_csv c
        WHERE {where_sql}
        ORDER BY c.fecha_emision ASC, c.id ASC
    ''', params)

    facturas = []
    total_pend = 0.0
    for r in cursor.fetchall():
        rd = dict(r)
        if get_provider_key(rd.get('nro_doc_emisor'), rd.get('denominacion_emisor')) != target_key:
            continue
        imp = round(float(rd.get('imp_total') or 0), 2)
        if imp <= 0.009:
            continue
        facturas.append({
            "id": rd['id'],
            "uuid": rd.get('uuid') or '',
            "fecha_emision": rd.get('fecha_emision') or '',
            "mes": rd.get('mes') or '',
            "denominacion_emisor": rd.get('denominacion_emisor') or '',
            "nro_doc_emisor": rd.get('nro_doc_emisor') or '',
            "punto_venta": rd.get('punto_venta') or '',
            "nro_comprobante": rd.get('nro_comprobante') or '',
            "comprobante": format_comprobante_label(rd.get('punto_venta'), rd.get('nro_comprobante')),
            "tipo_comprobante": rd.get('tipo_comprobante') or '',
            "imp_total": imp,
            "total_iva": round(float(rd.get('total_iva') or 0), 2),
            "factura_recibida": int(rd.get('factura_recibida') or 0),
            "estado": rd.get('estado') or 'Pendiente'
        })
        total_pend = round(total_pend + imp, 2)
    return total_pend, facturas


def find_exact_nc_invoice_matches(facturas, ncs):
    """
    Detecta emparejamientos 1:1 exactos (al centavo, <= $0.005) entre facturas pendientes y
    Notas de Crédito disponibles en orden cronológico ASC, evitando fraccionamientos innecesarios.
    """
    used_nc_ids = set()
    matches = []
    for fc in (facturas or []):
        fc_imp = round(float(fc.get('imp_total') or 0), 2)
        if fc_imp <= 0.009:
            continue
        for nc in (ncs or []):
            nc_id = nc.get('id')
            if nc_id in used_nc_ids:
                continue
            nc_saldo = round(float(nc.get('saldo_disponible') or 0), 2)
            if abs(nc_saldo - fc_imp) <= 0.005:
                used_nc_ids.add(nc_id)
                matches.append({
                    "factura_id": fc.get('id'),
                    "nc_id": nc_id,
                    "monto": fc_imp
                })
                break
    return matches


def get_all_providers_nc_stock(conn):
    """
    Calcula el stock total de NC disponible por proveedor (clave canónica CUIT/nombre)
    en todos los meses en una única consulta.
    """
    cursor = conn.cursor()
    cursor.execute(f'''
        SELECT id, uuid, fecha_emision, mes, punto_venta, nro_comprobante, tipo_comprobante,
               nro_doc_emisor, denominacion_emisor, imp_total, monto_aplicado, estado
        FROM arca_compras_csv
        WHERE {SQL_IS_NC}
          AND estado NOT IN ('Aplicada', 'Pagado', 'Descartada', 'Anulada')
        ORDER BY fecha_emision ASC, id ASC
    ''')
    stock_map = {}
    for r in cursor.fetchall():
        rd = dict(r)
        saldo = get_nc_saldo_disponible(rd)
        if saldo <= 0.009:
            continue
        pkey = get_provider_key(rd.get('nro_doc_emisor'), rd.get('denominacion_emisor'))
        if pkey not in stock_map:
            stock_map[pkey] = {
                "provider_key": pkey,
                "nro_doc_emisor": rd.get('nro_doc_emisor') or '',
                "denominacion_emisor": rd.get('denominacion_emisor') or '',
                "total_disponible": 0.0,
                "cantidad": 0,
                "ncs": []
            }
        entry = stock_map[pkey]
        entry["total_disponible"] = round(entry["total_disponible"] + saldo, 2)
        entry["cantidad"] += 1
        entry["ncs"].append({
            "id": rd['id'],
            "uuid": rd.get('uuid') or '',
            "fecha_emision": rd.get('fecha_emision') or '',
            "mes": rd.get('mes') or '',
            "comprobante": format_comprobante_label(rd.get('punto_venta'), rd.get('nro_comprobante')),
            "imp_total": round(float(rd.get('imp_total') or 0), 2),
            "monto_aplicado": round(float(rd.get('monto_aplicado') or 0), 2),
            "saldo_disponible": saldo,
            "estado": rd.get('estado') or 'Pendiente'
        })
    return stock_map


def compute_suppliers_health_map(conn, mes=None):
    """
    Calcula el indicador semáforo de salud financiera por proveedor (provider_key) en una sola pasada SQL:
      - Evalúa únicamente facturas reales (excluye Notas de Crédito, Anuladas y Descartadas).
      - Peso del proveedor: promedio de facturas por mes activo (tope 3.0), considerando proveedor con peso
        si promedia >= 2.0 facturas/mes o facturó >= 3 veces en el mes consultado.
      - Proveedores marcados como `es_contrafactura = 1` (pago contrafactura en la entrega o crédito/débito
        automático) salen de la cuenta crítica del semáforo y siempre se muestran en `gris` sin alterar su
        estado contable `Pendiente` (para asignar método de pago luego).
      - Escala global de colores:
          * gris:     marcado como contrafactura/automático, o sin peso recurrente (eventual con <= 3 impagas)
          * negro:    > 3 facturas impagas acumuladas en todos los meses (alerta crónica prioritaria)
          * rojo:     3 facturas impagas totales (proveedor con peso)
          * amarillo: 2 facturas impagas totales (proveedor con peso)
          * verde:    0 o 1 factura impaga total (al día, proveedor con peso)
    """
    cur = conn.cursor()

    # Proveedores excluidos del semáforo por pago contrafactura / crédito automático
    cf_pkeys = set()
    cf_names = set()
    try:
        cur.execute("""
            SELECT nombre, cuit
            FROM proveedores
            WHERE COALESCE(is_deleted, 0) = 0 AND COALESCE(es_contrafactura, 0) = 1
        """)
        for pr in cur.fetchall():
            p_nom = (pr['nombre'] or '').strip()
            p_cuit = (pr['cuit'] or '').strip()
            pk1 = get_provider_key(p_cuit, p_nom)
            if pk1:
                cf_pkeys.add(pk1)
            pk2 = get_provider_key('', p_nom)
            if pk2:
                cf_pkeys.add(pk2)
            if p_nom:
                cf_names.add(p_nom.lower())
    except Exception:
        pass

    cur.execute("""
        SELECT mes, fecha_emision, nro_doc_emisor, denominacion_emisor, tipo_comprobante, estado, imp_total
        FROM arca_compras_csv
        WHERE COALESCE(estado, 'Pendiente') NOT IN ('Anulada', 'Descartada')
    """)

    mes_clean = str(mes or '').strip()
    has_target_mes = bool(mes_clean and mes_clean != 'all')
    agg = {}

    for r in cur.fetchall():
        if is_nc_comprobante(r['tipo_comprobante']):
            continue
        est = str(r['estado'] or 'Pendiente').strip()
        if est in ('Anulada', 'Descartada'):
            continue
        pkey = get_provider_key(r['nro_doc_emisor'], r['denominacion_emisor'])
        if not pkey:
            continue

        m_val = (str(r['mes'] or '').strip() or str(r['fecha_emision'] or '').strip()[:7])[:7]
        imp = float(r['imp_total'] or 0.0)
        denom_low = (r['denominacion_emisor'] or '').strip().lower()

        rec = agg.get(pkey)
        if rec is None:
            rec = {
                'months': {},
                'pend_by_month': {},
                'pend_monto_by_month': {},
                'names': set(),
                'total_fc': 0,
                'pend_total': 0,
                'pend_monto': 0.0,
            }
            agg[pkey] = rec

        if denom_low:
            rec['names'].add(denom_low)

        rec['total_fc'] += 1
        if m_val:
            rec['months'][m_val] = rec['months'].get(m_val, 0) + 1

        if est != 'Pagado':
            rec['pend_total'] += 1
            rec['pend_monto'] += imp
            if m_val:
                rec['pend_by_month'][m_val] = rec['pend_by_month'].get(m_val, 0) + 1
                rec['pend_monto_by_month'][m_val] = rec['pend_monto_by_month'].get(m_val, 0.0) + imp

    health_map = {}
    for pkey, rec in agg.items():
        meses_activos = max(1, len(rec['months']))
        avg_m = rec['total_fc'] / meses_activos
        if has_target_mes:
            fc_mes = rec['months'].get(mes_clean, 0)
            pend_mes = rec['pend_by_month'].get(mes_clean, 0)
        else:
            last_m = max(rec['months'].keys()) if rec['months'] else ''
            fc_mes = rec['months'].get(last_m, 0) if last_m else 0
            pend_mes = rec['pend_by_month'].get(last_m, 0) if last_m else 0

        peso = round(min(3.0, max(avg_m, float(fc_mes) if fc_mes >= 3 else 0.0)), 1)
        tiene_peso = (avg_m >= 2.0) or (fc_mes >= 3)
        pt = rec['pend_total']
        is_cf = (pkey in cf_pkeys) or any(nm in cf_names for nm in rec['names'])

        if is_cf:
            color = 'gris'
            label = 'Contrafactura / Automático'
        elif pt > 3:
            color = 'negro'
            label = f'Alerta crónica ({pt} impagas)'
        elif not tiene_peso:
            color = 'gris'
            label = 'Proveedor eventual'
        elif pt == 3:
            color = 'rojo'
            label = 'Crítico (3 impagas)'
        elif pt == 2:
            color = 'amarillo'
            label = 'Atención (2 impagas)'
        else:
            color = 'verde'
            label = 'Al día' if pt == 0 else 'Al día (1 pendiente)'

        pend_por_mes = [
            {
                'mes': mk,
                'cantidad': rec['pend_by_month'][mk],
                'monto': round(rec['pend_monto_by_month'].get(mk, 0.0), 2),
            }
            for mk in sorted(rec['pend_by_month'].keys())
        ]

        health_map[pkey] = {
            'color': color,
            'label': label,
            'es_contrafactura': is_cf,
            'tiene_peso': tiene_peso,
            'peso': peso,
            'promedio_mensual': round(avg_m, 2),
            'meses_activos': meses_activos,
            'total_facturas': rec['total_fc'],
            'facturas_mes': fc_mes,
            'pendientes_mes': pend_mes,
            'pendientes_total': pt,
            'pendientes_monto': round(rec['pend_monto'], 2),
            'pendientes_por_mes': pend_por_mes,
        }

    return health_map


def enrich_and_summarize_arca_rows(conn, rows, mes=None, sucursal=None):
    """
    Enriquece cada fila de arca_compras_csv con metadata de NC/pagos múltiples, sucursal del proveedor,
    semáforo de salud del proveedor y calcula el resumen contable exacto compatible con:
      - Pagos múltiples + uso de stock de NC del mismo proveedor (estado 'Aplicada' / 'Parcial')
      - Comprobantes históricos (Ene–Jul 2026) con NC en estado 'Pagado' sin duplicar restas
      - Filtrado global opcional por sucursal ('Pinamar' / 'Leloir')
    """
    stock_map = get_all_providers_nc_stock(conn)
    health_map = compute_suppliers_health_map(conn, mes=mes)
    default_health = {
        'color': 'gris',
        'label': 'Proveedor eventual',
        'es_contrafactura': False,
        'tiene_peso': False,
        'peso': 0.0,
        'promedio_mensual': 0.0,
        'meses_activos': 0,
        'total_facturas': 0,
        'facturas_mes': 0,
        'pendientes_mes': 0,
        'pendientes_total': 0,
        'pendientes_monto': 0.0,
        'pendientes_por_mes': [],
    }

    # Mapa de sucursales por proveedor (CUIT limpio y nombre normalizado) para enriquecimiento rápido
    prov_suc_by_cuit = {}
    prov_suc_by_name = {}
    try:
        cur_ps = conn.cursor()
        cur_ps.execute("""
            SELECT nombre, cuit, sucursal FROM proveedores
            WHERE is_deleted = 0 AND TRIM(COALESCE(sucursal, '')) != ''
            ORDER BY id ASC
        """)
        for pr in cur_ps.fetchall():
            suc_n = normalize_sucursal(pr['sucursal'])
            if not suc_n:
                continue
            p_nom_l = str(pr['nombre'] or '').strip().lower()
            p_cuit_d = normalize_cuit(pr['cuit'])
            if p_cuit_d and p_cuit_d not in prov_suc_by_cuit:
                prov_suc_by_cuit[p_cuit_d] = suc_n
            if p_nom_l and p_nom_l not in prov_suc_by_name:
                prov_suc_by_name[p_nom_l] = suc_n
    except Exception:
        pass

    salud_resumen_rows = {'negro': 0, 'rojo': 0, 'amarillo': 0, 'verde': 0, 'gris': 0}
    salud_resumen_provs = {'negro': set(), 'rojo': set(), 'amarillo': set(), 'verde': set(), 'gris': set()}

    for r in rows:
        is_nc = is_nc_comprobante(r.get('tipo_comprobante'))
        r['is_nc'] = is_nc
        pkey = get_provider_key(r.get('nro_doc_emisor'), r.get('denominacion_emisor'))
        r['provider_key'] = pkey
        h_info = health_map.get(pkey) or default_health
        r['salud_proveedor'] = h_info
        h_color = h_info.get('color', 'gris')
        if h_color in salud_resumen_rows:
            salud_resumen_rows[h_color] += 1
            if pkey:
                salud_resumen_provs[h_color].add(pkey)
        r['comprobante_fmt'] = format_comprobante_label(r.get('punto_venta'), r.get('nro_comprobante'))
        c_cuit_d = normalize_cuit(r.get('nro_doc_emisor'))
        c_nom_l = str(r.get('denominacion_emisor') or '').strip().lower()
        prov_suc = prov_suc_by_cuit.get(c_cuit_d) or prov_suc_by_name.get(c_nom_l) or ''
        r['proveedor_sucursal'] = prov_suc
        cat_pago_clean = str(r.get('categoria_pago') or '').strip()
        r['sucursal_efectiva'] = cat_pago_clean if cat_pago_clean in ('Pinamar', 'Leloir') else ('' if cat_pago_clean == 'Socios' else prov_suc)

        if is_nc:
            imp = round(float(r.get('imp_total') or 0), 2)
            aplicado = round(float(r.get('monto_aplicado') or 0), 2)
            saldo = get_nc_saldo_disponible(r)
            r['monto_aplicado'] = aplicado
            r['saldo_disponible'] = saldo
            parsed_nc_det = parse_pagos_detalle(r)
            r['nc_aplicaciones_facturas'] = parsed_nc_det
            r['anulacion_ref'] = parsed_nc_det[0] if (r.get('estado') == 'Anulada' and parsed_nc_det) else None
            r['pagos_detalle'] = []
            r['nc_monto_aplicado'] = 0.0
            r['proveedor_nc_stock'] = stock_map.get(pkey, {}).get('total_disponible', 0.0)
        else:
            pagos_det = parse_pagos_detalle(r)
            r['pagos_detalle'] = pagos_det
            r['anulacion_ref'] = pagos_det[0] if (r.get('estado') == 'Anulada' and pagos_det) else None
            # Fecha de acreditación para pagos con Cheque
            cheque_dates = [
                str(p.get('fecha_acreditacion') or '').strip()
                for p in pagos_det
                if normalize_payment_method(p.get('metodo')) == 'Cheque' and str(p.get('fecha_acreditacion') or '').strip()
            ]
            row_acred = str(r.get('fecha_acreditacion') or '').strip()
            r['cheque_fecha_acreditacion'] = cheque_dates[0] if cheque_dates else row_acred
            r['cheque_fechas_acreditacion'] = cheque_dates if cheque_dates else ([row_acred] if row_acred else [])
            nc_usado = float(r.get('nc_monto_aplicado') or 0)
            if nc_usado <= 0 and pagos_det:
                nc_usado = sum(
                    float(p.get('monto') or 0)
                    for p in pagos_det
                    if normalize_payment_method(p.get('metodo')) == 'Nota de Crédito'
                )
            r['nc_monto_aplicado'] = round(nc_usado, 2)
            r['monto_aplicado'] = 0.0
            r['saldo_disponible'] = 0.0
            prov_info = stock_map.get(pkey)
            if prov_info:
                stock_global = round(float(prov_info.get('total_disponible') or 0), 2)
                if mes and mes != 'all':
                    mes_ncs = [
                        n for n in (prov_info.get('ncs') or [])
                        if (str(n.get('mes') or '').strip() or str(n.get('fecha_emision') or '').strip()[:7]) == mes
                    ]
                    stock_mes = round(sum(float(n.get('saldo_disponible') or 0) for n in mes_ncs), 2)
                    stock_otros = round(max(0.0, stock_global - stock_mes), 2)
                    r['proveedor_nc_stock'] = stock_mes
                    r['proveedor_nc_count'] = len(mes_ncs)
                    r['proveedor_nc_stock_otros_meses'] = stock_otros
                    r['proveedor_nc_count_otros_meses'] = max(0, int(prov_info.get('cantidad') or 0) - len(mes_ncs))
                    r['proveedor_nc_stock_global'] = stock_global
                else:
                    r['proveedor_nc_stock'] = stock_global
                    r['proveedor_nc_count'] = int(prov_info.get('cantidad') or 0)
                    r['proveedor_nc_stock_otros_meses'] = 0.0
                    r['proveedor_nc_count_otros_meses'] = 0
                    r['proveedor_nc_stock_global'] = stock_global
            else:
                r['proveedor_nc_stock'] = 0.0
                r['proveedor_nc_count'] = 0
                r['proveedor_nc_stock_otros_meses'] = 0.0
                r['proveedor_nc_count_otros_meses'] = 0
                r['proveedor_nc_stock_global'] = 0.0

    # Filtrar filas activas en el registro contable (excluir NC en estado 'Descartada')
    active_rows = [r for r in rows if r.get('estado') != 'Descartada']
    ncs_descartadas_rows = [r for r in rows if r['is_nc'] and r.get('estado') == 'Descartada']

    # Totales Bruto, NC y Neto Facturado ARCA (excluyendo NC descartadas)
    total_bruto = sum(float(r.get('imp_total') or 0) for r in active_rows if not r['is_nc'])
    total_nc = sum(float(r.get('imp_total') or 0) for r in active_rows if r['is_nc'])
    total_neto = total_bruto - total_nc

    total_iva_bruto = sum(float(r.get('total_iva') or 0) for r in active_rows if not r['is_nc'])
    total_iva_nc = sum(float(r.get('total_iva') or 0) for r in active_rows if r['is_nc'])
    total_iva_neto = total_iva_bruto - total_iva_nc

    # Facturas reales (NO incluir Notas de Crédito ni facturas Anuladas como "facturas por pagar")
    facturas_pagadas = [r for r in active_rows if not r['is_nc'] and r.get('estado') == 'Pagado']
    facturas_anuladas = [r for r in active_rows if not r['is_nc'] and r.get('estado') == 'Anulada']
    facturas_pendientes = [r for r in active_rows if not r['is_nc'] and r.get('estado') not in ('Pagado', 'Anulada')]
    ncs_periodo = [r for r in active_rows if r['is_nc']]
    ncs_anuladas = [r for r in ncs_periodo if r.get('estado') == 'Anulada']
    ncs_legacy_pagadas = [r for r in ncs_periodo if r.get('estado') == 'Pagado']

    pagados_count = len(facturas_pagadas)
    pendientes_count = len(facturas_pendientes)

    pagados_bruto_facturas = sum(float(r.get('imp_total') or 0) for r in facturas_pagadas)
    pagados_con_nc_total = sum(float(r.get('nc_monto_aplicado') or 0) for r in facturas_pagadas)
    legacy_nc_pagadas_total = sum(float(r.get('imp_total') or 0) for r in ncs_legacy_pagadas)

    # Desembolso neto real pagado (excluyendo el monto compensado con NC; y en meses históricos Ene-Jul restando las NC legacy en 'Pagado')
    pagados_total = (pagados_bruto_facturas - pagados_con_nc_total) - legacy_nc_pagadas_total

    # Deuda pendiente real: suma de facturas impagas (NUNCA se distorsiona a $0 por NC pendientes)
    pendientes_bruto = sum(float(r.get('imp_total') or 0) for r in facturas_pendientes)
    pendientes_nc_periodo = sum(float(r.get('saldo_disponible') or 0) for r in ncs_periodo)
    pendientes_total = pendientes_bruto

    # Contadores de NC y retroactivas (excluyendo descartadas del cómputo contable activo)
    retroactivas_count = sum(1 for r in active_rows if r.get('es_retroactiva') == 1)
    nc_count = len(ncs_periodo)
    nc_aplicadas_count = sum(1 for r in ncs_periodo if r.get('estado') in ('Aplicada', 'Pagado'))
    nc_parciales_count = sum(1 for r in ncs_periodo if r.get('estado') == 'Parcial')
    nc_disponibles_count = sum(1 for r in ncs_periodo if float(r.get('saldo_disponible') or 0) > 0.009)
    nc_descartadas_count = len(ncs_descartadas_rows)
    nc_descartadas_total = round(sum(float(r.get('imp_total') or 0) for r in ncs_descartadas_rows), 2)
    nc_stock_global_total = round(sum(v['total_disponible'] for v in stock_map.values()), 2)
    nc_stock_global_count = sum(v['cantidad'] for v in stock_map.values())

    # Desglose por método de pago (soporta pagos múltiples + Nota de Crédito + Cheque)
    pagos_por_metodo = {
        "Efectivo": 0.0,
        "Galicia": 0.0,
        "Mercado Pago": 0.0,
        "Tarjeta crédito": 0.0,
        "Cheque": 0.0,
        "Nota de Crédito": 0.0
    }

    today_str = __import__('datetime').date.today().strftime('%Y-%m-%d')
    cheques_pend_count = 0
    cheques_pend_total = 0.0

    for r in facturas_pagadas:
        detalles = r.get('pagos_detalle') or []
        if detalles:
            for p in detalles:
                m_norm = normalize_payment_method(p.get('metodo'))
                m_val = float(p.get('monto') or 0)
                if m_norm in pagos_por_metodo:
                    pagos_por_metodo[m_norm] += m_val
                if m_norm == 'Cheque':
                    f_ac = str(p.get('fecha_acreditacion') or r.get('fecha_acreditacion') or '').strip()
                    if f_ac and f_ac > today_str:
                        cheques_pend_count += 1
                        cheques_pend_total += m_val
        else:
            m_norm = normalize_payment_method(r.get('metodo_pago'))
            if m_norm in pagos_por_metodo:
                pagos_por_metodo[m_norm] += float(r.get('imp_total') or 0)
            if m_norm == 'Cheque':
                f_ac = str(r.get('fecha_acreditacion') or '').strip()
                if f_ac and f_ac > today_str:
                    cheques_pend_count += 1
                    cheques_pend_total += float(r.get('imp_total') or 0)

    # Compatibilidad con NC legacy marcadas como 'Pagado' (Ene-Jul 2026)
    for r in ncs_legacy_pagadas:
        m_norm = normalize_payment_method(r.get('metodo_pago'))
        if m_norm in pagos_por_metodo and m_norm != 'Nota de Crédito':
            pagos_por_metodo[m_norm] -= float(r.get('imp_total') or 0)

    for k in pagos_por_metodo:
        pagos_por_metodo[k] = round(pagos_por_metodo[k], 2)

    # Desglose por categoría de pago (neto desembolsado real, excluyendo porción NC)
    pagos_por_categoria = {
        "Pinamar": 0.0,
        "Leloir": 0.0,
        "Socios": 0.0,
        "Sin Categorizar": 0.0
    }
    for r in facturas_pagadas:
        cat = r.get('categoria_pago') if r.get('categoria_pago') in ('Pinamar', 'Leloir', 'Socios') else 'Sin Categorizar'
        net_paid = float(r.get('imp_total') or 0) - float(r.get('nc_monto_aplicado') or 0)
        pagos_por_categoria[cat] += net_paid

    for r in ncs_legacy_pagadas:
        cat = r.get('categoria_pago') if r.get('categoria_pago') in ('Pinamar', 'Leloir', 'Socios') else 'Sin Categorizar'
        pagos_por_categoria[cat] -= float(r.get('imp_total') or 0)

    for k in pagos_por_categoria:
        pagos_por_categoria[k] = round(pagos_por_categoria[k], 2)

    # Pagos No Registrados del período (respetando filtro global de sucursal si aplica)
    cursor = conn.cursor()
    pnr_where = []
    pnr_params = []
    if mes and mes != 'all':
        pnr_where.append("pnr.fecha LIKE ?")
        pnr_params.append(f"{mes}%")
    pnr_suc_clause, pnr_suc_params = build_pnr_sucursal_filter_sql(sucursal, table_alias='pnr')
    if pnr_suc_clause:
        pnr_where.append(pnr_suc_clause)
        pnr_params.extend(pnr_suc_params)
    pnr_where_sql = ("WHERE " + " AND ".join(pnr_where)) if pnr_where else ""
    cursor.execute(f"SELECT SUM(pnr.monto), COUNT(*) FROM pagos_no_registrados pnr {pnr_where_sql}", pnr_params)
    pnr_row = cursor.fetchone()
    total_no_registrados = float(pnr_row[0] or 0) if pnr_row else 0.0
    cantidad_no_registrados = int(pnr_row[1] or 0) if pnr_row else 0
    total_consolidado = total_neto + total_no_registrados

    return {
        "resumen": {
            "total_compras": len(active_rows),
            "total_facturas": len(active_rows) - nc_count,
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
            "pendientes": pendientes_count,
            "pendientes_total": round(pendientes_total, 2),
            "pendientes_bruto": round(pendientes_bruto, 2),
            "pendientes_nc": round(pendientes_nc_periodo, 2),
            "pagados": pagados_count,
            "pagados_total": round(pagados_total, 2),
            "pagados_bruto": round(pagados_bruto_facturas, 2),
            "pagados_nc": round(pagados_con_nc_total + legacy_nc_pagadas_total, 2),
            "pagados_con_nc": round(pagados_con_nc_total, 2),
            "retroactivas": retroactivas_count,
            "notas_credito": nc_count,
            "nc_aplicadas": nc_aplicadas_count,
            "nc_parciales": nc_parciales_count,
            "nc_disponibles": nc_disponibles_count,
            "nc_disponibles_total": round(pendientes_nc_periodo, 2),
            "nc_descartadas": nc_descartadas_count,
            "nc_descartadas_total": nc_descartadas_total,
            "anuladas_facturas": len(facturas_anuladas),
            "anuladas_ncs": len(ncs_anuladas),
            "anuladas_total": round(sum(float(r.get('imp_total') or 0) for r in facturas_anuladas), 2),
            "nc_stock_global_total": nc_stock_global_total,
            "nc_stock_global_count": nc_stock_global_count,
            "cheques_pendientes_acreditacion_count": cheques_pend_count,
            "cheques_pendientes_acreditacion_total": round(cheques_pend_total, 2),
            "pagos_por_metodo": pagos_por_metodo,
            "pagos_por_categoria": pagos_por_categoria
        },
        "nc_stock_por_proveedor": stock_map,
        "salud_proveedores_resumen": {
            "comprobantes": salud_resumen_rows,
            "proveedores": {k: len(v) for k, v in salud_resumen_provs.items()},
        },
    }


def registrar_pago_arca(item_id, pagos_input=None, metodo_pago='', categoria_pago='', fecha_pago='', require_categoria=True, fecha_acreditacion='', incluir_otros_meses=False, nc_mes=''):
    """
    Registra el pago de una factura ARCA soportando:
      - Pago simple (un método) o múltiple (ej: NC $25.000 + Tarjeta crédito $75.000 o Cheque con Fecha de Acreditación)
      - Uso de Notas de Crédito exclusivamente del MISMO proveedor y por defecto del MISMO mes seleccionado
        (con opción explícita `incluir_otros_meses=True` para habilitar stock de otros meses, siempre priorizando el mes actual)
      - Transición automática de estado de las NC consumidas a 'Parcial' o 'Aplicada'
      - Paso obligatorio de 'Fecha de Acreditación al proveedor' cuando se abona con Cheque
    Todo dentro de una transacción atómica en SQLite con marcas sync_status=0 para Firebase.
    """
    import json as _json
    import re as _re
    import datetime as _dt

    now_iso = _dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    fecha_pago = (fecha_pago or _dt.datetime.now().strftime('%Y-%m-%d')).strip()
    fecha_acreditacion_top = str(fecha_acreditacion or '').strip()
    categoria_pago = str(categoria_pago or '').strip()

    if require_categoria and categoria_pago not in ('Pinamar', 'Leloir', 'Socios'):
        return {"success": False, "status_code": 400, "message": "Debe seleccionar una Categoría de Pago obligatoria (Pinamar, Leloir o Socios)."}

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM arca_compras_csv WHERE id = ?", (item_id,))
        row = cursor.fetchone()
        if not row:
            return {"success": False, "status_code": 404, "message": "Comprobante no encontrado."}

        inv = dict(row)
        if is_nc_comprobante(inv.get('tipo_comprobante')):
            return {
                "success": False,
                "status_code": 400,
                "message": "Las Notas de Crédito no se pagan directamente: quedan en el stock del proveedor y se aplican al pagar una factura de ese mismo proveedor."
            }

        if inv.get('estado') == 'Pagado':
            return {"success": False, "status_code": 400, "message": "Esta factura ya está marcada como Pagada. Si desea modificar el pago, primero deshágalo."}
        if inv.get('estado') == 'Anulada':
            return {"success": False, "status_code": 400, "message": "Esta factura figura como Anulada por una Nota de Crédito del mismo importe. Si corresponde pagarla, primero deshacé la anulación."}

        imp_total = round(float(inv.get('imp_total') or 0), 2)
        if imp_total <= 0:
            return {"success": False, "status_code": 400, "message": "El importe de la factura no es válido."}

        # Normalizar lista de pagos (soporta formato múltiple `pagos_input` y formato simple `metodo_pago`)
        raw_lines = []
        if pagos_input and isinstance(pagos_input, list) and len(pagos_input) > 0:
            raw_lines = pagos_input
        elif metodo_pago:
            single_line = {"metodo": metodo_pago, "monto": imp_total}
            if fecha_acreditacion_top:
                single_line["fecha_acreditacion"] = fecha_acreditacion_top
            raw_lines = [single_line]
        else:
            return {"success": False, "status_code": 400, "message": "Debe especificar al menos un Método de Pago."}

        # Agrupar / validar líneas (Cheques con distinta fecha de acreditación se mantienen separados)
        ordered_methods = []
        method_totals = {}
        cheque_lines = []
        for line in raw_lines:
            m_norm = normalize_payment_method(line.get('metodo') or line.get('metodo_pago'))
            try:
                m_val = round(float(line.get('monto') or 0), 2)
            except (ValueError, TypeError):
                m_val = 0.0
            if not m_norm:
                return {"success": False, "status_code": 400, "message": "Hay una línea de pago sin método seleccionado."}
            if m_val <= 0:
                continue

            if m_norm == 'Cheque':
                line_acred = str(line.get('fecha_acreditacion') or fecha_acreditacion_top or '').strip()
                if not line_acred or not _re.match(r'^\d{4}-\d{2}-\d{2}$', line_acred):
                    return {
                        "success": False,
                        "status_code": 400,
                        "message": "Para pagos con Cheque debe indicar obligatoriamente la Fecha de Acreditación al proveedor (YYYY-MM-DD)."
                    }
                cheque_lines.append({"metodo": "Cheque", "monto": m_val, "fecha_acreditacion": line_acred})

            if m_norm not in method_totals:
                ordered_methods.append(m_norm)
                method_totals[m_norm] = 0.0
            method_totals[m_norm] = round(method_totals[m_norm] + m_val, 2)

        if not ordered_methods:
            return {"success": False, "status_code": 400, "message": "Debe ingresar un monto mayor a $ 0 en al menos un método de pago."}

        suma_pagos = round(sum(method_totals.values()), 2)
        if abs(suma_pagos - imp_total) > 0.05:
            return {
                "success": False,
                "status_code": 400,
                "message": f"La suma de los métodos de pago ($ {suma_pagos:,.2f}) debe coincidir con el total de la factura ($ {imp_total:,.2f})."
            }

        nc_needed = round(method_totals.get('Nota de Crédito', 0.0), 2)
        nc_aplicaciones = []

        # Si se usa Nota de Crédito, consumir estrictamente del stock del MISMO proveedor
        # Por defecto solo del mismo mes (priorizando Match exacto 1:1 en el mes -> FIFO mes -> otros meses si se habilitó)
        if nc_needed > 0:
            target_nc_mes = str(nc_mes or '').strip() or str(inv.get('mes') or '').strip() or str(inv.get('fecha_emision') or '').strip()[:7]
            nc_split = get_available_ncs_split_by_month(
                conn, inv.get('nro_doc_emisor'), inv.get('denominacion_emisor'), mes=target_nc_mes
            )
            use_all_months = bool(incluir_otros_meses) or (not target_nc_mes) or (target_nc_mes == 'all')
            if use_all_months:
                avail_ncs = list(nc_split['ncs_priorizadas'])
                avail_total = nc_split['total_todos']
            else:
                avail_ncs = list(nc_split['ncs_mes'])
                avail_total = nc_split['total_mes']

            if nc_needed > avail_total + 0.05:
                if (not use_all_months) and nc_split['total_otros_meses'] > 0.009:
                    return {
                        "success": False,
                        "status_code": 400,
                        "message": f"Stock insuficiente de Notas de Crédito en {target_nc_mes} para {inv.get('denominacion_emisor')}. Disponible en {target_nc_mes}: $ {avail_total:,.2f} (hay $ {nc_split['total_otros_meses']:,.2f} en otros meses; activá 'Mostrar stock de otros meses' si deseás usarlos)."
                    }
                return {
                    "success": False,
                    "status_code": 400,
                    "message": f"Stock insuficiente de Notas de Crédito para {inv.get('denominacion_emisor')}. Disponible: $ {avail_total:,.2f}, solicitado: $ {nc_needed:,.2f}."
                }

            # Priorizar Match exacto 1:1 dentro del mismo mes (o del pool elegible) antes del FIFO
            exact_idx = next(
                (idx for idx, nc in enumerate(avail_ncs) if (not nc.get('es_otro_mes')) and abs(nc['saldo_disponible'] - nc_needed) <= 0.005),
                None
            )
            if exact_idx is None:
                exact_idx = next(
                    (idx for idx, nc in enumerate(avail_ncs) if abs(nc['saldo_disponible'] - nc_needed) <= 0.005),
                    None
                )
            if exact_idx is not None and exact_idx > 0:
                avail_ncs.insert(0, avail_ncs.pop(exact_idx))

            inv_comp_label = format_comprobante_label(inv.get('punto_venta'), inv.get('nro_comprobante'))
            remaining = nc_needed

            for nc in avail_ncs:
                if remaining <= 0.009:
                    break
                take = round(min(nc['saldo_disponible'], remaining), 2)
                if take <= 0:
                    continue

                # Actualizar NC consumida
                cursor.execute("SELECT * FROM arca_compras_csv WHERE id = ?", (nc['id'],))
                nc_db = dict(cursor.fetchone())
                nc_hist = []
                if nc_db.get('pagos_detalle_json'):
                    try:
                        parsed_h = _json.loads(nc_db['pagos_detalle_json'])
                        if isinstance(parsed_h, list):
                            nc_hist = parsed_h
                    except Exception:
                        nc_hist = []

                nc_hist.append({
                    "factura_id": inv['id'],
                    "factura_uuid": inv.get('uuid') or '',
                    "comprobante": inv_comp_label,
                    "fecha": inv.get('fecha_emision') or '',
                    "fecha_aplicacion": fecha_pago,
                    "monto": take
                })
                new_applied = round(sum(float(x.get('monto') or 0) for x in nc_hist), 2)
                nc_total_imp = round(float(nc_db.get('imp_total') or 0), 2)
                if nc_total_imp - new_applied <= 0.01:
                    new_applied = nc_total_imp
                    new_nc_estado = 'Aplicada'
                    new_nc_metodo = 'Aplicada'
                else:
                    new_nc_estado = 'Parcial'
                    new_nc_metodo = 'Parcial'

                nc_cat = categoria_pago or (nc_db.get('categoria_pago') or '')
                cursor.execute('''
                    UPDATE arca_compras_csv
                    SET estado = ?, metodo_pago = ?, categoria_pago = ?, fecha_pago = ?,
                        monto_aplicado = ?, pagos_detalle_json = ?, updated_at = ?, sync_status = 0
                    WHERE id = ?
                ''', (
                    new_nc_estado, new_nc_metodo, nc_cat, fecha_pago,
                    new_applied, _json.dumps(nc_hist, ensure_ascii=False), now_iso, nc['id']
                ))

                nc_aplicaciones.append({
                    "nc_id": nc['id'],
                    "nc_uuid": nc.get('uuid') or '',
                    "comprobante": nc['comprobante'],
                    "fecha": nc['fecha_emision'],
                    "monto": take,
                    "estado_resultante": new_nc_estado
                })
                remaining = round(remaining - take, 2)

            if remaining > 0.05:
                conn.rollback()
                return {"success": False, "status_code": 400, "message": "No se pudo cubrir el monto de Nota de Crédito con el stock del proveedor."}

        # Armar pagos_detalle_json de la factura
        final_pagos = []
        for m_norm in ordered_methods:
            if m_norm == 'Cheque':
                for cl in cheque_lines:
                    final_pagos.append(cl)
            else:
                entry = {"metodo": m_norm, "monto": method_totals[m_norm]}
                if m_norm == 'Nota de Crédito':
                    entry["nc_aplicaciones"] = nc_aplicaciones
                final_pagos.append(entry)

        primary_fecha_acred = cheque_lines[0]['fecha_acreditacion'] if cheque_lines else ''

        # Resumen legible en metodo_pago (Nota de Crédito primero si es mixto)
        sorted_summary_methods = sorted(ordered_methods, key=lambda x: (0 if x == 'Nota de Crédito' else 1, ordered_methods.index(x)))
        metodo_summary = " + ".join(sorted_summary_methods)

        cursor.execute('''
            UPDATE arca_compras_csv
            SET estado = 'Pagado', metodo_pago = ?, categoria_pago = ?, fecha_pago = ?,
                fecha_acreditacion = ?, pagos_detalle_json = ?, nc_monto_aplicado = ?, updated_at = ?, sync_status = 0
            WHERE id = ?
        ''', (
            metodo_summary, categoria_pago, fecha_pago, primary_fecha_acred,
            _json.dumps(final_pagos, ensure_ascii=False), nc_needed, now_iso, item_id
        ))

        # Sincronizar con proveedores_cuentas_pagar
        pv_str = str(inv.get('punto_venta') or '').strip()
        nro_str = str(inv.get('nro_comprobante') or '').strip()
        pv = int(pv_str) if pv_str.isdigit() else 0
        nro = int(nro_str) if nro_str.isdigit() else 0
        if pv > 0 and nro > 0:
            cp_metodo = metodo_summary
            if len(ordered_methods) == 1:
                m0 = ordered_methods[0]
                if m0 == 'Efectivo': cp_metodo = 'Caja Chica'
                elif m0 == 'Galicia': cp_metodo = 'Banco'
                elif m0 == 'Mercado Pago': cp_metodo = 'MercadoPago'
                elif m0 == 'Tarjeta crédito': cp_metodo = 'Tarjeta'
                elif m0 == 'Cheque': cp_metodo = 'Cheque'
                elif m0 == 'Nota de Crédito': cp_metodo = 'Nota de Crédito'

            cursor.execute("SELECT id, factura_numero FROM proveedores_cuentas_pagar")
            for cp_row in cursor.fetchall():
                cp_fn = str(cp_row['factura_numero'])
                match = _re.search(r'(\d+)\s*-\s*(\d+)', cp_fn)
                if match and int(match.group(1)) == pv and int(match.group(2)) == nro:
                    cursor.execute('''
                        UPDATE proveedores_cuentas_pagar
                        SET estado='Pagado', monto_pagado=monto_total, fecha_pago=?, medio_pago=?, categoria_pago=?, fecha_acreditacion=?, updated_at=?, sync_status=0
                        WHERE id=?
                    ''', (fecha_pago, cp_metodo, categoria_pago, primary_fecha_acred, now_iso, cp_row['id']))

        conn.commit()
        return {
            "success": True,
            "status_code": 200,
            "metodo_pago": metodo_summary,
            "fecha_acreditacion": primary_fecha_acred,
            "pagos_detalle": final_pagos,
            "nc_aplicaciones": nc_aplicaciones,
            "nc_monto_aplicado": nc_needed
        }
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        return {"success": False, "status_code": 500, "message": f"Error al registrar el pago: {str(e)}"}
    finally:
        conn.close()


def liquidar_proveedor_arca(
    factura_ids,
    usar_stock_nc=False,
    nc_ids_seleccionadas=None,
    pagos_input=None,
    categoria_pago='',
    fecha_pago='',
    require_categoria=True,
    fecha_acreditacion='',
    incluir_otros_meses=False,
    nc_mes=''
):
    """
    Liquida en una única transacción atómica una o múltiples facturas pendientes del MISMO proveedor:
      - Ordena las facturas seleccionadas de más antigua a más actual (fecha_emision ASC, id ASC).
      - Si usar_stock_nc=True, aplica Notas de Crédito disponibles del proveedor usando estrategia óptima:
          1) Match exacto 1:1 (al centavo) entre NC elegible y factura tildada
          2) Cascada FIFO (NC más antigua -> factura más antigua)
        Respeta opcionalmente `nc_ids_seleccionadas` para tildar/destildar NCs específicas.
        Las NC consumidas al 100% pasan a estado 'Aplicada' y las parciales a 'Parcial'.
      - Distribuye los medios de pago reales (Galicia, MP, Efectivo, Tarjeta, Cheque con fecha_acreditacion)
        en cascada sobre los saldos remanentes de las facturas tildadas.
      - Mantiene 100% compatibilidad con `desmarcar_pago_arca`, KPIs, Desglose, Dashboard y `proveedores_cuentas_pagar`.
    """
    import json as _json
    import re as _re
    import uuid as _uuid
    import datetime as _dt

    now_iso = _dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    fecha_pago = (fecha_pago or _dt.datetime.now().strftime('%Y-%m-%d')).strip()
    fecha_acreditacion_top = str(fecha_acreditacion or '').strip()
    categoria_pago = str(categoria_pago or '').strip()
    usar_stock_nc = bool(usar_stock_nc)

    if require_categoria and categoria_pago not in ('Pinamar', 'Leloir', 'Socios'):
        return {"success": False, "status_code": 400, "message": "Debe seleccionar una Categoría de Pago obligatoria (Pinamar, Leloir o Socios)."}

    if not factura_ids or not isinstance(factura_ids, list):
        return {"success": False, "status_code": 400, "message": "Debe seleccionar al menos una factura para liquidar."}

    unique_fc_ids = []
    seen_fc = set()
    for fid in factura_ids:
        try:
            fid_int = int(fid)
        except (ValueError, TypeError):
            return {"success": False, "status_code": 400, "message": "Lista de facturas inválida."}
        if fid_int not in seen_fc:
            seen_fc.add(fid_int)
            unique_fc_ids.append(fid_int)

    if not unique_fc_ids:
        return {"success": False, "status_code": 400, "message": "Debe seleccionar al menos una factura para liquidar."}

    conn = get_connection()
    cursor = conn.cursor()
    try:
        placeholders = ",".join(["?"] * len(unique_fc_ids))
        cursor.execute(f"SELECT * FROM arca_compras_csv WHERE id IN ({placeholders})", unique_fc_ids)
        fetched_rows = [dict(r) for r in cursor.fetchall()]

        if len(fetched_rows) != len(unique_fc_ids):
            return {"success": False, "status_code": 404, "message": "Una o más facturas seleccionadas no fueron encontradas."}

        provider_keys = set()
        for inv in fetched_rows:
            if is_nc_comprobante(inv.get('tipo_comprobante')):
                return {"success": False, "status_code": 400, "message": "No se pueden seleccionar Notas de Crédito como facturas a pagar en la liquidación."}
            if inv.get('estado') in ('Pagado', 'Descartada', 'Anulada'):
                comp_lbl = format_comprobante_label(inv.get('punto_venta'), inv.get('nro_comprobante')) or str(inv['id'])
                return {"success": False, "status_code": 400, "message": f"La factura FC {comp_lbl} ya está marcada como {inv.get('estado')}."}
            if round(float(inv.get('imp_total') or 0), 2) <= 0.009:
                return {"success": False, "status_code": 400, "message": "Una de las facturas seleccionadas no tiene un importe válido."}
            provider_keys.add(get_provider_key(inv.get('nro_doc_emisor'), inv.get('denominacion_emisor')))

        if len(provider_keys) != 1:
            return {"success": False, "status_code": 400, "message": "Todas las facturas de una liquidación deben pertenecer al mismo proveedor."}

        # Ordenar estrictamente de más antigua a más actual
        invoices = sorted(fetched_rows, key=lambda x: (str(x.get('fecha_emision') or ''), int(x['id'])))
        first_inv = invoices[0]
        total_facturas = round(sum(round(float(inv.get('imp_total') or 0), 2) for inv in invoices), 2)

        # Determinar stock NC disponible del mismo proveedor
        # Por defecto solo del mes seleccionado; si incluir_otros_meses=True prioriza mes actual y luego otros meses (FIFO)
        eligible_ncs = []
        if usar_stock_nc:
            inv_meses = {
                (str(inv.get('mes') or '').strip() or str(inv.get('fecha_emision') or '').strip()[:7])
                for inv in invoices
            }
            inv_meses.discard('')
            target_nc_mes = str(nc_mes or '').strip()
            if not target_nc_mes:
                target_nc_mes = next(iter(inv_meses)) if len(inv_meses) == 1 else 'all'

            nc_split = get_available_ncs_split_by_month(
                conn, first_inv.get('nro_doc_emisor'), first_inv.get('denominacion_emisor'), mes=target_nc_mes
            )
            use_all_months = bool(incluir_otros_meses) or (not target_nc_mes) or (target_nc_mes == 'all')
            pool_ncs = list(nc_split['ncs_priorizadas']) if use_all_months else list(nc_split['ncs_mes'])

            if nc_ids_seleccionadas is not None:
                if not isinstance(nc_ids_seleccionadas, list):
                    return {"success": False, "status_code": 400, "message": "La selección de Notas de Crédito no es válida."}
                req_nc_ids = set()
                for nid in nc_ids_seleccionadas:
                    try:
                        req_nc_ids.add(int(nid))
                    except (ValueError, TypeError):
                        return {"success": False, "status_code": 400, "message": "ID de Nota de Crédito inválido."}
                avail_ids = {int(nc['id']) for nc in pool_ncs}
                missing_nc = req_nc_ids - avail_ids
                if missing_nc:
                    if not use_all_months:
                        return {
                            "success": False,
                            "status_code": 400,
                            "message": f"Una o más Notas de Crédito seleccionadas no pertenecen al mes {target_nc_mes} o ya no están disponibles. Activá 'Mostrar stock de otros meses' para incluir NC de otros períodos."
                        }
                    return {"success": False, "status_code": 400, "message": "Una o más Notas de Crédito seleccionadas ya no están disponibles en stock para este proveedor."}
                eligible_ncs = [nc for nc in pool_ncs if int(nc['id']) in req_nc_ids]
            else:
                eligible_ncs = list(pool_ncs)

        nc_stock_elegido = round(sum(round(float(nc.get('saldo_disponible') or 0), 2) for nc in eligible_ncs), 2)
        nc_a_aplicar = round(min(nc_stock_elegido, total_facturas), 2) if (usar_stock_nc and nc_stock_elegido > 0.009) else 0.0
        desembolso_neto = round(max(0.0, total_facturas - nc_a_aplicar), 2)
        if desembolso_neto <= 0.009:
            desembolso_neto = 0.0
            nc_a_aplicar = total_facturas

        # Validar líneas de pago reales (Galicia, MP, Efectivo, Tarjeta crédito, Cheque)
        real_lines = []
        consolidated_non_cheque = {}
        ordered_non_cheque = []
        cheque_lines = []

        for line in (pagos_input or []):
            if not isinstance(line, dict):
                continue
            m_norm = normalize_payment_method(line.get('metodo') or line.get('metodo_pago'))
            try:
                m_val = round(float(line.get('monto') or 0), 2)
            except (ValueError, TypeError):
                m_val = 0.0
            if m_val <= 0:
                continue
            if m_norm == 'Nota de Crédito':
                continue
            if not m_norm:
                return {"success": False, "status_code": 400, "message": "Hay una línea de pago sin método seleccionado."}
            if m_norm == 'Cheque':
                line_acred = str(line.get('fecha_acreditacion') or fecha_acreditacion_top or '').strip()
                if not line_acred or not _re.match(r'^\d{4}-\d{2}-\d{2}$', line_acred):
                    return {
                        "success": False,
                        "status_code": 400,
                        "message": "Para pagos con Cheque debe indicar obligatoriamente la Fecha de Acreditación al proveedor (YYYY-MM-DD)."
                    }
                cheque_lines.append({"metodo": "Cheque", "monto": m_val, "fecha_acreditacion": line_acred})
            else:
                if m_norm not in consolidated_non_cheque:
                    ordered_non_cheque.append(m_norm)
                    consolidated_non_cheque[m_norm] = 0.0
                consolidated_non_cheque[m_norm] = round(consolidated_non_cheque[m_norm] + m_val, 2)

        for m_norm in ordered_non_cheque:
            real_lines.append({"metodo": m_norm, "monto": consolidated_non_cheque[m_norm]})
        real_lines.extend(cheque_lines)

        suma_real = round(sum(l['monto'] for l in real_lines), 2)
        if desembolso_neto > 0.05:
            if not real_lines:
                return {"success": False, "status_code": 400, "message": "Debe especificar al menos un Método de Pago para cubrir el saldo a pagar."}
            if abs(suma_real - desembolso_neto) > 0.05:
                return {
                    "success": False,
                    "status_code": 400,
                    "message": f"La suma de los métodos de pago ($ {suma_real:,.2f}) debe coincidir con el saldo neto a pagar ($ {desembolso_neto:,.2f})."
                }
            # Reconciliar centavos de redondeo (<= $0.05) sobre la última línea para cuadre exacto
            diff_real = round(desembolso_neto - suma_real, 2)
            if abs(diff_real) > 0 and real_lines[-1]['monto'] + diff_real > 0:
                real_lines[-1]['monto'] = round(real_lines[-1]['monto'] + diff_real, 2)
        else:
            if suma_real > 0.05:
                return {
                    "success": False,
                    "status_code": 400,
                    "message": "El total seleccionado ya se cubre al 100% con Stock de NC; no debe ingresar montos adicionales en otros medios de pago."
                }
            real_lines = []

        # Motor de asignación en 3 fases:
        # 1) Exact Match 1:1 (al centavo)  2) Cascada FIFO de NCs  3) Cascada de medios reales
        liq_id = f"LIQ-{_uuid.uuid4().hex[:8].upper()}"
        inv_states = [
            {
                "inv": inv,
                "imp_total": round(float(inv.get('imp_total') or 0), 2),
                "remaining": round(float(inv.get('imp_total') or 0), 2),
                "comp_label": format_comprobante_label(inv.get('punto_venta'), inv.get('nro_comprobante')),
                "nc_apps": [],
                "real_lines": []
            }
            for inv in invoices
        ]
        nc_states = [
            {
                "nc": nc,
                "remaining": round(float(nc.get('saldo_disponible') or 0), 2),
                "apps": []
            }
            for nc in eligible_ncs
        ]

        if nc_a_aplicar > 0.009 and nc_states:
            # Fase 1: Match exacto 1:1 (al centavo)
            inv_by_id = {st['inv']['id']: st for st in inv_states}
            nc_by_id = {st['nc']['id']: st for st in nc_states}
            exact_pairs = find_exact_nc_invoice_matches(
                [{"id": st['inv']['id'], "imp_total": st['imp_total']} for st in inv_states],
                [{"id": st['nc']['id'], "saldo_disponible": st['remaining']} for st in nc_states]
            )
            for pair in exact_pairs:
                ist = inv_by_id.get(pair['factura_id'])
                nst = nc_by_id.get(pair['nc_id'])
                if not ist or not nst or ist['remaining'] <= 0.009 or nst['remaining'] <= 0.009:
                    continue
                take = round(min(ist['remaining'], nst['remaining']), 2)
                if take <= 0:
                    continue
                ist['nc_apps'].append({
                    "nc_id": nst['nc']['id'],
                    "nc_uuid": nst['nc'].get('uuid') or '',
                    "comprobante": nst['nc']['comprobante'],
                    "fecha": nst['nc']['fecha_emision'],
                    "monto": take,
                    "match_exacto": True
                })
                nst['apps'].append({
                    "factura_id": ist['inv']['id'],
                    "factura_uuid": ist['inv'].get('uuid') or '',
                    "comprobante": ist['comp_label'],
                    "fecha": ist['inv'].get('fecha_emision') or '',
                    "fecha_aplicacion": fecha_pago,
                    "monto": take,
                    "liquidacion_id": liq_id
                })
                ist['remaining'] = round(ist['remaining'] - take, 2)
                nst['remaining'] = round(nst['remaining'] - take, 2)

            # Fase 2: Cascada FIFO (NC más antigua -> factura más antigua)
            for ist in inv_states:
                if ist['remaining'] <= 0.009:
                    continue
                for nst in nc_states:
                    if ist['remaining'] <= 0.009:
                        break
                    if nst['remaining'] <= 0.009:
                        continue
                    take = round(min(ist['remaining'], nst['remaining']), 2)
                    if take <= 0:
                        continue
                    ist['nc_apps'].append({
                        "nc_id": nst['nc']['id'],
                        "nc_uuid": nst['nc'].get('uuid') or '',
                        "comprobante": nst['nc']['comprobante'],
                        "fecha": nst['nc']['fecha_emision'],
                        "monto": take
                    })
                    nst['apps'].append({
                        "factura_id": ist['inv']['id'],
                        "factura_uuid": ist['inv'].get('uuid') or '',
                        "comprobante": ist['comp_label'],
                        "fecha": ist['inv'].get('fecha_emision') or '',
                        "fecha_aplicacion": fecha_pago,
                        "monto": take,
                        "liquidacion_id": liq_id
                    })
                    ist['remaining'] = round(ist['remaining'] - take, 2)
                    nst['remaining'] = round(nst['remaining'] - take, 2)

        # Fase 3: Cascada de medios reales sobre saldos restantes
        pay_queue = [dict(l, remaining=round(float(l['monto']), 2)) for l in real_lines]
        for ist in inv_states:
            while ist['remaining'] > 0.009 and pay_queue:
                head = pay_queue[0]
                if head['remaining'] <= 0.009:
                    pay_queue.pop(0)
                    continue
                take = round(min(ist['remaining'], head['remaining']), 2)
                if take <= 0:
                    break
                if head['metodo'] == 'Cheque':
                    ist['real_lines'].append({
                        "metodo": "Cheque",
                        "monto": take,
                        "fecha_acreditacion": head['fecha_acreditacion'],
                        "liquidacion_id": liq_id
                    })
                else:
                    existing_line = next((x for x in ist['real_lines'] if x['metodo'] == head['metodo']), None)
                    if existing_line:
                        existing_line['monto'] = round(existing_line['monto'] + take, 2)
                    else:
                        ist['real_lines'].append({
                            "metodo": head['metodo'],
                            "monto": take,
                            "liquidacion_id": liq_id
                        })
                ist['remaining'] = round(ist['remaining'] - take, 2)
                head['remaining'] = round(head['remaining'] - take, 2)
                if head['remaining'] <= 0.009:
                    pay_queue.pop(0)

        # Verificación estricta de cuadre por factura
        for ist in inv_states:
            if abs(ist['remaining']) > 0.05:
                conn.rollback()
                return {
                    "success": False,
                    "status_code": 400,
                    "message": "No se pudo distribuir exactamente el pago sobre todas las facturas seleccionadas."
                }
            if abs(ist['remaining']) > 0 and ist['real_lines']:
                ist['real_lines'][-1]['monto'] = round(ist['real_lines'][-1]['monto'] + ist['remaining'], 2)
                ist['remaining'] = 0.0

        # 1. Persistir NCs consumidas (una sola actualización por NC tocada)
        nc_final_estado = {}
        ncs_aplicadas_count = 0
        ncs_parciales_count = 0
        nc_resumen_list = []

        for nst in nc_states:
            if not nst['apps']:
                continue
            nc_id = nst['nc']['id']
            cursor.execute("SELECT * FROM arca_compras_csv WHERE id = ?", (nc_id,))
            nc_db = dict(cursor.fetchone())
            nc_hist = []
            if nc_db.get('pagos_detalle_json'):
                try:
                    parsed_h = _json.loads(nc_db['pagos_detalle_json'])
                    if isinstance(parsed_h, list):
                        nc_hist = parsed_h
                except Exception:
                    nc_hist = []

            nc_hist.extend(nst['apps'])
            new_applied = round(sum(float(x.get('monto') or 0) for x in nc_hist), 2)
            nc_total_imp = round(float(nc_db.get('imp_total') or 0), 2)
            if nc_total_imp - new_applied <= 0.01:
                new_applied = nc_total_imp
                new_nc_estado = 'Aplicada'
                new_nc_metodo = 'Aplicada'
                ncs_aplicadas_count += 1
            else:
                new_nc_estado = 'Parcial'
                new_nc_metodo = 'Parcial'
                ncs_parciales_count += 1

            nc_final_estado[nc_id] = new_nc_estado
            nc_cat = categoria_pago or (nc_db.get('categoria_pago') or '')
            cursor.execute('''
                UPDATE arca_compras_csv
                SET estado = ?, metodo_pago = ?, categoria_pago = ?, fecha_pago = ?,
                    monto_aplicado = ?, pagos_detalle_json = ?, updated_at = ?, sync_status = 0
                WHERE id = ?
            ''', (
                new_nc_estado, new_nc_metodo, nc_cat, fecha_pago,
                new_applied, _json.dumps(nc_hist, ensure_ascii=False), now_iso, nc_id
            ))
            nc_resumen_list.append({
                "nc_id": nc_id,
                "comprobante": nst['nc']['comprobante'],
                "monto_usado": round(sum(a['monto'] for a in nst['apps']), 2),
                "estado_resultante": new_nc_estado
            })

        # Precargar cuentas por pagar una sola vez para sincronizar por PV-Nro
        cp_by_pv_nro = {}
        cursor.execute("SELECT id, factura_numero FROM proveedores_cuentas_pagar")
        for cp_row in cursor.fetchall():
            match = _re.search(r'(\d+)\s*-\s*(\d+)', str(cp_row['factura_numero'] or ''))
            if match:
                key_cp = (int(match.group(1)), int(match.group(2)))
                cp_by_pv_nro.setdefault(key_cp, []).append(cp_row['id'])

        # 2. Persistir facturas liquidadas -> estado 'Pagado'
        facturas_resumen = []
        for ist in inv_states:
            inv = ist['inv']
            final_pagos = []
            ordered_methods = []

            nc_inv_total = round(sum(a['monto'] for a in ist['nc_apps']), 2)
            if nc_inv_total > 0.009:
                nc_apps_with_state = [
                    dict(a, estado_resultante=nc_final_estado.get(a['nc_id'], 'Aplicada'))
                    for a in ist['nc_apps']
                ]
                final_pagos.append({
                    "metodo": "Nota de Crédito",
                    "monto": nc_inv_total,
                    "nc_aplicaciones": nc_apps_with_state,
                    "liquidacion_id": liq_id
                })
                ordered_methods.append("Nota de Crédito")

            inv_cheque_dates = []
            for rl in ist['real_lines']:
                final_pagos.append(rl)
                if rl['metodo'] not in ordered_methods:
                    ordered_methods.append(rl['metodo'])
                if rl['metodo'] == 'Cheque' and rl.get('fecha_acreditacion'):
                    inv_cheque_dates.append(rl['fecha_acreditacion'])

            metodo_summary = " + ".join(ordered_methods)
            primary_fecha_acred = inv_cheque_dates[0] if inv_cheque_dates else ''

            cursor.execute('''
                UPDATE arca_compras_csv
                SET estado = 'Pagado', metodo_pago = ?, categoria_pago = ?, fecha_pago = ?,
                    fecha_acreditacion = ?, pagos_detalle_json = ?, nc_monto_aplicado = ?, updated_at = ?, sync_status = 0
                WHERE id = ?
            ''', (
                metodo_summary, categoria_pago, fecha_pago, primary_fecha_acred,
                _json.dumps(final_pagos, ensure_ascii=False), nc_inv_total, now_iso, inv['id']
            ))

            # Sincronizar con proveedores_cuentas_pagar
            pv_str = str(inv.get('punto_venta') or '').strip()
            nro_str = str(inv.get('nro_comprobante') or '').strip()
            pv = int(pv_str) if pv_str.isdigit() else 0
            nro = int(nro_str) if nro_str.isdigit() else 0
            if pv > 0 and nro > 0 and (pv, nro) in cp_by_pv_nro:
                cp_metodo = metodo_summary
                if len(ordered_methods) == 1:
                    m0 = ordered_methods[0]
                    if m0 == 'Efectivo': cp_metodo = 'Caja Chica'
                    elif m0 == 'Galicia': cp_metodo = 'Banco'
                    elif m0 == 'Mercado Pago': cp_metodo = 'MercadoPago'
                    elif m0 == 'Tarjeta crédito': cp_metodo = 'Tarjeta'
                    elif m0 == 'Cheque': cp_metodo = 'Cheque'
                    elif m0 == 'Nota de Crédito': cp_metodo = 'Nota de Crédito'
                for cp_id in cp_by_pv_nro[(pv, nro)]:
                    cursor.execute('''
                        UPDATE proveedores_cuentas_pagar
                        SET estado='Pagado', monto_pagado=monto_total, fecha_pago=?, medio_pago=?, categoria_pago=?, fecha_acreditacion=?, updated_at=?, sync_status=0
                        WHERE id=?
                    ''', (fecha_pago, cp_metodo, categoria_pago, primary_fecha_acred, now_iso, cp_id))

            facturas_resumen.append({
                "id": inv['id'],
                "comprobante": ist['comp_label'],
                "imp_total": ist['imp_total'],
                "nc_monto_aplicado": nc_inv_total,
                "metodo_pago": metodo_summary
            })

        conn.commit()

        parts = [f"{len(inv_states)} factura(s) pagada(s)"]
        if nc_a_aplicar > 0.009:
            nc_msg = f"NC aplicadas: $ {nc_a_aplicar:,.2f}"
            if ncs_aplicadas_count > 0:
                nc_msg += f" ({ncs_aplicadas_count} Aplicada(s)"
                if ncs_parciales_count > 0:
                    nc_msg += f", {ncs_parciales_count} Parcial(es)"
                nc_msg += ")"
            elif ncs_parciales_count > 0:
                nc_msg += f" ({ncs_parciales_count} Parcial(es))"
            parts.append(nc_msg)
        if desembolso_neto > 0.009:
            parts.append(f"Desembolso: $ {desembolso_neto:,.2f}")
        else:
            parts.append("Cubierto 100% con NC")

        return {
            "success": True,
            "status_code": 200,
            "liquidacion_id": liq_id,
            "facturas_pagadas_count": len(inv_states),
            "total_facturas": total_facturas,
            "nc_aplicada_total": nc_a_aplicar,
            "desembolso_neto": desembolso_neto,
            "ncs_aplicadas_count": ncs_aplicadas_count,
            "ncs_parciales_count": ncs_parciales_count,
            "nc_aplicaciones_resumen": nc_resumen_list,
            "facturas": facturas_resumen,
            "message": f"Liquidación {liq_id} registrada: " + " · ".join(parts)
        }
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        return {"success": False, "status_code": 500, "message": f"Error al registrar la liquidación: {str(e)}"}
    finally:
        conn.close()


def desmarcar_pago_arca(item_id):
    """
    Revierte el pago de una factura ARCA.
    - Si la factura utilizó Notas de Crédito, restaura el saldo exactamente a cada NC y actualiza su estado
      ('Aplicada' -> 'Parcial' o 'Pendiente').
    - Si el ítem es una NC en estado 'Aplicada' o 'Parcial', impide romper la integridad indicando qué factura deshacer.
    - Si el ítem es una NC histórica en estado 'Pagado' (legacy), la devuelve a 'Pendiente' (stock disponible).
    """
    import json as _json
    import re as _re
    import datetime as _dt

    now_iso = _dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM arca_compras_csv WHERE id = ?", (item_id,))
        row = cursor.fetchone()
        if not row:
            return {"success": False, "status_code": 404, "message": "Comprobante no encontrado."}

        item = dict(row)
        is_nc = is_nc_comprobante(item.get('tipo_comprobante'))

        if str(item.get('estado') or '').strip() == 'Anulada':
            conn.close()
            return deshacer_anulacion_arca(item_id)

        if is_nc:
            estado = str(item.get('estado') or 'Pendiente').strip()
            if estado in ('Aplicada', 'Parcial') and float(item.get('monto_aplicado') or 0) > 0:
                hist = parse_pagos_detalle(item)
                refs = ", ".join([f"FC {h.get('comprobante') or h.get('factura_id')}" for h in hist]) if hist else "una factura pagada"
                return {
                    "success": False,
                    "status_code": 400,
                    "message": f"Esta Nota de Crédito está aplicada a {refs}. Para liberar su saldo, deshacé primero el pago de esa factura."
                }
            # NC legacy en estado 'Pagado' -> liberar a stock disponible ('Pendiente')
            cursor.execute('''
                UPDATE arca_compras_csv
                SET estado = 'Pendiente', metodo_pago = '', categoria_pago = '', fecha_pago = '',
                    monto_aplicado = 0, pagos_detalle_json = '', updated_at = ?, sync_status = 0
                WHERE id = ?
            ''', (now_iso, item_id))
            conn.commit()
            return {"success": True, "status_code": 200, "message": "Nota de Crédito devuelta al stock disponible del proveedor."}

        # Factura normal: restaurar cualquier NC consumida por este pago
        inv_uuid = item.get('uuid') or ''
        pagos_det = parse_pagos_detalle(item)
        nc_restauradas = 0

        for p in pagos_det:
            if normalize_payment_method(p.get('metodo')) != 'Nota de Crédito':
                continue
            for app_info in (p.get('nc_aplicaciones') or []):
                nc_uuid = app_info.get('nc_uuid') or ''
                nc_id = app_info.get('nc_id')
                nc_row = None
                if nc_uuid:
                    cursor.execute("SELECT * FROM arca_compras_csv WHERE uuid = ?", (nc_uuid,))
                    nc_row = cursor.fetchone()
                if not nc_row and nc_id:
                    cursor.execute("SELECT * FROM arca_compras_csv WHERE id = ?", (nc_id,))
                    nc_row = cursor.fetchone()
                if not nc_row:
                    continue

                nc_d = dict(nc_row)
                nc_hist = []
                if nc_d.get('pagos_detalle_json'):
                    try:
                        parsed_h = _json.loads(nc_d['pagos_detalle_json'])
                        if isinstance(parsed_h, list):
                            nc_hist = parsed_h
                    except Exception:
                        nc_hist = []

                # Eliminar la referencia a esta factura (match por uuid o id)
                new_hist = [
                    h for h in nc_hist
                    if not (
                        (inv_uuid and h.get('factura_uuid') == inv_uuid)
                        or (h.get('factura_id') == item_id)
                    )
                ]
                new_applied = round(sum(float(x.get('monto') or 0) for x in new_hist), 2)
                nc_total_imp = round(float(nc_d.get('imp_total') or 0), 2)

                if new_applied <= 0.01:
                    cursor.execute('''
                        UPDATE arca_compras_csv
                        SET estado = 'Pendiente', metodo_pago = '', categoria_pago = '', fecha_pago = '',
                            monto_aplicado = 0, pagos_detalle_json = '', updated_at = ?, sync_status = 0
                        WHERE id = ?
                    ''', (now_iso, nc_d['id']))
                else:
                    new_nc_estado = 'Aplicada' if (nc_total_imp - new_applied <= 0.01) else 'Parcial'
                    new_nc_metodo = 'Aplicada' if new_nc_estado == 'Aplicada' else 'Parcial'
                    cursor.execute('''
                        UPDATE arca_compras_csv
                        SET estado = ?, metodo_pago = ?, monto_aplicado = ?, pagos_detalle_json = ?,
                            updated_at = ?, sync_status = 0
                        WHERE id = ?
                    ''', (
                        new_nc_estado, new_nc_metodo, new_applied,
                        _json.dumps(new_hist, ensure_ascii=False), now_iso, nc_d['id']
                    ))
                nc_restauradas += 1

        # Resetear la factura a Pendiente (limpiando también categoria_pago y fecha_acreditacion)
        cursor.execute('''
            UPDATE arca_compras_csv
            SET estado = 'Pendiente', metodo_pago = '', categoria_pago = '', fecha_pago = '', fecha_acreditacion = '',
                pagos_detalle_json = '', nc_monto_aplicado = 0, updated_at = ?, sync_status = 0
            WHERE id = ?
        ''', (now_iso, item_id))

        # Sincronizar desmarcar pago con proveedores_cuentas_pagar
        pv_str = str(item.get('punto_venta') or '').strip()
        nro_str = str(item.get('nro_comprobante') or '').strip()
        pv = int(pv_str) if pv_str.isdigit() else 0
        nro = int(nro_str) if nro_str.isdigit() else 0
        if pv > 0 and nro > 0:
            cursor.execute("SELECT id, factura_numero FROM proveedores_cuentas_pagar")
            for cp_row in cursor.fetchall():
                cp_fn = str(cp_row['factura_numero'])
                match = _re.search(r'(\d+)\s*-\s*(\d+)', cp_fn)
                if match and int(match.group(1)) == pv and int(match.group(2)) == nro:
                    cursor.execute('''
                        UPDATE proveedores_cuentas_pagar
                        SET estado='Pendiente', monto_pagado=0, fecha_pago='', medio_pago='', categoria_pago='', fecha_acreditacion='', updated_at=?, sync_status=0
                        WHERE id=?
                    ''', (now_iso, cp_row['id']))

        conn.commit()
        msg = "Pago desmarcado."
        if nc_restauradas > 0:
            msg += f" Se restauró el saldo de {nc_restauradas} Nota(s) de Crédito al stock del proveedor."
        return {"success": True, "status_code": 200, "nc_restauradas": nc_restauradas, "message": msg}
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        return {"success": False, "status_code": 500, "message": f"Error al deshacer pago: {str(e)}"}
    finally:
        conn.close()


def descartar_nc_arca(item_id, motivo=''):
    """
    Descarta una Nota de Crédito pasándola a estado 'Descartada' (Fuera del registro contable).
    - No suma ni resta en ningún período ni queda disponible en el stock de NC del proveedor.
    - Bloquea el descarte si la NC ya está aplicada (total o parcialmente) a una factura pagada.
    """
    import datetime as _dt

    motivo_clean = str(motivo or '').strip()
    if not motivo_clean:
        motivo_clean = 'Omitida / Fuera de registro contable'

    now_iso = _dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM arca_compras_csv WHERE id = ?", (item_id,))
        row = cursor.fetchone()
        if not row:
            return {"success": False, "status_code": 404, "message": "Comprobante no encontrado."}

        item = dict(row)
        if not is_nc_comprobante(item.get('tipo_comprobante')):
            return {"success": False, "status_code": 400, "message": "Solo se pueden descartar comprobantes de tipo Nota de Crédito."}

        estado = str(item.get('estado') or 'Pendiente').strip()
        if estado == 'Anulada':
            return {
                "success": False,
                "status_code": 400,
                "message": "Esta Nota de Crédito está en estado Anulada (emparejada automáticamente con una factura del mismo importe). Si deseás descartarla, primero deshacé la anulación."
            }
        if estado in ('Aplicada', 'Parcial') and float(item.get('monto_aplicado') or 0) > 0:
            hist = parse_pagos_detalle(item)
            refs = ", ".join([f"FC {h.get('comprobante') or h.get('factura_id')}" for h in hist]) if hist else "una factura pagada"
            return {
                "success": False,
                "status_code": 400,
                "message": f"Esta Nota de Crédito ya está aplicada a {refs}. Primero deshacé el pago de esa(s) factura(s) para poder descartarla."
            }

        cursor.execute('''
            UPDATE arca_compras_csv
            SET estado = 'Descartada',
                metodo_pago = 'Descartada',
                categoria_pago = '',
                fecha_pago = '',
                monto_aplicado = 0,
                pagos_detalle_json = '',
                motivo_descarte = ?,
                updated_at = ?,
                sync_status = 0
            WHERE id = ?
        ''', (motivo_clean, now_iso, item_id))
        conn.commit()
        return {
            "success": True,
            "status_code": 200,
            "estado": "Descartada",
            "motivo_descarte": motivo_clean,
            "message": f"Nota de Crédito descartada ({motivo_clean}). Quedó fuera del registro contable en todos los períodos."
        }
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        return {"success": False, "status_code": 500, "message": f"Error al descartar la Nota de Crédito: {str(e)}"}
    finally:
        conn.close()


def restaurar_nc_arca(item_id):
    """Restaura una Nota de Crédito 'Descartada' devolviéndola al stock disponible ('Pendiente')."""
    import datetime as _dt

    now_iso = _dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM arca_compras_csv WHERE id = ?", (item_id,))
        row = cursor.fetchone()
        if not row:
            return {"success": False, "status_code": 404, "message": "Comprobante no encontrado."}

        item = dict(row)
        if not is_nc_comprobante(item.get('tipo_comprobante')):
            return {"success": False, "status_code": 400, "message": "El comprobante seleccionado no es una Nota de Crédito."}

        cursor.execute('''
            UPDATE arca_compras_csv
            SET estado = 'Pendiente',
                metodo_pago = '',
                categoria_pago = '',
                fecha_pago = '',
                monto_aplicado = 0,
                pagos_detalle_json = '',
                motivo_descarte = '',
                updated_at = ?,
                sync_status = 0
            WHERE id = ?
        ''', (now_iso, item_id))
        conn.commit()
        return {
            "success": True,
            "status_code": 200,
            "estado": "Pendiente",
            "message": "Nota de Crédito restaurada al stock disponible del proveedor."
        }
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        return {"success": False, "status_code": 500, "message": f"Error al restaurar la Nota de Crédito: {str(e)}"}
    finally:
        conn.close()


def auto_cancelar_anulaciones_arca(conn=None, mes=None):
    """
    Detecta y auto-cancela anulaciones 1:1 DENTRO DEL MISMO MES:
      - Si un mismo proveedor (CUIT normalizado o denominación) tiene dentro del mismo mes
        una Factura en estado 'Pendiente' y una Nota de Crédito en estado 'Pendiente'
        por el mismo importe exacto (tolerancia <= $0,01) y con fecha(NC) >= fecha(FC),
        ambas pasan automáticamente a estado 'Anulada' vinculadas entre sí.
      - Efecto:
        * La factura deja de sumar como Pendiente de Pago y Cuentas por Pagar.
        * La NC NO entra al stock de NC disponible.
        * No suma en Total Pagado ni en métodos de pago (no hubo salida de dinero).
        * En Libro IVA / DDJJ ambas siguen presentes cancelándose a $0 neto.
      - Respeta filas deshechas manualmente (`motivo_descarte = 'NO_AUTO_ANULAR'`) para
        nunca volver a auto-anular un par que el usuario separó explícitamente.
    """
    import json as _json
    import re as _re
    import datetime as _dt

    own_conn = conn is None
    if own_conn:
        conn = get_connection()
    cursor = conn.cursor()
    now_iso = _dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    try:
        where_clauses = [
            "COALESCE(estado, 'Pendiente') = 'Pendiente'",
            "COALESCE(imp_total, 0) > 0.009",
            "COALESCE(monto_aplicado, 0) <= 0.009",
            "COALESCE(nc_monto_aplicado, 0) <= 0.009",
            "COALESCE(motivo_descarte, '') != 'NO_AUTO_ANULAR'"
        ]
        params = []
        mes_clean = str(mes or '').strip()
        if mes_clean and mes_clean != 'all':
            where_clauses.append("mes = ?")
            params.append(mes_clean)

        cursor.execute(f'''
            SELECT * FROM arca_compras_csv
            WHERE {" AND ".join(where_clauses)}
            ORDER BY fecha_emision ASC, id ASC
        ''', params)
        candidates = [dict(r) for r in cursor.fetchall()]
        if not candidates:
            return {"success": True, "anulaciones": 0, "pares": []}

        # Agrupar estrictamente por (provider_key, mes YYYY-MM)
        buckets = {}
        for r in candidates:
            eff_mes = str(r.get('mes') or '').strip() or str(r.get('fecha_emision') or '').strip()[:7]
            if not eff_mes or len(eff_mes) != 7 or '-' not in eff_mes:
                continue
            pkey = get_provider_key(r.get('nro_doc_emisor'), r.get('denominacion_emisor'))
            buckets.setdefault((pkey, eff_mes), {"fcs": [], "ncs": []})
            if is_nc_comprobante(r.get('tipo_comprobante')):
                buckets[(pkey, eff_mes)]["ncs"].append(r)
            else:
                buckets[(pkey, eff_mes)]["fcs"].append(r)

        matched_pairs = []
        for (pkey, eff_mes), grp in buckets.items():
            fcs = grp["fcs"]
            ncs = grp["ncs"]
            if not fcs or not ncs:
                continue
            used_fc_ids = set()
            for nc in ncs:
                nc_imp = round(float(nc.get('imp_total') or 0), 2)
                nc_fecha = str(nc.get('fecha_emision') or '').strip()[:10]
                # Buscar facturas pendientes del mismo mes/proveedor con mismo importe y fecha(FC) <= fecha(NC)
                # Priorizar misma fecha exacta (distancia 0) y luego la más cercana previa en el mismo mes
                eligible_fcs = []
                for fc in fcs:
                    if fc['id'] in used_fc_ids:
                        continue
                    fc_imp = round(float(fc.get('imp_total') or 0), 2)
                    if abs(fc_imp - nc_imp) > 0.01:
                        continue
                    fc_fecha = str(fc.get('fecha_emision') or '').strip()[:10]
                    if fc_fecha and nc_fecha and fc_fecha > nc_fecha:
                        continue
                    eligible_fcs.append((fc_fecha, fc['id'], fc))
                if not eligible_fcs:
                    continue
                # Ordenar para elegir la factura más cercana a la fecha de la NC (mismo día primero)
                eligible_fcs.sort(key=lambda t: (t[0], t[1]), reverse=True)
                _, _, best_fc = eligible_fcs[0]
                used_fc_ids.add(best_fc['id'])
                matched_pairs.append((best_fc, nc))

        if not matched_pairs:
            return {"success": True, "anulaciones": 0, "pares": []}

        # Precargar cuentas por pagar pendientes para reflejar anulación si coincide PV-Nro
        cp_by_pv_nro = {}
        cursor.execute("SELECT id, factura_numero, estado FROM proveedores_cuentas_pagar WHERE COALESCE(estado, 'Pendiente') != 'Pagado'")
        for cp_row in cursor.fetchall():
            match = _re.search(r'(\d+)\s*-\s*(\d+)', str(cp_row['factura_numero'] or ''))
            if match:
                cp_by_pv_nro.setdefault((int(match.group(1)), int(match.group(2))), []).append(cp_row['id'])

        pares_resumen = []
        for fc, nc in matched_pairs:
            fc_comp = format_comprobante_label(fc.get('punto_venta'), fc.get('nro_comprobante')) or str(fc['id'])
            nc_comp = format_comprobante_label(nc.get('punto_venta'), nc.get('nro_comprobante')) or str(nc['id'])
            imp_val = round(float(fc.get('imp_total') or 0), 2)

            fc_det = [{
                "tipo": "Anulacion",
                "metodo": "Anulada",
                "monto": imp_val,
                "nc_id": nc['id'],
                "nc_uuid": nc.get('uuid') or '',
                "comprobante": nc_comp,
                "fecha": nc.get('fecha_emision') or ''
            }]
            nc_det = [{
                "tipo": "Anulacion",
                "metodo": "Anulada",
                "monto": imp_val,
                "factura_id": fc['id'],
                "factura_uuid": fc.get('uuid') or '',
                "comprobante": fc_comp,
                "fecha": fc.get('fecha_emision') or ''
            }]

            cursor.execute('''
                UPDATE arca_compras_csv
                SET estado = 'Anulada',
                    metodo_pago = 'Anulada',
                    categoria_pago = '',
                    fecha_pago = '',
                    fecha_acreditacion = '',
                    nc_monto_aplicado = 0,
                    pagos_detalle_json = ?,
                    motivo_descarte = ?,
                    updated_at = ?,
                    sync_status = 0
                WHERE id = ?
            ''', (_json.dumps(fc_det, ensure_ascii=False), f"Anulada por NC {nc_comp}", now_iso, fc['id']))

            cursor.execute('''
                UPDATE arca_compras_csv
                SET estado = 'Anulada',
                    metodo_pago = 'Anulada',
                    categoria_pago = '',
                    fecha_pago = '',
                    fecha_acreditacion = '',
                    monto_aplicado = 0,
                    pagos_detalle_json = ?,
                    motivo_descarte = ?,
                    updated_at = ?,
                    sync_status = 0
                WHERE id = ?
            ''', (_json.dumps(nc_det, ensure_ascii=False), f"Anula FC {fc_comp}", now_iso, nc['id']))

            # Sincronizar proveedores_cuentas_pagar si existe el mismo PV-Nro pendiente
            pv_str = str(fc.get('punto_venta') or '').strip()
            nro_str = str(fc.get('nro_comprobante') or '').strip()
            pv = int(pv_str) if pv_str.isdigit() else 0
            nro = int(nro_str) if nro_str.isdigit() else 0
            if pv > 0 and nro > 0 and (pv, nro) in cp_by_pv_nro:
                for cp_id in cp_by_pv_nro[(pv, nro)]:
                    cursor.execute('''
                        UPDATE proveedores_cuentas_pagar
                        SET estado = 'Anulada', monto_pagado = 0, medio_pago = 'Anulada',
                            fecha_pago = '', updated_at = ?, sync_status = 0
                        WHERE id = ?
                    ''', (now_iso, cp_id))

            pares_resumen.append({
                "proveedor": fc.get('denominacion_emisor') or '',
                "mes": fc.get('mes') or '',
                "monto": imp_val,
                "factura_id": fc['id'],
                "factura_comprobante": fc_comp,
                "nc_id": nc['id'],
                "nc_comprobante": nc_comp
            })

        if own_conn:
            conn.commit()
        return {"success": True, "anulaciones": len(pares_resumen), "pares": pares_resumen}
    except Exception as e:
        if own_conn:
            try:
                conn.rollback()
            except Exception:
                pass
        return {"success": False, "anulaciones": 0, "pares": [], "message": str(e)}
    finally:
        if own_conn:
            conn.close()


def deshacer_anulacion_arca(item_id):
    """
    Revierte la auto-anulación de un par (Factura <-> NC) en estado 'Anulada', devolviendo
    ambos comprobantes a estado 'Pendiente' (y la NC al Stock NC) y marcándolos con
    `NO_AUTO_ANULAR` para respetar la decisión manual del usuario en futuros barridos.
    """
    import re as _re
    import datetime as _dt

    now_iso = _dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM arca_compras_csv WHERE id = ?", (item_id,))
        row = cursor.fetchone()
        if not row:
            return {"success": False, "status_code": 404, "message": "Comprobante no encontrado."}
        item = dict(row)
        if str(item.get('estado') or '').strip() != 'Anulada':
            return {"success": False, "status_code": 400, "message": "Este comprobante no está en estado Anulada."}

        is_nc = is_nc_comprobante(item.get('tipo_comprobante'))
        det_list = parse_pagos_detalle(item)
        partner_row = None
        if det_list and isinstance(det_list[0], dict):
            ref = det_list[0]
            partner_uuid = ref.get('factura_uuid') if is_nc else ref.get('nc_uuid')
            partner_id = ref.get('factura_id') if is_nc else ref.get('nc_id')
            if partner_uuid:
                cursor.execute("SELECT * FROM arca_compras_csv WHERE uuid = ?", (partner_uuid,))
                partner_row = cursor.fetchone()
            if not partner_row and partner_id:
                cursor.execute("SELECT * FROM arca_compras_csv WHERE id = ?", (partner_id,))
                partner_row = cursor.fetchone()

        ids_to_restore = [item['id']]
        fc_for_cp = None if is_nc else item
        if partner_row:
            p_dict = dict(partner_row)
            if str(p_dict.get('estado') or '').strip() == 'Anulada':
                ids_to_restore.append(p_dict['id'])
            if is_nc and not is_nc_comprobante(p_dict.get('tipo_comprobante')):
                fc_for_cp = p_dict

        for rid in ids_to_restore:
            cursor.execute('''
                UPDATE arca_compras_csv
                SET estado = 'Pendiente',
                    metodo_pago = '',
                    categoria_pago = '',
                    fecha_pago = '',
                    fecha_acreditacion = '',
                    monto_aplicado = 0,
                    nc_monto_aplicado = 0,
                    pagos_detalle_json = '',
                    motivo_descarte = 'NO_AUTO_ANULAR',
                    updated_at = ?,
                    sync_status = 0
                WHERE id = ?
            ''', (now_iso, rid))

        # Restaurar cuenta por pagar vinculada si había quedado 'Anulada'
        if fc_for_cp:
            pv_str = str(fc_for_cp.get('punto_venta') or '').strip()
            nro_str = str(fc_for_cp.get('nro_comprobante') or '').strip()
            pv = int(pv_str) if pv_str.isdigit() else 0
            nro = int(nro_str) if nro_str.isdigit() else 0
            if pv > 0 and nro > 0:
                cursor.execute("SELECT id, factura_numero FROM proveedores_cuentas_pagar WHERE estado = 'Anulada'")
                for cp_row in cursor.fetchall():
                    match = _re.search(r'(\d+)\s*-\s*(\d+)', str(cp_row['factura_numero'] or ''))
                    if match and int(match.group(1)) == pv and int(match.group(2)) == nro:
                        cursor.execute('''
                            UPDATE proveedores_cuentas_pagar
                            SET estado = 'Pendiente', monto_pagado = 0, medio_pago = '',
                                fecha_pago = '', updated_at = ?, sync_status = 0
                            WHERE id = ?
                        ''', (now_iso, cp_row['id']))

        conn.commit()
        return {
            "success": True,
            "status_code": 200,
            "restaurados": len(ids_to_restore),
            "message": "Anulación deshecha: la factura volvió a Pendiente y la NC al stock disponible."
        }
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        return {"success": False, "status_code": 500, "message": f"Error al deshacer la anulación: {str(e)}"}
    finally:
        conn.close()


# ==========================================
# APARTADO IMPOSITIVO: REGLAS POR CUIT Y AUDITORÍA DE OTROS TRIBUTOS
# ==========================================

def get_deterministic_fiscal_rule_uuid(cuit):
    import uuid as _uuid
    cuit_d = normalize_cuit(cuit)
    return _uuid.uuid5(_uuid.NAMESPACE_DNS, f"erpgds.fiscal_rule.{cuit_d}").hex


def get_reglas_fiscales_proveedores():
    import json as _json
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT id, cuit, proveedor_nombre, reglas_json, notas, uuid, updated_at
            FROM reglas_fiscales_proveedores
            WHERE COALESCE(is_deleted, 0) = 0
            ORDER BY proveedor_nombre ASC, cuit ASC
        """)
        rows = []
        for r in cursor.fetchall():
            rd = dict(r)
            try:
                rd['reglas'] = _json.loads(rd.get('reglas_json') or '[]')
                if not isinstance(rd['reglas'], list):
                    rd['reglas'] = []
            except Exception:
                rd['reglas'] = []
            rows.append(rd)
        return rows
    finally:
        conn.close()


def save_regla_fiscal_proveedor(cuit, proveedor_nombre='', reglas_list=None, notas=''):
    import json as _json
    import datetime as _dt
    cuit_d = normalize_cuit(cuit)
    if len(cuit_d) < 8:
        return {"success": False, "message": "CUIT inválido para crear la regla fiscal."}
    reglas_clean = []
    for r in (reglas_list or []):
        tipo = str(r.get('tipo') or '').strip()
        if tipo not in ('percep_iva', 'percep_iibb', 'percep_ganancias', 'imp_internos_no_recup'):
            continue
        modo = str(r.get('modo') or 'porcentaje_otros').strip()
        if modo not in ('porcentaje_otros', 'alicuota_neto'):
            modo = 'porcentaje_otros'
        try:
            pct = round(float(r.get('porcentaje') or r.get('alicuota') or 0), 4)
        except (ValueError, TypeError):
            pct = 0.0
        if pct <= 0:
            continue
        item = {"tipo": tipo, "modo": modo, "porcentaje": pct}
        if tipo == 'percep_iibb':
            item["jurisdiccion"] = str(r.get('jurisdiccion') or 'ARBA (Bs. As.)').strip() or 'ARBA (Bs. As.)'
        reglas_clean.append(item)

    if not reglas_clean:
        return {"success": False, "message": "Debe definir al menos una regla con porcentaje/alícuota mayor a 0."}

    now_iso = _dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    det_uuid = get_deterministic_fiscal_rule_uuid(cuit_d)
    reglas_str = _json.dumps(reglas_clean, ensure_ascii=False)
    prov_nom = str(proveedor_nombre or '').strip()
    notas_clean = str(notas or '').strip()

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT id, proveedor_nombre FROM reglas_fiscales_proveedores WHERE cuit = ?", (cuit_d,))
        existing = cursor.fetchone()
        if existing:
            final_nom = prov_nom or existing['proveedor_nombre'] or ''
            cursor.execute("""
                UPDATE reglas_fiscales_proveedores
                SET proveedor_nombre = ?, reglas_json = ?, notas = ?, is_deleted = 0,
                    uuid = COALESCE(NULLIF(uuid, ''), ?), updated_at = ?, sync_status = 0
                WHERE id = ?
            """, (final_nom, reglas_str, notas_clean, det_uuid, now_iso, existing['id']))
            row_id = existing['id']
        else:
            cursor.execute("""
                INSERT INTO reglas_fiscales_proveedores
                (cuit, proveedor_nombre, reglas_json, notas, uuid, updated_at, sync_status, is_deleted)
                VALUES (?, ?, ?, ?, ?, ?, 0, 0)
            """, (cuit_d, prov_nom, reglas_str, notas_clean, det_uuid, now_iso))
            row_id = cursor.lastrowid
        conn.commit()
        return {
            "success": True,
            "regla": {
                "id": row_id,
                "cuit": cuit_d,
                "proveedor_nombre": prov_nom,
                "reglas": reglas_clean,
                "notas": notas_clean,
                "uuid": det_uuid,
                "updated_at": now_iso
            }
        }
    finally:
        conn.close()


def delete_regla_fiscal_proveedor(rule_id):
    import datetime as _dt
    now_iso = _dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT id, uuid FROM reglas_fiscales_proveedores WHERE id = ?", (rule_id,))
        row = cursor.fetchone()
        if not row:
            return None
        doc_uuid = row['uuid']
        cursor.execute(
            "UPDATE reglas_fiscales_proveedores SET is_deleted = 1, updated_at = ?, sync_status = 0 WHERE id = ?",
            (now_iso, rule_id)
        )
        conn.commit()
        return doc_uuid
    finally:
        conn.close()


def update_arca_otros_tributos_manual(arca_id, detalle_dict=None, reset=False):
    """Guarda o limpia la imputación manual auditada de Otros Tributos de un comprobante ARCA."""
    import json as _json
    import datetime as _dt
    now_iso = _dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT id FROM arca_compras_csv WHERE id = ?", (arca_id,))
        if not cursor.fetchone():
            return {"success": False, "status_code": 404, "message": "Comprobante no encontrado."}

        if reset:
            cursor.execute(
                "UPDATE arca_compras_csv SET otros_tributos_detalle_json = '', updated_at = ?, sync_status = 0 WHERE id = ?",
                (now_iso, arca_id)
            )
            conn.commit()
            return {"success": True, "status_code": 200, "message": "Imputación manual limpiada. Se aplicará OCR o regla CUIT automáticamente."}

        det = detalle_dict or {}
        clean = {
            "origen": "manual",
            "percep_iva": round(abs(float(det.get('percep_iva') or 0)), 2),
            "percep_iibb": round(abs(float(det.get('percep_iibb') or 0)), 2),
            "percep_iibb_jurisdiccion": str(det.get('percep_iibb_jurisdiccion') or '').strip(),
            "percep_ganancias": round(abs(float(det.get('percep_ganancias') or 0)), 2),
            "imp_internos_no_recup": round(abs(float(det.get('imp_internos_no_recup') or 0)), 2),
            "notas": str(det.get('notas') or '').strip(),
        }
        cursor.execute(
            "UPDATE arca_compras_csv SET otros_tributos_detalle_json = ?, updated_at = ?, sync_status = 0 WHERE id = ?",
            (_json.dumps(clean, ensure_ascii=False), now_iso, arca_id)
        )
        conn.commit()
        return {"success": True, "status_code": 200, "detalle": clean, "message": "Imputación impositiva guardada y sincronizada."}
    finally:
        conn.close()


def _get_previous_month_str(mes):
    """Dado 'YYYY-MM', retorna el mes calendario inmediato anterior 'YYYY-MM' (o '' si es inválido/'all')."""
    m = str(mes or '').strip()
    if len(m) != 7 or m[4] != '-':
        return ''
    try:
        y = int(m[:4])
        mo = int(m[5:7])
        if mo < 1 or mo > 12:
            return ''
        if mo == 1:
            return f"{y - 1:04d}-12"
        return f"{y:04d}-{mo - 1:02d}"
    except Exception:
        return ''


def _format_month_short_es(mes):
    m = str(mes or '').strip()
    if len(m) != 7 or m[4] != '-':
        return ''
    names = ('Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic')
    try:
        y = int(m[:4])
        mo = int(m[5:7])
        if 1 <= mo <= 12:
            return f"{names[mo - 1]} {y}"
    except Exception:
        pass
    return m


def _aggregate_period_rubros(cursor, target_mes, sucursal_filtro=''):
    """
    Agrega gastos netos (ARCA excluyendo Descartada con NC en negativo + Pagos No Registrados)
    por rubro principal, subcategoría y proveedor para un período y sucursal dados.
    """
    arca_suc_clause, arca_suc_params = build_arca_sucursal_filter_sql(sucursal_filtro, table_alias='c')
    pnr_suc_clause, pnr_suc_params = build_pnr_sucursal_filter_sql(sucursal_filtro, table_alias='pnr')

    arca_where = ["c.estado != 'Descartada'"]
    arca_params = []
    if target_mes and target_mes != 'all':
        arca_where.append("c.mes = ?")
        arca_params.append(target_mes)
    if arca_suc_clause:
        arca_where.append(arca_suc_clause)
        arca_params.extend(arca_suc_params)
    arca_where_sql = "WHERE " + " AND ".join(arca_where)

    # Agrupar por c.id en subconsulta para evitar duplicación de importes ante eventuales múltiples joins en proveedores
    cursor.execute(f'''
        SELECT rubro, subrubro, prov_display,
               SUM(monto_neto) as total,
               COUNT(*) as comp_count
        FROM (
            SELECT c.id,
                   COALESCE(
                       NULLIF(MAX(CASE WHEN LOWER(TRIM(COALESCE(p.categoria, ''))) NOT IN ('', 'general') THEN TRIM(p.categoria) END), ''),
                       NULLIF(TRIM(MAX(p.categoria)), ''),
                       'General'
                   ) as rubro,
                   COALESCE(NULLIF(TRIM(MAX(p.subcategoria)), ''), 'Sin Subcategoría') as subrubro,
                   COALESCE(
                       NULLIF(TRIM(MAX(p.alias)), ''),
                       NULLIF(TRIM(MAX(p.nombre)), ''),
                       NULLIF(TRIM(c.denominacion_emisor), ''),
                       'Desconocido'
                   ) as prov_display,
                   CASE WHEN {SQL_IS_NC_C} THEN -c.imp_total ELSE c.imp_total END as monto_neto
            FROM arca_compras_csv c
            LEFT JOIN proveedores p ON p.is_deleted = 0 AND (
                (c.nro_doc_emisor IS NOT NULL AND c.nro_doc_emisor != '' AND REPLACE(p.cuit, '-', '') = REPLACE(c.nro_doc_emisor, '-', ''))
                OR (TRIM(c.denominacion_emisor) = TRIM(p.nombre) COLLATE NOCASE)
            )
            {arca_where_sql}
            GROUP BY c.id
        ) subq
        GROUP BY rubro, subrubro, prov_display
    ''', arca_params)
    arca_rows = cursor.fetchall()

    pnr_where = ["1=1"]
    pnr_params = []
    if target_mes and target_mes != 'all':
        pnr_where.append("pnr.fecha LIKE ?")
        pnr_params.append(f"{target_mes}%")
    if pnr_suc_clause:
        pnr_where.append(pnr_suc_clause)
        pnr_params.extend(pnr_suc_params)
    pnr_where_sql = "WHERE " + " AND ".join(pnr_where)

    cursor.execute(f'''
        SELECT COALESCE(NULLIF(TRIM(pnr.categoria), ''), 'General') as rubro,
               COALESCE(NULLIF(TRIM(pnr.subcategoria), ''), 'Sin Subcategoría') as subrubro,
               COALESCE(NULLIF(TRIM(pnr.proveedor), ''), 'Pago No Registrado') as prov_display,
               SUM(pnr.monto) as total,
               COUNT(pnr.id) as comp_count
        FROM pagos_no_registrados pnr
        {pnr_where_sql}
        GROUP BY rubro, subrubro, prov_display
    ''', pnr_params)
    pnr_rows = cursor.fetchall()

    rubros_acc = {}
    for row in list(arca_rows) + list(pnr_rows):
        r_nom = str(row['rubro'] or 'General').strip() or 'General'
        s_nom = str(row['subrubro'] or 'Sin Subcategoría').strip() or 'Sin Subcategoría'
        p_nom = str(row['prov_display'] or 'Desconocido').strip() or 'Desconocido'
        monto = float(row['total'] or 0.0)
        cnt = int(row['comp_count'] or 0)

        r_entry = rubros_acc.setdefault(r_nom, {
            "total": 0.0,
            "comp_count": 0,
            "prov_totals": {},
            "subs": {}
        })
        r_entry["total"] += monto
        r_entry["comp_count"] += cnt
        r_entry["prov_totals"][p_nom] = r_entry["prov_totals"].get(p_nom, 0.0) + monto

        s_entry = r_entry["subs"].setdefault(s_nom, {
            "total": 0.0,
            "comp_count": 0,
            "prov_totals": {}
        })
        s_entry["total"] += monto
        s_entry["comp_count"] += cnt
        s_entry["prov_totals"][p_nom] = s_entry["prov_totals"].get(p_nom, 0.0) + monto

    return rubros_acc


def compute_dashboard_rubro_analytics(cursor, mes='', sucursal_filtro='', categoria_filtro=''):
    """
    Calcula las estructuras ordenadas y accionables de rubros/subcategorías para el Dashboard:
    - rubros_detalle (ordenado por total DESC, con subcategorías anidadas y delta vs. mes anterior)
    - subrubros_detalle (lista plana ordenada por total DESC)
    - top_categorias (Top 10 categorías o Top 10 subcategorías si hay categoría filtrada)
    - rubros_insights (mayor gasto, concentración Top 3 / Top 7, mayor suba/baja vs mes anterior, alerta General)
    """
    curr_acc = _aggregate_period_rubros(cursor, mes, sucursal_filtro)
    prev_mes = _get_previous_month_str(mes)
    prev_acc = _aggregate_period_rubros(cursor, prev_mes, sucursal_filtro) if prev_mes else {}

    gran_total_pos = sum(max(0.0, v["total"]) for v in curr_acc.values())
    prev_total_pos = sum(max(0.0, v["total"]) for v in prev_acc.values()) if prev_acc else 0.0

    def _calc_delta(curr_val, prev_val, has_prev_period):
        if not has_prev_period:
            return None, None, False
        var_monto = round(curr_val - prev_val, 2)
        if prev_val > 0.01:
            var_pct = round(((curr_val - prev_val) / prev_val) * 100.0, 1)
            return var_monto, var_pct, False
        if curr_val > 0.01:
            return var_monto, None, True
        return 0.0, 0.0, False

    has_prev = bool(prev_mes and prev_total_pos > 0.01)

    rubros_detalle = []
    subrubros_all = []

    for r_nom, r_data in curr_acc.items():
        r_total = round(r_data["total"], 2)
        if r_total <= 0.009:
            continue
        r_comp = int(r_data["comp_count"])
        prov_items = sorted(
            [(k, round(v, 2)) for k, v in r_data["prov_totals"].items() if v > 0.009],
            key=lambda x: -x[1]
        )
        r_provs_count = len(prov_items) or len(r_data["prov_totals"])
        top_prov_name = prov_items[0][0] if prov_items else ''
        top_prov_monto = prov_items[0][1] if prov_items else 0.0
        top_prov_pct = round((top_prov_monto / r_total) * 100.0, 1) if r_total > 0 and top_prov_monto > 0 else 0.0

        prev_r_total = round(prev_acc.get(r_nom, {}).get("total", 0.0), 2) if has_prev else 0.0
        var_m, var_p, es_nuevo = _calc_delta(r_total, prev_r_total, has_prev)

        r_pct = round((r_total / gran_total_pos) * 100.0, 1) if gran_total_pos > 0 else 0.0
        r_ticket = round(r_total / r_comp, 2) if r_comp > 0 else 0.0

        subs_list = []
        prev_subs_map = (prev_acc.get(r_nom, {}).get("subs") or {}) if has_prev else {}
        for s_nom, s_data in r_data["subs"].items():
            s_total = round(s_data["total"], 2)
            if s_total <= 0.009:
                continue
            s_comp = int(s_data["comp_count"])
            s_provs = sorted(
                [(k, round(v, 2)) for k, v in s_data["prov_totals"].items() if v > 0.009],
                key=lambda x: -x[1]
            )
            s_top_prov = s_provs[0][0] if s_provs else ''
            s_prev_tot = round(prev_subs_map.get(s_nom, {}).get("total", 0.0), 2) if has_prev else 0.0
            s_vm, s_vp, s_nuevo = _calc_delta(s_total, s_prev_tot, has_prev)
            s_label = f"{r_nom} > {s_nom}" if s_nom != 'Sin Subcategoría' else r_nom

            sub_obj = {
                "categoria": r_nom,
                "nombre": s_nom,
                "label": s_label,
                "total": s_total,
                "porcentaje": round((s_total / gran_total_pos) * 100.0, 1) if gran_total_pos > 0 else 0.0,
                "porcentaje_rubro": round((s_total / r_total) * 100.0, 1) if r_total > 0 else 0.0,
                "comprobantes_count": s_comp,
                "proveedores_count": len(s_provs) or len(s_data["prov_totals"]),
                "top_proveedor": s_top_prov,
                "total_anterior": s_prev_tot if has_prev else None,
                "variacion_monto": s_vm,
                "variacion_pct": s_vp,
                "es_nuevo_mes": s_nuevo,
            }
            subs_list.append(sub_obj)
            subrubros_all.append(sub_obj)

        subs_list.sort(key=lambda x: (-x["total"], x["nombre"].lower()))

        rubros_detalle.append({
            "nombre": r_nom,
            "total": r_total,
            "porcentaje": r_pct,
            "comprobantes_count": r_comp,
            "proveedores_count": r_provs_count,
            "ticket_promedio": r_ticket,
            "top_proveedor": top_prov_name,
            "top_proveedor_monto": top_prov_monto,
            "top_proveedor_pct": top_prov_pct,
            "total_anterior": prev_r_total if has_prev else None,
            "variacion_monto": var_m,
            "variacion_pct": var_p,
            "es_nuevo_mes": es_nuevo,
            "subcategorias": subs_list,
        })

    rubros_detalle.sort(key=lambda x: (-x["total"], x["nombre"].lower()))
    subrubros_all.sort(key=lambda x: (-x["total"], x["label"].lower()))

    # Top Categorías (o Top Subcategorías si el usuario filtró una categoría específica)
    cat_f = str(categoria_filtro or '').strip()
    if cat_f and cat_f.lower() != 'all':
        matched_r = next((r for r in rubros_detalle if r["nombre"].lower() == cat_f.lower()), None)
        top_src = (matched_r["subcategorias"] if matched_r else [])[:10]
        top_categorias = {
            "mode": "subcategoria",
            "filtro_categoria": matched_r["nombre"] if matched_r else cat_f,
            "items": top_src,
        }
    else:
        top_categorias = {
            "mode": "categoria",
            "filtro_categoria": "",
            "items": [
                {
                    "nombre": r["nombre"],
                    "label": r["nombre"],
                    "total": r["total"],
                    "porcentaje": r["porcentaje"],
                    "comprobantes_count": r["comprobantes_count"],
                    "proveedores_count": r["proveedores_count"],
                    "top_proveedor": r["top_proveedor"],
                    "total_anterior": r["total_anterior"],
                    "variacion_monto": r["variacion_monto"],
                    "variacion_pct": r["variacion_pct"],
                    "es_nuevo_mes": r["es_nuevo_mes"],
                }
                for r in rubros_detalle[:10]
            ],
        }

    # Insights ejecutivos para lectura rápida de decisión
    top1 = None
    if rubros_detalle:
        r0 = rubros_detalle[0]
        top1 = {
            "nombre": r0["nombre"],
            "total": r0["total"],
            "porcentaje": r0["porcentaje"],
            "top_proveedor": r0["top_proveedor"],
        }

    top3_pct = round(sum(r["porcentaje"] for r in rubros_detalle[:3]), 1)
    top7_pct = round(sum(r["porcentaje"] for r in rubros_detalle[:7]), 1)

    material_threshold = max(50000.0, gran_total_pos * 0.015)
    mayor_suba = None
    mayor_baja = None
    if has_prev:
        subas = [
            r for r in rubros_detalle
            if r["variacion_pct"] is not None and r["variacion_monto"] is not None
            and r["variacion_monto"] > 0 and r["variacion_pct"] >= 5.0
            and r["total"] >= material_threshold
        ]
        if not subas:
            subas = [
                r for r in rubros_detalle
                if r["variacion_pct"] is not None and r["variacion_monto"] is not None and r["variacion_monto"] > 0
            ]
        if subas:
            subas.sort(key=lambda x: (-x["variacion_monto"], -x["variacion_pct"]))
            ms = subas[0]
            mayor_suba = {
                "nombre": ms["nombre"],
                "total": ms["total"],
                "total_anterior": ms["total_anterior"],
                "variacion_monto": ms["variacion_monto"],
                "variacion_pct": ms["variacion_pct"],
            }

        bajas = [
            r for r in rubros_detalle
            if r["variacion_pct"] is not None and r["variacion_monto"] is not None
            and r["variacion_monto"] < 0 and (r["total_anterior"] or 0) >= material_threshold
        ]
        if bajas:
            bajas.sort(key=lambda x: (x["variacion_monto"], x["variacion_pct"]))
            mb = bajas[0]
            mayor_baja = {
                "nombre": mb["nombre"],
                "total": mb["total"],
                "total_anterior": mb["total_anterior"],
                "variacion_monto": mb["variacion_monto"],
                "variacion_pct": mb["variacion_pct"],
            }

    gen_entry = next((r for r in rubros_detalle if r["nombre"].lower() == 'general'), None)
    rubros_insights = {
        "prev_mes": prev_mes if has_prev else "",
        "prev_mes_label": _format_month_short_es(prev_mes) if has_prev else "",
        "gran_total_rubros": round(gran_total_pos, 2),
        "total_rubros_activos": len(rubros_detalle),
        "top1": top1,
        "top3_porcentaje": top3_pct,
        "top7_porcentaje": top7_pct,
        "mayor_suba": mayor_suba,
        "mayor_baja": mayor_baja,
        "general_monto": gen_entry["total"] if gen_entry else 0.0,
        "general_porcentaje": gen_entry["porcentaje"] if gen_entry else 0.0,
    }

    return {
        "rubros_detalle": rubros_detalle,
        "subrubros_detalle": subrubros_all,
        "top_categorias": top_categorias,
        "rubros_insights": rubros_insights,
    }




