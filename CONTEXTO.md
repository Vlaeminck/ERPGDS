# 📌 CONTEXTO TÉCNICO Y ARQUITECTURA DEL PROYECTO ERP GDS (Rama Web & Desktop)

Este documento sirve como **Guía Completa de Contexto Técnico** para desarrolladores, modelos de Inteligencia Artificial (LLMs) y herramientas agentic que colaboren en el proyecto **ERP GDS**.

---

## 🎯 1. Visión General del Sistema
**ERP GDS** es una plataforma integral de gestión comercial, contable, financiera y de control interno especialmente adaptada para empresas y locales gastronómicos/comerciales. Cuenta con dos modalidades de despliegue coordinadas: la **Aplicación Desktop Local** (`app.py`) para operación diaria en el punto de venta y el **Portal Cloud para Stakeholders & Directivos** (`app_cloud.py`) para control remoto, análisis financiero y asignación de pagos.

### Funcionalidades Principales:
1. **Dashboard de la Empresa & Métricas de Rentabilidad**:
   - Visión ejecutiva global de Ingresos vs. Egresos y Ganancia Neta.
   - Margen de Rentabilidad (%).
   - **Métricas de Cubiertos (CUB)**: Total comensales, promedio diario, mejor día de cubiertos (con fecha, comensales y recaudación) y ticket promedio por cubierto.
   - Gráficos interactivos en Chart.js: Estructura Financiera y Evolución Diaria de Cubiertos (CUB) vs. Recaudación ($).
2. **Alivios & Conciliación de Recaudación**:
   - Conciliación diaria entre ventas registradas en Maxirest y dinero real percibido por plataformas (NAVE, MercadoPago, PedidosYa, Banco y Lotes de Alivios en Efectivo).
   - Control estricto de **Cubiertos (CUB)** por día y cálculo de desviaciones.
3. **Retiros & Pagos Directos de Recaudación**:
   - Registro de salidas de dinero desde los fondos recaudados (Efectivo, MercadoPago o Banco) para adelantos de sueldos, pagos a proveedores no registrados u otros fines operativos.
   - Descuento directo en los balances contables de la empresa.
4. **Control de Estacionamiento**:
   - Arqueo de TicketControl vs. cobros reales en Efectivo y MercadoPago.
   - Control de gastos operativos fijos propios del sector.
5. **Caja Chica & Arqueo Físico de Billetes**:
   - Movimientos de egresos e ingresos categorizados por responsable y motivo.
   - Arqueo detallado de denominaciones de billetes ($20.000 a $20) con cálculo automático de diferencia contra el fondo en sistema.
6. **Gastos Fijos & Netos**:
   - Gestión mensual de costos estructurales (Alquiler, Servicios, Impuestos, Sueldos fijos).
   - Función para copiar automáticamente la estructura de gastos del mes anterior.
7. **Portal Cloud para Stakeholders & Directivos (`app_cloud.py`)**:
   - Acceso seguro mediante PIN configurable (`STAKEHOLDER_PIN = '2203'`).
   - **Sincronización Automática con Firebase al Ingresar**: Al entrar al portal, se ejecuta una sincronización de deltas liviana en segundo plano contra el documento testigo, sin descargar colecciones completas ni requerir pulsar el botón manual.
   - **Modo Privacidad**: Opción de ocultar montos y totales con asteriscos (`$ ***.***`) para visualización discreta en público.
   - Consulta y control de compras ARCA, estado de pagos, asignación obligatoria de categoría de pago (*Pinamar, Leloir, Socios*), **filtro global por Sucursal** (*Todas / Pinamar / Leloir*) y soporte de **pagos múltiples** (*Galicia, Mercado Pago, Efectivo, Tarjeta crédito, Cheque con Fecha de Acreditación al proveedor obligatoria, Nota de Crédito*).
   - Dashboard analítico con consolidación general de gastos (Bruto − NC + Pagos No Registrados), evolución mensual, métodos de pago (incluyendo NC aplicadas), top proveedores, mapa de calor y distribución por rubros.
8. **Gestor de Categorías & Subcategorías de Gastos (Rubros)**:
   - Árbol jerárquico de categorías y subcategorías (ej: *Carnes > Vacuno, Limpieza > Químicos*).
   - Sincronización bidireccional automática con Firestore (`categorias_gastos`).
9. **Asignación de Alias de Proveedores & Copiado Rápido**:
   - Mapeo de razones sociales oficiales de ARCA a nombres de fantasía comerciales (ej: "PEPE CONGELADOS") con vinculación de rubro y subcategoría.
   - **Botones Transparentes de Copiado Rápido**: Integrados en la tabla para copiar al portapapeles la **Razón Social Oficial completa** (sin truncar) y el **CUIT** con un solo clic y retroalimentación visual inmediata.
