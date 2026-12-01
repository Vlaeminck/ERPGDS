"""
category_normalizer.py — Filtro Normalizador Híbrido v2 (Taxonomía Atómica) y Motor de Consolidación (ERP GDS)

Fuente única de verdad para:
1. Taxonomía Maestra Atómica: cada categoría principal es un único concepto raíz de 1 palabra (cero "&" ni compuestos).
   Todas las variaciones, especialidades o combinaciones viven exclusivamente como subcategorías.
2. Capa anti-compuestos automática que impide que Auto Categoría (individual o masivo) o el alta manual vuelvan a
   generar categorías redundantes como "Equipamiento & Bazar", "Indumentaria & Uniformes" o "Marketing & Publicidad".
3. Consolidación idempotente de SQLite (proveedores, pagos_no_registrados, categorias_gastos) con propagación de
   tombstones (is_deleted = 1) en Firestore y auto-migración al arranque en Desktop y Railway Cloud.
"""

import re
import unicodedata
from datetime import datetime
import db_manager

TAXONOMY_VERSION = "v2_atomic_roots"

PROTECTED_MAIN_CATEGORIES = {"general", "impuestos", "socios"}

# Catálogo Maestro de Categorías Raíz Atómicas (1 concepto por categoría, cero "&")
CANONICAL_ROOT_CATEGORIES = {
    "almacen": "Almacén",
    "automotores": "Automotores",
    "bebidas": "Bebidas",
    "carnes": "Carnes",
    "combustibles": "Combustibles",
    "congelados": "Congelados",
    "construccion": "Construcción",
    "cosmetica": "Cosmética",
    "descartables": "Descartables",
    "equipamiento": "Equipamiento",
    "finanzas": "Finanzas",
    "gastronomia": "Gastronomía",
    "general": "General",
    "hogar": "Hogar",
    "impuestos": "Impuestos",
    "indumentaria": "Indumentaria",
    "jardineria": "Jardinería",
    "lacteos": "Lácteos",
    "libreria": "Librería",
    "limpieza": "Limpieza",
    "logistica": "Logística",
    "marketing": "Marketing",
    "panaderia": "Panadería",
    "salud": "Salud",
    "seguridad": "Seguridad",
    "servicios": "Servicios",
    "socios": "Socios",
    "tecnologia": "Tecnología",
    "turismo": "Turismo",
    "varios": "Varios",
    "verduleria": "Verdulería",
}

CANONICAL_ROOT_ICONS_COLORS = {
    "Almacén": ("fa-basket-shopping", "#2563eb"),
    "Automotores": ("fa-car", "#475569"),
    "Bebidas": ("fa-wine-bottle", "#ec4899"),
    "Carnes": ("fa-drumstick-bite", "#ef4444"),
    "Combustibles": ("fa-gas-pump", "#d97706"),
    "Congelados": ("fa-snowflake", "#0891b2"),
    "Construcción": ("fa-helmet-safety", "#b45309"),
    "Cosmética": ("fa-spa", "#db2777"),
    "Descartables": ("fa-box-open", "#8b5cf6"),
    "Equipamiento": ("fa-blender", "#0d9488"),
    "Finanzas": ("fa-building-columns", "#1d4ed8"),
    "Gastronomía": ("fa-utensils", "#ea580c"),
    "General": ("fa-tags", "#94a3b8"),
    "Hogar": ("fa-couch", "#0284c7"),
    "Impuestos": ("fa-landmark", "#64748b"),
    "Indumentaria": ("fa-shirt", "#7c3aed"),
    "Jardinería": ("fa-seedling", "#16a34a"),
    "Lácteos": ("fa-cheese", "#f59e0b"),
    "Librería": ("fa-book-open", "#4f46e5"),
    "Limpieza": ("fa-pump-soap", "#06b6d4"),
    "Logística": ("fa-truck-fast", "#0369a1"),
    "Marketing": ("fa-bullhorn", "#e11d48"),
    "Panadería": ("fa-bread-slice", "#d97706"),
    "Salud": ("fa-kit-medical", "#059669"),
    "Seguridad": ("fa-shield-halved", "#334155"),
    "Servicios": ("fa-wrench", "#6366f1"),
    "Socios": ("fa-users", "#0f766e"),
    "Tecnología": ("fa-microchip", "#2563eb"),
    "Turismo": ("fa-plane", "#0284c7"),
    "Varios": ("fa-shapes", "#64748b"),
    "Verdulería": ("fa-carrot", "#10b981"),
}

STOP_TOKENS = {
    "y", "e", "de", "del", "la", "las", "el", "los", "en", "para", "con", "por", "al", "a", "o", "u"
}

GENERIC_SUBSET_TOKENS = {
    "servicio", "producto", "articulo", "equipo", "insumo", "comercial",
    "general", "industria", "comercio", "venta", "mayorista", "minorista",
    "profesional", "varios", "otro", "accesorio", "material", "distribuidora"
}

# ==============================================================================
# CAPA 1: REGLAS DE REUBICACIÓN CRUZADA (cat_origen_norm, sub_origen_norm) -> (cat_dest, sub_dest)
# ==============================================================================
CROSS_CATEGORY_RELOCATION_MAP = {
    # Bazar que había quedado bajo Almacén -> Equipamiento > Bazar & Vajilla
    ("almacen", "bazar"): ("Equipamiento", "Bazar & Vajilla"),

    # Librería y Gráfica históricamente mezcladas dentro de Papelería & Descartables / Descartables
    ("papeleria & descartables", "articulos de libreria"): ("Librería", "Librería & Papelería"),
    ("papeleria & descartables", "libreria & oficina"): ("Librería", "Librería & Papelería"),
    ("papeleria & descartables", "libreria & papeleria"): ("Librería", "Librería & Papelería"),
    ("papeleria & descartables", "libreria & artistica"): ("Librería", "Artística"),
    ("papeleria & descartables", "libreria"): ("Librería", "Librería & Papelería"),
    ("papeleria & descartables", "libros"): ("Librería", "Libros"),
    ("papeleria & descartables", "imprenta"): ("Marketing", "Imprenta & Gráfica"),
    ("papeleria & descartables", "imprenta & grafica"): ("Marketing", "Imprenta & Gráfica"),
    ("descartables", "articulos de libreria"): ("Librería", "Librería & Papelería"),
    ("descartables", "libreria"): ("Librería", "Librería & Papelería"),
    ("descartables", "libros"): ("Librería", "Libros"),
    ("descartables", "imprenta"): ("Marketing", "Imprenta & Gráfica"),
    ("descartables", "imprenta & grafica"): ("Marketing", "Imprenta & Gráfica"),

    # Servicios con subcategorías que pertenecen a otra raíz canónica
    ("servicios & mantenimiento", "telecomunicaciones"): ("Tecnología", "Telecomunicaciones"),
    ("servicios", "telecomunicaciones"): ("Tecnología", "Telecomunicaciones"),
    ("servicios & mantenimiento", "emergencias medicas"): ("Salud", "Emergencias Médicas"),
    ("servicios", "emergencias medicas"): ("Salud", "Emergencias Médicas"),
    ("servicios & mantenimiento", "estetica automotriz"): ("Automotores", "Estética Automotriz"),
    ("servicios", "estetica automotriz"): ("Automotores", "Estética Automotriz"),
    ("servicios profesionales", "turismo"): ("Turismo", "Agencia de Viajes"),
    ("servicios", "turismo"): ("Turismo", "Agencia de Viajes"),

    # Seguridad Electrónica dentro de Tecnología -> Seguridad
    ("tecnologia & sistemas", "seguridad electronica"): ("Seguridad", "Seguridad Electrónica"),
    ("tecnologia & electronica", "seguridad electronica"): ("Seguridad", "Seguridad Electrónica"),
    ("tecnologia", "seguridad electronica"): ("Seguridad", "Seguridad Electrónica"),
}

