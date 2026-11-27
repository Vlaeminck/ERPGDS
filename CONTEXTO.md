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
   - Consulta y control de compras ARCA, estado de pagos, **filtro global por Sucursal** (*Todas / Pinamar / Leloir*) y asignación obligatoria de categoría de pago (*Pinamar, Leloir, Socios*) y método (*Galicia, Mercado Pago, Efectivo, Tarjeta crédito, Cheque con Fecha de Acreditación al proveedor obligatoria*).
   - Dashboard analítico con evolución mensual, métodos de pago, top proveedores y distribución por rubros.
8. **Gestor de Categorías & Subcategorías de Gastos (Rubros)**:
   - Árbol jerárquico de categorías y subcategorías (ej: *Carnes > Vacuno, Limpieza > Químicos*).
   - Sincronización bidireccional automática con Firestore (`categorias_gastos`).
9. **Asignación de Alias de Proveedores & Copiado Rápido**:
   - Mapeo de razones sociales oficiales de ARCA a nombres de fantasía comerciales (ej: "PEPE CONGELADOS") con vinculación de rubro y subcategoría.
   - **Botones Transparentes de Copiado Rápido**: Integrados en la tabla para copiar al portapapeles la **Razón Social Oficial completa** (sin truncar) y el **CUIT** con un solo clic y retroalimentación visual inmediata.
10. **Procesador Inteligente de Facturas (OCR + IA Gemini)**:
    - Monitoreo automático de facturas en PDF e imagen.
    - **OCR Ultrarrápido en Tesseract (~3s)**: Optimizado con `OMP_THREAD_LIMIT=1`, conversión a escala de grises de 1 canal (`L`), modelo monocanal en español (`lang='spa'`, `--oem 1 --psm 6`) y salida anticipada en página 0 si se detecta CAE o CUIT con número de comprobante.
    - **Clasificación Multinivel**: Por CAE oficial (Tier 1), CUIT del emisor (Tier 2), Regex y Keywords avanzadas (Tier 3).
    - **Rescate Asistido con IA Gemini (Tier 4)**: Fallback automático reservado exclusivamente para facturas complejas, borrosas o proveedores desconocidos.
    - **Auto-Aprendizaje Continuo en Memoria (<1ms)**: Actualiza huellas digitales y CUITs directamente en memoria (`_update_in_memory_supplier`), eliminando re-parseos de CSVs históricos de ARCA.
11. **Bot de Sincronización Automática con ARCA (ex AFIP)**:
    - Bot con Selenium WebDriver que automatiza el ingreso al portal de ARCA y descarga "Mis Comprobantes Recibidos".
    - Registro automático de proveedores e importación a la base de datos.
12. **Motor de Sincronización Eficiente con Firebase Firestore (`firebase_sync.py`)**:
    - **Arquitectura Event-Driven (Documento Testigo)**: Monitorea el documento testigo `sync_metadata/global_state` consumiendo 1 sola lectura por chequeo (o 0 lecturas si el listener `on_snapshot` está activo).
    - **Persistencia de Marcas de Tiempo**: Guarda marcas `last_pull_{table}` en SQLite (`configuraciones`), evitando lecturas redundantes tras reinicios.
    - **Ahorro de Cuota**: Eliminación de reconciliaciones ciegas periódicas que causaban picos de lecturas masivas.
    - **Protección de Concurrencia**: Semáforo global `_sync_lock` (Lock), transacciones atómicas por tabla sobre la misma conexión abierta (prevención total de self-locks), `busy_timeout` a 60s en SQLite y un solo proceso maestro (`--workers=1`) en entornos Cloud.