10. **Procesador Inteligente de Facturas (OCR + IA Gemini)**:
    - Monitoreo automático de facturas en PDF e imagen.
    - Clasificación Multinivel por CUIT, CAE, Regex y Keywords.
    - Rescate mediante IA (Google Gemini API) para facturas complejas o ilegibles.
11. **Bot de Sincronización Automática con ARCA (ex AFIP)**:
    - Bot con Selenium WebDriver que automatiza el ingreso al portal de ARCA y descarga "Mis Comprobantes Recibidos".
    - Registro automático de proveedores e importación a la base de datos.
12. **Motor de Sincronización Eficiente con Firebase Firestore (`firebase_sync.py`)**:
    - **Arquitectura Event-Driven (Documento Testigo)**: Monitorea el documento testigo `sync_metadata/global_state` consumiendo 1 sola lectura por chequeo (o 0 lecturas si el listener `on_snapshot` está activo).
    - **Persistencia de Marcas de Tiempo**: Guarda marcas `last_pull_{table}` en SQLite (`configuraciones`), evitando lecturas redundantes tras reinicios.
    - **Ahorro de Cuota**: Eliminación de reconciliaciones ciegas periódicas que causaban picos de lecturas masivas.
    - **Protección de Concurrencia**: Semáforo global `_sync_lock` (Lock), transacciones atómicas por tabla sobre la misma conexión abierta (prevención total de self-locks), `busy_timeout` a 60s en SQLite y un solo proceso maestro (`--workers=1`) en entornos Cloud.
13. **Stock de Notas de Crédito por Proveedor, Pagos Múltiples y Descarte Contable** (`db_manager.py`, `app.py`, `app_cloud.py`):
    - **Acumulación en Stock por Proveedor (CUIT)**: Las Notas de Crédito recibidas se agrupan automáticamente como stock disponible en todos los períodos exclusivamente para el mismo proveedor que las emitió (emparejado por CUIT normalizado, consumo FIFO de la más antigua a la más reciente).
    - **Pagos Múltiples (Split Payments)**: Al registrar el pago de una factura (en Portal Stakeholders y ERP Desktop), se pueden combinar múltiples métodos de pago (ej: `Nota de Crédito` + `Tarjeta crédito`, o cubrir el 100% con NC) con validación de cuadre exacto y tope estricto contra el stock disponible de ese proveedor.
    - **Ciclo de Vida de una NC**: `Pendiente` (*Stock NC* disponible) → `Parcial` (consumida parcialmente con saldo remanente para futuras facturas del mismo proveedor) → **`Aplicada`** (saldo agotado). Al deshacer el pago de una factura, el saldo consumido se restituye automáticamente a cada NC original; además se impide deshacer o descartar directamente una NC que esté aplicada a una factura pagada.
    - **Auto-cancelación de Anulaciones 1:1 (`Anulada`)**: Si dentro del **mismo mes** un proveedor tiene una Factura `Pendiente` y una NC `Pendiente` por el mismo importe exacto (`±$0,01`, con `fecha NC >= fecha FC`), el sistema marca automáticamente ambos comprobantes en estado **`Anulada`** vinculados entre sí. No suman en `Pendiente de Pago`, no entran al Stock de NC, no figuran como desembolso en `Total Pagado` y se cancelan a `$0` neto en el Libro IVA. Puede revertirse manualmente en 1 clic (`POST /api/arca_compras/<id>/deshacer_anulacion`), respetando la decisión manual en futuros barridos (`NO_AUTO_ANULAR`).
    - **Descarte Fuera del Registro Contable (`Descartada`)**: Al hacer clic en el botón `Disp: $ ...` de cualquier NC no aplicada, puede descartarse con motivo (`Error técnico`, `Error de tipeo`, `Se omite su uso en todos los períodos`, `Otro motivo` + detalle). Las NC en estado `Descartada` se excluyen completamente de todos los cálculos contables, KPIs, stock de NC, Cuentas por Pagar, Dashboard, Evolución Mensual y Ranking en todos los períodos, se conservan en SQLite para impedir su re-importación en futuras descargas de ARCA CSV y pueden restaurarse al stock en cualquier momento.
    - **Métricas Contables Exactas y Compatibilidad Histórica**: `Pendiente de Pago` suma únicamente facturas impagas (excluyendo NC), `Total Pagado` refleja el desembolso real neto (excluyendo el monto cubierto por NC y manteniendo compatibilidad con NC históricas en estado `Pagado`).
14. **Sucursales por Proveedor & Filtrado Global** (`db_manager.py`, `app_cloud.py`, `stakeholders.js`):
    - Cada proveedor (única razón social) puede tener asignada su sucursal de entrega (`Pinamar`, `Leloir` o `Sin asignar`), con columna dedicada y filtros combinados por Sucursal, Categoría, Subcategoría y buscador en *Proveedores & Alias*.
    - Selector global `Sucursal` en la barra superior del Portal Directivo que filtra en simultáneo Compras ARCA, Cuentas por Pagar, Pagos No Registrados, Desglose, Dashboard y Apartado Impositivo.
