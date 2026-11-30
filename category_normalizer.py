"""
category_normalizer.py — Filtro Normalizador Híbrido y Motor de Consolidación de Rubros (ERP GDS)

Fuente única de verdad para:
1. Evitar la proliferación de categorías/subcategorías redundantes durante Auto Categoría (individual y masivo).
2. Consolidar categorías y subcategorías duplicadas existentes en SQLite (proveedores, pagos_no_registrados,
   categorias_gastos) y depurar sus documentos obsoletos en Firebase Firestore.
"""

import re
import unicodedata
from datetime import datetime
import db_manager

PROTECTED_MAIN_CATEGORIES = {"general", "impuestos & tasas", "socios"}

STOP_TOKENS = {
    "y", "e", "de", "del", "la", "las", "el", "los", "en", "para", "con", "por", "al", "a", "o", "u"
}

# Tokens demasiado genéricos para hacer match por subconjunto contra una categoría compuesta
GENERIC_SUBSET_TOKENS = {
    "servicio", "producto", "articulo", "equipo", "insumo", "comercial",
    "general", "industria", "comercio", "venta", "mayorista", "minorista",
    "profesional", "varios", "otro", "accesorio", "material", "distribuidora"
}

# ==============================================================================
# CAPA 1: REGLAS DE REUBICACIÓN CRUZADA (cat_origen_norm, sub_origen_norm) -> (cat_dest, sub_dest)
# ==============================================================================
CROSS_CATEGORY_RELOCATION_MAP = {
    # Librería y Gráfica actualmente mezcladas dentro de Papelería & Descartables
    ("papeleria & descartables", "articulos de libreria"): ("Librería & Oficina", "Librería & Papelería"),
    ("papeleria & descartables", "libreria & oficina"): ("Librería & Oficina", "Librería & Papelería"),
    ("papeleria & descartables", "libreria & papeleria"): ("Librería & Oficina", "Librería & Papelería"),
    ("papeleria & descartables", "libreria & artistica"): ("Librería & Oficina", "Librería & Artística"),
    ("papeleria & descartables", "libreria"): ("Librería & Oficina", "Librería & Papelería"),
    ("papeleria & descartables", "libros"): ("Librería & Oficina", "Libros"),
    ("papeleria & descartables", "imprenta"): ("Marketing, Medios & Gráfica", "Imprenta & Gráfica"),
    ("papeleria & descartables", "imprenta & grafica"): ("Marketing, Medios & Gráfica", "Imprenta & Gráfica"),

    # Servicios & Mantenimiento con subcategorías que tienen categoría canónica propia
    ("servicios & mantenimiento", "telecomunicaciones"): ("Tecnología & Sistemas", "Telecomunicaciones"),
    ("servicios & mantenimiento", "emergencias medicas"): ("Salud & Farmacia", "Emergencias Médicas"),
    ("servicios & mantenimiento", "estetica automotriz"): ("Automotores", "Estética Automotriz"),

    # Servicios Profesionales -> Turismo va a Viajes & Turismo
    ("servicios profesionales", "turismo"): ("Viajes & Turismo", "Agencia de Viajes"),

    # Seguridad Electrónica dentro de Tecnología -> Seguridad
    ("tecnologia & sistemas", "seguridad electronica"): ("Seguridad", "Seguridad Electrónica"),
    ("tecnologia & electronica", "seguridad electronica"): ("Seguridad", "Seguridad Electrónica"),
}

