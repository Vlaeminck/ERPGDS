import sqlite3
import os
import json
import re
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
        cursor.execute("ALTER TABLE arca_compras_csv ADD COLUMN fecha_acreditacion TEXT DEFAULT ''")
    except Exception:
        pass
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
    try:
        cursor.execute("ALTER TABLE facturas_procesadas ADD COLUMN arca_match INTEGER DEFAULT 0")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE facturas_procesadas ADD COLUMN arca_id INTEGER DEFAULT NULL")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE facturas_procesadas ADD COLUMN match_date TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE facturas_procesadas ADD COLUMN match_metodo TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE facturas_procesadas ADD COLUMN fiscal_ocr_json TEXT DEFAULT ''")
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
        sync_status INTEGER DEFAULT 0
    )
    ''')
    try:
        cursor.execute("ALTER TABLE categorias_gastos ADD COLUMN padre_nombre TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        cursor.execute("SELECT COUNT(*) FROM categorias_gastos")
        if cursor.fetchone()[0] == 0:
            import datetime as dt_mod
            now_iso = dt_mod.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            default_cats = [
                ("Carnes", None, "fa-drumstick-bite", "#ef4444"),
                ("Verdulería", None, "fa-carrot", "#10b981"),
                ("Limpieza", None, "fa-pump-soap", "#06b6d4"),
                ("Papelería & Descartables", None, "fa-box-open", "#8b5cf6"),
                ("Bebidas", None, "fa-wine-bottle", "#ec4899"),
                ("Lácteos & Quesos", None, "fa-cheese", "#f59e0b"),
                ("Panadería & Harinas", None, "fa-bread-slice", "#d97706"),
                ("Servicios & Mantenimiento", None, "fa-wrench", "#6366f1"),
                ("Impuestos & Tasas", None, "fa-landmark", "#64748b"),
                ("General", None, "fa-tags", "#94a3b8")
            ]
            for cat_nom, p_id, icon, clr in default_cats:
                det_uuid = get_deterministic_category_uuid(cat_nom, None)
                cursor.execute('''
                    INSERT OR IGNORE INTO categorias_gastos (nombre, padre_id, padre_nombre, icono, color, uuid, updated_at, sync_status)
                    VALUES (?, ?, '', ?, ?, ?, ?, 0)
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

    # Tabla 15: Mapeo de Remitos
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS remito_mappings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        supplier_id INTEGER,
        cuit_signature TEXT,
        updated_at TEXT,
        FOREIGN KEY(supplier_id) REFERENCES proveedores(id)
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

    # Tabla 16: Reglas Fiscales por CUIT Proveedor (Nivel 2 - Otros Tributos: Percepciones vs Costo)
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

    if seed_samples:
        seed_initial_data()


def reset_db(keep_base_categories=True):
    """
    Vacía por completo todas las tablas operativas de la base de datos (0 registros),
    dejando el esquema 100% limpio y listo para una nueva empresa.
    """
    conn = get_connection()
    cursor = conn.cursor()

    tablas_a_vaciar = [
        'recaudacion_diaria',
        'estacionamiento_diario',
        'estacionamiento_gastos',
        'caja_chica_movimientos',
        'caja_chica_arqueo',
        'gastos_fijos',
        'arca_compras_csv',
        'arca_compras_snapshots',
        'proveedores_cuentas_pagar',
        'proveedores',
        'facturas_procesadas',
        'retiros_recaudacion',
        'configuraciones'
    ]

    for tabla in tablas_a_vaciar:
        try:
            cursor.execute(f"DELETE FROM {tabla}")
            cursor.execute(f"DELETE FROM sqlite_sequence WHERE name=?", (tabla,))
        except Exception:
            pass

    # Mantener o recrear categorías base estándar si se solicita
    if keep_base_categories:
        try:
            cursor.execute("DELETE FROM categorias_gastos")
            cursor.execute("DELETE FROM sqlite_sequence WHERE name='categorias_gastos'")
        except Exception:
            pass

        import hashlib
        import datetime as dt_mod
        now_iso = dt_mod.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        default_cats = [
            ("Carnes", None, "fa-drumstick-bite", "#ef4444"),
            ("Verdulería", None, "fa-carrot", "#10b981"),
            ("Limpieza", None, "fa-pump-soap", "#06b6d4"),
            ("Papelería & Descartables", None, "fa-box-open", "#8b5cf6"),
            ("Bebidas", None, "fa-wine-bottle", "#ec4899"),
            ("Lácteos & Quesos", None, "fa-cheese", "#f59e0b"),
            ("Panadería & Harinas", None, "fa-bread-slice", "#d97706"),
            ("Servicios & Mantenimiento", None, "fa-wrench", "#6366f1"),
            ("Impuestos & Tasas", None, "fa-landmark", "#64748b"),
            ("General", None, "fa-tags", "#94a3b8")
        ]
        for cat_nom, p_id, icon, clr in default_cats:
            det_uuid = get_deterministic_category_uuid(cat_nom, None)
            cursor.execute('''
                INSERT OR IGNORE INTO categorias_gastos (nombre, padre_id, padre_nombre, icono, color, uuid, updated_at, sync_status)
                VALUES (?, ?, '', ?, ?, ?, ?, 0)
            ''', (cat_nom, p_id, icon, clr, det_uuid, now_iso))
    else:
        try:
            cursor.execute("DELETE FROM categorias_gastos")
        except Exception:
            pass

    conn.commit()
    conn.close()

    try:
        conn = get_connection()
        conn.execute("VACUUM")
        conn.close()
    except Exception:
        pass
    print("[db_manager] Base de datos restablecida a 0 registros con éxito.")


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
    'mantenimiento': 'Servicios & Mantenimiento',
    'operativo': 'Servicios & Mantenimiento',
    'lavadero': 'Servicios & Mantenimiento',
    'seguros': 'Servicios & Mantenimiento',
    'fumigacion': 'Servicios & Mantenimiento',
    'leche': 'Lácteos & Quesos',
    'quesos': 'Lácteos & Quesos',
    'helado': 'Lácteos & Quesos',
}

