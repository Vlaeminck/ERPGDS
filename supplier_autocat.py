import os
import re
import json
import time
import unicodedata
from datetime import datetime
import requests

import config
import db_manager
import category_normalizer

PRIMARY_MODEL = os.environ.get("GEMINI_AUTOCAT_MODEL", "gemini-4-hydrogen").strip() or "gemini-4-hydrogen"
FALLBACK_MODEL = "gemini-3.8-flash"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


def _strip_accents_lower(text):
    if not text:
        return ""
    norm = unicodedata.normalize("NFKD", str(text).strip().lower())
    return "".join(ch for ch in norm if not unicodedata.combining(ch))


def normalize_cuit(raw_cuit):
    """Formatea un CUIT argentino válido (11 dígitos) como XX-XXXXXXXX-X."""
    digits = re.sub(r"\D", "", str(raw_cuit or ""))
    if len(digits) == 11 and digits[:2] in ("20", "23", "24", "27", "30", "33", "34"):
        return f"{digits[:2]}-{digits[2:10]}-{digits[10]}"
    return ""


def get_gemini_api_key():
    """
    Resuelve la API Key de Gemini con prioridad multi-entorno (Cloud Railway + Desktop Local):
    1. Variable de entorno GEMINI_API_KEY o AI_API_KEY
    2. Base de datos SQLite (configuraciones.gemini_api_key)
    3. Archivo local api_key.txt cargado por config.AI_API_KEY
    """
    candidates = [
        os.environ.get("GEMINI_API_KEY", ""),
        os.environ.get("AI_API_KEY", ""),
    ]
    try:
        candidates.append(db_manager.get_config("gemini_api_key", "") or "")
    except Exception:
        pass
    try:
        candidates.append(getattr(config, "AI_API_KEY", "") or "")
    except Exception:
        pass

    for raw in candidates:
        key = str(raw or "").strip()
        if key and key != "TU_API_KEY_AQUI" and len(key) >= 15:
            return key
    return ""


def get_autocat_status():
    """Retorna estado de configuración de IA y conteos de proveedores pendientes de categorizar."""
    api_key = get_gemini_api_key()
    suppliers = db_manager.get_all_unique_suppliers()
    total = len(suppliers)
    sin_cat = sum(1 for s in suppliers if db_manager.is_generic_category(s.get("categoria")))
    sin_sub = sum(1 for s in suppliers if not str(s.get("subcategoria") or "").strip())
    return {
        "configured": bool(api_key),
        "model": PRIMARY_MODEL,
        "fallback_model": FALLBACK_MODEL,
        "total_proveedores": total,
        "sin_categoria": sin_cat,
        "sin_subcategoria": sin_sub,
    }


def _build_categories_reference(tree):
    lines = []
    for cat in (tree or []):
        cat_nom = str(cat.get("nombre") or "").strip()
        if not cat_nom or cat_nom.lower() == "general":
            continue
        subs = [str(s.get("nombre") or "").strip() for s in (cat.get("subcategorias") or []) if str(s.get("nombre") or "").strip()]
        if subs:
            lines.append(f"- {cat_nom}: {', '.join(subs)}")
        else:
            lines.append(f"- {cat_nom}")
    return "\n".join(lines) if lines else "(Sin categorías cargadas aún)"