# ==============================================================================
# CAPA 2: MAPA CANÓNICO DE CATEGORÍAS PRINCIPALES REDUNDANTES
# clave_norm -> (Categoria Canónica, Subcategoría por defecto si viene vacía o para contexto)
# ==============================================================================
CATEGORY_CONSOLIDATION_MAP = {
    # 1. Tecnología & Sistemas
    "tecnologia & sistemas": ("Tecnología & Sistemas", ""),
    "tecnologia & electronica": ("Tecnología & Sistemas", "Electrónica & Audio"),
    "tecnologia y electronica": ("Tecnología & Sistemas", "Electrónica & Audio"),
    "tecnologia y sistemas": ("Tecnología & Sistemas", ""),
    "tecnologias & sistemas": ("Tecnología & Sistemas", ""),
    "tecnologias & electronica": ("Tecnología & Sistemas", "Electrónica & Audio"),
    "sistemas & tecnologia": ("Tecnología & Sistemas", "Software & Sistemas"),
    "electronica & tecnologia": ("Tecnología & Sistemas", "Electrónica & Audio"),
    "audio & electronica": ("Tecnología & Sistemas", "Electrónica & Audio"),
    "electronica & audio": ("Tecnología & Sistemas", "Electrónica & Audio"),
    "electronica": ("Tecnología & Sistemas", "Electrónica & Audio"),
    "informatica": ("Tecnología & Sistemas", "Hardware & Informática"),
    "informatica & sistemas": ("Tecnología & Sistemas", "Hardware & Informática"),
    "sistemas": ("Tecnología & Sistemas", "Software & Sistemas"),
    "telecomunicaciones": ("Tecnología & Sistemas", "Telecomunicaciones"),

    # 2. Librería & Oficina
    "libreria & oficina": ("Librería & Oficina", ""),
    "libreria y oficina": ("Librería & Oficina", ""),
    "libreria": ("Librería & Oficina", "Librería & Papelería"),
    "libreria & papeleria": ("Librería & Oficina", "Librería & Papelería"),
    "papeleria & libreria": ("Librería & Oficina", "Librería & Papelería"),
    "equipamiento & oficina": ("Librería & Oficina", "Pizarras & Oficina"),
    "articulos de oficina": ("Librería & Oficina", "Pizarras & Oficina"),
    "insumos de oficina": ("Librería & Oficina", "Librería & Papelería"),
    "oficina & libreria": ("Librería & Oficina", "Librería & Papelería"),

    # 3. Equipamiento & Maquinaria (absorbe 8 variantes de equipamiento comercial/gastronómico)
    "equipamiento & maquinaria": ("Equipamiento & Maquinaria", ""),
    "equipamiento": ("Equipamiento & Maquinaria", "Equipamiento Gastronómico"),
    "equipamiento gastronomico": ("Equipamiento & Maquinaria", "Equipamiento Gastronómico"),
    "maquinaria & equipos": ("Equipamiento & Maquinaria", "Equipamiento Gastronómico"),
    "maquinaria y equipos": ("Equipamiento & Maquinaria", "Equipamiento Gastronómico"),
    "maquinaria": ("Equipamiento & Maquinaria", "Equipamiento Gastronómico"),
    "maquinaria gastronomica": ("Equipamiento & Maquinaria", "Equipamiento Gastronómico"),
    "equipamiento comercial": ("Equipamiento & Maquinaria", "Equipamiento Comercial"),
    "equipamiento & bazar": ("Equipamiento & Maquinaria", "Bazar & Vajilla"),
    "equipamiento & ferreteria": ("Equipamiento & Maquinaria", "Repuestos & Accesorios"),
    "equipamiento & mobiliario": ("Equipamiento & Maquinaria", "Mobiliario & Parrillas"),
    "mobiliario & equipamiento": ("Equipamiento & Maquinaria", "Mobiliario & Parrillas"),
    "mobiliario": ("Equipamiento & Maquinaria", "Mobiliario & Parrillas"),

    # 4. Hogar & Electrodomésticos
    "hogar & electrodomesticos": ("Hogar & Electrodomésticos", ""),
    "electrodomesticos & electronica": ("Hogar & Electrodomésticos", "Electrodomésticos"),
    "electrodomesticos": ("Hogar & Electrodomésticos", "Electrodomésticos"),
    "equipamiento & electrodomesticos": ("Hogar & Electrodomésticos", "Electrodomésticos"),
    "equipamiento & hogar": ("Hogar & Electrodomésticos", "Electrodomésticos"),
    "equipamiento & decoracion": ("Hogar & Electrodomésticos", "Decoración & Hogar"),
    "hogar & decoracion": ("Hogar & Electrodomésticos", "Decoración & Hogar"),
    "decoracion & hogar": ("Hogar & Electrodomésticos", "Decoración & Hogar"),
    "decoracion": ("Hogar & Electrodomésticos", "Decoración & Hogar"),
    "hogar & bazar": ("Hogar & Electrodomésticos", "Bazar & Jardinería"),
    "bazar & hogar": ("Hogar & Electrodomésticos", "Bazar & Jardinería"),

    # 5. Construcción & Ferretería
    "construccion & ferreteria": ("Construcción & Ferretería", ""),
    "ferreteria & construccion": ("Construcción & Ferretería", ""),
    "ferreteria & electricidad": ("Construcción & Ferretería", "Ferretería & Herramientas"),
    "ferreteria": ("Construcción & Ferretería", "Ferretería & Herramientas"),
    "electricidad & iluminacion": ("Construcción & Ferretería", "Electricidad & Iluminación"),
    "iluminacion & electricidad": ("Construcción & Ferretería", "Electricidad & Iluminación"),
    "electricidad": ("Construcción & Ferretería", "Electricidad & Iluminación"),
    "iluminacion": ("Construcción & Ferretería", "Electricidad & Iluminación"),
    "maderas & aserradero": ("Construcción & Ferretería", "Maderas & Aserradero"),
    "maderera": ("Construcción & Ferretería", "Maderas & Aserradero"),
    "pintureria": ("Construcción & Ferretería", "Pinturería"),
    "sanitarios & gas": ("Construcción & Ferretería", "Sanitarios & Gas"),
    "sanitarios & plomeria": ("Construcción & Ferretería", "Sanitarios & Gas"),
    "materiales de construccion": ("Construcción & Ferretería", "Materiales de Construcción"),

    # 6. Indumentaria & Textiles
    "indumentaria & textiles": ("Indumentaria & Textiles", ""),
    "indumentaria": ("Indumentaria & Textiles", "Ropa & Accesorios"),
    "indumentaria & uniformes": ("Indumentaria & Textiles", "Ropa de Trabajo & Uniformes"),
    "indumentaria & epp": ("Indumentaria & Textiles", "Ropa de Trabajo & Uniformes"),
    "indumentaria & calzado": ("Indumentaria & Textiles", "Calzado & Marroquinería"),
    "indumentaria & retail": ("Indumentaria & Textiles", "Ropa & Accesorios"),
    "ropa de trabajo": ("Indumentaria & Textiles", "Ropa de Trabajo & Uniformes"),
    "uniformes": ("Indumentaria & Textiles", "Ropa de Trabajo & Uniformes"),
    "marroquineria": ("Indumentaria & Textiles", "Calzado & Marroquinería"),
    "calzado & marroquineria": ("Indumentaria & Textiles", "Calzado & Marroquinería"),
    "textil & merceria": ("Indumentaria & Textiles", "Textiles & Mercería"),
    "textiles & blanqueria": ("Indumentaria & Textiles", "Textiles & Mercería"),
    "textiles & merceria": ("Indumentaria & Textiles", "Textiles & Mercería"),
    "textiles": ("Indumentaria & Textiles", "Textiles & Mercería"),

    # 7. Salud & Farmacia
    "salud & farmacia": ("Salud & Farmacia", ""),
    "farmacia & salud": ("Salud & Farmacia", "Farmacia"),
    "farmacia y salud": ("Salud & Farmacia", "Farmacia"),
    "salud y farmacia": ("Salud & Farmacia", ""),
    "farmacia": ("Salud & Farmacia", "Farmacia"),
    "salud": ("Salud & Farmacia", "Insumos Médicos"),
    "insumos medicos": ("Salud & Farmacia", "Insumos Médicos"),

    # 8. Cosmética & Perfumería
    "cosmetica & perfumeria": ("Cosmética & Perfumería", ""),
    "perfumeria & cosmetica": ("Cosmética & Perfumería", "Cosmética & Tocador"),
    "cosmetica & belleza": ("Cosmética & Perfumería", "Productos Capilares"),
    "cosmetica & cuidado personal": ("Cosmética & Perfumería", "Cosmética & Tocador"),
    "cuidado personal": ("Cosmética & Perfumería", "Cosmética & Tocador"),
    "perfumeria": ("Cosmética & Perfumería", "Cosmética & Tocador"),
    "cosmetica": ("Cosmética & Perfumería", "Cosmética & Tocador"),

    # 9. Marketing, Medios & Gráfica
    "marketing, medios & grafica": ("Marketing, Medios & Gráfica", ""),
    "imprenta & grafica": ("Marketing, Medios & Gráfica", "Imprenta & Gráfica"),
    "grafica & imprenta": ("Marketing, Medios & Gráfica", "Imprenta & Gráfica"),
    "imprenta": ("Marketing, Medios & Gráfica", "Imprenta & Gráfica"),
    "grafica": ("Marketing, Medios & Gráfica", "Imprenta & Gráfica"),
    "marketing & publicidad": ("Marketing, Medios & Gráfica", "Cartelería & Publicidad"),
    "publicidad & marketing": ("Marketing, Medios & Gráfica", "Cartelería & Publicidad"),
    "medios & publicidad": ("Marketing, Medios & Gráfica", "Medios & Suscripciones"),
    "publicidad": ("Marketing, Medios & Gráfica", "Cartelería & Publicidad"),
    "medios": ("Marketing, Medios & Gráfica", "Medios & Suscripciones"),

    # 10. Eventos & Producción
    "eventos & produccion": ("Eventos & Producción", ""),
    "eventos & espectaculos": ("Eventos & Producción", "Producción Teatral"),
    "marketing & eventos": ("Eventos & Producción", "Eventos Corporativos"),
    "eventos": ("Eventos & Producción", "Eventos & Sonido"),

    # 11. Gastronomía
    "gastronomia": ("Gastronomía", ""),
    "gastronomia & comidas": ("Gastronomía", "Comidas & Pastas"),
    "gastronomia & eventos": ("Gastronomía", "Catering"),
    "restaurantes": ("Gastronomía", "Restaurantes & Pizzerías"),
    "catering": ("Gastronomía", "Catering"),

    # 12. Automotores
    "automotores": ("Automotores", ""),
    "automotor & repuestos": ("Automotores", "Autopartes"),
    "automotor": ("Automotores", "Concesionaria & Taller"),
    "repuestos automotor": ("Automotores", "Autopartes"),
    "autopartes": ("Automotores", "Autopartes"),

    # 13. Bancos & Finanzas
    "bancos & finanzas": ("Bancos & Finanzas", ""),
    "servicios financieros": ("Bancos & Finanzas", "Servicios Bancarios"),
    "finanzas & bancos": ("Bancos & Finanzas", "Servicios Bancarios"),
    "bancos": ("Bancos & Finanzas", "Servicios Bancarios"),
    "finanzas": ("Bancos & Finanzas", "Servicios Bancarios"),

    # 14. Viajes & Turismo
    "viajes & turismo": ("Viajes & Turismo", ""),
    "viajes & alojamiento": ("Viajes & Turismo", "Hotelería"),
    "turismo & viajes": ("Viajes & Turismo", "Agencia de Viajes"),
    "turismo": ("Viajes & Turismo", "Agencia de Viajes"),
    "hoteleria": ("Viajes & Turismo", "Hotelería"),
    "alojamiento": ("Viajes & Turismo", "Hotelería"),

    # 15. Jardinería & Agro
    "jardineria & agro": ("Jardinería & Agro", ""),
    "jardineria & vivero": ("Jardinería & Agro", "Vivero & Plantas"),
    "agro & vivero": ("Jardinería & Agro", "Vivero & Plantas"),
    "agropecuario": ("Jardinería & Agro", "Agropecuario"),
    "vivero": ("Jardinería & Agro", "Vivero & Plantas"),
    "jardineria": ("Jardinería & Agro", "Vivero & Plantas"),

    # 16. Veterinaria & Mascotas
    "veterinaria & mascotas": ("Veterinaria & Mascotas", ""),
    "mascotas & veterinaria": ("Veterinaria & Mascotas", "Accesorios Mascotas"),
    "veterinaria": ("Veterinaria & Mascotas", "Clínica Veterinaria"),
    "mascotas": ("Veterinaria & Mascotas", "Accesorios Mascotas"),

    # 17. Limpieza
    "limpieza": ("Limpieza", ""),
    "higiene & descartables": ("Limpieza", "Higiene & Pañales"),
    "limpieza & higiene": ("Limpieza", "Higiene Institucional"),
    "higiene & limpieza": ("Limpieza", "Higiene Institucional"),
    "higiene": ("Limpieza", "Higiene Institucional"),
    "insumos de limpieza": ("Limpieza", "Insumos de Limpieza"),

    # 18. Seguridad
    "seguridad": ("Seguridad", ""),
    "seguridad electronica": ("Seguridad", "Seguridad Electrónica"),
    "seguridad privada": ("Seguridad", "Monitoreo Alarmas"),

    # Variantes comunes de categorías base ERP
    "supermercados": ("Almacén", "Supermercados"),
    "supermercado": ("Almacén", "Supermercados"),
    "almacen & supermercado": ("Almacén", "Supermercados"),
    "combustible": ("Combustibles", "Estaciones de Servicio"),
    "estaciones de servicio": ("Combustibles", "Estaciones de Servicio"),
    "transporte": ("Logística", "Transporte & Fletes"),
    "transporte & logistica": ("Logística", "Transporte & Fletes"),
    "logistica & transporte": ("Logística", "Transporte & Fletes"),
    "descartables": ("Papelería & Descartables", "Envases & Descartables"),
    "packaging": ("Papelería & Descartables", "Bolsas & Packaging"),
    "envases & descartables": ("Papelería & Descartables", "Envases & Descartables"),
    "embalaje & descartables": ("Papelería & Descartables", "Envases & Descartables"),
    "lacteos": ("Lácteos & Quesos", ""),
    "quesos & lacteos": ("Lácteos & Quesos", "Quesos"),
    "panaderia": ("Panadería & Harinas", "Panificados"),
    "harinas & panaderia": ("Panadería & Harinas", "Harinas"),
    "frutas & verduras": ("Verdulería", "Frutas & Verduras"),
    "verduleria & fruteria": ("Verdulería", "Frutas & Verduras"),
    "carniceria": ("Carnes", "Vacuno"),
    "frigorifico": ("Carnes", "Vacuno"),
    "servicios": ("Servicios & Mantenimiento", "Operativo"),
    "mantenimiento": ("Servicios & Mantenimiento", "Mantenimiento"),
}