LEGACY_PADRE_ID_MAP = {
    1: 'Carnes',
    2: 'Verdulería',
    3: 'Limpieza',
    4: 'Papelería & Descartables',
    5: 'Bebidas',
    6: 'Lácteos & Quesos',
    7: 'Panadería & Harinas',
    8: 'Servicios & Mantenimiento',
    9: 'Impuestos & Tasas',
    10: 'General',
    30: 'Lácteos & Quesos',
    32: 'Carnes',
    36: 'Servicios & Mantenimiento',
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
            "SELECT nombre FROM categorias_gastos WHERE padre_id IS NULL AND LOWER(TRIM(nombre)) = ? LIMIT 1",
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
            LEFT JOIN categorias_gastos p ON s.padre_id = p.id
            WHERE LOWER(TRIM(s.nombre)) = ?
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
    """Cláusula WHERE para filtrar proveedores_cuentas_pagar por sucursal efectiva."""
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
    """Cláusula WHERE para filtrar pagos_no_registrados por sucursal efectiva."""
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

def get_suppliers_sucursal_maps(conn=None):
    """Retorna (by_cuit_digits, by_name_lower) de sucursales asignadas a proveedores activos."""
    import re as _re
    own_conn = conn is None
    if own_conn:
        conn = get_connection()
    by_cuit = {}
    by_name = {}
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT nombre, cuit, sucursal FROM proveedores
            WHERE is_deleted = 0 AND TRIM(COALESCE(sucursal, '')) != ''
            ORDER BY id ASC
        """)
        for pr in cur.fetchall():
            suc_n = normalize_sucursal(pr['sucursal'])
            if not suc_n:
                continue
            p_nom_l = str(pr['nombre'] or '').strip().lower()
            p_cuit_d = _re.sub(r'\D', '', str(pr['cuit'] or ''))
            if p_cuit_d and p_cuit_d not in by_cuit:
                by_cuit[p_cuit_d] = suc_n
            if p_nom_l and p_nom_l not in by_name:
                by_name[p_nom_l] = suc_n
        return by_cuit, by_name
    finally:
        if own_conn:
            conn.close()

def update_supplier_meta(nombre_or_id, alias=None, categoria=None, subcategoria=None, allow_reset_categoria=False, sucursal=None, allow_reset_sucursal=False):
    """
    Actualiza atómicamente el alias (nombre de fantasía), categoría, subcategoría y sucursal de un proveedor.
    Reglas de persistencia estrictas:
    - NUNCA degrada una categoría real asignada a 'General' o vacío salvo que allow_reset_categoria=True explícitamente.
    - NUNCA borra una sucursal asignada salvo que allow_reset_sucursal=True explícitamente.
    - Si se especifica subcategoría pero la categoría es 'General' o vacía, infiere la categoría padre.
    - Registra categoria_updated_at y sucursal_updated_at para arbitraje determinista contra sobrescrituras en Firebase Sync.
    Retorna el diccionario actualizado del proveedor (truthy) o None si no se encontró.
    """
    import datetime as dt_mod
    conn = get_connection()
    cursor = conn.cursor()
    try:
        now_iso = dt_mod.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        if isinstance(nombre_or_id, int) or str(nombre_or_id).strip().isdigit():
            cursor.execute("SELECT * FROM proveedores WHERE id = ?", (int(str(nombre_or_id).strip()),))
        else:
            cursor.execute("SELECT * FROM proveedores WHERE LOWER(TRIM(nombre)) = ?", (str(nombre_or_id).strip().lower(),))
        prov = cursor.fetchone()
        if not prov:
            return None

        prov_keys = prov.keys()
        current_alias = (prov['alias'] or '').strip()
        current_cat = (prov['categoria'] or '').strip() or 'General'
        current_subcat = (prov['subcategoria'] or '').strip()
        current_cat_ts = (prov['categoria_updated_at'] or '') if 'categoria_updated_at' in prov_keys else ''
        current_suc = normalize_sucursal(prov['sucursal']) if 'sucursal' in prov_keys else ''
        current_suc_ts = (prov['sucursal_updated_at'] or '') if 'sucursal_updated_at' in prov_keys else ''
        prov_name = prov['nombre']

        final_alias = str(alias).strip() if alias is not None else current_alias
        final_subcat = str(subcategoria).strip() if subcategoria is not None else current_subcat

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

        if final_subcat and is_generic_category(final_cat):
            inferred = infer_parent_category(cursor, final_subcat)
            if inferred:
                final_cat = inferred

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

        cat_changed = (final_cat.lower() != current_cat.lower())
        if cat_changed or (categoria is not None and (not is_generic_category(final_cat) or allow_reset_categoria)):
            final_cat_ts = now_iso
        else:
            final_cat_ts = current_cat_ts

        suc_changed = (final_suc.lower() != current_suc.lower())
        if suc_changed or (sucursal is not None and (bool(final_suc) or allow_reset_sucursal)):
            final_suc_ts = now_iso
        else:
            final_suc_ts = current_suc_ts

        det_uuid = get_deterministic_supplier_uuid(prov_name)

        cursor.execute('''
            UPDATE proveedores 
            SET alias = ?, categoria = ?, subcategoria = ?, sucursal = ?,
                uuid = ?, updated_at = ?, categoria_updated_at = ?, sucursal_updated_at = ?, sync_status = 0
            WHERE id = ?
        ''', (final_alias, final_cat, final_subcat, final_suc, det_uuid, now_iso, final_cat_ts, final_suc_ts, prov['id']))
        conn.commit()
        return {
            "id": prov['id'],
            "nombre": prov_name,
            "cuit": prov['cuit'] or '',
            "alias": final_alias,
            "categoria": final_cat,
            "subcategoria": final_subcat,
            "sucursal": final_suc,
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

def get_all_unique_suppliers():
    """
    Retorna los proveedores configurados sin duplicados de mayúsculas/minúsculas,
    priorizando siempre registros con categoría personalizada asignada.
    """
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT id, nombre, cuit, categoria, subcategoria, sucursal, alias, uuid, updated_at, categoria_updated_at, sucursal_updated_at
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
                rows.append(rd)
        rows.sort(key=lambda x: (x.get('nombre') or '').lower())
        return rows
    finally:
        conn.close()

def get_categories_tree():
    """Retorna las categorías principales con sus subcategorías anidadas sin duplicados."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM categorias_gastos ORDER BY nombre COLLATE NOCASE ASC")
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

        target_main = main_cats_map.get(p_nom) if p_nom else None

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
    """Retorna lista plana de todas las categorías y subcategorías sin duplicados."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM categorias_gastos ORDER BY nombre COLLATE NOCASE ASC")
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
    """Crea una nueva categoría o subcategoría evitando duplicados y guardando padre_nombre portable."""
    import datetime as dt_mod
    conn = get_connection()
    cursor = conn.cursor()
    try:
        now_iso = dt_mod.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        p_id = int(padre_id) if padre_id and str(padre_id).isdigit() and int(padre_id) > 0 else None
        p_nom_clean = str(padre_nombre or '').strip()

        if p_id is not None and not p_nom_clean:
            cursor.execute("SELECT nombre FROM categorias_gastos WHERE id = ?", (p_id,))
            p_row = cursor.fetchone()
            if p_row:
                p_nom_clean = (p_row['nombre'] or '').strip()
        elif p_id is None and p_nom_clean:
            cursor.execute("SELECT id, nombre FROM categorias_gastos WHERE LOWER(TRIM(nombre)) = ? AND padre_id IS NULL LIMIT 1", (p_nom_clean.lower(),))
            p_row = cursor.fetchone()
            if p_row:
                p_id = p_row['id']
                p_nom_clean = (p_row['nombre'] or '').strip()

        det_uuid = get_deterministic_category_uuid(nombre, p_nom_clean or None)

        if p_id is None:
            cursor.execute("SELECT * FROM categorias_gastos WHERE LOWER(TRIM(nombre)) = ? AND padre_id IS NULL", (nombre.strip().lower(),))
        else:
            cursor.execute(
                "SELECT * FROM categorias_gastos WHERE (LOWER(TRIM(nombre)) = ? AND (padre_id = ? OR LOWER(TRIM(COALESCE(padre_nombre,''))) = ?)) OR uuid = ?",
                (nombre.strip().lower(), p_id, p_nom_clean.lower(), det_uuid)
            )
        existing = cursor.fetchone()
        if existing:
            res = dict(existing)
            if p_id is not None and p_nom_clean and (res.get('padre_nombre') != p_nom_clean or res.get('padre_id') != p_id):
                cursor.execute(
                    "UPDATE categorias_gastos SET padre_id = ?, padre_nombre = ?, uuid = ?, updated_at = ?, sync_status = 0 WHERE id = ?",
                    (p_id, p_nom_clean, det_uuid, now_iso, res['id'])
                )
                conn.commit()
                res['padre_id'] = p_id
                res['padre_nombre'] = p_nom_clean
                res['uuid'] = det_uuid
            return res

        cursor.execute('''
            INSERT INTO categorias_gastos (nombre, padre_id, padre_nombre, icono, color, uuid, updated_at, sync_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, 0)
        ''', (nombre.strip(), p_id, p_nom_clean, icono.strip() or 'fa-tag', color.strip() or '#3b82f6', det_uuid, now_iso))
        new_id = cursor.lastrowid
        conn.commit()
        return {"id": new_id, "nombre": nombre.strip(), "padre_id": p_id, "padre_nombre": p_nom_clean, "uuid": det_uuid, "icono": icono, "color": color}
    finally:
        conn.close()

def delete_category(category_id):
    """Elimina una categoría y sus subcategorías."""
    conn = get_connection()
    cursor = conn.cursor()
    uuids_to_delete = []
    try:
        cursor.execute("SELECT uuid FROM categorias_gastos WHERE id = ? OR padre_id = ?", (category_id, category_id))
        uuids_to_delete = [r['uuid'] for r in cursor.fetchall() if r['uuid']]
    except Exception:
        pass

    cursor.execute("DELETE FROM categorias_gastos WHERE padre_id = ?", (category_id,))
    cursor.execute("DELETE FROM categorias_gastos WHERE id = ?", (category_id,))
    conn.commit()
    conn.close()

    if uuids_to_delete:
        try:
            import firebase_sync
            if firebase_sync._firestore_db:
                for u in uuids_to_delete:
                    try:
                        firebase_sync._firestore_db.collection('categorias_gastos').document(u).delete()
                    except Exception:
                        pass
        except Exception as e:
            print(f"[db_manager] Error borrando categorías de Firestore: {e}")

    return True

def update_supplier_category(nombre_or_id, categoria, subcategoria='', allow_reset_categoria=False):
    """Actualiza la categoría y subcategoría de un proveedor."""
    return update_supplier_meta(
        nombre_or_id,
        categoria=categoria,
        subcategoria=subcategoria,
        allow_reset_categoria=allow_reset_categoria
    )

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
            'edenor': ('Servicios & Mantenimiento', 'Mantenimiento'),
            'papelera bayres': ('Papelería & Descartables', ''),
            'bolsas de vacio': ('Papelería & Descartables', ''),
            'don antonio "pan miga"': ('Panadería & Harinas', ''),
            'sueño verde': ('Verdulería', ''),
            'ruta verde': ('Verdulería', ''),
            'ruta verde (mercado central)': ('Verdulería', ''),
            'mozzaré': ('Lácteos & Quesos', ''),
            'mozzarí': ('Lácteos & Quesos', ''),
            'mozzari': ('Lácteos & Quesos', ''),
            'maricre': ('Lácteos & Quesos', ''),
            'alcohol "el burro"': ('Bebidas', 'Alcohol'),
            'hielo san martín': ('Almacén', ''),
            'helado "latto"': ('Lácteos & Quesos', 'Helado'),
            'ceamse': ('Impuestos & Tasas', ''),
            'librería "el estudio"': ('Papelería & Descartables', ''),
            'iluminación castelar': ('Servicios & Mantenimiento', 'Mantenimiento'),
            'pedidosya': ('Servicios & Mantenimiento', 'Operativo'),
            'boragoshop iluminacion': ('Servicios & Mantenimiento', 'Mantenimiento'),
            'fase electricidad': ('Servicios & Mantenimiento', 'Mantenimiento'),
            'carnes franco': ('Carnes', 'Vacuno'),
        }

        cursor.execute("SELECT id, nombre, color, icono, uuid FROM categorias_gastos WHERE padre_id IS NULL AND COALESCE(TRIM(padre_nombre), '') = '' ORDER BY id ASC")
        main_rows = cursor.fetchall()
        canonical_main = {}
        canonical_main_names = {}
        canonical_id_to_name = {}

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

        for nom_l, canon_id in canonical_main.items():
            det_uuid = get_deterministic_category_uuid(canonical_main_names[nom_l])
            cursor.execute("SELECT uuid FROM categorias_gastos WHERE id = ?", (canon_id,))
            row_u = cursor.fetchone()
            if row_u and row_u['uuid'] != det_uuid:
                cursor.execute("UPDATE categorias_gastos SET uuid = ?, updated_at = ?, sync_status = 0 WHERE id = ?", (det_uuid, now_iso, canon_id))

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

            if p_nom_existing and p_nom_existing.lower() in canonical_main:
                target_parent_id = canonical_main[p_nom_existing.lower()]
                target_parent_name = canonical_main_names[p_nom_existing.lower()]
            elif s_nom_norm in SUBCAT_PARENT_MAP:
                target_l = SUBCAT_PARENT_MAP[s_nom_norm].lower()
                if target_l in canonical_main:
                    target_parent_id = canonical_main[target_l]
                    target_parent_name = canonical_main_names[target_l]
            elif p_id in canonical_id_to_name:
                target_parent_id = p_id
                target_parent_name = canonical_id_to_name[p_id]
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

        cursor.execute("""
            UPDATE proveedores
            SET categoria_updated_at = COALESCE(NULLIF(TRIM(updated_at), ''), ?),
                sync_status = 0
            WHERE categoria IS NOT NULL AND TRIM(categoria) != ''
              AND LOWER(TRIM(categoria)) NOT IN ('general', 'sin rubro', 'sin asignar', 'sin categorizar')
              AND (categoria_updated_at IS NULL OR TRIM(categoria_updated_at) = '')
        """, (now_iso,))

        cursor.execute("SELECT id, nombre, uuid FROM proveedores")
        for prov in cursor.fetchall():
            correct_uuid = get_deterministic_supplier_uuid(prov['nombre'])
            if prov['uuid'] != correct_uuid:
                cursor.execute("UPDATE proveedores SET uuid = ?, sync_status = 0 WHERE id = ?", (correct_uuid, prov['id']))

        conn.commit()
        print("[db_manager] Limpieza y normalización de categorías y proveedores completada exitosamente.")
    finally:
        conn.close()

def save_processed_invoice(year, month, supplier, filename, filepath, total=0, cuit='', cae='', fecha='', fecha_procesado='', arca_match=0, arca_id=None, match_metodo='', match_date='', fiscal_ocr_json=''):
    import uuid as _uuid
    conn = get_connection()
    cursor = conn.cursor()
    now_iso = __import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    if not fecha_procesado:
        fecha_procesado = now_iso
    try:
        cursor.execute('''
            INSERT INTO facturas_procesadas (year, month, supplier, filename, filepath, total, cuit, cae, fecha, fecha_procesado, arca_match, arca_id, match_metodo, match_date, fiscal_ocr_json, uuid, updated_at, sync_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
        ''', (year, month, supplier, filename, filepath, total, cuit, cae, fecha, fecha_procesado, arca_match, arca_id, match_metodo, match_date, fiscal_ocr_json or '', _uuid.uuid4().hex, now_iso))
        row_id = cursor.lastrowid
        conn.commit()
        return row_id
    finally:
        conn.close()

def marcar_factura_recibida_directa(supplier_name='', pv=None, num=None, cae=None, cuit=None, total=None, fecha=None, filename='', filepath='', conn=None):
    """
    Marca directamente como recibida una factura en arca_compras_csv y asegura que
    esté vinculada o registrada en facturas_procesadas.
    Ideal para comprobantes duplicados, re-escaneados o confirmación manual/automática.
    """
    import re
    import datetime as dt_module

    close_at_end = False
    if conn is None:
        conn = get_connection()
        close_at_end = True

    try:
        cursor = conn.cursor()
        now_iso = dt_module.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        def clean_digits(val):
            return re.sub(r'\D', '', str(val or ''))

        def normalize_name(val):
            if not val:
                return ""
            s = str(val).lower()
            for ch in ['.', ',', '-', '/', '(', ')', '"', "'", 's.a.', 'sa', 's.r.l.', 'srl', 's.c.a.', 'sca']:
                s = s.replace(ch, ' ')
            return ' '.join(s.split())

        cae_clean = clean_digits(cae)
        cuit_clean = clean_digits(cuit)
        pv_int = int(pv) if pv is not None and str(pv).strip().isdigit() else None
        num_int = int(num) if num is not None and str(num).strip().isdigit() else None
        norm_supp = normalize_name(supplier_name)
        total_float = float(total or 0)
        fecha_str = (fecha or '').strip()[:10]

        matched_arca = None
        match_rule = ""

        # 1. Búsqueda por CAE
        if cae_clean and len(cae_clean) >= 10:
            cursor.execute("""
                SELECT id, denominacion_emisor, punto_venta, nro_comprobante, cae, nro_doc_emisor, imp_total, factura_recibida, fecha_emision
                FROM arca_compras_csv 
                WHERE cae = ?
                LIMIT 1
            """, (cae_clean,))
            r = cursor.fetchone()
            if r:
                matched_arca = dict(r)
                match_rule = "CAE"

        # 2. Búsqueda por Punto de Venta + Número de Comprobante
        if not matched_arca and pv_int is not None and num_int is not None:
            cursor.execute("""
                SELECT id, denominacion_emisor, punto_venta, nro_comprobante, cae, nro_doc_emisor, imp_total, factura_recibida, fecha_emision
                FROM arca_compras_csv 
                WHERE CAST(punto_venta AS INTEGER) = ? AND CAST(nro_comprobante AS INTEGER) = ?
            """, (pv_int, num_int))
            cands = [dict(row) for row in cursor.fetchall()]
            if len(cands) == 1:
                matched_arca = cands[0]
                match_rule = "PV_COMP_EXACT"
            elif len(cands) > 1:
                for cand in cands:
                    cand_cuit = clean_digits(cand.get('nro_doc_emisor'))
                    cand_denom = normalize_name(cand.get('denominacion_emisor'))
                    if cuit_clean and cand_cuit and cuit_clean == cand_cuit:
                        matched_arca = cand
                        match_rule = "PV_COMP_CUIT"
                        break
                    first_w = norm_supp.split()[0] if norm_supp else ""
                    if first_w and (first_w in cand_denom or cand_denom in norm_supp):
                        matched_arca = cand
                        match_rule = "PV_COMP_PROV"
                        break
                if not matched_arca:
                    matched_arca = cands[0]
                    match_rule = "PV_COMP_DEFAULT"

        # 3. Búsqueda por Proveedor (CUIT o Nombre) + Fecha + Total
        if not matched_arca and total_float > 0 and (fecha_str or norm_supp):
            if cuit_clean:
                cursor.execute("""
                    SELECT id, denominacion_emisor, punto_venta, nro_comprobante, cae, nro_doc_emisor, imp_total, factura_recibida, fecha_emision
                    FROM arca_compras_csv 
                    WHERE nro_doc_emisor = ? AND ABS(imp_total - ?) <= 0.5
                """, (cuit_clean, total_float))
                cands = [dict(row) for row in cursor.fetchall()]
                if cands:
                    matched_arca = cands[0]
                    match_rule = "CUIT_TOTAL"
            
            if not matched_arca and fecha_str:
                cursor.execute("""
                    SELECT id, denominacion_emisor, punto_venta, nro_comprobante, cae, nro_doc_emisor, imp_total, factura_recibida, fecha_emision
                    FROM arca_compras_csv 
                    WHERE fecha_emision = ? AND ABS(imp_total - ?) <= 0.5
                """, (fecha_str, total_float))
                cands = [dict(row) for row in cursor.fetchall()]
                for cand in cands:
                    cand_denom = normalize_name(cand.get('denominacion_emisor'))
                    first_w = norm_supp.split()[0] if norm_supp else ""
                    if first_w and (first_w in cand_denom or cand_denom in norm_supp):
                        matched_arca = cand
                        match_rule = "PROV_FECHA_TOTAL"
                        break

        arca_id = None
        if matched_arca:
            arca_id = matched_arca['id']
            # Marcar factura_recibida = 1 en ARCA
            cursor.execute("""
                UPDATE arca_compras_csv 
                SET factura_recibida = 1, updated_at = ?, sync_status = 0 
                WHERE id = ?
            """, (now_iso, arca_id))

        # Verificar / Actualizar facturas_procesadas
        final_pv = pv_int or (int(matched_arca['punto_venta']) if matched_arca and str(matched_arca.get('punto_venta', '')).strip().isdigit() else None)
        final_num = num_int or (int(matched_arca['nro_comprobante']) if matched_arca and str(matched_arca.get('nro_comprobante', '')).strip().isdigit() else None)
        final_cae = cae_clean or (matched_arca.get('cae') if matched_arca else '')
        final_cuit = cuit_clean or (matched_arca.get('nro_doc_emisor') if matched_arca else '')
        final_total = total_float if total_float > 0 else (float(matched_arca.get('imp_total') or 0) if matched_arca else 0)
        final_fecha = fecha_str or (matched_arca.get('fecha_emision') if matched_arca else now_iso[:10])

        # Buscar si ya existe en facturas_procesadas
        inv_proc = None
        if arca_id:
            cursor.execute("SELECT id FROM facturas_procesadas WHERE arca_id = ? LIMIT 1", (arca_id,))
            r = cursor.fetchone()
            if r:
                inv_proc = dict(r)
        
        if not inv_proc and filename:
            cursor.execute("SELECT id FROM facturas_procesadas WHERE filename = ? AND supplier = ? LIMIT 1", (filename, supplier_name))
            r = cursor.fetchone()
            if r:
                inv_proc = dict(r)

        if not inv_proc and final_pv is not None and final_num is not None:
            pat_f = f"%{final_pv:04d}%{final_num:08d}%"
            pat_f5 = f"%{final_pv:05d}%{final_num:08d}%"
            cursor.execute("SELECT id FROM facturas_procesadas WHERE (filename LIKE ? OR filename LIKE ?) AND supplier = ? LIMIT 1", (pat_f, pat_f5, supplier_name))
            r = cursor.fetchone()
            if r:
                inv_proc = dict(r)

        if inv_proc:
            cursor.execute("""
                UPDATE facturas_procesadas 
                SET arca_match = CASE WHEN ? IS NOT NULL THEN 1 ELSE arca_match END,
                    arca_id = COALESCE(?, arca_id),
                    match_metodo = CASE WHEN ? != '' THEN ? ELSE match_metodo END,
                    match_date = CASE WHEN ? IS NOT NULL THEN ? ELSE match_date END,
                    cae = COALESCE(NULLIF(cae, ''), ?),
                    cuit = COALESCE(NULLIF(cuit, ''), ?),
                    total = CASE WHEN total = 0 THEN ? ELSE total END,
                    updated_at = ?,
                    sync_status = 0
                WHERE id = ?
            """, (arca_id, arca_id, match_rule, match_rule, arca_id, now_iso, final_cae, final_cuit, final_total, now_iso, inv_proc['id']))
        else:
            y_str = final_fecha[:4] if len(final_fecha) >= 4 else now_iso[:4]
            m_num = int(final_fecha[5:7]) if len(final_fecha) >= 7 and final_fecha[5:7].isdigit() else int(now_iso[5:7])
            m_es_map = {1:"Enero",2:"Febrero",3:"Marzo",4:"Abril",5:"Mayo",6:"Junio",7:"Julio",8:"Agosto",9:"Septiembre",10:"Octubre",11:"Noviembre",12:"Diciembre"}
            m_str = m_es_map.get(m_num, "Septiembre")
            f_name = filename or (f"{final_pv:04d} - {final_num:08d}.pdf" if final_pv and final_num else "comprobante.pdf")
            f_path = filepath or f"{y_str}/{m_str}/{supplier_name}/{f_name}"
            cursor.execute("""
                INSERT INTO facturas_procesadas (
                    year, month, supplier, filename, filepath, total, cuit, cae, fecha, fecha_procesado,
                    arca_match, arca_id, match_metodo, match_date, updated_at, sync_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """, (
                y_str, m_str, supplier_name, f_name, f_path, final_total,
                final_cuit, final_cae, final_fecha, now_iso,
                1 if arca_id else 0, arca_id, match_rule, now_iso if arca_id else '', now_iso
            ))

        conn.commit()
        return {
            "success": True,
            "arca_id": arca_id,
            "matched_arca": matched_arca is not None,
            "rule": match_rule,
            "emisor": matched_arca.get('denominacion_emisor') if matched_arca else supplier_name
        }
    except Exception as e:
        print(f"Error en marcar_factura_recibida_directa: {e}", flush=True)
        return {"success": False, "error": str(e)}
    finally:
        if close_at_end:
            conn.close()

def reconciliar_facturas_con_arca(conn=None, factura_id=None):
    """
    Motor de conciliación retroactiva automática entre facturas físicas escaneadas (facturas_procesadas)
    y compras registradas en ARCA (arca_compras_csv).
    
    Resuelve el desfasaje temporal cuando una factura física se escanea antes de que el CSV o bot de ARCA
    hayan descargado e importado el comprobante al sistema.
    
    Criterios de emparejamiento (Multinivel):
    - Tier 1: CAE exacto (14 dígitos)
    - Tier 2: Punto de Venta + Número de Comprobante + Proveedor (CUIT o Nombre)
    - Tier 3: Proveedor + Fecha de Emisión + Importe Total
    
    Al hacer match:
    - arca_compras_csv: factura_recibida = 1, updated_at = now, sync_status = 0
    - facturas_procesadas: arca_match = 1, arca_id = arca.id, match_metodo = Tier, match_date = now, updated_at = now, sync_status = 0
      (y completa CAE, CUIT e importe si faltaban en la factura escaneada).
    """
    import re
    import datetime as dt_module

    close_at_end = False
    if conn is None:
        conn = get_connection()
        close_at_end = True

    try:
        cursor = conn.cursor()
        now_iso = dt_module.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        # Buscar comprobantes en facturas_procesadas que no estén vinculados (o solo factura_id si se especifica)
        if factura_id is not None:
            cursor.execute("""
                SELECT id, year, month, supplier, filename, filepath, total, cuit, cae, fecha, arca_match, arca_id 
                FROM facturas_procesadas 
                WHERE id = ? AND (arca_match = 0 OR arca_match IS NULL OR arca_id IS NULL)
            """, (factura_id,))
        else:
            cursor.execute("""
                SELECT id, year, month, supplier, filename, filepath, total, cuit, cae, fecha, arca_match, arca_id 
                FROM facturas_procesadas 
                WHERE arca_match = 0 OR arca_match IS NULL OR arca_id IS NULL
            """)
        pending_scanned = [dict(r) for r in cursor.fetchall()]

        if not pending_scanned:
            return {"total_pendientes": 0, "vinculadas_nuevas": 0, "detalles": []}

        matched_count = 0
        detalles = []

        def clean_digits(val):
            return re.sub(r'\D', '', str(val or ''))

        def normalize_name(val):
            if not val:
                return ""
            s = str(val).lower()
            for ch in ['.', ',', '-', '/', '(', ')', '"', "'", 's.a.', 'sa', 's.r.l.', 'srl', 's.c.a.', 'sca']:
                s = s.replace(ch, ' ')
            return ' '.join(s.split())

        for inv in pending_scanned:
            inv_id = inv['id']
            supplier = inv.get('supplier') or ''
            filename = inv.get('filename') or ''
            scanned_cuit = clean_digits(inv.get('cuit'))
            scanned_cae = clean_digits(inv.get('cae'))
            scanned_fecha = (inv.get('fecha') or '').strip()[:10]
            scanned_total = float(inv.get('total') or 0)

            # Extraer PV y Número de Comprobante del nombre de archivo
            m = re.search(r'(\d{1,5})\s*-\s*(\d{1,8})', filename)
            pv_int, comp_int = None, None
            if m:
                pv_int = int(m.group(1))
                comp_int = int(m.group(2))

            matched_arca = None
            match_rule = ""

            # --- TIER 1: Match por CAE ---
            if scanned_cae and len(scanned_cae) >= 10:
                cursor.execute("""
                    SELECT id, denominacion_emisor, punto_venta, nro_comprobante, cae, nro_doc_emisor, imp_total, factura_recibida 
                    FROM arca_compras_csv 
                    WHERE cae = ?
                    LIMIT 1
                """, (scanned_cae,))
                row = cursor.fetchone()
                if row:
                    matched_arca = dict(row)
                    match_rule = "CAE"

            # --- TIER 2: Match por Punto de Venta + Número de Comprobante + Proveedor ---
            if not matched_arca and pv_int is not None and comp_int is not None:
                cursor.execute("""
                    SELECT id, denominacion_emisor, punto_venta, nro_comprobante, cae, nro_doc_emisor, imp_total, factura_recibida 
                    FROM arca_compras_csv 
                    WHERE CAST(punto_venta AS INTEGER) = ? AND CAST(nro_comprobante AS INTEGER) = ?
                """, (pv_int, comp_int))
                candidates = [dict(r) for r in cursor.fetchall()]

                if len(candidates) == 1:
                    matched_arca = candidates[0]
                    match_rule = "PV_COMP_EXACT"
                elif len(candidates) > 1:
                    norm_supp = normalize_name(supplier)
                    for cand in candidates:
                        cand_cuit = clean_digits(cand.get('nro_doc_emisor'))
                        cand_denom = normalize_name(cand.get('denominacion_emisor'))
                        if scanned_cuit and cand_cuit and scanned_cuit == cand_cuit:
                            matched_arca = cand
                            match_rule = "PV_COMP_CUIT"
                            break
                        first_word = norm_supp.split()[0] if norm_supp else ""
                        if first_word and (first_word in cand_denom or cand_denom in norm_supp):
                            matched_arca = cand
                            match_rule = "PV_COMP_PROV"
                            break
                    if not matched_arca:
                        matched_arca = candidates[0]
                        match_rule = "PV_COMP_DEFAULT"

            # --- TIER 3: Match por Proveedor + Fecha Emisión + Importe Total ---
            if not matched_arca and scanned_total > 0 and scanned_fecha and supplier:
                cursor.execute("""
                    SELECT id, denominacion_emisor, punto_venta, nro_comprobante, cae, nro_doc_emisor, imp_total, factura_recibida 
                    FROM arca_compras_csv 
                    WHERE fecha_emision = ? AND ABS(imp_total - ?) <= 0.05
                """, (scanned_fecha, scanned_total))
                date_cands = [dict(r) for r in cursor.fetchall()]
                norm_supp = normalize_name(supplier)
                first_word = norm_supp.split()[0] if norm_supp else ""
                for cand in date_cands:
                    cand_denom = normalize_name(cand.get('denominacion_emisor'))
                    if first_word and (first_word in cand_denom or cand_denom in norm_supp):
                        matched_arca = cand
                        match_rule = "PROV_FECHA_TOTAL"
                        break

            # Si encontramos coincidencia, ejecutar la vinculación bidireccional
            if matched_arca:
                arca_id = matched_arca['id']
                arca_cae = matched_arca.get('cae') or ''
                arca_cuit = matched_arca.get('nro_doc_emisor') or ''
                arca_total = float(matched_arca.get('imp_total') or 0)

                # 1. Actualizar arca_compras_csv
                cursor.execute("""
                    UPDATE arca_compras_csv 
                    SET factura_recibida = 1, updated_at = ?, sync_status = 0 
                    WHERE id = ?
                """, (now_iso, arca_id))

                # 2. Actualizar facturas_procesadas
                final_cae = scanned_cae or arca_cae
                final_cuit = scanned_cuit or arca_cuit
                final_total = scanned_total if scanned_total > 0 else arca_total

                cursor.execute("""
                    UPDATE facturas_procesadas 
                    SET arca_match = 1, 
                        arca_id = ?, 
                        match_date = ?, 
                        match_metodo = ?, 
                        cae = COALESCE(NULLIF(cae, ''), ?),
                        cuit = COALESCE(NULLIF(cuit, ''), ?),
                        total = CASE WHEN total = 0 THEN ? ELSE total END,
                        updated_at = ?, 
                        sync_status = 0 
                    WHERE id = ?
                """, (arca_id, now_iso, match_rule, final_cae, final_cuit, final_total, now_iso, inv_id))

                matched_count += 1
                detalles.append({
                    "factura_id": inv_id,
                    "filename": filename,
                    "supplier": supplier,
                    "arca_id": arca_id,
                    "arca_emisor": matched_arca.get('denominacion_emisor'),
                    "regla": match_rule
                })

        conn.commit()

        # Si hubo vinculaciones, disparar sincronización a Firebase en hilo daemon desacoplado
        if matched_count > 0:
            try:
                import threading
                import firebase_sync
                threading.Thread(target=firebase_sync.sync_cycle, daemon=True).start()
            except Exception as e_fs:
                print(f"[ARCA-RECONCILE] Aviso sincronizando a Firebase: {e_fs}", flush=True)

        return {
            "total_pendientes": len(pending_scanned),
            "vinculadas_nuevas": matched_count,
            "detalles": detalles
        }
    finally:
        if close_at_end:
            conn.close()

def get_processed_invoices_from_db():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM facturas_procesadas ORDER BY id DESC")
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def normalize_supplier_name(val):
    if not val:
        return ""
    import unicodedata
    import re
    s = str(val).lower()
    s = ''.join(c for c in unicodedata.normalize('NFD', s) if unicodedata.category(c) != 'Mn')
    s = re.sub(r'[^a-z0-9\s]', ' ', s)
    s = re.sub(r'\s+', ' ', s)
    return s.strip()


def get_cae_conflicts():
    """
    Detecta facturas con conflicto de CAE:
    Casos donde el mismo CAE (no vacío) fue asignado a 2 o más proveedores distintos.
    Cruza con arca_compras_csv para determinar cuál coincide con el emisor fiscal oficial de AFIP/ARCA.
    """
    import re
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT cae, COUNT(DISTINCT supplier) as supp_count
            FROM facturas_procesadas
            WHERE cae IS NOT NULL AND cae != '' AND cae != '0' AND (is_deleted = 0 OR is_deleted IS NULL)
            GROUP BY cae
            HAVING supp_count > 1
        """)
        conflict_caes = [row['cae'] for row in cursor.fetchall()]

        conflicts = []
        for cae in conflict_caes:
            cursor.execute("""
                SELECT id, year, month, supplier, filename, filepath, total, cuit, cae, fecha, fecha_procesado, arca_match, arca_id
                FROM facturas_procesadas
                WHERE cae = ? AND (is_deleted = 0 OR is_deleted IS NULL)
                ORDER BY id DESC
            """, (cae,))
            inv_rows = [dict(r) for r in cursor.fetchall()]

            # Buscar emisor oficial en arca_compras_csv
            cursor.execute("""
                SELECT id, fecha_emision, nro_doc_emisor, denominacion_emisor, punto_venta, nro_comprobante, imp_total, cae
                FROM arca_compras_csv
                WHERE cae = ?
                ORDER BY id DESC LIMIT 1
            """, (cae,))
            arca_row = cursor.fetchone()
            arca_info = dict(arca_row) if arca_row else None

            arca_norm = normalize_supplier_name(arca_info['denominacion_emisor']) if arca_info and arca_info.get('denominacion_emisor') else ''
            arca_cuit = re.sub(r'\D', '', str(arca_info.get('nro_doc_emisor') or '')) if arca_info else ''

            invoices_detail = []
            for inv in inv_rows:
                s_norm = normalize_supplier_name(inv['supplier'])
                c_clean = re.sub(r'\D', '', str(inv.get('cuit') or ''))
                
                is_official = False
                if arca_info:
                    if arca_cuit and c_clean and arca_cuit == c_clean:
                        is_official = True
                    elif arca_norm and (s_norm in arca_norm or arca_norm in s_norm):
                        is_official = True

                invoices_detail.append({
                    "id": inv['id'],
                    "supplier": inv['supplier'],
                    "filename": inv['filename'],
                    "filepath": inv['filepath'],
                    "total": inv['total'],
                    "cuit": inv['cuit'],
                    "fecha": inv['fecha'],
                    "fecha_procesado": inv['fecha_procesado'],
                    "arca_match": bool(inv['arca_match']),
                    "is_arca_official": is_official
                })

            factura_num = inv_rows[0]['filename'].replace('.pdf', '') if inv_rows else ''
            conflicts.append({
                "cae": cae,
                "factura_numero": factura_num,
                "arca_oficial": arca_info,
                "invoices": invoices_detail
            })

        return conflicts
    finally:
        conn.close()