15. **Método de Pago Cheque con Fecha de Acreditación Obligatoria**:
    - Disponible en pagos individuales, pagos múltiples (incluyendo múltiples cheques diferidos), lotes mensuales y Cuentas por Pagar.
    - Al seleccionar `Cheque` se habilita el paso extra obligatorio **Fecha de Acreditación al proveedor** (`fecha_acreditacion`), validado en frontend y backend (`400` si se omite), visible en badges (`Acred. DD/MM/YYYY`), Desglose, Dashboard y Excel de Compras ARCA.
16. **Apartado Impositivo & Auditoría Fiscal** (`fiscal_engine.py`, `app.py`, `app_cloud.py`, `stakeholders.html`, `stakeholders.js`):
    - **Ingesta ARCA (`.xlsx`/`.csv`)**: detecta dinámicamente la fila de encabezados (saltando la fila 0 de título) y persiste las 6 alícuotas de IVA (`0%`, `2,5%`, `5%`, `10,5%`, `21%`, `27%`), `Neto No Gravado`, `Op. Exentas`, `Otros Tributos` y tipo de comprobante sin sobrescribir pagos existentes.
    - **Reglas Fiscales Argentinas**: multiplica automáticamente Notas de Crédito por `-1`, envía comprobantes Tipo B/C directo a costo sin crédito fiscal IVA y valida la conciliación matemática `Neto Gravado + No Gravado + Exentas + IVA + Otros Tributos == Imp. Total` (tolerancia `±$0,05`) + alertas por `$0,00`.
    - **Resolución de `Otros Tributos` en 3 niveles**: (1) Edición manual desde el Drawer lateral ARCA vs. OCR → (2) Nivel 1 OCR extraído de PDFs vinculados (`facturas_procesadas.fiscal_ocr_json`) → (3) Nivel 2 Reglas por CUIT (`reglas_fiscales_proveedores`) → resto en *Pendiente de clasificar* para no contaminar el crédito fiscal.
    - **Salidas Contables**: Asiento Contable Resumen cuadrado (`DEBE == HABER`) copiable a Excel y exportación **Exportar DDJJ** en 4 hojas (`Resumen DDJJ`, `Libro IVA Compras`, `Detalle Percepciones`, `Inconsistencias`).
17. **Indicador Semáforo de Salud del Proveedor (CSS Puro)** (`db_manager.py`, `app.py`, `app_cloud.py`, `templates/stakeholders.html`, `static/js/stakeholders.js`):
    - Calcula en tiempo real desde SQLite (`compute_suppliers_health_map`) el **peso operativo** de cada proveedor según su promedio mensual de facturas reales (con tope `3.0`, excluyendo NC, `Anulada` y `Descartada`) y su **deuda histórica global de facturas impagas** en todos los meses.
    - Asigna 5 estados en círculos CSS puros (sin emojis Unicode): **Gris** (marcado como **Contrafactura / Crédito automático** — excluido del semáforo crítico sin alterar su estado contable `Pendiente` — o proveedor eventual sin peso y `≤ 3` impagas), **Negro** (`> 3` impagas históricas — alerta crónica), **Rojo** (`3` impagas), **Amarillo** (`2` impagas) y **Verde** (`0` o `1` impaga — al día).
    - Columna compacta **Contraf.** con casilla de tilde y tooltip explicativo en *Asignación de Alias & Categorías de Proveedores* (`proveedores.es_contrafactura`, `contrafactura_updated_at`, sincronizado con Firestore).
    - Visible a la izquierda del proveedor en **Compras del Mes (ARCA)** con tooltip HTML flotante opaco (peso, promedio mensual, mes activo, impagas globales, monto adeudado y desglose por mes), clic rápido para filtrar por ese proveedor y barra superior de filtros rápidos con conteos en vivo.

---

## 🛠️ 2. Pila Tecnológica (Stack)

- **Lenguaje Principal**: Python 3.10+
- **Framework Web Backend**: Flask (`app.py` para Desktop/Local y `app_cloud.py` para Cloud/Stakeholders)
- **Servidores WSGI de Producción**: `waitress` (Windows) y `gunicorn` (Linux/Cloud)
- **Base de Datos**: SQLite 3 (`registros/control_interno.db` gestionado vía `db_manager.py` con modo WAL)
- **Sincronización Cloud**: Firebase Admin SDK & Google Cloud Firestore (`firebase_sync.py`)
- **Automatización Web**: Selenium WebDriver Headless (`arca_bot.py`)
- **Procesamiento de Documentos / OCR**:
  - `PyPDFium2` & `pdfplumber` (Lectura nativa de texto PDF)
  - `Pytesseract` (OCR local para imágenes/escaneos)
  - `Google Generative AI SDK` (`google-generativeai` / Gemini API)