# ==============================================================================
# CAPA 4: CONSOLIDACIÓN DE SUBCATEGORÍAS POR CATEGORÍA CANÓNICA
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
    "papeleria & descartables": {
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
    },
    "libreria & oficina": {
        "articulos de libreria": "Librería & Papelería",
        "libreria & oficina": "Librería & Papelería",
        "libreria & papeleria": "Librería & Papelería",
        "pizarras & accesorios": "Pizarras & Oficina",
        "pizarras & mobiliario": "Pizarras & Oficina",
    },
    "construccion & ferreteria": {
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
    "equipamiento & maquinaria": {
        "equipamiento gastronomico": "Equipamiento Gastronómico",
        "equipos gastronomicos": "Equipamiento Gastronómico",
        "maquinaria gastronomica": "Equipamiento Gastronómico",
        "cafeteria & maquinaria": "Equipamiento Gastronómico",
        "envasado al vacio": "Equipamiento Gastronómico",
        "maquinaria & bazar": "Bazar & Vajilla",
        "bazar & tecnologia": "Bazar & Vajilla",
        "bazar & vajilla": "Bazar & Vajilla",
        "maquinaria & refrigeracion": "Refrigeración Comercial",
        "refrigeracion comercial": "Refrigeración Comercial",
        "parrillas & hornos": "Mobiliario & Parrillas",
        "muebles de madera": "Mobiliario & Parrillas",
    },
    "hogar & electrodomesticos": {
        "electro & muebles": "Electrodomésticos",
        "electrodomesticos": "Electrodomésticos",
        "espejos & iluminacion": "Decoración & Hogar",
        "decoracion & textiles": "Decoración & Hogar",
        "bazar & jardineria": "Bazar & Jardinería",
    },
    "tecnologia & sistemas": {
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
    "indumentaria & textiles": {
        "ropa de trabajo": "Ropa de Trabajo & Uniformes",
        "ropa & accesorios": "Ropa & Accesorios",
        "tienda online": "Ropa & Accesorios",
        "calzado & marroquineria": "Calzado & Marroquinería",
        "bolsos & mochilas": "Calzado & Marroquinería",
        "confeccion textil": "Textiles & Mercería",
        "merceria & avios": "Textiles & Mercería",
        "telas & deco": "Textiles & Mercería",
    },
    "salud & farmacia": {
        "farmacia": "Farmacia",
        "farmacia & perfumeria": "Farmacia",
        "productos farmaceuticos": "Farmacia",
        "insumos medicos": "Insumos Médicos",
        "medicamentos & insumos": "Insumos Médicos",
    },
    "cosmetica & perfumeria": {
        "cosmetica & tocador": "Cosmética & Tocador",
        "cosmeticos & tocador": "Cosmética & Tocador",
        "productos capilares": "Productos Capilares",
    },
    "marketing, medios & grafica": {
        "etiquetas & impresion": "Imprenta & Gráfica",
        "impresiones": "Imprenta & Gráfica",
        "impresion & grabado": "Imprenta & Gráfica",
        "imprenta": "Imprenta & Gráfica",
        "carteleria & senaletica": "Cartelería & Publicidad",
        "diarios & revistas": "Medios & Suscripciones",
        "diarios & suscripciones": "Medios & Suscripciones",
    },
    "gastronomia": {
        "pizzeria": "Restaurantes & Pizzerías",
        "restaurantes": "Restaurantes & Pizzerías",
    },
    "automotores": {
        "concesionaria": "Concesionaria & Taller",
        "concesionaria & taller": "Concesionaria & Taller",
    },
    "bancos & finanzas": {
        "bancos": "Servicios Bancarios",
        "servicios bancarios": "Servicios Bancarios",
    },
    "viajes & turismo": {
        "hotel": "Hotelería",
        "hoteleria": "Hotelería",
        "agencia de viajes": "Agencia de Viajes",
    },
    "jardineria & agro": {
        "plantas & insumos": "Vivero & Plantas",
        "agronomia & vivero": "Vivero & Plantas",
        "ganaderia & granos": "Agropecuario",
    },
    "veterinaria & mascotas": {
        "clinica & zooterapicos": "Clínica Veterinaria",
        "accesorios mascotas": "Accesorios Mascotas",
    },
    "limpieza": {
        "higiene institucional": "Higiene Institucional",
        "higiene profesional": "Higiene Institucional",
        "limpieza profesional": "Higiene Institucional",
        "panales & higiene": "Higiene & Pañales",
    },
}


def strip_accents_lower(text):
    if not text:
        return ""
    norm = unicodedata.normalize("NFKD", str(text).strip().lower())
    return "".join(ch for ch in norm if not unicodedata.combining(ch))


def _clean_spaces(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _singularize_es(word):
    """Normalización ligera singular/plural español para comparación de tokens."""
    w = word.strip()
    if len(w) <= 3:
        return w
    if w.endswith("ces") and len(w) > 4:
        return w[:-3] + "z"
    if w.endswith("iones") and len(w) > 6:
        return w[:-2]  # estaciones -> estacion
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


def _match_existing_category_by_tokens(cat_name, existing_tree):
    """
    Capa 3: detecta permutaciones ('A & B' vs 'B & A') y subconjuntos claros contra
    categorías principales ya existentes en categorias_gastos.
    """
    if not existing_tree:
        return None
    cat_norm = strip_accents_lower(cat_name)
    for c in existing_tree:
        c_nom = _clean_spaces(c.get("nombre"))
        if c_nom and strip_accents_lower(c_nom) == cat_norm:
            return c_nom

    cand_tokens = _significant_tokens(cat_name)
    if not cand_tokens:
        return None

    # 3A. Permutación exacta de tokens (ej: "Farmacia & Salud" == "Salud & Farmacia")
    for c in existing_tree:
        c_nom = _clean_spaces(c.get("nombre"))
        if not c_nom or strip_accents_lower(c_nom) in PROTECTED_MAIN_CATEGORIES:
            continue
        if _significant_tokens(c_nom) == cand_tokens:
            return c_nom

    # 3B. Subconjunto estricto con tokens específicos (ej: "Farmacia" dentro de "Salud & Farmacia")
    non_generic = cand_tokens - GENERIC_SUBSET_TOKENS
    if non_generic:
        best = None
        for c in existing_tree:
            c_nom = _clean_spaces(c.get("nombre"))
            if not c_nom or strip_accents_lower(c_nom) in PROTECTED_MAIN_CATEGORIES:
                continue
            c_tokens = _significant_tokens(c_nom)
            if len(c_tokens) >= 2 and cand_tokens.issubset(c_tokens):
                # Preferir coincidencia más compacta
                if best is None or len(c_tokens) < len(_significant_tokens(best)):
                    best = c_nom
        if best:
            return best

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


def normalize_category_pair(raw_cat, raw_sub="", existing_tree=None):
    """
    Aplica el Filtro Normalizador Híbrido de 4 capas a un par (categoria, subcategoria).
    Retorna un dict con:
      - categoria: categoría canónica final
      - subcategoria: subcategoría canónica final
      - normalizado: bool (True si se modificó categoría o subcategoría respecto al original)
      - normalizado_desde: str legible para transparencia en la UI (o "")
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

    # Capa 1: Reubicación cruzada exacta (cat, sub) -> (cat_dest, sub_dest)
    if (cat_norm, sub_norm) in CROSS_CATEGORY_RELOCATION_MAP:
        cat, sub = CROSS_CATEGORY_RELOCATION_MAP[(cat_norm, sub_norm)]
        cat_norm = strip_accents_lower(cat)
        sub_norm = strip_accents_lower(sub)
    else:
        # Capa 2: Alias/consolidación de categoría principal
        if cat_norm in CATEGORY_CONSOLIDATION_MAP:
            canon_cat, default_sub = CATEGORY_CONSOLIDATION_MAP[cat_norm]
            cat = canon_cat
            if not sub and default_sub:
                sub = default_sub
            cat_norm = strip_accents_lower(cat)
            sub_norm = strip_accents_lower(sub)
        else:
            # Capa 3: Match inteligente por tokens/permutaciones contra categorías existentes
            matched_cat = _match_existing_category_by_tokens(cat, existing_tree)
            if matched_cat:
                cat = matched_cat
                cat_norm = strip_accents_lower(cat)

    # Capa 4: Normalización de subcategoría bajo la categoría canónica resuelta
    if sub:
        sub_map = SUBCATEGORY_CONSOLIDATION_MAP.get(cat_norm) or {}
        if sub_norm in sub_map:
            sub = sub_map[sub_norm]
        else:
            matched_sub = _match_existing_subcat(cat, sub, existing_tree)
            if matched_sub:
                sub = matched_sub
            else:
                # Si la subcategoría es igual al nombre de la categoría padre y hay una más clara en el mapa, mantener limpia
                pass

    # Si tras normalizar la categoría ya existe en el árbol con otra capitalización exacta, unificarla
    if existing_tree:
        for c in existing_tree:
            c_nom = _clean_spaces(c.get("nombre"))
            if c_nom and strip_accents_lower(c_nom) == strip_accents_lower(cat):
                cat = c_nom
                break

    changed_cat = strip_accents_lower(cat) != strip_accents_lower(orig_cat)
    changed_sub = strip_accents_lower(sub) != strip_accents_lower(orig_sub)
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
    No modifica la base de datos.
    """
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    try:
        cat_rows = [dict(r) for r in cursor.execute("SELECT * FROM categorias_gastos ORDER BY COALESCE(padre_id, 0), nombre COLLATE NOCASE").fetchall()]
        prov_rows = [dict(r) for r in cursor.execute(
            "SELECT id, nombre, categoria, subcategoria FROM proveedores WHERE is_deleted = 0 OR is_deleted IS NULL"
        ).fetchall()]
        pnr_rows = [dict(r) for r in cursor.execute(
            "SELECT id, proveedor, categoria, subcategoria FROM pagos_no_registrados"
        ).fetchall()]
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

    # Construir un árbol de referencia limpio (solo categorías que NO están marcadas para ser absorbidas por otra)
    clean_ref_mains = []
    seen_ref = set()
    for m in main_rows:
        m_nom = _clean_spaces(m.get("nombre"))
        m_norm = strip_accents_lower(m_nom)
        mapped = CATEGORY_CONSOLIDATION_MAP.get(m_norm)
        target_nom = mapped[0] if mapped else m_nom
        t_norm = strip_accents_lower(target_nom)
        if t_norm not in seen_ref:
            seen_ref.add(t_norm)
            clean_ref_mains.append({"nombre": target_nom, "subcategorias": []})

    # 1. Evaluar proveedores
    prov_changes = []
    cat_merges = {}   # (orig_cat, dest_cat) -> {origen, destino, subcategorias_destino: set, proveedores: int}
    sub_merges = {}   # (dest_cat, orig_sub, dest_sub) -> {categoria, origen, destino, proveedores: int}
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
            elif strip_accents_lower(p_sub) != strip_accents_lower(new_sub):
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

    # 3. Determinar categorías y subcategorías a crear y a eliminar en categorias_gastos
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
            continue
        # Es redundante si el normalizador la redirige a otra categoría distinta
        norm_check = normalize_category_pair(m_nom, "", existing_tree=clean_ref_mains)
        target_norm = strip_accents_lower(norm_check["categoria"])
        is_merged_away = (target_norm != m_norm)
        is_duplicate_row = (existing_main_by_norm.get(m_norm, {}).get("id") != m["id"])
        if is_merged_away or is_duplicate_row:
            main_rows_to_delete.append(m)

    deleted_main_ids = {m["id"] for m in main_rows_to_delete}

    # Evaluar filas de subcategorías redundantes o pertenecientes a padres eliminados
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
        if orig_pair != new_pair or new_pair in seen_kept_sub_pairs:
            sub_rows_to_delete.append(s)
        else:
            seen_kept_sub_pairs.add(new_pair)

    # Categorías y subcategorías destino que se necesitarán asegurar en categorias_gastos
    target_mains_needed = set()
    target_subs_needed = set()
    for ch in prov_changes + pnr_changes:
        nc = ch["new_cat"]
        ns = ch["new_sub"]
        if nc and not db_manager.is_generic_category(nc):
            target_mains_needed.add(nc)
            if ns:
                target_subs_needed.add((nc, ns))

    # Calcular conteos finales proyectados
    kept_mains_norms = {
        strip_accents_lower(m["nombre"])
        for m in main_rows
        if m["id"] not in deleted_main_ids
    }
    for tm in target_mains_needed:
        kept_mains_norms.add(strip_accents_lower(tm))

    deleted_sub_ids = {s["id"] for s in sub_rows_to_delete}
    kept_subs_pairs = set()
    for s in sub_rows:
        if s["id"] in deleted_sub_ids:
            continue
        p_nom = _clean_spaces(s.get("padre_nombre")) or id_to_main.get(s.get("padre_id"), "")
        kept_subs_pairs.add((strip_accents_lower(p_nom), strip_accents_lower(s.get("nombre"))))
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
    )
    return {
        "success": True,
        "pendiente": total_ops > 0,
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
    Ejecuta la consolidación de categorías y subcategorías redundantes de forma atómica e idempotente:
    1. Crea las categorías y subcategorías canónicas destino que no existan aún.
    2. Reasigna proveedores y pagos_no_registrados con marcas temporales nuevas (categoria_updated_at).
    3. Elimina las filas redundantes de categorias_gastos en SQLite.
    4. Depura esos mismos documentos UUID de Firestore y dispara un ciclo de sincronización.
    """
    plan = _compute_consolidation_plan()
    total_ops = (
        len(plan["proveedores_changes"])
        + len(plan["pnr_changes"])
        + len(plan["main_rows_to_delete"])
        + len(plan["sub_rows_to_delete"])
    )
    if total_ops == 0:
        return {
            "success": True,
            "ya_limpio": True,
            "message": "Las categorías ya se encuentran consolidadas y limpias.",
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

    palette = [
        "#2563eb", "#0891b2", "#059669", "#d97706", "#dc2626",
        "#7c3aed", "#db2777", "#4f46e5", "#0d9488", "#ea580c",
    ]

    # 1. Asegurar categorías principales destino
    main_id_by_norm = {}
    for idx, m_nom in enumerate(plan["target_mains_needed"]):
        saved = db_manager.save_category(m_nom, padre_id=None, icono="fa-tag", color=palette[idx % len(palette)])
        main_id_by_norm[strip_accents_lower(saved["nombre"])] = saved

    # También cargar todas las principales existentes para resolver padre_id
    for c in db_manager.get_categories_tree():
        cn = strip_accents_lower(c.get("nombre"))
        if cn and cn not in main_id_by_norm:
            main_id_by_norm[cn] = c

    # 2. Asegurar subcategorías destino
    for cat_nom, sub_nom in plan["target_subs_needed"]:
        parent_obj = main_id_by_norm.get(strip_accents_lower(cat_nom))
        if not parent_obj:
            parent_obj = db_manager.save_category(cat_nom, padre_id=None)
            main_id_by_norm[strip_accents_lower(parent_obj["nombre"])] = parent_obj
        db_manager.save_category(
            sub_nom,
            padre_id=parent_obj["id"],
            padre_nombre=parent_obj["nombre"],
            icono="fa-tag",
            color="#64748b",
        )

    # 3. Actualizar proveedores, PNR y borrar filas obsoletas en una sola transacción SQLite
    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    uuids_to_delete = []
    ids_to_delete = []
    for row in plan["main_rows_to_delete"] + plan["sub_rows_to_delete"]:
        ids_to_delete.append(row["id"])
        if row.get("uuid"):
            uuids_to_delete.append(row["uuid"])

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

        # Eliminar categorías/subcategorías redundantes (resguardando las UUIDs recién creadas/canónicas)
        if ids_to_delete:
            placeholders = ",".join("?" for _ in ids_to_delete)
            cursor.execute(f"DELETE FROM categorias_gastos WHERE id IN ({placeholders})", ids_to_delete)

        # Recolectar los UUIDs canónicos que SÍ quedaron vivos para nunca borrarlos en Firestore
        surviving_uuids = {
            r["uuid"]
            for r in cursor.execute("SELECT uuid FROM categorias_gastos WHERE uuid IS NOT NULL").fetchall()
        }
        conn.commit()
    finally:
        conn.close()

    # 4. Limpiar documentos obsoletos en Firebase Firestore y sincronizar cambios
    firestore_deleted = 0
    if sync_firebase:
        try:
            import firebase_sync
            if not firebase_sync._firestore_db:
                firebase_sync.init_firebase()
            if firebase_sync._firestore_db:
                obsolete_uuids = [u for u in dict.fromkeys(uuids_to_delete) if u and u not in surviving_uuids]
                if obsolete_uuids:
                    batch = firebase_sync._firestore_db.batch()
                    ops = 0
                    for u in obsolete_uuids:
                        batch.delete(firebase_sync._firestore_db.collection("categorias_gastos").document(u))
                        firestore_deleted += 1
                        ops += 1
                        if ops >= 350:
                            batch.commit()
                            batch = firebase_sync._firestore_db.batch()
                            ops = 0
                    if ops > 0:
                        batch.commit()
                # Empujar proveedores actualizados y nuevas categorías canónicas + actualizar testigo
                firebase_sync.sync_cycle(force_pull=False)
        except Exception as e_fb:
            print(f"[category_normalizer] Aviso sincronizando consolidación con Firebase: {e_fb}", flush=True)

    # Releer conteo real final
    tree_after = db_manager.get_categories_tree()
    subs_after = sum(len(c.get("subcategorias") or []) for c in tree_after)

    return {
        "success": True,
        "ya_limpio": False,
        "message": (
            f"Consolidación completada: {plan['categorias_antes']} → {len(tree_after)} categorías, "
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