def _build_prompt(supplier_dict, categories_tree):
    nombre = str(supplier_dict.get("nombre") or "").strip()
    cuit = normalize_cuit(supplier_dict.get("cuit") or "") or str(supplier_dict.get("cuit") or "").strip()
    alias = str(supplier_dict.get("alias") or "").strip()
    cats_ref = _build_categories_reference(categories_tree)
    canonical_roots_csv = ", ".join(
        r for r in category_normalizer.get_canonical_roots_list() if r.lower() not in ("general", "socios")
    )

    extra_ctx_lines = [f"- Razón Social / Empresa: {nombre}"]
    if cuit:
        extra_ctx_lines.append(f"- CUIT conocido en el sistema: {cuit} (usalo como identificador principal para verificar sus actividades exactas ante ARCA / AFIP)")
    if alias:
        extra_ctx_lines.append(f"- Nombre de Fantasía / Alias comercial: {alias}")
    extra_ctx = "\n".join(extra_ctx_lines)

    return f"""Sos un analista tributario y comercial experto en empresas y proveedores de la República Argentina (ARCA / ex AFIP, nomenclador CLAE F.883 y rubros comerciales del mercado argentino).

Tarea principal:
Identificá el CUIT, el rubro principal y los subrubros (con código de actividad) registrados ante ARCA / AFIP en Argentina para la empresa {nombre}. Clasificala también según su rubro comercial en el mercado.

Datos disponibles del proveedor en nuestro ERP:
{extra_ctx}

Lista CERRADA de Categorías Raíz Atómicas válidas (1 sola palabra, sin "&"):
{canonical_roots_csv}

Árbol actual de categorías y subcategorías en el ERP:
{cats_ref}

Instrucciones obligatorias de investigación y clasificación (Taxonomía Atómica Estricta):
1. PRIMERO realizá búsquedas web en Google para verificar los registros públicos de ARCA / AFIP de Argentina (padrón de actividades CLAE F.883, CUIT Online, Boletín Oficial, sitio comercial oficial) usando el CUIT y la Razón Social de este proveedor.
2. REGLA ESTRICTA DE TAXONOMÍA ATÓMICA en "categoria_sugerida":
   - DEBE ser SIEMPRE una categoría raíz atómica de 1 sola palabra elegida de la lista cerrada superior (ortografía exacta).
   - TOTALMENTE PROHIBIDO usar "&", "," o "/" en "categoria_sugerida" ni crear variantes compuestas o prefijadas.
   - Ejemplos obligatorios:
     * Imprenta, gráfica, cartelería, medios, publicidad o eventos → categoria: "Marketing", subcategoria: "Imprenta & Gráfica" / "Cartelería & Publicidad" / "Medios & Suscripciones" / "Eventos & Producción".
     * Ropa, uniformes, calzado, EPP o textiles → categoria: "Indumentaria", subcategoria: "Uniformes & Ropa de Trabajo" / "Calzado & Marroquinería" / "EPP" / "Textiles & Mercería".
     * Equipos gastronómicos, maquinaria, bazar, vajilla o mobiliario comercial → categoria: "Equipamiento", subcategoria: "Gastronómico" / "Bazar & Vajilla" / "Mobiliario & Parrillas" / "Refrigeración Comercial".
     * Electrodomésticos o decoración del hogar → categoria: "Hogar", subcategoria: "Electrodomésticos" / "Decoración".
     * Ferretería, electricidad, iluminación, pinturería, maderas o sanitarios → categoria: "Construcción", subcategoria: "Ferretería & Herramientas" / "Electricidad & Iluminación" / "Pinturería" / "Sanitarios & Gas".
     * Software, hardware, audio, electrónica, telefonía o telecomunicaciones → categoria: "Tecnología", subcategoria: "Software & Sistemas" / "Hardware & Informática" / "Electrónica & Audio" / "Telecomunicaciones".
     * Perfumería, belleza o cuidado personal → categoria: "Cosmética", subcategoria: "Perfumería" / "Productos Capilares" / "Cuidado Personal".
   - No uses "General" salvo que sea imposible identificar a qué se dedica la empresa.
3. En "subcategoria_sugerida", reutilizá una subcategoría existente de esa categoría padre si coincide (evitando duplicados por singular/plural o tildes), o proponé una subcategoría concisa y útil (1 a 3 palabras en Title Case). Evitá copiar textos largos literales del CLAE.
4. En "confianza":
   - "alta": encontraste el registro fiscal ARCA/AFIP (CUIT y actividad) o la empresa es inequívocamente conocida en Argentina.
   - "media": inferencia sólida por razón social/alias/referencias comerciales parciales sin confirmación completa de código CLAE.
   - "baja": persona física o razón social sin información pública verificable.

Luego de completar la búsqueda web, escribí primero UNA sola oración breve resumiendo el hallazgo fiscal/comercial y a continuación devolvé el resultado estructurado dentro de un bloque ```json con esta estructura exacta:
```json
{{
  "cuit_detectado": "XX-XXXXXXXX-X o vacío si no se pudo confirmar",
  "rubro_principal_arca": "Descripción de la actividad principal registrada ante ARCA/AFIP",
  "codigo_actividad_principal": "Código CLAE numérico (ej. 463121) o vacío si no figura",
  "subrubros_arca": [
    {{"codigo": "463129", "descripcion": "Descripción de actividad secundaria o subrubro ARCA"}}
  ],
  "rubro_comercial": "Clasificación clara según su rubro comercial real en el mercado argentino (1-2 frases)",
  "categoria_sugerida": "Categoría raíz atómica de 1 palabra (ej. Marketing)",
  "subcategoria_sugerida": "Subcategoría concisa para el ERP",
  "confianza": "alta",
  "justificacion": "Explicación breve (1-2 líneas) vinculando la actividad ARCA/comercial con la categoría sugerida"
}}
```"""


