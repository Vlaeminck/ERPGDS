/**
 * AutoCategoriaUI — Controlador compartido para Auto Categoría de Proveedores (ARCA / AFIP + IA)
 * Usado por Portal Stakeholders (stakeholders.html) y ERP Desktop (index.html).
 * Estética: Impeccable Light Theme (alto contraste, sin texto blanco sobre fondos claros).
 */
(function (global) {
    'use strict';

    const state = {
        hooks: {
            getSuppliers: () => [],
            getFilteredSuppliers: () => [],
            getCategoriesTree: () => [],
            onApplied: async () => {},
            showToast: (msg) => alert(msg),
        },
        mode: 'idle', // 'single' | 'batch_setup' | 'batch_run' | 'saved_info'
        categoriesTree: [],
        singleData: null,
        batchQueue: [],
        batchResults: [],
        batchRunning: false,
        batchAborted: false,
        batchDoneCount: 0,
        batchCurrentName: '',
        applying: false,
        lastSingleProvId: null,
    };

    function esc(str) {
        return String(str ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function stripAccentsLower(str) {
        return String(str || '')
            .trim()
            .toLowerCase()
            .normalize('NFD')
            .replace(/[\u0300-\u036f]/g, '');
    }

    function isGenericCat(cat) {
        const c = stripAccentsLower(cat);
        return !c || c === 'general' || c === 'sin categoria' || c === 'sin rubro' || c === 'otros' || c === 'ninguna';
    }

    function getTree() {
        const fromHook = state.hooks.getCategoriesTree ? state.hooks.getCategoriesTree() : [];
        if (Array.isArray(fromHook) && fromHook.length > 0) {
            state.categoriesTree = fromHook;
        }
        return state.categoriesTree || [];
    }

    function findExistingCategory(catName) {
        const norm = stripAccentsLower(catName);
        if (!norm || isGenericCat(catName)) return null;
        return getTree().find(c => stripAccentsLower(c.nombre) === norm) || null;
    }

    function findExistingSubcategory(catName, subName) {
        const subNorm = stripAccentsLower(subName);
        if (!subNorm) return null;
        const catObj = findExistingCategory(catName);
        if (!catObj || !Array.isArray(catObj.subcategorias)) return null;
        return catObj.subcategorias.find(s => stripAccentsLower(s.nombre) === subNorm) || null;
    }

    function getCategoryStatusBadge(catName) {
        const clean = String(catName || '').trim();
        if (!clean || isGenericCat(clean)) {
            return `<span class="ac-pill ac-pill-muted">Sin rubro</span>`;
        }
        if (findExistingCategory(clean)) {
            return `<span class="ac-pill ac-pill-existing"><i class="fa-solid fa-check"></i> Existente</span>`;
        }
        return `<span class="ac-pill ac-pill-new"><i class="fa-solid fa-sparkles"></i> Se creará nueva</span>`;
    }

    function getSubcategoryStatusBadge(catName, subName) {
        const cleanSub = String(subName || '').trim();
        if (!cleanSub) {
            return `<span class="ac-pill ac-pill-muted">Opcional</span>`;
        }
        if (findExistingSubcategory(catName, cleanSub)) {
            return `<span class="ac-pill ac-pill-existing"><i class="fa-solid fa-check"></i> Existente</span>`;
        }
        return `<span class="ac-pill ac-pill-new"><i class="fa-solid fa-sparkles"></i> Se creará nueva</span>`;
    }

    function getConfidenceBadge(conf) {
        const c = String(conf || '').toLowerCase();
        if (c === 'alta') {
            return `<span class="ac-conf ac-conf-alta"><i class="fa-solid fa-circle-check"></i> Alta</span>`;
        }
        if (c === 'media') {
            return `<span class="ac-conf ac-conf-media"><i class="fa-solid fa-circle-half-stroke"></i> Media</span>`;
        }
        if (c === 'error') {
            return `<span class="ac-conf ac-conf-error"><i class="fa-solid fa-triangle-exclamation"></i> Error</span>`;
        }
        return `<span class="ac-conf ac-conf-baja"><i class="fa-solid fa-circle-question"></i> Baja</span>`;
    }

    function buildCatDatalistOptions() {
        const seen = new Set();
        let html = '';
        getTree().forEach(c => {
            const nom = String(c.nombre || '').trim();
            const key = stripAccentsLower(nom);
            if (nom && key !== 'general' && !seen.has(key)) {
                seen.add(key);
                html += `<option value="${esc(nom)}"></option>`;
            }
        });
        return html;
    }

    function buildSubDatalistOptions(catName) {
        const catObj = findExistingCategory(catName);
        if (!catObj || !Array.isArray(catObj.subcategorias)) return '';
        const seen = new Set();
        let html = '';
        catObj.subcategorias.forEach(s => {
            const nom = String(s.nombre || '').trim();
            const key = stripAccentsLower(nom);
            if (nom && !seen.has(key)) {
                seen.add(key);
                html += `<option value="${esc(nom)}"></option>`;
            }
        });
        return html;
    }

    function injectStylesAndDom() {
        if (!document.getElementById('ac-shared-styles')) {
            const style = document.createElement('style');
            style.id = 'ac-shared-styles';
            style.textContent = `
                .ac-overlay {
                    display: none;
                    position: fixed;
                    inset: 0;
                    background: rgba(15, 23, 42, 0.56);
                    backdrop-filter: blur(5px);
                    z-index: 10050;
                    align-items: center;
                    justify-content: center;
                    padding: 1rem;
                    box-sizing: border-box;
                }
                .ac-overlay.ac-open { display: flex; }
                .ac-card {
                    width: 100%;
                    max-width: 780px;
                    max-height: 92vh;
                    display: flex;
                    flex-direction: column;
                    background: #ffffff;
                    color: #0f172a;
                    border: 1px solid #cbd5e1;
                    border-radius: 14px;
                    box-shadow: 0 24px 50px rgba(15, 23, 42, 0.22);
                    overflow: hidden;
                    font-family: inherit;
                }
                .ac-card.ac-card-wide { max-width: 1120px; }
                .ac-header {
                    display: flex;
                    align-items: center;
                    justify-content: space-between;
                    gap: 12px;
                    padding: 1.05rem 1.35rem;
                    background: linear-gradient(135deg, #f8fafc 0%, #eef2ff 100%);
                    border-bottom: 1px solid #e2e8f0;
                }
                .ac-header-title {
                    display: flex;
                    align-items: center;
                    gap: 10px;
                    min-width: 0;
                }
                .ac-icon-box {
                    width: 38px;
                    height: 38px;
                    border-radius: 10px;
                    background: linear-gradient(135deg, #4f46e5, #6366f1);
                    color: #ffffff;
                    display: flex;
                    align-items: center;
                    justify-content: center;
                    font-size: 1rem;
                    flex-shrink: 0;
                    box-shadow: 0 4px 10px rgba(79, 70, 229, 0.25);
                }
                .ac-title {
                    margin: 0;
                    font-size: 1.08rem;
                    font-weight: 800;
                    color: #0f172a;
                    line-height: 1.25;
                }
                .ac-subtitle {
                    margin: 2px 0 0;
                    font-size: 0.78rem;
                    color: #475569;
                    font-weight: 600;
                }
                .ac-close-btn {
                    background: #ffffff;
                    color: #475569;
                    border: 1px solid #cbd5e1;
                    border-radius: 8px;
                    width: 34px;
                    height: 34px;
                    display: inline-flex;
                    align-items: center;
                    justify-content: center;
                    cursor: pointer;
                    font-size: 1rem;
                    flex-shrink: 0;
                    transition: all 0.15s;
                }
                .ac-close-btn:hover { background: #f1f5f9; color: #0f172a; }
                .ac-body {
                    padding: 1.2rem 1.35rem;
                    overflow-y: auto;
                    flex: 1;
                    background: #ffffff;
                    color: #0f172a;
                }
                .ac-footer {
                    display: flex;
                    align-items: center;
                    justify-content: space-between;
                    flex-wrap: wrap;
                    gap: 10px;
                    padding: 0.9rem 1.35rem;
                    background: #f8fafc;
                    border-top: 1px solid #e2e8f0;
                }
                .ac-btn {
                    display: inline-flex;
                    align-items: center;
                    gap: 6px;
                    padding: 0.52rem 1rem;
                    border-radius: 8px;
                    font-weight: 700;
                    font-size: 0.84rem;
                    cursor: pointer;
                    border: 1px solid transparent;
                    transition: all 0.15s;
                    line-height: 1.2;
                }
                .ac-btn:disabled { opacity: 0.55; cursor: not-allowed; }
                .ac-btn-primary { background: #4f46e5; color: #ffffff; border-color: #4338ca; }
                .ac-btn-primary:hover:not(:disabled) { background: #4338ca; }
                .ac-btn-success { background: #059669; color: #ffffff; border-color: #047857; }
                .ac-btn-success:hover:not(:disabled) { background: #047857; }
                .ac-btn-secondary { background: #ffffff; color: #334155; border-color: #cbd5e1; }
                .ac-btn-secondary:hover:not(:disabled) { background: #f1f5f9; color: #0f172a; }
                .ac-btn-danger { background: #dc2626; color: #ffffff; border-color: #b91c1c; }
                .ac-btn-danger:hover:not(:disabled) { background: #b91c1c; }

                .btn-auto-cat-global {
                    display: inline-flex;
                    align-items: center;
                    gap: 6px;
                    padding: 0.48rem 0.9rem;
                    border-radius: 8px;
                    background: linear-gradient(135deg, #4f46e5, #6366f1);
                    color: #ffffff !important;
                    border: 1px solid #4338ca;
                    font-weight: 700;
                    font-size: 0.83rem;
                    cursor: pointer;
                    box-shadow: 0 2px 6px rgba(79, 70, 229, 0.22);
                    transition: transform 0.12s, box-shadow 0.15s, filter 0.15s;
                    white-space: nowrap;
                }
                .btn-auto-cat-global:hover {
                    filter: brightness(1.06);
                    box-shadow: 0 4px 12px rgba(79, 70, 229, 0.3);
                    transform: translateY(-1px);
                }
                .btn-auto-cat-row {
                    display: inline-flex;
                    align-items: center;
                    gap: 4px;
                    padding: 5px 9px;
                    border-radius: 6px;
                    background: #eef2ff;
                    color: #4338ca !important;
                    border: 1px solid #c7d2fe;
                    font-weight: 700;
                    font-size: 0.78rem;
                    cursor: pointer;
                    transition: all 0.15s;
                    white-space: nowrap;
                }
                .btn-auto-cat-row:hover {
                    background: #4f46e5;
                    color: #ffffff !important;
                    border-color: #4338ca;
                }
                .ac-clae-chip {
                    display: inline-flex;
                    align-items: center;
                    gap: 4px;
                    margin-top: 3px;
                    padding: 1px 6px;
                    border-radius: 5px;
                    background: #eef2ff;
                    color: #3730a3;
                    border: 1px solid #c7d2fe;
                    font-size: 0.69rem;
                    font-weight: 700;
                    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
                    cursor: pointer;
                }
                .ac-clae-chip:hover { background: #e0e7ff; }

                .ac-section-box {
                    background: #f8fafc;
                    border: 1px solid #e2e8f0;
                    border-radius: 10px;
                    padding: 0.95rem 1.05rem;
                    margin-bottom: 1rem;
                }
                .ac-section-label {
                    font-size: 0.73rem;
                    font-weight: 800;
                    text-transform: uppercase;
                    letter-spacing: 0.04em;
                    color: #475569;
                    margin-bottom: 6px;
                    display: flex;
                    align-items: center;
                    gap: 6px;
                }
                .ac-clae-badge {
                    display: inline-block;
                    padding: 2px 8px;
                    border-radius: 6px;
                    background: #e0e7ff;
                    color: #3730a3;
                    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
                    font-weight: 800;
                    font-size: 0.78rem;
                }
                .ac-subrubro-list {
                    display: flex;
                    flex-wrap: wrap;
                    gap: 6px;
                    margin-top: 6px;
                }
                .ac-subrubro-item {
                    background: #ffffff;
                    border: 1px solid #cbd5e1;
                    border-radius: 6px;
                    padding: 3px 8px;
                    font-size: 0.77rem;
                    color: #1e293b;
                    font-weight: 600;
                }
                .ac-subrubro-item code {
                    color: #4338ca;
                    font-weight: 800;
                    margin-right: 4px;
                }
                .ac-pill {
                    display: inline-flex;
                    align-items: center;
                    gap: 4px;
                    padding: 2px 7px;
                    border-radius: 999px;
                    font-size: 0.71rem;
                    font-weight: 700;
                    white-space: nowrap;
                }
                .ac-pill-new { background: #f3e8ff; color: #6d28d9; border: 1px solid #d8b4fe; }
                .ac-pill-existing { background: #ecfdf5; color: #047857; border: 1px solid #a7f3d0; }
                .ac-pill-muted { background: #f1f5f9; color: #64748b; border: 1px solid #cbd5e1; }
                .ac-pill-web { background: #eff6ff; color: #1d4ed8; border: 1px solid #bfdbfe; }

                .ac-conf {
                    display: inline-flex;
                    align-items: center;
                    gap: 4px;
                    padding: 2px 8px;
                    border-radius: 999px;
                    font-size: 0.73rem;
                    font-weight: 800;
                    white-space: nowrap;
                }
                .ac-conf-alta { background: #dcfce7; color: #166534; border: 1px solid #86efac; }
                .ac-conf-media { background: #fef3c7; color: #92400e; border: 1px solid #fcd34d; }
                .ac-conf-baja { background: #f1f5f9; color: #475569; border: 1px solid #cbd5e1; }
                .ac-conf-error { background: #fee2e2; color: #b91c1c; border: 1px solid #fca5a5; }

                .ac-edit-grid {
                    display: grid;
                    grid-template-columns: 1fr 1fr;
                    gap: 12px;
                }
                @media (max-width: 640px) {
                    .ac-edit-grid { grid-template-columns: 1fr; }
                }
                .ac-input {
                    width: 100%;
                    box-sizing: border-box;
                    padding: 0.5rem 0.7rem;
                    border-radius: 8px;
                    border: 1.5px solid #cbd5e1;
                    background: #ffffff;
                    color: #0f172a;
                    font-weight: 700;
                    font-size: 0.88rem;
                }
                .ac-input:focus {
                    outline: none;
                    border-color: #4f46e5;
                    box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.14);
                }
                .ac-input-sm {
                    padding: 0.34rem 0.5rem;
                    font-size: 0.8rem;
                    border-radius: 6px;
                    border: 1px solid #cbd5e1;
                    width: 100%;
                    box-sizing: border-box;
                    color: #0f172a;
                    background: #ffffff;
                    font-weight: 700;
                }
                .ac-input-sm:focus { outline: none; border-color: #4f46e5; }

                .ac-progress-track {
                    width: 100%;
                    height: 10px;
                    background: #e2e8f0;
                    border-radius: 999px;
                    overflow: hidden;
                }
                .ac-progress-fill {
                    height: 100%;
                    background: linear-gradient(90deg, #4f46e5, #06b6d4);
                    transition: width 0.25s ease;
                }
                .ac-batch-table-wrap {
                    max-height: 440px;
                    overflow: auto;
                    border: 1px solid #e2e8f0;
                    border-radius: 10px;
                }
                .ac-batch-table {
                    width: 100%;
                    border-collapse: collapse;
                    font-size: 0.81rem;
                    color: #0f172a;
                }
                .ac-batch-table th {
                    position: sticky;
                    top: 0;
                    background: #f8fafc;
                    color: #334155;
                    font-weight: 800;
                    text-align: left;
                    padding: 0.6rem 0.65rem;
                    border-bottom: 1px solid #cbd5e1;
                    z-index: 2;
                    white-space: nowrap;
                }
                .ac-batch-table td {
                    padding: 0.6rem 0.65rem;
                    border-bottom: 1px solid #f1f5f9;
                    vertical-align: top;
                    background: #ffffff;
                }
                .ac-batch-table tr.ac-row-error td { background: #fef2f2; }
                .ac-scope-card {
                    display: flex;
                    align-items: center;
                    justify-content: space-between;
                    gap: 10px;
                    padding: 0.7rem 0.9rem;
                    border: 1.5px solid #cbd5e1;
                    border-radius: 10px;
                    background: #ffffff;
                    cursor: pointer;
                    transition: border-color 0.15s, background 0.15s;
                }
                .ac-scope-card:hover { border-color: #818cf8; background: #f8fafc; }
                .ac-scope-card input[type="radio"] { accent-color: #4f46e5; width: 16px; height: 16px; }
                .ac-loading-box {
                    text-align: center;
                    padding: 2.5rem 1.2rem;
                    color: #334155;
                }
                .ac-spinner-lg {
                    font-size: 2rem;
                    color: #4f46e5;
                    margin-bottom: 0.85rem;
                }
            `;
            document.head.appendChild(style);
        }

        if (document.body && !document.getElementById('modal-auto-categoria')) {
            const overlay = document.createElement('div');
            overlay.id = 'modal-auto-categoria';
            overlay.className = 'ac-overlay';
            overlay.addEventListener('click', (e) => {
                if (e.target === overlay && !state.batchRunning && !state.applying) {
                    closeModal();
                }
            });
            overlay.innerHTML = `
                <div id="ac-modal-card" class="ac-card" role="dialog" aria-modal="true" aria-labelledby="ac-modal-title">
                    <div class="ac-header">
                        <div class="ac-header-title">
                            <div class="ac-icon-box"><i class="fa-solid fa-wand-magic-sparkles"></i></div>
                            <div style="min-width: 0;">
                                <h3 id="ac-modal-title" class="ac-title">Auto Categoría de Proveedores</h3>
                                <p id="ac-modal-subtitle" class="ac-subtitle">Investigación ARCA / AFIP (CLAE) y rubro comercial con Gemini 4 Hydrogen</p>
                            </div>
                        </div>
                        <button type="button" class="ac-close-btn" id="ac-btn-close" title="Cerrar">
                            <i class="fa-solid fa-xmark"></i>
                        </button>
                    </div>
                    <div id="ac-modal-body" class="ac-body"></div>
                    <div id="ac-modal-footer" class="ac-footer"></div>
                </div>
                <datalist id="ac-cat-datalist"></datalist>
                <datalist id="ac-subcat-datalist"></datalist>
            `;
            document.body.appendChild(overlay);
            const btnClose = document.getElementById('ac-btn-close');
            if (btnClose) {
                btnClose.addEventListener('click', () => {
                    if (state.batchRunning) {
                        state.batchAborted = true;
                    }
                    closeModal();
                });
            }
        }
    }

    function openModal(wide = false) {
        injectStylesAndDom();
        const overlay = document.getElementById('modal-auto-categoria');
        const card = document.getElementById('ac-modal-card');
        if (card) card.classList.toggle('ac-card-wide', Boolean(wide));
        if (overlay) overlay.classList.add('ac-open');
    }

    function closeModal() {
        state.batchAborted = true;
        state.batchRunning = false;
        const overlay = document.getElementById('modal-auto-categoria');
        if (overlay) overlay.classList.remove('ac-open');
    }

    function setHeader(title, subtitle) {
        const t = document.getElementById('ac-modal-title');
        const s = document.getElementById('ac-modal-subtitle');
        if (t) t.textContent = title;
        if (s) s.textContent = subtitle;
    }

    function renderMissingKeyPrompt(retryFn) {
        const body = document.getElementById('ac-modal-body');
        const footer = document.getElementById('ac-modal-footer');
        setHeader('Configurar API Key de Gemini', 'Necesaria para consultar ARCA / AFIP y clasificar proveedores con Gemini 4 Hydrogen');
        body.innerHTML = `
            <div style="background: #fffbeb; border: 1px solid #fcd34d; border-radius: 10px; padding: 1rem; margin-bottom: 1rem; color: #78350f; font-size: 0.85rem; line-height: 1.5; font-weight: 600;">
                <i class="fa-solid fa-key" style="color: #d97706;"></i>
                No se encontró una <strong>API Key de Gemini</strong> activa en este entorno.
                Podés configurarla mediante la variable de entorno <code>GEMINI_API_KEY</code> (en Railway) o guardarla ahora mismo en la base de datos SQLite local/cloud:
            </div>
            <div style="margin-bottom: 0.5rem;">
                <label style="display: block; font-size: 0.82rem; font-weight: 800; color: #0f172a; margin-bottom: 6px;">API Key de Google Gemini:</label>
                <input type="password" id="ac-apikey-input" class="ac-input" placeholder="AIzaSy..." autocomplete="off">
            </div>
            <div id="ac-apikey-error" style="display: none; color: #b91c1c; font-size: 0.8rem; font-weight: 700; margin-top: 6px;"></div>
        `;
        footer.innerHTML = `
            <span style="font-size: 0.76rem; color: #64748b; font-weight: 600;">Se guarda en <code>configuraciones.gemini_api_key</code></span>
            <div style="display: flex; gap: 8px;">
                <button type="button" class="ac-btn ac-btn-secondary" id="ac-apikey-cancel">Cancelar</button>
                <button type="button" class="ac-btn ac-btn-primary" id="ac-apikey-save"><i class="fa-solid fa-floppy-disk"></i> Guardar y Continuar</button>
            </div>
        `;
        document.getElementById('ac-apikey-cancel').onclick = closeModal;
        document.getElementById('ac-apikey-save').onclick = async () => {
            const inp = document.getElementById('ac-apikey-input');
            const errEl = document.getElementById('ac-apikey-error');
            const btn = document.getElementById('ac-apikey-save');
            const key = (inp?.value || '').trim();
            if (key.length < 15) {
                errEl.textContent = 'Ingresá una API Key válida de Google AI Studio.';
                errEl.style.display = 'block';
                return;
            }
            btn.disabled = true;
            btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Guardando...`;
            try {
                const res = await fetch('/api/settings/api_key', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ api_key: key }),
                });
                const data = await res.json();
                if (!res.ok || !data.success) {
                    throw new Error(data.message || 'No se pudo guardar la API Key');
                }
                state.hooks.showToast('API Key guardada correctamente', 'success');
                if (typeof retryFn === 'function') retryFn();
            } catch (err) {
                errEl.textContent = err.message || 'Error al guardar API Key';
                errEl.style.display = 'block';
                btn.disabled = false;
                btn.innerHTML = `<i class="fa-solid fa-floppy-disk"></i> Guardar y Continuar`;
            }
        };
    }

    // =====================================================
    // MODO 1: ANÁLISIS INDIVIDUAL + VISTA PREVIA EDITABLE
    // =====================================================
    async function openSingle(provId) {
        const pid = Number(provId);
        state.mode = 'single';
        state.lastSingleProvId = pid;
        state.singleData = null;

        const sup = (state.hooks.getSuppliers() || []).find(s => Number(s.id) === pid);
        const supName = sup ? (sup.nombre || sup.name || `Proveedor #${pid}`) : `Proveedor #${pid}`;

        openModal(false);
        setHeader('Auto Categoría — Vista Previa ARCA / AFIP', supName);

        const body = document.getElementById('ac-modal-body');
        const footer = document.getElementById('ac-modal-footer');

        body.innerHTML = `
            <div class="ac-loading-box">
                <div class="ac-spinner-lg"><i class="fa-solid fa-spinner fa-spin"></i></div>
                <div style="font-weight: 800; font-size: 1rem; color: #0f172a; margin-bottom: 4px;">
                    Investigando a "${esc(supName)}"...
                </div>
                <div style="font-size: 0.83rem; color: #475569; max-width: 480px; margin: 0 auto; line-height: 1.5;">
                    Consultando CUIT, código de actividad ARCA / AFIP (CLAE), subrubros registrados y clasificación comercial en el mercado con <strong>Gemini 4 Hydrogen</strong>.
                </div>
            </div>
        `;
        footer.innerHTML = `
            <span style="font-size: 0.76rem; color: #64748b; font-weight: 600;"><i class="fa-solid fa-shield-halved"></i> No se guardará nada hasta que confirmes</span>
            <button type="button" class="ac-btn ac-btn-secondary" id="ac-single-cancel-loading">Cancelar</button>
        `;
        document.getElementById('ac-single-cancel-loading').onclick = closeModal;

        try {
            const res = await fetch(`/api/proveedores/${pid}/auto_categoria`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
            });
            const data = await res.json();

            if (state.mode !== 'single' || state.lastSingleProvId !== pid) return;

            if (!res.ok || !data.success) {
                if (data.code === 'MISSING_API_KEY') {
                    renderMissingKeyPrompt(() => openSingle(pid));
                    return;
                }
                renderSingleError(supName, data.message || `Error HTTP ${res.status}`, pid);
                return;
            }

            if (Array.isArray(data.categorias_tree)) {
                state.categoriesTree = data.categorias_tree;
            }
            state.singleData = data;
            renderSinglePreview(data);
        } catch (err) {
            if (state.mode !== 'single' || state.lastSingleProvId !== pid) return;
            renderSingleError(supName, err.message || 'Error de conexión al servidor', pid);
        }
    }

    function renderSingleError(supName, message, provId) {
        const body = document.getElementById('ac-modal-body');
        const footer = document.getElementById('ac-modal-footer');
        body.innerHTML = `
            <div style="background: #fef2f2; border: 1px solid #fecaca; border-radius: 10px; padding: 1.1rem; color: #991b1b;">
                <div style="font-weight: 800; font-size: 0.94rem; margin-bottom: 6px;">
                    <i class="fa-solid fa-circle-exclamation"></i> No se pudo completar el análisis para ${esc(supName)}
                </div>
                <div style="font-size: 0.84rem; font-weight: 600; line-height: 1.45;">${esc(message)}</div>
            </div>
        `;
        footer.innerHTML = `
            <span></span>
            <div style="display: flex; gap: 8px;">
                <button type="button" class="ac-btn ac-btn-secondary" id="ac-err-close">Cerrar</button>
                <button type="button" class="ac-btn ac-btn-primary" id="ac-err-retry"><i class="fa-solid fa-rotate-right"></i> Reintentar</button>
            </div>
        `;
        document.getElementById('ac-err-close').onclick = closeModal;
        document.getElementById('ac-err-retry').onclick = () => openSingle(provId);
    }

    function renderSinglePreview(data) {
        const prov = data.proveedor || {};
        const sug = data.sugerencia || {};
        const body = document.getElementById('ac-modal-body');
        const footer = document.getElementById('ac-modal-footer');

        const catDatalist = document.getElementById('ac-cat-datalist');
        const subDatalist = document.getElementById('ac-subcat-datalist');
        if (catDatalist) catDatalist.innerHTML = buildCatDatalistOptions();
        if (subDatalist) subDatalist.innerHTML = buildSubDatalistOptions(sug.categoria_sugerida);

        const subrubros = Array.isArray(sug.subrubros_arca) ? sug.subrubros_arca : [];
        const fuentes = Array.isArray(sug.fuentes) ? sug.fuentes : [];

        setHeader(
            'Auto Categoría — Revisión Editable',
            `${prov.nombre || ''}${prov.alias ? ` (${prov.alias})` : ''}`
        );

        body.innerHTML = `
            <!-- Ficha de Identificación & Confianza -->
            <div style="display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 0.95rem; padding-bottom: 0.75rem; border-bottom: 1px solid #e2e8f0;">
                <div style="display: flex; flex-wrap: wrap; align-items: center; gap: 8px;">
                    <span style="font-weight: 800; color: #0f172a; font-size: 0.95rem;">${esc(prov.nombre)}</span>
                    ${sug.cuit_detectado ? `<span class="ac-clae-badge">CUIT ${esc(sug.cuit_detectado)}</span>` : `<span class="ac-pill ac-pill-muted">CUIT no identificado</span>`}
                    ${sug.cuit_faltaba ? `<span class="ac-pill ac-pill-new"><i class="fa-solid fa-plus"></i> Completará CUIT</span>` : ''}
                </div>
                <div style="display: flex; flex-wrap: wrap; align-items: center; gap: 6px;">
                    ${getConfidenceBadge(sug.confianza)}
                    ${sug.fuente_web
                        ? `<span class="ac-pill ac-pill-web"><i class="fa-solid fa-globe"></i> Verificado Web</span>`
                        : `<span class="ac-pill ac-pill-muted"><i class="fa-solid fa-brain"></i> Inferencia IA</span>`
                    }
                    <span class="ac-pill ac-pill-muted" style="font-family: monospace;">${esc(sug.modelo || 'gemini-4-hydrogen')}</span>
                </div>
            </div>

            <!-- Ficha ARCA / AFIP -->
            <div class="ac-section-box">
                <div class="ac-section-label"><i class="fa-solid fa-landmark" style="color: #4f46e5;"></i> Actividad Registrada ante ARCA / AFIP</div>
                <div style="display: flex; flex-wrap: wrap; align-items: baseline; gap: 8px; margin-bottom: 6px;">
                    ${sug.codigo_actividad_principal
                        ? `<span class="ac-clae-badge">CLAE ${esc(sug.codigo_actividad_principal)}</span>`
                        : `<span class="ac-pill ac-pill-muted">Sin código CLAE</span>`
                    }
                    <span style="font-weight: 700; font-size: 0.9rem; color: #0f172a;">
                        ${esc(sug.rubro_principal_arca || 'No se encontró actividad principal pública registrada')}
                    </span>
                </div>
                ${subrubros.length > 0 ? `
                    <div style="margin-top: 8px;">
                        <div style="font-size: 0.74rem; font-weight: 700; color: #475569; margin-bottom: 4px;">Subrubros / Actividades Secundarias ARCA:</div>
                        <div class="ac-subrubro-list">
                            ${subrubros.map(sr => `
                                <span class="ac-subrubro-item">
                                    ${sr.codigo ? `<code>${esc(sr.codigo)}</code>` : ''}${esc(sr.descripcion)}
                                </span>
                            `).join('')}
                        </div>
                    </div>
                ` : ''}
            </div>

            <!-- Rubro Comercial -->
            <div class="ac-section-box" style="background: #f0f9ff; border-color: #bae6fd;">
                <div class="ac-section-label" style="color: #0369a1;"><i class="fa-solid fa-store"></i> Rubro Comercial en el Mercado</div>
                <div style="font-size: 0.88rem; font-weight: 700; color: #0f172a; line-height: 1.45;">
                    ${esc(sug.rubro_comercial || 'Sin clasificación comercial adicional')}
                </div>
                ${sug.justificacion ? `
                    <div style="font-size: 0.79rem; color: #334155; font-weight: 600; margin-top: 6px; padding-top: 6px; border-top: 1px dashed #7dd3fc;">
                        <i class="fa-solid fa-lightbulb" style="color: #0284c7;"></i> ${esc(sug.justificacion)}
                    </div>
                ` : ''}
                ${fuentes.length > 0 ? `
                    <div style="display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; align-items: center;">
                        <span style="font-size: 0.72rem; font-weight: 700; color: #0369a1;">Fuentes:</span>
                        ${fuentes.map(f => f.url
                            ? `<a href="${esc(f.url)}" target="_blank" rel="noopener noreferrer" style="font-size: 0.72rem; font-weight: 700; color: #1d4ed8; background: #ffffff; border: 1px solid #bfdbfe; padding: 1px 7px; border-radius: 999px; text-decoration: none;">${esc(f.titulo.slice(0, 38))} <i class="fa-solid fa-arrow-up-right-from-square" style="font-size: 0.62rem;"></i></a>`
                            : `<span class="ac-pill ac-pill-muted">${esc(f.titulo)}</span>`
                        ).join('')}
                    </div>
                ` : ''}
            </div>

            <!-- Formulario Editable -->
            <div style="background: #ffffff; border: 1.5px solid #c7d2fe; border-radius: 10px; padding: 1rem;">
                <div class="ac-section-label" style="color: #4338ca; margin-bottom: 10px; justify-content: space-between; flex-wrap: wrap;">
                    <span><i class="fa-solid fa-pen-to-square"></i> Clasificación a Aplicar en el ERP (Podés editarla libremente antes de guardar)</span>
                    ${sug.normalizado_desde ? `<span class="ac-pill" style="background: #ecfeff; color: #0e7490; border: 1px solid #a5f3fc; text-transform: none; letter-spacing: 0;" title="El Filtro Normalizador unificó una categoría redundante"><i class="fa-solid fa-filter"></i> Normalizado: ${esc(sug.normalizado_desde)}</span>` : ''}
                </div>
                <div class="ac-edit-grid">
                    <div>
                        <div style="display: flex; align-items: center; justify-content: space-between; gap: 6px; margin-bottom: 5px;">
                            <label for="ac-single-cat" style="font-size: 0.82rem; font-weight: 800; color: #0f172a;">Categoría (Rubro)</label>
                            <span id="ac-single-cat-badge">${getCategoryStatusBadge(sug.categoria_sugerida)}</span>
                        </div>
                        <input type="text" id="ac-single-cat" class="ac-input" list="ac-cat-datalist" value="${esc(sug.categoria_sugerida || '')}" placeholder="Ej: Carnes, Seguridad, Logística...">
                    </div>
                    <div>
                        <div style="display: flex; align-items: center; justify-content: space-between; gap: 6px; margin-bottom: 5px;">
                            <label for="ac-single-subcat" style="font-size: 0.82rem; font-weight: 800; color: #0f172a;">Subcategoría</label>
                            <span id="ac-single-subcat-badge">${getSubcategoryStatusBadge(sug.categoria_sugerida, sug.subcategoria_sugerida)}</span>
                        </div>
                        <input type="text" id="ac-single-subcat" class="ac-input" list="ac-subcat-datalist" value="${esc(sug.subcategoria_sugerida || '')}" placeholder="Ej: Vacuno, Monitoreo Alarmas...">
                    </div>
                </div>
                <div style="margin-top: 8px; font-size: 0.76rem; color: #475569; font-weight: 600;">
                    Categoría actual: <strong>${esc(prov.categoria || 'General')}${prov.subcategoria ? ' › ' + esc(prov.subcategoria) : ''}</strong>.
                    Si la categoría o subcategoría no existe todavía, se creará automáticamente en el Gestor de Rubros y se sincronizará con Firebase.
                </div>
            </div>
        `;

        footer.innerHTML = `
            <button type="button" class="ac-btn ac-btn-secondary" id="ac-single-reanalyze">
                <i class="fa-solid fa-rotate-right"></i> Volver a consultar
            </button>
            <div style="display: flex; gap: 8px;">
                <button type="button" class="ac-btn ac-btn-secondary" id="ac-single-cancel">Cancelar</button>
                <button type="button" class="ac-btn ac-btn-success" id="ac-single-apply">
                    <i class="fa-solid fa-check"></i> Aplicar y Guardar
                </button>
            </div>
        `;

        const catInput = document.getElementById('ac-single-cat');
        const subInput = document.getElementById('ac-single-subcat');
        const catBadge = document.getElementById('ac-single-cat-badge');
        const subBadge = document.getElementById('ac-single-subcat-badge');

        const refreshBadges = () => {
            const cVal = catInput.value.trim();
            const sVal = subInput.value.trim();
            catBadge.innerHTML = getCategoryStatusBadge(cVal);
            subBadge.innerHTML = getSubcategoryStatusBadge(cVal, sVal);
            if (subDatalist) subDatalist.innerHTML = buildSubDatalistOptions(cVal);
        };

        catInput.addEventListener('input', refreshBadges);
        subInput.addEventListener('input', refreshBadges);

        document.getElementById('ac-single-cancel').onclick = closeModal;
        document.getElementById('ac-single-reanalyze').onclick = () => openSingle(prov.id);
        document.getElementById('ac-single-apply').onclick = async () => {
            const finalCat = catInput.value.trim();
            const finalSub = subInput.value.trim();
            if (!finalCat) {
                state.hooks.showToast('Ingresá una Categoría antes de guardar', 'error');
                catInput.focus();
                return;
            }
            await applyApprovedItems([{
                id: prov.id,
                categoria: finalCat,
                subcategoria: finalSub,
                cuit: sug.cuit_detectado || '',
                arca_info: sug,
            }], document.getElementById('ac-single-apply'));
        };
    }

    // =====================================================
    // MODO 2: VISOR DE FICHA ARCA GUARDADA
    // =====================================================
    function openSavedInfo(provId) {
        const pid = Number(provId);
        const sup = (state.hooks.getSuppliers() || []).find(s => Number(s.id) === pid);
        if (!sup || !sup.arca_info) {
            openSingle(pid);
            return;
        }
        state.mode = 'saved_info';
        openModal(false);
        const info = sup.arca_info;
        const subrubros = Array.isArray(info.subrubros_arca) ? info.subrubros_arca : [];
        const fuentes = Array.isArray(info.fuentes) ? info.fuentes : [];

        setHeader('Ficha ARCA / AFIP Guardada', `${sup.nombre || sup.name || ''}`);
        const body = document.getElementById('ac-modal-body');
        const footer = document.getElementById('ac-modal-footer');

        body.innerHTML = `
            <div style="display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 1rem;">
                <div style="display: flex; flex-wrap: wrap; gap: 6px; align-items: center;">
                    <span class="ac-clae-badge">CUIT ${esc(sup.cuit || info.cuit_detectado || '-')}</span>
                    <span class="ac-pill ac-pill-existing">${esc(sup.categoria || 'General')}${sup.subcategoria ? ' › ' + esc(sup.subcategoria) : ''}</span>
                </div>
                <div style="display: flex; gap: 6px; align-items: center;">
                    ${getConfidenceBadge(info.confianza)}
                    ${info.analizado_en ? `<span class="ac-pill ac-pill-muted">Analizado: ${esc(info.analizado_en)}</span>` : ''}
                </div>
            </div>
            <div class="ac-section-box">
                <div class="ac-section-label"><i class="fa-solid fa-landmark" style="color: #4f46e5;"></i> Actividad Principal ARCA / AFIP</div>
                <div style="display: flex; flex-wrap: wrap; align-items: baseline; gap: 8px;">
                    ${info.codigo_actividad_principal ? `<span class="ac-clae-badge">CLAE ${esc(info.codigo_actividad_principal)}</span>` : ''}
                    <span style="font-weight: 700; color: #0f172a;">${esc(info.rubro_principal_arca || '-')}</span>
                </div>
                ${subrubros.length > 0 ? `
                    <div class="ac-subrubro-list" style="margin-top: 8px;">
                        ${subrubros.map(sr => `<span class="ac-subrubro-item">${sr.codigo ? `<code>${esc(sr.codigo)}</code>` : ''}${esc(sr.descripcion)}</span>`).join('')}
                    </div>
                ` : ''}
            </div>
            <div class="ac-section-box" style="background: #f0f9ff; border-color: #bae6fd;">
                <div class="ac-section-label" style="color: #0369a1;"><i class="fa-solid fa-store"></i> Rubro Comercial en el Mercado</div>
                <div style="font-size: 0.88rem; font-weight: 700; color: #0f172a; line-height: 1.45;">${esc(info.rubro_comercial || '-')}</div>
                ${info.justificacion ? `<div style="font-size: 0.79rem; color: #334155; font-weight: 600; margin-top: 6px;">${esc(info.justificacion)}</div>` : ''}
                ${fuentes.length > 0 ? `
                    <div style="display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px;">
                        ${fuentes.map(f => f.url ? `<a href="${esc(f.url)}" target="_blank" rel="noopener noreferrer" style="font-size: 0.72rem; font-weight: 700; color: #1d4ed8; background: #ffffff; border: 1px solid #bfdbfe; padding: 1px 7px; border-radius: 999px; text-decoration: none;">${esc(String(f.titulo || f.url).slice(0, 38))}</a>` : '').join('')}
                    </div>
                ` : ''}
            </div>
        `;

        footer.innerHTML = `
            <span style="font-size: 0.75rem; color: #64748b; font-weight: 600;">Modelo: ${esc(info.modelo || 'gemini-4-hydrogen')}</span>
            <div style="display: flex; gap: 8px;">
                <button type="button" class="ac-btn ac-btn-secondary" id="ac-saved-close">Cerrar</button>
                <button type="button" class="ac-btn ac-btn-primary" id="ac-saved-rerun"><i class="fa-solid fa-wand-magic-sparkles"></i> Re-analizar con IA</button>
            </div>
        `;
        document.getElementById('ac-saved-close').onclick = closeModal;
        document.getElementById('ac-saved-rerun').onclick = () => openSingle(pid);
    }

    // =====================================================
    // MODO 3: PROCESAMIENTO EN LOTE CON VISTA PREVIA EDITABLE
    // =====================================================
    async function openBatch() {
        state.mode = 'batch_setup';
        state.batchRunning = false;
        state.batchAborted = false;
        state.batchResults = [];

        openModal(false);
        setHeader('Auto Categoría en Lote (ARCA / AFIP + IA)', 'Seleccioná el alcance y la cantidad de proveedores a investigar');

        const body = document.getElementById('ac-modal-body');
        const footer = document.getElementById('ac-modal-footer');
        body.innerHTML = `
            <div class="ac-loading-box">
                <div class="ac-spinner-lg"><i class="fa-solid fa-spinner fa-spin"></i></div>
                <div style="font-weight: 700; color: #334155;">Verificando estado de Gemini API...</div>
            </div>
        `;
        footer.innerHTML = `<span></span><button type="button" class="ac-btn ac-btn-secondary" id="ac-setup-cancel-init">Cancelar</button>`;
        document.getElementById('ac-setup-cancel-init').onclick = closeModal;

        try {
            const stRes = await fetch('/api/proveedores/auto_categoria/status');
            const st = await stRes.json();
            if (!st.configured) {
                renderMissingKeyPrompt(() => openBatch());
                return;
            }
            renderBatchSetup(st);
        } catch (err) {
            body.innerHTML = `<div style="color: #b91c1c; font-weight: 700; padding: 1rem;">Error verificando estado de IA: ${esc(err.message)}</div>`;
        }
    }

    function getBatchCandidatesByScope(scope) {
        const all = state.hooks.getSuppliers() || [];
        const filtered = (state.hooks.getFilteredSuppliers ? state.hooks.getFilteredSuppliers() : all) || all;
        if (scope === 'sin_categoria') {
            return all.filter(p => isGenericCat(p.categoria));
        }
        if (scope === 'sin_subcategoria') {
            return all.filter(p => !String(p.subcategoria || '').trim());
        }
        if (scope === 'filtrados') {
            return filtered;
        }
        return all;
    }

    function renderBatchSetup(statusInfo) {
        const body = document.getElementById('ac-modal-body');
        const footer = document.getElementById('ac-modal-footer');

        const countSinCat = getBatchCandidatesByScope('sin_categoria').length;
        const countSinSub = getBatchCandidatesByScope('sin_subcategoria').length;
        const countFilt = getBatchCandidatesByScope('filtrados').length;
        const countAll = getBatchCandidatesByScope('todos').length;

        const defaultScope = countSinCat > 0 ? 'sin_categoria' : (countSinSub > 0 ? 'sin_subcategoria' : 'filtrados');

        body.innerHTML = `
            <div style="background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 10px; padding: 0.85rem 1rem; margin-bottom: 1rem; font-size: 0.82rem; color: #1e3a8a; font-weight: 600; line-height: 1.5;">
                <i class="fa-solid fa-circle-info" style="color: #2563eb;"></i>
                Cada proveedor será investigado con <strong>${esc(statusInfo.model || 'gemini-4-hydrogen')} + Búsqueda Web</strong> para identificar su <strong>CUIT, código de actividad ARCA/AFIP (CLAE), subrubros y rubro comercial</strong>.
                Verás todos los resultados en una <strong>tabla de vista previa editable</strong> antes de guardar.
            </div>

            <div style="margin-bottom: 1rem;">
                <div class="ac-section-label"><i class="fa-solid fa-filter"></i> 1. ¿Qué proveedores querés analizar?</div>
                <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px;">
                    <label class="ac-scope-card">
                        <span style="display: flex; align-items: center; gap: 8px; font-weight: 700; font-size: 0.84rem; color: #0f172a;">
                            <input type="radio" name="ac-scope" value="sin_categoria" ${defaultScope === 'sin_categoria' ? 'checked' : ''}>
                            Solo sin categoría (General)
                        </span>
                        <span class="ac-clae-badge">${countSinCat}</span>
                    </label>
                    <label class="ac-scope-card">
                        <span style="display: flex; align-items: center; gap: 8px; font-weight: 700; font-size: 0.84rem; color: #0f172a;">
                            <input type="radio" name="ac-scope" value="sin_subcategoria" ${defaultScope === 'sin_subcategoria' ? 'checked' : ''}>
                            Sin subcategoría
                        </span>
                        <span class="ac-clae-badge">${countSinSub}</span>
                    </label>
                    <label class="ac-scope-card">
                        <span style="display: flex; align-items: center; gap: 8px; font-weight: 700; font-size: 0.84rem; color: #0f172a;">
                            <input type="radio" name="ac-scope" value="filtrados" ${defaultScope === 'filtrados' ? 'checked' : ''}>
                            Visibles / Filtrados actuales
                        </span>
                        <span class="ac-clae-badge">${countFilt}</span>
                    </label>
                    <label class="ac-scope-card">
                        <span style="display: flex; align-items: center; gap: 8px; font-weight: 700; font-size: 0.84rem; color: #0f172a;">
                            <input type="radio" name="ac-scope" value="todos" ${defaultScope === 'todos' ? 'checked' : ''}>
                            Todos los proveedores
                        </span>
                        <span class="ac-clae-badge">${countAll}</span>
                    </label>
                </div>
            </div>

            <div style="display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 0.85rem 1rem;">
                <div>
                    <label for="ac-batch-limit" style="font-size: 0.83rem; font-weight: 800; color: #0f172a; display: block;">2. Cantidad máxima en esta tanda</label>
                    <span style="font-size: 0.76rem; color: #64748b; font-weight: 600;">Podés detener el proceso en cualquier momento sin perder lo ya analizado.</span>
                </div>
                <select id="ac-batch-limit" class="ac-input" style="width: 190px;">
                    <option value="10" selected>Primeros 10 (Rápido)</option>
                    <option value="25">Primeros 25</option>
                    <option value="50">Primeros 50</option>
                    <option value="0">Todos los del alcance</option>
                </select>
            </div>
        `;

        footer.innerHTML = `
            <span id="ac-setup-summary" style="font-size: 0.8rem; font-weight: 700; color: #334155;"></span>
            <div style="display: flex; gap: 8px;">
                <button type="button" class="ac-btn ac-btn-secondary" id="ac-setup-cancel">Cancelar</button>
                <button type="button" class="ac-btn ac-btn-primary" id="ac-setup-start">
                    <i class="fa-solid fa-wand-magic-sparkles"></i> Iniciar Análisis ARCA / IA
                </button>
            </div>
        `;

        const updateSummary = () => {
            const scope = document.querySelector('input[name="ac-scope"]:checked')?.value || 'sin_categoria';
            const limit = parseInt(document.getElementById('ac-batch-limit')?.value || '10', 10);
            const list = getBatchCandidatesByScope(scope);
            const targetCount = limit > 0 ? Math.min(list.length, limit) : list.length;
            const el = document.getElementById('ac-setup-summary');
            const startBtn = document.getElementById('ac-setup-start');
            if (el) el.textContent = targetCount > 0 ? `Se analizarán ${targetCount} proveedor(es)` : 'No hay proveedores en el alcance seleccionado';
            if (startBtn) startBtn.disabled = targetCount === 0;
        };

        document.querySelectorAll('input[name="ac-scope"]').forEach(r => r.addEventListener('change', updateSummary));
        document.getElementById('ac-batch-limit').addEventListener('change', updateSummary);
        updateSummary();

        document.getElementById('ac-setup-cancel').onclick = closeModal;
        document.getElementById('ac-setup-start').onclick = () => {
            const scope = document.querySelector('input[name="ac-scope"]:checked')?.value || 'sin_categoria';
            const limit = parseInt(document.getElementById('ac-batch-limit')?.value || '10', 10);
            const candidates = getBatchCandidatesByScope(scope);
            const queue = limit > 0 ? candidates.slice(0, limit) : candidates.slice();
            if (queue.length === 0) return;
            runBatchAnalysis(queue);
        };
    }

    async function runBatchAnalysis(queue) {
        state.mode = 'batch_run';
        state.batchQueue = queue;
        state.batchResults = [];
        state.batchRunning = true;
        state.batchAborted = false;
        state.batchDoneCount = 0;
        state.batchCurrentName = queue[0]?.nombre || queue[0]?.name || '';

        const card = document.getElementById('ac-modal-card');
        if (card) card.classList.add('ac-card-wide');
        setHeader('Auto Categoría en Lote — Vista Previa Editable', `Analizando ${queue.length} proveedor(es) ante ARCA / AFIP con Gemini 4 Hydrogen`);

        const catDatalist = document.getElementById('ac-cat-datalist');
        if (catDatalist) catDatalist.innerHTML = buildCatDatalistOptions();

        renderBatchShell();

        const CONCURRENCY = 2;
        let nextIndex = 0;

        async function analyzeWithRetry(prov) {
            const pid = Number(prov.id);
            for (let attempt = 0; attempt < 2; attempt++) {
                if (state.batchAborted) return null;
                try {
                    const res = await fetch(`/api/proveedores/${pid}/auto_categoria`, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                    });
                    const data = await res.json();
                    if (res.status === 429 && attempt === 0 && !state.batchAborted) {
                        await new Promise(r => setTimeout(r, 1800));
                        continue;
                    }
                    if (!res.ok || !data.success) {
                        return {
                            id: pid,
                            nombre: prov.nombre || prov.name || '',
                            cuit: prov.cuit || '',
                            ok: false,
                            selected: false,
                            error: data.message || `Error HTTP ${res.status}`,
                        };
                    }
                    if (Array.isArray(data.categorias_tree)) {
                        state.categoriesTree = data.categorias_tree;
                        if (catDatalist) catDatalist.innerHTML = buildCatDatalistOptions();
                    }
                    const sug = data.sugerencia || {};
                    const autoCheck = (sug.confianza === 'alta' || sug.confianza === 'media') && !isGenericCat(sug.categoria_sugerida);
                    return {
                        id: pid,
                        nombre: data.proveedor?.nombre || prov.nombre || prov.name || '',
                        cuit: data.proveedor?.cuit || prov.cuit || '',
                        ok: true,
                        selected: autoCheck,
                        categoria: sug.categoria_sugerida || 'General',
                        subcategoria: sug.subcategoria_sugerida || '',
                        sugerencia: sug,
                    };
                } catch (err) {
                    if (attempt === 0 && !state.batchAborted) {
                        await new Promise(r => setTimeout(r, 1000));
                        continue;
                    }
                    return {
                        id: pid,
                        nombre: prov.nombre || prov.name || '',
                        cuit: prov.cuit || '',
                        ok: false,
                        selected: false,
                        error: err.message || 'Error de conexión',
                    };
                }
            }
            return null;
        }

        async function worker() {
            while (!state.batchAborted) {
                const idx = nextIndex++;
                if (idx >= queue.length) break;
                const prov = queue[idx];
                state.batchCurrentName = prov.nombre || prov.name || '';
                updateBatchProgressUi();

                const result = await analyzeWithRetry(prov);
                if (result) {
                    state.batchResults.push(result);
                    state.batchDoneCount++;
                    appendBatchRow(result, state.batchResults.length - 1);
                    updateBatchProgressUi();
                    updateBatchFooterSummary();
                }
            }
        }

        const workers = [];
        for (let i = 0; i < Math.min(CONCURRENCY, queue.length); i++) {
            workers.push(worker());
        }
        await Promise.all(workers);

        state.batchRunning = false;
        updateBatchProgressUi();
        updateBatchFooterSummary();
    }

    function renderBatchShell() {
        const body = document.getElementById('ac-modal-body');
        const footer = document.getElementById('ac-modal-footer');

        body.innerHTML = `
            <div id="ac-batch-progress-box" class="ac-section-box" style="margin-bottom: 0.9rem;">
                <div style="display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 6px; flex-wrap: wrap;">
                    <div id="ac-batch-status-text" style="font-size: 0.83rem; font-weight: 800; color: #0f172a;">
                        <i class="fa-solid fa-spinner fa-spin" style="color: #4f46e5;"></i> Iniciando análisis...
                    </div>
                    <button type="button" class="ac-btn ac-btn-danger" id="ac-batch-stop" style="padding: 0.34rem 0.75rem; font-size: 0.78rem;">
                        <i class="fa-solid fa-stop"></i> Detener
                    </button>
                </div>
                <div class="ac-progress-track">
                    <div id="ac-batch-progress-fill" class="ac-progress-fill" style="width: 0%;"></div>
                </div>
            </div>

            <div class="ac-batch-table-wrap">
                <table class="ac-batch-table">
                    <thead>
                        <tr>
                            <th style="width: 34px; text-align: center;">
                                <input type="checkbox" id="ac-batch-select-all" title="Seleccionar o deseleccionar todos">
                            </th>
                            <th style="min-width: 190px;">Proveedor & CUIT</th>
                            <th style="min-width: 280px;">Actividad ARCA / AFIP (CLAE) & Rubro Comercial</th>
                            <th style="min-width: 165px;">Categoría (Editable)</th>
                            <th style="min-width: 165px;">Subcategoría (Editable)</th>
                            <th style="width: 92px; text-align: center;">Confianza</th>
                        </tr>
                    </thead>
                    <tbody id="ac-batch-tbody">
                        <tr id="ac-batch-empty-row">
                            <td colspan="6" style="text-align: center; padding: 2rem; color: #64748b; font-weight: 600;">
                                <i class="fa-solid fa-spinner fa-spin"></i> Esperando primeros resultados de ARCA / IA...
                            </td>
                        </tr>
                    </tbody>
                </table>
            </div>
        `;

        footer.innerHTML = `
            <div id="ac-batch-footer-summary" style="font-size: 0.8rem; font-weight: 700; color: #334155;">Analizando...</div>
            <div style="display: flex; gap: 8px;">
                <button type="button" class="ac-btn ac-btn-secondary" id="ac-batch-close">Cerrar</button>
                <button type="button" class="ac-btn ac-btn-success" id="ac-batch-apply" disabled>
                    <i class="fa-solid fa-check-double"></i> Aplicar Seleccionados (0)
                </button>
            </div>
        `;

        document.getElementById('ac-batch-stop').onclick = () => {
            state.batchAborted = true;
            const stopBtn = document.getElementById('ac-batch-stop');
            if (stopBtn) {
                stopBtn.disabled = true;
                stopBtn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Deteniendo...`;
            }
        };

        document.getElementById('ac-batch-select-all').onchange = (e) => {
            const checked = Boolean(e.target.checked);
            state.batchResults.forEach((r, idx) => {
                if (!r.ok) return;
                r.selected = checked;
                const cb = document.getElementById(`ac-b-cb-${idx}`);
                if (cb) cb.checked = checked;
            });
            updateBatchFooterSummary();
        };

        document.getElementById('ac-batch-close').onclick = closeModal;
        document.getElementById('ac-batch-apply').onclick = async () => {
            const selectedItems = state.batchResults
                .filter(r => r.ok && r.selected && String(r.categoria || '').trim())
                .map(r => ({
                    id: r.id,
                    categoria: String(r.categoria || '').trim(),
                    subcategoria: String(r.subcategoria || '').trim(),
                    cuit: r.sugerencia?.cuit_detectado || '',
                    arca_info: r.sugerencia,
                }));
            if (selectedItems.length === 0) {
                state.hooks.showToast('Seleccioná al menos un proveedor con categoría válida', 'error');
                return;
            }
            await applyApprovedItems(selectedItems, document.getElementById('ac-batch-apply'));
        };
    }

    function appendBatchRow(item, idx) {
        const tbody = document.getElementById('ac-batch-tbody');
        if (!tbody) return;
        const emptyRow = document.getElementById('ac-batch-empty-row');
        if (emptyRow) emptyRow.remove();

        const tr = document.createElement('tr');
        if (!item.ok) {
            tr.className = 'ac-row-error';
            tr.innerHTML = `
                <td style="text-align: center;"><input type="checkbox" disabled></td>
                <td>
                    <div style="font-weight: 800; color: #0f172a;">${esc(item.nombre)}</div>
                    <div style="font-family: monospace; font-size: 0.74rem; color: #64748b;">${esc(item.cuit || '-')}</div>
                </td>
                <td colspan="3" style="color: #991b1b; font-weight: 600;">${esc(item.error)}</td>
                <td style="text-align: center;">${getConfidenceBadge('error')}</td>
            `;
            tbody.appendChild(tr);
            return;
        }

        const sug = item.sugerencia || {};
        const subrubros = Array.isArray(sug.subrubros_arca) ? sug.subrubros_arca : [];
        const subListId = `ac-b-subdl-${idx}`;

        tr.innerHTML = `
            <td style="text-align: center; padding-top: 0.75rem;">
                <input type="checkbox" id="ac-b-cb-${idx}" ${item.selected ? 'checked' : ''} style="accent-color: #4f46e5; width: 15px; height: 15px; cursor: pointer;">
            </td>
            <td>
                <div style="font-weight: 800; color: #0f172a; line-height: 1.3;">${esc(item.nombre)}</div>
                <div style="margin-top: 3px; display: flex; flex-wrap: wrap; gap: 4px; align-items: center;">
                    <span style="font-family: monospace; font-size: 0.74rem; color: #475569; font-weight: 700;">${esc(sug.cuit_detectado || item.cuit || '-')}</span>
                    ${sug.cuit_faltaba ? `<span class="ac-pill ac-pill-new">+CUIT</span>` : ''}
                </div>
            </td>
            <td>
                <div style="display: flex; flex-wrap: wrap; gap: 5px; align-items: baseline; margin-bottom: 3px;">
                    ${sug.codigo_actividad_principal ? `<span class="ac-clae-badge" style="font-size: 0.71rem; padding: 1px 6px;">${esc(sug.codigo_actividad_principal)}</span>` : ''}
                    <span style="font-weight: 700; color: #0f172a; font-size: 0.79rem;">${esc(sug.rubro_principal_arca || 'Sin CLAE público')}</span>
                </div>
                ${sug.rubro_comercial ? `<div style="font-size: 0.75rem; color: #334155; font-weight: 600; line-height: 1.35;">${esc(sug.rubro_comercial)}</div>` : ''}
                ${subrubros.length > 0 ? `
                    <div style="margin-top: 4px; font-size: 0.71rem; color: #475569; font-weight: 600;">
                        <strong>Subrubros ARCA:</strong> ${subrubros.slice(0, 3).map(s => `${s.codigo ? `[${esc(s.codigo)}] ` : ''}${esc(s.descripcion)}`).join(' · ')}
                    </div>
                ` : ''}
            </td>
            <td>
                <input type="text" id="ac-b-cat-${idx}" class="ac-input-sm" list="ac-cat-datalist" value="${esc(item.categoria)}" placeholder="Categoría...">
                <div id="ac-b-cat-badge-${idx}" style="margin-top: 4px;">${getCategoryStatusBadge(item.categoria)}</div>
                ${sug.normalizado_desde ? `<div style="margin-top: 3px;"><span class="ac-pill" style="background: #ecfeff; color: #0e7490; border: 1px solid #a5f3fc; font-size: 0.65rem;" title="${esc(sug.normalizado_desde)}"><i class="fa-solid fa-filter"></i> Normalizado</span></div>` : ''}
            </td>
            <td>
                <input type="text" id="ac-b-sub-${idx}" class="ac-input-sm" list="${subListId}" value="${esc(item.subcategoria)}" placeholder="Subcategoría...">
                <datalist id="${subListId}">${buildSubDatalistOptions(item.categoria)}</datalist>
                <div id="ac-b-sub-badge-${idx}" style="margin-top: 4px;">${getSubcategoryStatusBadge(item.categoria, item.subcategoria)}</div>
            </td>
            <td style="text-align: center;">
                ${getConfidenceBadge(sug.confianza)}
                <div style="margin-top: 4px;">
                    ${sug.fuente_web ? `<span class="ac-pill ac-pill-web" style="font-size: 0.66rem;">Web</span>` : `<span class="ac-pill ac-pill-muted" style="font-size: 0.66rem;">IA</span>`}
                </div>
            </td>
        `;
        tbody.appendChild(tr);

        const cb = document.getElementById(`ac-b-cb-${idx}`);
        const catIn = document.getElementById(`ac-b-cat-${idx}`);
        const subIn = document.getElementById(`ac-b-sub-${idx}`);
        const catB = document.getElementById(`ac-b-cat-badge-${idx}`);
        const subB = document.getElementById(`ac-b-sub-badge-${idx}`);
        const subDl = document.getElementById(subListId);

        cb.addEventListener('change', () => {
            item.selected = Boolean(cb.checked);
            updateBatchFooterSummary();
        });

        const onEdit = () => {
            item.categoria = catIn.value.trim();
            item.subcategoria = subIn.value.trim();
            catB.innerHTML = getCategoryStatusBadge(item.categoria);
            subB.innerHTML = getSubcategoryStatusBadge(item.categoria, item.subcategoria);
            if (subDl) subDl.innerHTML = buildSubDatalistOptions(item.categoria);
            if (item.categoria && !isGenericCat(item.categoria) && !item.selected) {
                item.selected = true;
                cb.checked = true;
            }
            updateBatchFooterSummary();
        };

        catIn.addEventListener('input', onEdit);
        subIn.addEventListener('input', onEdit);
    }

    function updateBatchProgressUi() {
        const total = state.batchQueue.length || 1;
        const done = state.batchDoneCount;
        const pct = Math.min(100, Math.round((done / total) * 100));
        const fill = document.getElementById('ac-batch-progress-fill');
        const txt = document.getElementById('ac-batch-status-text');
        const stopBtn = document.getElementById('ac-batch-stop');
        if (fill) fill.style.width = `${pct}%`;

        if (state.batchRunning) {
            if (txt) {
                txt.innerHTML = `<i class="fa-solid fa-spinner fa-spin" style="color: #4f46e5;"></i> Analizados <strong>${done} de ${total}</strong> (${pct}%) — Consultando: <em>${esc(state.batchCurrentName)}</em>`;
            }
        } else {
            if (stopBtn) stopBtn.style.display = 'none';
            if (txt) {
                if (state.batchAborted && done < total) {
                    txt.innerHTML = `<i class="fa-solid fa-circle-pause" style="color: #d97706;"></i> Análisis detenido en <strong>${done} de ${total}</strong>. Revisá y aplicá los resultados ya obtenidos.`;
                } else {
                    txt.innerHTML = `<i class="fa-solid fa-circle-check" style="color: #059669;"></i> Análisis finalizado: <strong>${done} de ${total}</strong> proveedores procesados. Revisá, editá y confirmá abajo.`;
                }
            }
        }
    }

    function updateBatchFooterSummary() {
        const summaryEl = document.getElementById('ac-batch-footer-summary');
        const applyBtn = document.getElementById('ac-batch-apply');
        const okRows = state.batchResults.filter(r => r.ok);
        const selRows = okRows.filter(r => r.selected && String(r.categoria || '').trim());

        const newCats = new Set();
        const newSubs = new Set();
        selRows.forEach(r => {
            const c = String(r.categoria || '').trim();
            const s = String(r.subcategoria || '').trim();
            if (c && !isGenericCat(c) && !findExistingCategory(c)) {
                newCats.add(stripAccentsLower(c));
            }
            if (c && !isGenericCat(c) && s && !findExistingSubcategory(c, s)) {
                newSubs.add(`${stripAccentsLower(c)}::${stripAccentsLower(s)}`);
            }
        });

        const parts = [`<strong>${selRows.length}</strong> seleccionado(s) de ${okRows.length} válidos`];
        if (newCats.size > 0) parts.push(`<span style="color: #6d28d9;">+${newCats.size} cat. nueva(s)</span>`);
        if (newSubs.size > 0) parts.push(`<span style="color: #6d28d9;">+${newSubs.size} subcat. nueva(s)</span>`);

        if (summaryEl) summaryEl.innerHTML = parts.join(' · ');
        if (applyBtn) {
            applyBtn.disabled = state.batchRunning || state.applying || selRows.length === 0;
            applyBtn.innerHTML = `<i class="fa-solid fa-check-double"></i> Aplicar Seleccionados (${selRows.length})`;
        }

        const masterCb = document.getElementById('ac-batch-select-all');
        if (masterCb && okRows.length > 0) {
            masterCb.checked = (selRows.length === okRows.length);
            masterCb.indeterminate = (selRows.length > 0 && selRows.length < okRows.length);
        }
    }

    // =====================================================
    // APLICACIÓN Y PERSISTENCIA (SQLITE + FIREBASE SYNC)
    // =====================================================
    async function applyApprovedItems(items, triggerBtn) {
        if (state.applying || !items || items.length === 0) return;
        state.applying = true;
        const origHtml = triggerBtn ? triggerBtn.innerHTML : '';
        if (triggerBtn) {
            triggerBtn.disabled = true;
            triggerBtn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Guardando y sincronizando...`;
        }

        try {
            const res = await fetch('/api/proveedores/auto_categoria/aplicar', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ items }),
            });
            const data = await res.json();
            if (!res.ok || !data.success) {
                throw new Error(data.message || 'Error al guardar las categorías');
            }

            if (Array.isArray(data.categorias_tree)) {
                state.categoriesTree = data.categorias_tree;
            }

            const newCatCount = (data.categorias_creadas || []).length;
            const newSubCount = (data.subcategorias_creadas || []).length;
            let msg = `✅ ${data.aplicados} proveedor(es) clasificado(s) y sincronizado(s)`;
            if (newCatCount > 0 || newSubCount > 0) {
                const extras = [];
                if (newCatCount > 0) extras.push(`${newCatCount} categoría(s)`);
                if (newSubCount > 0) extras.push(`${newSubCount} subcategoría(s)`);
                msg += ` (creadas: ${extras.join(' y ')})`;
            }
            state.hooks.showToast(msg, 'success');

            closeModal();
            if (typeof state.hooks.onApplied === 'function') {
                await state.hooks.onApplied(data);
            }
        } catch (err) {
            state.hooks.showToast(err.message || 'Error al aplicar cambios', 'error');
            if (triggerBtn) {
                triggerBtn.disabled = false;
                triggerBtn.innerHTML = origHtml;
            }
        } finally {
            state.applying = false;
        }
    }

    function init(hooks) {
        state.hooks = Object.assign({}, state.hooks, hooks || {});
        injectStylesAndDom();
    }

    // Inyectar estilos compartidos inmediatamente al cargar el script para que los botones
    // (.btn-auto-cat-global, .btn-auto-cat-row, .ac-clae-chip) nunca se muestren sin estilo.
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', injectStylesAndDom, { once: true });
    } else {
        injectStylesAndDom();
    }

    global.AutoCategoriaUI = {
        init,
        openSingle,
        openBatch,
        openSavedInfo,
        close: closeModal,
    };
})(window);