- **Exportación e Importación**: `openpyxl` (Hojas de cálculo Excel)
- **Frontend**:
  - HTML5 Semántico (`templates/index.html` para ERP principal, `templates/stakeholders.html` para portal web)
  - Vanilla CSS3 (`static/css/style.css` con Impeccable Light Theme, variables CSS, glassmorphism)
  - Vanilla JavaScript ES6+ (`static/js/main.js` y `static/js/stakeholders.js`)
  - `Chart.js v4.4.0` (Gráficos estadísticos dinámicos)
  - `FontAwesome 6.5.1` (Iconografía de alta resolución)
  - `Driver.js` (Tours guiados interactivos)

---

## 📁 3. Mapa y Estructura del Código

```
ERPGDS/
├── app.py                     # Servidor Flask principal (Desktop / Local)
├── app_cloud.py               # Servidor Flask optimizado para Cloud / Portal Stakeholders
├── db_manager.py              # Administrador de SQLite (Esquema de 16 tablas, conexión WAL y migraciones)
├── fiscal_engine.py           # Motor impositivo argentino (Parser ARCA, IVA 0%-27%, NC -1, OCR, Reglas CUIT, DDJJ Excel)
├── supplier_autocat.py        # Motor de Auto Categoría de proveedores (Gemini 4 Hydrogen + Google Search ARCA/AFIP CLAE)
├── supplier_excel.py          # Exportación (.xlsx con 2 hojas y desplegables) e importación masiva de proveedores con vista previa (dry_run) y normalización atómica
├── category_normalizer.py     # Filtro Normalizador Híbrido v2 (Taxonomía Atómica de 1 concepto + capa anti-compuestos + tombstones Firestore + auto-migración)
├── firebase_sync.py           # Motor de sincronización bidireccional en tiempo real con Firestore
├── processor.py               # Motor OCR, parsing de facturas, OCR Gemini y organización
├── arca_bot.py                # Bot Selenium para automatización del portal ARCA (AFIP)
├── doctor.py                  # Módulo de diagnóstico y reparación de inconsistencias
├── config.py                  # Variables de entorno, rutas base y deobfuscation de API Keys
├── watcher.py                 # Vigía de carpetas para procesamiento automático en tiempo real
├── reset.py                   # Script de restablecimiento a fábrica (Limpieza a 0 registros)
├── suppliers.json             # Catálogo de reglas de reconocimiento de proveedores
├── requirements.txt           # Dependencias completas del sistema Desktop y Local
├── requirements-web.txt       # Dependencias ligeras y multiplataforma para despliegue Cloud
├── templates/
│   ├── index.html             # Vista principal ERP Desktop (Conciliación, Caja, Facturas, Gastos)
│   └── stakeholders.html      # Portal Web para Stakeholders (Compras, Cuentas, Rubros, Dashboard)
├── static/
│   ├── css/style.css          # Sistema de diseño, temas de color, botones transparentes y estilos Impeccable Light
│   └── js/
│       ├── auto_categoria.js  # Modal compartido de Auto Categoría ARCA/AFIP (individual y por lote con vista previa editable)
│       ├── main.js            # Lógica cliente del ERP Desktop
│       └── stakeholders.js    # Lógica cliente del Portal Stakeholders, copiado rápido y gestor de rubros
├── Facturas_A_Procesar/        # Entrada de comprobantes pendientes
├── Facturas_Procesadas/       # Organización: YYYY/Mes/Proveedor/archivo.pdf
├── Facturas_No_Reconocidas/   # Archivos sin proveedor reconocido o con error
├── Remitos/                   # Documentos no fiscales
├── CSV ARCA/                  # Reportes CSV descargados de ARCA
└── registros/
    └── control_interno.db     # Base de Datos SQLite (Única Fuente de Verdad)
```

---

## 🗄️ 4. Esquema Completo de Base de Datos (`control_interno.db`)

La base de datos contiene **16 tablas relacionales**:

1. **`recaudacion_diaria`**:
   - `id`, `fecha` (TEXT UNIQUE), `dia_nombre`, `efectivo_cub`, `cubiertos` (INTEGER), `nave_real`, `nave_maxi`, `diff_nave`, `efectivo_real`, `efectivo_maxi`, `diff_efectivo`, `py_real`, `py_maxi`, `diff_py`, `mp_real`, `mp_maxi`, `diff_mp`, `banco_real`, `banco_maxi`, `diff_banco`, `total_diario`, `diferencia_total`, `proyeccion_recaudacion`, `comentario`, `diff_proyeccion`, `lotes_json`, `es_feriado`, `uuid`, `updated_at`, `sync_status`.