# ==============================================================================
# CAPA 2A: MAPA CANÓNICO DE CATEGORÍAS PRINCIPALES -> RAÍZ ATÓMICA + SUBCATEGORÍA POR DEFECTO
# Absorbe tanto las 81 variantes originales de Railway como las 38 compuestas de v1
# ==============================================================================
CATEGORY_CONSOLIDATION_MAP = {
    # 1. Tecnología
    "tecnologia": ("Tecnología", ""),
    "tecnologias": ("Tecnología", ""),
    "tecnologia & sistemas": ("Tecnología", ""),
    "tecnologia & electronica": ("Tecnología", "Electrónica & Audio"),
    "tecnologia y electronica": ("Tecnología", "Electrónica & Audio"),
    "tecnologia y sistemas": ("Tecnología", ""),
    "tecnologias & sistemas": ("Tecnología", ""),
    "tecnologias & electronica": ("Tecnología", "Electrónica & Audio"),
    "sistemas & tecnologia": ("Tecnología", "Software & Sistemas"),
    "electronica & tecnologia": ("Tecnología", "Electrónica & Audio"),
    "audio & electronica": ("Tecnología", "Electrónica & Audio"),
    "electronica & audio": ("Tecnología", "Electrónica & Audio"),
    "electronica": ("Tecnología", "Electrónica & Audio"),
    "audio": ("Tecnología", "Electrónica & Audio"),
    "informatica": ("Tecnología", "Hardware & Informática"),
    "informatica & sistemas": ("Tecnología", "Hardware & Informática"),
    "sistemas": ("Tecnología", "Software & Sistemas"),
    "software": ("Tecnología", "Software & Sistemas"),
    "telecomunicaciones": ("Tecnología", "Telecomunicaciones"),
    "telefonia": ("Tecnología", "Telefonía & Celulares"),

    # 2. Librería
    "libreria": ("Librería", ""),
    "libreria & oficina": ("Librería", ""),
    "libreria y oficina": ("Librería", ""),
    "libreria & papeleria": ("Librería", "Librería & Papelería"),
    "papeleria & libreria": ("Librería", "Librería & Papelería"),
    "equipamiento & oficina": ("Librería", "Oficina & Pizarras"),
    "articulos de oficina": ("Librería", "Oficina & Pizarras"),
    "insumos de oficina": ("Librería", "Librería & Papelería"),
    "oficina & libreria": ("Librería", "Librería & Papelería"),
    "oficina": ("Librería", "Oficina & Pizarras"),

    # 3. Equipamiento
    "equipamiento": ("Equipamiento", ""),
    "equipamiento & maquinaria": ("Equipamiento", ""),
    "equipamiento gastronomico": ("Equipamiento", "Gastronómico"),
    "maquinaria & equipos": ("Equipamiento", "Gastronómico"),
    "maquinaria y equipos": ("Equipamiento", "Gastronómico"),
    "maquinaria": ("Equipamiento", "Gastronómico"),
    "maquinaria gastronomica": ("Equipamiento", "Gastronómico"),
    "equipamiento comercial": ("Equipamiento", "Comercial"),
    "equipamiento & bazar": ("Equipamiento", "Bazar & Vajilla"),
    "equipamiento & ferreteria": ("Equipamiento", "Repuestos & Accesorios"),
    "equipamiento & mobiliario": ("Equipamiento", "Mobiliario & Parrillas"),
    "mobiliario & equipamiento": ("Equipamiento", "Mobiliario & Parrillas"),
    "mobiliario": ("Equipamiento", "Mobiliario & Parrillas"),
    "bazar": ("Equipamiento", "Bazar & Vajilla"),
    "vajilla": ("Equipamiento", "Bazar & Vajilla"),

    # 4. Hogar
    "hogar": ("Hogar", ""),
    "hogar & electrodomesticos": ("Hogar", ""),
    "electrodomesticos & electronica": ("Hogar", "Electrodomésticos"),
    "electrodomesticos": ("Hogar", "Electrodomésticos"),
    "equipamiento & electrodomesticos": ("Hogar", "Electrodomésticos"),
    "equipamiento & hogar": ("Hogar", "Electrodomésticos"),
    "equipamiento & decoracion": ("Hogar", "Decoración"),
    "hogar & decoracion": ("Hogar", "Decoración"),
    "decoracion & hogar": ("Hogar", "Decoración"),
    "decoracion": ("Hogar", "Decoración"),
    "hogar & bazar": ("Hogar", "Bazar & Jardinería"),
    "bazar & hogar": ("Hogar", "Bazar & Jardinería"),

    # 5. Construcción
    "construccion": ("Construcción", ""),
    "construccion & ferreteria": ("Construcción", ""),
    "ferreteria & construccion": ("Construcción", ""),
    "ferreteria & electricidad": ("Construcción", "Ferretería & Herramientas"),
    "ferreteria": ("Construcción", "Ferretería & Herramientas"),
    "electricidad & iluminacion": ("Construcción", "Electricidad & Iluminación"),
    "iluminacion & electricidad": ("Construcción", "Electricidad & Iluminación"),
    "electricidad": ("Construcción", "Electricidad & Iluminación"),
    "iluminacion": ("Construcción", "Electricidad & Iluminación"),
    "maderas & aserradero": ("Construcción", "Maderas & Aserradero"),
    "maderera": ("Construcción", "Maderas & Aserradero"),
    "pintureria": ("Construcción", "Pinturería"),
    "sanitarios & gas": ("Construcción", "Sanitarios & Gas"),
    "sanitarios & plomeria": ("Construcción", "Sanitarios & Gas"),
    "materiales de construccion": ("Construcción", "Materiales de Construcción"),

    # 6. Indumentaria
    "indumentaria": ("Indumentaria", ""),
    "indumentaria & textiles": ("Indumentaria", ""),
    "indumentaria & uniformes": ("Indumentaria", "Uniformes & Ropa de Trabajo"),
    "indumentaria & epp": ("Indumentaria", "EPP"),
    "indumentaria & calzado": ("Indumentaria", "Calzado & Marroquinería"),
    "indumentaria & retail": ("Indumentaria", "Ropa & Accesorios"),
    "ropa de trabajo": ("Indumentaria", "Uniformes & Ropa de Trabajo"),
    "uniformes": ("Indumentaria", "Uniformes & Ropa de Trabajo"),
    "marroquineria": ("Indumentaria", "Calzado & Marroquinería"),
    "calzado & marroquineria": ("Indumentaria", "Calzado & Marroquinería"),
    "calzado": ("Indumentaria", "Calzado & Marroquinería"),
    "textil & merceria": ("Indumentaria", "Textiles & Mercería"),
    "textiles & blanqueria": ("Indumentaria", "Textiles & Mercería"),
    "textiles & merceria": ("Indumentaria", "Textiles & Mercería"),
    "textiles": ("Indumentaria", "Textiles & Mercería"),

    # 7. Salud
    "salud": ("Salud", ""),
    "salud & farmacia": ("Salud", ""),
    "farmacia & salud": ("Salud", "Farmacia"),
    "farmacia y salud": ("Salud", "Farmacia"),
    "salud y farmacia": ("Salud", ""),
    "farmacia": ("Salud", "Farmacia"),
    "insumos medicos": ("Salud", "Insumos Médicos"),
    "medicina": ("Salud", "Insumos Médicos"),

    # 8. Cosmética
    "cosmetica": ("Cosmética", ""),
    "cosmetica & perfumeria": ("Cosmética", ""),
    "perfumeria & cosmetica": ("Cosmética", "Perfumería"),
    "cosmetica & belleza": ("Cosmética", "Productos Capilares"),
    "cosmetica & cuidado personal": ("Cosmética", "Cuidado Personal"),
    "cuidado personal": ("Cosmética", "Cuidado Personal"),
    "perfumeria": ("Cosmética", "Perfumería"),
    "belleza": ("Cosmética", "Cosmética & Tocador"),

    # 9. Marketing (incluye Medios, Gráfica, Publicidad y Eventos & Producción)
    "marketing": ("Marketing", ""),
    "marketing, medios & grafica": ("Marketing", ""),
    "imprenta & grafica": ("Marketing", "Imprenta & Gráfica"),
    "grafica & imprenta": ("Marketing", "Imprenta & Gráfica"),
    "imprenta": ("Marketing", "Imprenta & Gráfica"),
    "grafica": ("Marketing", "Imprenta & Gráfica"),
    "marketing & publicidad": ("Marketing", "Cartelería & Publicidad"),
    "publicidad & marketing": ("Marketing", "Cartelería & Publicidad"),
    "medios & publicidad": ("Marketing", "Medios & Suscripciones"),
    "publicidad": ("Marketing", "Cartelería & Publicidad"),
    "medios": ("Marketing", "Medios & Suscripciones"),
    "marketing & eventos": ("Marketing", "Eventos & Producción"),
    "eventos & produccion": ("Marketing", "Eventos & Producción"),
    "eventos & espectaculos": ("Marketing", "Eventos & Producción"),
    "eventos": ("Marketing", "Eventos & Producción"),
    "produccion": ("Marketing", "Eventos & Producción"),

    # 10. Gastronomía
    "gastronomia": ("Gastronomía", ""),
    "gastronomia & comidas": ("Gastronomía", "Comidas & Pastas"),
    "gastronomia & eventos": ("Gastronomía", "Catering"),
    "restaurantes": ("Gastronomía", "Restaurantes & Pizzerías"),
    "catering": ("Gastronomía", "Catering"),

    # 11. Automotores
    "automotores": ("Automotores", ""),
    "automotor & repuestos": ("Automotores", "Autopartes"),
    "automotor": ("Automotores", "Concesionaria & Taller"),
    "repuestos automotor": ("Automotores", "Autopartes"),
    "autopartes": ("Automotores", "Autopartes"),

    # 12. Finanzas
    "finanzas": ("Finanzas", ""),
    "bancos & finanzas": ("Finanzas", ""),
    "servicios financieros": ("Finanzas", "Servicios Bancarios"),
    "finanzas & bancos": ("Finanzas", "Servicios Bancarios"),
    "bancos": ("Finanzas", "Servicios Bancarios"),

    # 13. Turismo
    "turismo": ("Turismo", ""),
    "viajes & turismo": ("Turismo", ""),
    "viajes & alojamiento": ("Turismo", "Hotelería"),
    "turismo & viajes": ("Turismo", "Agencia de Viajes"),
    "viajes": ("Turismo", "Agencia de Viajes"),
    "hoteleria": ("Turismo", "Hotelería"),
    "alojamiento": ("Turismo", "Hotelería"),

    # 14. Jardinería
    "jardineria": ("Jardinería", ""),
    "jardineria & agro": ("Jardinería", ""),
    "jardineria & vivero": ("Jardinería", "Vivero & Plantas"),
    "agro & vivero": ("Jardinería", "Vivero & Plantas"),
    "agropecuario": ("Jardinería", "Agropecuario"),
    "agro": ("Jardinería", "Agropecuario"),
    "vivero": ("Jardinería", "Vivero & Plantas"),

    # 15. Limpieza
    "limpieza": ("Limpieza", ""),
    "higiene & descartables": ("Limpieza", "Higiene & Pañales"),
    "limpieza & higiene": ("Limpieza", "Higiene Institucional"),
    "higiene & limpieza": ("Limpieza", "Higiene Institucional"),
    "higiene": ("Limpieza", "Higiene Institucional"),
    "insumos de limpieza": ("Limpieza", "Insumos de Limpieza"),

    # 16. Seguridad
    "seguridad": ("Seguridad", ""),
    "seguridad electronica": ("Seguridad", "Seguridad Electrónica"),
    "seguridad privada": ("Seguridad", "Monitoreo Alarmas"),

    # 17. Descartables (reemplaza "Papelería & Descartables" e "Industria & Plásticos")
    "descartables": ("Descartables", ""),
    "papeleria & descartables": ("Descartables", ""),
    "papeleria y descartables": ("Descartables", ""),
    "packaging": ("Descartables", "Bolsas & Packaging"),
    "envases & descartables": ("Descartables", "Envases & Descartables"),
    "embalaje & descartables": ("Descartables", "Envases & Descartables"),
    "papeleria": ("Descartables", "Papel & Embalajes"),
    "industria & plasticos": ("Descartables", "Plásticos & Envases"),
    "plasticos": ("Descartables", "Plásticos & Envases"),

    # 18. Servicios (absorbe "Servicios & Mantenimiento", "Servicios Profesionales", "Inmobiliaria")
    "servicios": ("Servicios", ""),
    "servicios & mantenimiento": ("Servicios", ""),
    "servicios y mantenimiento": ("Servicios", ""),
    "mantenimiento": ("Servicios", "Mantenimiento"),
    "servicios profesionales": ("Servicios", "Honorarios & Consultoría"),
    "inmobiliaria": ("Servicios", "Inmobiliaria"),
    "inmobiliarias": ("Servicios", "Inmobiliaria"),

    # 19. Impuestos (protegida)
    "impuestos": ("Impuestos", ""),
    "impuestos & tasas": ("Impuestos", ""),
    "impuestos y tasas": ("Impuestos", ""),
    "tasas": ("Impuestos", ""),

    # 20. Rubros gastronómicos raíz
    "almacen": ("Almacén", ""),
    "supermercados": ("Almacén", "Supermercados"),
    "supermercado": ("Almacén", "Supermercados"),
    "almacen & supermercado": ("Almacén", "Supermercados"),
    "bebidas": ("Bebidas", ""),
    "carnes": ("Carnes", ""),
    "carniceria": ("Carnes", "Vacuno"),
    "frigorifico": ("Carnes", "Vacuno"),
    "combustibles": ("Combustibles", ""),
    "combustible": ("Combustibles", "Estaciones de Servicio"),
    "estaciones de servicio": ("Combustibles", "Estaciones de Servicio"),
    "congelados": ("Congelados", ""),
    "lacteos": ("Lácteos", ""),
    "lacteos & quesos": ("Lácteos", ""),
    "lacteos y quesos": ("Lácteos", ""),
    "quesos & lacteos": ("Lácteos", "Quesos"),
    "quesos": ("Lácteos", "Quesos"),
    "logistica": ("Logística", ""),
    "transporte": ("Logística", "Transporte & Fletes"),
    "transporte & logistica": ("Logística", "Transporte & Fletes"),
    "logistica & transporte": ("Logística", "Transporte & Fletes"),
    "panaderia": ("Panadería", ""),
    "panaderia & harinas": ("Panadería", ""),
    "panaderia y harinas": ("Panadería", ""),
    "harinas & panaderia": ("Panadería", "Harinas"),
    "harinas": ("Panadería", "Harinas"),
    "verduleria": ("Verdulería", ""),
    "frutas & verduras": ("Verdulería", "Frutas & Verduras"),
    "verduleria & fruteria": ("Verdulería", "Frutas & Verduras"),

    # 21. Varios (agrupa micro-rubros no gastronómicos de 1-2 proveedores)
    "varios": ("Varios", ""),
    "comercio minorista": ("Varios", "Venta Directa"),
    "comercio": ("Varios", "Venta Directa"),
    "retail": ("Varios", "Venta Directa"),
    "bebes & puericultura": ("Varios", "Bebés & Puericultura"),
    "puericultura": ("Varios", "Bebés & Puericultura"),
    "deportes & outdoor": ("Varios", "Deportes & Outdoor"),
    "deportes": ("Varios", "Deportes & Outdoor"),
    "outdoor": ("Varios", "Deportes & Outdoor"),
    "veterinaria & mascotas": ("Varios", "Veterinaria & Mascotas"),
    "mascotas & veterinaria": ("Varios", "Veterinaria & Mascotas"),
    "veterinaria": ("Varios", "Veterinaria & Mascotas"),
    "mascotas": ("Varios", "Veterinaria & Mascotas"),

    # 22. Protegidas
    "socios": ("Socios", ""),
}