def _extract_text_from_candidate(candidate):
    """Extrae únicamente el texto final del candidato ignorando bloques internos de pensamiento."""
    content = candidate.get("content") or {}
    parts = content.get("parts") or []
    non_thought = []
    all_text = []
    for p in parts:
        txt = p.get("text")
        if not txt:
            continue
        all_text.append(txt)
        if not p.get("thought"):
            non_thought.append(txt)
    return "\n".join(non_thought).strip() if non_thought else "\n".join(all_text).strip()


def _extract_grounding_sources(candidate):
    """Extrae fuentes web verificadas desde groundingMetadata."""
    meta = candidate.get("groundingMetadata") or {}
    chunks = meta.get("groundingChunks") or []
    sources = []
    seen = set()
    for ch in chunks:
        web = ch.get("web") or {}
        uri = str(web.get("uri") or "").strip()
        title = str(web.get("title") or "").strip()
        if not uri and not title:
            continue
        key = (title.lower(), uri.lower())
        if key in seen:
            continue
        seen.add(key)
        sources.append({
            "titulo": title or uri,
            "url": uri
        })
        if len(sources) >= 5:
            break
    return sources


def _parse_json_object(raw_text):
    """Parsea un objeto JSON desde la salida del modelo, tolerando markdown o texto circundante."""
    if not raw_text:
        raise ValueError("La IA devolvió una respuesta vacía.")
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()

    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass

    # Buscar el primer bloque JSON balanceado {...}
    start = cleaned.find("{")
    if start != -1:
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(cleaned)):
            ch = cleaned[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        candidate_json = cleaned[start:i + 1]
                        parsed = json.loads(candidate_json)
                        if isinstance(parsed, dict):
                            return parsed
                        break

    raise ValueError("No se pudo interpretar un JSON válido desde la respuesta de la IA.")


def _call_gemini_rest(prompt, api_key, model_name, use_search=True, timeout=65):
    url = f"{GEMINI_API_BASE}/{model_name}:generateContent"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    gen_config = {}
    # Gemini 4 Hydrogen funciona óptimo con temperatura por defecto para activar Google Search Grounding;
    # usar thinkingLevel='low' mantiene respuestas ágiles (~10-25s) con grounding real.
    if "gemini-4" in model_name.lower():
        gen_config["thinkingConfig"] = {"thinkingLevel": "low"}
    elif not use_search:
        gen_config["temperature"] = 0.2

    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [{"text": prompt}],
            }
        ],
    }
    if gen_config:
        payload["generationConfig"] = gen_config
    if use_search:
        payload["tools"] = [{"googleSearch": {}}]

    resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
    return resp