2. **`estacionamiento_diario`**:
   - `id`, `fecha` (TEXT UNIQUE), `dia_nombre`, `caja_ticketcontrol`, `controlado_cash`, `controlado_mp`, `total`, `diferencia`, `comentario`, `uuid`, `updated_at`, `sync_status`.
3. **`estacionamiento_gastos`**:
   - `id`, `concepto` (TEXT UNIQUE), `monto`, `uuid`, `updated_at`, `sync_status`.
4. **`caja_chica_movimientos`**:
   - `id`, `fecha`, `monto_retirado`, `monto_ingresado`, `motivo`, `responsable`, `categoria`, `uuid`, `updated_at`, `sync_status`.
5. **`caja_chica_arqueo`**:
   - `id`, `fecha` (TEXT UNIQUE), `b_20000`, `b_10000`, `b_2000`, `b_1000`, `b_500`, `b_200`, `b_100`, `b_50`, `b_20`, `total_efectivo_contado`, `diferencia_arqueo`, `uuid`, `updated_at`, `sync_status`.
6. **`gastos_fijos`**:
   - `id`, `concepto`, `monto_mensual`, `mes`, `uuid`, `updated_at`, `sync_status`.
7. **`arca_compras_csv`**:
   - `id`, `fecha_emision`, `punto_venta`, `nro_doc_emisor`, `denominacion_emisor`, `total_iva`, `imp_total`, `mes`, `estado` (`'Pendiente'`, `'Pagado'`, `'Parcial'`, `'Aplicada'`, `'Descartada'`), `factura_recibida`, `metodo_pago`, `fecha_pago`, `fecha_acreditacion` (obligatoria cuando el método incluye `Cheque`), `cae`, `nro_comprobante`, `tipo_comprobante`, `es_retroactiva`, `fecha_importacion`, `categoria_pago`, `pagos_detalle_json` (JSON de pagos múltiples en facturas — incluyendo `fecha_acreditacion` por cheque — o historial de facturas cubiertas en NC), `monto_aplicado` (saldo ya consumido de una NC), `nc_monto_aplicado` (monto de una factura cubierto con stock de NC), `motivo_descarte`, columnas fiscales ARCA (`neto_grav_0`, `neto_grav_2_5`, `iva_2_5`, `neto_grav_5`, `iva_5`, `neto_grav_10_5`, `iva_10_5`, `neto_grav_21`, `iva_21`, `neto_grav_27`, `iva_27`, `neto_gravado_total`, `neto_no_gravado`, `op_exentas`, `otros_tributos`, `moneda`, `tipo_cambio`, `fiscal_detalle_cargado`, `otros_tributos_detalle_json`), `uuid`, `updated_at`, `sync_status`.
8. **`arca_compras_snapshots`**:
   - `id`, `timestamp`, `origen`, `total_compras_pre`, `max_fechas_mes_json`, `max_fechas_proveedor_json`.
9. **`proveedores_cuentas_pagar`**:
   - `id`, `proveedor_nombre`, `factura_numero`, `fecha`, `monto_total`, `estado`, `monto_pagado`, `fecha_pago`, `fecha_acreditacion`, `medio_pago`, `categoria_pago`, `uuid`, `updated_at`, `sync_status`.
10. **`proveedores`**:
    - `id`, `nombre` (TEXT UNIQUE), `cuit`, `categoria`, `keywords`, `detalles`, `alias`, `subcategoria`, `sucursal` (`'Pinamar'`, `'Leloir'` o `''`), `is_deleted`, `uuid`, `updated_at`, `categoria_updated_at`, `sucursal_updated_at`, `sync_status`.
11. **`facturas_procesadas`**:
    - `id`, `year`, `month`, `supplier`, `filename`, `filepath`, `total`, `cuit`, `cae`, `fecha`, `fecha_procesado`, `arca_match`, `arca_id`, `match_date`, `match_metodo`, `fiscal_ocr_json` (desglose impositivo extraído por OCR: percepciones IVA/IIBB/Ganancias e impuestos internos), `uuid`, `updated_at`, `sync_status`.
12. **`retiros_recaudacion`**:
    - `id`, `fecha`, `monto`, `medio_pago` ('Efectivo', 'MercadoPago', 'Banco'), `motivo`, `responsable`, `comentario`, `origen`, `uuid`, `updated_at`, `sync_status`.
13. **`categorias_gastos`**:
    - `id`, `nombre` (TEXT NOT NULL), `padre_id` (INTEGER, para subcategorías), `padre_nombre` (TEXT, referencia portable entre entornos), `icono`, `color`, `uuid` (UNIQUE), `updated_at`, `sync_status`, `is_deleted` (tombstone propagado vía Firestore para borrados y consolidaciones).