13. **Flujo de Escaneo Físico y Actualización en Tiempo Real (NAPS2 + UI Reactiva)**:
    - **Escaneo Físico a 200 DPI**: Configurado en eSCL/NAPS2 a 200 DPI Grayscale con `--disableocr`, reduciendo el payload WiFi un 55% y permitiendo escaneo de alta velocidad (~12–16s de lámpara).
    - **Liberación Temprana de Tapa (`can_open_lid`)**: Tan pronto el carro del escáner completa el recorrido físico, el sistema emite aviso sonoro/visual, libera el semáforo y rehabilita el botón de escaneo para que el usuario pueda colocar la siguiente hoja de inmediato mientras el OCR se ejecuta en background.
    - **Caché de Verificación de Escáner (TTL 300s)**: `scanner_helper.py` valida la IP del escáner en caché en memoria para evitar latencias de 2s previas a cada escaneo, con auto-recuperación de IP si cambia por DHCP.
    - **Conciliación $O(1)$ con ARCA**: `reconciliar_facturas_con_arca(factura_id)` reconcilia únicamente la factura recién insertada (< 5ms) en lugar de recorrer toda la base histórica.
    - **Sincronización Total de Interfaz SPA**: Tras completar el escaneo, la interfaz cliente (`static/js/main.js`) refresca automáticamente el historial, estado, facturas procesadas, compras ARCA y dashboard sin necesidad de recargar la página (F5).
14. **Sucursales por Proveedor, Cheque con Fecha de Acreditación & Apartado Impositivo (`fiscal_engine.py`)**:
    - **Sucursales por Proveedor & Filtro Global**: Asignación de sucursal (`Pinamar`/`Leloir`) en *Proveedores & Alias* con filtros combinados y selector global en la barra superior del Portal Directivo.
    - **Cheque Diferido**: Disponible como método de pago con paso extra obligatorio **Fecha de Acreditación al proveedor** (`fecha_acreditacion`), validado en frontend y backend (`400` si falta) y reflejado en badges, Desglose, Dashboard y Excel.
    - **Apartado Impositivo & Auditoría Fiscal**: Ingesta ARCA `.xlsx`/`.csv`, NC en `-1`, alícuotas IVA 0%–27%, comprobantes B/C sin crédito IVA, desglose de `Otros Tributos` (Manual → OCR → Reglas CUIT → Pendiente), conciliación matemática `±$0,05`, Guía Rápida/Wiki integrada, Asiento Contable Resumen cuadrado y exportación Excel **Exportar DDJJ** en 4 hojas.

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
├── firebase_sync.py           # Motor de sincronización bidireccional en tiempo real con Firestore
├── processor.py               # Motor OCR, parsing de facturas, OCR Gemini y organización
├── arca_bot.py                # Bot Selenium para automatización del portal ARCA (AFIP)
├── doctor.py                  # Módulo de diagnóstico, auditoría inteligente con Visión IA (Gemini) y curación de inconsistencias contables / proveedores inexistentes
├── DOCTOR_CAPACIDADES_Y_LIMITES.md # Documentación técnica exhaustiva de diagnósticos, capacidades, arquitectura y límites del Doctor
├── config.py                  # Variables de entorno, rutas base y deobfuscation de API Keys
├── kill_python.bat            # Script de cierre forzado rápido de procesos Python en Windows
├── scanner_helper.py          # Auto-recuperación y verificación de red del escáner (NAPS2 / eSCL)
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
│   ├── js/main.js             # Lógica cliente del ERP Desktop
│   └── js/stakeholders.js     # Lógica cliente del Portal Stakeholders, copiado rápido y gestor de rubros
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
   - `id`, `fecha_emision`, `punto_venta`, `nro_doc_emisor`, `denominacion_emisor`, `total_iva`, `imp_total`, `mes`, `estado`, `factura_recibida`, `metodo_pago`, `fecha_pago`, `fecha_acreditacion`, `cae`, `nro_comprobante`, `tipo_comprobante`, `es_retroactiva`, `fecha_importacion`, `categoria_pago`, columnas fiscales ARCA (`neto_grav_0`, `neto_grav_2_5`, `iva_2_5`, `neto_grav_5`, `iva_5`, `neto_grav_10_5`, `iva_10_5`, `neto_grav_21`, `iva_21`, `neto_grav_27`, `iva_27`, `neto_gravado_total`, `neto_no_gravado`, `op_exentas`, `otros_tributos`, `moneda`, `tipo_cambio`, `fiscal_detalle_cargado`, `otros_tributos_detalle_json`), `uuid`, `updated_at`, `sync_status`.