# ==============================================================================
# CAPA 4: CONSOLIDACIÓN DE SUBCATEGORÍAS POR CATEGORÍA RAÍZ ATÓMICA
# cat_canon_norm -> { sub_norm: "Subcategoría Canónica" }
# ==============================================================================
SUBCATEGORY_CONSOLIDATION_MAP = {
    "almacen": {
        "supermercado": "Supermercados",
        "supermercados": "Supermercados",
        "supermercado mayorista": "Supermercados",
        "almacen general": "Mayoristas & Almacén",
        "productos de almacen": "Mayoristas & Almacén",
        "mayorista comestibles": "Mayoristas & Almacén",
        "consumo masivo": "Mayoristas & Almacén",
        "alimentos varios": "Mayoristas & Almacén",
        "dietetica": "Dietética & Naturales",
        "dietetica & naturales": "Dietética & Naturales",
        "dietetica & suplementos": "Dietética & Naturales",
        "alimentos naturales": "Dietética & Naturales",
        "frutas liofilizadas": "Dietética & Naturales",
        "insumos gastronomicos": "Insumos Gastronómicos",
        "alimentos gastronomia": "Insumos Gastronómicos",
        "materias primas": "Insumos Gastronómicos",
        "aditivos alimentarios": "Insumos Gastronómicos",
        "deli & market": "Deli & Especialidades",
        "productos asiaticos": "Deli & Especialidades",
        "untables & pastas": "Deli & Especialidades",
    },
    "bebidas": {
        "bebidas generales": "Distribuidora & Varios",
        "distribuidora mayorista": "Distribuidora & Varios",
        "gaseosas": "Gaseosa",
    },
    "combustibles": {
        "estacion de servicio": "Estaciones de Servicio",
        "estaciones de servicio": "Estaciones de Servicio",
        "combustibles & lubricantes": "Lubricantes",
        "lubricantes": "Lubricantes",
    },
    "congelados": {
        "frutas & vegetales": "Frutas & Verduras",
        "frutas & verduras": "Frutas & Verduras",
    },
    "verduleria": {
        "frutas & hortalizas": "Frutas & Verduras",
        "frutas & verduras": "Frutas & Verduras",
        "vegetales & hierbas": "Frutas & Verduras",
    },
    "logistica": {
        "transporte": "Transporte & Fletes",
        "transporte & distribucion": "Transporte & Fletes",
        "transporte & fletes": "Transporte & Fletes",
    },
    "descartables": {
        "descartables": "Envases & Descartables",
        "embalaje & descartables": "Envases & Descartables",
        "envases & descartables": "Envases & Descartables",
        "envases descartables": "Envases & Descartables",
        "envases & embalaje": "Envases & Descartables",
        "envases plasticos": "Envases & Descartables",
        "bolsas & envases": "Bolsas & Packaging",
        "bolsas & packaging": "Bolsas & Packaging",
        "papel & embalajes": "Papel & Embalajes",
        "papeleria & embalaje": "Papel & Embalajes",
        "papel & servilletas": "Papel & Embalajes",
        "higienicos & descartables": "Papel & Embalajes",
        "cotillon & descartables": "Cotillón",
        "cotillon": "Cotillón",
        "inyeccion de plastico": "Plásticos & Envases",
        "plasticos & envases": "Plásticos & Envases",
    },
    "libreria": {
        "articulos de libreria": "Librería & Papelería",
        "libreria & oficina": "Librería & Papelería",
        "libreria & papeleria": "Librería & Papelería",
        "libreria & artistica": "Artística",
        "artistica": "Artística",
        "pizarras & accesorios": "Oficina & Pizarras",
        "pizarras & mobiliario": "Oficina & Pizarras",
        "pizarras & oficina": "Oficina & Pizarras",
        "oficina & pizarras": "Oficina & Pizarras",
    },
    "construccion": {
        "electricidad & iluminacion": "Electricidad & Iluminación",
        "iluminacion": "Electricidad & Iluminación",
        "iluminacion led": "Electricidad & Iluminación",
        "artefactos iluminacion": "Electricidad & Iluminación",
        "materiales electricos": "Electricidad & Iluminación",
        "ferreteria & electricos": "Ferretería & Herramientas",
        "ferreteria industrial": "Ferretería & Herramientas",
        "herramientas & insumos": "Ferretería & Herramientas",
        "insumos & herramientas": "Ferretería & Herramientas",
        "materiales & hierros": "Materiales de Construcción",
        "materiales de construccion": "Materiales de Construcción",
        "madera implantada": "Maderas & Aserradero",
        "sanitarios & gas": "Sanitarios & Gas",
        "sanitarios & plomeria": "Sanitarios & Gas",
    },
    "equipamiento": {
        "equipamiento gastronomico": "Gastronómico",
        "equipos gastronomicos": "Gastronómico",
        "maquinaria gastronomica": "Gastronómico",
        "cafeteria & maquinaria": "Gastronómico",
        "envasado al vacio": "Gastronómico",
        "gastronomico": "Gastronómico",
        "equipamiento comercial": "Comercial",
        "comercial": "Comercial",
        "maquinaria & bazar": "Bazar & Vajilla",
        "bazar & tecnologia": "Bazar & Vajilla",
        "bazar & vajilla": "Bazar & Vajilla",
        "bazar": "Bazar & Vajilla",
        "maquinaria & refrigeracion": "Refrigeración Comercial",
        "refrigeracion comercial": "Refrigeración Comercial",
        "parrillas & hornos": "Mobiliario & Parrillas",
        "muebles de madera": "Mobiliario & Parrillas",
    },
    "hogar": {
        "electro & muebles": "Electrodomésticos",
        "electrodomesticos": "Electrodomésticos",
        "espejos & iluminacion": "Decoración",
        "decoracion & textiles": "Decoración",
        "decoracion & hogar": "Decoración",
        "decoracion": "Decoración",
        "bazar & jardineria": "Bazar & Jardinería",
    },
    "tecnologia": {
        "software gastronomico": "Software & Sistemas",
        "software de gestion": "Software & Sistemas",
        "software & ia": "Software & Sistemas",
        "hardware & software": "Software & Sistemas",
        "equipamiento informatico": "Hardware & Informática",
        "hardware & accesorios": "Hardware & Informática",
        "informatica & soporte": "Hardware & Informática",
        "impresion & identificacion": "Hardware & Informática",
        "e-commerce & pagos": "E-Commerce & Medios de Pago",
        "plataforma e-commerce": "E-Commerce & Medios de Pago",
        "medios de pago": "E-Commerce & Medios de Pago",
        "accesorios electronicos": "Electrónica & Audio",
        "electronica & iluminacion": "Electrónica & Audio",
        "importacion & electronica": "Electrónica & Audio",
        "audio profesional": "Electrónica & Audio",
        "equipos & celulares": "Telefonía & Celulares",
        "accesorios telefonia": "Telefonía & Celulares",
        "telefonia & audio": "Telefonía & Celulares",
    },
    "indumentaria": {
        "ropa de trabajo": "Uniformes & Ropa de Trabajo",
        "ropa de trabajo & uniformes": "Uniformes & Ropa de Trabajo",
        "uniformes & ropa de trabajo": "Uniformes & Ropa de Trabajo",
        "uniformes": "Uniformes & Ropa de Trabajo",
        "epp": "EPP",
        "ropa & accesorios": "Ropa & Accesorios",
        "tienda online": "Ropa & Accesorios",
        "calzado & marroquineria": "Calzado & Marroquinería",
        "bolsos & mochilas": "Calzado & Marroquinería",
        "confeccion textil": "Textiles & Mercería",
        "merceria & avios": "Textiles & Mercería",
        "telas & deco": "Textiles & Mercería",
    },
    "salud": {
        "farmacia": "Farmacia",
        "farmacia & perfumeria": "Farmacia",
        "productos farmaceuticos": "Farmacia",
        "insumos medicos": "Insumos Médicos",
        "medicamentos & insumos": "Insumos Médicos",
    },
    "cosmetica": {
        "cosmetica & tocador": "Cosmética & Tocador",
        "cosmeticos & tocador": "Cosmética & Tocador",
        "productos capilares": "Productos Capilares",
        "cuidado personal": "Cuidado Personal",
        "perfumeria": "Perfumería",
    },
    "marketing": {
        "etiquetas & impresion": "Imprenta & Gráfica",
        "impresiones": "Imprenta & Gráfica",
        "impresion & grabado": "Imprenta & Gráfica",
        "imprenta": "Imprenta & Gráfica",
        "imprenta & grafica": "Imprenta & Gráfica",
        "carteleria & senaletica": "Cartelería & Publicidad",
        "carteleria & publicidad": "Cartelería & Publicidad",
        "diarios & revistas": "Medios & Suscripciones",
        "diarios & suscripciones": "Medios & Suscripciones",
        "medios & suscripciones": "Medios & Suscripciones",
        "eventos & sonido": "Eventos & Producción",
        "eventos corporativos": "Eventos & Producción",
        "produccion teatral": "Eventos & Producción",
        "eventos & produccion": "Eventos & Producción",
    },
    "gastronomia": {
        "pizzeria": "Restaurantes & Pizzerías",
        "restaurantes": "Restaurantes & Pizzerías",
    },
    "automotores": {
        "concesionaria": "Concesionaria & Taller",
        "concesionaria & taller": "Concesionaria & Taller",
    },
    "finanzas": {
        "bancos": "Servicios Bancarios",
        "servicios bancarios": "Servicios Bancarios",
    },
    "turismo": {
        "hotel": "Hotelería",
        "hoteleria": "Hotelería",
        "agencia de viajes": "Agencia de Viajes",
    },
    "jardineria": {
        "plantas & insumos": "Vivero & Plantas",
        "agronomia & vivero": "Vivero & Plantas",
        "vivero & plantas": "Vivero & Plantas",
        "ganaderia & granos": "Agropecuario",
        "agropecuario": "Agropecuario",
    },
    "limpieza": {
        "higiene institucional": "Higiene Institucional",
        "higiene profesional": "Higiene Institucional",
        "limpieza profesional": "Higiene Institucional",
        "panales & higiene": "Higiene & Pañales",
    },
    "servicios": {
        "fumigacion": "Fumigación",
        "construccion": "Obras & Reformas",
        "ingenieria civil": "Ingeniería",
        "desarrollos inmobiliarios": "Inmobiliaria",
        "inmobiliaria": "Inmobiliaria",
        "proveedores generales": "Operativo",
    },
    "varios": {
        "venta directa": "Venta Directa",
        "articulos bebes": "Bebés & Puericultura",
        "bebes & puericultura": "Bebés & Puericultura",
        "camping & termos": "Deportes & Outdoor",
        "deportes & outdoor": "Deportes & Outdoor",
        "clinica veterinaria": "Veterinaria & Mascotas",
        "clinica & zooterapicos": "Veterinaria & Mascotas",
        "accesorios mascotas": "Veterinaria & Mascotas",
        "veterinaria & mascotas": "Veterinaria & Mascotas",
    },
}