14. **`pagos_no_registrados`**:
    - `id`, `fecha`, `proveedor`, `monto`, `motivo`, `categoria`, `subcategoria`, `sucursal` (`'Pinamar'`, `'Leloir'` o `''`), `metodo_pago`, `uuid` (UNIQUE), `updated_at`, `sync_status`. Gastos directos o pagos a proveedores en negro / fuera de ARCA que suman al costo total del período.
15. **`configuraciones`**:
    - `clave` (TEXT PRIMARY KEY), `valor`.
16. **`reglas_fiscales_proveedores`**:
    - `id`, `cuit` (TEXT UNIQUE), `proveedor_nombre`, `reglas_json` (reglas Nivel 2 por porcentaje de Otros Tributos o alícuota sobre Neto Gravado para separar Percepciones IVA/IIBB/Ganancias vs Impuestos Internos), `notas`, `uuid` (UNIQUE), `updated_at`, `sync_status`, `is_deleted`.

---

## 🌐 5. Endpoints de la API Flask

### 🔐 Autenticación Stakeholders (`app_cloud.py`)
- `POST /api/auth/login`: Validación de PIN de acceso al portal web (`STAKEHOLDER_PIN`).
- `GET /api/auth/check`: Verificación de sesión activa de stakeholder.
- `POST /api/auth/logout`: Cierre de sesión.

### 🏷️ Categorías & Rubros (`app.py` & `app_cloud.py`)
- `GET /api/categorias`: Retorna el árbol (`tree`) y lista plana (`flat`) de categorías raíz atómicas activas (`is_deleted = 0`) y sus subcategorías.
- `POST /api/categorias`: Crea una categoría o subcategoría pasando por el normalizador atómico (`category_normalizer.normalize_category_pair`) para evitar rubros compuestos/duplicados, y sincroniza con Firestore.
- `DELETE /api/categorias/<id>`: Elimina una categoría/subcategoría en SQLite y propaga un tombstone (`is_deleted = 1`) en Firestore + `categories_pruned_at` en `sync_metadata/global_state`.
- `GET /api/categorias/consolidar/preview`: Vista previa (solo lectura) de categorías y subcategorías redundantes detectadas y proveedores a reasignar.
- `POST /api/categorias/consolidar/aplicar`: Consolida rubros redundantes hacia la Taxonomía Atómica v2 (`v2_atomic_roots`) en SQLite (`proveedores`, `pagos_no_registrados`, `categorias_gastos`), escribe tombstones en Firestore y dispara `sync_cycle()`. Al arrancar, `app.py` y `app_cloud.py` ejecutan `ensure_taxonomy_migrated()` de forma idempotente.

### 🏢 Proveedores & Nombres de Fantasía (Alias) & Auto Categoría IA
- `GET /api/suppliers`: Lista única de proveedores y metadatos (incluyendo ficha `arca_info` guardada en `detalles`).
- `GET /api/proveedores/alias`: Lista completa de proveedores para la grilla de alias y rubros.
- `POST /api/proveedores/alias`: Actualiza nombre de fantasía (alias), categoría, subcategoría, sucursal y marca `es_contrafactura` (contrafactura en entrega / créditos automáticos) de un proveedor, sincronizando con Firestore.
- `POST /api/proveedores/<id>/categoria`: Actualiza exclusivamente categoría y subcategoría.
- `GET /api/proveedores/export_excel`: Exporta el padrón completo o filtrado a `.xlsx` (hoja `Proveedores` con listas desplegables nativas de Sucursal/Categoría + hoja `Catálogo Rubros`).
- `POST /api/proveedores/import_excel`: Importa ediciones masivas o altas desde `.xlsx`/`.csv` (soporta `?dry_run=1` para vista previa antes de aplicar), normaliza con la Taxonomía Atómica v2 y sincroniza con Firestore.
- `GET /api/proveedores/auto_categoria/status`: Estado de configuración de Gemini API (`gemini-4-hydrogen`) y conteos de proveedores pendientes.
- `POST /api/proveedores/<id>/auto_categoria`: Investiga CUIT, rubro principal y subrubros ARCA/AFIP (código CLAE) + rubro comercial mediante Gemini 4 Hydrogen con Google Search Grounding (devuelve vista previa editable sin escribir en BD).
- `POST /api/proveedores/auto_categoria/aplicar`: Crea automáticamente categorías/subcategorías nuevas aprobadas en `categorias_gastos`, persiste los rubros y la ficha ARCA en `proveedores.detalles` y sincroniza con Firestore.