8. **`arca_compras_snapshots`**:
   - `id`, `timestamp`, `origen`, `total_compras_pre`, `max_fechas_mes_json`, `max_fechas_proveedor_json`.
9. **`proveedores_cuentas_pagar`**:
   - `id`, `proveedor_nombre`, `factura_numero`, `fecha`, `monto_total`, `estado`, `monto_pagado`, `fecha_pago`, `fecha_acreditacion`, `medio_pago`, `categoria_pago`, `uuid`, `updated_at`, `sync_status`.
10. **`proveedores`**:
    - `id`, `nombre` (TEXT UNIQUE), `cuit`, `categoria`, `keywords`, `detalles`, `alias`, `subcategoria`, `sucursal` (`'Pinamar'`, `'Leloir'` o `''`), `is_deleted`, `uuid`, `updated_at`, `categoria_updated_at`, `sucursal_updated_at`, `sync_status`.
11. **`facturas_procesadas`**:
    - `id`, `year`, `month`, `supplier`, `filename`, `filepath`, `total`, `cuit`, `cae`, `fecha`, `fecha_procesado`, `arca_match`, `arca_id`, `match_date`, `match_metodo`, `fiscal_ocr_json`, `uuid`, `updated_at`, `sync_status`.
12. **`retiros_recaudacion`**:
    - `id`, `fecha`, `monto`, `medio_pago` ('Efectivo', 'MercadoPago', 'Banco'), `motivo`, `responsable`, `comentario`, `origen`, `uuid`, `updated_at`, `sync_status`.
13. **`categorias_gastos`**:
    - `id`, `nombre` (TEXT NOT NULL), `padre_id` (INTEGER, para subcategorías), `padre_nombre` (TEXT, referencia portable entre entornos), `icono`, `color`, `uuid` (UNIQUE), `updated_at`, `sync_status`.
14. **`pagos_no_registrados`**:
    - `id`, `fecha`, `proveedor`, `monto`, `motivo`, `categoria`, `subcategoria`, `sucursal` (`'Pinamar'`, `'Leloir'` o `''`), `metodo_pago`, `uuid` (UNIQUE), `updated_at`, `sync_status`. Gastos directos o pagos a proveedores en negro / fuera de ARCA que suman al costo total del período.
15. **`configuraciones`**:
    - `clave` (TEXT PRIMARY KEY), `valor`.
16. **`reglas_fiscales_proveedores`**:
    - `id`, `cuit` (TEXT UNIQUE), `proveedor_nombre`, `reglas_json`, `notas`, `uuid` (UNIQUE), `updated_at`, `sync_status`, `is_deleted`.

---

## 🌐 5. Endpoints de la API Flask

### 🔐 Autenticación Stakeholders (`app_cloud.py`)
- `POST /api/auth/login`: Validación de PIN de acceso al portal web (`STAKEHOLDER_PIN`).
- `GET /api/auth/check`: Verificación de sesión activa de stakeholder.
- `POST /api/auth/logout`: Cierre de sesión.

### 🏷️ Categorías & Rubros (`app.py` & `app_cloud.py`)
- `GET /api/categorias`: Retorna el árbol (`tree`) y lista plana (`flat`) de categorías y subcategorías.
- `POST /api/categorias`: Crea una categoría principal o subcategoría y sincroniza con Firestore.
- `DELETE /api/categorias/<id>`: Elimina una categoría/subcategoría en SQLite y en Firestore.

### 🏢 Proveedores & Nombres de Fantasía (Alias)
- `GET /api/suppliers`: Lista única de proveedores y metadatos.
- `GET /api/proveedores/alias`: Lista completa de proveedores para la grilla de alias y rubros.
- `POST /api/proveedores/alias`: Actualiza nombre de fantasía (alias), categoría y subcategoría de un proveedor.
- `POST /api/proveedores/<id>/categoria`: Actualiza exclusivamente categoría y subcategoría.

### 📊 Dashboard & Métricas Cloud
- `GET /api/dashboard/stats?mes=YYYY-MM`: Retorna métricas de compras, evolución mensual, distribución por métodos de pago y desglose por rubro para Stakeholders.
- `GET /api/dashboard/empresa?mes=YYYY-MM`: Resumen financiero integral (ingresos, egresos, rentabilidad neta, cubiertos).
- `GET /api/meses_disponibles`: Lista los meses con actividad registrada en el sistema.