def _match_against_tree(raw_cat, raw_subcat, categories_tree):
    """
    Cruza categoría y subcategoría sugeridas contra el árbol existente (insensible a tildes/mayúsculas).
    Unifica nombres si ya existen y marca con exactitud si se crearán nuevos al confirmar.
    """
    cat_clean = re.sub(r"\s+", " ", str(raw_cat or "")).strip()
    sub_clean = re.sub(r"\s+", " ", str(raw_subcat or "")).strip()

    if not cat_clean or db_manager.is_generic_category(cat_clean):
        return "General", "", False, False

    cat_norm = _strip_accents_lower(cat_clean)
    matched_cat = None
    for c in (categories_tree or []):
        c_nom = str(c.get("nombre") or "").strip()
        if _strip_accents_lower(c_nom) == cat_norm:
            matched_cat = c
            break

    if matched_cat:
        final_cat = str(matched_cat["nombre"]).strip()
        is_new_cat = False
    else:
        final_cat = cat_clean
        is_new_cat = True

    if not sub_clean or sub_clean.lower() in ("ninguna", "sin subcategoria", "sin subcategoría", "n/a", "-", "null", "none"):
        return final_cat, "", is_new_cat, False

    sub_norm = _strip_accents_lower(sub_clean)
    if matched_cat:
        for s in (matched_cat.get("subcategorias") or []):
            s_nom = str(s.get("nombre") or "").strip()
            if _strip_accents_lower(s_nom) == sub_norm:
                return final_cat, s_nom, False, False

    return final_cat, sub_clean, is_new_cat, True


def _sanitize_subrubros(raw_list):
    out = []
    if not isinstance(raw_list, list):
        return out
    seen = set()
    for item in raw_list:
        if isinstance(item, dict):
            cod = re.sub(r"[^\dA-Za-z.-]", "", str(item.get("codigo") or "")).strip()
            desc = re.sub(r"\s+", " ", str(item.get("descripcion") or item.get("rubro") or "")).strip()
        elif isinstance(item, str):
            m = re.match(r"^\s*(\d{4,6})\s*[-–:]\s*(.+)$", item.strip())
            if m:
                cod, desc = m.group(1), m.group(2).strip()
            else:
                cod, desc = "", item.strip()
        else:
            continue
        if not desc and not cod:
            continue
        key = (cod.lower(), desc.lower())
        if key in seen:
            continue
        seen.add(key)
        out.append({"codigo": cod, "descripcion": desc})
        if len(out) >= 8:
            break
    return out


def get_supplier_by_id(prov_id):
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT id, nombre, cuit, categoria, subcategoria, sucursal, alias, detalles FROM proveedores WHERE id = ? AND (is_deleted = 0 OR is_deleted IS NULL)",
            (int(prov_id),)
        )
        row = cursor.fetchone()
        if not row:
            return None
        d = dict(row)
        try:
            det = json.loads(d.get("detalles") or "{}")
            if not isinstance(det, dict):
                det = {}
        except Exception:
            det = {}
        d["arca_info"] = det.get("arca_clasificacion")
        return d
    finally:
        conn.close()