def resolve_cae_conflict(cae, keep_id, delete_id=None):
    """
    Resuelve un conflicto de CAE:
    - Conserva la factura con id `keep_id`.
    - Elimina todas las facturas erróneas con ese CAE:
      * Borra el archivo físico erróneo de Facturas_Procesadas con protección total de rutas.
      * Borra el documento en Firebase Cloud para evitar reaparición o conflicto fantasma.
      * Borra el registro de facturas_procesadas en SQLite.
    - Asegura que keep_id quede formalmente vinculada con su registro de ARCA Compras.
    - Limpia registros/user_history.json de las entradas erróneas.
    """
    conn = get_connection()
    cursor = conn.cursor()
    try:
        # Obtener factura a conservar
        cursor.execute("SELECT * FROM facturas_procesadas WHERE id = ?", (keep_id,))
        keep_row = cursor.fetchone()
        if not keep_row:
            return {"success": False, "message": f"No se encontró la factura a conservar con ID {keep_id}"}
        keep_dict = dict(keep_row)
        keep_rel_path = (keep_dict.get('filepath') or '').replace('/', os.sep).lower()

        # Determinar facturas a eliminar
        del_ids = set()
        if delete_id is not None:
            if isinstance(delete_id, (list, tuple, set)):
                for x in delete_id:
                    try:
                        if int(x) != int(keep_id):
                            del_ids.add(int(x))
                    except Exception:
                        pass
            else:
                try:
                    if int(delete_id) != int(keep_id):
                        del_ids.add(int(delete_id))
                except Exception:
                    pass

        # Siempre incluir cualquier otra factura con el mismo CAE para resolver el conflicto completamente
        cursor.execute("SELECT id FROM facturas_procesadas WHERE cae = ? AND id != ?", (cae, keep_id))
        for r in cursor.fetchall():
            del_ids.add(r['id'])

        deleted_suppliers = set()
        for d_id in del_ids:
            cursor.execute("SELECT * FROM facturas_procesadas WHERE id = ?", (d_id,))
            del_row = cursor.fetchone()
            if not del_row:
                continue
            del_dict = dict(del_row)
            deleted_suppliers.add(del_dict.get('supplier', ''))

            # 1. Eliminar archivo físico de la factura errónea con manejo seguro de excepciones
            rel_path = del_dict.get('filepath') or ''
            if rel_path:
                try:
                    norm_rel = rel_path.replace('/', os.sep).lower()
                    if norm_rel != keep_rel_path:
                        full_path = os.path.join(config.OUTPUT_FOLDER, rel_path.replace('/', os.sep))
                        if os.path.exists(full_path):
                            try:
                                os.remove(full_path)
                                print(f"[CONFLICTO-CAE] Archivo erróneo eliminado del disco: {full_path}", flush=True)
                            except Exception as e_rm:
                                print(f"[CONFLICTO-CAE] Aviso eliminando archivo erróneo: {e_rm}", flush=True)
                except Exception as e_path:
                    print(f"[CONFLICTO-CAE] Aviso verificando ruta de archivo: {e_path}", flush=True)

            # 2. Eliminar registro en Firebase Cloud para que no se vuelva a descargar
            del_uuid = del_dict.get('uuid')
            if del_uuid:
                try:
                    import firebase_sync
                    firebase_sync.delete_document('facturas_procesadas', del_uuid)
                except Exception as e_fb:
                    print(f"[CONFLICTO-CAE] Aviso eliminando de Firebase: {e_fb}", flush=True)

            # 3. Eliminar registro de facturas_procesadas en SQLite local
            cursor.execute("DELETE FROM facturas_procesadas WHERE id = ?", (d_id,))

        # 4. Vincular formalmente la factura correcta con ARCA Compras si hay coincidencia
        cursor.execute("SELECT id FROM arca_compras_csv WHERE cae = ? LIMIT 1", (cae,))
        arca_match = cursor.fetchone()
        if arca_match:
            arca_id = arca_match['id']
            cursor.execute("""
                UPDATE facturas_procesadas 
                SET arca_match = 1, arca_id = ?, match_metodo = 'RESOLUCION_CONFLICTO', sync_status = 0
                WHERE id = ?
            """, (arca_id, keep_id))
            cursor.execute("""
                UPDATE arca_compras_csv 
                SET factura_recibida = 1, sync_status = 0 
                WHERE id = ?
            """, (arca_id,))

        conn.commit()

        # 5. Limpiar del historial de usuario (user_history.json)
        try:
            from config import REGISTROS_FOLDER
            user_hist_path = os.path.join(REGISTROS_FOLDER, "user_history.json")
            if os.path.exists(user_hist_path):
                with open(user_hist_path, "r", encoding="utf-8") as f:
                    u_hist = json.load(f)
                
                del_fn_base = keep_dict.get('filename', '').replace('.pdf', '')
                new_hist = []
                for h in u_hist:
                    h_supp = str(h.get('supplier', '')).strip()
                    h_inv = str(h.get('invoice_number', '')).strip()
                    # Si coincide con un proveedor eliminado y el número de comprobante, se descarta
                    if h_supp in deleted_suppliers and (h_inv in del_fn_base or del_fn_base in h_inv):
                        continue
                    new_hist.append(h)

                with open(user_hist_path, "w", encoding="utf-8") as f:
                    json.dump(new_hist, f, ensure_ascii=False, indent=2)
                print(f"[CONFLICTO-CAE] user_history.json actualizado sin los registros erróneos.", flush=True)
        except Exception as e_hist:
            print(f"[CONFLICTO-CAE] Aviso actualizando user_history.json: {e_hist}", flush=True)

        del_supp_str = ", ".join(deleted_suppliers) if deleted_suppliers else "duplicados"
        return {
            "success": True,
            "message": f"Conflicto resuelto: se confirmó '{keep_dict['supplier']}' y se eliminó el error de OCR de '{del_supp_str}'.",
            "kept_supplier": keep_dict['supplier'],
            "deleted_suppliers": list(deleted_suppliers),
            "cae": cae
        }
    except Exception as e:
        conn.rollback()
        print(f"[CONFLICTO-CAE] Error resolviendo conflicto de CAE: {e}", flush=True)
        return {
            "success": False,
            "message": f"Error al resolver conflicto de CAE: {str(e)}"
        }
    finally:
        conn.close()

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


# ==========================================
# HELPERS FISCALES, CHEQUE & REGLAS POR CUIT
# ==========================================

def normalize_cuit(raw_cuit):
    import re as _re
    return _re.sub(r'\D', '', str(raw_cuit or ''))


def format_comprobante_label(punto_venta, nro_comprobante):
    pv = str(punto_venta or '').strip()
    nro = str(nro_comprobante or '').strip()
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