### 📊 Dashboard & Métricas Cloud
- `GET /api/dashboard/stats?mes=YYYY-MM`: Retorna métricas de compras (excluyendo NC en estado `Descartada`), evolución mensual, distribución por métodos de pago (con soporte de pagos múltiples y `Nota de Crédito`), conteo de `notas_credito`, top proveedores, **top categorías** (`top_categorias`), mapa de calor y desglose ejecutivo por rubro (`rubros_detalle`, `subrubros_detalle` ordenados por importe con comparativa vs. mes anterior, proveedor #1 y `rubros_insights` de concentración/desvíos) para Stakeholders.
- `GET /api/dashboard/empresa?mes=YYYY-MM`: Resumen financiero integral (ingresos, egresos, rentabilidad neta, cubiertos).
- `GET /api/meses_disponibles`: Lista los meses con actividad registrada en el sistema.

### ☁️ Sincronización Firebase
- `GET /api/firebase/status`: Estado de la sincronización (Online/Offline, registros pendientes y sincronizados).
- `POST /api/firebase/sync_now`: Ejecuta un ciclo inmediato de push y pull basado en el documento testigo (consumo mínimo).
- `POST /api/firebase/full_resync`: Reconciliación completa forzada contra Firestore (uso manual exclusivo para resolución de inconsistencias o mantenimiento).

### 🧾 Compras ARCA, Stock de Notas de Crédito & Cuentas por Pagar
- `GET /api/arca_compras?mes=YYYY-MM`: Lista de compras ARCA para el período enriquecida con `saldo_disponible`, `pagos_detalle`, `proveedor_nc_stock`, `nc_stock_por_proveedor`, `salud_proveedor` (por fila) y `salud_proveedores_resumen` (conteos por color de semáforo de comprobantes y proveedores únicos, calculado por `db_manager.compute_suppliers_health_map()`). El `resumen` incluye `total_bruto`, `total_nc`, `total_neto`, `total_no_registrados`, `total_consolidado`, `pendientes_total` (facturas reales impagas), `pagados_total` (desembolso neto), `pagados_con_nc`, `notas_credito`, `nc_aplicadas`, `nc_parciales`, `nc_disponibles`, `nc_descartadas` y `pagos_por_metodo` (incluyendo `Nota de Crédito`). Excluye NC `Descartada` de todos los totales.
- `GET /api/arca_compras/<id>/nc_disponibles?mes=YYYY-MM`: Consulta el stock de Notas de Crédito disponibles exclusivamente del mismo proveedor de la factura `<id>`, separado por defecto en el mes seleccionado (`ncs`, `total_disponible`) más el stock opcional de otros períodos (`ncs_otros_meses`, `otros_meses_total`).
- `GET /api/arca_compras/<id>/liquidacion_proveedor?mes=YYYY-MM&sucursal=`: Obtiene las facturas pendientes del mismo proveedor para el período activo ordenadas de más antigua a más actual (`fecha_emision ASC, id ASC`), junto con el stock de NC del mes seleccionado, el stock opcional de otros meses y detecciones de coincidencia exacta 1:1.
- `POST /api/arca_compras/liquidar_proveedor`: Liquida en una sola transacción atómica una selección total o parcial de facturas pendientes del mismo proveedor, aplicando opcionalmente el stock de NC del mes seleccionado por defecto (o incluyendo otros meses si `incluir_otros_meses=true`, priorizando siempre el mes activo + Match 1:1 + cascada FIFO, pasándolas a `Aplicada` o `Parcial`) y distribuyendo uno o más métodos de pago reales (incluyendo `Cheque` con Fecha de Acreditación obligatoria).
- `POST /api/arca_compras/<id>/marcar_pago`: Registra pago simple o **múltiple** (`pagos: [{metodo, monto}, ...]`), asignando categoría obligatoria en Cloud (*Pinamar, Leloir, Socios*). Si incluye `Nota de Crédito`, consume por defecto solo del stock del mismo mes (o habilitando otros meses con `incluir_otros_meses=true`, priorizando siempre el mes activo) y actualiza las NC a `Parcial` o `Aplicada`.
- `POST /api/arca_compras/<id>/desmarcar_pago`: Revierte el pago de una factura y restaura automáticamente el saldo consumido en las Notas de Crédito vinculadas (impide deshacer huérfanamente una NC aplicada).
- `POST /api/arca_compras/<id>/descartar_nc`: Marca una Nota de Crédito no aplicada como `Descartada` (fuera del registro contable en todos los períodos) guardando `motivo_descarte` y sincronizando con Firebase.
- `POST /api/arca_compras/<id>/restaurar_nc`: Restaura una Nota de Crédito `Descartada` devolviéndola al stock disponible (`Pendiente`).
- `POST /api/arca_compras/<id>/marcar_recibida`: Marca una factura física como recibida.
- `GET /api/arca_compras/export_excel?mes=YYYY-MM`: Exportación a formato Excel `.xlsx`.
- `POST /api/arca_compras/import_excel`: Importación masiva desde archivo Excel.
- `GET /api/cuentas_por_pagar?mes=YYYY-MM`: Reporte de saldos adeudados por proveedor (excluyendo NC `Descartada`).
- `POST /api/cuentas_por_pagar/registrar_pago`: Pago de saldo en cuenta corriente.

### ⚖️ Apartado Impositivo (`fiscal_engine.py`, `app.py` & `app_cloud.py`)
- `GET /api/impositivo/resumen?mes=&sucursal=&tipo=&estado=&q=`: Auditoría fiscal completa (signo `-1` en NC, discriminación IVA 0%/2,5%/5%/10,5%/21%/27%, No Gravado/Exentas/Tipo B-C, resolución de Otros Tributos Manual → OCR → Reglas CUIT → Pendiente, conciliación matemática ±$0,05, KPIs, gráficos y Asiento Contable Resumen).
- `POST /api/impositivo/import_arca`: Sube Excel (`.xlsx`/`.xls`) o CSV de ARCA "Mis Comprobantes Recibidos", enriquece columnas fiscales sin pisar pagos y ejecuta cruce automático OCR.
- `POST /api/impositivo/cruzar_ocr`: Cruza `facturas_procesadas` contra `arca_compras_csv` (por `arca_id`, `CAE` o `CUIT+PV+Nro`) y actualiza desde `CSV ARCA/` local.
- `POST /api/impositivo/comprobante/<id>/otros_tributos`: Guarda o resetea la imputación manual de Otros Tributos (Percep. IVA, IIBB + jurisdicción, Ganancias, Imp. Internos).
- `GET/POST /api/impositivo/reglas_cuit` y `DELETE /api/impositivo/reglas_cuit/<id>`: Gestión de reglas Nivel 2 por CUIT proveedor.
- `GET /api/impositivo/export_excel`: Exporta Excel multi-pestaña (`Resumen DDJJ`, `Libro IVA Compras`, `Detalle Percepciones`, `Inconsistencias`).

### 💵 Pagos No Registrados (Gastos fuera de ARCA)
- `GET /api/pagos_no_registrados?mes=YYYY-MM`: Lista de gastos no facturados del mes con totales consolidados.
- `POST /api/pagos_no_registrados`: Registra un nuevo pago fuera de ARCA (fecha, proveedor, monto, motivo), guarda al proveedor en el catálogo y sincroniza con Firestore.
- `PUT /api/pagos_no_registrados/<id>`: Actualiza los datos de un pago no registrado existente.
- `DELETE /api/pagos_no_registrados/<id>`: Elimina el registro local y remotamente en Firestore.

---

## 🎨 6. Principios de Diseño y Buenas Prácticas

1. **Única Fuente de Verdad (Single Source of Truth)**:
   - SQLite (`registros/control_interno.db`) es la fuente principal local respaldada en Firebase Firestore mediante `firebase_sync.py`. Nunca utilizar `localStorage` para persistir datos del negocio.
2. **Alto Contraste y Estética Impeccable Light**:
   - Paleta de diseño luminosa y limpia con variables CSS (`var(--text-primary)`, `var(--primary-accent)`). Evitar estilos inline con texto blanco sobre fondos claros.
3. **Copiado Rápido con Botones Transparentes**:
   - Botones sutiles `.btn-copy-transparent` en celdas de proveedores y CUIT que facilitan la interacción sin recargar la interfaz visual, respaldados por `navigator.clipboard` y fallback textarea.
4. **Sincronización Transparente y Automática**:
   - Toda mutación de datos (`INSERT`, `UPDATE`, `DELETE`) en tablas sincronizadas genera o mantiene su `uuid`, actualiza `updated_at`, marca `sync_status = 0` y ejecuta un ciclo de `sync_cycle()`.
   - El portal web actualiza Firestore automáticamente al ingresar sin requerir interacción manual del usuario.
5. **Filtro Global por Período y Sucursal**:
   - Las llamadas a la API respetan la variable `currentSelectedMonth` (o `currentMonth` / `currentSucursal` en el portal) mediante los parámetros `?mes=YYYY-MM` y `?sucursal=Pinamar|Leloir`.

---

## 🚀 7. Ejecución y Desarrollo

- **Iniciar el ERP Desktop (Completo / Local)**:
  ```bash
  python app.py
  ```
- **Iniciar el Portal Web Cloud (Stakeholders)**:
  ```bash
  python app_cloud.py
  ```
- **Resetear a Fábrica (0 registros)**:
  ```bash
  python reset.py --force
  ```
- **Compilar Ejecutable Windows**:
  ```bash
  build.bat
  ```
- **Despliegue Cloud en Railway**:
  - Servicio: `ERPGDS` (rama `main` o `Web`)
  - Comando de inicio (Gunicorn): `gunicorn app_cloud:app --workers=1 --threads=4 --bind=0.0.0.0:$PORT --timeout=120` (gestionado con `sh -c` nativo vía Dockerfile / railway.json).
  - Almacenamiento Persistente: Volumen `erpgds-data` (1 GB) montado en `/app/registros` para persistir `control_interno.db`.