### ☁️ Sincronización Firebase
- `GET /api/firebase/status`: Estado de la sincronización (Online/Offline, registros pendientes y sincronizados).
- `POST /api/firebase/sync_now`: Ejecuta un ciclo inmediato de push y pull basado en el documento testigo (consumo mínimo).
- `POST /api/firebase/full_resync`: Reconciliación completa forzada contra Firestore (uso manual exclusivo para resolución de inconsistencias o mantenimiento).

### 🧾 Compras ARCA & Cuentas por Pagar
- `GET /api/arca_compras?mes=YYYY-MM`: Lista de compras ARCA para el período (incluye `total_bruto`, `total_nc`, `total_neto`, `total_no_registrados` y `total_consolidado`).
- `POST /api/arca_compras/<id>/marcar_pago`: Registra pago asignando categoría obligatoria (*Pinamar, Leloir, Socios*) y método.
- `POST /api/arca_compras/<id>/desmarcar_pago`: Revierte el pago de un comprobante.
- `POST /api/arca_compras/<id>/toggle_recibida`: Alterna el estado de factura física recibida.
- `GET /api/arca_compras/export_excel?mes=YYYY-MM`: Exportación a formato Excel `.xlsx`.
- `POST /api/arca_compras/import_excel`: Importación masiva desde archivo Excel.
- `GET /api/cuentas_por_pagar?mes=YYYY-MM`: Reporte de saldos adeudados por proveedor.
- `POST /api/cuentas_por_pagar/registrar_pago`: Pago de saldo en cuenta corriente.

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
5. **Filtro Global por Período**:
   - Las llamadas a la API respetan la variable `currentSelectedMonth` (o `currentMonth` en el portal) mediante el parámetro `?mes=YYYY-MM`.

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

---

## 🔬 8. Casos de Estudio y Diagnósticos del Doctor IA

### Caso #1: Factura Coca-Cola FEMSA guardada como "Empresa Argentina de Bebidas S.A."
- **Síntoma**: La factura física `0611 - 00314490` (Total $446.237,03, Fecha 05/11/2026) pertenecía a **Coca-Cola FEMSA de Buenos Aires S.A.** pero se archivó en `Facturas_Procesadas/2026/Febrero/EMPRESA ARGENTINA DE BEBIDAS S.A/`.
- **Causa Raíz**:
  1. *Falla de OCR local*: La impresión de matriz de puntos y tramas tenues de Coca-Cola generó ruido ilegible en Tesseract, activando el rescate con IA.
  2. *Inferencia descriptiva en IA*: Gemini infirió en el rescate "EMPRESA ARGENTINA DE BEBIDAS S.A." y asoció un CUIT de embotelladora/distribuidora secundaria, además de confundir la fecha `05.11` con febrero.
  3. *Contaminación de Keywords*: El motor auto-aprendió el proveedor y le asignó keywords como `"coca-cola"`, `"femsa"`, secuestrando futuras clasificaciones.
- **Solución y Blindaje implementado**:
  1. *Reubicación y Base de Datos*: Se reubicó el archivo en `Facturas_Procesadas/2026/Noviembre/Coca Cola Femsa De Buenos Aires S A/0611 - 00314490.pdf`, se eliminó la carpeta vacía de Febrero y se corrigió el registro #138 en la tabla `facturas_procesadas` con CUIT oficial `30525390086`.
  2. *Depuración de Catálogo*: Se purgó el proveedor fantasma `Empresa Argentina De Bebidas S.A.` de `suppliers.json` y de la tabla `proveedores`.
  3. *Reglas de Blindaje en `processor.py`*:
     - Se añadió protección para puntos de venta fiscales `0611` y `0610` (asociados a las 21 facturas ARCA de Coca-Cola FEMSA) para forzar la resolución oficial.
     - Se reforzó `save_ai_supplier` para impedir que nuevos proveedores reciban keywords de marcas notorias como `coca` o `femsa` si su nombre no corresponde.