def analyze_supplier(prov_id):
    """
    Consulta Gemini 4 Hydrogen (con Google Search Grounding) para investigar CUIT,
    actividad principal/subrubros ARCA (CLAE) y rubro comercial de un proveedor,
    devolviendo una sugerencia editable sin modificar la base de datos.
    """
    api_key = get_gemini_api_key()
    if not api_key:
        return {
            "success": False,
            "code": "MISSING_API_KEY",
            "status_code": 400,
            "message": "No hay una API Key de Gemini configurada. Cargala en Configuración o en la variable GEMINI_API_KEY.",
        }

    supplier = get_supplier_by_id(prov_id)
    if not supplier:
        return {
            "success": False,
            "code": "NOT_FOUND",
            "status_code": 404,
            "message": f"Proveedor #{prov_id} no encontrado.",
        }

    categories_tree = db_manager.get_categories_tree()
    prompt = _build_prompt(supplier, categories_tree)

    # Cadena de intentos: Hydrogen + Search -> 3.8 Flash + Search -> Hydrogen sin Search
    attempts = [
        (PRIMARY_MODEL, True),
        (FALLBACK_MODEL, True),
        (PRIMARY_MODEL, False),
    ]

    last_error = "Error desconocido consultando la API de Gemini."
    last_status = 502
    data_parsed = None
    sources = []
    used_model = PRIMARY_MODEL
    used_search = True

    for idx, (model_name, use_search) in enumerate(attempts):
        try:
            resp = _call_gemini_rest(prompt, api_key, model_name, use_search=use_search, timeout=65)
        except requests.Timeout:
            last_error = f"Tiempo de espera agotado consultando {model_name}."
            last_status = 504
            continue
        except requests.RequestException as exc:
            last_error = f"Error de red consultando Gemini ({model_name}): {exc}"
            last_status = 502
            continue

        if resp.status_code == 200:
            try:
                body = resp.json()
                candidates = body.get("candidates") or []
                if not candidates:
                    last_error = f"{model_name} no devolvió candidatos."
                    continue
                cand = candidates[0]
                text = _extract_text_from_candidate(cand)
                data_parsed = _parse_json_object(text)
                sources = _extract_grounding_sources(cand)
                used_model = model_name
                used_search = use_search and (bool(sources) or bool((cand.get("groundingMetadata") or {}).get("webSearchQueries")))
                break
            except Exception as parse_err:
                last_error = f"Error interpretando respuesta de {model_name}: {parse_err}"
                last_status = 502
                continue
        else:
            err_msg = ""
            try:
                err_json = resp.json()
                err_msg = (err_json.get("error") or {}).get("message") or resp.text[:250]
            except Exception:
                err_msg = resp.text[:250]

            last_status = resp.status_code if resp.status_code in (400, 401, 403, 429) else 502
            last_error = f"Gemini ({model_name}) respondió HTTP {resp.status_code}: {err_msg}"

            if resp.status_code in (401, 403):
                # API key inválida o sin permisos: no tiene sentido seguir reintentando otros modelos
                return {
                    "success": False,
                    "code": "INVALID_API_KEY",
                    "status_code": 401,
                    "message": f"La API Key de Gemini fue rechazada ({resp.status_code}). Verificá que sea válida.",
                }
            if resp.status_code == 429 and idx == 0:
                time.sleep(0.8)
            continue

    if data_parsed is None:
        return {
            "success": False,
            "code": "AI_ERROR",
            "status_code": last_status,
            "message": last_error,
        }

    existing_cuit = normalize_cuit(supplier.get("cuit") or "")
    detected_cuit = normalize_cuit(data_parsed.get("cuit_detectado") or "") or existing_cuit

    # Filtro Normalizador Híbrido: evita categorías/subcategorías redundantes en corridas individuales o masivas
    norm_pair = category_normalizer.normalize_category_pair(
        data_parsed.get("categoria_sugerida"),
        data_parsed.get("subcategoria_sugerida"),
        existing_tree=categories_tree,
    )
    cat_sug, sub_sug, is_new_cat, is_new_sub = _match_against_tree(
        norm_pair["categoria"],
        norm_pair["subcategoria"],
        categories_tree,
    )

    confianza = str(data_parsed.get("confianza") or "media").strip().lower()
    if confianza not in ("alta", "media", "baja"):
        confianza = "media"
    if not used_search and confianza == "alta" and not existing_cuit:
        confianza = "media"

    cod_principal = re.sub(r"[^\dA-Za-z.-]", "", str(data_parsed.get("codigo_actividad_principal") or "")).strip()
    rubro_arca = re.sub(r"\s+", " ", str(data_parsed.get("rubro_principal_arca") or "")).strip()
    rubro_comercial = re.sub(r"\s+", " ", str(data_parsed.get("rubro_comercial") or "")).strip()
    justificacion = re.sub(r"\s+", " ", str(data_parsed.get("justificacion") or "")).strip()
    subrubros_arca = _sanitize_subrubros(data_parsed.get("subrubros_arca") or [])

    sugerencia = {
        "cuit_detectado": detected_cuit,
        "cuit_faltaba": bool(not existing_cuit and detected_cuit),
        "rubro_principal_arca": rubro_arca,
        "codigo_actividad_principal": cod_principal,
        "subrubros_arca": subrubros_arca,
        "rubro_comercial": rubro_comercial,
        "categoria_sugerida": cat_sug,
        "subcategoria_sugerida": sub_sug,
        "es_categoria_nueva": is_new_cat,
        "es_subcategoria_nueva": is_new_sub,
        "normalizado_desde": norm_pair.get("normalizado_desde", ""),
        "confianza": confianza,
        "justificacion": justificacion,
        "fuente_web": used_search,
        "fuentes": sources,
        "modelo": used_model,
        "analizado_en": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }

    return {
        "success": True,
        "proveedor": {
            "id": supplier["id"],
            "nombre": supplier["nombre"],
            "cuit": supplier.get("cuit") or "",
            "alias": supplier.get("alias") or "",
            "categoria": supplier.get("categoria") or "General",
            "subcategoria": supplier.get("subcategoria") or "",
            "sucursal": supplier.get("sucursal") or "",
        },
        "sugerencia": sugerencia,
        "categorias_tree": categories_tree,
    }