def strip_accents_lower(text):
    if not text:
        return ""
    norm = unicodedata.normalize("NFKD", str(text).strip().lower())
    return "".join(ch for ch in norm if not unicodedata.combining(ch))


def _clean_spaces(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _title_case_es(text):
    """Capitaliza limpiamente una subcategoría derivada (preservando siglas cortas como EPP/IA)."""
    t = _clean_spaces(text)
    if not t:
        return ""
    small = {"de", "del", "la", "las", "el", "los", "en", "y", "e", "a", "o", "por", "para", "con"}
    words = t.split(" ")
    out = []
    for i, w in enumerate(words):
        if w.isupper() and len(w) <= 4 and w.isalpha():
            out.append(w)
        elif i > 0 and w.lower() in small:
            out.append(w.lower())
        else:
            out.append(w[:1].upper() + w[1:].lower())
    return " ".join(out)


def _singularize_es(word):
    """Normalización ligera singular/plural español para comparación de tokens."""
    w = word.strip()
    if len(w) <= 3:
        return w
    if w.endswith("ces") and len(w) > 4:
        return w[:-3] + "z"
    if w.endswith("iones") and len(w) > 6:
        return w[:-2]
    if w.endswith("es") and len(w) > 5 and w[-3] not in "aeiou":
        return w[:-2]
    if w.endswith("s") and not w.endswith(("ss", "is", "us")) and len(w) > 3:
        return w[:-1]
    return w


def _significant_tokens(text):
    norm = strip_accents_lower(text)
    raw_words = re.findall(r"[a-z0-9]+", norm)
    tokens = []
    for w in raw_words:
        if w in STOP_TOKENS or len(w) <= 1:
            continue
        tokens.append(_singularize_es(w))
    return frozenset(tokens)


def _resolve_root_from_fragment(fragment):
    """Intenta resolver un fragmento de categoría a una raíz atómica canónica."""
    fnorm = strip_accents_lower(fragment)
    if not fnorm:
        return None, ""
    if fnorm in CANONICAL_ROOT_CATEGORIES:
        return CANONICAL_ROOT_CATEGORIES[fnorm], ""
    if fnorm in CATEGORY_CONSOLIDATION_MAP:
        return CATEGORY_CONSOLIDATION_MAP[fnorm]
    # Intentar también singular/plural ligero contra las raíces canónicas
    fsing = _singularize_es(fnorm)
    for rk, rv in CANONICAL_ROOT_CATEGORIES.items():
        if _singularize_es(rk) == fsing:
            return rv, ""
    return None, ""


def _decompose_compound_category(cat_str, sub_str):
    """
    Capa 2B — Regla Estructural Anti-Compuestos:
    1. Si la categoría contiene separadores ('&', '/', ',', ' y ', ' e '), divide las partes,
       identifica la raíz canónica y traslada el resto a subcategoría.
    2. Si es una frase de varias palabras cuyo prefijo coincide con una raíz canónica
       (ej. 'Marketing Digital', 'Equipamiento Médico', 'Indumentaria Deportiva', 'Servicios Legales'),
       extrae la raíz atómica como categoría y el calificador como subcategoría.
    Retorna (cat, sub, decomposed_bool).
    """
    clean_cat = _clean_spaces(cat_str)
    clean_sub = _clean_spaces(sub_str)
    if not clean_cat:
        return clean_cat, clean_sub, False

    # 2B.1 Separadores explícitos (&, /, ,, " y ", " e ")
    if re.search(r"\s*(?:&|/|,)\s*|\s+[yYeE]\s+", clean_cat):
        parts = [
            _clean_spaces(p)
            for p in re.split(r"\s*(?:&|/|,)\s*|\s+[yYeE]\s+", clean_cat)
            if _clean_spaces(p)
        ]
        if len(parts) >= 2:
            for idx, part in enumerate(parts):
                root_cat, def_sub = _resolve_root_from_fragment(part)
                if root_cat and strip_accents_lower(root_cat) not in ("general", "socios"):
                    rest = [
                        p for i, p in enumerate(parts)
                        if i != idx and strip_accents_lower(p) != strip_accents_lower(root_cat)
                    ]
                    if clean_sub:
                        final_sub = clean_sub
                    elif rest:
                        final_sub = _title_case_es(" & ".join(rest[:2]))
                    else:
                        final_sub = def_sub
                    return root_cat, final_sub, True

    # 2B.2 Frase con prefijo de raíz atómica (ej. "Marketing Digital" -> Marketing > Digital)
    words = clean_cat.split(" ")
    if len(words) >= 2:
        head_root, head_def_sub = _resolve_root_from_fragment(words[0])
        if head_root and strip_accents_lower(head_root) not in ("general", "socios", "varios"):
            tail = _clean_spaces(" ".join(words[1:]))
            tail_words = [w for w in tail.split(" ") if strip_accents_lower(w) not in STOP_TOKENS]
            if tail_words:
                derived_sub = _title_case_es(" ".join(tail_words))
                return head_root, (clean_sub or derived_sub or head_def_sub), True

    return clean_cat, clean_sub, False


def _match_existing_category_by_tokens(cat_name, existing_tree):
    """
    Capa 3: detecta permutaciones o coincidencias exactas por tokens contra las raíces canónicas
    y contra categorías existentes válidas (excluyendo categorías compuestas con '&').
    """
    cat_norm = strip_accents_lower(cat_name)
    if cat_norm in CANONICAL_ROOT_CATEGORIES:
        return CANONICAL_ROOT_CATEGORIES[cat_norm]

    cand_tokens = _significant_tokens(cat_name)
    if not cand_tokens:
        return None

    # 3A. Match contra catálogo de raíces atómicas por token exacto
    for rk, rv in CANONICAL_ROOT_CATEGORIES.items():
        if rk in PROTECTED_MAIN_CATEGORIES:
            continue
        if _significant_tokens(rv) == cand_tokens:
            return rv

    if not existing_tree:
        return None

    # 3B. Match exacto/permutación contra árbol existente (solo categorías limpias sin '&')
    for c in existing_tree:
        c_nom = _clean_spaces(c.get("nombre"))
        if not c_nom or "&" in c_nom or "," in c_nom:
            continue
        if strip_accents_lower(c_nom) == cat_norm:
            return c_nom
        if strip_accents_lower(c_nom) in PROTECTED_MAIN_CATEGORIES:
            continue
        if _significant_tokens(c_nom) == cand_tokens:
            return c_nom

    return None


def _match_existing_subcat(cat_name, sub_name, existing_tree):
    """Compara subcategoría contra las existentes del padre por tildes, singular/plural o permutación."""
    if not existing_tree or not sub_name:
        return None
    cat_norm = strip_accents_lower(cat_name)
    parent = next((c for c in existing_tree if strip_accents_lower(c.get("nombre")) == cat_norm), None)
    if not parent:
        return None
    sub_norm = strip_accents_lower(sub_name)
    sub_tokens = _significant_tokens(sub_name)
    subs = parent.get("subcategorias") or []

    for s in subs:
        s_nom = _clean_spaces(s.get("nombre"))
        if s_nom and strip_accents_lower(s_nom) == sub_norm:
            return s_nom

    if sub_tokens:
        for s in subs:
            s_nom = _clean_spaces(s.get("nombre"))
            if s_nom and _significant_tokens(s_nom) == sub_tokens:
                return s_nom

    return None


def is_canonical_root(cat_name):
    return strip_accents_lower(cat_name) in CANONICAL_ROOT_CATEGORIES


def get_canonical_roots_list():
    return sorted(CANONICAL_ROOT_CATEGORIES.values(), key=lambda x: strip_accents_lower(x))


def normalize_category_pair(raw_cat, raw_sub="", existing_tree=None):
    """
    Aplica el Filtro Normalizador Híbrido v2 (Taxonomía Atómica) a un par (categoria, subcategoria):
      - Capa 1: Reubicación cruzada exacta (cat, sub) -> (cat_dest, sub_dest)
      - Capa 2A: Mapa canónico de consolidación (absorbe 81 variantes Railway + 38 v1)
      - Capa 2B: Descomposición automática anti-compuestos ('A & B', 'Raíz Calificador')
      - Capa 3: Match por tokens contra raíces canónicas / árbol existente limpio
      - Capa 4: Consolidación y deduplicación de subcategoría bajo la raíz resuelta

    Retorna:
      - categoria: categoría raíz atómica final
      - subcategoria: subcategoría canónica final
      - normalizado: bool (True si cambió categoría o subcategoría)
      - normalizado_desde: str legible para transparencia en UI
    """
    orig_cat = _clean_spaces(raw_cat)
    orig_sub = _clean_spaces(raw_sub)

    if not orig_cat or db_manager.is_generic_category(orig_cat):
        return {
            "categoria": "General",
            "subcategoria": "",
            "normalizado": False,
            "normalizado_desde": "",
        }

    if orig_sub.lower() in ("ninguna", "sin subcategoria", "sin subcategoría", "n/a", "-", "null", "none"):
        orig_sub = ""

    cat = orig_cat
    sub = orig_sub
    cat_norm = strip_accents_lower(cat)
    sub_norm = strip_accents_lower(sub)

    # Capa 1: Reubicación cruzada exacta
    if (cat_norm, sub_norm) in CROSS_CATEGORY_RELOCATION_MAP:
        cat, sub = CROSS_CATEGORY_RELOCATION_MAP[(cat_norm, sub_norm)]
        cat_norm = strip_accents_lower(cat)
        sub_norm = strip_accents_lower(sub)
    else:
        # Capa 2A: Mapa canónico explícito
        if cat_norm in CATEGORY_CONSOLIDATION_MAP:
            canon_cat, default_sub = CATEGORY_CONSOLIDATION_MAP[cat_norm]
            cat = canon_cat
            if not sub and default_sub:
                sub = default_sub
            cat_norm = strip_accents_lower(cat)
            sub_norm = strip_accents_lower(sub)
        else:
            # Capa 2B: Descomposición estructural anti-compuestos
            dec_cat, dec_sub, was_dec = _decompose_compound_category(cat, sub)
            if was_dec:
                cat, sub = dec_cat, dec_sub
                cat_norm = strip_accents_lower(cat)
                sub_norm = strip_accents_lower(sub)
            else:
                # Capa 3: Match inteligente por tokens
                matched_cat = _match_existing_category_by_tokens(cat, existing_tree)
                if matched_cat:
                    cat = matched_cat
                    cat_norm = strip_accents_lower(cat)

    # Garantizar ortografía exacta si coincide con raíz canónica
    if cat_norm in CANONICAL_ROOT_CATEGORIES:
        cat = CANONICAL_ROOT_CATEGORIES[cat_norm]

    # Capa 4: Normalización de subcategoría bajo la categoría raíz resuelta
    if sub:
        sub_norm = strip_accents_lower(sub)
        sub_map = SUBCATEGORY_CONSOLIDATION_MAP.get(cat_norm) or {}
        if sub_norm in sub_map:
            sub = sub_map[sub_norm]
        else:
            matched_sub = _match_existing_subcat(cat, sub, existing_tree)
            if matched_sub:
                sub = matched_sub
            elif sub_norm == cat_norm:
                # Evitar redundancia exacta tipo "Marketing > Marketing" salvo si tiene sentido mantenerlo vacío
                sub = ""

    # Unificar capitalización exacta contra árbol limpio si no es raíz predefinida
    if existing_tree and cat_norm not in CANONICAL_ROOT_CATEGORIES:
        for c in existing_tree:
            c_nom = _clean_spaces(c.get("nombre"))
            if c_nom and strip_accents_lower(c_nom) == cat_norm:
                cat = c_nom
                break

    changed_cat = strip_accents_lower(cat) != strip_accents_lower(orig_cat) or (cat != orig_cat)
    changed_sub = strip_accents_lower(sub) != strip_accents_lower(orig_sub) or (sub != orig_sub)
    normalizado = changed_cat or changed_sub

    desde_str = ""
    if normalizado:
        orig_lbl = f"{orig_cat}{(' > ' + orig_sub) if orig_sub else ''}"
        new_lbl = f"{cat}{(' > ' + sub) if sub else ''}"
        desde_str = f"{orig_lbl} → {new_lbl}"

    return {
        "categoria": cat,
        "subcategoria": sub,
        "normalizado": normalizado,
        "normalizado_desde": desde_str,
    }


def _compute_consolidation_plan():
    """
    Calcula el plan completo de consolidación leyendo SQLite (solo lectura).
    Ignora filas ya marcadas con is_deleted = 1. No modifica la base de datos.
    """
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    try:
        cat_rows = [
            dict(r)
            for r in cursor.execute(
                "SELECT * FROM categorias_gastos WHERE COALESCE(is_deleted, 0) = 0 ORDER BY COALESCE(padre_id, 0), nombre COLLATE NOCASE"
            ).fetchall()
        ]
        prov_rows = [
            dict(r)
            for r in cursor.execute(
                "SELECT id, nombre, categoria, subcategoria FROM proveedores WHERE is_deleted = 0 OR is_deleted IS NULL"
            ).fetchall()
        ]
        pnr_rows = [
            dict(r)
            for r in cursor.execute(
                "SELECT id, proveedor, categoria, subcategoria FROM pagos_no_registrados"
            ).fetchall()
        ]
    finally:
        conn.close()

    id_to_main = {}
    main_rows = []
    sub_rows = []
    for r in cat_rows:
        if r.get("padre_id") is None and not _clean_spaces(r.get("padre_nombre")):
            main_rows.append(r)
            id_to_main[r["id"]] = _clean_spaces(r.get("nombre"))
        else:
            sub_rows.append(r)

    # Árbol de referencia limpio compuesto por raíces atómicas canónicas + raíces válidas no absorbidas
    clean_ref_mains = [{"nombre": v, "subcategorias": []} for v in get_canonical_roots_list()]
    seen_ref = set(CANONICAL_ROOT_CATEGORIES.keys())
    for m in main_rows:
        m_nom = _clean_spaces(m.get("nombre"))
        m_norm = strip_accents_lower(m_nom)
        mapped = CATEGORY_CONSOLIDATION_MAP.get(m_norm)
        target_nom = mapped[0] if mapped else m_nom
        t_norm = strip_accents_lower(target_nom)
        if t_norm and t_norm not in seen_ref and "&" not in target_nom and "," not in target_nom:
            seen_ref.add(t_norm)
            clean_ref_mains.append({"nombre": target_nom, "subcategorias": []})

    # 1. Evaluar proveedores
    prov_changes = []
    cat_merges = {}
    sub_merges = {}
    active_cat_norms = set(PROTECTED_MAIN_CATEGORIES)
    active_sub_pairs = set()

    for p in prov_rows:
        p_cat = _clean_spaces(p.get("categoria")) or "General"
        p_sub = _clean_spaces(p.get("subcategoria"))
        res = normalize_category_pair(p_cat, p_sub, existing_tree=clean_ref_mains)
        new_cat = res["categoria"]
        new_sub = res["subcategoria"]

        active_cat_norms.add(strip_accents_lower(new_cat))
        if new_sub and not db_manager.is_generic_category(new_cat):
            active_sub_pairs.add((strip_accents_lower(new_cat), strip_accents_lower(new_sub)))

        if p_cat != new_cat or p_sub != new_sub:
            prov_changes.append({
                "id": p["id"],
                "nombre": p["nombre"],
                "old_cat": p_cat,
                "old_sub": p_sub,
                "new_cat": new_cat,
                "new_sub": new_sub,
            })
            if strip_accents_lower(p_cat) != strip_accents_lower(new_cat):
                mk = (p_cat, new_cat)
                entry = cat_merges.setdefault(mk, {
                    "origen": p_cat,
                    "destino": new_cat,
                    "subcategorias": set(),
                    "proveedores": 0,
                })
                entry["proveedores"] += 1
                if new_sub:
                    entry["subcategorias"].add(new_sub)
            elif strip_accents_lower(p_sub) != strip_accents_lower(new_sub) or p_sub != new_sub:
                sk = (new_cat, p_sub, new_sub)
                entry = sub_merges.setdefault(sk, {
                    "categoria": new_cat,
                    "origen": p_sub or "(vacía)",
                    "destino": new_sub or "(ninguna)",
                    "proveedores": 0,
                })
                entry["proveedores"] += 1

    # 2. Evaluar pagos_no_registrados
    pnr_changes = []
    for pnr in pnr_rows:
        c_old = _clean_spaces(pnr.get("categoria"))
        s_old = _clean_spaces(pnr.get("subcategoria"))
        if not c_old:
            continue
        res = normalize_category_pair(c_old, s_old, existing_tree=clean_ref_mains)
        if c_old != res["categoria"] or s_old != res["subcategoria"]:
            pnr_changes.append({
                "id": pnr["id"],
                "old_cat": c_old,
                "old_sub": s_old,
                "new_cat": res["categoria"],
                "new_sub": res["subcategoria"],
            })
        active_cat_norms.add(strip_accents_lower(res["categoria"]))
        if res["subcategoria"] and not db_manager.is_generic_category(res["categoria"]):
            active_sub_pairs.add((strip_accents_lower(res["categoria"]), strip_accents_lower(res["subcategoria"])))

    # 3. Determinar filas principales y subcategorías a eliminar en categorias_gastos
    existing_main_by_norm = {}
    for m in main_rows:
        mn = strip_accents_lower(m.get("nombre"))
        if mn and mn not in existing_main_by_norm:
            existing_main_by_norm[mn] = m

    main_rows_to_delete = []
    for m in main_rows:
        m_nom = _clean_spaces(m.get("nombre"))
        m_norm = strip_accents_lower(m_nom)
        if m_norm in PROTECTED_MAIN_CATEGORIES:
            is_duplicate_row = (existing_main_by_norm.get(m_norm, {}).get("id") != m["id"])
            if is_duplicate_row:
                main_rows_to_delete.append(m)
            continue
        norm_check = normalize_category_pair(m_nom, "", existing_tree=clean_ref_mains)
        target_norm = strip_accents_lower(norm_check["categoria"])
        is_merged_away = (target_norm != m_norm)
        is_duplicate_row = (existing_main_by_norm.get(m_norm, {}).get("id") != m["id"])
        # También eliminar cualquier categoría raíz no canónica y sin proveedores activos que contenga '&' o ','
        is_legacy_compound = ("&" in m_nom or "," in m_nom)
        if is_merged_away or is_duplicate_row or is_legacy_compound:
            main_rows_to_delete.append(m)

    deleted_main_ids = {m["id"] for m in main_rows_to_delete}

    # Evaluar subcategorías redundantes, huérfanas o pertenecientes a padres eliminados
    sub_rows_to_delete = []
    seen_kept_sub_pairs = set()
    for s in sub_rows:
        s_nom = _clean_spaces(s.get("nombre"))
        p_nom = _clean_spaces(s.get("padre_nombre")) or id_to_main.get(s.get("padre_id"), "")
        if not p_nom or s.get("padre_id") in deleted_main_ids:
            sub_rows_to_delete.append(s)
            continue
        res = normalize_category_pair(p_nom, s_nom, existing_tree=clean_ref_mains)
        orig_pair = (strip_accents_lower(p_nom), strip_accents_lower(s_nom))
        new_pair = (strip_accents_lower(res["categoria"]), strip_accents_lower(res["subcategoria"]))
        # También purgar si la subcategoría cambió de nombre exacto (ej. Fumigacion -> Fumigación, Materiales De -> de)
        exact_changed = (p_nom != res["categoria"]) or (s_nom != res["subcategoria"])
        if orig_pair != new_pair or exact_changed or not res["subcategoria"] or new_pair in seen_kept_sub_pairs:
            sub_rows_to_delete.append(s)
        else:
            seen_kept_sub_pairs.add(new_pair)

    # Categorías y subcategorías destino que deben quedar aseguradas en categorias_gastos
    target_mains_needed = set()
    target_subs_needed = set()
    for ch in prov_changes + pnr_changes:
        nc = ch["new_cat"]
        ns = ch["new_sub"]
        if nc and not db_manager.is_generic_category(nc):
            target_mains_needed.add(nc)
            if ns:
                target_subs_needed.add((nc, ns))

    # Asegurar protegidas siempre
    for prot_key in PROTECTED_MAIN_CATEGORIES:
        target_mains_needed.add(CANONICAL_ROOT_CATEGORIES[prot_key])

    # Asegurar también que cualquier subcategoría vigente que vino de una categoría renombrada exista en su nueva raíz
    for p in prov_rows:
        p_cat = _clean_spaces(p.get("categoria")) or "General"
        p_sub = _clean_spaces(p.get("subcategoria"))
        res = normalize_category_pair(p_cat, p_sub, existing_tree=clean_ref_mains)
        if res["categoria"] and not db_manager.is_generic_category(res["categoria"]):
            target_mains_needed.add(res["categoria"])
            if res["subcategoria"]:
                target_subs_needed.add((res["categoria"], res["subcategoria"]))

    # Detectar si alguna categoría/subcategoría destino aún no existe como fila viva
    kept_mains_norms = {
        strip_accents_lower(m["nombre"])
        for m in main_rows
        if m["id"] not in deleted_main_ids
    }
    missing_mains = [tm for tm in sorted(target_mains_needed) if strip_accents_lower(tm) not in kept_mains_norms]

    deleted_sub_ids = {s["id"] for s in sub_rows_to_delete}
    kept_subs_pairs = set()
    for s in sub_rows:
        if s["id"] in deleted_sub_ids:
            continue
        p_nom = _clean_spaces(s.get("padre_nombre")) or id_to_main.get(s.get("padre_id"), "")
        kept_subs_pairs.add((strip_accents_lower(p_nom), strip_accents_lower(s.get("nombre"))))
    missing_subs = [
        (tc, ts)
        for tc, ts in sorted(target_subs_needed)
        if (strip_accents_lower(tc), strip_accents_lower(ts)) not in kept_subs_pairs
    ]

    for tm in target_mains_needed:
        kept_mains_norms.add(strip_accents_lower(tm))
    for tc, ts in target_subs_needed:
        kept_subs_pairs.add((strip_accents_lower(tc), strip_accents_lower(ts)))

    fusiones_cat_list = sorted(
        [
            {
                "origen": v["origen"],
                "destino": v["destino"],
                "subcategorias": sorted(v["subcategorias"]),
                "proveedores": v["proveedores"],
            }
            for v in cat_merges.values()
        ],
        key=lambda x: (x["destino"].lower(), -x["proveedores"], x["origen"].lower()),
    )

    fusiones_sub_list = sorted(
        list(sub_merges.values()),
        key=lambda x: (x["categoria"].lower(), -x["proveedores"], x["origen"].lower()),
    )

    return {
        "categorias_antes": len(main_rows),
        "categorias_despues": len(kept_mains_norms),
        "subcategorias_antes": len(sub_rows),
        "subcategorias_despues": len(kept_subs_pairs),
        "proveedores_changes": prov_changes,
        "pnr_changes": pnr_changes,
        "main_rows_to_delete": main_rows_to_delete,
        "sub_rows_to_delete": sub_rows_to_delete,
        "target_mains_needed": sorted(target_mains_needed),
        "target_subs_needed": sorted(target_subs_needed),
        "missing_mains": missing_mains,
        "missing_subs": missing_subs,
        "fusiones_categorias": fusiones_cat_list,
        "fusiones_subcategorias": fusiones_sub_list,
    }


def preview_consolidation():
    """Retorna una vista previa segura (sin modificar SQLite ni Firebase) de la consolidación."""
    plan = _compute_consolidation_plan()
    total_ops = (
        len(plan["proveedores_changes"])
        + len(plan["pnr_changes"])
        + len(plan["main_rows_to_delete"])
        + len(plan["sub_rows_to_delete"])
        + len(plan["missing_mains"])
        + len(plan["missing_subs"])
    )
    return {
        "success": True,
        "pendiente": total_ops > 0,
        "taxonomy_version": TAXONOMY_VERSION,
        "categorias_antes": plan["categorias_antes"],
        "categorias_despues": plan["categorias_despues"],
        "categorias_reducidas": max(0, plan["categorias_antes"] - plan["categorias_despues"]),
        "subcategorias_antes": plan["subcategorias_antes"],
        "subcategorias_despues": plan["subcategorias_despues"],
        "subcategorias_reducidas": max(0, plan["subcategorias_antes"] - plan["subcategorias_despues"]),
        "proveedores_afectados": len(plan["proveedores_changes"]),
        "pnr_afectados": len(plan["pnr_changes"]),
        "filas_cat_a_eliminar": len(plan["main_rows_to_delete"]) + len(plan["sub_rows_to_delete"]),
        "fusiones_categorias": plan["fusiones_categorias"],
        "fusiones_subcategorias": plan["fusiones_subcategorias"],
        "categorias_obsoletas": sorted({r["nombre"] for r in plan["main_rows_to_delete"]}),
    }


def execute_consolidation(sync_firebase=True):
    """
    Ejecuta la consolidación a la Taxonomía Atómica v2 de forma atómica e idempotente:
    1. Crea las categorías raíz atómicas y subcategorías destino que no existan aún.
    2. Reasigna proveedores y pagos_no_registrados con categoria_updated_at actualizado.
    3. Elimina de SQLite las filas redundantes de categorias_gastos.
    4. En Firebase Firestore escribe tombstones (is_deleted = 1, updated_at = now_iso) sobre todo documento
       obsoleto de categorias_gastos para que Railway y demás clientes reciban el borrado por delta, y
       actualiza sync_metadata/global_state con categories_pruned_at.
    """
    plan = _compute_consolidation_plan()
    total_ops = (
        len(plan["proveedores_changes"])
        + len(plan["pnr_changes"])
        + len(plan["main_rows_to_delete"])
        + len(plan["sub_rows_to_delete"])
        + len(plan["missing_mains"])
        + len(plan["missing_subs"])
    )
    if total_ops == 0:
        db_manager.set_config("taxonomy_version", TAXONOMY_VERSION)
        return {
            "success": True,
            "ya_limpio": True,
            "taxonomy_version": TAXONOMY_VERSION,
            "message": "Las categorías ya se encuentran consolidadas bajo la taxonomía atómica.",
            "categorias_antes": plan["categorias_antes"],
            "categorias_despues": plan["categorias_despues"],
            "subcategorias_antes": plan["subcategorias_antes"],
            "subcategorias_despues": plan["subcategorias_despues"],
            "proveedores_actualizados": 0,
            "pnr_actualizados": 0,
            "categorias_eliminadas": 0,
            "firestore_eliminados": 0,
            "tree": db_manager.get_categories_tree(),
        }

    # 1. Asegurar categorías principales raíz atómicas destino
    main_id_by_norm = {}
    for m_nom in plan["target_mains_needed"]:
        icono, color = CANONICAL_ROOT_ICONS_COLORS.get(m_nom, ("fa-tag", "#2563eb"))
        saved = db_manager.save_category(m_nom, padre_id=None, icono=icono, color=color)
        main_id_by_norm[strip_accents_lower(saved["nombre"])] = saved

    for c in db_manager.get_categories_tree():
        cn = strip_accents_lower(c.get("nombre"))
        if cn and cn not in main_id_by_norm:
            main_id_by_norm[cn] = c

    # 2. Asegurar subcategorías destino
    for cat_nom, sub_nom in plan["target_subs_needed"]:
        parent_obj = main_id_by_norm.get(strip_accents_lower(cat_nom))
        if not parent_obj:
            icono, color = CANONICAL_ROOT_ICONS_COLORS.get(cat_nom, ("fa-tag", "#2563eb"))
            parent_obj = db_manager.save_category(cat_nom, padre_id=None, icono=icono, color=color)
            main_id_by_norm[strip_accents_lower(parent_obj["nombre"])] = parent_obj
        db_manager.save_category(
            sub_nom,
            padre_id=parent_obj["id"],
            padre_nombre=parent_obj["nombre"],
            icono="fa-tag",
            color="#64748b",
        )

    # 3. Actualizar proveedores, PNR y eliminar filas obsoletas en SQLite
    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    obsolete_meta_by_uuid = {}
    ids_to_delete = []
    for row in plan["main_rows_to_delete"] + plan["sub_rows_to_delete"]:
        ids_to_delete.append(row["id"])
        u = row.get("uuid")
        if u:
            obsolete_meta_by_uuid[u] = {
                "nombre": row.get("nombre") or "",
                "padre_nombre": row.get("padre_nombre") or "",
            }

    conn = db_manager.get_connection()
    cursor = conn.cursor()
    try:
        for ch in plan["proveedores_changes"]:
            cursor.execute(
                """
                UPDATE proveedores
                SET categoria = ?, subcategoria = ?, updated_at = ?, categoria_updated_at = ?, sync_status = 0
                WHERE id = ?
                """,
                (ch["new_cat"], ch["new_sub"], now_iso, now_iso, ch["id"]),
            )

        for ch in plan["pnr_changes"]:
            cursor.execute(
                """
                UPDATE pagos_no_registrados
                SET categoria = ?, subcategoria = ?, updated_at = ?, sync_status = 0
                WHERE id = ?
                """,
                (ch["new_cat"], ch["new_sub"], now_iso, ch["id"]),
            )

        if ids_to_delete:
            placeholders = ",".join("?" for _ in ids_to_delete)
            cursor.execute(f"DELETE FROM categorias_gastos WHERE id IN ({placeholders})", ids_to_delete)

        # Limpiar también cualquier fila vieja que ya tuviera is_deleted = 1 localmente
        cursor.execute("DELETE FROM categorias_gastos WHERE COALESCE(is_deleted, 0) = 1")

        # Recolectar los UUIDs canónicos sobrevivientes para nunca marcarlos eliminados en Firestore
        surviving_uuids = {
            r["uuid"]
            for r in cursor.execute("SELECT uuid FROM categorias_gastos WHERE uuid IS NOT NULL").fetchall()
        }
        # Marcar versión de taxonomía en configuraciones
        cursor.execute(
            """
            INSERT INTO configuraciones (clave, valor) VALUES ('taxonomy_version', ?)
            ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor
            """,
            (TAXONOMY_VERSION,),
        )
        conn.commit()
    finally:
        conn.close()

    # 4. Propagar tombstones (is_deleted = 1) en Firestore y sincronizar cambios
    firestore_deleted = 0
    if sync_firebase:
        try:
            import firebase_sync
            if not firebase_sync._firestore_db:
                firebase_sync.init_firebase()
            if firebase_sync._firestore_db:
                fs = firebase_sync._firestore_db

                # Inspeccionar TODOS los documentos de categorias_gastos en Firestore para asegurar
                # que ningún documento zombi o redundante quede activo (is_deleted = 0) en la nube
                remote_docs = list(fs.collection("categorias_gastos").stream())
                tombstone_targets = dict(obsolete_meta_by_uuid)
                for rd in remote_docs:
                    if rd.id in surviving_uuids:
                        continue
                    rd_data = rd.to_dict() or {}
                    if rd_data.get("is_deleted") == 1:
                        continue
                    tombstone_targets[rd.id] = {
                        "nombre": rd_data.get("nombre") or "",
                        "padre_nombre": rd_data.get("padre_nombre") or "",
                    }

                obsolete_uuids = [u for u in tombstone_targets.keys() if u and u not in surviving_uuids]
                if obsolete_uuids:
                    batch = fs.batch()
                    ops = 0
                    for u in obsolete_uuids:
                        meta = tombstone_targets[u]
                        batch.set(
                            fs.collection("categorias_gastos").document(u),
                            {
                                "uuid": u,
                                "nombre": meta.get("nombre", ""),
                                "padre_nombre": meta.get("padre_nombre", ""),
                                "is_deleted": 1,
                                "updated_at": now_iso,
                                "sync_status": 1,
                            },
                            merge=True,
                        )
                        firestore_deleted += 1
                        ops += 1
                        if ops >= 350:
                            batch.commit()
                            batch = fs.batch()
                            ops = 0
                    if ops > 0:
                        batch.commit()

                # Empujar proveedores actualizados y nuevas categorías atómicas
                firebase_sync.sync_cycle(force_pull=False)

                # Notificar explícitamente categories_pruned_at en global_state para que otras instancias poden de inmediato
                try:
                    prune_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    fs.collection("sync_metadata").document("global_state").set(
                        {
                            "last_change": prune_ts,
                            "categories_pruned_at": prune_ts,
                            "taxonomy_version": TAXONOMY_VERSION,
                            "sender_id": firebase_sync.CLIENT_INSTANCE_ID,
                        },
                        merge=True,
                    )
                    db_manager.set_config("last_pulled_global_state", prune_ts)
                    db_manager.set_config("last_categories_pruned_at", prune_ts)
                except Exception as e_meta:
                    print(f"[category_normalizer] Aviso actualizando categories_pruned_at: {e_meta}", flush=True)
        except Exception as e_fb:
            print(f"[category_normalizer] Aviso sincronizando consolidación con Firebase: {e_fb}", flush=True)

    tree_after = db_manager.get_categories_tree()
    subs_after = sum(len(c.get("subcategorias") or []) for c in tree_after)

    return {
        "success": True,
        "ya_limpio": False,
        "taxonomy_version": TAXONOMY_VERSION,
        "message": (
            f"Consolidación atómica completada: {plan['categorias_antes']} → {len(tree_after)} categorías raíz, "
            f"{plan['subcategorias_antes']} → {subs_after} subcategorías, "
            f"{len(plan['proveedores_changes'])} proveedor(es) reasignado(s)."
        ),
        "categorias_antes": plan["categorias_antes"],
        "categorias_despues": len(tree_after),
        "subcategorias_antes": plan["subcategorias_antes"],
        "subcategorias_despues": subs_after,
        "proveedores_actualizados": len(plan["proveedores_changes"]),
        "pnr_actualizados": len(plan["pnr_changes"]),
        "categorias_eliminadas": len(ids_to_delete),
        "firestore_eliminados": firestore_deleted,
        "tree": tree_after,
    }


def ensure_taxonomy_migrated(sync_firebase=False):
    """
    Migración automática e idempotente ejecutada al arranque de Desktop y Railway Cloud.
    Si el SQLite local aún no está en TAXONOMY_VERSION (o contiene categorías compuestas con '&'),
    ejecuta la consolidación atómica local para erradicar categorías zombis de volúmenes persistentes.
    """
    try:
        current_ver = str(db_manager.get_config("taxonomy_version", "") or "").strip()
        needs_run = (current_ver != TAXONOMY_VERSION)
        if not needs_run:
            # Chequeo ligero de seguridad por si entraron categorías compuestas por sync legacy
            conn = db_manager.get_connection()
            try:
                row = conn.execute(
                    """
                    SELECT 1 FROM categorias_gastos
                    WHERE padre_id IS NULL
                      AND COALESCE(TRIM(padre_nombre), '') = ''
                      AND COALESCE(is_deleted, 0) = 0
                      AND (nombre LIKE '%&%' OR nombre LIKE '%,%')
                    LIMIT 1
                    """
                ).fetchone()
                if row:
                    needs_run = True
            finally:
                conn.close()

        if needs_run:
            res = execute_consolidation(sync_firebase=sync_firebase)
            print(
                f"[category_normalizer] Auto-migración {TAXONOMY_VERSION}: {res.get('message', 'OK')}",
                flush=True,
            )
            return res
    except Exception as e:
        print(f"[category_normalizer] Error en ensure_taxonomy_migrated: {e}", flush=True)
    return None