def apply_auto_categories(items):
    """
    Aplica uno o múltiples resultados aprobados por el usuario:
    - Crea automáticamente las categorías y subcategorías nuevas en categorias_gastos.
    - Actualiza cada proveedor en SQLite con su categoría, subcategoría, CUIT (si faltaba)
      y la ficha fiscal ARCA/AFIP dentro de proveedores.detalles['arca_clasificacion'].
    """
    if not isinstance(items, list) or len(items) == 0:
        return {
            "success": False,
            "message": "No se recibieron proveedores para aplicar.",
        }

    # Inventario inicial de categorías existentes (insensible a tildes/mayúsculas)
    tree_before = db_manager.get_categories_tree()
    existing_main_map = {}  # norm -> {id, nombre}
    existing_sub_map = {}   # (cat_norm, sub_norm) -> nombre
    for c in tree_before:
        c_nom = str(c.get("nombre") or "").strip()
        c_norm = _strip_accents_lower(c_nom)
        if c_norm:
            existing_main_map[c_norm] = {"id": c["id"], "nombre": c_nom}
            for s in (c.get("subcategorias") or []):
                s_nom = str(s.get("nombre") or "").strip()
                s_norm = _strip_accents_lower(s_nom)
                if s_norm:
                    existing_sub_map[(c_norm, s_norm)] = s_nom

    categorias_creadas = []
    subcategorias_creadas = []
    proveedores_actualizados = []
    errores = []

    palette = [
        "#2563eb", "#0891b2", "#059669", "#d97706", "#dc2626",
        "#7c3aed", "#db2777", "#4f46e5", "#0d9488", "#ea580c",
    ]

    for item in items:
        if not isinstance(item, dict):
            continue
        prov_id = item.get("id")
        if prov_id is None or not str(prov_id).strip().isdigit():
            errores.append({"id": prov_id, "error": "ID de proveedor inválido"})
            continue

        prov_id = int(str(prov_id).strip())
        raw_cat = re.sub(r"\s+", " ", str(item.get("categoria") or "")).strip()
        raw_sub = re.sub(r"\s+", " ", str(item.get("subcategoria") or "")).strip()
        raw_cuit = normalize_cuit(item.get("cuit") or "")
        arca_info = item.get("arca_info")

        if raw_cat and not db_manager.is_generic_category(raw_cat) and not item.get("skip_normalizer"):
            norm_res = category_normalizer.normalize_category_pair(raw_cat, raw_sub, existing_tree=tree_before)
            raw_cat = norm_res["categoria"]
            raw_sub = norm_res["subcategoria"]

        if not raw_cat:
            raw_cat = "General"

        # 1. Resolver o crear categoría principal
        if db_manager.is_generic_category(raw_cat):
            final_cat = "General"
            final_cat_id = None
            final_sub = ""
        else:
            c_norm = _strip_accents_lower(raw_cat)
            if c_norm in existing_main_map:
                final_cat = existing_main_map[c_norm]["nombre"]
                final_cat_id = existing_main_map[c_norm]["id"]
            else:
                color = palette[len(existing_main_map) % len(palette)]
                created_cat = db_manager.save_category(raw_cat, padre_id=None, icono="fa-tag", color=color)
                final_cat = created_cat["nombre"]
                final_cat_id = created_cat["id"]
                existing_main_map[c_norm] = {"id": final_cat_id, "nombre": final_cat}
                categorias_creadas.append(final_cat)

            # 2. Resolver o crear subcategoría
            if raw_sub and raw_sub.lower() not in ("ninguna", "sin subcategoria", "sin subcategoría", "-"):
                s_norm = _strip_accents_lower(raw_sub)
                if (c_norm, s_norm) in existing_sub_map:
                    final_sub = existing_sub_map[(c_norm, s_norm)]
                else:
                    created_sub = db_manager.save_category(
                        raw_sub,
                        padre_id=final_cat_id,
                        padre_nombre=final_cat,
                        icono="fa-tag",
                        color="#64748b",
                    )
                    final_sub = created_sub["nombre"]
                    existing_sub_map[(c_norm, s_norm)] = final_sub
                    subcategorias_creadas.append(f"{final_cat} > {final_sub}")
            else:
                final_sub = ""

        # 3. Preparar ficha ARCA para persistir dentro de proveedores.detalles
        detalles_merge = None
        if isinstance(arca_info, dict) and any(arca_info.get(k) for k in ("rubro_principal_arca", "codigo_actividad_principal", "rubro_comercial", "subrubros_arca")):
            detalles_merge = {
                "arca_clasificacion": {
                    "cuit_detectado": normalize_cuit(arca_info.get("cuit_detectado") or raw_cuit),
                    "codigo_actividad_principal": str(arca_info.get("codigo_actividad_principal") or "").strip(),
                    "rubro_principal_arca": str(arca_info.get("rubro_principal_arca") or "").strip(),
                    "subrubros_arca": _sanitize_subrubros(arca_info.get("subrubros_arca") or []),
                    "rubro_comercial": str(arca_info.get("rubro_comercial") or "").strip(),
                    "confianza": str(arca_info.get("confianza") or "media").strip().lower(),
                    "justificacion": str(arca_info.get("justificacion") or "").strip(),
                    "fuente_web": bool(arca_info.get("fuente_web", False)),
                    "fuentes": arca_info.get("fuentes") if isinstance(arca_info.get("fuentes"), list) else [],
                    "modelo": str(arca_info.get("modelo") or PRIMARY_MODEL).strip(),
                    "analizado_en": str(arca_info.get("analizado_en") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")).strip(),
                }
            }

        allow_reset = db_manager.is_generic_category(final_cat) and bool(item.get("allow_reset_categoria", False))

        updated = db_manager.update_supplier_meta(
            prov_id,
            categoria=final_cat,
            subcategoria=final_sub,
            allow_reset_categoria=allow_reset,
            cuit=raw_cuit or None,
            detalles_merge=detalles_merge,
        )
        if updated:
            proveedores_actualizados.append(updated)
        else:
            errores.append({"id": prov_id, "error": "Proveedor no encontrado"})

    return {
        "success": True,
        "aplicados": len(proveedores_actualizados),
        "categorias_creadas": categorias_creadas,
        "subcategorias_creadas": subcategorias_creadas,
        "proveedores_actualizados": proveedores_actualizados,
        "errores": errores,
        "categorias_tree": db_manager.get_categories_tree(),
    }
