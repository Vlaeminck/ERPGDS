// Portal de Stakeholders & Pagos a Proveedores (ERP GDS)

let currentMonth = '';
let currentSucursal = 'all';
let arcaData = [];
let ncStockMap = {};
let aliasMap = {};
let allProveedoresList = [];
let arcaSortKey = 'fecha_emision';
let arcaSortDesc = true;

// Estado del modal de pago múltiple + stock NC
let modalPagoState = {
    invoiceId: null,
    invoiceTotal: 0,
    supplierName: '',
    comprobante: '',
    ncStockTotal: 0,
    ncStockList: [],
    lines: [] // [{ metodo: 'Galicia', monto: 100000 }]
};

// Instancias de Chart.js
let chartEvolucion = null;
let chartCategoria = null;
let chartMetodo = null;
let chartTop = null;
let chartTopCategorias = null;
let chartRubro = null;
let chartDesgloseMetodos = null;
let chartDesgloseCategorias = null;
let chartImpCargaFiscal = null;
let chartImpTopProveedores = null;

// Categorías y Subcategorías
let categoriesTree = [];
let categoriesFlat = [];

const METODOS_PAGO = [
    { key: 'Efectivo', label: '🟩 Efectivo', bg: '#ecfdf5', color: '#047857', border: '#a7f3d0' },
    { key: 'Galicia', label: '🟧 Galicia', bg: '#fff7ed', color: '#c2410c', border: '#fed7aa' },
    { key: 'Mercado Pago', label: '🟦 Mercado Pago', bg: '#eff6ff', color: '#1d4ed8', border: '#bfdbfe' },
    { key: 'Tarjeta crédito', label: '🟪 Tarjeta crédito', bg: '#faf5ff', color: '#6d28d9', border: '#e9d5ff' },
    { key: 'Cheque', label: '🧾 Cheque', bg: '#ecfeff', color: '#0e7490', border: '#a5f3fc' },
    { key: 'Nota de Crédito', label: '🏷️ Nota de Crédito', bg: '#f0fdfa', color: '#0f766e', border: '#99f6e4' }
];

function getMetodoBadgeObj(metodoStr) {
    const raw = String(metodoStr || '').trim();
    const low = raw.toLowerCase();
    let mObj = METODOS_PAGO.find(m => m.key.toLowerCase() === low);
    if (mObj) return mObj;
    if (low.includes('nota') || low === 'nc') return METODOS_PAGO[5];
    if (low.includes('cheq') || low.includes('chq') || low.includes('echeq')) return METODOS_PAGO[4];
    if (low.includes('efect') || low === 'm1' || low.includes('caja')) return METODOS_PAGO[0];
    if (low.includes('gali') || low.includes('banc')) return METODOS_PAGO[1];
    if (low.includes('mercado') || low === 'm2' || low === 'mp') return METODOS_PAGO[2];
    if (low.includes('tarj') || low.includes('cred')) return METODOS_PAGO[3];
    return { key: raw || 'Otro', label: raw || 'Abonado', bg: '#f1f5f9', color: '#334155', border: '#cbd5e1' };
}

function formatDateShortAR(isoStr) {
    if (!isoStr) return '';
    const s = String(isoStr).trim().slice(0, 10);
    const parts = s.split('-');
    if (parts.length === 3) return `${parts[2]}/${parts[1]}/${parts[0]}`;
    return s;
}

function isFutureIsoDate(isoStr) {
    if (!isoStr) return false;
    const todayIso = new Date().toISOString().split('T')[0];
    return String(isoStr).trim().slice(0, 10) > todayIso;
}

function formatCurrencyExact(num) {
    if (isPrivacyMode()) return '$ ***.***,**';
    if (num === null || num === undefined || isNaN(num)) return '$ 0,00';
    const val = Number(num);
    const sign = val < 0 ? '-' : '';
    return sign + '$ ' + Math.abs(val).toLocaleString('es-AR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

// --- Privacy Mode (Ocultar Montos con Asteriscos) ---
function isPrivacyMode() {
    return localStorage.getItem('erp_privacy_mode') === 'true';
}

function togglePrivacyMode() {
    const next = !isPrivacyMode();
    localStorage.setItem('erp_privacy_mode', next ? 'true' : 'false');
    updatePrivacyModeUI();
    if (typeof fetchAllData === 'function') {
        fetchAllData();
    }
    showToast(next ? 'Modo Privacidad activado: Montos protegidos con asteriscos' : 'Modo Privacidad desactivado: Montos visibles', 'info');
}

function updatePrivacyModeUI() {
    const active = isPrivacyMode();
    document.body.classList.toggle('privacy-mode', active);
    const btn = document.getElementById('btn-privacy-toggle');
    const icon = document.getElementById('privacy-icon');
    const text = document.getElementById('privacy-text');
    if (btn) {
        btn.classList.toggle('active', active);
        btn.style.background = active ? 'rgba(99, 102, 241, 0.15)' : '#f1f5f9';
        btn.style.color = active ? '#4f46e5' : '#334155';
        btn.style.borderColor = active ? 'rgba(99, 102, 241, 0.4)' : '#cbd5e1';
    }
    if (icon) {
        icon.className = active ? 'fa-solid fa-eye' : 'fa-solid fa-eye-slash';
    }
    if (text) {
        text.textContent = active ? 'Mostrar' : 'Ocultar';
    }
}

function formatCurrency(num) {
    if (isPrivacyMode()) return '$ ***.***';
    if (num === null || num === undefined || isNaN(num)) return '$ 0';
    return '$ ' + Math.round(Number(num)).toLocaleString('es-AR');
}

function formatCurrencyCompact(num) {
    if (isPrivacyMode()) return '$ ***';
    if (num === null || num === undefined || isNaN(num)) return '$ 0';
    const val = Number(num);
    const sign = val < 0 ? '-' : '';
    const abs = Math.abs(val);
    if (abs >= 1000000) return `${sign}$ ${(abs / 1000000).toFixed(1)}M`;
    if (abs >= 1000) return `${sign}$ ${Math.round(abs / 1000)}k`;
    return `${sign}$ ${Math.round(abs)}`;
}


function escapeHtml(str) {
    if (!str) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}
const escapeHTML = escapeHtml;

function normalizeSearchText(str) {
    return String(str || '')
        .toLowerCase()
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .trim();
}

function truncateText(str, maxLen = 30) {
    if (!str) return '';
    const s = String(str).trim();
    if (s.length <= maxLen) return s;
    return s.substring(0, maxLen - 3) + '...';
}

function formatSupplierCell(razonSocial) {
    const raw = String(razonSocial || '-').trim();
    const alias = aliasMap[raw] || aliasMap[raw.toUpperCase()] || aliasMap[raw.toLowerCase()] || '';

    if (alias) {
        const truncAlias = truncateText(alias, 30);
        return `
            <div class="supplier-name-cell" title="Razón Social: ${escapeHtml(raw)}&#10;Nombre de Fantasía: ${escapeHtml(alias)}">
                <strong style="color: #0f172a;">${escapeHtml(truncAlias)}</strong>
                <div style="font-size: 0.73rem; color: #64748b; font-weight: 500;">${escapeHtml(truncateText(raw, 24))}</div>
            </div>
        `;
    } else {
        const truncRaw = truncateText(raw, 30);
        return `
            <div class="supplier-name-cell" title="${escapeHtml(raw)}">
                <strong style="color: #0f172a;">${escapeHtml(truncRaw)}</strong>
            </div>
        `;
    }
}

function getCategoryBadge(cat) {
    if (!cat) return `<span style="color: #94a3b8; font-size: 0.72rem;">-</span>`;
    const c = String(cat).trim();
    if (c === 'Pinamar') return `<span class="badge-cat badge-cat-pinamar"><i class="fa-solid fa-umbrella-beach"></i> Pinamar</span>`;
    if (c === 'Leloir') return `<span class="badge-cat badge-cat-leloir"><i class="fa-solid fa-tree"></i> Leloir</span>`;
    if (c === 'Socios') return `<span class="badge-cat badge-cat-socios"><i class="fa-solid fa-handshake"></i> Socios</span>`;
    return `<span class="badge-cat" style="background: #f1f5f9; color: #475569; border: 1px solid #cbd5e1;">${escapeHtml(c)}</span>`;
}

function showToast(message, type = 'info') {
    const existing = document.getElementById('stakeholder-toast');
    if (existing) existing.remove();

    const toast = document.createElement('div');
    toast.id = 'stakeholder-toast';
    toast.style.position = 'fixed';
    toast.style.bottom = '24px';
    toast.style.right = '24px';
    toast.style.padding = '12px 20px';
    toast.style.borderRadius = '10px';
    toast.style.fontWeight = '700';
    toast.style.fontSize = '0.9rem';
    toast.style.boxShadow = '0 10px 15px -3px rgba(0, 0, 0, 0.1), 0 4px 6px -2px rgba(0, 0, 0, 0.05)';
    toast.style.zIndex = '10000';
    toast.style.display = 'flex';
    toast.style.alignItems = 'center';
    toast.style.gap = '8px';
    toast.style.transition = 'all 0.3s ease';

    if (type === 'success') {
        toast.style.background = '#059669';
        toast.style.color = '#ffffff';
        toast.innerHTML = `<i class="fa-solid fa-circle-check"></i> ${escapeHtml(message)}`;
    } else if (type === 'error') {
        toast.style.background = '#dc2626';
        toast.style.color = '#ffffff';
        toast.innerHTML = `<i class="fa-solid fa-circle-exclamation"></i> ${escapeHtml(message)}`;
    } else {
        toast.style.background = '#1e293b';
        toast.style.color = '#ffffff';
        toast.innerHTML = `<i class="fa-solid fa-circle-info"></i> ${escapeHtml(message)}`;
    }

    document.body.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = '0';
        setTimeout(() => toast.remove(), 300);
    }, 4000);
}

// ==========================================
// AUTENTICACIÓN
// ==========================================

async function checkAuth() {
    try {
        const res = await fetch('/api/auth/check');
        const data = await res.json();
        const modal = document.getElementById('auth-modal');
        if (!data.authenticated) {
            modal.style.display = 'flex';
        } else {
            modal.style.display = 'none';
            initPortal();
        }
    } catch (e) {
        console.error("Error checkAuth:", e);
    }
}

async function handleLogin(e) {
    e.preventDefault();
    const pin = document.getElementById('input-pin').value;
    const errDiv = document.getElementById('login-error');
    const btn = document.getElementById('btn-submit-pin');

    errDiv.style.display = 'none';
    btn.disabled = true;
    btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Verificando...`;

    try {
        const res = await fetch('/api/auth/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ pin: pin })
        });
        const data = await res.json();
        if (data.success) {
            document.getElementById('auth-modal').style.display = 'none';
            initPortal();
        } else {
            errDiv.textContent = data.message || "PIN inválido";
            errDiv.style.display = 'block';
        }
    } catch (ex) {
        errDiv.textContent = "Error de conexión al autenticar";
        errDiv.style.display = 'block';
    } finally {
        btn.disabled = false;
        btn.innerHTML = `<i class="fa-solid fa-arrow-right-to-bracket"></i> Ingresar al Portal`;
    }
}

async function handleLogout() {
    try {
        await fetch('/api/auth/logout', { method: 'POST' });
        location.reload();
    } catch (e) {
        location.reload();
    }
}

// ==========================================
// INICIALIZACIÓN DEL PORTAL
// ==========================================

async function initPortal() {
    updatePrivacyModeUI();
    updateSupplierHealthVisibilityUI();
    await loadMonths();
    await loadCategories();
    await fetchAllData();
    await loadProveedoresAlias();
    pollSyncStatus();
    setInterval(pollSyncStatus, 25000);
}


async function loadMonths() {
    try {
        const res = await fetch('/api/meses_disponibles');
        const data = await res.json();
        const select = document.getElementById('select-global-mes');
        select.innerHTML = '<option value="all">Todos los meses</option>';

        const mesesNombres = [
            'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
            'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre'
        ];

        data.meses.forEach(m => {
            const parts = m.split('-');
            const label = parts.length === 2 ? `${mesesNombres[parseInt(parts[1]) - 1]} ${parts[0]}` : m;
            const opt = document.createElement('option');
            opt.value = m;
            opt.textContent = label;
            select.appendChild(opt);
        });

        currentMonth = data.mes_actual || '';
        select.value = currentMonth;
    } catch (e) {
        console.error("Error al cargar meses:", e);
    }
}

function buildPeriodSucursalQuery(extraParams = {}) {
    const params = new URLSearchParams();
    if (currentMonth && currentMonth !== 'all') params.append('mes', currentMonth);
    if (currentSucursal && currentSucursal !== 'all') params.append('sucursal', currentSucursal);
    Object.entries(extraParams || {}).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '' && v !== 'all') {
            params.append(k, v);
        }
    });
    const qs = params.toString();
    return qs ? ('?' + qs) : '';
}

function styleGlobalSucursalSelect() {
    const sel = document.getElementById('select-global-sucursal');
    if (!sel) return;
    if (currentSucursal === 'Pinamar') {
        sel.style.borderColor = '#0284c7';
        sel.style.background = '#f0f9ff';
        sel.style.color = '#0369a1';
    } else if (currentSucursal === 'Leloir') {
        sel.style.borderColor = '#16a34a';
        sel.style.background = '#f0fdf4';
        sel.style.color = '#15803d';
    } else {
        sel.style.borderColor = '#cbd5e1';
        sel.style.background = '#ffffff';
        sel.style.color = '#0f172a';
    }
}

function onSucursalChange(val) {
    currentSucursal = val || 'all';
    styleGlobalSucursalSelect();
    // Sincronizar filtro de sucursal en Tab Proveedores con el filtro global
    const aliasSucFilter = document.getElementById('alias-filter-sucursal');
    if (aliasSucFilter) {
        aliasSucFilter.value = currentSucursal;
    }
    fetchAllData();
}

function onMonthChange(val) {
    currentMonth = val;
    fetchAllData();
}

async function fetchAllData() {
    await loadCategories();
    const tasks = [
        fetchArcaComprasCloud(),
        fetchCuentasPagarCloud(),
        loadPagosNoRegistradosCloud(),
        fetchDashboardStats(),
        loadProveedoresAlias()
    ];
    const impTab = document.getElementById('tab-impositivo');
    if (impTab && impTab.style.display !== 'none') {
        tasks.push(fetchImpositivoData());
    }
    await Promise.all(tasks);
}

// ==========================================
// TAB 1: COMPRAS ARCA
// ==========================================

async function fetchArcaComprasCloud() {
    try {
        const param = buildPeriodSucursalQuery();
        const res = await fetch('/api/arca_compras' + param);
        const data = await res.json();

        arcaData = data.compras || [];
        ncStockMap = data.nc_stock_por_proveedor || {};
        aliasMap = data.alias_map || aliasMap || {};

        // Actualizar KPIs
        const resStats = data.resumen || {};

        // 1. Monto total sumando los pagos no registrados (Consolidado Principal)
        const totalConsolidado = resStats.total_consolidado !== undefined ? resStats.total_consolidado : (resStats.total_neto || 0);
        document.getElementById('kpi-total-facturado').textContent = formatCurrency(totalConsolidado);

        // Tooltip con desglose completo para mantener la tarjeta acotada y elegante
        const brutoStr = formatCurrency(resStats.total_bruto || 0);
        const ncStr = formatCurrency(resStats.total_nc || 0);
        const netoStr = formatCurrency(resStats.total_neto || 0);
        const pnrStr = formatCurrency(resStats.total_no_registrados || 0);
        const pnrCnt = resStats.cantidad_no_registrados || 0;
        const totalStr = formatCurrency(totalConsolidado);

        const tooltipCompras = `Monto Real (Facturado Bruto): ${brutoStr}\n` +
            `Menos Notas de Crédito: -${ncStr}\n` +
            `Neto Facturado ARCA: ${netoStr}\n` +
            `Más Pagos No Registrados: +${pnrStr} (${pnrCnt} pagos)\n` +
            `Total Consolidado: ${totalStr}`;

        const elTooltip = document.getElementById('kpi-tooltip-compras');
        if (elTooltip) elTooltip.setAttribute('title', tooltipCompras);
        const elCard = document.getElementById('kpi-card-compras');
        if (elCard) elCard.setAttribute('title', tooltipCompras);

        // Actualizar panel de consolidación en el Dashboard de Gastos
        updateDashboardConsolidado(resStats);

        document.getElementById('kpi-count-facturas').textContent = `${resStats.total_compras || 0} comprobantes emitidos`;

        // 2. Pendiente de Pago REAL (solo facturas impagas, nunca ocultado a $0 por NC pendientes)
        const pendienteReal = resStats.pendientes_total !== undefined ? resStats.pendientes_total : 0;
        document.getElementById('kpi-total-pendiente').textContent = formatCurrency(pendienteReal > 0 ? pendienteReal : 0);
        document.getElementById('kpi-count-pendientes').textContent = `${resStats.pendientes || 0} facturas por pagar`;

        const elPendSub = document.getElementById('kpi-pendiente-sub-details');
        if (elPendSub) {
            const ncDispMes = Number(resStats.nc_disponibles_total || 0);
            if (ncDispMes > 0.01) {
                elPendSub.textContent = `Stock NC disp. del mes: ${formatCurrency(ncDispMes)}`;
                elPendSub.style.display = 'block';
                elPendSub.style.color = '#0f766e';
            } else {
                elPendSub.style.display = 'none';
            }
        }

        // 3. Total Pagado (desembolso real + sub-detalle de NC aplicadas)
        document.getElementById('kpi-total-pagado').textContent = formatCurrency(resStats.pagados_total || 0);
        document.getElementById('kpi-count-pagados').textContent = `${resStats.pagados || 0} facturas abonadas`;

        const elPagSub = document.getElementById('kpi-pagado-sub-details');
        if (elPagSub) {
            const pagConNc = Number(resStats.pagados_con_nc || 0);
            if (pagConNc > 0.01) {
                elPagSub.textContent = `+ ${formatCurrency(pagConNc)} cubierto con NC`;
                elPagSub.style.display = 'block';
                elPagSub.style.color = '#0f766e';
            } else {
                elPagSub.style.display = 'none';
            }
        }

        // 4. Notas de Crédito & Retros
        const ncCnt = resStats.notas_credito || 0;
        const ncAplicadas = resStats.nc_aplicadas || 0;
        const ncDispCnt = resStats.nc_disponibles || 0;
        const ncDispTot = formatCurrency(resStats.nc_disponibles_total || 0);
        const ncDescCnt = resStats.nc_descartadas || 0;
        const ncDescTot = formatCurrency(resStats.nc_descartadas_total || 0);
        const retroCnt = resStats.retroactivas || 0;
        document.getElementById('kpi-count-nc-retro').textContent = `${ncCnt} NC / ${retroCnt} Retros`;
        const tooltipNc = `Notas de Crédito activas del mes: ${ncCnt} comprobantes (-${ncStr})\n` +
            `• Aplicadas: ${ncAplicadas} | En Stock Disponible: ${ncDispCnt} (${ncDispTot})` +
            (ncDescCnt > 0 ? `\n• Descartadas (fuera de registro): ${ncDescCnt} (${ncDescTot})` : '') +
            `\nFacturas Retroactivas: ${retroCnt} comprobantes`;
        const elTooltipNc = document.getElementById('kpi-tooltip-nc-retro');
        if (elTooltipNc) elTooltipNc.setAttribute('title', tooltipNc);
        const elCardNc = document.getElementById('kpi-card-nc-retro');
        if (elCardNc) elCardNc.setAttribute('title', tooltipNc);

        // Actualizar valores y gráficos de desglose de métodos y categorías (Tab 3)
        renderDesgloseMetodosYCategorias(
            resStats.pagos_por_metodo || {},
            resStats.pagos_por_categoria || {},
            resStats.pagados_total || 0
        );

        renderArcaCloudTable();
    } catch (e) {
        console.error("Error cargando compras ARCA:", e);
    }
}

function checkIsNC(c) {
    if (!c) return false;
    if (c.is_nc) return true;
    const t = String(c.tipo_comprobante || '').trim().toLowerCase();
    const codes = ['3', '8', '13', '21', '53', '03', '08', '003', '008', '013', '021', '053', '112', '113', '114', '203', '208', '213'];
    return codes.includes(t) || (t.includes('nota') && (t.includes('cr') || t.includes('credito'))) || t === 'nc';
}

function sortArcaCloud(key) {
    if (arcaSortKey === key) {
        arcaSortDesc = !arcaSortDesc;
    } else {
        arcaSortKey = key;
        arcaSortDesc = true;
    }
    renderArcaCloudTable();
}

let arcaHealthFilter = 'all'; // 'all' | 'negro' | 'rojo' | 'amarillo' | 'verde' | 'gris'
let arcaHealthByKey = new Map();

function isSupplierHealthVisible() {
    return localStorage.getItem('erp_show_supplier_health') === 'true';
}

function updateSupplierHealthVisibilityUI() {
    const visible = isSupplierHealthVisible();
    const tabArca = document.getElementById('tab-arca');
    if (tabArca) {
        tabArca.classList.toggle('hide-supplier-health', !visible);
    }
    const btn = document.getElementById('btn-toggle-supplier-health');
    const icon = document.getElementById('supplier-health-eye-icon');
    const text = document.getElementById('supplier-health-eye-text');
    if (btn) {
        btn.classList.toggle('is-hidden', !visible);
        btn.setAttribute('aria-pressed', visible ? 'true' : 'false');
        btn.title = visible
            ? 'Ocultar semáforo y barra de salud del proveedor'
            : 'Mostrar semáforo y barra de salud del proveedor';
    }
    if (icon) {
        icon.className = visible ? 'fa-solid fa-eye' : 'fa-solid fa-eye-slash';
    }
    if (text) {
        text.textContent = visible ? 'Salud' : 'Salud';
    }
    if (!visible) {
        hideProvHealthTooltip();
    }
}

function toggleSupplierHealthVisibility() {
    const nextVisible = !isSupplierHealthVisible();
    localStorage.setItem('erp_show_supplier_health', nextVisible ? 'true' : 'false');
    updateSupplierHealthVisibilityUI();

    if (!nextVisible && arcaHealthFilter !== 'all') {
        setArcaHealthFilter('all');
    }

    showToast(
        nextVisible
            ? 'Semáforo de salud del proveedor visible'
            : 'Semáforo de salud del proveedor oculto',
        'info'
    );
}

function formatMesCortoAR(ym) {
    if (!ym || ym.length < 7) return ym || '';
    const meses = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic'];
    const parts = ym.split('-');
    const mIdx = parseInt(parts[1], 10) - 1;
    return (mIdx >= 0 && mIdx < 12) ? `${meses[mIdx]} ${parts[0]}` : ym;
}

function setArcaHealthFilter(color) {
    const valid = ['all', 'negro', 'rojo', 'amarillo', 'verde', 'gris'];
    arcaHealthFilter = valid.includes(color) ? color : 'all';
    valid.forEach(c => {
        const btn = document.getElementById(`btn-health-${c}`);
        if (btn) btn.classList.toggle('active', c === arcaHealthFilter);
    });
    hideProvHealthTooltip();
    renderArcaCloudTable();
}

function updateArcaHealthFilterCounts(baseList) {
    const counts = { all: 0, negro: 0, rojo: 0, amarillo: 0, verde: 0, gris: 0 };
    (baseList || []).forEach(c => {
        counts.all += 1;
        const col = (c.salud_proveedor && c.salud_proveedor.color) ? c.salud_proveedor.color : 'gris';
        if (counts[col] !== undefined) counts[col] += 1;
    });
    Object.keys(counts).forEach(k => {
        const el = document.getElementById(`health-cnt-${k}`);
        if (el) el.textContent = counts[k];
    });
}

function getOrCreateProvHealthTooltipEl() {
    let el = document.getElementById('prov-health-ext-tooltip');
    if (!el && document.body) {
        el = document.createElement('div');
        el.id = 'prov-health-ext-tooltip';
        el.className = 'prov-health-tooltip';
        document.body.appendChild(el);
        window.addEventListener('scroll', hideProvHealthTooltip, { passive: true });
    }
    return el;
}

function hideProvHealthTooltip() {
    const el = document.getElementById('prov-health-ext-tooltip');
    if (el) el.classList.remove('visible');
}

function showProvHealthTooltip(evt, dotEl) {
    if (!dotEl || !isSupplierHealthVisible()) return;
    const pkey = dotEl.getAttribute('data-health-pkey') || '';
    const rawName = dotEl.getAttribute('data-health-name') || '';
    const h = arcaHealthByKey.get(pkey);
    const tooltipEl = getOrCreateProvHealthTooltipEl();
    if (!tooltipEl || !h) return;

    const color = h.color || 'gris';
    const isCf = Boolean(h.es_contrafactura);
    const alias = aliasMap[rawName] || aliasMap[rawName.toUpperCase()] || aliasMap[rawName.toLowerCase()] || '';
    const displayTitle = alias || rawName || 'Proveedor';
    const avgTxt = Number(h.promedio_mensual || 0).toFixed(2).replace('.', ',');
    const pesoTxt = isCf
        ? 'Contrafactura'
        : (h.tiene_peso ? `Peso ${Number(h.peso || 0).toFixed(1).replace('.0', '')}/3` : 'Eventual');

    const pillStyleMap = {
        negro: 'background: #0f172a; color: #ffffff; border: 1px solid #dc2626;',
        rojo: 'background: #fef2f2; color: #b91c1c; border: 1px solid #fecaca;',
        amarillo: 'background: #fffbeb; color: #b45309; border: 1px solid #fde68a;',
        verde: 'background: #ecfdf5; color: #047857; border: 1px solid #a7f3d0;',
        gris: 'background: #f1f5f9; color: #475569; border: 1px solid #cbd5e1;',
    };
    const pillStyle = pillStyleMap[color] || pillStyleMap.gris;

    const cfNoticeHtml = isCf
        ? `<div style="background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 7px; padding: 6px 8px; font-size: 0.72rem; color: #334155; line-height: 1.38; margin-bottom: 2px;">
            <strong>Excluido del semáforo crítico:</strong> marcado como contrafactura en la entrega o crédito/débito automático. Recordá imputar el método de pago cuando corresponda.
           </div>`
        : '';

    const pendMesList = Array.isArray(h.pendientes_por_mes) ? h.pendientes_por_mes : [];
    const monthsDetailHtml = pendMesList.length > 0
        ? `<div class="prov-health-tt-months">
            <div style="font-weight: 800; color: #334155; margin-bottom: 2px;">${isCf ? 'Sin método de pago por mes:' : 'Impagas por mes:'}</div>
            ${pendMesList.map(m => `<span style="display: inline-block; margin-right: 6px;"><strong>${escapeHtml(formatMesCortoAR(m.mes))}:</strong> ${m.cantidad}</span>`).join('')}
           </div>`
        : '';

    const pendColor = isCf
        ? '#475569'
        : (h.pendientes_total > 3 ? '#dc2626' : (h.pendientes_total >= 2 ? '#b45309' : '#059669'));

    tooltipEl.innerHTML = `
        <div class="prov-health-tt-head">
            <div style="display: inline-flex; align-items: center; gap: 8px; min-width: 0;">
                <span class="prov-health-dot health-${escapeHtml(color)}" style="cursor: default;"></span>
                <div style="min-width: 0;">
                    <div style="font-weight: 800; font-size: 0.83rem; color: #0f172a; line-height: 1.2;">${escapeHtml(h.label || 'Salud')}</div>
                    <div style="font-size: 0.72rem; color: #64748b; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 175px;">${escapeHtml(displayTitle)}</div>
                </div>
            </div>
            <span style="font-size: 0.69rem; font-weight: 800; padding: 2px 7px; border-radius: 999px; white-space: nowrap; ${pillStyle}">${escapeHtml(pesoTxt)}</span>
        </div>
        <div class="prov-health-tt-body">
            ${cfNoticeHtml}
            <div class="prov-health-tt-row">
                <span>Frecuencia promedio:</span>
                <strong>${avgTxt} fact/mes (${h.meses_activos || 0}m)</strong>
            </div>
            <div class="prov-health-tt-row">
                <span>Facturas en este período:</span>
                <strong>${h.facturas_mes || 0} (${h.pendientes_mes || 0} ${isCf ? 'sin imputar' : ('impaga' + ((h.pendientes_mes || 0) === 1 ? '' : 's'))})</strong>
            </div>
            <div class="prov-health-tt-row">
                <span>${isCf ? 'Pendientes de imputar pago (total):' : 'Impagas totales (todos los meses):'}</span>
                <strong style="color: ${pendColor};">${h.pendientes_total || 0}</strong>
            </div>
            ${Number(h.pendientes_monto || 0) > 0 ? `
                <div class="prov-health-tt-row">
                    <span>${isCf ? 'Monto pendiente de imputación:' : 'Deuda impaga acumulada:'}</span>
                    <strong>${formatCurrency(h.pendientes_monto)}</strong>
                </div>
            ` : ''}
            ${monthsDetailHtml}
        </div>
        <div class="prov-health-tt-foot">
            <i class="fa-solid fa-filter"></i> Clic para filtrar las facturas de este proveedor
        </div>
    `;

    const rect = dotEl.getBoundingClientRect();
    const ttW = tooltipEl.offsetWidth || 288;
    const ttH = tooltipEl.offsetHeight || 160;
    let left = rect.right + 12;
    if (left + ttW > window.innerWidth - 12) {
        left = rect.left - ttW - 12;
    }
    left = Math.max(12, Math.min(left, window.innerWidth - ttW - 12));

    let top = rect.top - 16;
    if (top + ttH > window.innerHeight - 12) {
        top = Math.max(12, window.innerHeight - ttH - 12);
    }
    if (top < 12) top = 12;

    tooltipEl.style.left = `${Math.round(left)}px`;
    tooltipEl.style.top = `${Math.round(top)}px`;
    tooltipEl.classList.add('visible');
}

function getOrCreateContrafacturaTooltipEl() {
    let el = document.getElementById('cf-info-ext-tooltip');
    if (!el && document.body) {
        el = document.createElement('div');
        el.id = 'cf-info-ext-tooltip';
        el.className = 'prov-health-tooltip';
        el.style.width = '300px';
        document.body.appendChild(el);
        window.addEventListener('scroll', hideContrafacturaTooltip, { passive: true });
    }
    return el;
}

function hideContrafacturaTooltip() {
    const el = document.getElementById('cf-info-ext-tooltip');
    if (el) el.classList.remove('visible');
}

function showContrafacturaTooltip(evt, anchorEl) {
    if (!anchorEl) return;
    const tooltipEl = getOrCreateContrafacturaTooltipEl();
    if (!tooltipEl) return;

    const isRowToggle = anchorEl.classList && anchorEl.classList.contains('cf-toggle-label');
    const isChecked = isRowToggle && anchorEl.classList.contains('is-checked');

    tooltipEl.innerHTML = `
        <div class="prov-health-tt-head">
            <div style="display: inline-flex; align-items: center; gap: 7px;">
                <span class="prov-health-dot health-gris" style="cursor: default;"></span>
                <span style="font-weight: 800; font-size: 0.81rem; color: #0f172a;">Contrafactura / Automáticos</span>
            </div>
            ${isRowToggle ? `<span style="font-size: 0.68rem; font-weight: 800; padding: 2px 7px; border-radius: 999px; ${isChecked ? 'background: #f1f5f9; color: #334155; border: 1px solid #94a3b8;' : 'background: #ffffff; color: #64748b; border: 1px solid #cbd5e1;'}">${isChecked ? 'Activo' : 'Inactivo'}</span>` : ''}
        </div>
        <div class="prov-health-tt-body" style="line-height: 1.45;">
            <div>Marcá esta casilla para proveedores con <strong>pago contrafactura en la entrega</strong>.</div>
            <div>También sirve para marcar <strong>créditos o débitos automáticos</strong>.</div>
            <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 7px; padding: 6px 8px; font-size: 0.72rem; color: #334155; margin-top: 2px;">
                Al tildarlo, <strong>sale de la cuenta crítica del semáforo</strong> y queda en <strong>gris</strong> (recordá asignar el método de pago cuando corresponda).
            </div>
        </div>
    `;

    const rect = anchorEl.getBoundingClientRect();
    const ttW = tooltipEl.offsetWidth || 300;
    const ttH = tooltipEl.offsetHeight || 150;
    let left = rect.left + (rect.width / 2) - (ttW / 2);
    left = Math.max(12, Math.min(left, window.innerWidth - ttW - 12));

    let top = rect.bottom + 8;
    if (top + ttH > window.innerHeight - 12) {
        top = Math.max(12, rect.top - ttH - 8);
    }

    tooltipEl.style.left = `${Math.round(left)}px`;
    tooltipEl.style.top = `${Math.round(top)}px`;
    tooltipEl.classList.add('visible');
}

function filterArcaBySupplierFromHealth(evt, dotEl) {
    if (evt) evt.stopPropagation();
    hideProvHealthTooltip();
    if (!dotEl) return;
    const rawName = (dotEl.getAttribute('data-health-name') || '').trim();
    const searchInput = document.getElementById('arca-cloud-search-provider');
    if (!searchInput || !rawName) return;
    const alias = (aliasMap[rawName] || aliasMap[rawName.toUpperCase()] || aliasMap[rawName.toLowerCase()] || '').trim();
    const targetTerm = alias || rawName;
    if (normalizeSearchText(searchInput.value) === normalizeSearchText(targetTerm)) {
        searchInput.value = '';
    } else {
        searchInput.value = targetTerm;
    }
    renderArcaCloudTable();
}

function renderArcaCloudTable() {
    const tbody = document.getElementById('tbl-arca-cloud-body');
    if (!tbody) return;
    hideProvHealthTooltip();

    // Indexar mapa de salud en memoria por provider_key para tooltips sin inflar el HTML
    arcaHealthByKey = new Map();
    (arcaData || []).forEach(c => {
        const pk = c.provider_key || String(c.denominacion_emisor || '').trim().toLowerCase();
        if (pk && c.salud_proveedor && !arcaHealthByKey.has(pk)) {
            arcaHealthByKey.set(pk, c.salud_proveedor);
        }
    });

    const filterVal = document.getElementById('arca-cloud-filter') ? document.getElementById('arca-cloud-filter').value : 'all';
    const searchInput = document.getElementById('arca-cloud-search-provider');
    const searchTerm = normalizeSearchText(searchInput ? searchInput.value : '');

    let filtered = [...arcaData];

    if (filterVal === 'recibida') filtered = filtered.filter(c => c.factura_recibida);
    if (filterVal === 'no_recibida') filtered = filtered.filter(c => !c.factura_recibida);
    if (filterVal === 'pendiente') filtered = filtered.filter(c => !checkIsNC(c) && c.estado !== 'Pagado' && c.estado !== 'Anulada' && c.estado !== 'Descartada');
    if (filterVal === 'pagado') filtered = filtered.filter(c => !checkIsNC(c) && c.estado === 'Pagado');
    if (filterVal === 'anulada') filtered = filtered.filter(c => c.estado === 'Anulada');
    if (filterVal === 'nc') filtered = filtered.filter(c => checkIsNC(c));
    if (filterVal === 'nc_disponible') filtered = filtered.filter(c => checkIsNC(c) && c.estado !== 'Descartada' && c.estado !== 'Anulada' && Number(c.saldo_disponible || 0) > 0.009);
    if (filterVal === 'nc_aplicada') filtered = filtered.filter(c => checkIsNC(c) && (c.estado === 'Aplicada' || c.estado === 'Parcial' || c.estado === 'Pagado'));
    if (filterVal === 'nc_descartada') filtered = filtered.filter(c => checkIsNC(c) && c.estado === 'Descartada');
    if (filterVal === 'retroactiva') filtered = filtered.filter(c => c.es_retroactiva == 1);

    if (searchTerm) {
        filtered = filtered.filter(c => {
            const raw = normalizeSearchText(c.denominacion_emisor);
            const alias = normalizeSearchText(
                aliasMap[c.denominacion_emisor] ||
                aliasMap[(c.denominacion_emisor || '').toUpperCase()] ||
                aliasMap[(c.denominacion_emisor || '').toLowerCase()] ||
                ''
            );
            const cuit = normalizeSearchText(c.nro_doc_emisor || c.numero_documento_emisor);
            const tipoComp = normalizeSearchText(c.tipo_comprobante);
            const nroComp = normalizeSearchText(c.comprobante_fmt || c.nro_comprobante || c.numero_desde || c.comprobante);
            const cat = normalizeSearchText(c.categoria_pago);
            const fecha = normalizeSearchText(c.fecha_emision);
            const imp = normalizeSearchText(c.imp_total);
            const estado = normalizeSearchText(c.estado);
            const met = normalizeSearchText(c.metodo_pago);

            return raw.includes(searchTerm) ||
                alias.includes(searchTerm) ||
                cuit.includes(searchTerm) ||
                tipoComp.includes(searchTerm) ||
                nroComp.includes(searchTerm) ||
                cat.includes(searchTerm) ||
                fecha.includes(searchTerm) ||
                imp.includes(searchTerm) ||
                estado.includes(searchTerm) ||
                met.includes(searchTerm);
        });
    }

    // Actualizar contadores en los pills de semáforo antes de aplicar el filtro por color
    updateArcaHealthFilterCounts(filtered);

    if (arcaHealthFilter && arcaHealthFilter !== 'all') {
        filtered = filtered.filter(c => {
            const col = (c.salud_proveedor && c.salud_proveedor.color) ? c.salud_proveedor.color : 'gris';
            return col === arcaHealthFilter;
        });
    }

    if (arcaSortKey) {
        filtered.sort((a, b) => {
            let valA = a[arcaSortKey];
            let valB = b[arcaSortKey];
            if (typeof valA === 'string') valA = valA.toLowerCase();
            if (typeof valB === 'string') valB = valB.toLowerCase();
            if (valA < valB) return arcaSortDesc ? 1 : -1;
            if (valA > valB) return arcaSortDesc ? -1 : 1;
            return 0;
        });
    }

    if (filtered.length === 0) {
        tbody.innerHTML = `<tr><td colspan="8" style="text-align:center; color: #64748b; padding: 2rem;">
            No hay compras registradas para este filtro o búsqueda.
        </td></tr>`;
        return;
    }

    tbody.innerHTML = filtered.map(c => {
        const esNC = checkIsNC(c);
        const esRetro = c.es_retroactiva == 1;

        const ncTag = esNC ? ` <span class="badge" style="background: rgba(239, 68, 68, 0.14); color: #dc2626; border: 1px solid rgba(239, 68, 68, 0.3); font-weight: 700; font-size: 0.68rem; padding: 2px 5px;"><i class="fa-solid fa-file-invoice-dollar"></i> NC</span>` : '';
        const retroTag = esRetro ? ` <span class="badge" style="background: rgba(245, 158, 11, 0.15); color: #d97706; border: 1px solid rgba(245, 158, 11, 0.3); font-weight: 700; font-size: 0.68rem; padding: 2px 5px;"><i class="fa-solid fa-clock-rotate-left"></i> Retro</span>` : '';

        const recibida = c.factura_recibida
            ? `<span title="Factura física recibida" style="color: #059669; font-size: 1.1rem;"><i class="fa-solid fa-circle-check"></i></span>`
            : `<button class="btn btn-sm" style="font-size: 0.72rem; padding: 2px 7px; background: #f1f5f9; border: 1px solid #cbd5e1; color: #334155; cursor: pointer;" onclick="marcarRecibidaCloud(${c.id})" title="Marcar recibida"><i class="fa-solid fa-qrcode"></i> Recibir</button>`;

        let estadoBadge = '';
        let accionColContent = '';

        if (esNC) {
            const ncEstado = String(c.estado || 'Pendiente').trim();
            const saldoDisp = Number(c.saldo_disponible || 0);
            const montoApl = Number(c.monto_aplicado || 0);
            const apps = Array.isArray(c.nc_aplicaciones_facturas) ? c.nc_aplicaciones_facturas : [];
            const appsTitle = apps.length > 0
                ? apps.map(a => `FC ${a.comprobante || a.factura_id} (${formatCurrency(a.monto)})`).join(' | ')
                : '';

            if (ncEstado === 'Anulada') {
                const refComp = (c.anulacion_ref && c.anulacion_ref.comprobante) ? `FC ${c.anulacion_ref.comprobante}` : (c.motivo_descarte || 'Factura anulada');
                const anTitle = `Auto-cancelación 1:1 · Anula ${refComp} (no entra en stock NC)`;
                estadoBadge = `<span style="color: #64748b; font-weight: 800; font-size: 0.8rem;" title="${escapeHtml(anTitle)}"><i class="fa-solid fa-ban"></i> Anulada</span>`;
                accionColContent = `
                    <div style="display: flex; align-items: center; justify-content: center; gap: 6px;" title="${escapeHtml(anTitle)}">
                        <span class="badge" style="background: #f1f5f9; color: #475569; border: 1px solid #cbd5e1; font-weight: 700; font-size: 0.72rem; padding: 3px 8px; border-radius: 6px;">
                            ⊘ Anula ${escapeHtml(refComp)}
                        </span>
                        <button type="button" class="btn btn-sm" style="font-size: 0.72rem; padding: 3px 7px; background: #f8fafc; border: 1px solid #cbd5e1; color: #334155; cursor: pointer;" onclick="deshacerAnulacionCloud(${c.id})" title="Deshacer anulación (devuelve factura a Pendiente y NC al stock)">
                            <i class="fa-solid fa-rotate-left"></i>
                        </button>
                    </div>
                `;
            } else if (ncEstado === 'Descartada') {
                const motDesc = String(c.motivo_descarte || 'Fuera de registro contable').trim();
                estadoBadge = `<span style="color: #64748b; font-weight: 700; font-size: 0.8rem;" title="${escapeHtml(motDesc)}"><i class="fa-solid fa-ban"></i> Descartada</span>`;
                accionColContent = `
                    <div style="display: flex; align-items: center; justify-content: center; gap: 6px;">
                        <button type="button" onclick="openModalGestionNC(${c.id})" class="badge" style="background: #f1f5f9; color: #475569; border: 1px solid #cbd5e1; font-weight: 700; font-size: 0.72rem; padding: 3px 8px; border-radius: 6px; cursor: pointer;" title="Motivo: ${escapeHtml(motDesc)}&#10;Clic para ver detalle o restaurar">
                            🚫 Fuera de registro
                        </button>
                        <button type="button" class="btn btn-sm" style="font-size: 0.72rem; padding: 3px 7px; background: #f8fafc; border: 1px solid #cbd5e1; color: #334155; cursor: pointer;" onclick="restaurarNcCloud(${c.id})" title="Restaurar NC al stock disponible">
                            <i class="fa-solid fa-rotate-left"></i>
                        </button>
                    </div>
                `;
            } else if (ncEstado === 'Aplicada') {
                estadoBadge = `<span style="color: #0f766e; font-weight: 700; font-size: 0.8rem;" title="${escapeHtml(appsTitle)}"><i class="fa-solid fa-check-double"></i> Aplicada</span>`;
                accionColContent = `
                    <div style="display: flex; flex-direction: column; align-items: center; gap: 2px;" title="${escapeHtml(appsTitle)}">
                        <span class="badge" style="background: #f0fdfa; color: #0f766e; border: 1px solid #99f6e4; font-weight: 700; font-size: 0.74rem; padding: 3px 8px; border-radius: 6px;">
                            <i class="fa-solid fa-check-double"></i> NC Aplicada
                        </span>
                        ${apps.length > 0 ? `<small style="font-size: 0.68rem; color: #475569; font-weight: 600;">${escapeHtml(truncateText(apps.map(a => 'FC ' + (a.comprobante || a.factura_id)).join(', '), 26))}</small>` : ''}
                    </div>
                `;
            } else if (ncEstado === 'Parcial') {
                estadoBadge = `<span style="color: #0284c7; font-weight: 700; font-size: 0.8rem;" title="${escapeHtml(appsTitle)}"><i class="fa-solid fa-circle-half-stroke"></i> Parcial</span>`;
                accionColContent = `
                    <div style="display: flex; flex-direction: column; align-items: center; gap: 2px;" title="Aplicado: ${formatCurrency(montoApl)}&#10;Disponible: ${formatCurrency(saldoDisp)}${appsTitle ? '&#10;' + escapeHtml(appsTitle) : ''}">
                        <button type="button" onclick="openModalGestionNC(${c.id})" class="badge" style="background: #e0f2fe; color: #0369a1; border: 1px solid #7dd3fc; font-weight: 700; font-size: 0.74rem; padding: 3px 8px; border-radius: 6px; cursor: pointer;">
                            Stock: ${formatCurrency(saldoDisp)}
                        </button>
                        <small style="font-size: 0.68rem; color: #475569; font-weight: 600;">Aplicado: ${formatCurrency(montoApl)}</small>
                    </div>
                `;
            } else if (ncEstado === 'Pagado') {
                // NC histórica de meses anteriores (Ene-Jul)
                estadoBadge = `<span style="color: #059669; font-weight: 700; font-size: 0.8rem;"><i class="fa-solid fa-check"></i> Aplicada (Hist.)</span>`;
                accionColContent = `
                    <div style="display: flex; align-items: center; justify-content: center; gap: 6px;">
                        <button type="button" onclick="openModalGestionNC(${c.id})" class="badge" style="background: #ecfdf5; color: #047857; border: 1px solid #a7f3d0; font-weight: 700; font-size: 0.74rem; padding: 3px 8px; border-radius: 6px; cursor: pointer;" title="Clic para gestionar o descartar esta NC">
                            Histórica
                        </button>
                        <button class="btn btn-sm" style="font-size: 0.72rem; padding: 3px 7px; background: #f8fafc; border: 1px solid #cbd5e1; color: #334155; cursor: pointer;" onclick="despagarArcaCloud(${c.id})" title="Devolver NC al stock disponible">
                            <i class="fa-solid fa-rotate-left"></i>
                        </button>
                    </div>
                `;
            } else {
                estadoBadge = `<span style="color: #0f766e; font-weight: 700; font-size: 0.8rem;"><i class="fa-solid fa-boxes-stacked"></i> Stock NC</span>`;
                accionColContent = `
                    <button type="button" onclick="openModalGestionNC(${c.id})" class="badge" style="background: #f0fdfa; color: #0f766e; border: 1.5px solid #5eead4; font-weight: 700; font-size: 0.74rem; padding: 4px 10px; border-radius: 7px; cursor: pointer; transition: all 0.15s ease;" title="Clic para gestionar o descartar esta Nota de Crédito (fuera del registro contable)">
                        🏷️ Disp: ${formatCurrency(saldoDisp > 0 ? saldoDisp : c.imp_total)}
                    </button>
                `;
            }
        } else {
            if (c.estado === 'Anulada') {
                const refNc = (c.anulacion_ref && c.anulacion_ref.comprobante) ? `NC ${c.anulacion_ref.comprobante}` : (c.motivo_descarte || 'NC del mismo importe');
                const anTitle = `Factura anulada automáticamente por ${refNc} dentro del mismo mes ($ 0 a pagar)`;
                estadoBadge = `<span style="color: #64748b; font-weight: 800; font-size: 0.8rem;" title="${escapeHtml(anTitle)}"><i class="fa-solid fa-ban"></i> Anulada</span>`;
                accionColContent = `
                    <div style="display: flex; align-items: center; justify-content: center; gap: 6px;" title="${escapeHtml(anTitle)}">
                        <span class="badge" style="background: #f1f5f9; color: #475569; border: 1px solid #cbd5e1; font-weight: 700; font-size: 0.72rem; padding: 3px 8px; border-radius: 6px;">
                            ⊘ c/ ${escapeHtml(refNc)}
                        </span>
                        <button type="button" class="btn btn-sm" style="font-size: 0.72rem; padding: 3px 7px; background: #f8fafc; border: 1px solid #cbd5e1; color: #334155; cursor: pointer;" onclick="deshacerAnulacionCloud(${c.id})" title="Deshacer anulación (devuelve factura a Pendiente y NC al stock)">
                            <i class="fa-solid fa-rotate-left"></i>
                        </button>
                    </div>
                `;
            } else {
                estadoBadge = c.estado === 'Pagado'
                    ? `<span style="color: #059669; font-weight: 700; font-size: 0.8rem;"><i class="fa-solid fa-check"></i> Pagado</span>`
                    : `<span style="color: #d97706; font-weight: 600; font-size: 0.8rem;"><i class="fa-solid fa-clock"></i> Pendiente</span>`;

                if (c.estado !== 'Pagado') {
                    const provStock = Number(c.proveedor_nc_stock || 0);
                    const provStockOtros = Number(c.proveedor_nc_stock_otros_meses || 0);
                    let stockPill = '';
                    if (provStock > 0.01) {
                        stockPill = `<div style="margin-top: 3px;"><span class="badge" style="background: #f0fdfa; color: #0f766e; border: 1px solid #99f6e4; font-weight: 700; font-size: 0.68rem; padding: 1px 6px; border-radius: 5px;" title="Stock de Nota de Crédito disponible en este mes para este proveedor">🏷️ NC disp: ${formatCurrency(provStock)}</span></div>`;
                    } else if (provStockOtros > 0.01) {
                        stockPill = `<div style="margin-top: 3px;"><span class="badge" style="background: #f8fafc; color: #475569; border: 1px solid #cbd5e1; font-weight: 700; font-size: 0.66rem; padding: 1px 6px; border-radius: 5px;" title="Sin NC en este mes; tiene stock disponible en otros meses (activable en el modal de pago)">🏷️ NC otros meses: ${formatCurrency(provStockOtros)}</span></div>`;
                    }

                    accionColContent = `
                    <div style="display: flex; flex-direction: column; align-items: center;">
                        <button class="btn btn-sm" style="background: var(--primary-accent); color: #ffffff; border: none; font-weight: 700; border-radius: 8px; padding: 4px 12px; font-size: 0.8rem; cursor: pointer;" onclick="openModalPagarArca(${c.id})">
                            <i class="fa-solid fa-dollar-sign"></i> Pagar...
                        </button>
                        ${stockPill}
                    </div>
                `;
                } else {
                    const dets = Array.isArray(c.pagos_detalle) && c.pagos_detalle.length > 0
                        ? c.pagos_detalle
                        : [{ metodo: c.metodo_pago || 'Abonado', monto: c.imp_total, fecha_acreditacion: c.fecha_acreditacion || '' }];

                    const buildChequeSub = (fAcred) => {
                        if (!fAcred) return '';
                        const pend = isFutureIsoDate(fAcred);
                        const clr = pend ? '#b45309' : '#0e7490';
                        const bg = pend ? '#fffbeb' : '#ecfeff';
                        const brd = pend ? '#fde68a' : '#a5f3fc';
                        const lbl = pend ? `Acred. ${formatDateShortAR(fAcred)}` : `Acred. ${formatDateShortAR(fAcred)} ✓`;
                        return `<div style="margin-top: 2px;"><span style="background: ${bg}; color: ${clr}; border: 1px solid ${brd}; font-size: 0.66rem; font-weight: 700; padding: 1px 5px; border-radius: 5px;" title="Fecha de acreditación del cheque al proveedor">${lbl}</span></div>`;
                    };

                    let badgesHtml = '';
                    if (dets.length > 1) {
                        badgesHtml = `<div style="display: flex; flex-direction: column; gap: 3px; align-items: flex-end;">` +
                            dets.map(d => {
                                const mObj = getMetodoBadgeObj(d.metodo);
                                const fAc = d.fecha_acreditacion || (mObj.key === 'Cheque' ? (c.cheque_fecha_acreditacion || c.fecha_acreditacion || '') : '');
                                return `<div style="display: flex; flex-direction: column; align-items: flex-end;">
                                <span class="badge" style="background: ${mObj.bg}; color: ${mObj.color}; border: 1px solid ${mObj.border}; font-weight: 700; font-size: 0.71rem; padding: 2px 7px; border-radius: 6px; white-space: nowrap;">
                                    ${escapeHtml(mObj.label)}: ${formatCurrency(d.monto)}
                                </span>
                                ${mObj.key === 'Cheque' ? buildChequeSub(fAc) : ''}
                            </div>`;
                            }).join('') +
                            `</div>`;
                    } else {
                        const mObj = getMetodoBadgeObj(dets[0].metodo);
                        const fAc = dets[0].fecha_acreditacion || (mObj.key === 'Cheque' ? (c.cheque_fecha_acreditacion || c.fecha_acreditacion || '') : '');
                        badgesHtml = `<div style="display: flex; flex-direction: column; align-items: center;">
                        <span class="badge" style="background: ${mObj.bg}; color: ${mObj.color}; border: 1px solid ${mObj.border}; font-weight: 700; font-size: 0.76rem; padding: 3px 8px; border-radius: 6px;">
                            ${escapeHtml(mObj.label)}
                        </span>
                        ${mObj.key === 'Cheque' ? buildChequeSub(fAc) : ''}
                    </div>`;
                    }

                    accionColContent = `
                    <div style="display: flex; align-items: center; justify-content: center; gap: 6px;">
                        ${badgesHtml}
                        <button class="btn btn-sm" style="font-size: 0.72rem; padding: 3px 7px; background: #f8fafc; border: 1px solid #cbd5e1; color: #334155; cursor: pointer;" onclick="despagarArcaCloud(${c.id})" title="Deshacer Pago">
                            <i class="fa-solid fa-rotate-left"></i>
                        </button>
                    </div>
                `;
                }
            }
        }

        const supplierHtml = formatSupplierCell(c.denominacion_emisor);
        const catBadge = getCategoryBadge(c.categoria_pago);
        const esDescartada = esNC && c.estado === 'Descartada';
        const esAnulada = c.estado === 'Anulada';
        const esTachada = esDescartada || esAnulada;
        const rowBg = esTachada
            ? 'background: #f8fafc; opacity: 0.78;'
            : (esNC
                ? (c.estado === 'Aplicada' ? 'background: rgba(13, 148, 136, 0.04);' : 'background: rgba(239, 68, 68, 0.04);')
                : (c.estado === 'Pagado' ? 'background: rgba(5, 150, 105, 0.03);' : ''));
        const ivaStyle = esTachada
            ? 'text-align: right; color: #94a3b8; font-weight: 600; text-decoration: line-through;'
            : `text-align: right; color: ${esNC ? '#dc2626' : '#d97706'}; font-weight: 600;`;
        const totalStyle = esTachada
            ? 'text-align: right; font-weight: 800; font-size: 0.9rem; color: #94a3b8; text-decoration: line-through;'
            : `text-align: right; font-weight: 800; font-size: 0.9rem; color: ${esNC ? '#dc2626' : '#0f172a'};`;

        const hInfo = c.salud_proveedor || { color: 'gris', label: 'Proveedor eventual' };
        const hColor = hInfo.color || 'gris';
        const hKey = c.provider_key || String(c.denominacion_emisor || '').trim().toLowerCase();

        const rawFecha = String(c.fecha_emision || '-').trim();
        const displayFecha = rawFecha.length > 16 ? rawFecha.substring(0, 10) : rawFecha;
        const fechaTitleAttr = rawFecha !== displayFecha ? ` title="${escapeHtml(rawFecha)}"` : '';

        return `
            <tr style="${rowBg}">
                <td style="font-family: monospace; font-size: 0.82rem; width: 130px; max-width: 155px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;"${fechaTitleAttr}>${escapeHtml(displayFecha)}${retroTag}</td>
                <td>
                    <div class="prov-health-wrap">
                        <span class="prov-health-dot health-${escapeHtml(hColor)}"
                            data-health-pkey="${escapeHtml(hKey)}"
                            data-health-name="${escapeHtml(c.denominacion_emisor || '')}"
                            onmouseenter="showProvHealthTooltip(event, this)"
                            onmouseleave="hideProvHealthTooltip()"
                            onclick="filterArcaBySupplierFromHealth(event, this)"
                            aria-label="${escapeHtml(hInfo.label || 'Salud del proveedor')}"></span>
                        <div style="min-width: 0;">${supplierHtml}${ncTag}</div>
                    </div>
                </td>
                <td style="${ivaStyle}">${formatCurrency(c.total_iva)}</td>
                <td style="${totalStyle}">${formatCurrency(c.imp_total)}</td>
                <td style="text-align: center;">${catBadge}</td>
                <td style="text-align: center;">${recibida}</td>
                <td style="text-align: center;">${estadoBadge}</td>
                <td style="text-align: center; white-space: nowrap;">${accionColContent}</td>
            </tr>
        `;
    }).join('');
}

// ==========================================
// MODAL UNIVERSAL DE PAGO (PAGOS MÚLTIPLES + STOCK NC DEL PROVEEDOR)
// ==========================================

async function openModalPagarArca(id, denomFallback = '', totalFallback = 0) {
    const comp = (arcaData || []).find(x => x.id === id);
    const denom = comp ? (comp.denominacion_emisor || '') : denomFallback;
    const total = comp ? Number(comp.imp_total || 0) : Number(totalFallback || 0);
    const compFmt = comp && comp.comprobante_fmt ? ` · FC ${comp.comprobante_fmt}` : '';

    if (comp && checkIsNC(comp)) {
        showToast('Las Notas de Crédito no se pagan: se usan como stock al pagar facturas del mismo proveedor.', 'info');
        return;
    }
    if (comp && comp.estado === 'Anulada') {
        showToast('Esta factura fue anulada automáticamente por una NC del mismo importe. Si corresponde pagarla, primero deshacé la anulación.', 'info');
        return;
    }

    const round2 = (n) => Math.round((Number(n) || 0) * 100) / 100;
    const totalRounded = round2(total);
    const targetMes = (currentMonth && currentMonth !== 'all')
        ? currentMonth
        : (comp && comp.mes ? comp.mes : '');

    modalPagoState = {
        invoiceId: id,
        invoiceTotal: totalRounded,
        supplierName: denom,
        comprobante: compFmt,
        ncMes: targetMes || 'all',
        ncStockTotal: comp ? round2(comp.proveedor_nc_stock || 0) : 0,
        ncStockList: [],
        ncStockMesTotal: comp ? round2(comp.proveedor_nc_stock || 0) : 0,
        ncStockMesList: [],
        ncOtrosMesesTotal: comp ? round2(comp.proveedor_nc_stock_otros_meses || 0) : 0,
        ncOtrosMesesList: [],
        showOtrosMesesNc: false,
        lines: [{ metodo: 'Galicia', monto: totalRounded }]
    };

    document.getElementById('modal-pago-type').value = 'arca';
    document.getElementById('modal-pago-id').value = id;
    document.getElementById('modal-pago-title').textContent = 'Registrar Pago de Factura';
    document.getElementById('modal-pago-desc').textContent = `Proveedor: ${denom}${compFmt}`;
    document.getElementById('modal-pago-monto').textContent = `Total de la Factura: ${formatCurrency(totalRounded)}`;
    const suggestedCat = (comp && (comp.proveedor_sucursal === 'Pinamar' || comp.proveedor_sucursal === 'Leloir'))
        ? comp.proveedor_sucursal
        : ((currentSucursal === 'Pinamar' || currentSucursal === 'Leloir') ? currentSucursal : '');
    document.getElementById('modal-pago-categoria').value = suggestedCat;
    document.getElementById('modal-pago-fecha').value = new Date().toISOString().split('T')[0];

    // Mostrar modo múltiple y ocultar selector simple
    const singleBox = document.getElementById('modal-pago-single-container');
    const multiBox = document.getElementById('modal-pago-multi-container');
    const ncPanel = document.getElementById('modal-nc-stock-panel');
    const btnLiq = document.getElementById('btn-abrir-liquidacion-prov');
    if (singleBox) singleBox.style.display = 'none';
    if (multiBox) multiBox.style.display = 'block';
    if (btnLiq) btnLiq.style.display = 'inline-flex';
    if (ncPanel) {
        ncPanel.style.display = 'block';
        ncPanel.innerHTML = `<div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 0.6rem 0.85rem; font-size: 0.8rem; color: #475569; font-weight: 600;">
            <i class="fa-solid fa-spinner fa-spin"></i> Consultando stock de Notas de Crédito de este proveedor...
        </div>`;
    }

    renderPaymentSplitLines();
    document.getElementById('modal-pago-general').style.display = 'flex';

    // Consultar stock en vivo exclusivo del mismo proveedor (filtrado por mes seleccionado + detalle de otros meses)
    try {
        const mesQuery = targetMes ? `?mes=${encodeURIComponent(targetMes)}` : '';
        const res = await fetch(`/api/arca_compras/${id}/nc_disponibles${mesQuery}`);
        const data = await res.json();
        if (data && data.success && modalPagoState.invoiceId === id) {
            modalPagoState.ncMes = data.mes || targetMes || 'all';
            modalPagoState.ncStockMesTotal = round2(data.total_disponible || 0);
            modalPagoState.ncStockMesList = Array.isArray(data.ncs) ? data.ncs : [];
            modalPagoState.ncOtrosMesesTotal = round2(data.otros_meses_total || 0);
            modalPagoState.ncOtrosMesesList = Array.isArray(data.ncs_otros_meses) ? data.ncs_otros_meses : [];
            modalPagoState.showOtrosMesesNc = false;
            syncModalPagoActiveNcStock();
            renderModalNcStockPanel();
            renderPaymentSplitLines();
        }
    } catch (e) {
        console.error('Error consultando NC disponibles:', e);
        renderModalNcStockPanel();
    }
}

function syncModalPagoActiveNcStock() {
    const round2 = (n) => Math.round((Number(n) || 0) * 100) / 100;
    if (modalPagoState.showOtrosMesesNc) {
        modalPagoState.ncStockList = [
            ...(modalPagoState.ncStockMesList || []),
            ...(modalPagoState.ncOtrosMesesList || [])
        ];
        modalPagoState.ncStockTotal = round2(
            Number(modalPagoState.ncStockMesTotal || 0) + Number(modalPagoState.ncOtrosMesesTotal || 0)
        );
    } else {
        modalPagoState.ncStockList = [...(modalPagoState.ncStockMesList || [])];
        modalPagoState.ncStockTotal = round2(modalPagoState.ncStockMesTotal || 0);
    }
}

function toggleModalOtrosMesesNc() {
    const round2 = (n) => Math.round((Number(n) || 0) * 100) / 100;
    if (!modalPagoState.ncOtrosMesesList || modalPagoState.ncOtrosMesesList.length === 0) return;

    modalPagoState.showOtrosMesesNc = !modalPagoState.showOtrosMesesNc;
    syncModalPagoActiveNcStock();

    // Si desactivó otros meses y tenía asignada NC por encima del stock del mes, ajustar la línea limpiamente
    if (!modalPagoState.showOtrosMesesNc) {
        const stockNow = round2(modalPagoState.ncStockTotal || 0);
        const invTot = round2(modalPagoState.invoiceTotal || 0);
        const ncUsed = round2((modalPagoState.lines || [])
            .filter(l => l.metodo === 'Nota de Crédito')
            .reduce((acc, l) => acc + (Number(l.monto) || 0), 0));
        if (ncUsed > stockNow + 0.01) {
            const otherLines = (modalPagoState.lines || []).filter(l => l.metodo !== 'Nota de Crédito');
            if (stockNow <= 0.009) {
                modalPagoState.lines = otherLines.length > 0
                    ? otherLines
                    : [{ metodo: 'Galicia', monto: invTot }];
                if (modalPagoState.lines.length === 1) modalPagoState.lines[0].monto = invTot;
            } else {
                const rem = round2(Math.max(0, invTot - stockNow));
                const secMetodo = (otherLines[0] && otherLines[0].metodo) || 'Galicia';
                modalPagoState.lines = rem > 0.01
                    ? [{ metodo: 'Nota de Crédito', monto: stockNow }, { metodo: secMetodo, monto: rem }]
                    : [{ metodo: 'Nota de Crédito', monto: invTot }];
            }
        }
    }

    renderModalNcStockPanel();
    renderPaymentSplitLines();
}

function renderModalNcStockPanel() {
    const ncPanel = document.getElementById('modal-nc-stock-panel');
    if (!ncPanel) return;

    const stock = Number(modalPagoState.ncStockTotal || 0);
    const list = modalPagoState.ncStockList || [];
    const invTotal = Number(modalPagoState.invoiceTotal || 0);
    const otrosList = modalPagoState.ncOtrosMesesList || [];
    const otrosTotal = Number(modalPagoState.ncOtrosMesesTotal || 0);
    const hasOtros = otrosList.length > 0 && otrosTotal > 0.009;
    const showOtros = Boolean(modalPagoState.showOtrosMesesNc);
    const mesLabel = (modalPagoState.ncMes && modalPagoState.ncMes !== 'all') ? modalPagoState.ncMes : 'Todos los meses';

    const otrosToggleHtml = hasOtros ? `
        <div onclick="toggleModalOtrosMesesNc()" style="margin-top: 8px; padding: 0.45rem 0.65rem; border-radius: 8px; background: ${showOtros ? '#fef3c7' : '#ffffff'}; border: 1px solid ${showOtros ? '#f59e0b' : '#99f6e4'}; display: flex; align-items: center; justify-content: space-between; gap: 8px; cursor: pointer; font-size: 0.75rem; color: #0f172a; font-weight: 700;">
            <span style="display: flex; align-items: center; gap: 7px;">
                <input type="checkbox" ${showOtros ? 'checked' : ''} onclick="event.stopPropagation(); toggleModalOtrosMesesNc()" style="width: 15px; height: 15px; accent-color: #0d9488; cursor: pointer;">
                <span>${showOtros ? 'Mostrando también stock de otros meses' : 'Mostrar stock de otros meses'}</span>
            </span>
            <span style="color: ${showOtros ? '#b45309' : '#0f766e'}; font-weight: 800; white-space: nowrap;">+${otrosList.length} NC · ${formatCurrency(otrosTotal)}</span>
        </div>
    ` : '';

    if (stock > 0.009) {
        const usable = Math.min(stock, invTotal);
        const coversAll = stock >= invTotal - 0.01;
        const btnLabel = coversAll
            ? `Cubrir 100% con NC (${formatCurrency(usable)})`
            : `Usar stock NC (${formatCurrency(usable)}) + Resto`;
        const scopeTag = (modalPagoState.ncMes && modalPagoState.ncMes !== 'all')
            ? (showOtros ? `${mesLabel} + OTROS MESES` : `MES ${mesLabel}`)
            : 'TODOS LOS MESES';

        const ncItemsHtml = list.map(nc => {
            const otroTag = nc.es_otro_mes
                ? ` <span style="background: #fef3c7; color: #b45309; border: 1px solid #fcd34d; border-radius: 4px; padding: 0 4px; font-size: 0.64rem; font-weight: 800;">Otro mes · ${escapeHtml(nc.mes || '')}</span>`
                : '';
            return `
                <div style="display: flex; justify-content: space-between; align-items: center; gap: 6px; font-size: 0.74rem; color: #134e4a; padding: 3px 0; border-top: 1px dashed #99f6e4;">
                    <span><strong>${escapeHtml(nc.fecha_emision || '-')}</strong> · NC ${escapeHtml(nc.comprobante || nc.id)} ${nc.estado === 'Parcial' ? '(Parcial)' : ''}${otroTag}</span>
                    <strong>${formatCurrency(nc.saldo_disponible)}</strong>
                </div>
            `;
        }).join('');

        ncPanel.innerHTML = `
            <div style="background: #f0fdfa; border: 1.5px solid #5eead4; border-radius: 10px; padding: 0.75rem 0.9rem;">
                <div style="display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 6px;">
                    <div>
                        <div style="font-size: 0.72rem; font-weight: 800; text-transform: uppercase; color: #0f766e;">
                            <i class="fa-solid fa-boxes-stacked"></i> Stock NC · ${escapeHtml(scopeTag)} (${list.length} disp.)
                        </div>
                        <div style="font-size: 1.15rem; font-weight: 800; color: #0f172a;">
                            ${formatCurrency(stock)}
                        </div>
                    </div>
                    <button type="button" onclick="applyQuickNcStock()" style="background: #0d9488; color: #ffffff; border: none; border-radius: 8px; padding: 6px 11px; font-size: 0.78rem; font-weight: 700; cursor: pointer;">
                        <i class="fa-solid fa-wand-magic-sparkles"></i> ${btnLabel}
                    </button>
                </div>
                <div style="max-height: 98px; overflow-y: auto; margin-top: 4px;">
                    ${ncItemsHtml}
                </div>
                ${otrosToggleHtml}
            </div>
        `;
    } else if (hasOtros) {
        ncPanel.innerHTML = `
            <div style="background: #f8fafc; border: 1.5px solid #cbd5e1; border-radius: 10px; padding: 0.65rem 0.85rem;">
                <div style="font-size: 0.78rem; color: #334155; font-weight: 700;">
                    <i class="fa-solid fa-calendar-xmark" style="color: #64748b;"></i> Este proveedor no tiene Notas de Crédito disponibles en <strong>${escapeHtml(mesLabel)}</strong>.
                </div>
                ${otrosToggleHtml}
            </div>
        `;
    } else {
        ncPanel.innerHTML = `
            <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 0.55rem 0.85rem; font-size: 0.78rem; color: #475569; font-weight: 600;">
                <i class="fa-solid fa-circle-info" style="color: #94a3b8;"></i> Este proveedor no tiene Notas de Crédito disponibles en stock.
            </div>
        `;
    }
}

function applyQuickNcStock() {
    const round2 = (n) => Math.round((Number(n) || 0) * 100) / 100;
    const stock = round2(modalPagoState.ncStockTotal || 0);
    const invTotal = round2(modalPagoState.invoiceTotal || 0);
    if (stock <= 0.009) return;

    const ncToUse = round2(Math.min(stock, invTotal));
    const remainder = round2(invTotal - ncToUse);

    // Conservar método secundario previo si el usuario ya eligió uno (ej. Tarjeta crédito)
    const prevSecondary = (modalPagoState.lines || []).find(l => l.metodo !== 'Nota de Crédito')?.metodo || 'Tarjeta crédito';

    if (remainder <= 0.01) {
        modalPagoState.lines = [{ metodo: 'Nota de Crédito', monto: invTotal }];
    } else {
        modalPagoState.lines = [
            { metodo: 'Nota de Crédito', monto: ncToUse },
            { metodo: prevSecondary, monto: remainder }
        ];
    }
    renderPaymentSplitLines();
}

function addPaymentSplitLine() {
    const round2 = (n) => Math.round((Number(n) || 0) * 100) / 100;
    const assigned = round2((modalPagoState.lines || []).reduce((acc, l) => acc + (Number(l.monto) || 0), 0));
    const remaining = round2(Math.max(0, modalPagoState.invoiceTotal - assigned));

    const used = new Set((modalPagoState.lines || []).map(l => l.metodo));
    const candidates = ['Tarjeta crédito', 'Galicia', 'Efectivo', 'Mercado Pago', 'Cheque'];
    if (modalPagoState.ncStockTotal > 0.009 && !used.has('Nota de Crédito')) {
        candidates.unshift('Nota de Crédito');
    }
    const nextMethod = candidates.find(m => !used.has(m)) || 'Galicia';
    const initAmount = nextMethod === 'Nota de Crédito'
        ? round2(Math.min(remaining > 0 ? remaining : modalPagoState.ncStockTotal, modalPagoState.ncStockTotal))
        : (remaining > 0 ? remaining : 0);

    const newLine = { metodo: nextMethod, monto: initAmount };
    if (nextMethod === 'Cheque') newLine.fecha_acreditacion = '';
    modalPagoState.lines.push(newLine);
    renderPaymentSplitLines();
}

function removePaymentSplitLine(idx) {
    if (modalPagoState.lines.length <= 1) return;
    modalPagoState.lines.splice(idx, 1);
    renderPaymentSplitLines();
}

function onPaymentSplitMethodChange(idx, val) {
    if (!modalPagoState.lines[idx]) return;
    const prev = modalPagoState.lines[idx].metodo;
    modalPagoState.lines[idx].metodo = val;
    const round2 = (n) => Math.round((Number(n) || 0) * 100) / 100;
    // Si seleccionó Nota de Crédito y su monto actual supera el stock, ajustarlo automáticamente al stock
    if (val === 'Nota de Crédito' && modalPagoState.ncStockTotal > 0.009) {
        const curAmt = Number(modalPagoState.lines[idx].monto || 0);
        if (curAmt > modalPagoState.ncStockTotal) {
            const capped = round2(Math.min(modalPagoState.ncStockTotal, modalPagoState.invoiceTotal));
            modalPagoState.lines[idx].monto = capped;
            const rem = round2(modalPagoState.invoiceTotal - capped);
            if (rem > 0.01 && modalPagoState.lines.length === 1) {
                modalPagoState.lines.push({ metodo: 'Tarjeta crédito', monto: rem });
            }
            renderPaymentSplitLines();
            return;
        }
    }
    if (val === 'Cheque' || prev === 'Cheque') {
        if (val !== 'Cheque') delete modalPagoState.lines[idx].fecha_acreditacion;
        else if (!modalPagoState.lines[idx].fecha_acreditacion) modalPagoState.lines[idx].fecha_acreditacion = '';
        renderPaymentSplitLines();
        return;
    }
    updatePaymentSplitBalance();
}

function onPaymentSplitFechaAcredChange(idx, val) {
    if (!modalPagoState.lines[idx]) return;
    modalPagoState.lines[idx].fecha_acreditacion = val || '';
}

function onSinglePagoMethodChange() {
    const sel = document.getElementById('modal-pago-metodo');
    const step = document.getElementById('modal-pago-single-cheque-step');
    const inp = document.getElementById('modal-pago-single-fecha-acred');
    const isCheque = sel && sel.value === 'Cheque';
    if (step) step.style.display = isCheque ? 'block' : 'none';
    if (inp) {
        inp.required = isCheque;
        if (!isCheque) inp.value = '';
    }
}

function onPaymentSplitAmountInput(idx, rawVal) {
    if (!modalPagoState.lines[idx]) return;
    const val = parseFloat(rawVal);
    modalPagoState.lines[idx].monto = isNaN(val) ? 0 : val;
    updatePaymentSplitBalance();
}

function renderPaymentSplitLines() {
    const container = document.getElementById('modal-pago-lines');
    if (!container) return;

    const hasStock = Number(modalPagoState.ncStockTotal || 0) > 0.009;
    const hasOtrosOnly = !hasStock && Number(modalPagoState.ncOtrosMesesTotal || 0) > 0.009;
    const stockFmt = formatCurrency(modalPagoState.ncStockTotal || 0);
    const mesScopeTxt = (modalPagoState.ncMes && modalPagoState.ncMes !== 'all')
        ? (modalPagoState.showOtrosMesesNc ? `${modalPagoState.ncMes} + otros` : modalPagoState.ncMes)
        : '';
    const canRemove = modalPagoState.lines.length > 1;

    container.innerHTML = modalPagoState.lines.map((line, idx) => {
        const ncOptLabel = hasStock
            ? `🏷️ Nota de Crédito (Stock${mesScopeTxt ? ' ' + mesScopeTxt : ''}: ${stockFmt})`
            : (hasOtrosOnly
                ? `🏷️ Nota de Crédito (Sin stock en ${modalPagoState.ncMes} · activá otros meses)`
                : `🏷️ Nota de Crédito (Sin stock para este proveedor)`);
        const isCheque = line.metodo === 'Cheque';

        return `
            <div style="display: flex; flex-direction: column; gap: 6px;">
                <div style="display: grid; grid-template-columns: 1fr 145px ${canRemove ? '32px' : ''}; gap: 8px; align-items: center;">
                    <select class="form-control" onchange="onPaymentSplitMethodChange(${idx}, this.value)" style="width: 100%; padding: 0.5rem 0.6rem; border-radius: 8px; border: 1px solid #cbd5e1; font-weight: 700; font-size: 0.86rem; color: #0f172a; background: #ffffff;">
                        <option value="Galicia" ${line.metodo === 'Galicia' ? 'selected' : ''}>🟧 Banco Galicia</option>
                        <option value="Mercado Pago" ${line.metodo === 'Mercado Pago' ? 'selected' : ''}>🟦 Mercado Pago</option>
                        <option value="Efectivo" ${line.metodo === 'Efectivo' ? 'selected' : ''}>🟩 Efectivo / Caja Chica</option>
                        <option value="Tarjeta crédito" ${line.metodo === 'Tarjeta crédito' ? 'selected' : ''}>🟪 Tarjeta de Crédito</option>
                        <option value="Cheque" ${line.metodo === 'Cheque' ? 'selected' : ''}>🧾 Cheque</option>
                        <option value="Nota de Crédito" ${line.metodo === 'Nota de Crédito' ? 'selected' : ''} ${!hasStock ? 'disabled' : ''}>${ncOptLabel}</option>
                    </select>
                    <div style="position: relative;">
                        <span style="position: absolute; left: 9px; top: 50%; transform: translateY(-50%); color: #64748b; font-weight: 700; font-size: 0.85rem;">$</span>
                        <input type="number" step="0.01" min="0.01" value="${line.monto > 0 ? line.monto : ''}" oninput="onPaymentSplitAmountInput(${idx}, this.value)" placeholder="0.00" style="width: 100%; padding: 0.5rem 0.5rem 0.5rem 1.45rem; border-radius: 8px; border: 1px solid #cbd5e1; font-weight: 800; font-size: 0.88rem; color: #0f172a; text-align: right; box-sizing: border-box;" required>
                    </div>
                    ${canRemove ? `
                        <button type="button" onclick="removePaymentSplitLine(${idx})" title="Quitar método" style="background: #fef2f2; color: #dc2626; border: 1px solid #fecaca; border-radius: 8px; height: 34px; width: 32px; cursor: pointer; font-weight: 800;">
                            &times;
                        </button>
                    ` : ''}
                </div>
                ${isCheque ? `
                    <div style="background: #ecfeff; border: 1.5px solid #67e8f9; border-radius: 9px; padding: 0.6rem 0.8rem; display: flex; flex-direction: column; gap: 4px;">
                        <label style="font-size: 0.76rem; font-weight: 800; color: #0e7490; margin: 0;">
                            <i class="fa-solid fa-money-check-dollar"></i> Paso extra — Fecha de Acreditación al proveedor <span style="color: #dc2626;">*</span>:
                        </label>
                        <input type="date" value="${escapeHtml(line.fecha_acreditacion || '')}" onchange="onPaymentSplitFechaAcredChange(${idx}, this.value)" oninput="onPaymentSplitFechaAcredChange(${idx}, this.value)" style="width: 100%; padding: 0.45rem 0.55rem; border-radius: 7px; border: 1px solid #67e8f9; font-weight: 700; font-size: 0.84rem; color: #0f172a; background: #ffffff; box-sizing: border-box;" required>
                    </div>
                ` : ''}
            </div>
        `;
    }).join('');

    updatePaymentSplitBalance();
}

function updatePaymentSplitBalance() {
    const round2 = (n) => Math.round((Number(n) || 0) * 100) / 100;
    const totalFactura = round2(modalPagoState.invoiceTotal || 0);
    const sumAsignado = round2((modalPagoState.lines || []).reduce((acc, l) => acc + (Number(l.monto) || 0), 0));
    const restante = round2(totalFactura - sumAsignado);
    const ncUsado = round2((modalPagoState.lines || [])
        .filter(l => l.metodo === 'Nota de Crédito')
        .reduce((acc, l) => acc + (Number(l.monto) || 0), 0));

    const elSum = document.getElementById('modal-pago-sum-asignado');
    const elRest = document.getElementById('modal-pago-restante-badge');
    const elBar = document.getElementById('modal-pago-balance-bar');
    const elWarn = document.getElementById('modal-pago-nc-warning');

    if (elSum) elSum.textContent = formatCurrency(sumAsignado);

    if (elRest && elBar) {
        if (Math.abs(restante) <= 0.05) {
            elRest.innerHTML = `<span style="color: #059669;"><i class="fa-solid fa-circle-check"></i> Exacto ($ 0)</span>`;
            elBar.style.background = '#f0fdf4';
            elBar.style.borderColor = '#bbf7d0';
        } else if (restante > 0.05) {
            elRest.innerHTML = `<span style="color: #d97706;">Faltan: ${formatCurrency(restante)}</span>`;
            elBar.style.background = '#fffbeb';
            elBar.style.borderColor = '#fde68a';
        } else {
            elRest.innerHTML = `<span style="color: #dc2626;">Excede por: ${formatCurrency(Math.abs(restante))}</span>`;
            elBar.style.background = '#fef2f2';
            elBar.style.borderColor = '#fecaca';
        }
    }

    if (elWarn) {
        if (ncUsado > modalPagoState.ncStockTotal + 0.05) {
            const otrosHint = (!modalPagoState.showOtrosMesesNc && Number(modalPagoState.ncOtrosMesesTotal || 0) > 0.009)
                ? ` Podés tildar "Mostrar stock de otros meses" arriba (+${formatCurrency(modalPagoState.ncOtrosMesesTotal)}).`
                : '';
            elWarn.innerHTML = `<i class="fa-solid fa-triangle-exclamation"></i> El monto de Nota de Crédito (${formatCurrency(ncUsado)}) supera el stock disponible (${formatCurrency(modalPagoState.ncStockTotal)}).${otrosHint}`;
            elWarn.style.display = 'block';
            elWarn.style.background = '#fef2f2';
            elWarn.style.borderColor = '#fecaca';
            elWarn.style.color = '#b91c1c';
        } else if (ncUsado > 0.01 && modalPagoState.ncStockTotal > ncUsado + 0.01) {
            const sobrante = round2(modalPagoState.ncStockTotal - ncUsado);
            elWarn.innerHTML = `<i class="fa-solid fa-circle-info"></i> Se aplicarán ${formatCurrency(ncUsado)} del stock NC y quedarán <strong>${formatCurrency(sobrante)}</strong> disponibles para futuras facturas de este proveedor.`;
            elWarn.style.display = 'block';
            elWarn.style.background = '#f0fdfa';
            elWarn.style.borderColor = '#99f6e4';
            elWarn.style.color = '#0f766e';
        } else {
            elWarn.style.display = 'none';
            elWarn.style.background = '#fef2f2';
            elWarn.style.borderColor = '#fecaca';
            elWarn.style.color = '#b91c1c';
        }
    }
}

function openModalPagarMes() {
    const targetMonth = currentMonth && currentMonth !== 'all' ? currentMonth : '';
    if (!targetMonth) {
        showToast('Seleccione un mes específico en la barra superior para pagar el lote completo', 'error');
        return;
    }

    const pendientes = arcaData.filter(c => !checkIsNC(c) && c.estado !== 'Pagado' && c.estado !== 'Anulada' && c.estado !== 'Descartada');
    const totalPendiente = pendientes.reduce((acc, c) => acc + (c.imp_total || 0), 0);

    if (pendientes.length === 0) {
        showToast('No hay facturas pendientes para el mes seleccionado', 'info');
        return;
    }

    const sucScope = (currentSucursal === 'Pinamar' || currentSucursal === 'Leloir') ? currentSucursal : '';
    const sucSuffix = sucScope ? ` · ${sucScope}` : '';
    document.getElementById('modal-pago-type').value = 'arca_mes';
    document.getElementById('modal-pago-id').value = targetMonth;
    document.getElementById('modal-pago-title').textContent = `Pagar Mes Completo (${targetMonth}${sucSuffix})`;
    document.getElementById('modal-pago-desc').textContent = `Se marcarán como pagadas ${pendientes.length} facturas pendientes de ${targetMonth}${sucSuffix} (las NC se mantienen en stock)`;
    document.getElementById('modal-pago-monto').textContent = `Total del Lote: ${formatCurrency(totalPendiente)}`;
    document.getElementById('modal-pago-categoria').value = sucScope;
    document.getElementById('modal-pago-metodo').value = 'Galicia';
    document.getElementById('modal-pago-fecha').value = new Date().toISOString().split('T')[0];
    onSinglePagoMethodChange();

    const singleBox = document.getElementById('modal-pago-single-container');
    const multiBox = document.getElementById('modal-pago-multi-container');
    const ncPanel = document.getElementById('modal-nc-stock-panel');
    const btnLiq = document.getElementById('btn-abrir-liquidacion-prov');
    if (singleBox) singleBox.style.display = 'block';
    if (multiBox) multiBox.style.display = 'none';
    if (ncPanel) ncPanel.style.display = 'none';
    if (btnLiq) btnLiq.style.display = 'none';

    document.getElementById('modal-pago-general').style.display = 'flex';
}

function openModalPagarCuenta(id, prov, monto) {
    document.getElementById('modal-pago-type').value = 'cuenta';
    document.getElementById('modal-pago-id').value = id;
    document.getElementById('modal-pago-title').textContent = 'Pagar Cuenta Corriente';
    document.getElementById('modal-pago-desc').textContent = `Proveedor: ${prov}`;
    document.getElementById('modal-pago-monto').textContent = `Saldo a Abonar: ${formatCurrency(monto)}`;
    document.getElementById('modal-pago-categoria').value = '';
    document.getElementById('modal-pago-metodo').value = 'Galicia';
    document.getElementById('modal-pago-fecha').value = new Date().toISOString().split('T')[0];
    onSinglePagoMethodChange();

    const singleBox = document.getElementById('modal-pago-single-container');
    const multiBox = document.getElementById('modal-pago-multi-container');
    const ncPanel = document.getElementById('modal-nc-stock-panel');
    const btnLiq = document.getElementById('btn-abrir-liquidacion-prov');
    if (singleBox) singleBox.style.display = 'block';
    if (multiBox) multiBox.style.display = 'none';
    if (ncPanel) ncPanel.style.display = 'none';
    if (btnLiq) btnLiq.style.display = 'none';

    document.getElementById('modal-pago-general').style.display = 'flex';
}

function closeModalPagoGeneral() {
    document.getElementById('modal-pago-general').style.display = 'none';
}

// ==========================================
// MODAL: LIQUIDAR PROVEEDOR (TOTAL O PARCIAL + STOCK NC)
// ==========================================

let liquidacionState = {
    originInvoiceId: null,
    supplierName: '',
    supplierAlias: '',
    supplierCuit: '',
    supplierSucursal: '',
    mes: '',
    facturas: [],           // ordenadas de más antigua a más actual
    selectedFacturaIds: new Set(),
    ncsMes: [],             // stock disponible del mes seleccionado (default)
    ncsOtrosMeses: [],      // stock disponible de otros meses (opcional)
    incluirOtrosMesesNc: false,
    selectedNcIds: new Set(),
    usarStockNc: false,
    ncPanelOpen: false,
    lines: []               // [{ metodo: 'Galicia', monto: ..., fecha_acreditacion?: '' }]
};

function _liqRound2(n) {
    return Math.round((Number(n) || 0) * 100) / 100;
}

function getActiveLiquidacionNcs() {
    if (liquidacionState.incluirOtrosMesesNc) {
        return [...(liquidacionState.ncsMes || []), ...(liquidacionState.ncsOtrosMeses || [])];
    }
    return [...(liquidacionState.ncsMes || [])];
}

async function openModalLiquidarProveedor() {
    const originId = modalPagoState && modalPagoState.invoiceId ? Number(modalPagoState.invoiceId) : null;
    if (!originId) return;

    // Preservar categoría y fecha que el usuario ya haya elegido en el modal individual
    const prevCat = document.getElementById('modal-pago-categoria')?.value || '';
    const prevFecha = document.getElementById('modal-pago-fecha')?.value || new Date().toISOString().split('T')[0];

    closeModalPagoGeneral();

    const modal = document.getElementById('modal-liquidacion-proveedor');
    const loadingBox = document.getElementById('liq-loading-box');
    const formEl = document.getElementById('form-liquidacion-proveedor');
    if (!modal) return;

    liquidacionState = {
        originInvoiceId: originId,
        supplierName: modalPagoState.supplierName || '',
        supplierAlias: '',
        supplierCuit: '',
        supplierSucursal: '',
        mes: currentMonth || 'all',
        facturas: [],
        selectedFacturaIds: new Set(),
        ncsMes: [],
        ncsOtrosMeses: [],
        incluirOtrosMesesNc: false,
        selectedNcIds: new Set(),
        usarStockNc: false,
        ncPanelOpen: false,
        lines: []
    };

    document.getElementById('liq-prov-nombre').textContent = liquidacionState.supplierName || 'Cargando proveedor...';
    document.getElementById('liq-prov-meta').textContent = 'Consultando facturas pendientes y stock de NC...';
    const mesLabel = (currentMonth && currentMonth !== 'all') ? `Período: ${currentMonth}` : 'Todos los meses';
    const sucSuffix = (currentSucursal === 'Pinamar' || currentSucursal === 'Leloir') ? ` · ${currentSucursal}` : '';
    document.getElementById('liq-periodo-badge').textContent = `${mesLabel}${sucSuffix}`;

    if (formEl) formEl.style.display = 'none';
    if (loadingBox) {
        loadingBox.style.display = 'block';
        loadingBox.innerHTML = `<i class="fa-solid fa-spinner fa-spin" style="color: var(--primary-accent);"></i> Cargando facturas pendientes y stock de Notas de Crédito...`;
    }
    modal.style.display = 'flex';

    try {
        const qp = new URLSearchParams();
        if (currentMonth) qp.set('mes', currentMonth);
        if (currentSucursal && currentSucursal !== 'all') qp.set('sucursal', currentSucursal);
        const queryStr = qp.toString() ? `?${qp.toString()}` : '';

        const res = await fetch(`/api/arca_compras/${originId}/liquidacion_proveedor${queryStr}`);
        const data = await res.json();

        if (!data || !data.success) {
            if (loadingBox) {
                loadingBox.innerHTML = `<span style="color: #dc2626;"><i class="fa-solid fa-triangle-exclamation"></i> ${escapeHtml(data?.message || 'No se pudo cargar la liquidación del proveedor.')}</span>`;
            }
            return;
        }

        if (liquidacionState.originInvoiceId !== originId) return;

        liquidacionState.supplierName = data.denominacion_emisor || liquidacionState.supplierName;
        liquidacionState.supplierAlias = data.alias || '';
        liquidacionState.supplierCuit = data.nro_doc_emisor || '';
        liquidacionState.supplierSucursal = data.proveedor_sucursal || '';
        liquidacionState.mes = data.mes || currentMonth || 'all';
        liquidacionState.facturas = Array.isArray(data.facturas) ? data.facturas : [];
        liquidacionState.ncsMes = Array.isArray(data.ncs) ? data.ncs : [];
        liquidacionState.ncsOtrosMeses = Array.isArray(data.ncs_otros_meses) ? data.ncs_otros_meses : [];
        liquidacionState.incluirOtrosMesesNc = false;

        // Tildar todas las facturas pendientes del mes por defecto (Liquidación Total; destildar para Parcial)
        liquidacionState.selectedFacturaIds = new Set(liquidacionState.facturas.map(f => Number(f.id)));
        // Por defecto tildar solo las NCs del mes seleccionado
        liquidacionState.selectedNcIds = new Set(liquidacionState.ncsMes.map(nc => Number(nc.id)));
        // Si hay stock NC en el mes seleccionado, preseleccionar "Usando Stock de NC"
        liquidacionState.usarStockNc = liquidacionState.ncsMes.length > 0 && Number(data.nc_stock_total || 0) > 0.009;
        liquidacionState.ncPanelOpen = false;

        const displayProv = liquidacionState.supplierAlias
            ? `${liquidacionState.supplierAlias} (${liquidacionState.supplierName})`
            : liquidacionState.supplierName;
        const otrosMeta = liquidacionState.ncsOtrosMeses.length > 0
            ? ` (+${liquidacionState.ncsOtrosMeses.length} en otros meses)`
            : '';
        document.getElementById('liq-prov-nombre').textContent = displayProv;
        document.getElementById('liq-prov-meta').textContent = `CUIT: ${liquidacionState.supplierCuit || '-'} · ${liquidacionState.facturas.length} factura(s) pendiente(s) · ${liquidacionState.ncsMes.length} NC del mes${otrosMeta}`;
        const pLbl = (liquidacionState.mes && liquidacionState.mes !== 'all') ? `Período: ${liquidacionState.mes}` : 'Todos los meses';
        document.getElementById('liq-periodo-badge').textContent = `${pLbl}${sucSuffix}`;

        if (liquidacionState.facturas.length === 0) {
            if (loadingBox) {
                loadingBox.innerHTML = `<i class="fa-solid fa-circle-info" style="color: #64748b;"></i> Este proveedor no tiene facturas pendientes en el período seleccionado.`;
            }
            return;
        }

        const suggestedCat = prevCat
            || ((liquidacionState.supplierSucursal === 'Pinamar' || liquidacionState.supplierSucursal === 'Leloir') ? liquidacionState.supplierSucursal : '')
            || ((currentSucursal === 'Pinamar' || currentSucursal === 'Leloir') ? currentSucursal : '');
        document.getElementById('liq-categoria').value = suggestedCat;
        document.getElementById('liq-fecha-pago').value = prevFecha;

        const simInit = simulateLiquidacionAllocation();
        liquidacionState.lines = simInit.activeTotalToPay > 0.01
            ? [{ metodo: 'Galicia', monto: simInit.activeTotalToPay }]
            : [];

        if (loadingBox) loadingBox.style.display = 'none';
        if (formEl) formEl.style.display = 'block';

        renderLiquidacionUI(false);
    } catch (err) {
        console.error('Error cargando liquidación de proveedor:', err);
        if (loadingBox) {
            loadingBox.innerHTML = `<span style="color: #dc2626;"><i class="fa-solid fa-triangle-exclamation"></i> Error de conexión al cargar los comprobantes del proveedor.</span>`;
        }
    }
}

function closeModalLiquidarProveedor() {
    const modal = document.getElementById('modal-liquidacion-proveedor');
    if (modal) modal.style.display = 'none';
}

function volverAPagoIndividualDesdeLiquidacion() {
    const id = liquidacionState.originInvoiceId;
    closeModalLiquidarProveedor();
    if (id) openModalPagarArca(id);
}

/**
 * Simula en vivo exactamente el algoritmo del backend:
 *   1) Match exacto 1:1 (al centavo <= $0.005) entre NC elegible y factura seleccionada
 *   2) Cascada FIFO (NC más antigua -> factura más antigua)
 * Retorna totales SIN NC, CON NC, y el estado proyectado de cada NC ('Aplicada' / 'Parcial' / 'En stock').
 */
function simulateLiquidacionAllocation() {
    const selectedInvoices = (liquidacionState.facturas || [])
        .filter(f => liquidacionState.selectedFacturaIds.has(Number(f.id)))
        .sort((a, b) => {
            const cmp = String(a.fecha_emision || '').localeCompare(String(b.fecha_emision || ''));
            return cmp !== 0 ? cmp : (Number(a.id) - Number(b.id));
        });

    const totalSinNc = _liqRound2(selectedInvoices.reduce((acc, f) => acc + Number(f.imp_total || 0), 0));

    const allNcs = getActiveLiquidacionNcs();
    const allStockTotal = _liqRound2(allNcs.reduce((acc, nc) => acc + Number(nc.saldo_disponible || 0), 0));
    const otrosMesesTotal = _liqRound2((liquidacionState.ncsOtrosMeses || []).reduce((acc, nc) => acc + Number(nc.saldo_disponible || 0), 0));

    const invStates = selectedInvoices.map(f => ({
        id: Number(f.id),
        comprobante: f.comprobante || String(f.id),
        remaining: _liqRound2(f.imp_total || 0)
    }));

    const ncSimMap = {};
    const selectedNcStates = [];
    allNcs.forEach(nc => {
        const nid = Number(nc.id);
        const isSel = liquidacionState.selectedNcIds.has(nid);
        const saldo = _liqRound2(nc.saldo_disponible || 0);
        const st = {
            id: nid,
            nc,
            isSelected: isSel,
            saldoInicial: saldo,
            remaining: saldo,
            usedAmount: 0,
            isExactMatch: false,
            targets: []
        };
        ncSimMap[nid] = st;
        if (isSel && saldo > 0.009) {
            selectedNcStates.push(st);
        }
    });

    const selectedStockTotal = _liqRound2(selectedNcStates.reduce((acc, s) => acc + s.saldoInicial, 0));
    const exactMatchFacturaIds = new Set();

    // Simular siempre el escenario "Usando Stock NC" para mostrar la comparativa real en la tarjeta
    if (totalSinNc > 0.009 && selectedNcStates.length > 0) {
        // Fase 1: Exact Match 1:1 (al centavo)
        for (const ist of invStates) {
            if (ist.remaining <= 0.009) continue;
            const matchNc = selectedNcStates.find(
                nst => nst.usedAmount <= 0.001 && Math.abs(nst.remaining - ist.remaining) <= 0.005
            );
            if (matchNc) {
                const take = _liqRound2(Math.min(ist.remaining, matchNc.remaining));
                ist.remaining = _liqRound2(ist.remaining - take);
                matchNc.remaining = _liqRound2(matchNc.remaining - take);
                matchNc.usedAmount = _liqRound2(matchNc.usedAmount + take);
                matchNc.isExactMatch = true;
                matchNc.targets.push({ comprobante: ist.comprobante, monto: take });
                exactMatchFacturaIds.add(ist.id);
            }
        }

        // Fase 2: Cascada FIFO (NC más antigua -> factura más antigua)
        for (const ist of invStates) {
            if (ist.remaining <= 0.009) continue;
            for (const nst of selectedNcStates) {
                if (ist.remaining <= 0.009) break;
                if (nst.remaining <= 0.009) continue;
                const take = _liqRound2(Math.min(ist.remaining, nst.remaining));
                if (take <= 0) continue;
                ist.remaining = _liqRound2(ist.remaining - take);
                nst.remaining = _liqRound2(nst.remaining - take);
                nst.usedAmount = _liqRound2(nst.usedAmount + take);
                nst.targets.push({ comprobante: ist.comprobante, monto: take });
            }
        }
    }

    let ncAAplicar = 0;
    let aplicadasCount = 0;
    let parcialesCount = 0;

    Object.values(ncSimMap).forEach(st => {
        if (st.usedAmount > 0.009) {
            ncAAplicar = _liqRound2(ncAAplicar + st.usedAmount);
            if (st.remaining <= 0.01) {
                st.projectedStatus = 'Aplicada';
                aplicadasCount += 1;
            } else {
                st.projectedStatus = 'Parcial';
                parcialesCount += 1;
            }
        } else {
            st.projectedStatus = 'En stock';
        }
    });

    const totalConNc = _liqRound2(Math.max(0, totalSinNc - ncAAplicar));
    const desembolsoConNc = totalConNc <= 0.009 ? 0 : totalConNc;
    const activeTotalToPay = (liquidacionState.usarStockNc && selectedStockTotal > 0.009)
        ? desembolsoConNc
        : totalSinNc;
    const activeNcUsed = (liquidacionState.usarStockNc && selectedStockTotal > 0.009)
        ? ncAAplicar
        : 0;

    return {
        selectedCount: selectedInvoices.length,
        totalSinNc,
        totalConNc: desembolsoConNc,
        ncAAplicar,
        allStockTotal,
        otrosMesesTotal,
        selectedStockTotal,
        aplicadasCount,
        parcialesCount,
        ncSimMap,
        exactMatchFacturaIds,
        activeTotalToPay,
        activeNcUsed
    };
}

function syncLiqSingleLineToTotal(activeTotal) {
    if (activeTotal <= 0.009) {
        liquidacionState.lines = [];
        return;
    }
    if (!liquidacionState.lines || liquidacionState.lines.length === 0) {
        liquidacionState.lines = [{ metodo: 'Galicia', monto: activeTotal }];
    } else if (liquidacionState.lines.length === 1) {
        liquidacionState.lines[0].monto = activeTotal;
    }
}

function toggleLiquidacionFactura(id) {
    const numId = Number(id);
    if (liquidacionState.selectedFacturaIds.has(numId)) {
        liquidacionState.selectedFacturaIds.delete(numId);
    } else {
        liquidacionState.selectedFacturaIds.add(numId);
    }
    renderLiquidacionUI(true);
}

function selectAllLiquidacionFacturas() {
    liquidacionState.selectedFacturaIds = new Set((liquidacionState.facturas || []).map(f => Number(f.id)));
    renderLiquidacionUI(true);
}

function selectOnlyOriginLiquidacionFactura() {
    liquidacionState.selectedFacturaIds = new Set();
    if (liquidacionState.originInvoiceId) {
        liquidacionState.selectedFacturaIds.add(Number(liquidacionState.originInvoiceId));
    }
    renderLiquidacionUI(true);
}

function clearLiquidacionFacturas() {
    liquidacionState.selectedFacturaIds = new Set();
    renderLiquidacionUI(true);
}

function setLiquidacionUsarNc(usar) {
    const activeNcs = getActiveLiquidacionNcs();
    const hasAnyStock = activeNcs.length > 0;
    if (usar && !hasAnyStock) return;
    liquidacionState.usarStockNc = Boolean(usar);
    if (liquidacionState.usarStockNc && liquidacionState.selectedNcIds.size === 0 && hasAnyStock) {
        liquidacionState.selectedNcIds = new Set(activeNcs.map(nc => Number(nc.id)));
    }
    renderLiquidacionUI(true);
}

function toggleLiquidacionOtrosMesesNc() {
    const otros = liquidacionState.ncsOtrosMeses || [];
    if (otros.length === 0) return;

    liquidacionState.incluirOtrosMesesNc = !liquidacionState.incluirOtrosMesesNc;
    if (liquidacionState.incluirOtrosMesesNc) {
        // Incluir y tildar automáticamente las NCs de otros meses; si el mes no tenía stock, habilitar "Usando Stock de NC"
        otros.forEach(nc => liquidacionState.selectedNcIds.add(Number(nc.id)));
        if (!liquidacionState.usarStockNc && (liquidacionState.ncsMes || []).length === 0) {
            liquidacionState.usarStockNc = true;
        }
    } else {
        // Quitar las NCs de otros meses de la selección; si el mes actual no tiene NCs, volver a "Sin usar Stock NC"
        otros.forEach(nc => liquidacionState.selectedNcIds.delete(Number(nc.id)));
        if ((liquidacionState.ncsMes || []).length === 0) {
            liquidacionState.usarStockNc = false;
        }
    }
    renderLiquidacionUI(true);
}

function toggleLiquidacionNcPanel() {
    liquidacionState.ncPanelOpen = !liquidacionState.ncPanelOpen;
    const body = document.getElementById('liq-nc-list-body');
    const chev = document.getElementById('liq-nc-accordion-chevron');
    if (body) body.style.display = liquidacionState.ncPanelOpen ? 'block' : 'none';
    if (chev) chev.className = liquidacionState.ncPanelOpen ? 'fa-solid fa-chevron-up' : 'fa-solid fa-chevron-down';
}

function toggleLiquidacionNcItem(ncId) {
    const numId = Number(ncId);
    if (liquidacionState.selectedNcIds.has(numId)) {
        liquidacionState.selectedNcIds.delete(numId);
    } else {
        liquidacionState.selectedNcIds.add(numId);
    }
    renderLiquidacionUI(true);
}

function selectAllLiquidacionNcs() {
    liquidacionState.selectedNcIds = new Set(getActiveLiquidacionNcs().map(nc => Number(nc.id)));
    renderLiquidacionUI(true);
}

function clearLiquidacionNcs() {
    liquidacionState.selectedNcIds = new Set();
    renderLiquidacionUI(true);
}

function renderLiquidacionUI(autoSyncSingleLine = true) {
    const sim = simulateLiquidacionAllocation();
    if (autoSyncSingleLine) {
        syncLiqSingleLineToTotal(sim.activeTotalToPay);
    }

    // 1. Contador y lista de facturas ordenadas de más antigua a más actual
    const totalFcs = (liquidacionState.facturas || []).length;
    const counterEl = document.getElementById('liq-selected-counter');
    if (counterEl) {
        const modeTxt = sim.selectedCount === totalFcs && totalFcs > 0
            ? 'Total'
            : (sim.selectedCount > 0 ? 'Parcial' : 'Sin selección');
        counterEl.textContent = `${sim.selectedCount} de ${totalFcs} · ${modeTxt}`;
    }

    const listEl = document.getElementById('liq-facturas-list');
    if (listEl) {
        listEl.innerHTML = (liquidacionState.facturas || []).map(f => {
            const fid = Number(f.id);
            const checked = liquidacionState.selectedFacturaIds.has(fid);
            const isOrigin = fid === Number(liquidacionState.originInvoiceId);
            const isMatch = checked && liquidacionState.usarStockNc && sim.exactMatchFacturaIds.has(fid);
            const originBadge = isOrigin
                ? `<span style="background: #dbeafe; color: #1d4ed8; font-size: 0.65rem; font-weight: 800; padding: 1px 6px; border-radius: 5px;">Actual</span>`
                : '';
            const recBadge = f.factura_recibida
                ? `<span title="Factura física recibida" style="color: #059669; font-size: 0.72rem;"><i class="fa-solid fa-circle-check"></i></span>`
                : '';
            const matchBadge = isMatch
                ? `<span style="background: #ccfbf1; color: #0f766e; border: 1px solid #5eead4; font-size: 0.65rem; font-weight: 800; padding: 1px 6px; border-radius: 5px;" title="Coincide al centavo con una Nota de Crédito disponible">Match 1:1 NC</span>`
                : '';
            return `
                <div class="liq-invoice-row ${checked ? 'selected' : ''}" onclick="toggleLiquidacionFactura(${fid})">
                    <div style="display: flex; align-items: center; gap: 10px; min-width: 0;">
                        <input type="checkbox" ${checked ? 'checked' : ''} onclick="event.stopPropagation(); toggleLiquidacionFactura(${fid})" style="width: 17px; height: 17px; accent-color: #2563eb; cursor: pointer; flex-shrink: 0;">
                        <span style="font-family: monospace; font-size: 0.8rem; font-weight: 700; color: #334155; white-space: nowrap;">${escapeHtml(f.fecha_emision || '-')}</span>
                        <span style="font-size: 0.82rem; font-weight: 700; color: #0f172a; white-space: nowrap;">FC ${escapeHtml(f.comprobante || f.id)}</span>
                        ${originBadge}${recBadge}${matchBadge}
                    </div>
                    <span style="font-size: 0.88rem; font-weight: 800; color: #0f172a; white-space: nowrap;">${formatCurrencyExact(f.imp_total)}</span>
                </div>
            `;
        }).join('');
    }

    // 2. Tarjetas comparativas SIN Stock NC vs. CON Stock NC (por defecto solo del mes seleccionado)
    const activeNcs = getActiveLiquidacionNcs();
    const otrosNcs = liquidacionState.ncsOtrosMeses || [];
    const hasOtrosNcs = otrosNcs.length > 0 && sim.otrosMesesTotal > 0.009;
    const hasStock = activeNcs.length > 0 && sim.allStockTotal > 0.009;
    const mesScopeLabel = (liquidacionState.mes && liquidacionState.mes !== 'all')
        ? (liquidacionState.incluirOtrosMesesNc ? `${liquidacionState.mes} + otros` : liquidacionState.mes)
        : 'Todos';
    const cardSin = document.getElementById('liq-card-sin-nc');
    const cardCon = document.getElementById('liq-card-con-nc');
    const radioSin = document.getElementById('liq-radio-sin-nc');
    const radioCon = document.getElementById('liq-radio-con-nc');
    const lblCon = document.getElementById('liq-label-con-nc');

    if (cardSin) {
        cardSin.classList.toggle('active-plain', !liquidacionState.usarStockNc);
    }
    if (cardCon) {
        cardCon.classList.toggle('disabled-card', !hasStock);
        cardCon.classList.toggle('active-nc', hasStock && liquidacionState.usarStockNc);
    }
    if (radioSin) {
        radioSin.className = !liquidacionState.usarStockNc ? 'fa-solid fa-circle-dot' : 'fa-regular fa-circle';
    }
    if (radioCon) {
        radioCon.className = (hasStock && liquidacionState.usarStockNc) ? 'fa-solid fa-circle-dot' : 'fa-regular fa-circle';
    }
    if (lblCon) {
        lblCon.textContent = (liquidacionState.mes && liquidacionState.mes !== 'all')
            ? `Usando Stock NC (${mesScopeLabel})`
            : 'Usando Stock de NC';
    }

    const elTotSin = document.getElementById('liq-total-sin-nc');
    const elSubSin = document.getElementById('liq-sub-sin-nc');
    const elTotCon = document.getElementById('liq-total-con-nc');
    const elSubCon = document.getElementById('liq-sub-con-nc');
    const elPill = document.getElementById('liq-nc-ahorro-pill');

    if (elTotSin) elTotSin.textContent = formatCurrencyExact(sim.totalSinNc);
    if (elSubSin) {
        elSubSin.textContent = hasStock
            ? `Mantiene las ${activeNcs.length} NC en stock (${formatCurrency(sim.allStockTotal)})`
            : 'Pago directo de facturas seleccionadas';
    }

    if (hasStock) {
        if (elTotCon) elTotCon.textContent = formatCurrencyExact(sim.totalConNc);
        if (elPill) {
            if (sim.ncAAplicar > 0.009) {
                elPill.style.display = 'inline-block';
                elPill.textContent = `- ${formatCurrency(sim.ncAAplicar)} NC`;
            } else {
                elPill.style.display = 'none';
            }
        }
        if (elSubCon) {
            if (sim.selectedCount === 0) {
                elSubCon.textContent = `Stock NC (${mesScopeLabel}): ${formatCurrencyExact(sim.selectedStockTotal)}`;
            } else if (sim.selectedStockTotal <= 0.009) {
                elSubCon.textContent = `Sin NCs tildadas en el desplegable`;
            } else {
                const stateParts = [];
                if (sim.aplicadasCount > 0) stateParts.push(`${sim.aplicadasCount} NC → Aplicada`);
                if (sim.parcialesCount > 0) stateParts.push(`${sim.parcialesCount} NC → Parcial`);
                const stateTxt = stateParts.length > 0 ? stateParts.join(' · ') : 'Sin consumo';
                elSubCon.innerHTML = `<strong>${stateTxt}</strong>${sim.totalConNc <= 0.009 ? ' · Cubierto 100%' : ''}`;
            }
        }
    } else {
        if (elTotCon) elTotCon.textContent = formatCurrencyExact(sim.totalSinNc);
        if (elPill) elPill.style.display = 'none';
        if (elSubCon) {
            elSubCon.textContent = hasOtrosNcs
                ? `Sin NC en ${liquidacionState.mes} (hay ${formatCurrency(sim.otrosMesesTotal)} en otros meses)`
                : 'Este proveedor no tiene stock de NC disponible';
        }
    }

    // 2B. Toggle explícito para mostrar e incluir stock de NC de otros meses
    const otrosBar = document.getElementById('liq-otros-meses-bar');
    if (otrosBar) {
        if (hasOtrosNcs) {
            const incOtros = Boolean(liquidacionState.incluirOtrosMesesNc);
            otrosBar.style.display = 'block';
            otrosBar.innerHTML = `
                <div onclick="toggleLiquidacionOtrosMesesNc()" style="padding: 0.5rem 0.75rem; border-radius: 9px; background: ${incOtros ? '#fef3c7' : '#f8fafc'}; border: 1.5px solid ${incOtros ? '#f59e0b' : '#cbd5e1'}; display: flex; align-items: center; justify-content: space-between; gap: 8px; cursor: pointer; font-size: 0.76rem; color: #0f172a; font-weight: 700;">
                    <span style="display: flex; align-items: center; gap: 8px;">
                        <input type="checkbox" ${incOtros ? 'checked' : ''} onclick="event.stopPropagation(); toggleLiquidacionOtrosMesesNc()" style="width: 15px; height: 15px; accent-color: #0d9488; cursor: pointer;">
                        <span>${incOtros ? 'Incluyendo stock de NC de otros meses (priorizando mes actual)' : 'Mostrar e incluir stock de NC de otros meses'}</span>
                    </span>
                    <span style="color: ${incOtros ? '#b45309' : '#0f766e'}; font-weight: 800; white-space: nowrap;">+${otrosNcs.length} NC · ${formatCurrency(sim.otrosMesesTotal)}</span>
                </div>
            `;
        } else {
            otrosBar.style.display = 'none';
            otrosBar.innerHTML = '';
        }
    }

    // 3. Acordeón desplegable de NCs
    const accWrap = document.getElementById('liq-nc-accordion-wrap');
    if (accWrap) {
        if (hasStock && liquidacionState.usarStockNc) {
            accWrap.style.display = 'block';
            const selNcCnt = activeNcs.filter(nc => liquidacionState.selectedNcIds.has(Number(nc.id))).length;
            const totNcCnt = activeNcs.length;
            const titleEl = document.getElementById('liq-nc-accordion-title');
            const sumEl = document.getElementById('liq-nc-state-summary');
            const bodyEl = document.getElementById('liq-nc-list-body');
            const chevEl = document.getElementById('liq-nc-accordion-chevron');

            if (titleEl) titleEl.textContent = `Notas de Crédito a aplicar (${selNcCnt} de ${totNcCnt} tildadas · ${formatCurrencyExact(sim.ncAAplicar)})`;
            if (sumEl) {
                const badges = [];
                if (sim.aplicadasCount > 0) badges.push(`<span style="background:#0d9488; color:#ffffff; padding:1px 6px; border-radius:5px;">${sim.aplicadasCount} Aplicada</span>`);
                if (sim.parcialesCount > 0) badges.push(`<span style="background:#0284c7; color:#ffffff; padding:1px 6px; border-radius:5px;">${sim.parcialesCount} Parcial</span>`);
                sumEl.innerHTML = badges.join(' ');
            }
            if (bodyEl) bodyEl.style.display = liquidacionState.ncPanelOpen ? 'block' : 'none';
            if (chevEl) chevEl.className = liquidacionState.ncPanelOpen ? 'fa-solid fa-chevron-up' : 'fa-solid fa-chevron-down';

            const ncItemsEl = document.getElementById('liq-nc-items');
            if (ncItemsEl) {
                ncItemsEl.innerHTML = activeNcs.map(nc => {
                    const nid = Number(nc.id);
                    const st = sim.ncSimMap[nid];
                    const isChecked = st ? st.isSelected : false;
                    let projBadge = `<span style="background:#f1f5f9; color:#64748b; padding:1px 6px; border-radius:5px; font-weight:700; font-size:0.68rem;">En stock</span>`;
                    if (st && st.projectedStatus === 'Aplicada') {
                        projBadge = `<span style="background:#ccfbf1; color:#0f766e; border:1px solid #5eead4; padding:1px 6px; border-radius:5px; font-weight:800; font-size:0.68rem;">→ Aplicada</span>`;
                    } else if (st && st.projectedStatus === 'Parcial') {
                        projBadge = `<span style="background:#e0f2fe; color:#0369a1; border:1px solid #7dd3fc; padding:1px 6px; border-radius:5px; font-weight:800; font-size:0.68rem;" title="Se usarán ${formatCurrencyExact(st.usedAmount)} y sobran ${formatCurrencyExact(st.remaining)}">→ Parcial (usa ${formatCurrency(st.usedAmount)})</span>`;
                    }
                    const exactTag = (st && st.isExactMatch)
                        ? `<span style="background:#fef3c7; color:#b45309; padding:1px 5px; border-radius:4px; font-weight:800; font-size:0.65rem;">Match 1:1</span>`
                        : '';
                    const otroMesTag = nc.es_otro_mes
                        ? `<span style="background:#fef3c7; color:#b45309; border:1px solid #fcd34d; padding:1px 5px; border-radius:4px; font-weight:800; font-size:0.64rem;">Otro mes · ${escapeHtml(nc.mes || '')}</span>`
                        : '';
                    return `
                        <div class="liq-nc-item" onclick="toggleLiquidacionNcItem(${nid})">
                            <div style="display:flex; align-items:center; gap:7px; min-width:0; flex-wrap:wrap;">
                                <input type="checkbox" ${isChecked ? 'checked' : ''} onclick="event.stopPropagation(); toggleLiquidacionNcItem(${nid})" style="width:15px; height:15px; accent-color:#0d9488; cursor:pointer; flex-shrink:0;">
                                <span style="font-family:monospace; font-weight:700; color:#334155;">${escapeHtml(nc.fecha_emision || '-')}</span>
                                <span style="font-weight:700; color:#0f172a;">NC ${escapeHtml(nc.comprobante || nc.id)}</span>
                                ${otroMesTag}${exactTag}
                            </div>
                            <div style="display:flex; align-items:center; gap:7px; flex-shrink:0;">
                                <strong style="color:#0f172a;">${formatCurrencyExact(nc.saldo_disponible)}</strong>
                                ${projBadge}
                            </div>
                        </div>
                    `;
                }).join('');
            }
        } else {
            accWrap.style.display = 'none';
        }
    }

    // 4. Medios de pago reales vs. 100% cubierto con NC
    const bannerNc100 = document.getElementById('liq-covered-by-nc-banner');
    const payBox = document.getElementById('liq-payment-methods-box');
    const isCovered100 = sim.selectedCount > 0 && sim.activeTotalToPay <= 0.009 && sim.activeNcUsed > 0.009;

    if (bannerNc100) bannerNc100.style.display = isCovered100 ? 'block' : 'none';
    if (payBox) payBox.style.display = (sim.selectedCount > 0 && !isCovered100) ? 'block' : 'none';

    renderLiqPaymentLines(sim);
}

function addLiqPaymentLine() {
    const sim = simulateLiquidacionAllocation();
    const assigned = _liqRound2((liquidacionState.lines || []).reduce((acc, l) => acc + (Number(l.monto) || 0), 0));
    const remaining = _liqRound2(Math.max(0, sim.activeTotalToPay - assigned));

    const used = new Set((liquidacionState.lines || []).map(l => l.metodo));
    const candidates = ['Galicia', 'Tarjeta crédito', 'Efectivo', 'Mercado Pago', 'Cheque'];
    const nextMethod = candidates.find(m => !used.has(m)) || 'Galicia';

    const newLine = { metodo: nextMethod, monto: remaining > 0 ? remaining : 0 };
    if (nextMethod === 'Cheque') newLine.fecha_acreditacion = '';
    liquidacionState.lines.push(newLine);
    renderLiqPaymentLines(sim);
}

function removeLiqPaymentLine(idx) {
    if (liquidacionState.lines.length <= 1) return;
    liquidacionState.lines.splice(idx, 1);
    renderLiqPaymentLines(simulateLiquidacionAllocation());
}

function autoBalanceLastLiqLine() {
    const sim = simulateLiquidacionAllocation();
    if (!liquidacionState.lines || liquidacionState.lines.length === 0) return;
    const sumBeforeLast = _liqRound2(
        liquidacionState.lines.slice(0, -1).reduce((acc, l) => acc + (Number(l.monto) || 0), 0)
    );
    const needed = _liqRound2(Math.max(0, sim.activeTotalToPay - sumBeforeLast));
    liquidacionState.lines[liquidacionState.lines.length - 1].monto = needed;
    renderLiqPaymentLines(sim);
}

function onLiqMethodChange(idx, val) {
    if (!liquidacionState.lines[idx]) return;
    const prev = liquidacionState.lines[idx].metodo;
    liquidacionState.lines[idx].metodo = val;
    if (val === 'Cheque' || prev === 'Cheque') {
        if (val !== 'Cheque') delete liquidacionState.lines[idx].fecha_acreditacion;
        else if (!liquidacionState.lines[idx].fecha_acreditacion) liquidacionState.lines[idx].fecha_acreditacion = '';
        renderLiqPaymentLines(simulateLiquidacionAllocation());
        return;
    }
    updateLiqBalanceBar(simulateLiquidacionAllocation());
}

function onLiqAmountInput(idx, rawVal) {
    if (!liquidacionState.lines[idx]) return;
    const val = parseFloat(rawVal);
    liquidacionState.lines[idx].monto = isNaN(val) ? 0 : val;
    updateLiqBalanceBar(simulateLiquidacionAllocation());
}

function onLiqFechaAcredChange(idx, val) {
    if (!liquidacionState.lines[idx]) return;
    liquidacionState.lines[idx].fecha_acreditacion = val || '';
}

function renderLiqPaymentLines(sim) {
    const container = document.getElementById('liq-pago-lines');
    const btnAutoBal = document.getElementById('btn-liq-auto-balance');
    if (btnAutoBal) {
        btnAutoBal.style.display = (liquidacionState.lines || []).length > 1 ? 'inline-block' : 'none';
    }
    if (!container) return;

    const lines = liquidacionState.lines || [];
    const canRemove = lines.length > 1;

    container.innerHTML = lines.map((line, idx) => {
        const isCheque = line.metodo === 'Cheque';
        return `
            <div style="display: flex; flex-direction: column; gap: 6px;">
                <div style="display: grid; grid-template-columns: 1fr 155px ${canRemove ? '32px' : ''}; gap: 8px; align-items: center;">
                    <select class="form-control" onchange="onLiqMethodChange(${idx}, this.value)" style="width: 100%; padding: 0.5rem 0.6rem; border-radius: 8px; border: 1px solid #cbd5e1; font-weight: 700; font-size: 0.86rem; color: #0f172a; background: #ffffff;">
                        <option value="Galicia" ${line.metodo === 'Galicia' ? 'selected' : ''}>🟧 Banco Galicia</option>
                        <option value="Mercado Pago" ${line.metodo === 'Mercado Pago' ? 'selected' : ''}>🟦 Mercado Pago</option>
                        <option value="Efectivo" ${line.metodo === 'Efectivo' ? 'selected' : ''}>🟩 Efectivo / Caja Chica</option>
                        <option value="Tarjeta crédito" ${line.metodo === 'Tarjeta crédito' ? 'selected' : ''}>🟪 Tarjeta de Crédito</option>
                        <option value="Cheque" ${line.metodo === 'Cheque' ? 'selected' : ''}>🧾 Cheque</option>
                    </select>
                    <div style="position: relative;">
                        <span style="position: absolute; left: 9px; top: 50%; transform: translateY(-50%); color: #64748b; font-weight: 700; font-size: 0.85rem;">$</span>
                        <input type="number" step="0.01" min="0.01" value="${line.monto > 0 ? line.monto : ''}" oninput="onLiqAmountInput(${idx}, this.value)" placeholder="0.00" style="width: 100%; padding: 0.5rem 0.5rem 0.5rem 1.45rem; border-radius: 8px; border: 1px solid #cbd5e1; font-weight: 800; font-size: 0.88rem; color: #0f172a; text-align: right; box-sizing: border-box;">
                    </div>
                    ${canRemove ? `
                        <button type="button" onclick="removeLiqPaymentLine(${idx})" title="Quitar método" style="background: #fef2f2; color: #dc2626; border: 1px solid #fecaca; border-radius: 8px; height: 34px; width: 32px; cursor: pointer; font-weight: 800;">
                            &times;
                        </button>
                    ` : ''}
                </div>
                ${isCheque ? `
                    <div style="background: #ecfeff; border: 1.5px solid #67e8f9; border-radius: 9px; padding: 0.6rem 0.8rem; display: flex; flex-direction: column; gap: 4px;">
                        <label style="font-size: 0.76rem; font-weight: 800; color: #0e7490; margin: 0;">
                            <i class="fa-solid fa-money-check-dollar"></i> Paso extra — Fecha de Acreditación al proveedor <span style="color: #dc2626;">*</span>:
                        </label>
                        <input type="date" value="${escapeHtml(line.fecha_acreditacion || '')}" onchange="onLiqFechaAcredChange(${idx}, this.value)" oninput="onLiqFechaAcredChange(${idx}, this.value)" style="width: 100%; padding: 0.45rem 0.55rem; border-radius: 7px; border: 1px solid #67e8f9; font-weight: 700; font-size: 0.84rem; color: #0f172a; background: #ffffff; box-sizing: border-box;">
                    </div>
                ` : ''}
            </div>
        `;
    }).join('');

    updateLiqBalanceBar(sim);
}

function updateLiqBalanceBar(sim) {
    const target = _liqRound2(sim.activeTotalToPay || 0);
    const sumAsignado = _liqRound2((liquidacionState.lines || []).reduce((acc, l) => acc + (Number(l.monto) || 0), 0));
    const restante = _liqRound2(target - sumAsignado);

    const elSum = document.getElementById('liq-sum-asignado');
    const elRest = document.getElementById('liq-restante-badge');
    const elBar = document.getElementById('liq-balance-bar');
    const btnSub = document.getElementById('btn-confirmar-liquidacion');

    if (elSum) elSum.textContent = formatCurrencyExact(sumAsignado);
    if (elRest && elBar) {
        if (Math.abs(restante) <= 0.05) {
            elRest.innerHTML = `<span style="color: #059669;"><i class="fa-solid fa-circle-check"></i> Exacto ($ 0)</span>`;
            elBar.style.background = '#f0fdf4';
            elBar.style.borderColor = '#bbf7d0';
        } else if (restante > 0.05) {
            elRest.innerHTML = `<span style="color: #d97706;">Faltan: ${formatCurrencyExact(restante)}</span>`;
            elBar.style.background = '#fffbeb';
            elBar.style.borderColor = '#fde68a';
        } else {
            elRest.innerHTML = `<span style="color: #dc2626;">Excede por: ${formatCurrencyExact(Math.abs(restante))}</span>`;
            elBar.style.background = '#fef2f2';
            elBar.style.borderColor = '#fecaca';
        }
    }

    if (btnSub) {
        if (sim.selectedCount === 0) {
            btnSub.disabled = true;
            btnSub.style.opacity = '0.55';
            btnSub.innerHTML = `<i class="fa-solid fa-hand-pointer"></i> Seleccioná al menos una factura`;
        } else {
            const balanced = target <= 0.009 || Math.abs(restante) <= 0.05;
            btnSub.disabled = !balanced;
            btnSub.style.opacity = balanced ? '1' : '0.65';
            const fcTxt = `${sim.selectedCount} factura${sim.selectedCount === 1 ? '' : 's'}`;
            if (sim.activeNcUsed > 0.009 && target <= 0.009) {
                btnSub.innerHTML = `<i class="fa-solid fa-check-double"></i> Confirmar Liquidación (${fcTxt} · 100% con Stock NC)`;
            } else if (sim.activeNcUsed > 0.009) {
                btnSub.innerHTML = `<i class="fa-solid fa-check-double"></i> Confirmar Liquidación (${fcTxt} · ${formatCurrency(target)} + NC ${formatCurrency(sim.activeNcUsed)})`;
            } else {
                btnSub.innerHTML = `<i class="fa-solid fa-check-double"></i> Confirmar Liquidación (${fcTxt} · ${formatCurrency(target)})`;
            }
        }
    }
}

async function handleConfirmarLiquidacionProveedor(e) {
    e.preventDefault();
    const sim = simulateLiquidacionAllocation();
    if (sim.selectedCount === 0) {
        showToast('Seleccioná al menos una factura para liquidar', 'error');
        return;
    }

    const categoria = document.getElementById('liq-categoria')?.value || '';
    const fecha = document.getElementById('liq-fecha-pago')?.value || new Date().toISOString().split('T')[0];
    if (!categoria) {
        showToast('Debe seleccionar obligatoriamente una Categoría para Pago (Pinamar, Leloir o Socios)', 'error');
        document.getElementById('liq-categoria')?.focus();
        return;
    }

    const usarNc = Boolean(liquidacionState.usarStockNc && sim.selectedStockTotal > 0.009);
    const activeNcIdSet = new Set(getActiveLiquidacionNcs().map(nc => Number(nc.id)));
    const ncIdsSel = usarNc
        ? Array.from(liquidacionState.selectedNcIds).filter(id => activeNcIdSet.has(Number(id)))
        : [];

    let validLines = [];
    if (sim.activeTotalToPay > 0.05) {
        validLines = (liquidacionState.lines || [])
            .map(l => {
                const item = { metodo: l.metodo, monto: _liqRound2(l.monto) };
                if (l.metodo === 'Cheque') item.fecha_acreditacion = String(l.fecha_acreditacion || '').trim();
                return item;
            })
            .filter(l => l.monto > 0);

        if (validLines.length === 0) {
            showToast('Ingrese al menos un método de pago para cubrir el saldo a desembolsar', 'error');
            return;
        }
        const missingChequeDate = validLines.find(l => l.metodo === 'Cheque' && !l.fecha_acreditacion);
        if (missingChequeDate) {
            showToast('Para pagos con Cheque debe indicar obligatoriamente la Fecha de Acreditación al proveedor', 'error');
            return;
        }
        const sumAsignado = _liqRound2(validLines.reduce((acc, l) => acc + l.monto, 0));
        if (Math.abs(sumAsignado - sim.activeTotalToPay) > 0.05) {
            showToast(`La suma de los pagos (${formatCurrencyExact(sumAsignado)}) debe coincidir con el saldo a pagar (${formatCurrencyExact(sim.activeTotalToPay)})`, 'error');
            return;
        }
    }

    // Ordenar factura_ids igual que en pantalla (más antigua a más actual)
    const orderedFacturaIds = (liquidacionState.facturas || [])
        .filter(f => liquidacionState.selectedFacturaIds.has(Number(f.id)))
        .map(f => Number(f.id));

    const btn = document.getElementById('btn-confirmar-liquidacion');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Registrando liquidación...`;
    }

    try {
        const res = await fetch('/api/arca_compras/liquidar_proveedor', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                factura_ids: orderedFacturaIds,
                usar_stock_nc: usarNc,
                nc_ids_seleccionadas: usarNc ? ncIdsSel : [],
                incluir_otros_meses: Boolean(liquidacionState.incluirOtrosMesesNc),
                nc_mes: liquidacionState.mes || '',
                pagos: validLines,
                categoria_pago: categoria,
                fecha_pago: fecha
            })
        });
        const data = await res.json();
        if (data && data.success) {
            showToast(data.message || `Liquidación registrada (${orderedFacturaIds.length} facturas)`, 'success');
            closeModalLiquidarProveedor();
            fetchAllData();
        } else {
            showToast(data?.message || 'Error al registrar la liquidación', 'error');
            updateLiqBalanceBar(simulateLiquidacionAllocation());
        }
    } catch (ex) {
        console.error('Error al liquidar proveedor:', ex);
        showToast('Error de conexión al registrar la liquidación', 'error');
        updateLiqBalanceBar(simulateLiquidacionAllocation());
    }
}

async function handleConfirmarPagoGeneral(e) {
    e.preventDefault();
    const tipo = document.getElementById('modal-pago-type').value;
    const id = document.getElementById('modal-pago-id').value;
    const categoria = document.getElementById('modal-pago-categoria').value;
    const metodo = document.getElementById('modal-pago-metodo').value;
    const fecha = document.getElementById('modal-pago-fecha').value;
    const singleFechaAcred = (document.getElementById('modal-pago-single-fecha-acred')?.value || '').trim();
    const btn = document.getElementById('btn-confirmar-pago-gen');

    if (!categoria) {
        showToast('Debe seleccionar obligatoriamente una Categoría para Pago (Pinamar, Leloir o Socios)', 'error');
        document.getElementById('modal-pago-categoria').focus();
        return;
    }

    if (tipo === 'arca') {
        const round2 = (n) => Math.round((Number(n) || 0) * 100) / 100;
        const validLines = (modalPagoState.lines || [])
            .map(l => {
                const item = { metodo: l.metodo, monto: round2(l.monto) };
                if (l.metodo === 'Cheque') item.fecha_acreditacion = String(l.fecha_acreditacion || '').trim();
                return item;
            })
            .filter(l => l.monto > 0);

        if (validLines.length === 0) {
            showToast('Ingrese al menos un método de pago con monto mayor a $ 0', 'error');
            return;
        }
        const missingChequeDate = validLines.find(l => l.metodo === 'Cheque' && !l.fecha_acreditacion);
        if (missingChequeDate) {
            showToast('Para pagos con Cheque debe indicar obligatoriamente la Fecha de Acreditación al proveedor', 'error');
            return;
        }
        const sumAsignado = round2(validLines.reduce((acc, l) => acc + l.monto, 0));
        if (Math.abs(sumAsignado - modalPagoState.invoiceTotal) > 0.05) {
            showToast(`La suma de los pagos (${formatCurrency(sumAsignado)}) debe coincidir exactamente con el total de la factura (${formatCurrency(modalPagoState.invoiceTotal)})`, 'error');
            return;
        }
        const ncUsado = round2(validLines.filter(l => l.metodo === 'Nota de Crédito').reduce((acc, l) => acc + l.monto, 0));
        if (ncUsado > modalPagoState.ncStockTotal + 0.05) {
            showToast(`El monto de NC (${formatCurrency(ncUsado)}) supera el stock disponible de este proveedor (${formatCurrency(modalPagoState.ncStockTotal)})`, 'error');
            return;
        }

        btn.disabled = true;
        btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Registrando...`;

        try {
            const res = await fetch(`/api/arca_compras/${id}/marcar_pago`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    pagos: validLines,
                    categoria_pago: categoria,
                    fecha_pago: fecha,
                    incluir_otros_meses: Boolean(modalPagoState.showOtrosMesesNc),
                    nc_mes: modalPagoState.ncMes || ''
                })
            });
            const data = await res.json();
            if (data.success) {
                const ncCount = (data.nc_aplicaciones || []).length;
                const extraMsg = ncCount > 0 ? ` · ${ncCount} NC actualizada(s) a Aplicada/Parcial` : '';
                const acredMsg = data.fecha_acreditacion ? ` · Acred. ${formatDateShortAR(data.fecha_acreditacion)}` : '';
                showToast(`Pago registrado (${categoria} · ${data.metodo_pago}${acredMsg})${extraMsg}`, 'success');
                closeModalPagoGeneral();
                fetchAllData();
            } else {
                showToast(data.message || 'Error al registrar pago', 'error');
            }
        } catch (ex) {
            showToast('Error de conexión al registrar pago', 'error');
        } finally {
            btn.disabled = false;
            btn.innerHTML = `<i class="fa-solid fa-check"></i> Confirmar y Registrar Pago`;
        }
        return;
    }

    if (metodo === 'Cheque' && !singleFechaAcred) {
        showToast('Para pagos con Cheque debe indicar obligatoriamente la Fecha de Acreditación al proveedor', 'error');
        const inp = document.getElementById('modal-pago-single-fecha-acred');
        if (inp) inp.focus();
        return;
    }

    btn.disabled = true;
    btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Registrando...`;

    try {
        if (tipo === 'arca_mes') {
            const sucScope = (currentSucursal === 'Pinamar' || currentSucursal === 'Leloir') ? currentSucursal : '';
            const res = await fetch('/api/test/marcar_mes_pagado', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    mes: id,
                    metodo_pago: metodo,
                    categoria_pago: categoria,
                    fecha_pago: fecha,
                    fecha_acreditacion: metodo === 'Cheque' ? singleFechaAcred : '',
                    sucursal: sucScope
                })
            });
            const data = await res.json();
            if (data.success) {
                showToast(data.message || 'Mes completo pagado exitosamente', 'success');
                closeModalPagoGeneral();
                fetchAllData();
            } else {
                showToast(data.message || 'Error al pagar mes', 'error');
            }
        } else if (tipo === 'cuenta') {
            const res = await fetch('/api/cuentas_por_pagar/registrar_pago', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    id: id,
                    medio_pago: metodo,
                    categoria_pago: categoria,
                    fecha_pago: fecha,
                    fecha_acreditacion: metodo === 'Cheque' ? singleFechaAcred : ''
                })
            });
            const data = await res.json();
            if (data.success) {
                showToast(`Cuenta pagada (${categoria} - ${metodo})`, 'success');
                closeModalPagoGeneral();
                fetchAllData();
            } else {
                showToast(data.error || 'Error al registrar pago', 'error');
            }
        }
    } catch (ex) {
        showToast('Error de conexión al registrar pago', 'error');
    } finally {
        btn.disabled = false;
        btn.innerHTML = `<i class="fa-solid fa-check"></i> Confirmar y Registrar Pago`;
    }
}

async function despagarArcaCloud(id) {
    try {
        const res = await fetch(`/api/arca_compras/${id}/desmarcar_pago`, { method: 'POST' });
        const data = await res.json();
        if (data.success) {
            showToast(data.message || 'Pago desmarcado', 'info');
            fetchAllData();
        } else {
            showToast(data.message || 'No se pudo desmarcar el pago', 'error');
        }
    } catch (e) {
        showToast('Error al desmarcar pago', 'error');
    }
}

async function deshacerAnulacionCloud(id) {
    if (!confirm('¿Deshacer la anulación automática de este par (Factura ↔ NC)? La factura volverá a Pendiente y la NC al stock disponible.')) return;
    try {
        const res = await fetch(`/api/arca_compras/${id}/deshacer_anulacion`, { method: 'POST' });
        const data = await res.json();
        if (data.success) {
            showToast(data.message || 'Anulación deshecha', 'info');
            fetchAllData();
        } else {
            showToast(data.message || 'No se pudo deshacer la anulación', 'error');
        }
    } catch (e) {
        showToast('Error al deshacer anulación', 'error');
    }
}

// ==========================================
// MODAL GESTIONAR / DESCARTAR NOTA DE CRÉDITO
// ==========================================

let currentGestionNcId = null;

function openModalGestionNC(id) {
    const nc = (arcaData || []).find(x => x.id === id);
    if (!nc || !checkIsNC(nc)) return;

    currentGestionNcId = id;
    const modal = document.getElementById('modal-gestion-nc');
    if (!modal) return;

    const compFmt = nc.comprobante_fmt ? `NC ${nc.comprobante_fmt}` : `NC #${nc.id}`;
    document.getElementById('modal-nc-id').value = id;
    document.getElementById('modal-nc-prov').textContent = nc.denominacion_emisor || '-';
    document.getElementById('modal-nc-meta').textContent = `${compFmt} · Emitida el ${nc.fecha_emision || '-'} · CUIT ${nc.nro_doc_emisor || '-'}`;
    document.getElementById('modal-nc-monto').textContent = `Importe NC: ${formatCurrency(nc.imp_total)}`;

    const formDiscard = document.getElementById('form-descartar-nc');
    const boxDescartada = document.getElementById('modal-nc-descartada-actions');
    const boxBloqueada = document.getElementById('modal-nc-bloqueada-info');

    if (formDiscard) formDiscard.style.display = 'none';
    if (boxDescartada) boxDescartada.style.display = 'none';
    if (boxBloqueada) boxBloqueada.style.display = 'none';

    const ncEstado = String(nc.estado || 'Pendiente').trim();
    if (ncEstado === 'Descartada') {
        const mot = nc.motivo_descarte || 'Omitida / Fuera de registro contable';
        const elMot = document.getElementById('modal-nc-motivo-actual');
        if (elMot) {
            elMot.innerHTML = `<i class="fa-solid fa-ban" style="color: #64748b;"></i> Esta NC está <strong>Descartada (Fuera de registro contable)</strong>.<br><span style="color: #475569; font-weight: 500;">Motivo registrado: ${escapeHtml(mot)}</span>`;
        }
        if (boxDescartada) boxDescartada.style.display = 'block';
    } else if ((ncEstado === 'Parcial' || ncEstado === 'Aplicada') && Number(nc.monto_aplicado || 0) > 0) {
        const apps = Array.isArray(nc.nc_aplicaciones_facturas) ? nc.nc_aplicaciones_facturas : [];
        const refs = apps.length > 0
            ? apps.map(a => `<strong>FC ${escapeHtml(a.comprobante || a.factura_id)}</strong> (${formatCurrency(a.monto)})`).join(', ')
            : 'una factura pagada';
        const elMsg = document.getElementById('modal-nc-bloqueada-msg');
        if (elMsg) {
            elMsg.innerHTML = `<i class="fa-solid fa-circle-exclamation"></i> Esta Nota de Crédito tiene <strong>${formatCurrency(nc.monto_aplicado)}</strong> ya aplicados a ${refs}.<br>Para poder descartarla fuera del registro contable, primero deshacé el pago de esa(s) factura(s).`;
        }
        if (boxBloqueada) boxBloqueada.style.display = 'block';
    } else {
        document.getElementById('nc-discard-motivo').value = 'Error técnico';
        document.getElementById('nc-discard-detalle').value = '';
        if (formDiscard) formDiscard.style.display = 'block';
    }

    modal.style.display = 'flex';
}

function closeModalGestionNC() {
    const modal = document.getElementById('modal-gestion-nc');
    if (modal) modal.style.display = 'none';
    currentGestionNcId = null;
}

async function handleConfirmDescartarNC(e) {
    e.preventDefault();
    const id = document.getElementById('modal-nc-id').value;
    const motivoBase = document.getElementById('nc-discard-motivo').value || 'Error técnico';
    const detalle = (document.getElementById('nc-discard-detalle').value || '').trim();
    const motivoFinal = detalle ? `${motivoBase}: ${detalle}` : motivoBase;
    const btn = document.getElementById('btn-confirm-descartar-nc');

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Descartando...`;
    }

    try {
        const res = await fetch(`/api/arca_compras/${id}/descartar_nc`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ motivo: motivoFinal })
        });
        const data = await res.json();
        if (data.success) {
            showToast(data.message || 'Nota de Crédito descartada fuera del registro contable', 'success');
            closeModalGestionNC();
            fetchAllData();
        } else {
            showToast(data.message || 'No se pudo descartar la Nota de Crédito', 'error');
        }
    } catch (err) {
        showToast('Error de conexión al descartar la NC', 'error');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = `<i class="fa-solid fa-ban"></i> Descartar NC (Fuera de registro)`;
        }
    }
}

async function handleConfirmRestaurarNC() {
    if (!currentGestionNcId) return;
    await restaurarNcCloud(currentGestionNcId);
    closeModalGestionNC();
}

async function restaurarNcCloud(id) {
    try {
        const res = await fetch(`/api/arca_compras/${id}/restaurar_nc`, { method: 'POST' });
        const data = await res.json();
        if (data.success) {
            showToast(data.message || 'Nota de Crédito restaurada al stock disponible', 'success');
            fetchAllData();
        } else {
            showToast(data.message || 'No se pudo restaurar la NC', 'error');
        }
    } catch (err) {
        showToast('Error de conexión al restaurar la NC', 'error');
    }
}

async function marcarRecibidaCloud(id) {
    try {
        await fetch(`/api/arca_compras/${id}/marcar_recibida`, { method: 'POST' });
        showToast('Factura marcada como recibida', 'success');
        fetchArcaComprasCloud();
    } catch (e) {
        showToast('Error al marcar recibida', 'error');
    }
}

// ==========================================
// EXCEL EXPORT & IMPORT CLOUD
// ==========================================

function exportarArcaExcelCloud() {
    const query = buildPeriodSucursalQuery();
    showToast('Generando archivo Excel...', 'info');
    window.location.href = '/api/arca_compras/export_excel' + query;
}

function triggerImportArcaExcelCloud() {
    const input = document.getElementById('input-import-excel-cloud');
    if (input) {
        input.value = '';
        input.click();
    }
}

async function handleImportArcaExcelCloud(event) {
    const file = event.target.files && event.target.files[0];
    if (!file) return;

    showToast('Subiendo e importando Excel...', 'info');
    const formData = new FormData();
    formData.append('file', file);

    try {
        const res = await fetch('/api/arca_compras/import_excel', {
            method: 'POST',
            body: formData
        });
        const data = await res.json();
        if (data.success) {
            showToast(data.message || 'Excel importado exitosamente', 'success');
            fetchAllData();
        } else {
            showToast('Error al importar Excel: ' + (data.message || 'Desconocido'), 'error');
        }
    } catch (e) {
        showToast('Error de conexión al importar Excel', 'error');
    } finally {
        event.target.value = '';
    }
}

// ==========================================
// TAB 2: CUENTAS POR PAGAR
// ==========================================

let cuentasPagarData = [];

async function fetchCuentasPagarCloud() {
    try {
        const param = buildPeriodSucursalQuery();
        const res = await fetch('/api/cuentas_por_pagar' + param);
        const data = await res.json();
        cuentasPagarData = data.cuentas || [];
        renderCuentasPagarTable();
    } catch (e) {
        console.error("Error cargando cuentas por pagar:", e);
    }
}

function filterCuentasPagarCloud(search) {
    renderCuentasPagarTable();
}

function renderCuentasPagarTable() {
    const tbody = document.getElementById('tbl-cuentas-cloud-body');
    if (!tbody) return;

    const searchInput = document.getElementById('cuentas-cloud-search-provider');
    const searchTerm = normalizeSearchText(searchInput ? searchInput.value : '');

    let filtered = [...cuentasPagarData];

    if (searchTerm) {
        filtered = filtered.filter(r => {
            const prov = normalizeSearchText(r.proveedor_nombre);
            const alias = normalizeSearchText(
                aliasMap[r.proveedor_nombre] ||
                aliasMap[(r.proveedor_nombre || '').toUpperCase()] ||
                aliasMap[(r.proveedor_nombre || '').toLowerCase()] ||
                ''
            );
            const fac = normalizeSearchText(r.factura_numero);
            const cat = normalizeSearchText(r.categoria_pago);
            const medio = normalizeSearchText(r.medio_pago);
            const fecha = normalizeSearchText(r.fecha);
            const monto = normalizeSearchText(r.monto_total);
            const estado = normalizeSearchText(r.estado);

            return prov.includes(searchTerm) ||
                alias.includes(searchTerm) ||
                fac.includes(searchTerm) ||
                cat.includes(searchTerm) ||
                medio.includes(searchTerm) ||
                fecha.includes(searchTerm) ||
                monto.includes(searchTerm) ||
                estado.includes(searchTerm);
        });
    }

    if (filtered.length === 0) {
        tbody.innerHTML = `<tr><td colspan="7" style="text-align:center; color: #64748b; padding: 2rem;">No hay cuentas por pagar registradas para este filtro o búsqueda.</td></tr>`;
        return;
    }

    tbody.innerHTML = filtered.map(r => {
        const isPagado = r.estado === 'Pagado';
        const estadoBadge = isPagado
            ? `<span style="color: #059669; font-weight: 700;"><i class="fa-solid fa-check"></i> Pagado</span>`
            : `<span style="color: #d97706; font-weight: 600;"><i class="fa-solid fa-clock"></i> Pendiente</span>`;

        let actionBtn = '';
        if (isPagado) {
            const mObj = getMetodoBadgeObj(r.medio_pago || 'Abonado');
            const fAcred = r.fecha_acreditacion || '';
            const acredHtml = (mObj.key === 'Cheque' && fAcred)
                ? `<div style="margin-top: 2px;"><span style="background: ${isFutureIsoDate(fAcred) ? '#fffbeb' : '#ecfeff'}; color: ${isFutureIsoDate(fAcred) ? '#b45309' : '#0e7490'}; border: 1px solid ${isFutureIsoDate(fAcred) ? '#fde68a' : '#a5f3fc'}; font-size: 0.66rem; font-weight: 700; padding: 1px 5px; border-radius: 5px;">Acred. ${formatDateShortAR(fAcred)}</span></div>`
                : '';
            actionBtn = `<div style="display: flex; flex-direction: column; align-items: center;">
                <span class="badge" style="background: ${mObj.bg}; color: ${mObj.color}; border: 1px solid ${mObj.border}; font-weight: 700; font-size: 0.74rem; padding: 2px 7px; border-radius: 6px;">${escapeHtml(mObj.label)}</span>
                ${acredHtml}
            </div>`;
        } else {
            actionBtn = `<button class="btn btn-sm" style="background: var(--primary-accent); color: #ffffff; border: none; font-weight: 700; border-radius: 6px; padding: 3px 10px; cursor: pointer;" onclick="openModalPagarCuenta(${r.id}, '${escapeHtml(r.proveedor_nombre || '')}', ${r.monto_total})"><i class="fa-solid fa-dollar-sign"></i> Pagar...</button>`;
        }

        const supplierHtml = formatSupplierCell(r.proveedor_nombre);
        const catBadge = getCategoryBadge(r.categoria_pago);

        return `
            <tr>
                <td style="font-family: monospace; font-size: 0.82rem;">${escapeHtml(r.fecha || '-')}</td>
                <td>${supplierHtml}</td>
                <td><small style="color: #64748b;">${escapeHtml(r.factura_numero || '-')}</small></td>
                <td style="text-align: right; font-weight: 800;">${formatCurrency(r.monto_total)}</td>
                <td style="text-align: center;">${catBadge}</td>
                <td style="text-align: center;">${estadoBadge}</td>
                <td style="text-align: center;">${actionBtn}</td>
            </tr>
        `;
    }).join('');
}

// ==========================================
// TAB 4: DASHBOARD DE GRÁFICOS & RANKING (CHART.JS)
// ==========================================

let dashboardRawData = null;
let currentRankingList = [];
let dashboardRubroViewMode = 'categoria'; // 'categoria' | 'subcategoria'
let dashboardRubroScope = 'top7_otros';   // 'top7_otros' | 'top7' | 'top12' | 'all'
let dashboardRubroDrillCat = null;        // null | string (ej. 'Carnes', 'Almacén')
let excelFilterMode = 'cat';              // 'cat' | 'catsub'
let excelFilterCollapsed = false;
let excelSelectedSubKeys = new Set();     // keys: "Categoria||Subcategoria"
let excelExpandedCats = new Set();
let excelLastDataSignature = '';
let rankingExcelFilter = null;            // null | { subKeys: Set, catNames: Set, summary: string }

const RUBRO_CURATED_PALETTE = [
    '#2563eb', // Azul intenso
    '#e11d48', // Carmesí
    '#059669', // Esmeralda
    '#d97706', // Ámbar
    '#7c3aed', // Violeta
    '#0891b2', // Cian
    '#ea580c', // Naranja
    '#4f46e5', // Índigo
    '#16a34a', // Verde
    '#db2777', // Magenta
    '#0284c7', // Celeste fuerte
    '#ca8a04', // Mostaza
    '#9333ea', // Púrpura
    '#0d9488', // Teal
    '#dc2626', // Rojo
    '#65a30d', // Lima oscuro
    '#6366f1', // Lavanda fuerte
    '#be123c', // Borgoña
    '#1d4ed8', // Azul marino
    '#475569'  // Pizarra
];
const RUBRO_OTROS_COLOR = '#cbd5e1';

function populateDashboardFilterCategories() {
    const catSelect = document.getElementById('dash-filter-cat');
    if (!catSelect) return;

    const currentVal = catSelect.value || 'all';
    let optionsHtml = '<option value="all">-- Todos los Rubros --</option>';

    const seenCats = new Set();
    (categoriesTree || []).forEach(cat => {
        const nom = (cat.nombre || '').trim();
        if (nom && !seenCats.has(nom.toLowerCase())) {
            seenCats.add(nom.toLowerCase());
            const isSel = (nom.toLowerCase() === currentVal.toLowerCase()) ? 'selected' : '';
            optionsHtml += `<option value="${escapeHtml(nom)}" ${isSel}>${escapeHtml(nom)}</option>`;
        }
    });

    if (dashboardRawData && dashboardRawData.gastos_rubro) {
        Object.keys(dashboardRawData.gastos_rubro).forEach(nom => {
            const trimmed = nom.trim();
            if (trimmed && !seenCats.has(trimmed.toLowerCase())) {
                seenCats.add(trimmed.toLowerCase());
                const isSel = (trimmed.toLowerCase() === currentVal.toLowerCase()) ? 'selected' : '';
                optionsHtml += `<option value="${escapeHtml(trimmed)}" ${isSel}>${escapeHtml(trimmed)}</option>`;
            }
        });
    }

    catSelect.innerHTML = optionsHtml;
}

function onDashboardCategoryChange() {
    const catSelect = document.getElementById('dash-filter-cat');
    const subcatSelect = document.getElementById('dash-filter-subcat');
    const selectedCat = catSelect ? catSelect.value : 'all';

    if (subcatSelect) {
        let subHtml = '<option value="all">-- Todas las Subcategorías --</option>';
        if (selectedCat && selectedCat !== 'all') {
            const matchedCat = (categoriesTree || []).find(c => (c.nombre || '').toLowerCase().trim() === selectedCat.toLowerCase().trim());
            if (matchedCat && matchedCat.subcategorias) {
                matchedCat.subcategorias.forEach(sub => {
                    subHtml += `<option value="${escapeHtml(sub.nombre)}">${escapeHtml(sub.nombre)}</option>`;
                });
            }
        }
        subcatSelect.innerHTML = subHtml;
    }

    fetchDashboardStats();
}

function resetDashboardFilters() {
    const catSelect = document.getElementById('dash-filter-cat');
    const subcatSelect = document.getElementById('dash-filter-subcat');
    const metodoSelect = document.getElementById('dash-filter-metodo');
    const estadoSelect = document.getElementById('dash-filter-estado');
    const searchInput = document.getElementById('input-search-ranking');

    if (catSelect) catSelect.value = 'all';
    if (subcatSelect) subcatSelect.innerHTML = '<option value="all">-- Todas las Subcategorías --</option>';
    if (metodoSelect) metodoSelect.value = 'all';
    if (estadoSelect) estadoSelect.value = 'all';
    if (searchInput) searchInput.value = '';
    rankingExcelFilter = null;
    excelLastDataSignature = '';
    dashboardRubroDrillCat = null;
    dashboardRubroScope = 'top7_otros';

    fetchDashboardStats();
}

function setRubroScope(scope) {
    dashboardRubroScope = scope || 'top7_otros';
    ['top7_otros', 'top7', 'top12', 'all'].forEach(s => {
        const el = document.getElementById(`btn-scope-${s}`);
        if (el) el.classList.toggle('active', s === dashboardRubroScope);
    });
    if (dashboardRawData) {
        renderRubroChartFromState();
    }
}

function setRubroViewMode(mode) {
    dashboardRubroDrillCat = null;
    dashboardRubroViewMode = mode;
    const btnCat = document.getElementById('btn-view-rubro-cat');
    const btnSub = document.getElementById('btn-view-rubro-sub');
    const titleEl = document.getElementById('title-chart-rubro');

    if (mode === 'categoria') {
        if (btnCat) {
            btnCat.style.background = 'var(--primary-accent)';
            btnCat.style.color = '#ffffff';
            btnCat.style.border = 'none';
        }
        if (btnSub) {
            btnSub.style.background = '#f1f5f9';
            btnSub.style.color = '#475569';
            btnSub.style.border = '1px solid #cbd5e1';
        }
        if (titleEl) titleEl.textContent = 'Gastos por Rubro / Categoría de Proveedor';
    } else {
        if (btnSub) {
            btnSub.style.background = 'var(--primary-accent)';
            btnSub.style.color = '#ffffff';
            btnSub.style.border = 'none';
        }
        if (btnCat) {
            btnCat.style.background = '#f1f5f9';
            btnCat.style.color = '#475569';
            btnCat.style.border = '1px solid #cbd5e1';
        }
        if (titleEl) titleEl.textContent = 'Gastos por Subcategoría de Proveedor';
    }

    if (dashboardRawData) {
        renderRubroDrillBar();
        renderRubroInsights(dashboardRawData);
        renderRubroChartFromState();
        renderExcelRubroFilter();
    }
}

async function fetchDashboardStats() {
    try {
        const catVal = document.getElementById('dash-filter-cat')?.value || 'all';
        const subcatVal = document.getElementById('dash-filter-subcat')?.value || 'all';
        const metodoVal = document.getElementById('dash-filter-metodo')?.value || 'all';
        const estadoVal = document.getElementById('dash-filter-estado')?.value || 'all';

        const params = new URLSearchParams();
        if (currentMonth && currentMonth !== 'all') params.append('mes', currentMonth);
        if (currentSucursal && currentSucursal !== 'all') params.append('sucursal', currentSucursal);
        if (catVal && catVal !== 'all') params.append('categoria', catVal);
        if (subcatVal && subcatVal !== 'all') params.append('subcategoria', subcatVal);
        if (metodoVal && metodoVal !== 'all') params.append('metodo_pago', metodoVal);
        if (estadoVal && estadoVal !== 'all') params.append('estado', estadoVal);

        const url = '/api/dashboard/stats?' + params.toString();
        const res = await fetch(url);
        const data = await res.json();
        dashboardRawData = data;
        currentRankingList = data.ranking_proveedores || [];

        // Actualizar mini KPIs
        const resumen = data.resumen || {};
        const kpiTot = document.getElementById('dash-kpi-total');
        const kpiPag = document.getElementById('dash-kpi-pagado');
        const kpiPen = document.getElementById('dash-kpi-pendiente');
        const kpiComp = document.getElementById('dash-kpi-comprobantes');
        const kpiProv = document.getElementById('dash-kpi-proveedores');

        if (kpiTot) kpiTot.textContent = formatCurrency(resumen.total_facturado);
        if (kpiPag) kpiPag.textContent = formatCurrency(resumen.total_pagado);
        if (kpiPen) kpiPen.textContent = formatCurrency(resumen.total_pendiente);
        if (kpiComp) kpiComp.textContent = (resumen.total_comprobantes || 0).toLocaleString('es-AR');
        if (kpiProv) kpiProv.textContent = (resumen.total_proveedores || 0).toLocaleString('es-AR');

        if (resumen && (resumen.total_bruto !== undefined || resumen.total_facturado !== undefined)) {
            updateDashboardConsolidado(resumen);
        }

        populateDashboardFilterCategories();
        renderDashboardCharts(data);
        renderRankingTable();
        if (data.mapa_calor || data.heatmap) {
            renderHeatmap(data.mapa_calor || data.heatmap);
        }
    } catch (e) {
        console.error("Error cargando estadísticas del dashboard:", e);
    }
}

function renderDashboardCharts(data) {
    if (typeof Chart === 'undefined') return;

    // 1. Gráfico de Evolución Mensual
    const ctxEvolucion = document.getElementById('chart-evolucion');
    if (ctxEvolucion) {
        if (chartEvolucion) chartEvolucion.destroy();
        const evData = data.evolucion_mensual || { meses: [], facturado: [], pagado: [] };

        chartEvolucion = new Chart(ctxEvolucion, {
            type: 'bar',
            data: {
                labels: evData.meses || [],
                datasets: [
                    {
                        label: 'Total Facturado',
                        data: evData.facturado || [],
                        backgroundColor: 'rgba(37, 99, 235, 0.7)',
                        borderColor: '#2563eb',
                        borderWidth: 1,
                        borderRadius: 6
                    },
                    {
                        label: 'Total Pagado',
                        data: evData.pagado || [],
                        backgroundColor: 'rgba(16, 185, 129, 0.7)',
                        borderColor: '#10b981',
                        borderWidth: 1,
                        borderRadius: 6
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { position: 'top', labels: { font: { weight: 'bold', family: 'Albert Sans' } } },
                    tooltip: {
                        callbacks: {
                            label: function (context) {
                                return context.dataset.label + ': ' + formatCurrency(context.raw);
                            }
                        }
                    }
                },
                scales: {
                    y: {
                        ticks: {
                            callback: val => '$ ' + (val >= 1000000 ? (val / 1000000).toFixed(1) + 'M' : (val >= 1000 ? (val / 1000).toFixed(0) + 'k' : val))
                        },
                        grid: { color: 'rgba(226, 232, 240, 0.6)' }
                    },
                    x: { grid: { display: false } }
                }
            }
        });
    }

    // 2. Gráfico por Categoría (Pinamar, Leloir, Socios)
    const ctxCategoria = document.getElementById('chart-categoria');
    if (ctxCategoria) {
        if (chartCategoria) chartCategoria.destroy();
        const catObj = data.gastos_categoria || {};
        const catLabels = Object.keys(catObj);
        const catValues = Object.values(catObj);

        chartCategoria = new Chart(ctxCategoria, {
            type: 'doughnut',
            data: {
                labels: catLabels.length ? catLabels : ['Sin Datos'],
                datasets: [{
                    data: catValues.length ? catValues : [0],
                    backgroundColor: ['#0284c7', '#16a34a', '#d97706', '#94a3b8'],
                    borderWidth: 2,
                    borderColor: '#ffffff'
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { position: 'bottom', labels: { font: { weight: 'bold', family: 'Albert Sans' } } },
                    tooltip: {
                        callbacks: {
                            label: function (context) {
                                return context.label + ': ' + formatCurrency(context.raw);
                            }
                        }
                    }
                }
            }
        });
    }

    // 3. Gráfico por Método de Pago
    const ctxMetodo = document.getElementById('chart-metodo');
    if (ctxMetodo) {
        if (chartMetodo) chartMetodo.destroy();
        const metObj = data.gastos_metodo || {};
        const metLabels = Object.keys(metObj);
        const metValues = Object.values(metObj);

        const metodoColorMap = {
            'Galicia': '#ea580c',
            'Mercado Pago': '#2563eb',
            'Efectivo': '#059669',
            'Tarjeta crédito': '#7c3aed',
            'Cheque': '#0891b2',
            'Nota de Crédito': '#0d9488'
        };
        const metColors = metLabels.length
            ? metLabels.map(lbl => metodoColorMap[lbl] || '#64748b')
            : ['#e2e8f0'];

        chartMetodo = new Chart(ctxMetodo, {
            type: 'doughnut',
            data: {
                labels: metLabels.length ? metLabels : ['Sin Pagos'],
                datasets: [{
                    data: metValues.length ? metValues : [0],
                    backgroundColor: metColors,
                    borderWidth: 2,
                    borderColor: '#ffffff'
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { position: 'bottom', labels: { font: { weight: 'bold', family: 'Albert Sans' } } },
                    tooltip: {
                        callbacks: {
                            label: function (context) {
                                return context.label + ': ' + formatCurrency(context.raw);
                            }
                        }
                    }
                }
            }
        });
    }

    // 4. Gráfico Top Proveedores (del Filtro Actual)
    const ctxTop = document.getElementById('chart-top-proveedores');
    if (ctxTop) {
        if (chartTop) chartTop.destroy();
        const topList = data.top_proveedores || [];
        const topLabels = topList.map(t => t.display_name);
        const topValues = topList.map(t => t.total);

        const filterCat = document.getElementById('dash-filter-cat')?.value || 'all';
        const titleTopEl = document.getElementById('title-top-proveedores');
        const subTopEl = document.getElementById('sub-top-proveedores');
        if (titleTopEl) {
            titleTopEl.textContent = (filterCat && filterCat !== 'all') ? `Top Proveedores (${filterCat})` : 'Top Proveedores';
        }
        if (subTopEl) {
            subTopEl.textContent = (filterCat && filterCat !== 'all') ? `Proveedores con mayor facturación en ${filterCat}` : 'Mayores importes facturados';
        }

        chartTop = new Chart(ctxTop, {
            type: 'bar',
            data: {
                labels: topLabels.length ? topLabels : ['Sin Proveedores'],
                datasets: [{
                    label: 'Gasto Total',
                    data: topValues.length ? topValues : [0],
                    backgroundColor: 'rgba(124, 58, 237, 0.75)',
                    borderColor: '#7c3aed',
                    borderWidth: 1,
                    borderRadius: 6
                }]
            },
            options: {
                indexAxis: 'y',
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        callbacks: {
                            title: function (items) {
                                const idx = items[0].dataIndex;
                                return topList[idx] ? topList[idx].razon_social : '';
                            },
                            label: function (context) {
                                return 'Importe: ' + formatCurrency(context.raw);
                            }
                        }
                    }
                },
                scales: {
                    x: {
                        ticks: {
                            callback: val => formatCurrencyCompact(val)
                        },
                        grid: { color: 'rgba(226, 232, 240, 0.6)' }
                    },
                    y: { grid: { display: false } }
                }
            }
        });
    }

    // 4B. Gráfico Top Categorías (lado a lado con Top Proveedores)
    renderTopCategoriasChart(data);

    // 5. Gráfico Ejecutivo por Rubro / Subcategoría + Filtro Estilo Excel
    renderRubroChart(data);
}

function buildDeltaBadgeHtml(varPct, esNuevo, prevLabel) {
    if (esNuevo) {
        return `<span class="delta-pill delta-pill-new" title="Sin gasto en ${escapeHtml(prevLabel || 'mes anterior')}"><i class="fa-solid fa-sparkles"></i> Nuevo</span>`;
    }
    if (varPct === null || varPct === undefined || isNaN(varPct)) return '';
    const v = Number(varPct);
    const prevTxt = prevLabel ? ` vs ${prevLabel}` : ' vs mes ant.';
    if (v >= 15) {
        return `<span class="delta-pill delta-pill-up-high" title="Suba fuerte${escapeHtml(prevTxt)}">▲ +${v.toFixed(1)}%</span>`;
    }
    if (v > 0.5) {
        return `<span class="delta-pill delta-pill-up" title="Suba${escapeHtml(prevTxt)}">▲ +${v.toFixed(1)}%</span>`;
    }
    if (v <= -0.5) {
        return `<span class="delta-pill delta-pill-down" title="Baja${escapeHtml(prevTxt)}">▼ ${v.toFixed(1)}%</span>`;
    }
    return `<span class="delta-pill delta-pill-flat" title="Estable${escapeHtml(prevTxt)}">= 0%</span>`;
}

function renderTopCategoriasChart(data) {
    const ctxTopCat = document.getElementById('chart-top-categorias');
    if (!ctxTopCat || typeof Chart === 'undefined') return;
    if (chartTopCategorias) chartTopCategorias.destroy();

    const tcObj = data.top_categorias || {};
    let items = Array.isArray(tcObj.items) ? tcObj.items : [];
    const mode = tcObj.mode || 'categoria';
    const filtroCat = tcObj.filtro_categoria || '';
    const prevLabel = data.rubros_insights?.prev_mes_label || '';

    // Fallback por si el backend antiguo solo devolvió gastos_rubro
    if (items.length === 0 && data.gastos_rubro) {
        items = Object.entries(data.gastos_rubro)
            .map(([nombre, total]) => ({ nombre, label: nombre, total: Number(total || 0), porcentaje: 0 }))
            .filter(x => x.total > 0)
            .sort((a, b) => b.total - a.total)
            .slice(0, 10);
    }

    const titleEl = document.getElementById('title-top-categorias');
    const subEl = document.getElementById('sub-top-categorias');
    if (titleEl) {
        titleEl.textContent = (mode === 'subcategoria' && filtroCat)
            ? `Top Subcategorías (${filtroCat})`
            : 'Top Categorías';
    }
    if (subEl) {
        const sumPct = items.reduce((acc, it) => acc + Number(it.porcentaje || 0), 0);
        subEl.textContent = (mode === 'subcategoria' && filtroCat)
            ? `Desglose interno por subrubro en ${filtroCat}`
            : (items.length > 0 ? `Top ${items.length} rubros · ${Math.min(100, sumPct).toFixed(1)}% del gasto` : 'Sin gastos registrados');
    }

    const labels = items.map(it => {
        const n = it.nombre || it.label || '';
        return n.length > 24 ? n.slice(0, 22) + '…' : n;
    });
    const values = items.map(it => it.total);

    chartTopCategorias = new Chart(ctxTopCat, {
        type: 'bar',
        data: {
            labels: labels.length ? labels : ['Sin Categorías'],
            datasets: [{
                label: 'Gasto por Categoría',
                data: values.length ? values : [0],
                backgroundColor: items.map((_, i) => i === 0 ? 'rgba(13, 148, 136, 0.92)' : 'rgba(13, 148, 136, 0.72)'),
                borderColor: '#0f766e',
                borderWidth: 1,
                borderRadius: 6
            }]
        },
        options: {
            indexAxis: 'y',
            responsive: true,
            maintainAspectRatio: false,
            onClick: (evt, elements) => {
                if (!elements || elements.length === 0) return;
                const idx = elements[0].index;
                const clicked = items[idx];
                if (!clicked) return;
                if (mode === 'subcategoria' && filtroCat) {
                    applySingleSubToRanking(filtroCat, clicked.nombre);
                } else {
                    enterRubroDrillDown(clicked.nombre, { scrollIntoView: true });
                }
            },
            plugins: {
                legend: { display: false },
                tooltip: {
                    callbacks: {
                        title: function (ctxItems) {
                            const idx = ctxItems[0]?.dataIndex;
                            return items[idx] ? (items[idx].label || items[idx].nombre) : '';
                        },
                        label: function (context) {
                            const it = items[context.dataIndex];
                            if (!it) return 'Gasto: ' + formatCurrency(context.raw);
                            const pctPart = it.porcentaje !== undefined ? ` (${Number(it.porcentaje).toFixed(1)}%)` : '';
                            const lines = [`Gasto: ${formatCurrency(it.total)}${pctPart}`];
                            if (it.es_nuevo_mes) {
                                lines.push(`vs ${prevLabel || 'mes ant.'}: Nuevo en este período`);
                            } else if (it.variacion_pct !== null && it.variacion_pct !== undefined) {
                                const arrow = it.variacion_pct > 0 ? '▲ +' : (it.variacion_pct < 0 ? '▼ ' : '= ');
                                const diffSign = (it.variacion_monto || 0) >= 0 ? '+' : '-';
                                lines.push(`vs ${prevLabel || 'mes ant.'}: ${arrow}${Number(it.variacion_pct).toFixed(1)}% (${diffSign}${formatCurrency(Math.abs(it.variacion_monto || 0))})`);
                            }
                            if (it.comprobantes_count) {
                                lines.push(`Comprobantes: ${it.comprobantes_count}${it.proveedores_count ? ` · Proveedores: ${it.proveedores_count}` : ''}`);
                            }
                            if (it.top_proveedor) {
                                lines.push(`Principal: ${it.top_proveedor}`);
                            }
                            return lines;
                        }
                    }
                }
            },
            scales: {
                x: {
                    ticks: {
                        callback: val => formatCurrencyCompact(val)
                    },
                    grid: { color: 'rgba(226, 232, 240, 0.6)' }
                },
                y: {
                    grid: { display: false },
                    ticks: {
                        color: '#0f172a',
                        font: { weight: '600', size: 11 }
                    }
                }
            }
        }
    });
}

function getNormalizedRubrosDetalle(data) {
    if (data && Array.isArray(data.rubros_detalle) && data.rubros_detalle.length > 0) {
        return data.rubros_detalle;
    }
    const raw = (data && data.gastos_rubro) ? data.gastos_rubro : {};
    const entries = Object.entries(raw)
        .map(([nombre, total]) => ({ nombre, total: Number(total || 0) }))
        .filter(x => x.total > 0)
        .sort((a, b) => b.total - a.total);
    const sum = entries.reduce((a, b) => a + b.total, 0);
    return entries.map(e => ({
        nombre: e.nombre,
        total: e.total,
        porcentaje: sum > 0 ? Math.round((e.total / sum) * 1000) / 10 : 0,
        comprobantes_count: 0,
        proveedores_count: 0,
        top_proveedor: '',
        total_anterior: null,
        variacion_monto: null,
        variacion_pct: null,
        es_nuevo_mes: false,
        subcategorias: [{
            categoria: e.nombre,
            nombre: 'Sin Subcategoría',
            label: e.nombre,
            total: e.total,
            porcentaje: sum > 0 ? Math.round((e.total / sum) * 1000) / 10 : 0,
            porcentaje_rubro: 100,
            comprobantes_count: 0,
            proveedores_count: 0,
            top_proveedor: '',
            total_anterior: null,
            variacion_monto: null,
            variacion_pct: null,
            es_nuevo_mes: false
        }]
    }));
}

function getCatLeafKeys(rubroObj) {
    const subs = Array.isArray(rubroObj.subcategorias) && rubroObj.subcategorias.length > 0
        ? rubroObj.subcategorias
        : [{ nombre: 'Sin Subcategoría' }];
    return subs.map(s => `${rubroObj.nombre}||${s.nombre}`);
}

function initExcelSelectionFromData(data) {
    const rubros = getNormalizedRubrosDetalle(data);
    const sig = [
        data?.filtros_activos?.mes || 'all',
        data?.filtros_activos?.sucursal || 'all',
        rubros.map(r => `${r.nombre}:${(r.subcategorias || []).length}`).join('|')
    ].join('::');

    if (sig !== excelLastDataSignature || excelSelectedSubKeys.size === 0) {
        excelLastDataSignature = sig;
        excelSelectedSubKeys = new Set();
        rubros.forEach(r => {
            getCatLeafKeys(r).forEach(k => excelSelectedSubKeys.add(k));
        });
        if (dashboardRubroDrillCat && !rubros.some(r => r.nombre.toLowerCase() === dashboardRubroDrillCat.toLowerCase())) {
            dashboardRubroDrillCat = null;
        }
    }
}

function getActiveDrillRubro() {
    if (!dashboardRubroDrillCat || !dashboardRawData) return null;
    const rubros = getNormalizedRubrosDetalle(dashboardRawData);
    return rubros.find(r => r.nombre.toLowerCase() === String(dashboardRubroDrillCat).toLowerCase()) || null;
}

function enterRubroDrillDown(catName, opts = {}) {
    if (!dashboardRawData || !catName) return;
    const rubros = getNormalizedRubrosDetalle(dashboardRawData);
    const target = rubros.find(r => r.nombre.toLowerCase() === String(catName).trim().toLowerCase());
    if (!target) {
        showToast(`No se encontraron datos detallados para "${catName}"`, 'info');
        return;
    }

    dashboardRubroDrillCat = target.nombre;
    excelExpandedCats.add(target.nombre);

    // Asegurar que al menos una subcategoría de este rubro esté marcada para que el drill-down no aparezca vacío
    const leafKeys = getCatLeafKeys(target);
    if (!leafKeys.some(k => excelSelectedSubKeys.has(k))) {
        leafKeys.forEach(k => excelSelectedSubKeys.add(k));
    }

    renderRubroDrillBar();
    renderRubroInsights(dashboardRawData);
    renderRubroChartFromState();
    renderExcelRubroFilter();

    const subCount = (target.subcategorias || []).length;
    showToast(`Drill-down en ${target.nombre}: ${subCount} subcategoría${subCount === 1 ? '' : 's'}`, 'info');

    if (opts.scrollIntoView) {
        const drillEl = document.getElementById('rubro-drill-bar') || document.getElementById('chart-rubro');
        if (drillEl) drillEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
}

function exitRubroDrillDown() {
    if (!dashboardRubroDrillCat) return;
    dashboardRubroDrillCat = null;
    renderRubroDrillBar();
    if (dashboardRawData) {
        renderRubroInsights(dashboardRawData);
        renderRubroChartFromState();
        renderExcelRubroFilter();
    }
}

function restoreRubroDefaultView() {
    dashboardRubroDrillCat = null;
    dashboardRubroViewMode = 'categoria';
    dashboardRubroScope = 'top7_otros';
    rankingExcelFilter = null;

    const searchEl = document.getElementById('excel-filter-search');
    if (searchEl) searchEl.value = '';

    const btnCat = document.getElementById('btn-view-rubro-cat');
    const btnSub = document.getElementById('btn-view-rubro-sub');
    if (btnCat) {
        btnCat.style.background = 'var(--primary-accent)';
        btnCat.style.color = '#ffffff';
        btnCat.style.border = 'none';
    }
    if (btnSub) {
        btnSub.style.background = '#f1f5f9';
        btnSub.style.color = '#475569';
        btnSub.style.border = '1px solid #cbd5e1';
    }
    ['top7_otros', 'top7', 'top12', 'all'].forEach(s => {
        const el = document.getElementById(`btn-scope-${s}`);
        if (el) el.classList.toggle('active', s === 'top7_otros');
    });

    if (dashboardRawData) {
        const rubros = getNormalizedRubrosDetalle(dashboardRawData);
        excelSelectedSubKeys = new Set();
        rubros.forEach(r => getCatLeafKeys(r).forEach(k => excelSelectedSubKeys.add(k)));
        renderRubroDrillBar();
        renderRubroInsights(dashboardRawData);
        renderRubroChartFromState();
        renderExcelRubroFilter();
        renderRankingTable();
    }
    showToast('Vista restaurada a Top 7 + Otros', 'info');
}

function applyDrillCategoryToRanking() {
    const drillRubro = getActiveDrillRubro();
    if (!drillRubro) return;
    const leafKeys = getCatLeafKeys(drillRubro).filter(k => excelSelectedSubKeys.has(k));
    const keysToUse = leafKeys.length > 0 ? leafKeys : getCatLeafKeys(drillRubro);
    rankingExcelFilter = {
        subKeysLower: new Set(keysToUse.map(k => k.toLowerCase())),
        catNames: new Set([drillRubro.nombre]),
        summary: keysToUse.length < getCatLeafKeys(drillRubro).length
            ? `${drillRubro.nombre} (${keysToUse.length} sub)`
            : drillRubro.nombre
    };
    renderRankingTable();
    const rankingEl = document.getElementById('ranking-header-title');
    if (rankingEl) rankingEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
    showToast(`Ranking filtrado por: ${rankingExcelFilter.summary}`, 'success');
}

function applySingleSubToRanking(catName, subName) {
    const cleanCat = String(catName || 'General').trim() || 'General';
    const cleanSub = String(subName || '').trim() || 'Sin Subcategoría';
    const key = `${cleanCat}||${cleanSub}`.toLowerCase();
    rankingExcelFilter = {
        subKeysLower: new Set([key]),
        catNames: new Set([cleanCat]),
        summary: cleanSub !== 'Sin Subcategoría' ? `${cleanCat} > ${cleanSub}` : cleanCat
    };
    renderRankingTable();
    const rankingEl = document.getElementById('ranking-header-title');
    if (rankingEl) rankingEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
    showToast(`Ranking filtrado por: ${rankingExcelFilter.summary}`, 'info');
}

function renderRubroDrillBar() {
    const bar = document.getElementById('rubro-drill-bar');
    const titleEl = document.getElementById('title-chart-rubro');
    const subEl = document.getElementById('subtitle-chart-rubro');
    const scopeWrap = document.getElementById('rubro-scope-group-wrap');
    const drillRubro = getActiveDrillRubro();

    if (!drillRubro) {
        if (bar) {
            bar.classList.remove('active');
            bar.innerHTML = '';
        }
        if (scopeWrap) scopeWrap.style.display = 'inline-flex';
        if (titleEl) {
            titleEl.textContent = dashboardRubroViewMode === 'subcategoria'
                ? 'Gastos por Subcategoría de Proveedor'
                : 'Gastos por Rubro / Categoría de Proveedor';
        }
        if (subEl) {
            subEl.textContent = 'Hacé clic en cualquier categoría para ver el desglose de sus subcategorías (drill-down) o en "Otros" para expandir.';
        }
        return;
    }

    const prevLabel = dashboardRawData?.rubros_insights?.prev_mes_label || '';
    const subCount = (drillRubro.subcategorias || []).length;
    const deltaHtml = buildDeltaBadgeHtml(drillRubro.variacion_pct, drillRubro.es_nuevo_mes, prevLabel);

    if (scopeWrap) scopeWrap.style.display = 'none';
    if (titleEl) titleEl.textContent = `Desglose de Subcategorías — ${drillRubro.nombre}`;
    if (subEl) {
        subEl.textContent = `Viendo el detalle interno de ${drillRubro.nombre}. Hacé clic en una subcategoría para ver sus proveedores en el Ranking, o tocá "Volver" para regresar.`;
    }

    if (bar) {
        bar.classList.add('active');
        bar.innerHTML = `
            <div style="display: flex; align-items: center; gap: 10px; flex-wrap: wrap;">
                <button type="button" class="rubro-drill-back-btn" onclick="exitRubroDrillDown()" title="Volver a la vista general de rubros (tecla Esc)">
                    <i class="fa-solid fa-arrow-left"></i> Volver a Rubros
                </button>
                <div style="display: flex; align-items: center; gap: 6px; font-size: 0.84rem; flex-wrap: wrap;">
                    <button type="button" class="rubro-drill-crumb-link" onclick="exitRubroDrillDown()">Todos los Rubros</button>
                    <i class="fa-solid fa-chevron-right" style="font-size: 0.68rem; color: #64748b;"></i>
                    <strong style="color: #0f172a; font-size: 0.9rem;">${escapeHtml(drillRubro.nombre)}</strong>
                    <span style="background: #ffffff; border: 1px solid #bfdbfe; color: #1d4ed8; font-weight: 800; font-size: 0.76rem; padding: 2px 8px; border-radius: 999px;">
                        ${formatCurrency(drillRubro.total)} · ${Number(drillRubro.porcentaje || 0).toFixed(1)}% del total
                    </span>
                    ${deltaHtml}
                    <span style="font-size: 0.75rem; font-weight: 700; color: #475569;">${subCount} subcategoría${subCount === 1 ? '' : 's'}</span>
                </div>
            </div>
            <div style="display: flex; align-items: center; gap: 6px; flex-wrap: wrap;">
                <button type="button" class="excel-quick-btn" onclick="applyDrillCategoryToRanking()" style="background: #2563eb; color: #ffffff; border-color: #1d4ed8;" title="Filtrar la tabla de Ranking por ${escapeHtml(drillRubro.nombre)}">
                    <i class="fa-solid fa-ranking-star"></i> Ver ${escapeHtml(drillRubro.nombre)} en Ranking
                </button>
                <button type="button" class="excel-quick-btn" onclick="restoreRubroDefaultView()" title="Salir del drill-down y restaurar Top 7 + Otros">
                    <i class="fa-solid fa-rotate-left"></i> Restaurar vista
                </button>
            </div>
        `;
    }
}

function updateRestoreViewButtonVisibility() {
    const btn = document.getElementById('btn-rubro-restore-view');
    if (!btn || !dashboardRawData) return;
    const rubros = getNormalizedRubrosDetalle(dashboardRawData);
    const totalLeaves = rubros.reduce((acc, r) => acc + getCatLeafKeys(r).length, 0);
    const isModified = Boolean(
        dashboardRubroDrillCat ||
        dashboardRubroScope !== 'top7_otros' ||
        dashboardRubroViewMode !== 'categoria' ||
        (totalLeaves > 0 && excelSelectedSubKeys.size < totalLeaves) ||
        rankingExcelFilter
    );
    btn.style.display = isModified ? 'inline-flex' : 'none';
}

document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && dashboardRubroDrillCat) {
        exitRubroDrillDown();
    }
});

function renderRubroInsights(data) {
    const container = document.getElementById('rubro-insights-bar');
    if (!container) return;
    const ins = data?.rubros_insights || {};
    const rubros = getNormalizedRubrosDetalle(data);
    if (!rubros.length) {
        container.innerHTML = '';
        return;
    }

    // Modo Drill-Down: mostrar insights contextuales de las subcategorías de la categoría abierta
    const drillRubro = getActiveDrillRubro();
    if (drillRubro) {
        const subs = Array.isArray(drillRubro.subcategorias) ? drillRubro.subcategorias : [];
        const prevLabel = ins.prev_mes_label || '';
        const drillCards = [];
        if (subs.length > 0) {
            const s0 = subs[0];
            drillCards.push(`
                <div class="rubro-insight-card insight-info">
                    <i class="fa-solid fa-fire" style="color: #dc2626; font-size: 1rem; margin-top: 2px;"></i>
                    <div style="min-width: 0;">
                        <div class="rubro-insight-label">Principal Subcategoría en ${escapeHtml(drillRubro.nombre)}</div>
                        <div class="rubro-insight-value">${escapeHtml(s0.nombre)} · ${formatCurrency(s0.total)}</div>
                        <div class="rubro-insight-meta">${Number(s0.porcentaje_rubro || 0).toFixed(1)}% del rubro (${Number(s0.porcentaje || 0).toFixed(1)}% del total)${s0.top_proveedor ? ` · #1: ${escapeHtml(s0.top_proveedor)}` : ''}</div>
                    </div>
                </div>
            `);
        }

        drillCards.push(`
            <div class="rubro-insight-card">
                <i class="fa-solid fa-layer-group" style="color: #4f46e5; font-size: 1rem; margin-top: 2px;"></i>
                <div style="min-width: 0;">
                    <div class="rubro-insight-label">Resumen de ${escapeHtml(drillRubro.nombre)}</div>
                    <div class="rubro-insight-value">${formatCurrency(drillRubro.total)} · ${Number(drillRubro.porcentaje || 0).toFixed(1)}% del total</div>
                    <div class="rubro-insight-meta">${drillRubro.comprobantes_count || 0} comprobantes · ${drillRubro.proveedores_count || 0} proveedores${drillRubro.top_proveedor ? ` · #1: ${escapeHtml(drillRubro.top_proveedor)}` : ''}</div>
                </div>
            </div>
        `);

        if (prevLabel) {
            const subSubas = subs
                .filter(s => s.variacion_pct !== null && s.variacion_pct !== undefined && (s.variacion_monto || 0) > 0)
                .sort((a, b) => (b.variacion_monto || 0) - (a.variacion_monto || 0));
            if (subSubas.length > 0) {
                const topUp = subSubas[0];
                const isHigh = Number(topUp.variacion_pct) >= 15;
                drillCards.push(`
                    <div class="rubro-insight-card ${isHigh ? 'insight-danger' : 'insight-warn'}">
                        <i class="fa-solid fa-arrow-trend-up" style="color: ${isHigh ? '#dc2626' : '#d97706'}; font-size: 1rem; margin-top: 2px;"></i>
                        <div style="min-width: 0;">
                            <div class="rubro-insight-label">Mayor Suba Interna vs ${escapeHtml(prevLabel)}</div>
                            <div class="rubro-insight-value">${escapeHtml(topUp.nombre)} · ▲ +${Number(topUp.variacion_pct).toFixed(1)}%</div>
                            <div class="rubro-insight-meta">+${formatCurrency(topUp.variacion_monto)} (antes ${formatCurrency(topUp.total_anterior)})</div>
                        </div>
                    </div>
                `);
            } else if (drillRubro.variacion_pct !== null && drillRubro.variacion_pct !== undefined) {
                const isDown = Number(drillRubro.variacion_pct) < 0;
                drillCards.push(`
                    <div class="rubro-insight-card ${isDown ? 'insight-ok' : 'insight-warn'}">
                        <i class="fa-solid ${isDown ? 'fa-arrow-trend-down' : 'fa-arrow-trend-up'}" style="color: ${isDown ? '#059669' : '#d97706'}; font-size: 1rem; margin-top: 2px;"></i>
                        <div style="min-width: 0;">
                            <div class="rubro-insight-label">Variación de ${escapeHtml(drillRubro.nombre)} vs ${escapeHtml(prevLabel)}</div>
                            <div class="rubro-insight-value">${isDown ? '▼ ' : '▲ +'}${Number(drillRubro.variacion_pct).toFixed(1)}%</div>
                            <div class="rubro-insight-meta">Mes anterior: ${formatCurrency(drillRubro.total_anterior)}</div>
                        </div>
                    </div>
                `);
            }
        }
        container.innerHTML = drillCards.join('');
        return;
    }

    const cards = [];

    if (ins.top1) {
        cards.push(`
            <div class="rubro-insight-card insight-info">
                <i class="fa-solid fa-fire" style="color: #dc2626; font-size: 1rem; margin-top: 2px;"></i>
                <div style="min-width: 0;">
                    <div class="rubro-insight-label">Mayor Consumo</div>
                    <div class="rubro-insight-value">${escapeHtml(ins.top1.nombre)} · ${formatCurrency(ins.top1.total)}</div>
                    <div class="rubro-insight-meta">${Number(ins.top1.porcentaje).toFixed(1)}% del total${ins.top1.top_proveedor ? ` · #1: ${escapeHtml(ins.top1.top_proveedor)}` : ''}</div>
                </div>
            </div>
        `);
    }

    const top3Pct = Number(ins.top3_porcentaje || 0);
    const top7Pct = Number(ins.top7_porcentaje || 0);
    const top3Names = rubros.slice(0, 3).map(r => r.nombre).join(', ');
    cards.push(`
        <div class="rubro-insight-card">
            <i class="fa-solid fa-bullseye" style="color: #4f46e5; font-size: 1rem; margin-top: 2px;"></i>
            <div style="min-width: 0;">
                <div class="rubro-insight-label">Concentración del Gasto</div>
                <div class="rubro-insight-value">Top 3 = ${top3Pct.toFixed(1)}% · Top 7 = ${top7Pct.toFixed(1)}%</div>
                <div class="rubro-insight-meta" title="${escapeHtml(top3Names)}">${escapeHtml(top3Names.length > 42 ? top3Names.slice(0, 40) + '…' : top3Names)}</div>
            </div>
        </div>
    `);

    if (ins.mayor_suba && ins.prev_mes_label) {
        const ms = ins.mayor_suba;
        const isHigh = Number(ms.variacion_pct || 0) >= 15;
        cards.push(`
            <div class="rubro-insight-card ${isHigh ? 'insight-danger' : 'insight-warn'}">
                <i class="fa-solid fa-arrow-trend-up" style="color: ${isHigh ? '#dc2626' : '#d97706'}; font-size: 1rem; margin-top: 2px;"></i>
                <div style="min-width: 0;">
                    <div class="rubro-insight-label">Mayor Suba vs ${escapeHtml(ins.prev_mes_label)}</div>
                    <div class="rubro-insight-value">${escapeHtml(ms.nombre)} · ▲ +${Number(ms.variacion_pct).toFixed(1)}%</div>
                    <div class="rubro-insight-meta">+${formatCurrency(ms.variacion_monto)} (antes ${formatCurrency(ms.total_anterior)})</div>
                </div>
            </div>
        `);
    } else if (ins.mayor_baja && ins.prev_mes_label) {
        const mb = ins.mayor_baja;
        cards.push(`
            <div class="rubro-insight-card insight-ok">
                <i class="fa-solid fa-arrow-trend-down" style="color: #059669; font-size: 1rem; margin-top: 2px;"></i>
                <div style="min-width: 0;">
                    <div class="rubro-insight-label">Mayor Ahorro vs ${escapeHtml(ins.prev_mes_label)}</div>
                    <div class="rubro-insight-value">${escapeHtml(mb.nombre)} · ▼ ${Number(mb.variacion_pct).toFixed(1)}%</div>
                    <div class="rubro-insight-meta">-${formatCurrency(Math.abs(mb.variacion_monto || 0))} respecto a ${escapeHtml(ins.prev_mes_label)}</div>
                </div>
            </div>
        `);
    }

    if (Number(ins.general_porcentaje || 0) >= 3.0) {
        cards.push(`
            <div class="rubro-insight-card insight-warn" style="cursor: pointer;" onclick="switchTab('tab-alias')" title="Ir a Proveedores & Alias para categorizar con Auto Categoría">
                <i class="fa-solid fa-tag" style="color: #b45309; font-size: 1rem; margin-top: 2px;"></i>
                <div style="min-width: 0;">
                    <div class="rubro-insight-label">Sin Clasificar ("General")</div>
                    <div class="rubro-insight-value">${formatCurrency(ins.general_monto)} (${Number(ins.general_porcentaje).toFixed(1)}%)</div>
                    <div class="rubro-insight-meta">Clic para clasificar en Proveedores &amp; Alias →</div>
                </div>
            </div>
        `);
    }

    container.innerHTML = cards.join('');
}

function renderRubroChart(data) {
    initExcelSelectionFromData(data);
    renderRubroDrillBar();
    renderRubroInsights(data);
    ['top7_otros', 'top7', 'top12', 'all'].forEach(s => {
        const el = document.getElementById(`btn-scope-${s}`);
        if (el) el.classList.toggle('active', s === dashboardRubroScope);
    });
    renderRubroChartFromState();
    renderExcelRubroFilter();
}

function computeActiveRubroItemsFromExcelSelection() {
    const rubros = getNormalizedRubrosDetalle(dashboardRawData);
    const drillRubro = getActiveDrillRubro();
    const activeItems = [];

    // Modo Drill-Down: devolver todas las subcategorías activas de la categoría seleccionada
    if (drillRubro) {
        const subs = Array.isArray(drillRubro.subcategorias) && drillRubro.subcategorias.length > 0
            ? drillRubro.subcategorias
            : [{
                categoria: drillRubro.nombre,
                nombre: 'Sin Subcategoría',
                label: drillRubro.nombre,
                total: drillRubro.total,
                comprobantes_count: drillRubro.comprobantes_count,
                proveedores_count: drillRubro.proveedores_count,
                top_proveedor: drillRubro.top_proveedor,
                total_anterior: drillRubro.total_anterior,
                variacion_monto: drillRubro.variacion_monto,
                variacion_pct: drillRubro.variacion_pct,
                es_nuevo_mes: drillRubro.es_nuevo_mes
            }];
        subs.forEach(s => {
            if (!excelSelectedSubKeys.has(`${drillRubro.nombre}||${s.nombre}`)) return;
            activeItems.push({
                type: 'drill_sub',
                categoria: drillRubro.nombre,
                subcategoria: s.nombre === 'Sin Subcategoría' ? '' : s.nombre,
                label: s.nombre,
                total: Number(s.total || 0),
                comprobantes_count: s.comprobantes_count || 0,
                proveedores_count: s.proveedores_count || 0,
                top_proveedor: s.top_proveedor || '',
                total_anterior: s.total_anterior,
                variacion_monto: s.variacion_monto,
                variacion_pct: s.variacion_pct,
                es_nuevo_mes: s.es_nuevo_mes
            });
        });
        activeItems.sort((a, b) => b.total - a.total);
        return activeItems;
    }

    const isSub = (dashboardRubroViewMode === 'subcategoria');

    if (!isSub) {
        rubros.forEach(r => {
            const subs = Array.isArray(r.subcategorias) && r.subcategorias.length > 0
                ? r.subcategorias
                : [{
                    categoria: r.nombre,
                    nombre: 'Sin Subcategoría',
                    label: r.nombre,
                    total: r.total,
                    comprobantes_count: r.comprobantes_count,
                    proveedores_count: r.proveedores_count,
                    top_proveedor: r.top_proveedor,
                    total_anterior: r.total_anterior,
                    variacion_monto: r.variacion_monto,
                    variacion_pct: r.variacion_pct,
                    es_nuevo_mes: r.es_nuevo_mes
                }];

            const selectedSubs = subs.filter(s => excelSelectedSubKeys.has(`${r.nombre}||${s.nombre}`));
            if (selectedSubs.length === 0) return;

            const realSubsCount = subs.filter(s => s.nombre !== 'Sin Subcategoría').length;

            if (selectedSubs.length === subs.length) {
                activeItems.push({
                    type: 'categoria',
                    categoria: r.nombre,
                    subcategoria: '',
                    label: r.nombre,
                    subcategorias_count: realSubsCount,
                    total: r.total,
                    comprobantes_count: r.comprobantes_count,
                    proveedores_count: r.proveedores_count,
                    top_proveedor: r.top_proveedor,
                    total_anterior: r.total_anterior,
                    variacion_monto: r.variacion_monto,
                    variacion_pct: r.variacion_pct,
                    es_nuevo_mes: r.es_nuevo_mes
                });
            } else {
                // Selección parcial de subcategorías dentro de esta categoría
                const subTotal = selectedSubs.reduce((a, s) => a + Number(s.total || 0), 0);
                const subComp = selectedSubs.reduce((a, s) => a + Number(s.comprobantes_count || 0), 0);
                const subPrev = selectedSubs.reduce((a, s) => a + Number(s.total_anterior || 0), 0);
                const hasPrev = selectedSubs.some(s => s.total_anterior !== null && s.total_anterior !== undefined);
                const varM = hasPrev ? Math.round((subTotal - subPrev) * 100) / 100 : null;
                const varP = (hasPrev && subPrev > 0.01) ? Math.round(((subTotal - subPrev) / subPrev) * 1000) / 10 : null;
                const topSub = [...selectedSubs].sort((a, b) => b.total - a.total)[0];
                activeItems.push({
                    type: 'categoria',
                    categoria: r.nombre,
                    subcategoria: '',
                    label: `${r.nombre} (${selectedSubs.length}/${subs.length} sub)`,
                    subcategorias_count: selectedSubs.length,
                    total: Math.round(subTotal * 100) / 100,
                    comprobantes_count: subComp,
                    proveedores_count: topSub?.proveedores_count || 0,
                    top_proveedor: topSub?.top_proveedor || r.top_proveedor,
                    total_anterior: hasPrev ? subPrev : null,
                    variacion_monto: varM,
                    variacion_pct: varP,
                    es_nuevo_mes: hasPrev && subPrev <= 0.01 && subTotal > 0.01
                });
            }
        });
    } else {
        rubros.forEach(r => {
            const subs = Array.isArray(r.subcategorias) && r.subcategorias.length > 0 ? r.subcategorias : [];
            subs.forEach(s => {
                if (!excelSelectedSubKeys.has(`${r.nombre}||${s.nombre}`)) return;
                activeItems.push({
                    type: 'subcategoria',
                    categoria: r.nombre,
                    subcategoria: s.nombre === 'Sin Subcategoría' ? '' : s.nombre,
                    label: s.label || (s.nombre !== 'Sin Subcategoría' ? `${r.nombre} > ${s.nombre}` : r.nombre),
                    total: Number(s.total || 0),
                    comprobantes_count: s.comprobantes_count || 0,
                    proveedores_count: s.proveedores_count || 0,
                    top_proveedor: s.top_proveedor || '',
                    total_anterior: s.total_anterior,
                    variacion_monto: s.variacion_monto,
                    variacion_pct: s.variacion_pct,
                    es_nuevo_mes: s.es_nuevo_mes
                });
            });
        });
    }

    activeItems.sort((a, b) => b.total - a.total);
    return activeItems;
}

function getOrCreateRubroTooltipEl() {
    let el = document.getElementById('rubro-chart-ext-tooltip');
    if (!el && document.body) {
        el = document.createElement('div');
        el.id = 'rubro-chart-ext-tooltip';
        el.className = 'rubro-ext-tooltip';
        document.body.appendChild(el);
        window.addEventListener('scroll', hideRubroExternalTooltip, { passive: true });
    }
    return el;
}

function hideRubroExternalTooltip() {
    const el = document.getElementById('rubro-chart-ext-tooltip');
    if (el) el.classList.remove('visible');
}

function renderRubroChartFromState() {
    const ctxRubro = document.getElementById('chart-rubro');
    if (!ctxRubro || typeof Chart === 'undefined' || !dashboardRawData) return;
    hideRubroExternalTooltip();
    if (chartRubro) chartRubro.destroy();

    const rubrosAll = getNormalizedRubrosDetalle(dashboardRawData);
    const grandTotalAll = rubrosAll.reduce((acc, r) => acc + Number(r.total || 0), 0);
    const drillRubro = getActiveDrillRubro();
    const activeItems = computeActiveRubroItemsFromExcelSelection();
    const totalSelected = activeItems.reduce((acc, it) => acc + Number(it.total || 0), 0);

    // Aplicar alcance rápido (en modo Drill-Down se muestran TODAS las subcategorías de la categoría)
    let slices = [];
    let hiddenOtrosItems = [];
    if (drillRubro) {
        slices = activeItems.slice();
    } else if (dashboardRubroScope === 'top7_otros' && activeItems.length > 7) {
        slices = activeItems.slice(0, 7);
        hiddenOtrosItems = activeItems.slice(7);
    } else if (dashboardRubroScope === 'top7' && activeItems.length > 7) {
        slices = activeItems.slice(0, 7);
    } else if (dashboardRubroScope === 'top12' && activeItems.length > 12) {
        slices = activeItems.slice(0, 12);
        hiddenOtrosItems = activeItems.slice(12);
    } else {
        slices = activeItems.slice();
    }

    if (hiddenOtrosItems.length > 0) {
        const otrosTotal = Math.round(hiddenOtrosItems.reduce((a, x) => a + x.total, 0) * 100) / 100;
        const otrosComp = hiddenOtrosItems.reduce((a, x) => a + (x.comprobantes_count || 0), 0);
        const otrosPrev = hiddenOtrosItems.reduce((a, x) => a + Number(x.total_anterior || 0), 0);
        const hasPrev = hiddenOtrosItems.some(x => x.total_anterior !== null && x.total_anterior !== undefined);
        const varM = hasPrev ? Math.round((otrosTotal - otrosPrev) * 100) / 100 : null;
        const varP = (hasPrev && otrosPrev > 0.01) ? Math.round(((otrosTotal - otrosPrev) / otrosPrev) * 1000) / 10 : null;
        slices.push({
            type: 'otros',
            categoria: '__otros__',
            subcategoria: '',
            label: `Otros (${hiddenOtrosItems.length} ${dashboardRubroViewMode === 'subcategoria' ? 'subrubros' : 'rubros'})`,
            total: otrosTotal,
            comprobantes_count: otrosComp,
            proveedores_count: 0,
            top_proveedor: hiddenOtrosItems.slice(0, 3).map(x => x.label).join(', '),
            total_anterior: hasPrev ? otrosPrev : null,
            variacion_monto: varM,
            variacion_pct: varP,
            es_nuevo_mes: false,
            otros_count: hiddenOtrosItems.length
        });
    }

    const totalVisible = slices.reduce((acc, s) => acc + Number(s.total || 0), 0);
    const pctOfGrand = grandTotalAll > 0 ? Math.min(100, (totalVisible / grandTotalAll) * 100) : 0;

    slices = slices.map((s, idx) => ({
        ...s,
        color: s.type === 'otros'
            ? RUBRO_OTROS_COLOR
            : RUBRO_CURATED_PALETTE[idx % RUBRO_CURATED_PALETTE.length],
        pct_visible: totalVisible > 0 ? Math.round((s.total / totalVisible) * 1000) / 10 : 0,
        pct_grand: grandTotalAll > 0 ? Math.round((s.total / grandTotalAll) * 1000) / 10 : 0
    }));

    const prevLabel = dashboardRawData?.rubros_insights?.prev_mes_label || '';

    // Plugins inline de Chart.js: Total en el centro + Porcentajes nítidos sobre porciones grandes
    const centerLine1 = slices.length > 0 ? formatCurrencyCompact(totalVisible) : '$ 0';
    let centerLine2 = 'Sin datos';
    let centerLine3 = '';
    if (slices.length > 0) {
        if (drillRubro) {
            const catShort = drillRubro.nombre.length > 18 ? drillRubro.nombre.slice(0, 16) + '…' : drillRubro.nombre;
            centerLine2 = `${catShort} · ${pctOfGrand.toFixed(1)}%`;
            centerLine3 = `${slices.length} subcategoría${slices.length === 1 ? '' : 's'}`;
        } else if (dashboardRubroScope === 'top7') {
            centerLine2 = `Top ${slices.length} · ${pctOfGrand.toFixed(1)}% del total`;
            centerLine3 = `${activeItems.length} activos en filtro`;
        } else if (hiddenOtrosItems.length > 0) {
            centerLine2 = `${pctOfGrand.toFixed(1)}% del gasto total`;
            centerLine3 = `Top ${slices.length - 1} + ${hiddenOtrosItems.length} en Otros`;
        } else {
            centerLine2 = pctOfGrand >= 99.5 ? '100% del gasto' : `Selección · ${pctOfGrand.toFixed(1)}%`;
            centerLine3 = `${slices.length} ${dashboardRubroViewMode === 'subcategoria' ? 'subrubros' : 'rubros'}`;
        }
    }

    const rubroCenterTextPlugin = {
        id: 'rubroCenterText',
        afterDatasetsDraw(chart) {
            const meta = chart.getDatasetMeta(0);
            if (!meta || !meta.data || meta.data.length === 0) return;
            const { x, y } = meta.data[0];
            const ctx = chart.ctx;
            ctx.save();
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';

            ctx.font = '800 18px "Albert Sans", sans-serif';
            ctx.fillStyle = '#0f172a';
            ctx.fillText(centerLine1, x, y - 10);

            ctx.font = '700 11px "Albert Sans", sans-serif';
            ctx.fillStyle = '#475569';
            ctx.fillText(centerLine2, x, y + 10);

            if (centerLine3) {
                ctx.font = '600 10px "Albert Sans", sans-serif';
                ctx.fillStyle = '#64748b';
                ctx.fillText(centerLine3, x, y + 25);
            }
            ctx.restore();
        }
    };

    const rubroSlicePercentPlugin = {
        id: 'rubroSlicePercent',
        afterDatasetsDraw(chart) {
            if (!slices.length || totalVisible <= 0) return;
            const meta = chart.getDatasetMeta(0);
            const ctx = chart.ctx;
            ctx.save();
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.font = '800 11px "Albert Sans", sans-serif';

            meta.data.forEach((arc, i) => {
                const sl = slices[i];
                if (!sl || sl.pct_visible < 5.5) return;
                const angle = (arc.startAngle + arc.endAngle) / 2;
                const radius = (arc.innerRadius + arc.outerRadius) / 2;
                const px = arc.x + Math.cos(angle) * radius;
                const py = arc.y + Math.sin(angle) * radius;
                ctx.fillStyle = sl.type === 'otros' ? '#334155' : '#ffffff';
                ctx.fillText(`${Math.round(sl.pct_visible)}%`, px, py);
            });
            ctx.restore();
        }
    };

    const rubroExternalTooltipHandler = (context) => {
        const { chart, tooltip } = context;
        const tooltipEl = getOrCreateRubroTooltipEl();
        if (!tooltipEl) return;

        if (!tooltip || tooltip.opacity === 0 || !tooltip.dataPoints || tooltip.dataPoints.length === 0) {
            tooltipEl.classList.remove('visible');
            return;
        }

        const idx = tooltip.dataPoints[0].dataIndex;
        const sl = slices[idx];
        if (!sl) {
            tooltipEl.classList.remove('visible');
            return;
        }

        const deltaHtml = buildDeltaBadgeHtml(sl.variacion_pct, sl.es_nuevo_mes, prevLabel);
        const showGrand = Math.abs(sl.pct_visible - sl.pct_grand) >= 0.2;

        let metaRows = '';
        if (showGrand) {
            metaRows += `<div class="rubro-ext-tt-meta">Peso sobre total general: <strong>${sl.pct_grand.toFixed(1)}%</strong></div>`;
        }
        if (sl.es_nuevo_mes) {
            metaRows += `<div class="rubro-ext-tt-meta">vs ${escapeHtml(prevLabel || 'mes ant.')}: <strong style="color: #4338ca;">Nuevo en este período</strong></div>`;
        } else if (sl.variacion_pct !== null && sl.variacion_pct !== undefined && prevLabel) {
            const vNum = Number(sl.variacion_pct);
            const vColor = vNum > 0.5 ? '#dc2626' : (vNum < -0.5 ? '#059669' : '#475569');
            const vTxt = vNum > 0 ? `▲ +${vNum.toFixed(1)}%` : (vNum < 0 ? `▼ ${vNum.toFixed(1)}%` : '= 0%');
            metaRows += `<div class="rubro-ext-tt-meta">vs ${escapeHtml(prevLabel)}: <strong style="color: ${vColor};">${vTxt}</strong></div>`;
        }

        let hintHtml = '';
        if (sl.type === 'otros') {
            if (sl.top_proveedor) {
                metaRows += `<div class="rubro-ext-tt-meta">Incluye: <strong>${escapeHtml(sl.top_proveedor)}…</strong></div>`;
            }
            hintHtml = `<div class="rubro-ext-tt-hint"><i class="fa-solid fa-up-right-and-down-left-from-center"></i> Clic para expandir todos los rubros</div>`;
        } else {
            if (sl.comprobantes_count) {
                metaRows += `<div class="rubro-ext-tt-meta">Facturas: <strong>${sl.comprobantes_count}</strong>${sl.proveedores_count ? ` · Proveedores: <strong>${sl.proveedores_count}</strong>` : ''}</div>`;
            }
            if (sl.top_proveedor) {
                metaRows += `<div class="rubro-ext-tt-meta">Principal: <strong>${escapeHtml(sl.top_proveedor)}</strong></div>`;
            }
            if (sl.type === 'categoria') {
                hintHtml = `<div class="rubro-ext-tt-hint"><i class="fa-solid fa-magnifying-glass-plus"></i> Clic para ver subcategorías de ${escapeHtml(sl.categoria)}</div>`;
            } else if (sl.type === 'drill_sub' || sl.type === 'subcategoria') {
                hintHtml = `<div class="rubro-ext-tt-hint"><i class="fa-solid fa-ranking-star"></i> Clic para ver proveedores en el Ranking</div>`;
            }
        }

        tooltipEl.innerHTML = `
            <div class="rubro-ext-tt-head">
                <div class="rubro-ext-tt-title">
                    <span class="rubro-ext-tt-dot" style="background: ${sl.color};"></span>
                    <span>${escapeHtml(sl.label)}</span>
                </div>
                ${deltaHtml}
            </div>
            <div class="rubro-ext-tt-body">
                <div class="rubro-ext-tt-kpi">
                    <span class="rubro-ext-tt-amount">${formatCurrency(sl.total)}</span>
                    <span class="rubro-ext-tt-pct">${sl.pct_visible.toFixed(1)}%</span>
                </div>
                ${metaRows}
            </div>
            ${hintHtml}
        `;

        // Posicionamiento inteligente en viewport sin pisar el anillo ni cortarse en bordes
        const rect = chart.canvas.getBoundingClientRect();
        const ttW = tooltipEl.offsetWidth || 274;
        const ttH = tooltipEl.offsetHeight || 140;
        const anchorX = rect.left + tooltip.caretX;
        const anchorY = rect.top + tooltip.caretY;
        const centerX = rect.left + rect.width / 2;

        // Colocar hacia el lado exterior del arco (derecha si el arco está a la derecha, izquierda si está a la izquierda)
        let left = (anchorX >= centerX) ? (anchorX + 18) : (anchorX - ttW - 18);
        if (left + ttW > window.innerWidth - 12) {
            left = anchorX - ttW - 18;
        }
        if (left < 12) {
            left = Math.min(window.innerWidth - ttW - 12, anchorX + 18);
        }
        left = Math.max(12, Math.min(left, window.innerWidth - ttW - 12));

        let top = anchorY - ttH / 2;
        if (top < 12) top = 12;
        if (top + ttH > window.innerHeight - 12) {
            top = Math.max(12, window.innerHeight - ttH - 12);
        }

        tooltipEl.style.left = `${Math.round(left)}px`;
        tooltipEl.style.top = `${Math.round(top)}px`;
        tooltipEl.classList.add('visible');
    };

    chartRubro = new Chart(ctxRubro, {
        type: 'doughnut',
        data: {
            labels: slices.length ? slices.map(s => s.label) : ['Sin Datos'],
            datasets: [{
                data: slices.length ? slices.map(s => s.total) : [0],
                backgroundColor: slices.length ? slices.map(s => s.color) : ['#e2e8f0'],
                borderWidth: 2,
                borderColor: '#ffffff',
                hoverOffset: 8
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            cutout: '60%',
            onClick: (evt, elements) => {
                hideRubroExternalTooltip();
                if (!elements || elements.length === 0) return;
                const sl = slices[elements[0].index];
                if (sl) handleRubroSliceClick(sl);
            },
            plugins: {
                legend: { display: false },
                tooltip: {
                    enabled: false,
                    external: rubroExternalTooltipHandler
                }
            }
        },
        plugins: [rubroCenterTextPlugin, rubroSlicePercentPlugin]
    });

    renderRubroKpiBreakdown(slices, prevLabel);
    updateExcelFilterSummary(activeItems.length, totalSelected, grandTotalAll);
    updateRestoreViewButtonVisibility();
}

function handleRubroSliceClick(sl) {
    if (!sl) return;
    if (sl.type === 'otros') {
        setRubroScope('all');
        showToast('Mostrando todos los rubros activos', 'info');
        return;
    }
    if (sl.type === 'drill_sub') {
        applySingleSubToRanking(sl.categoria, sl.subcategoria);
        return;
    }
    if (sl.type === 'categoria' && sl.categoria) {
        enterRubroDrillDown(sl.categoria);
        return;
    }
    if (sl.type === 'subcategoria' && sl.categoria) {
        applySingleSubToRanking(sl.categoria, sl.subcategoria);
    }
}

function renderRubroKpiBreakdown(slices, prevLabel) {
    const container = document.getElementById('rubro-kpi-breakdown');
    if (!container) return;

    if (!slices || slices.length === 0) {
        container.innerHTML = `<div style="text-align: center; color: #64748b; padding: 2.5rem 1rem; font-size: 0.85rem; font-weight: 600;">No hay rubros seleccionados en el filtro inferior. Marcá al menos una categoría o tocá "Restaurar vista".</div>`;
        return;
    }

    container.innerHTML = slices.map((sl, idx) => {
        const deltaHtml = buildDeltaBadgeHtml(sl.variacion_pct, sl.es_nuevo_mes, prevLabel);
        const isOtros = (sl.type === 'otros');
        const isCat = (sl.type === 'categoria');
        const isDrillSub = (sl.type === 'drill_sub');
        const subHintPill = (isCat && sl.subcategorias_count > 0)
            ? `<span style="font-size: 0.68rem; font-weight: 700; color: #2563eb; background: #eff6ff; border: 1px solid #bfdbfe; padding: 0px 6px; border-radius: 999px; white-space: nowrap;" title="Clic para abrir drill-down de subcategorías">${sl.subcategorias_count} sub ▸</span>`
            : (isCat ? `<span style="font-size: 0.68rem; font-weight: 700; color: #64748b; white-space: nowrap;">▸</span>` : '');

        const metaLeft = isOtros
            ? `<i class="fa-solid fa-up-right-and-down-left-from-center"></i> Clic para ver los ${sl.otros_count} rubros agrupados`
            : `${sl.comprobantes_count || 0} comp.${sl.proveedores_count ? ` · ${sl.proveedores_count} prov.` : ''}${isDrillSub ? ` · ${sl.pct_grand.toFixed(1)}% del total general` : ''}`;
        const metaRight = isOtros
            ? escapeHtml(String(sl.top_proveedor || '').slice(0, 46)) + (String(sl.top_proveedor || '').length > 46 ? '…' : '')
            : (sl.top_proveedor ? `Top: <strong>${escapeHtml(sl.top_proveedor)}</strong>` : '');

        return `
            <div class="rubro-kpi-row ${isOtros ? 'is-otros' : ''}" data-slice-idx="${idx}" title="${isCat ? 'Clic para hacer drill-down en las subcategorías de ' + escapeHtml(sl.categoria) : (isDrillSub ? 'Clic para filtrar proveedores en el Ranking' : '')}">
                <div class="rubro-kpi-row-top">
                    <div class="rubro-kpi-name" title="${escapeHtml(sl.label)}">
                        <span class="rubro-kpi-dot" style="background: ${sl.color};"></span>
                        <span style="overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">${escapeHtml(sl.label)}</span>
                        ${subHintPill}
                    </div>
                    <div class="rubro-kpi-amounts">
                        ${deltaHtml}
                        <span style="font-weight: 800; font-size: 0.86rem; color: #0f172a;">${formatCurrency(sl.total)}</span>
                        <span style="font-weight: 800; font-size: 0.78rem; color: #2563eb; min-width: 42px; text-align: right;">${sl.pct_visible.toFixed(1)}%</span>
                    </div>
                </div>
                <div class="rubro-kpi-bar-bg">
                    <div class="rubro-kpi-bar-fill" style="width: ${Math.min(100, sl.pct_visible)}%; background: ${sl.color};"></div>
                </div>
                <div class="rubro-kpi-meta">
                    <span>${metaLeft}</span>
                    <span>${metaRight}</span>
                </div>
            </div>
        `;
    }).join('');

    container.querySelectorAll('.rubro-kpi-row').forEach(rowEl => {
        rowEl.addEventListener('click', () => {
            const i = parseInt(rowEl.getAttribute('data-slice-idx'), 10);
            if (!isNaN(i) && slices[i]) {
                handleRubroSliceClick(slices[i]);
            }
        });
    });
}

// ======================================================
// FILTRO JERÁRQUICO ESTILO EXCEL (CATEGORÍA / CAT + SUB)
// ======================================================

function updateExcelFilterSummary(activeCount, totalSelected, grandTotal) {
    const el = document.getElementById('excel-filter-summary');
    if (!el) return;
    const drillRubro = getActiveDrillRubro();
    if (drillRubro) {
        const keys = getCatLeafKeys(drillRubro);
        const onCount = keys.filter(k => excelSelectedSubKeys.has(k)).length;
        const pct = drillRubro.total > 0 ? Math.min(100, (totalSelected / drillRubro.total) * 100) : 0;
        el.textContent = `Drill ${drillRubro.nombre}: ${onCount} de ${keys.length} subcategorías · ${formatCurrency(totalSelected)} (${pct.toFixed(1)}%)`;
        return;
    }
    const rubros = getNormalizedRubrosDetalle(dashboardRawData);
    const totalCats = rubros.length;
    const checkedCats = rubros.filter(r => getCatLeafKeys(r).some(k => excelSelectedSubKeys.has(k))).length;
    const pct = grandTotal > 0 ? Math.min(100, (totalSelected / grandTotal) * 100) : 0;
    el.textContent = `${checkedCats} de ${totalCats} categorías · ${formatCurrency(totalSelected)} (${pct.toFixed(1)}%)`;
}

function setExcelFilterMode(mode) {
    excelFilterMode = (mode === 'catsub') ? 'catsub' : 'cat';
    const bCat = document.getElementById('btn-excel-lvl-cat');
    const bSub = document.getElementById('btn-excel-lvl-catsub');
    if (bCat) bCat.classList.toggle('active', excelFilterMode === 'cat');
    if (bSub) bSub.classList.toggle('active', excelFilterMode === 'catsub');

    if (excelFilterMode === 'catsub') {
        // Expandir automáticamente las Top 5 categorías para mostrar subcategorías de inmediato
        const rubros = getNormalizedRubrosDetalle(dashboardRawData);
        rubros.slice(0, 5).forEach(r => excelExpandedCats.add(r.nombre));
    }
    renderExcelRubroFilter();
}

function toggleExcelFilterPanel() {
    excelFilterCollapsed = !excelFilterCollapsed;
    const body = document.getElementById('excel-filter-collapsible');
    const btn = document.getElementById('btn-excel-toggle-collapse');
    if (body) body.style.display = excelFilterCollapsed ? 'none' : 'block';
    if (btn) {
        btn.innerHTML = excelFilterCollapsed
            ? `<i class="fa-solid fa-chevron-down"></i> Mostrar`
            : `<i class="fa-solid fa-chevron-up"></i> Ocultar`;
    }
}

function renderExcelRubroFilter() {
    const container = document.getElementById('excel-filter-tree');
    if (!container || !dashboardRawData) return;

    const rubros = getNormalizedRubrosDetalle(dashboardRawData);
    const drillRubro = getActiveDrillRubro();
    const search = normalizeSearchText(document.getElementById('excel-filter-search')?.value || '');
    const sortMode = document.getElementById('excel-filter-sort')?.value || 'amount_desc';
    const prevLabel = dashboardRawData?.rubros_insights?.prev_mes_label || '';

    const sourceRubros = drillRubro ? [drillRubro] : rubros;
    let list = sourceRubros.map(r => {
        const subs = Array.isArray(r.subcategorias) && r.subcategorias.length > 0
            ? r.subcategorias
            : [{ nombre: 'Sin Subcategoría', total: r.total, porcentaje: r.porcentaje, variacion_pct: r.variacion_pct }];
        return { ...r, _subs: subs };
    });

    if (search) {
        list = list.filter(r => {
            if (normalizeSearchText(r.nombre).includes(search)) return true;
            return r._subs.some(s => normalizeSearchText(s.nombre).includes(search));
        });
    }

    if (sortMode === 'alpha_asc') {
        list.sort((a, b) => a.nombre.localeCompare(b.nombre, 'es'));
    } else if (sortMode === 'delta_desc') {
        list.sort((a, b) => {
            const va = (a.variacion_pct === null || a.variacion_pct === undefined) ? -9999 : Number(a.variacion_pct);
            const vb = (b.variacion_pct === null || b.variacion_pct === undefined) ? -9999 : Number(b.variacion_pct);
            return (vb - va) || (b.total - a.total);
        });
    } else {
        list.sort((a, b) => b.total - a.total);
    }

    if (list.length === 0) {
        container.innerHTML = `<div style="text-align: center; color: #64748b; padding: 1.2rem; font-size: 0.8rem; font-weight: 600;">No hay categorías ni subcategorías coincidentes con "${escapeHtml(search)}".</div>`;
        return;
    }

    const isTreeMode = Boolean(drillRubro) || (excelFilterMode === 'catsub');
    const htmlNodes = list.map((r, idx) => {
        const leafKeys = r._subs.map(s => `${r.nombre}||${s.nombre}`);
        const checkedCount = leafKeys.filter(k => excelSelectedSubKeys.has(k)).length;
        const allChecked = checkedCount === leafKeys.length && leafKeys.length > 0;
        const noneChecked = checkedCount === 0;
        const isIndeterminate = !allChecked && !noneChecked;

        const hasMultipleOrRealSubs = r._subs.some(s => s.nombre !== 'Sin Subcategoría');
        const isExpanded = Boolean(drillRubro) || (isTreeMode && hasMultipleOrRealSubs && (excelExpandedCats.has(r.nombre) || Boolean(search)));
        const deltaHtml = buildDeltaBadgeHtml(r.variacion_pct, r.es_nuevo_mes, prevLabel);

        const subsHtml = isExpanded ? `
            <div class="excel-sub-list">
                ${r._subs.map(s => {
            const sk = `${r.nombre}||${s.nombre}`;
            const sChecked = excelSelectedSubKeys.has(sk);
            const subMatch = search && normalizeSearchText(s.nombre).includes(search);
            return `
                        <label class="excel-sub-row" style="${subMatch ? 'background: #fef9c3; border-radius: 4px; padding: 1px 4px;' : ''}">
                            <span style="display: inline-flex; align-items: center; gap: 6px; min-width: 0;">
                                <input type="checkbox" data-excel-sub="${escapeHtml(sk)}" ${sChecked ? 'checked' : ''}>
                                <span style="overflow: hidden; text-overflow: ellipsis; white-space: nowrap;" title="${escapeHtml(s.nombre)}">${escapeHtml(s.nombre)}</span>
                            </span>
                            <span style="font-size: 0.72rem; font-weight: 700; color: #475569; white-space: nowrap;">${formatCurrencyCompact(s.total)}</span>
                        </label>
                    `;
        }).join('')}
            </div>
        ` : '';

        return `
            <div class="excel-cat-node ${noneChecked ? 'is-unchecked' : 'is-checked'}">
                <div class="excel-cat-row">
                    ${(isTreeMode && hasMultipleOrRealSubs) ? `
                        <button type="button" class="excel-expand-btn" data-excel-expand="${escapeHtml(r.nombre)}" title="${isExpanded ? 'Contraer subcategorías' : 'Expandir subcategorías'}">
                            <i class="fa-solid ${isExpanded ? 'fa-chevron-down' : 'fa-chevron-right'}"></i>
                        </button>
                    ` : ''}
                    <input type="checkbox" data-excel-cat="${escapeHtml(r.nombre)}" data-indeterminate="${isIndeterminate ? '1' : '0'}" ${allChecked ? 'checked' : ''}>
                    <span style="font-weight: 700; flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; cursor: pointer;" title="${escapeHtml(r.nombre)}" data-excel-cat-label="${escapeHtml(r.nombre)}">
                        ${escapeHtml(r.nombre)}
                        ${hasMultipleOrRealSubs && isTreeMode ? `<span style="font-size: 0.68rem; color: #64748b; font-weight: 600;">(${checkedCount}/${leafKeys.length})</span>` : ''}
                    </span>
                    ${deltaHtml}
                    <span style="font-weight: 800; font-size: 0.76rem; color: #0f172a; white-space: nowrap;">${formatCurrencyCompact(r.total)}</span>
                    <span style="font-size: 0.71rem; font-weight: 700; color: #2563eb; min-width: 34px; text-align: right;">${Number(r.porcentaje || 0).toFixed(0)}%</span>
                </div>
                ${subsHtml}
            </div>
        `;
    }).join('');

    container.innerHTML = `<div class="excel-cat-grid ${isTreeMode ? 'tree-mode' : ''}">${htmlNodes}</div>`;

    // Aplicar estado tri-estado real (indeterminate) y eventos limpios
    container.querySelectorAll('input[data-excel-cat]').forEach(cb => {
        if (cb.getAttribute('data-indeterminate') === '1') {
            cb.indeterminate = true;
        }
        cb.addEventListener('change', () => {
            toggleExcelCat(cb.getAttribute('data-excel-cat'), cb.checked);
        });
    });

    container.querySelectorAll('[data-excel-cat-label]').forEach(lbl => {
        lbl.addEventListener('click', () => {
            const catNom = lbl.getAttribute('data-excel-cat-label');
            const r = rubros.find(x => x.nombre === catNom);
            if (!r) return;
            const keys = getCatLeafKeys(r);
            const allOn = keys.every(k => excelSelectedSubKeys.has(k));
            toggleExcelCat(catNom, !allOn);
        });
    });

    container.querySelectorAll('input[data-excel-sub]').forEach(cb => {
        cb.addEventListener('change', () => {
            toggleExcelSub(cb.getAttribute('data-excel-sub'), cb.checked);
        });
    });

    container.querySelectorAll('button[data-excel-expand]').forEach(btn => {
        btn.addEventListener('click', () => {
            const catNom = btn.getAttribute('data-excel-expand');
            if (excelExpandedCats.has(catNom)) excelExpandedCats.delete(catNom);
            else excelExpandedCats.add(catNom);
            renderExcelRubroFilter();
        });
    });
}

function toggleExcelCat(catName, checked) {
    const rubros = getNormalizedRubrosDetalle(dashboardRawData);
    const r = rubros.find(x => x.nombre === catName);
    if (!r) return;
    getCatLeafKeys(r).forEach(k => {
        if (checked) excelSelectedSubKeys.add(k);
        else excelSelectedSubKeys.delete(k);
    });
    renderRubroChartFromState();
    renderExcelRubroFilter();
}

function toggleExcelSub(subKey, checked) {
    if (checked) excelSelectedSubKeys.add(subKey);
    else excelSelectedSubKeys.delete(subKey);
    renderRubroChartFromState();
    renderExcelRubroFilter();
}

function excelSelectAll() {
    const drillRubro = getActiveDrillRubro();
    if (drillRubro) {
        getCatLeafKeys(drillRubro).forEach(k => excelSelectedSubKeys.add(k));
    } else {
        const rubros = getNormalizedRubrosDetalle(dashboardRawData);
        rubros.forEach(r => getCatLeafKeys(r).forEach(k => excelSelectedSubKeys.add(k)));
    }
    renderRubroChartFromState();
    renderExcelRubroFilter();
}

function excelClearAll() {
    const drillRubro = getActiveDrillRubro();
    if (drillRubro) {
        getCatLeafKeys(drillRubro).forEach(k => excelSelectedSubKeys.delete(k));
    } else {
        excelSelectedSubKeys.clear();
    }
    renderRubroChartFromState();
    renderExcelRubroFilter();
}

function excelSelectTopN(n = 7) {
                        dashboardRubroDrillCat = null;
                        renderRubroDrillBar();
                        if (dashboardRawData) renderRubroInsights(dashboardRawData);
                        const rubros = getNormalizedRubrosDetalle(dashboardRawData);
                        excelSelectedSubKeys.clear();
                        rubros.slice(0, n).forEach(r => getCatLeafKeys(r).forEach(k => excelSelectedSubKeys.add(k)));
                        dashboardRubroScope = 'all';
                        ['top7_otros', 'top7', 'top12', 'all'].forEach(s => {
                            const el = document.getElementById(`btn-scope-${s}`);
                            if (el) el.classList.toggle('active', s === 'all');
                        });
                        renderRubroChartFromState();
                        renderExcelRubroFilter();
                    }

function excelExcludeGeneral() {
                        if (dashboardRubroDrillCat && dashboardRubroDrillCat.toLowerCase() === 'general') {
                            dashboardRubroDrillCat = null;
                            renderRubroDrillBar();
                            if (dashboardRawData) renderRubroInsights(dashboardRawData);
                        }
                        const rubros = getNormalizedRubrosDetalle(dashboardRawData);
                        const gen = rubros.find(r => r.nombre.toLowerCase() === 'general');
                        if (gen) {
                            getCatLeafKeys(gen).forEach(k => excelSelectedSubKeys.delete(k));
                        }
                        renderRubroChartFromState();
                        renderExcelRubroFilter();
                        showToast('Rubro "General" excluido del gráfico circular', 'info');
                    }

function applyExcelSelectionToRanking() {
                        const drillRubro = getActiveDrillRubro();
                        if (drillRubro) {
                            applyDrillCategoryToRanking();
                            return;
                        }
                        const rubros = getNormalizedRubrosDetalle(dashboardRawData);
                        const allKeys = new Set();
                        rubros.forEach(r => getCatLeafKeys(r).forEach(k => allKeys.add(k)));

                        if (excelSelectedSubKeys.size === 0) {
                            showToast('Marcá al menos una categoría antes de aplicar al Ranking', 'error');
                            return;
                        }

                        if (excelSelectedSubKeys.size >= allKeys.size) {
                            rankingExcelFilter = null;
                            renderRankingTable();
                            showToast('Ranking mostrando todos los rubros', 'info');
                            return;
                        }

                        const activeCatNames = new Set();
                        rubros.forEach(r => {
                            if (getCatLeafKeys(r).some(k => excelSelectedSubKeys.has(k))) {
                                activeCatNames.add(r.nombre);
                            }
                        });

                        rankingExcelFilter = {
                            subKeysLower: new Set(Array.from(excelSelectedSubKeys).map(k => k.toLowerCase())),
                            catNames: activeCatNames,
                            summary: activeCatNames.size <= 2
                                ? Array.from(activeCatNames).join(', ')
                                : `${activeCatNames.size} rubros (${excelSelectedSubKeys.size} subrubros)`
                        };
                        renderRankingTable();
                        const rankingEl = document.getElementById('ranking-header-title');
                        if (rankingEl) rankingEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
                        showToast(`Ranking filtrado desde Excel: ${rankingExcelFilter.summary}`, 'success');
                    }

function clearRankingExcelFilter() {
                        rankingExcelFilter = null;
                        renderRankingTable();
                        updateRestoreViewButtonVisibility();
                    }

function renderRankingTable() {
                        const tbody = document.getElementById('tbl-ranking-body');
                        if (!tbody) return;

                        const searchInput = document.getElementById('input-search-ranking');
                        const searchTerm = normalizeSearchText(searchInput ? searchInput.value : '');
                        const limitVal = document.getElementById('select-ranking-limit')?.value || '25';

                        let list = [...currentRankingList];

                        // Aplicar filtro múltiple desde el Filtro Estilo Excel si está activo
                        const excelBadgeEl = document.getElementById('ranking-excel-badge');
                        if (rankingExcelFilter && rankingExcelFilter.subKeysLower && rankingExcelFilter.subKeysLower.size > 0) {
                            list = list.filter(p => {
                                const pCat = ((p.categoria || p.rubro || 'General').trim() || 'General').toLowerCase();
                                const pSub = ((p.subcategoria || '').trim() || 'Sin Subcategoría').toLowerCase();
                                return rankingExcelFilter.subKeysLower.has(`${pCat}||${pSub}`);
                            });
                            if (excelBadgeEl) {
                                excelBadgeEl.style.display = 'inline-flex';
                                excelBadgeEl.innerHTML = `<span style="display: inline-flex; align-items: center; gap: 6px; background: #ecfeff; color: #0e7490; border: 1px solid #67e8f9; font-weight: 700; font-size: 0.76rem; padding: 3px 9px; border-radius: 999px;"><i class="fa-solid fa-table-cells"></i> Filtro Excel: ${escapeHtml(rankingExcelFilter.summary)} <button type="button" onclick="clearRankingExcelFilter()" style="background: none; border: none; color: #0e7490; cursor: pointer; font-weight: 900; padding: 0 2px;" title="Quitar filtro Excel">&times;</button></span>`;
                            }
                        } else if (excelBadgeEl) {
                            excelBadgeEl.style.display = 'none';
                            excelBadgeEl.innerHTML = '';
                        }

                        if (searchTerm) {
                            list = list.filter(p =>
                                normalizeSearchText(p.razon_social).includes(searchTerm) ||
                                normalizeSearchText(p.display_name).includes(searchTerm) ||
                                normalizeSearchText(p.alias).includes(searchTerm) ||
                                normalizeSearchText(p.cuit).includes(searchTerm) ||
                                normalizeSearchText(p.categoria || p.rubro).includes(searchTerm) ||
                                normalizeSearchText(p.subcategoria).includes(searchTerm)
                            );
                        }

                        const totalCount = list.length;
                        const badge = document.getElementById('ranking-count-badge');
                        const filterCat = document.getElementById('dash-filter-cat')?.value || 'all';
                        const filterSub = document.getElementById('dash-filter-subcat')?.value || 'all';

                        if (badge) {
                            badge.textContent = `${totalCount} proveedor${totalCount === 1 ? '' : 'es'}`;
                        }

                        const headerTitle = document.getElementById('ranking-header-title');
                        const headerSub = document.getElementById('ranking-header-subtitle');
                        if (headerTitle) {
                            if (filterCat && filterCat !== 'all') {
                                const subPart = (filterSub && filterSub !== 'all') ? ` > ${filterSub}` : '';
                                headerTitle.textContent = `🏆 Ranking de Consumo en ${filterCat}${subPart}`;
                            } else {
                                headerTitle.textContent = '🏆 Ranking de Consumo & Facturación por Proveedor';
                            }
                        }
                        if (headerSub) {
                            if (filterCat && filterCat !== 'all') {
                                headerSub.textContent = `Proveedores ordenados por facturación en el rubro ${filterCat}.`;
                            } else {
                                headerSub.textContent = 'Listado ordenado por mayor volumen de facturación según los filtros aplicados.';
                            }
                        }

                        if (limitVal !== 'all') {
                            const numLimit = parseInt(limitVal, 10);
                            if (!isNaN(numLimit)) list = list.slice(0, numLimit);
                        }

                        if (!list || list.length === 0) {
                            tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; color: #64748b; padding: 2.5rem;">No se encontraron proveedores para los filtros seleccionados.</td></tr>`;
                            return;
                        }

                        tbody.innerHTML = list.map(p => {
                            let rankBadge = `<span style="font-weight: 800; color: #64748b; font-size: 0.9rem;">#${p.rank}</span>`;
                            if (p.rank === 1) rankBadge = `<span style="background: #fef08a; color: #854d0e; padding: 3px 8px; border-radius: 999px; font-weight: 800; font-size: 0.85rem;"><i class="fa-solid fa-crown"></i> #1</span>`;
                            else if (p.rank === 2) rankBadge = `<span style="background: #f1f5f9; color: #334155; padding: 3px 8px; border-radius: 999px; font-weight: 800; font-size: 0.85rem;"><i class="fa-solid fa-medal"></i> #2</span>`;
                            else if (p.rank === 3) rankBadge = `<span style="background: #ffedd5; color: #9a3412; padding: 3px 8px; border-radius: 999px; font-weight: 800; font-size: 0.85rem;"><i class="fa-solid fa-medal"></i> #3</span>`;

                            const hasAlias = Boolean(p.alias && p.alias.trim());
                            const mainName = hasAlias ? p.alias : (p.display_name || p.razon_social);
                            const subName = hasAlias ? (p.display_name || p.razon_social) : '';
                            const catName = p.categoria || p.rubro || 'General';
                            const totalAmount = p.total_neto !== undefined ? p.total_neto : p.total;

                            return `
            <tr>
                <td style="text-align: center;">${rankBadge}</td>
                <td>
                    <div style="font-weight: 800; color: #0f172a; font-size: 0.95rem;">${escapeHtml(mainName)}</div>
                    ${subName ? `<div style="font-size: 0.76rem; color: #64748b; font-weight: 500;">${escapeHtml(subName)}</div>` : ''}
                    <div style="font-family: monospace; font-size: 0.74rem; color: #94a3b8;">${escapeHtml(p.cuit || '')}</div>
                </td>
                <td>
                    <span class="badge" style="background: #eff6ff; color: #1d4ed8; font-weight: 700; font-size: 0.78rem; padding: 3px 8px; border-radius: 6px; border: 1px solid #bfdbfe;">
                        ${escapeHtml(catName)}
                    </span>
                </td>
                <td>
                    ${p.subcategoria ? `
                        <span class="badge" style="background: #f8fafc; color: #475569; font-weight: 600; font-size: 0.76rem; padding: 2px 7px; border-radius: 6px; border: 1px solid #cbd5e1;">
                            ${escapeHtml(p.subcategoria)}
                        </span>
                    ` : `<span style="color: #cbd5e1; font-size: 0.8rem;">-</span>`}
                </td>
                <td style="text-align: center;">
                    <span style="background: #f1f5f9; color: #334155; font-weight: 700; font-size: 0.8rem; padding: 2px 8px; border-radius: 999px;">
                        ${p.comprobantes_count || p.cantidad_facturas || 0}
                    </span>
                </td>
                <td style="text-align: right; font-weight: 800; color: #0f172a; font-size: 0.95rem; vertical-align: middle;">
                    <div>${formatCurrency(totalAmount)}</div>
                    ${(p.total_nc && p.total_nc > 0) ? `
                        <div style="font-size: 0.74rem; color: #64748b; font-weight: 600; margin-top: 2px;" title="Facturado Bruto: ${formatCurrency(p.total_bruto)} | Notas de Crédito: -${formatCurrency(p.total_nc)}">
                            Bruto: ${formatCurrency(p.total_bruto)}
                        </div>
                    ` : ''}
                </td>
                <td>
                    <div style="display: flex; align-items: center; gap: 8px;">
                        <div style="flex: 1; background: #f1f5f9; border-radius: 999px; height: 7px; overflow: hidden;">
                            <div style="background: var(--primary-accent); height: 100%; width: ${Math.min(p.porcentaje || 0, 100)}%; border-radius: 999px;"></div>
                        </div>
                        <span style="font-size: 0.78rem; font-weight: 700; color: #475569; min-width: 42px; text-align: right;">${p.porcentaje || 0}%</span>
                    </div>
                </td>
            </tr>
        `;
                        }).join('');
                    }

function filterRankingTable(term) {
                        renderRankingTable();
                    }

// ==========================================
// MAPA DE CALOR: RECEPCIÓN DE FACTURAS POR DÍA
// ==========================================

function renderHeatmap(mapaCalor) {
                        const section = document.getElementById('section-heatmap-facturas');
                        if (!section) return;

                        if (!mapaCalor) {
                            mapaCalor = {
                                total_facturas: 0,
                                dias_semana: [],
                                fechas: [],
                                dia_pico: { nombre: '-', cantidad: 0 },
                                fecha_record: { fecha: '-', cantidad: 0 }
                            };
                        }

                        const totalFacturas = mapaCalor.total_facturas || 0;
                        const diasSemana = mapaCalor.dias_semana || [];
                        const fechas = mapaCalor.fechas || [];
                        const diaPico = mapaCalor.dia_pico || { nombre: '-', cantidad: 0 };
                        const fechaRecord = mapaCalor.fecha_record || { fecha: '-', cantidad: 0 };

                        const isSingleMonth = currentMonth && currentMonth !== 'all';
                        const periodoTexto = isSingleMonth ? 'del mes' : 'del período';

                        // 1. Badge del encabezado y KPIs
                        const badgeCount = document.getElementById('heatmap-total-count');
                        if (badgeCount) badgeCount.textContent = totalFacturas.toLocaleString('es-AR');

                        const totalBadge = document.getElementById('heatmap-total-badge');
                        if (totalBadge) {
                            totalBadge.innerHTML = `<i class="fa-solid fa-receipt" style="margin-right: 5px;"></i> Facturas totales ${periodoTexto}: <strong style="margin-left: 4px; color: #1d4ed8;">${totalFacturas.toLocaleString('es-AR')}</strong>`;
                        }

                        const kpiTotal = document.getElementById('heatmap-kpi-total');
                        if (kpiTotal) kpiTotal.textContent = totalFacturas.toLocaleString('es-AR');

                        const kpiTotalSub = document.getElementById('heatmap-kpi-total-sub');
                        if (kpiTotalSub) kpiTotalSub.textContent = isSingleMonth ? 'Comprobantes en el mes seleccionado' : 'Comprobantes en todo el histórico';

                        const kpiPico = document.getElementById('heatmap-kpi-diapico');
                        if (kpiPico) {
                            kpiPico.textContent = diaPico.cantidad > 0 ? `${diaPico.nombre} (${diaPico.cantidad})` : '-';
                        }
                        const kpiPicoSub = document.getElementById('heatmap-kpi-diapico-sub');
                        if (kpiPicoSub) {
                            const pctPico = totalFacturas > 0 ? ((diaPico.cantidad / totalFacturas) * 100).toFixed(1) : '0';
                            kpiPicoSub.textContent = diaPico.cantidad > 0 ? `${pctPico}% de todas las facturas` : 'Sin comprobantes';
                        }

                        const kpiRecord = document.getElementById('heatmap-kpi-record');
                        if (kpiRecord) {
                            if (fechaRecord.fecha && fechaRecord.fecha !== '-' && fechaRecord.cantidad > 0) {
                                const parts = fechaRecord.fecha.split('-');
                                const fechaFmt = parts.length === 3 ? `${parts[2]}/${parts[1]}/${parts[0]}` : fechaRecord.fecha;
                                kpiRecord.textContent = `${fechaFmt} (${fechaRecord.cantidad})`;
                            } else {
                                kpiRecord.textContent = '-';
                            }
                        }

                        const activeDays = fechas.filter(f => f.cantidad > 0).length || (totalFacturas > 0 ? 1 : 0);
                        const avgPerDay = activeDays > 0 ? (totalFacturas / activeDays).toFixed(1) : '0';
                        const kpiProm = document.getElementById('heatmap-kpi-promedio');
                        if (kpiProm) kpiProm.textContent = `${avgPerDay} / día`;

                        const kpiPromSub = document.getElementById('heatmap-kpi-promedio-sub');
                        if (kpiPromSub) {
                            kpiPromSub.textContent = `${activeDays} día${activeDays === 1 ? '' : 's'} con recepción registrada`;
                        }

                        // 2. Renderizar Cuadrícula de 7 Días de la Semana
                        const weekdaysGrid = document.getElementById('heatmap-weekdays-grid');
                        if (weekdaysGrid) {
                            const maxDow = Math.max(...diasSemana.map(d => d.cantidad), 1);

                            weekdaysGrid.innerHTML = diasSemana.map(d => {
                                const cant = d.cantidad || 0;
                                const pct = d.porcentaje || 0;
                                const ratio = maxDow > 0 ? (cant / maxDow) : 0;
                                const isPico = Boolean(d.es_pico);

                                let plural = d.nombre.toLowerCase();
                                if (d.nombre === 'Sábado') plural = 'sábados';
                                else if (d.nombre === 'Domingo') plural = 'domingos';
                                else if (!plural.endsWith('s')) plural += 's';

                                let cardBg = '#ffffff';
                                let borderColor = '#e2e8f0';
                                let barColor = 'linear-gradient(90deg, #3b82f6, #2563eb)';
                                let badgeHtml = '';
                                let shadowStyle = 'box-shadow: 0 1px 3px rgba(0,0,0,0.02);';

                                if (isPico && cant > 0) {
                                    cardBg = '#fffaf5';
                                    borderColor = '#f97316';
                                    barColor = 'linear-gradient(90deg, #f97316, #ea580c)';
                                    shadowStyle = 'box-shadow: 0 4px 12px rgba(249, 115, 22, 0.15);';
                                    badgeHtml = `<span style="background: #ea580c; color: #ffffff; font-size: 0.68rem; font-weight: 800; padding: 2px 7px; border-radius: 999px; text-transform: uppercase; letter-spacing: 0.4px;"><i class="fa-solid fa-fire"></i> Pico</span>`;
                                } else if (ratio >= 0.7 && cant > 0) {
                                    cardBg = '#f5f7ff';
                                    borderColor = '#a5b4fc';
                                    barColor = 'linear-gradient(90deg, #6366f1, #4f46e5)';
                                } else if (ratio >= 0.35 && cant > 0) {
                                    cardBg = '#f8fafc';
                                    borderColor = '#cbd5e1';
                                    barColor = 'linear-gradient(90deg, #60a5fa, #3b82f6)';
                                } else if (cant === 0) {
                                    cardBg = '#f8fafc';
                                    borderColor = '#e2e8f0';
                                    barColor = '#cbd5e1';
                                }

                                return `
                <div style="background: ${cardBg}; border: 1.5px solid ${borderColor}; border-radius: 10px; padding: 0.9rem; display: flex; flex-direction: column; justify-content: space-between; position: relative; transition: all 0.2s ease; ${shadowStyle}">
                    <div>
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                            <span style="font-weight: 800; font-size: 0.88rem; color: #0f172a;">${d.nombre}</span>
                            ${badgeHtml}
                        </div>
                        <div style="display: flex; align-items: baseline; gap: 4px; margin-bottom: 4px;">
                            <span style="font-size: 1.5rem; font-weight: 800; color: ${isPico ? '#ea580c' : '#0f172a'};">${cant}</span>
                            <span style="font-size: 0.75rem; color: #64748b; font-weight: 600;">facturas</span>
                        </div>
                        <div style="font-size: 0.74rem; font-weight: 700; color: #475569; margin-bottom: 8px; line-height: 1.25;">
                            Todos los ${plural} ${periodoTexto}: <strong style="color: ${isPico ? '#c2410c' : '#0f172a'};">${cant}</strong>
                        </div>
                    </div>
                    <div>
                        <div style="background: #e2e8f0; height: 6px; border-radius: 999px; overflow: hidden; margin-bottom: 6px;">
                            <div style="width: ${Math.round(ratio * 100)}%; height: 100%; background: ${barColor}; border-radius: 999px;"></div>
                        </div>
                        <div style="display: flex; justify-content: space-between; font-size: 0.72rem; color: #64748b; font-weight: 600;">
                            <span>${pct}% del total</span>
                            <span style="font-weight: 700; color: #334155;">${formatCurrency(d.monto)}</span>
                        </div>
                    </div>
                </div>
            `;
                            }).join('');
                        }

                        // 3. Renderizar Cuadrícula Calendario Día a Día
                        const calGrid = document.getElementById('heatmap-calendar-grid');
                        if (calGrid) {
                            if (!fechas || fechas.length === 0) {
                                calGrid.innerHTML = `<div style="grid-column: 1 / -1; text-align: center; color: #64748b; padding: 1.5rem; font-size: 0.85rem; font-weight: 600;">No hay fechas registradas con facturas para los filtros seleccionados.</div>`;
                                return;
                            }

                            const maxFechaCant = Math.max(...fechas.map(f => f.cantidad), 1);
                            const dowAbbr = ['DOM', 'LUN', 'MAR', 'MIÉ', 'JUE', 'VIE', 'SÁB'];

                            calGrid.innerHTML = fechas.map(f => {
                                const cnt = f.cantidad || 0;
                                const ratio = maxFechaCant > 0 ? (cnt / maxFechaCant) : 0;
                                const diaNombre = dowAbbr[f.dow] || '';

                                let bg = '#f8fafc';
                                let border = '#e2e8f0';
                                let textColor = '#64748b';
                                let numColor = '#0f172a';

                                if (cnt >= 15) {
                                    bg = '#ea580c';
                                    border = '#c2410c';
                                    textColor = '#ffedd5';
                                    numColor = '#ffffff';
                                } else if (cnt >= 8) {
                                    bg = '#6366f1';
                                    border = '#4f46e5';
                                    textColor = '#e0e7ff';
                                    numColor = '#ffffff';
                                } else if (cnt >= 4) {
                                    bg = '#dbeafe';
                                    border = '#93c5fd';
                                    textColor = '#1e40af';
                                    numColor = '#1e3a8a';
                                } else if (cnt >= 1) {
                                    bg = '#eff6ff';
                                    border = '#bfdbfe';
                                    textColor = '#3b82f6';
                                    numColor = '#1d4ed8';
                                }

                                const parts = f.fecha.split('-');
                                const diaNum = parts.length === 3 ? parseInt(parts[2], 10) : f.dia_num;
                                const fechaStrFmt = parts.length === 3 ? `${parts[2]}/${parts[1]}/${parts[0]}` : f.fecha;
                                const tooltip = `Fecha: ${fechaStrFmt} (${diaNombre})&#10;Facturas recibidas: ${cnt}&#10;Monto: ${formatCurrency(f.monto)}`;

                                return `
                <div title="${tooltip}" style="background: ${bg}; border: 1px solid ${border}; border-radius: 8px; padding: 6px 4px; text-align: center; cursor: pointer; transition: transform 0.15s ease, box-shadow 0.15s ease;" onmouseenter="this.style.transform='translateY(-2px)'; this.style.boxShadow='0 4px 6px rgba(0,0,0,0.08)';" onmouseleave="this.style.transform='none'; this.style.boxShadow='none';">
                    <div style="font-size: 0.65rem; font-weight: 700; color: ${textColor}; text-transform: uppercase;">${diaNombre} ${diaNum}</div>
                    <div style="font-size: 0.95rem; font-weight: 800; color: ${numColor}; margin-top: 2px;">${cnt > 0 ? cnt : '-'}</div>
                    <div style="font-size: 0.62rem; font-weight: 600; color: ${textColor}; opacity: 0.9;">${cnt === 1 ? 'fac.' : 'facs.'}</div>
                </div>
            `;
                            }).join('');
                        }
                    }

// ==========================================
// GESTOR DE CATEGORÍAS Y SUBCATEGORÍAS
// ==========================================

function toggleCategoryManager() {
                        const body = document.getElementById('category-manager-body');
                        const chevron = document.getElementById('cat-mgr-chevron');
                        const toggleText = document.getElementById('cat-mgr-toggle-text');
                        if (!body) return;
                        if (body.style.display === 'none' || !body.style.display) {
                            body.style.display = 'block';
                            if (chevron) chevron.className = 'fa-solid fa-chevron-up';
                            if (toggleText) toggleText.innerHTML = '<i class="fa-solid fa-chevron-up"></i> Ocultar Panel';
                        } else {
                            body.style.display = 'none';
                            if (chevron) chevron.className = 'fa-solid fa-chevron-down';
                            if (toggleText) toggleText.innerHTML = '<i class="fa-solid fa-chevron-down"></i> Mostrar Panel';
                        }
                    }

async function loadCategories() {
                        try {
                            const res = await fetch('/api/categorias');
                            const data = await res.json();
                            categoriesTree = data.tree || [];
                            categoriesFlat = data.flat || [];
                            renderCategoriesTree();
                            populateParentCategorySelect();
                            populateAliasFilterCategories();
                        } catch (e) {
                            console.error("Error cargando categorías:", e);
                        }
                    }

function populateParentCategorySelect() {
                        const select = document.getElementById('cat-padre-select');
                        if (!select) return;
                        select.innerHTML = '<option value="">-- Ninguna (Categoría Principal) --</option>';
                        categoriesTree.forEach(cat => {
                            select.innerHTML += `<option value="${cat.id}">${escapeHtml(cat.nombre)}</option>`;
                        });
                    }

function renderCategoriesTree() {
                        const container = document.getElementById('categories-tree-container');
                        if (!container) return;

                        if (!categoriesTree || categoriesTree.length === 0) {
                            container.innerHTML = `<div style="text-align:center; color: #64748b; padding: 1.5rem; font-size: 0.85rem;">No hay categorías creadas. Agrega una arriba.</div>`;
                            return;
                        }

                        container.innerHTML = categoriesTree.map(cat => {
                            const subList = cat.subcategorias || [];
                            return `
            <div style="background: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 0.75rem 1rem; box-shadow: 0 1px 2px rgba(0,0,0,0.03);">
                <div style="display: flex; justify-content: space-between; align-items: center;">
                    <div style="font-weight: 700; color: #0f172a; font-size: 0.92rem; display: flex; align-items: center; gap: 8px;">
                        <span style="display: inline-block; width: 10px; height: 10px; border-radius: 50%; background: ${escapeHtml(cat.color || '#3b82f6')};"></span>
                        ${escapeHtml(cat.nombre)}
                        <span style="font-size: 0.72rem; background: #f1f5f9; color: #64748b; padding: 1px 6px; border-radius: 10px; font-weight: 600;">${subList.length} sub</span>
                    </div>
                    <div style="display: flex; gap: 6px;">
                        <button class="btn btn-sm" style="padding: 2px 8px; font-size: 0.75rem; background: #eff6ff; color: #1d4ed8; border: 1px solid #bfdbfe; border-radius: 4px; font-weight: 600; cursor: pointer;" onclick="promptAddSubcategory(${cat.id}, '${escapeHtml(cat.nombre)}')">
                            <i class="fa-solid fa-plus"></i> Sub
                        </button>
                        <button class="btn btn-sm" style="padding: 2px 8px; font-size: 0.75rem; background: #fef2f2; color: #dc2626; border: 1px solid #fecaca; border-radius: 4px; font-weight: 600; cursor: pointer;" onclick="deleteCategory(${cat.id}, '${escapeHtml(cat.nombre)}')">
                            <i class="fa-solid fa-trash"></i>
                        </button>
                    </div>
                </div>
                ${subList.length > 0 ? `
                    <div style="display: flex; flex-wrap: wrap; gap: 6px; margin-top: 0.5rem; padding-left: 1rem; border-left: 2px solid #e2e8f0;">
                        ${subList.map(sub => `
                            <span style="display: inline-flex; align-items: center; gap: 6px; background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 6px; padding: 2px 8px; font-size: 0.8rem; font-weight: 600; color: #334155;">
                                ${escapeHtml(sub.nombre)}
                                <i class="fa-solid fa-xmark" style="cursor: pointer; color: #94a3b8; font-size: 0.75rem;" title="Eliminar subcategoría" onclick="deleteCategory(${sub.id}, '${escapeHtml(sub.nombre)}')"></i>
                            </span>
                        `).join('')}
                    </div>
                ` : ''}
            </div>
        `;
                        }).join('');
                    }

async function createNewCategory() {
                        const input = document.getElementById('new-cat-name') || document.getElementById('cat-nuevo-nombre');
                        const selectPadre = document.getElementById('cat-padre-select');
                        if (!input) return;

                        const nombre = input.value.trim();
                        if (!nombre) {
                            showToast('Ingresa un nombre para la categoría', 'error');
                            return;
                        }

                        const padreId = selectPadre && selectPadre.value ? parseInt(selectPadre.value) : null;

                        try {
                            const res = await fetch('/api/categorias', {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ nombre: nombre, padre_id: padreId })
                            });
                            const data = await res.json();
                            if (data.success) {
                                showToast(`Categoría '${nombre}' guardada con éxito`, 'success');
                                input.value = '';
                                if (selectPadre) selectPadre.value = '';
                                await loadCategories();
                                applyCurrentAliasFilter();
                            } else {
                                showToast(data.message || 'Error al crear categoría', 'error');
                            }
                        } catch (e) {
                            showToast('Error de conexión al crear categoría', 'error');
                        }
                    }

async function promptAddSubcategory(padreId, padreNombre) {
                        const subNombre = prompt(`Ingresa el nombre de la subcategoría para "${padreNombre}":`);
                        if (!subNombre || !subNombre.trim()) return;

                        try {
                            const res = await fetch('/api/categorias', {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ nombre: subNombre.trim(), padre_id: padreId })
                            });
                            const data = await res.json();
                            if (data.success) {
                                showToast(`Subcategoría '${subNombre}' agregada a ${padreNombre}`, 'success');
                                await loadCategories();
                                applyCurrentAliasFilter();
                            } else {
                                showToast(data.message || 'Error al agregar subcategoría', 'error');
                            }
                        } catch (e) {
                            showToast('Error de conexión al crear subcategoría', 'error');
                        }
                    }

async function deleteCategory(id, name) {
                        if (!confirm(`¿Estás seguro de eliminar la categoría o subcategoría "${name}"?`)) return;

                        try {
                            const res = await fetch(`/api/categorias/${id}`, {
                                method: 'DELETE'
                            });
                            const data = await res.json();
                            if (data.success) {
                                showToast(`Categoría eliminada`, 'success');
                                await loadCategories();
                                applyCurrentAliasFilter();
                            } else {
                                showToast(data.message || 'Error al eliminar', 'error');
                            }
                        } catch (e) {
                            showToast('Error de conexión al eliminar categoría', 'error');
                        }
                    }

async function openConsolidarCategoriasModal() {
                        const modal = document.getElementById('modal-consolidar-categorias');
                        const body = document.getElementById('consolidar-cat-body');
                        const statusEl = document.getElementById('consolidar-cat-status');
                        const confirmBtn = document.getElementById('btn-confirm-consolidar-cat');
                        if (!modal || !body) return;

                        modal.style.display = 'flex';
                        if (confirmBtn) {
                            confirmBtn.disabled = true;
                            confirmBtn.innerHTML = `<i class="fa-solid fa-check-double"></i> Confirmar y Consolidar`;
                        }
                        if (statusEl) statusEl.textContent = 'Analizando duplicados...';
                        body.innerHTML = `<div style="text-align: center; padding: 2rem; color: #475569; font-weight: 600;"><i class="fa-solid fa-spinner fa-spin" style="color: #0e7490; font-size: 1.5rem;"></i><div style="margin-top: 8px;">Analizando categorías, subcategorías y proveedores...</div></div>`;

                        try {
                            const res = await fetch('/api/categorias/consolidar/preview');
                            const data = await res.json();
                            if (!res.ok || !data.success) {
                                throw new Error(data.message || 'No se pudo obtener la vista previa');
                            }

                            if (!data.pendiente) {
                                body.innerHTML = `
                <div style="background: #ecfdf5; border: 1px solid #a7f3d0; border-radius: 10px; padding: 1.25rem; text-align: center; color: #065f46;">
                    <i class="fa-solid fa-circle-check" style="font-size: 2rem; color: #059669; margin-bottom: 8px; display: block;"></i>
                    <div style="font-weight: 800; font-size: 1rem; margin-bottom: 4px;">Tus categorías ya están consolidadas y limpias</div>
                    <div style="font-size: 0.84rem; font-weight: 600; color: #047857;">
                        Actualmente tenés <strong>${data.categorias_antes}</strong> categorías principales y <strong>${data.subcategorias_antes}</strong> subcategorías sin redundancias pendientes.
                    </div>
                </div>
            `;
                                if (statusEl) statusEl.textContent = 'Sin cambios pendientes.';
                                if (confirmBtn) confirmBtn.disabled = true;
                                return;
                            }

                            const catMerges = data.fusiones_categorias || [];
                            const subMerges = data.fusiones_subcategorias || [];

                            body.innerHTML = `
            <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: 10px; margin-bottom: 1rem;">
                <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 0.75rem 0.9rem;">
                    <div style="font-size: 0.72rem; font-weight: 800; color: #475569; text-transform: uppercase;">Categorías Principales</div>
                    <div style="font-size: 1.15rem; font-weight: 800; color: #0f172a; margin-top: 3px;">${data.categorias_antes} <span style="color: #059669;">→ ${data.categorias_despues}</span></div>
                    <div style="font-size: 0.73rem; font-weight: 700; color: #059669;">-${data.categorias_reducidas} redundante(s)</div>
                </div>
                <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 0.75rem 0.9rem;">
                    <div style="font-size: 0.72rem; font-weight: 800; color: #475569; text-transform: uppercase;">Subcategorías</div>
                    <div style="font-size: 1.15rem; font-weight: 800; color: #0f172a; margin-top: 3px;">${data.subcategorias_antes} <span style="color: #0284c7;">→ ${data.subcategorias_despues}</span></div>
                    <div style="font-size: 0.73rem; font-weight: 700; color: #0284c7;">-${data.subcategorias_reducidas} duplicada(s)</div>
                </div>
                <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 0.75rem 0.9rem;">
                    <div style="font-size: 0.72rem; font-weight: 800; color: #475569; text-transform: uppercase;">Proveedores a Reasignar</div>
                    <div style="font-size: 1.15rem; font-weight: 800; color: #0f172a; margin-top: 3px;">${data.proveedores_afectados}</div>
                    <div style="font-size: 0.73rem; font-weight: 600; color: #64748b;">Con sincronización Firebase</div>
                </div>
            </div>

            ${catMerges.length > 0 ? `
                <div style="margin-bottom: 1rem;">
                    <div style="font-size: 0.8rem; font-weight: 800; color: #0f172a; margin-bottom: 6px;">
                        <i class="fa-solid fa-code-merge" style="color: #0e7490;"></i> Fusiones de Categorías Principales (${catMerges.length})
                    </div>
                    <div style="max-height: 220px; overflow-y: auto; border: 1px solid #e2e8f0; border-radius: 8px;">
                        <table style="width: 100%; border-collapse: collapse; font-size: 0.8rem; color: #0f172a;">
                            <thead style="position: sticky; top: 0; background: #f8fafc;">
                                <tr>
                                    <th style="padding: 6px 8px; text-align: left; border-bottom: 1px solid #cbd5e1; color: #334155;">Categoría Origen</th>
                                    <th style="padding: 6px 8px; text-align: left; border-bottom: 1px solid #cbd5e1; color: #334155;">Categoría Destino (Canónica)</th>
                                    <th style="padding: 6px 8px; text-align: left; border-bottom: 1px solid #cbd5e1; color: #334155;">Subcategorías</th>
                                    <th style="padding: 6px 8px; text-align: center; border-bottom: 1px solid #cbd5e1; color: #334155;">Provs.</th>
                                </tr>
                            </thead>
                            <tbody>
                                ${catMerges.map(m => `
                                    <tr>
                                        <td style="padding: 5px 8px; border-bottom: 1px solid #f1f5f9; color: #64748b; text-decoration: line-through;">${escapeHtml(m.origen)}</td>
                                        <td style="padding: 5px 8px; border-bottom: 1px solid #f1f5f9; font-weight: 800; color: #0f172a;">${escapeHtml(m.destino)}</td>
                                        <td style="padding: 5px 8px; border-bottom: 1px solid #f1f5f9; color: #334155; font-size: 0.76rem;">${(m.subcategorias || []).map(s => escapeHtml(s)).join(', ') || '-'}</td>
                                        <td style="padding: 5px 8px; border-bottom: 1px solid #f1f5f9; text-align: center; font-weight: 700;">${m.proveedores}</td>
                                    </tr>
                                `).join('')}
                            </tbody>
                        </table>
                    </div>
                </div>
            ` : ''}

            ${subMerges.length > 0 ? `
                <div>
                    <div style="font-size: 0.8rem; font-weight: 800; color: #0f172a; margin-bottom: 6px;">
                        <i class="fa-solid fa-tags" style="color: #2563eb;"></i> Normalización de Subcategorías Redundantes (${subMerges.length})
                    </div>
                    <div style="max-height: 180px; overflow-y: auto; border: 1px solid #e2e8f0; border-radius: 8px;">
                        <table style="width: 100%; border-collapse: collapse; font-size: 0.78rem; color: #0f172a;">
                            <thead style="position: sticky; top: 0; background: #f8fafc;">
                                <tr>
                                    <th style="padding: 6px 8px; text-align: left; border-bottom: 1px solid #cbd5e1; color: #334155;">Categoría</th>
                                    <th style="padding: 6px 8px; text-align: left; border-bottom: 1px solid #cbd5e1; color: #334155;">Subcategoría Origen</th>
                                    <th style="padding: 6px 8px; text-align: left; border-bottom: 1px solid #cbd5e1; color: #334155;">Subcategoría Destino</th>
                                    <th style="padding: 6px 8px; text-align: center; border-bottom: 1px solid #cbd5e1; color: #334155;">Provs.</th>
                                </tr>
                            </thead>
                            <tbody>
                                ${subMerges.map(s => `
                                    <tr>
                                        <td style="padding: 5px 8px; border-bottom: 1px solid #f1f5f9; font-weight: 700; color: #334155;">${escapeHtml(s.categoria)}</td>
                                        <td style="padding: 5px 8px; border-bottom: 1px solid #f1f5f9; color: #64748b; text-decoration: line-through;">${escapeHtml(s.origen)}</td>
                                        <td style="padding: 5px 8px; border-bottom: 1px solid #f1f5f9; font-weight: 800; color: #0f172a;">${escapeHtml(s.destino)}</td>
                                        <td style="padding: 5px 8px; border-bottom: 1px solid #f1f5f9; text-align: center; font-weight: 700;">${s.proveedores}</td>
                                    </tr>
                                `).join('')}
                            </tbody>
                        </table>
                    </div>
                </div>
            ` : ''}
        `;

                            if (statusEl) statusEl.textContent = `Se eliminarán ${data.filas_cat_a_eliminar} fila(s) redundante(s) de categorias_gastos (local y Firestore).`;
                            if (confirmBtn) confirmBtn.disabled = false;
                        } catch (err) {
                            body.innerHTML = `<div style="background: #fef2f2; border: 1px solid #fecaca; border-radius: 10px; padding: 1rem; color: #991b1b; font-weight: 700;">${escapeHtml(err.message || 'Error cargando vista previa')}</div>`;
                            if (statusEl) statusEl.textContent = 'Error en el análisis.';
                        }
                    }

function closeConsolidarCategoriasModal() {
                        const modal = document.getElementById('modal-consolidar-categorias');
                        if (modal) modal.style.display = 'none';
                    }

async function confirmConsolidarCategorias() {
                        const btn = document.getElementById('btn-confirm-consolidar-cat');
                        if (btn) {
                            btn.disabled = true;
                            btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Consolidando y sincronizando...`;
                        }
                        try {
                            const res = await fetch('/api/categorias/consolidar/aplicar', {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                            });
                            const data = await res.json();
                            if (!res.ok || !data.success) {
                                throw new Error(data.message || 'Error al consolidar categorías');
                            }
                            showToast(data.message || 'Categorías consolidadas con éxito', 'success');
                            closeConsolidarCategoriasModal();
                            await loadCategories();
                            await loadProveedoresAlias(true);
                            renderArcaCloudTable();
                            fetchCuentasPagarCloud();
                            fetchDashboardStats();
                        } catch (err) {
                            showToast(err.message || 'Error al aplicar consolidación', 'error');
                            if (btn) {
                                btn.disabled = false;
                                btn.innerHTML = `<i class="fa-solid fa-check-double"></i> Confirmar y Consolidar`;
                            }
                        }
                    }

// ==========================================
// TAB 5: GESTIÓN DE ALIAS Y CATEGORÍAS DE PROVEEDORES
// ==========================================

const dirtyAliasIds = new Set();
                const supplierSaveQueues = new Map();
                let lastFilteredProveedoresList = [];
                let autoCategoriaInitialized = false;

                // =====================================================
                // EXPORTAR E IMPORTAR PROVEEDORES EN EXCEL (.xlsx/.csv)
                // =====================================================
                let pendingImportProveedoresFile = null;

                function exportProveedoresExcel() {
                    const suc = document.getElementById('alias-filter-sucursal')?.value || 'all';
                    const cat = document.getElementById('alias-filter-cat')?.value || 'all';
                    const sub = document.getElementById('alias-filter-subcat')?.value || 'all';
                    const q = (document.getElementById('input-search-alias')?.value || '').trim();

                    const params = new URLSearchParams();
                    if (suc && suc !== 'all') params.append('sucursal', suc);
                    if (cat && cat !== 'all') params.append('categoria', cat);
                    if (sub && sub !== 'all') params.append('subcategoria', sub);
                    if (q) params.append('q', q);

                    const qs = params.toString() ? `?${params.toString()}` : '';
                    const isFiltered = Boolean(qs);
                    showToast(
                        isFiltered
                            ? 'Descargando Excel de proveedores (con filtros activos)...'
                            : 'Descargando Excel completo de proveedores y catálogo de rubros...',
                        'info'
                    );
                    window.location.href = `/api/proveedores/export_excel${qs}`;
                }

                function triggerImportProveedoresExcel() {
                    const inp = document.getElementById('input-import-proveedores-excel');
                    if (!inp) return;
                    inp.value = '';
                    inp.click();
                }

                function closeImportProveedoresModal() {
                    const modal = document.getElementById('modal-import-proveedores');
                    if (modal) modal.style.display = 'none';
                    pendingImportProveedoresFile = null;
                }

                async function handleImportProveedoresFile(event) {
                    const file = event?.target?.files?.[0];
                    if (!file) return;
                    pendingImportProveedoresFile = file;

                    const modal = document.getElementById('modal-import-proveedores');
                    const body = document.getElementById('import-prov-body');
                    const statusEl = document.getElementById('import-prov-status');
                    const subEl = document.getElementById('import-prov-subtitle');
                    const btnConfirm = document.getElementById('btn-confirm-import-prov');

                    if (modal) modal.style.display = 'flex';
                    if (subEl) subEl.textContent = `Archivo seleccionado: ${file.name}`;
                    if (statusEl) statusEl.textContent = 'Analizando filas y validando taxonomía...';
                    if (btnConfirm) {
                        btnConfirm.disabled = true;
                        btnConfirm.innerHTML = `<i class="fa-solid fa-check-double"></i> Confirmar e Importar`;
                    }
                    if (body) {
                        body.innerHTML = `<div style="text-align: center; padding: 2.2rem; color: #475569; font-weight: 600;"><i class="fa-solid fa-spinner fa-spin"></i> Analizando "${escapeHtml(file.name)}"...</div>`;
                    }

                    try {
                        const fd = new FormData();
                        fd.append('file', file);
                        const res = await fetch('/api/proveedores/import_excel?dry_run=1', {
                            method: 'POST',
                            body: fd
                        });
                        const data = await res.json();
                        if (!res.ok || !data.success) {
                            if (body) {
                                body.innerHTML = `<div style="background: #fef2f2; border: 1px solid #fecaca; color: #b91c1c; border-radius: 10px; padding: 1rem; font-weight: 700; font-size: 0.88rem;"><i class="fa-solid fa-triangle-exclamation"></i> ${escapeHtml(data.message || 'Error al analizar el archivo.')}</div>`;
                            }
                            if (statusEl) statusEl.textContent = 'No se pudo validar el archivo.';
                            return;
                        }

                        const totalChanges = (data.a_actualizar || 0) + (data.nuevos || 0);
                        const kpisHtml = `
                            <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin-bottom: 1rem;">
                                <div style="background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 10px; padding: 0.7rem 0.9rem;">
                                    <div style="font-size: 0.71rem; font-weight: 800; color: #1d4ed8; text-transform: uppercase;">A Actualizar</div>
                                    <div style="font-size: 1.35rem; font-weight: 800; color: #0f172a;">${data.a_actualizar || 0}</div>
                                </div>
                                <div style="background: #ecfdf5; border: 1px solid #a7f3d0; border-radius: 10px; padding: 0.7rem 0.9rem;">
                                    <div style="font-size: 0.71rem; font-weight: 800; color: #047857; text-transform: uppercase;">Proveedores Nuevos</div>
                                    <div style="font-size: 1.35rem; font-weight: 800; color: #0f172a;">${data.nuevos || 0}</div>
                                </div>
                                <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 0.7rem 0.9rem;">
                                    <div style="font-size: 0.71rem; font-weight: 800; color: #475569; text-transform: uppercase;">Sin Cambios</div>
                                    <div style="font-size: 1.35rem; font-weight: 800; color: #334155;">${data.sin_cambios || 0}</div>
                                </div>
                                <div style="background: #faf5ff; border: 1px solid #e9d5ff; border-radius: 10px; padding: 0.7rem 0.9rem;">
                                    <div style="font-size: 0.71rem; font-weight: 800; color: #6d28d9; text-transform: uppercase;">Subrubros Nuevos</div>
                                    <div style="font-size: 1.35rem; font-weight: 800; color: #0f172a;">${(data.subcategorias_a_crear || []).length}</div>
                                </div>
                            </div>
                        `;

                        let extrasHtml = '';
                        if ((data.subcategorias_a_crear || []).length > 0) {
                            extrasHtml += `<div style="background: #faf5ff; border: 1px solid #e9d5ff; color: #5b21b6; border-radius: 8px; padding: 0.65rem 0.85rem; margin-bottom: 0.8rem; font-size: 0.8rem; font-weight: 600;"><strong><i class="fa-solid fa-plus-circle"></i> Subcategorías que se crearán automáticamente:</strong> ${escapeHtml(data.subcategorias_a_crear.join(', '))}</div>`;
                        }
                        if ((data.normalizaciones || []).length > 0) {
                            extrasHtml += `<div style="background: #eff6ff; border: 1px solid #bfdbfe; color: #1e3a8a; border-radius: 8px; padding: 0.65rem 0.85rem; margin-bottom: 0.8rem; font-size: 0.78rem; font-weight: 600;"><strong><i class="fa-solid fa-wand-magic-sparkles"></i> Normalizaciones automáticas (${data.normalizaciones_total}):</strong><br>${data.normalizaciones.slice(0, 8).map(n => `• ${escapeHtml(n)}`).join('<br>')}</div>`;
                        }
                        if ((data.advertencias || []).length > 0) {
                            extrasHtml += `<div style="background: #fffbeb; border: 1px solid #fde68a; color: #92400e; border-radius: 8px; padding: 0.65rem 0.85rem; margin-bottom: 0.8rem; font-size: 0.78rem; font-weight: 600;"><strong><i class="fa-solid fa-circle-exclamation"></i> Avisos (${data.advertencias_total}):</strong><br>${data.advertencias.slice(0, 8).map(w => `• ${escapeHtml(w)}`).join('<br>')}</div>`;
                        }

                        let tableHtml = '';
                        if (totalChanges === 0) {
                            tableHtml = `<div style="text-align: center; padding: 1.6rem; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; color: #334155; font-weight: 700;">✅ Todos los proveedores del archivo ya coinciden con el ERP (${data.total_filas} filas revisadas). No hay cambios para aplicar.</div>`;
                        } else {
                            const rowsHtml = (data.cambios_muestra || []).map(ch => `
                                <tr>
                                    <td style="padding: 6px 8px; border-bottom: 1px solid #f1f5f9;">
                                        <span style="display: inline-block; padding: 2px 7px; border-radius: 999px; font-size: 0.7rem; font-weight: 800; ${ch.tipo === 'nuevo' ? 'background: #dcfce7; color: #166534;' : 'background: #dbeafe; color: #1e40af;'}">${ch.tipo === 'nuevo' ? 'NUEVO' : 'EDITAR'}</span>
                                    </td>
                                    <td style="padding: 6px 8px; border-bottom: 1px solid #f1f5f9; font-weight: 700; color: #0f172a;">${escapeHtml(ch.nombre)}</td>
                                    <td style="padding: 6px 8px; border-bottom: 1px solid #f1f5f9; font-size: 0.78rem; color: #334155;">${escapeHtml(ch.detalle)}</td>
                                </tr>
                            `).join('');
                            tableHtml = `
                                <div style="max-height: 290px; overflow-y: auto; border: 1px solid #e2e8f0; border-radius: 8px;">
                                    <table style="width: 100%; border-collapse: collapse; font-size: 0.82rem;">
                                        <thead style="position: sticky; top: 0; background: #f8fafc; z-index: 2;">
                                            <tr>
                                                <th style="text-align: left; padding: 7px 8px; border-bottom: 1px solid #e2e8f0; width: 78px;">Tipo</th>
                                                <th style="text-align: left; padding: 7px 8px; border-bottom: 1px solid #e2e8f0; min-width: 180px;">Proveedor</th>
                                                <th style="text-align: left; padding: 7px 8px; border-bottom: 1px solid #e2e8f0;">Cambios a Aplicar</th>
                                            </tr>
                                        </thead>
                                        <tbody>${rowsHtml}</tbody>
                                    </table>
                                </div>
                                ${totalChanges > (data.cambios_muestra || []).length ? `<div style="margin-top: 6px; font-size: 0.75rem; color: #64748b; font-weight: 600;">Mostrando los primeros ${(data.cambios_muestra || []).length} de ${totalChanges} cambios totales.</div>` : ''}
                            `;
                        }

                        if (body) body.innerHTML = kpisHtml + extrasHtml + tableHtml;
                        if (statusEl) {
                            statusEl.textContent = totalChanges > 0
                                ? `Listo para aplicar ${totalChanges} cambio(s) sobre ${data.total_filas} filas leídas.`
                                : 'Sin cambios pendientes.';
                        }
                        if (btnConfirm) btnConfirm.disabled = (totalChanges === 0);
                    } catch (err) {
                        if (body) {
                            body.innerHTML = `<div style="background: #fef2f2; border: 1px solid #fecaca; color: #b91c1c; border-radius: 10px; padding: 1rem; font-weight: 700;">Error de conexión analizando el archivo Excel.</div>`;
                        }
                        if (statusEl) statusEl.textContent = 'Error de conexión.';
                    }
                }

                async function confirmImportProveedoresExcel() {
                    if (!pendingImportProveedoresFile) return;
                    const btnConfirm = document.getElementById('btn-confirm-import-prov');
                    const statusEl = document.getElementById('import-prov-status');
                    if (btnConfirm) {
                        btnConfirm.disabled = true;
                        btnConfirm.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Importando y sincronizando...`;
                    }
                    if (statusEl) statusEl.textContent = 'Guardando en SQLite y sincronizando con Firebase...';

                    try {
                        const fd = new FormData();
                        fd.append('file', pendingImportProveedoresFile);
                        const res = await fetch('/api/proveedores/import_excel?dry_run=0', {
                            method: 'POST',
                            body: fd
                        });
                        const data = await res.json();
                        if (!res.ok || !data.success) {
                            throw new Error(data.message || 'Error importando archivo Excel.');
                        }
                        showToast(data.message || 'Proveedores importados correctamente', 'success');
                        closeImportProveedoresModal();
                        await loadCategories();
                        await loadProveedoresAlias(true);
                        fetchDashboardStats();
                        fetchArcaComprasCloud();
                    } catch (err) {
                        showToast(err.message || 'Error aplicando importación Excel', 'error');
                        if (btnConfirm) {
                            btnConfirm.disabled = false;
                            btnConfirm.innerHTML = `<i class="fa-solid fa-check-double"></i> Confirmar e Importar`;
                        }
                        if (statusEl) statusEl.textContent = err.message || 'Error aplicando cambios.';
                    }
                }

                function ensureStakeholdersAutoCategoria() {
                    if (autoCategoriaInitialized || !window.AutoCategoriaUI) return;
                    window.AutoCategoriaUI.init({
                        getSuppliers: () => allProveedoresList || [],
                        getFilteredSuppliers: () => (lastFilteredProveedoresList && lastFilteredProveedoresList.length > 0 ? lastFilteredProveedoresList : (allProveedoresList || [])),
                        getCategoriesTree: () => categoriesTree || [],
                        showToast: (msg, type) => showToast(msg, type || 'info'),
                        onApplied: async () => {
                            await loadCategories();
                            await loadProveedoresAlias(true);
                            renderArcaCloudTable();
                            fetchCuentasPagarCloud();
                            fetchDashboardStats();
                        }
                    });
                    autoCategoriaInitialized = true;
                }

                function openAutoCategoriaSingle(provId) {
                    ensureStakeholdersAutoCategoria();
                    if (window.AutoCategoriaUI) window.AutoCategoriaUI.openSingle(provId);
                }

                function openAutoCategoriaBatch() {
                    ensureStakeholdersAutoCategoria();
                    if (window.AutoCategoriaUI) window.AutoCategoriaUI.openBatch();
                }

                function openAutoCategoriaInfo(provId) {
                    ensureStakeholdersAutoCategoria();
                    if (window.AutoCategoriaUI) window.AutoCategoriaUI.openSavedInfo(provId);
                }

                function getSucursalSelectStyle(sucVal) {
                    const s = String(sucVal || '').trim();
                    if (s === 'Pinamar') {
                        return { border: '#7dd3fc', bg: '#f0f9ff', color: '#0369a1' };
                    }
                    if (s === 'Leloir') {
                        return { border: '#86efac', bg: '#f0fdf4', color: '#15803d' };
                    }
                    return { border: '#cbd5e1', bg: '#ffffff', color: '#475569' };
                }

                function populateAliasFilterCategories() {
                    const catSel = document.getElementById('alias-filter-cat');
                    if (!catSel) return;
                    const prevVal = catSel.value || 'all';

                    let html = '<option value="all">Categoría: Todas</option>';
                    const seen = new Set();
                    (categoriesTree || []).forEach(c => {
                        const nom = (c.nombre || '').trim();
                        if (nom && !seen.has(nom.toLowerCase())) {
                            seen.add(nom.toLowerCase());
                            const isSel = (nom.toLowerCase() === prevVal.toLowerCase()) ? 'selected' : '';
                            html += `<option value="${escapeHtml(nom)}" ${isSel}>${escapeHtml(nom)}</option>`;
                        }
                    });
                    if (!seen.has('general')) {
                        const isSelGen = (prevVal.toLowerCase() === 'general') ? 'selected' : '';
                        html += `<option value="General" ${isSelGen}>General</option>`;
                        seen.add('general');
                    }
                    catSel.innerHTML = html;
                    populateAliasFilterSubcategories();
                }

                function populateAliasFilterSubcategories() {
                    const catSel = document.getElementById('alias-filter-cat');
                    const subSel = document.getElementById('alias-filter-subcat');
                    if (!subSel) return;

                    const selectedCat = catSel ? (catSel.value || 'all') : 'all';
                    const prevSub = subSel.value || 'all';
                    let html = '<option value="all">Subcategoría: Todas</option>';
                    const seen = new Set();

                    const addSubsFromCat = (catObj) => {
                        (catObj?.subcategorias || []).forEach(sub => {
                            const nom = (sub.nombre || '').trim();
                            if (nom && !seen.has(nom.toLowerCase())) {
                                seen.add(nom.toLowerCase());
                                const isSel = (nom.toLowerCase() === prevSub.toLowerCase()) ? 'selected' : '';
                                html += `<option value="${escapeHtml(nom)}" ${isSel}>${escapeHtml(nom)}</option>`;
                            }
                        });
                    };

                    if (selectedCat && selectedCat !== 'all') {
                        const matched = (categoriesTree || []).find(c => (c.nombre || '').trim().toLowerCase() === selectedCat.trim().toLowerCase());
                        if (matched) addSubsFromCat(matched);
                    } else {
                        (categoriesTree || []).forEach(addSubsFromCat);
                    }

                    // Incluir subcategorías presentes en los proveedores que pudieran no estar en el árbol
                    (allProveedoresList || []).forEach(p => {
                        const pCat = (p.categoria || 'General').trim();
                        const pSub = (p.subcategoria || '').trim();
                        if (!pSub) return;
                        if (selectedCat !== 'all' && pCat.toLowerCase() !== selectedCat.trim().toLowerCase()) return;
                        if (!seen.has(pSub.toLowerCase())) {
                            seen.add(pSub.toLowerCase());
                            const isSel = (pSub.toLowerCase() === prevSub.toLowerCase()) ? 'selected' : '';
                            html += `<option value="${escapeHtml(pSub)}" ${isSel}>${escapeHtml(pSub)}</option>`;
                        }
                    });

                    const isSelNone = (prevSub === '__none__') ? 'selected' : '';
                    html += `<option value="__none__" ${isSelNone}>Sin subcategoría</option>`;
                    subSel.innerHTML = html;
                }

                function onAliasFilterCategoryChange() {
                    const subSel = document.getElementById('alias-filter-subcat');
                    if (subSel) subSel.value = 'all';
                    populateAliasFilterSubcategories();
                    applyCurrentAliasFilter();
                }

                function resetAliasFilters() {
                    const sucSel = document.getElementById('alias-filter-sucursal');
                    const catSel = document.getElementById('alias-filter-cat');
                    const subSel = document.getElementById('alias-filter-subcat');
                    const searchEl = document.getElementById('input-search-alias');

                    if (sucSel) sucSel.value = 'all';
                    if (catSel) catSel.value = 'all';
                    populateAliasFilterSubcategories();
                    if (subSel) subSel.value = 'all';
                    if (searchEl) searchEl.value = '';
                    applyCurrentAliasFilter();
                }

                const ALIAS_PAGE_SIZE = 50;
                let aliasRenderedCount = 0;
                let aliasCurrentRenderList = [];
                let aliasTableNeedsRender = true;
                let aliasLastDataSignature = '';
                let aliasLastFetchedAt = 0;
                let aliasSearchDebounceTimer = null;
                let aliasScrollListenerBound = false;
                let _aliasCatOptionsCache = { sig: '', baseHtml: '', catNamesLower: new Set(), subcatsMap: new Map() };

                function isAliasTabVisible() {
                    const tabEl = document.getElementById('tab-alias');
                    return Boolean(tabEl && tabEl.style.display !== 'none');
                }

                function getAliasCategoryCache() {
                    const tree = categoriesTree || [];
                    const sig = tree.map(c => `${c.nombre || ''}:${(c.subcategorias || []).map(s => s.nombre || '').join(',')}`).join('|');
                    if (_aliasCatOptionsCache.sig === sig && _aliasCatOptionsCache.baseHtml) {
                        return _aliasCatOptionsCache;
                    }
                    let baseHtml = '';
                    const catNamesLower = new Set();
                    const subcatsMap = new Map();
                    tree.forEach(c => {
                        const cNom = (c.nombre || '').trim();
                        const catLower = cNom.toLowerCase();
                        if (catLower && !catNamesLower.has(catLower)) {
                            catNamesLower.add(catLower);
                            const escNom = escapeHtml(cNom);
                            baseHtml += `<option value="${escNom}">${escNom}</option>`;
                            const seenSub = new Set();
                            const subArr = [];
                            (c.subcategorias || []).forEach(s => {
                                const sNom = (s.nombre || '').trim();
                                const sLow = sNom.toLowerCase();
                                if (sLow && !seenSub.has(sLow)) {
                                    seenSub.add(sLow);
                                    subArr.push(sNom);
                                }
                            });
                            subcatsMap.set(catLower, subArr);
                        }
                    });
                    if (!catNamesLower.has('general')) {
                        catNamesLower.add('general');
                        baseHtml += `<option value="General">General</option>`;
                    }
                    _aliasCatOptionsCache = { sig, baseHtml, catNamesLower, subcatsMap };
                    return _aliasCatOptionsCache;
                }

                function computeAliasDataSignature(list) {
                    const arr = list || [];
                    const catSig = (categoriesTree || []).length + ':' + (categoriesTree || []).map(c => (c.nombre || '') + (c.subcategorias || []).length).join(',');
                    let body = '';
                    for (let i = 0; i < arr.length; i++) {
                        const p = arr[i];
                        body += `${p.id}|${p.categoria || ''}|${p.subcategoria || ''}|${p.alias || ''}|${p.sucursal || ''}|${p.arca_info ? (p.arca_info.codigo_actividad_principal || '1') : '0'};`;
                    }
                    return `${arr.length}#${catSig}#${body}`;
                }

                function debounceAliasSearch() {
                    clearTimeout(aliasSearchDebounceTimer);
                    aliasSearchDebounceTimer = setTimeout(() => {
                        applyCurrentAliasFilter();
                    }, 180);
                }

                function applyCurrentAliasFilter() {
                    const searchEl = document.getElementById('input-search-alias');
                    const term = searchEl ? searchEl.value : '';
                    filterAliasTable(term);
                }

                function markAliasRowDirty(provId) {
                    dirtyAliasIds.add(Number(provId));
                    const btn = document.getElementById(`alias-btn-${provId}`);
                    if (btn && !btn.disabled) {
                        btn.style.background = '#d97706';
                        btn.innerHTML = `<i class="fa-solid fa-floppy-disk"></i> Guardar*`;
                    }
                }

                async function loadProveedoresAlias(forceRender = false) {
                    try {
                        if (!categoriesTree || categoriesTree.length === 0) {
                            await loadCategories();
                        }
                        const res = await fetch('/api/proveedores/alias');
                        const data = await res.json();
                        allProveedoresList = data.proveedores || [];
                        aliasLastFetchedAt = Date.now();
                        allProveedoresList.forEach(p => {
                            if (p.alias) aliasMap[p.nombre] = p.alias;
                        });
                        populateAliasFilterCategories();

                        const newSig = computeAliasDataSignature(allProveedoresList);

                        // Evitar pisar ediciones sin guardar o controles con foco activo en la tabla de proveedores
                        const activeEl = document.activeElement;
                        const tbody = document.getElementById('tbl-alias-body');
                        const isEditingTable = tbody && activeEl && tbody.contains(activeEl);
                        if (!forceRender && (dirtyAliasIds.size > 0 || supplierSaveQueues.size > 0 || isEditingTable)) {
                            if (newSig !== aliasLastDataSignature) aliasTableNeedsRender = true;
                            return;
                        }

                        // Diferir el renderizado DOM mientras la pestaña Proveedores & Alias esté oculta
                        if (!forceRender && !isAliasTabVisible()) {
                            aliasTableNeedsRender = true;
                            const badge = document.getElementById('alias-count-badge');
                            if (badge) badge.textContent = `${allProveedoresList.length} proveedores`;
                            return;
                        }

                        // Si la pestaña está visible y los datos no cambiaron, evitar destruir/recrear DOM
                        if (!forceRender && !aliasTableNeedsRender && newSig === aliasLastDataSignature) {
                            return;
                        }

                        aliasLastDataSignature = newSig;
                        aliasTableNeedsRender = false;
                        applyCurrentAliasFilter();
                    } catch (e) {
                        console.error("Error cargando alias de proveedores:", e);
                    }
                }

                function filterAliasTable(search) {
                    const term = normalizeSearchText(search !== undefined ? search : (document.getElementById('input-search-alias')?.value || ''));
                    const sucFilter = document.getElementById('alias-filter-sucursal')?.value || 'all';
                    const catFilter = document.getElementById('alias-filter-cat')?.value || 'all';
                    const subFilter = document.getElementById('alias-filter-subcat')?.value || 'all';

                    const hasActiveFilter = Boolean(
                        term ||
                        (sucFilter && sucFilter !== 'all') ||
                        (catFilter && catFilter !== 'all') ||
                        (subFilter && subFilter !== 'all')
                    );

                    const clearBtn = document.getElementById('btn-alias-clear-filters');
                    if (clearBtn) clearBtn.style.display = hasActiveFilter ? 'inline-flex' : 'none';

                    const filtered = (allProveedoresList || []).filter(p => {
                        const pSuc = String(p.sucursal || '').trim();
                        const pCat = (p.categoria && String(p.categoria).trim()) ? String(p.categoria).trim() : 'General';
                        const pSub = String(p.subcategoria || '').trim();

                        if (sucFilter === 'sin_asignar') {
                            if (pSuc !== '') return false;
                        } else if (sucFilter && sucFilter !== 'all') {
                            if (pSuc.toLowerCase() !== sucFilter.toLowerCase()) return false;
                        }

                        if (catFilter && catFilter !== 'all') {
                            if (pCat.toLowerCase() !== catFilter.toLowerCase()) return false;
                        }

                        if (subFilter === '__none__') {
                            if (pSub !== '') return false;
                        } else if (subFilter && subFilter !== 'all') {
                            if (pSub.toLowerCase() !== subFilter.toLowerCase()) return false;
                        }

                        if (term) {
                            const matchText =
                                normalizeSearchText(p.nombre).includes(term) ||
                                normalizeSearchText(p.alias).includes(term) ||
                                normalizeSearchText(p.cuit).includes(term) ||
                                normalizeSearchText(pCat).includes(term) ||
                                normalizeSearchText(pSub).includes(term) ||
                                normalizeSearchText(pSuc || 'sin asignar').includes(term) ||
                                (p.es_contrafactura && normalizeSearchText('contrafactura credito debito automatico').includes(term));
                            if (!matchText) return false;
                        }

                        return true;
                    });

                    lastFilteredProveedoresList = filtered;
                    const badge = document.getElementById('alias-count-badge');
                    if (badge) {
                        badge.textContent = hasActiveFilter
                            ? `${filtered.length} de ${allProveedoresList.length} proveedores`
                            : `${allProveedoresList.length} proveedores`;
                    }
                    renderAliasTable(filtered);
                }

                function buildSubcategoryOptionsHtml(catName, selectedSubcat = '') {
                    let subcatOptions = `<option value="">-- Ninguna --</option>`;
                    const catClean = String(catName || '').trim().toLowerCase();
                    const selClean = String(selectedSubcat || '').trim();
                    const selLower = selClean.toLowerCase();

                    const cache = getAliasCategoryCache();
                    const subArr = cache.subcatsMap.get(catClean) || [];
                    let foundSelected = false;
                    for (let i = 0; i < subArr.length; i++) {
                        const sNom = subArr[i];
                        const isSel = (sNom.toLowerCase() === selLower);
                        if (isSel) foundSelected = true;
                        const escSub = escapeHtml(sNom);
                        subcatOptions += `<option value="${escSub}"${isSel ? ' selected' : ''}>${escSub}</option>`;
                    }
                    if (selClean && !foundSelected) {
                        const escSel = escapeHtml(selClean);
                        subcatOptions += `<option value="${escSel}" selected>${escSel}</option>`;
                    }
                    return subcatOptions;
                }

                function buildAliasRowHtml(p, idx, catCache) {
                    const pId = Number(p.id || idx);
                    const inputId = `alias-input-${pId}`;
                    const btnId = `alias-btn-${pId}`;
                    const sucSelectId = `suc-select-${pId}`;
                    const catSelectId = `cat-select-${pId}`;
                    const subcatSelectId = `subcat-select-${pId}`;
                    const cfCheckId = `cf-check-${pId}`;
                    const safeNombre = escapeHtml(p.nombre || '');
                    const currentAlias = escapeHtml(p.alias || '');
                    const currentSuc = (p.sucursal && String(p.sucursal).trim()) ? String(p.sucursal).trim() : '';
                    const currentCat = (p.categoria && String(p.categoria).trim()) ? String(p.categoria).trim() : 'General';
                    const currentSubcat = (p.subcategoria && String(p.subcategoria).trim()) ? String(p.subcategoria).trim() : '';
                    const isContrafactura = Boolean(p.es_contrafactura);
                    const currentCatLower = currentCat.toLowerCase();

                    const sucStyle = getSucursalSelectStyle(currentSuc);

                    let catOptions = catCache.baseHtml;
                    if (catCache.catNamesLower.has(currentCatLower)) {
                        // Encontrar el valor exacto en baseHtml respetando capitalización canónica
                        const escCat = escapeHtml(currentCat);
                        const exactNeedle = `value="${escCat}"`;
                        if (catOptions.includes(exactNeedle)) {
                            catOptions = catOptions.replace(exactNeedle, `${exactNeedle} selected`);
                        } else {
                            // Coincidencia insensible a mayúsculas
                            const matchedObj = (categoriesTree || []).find(c => (c.nombre || '').trim().toLowerCase() === currentCatLower);
                            const realVal = matchedObj ? escapeHtml((matchedObj.nombre || '').trim()) : 'General';
                            catOptions = catOptions.replace(`value="${realVal}"`, `value="${realVal}" selected`);
                        }
                    } else {
                        const escCat = escapeHtml(currentCat);
                        catOptions += `<option value="${escCat}" selected>${escCat}</option>`;
                    }

                    const subcatOptions = buildSubcategoryOptionsHtml(currentCat, currentSubcat);
                    const isCategorized = currentCatLower !== 'general';
                    const catSelectBorder = isCategorized ? '#93c5fd' : '#cbd5e1';
                    const catSelectBg = isCategorized ? '#f8fbff' : '#ffffff';
                    const arcaInfo = p.arca_info || null;
                    const arcaChip = arcaInfo
                        ? `<div><button type="button" class="ac-clae-chip" onclick="openAutoCategoriaInfo(${pId})" title="${escapeHtml(arcaInfo.rubro_principal_arca || arcaInfo.rubro_comercial || 'Ver ficha ARCA/AFIP guardada')}"><i class="fa-solid fa-landmark"></i> ${arcaInfo.codigo_actividad_principal ? 'CLAE ' + escapeHtml(arcaInfo.codigo_actividad_principal) : 'Ficha ARCA'}</button></div>`
                        : '';

                    return `
            <tr data-prov-id="${pId}">
                <td style="font-weight: 700; color: #0f172a;" title="${safeNombre}">
                    <div>${truncateText(p.nombre || '', 32)}</div>
                    ${arcaChip}
                </td>
                <td>
                    <select id="${sucSelectId}" class="form-control" style="font-size: 0.82rem; font-weight: 700; color: ${sucStyle.color}; background: ${sucStyle.bg}; padding: 0.25rem 0.45rem; border-radius: 6px; border: 1px solid ${sucStyle.border}; width: 100%; min-width: 115px;" onchange="onSucursalSelectChange(${pId})">
                        <option value="" ${!currentSuc ? 'selected' : ''}>-- Sin asignar --</option>
                        <option value="Pinamar" ${currentSuc === 'Pinamar' ? 'selected' : ''}>🏖️ Pinamar</option>
                        <option value="Leloir" ${currentSuc === 'Leloir' ? 'selected' : ''}>🌳 Leloir</option>
                    </select>
                </td>
                <td style="font-family: monospace; color: #64748b; font-size: 0.82rem; white-space: nowrap;">${escapeHtml(p.cuit || '-')}</td>
                <td>
                    <select id="${catSelectId}" class="form-control" style="font-size: 0.82rem; font-weight: 700; color: #0f172a; background: ${catSelectBg}; padding: 0.25rem 0.45rem; border-radius: 6px; border: 1px solid ${catSelectBorder}; width: 100%; min-width: 120px;" onchange="onCategorySelectChange(${pId})">
                        ${catOptions}
                    </select>
                </td>
                <td>
                    <select id="${subcatSelectId}" class="form-control" style="font-size: 0.82rem; font-weight: 600; color: #0f172a; padding: 0.25rem 0.45rem; border-radius: 6px; border: 1px solid #cbd5e1; width: 100%; min-width: 115px;" onchange="onSubcategorySelectChange(${pId})">
                        ${subcatOptions}
                    </select>
                </td>
                <td>
                    <input type="text" id="${inputId}" class="form-control" placeholder="Ej: PEPE CONGELADOS" value="${currentAlias}" style="width: 100%; padding: 0.35rem 0.6rem; font-size: 0.85rem; font-weight: 700; color: #0f172a; border-radius: 6px; border: 1px solid #cbd5e1;" oninput="markAliasRowDirty(${pId})" onkeydown="if(event.key==='Enter'){ event.preventDefault(); saveProveedorAlias(${pId}); }">
                </td>
                <td style="text-align: center; vertical-align: middle;">
                    <label class="cf-toggle-label ${isContrafactura ? 'is-checked' : ''}"
                           for="${cfCheckId}"
                           onmouseenter="showContrafacturaTooltip(event, this)"
                           onmouseleave="hideContrafacturaTooltip()"
                           title="Contrafactura en la entrega / Crédito automático: excluye del semáforo crítico (queda en gris)">
                        <input type="checkbox" id="${cfCheckId}" class="cf-checkbox" ${isContrafactura ? 'checked' : ''}
                               onchange="onContrafacturaToggle(${pId})"
                               aria-label="Contrafactura o crédito automático para ${safeNombre}">
                    </label>
                </td>
                <td style="text-align: center; white-space: nowrap;">
                    <div style="display: inline-flex; align-items: center; gap: 5px; justify-content: center;">
                        <button type="button" class="btn-auto-cat-row" onclick="openAutoCategoriaSingle(${pId})" title="Auto Categoría: investigar CUIT, rubro ARCA/AFIP y rubro comercial con IA">
                            <i class="fa-solid fa-wand-magic-sparkles"></i> Auto
                        </button>
                        <button id="${btnId}" class="btn btn-sm" style="background: var(--primary-accent); color: #ffffff; border: none; font-weight: 700; border-radius: 6px; padding: 5px 10px; cursor: pointer;" onclick="saveProveedorAlias(${pId})">
                            <i class="fa-solid fa-floppy-disk"></i> Guardar
                        </button>
                    </div>
                </td>
            </tr>
        `;
                }

                function updateAliasPaginationBar() {
                    const bar = document.getElementById('alias-pagination-bar');
                    if (!bar) return;
                    const total = aliasCurrentRenderList.length;
                    if (total === 0 || aliasRenderedCount >= total) {
                        bar.style.display = 'none';
                        bar.innerHTML = '';
                        return;
                    }
                    const remaining = total - aliasRenderedCount;
                    const nextBatch = Math.min(ALIAS_PAGE_SIZE, remaining);
                    bar.style.display = 'flex';
                    bar.innerHTML = `
                        <span style="font-weight: 600; color: #334155;">
                            Mostrando <strong>${aliasRenderedCount}</strong> de <strong>${total}</strong> proveedores <span style="color: #64748b;">(desplazate hacia abajo para cargar más automáticamente)</span>
                        </span>
                        <div style="display: inline-flex; gap: 6px; align-items: center;">
                            <button type="button" class="btn btn-sm" onclick="loadMoreAliasRows(${ALIAS_PAGE_SIZE})"
                                style="background: #ffffff; color: #1d4ed8; border: 1px solid #93c5fd; font-weight: 700; border-radius: 6px; padding: 4px 10px; cursor: pointer; font-size: 0.78rem;">
                                <i class="fa-solid fa-angles-down"></i> Cargar ${nextBatch} más
                            </button>
                            <button type="button" class="btn btn-sm" onclick="showAllAliasRows()"
                                style="background: #f1f5f9; color: #334155; border: 1px solid #cbd5e1; font-weight: 700; border-radius: 6px; padding: 4px 10px; cursor: pointer; font-size: 0.78rem;">
                                Mostrar todos (${total})
                            </button>
                        </div>
                    `;
                }

                function loadMoreAliasRows(batchSize = ALIAS_PAGE_SIZE) {
                    const tbody = document.getElementById('tbl-alias-body');
                    if (!tbody) return;
                    const total = aliasCurrentRenderList.length;
                    if (aliasRenderedCount >= total) return;

                    const catCache = getAliasCategoryCache();
                    const endIdx = Math.min(total, aliasRenderedCount + batchSize);
                    const chunks = [];
                    for (let i = aliasRenderedCount; i < endIdx; i++) {
                        chunks.push(buildAliasRowHtml(aliasCurrentRenderList[i], i, catCache));
                    }
                    tbody.insertAdjacentHTML('beforeend', chunks.join(''));
                    aliasRenderedCount = endIdx;
                    updateAliasPaginationBar();
                }

                function showAllAliasRows() {
                    const remaining = aliasCurrentRenderList.length - aliasRenderedCount;
                    if (remaining <= 0) return;
                    // Renderizar en bloques por frame para no congelar el hilo principal
                    const step = () => {
                        if (aliasRenderedCount >= aliasCurrentRenderList.length) return;
                        loadMoreAliasRows(80);
                        if (aliasRenderedCount < aliasCurrentRenderList.length) {
                            requestAnimationFrame(step);
                        }
                    };
                    requestAnimationFrame(step);
                }

                function bindAliasInfiniteScroll() {
                    if (aliasScrollListenerBound) return;
                    const wrap = document.getElementById('alias-table-scroll-wrap');
                    if (!wrap) return;
                    aliasScrollListenerBound = true;
                    wrap.addEventListener('scroll', () => {
                        if (aliasRenderedCount >= aliasCurrentRenderList.length) return;
                        if (wrap.scrollTop + wrap.clientHeight >= wrap.scrollHeight - 180) {
                            loadMoreAliasRows(ALIAS_PAGE_SIZE);
                        }
                    }, { passive: true });
                }

                function renderAliasTable(list) {
                    const tbody = document.getElementById('tbl-alias-body');
                    if (!tbody) return;

                    aliasCurrentRenderList = Array.isArray(list) ? list : [];
                    aliasRenderedCount = 0;

                    if (aliasCurrentRenderList.length === 0) {
                        tbody.innerHTML = `<tr><td colspan="8" style="text-align:center; color: #64748b; padding: 2rem;">No se encontraron proveedores coincidentes con los filtros aplicados.</td></tr>`;
                        updateAliasPaginationBar();
                        return;
                    }

                    const catCache = getAliasCategoryCache();
                    const initialCount = Math.min(ALIAS_PAGE_SIZE, aliasCurrentRenderList.length);
                    const chunks = [];
                    for (let i = 0; i < initialCount; i++) {
                        chunks.push(buildAliasRowHtml(aliasCurrentRenderList[i], i, catCache));
                    }
                    tbody.innerHTML = chunks.join('');
                    aliasRenderedCount = initialCount;

                    const wrap = document.getElementById('alias-table-scroll-wrap');
                    if (wrap) wrap.scrollTop = 0;
                    bindAliasInfiniteScroll();
                    updateAliasPaginationBar();
                }

                function onSucursalSelectChange(provId) {
                    const pId = Number(provId);
                    const sucSelect = document.getElementById(`suc-select-${pId}`);
                    if (!sucSelect) return;

                    const st = getSucursalSelectStyle(sucSelect.value);
                    sucSelect.style.borderColor = st.border;
                    sucSelect.style.background = st.bg;
                    sucSelect.style.color = st.color;

                    saveProveedorAlias(pId, { autoSave: true, sucursalExplicitChange: true });
                }

                function onCategorySelectChange(provId) {
                    const pId = Number(provId);
                    const catSelect = document.getElementById(`cat-select-${pId}`);
                    const subcatSelect = document.getElementById(`subcat-select-${pId}`);
                    if (!catSelect || !subcatSelect) return;

                    const selectedCatName = (catSelect.value || 'General').trim();
                    subcatSelect.innerHTML = buildSubcategoryOptionsHtml(selectedCatName, '');
                    const isCategorized = selectedCatName.toLowerCase() !== 'general';
                    catSelect.style.borderColor = isCategorized ? '#93c5fd' : '#cbd5e1';
                    catSelect.style.background = isCategorized ? '#f8fbff' : '#ffffff';

                    // Persistir inmediatamente el cambio de categoría principal para evitar pérdida por cierre o cambio de pestaña
                    saveProveedorAlias(pId, { autoSave: true, categoryExplicitChange: true });
                }

                function onSubcategorySelectChange(provId) {
                    const pId = Number(provId);
                    saveProveedorAlias(pId, { autoSave: true, categoryExplicitChange: false });
                }

                function onContrafacturaToggle(provId) {
                    const pId = Number(provId);
                    const cfCheck = document.getElementById(`cf-check-${pId}`);
                    if (!cfCheck) return;
                    const lbl = cfCheck.closest('.cf-toggle-label');
                    if (lbl) lbl.classList.toggle('is-checked', Boolean(cfCheck.checked));
                    hideContrafacturaTooltip();
                    saveProveedorAlias(pId, { autoSave: true, contrafacturaExplicitChange: true });
                }

                function saveProveedorAlias(provIdOrName, optionsOrInputId = {}) {
                    // Soportar llamada moderna por provId numérico y compatibilidad con firma antigua
                    let provObj = null;
                    let opts = {};
                    if (typeof provIdOrName === 'number' || /^\d+$/.test(String(provIdOrName))) {
                        const pid = Number(provIdOrName);
                        provObj = (allProveedoresList || []).find(p => Number(p.id) === pid);
                        opts = (typeof optionsOrInputId === 'object' && optionsOrInputId !== null) ? optionsOrInputId : {};
                    } else {
                        const targetName = String(provIdOrName || '').trim();
                        provObj = (allProveedoresList || []).find(p => (p.nombre || '').trim().toLowerCase() === targetName.toLowerCase());
                    }
                    if (!provObj) {
                        showToast('No se encontró el proveedor seleccionado', 'error');
                        return Promise.resolve();
                    }

                    const pId = Number(provObj.id);
                    const prevQueue = supplierSaveQueues.get(pId) || Promise.resolve();

                    const runSave = prevQueue.catch(() => { }).then(() => _executeSaveProveedorAlias(pId, opts));
                    supplierSaveQueues.set(pId, runSave);
                    runSave.finally(() => {
                        if (supplierSaveQueues.get(pId) === runSave) {
                            supplierSaveQueues.delete(pId);
                        }
                    });
                    return runSave;
                }

                async function _executeSaveProveedorAlias(pId, opts = {}) {
                    const provObj = (allProveedoresList || []).find(p => Number(p.id) === pId);
                    if (!provObj) return;

                    const input = document.getElementById(`alias-input-${pId}`);
                    const btn = document.getElementById(`alias-btn-${pId}`);
                    const sucSelect = document.getElementById(`suc-select-${pId}`);
                    const catSelect = document.getElementById(`cat-select-${pId}`);
                    const subcatSelect = document.getElementById(`subcat-select-${pId}`);
                    const cfCheck = document.getElementById(`cf-check-${pId}`);

                    const newAlias = input ? input.value.trim() : (provObj.alias || '');
                    const selectedSuc = sucSelect ? sucSelect.value.trim() : (provObj.sucursal || '');
                    const selectedCat = catSelect ? (catSelect.value.trim() || 'General') : (provObj.categoria || 'General');
                    const selectedSubcat = subcatSelect ? subcatSelect.value.trim() : (provObj.subcategoria || '');
                    const selectedCf = cfCheck ? Boolean(cfCheck.checked) : Boolean(provObj.es_contrafactura);
                    const prevCat = (provObj.categoria || 'General').trim();
                    const prevSuc = (provObj.sucursal || '').trim();

                    // Permitir reset a 'General' ÚNICAMENTE cuando el usuario cambió explícitamente la categoría a 'General' sin subcategoría
                    const allowResetCategoria = Boolean(
                        selectedCat.toLowerCase() === 'general' &&
                        !selectedSubcat &&
                        (opts.categoryExplicitChange || !opts.autoSave) &&
                        prevCat.toLowerCase() !== 'general'
                    );

                    // Permitir quitar sucursal ÚNICAMENTE cuando el usuario la cambió explícitamente a '-- Sin asignar --' o guardó manualmente
                    const allowResetSucursal = Boolean(
                        !selectedSuc &&
                        (opts.sucursalExplicitChange || !opts.autoSave) &&
                        prevSuc !== ''
                    );

                    if (btn) {
                        btn.disabled = true;
                        btn.style.background = 'var(--primary-accent)';
                        btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i>`;
                    }

                    try {
                        const res = await fetch('/api/proveedores/alias', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({
                                id: pId,
                                nombre: provObj.nombre,
                                alias: newAlias,
                                categoria: selectedCat,
                                subcategoria: selectedSubcat,
                                sucursal: selectedSuc,
                                es_contrafactura: selectedCf,
                                allow_reset_categoria: allowResetCategoria,
                                allow_reset_sucursal: allowResetSucursal
                            })
                        });
                        const data = await res.json();
                        if (data.success) {
                            const backendSupportsCf = Boolean(
                                data.proveedor && Object.prototype.hasOwnProperty.call(data.proveedor, 'es_contrafactura')
                            );
                            if (opts.contrafacturaExplicitChange && !backendSupportsCf) {
                                if (cfCheck) {
                                    cfCheck.checked = Boolean(provObj.es_contrafactura);
                                    const cfLbl = cfCheck.closest('.cf-toggle-label');
                                    if (cfLbl) cfLbl.classList.toggle('is-checked', Boolean(provObj.es_contrafactura));
                                }
                                showToast('El servidor en ejecución tiene una versión anterior en memoria. Reiniciá el servidor para guardar Contrafactura.', 'error');
                                return;
                            }
                            const saved = data.proveedor || {
                                alias: newAlias,
                                categoria: selectedCat,
                                subcategoria: selectedSubcat,
                                sucursal: selectedSuc,
                                es_contrafactura: selectedCf
                            };
                            dirtyAliasIds.delete(pId);
                            aliasMap[provObj.nombre] = saved.alias || '';
                            provObj.alias = saved.alias || '';
                            provObj.categoria = saved.categoria || 'General';
                            provObj.subcategoria = saved.subcategoria || '';
                            provObj.sucursal = saved.sucursal || '';
                            if (backendSupportsCf || !data.proveedor) {
                                provObj.es_contrafactura = Boolean(saved.es_contrafactura);
                            }

                            // Sincronizar los desplegables y el tilde con el valor autoritativo guardado en SQLite
                            if (cfCheck) {
                                cfCheck.checked = provObj.es_contrafactura;
                                const cfLbl = cfCheck.closest('.cf-toggle-label');
                                if (cfLbl) cfLbl.classList.toggle('is-checked', provObj.es_contrafactura);
                            }
                            if (sucSelect) {
                                sucSelect.value = provObj.sucursal;
                                const st = getSucursalSelectStyle(provObj.sucursal);
                                sucSelect.style.borderColor = st.border;
                                sucSelect.style.background = st.bg;
                                sucSelect.style.color = st.color;
                            }
                            if (catSelect && catSelect.value !== provObj.categoria) {
                                if (!Array.from(catSelect.options).some(o => o.value.toLowerCase() === provObj.categoria.toLowerCase())) {
                                    const opt = document.createElement('option');
                                    opt.value = provObj.categoria;
                                    opt.textContent = provObj.categoria;
                                    catSelect.appendChild(opt);
                                }
                                catSelect.value = provObj.categoria;
                            }
                            if (catSelect) {
                                const isCat = provObj.categoria.toLowerCase() !== 'general';
                                catSelect.style.borderColor = isCat ? '#93c5fd' : '#cbd5e1';
                                catSelect.style.background = isCat ? '#f8fbff' : '#ffffff';
                            }
                            if (subcatSelect) {
                                subcatSelect.innerHTML = buildSubcategoryOptionsHtml(provObj.categoria, provObj.subcategoria);
                                subcatSelect.value = provObj.subcategoria;
                            }

                            if (opts.contrafacturaExplicitChange) {
                                showToast(
                                    provObj.es_contrafactura
                                        ? `${provObj.nombre}: Contrafactura / Automático activado (semáforo en gris)`
                                        : `${provObj.nombre}: Contrafactura desactivado (vuelve al semáforo)`,
                                    'success'
                                );
                            } else if (opts.sucursalExplicitChange) {
                                showToast(provObj.sucursal ? `Sucursal guardada: ${provObj.sucursal}` : `Sucursal quitada (Sin asignar)`, 'success');
                            } else if (opts.autoSave) {
                                showToast(`Rubro guardado: ${provObj.categoria}${provObj.subcategoria ? ' > ' + provObj.subcategoria : ''}`, 'success');
                            } else {
                                showToast(`Datos guardados para ${provObj.nombre}`, 'success');
                            }

                            // Refrescar vistas que dependen de la sucursal, categoría o estado contrafactura del proveedor
                            if (opts.contrafacturaExplicitChange) {
                                fetchArcaComprasCloud();
                            } else if (opts.sucursalExplicitChange || (currentSucursal && currentSucursal !== 'all')) {
                                fetchArcaComprasCloud();
                                loadPagosNoRegistradosCloud();
                            } else {
                                renderArcaCloudTable();
                            }
                            fetchCuentasPagarCloud();
                            fetchDashboardStats();
                        } else {
                            showToast(data.message || 'Error al guardar datos', 'error');
                        }
                    } catch (e) {
                        showToast('Error de conexión al guardar datos', 'error');
                    } finally {
                        if (btn) {
                            btn.disabled = false;
                            btn.style.background = '#059669';
                            btn.innerHTML = `<i class="fa-solid fa-check"></i> Guardado`;
                            setTimeout(() => {
                                if (btn && !dirtyAliasIds.has(pId)) {
                                    btn.style.background = 'var(--primary-accent)';
                                    btn.innerHTML = `<i class="fa-solid fa-floppy-disk"></i> Guardar`;
                                }
                            }, 2000);
                        }
                    }
                }

                // ==========================================
                // TABS & UI HELPERS
                // ==========================================

                function switchTab(tabId) {
                    document.querySelectorAll('.tab-content').forEach(el => el.style.display = 'none');
                    document.querySelectorAll('.nav-tab-btn').forEach(btn => btn.classList.remove('active'));

                    const targetEl = document.getElementById(tabId);
                    if (targetEl) targetEl.style.display = 'block';

                    if (tabId === 'tab-arca') document.getElementById('btn-tab-arca').classList.add('active');
                    if (tabId === 'tab-cuentas') document.getElementById('btn-tab-cuentas').classList.add('active');
                    if (tabId === 'tab-no-registrados') {
                        document.getElementById('btn-tab-no-registrados').classList.add('active');
                        loadPagosNoRegistradosCloud();
                    }
                    if (tabId === 'tab-metodos') {
                        document.getElementById('btn-tab-metodos').classList.add('active');
                        setTimeout(() => {
                            if (chartDesgloseMetodos) chartDesgloseMetodos.resize();
                            if (chartDesgloseCategorias) chartDesgloseCategorias.resize();
                        }, 60);
                    }
                    if (tabId === 'tab-dashboard') {
                        document.getElementById('btn-tab-dashboard').classList.add('active');
                        fetchDashboardStats();
                    }
                    if (tabId === 'tab-impositivo') {
                        const btnImp = document.getElementById('btn-tab-impositivo');
                        if (btnImp) btnImp.classList.add('active');
                        fetchImpositivoData();
                    }
                    if (tabId === 'tab-alias') {
                        document.getElementById('btn-tab-alias').classList.add('active');
                        ensureStakeholdersAutoCategoria();
                        if (allProveedoresList && allProveedoresList.length > 0) {
                            if (aliasTableNeedsRender || aliasRenderedCount === 0) {
                                aliasLastDataSignature = computeAliasDataSignature(allProveedoresList);
                                aliasTableNeedsRender = false;
                                applyCurrentAliasFilter();
                            }
                            // Refrescar en segundo plano solo si pasaron >20s (sin bloquear ni parpadear si nada cambió)
                            if (Date.now() - aliasLastFetchedAt > 20000) {
                                loadProveedoresAlias(false);
                            }
                        } else {
                            loadProveedoresAlias(true);
                        }
                    }
                }

                async function triggerManualSync(silent = false, forceFull = false) {
                    const badge = document.getElementById('cloud-sync-badge');
                    const text = document.getElementById('cloud-sync-text');
                    const syncBtn = document.getElementById('btn-manual-sync') || document.querySelector('button[onclick*="triggerManualSync"]');
                    if (badge && text) {
                        badge.classList.add('syncing');
                        text.textContent = 'Sincronizando...';
                    }
                    if (syncBtn) {
                        syncBtn.disabled = true;
                        const icon = syncBtn.querySelector('i');
                        if (icon) icon.classList.add('fa-spin');
                    }

                    try {
                        const endpoint = forceFull ? '/api/firebase/full_resync' : '/api/firebase/sync_now';
                        const res = await fetch(endpoint, { method: 'POST' });
                        const data = await res.json();
                        await loadMonths();
                        await fetchAllData();
                        if (!silent) {
                            const count = data.pulled !== undefined ? data.pulled : (data.reconciled || 0);
                            if (count > 0) {
                                showToast(`¡Sincronización completada! (${count} registros integrados)`, 'success');
                            } else {
                                showToast('Información sincronizada y al día con la nube', 'success');
                            }
                        }
                    } catch (e) {
                        if (!silent) {
                            showToast('Error forzando sincronización', 'error');
                        }
                    } finally {
                        if (syncBtn) {
                            syncBtn.disabled = false;
                            const icon = syncBtn.querySelector('i');
                            if (icon) icon.classList.remove('fa-spin');
                        }
                        pollSyncStatus();
                    }
                }

                let lastKnownRemoteUpdateCloud = null;

                async function pollSyncStatus() {
                    if (document.hidden) return;
                    try {
                        const res = await fetch('/api/firebase/status');
                        const data = await res.json();
                        const badge = document.getElementById('cloud-sync-badge');
                        const text = document.getElementById('cloud-sync-text');

                        if (badge && text) {
                            badge.classList.remove('syncing');
                            if (data.enabled || data.mode === 'ONLINE_SYNC') {
                                badge.style.background = 'rgba(16, 185, 129, 0.12)';
                                badge.style.color = '#059669';
                                text.textContent = `Nube Conectada (${data.synced_count} reg)`;
                            } else {
                                badge.style.background = 'rgba(245, 158, 11, 0.12)';
                                badge.style.color = '#d97706';
                                text.textContent = data.message || 'Modo Local';
                            }
                        }

                        // Auto-refrescar datos en el portal web si hubo sincronización remota
                        if (data.last_remote_update && lastKnownRemoteUpdateCloud && data.last_remote_update !== lastKnownRemoteUpdateCloud) {
                            console.log("[CloudSync] Actualización remota recibida desde Firebase. Refrescando datos en web...");
                            fetchAllData();
                        }
                        if (data.last_remote_update) {
                            lastKnownRemoteUpdateCloud = data.last_remote_update;
                        }
                    } catch (e) { }
                }

                document.addEventListener('DOMContentLoaded', () => {
                    checkAuth();
                });

                // ==========================================
                // SECCIÓN: PAGOS NO REGISTRADOS (Gastos Fuera de ARCA)
                // ==========================================

                let pagosNoRegistradosData = [];

                async function loadPagosNoRegistradosCloud() {
                    try {
                        const param = buildPeriodSucursalQuery();
                        const res = await fetch('/api/pagos_no_registrados' + param);
                        const data = await res.json();
                        pagosNoRegistradosData = data.pagos || [];

                        const elTotal = document.getElementById('pnr-stat-total');
                        if (elTotal) elTotal.textContent = formatCurrency(data.total_monto || 0);

                        const elCant = document.getElementById('pnr-stat-cantidad');
                        if (elCant) elCant.textContent = `${data.cantidad || 0} pagos`;

                        populatePnrProveedoresDatalist();
                        renderPagosNoRegistradosTable();
                    } catch (e) {
                        console.error("Error cargando pagos no registrados:", e);
                    }
                }

                // --- Desglose Institucional por Método & Categoría (Tab 3) ---
                let cachedMetodosData = { mObj: {}, cObj: {}, totalPagado: 0 };

                function renderDesgloseMetodosYCategorias(mObj = {}, cObj = {}, totalPagado = 0) {
                    cachedMetodosData = { mObj, cObj, totalPagado };

                    // 1. Valores absolutos de Medios de Pago
                    const valGalicia = Number(mObj['Galicia']) || 0;
                    const valTarjeta = Number(mObj['Tarjeta crédito'] || mObj['Tarjeta credito'] || mObj['Tarjeta']) || 0;
                    const valMP = Number(mObj['Mercado Pago']) || 0;
                    const valEfectivo = Number(mObj['Efectivo']) || 0;
                    const valCheque = Number(mObj['Cheque']) || 0;
                    const valNC = Number(mObj['Nota de Crédito'] || mObj['Nota de Credito'] || mObj['NC']) || 0;

                    const totDesembolso = valGalicia + valTarjeta + valMP + valEfectivo + valCheque;
                    const totMetodos = totDesembolso + valNC;

                    // 2. Valores absolutos de Categorías
                    const valLeloir = Number(cObj['Leloir']) || 0;
                    const valPinamar = Number(cObj['Pinamar']) || 0;
                    const valSocios = Number(cObj['Socios']) || 0;
                    const valSinCat = Number(cObj['Sin Categorizar'] || cObj['Sin categorizar'] || cObj['Sin Asignar']) || 0;

                    const totCategorias = valLeloir + valPinamar + valSocios + valSinCat;

                    // Total de referencia para cabecera (desembolso real)
                    const totalRef = totalPagado && totalPagado > 0 ? totalPagado : Math.max(totDesembolso, totCategorias);

                    // Cálculos porcentuales seguros
                    const calcPct = (val, base) => base > 0 ? Math.round((val / base) * 1000) / 10 : 0;
                    const pctGalicia = calcPct(valGalicia, totMetodos);
                    const pctTarjeta = calcPct(valTarjeta, totMetodos);
                    const pctMP = calcPct(valMP, totMetodos);
                    const pctEfectivo = calcPct(valEfectivo, totMetodos);
                    const pctCheque = calcPct(valCheque, totMetodos);
                    const pctNC = calcPct(valNC, totMetodos);

                    const pctLeloir = calcPct(valLeloir, totCategorias);
                    const pctPinamar = calcPct(valPinamar, totCategorias);
                    const pctSocios = calcPct(valSocios, totCategorias);
                    const pctSinCat = calcPct(valSinCat, totCategorias);

                    // 3. Mini KPIs de Cabecera Ejecutiva
                    const elHdrTot = document.getElementById('metodos-kpi-total-header');
                    if (elHdrTot) elHdrTot.textContent = formatCurrency(totalRef);

                    const elBadgePeriodo = document.getElementById('metodos-badge-periodo');
                    if (elBadgePeriodo) {
                        let basePeriodo = 'Histórico Consolidado';
                        if (currentMonth && currentMonth !== 'all') {
                            const parts = currentMonth.split('-');
                            if (parts.length === 2) {
                                const dateObj = new Date(parseInt(parts[0]), parseInt(parts[1]) - 1, 1);
                                const mesNombre = dateObj.toLocaleDateString('es-AR', { month: 'long', year: 'numeric' });
                                basePeriodo = mesNombre.charAt(0).toUpperCase() + mesNombre.slice(1);
                            } else {
                                basePeriodo = currentMonth;
                            }
                        }
                        const sucLabel = (currentSucursal && currentSucursal !== 'all') ? ` · ${currentSucursal}` : '';
                        elBadgePeriodo.textContent = basePeriodo + sucLabel;
                    }

                    // Identificar canal dominante
                    const metodosList = [
                        { name: 'Galicia', val: valGalicia, pct: pctGalicia },
                        { name: 'Tarjeta Crédito', val: valTarjeta, pct: pctTarjeta },
                        { name: 'Mercado Pago', val: valMP, pct: pctMP },
                        { name: 'Efectivo', val: valEfectivo, pct: pctEfectivo },
                        { name: 'Cheque', val: valCheque, pct: pctCheque },
                        { name: 'Nota de Crédito', val: valNC, pct: pctNC }
                    ].sort((a, b) => b.val - a.val);

                    const elCanalDom = document.getElementById('metodos-kpi-canal-dominante');
                    if (elCanalDom) {
                        elCanalDom.textContent = metodosList[0]?.val > 0 ? `${metodosList[0].name} (${metodosList[0].pct}%)` : 'Sin registros';
                    }

                    // Identificar centro dominante
                    const centrosList = [
                        { name: 'Sede Leloir', val: valLeloir, pct: pctLeloir },
                        { name: 'Sucursal Pinamar', val: valPinamar, pct: pctPinamar },
                        { name: 'Socios', val: valSocios, pct: pctSocios },
                        { name: 'Sin Asignar', val: valSinCat, pct: pctSinCat }
                    ].sort((a, b) => b.val - a.val);

                    const elCentroDom = document.getElementById('metodos-kpi-centro-dominante');
                    if (elCentroDom) {
                        elCentroDom.textContent = centrosList[0]?.val > 0 ? `${centrosList[0].name} (${centrosList[0].pct}%)` : 'Sin registros';
                    }

                    // 4. Actualizar Tarjetas KPI de Medios
                    const setElemText = (id, text) => { const el = document.getElementById(id); if (el) el.textContent = text; };
                    const setElemWidth = (id, pct) => { const el = document.getElementById(id); if (el) el.style.width = Math.min(Math.max(pct, 0), 100) + '%'; };

                    setElemText('metodo-val-galicia', formatCurrency(valGalicia));
                    setElemText('metodo-pct-galicia', `${pctGalicia}%`);
                    setElemWidth('metodo-bar-galicia', pctGalicia);

                    setElemText('metodo-val-tarjeta', formatCurrency(valTarjeta));
                    setElemText('metodo-pct-tarjeta', `${pctTarjeta}%`);
                    setElemWidth('metodo-bar-tarjeta', pctTarjeta);

                    setElemText('metodo-val-mp', formatCurrency(valMP));
                    setElemText('metodo-pct-mp', `${pctMP}%`);
                    setElemWidth('metodo-bar-mp', pctMP);

                    setElemText('metodo-val-efectivo', formatCurrency(valEfectivo));
                    setElemText('metodo-pct-efectivo', `${pctEfectivo}%`);
                    setElemWidth('metodo-bar-efectivo', pctEfectivo);

                    setElemText('metodo-val-cheque', formatCurrency(valCheque));
                    setElemText('metodo-pct-cheque', `${pctCheque}%`);
                    setElemWidth('metodo-bar-cheque', pctCheque);
                    const elChequeSub = document.getElementById('metodo-cheque-pend-sub');
                    if (elChequeSub) {
                        let pendCheqCnt = 0;
                        let pendCheqTot = 0;
                        (arcaData || []).forEach(row => {
                            if (row.estado !== 'Pagado' || checkIsNC(row)) return;
                            const dets = Array.isArray(row.pagos_detalle) && row.pagos_detalle.length > 0
                                ? row.pagos_detalle
                                : [{ metodo: row.metodo_pago, monto: row.imp_total, fecha_acreditacion: row.fecha_acreditacion }];
                            dets.forEach(d => {
                                if (getMetodoBadgeObj(d.metodo).key === 'Cheque') {
                                    const fa = d.fecha_acreditacion || row.cheque_fecha_acreditacion || row.fecha_acreditacion || '';
                                    if (fa && isFutureIsoDate(fa)) {
                                        pendCheqCnt += 1;
                                        pendCheqTot += Number(d.monto || 0);
                                    }
                                }
                            });
                        });
                        elChequeSub.innerHTML = pendCheqCnt > 0
                            ? `<i class="fa-solid fa-clock" style="color: #d97706; font-size: 0.8rem;"></i> ${pendCheqCnt} por acreditar (${formatCurrency(pendCheqTot)})`
                            : `<i class="fa-solid fa-money-check-dollar" style="color: #0891b2; font-size: 0.8rem;"></i> Cheques con fecha de acreditación`;
                    }

                    setElemText('metodo-val-nc', formatCurrency(valNC));
                    setElemText('metodo-pct-nc', `${pctNC}%`);
                    setElemWidth('metodo-bar-nc', pctNC);

                    // 5. Actualizar Tarjetas KPI de Categorías
                    setElemText('cat-val-leloir', formatCurrency(valLeloir));
                    setElemText('cat-pct-leloir', `${pctLeloir}%`);
                    setElemWidth('cat-bar-leloir', pctLeloir);

                    setElemText('cat-val-pinamar', formatCurrency(valPinamar));
                    setElemText('cat-pct-pinamar', `${pctPinamar}%`);
                    setElemWidth('cat-bar-pinamar', pctPinamar);

                    setElemText('cat-val-socios', formatCurrency(valSocios));
                    setElemText('cat-pct-socios', `${pctSocios}%`);
                    setElemWidth('cat-bar-socios', pctSocios);

                    setElemText('cat-val-sincat', formatCurrency(valSinCat));
                    setElemText('cat-pct-sincat', `${pctSinCat}%`);
                    setElemWidth('cat-bar-sincat', pctSinCat);

                    // 6. Matriz de Auditoría (Tabla)
                    const tbody = document.getElementById('tbl-desglose-resumen-body');
                    if (tbody) {
                        const rows = [
                            // Medios
                            { dim: 'Medio de Pago', icon: 'fa-building-columns', color: '#ea580c', bgBadge: '#fff7ed', borderBadge: '#fed7aa', name: 'Banco Galicia', val: valGalicia, pct: pctGalicia, statusTxt: 'Liquidado' },
                            { dim: 'Medio de Pago', icon: 'fa-credit-card', color: '#7c3aed', bgBadge: '#faf5ff', borderBadge: '#e9d5ff', name: 'Tarjeta de Crédito Corporativa', val: valTarjeta, pct: pctTarjeta, statusTxt: 'Liquidado' },
                            { dim: 'Medio de Pago', icon: 'fa-mobile-screen', color: '#2563eb', bgBadge: '#eff6ff', borderBadge: '#bfdbfe', name: 'Mercado Pago (Digital)', val: valMP, pct: pctMP, statusTxt: 'Liquidado' },
                            { dim: 'Medio de Pago', icon: 'fa-money-bill-wave', color: '#059669', bgBadge: '#ecfdf5', borderBadge: '#a7f3d0', name: 'Efectivo / Caja Chica', val: valEfectivo, pct: pctEfectivo, statusTxt: 'Liquidado' },
                            { dim: 'Medio de Pago', icon: 'fa-money-check-dollar', color: '#0891b2', bgBadge: '#ecfeff', borderBadge: '#a5f3fc', name: 'Cheque (con Fecha de Acreditación)', val: valCheque, pct: pctCheque, statusTxt: 'Liquidado' },
                            { dim: 'Medio de Pago', icon: 'fa-file-invoice-dollar', color: '#0d9488', bgBadge: '#f0fdfa', borderBadge: '#99f6e4', name: 'Nota de Crédito (Stock Aplicado)', val: valNC, pct: pctNC, statusTxt: 'Aplicada' },
                            // Centros
                            { dim: 'Centro de Costo', icon: 'fa-tree', color: '#16a34a', bgBadge: '#f0fdf4', borderBadge: '#bbf7d0', name: 'Sede Parque Leloir', val: valLeloir, pct: pctLeloir, statusTxt: 'Liquidado' },
                            { dim: 'Centro de Costo', icon: 'fa-umbrella-beach', color: '#0284c7', bgBadge: '#f0f9ff', borderBadge: '#bae6fd', name: 'Sucursal Pinamar', val: valPinamar, pct: pctPinamar, statusTxt: 'Liquidado' },
                            { dim: 'Centro de Costo', icon: 'fa-handshake', color: '#d97706', bgBadge: '#fffbeb', borderBadge: '#fde68a', name: 'Cuentas de Socios', val: valSocios, pct: pctSocios, statusTxt: 'Liquidado' },
                            { dim: 'Centro de Costo', icon: 'fa-tags', color: '#64748b', bgBadge: '#f8fafc', borderBadge: '#cbd5e1', name: 'Sin Asignar / Pendientes', val: valSinCat, pct: pctSinCat, statusTxt: 'Liquidado' },
                        ];

                        let html = '';
                        rows.forEach(r => {
                            const hasMovements = r.val > 0;
                            html += `
                <tr style="border-bottom: 1px solid #f1f5f9; transition: background 0.15s ease;">
                    <td style="padding: 0.7rem 0.85rem;">
                        <span style="display: inline-block; font-size: 0.72rem; font-weight: 700; padding: 2px 7px; border-radius: 6px; background: ${r.bgBadge}; color: ${r.color}; border: 1px solid ${r.borderBadge};">
                            ${r.dim}
                        </span>
                    </td>
                    <td style="padding: 0.7rem 0.85rem; font-weight: 700; color: #0f172a;">
                        <i class="fa-solid ${r.icon}" style="color: ${r.color}; margin-right: 7px; width: 14px; text-align: center;"></i>
                        ${r.name}
                    </td>
                    <td style="padding: 0.7rem 0.85rem; text-align: right; font-weight: 800; font-size: 0.9rem; color: #0f172a;">
                        ${formatCurrency(r.val)}
                    </td>
                    <td style="padding: 0.7rem 0.85rem; text-align: right; font-weight: 700; color: #475569;">
                        ${r.pct}%
                    </td>
                    <td style="padding: 0.7rem 0.85rem;">
                        <div style="height: 6px; width: 100%; background: #f1f5f9; border-radius: 999px; overflow: hidden;">
                            <div style="height: 100%; width: ${r.pct}%; background: ${r.color}; border-radius: 999px; transition: width 0.5s ease;"></div>
                        </div>
                    </td>
                    <td style="padding: 0.7rem 0.85rem; text-align: center;">
                        <span style="display: inline-flex; align-items: center; gap: 4px; font-size: 0.72rem; font-weight: 700; padding: 2px 8px; border-radius: 9999px; ${hasMovements ? 'background: #ecfdf5; color: #059669; border: 1px solid #a7f3d0;' : 'background: #f8fafc; color: #94a3b8; border: 1px solid #e2e8f0;'}">
                            <i class="fa-solid ${hasMovements ? 'fa-check' : 'fa-minus'}"></i> ${hasMovements ? (r.statusTxt || 'Liquidado') : 'Sin mov.'}
                        </span>
                    </td>
                </tr>
            `;
                        });
                        tbody.innerHTML = html;
                    }

                    setElemText('metodos-tbl-total-footer', formatCurrency(totalRef));

                    // 7. Instanciar / Actualizar Gráficos Chart.js
                    renderDesgloseCharts({
                        metodos: {
                            labels: ['Banco Galicia', 'Tarjeta de Crédito', 'Mercado Pago', 'Efectivo', 'Cheque', 'Nota de Crédito'],
                            values: [valGalicia, valTarjeta, valMP, valEfectivo, valCheque, valNC],
                            total: totMetodos
                        },
                        categorias: {
                            labels: ['Sede Leloir', 'Sucursal Pinamar', 'Socios', 'Sin Asignar'],
                            values: [valLeloir, valPinamar, valSocios, valSinCat],
                            total: totCategorias
                        }
                    });
                }

                function renderDesgloseCharts(payload) {
                    if (typeof Chart === 'undefined') return;

                    // 1. Gráfico Métodos
                    const ctxMet = document.getElementById('chart-desglose-metodos');
                    if (ctxMet) {
                        if (chartDesgloseMetodos) chartDesgloseMetodos.destroy();
                        const hasData = payload.metodos.values.some(v => v > 0);
                        chartDesgloseMetodos = new Chart(ctxMet, {
                            type: 'doughnut',
                            data: {
                                labels: hasData ? payload.metodos.labels : ['Sin Desembolsos'],
                                datasets: [{
                                    data: hasData ? payload.metodos.values : [1],
                                    backgroundColor: hasData
                                        ? ['#ea580c', '#7c3aed', '#2563eb', '#10b981', '#0891b2', '#0d9488']
                                        : ['#e2e8f0'],
                                    borderColor: '#ffffff',
                                    borderWidth: 2,
                                    hoverOffset: 6
                                }]
                            },
                            options: {
                                responsive: true,
                                maintainAspectRatio: false,
                                cutout: '70%',
                                plugins: {
                                    legend: {
                                        position: 'bottom',
                                        labels: {
                                            boxWidth: 10,
                                            padding: 10,
                                            font: { weight: 'bold', family: "'Albert Sans', sans-serif", size: 11 },
                                            color: '#334155'
                                        }
                                    },
                                    tooltip: {
                                        callbacks: {
                                            label: function (ctx) {
                                                if (!hasData) return 'Sin pagos registrados';
                                                const val = ctx.raw || 0;
                                                const tot = payload.metodos.total || 0;
                                                const p = tot > 0 ? ((val / tot) * 100).toFixed(1) : 0;
                                                return ` ${ctx.label}: ${formatCurrency(val)} (${p}%)`;
                                            }
                                        }
                                    }
                                }
                            }
                        });
                    }

                    // 2. Gráfico Categorías
                    const ctxCat = document.getElementById('chart-desglose-categorias');
                    if (ctxCat) {
                        if (chartDesgloseCategorias) chartDesgloseCategorias.destroy();
                        const hasData = payload.categorias.values.some(v => v > 0);
                        chartDesgloseCategorias = new Chart(ctxCat, {
                            type: 'doughnut',
                            data: {
                                labels: hasData ? payload.categorias.labels : ['Sin Asignaciones'],
                                datasets: [{
                                    data: hasData ? payload.categorias.values : [1],
                                    backgroundColor: hasData
                                        ? ['#16a34a', '#0284c7', '#d97706', '#64748b']
                                        : ['#e2e8f0'],
                                    borderColor: '#ffffff',
                                    borderWidth: 2,
                                    hoverOffset: 6
                                }]
                            },
                            options: {
                                responsive: true,
                                maintainAspectRatio: false,
                                cutout: '70%',
                                plugins: {
                                    legend: {
                                        position: 'bottom',
                                        labels: {
                                            boxWidth: 10,
                                            padding: 10,
                                            font: { weight: 'bold', family: "'Albert Sans', sans-serif", size: 11 },
                                            color: '#334155'
                                        }
                                    },
                                    tooltip: {
                                        callbacks: {
                                            label: function (ctx) {
                                                if (!hasData) return 'Sin gastos registrados';
                                                const val = ctx.raw || 0;
                                                const tot = payload.categorias.total || 0;
                                                const p = tot > 0 ? ((val / tot) * 100).toFixed(1) : 0;
                                                return ` ${ctx.label}: ${formatCurrency(val)} (${p}%)`;
                                            }
                                        }
                                    }
                                }
                            }
                        });
                    }
                }

                function updateDashboardConsolidado(resStats) {
                    if (!resStats) return;
                    const bruto = resStats.total_bruto || 0;
                    const nc = resStats.total_nc || 0;
                    const ncCnt = resStats.notas_credito;
                    const neto = resStats.total_neto !== undefined ? resStats.total_neto : (bruto - nc);
                    const pnr = resStats.total_no_registrados || 0;
                    const pnrCnt = resStats.cantidad_no_registrados || 0;
                    const total = resStats.total_consolidado !== undefined ? resStats.total_consolidado : (neto + pnr);

                    const elBruto = document.getElementById('dash-consolidado-bruto');
                    if (elBruto) elBruto.textContent = formatCurrency(bruto);

                    const elNc = document.getElementById('dash-consolidado-nc');
                    if (elNc) elNc.textContent = `-${formatCurrency(nc)}`;

                    const elNcCount = document.getElementById('dash-consolidado-nc-count');
                    if (elNcCount && ncCnt !== undefined && ncCnt !== null) {
                        elNcCount.textContent = `${ncCnt} nota${ncCnt === 1 ? '' : 's'} de crédito`;
                    }

                    const elNeto = document.getElementById('dash-consolidado-neto');
                    if (elNeto) elNeto.textContent = formatCurrency(neto);

                    const elPnr = document.getElementById('dash-consolidado-pnr');
                    if (elPnr) elPnr.textContent = `+${formatCurrency(pnr)}`;

                    const elPnrCount = document.getElementById('dash-consolidado-pnr-count');
                    if (elPnrCount) elPnrCount.textContent = `${pnrCnt} pagos`;

                    const elTotal = document.getElementById('dash-consolidado-total');
                    if (elTotal) elTotal.textContent = formatCurrency(total);
                }

                function getRubroBadge(catName) {
                    if (!catName) return '';
                    const clean = String(catName).trim();
                    const matched = (categoriesTree || []).find(c => (c.nombre || '').toLowerCase().trim() === clean.toLowerCase());
                    const color = matched?.color || '#2563eb';
                    const icon = matched?.icono || 'fa-tag';
                    return `<span style="display: inline-flex; align-items: center; gap: 4px; font-size: 0.73rem; font-weight: 700; color: ${color}; background: ${color}14; border: 1px solid ${color}33; padding: 2px 7px; border-radius: 6px;">
        <i class="fa-solid ${icon}" style="font-size: 0.68rem;"></i> ${escapeHtml(clean)}
    </span>`;
                }

                function populatePnrProveedoresDatalist() {
                    const datalist = document.getElementById('list-pnr-proveedores');
                    if (!datalist) return;

                    const namesSet = new Set();

                    // 1. Proveedores del catálogo central (registrados con nombre y alias)
                    (allProveedoresList || []).forEach(p => {
                        if (p.nombre && String(p.nombre).trim()) namesSet.add(String(p.nombre).trim());
                        if (p.alias && String(p.alias).trim()) namesSet.add(String(p.alias).trim());
                    });

                    // 2. Mapa de alias de proveedores
                    Object.values(aliasMap || {}).forEach(al => {
                        if (al && String(al).trim()) namesSet.add(String(al).trim());
                    });

                    // 3. Emisores de facturas ARCA del período
                    (arcaData || []).forEach(c => {
                        if (c.denominacion_emisor && String(c.denominacion_emisor).trim()) {
                            namesSet.add(String(c.denominacion_emisor).trim());
                        }
                    });

                    // 4. Pagos no registrados existentes
                    (pagosNoRegistradosData || []).forEach(p => {
                        if (p.proveedor && String(p.proveedor).trim()) {
                            namesSet.add(String(p.proveedor).trim());
                        }
                    });

                    datalist.innerHTML = Array.from(namesSet)
                        .sort((a, b) => a.localeCompare(b, undefined, { sensitivity: 'base' }))
                        .map(n => `<option value="${escapeHtml(n)}">`)
                        .join('');
                }

                function onPnrProveedorInput(val) {
                    if (!val || !val.trim()) return;
                    const clean = val.trim().toLowerCase();

                    // Buscar si el proveedor ya existe en el catálogo central
                    const match = (allProveedoresList || []).find(p =>
                        (p.nombre && p.nombre.toLowerCase().trim() === clean) ||
                        (p.alias && p.alias.toLowerCase().trim() === clean)
                    );

                    if (match) {
                        const catSelect = document.getElementById('pnr-categoria');
                        if (match.categoria && match.categoria !== 'General' && catSelect) {
                            catSelect.value = match.categoria;
                            onPnrCategoryChange(match.subcategoria || '');
                        } else if (match.subcategoria) {
                            onPnrCategoryChange(match.subcategoria);
                        }
                        const sucSelect = document.getElementById('pnr-sucursal');
                        if (sucSelect && !sucSelect.value && match.sucursal) {
                            sucSelect.value = match.sucursal;
                        }
                    }
                }

                function populatePnrCategorias(selectedCat = '') {
                    const select = document.getElementById('pnr-categoria');
                    if (!select) return;

                    let html = '<option value="">-- Seleccionar Rubro --</option>';
                    const seen = new Set();

                    (categoriesTree || []).forEach(c => {
                        const nom = (c.nombre || '').trim();
                        if (nom && !seen.has(nom.toLowerCase())) {
                            seen.add(nom.toLowerCase());
                            const isSel = (nom.toLowerCase() === (selectedCat || '').toLowerCase().trim()) ? 'selected' : '';
                            html += `<option value="${escapeHtml(nom)}" ${isSel}>${escapeHtml(nom)}</option>`;
                        }
                    });

                    select.innerHTML = html;
                }

                function onPnrCategoryChange(targetSubcat = '') {
                    const catSelect = document.getElementById('pnr-categoria');
                    const subcatSelect = document.getElementById('pnr-subcategoria');
                    const motivoInput = document.getElementById('pnr-motivo');
                    if (!catSelect || !subcatSelect) return;

                    const selectedCat = (catSelect.value || '').trim();
                    let subHtml = '<option value="">-- Sin Subcategoría --</option>';

                    if (selectedCat) {
                        const matched = (categoriesTree || []).find(c => (c.nombre || '').toLowerCase().trim() === selectedCat.toLowerCase());
                        if (matched && matched.subcategorias && matched.subcategorias.length > 0) {
                            matched.subcategorias.forEach(sub => {
                                const sNom = (sub.nombre || '').trim();
                                const isSel = (targetSubcat && sNom.toLowerCase() === targetSubcat.toLowerCase().trim()) ? 'selected' : '';
                                subHtml += `<option value="${escapeHtml(sNom)}" ${isSel}>${escapeHtml(sNom)}</option>`;
                            });
                        }
                    }

                    subcatSelect.innerHTML = subHtml;

                    // Si se seleccionó una categoría y el motivo está vacío o tiene el valor de la subcategoría/categoría previa
                    if (motivoInput) {
                        if (targetSubcat) {
                            if (!motivoInput.value || motivoInput.value === selectedCat) motivoInput.value = targetSubcat;
                        } else if (subcatSelect.value) {
                            if (!motivoInput.value || motivoInput.value === selectedCat) motivoInput.value = subcatSelect.value;
                        } else if (selectedCat && !motivoInput.value) {
                            motivoInput.value = selectedCat;
                        }
                    }
                }

                function onPnrSubcategoryChange() {
                    const subcatSelect = document.getElementById('pnr-subcategoria');
                    const catSelect = document.getElementById('pnr-categoria');
                    const motivoInput = document.getElementById('pnr-motivo');
                    if (!subcatSelect || !motivoInput) return;

                    const subVal = subcatSelect.value;
                    const catVal = catSelect ? catSelect.value : '';

                    if (subVal) {
                        motivoInput.value = subVal;
                    } else if (catVal && (!motivoInput.value || motivoInput.value === subVal)) {
                        motivoInput.value = catVal;
                    }
                }

                function filterPagosNoRegistrados(term) {
                    renderPagosNoRegistradosTable(term);
                }

                function renderPagosNoRegistradosTable(filterTerm = '') {
                    const tbody = document.getElementById('tbl-pagos-no-registrados-body');
                    if (!tbody) return;

                    const term = normalizeSearchText(filterTerm || document.getElementById('pnr-search-input')?.value || '');

                    const filtered = (pagosNoRegistradosData || []).filter(p => {
                        if (!term) return true;
                        const prov = normalizeSearchText(p.proveedor || '');
                        const mot = normalizeSearchText(p.motivo || '');
                        const cat = normalizeSearchText(p.categoria || '');
                        const sub = normalizeSearchText(p.subcategoria || '');
                        const suc = normalizeSearchText(p.sucursal_efectiva || p.sucursal || '');
                        const fec = normalizeSearchText(p.fecha || '');
                        return prov.includes(term) || mot.includes(term) || cat.includes(term) || sub.includes(term) || suc.includes(term) || fec.includes(term);
                    });

                    if (filtered.length === 0) {
                        tbody.innerHTML = `
            <tr>
                <td colspan="5" style="text-align: center; padding: 2.5rem 1rem; color: #64748b;">
                    <div style="font-size: 2rem; margin-bottom: 0.5rem; color: #cbd5e1;"><i class="fa-solid fa-receipt"></i></div>
                    <strong style="color: #334155;">No hay pagos no registrados en este período</strong>
                    <p style="margin: 4px 0 0; font-size: 0.8rem; color: #94a3b8;">Usa el botón "+ Crear Nuevo Pago" para registrar gastos fuera de ARCA.</p>
                </td>
            </tr>
        `;
                        return;
                    }

                    tbody.innerHTML = filtered.map(p => {
                        const catBadge = p.categoria ? getRubroBadge(p.categoria) : '';
                        const subBadge = p.subcategoria ? `<span style="font-size: 0.73rem; color: #475569; font-weight: 600; background: #f1f5f9; padding: 2px 7px; border-radius: 4px; border: 1px solid #e2e8f0;"><i class="fa-solid fa-sitemap" style="color: #94a3b8; font-size: 0.68rem;"></i> ${escapeHtml(p.subcategoria)}</span>` : '';
                        const sucVal = p.sucursal_efectiva || p.sucursal || '';
                        const sucBadge = sucVal ? `<div style="margin-top: 3px;">${getCategoryBadge(sucVal)}</div>` : '';
                        const motDetail = escapeHtml(p.motivo || '-');

                        return `
            <tr style="border-bottom: 1px solid #f1f5f9; transition: background 0.15s ease;">
                <td style="padding: 0.75rem 1rem; font-weight: 600; color: #334155; font-size: 0.85rem; white-space: nowrap;">
                    <i class="fa-solid fa-calendar-day" style="color: #94a3b8; font-size: 0.75rem; margin-right: 4px;"></i> ${escapeHtml(p.fecha || '-')}
                </td>
                <td style="padding: 0.75rem 1rem; font-weight: 700; color: #0f172a; font-size: 0.88rem;">
                    <div>${escapeHtml(p.proveedor || '-')}</div>
                    ${sucBadge}
                </td>
                <td style="padding: 0.75rem 1rem;">
                    <div style="display: flex; flex-direction: column; gap: 4px;">
                        <div style="display: flex; align-items: center; gap: 6px; flex-wrap: wrap;">
                            ${catBadge}
                            ${subBadge}
                        </div>
                        <span style="font-size: 0.84rem; color: #334155; font-weight: 600;">${motDetail}</span>
                    </div>
                </td>
                <td style="padding: 0.75rem 1rem; text-align: right; font-weight: 800; color: #1e293b; font-size: 0.95rem; white-space: nowrap;">
                    ${formatCurrency(p.monto || 0)}
                </td>
                <td style="padding: 0.75rem 1rem; text-align: center;">
                    <div style="display: inline-flex; gap: 6px;">
                        <button class="btn btn-sm" onclick="openModalPagoNoRegistrado(${p.id})" title="Editar Pago" style="padding: 4px 8px; font-size: 0.75rem; background: #f8fafc; border: 1px solid #cbd5e1; color: #334155; border-radius: 6px; cursor: pointer;">
                            <i class="fa-solid fa-pen-to-square"></i>
                        </button>
                        <button class="btn btn-sm" onclick="handleDeletePagoNoRegistrado(${p.id})" title="Eliminar Pago" style="padding: 4px 8px; font-size: 0.75rem; background: rgba(239, 68, 68, 0.08); border: 1px solid rgba(239, 68, 68, 0.25); color: #dc2626; border-radius: 6px; cursor: pointer;">
                            <i class="fa-solid fa-trash-can"></i>
                        </button>
                    </div>
                </td>
            </tr>
        `;
                    }).join('');
                }

                function openModalPagoNoRegistrado(id = null) {
                    const modal = document.getElementById('modal-pago-no-registrado');
                    const form = document.getElementById('form-pago-no-registrado');
                    const title = document.getElementById('modal-pnr-title');
                    if (!modal || !form) {
                        console.error("Modal o formulario de pago no registrado no encontrado en DOM");
                        return;
                    }

                    try {
                        populatePnrProveedoresDatalist();
                    } catch (err) {
                        console.warn("Aviso poblando datalist de proveedores:", err);
                    }

                    const todayLocal = new Date().toLocaleDateString('en-CA');

                    if (id) {
                        const item = (pagosNoRegistradosData || []).find(x => x.id === id);
                        if (!item) return;
                        if (title) title.innerHTML = `<i class="fa-solid fa-pen-to-square" style="color: #2563eb;"></i> Editar Pago No Registrado`;
                        const elId = document.getElementById('pnr-id');
                        const elFecha = document.getElementById('pnr-fecha');
                        const elProv = document.getElementById('pnr-proveedor');
                        const elMonto = document.getElementById('pnr-monto');
                        const elSuc = document.getElementById('pnr-sucursal');
                        const elMotivo = document.getElementById('pnr-motivo');
                        if (elId) elId.value = item.id;
                        if (elFecha) elFecha.value = item.fecha || todayLocal;
                        if (elProv) elProv.value = item.proveedor || '';
                        if (elMonto) elMonto.value = item.monto || '';
                        if (elSuc) elSuc.value = item.sucursal || item.sucursal_efectiva || '';

                        populatePnrCategorias(item.categoria || '');
                        onPnrCategoryChange(item.subcategoria || '');
                        if (elMotivo) elMotivo.value = item.motivo || item.subcategoria || item.categoria || '';
                    } else {
                        if (title) title.innerHTML = `<i class="fa-solid fa-hand-holding-dollar" style="color: #2563eb;"></i> Nuevo Pago No Registrado`;
                        form.reset();
                        const elId = document.getElementById('pnr-id');
                        const elFecha = document.getElementById('pnr-fecha');
                        const elSuc = document.getElementById('pnr-sucursal');
                        if (elId) elId.value = '';
                        if (elFecha) elFecha.value = todayLocal;
                        if (elSuc) elSuc.value = (currentSucursal === 'Pinamar' || currentSucursal === 'Leloir') ? currentSucursal : '';

                        populatePnrCategorias('');
                        onPnrCategoryChange('');
                    }

                    modal.style.display = 'flex';
                }

                function closeModalPagoNoRegistrado() {
                    const modal = document.getElementById('modal-pago-no-registrado');
                    if (modal) modal.style.display = 'none';
                }

                async function handleSavePagoNoRegistrado(e) {
                    e.preventDefault();
                    const btn = document.getElementById('btn-save-pnr');
                    const id = document.getElementById('pnr-id').value;
                    const fecha = document.getElementById('pnr-fecha').value;
                    const proveedor = document.getElementById('pnr-proveedor').value.trim();
                    const monto = parseFloat(document.getElementById('pnr-monto').value);
                    const categoria = document.getElementById('pnr-categoria')?.value?.trim() || '';
                    const subcategoria = document.getElementById('pnr-subcategoria')?.value?.trim() || '';
                    const sucursal = document.getElementById('pnr-sucursal')?.value?.trim() || '';
                    let motivo = document.getElementById('pnr-motivo')?.value?.trim() || '';

                    if (!motivo) {
                        motivo = subcategoria || categoria;
                    }

                    if (!proveedor) {
                        showToast('El nombre del proveedor es obligatorio', 'error');
                        return;
                    }
                    if (isNaN(monto) || monto <= 0) {
                        showToast('Ingrese un monto válido mayor a 0', 'error');
                        return;
                    }

                    const payload = { fecha, proveedor, monto, motivo, categoria, subcategoria, sucursal };

                    if (btn) {
                        btn.disabled = true;
                        btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Guardando...`;
                    }

                    try {
                        const url = id ? `/api/pagos_no_registrados/${id}` : '/api/pagos_no_registrados';
                        const method = id ? 'PUT' : 'POST';
                        const res = await fetch(url, {
                            method,
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify(payload)
                        });
                        const data = await res.json();
                        if (data.success) {
                            showToast(id ? 'Pago actualizado con éxito' : 'Pago no registrado creado exitosamente', 'success');
                            closeModalPagoNoRegistrado();
                            if (typeof loadProveedoresAlias === 'function') {
                                await loadProveedoresAlias();
                            }
                            await fetchAllData();
                        } else {
                            showToast(data.error || 'Error al guardar el pago', 'error');
                        }
                    } catch (err) {
                        showToast('Error de conexión al guardar pago', 'error');
                    } finally {
                        if (btn) {
                            btn.disabled = false;
                            btn.innerHTML = `<i class="fa-solid fa-check"></i> Guardar Pago`;
                        }
                    }
                }

                async function handleDeletePagoNoRegistrado(id) {
                    if (!confirm('¿Confirma eliminar este pago no registrado? Esta acción impactará en el total consolidado.')) {
                        return;
                    }

                    try {
                        const res = await fetch(`/api/pagos_no_registrados/${id}`, { method: 'DELETE' });
                        const data = await res.json();
                        if (data.success) {
                            showToast('Pago no registrado eliminado', 'success');
                            await fetchAllData();
                        } else {
                            showToast(data.error || 'Error al eliminar', 'error');
                        }
                    } catch (e) {
                        showToast('Error de conexión al eliminar', 'error');
                    }
                }

                // ==========================================
                // TAB 5: APARTADO IMPOSITIVO (IVA, PERCEPCIONES & AUDITORÍA FISCAL)
                // ==========================================

                let impositivoData = null;
                let impositivoSortKey = 'fecha_emision';
                let impositivoSortDesc = true;
                let impositivoSearchTimer = null;
                let currentDrawerItem = null;
                let fiscalRuleLinesState = [];

                function debounceImpositivoSearch() {
                    if (impositivoSearchTimer) clearTimeout(impositivoSearchTimer);
                    impositivoSearchTimer = setTimeout(() => fetchImpositivoData(), 220);
                }

                function resetImpositivoFilters() {
                    const elTipo = document.getElementById('imp-filter-tipo');
                    const elEst = document.getElementById('imp-filter-estado');
                    const elQ = document.getElementById('imp-search-input');
                    if (elTipo) elTipo.value = 'all';
                    if (elEst) elEst.value = 'all';
                    if (elQ) elQ.value = '';
                    fetchImpositivoData();
                }

                function filterImpositivoByEstado(estadoVal) {
                    const elEst = document.getElementById('imp-filter-estado');
                    if (elEst) elEst.value = estadoVal;
                    fetchImpositivoData();
                }

                async function fetchImpositivoData() {
                    const tbody = document.getElementById('tbl-impositivo-body');
                    const tipo = document.getElementById('imp-filter-tipo')?.value || 'all';
                    const estado = document.getElementById('imp-filter-estado')?.value || 'all';
                    const q = (document.getElementById('imp-search-input')?.value || '').trim();

                    try {
                        const qs = buildPeriodSucursalQuery({ tipo, estado, q });
                        const res = await fetch('/api/impositivo/resumen' + qs);
                        const data = await res.json();
                        if (!data || !data.success) {
                            showToast(data?.message || 'Error al cargar auditoría impositiva', 'error');
                            return;
                        }
                        impositivoData = data;
                        populateImpositivoTipos(data.tipos_disponibles || []);
                        renderImpositivoKPIs(data);
                        renderImpositivoCharts(data);
                        renderImpositivoTable();
                    } catch (e) {
                        console.error('Error cargando apartado impositivo:', e);
                        if (tbody) {
                            tbody.innerHTML = `<tr><td colspan="9" style="text-align: center; padding: 2rem; color: #dc2626; font-weight: 700;">Error de conexión al cargar datos fiscales.</td></tr>`;
                        }
                    }
                }

                function populateImpositivoTipos(tipos) {
                    const sel = document.getElementById('imp-filter-tipo');
                    if (!sel) return;
                    const prev = sel.value || 'all';
                    let html = '<option value="all">-- Todos los Tipos --</option>';
                    (tipos || []).forEach(t => {
                        const isSel = t === prev ? 'selected' : '';
                        html += `<option value="${escapeHtml(t)}" ${isSel}>${escapeHtml(t)}</option>`;
                    });
                    sel.innerHTML = html;
                }

                function renderImpositivoKPIs(data) {
                    const k = data.kpis || {};
                    const setTxt = (id, txt) => { const el = document.getElementById(id); if (el) el.textContent = txt; };

                    // Periodo y cobertura
                    const sucTxt = (currentSucursal && currentSucursal !== 'all') ? ` · ${currentSucursal}` : '';
                    const mesTxt = (currentMonth && currentMonth !== 'all') ? currentMonth : 'Todos los meses';
                    setTxt('imp-badge-periodo', `${mesTxt}${sucTxt}`);
                    setTxt('imp-badge-cobertura', `${k.pct_conciliacion_ocr || 0}% OCR · ${k.pct_detalle_arca || 0}% ARCA detallado`);
                    setTxt('imp-reglas-count', String((data.reglas_cuit || []).length));

                    // Card 1: Crédito Fiscal IVA
                    setTxt('imp-kpi-iva-total', formatCurrencyExact(k.credito_fiscal_iva_total || 0));
                    const elIvaBd = document.getElementById('imp-kpi-iva-breakdown');
                    if (elIvaBd) {
                        let pills = [
                            `<span style="background: #eff6ff; border: 1px solid #bfdbfe; color: #1e40af; padding: 2px 6px; border-radius: 5px;">21%: ${formatCurrency(k.iva_21 || 0)}</span>`,
                            `<span style="background: #f0f9ff; border: 1px solid #bae6fd; color: #0369a1; padding: 2px 6px; border-radius: 5px;">10,5%: ${formatCurrency(k.iva_10_5 || 0)}</span>`,
                            `<span style="background: #f5f3ff; border: 1px solid #ddd6fe; color: #6d28d9; padding: 2px 6px; border-radius: 5px;">27%: ${formatCurrency(k.iva_27 || 0)}</span>`
                        ];
                        if (Math.abs(k.iva_5 || 0) > 0.01) {
                            pills.push(`<span style="background: #f8fafc; border: 1px solid #cbd5e1; color: #334155; padding: 2px 6px; border-radius: 5px;">5%: ${formatCurrency(k.iva_5)}</span>`);
                        }
                        if (Math.abs(k.iva_2_5 || 0) > 0.01) {
                            pills.push(`<span style="background: #f8fafc; border: 1px solid #cbd5e1; color: #334155; padding: 2px 6px; border-radius: 5px;">2,5%: ${formatCurrency(k.iva_2_5)}</span>`);
                        }
                        elIvaBd.innerHTML = pills.join('');
                    }

                    // Card 2: Percepciones Recuperables
                    setTxt('imp-kpi-percep-total', formatCurrencyExact(k.percep_recuperables_total || 0));
                    setTxt('imp-kpi-percep-breakdown', `Percep. IVA: ${formatCurrency(k.percep_iva || 0)} · IIBB: ${formatCurrency(k.percep_iibb || 0)} · Gan.: ${formatCurrency(k.percep_ganancias || 0)}`);
                    const elPendPill = document.getElementById('imp-kpi-otros-pend-pill');
                    if (elPendPill) {
                        if (Math.abs(k.otros_pendiente_clasificar || 0) > 0.05) {
                            elPendPill.style.display = 'block';
                            elPendPill.innerHTML = `<button type="button" onclick="filterImpositivoByEstado('pendiente_otros')" style="background: #fffbeb; color: #b45309; border: 1px solid #fde68a; border-radius: 6px; padding: 3px 8px; font-size: 0.72rem; font-weight: 800; cursor: pointer;">
                <i class="fa-solid fa-triangle-exclamation"></i> ${formatCurrency(k.otros_pendiente_clasificar)} sin clasificar (${k.cantidad_otros_pendientes || 0} comp.)
            </button>`;
                        } else {
                            elPendPill.style.display = 'none';
                            elPendPill.innerHTML = '';
                        }
                    }

                    // Card 3: Costo Neto Deducible
                    setTxt('imp-kpi-costo-neto', formatCurrencyExact(k.costo_neto_deducible || 0));
                    const exNg = (k.neto_no_gravado || 0) + (k.op_exentas || 0);
                    setTxt(
                        'imp-kpi-costo-breakdown',
                        `Gravado: ${formatCurrency(k.neto_gravado_total || 0)} · Exento/NG: ${formatCurrency(exNg)} · B/C: ${formatCurrency(k.comprobantes_b_c || 0)} · Imp.Int: ${formatCurrency(k.imp_internos_no_recup || 0)}`
                    );

                    // Card 4: Total Facturado Bruto & Conciliación
                    setTxt('imp-kpi-bruto', formatCurrencyExact(k.total_facturado_bruto || 0));
                    setTxt('imp-kpi-neto-sub', `Neto c/ NC: ${formatCurrencyExact(k.total_facturado_neto || 0)} (${k.cantidad_nc || 0} NC)`);
                    setTxt('imp-kpi-ocr-pct', `${k.pct_conciliacion_ocr || 0}% (${k.cantidad_con_ocr || 0}/${k.cantidad_comprobantes || 0})`);
                    const bar = document.getElementById('imp-kpi-ocr-bar');
                    if (bar) bar.style.width = `${Math.min(100, Math.max(0, k.pct_conciliacion_ocr || 0))}%`;

                    const elAlBadge = document.getElementById('imp-kpi-alertas-badge');
                    if (elAlBadge) {
                        const nAl = k.cantidad_alertas || 0;
                        const nCrit = k.cantidad_alertas_criticas || 0;
                        elAlBadge.textContent = nAl > 0 ? `${nAl} alerta${nAl === 1 ? '' : 's'}` : 'Sin alertas';
                        if (nCrit > 0) {
                            elAlBadge.style.background = '#fef2f2';
                            elAlBadge.style.color = '#dc2626';
                            elAlBadge.style.border = '1px solid #fecaca';
                        } else if (nAl > 0) {
                            elAlBadge.style.background = '#fffbeb';
                            elAlBadge.style.color = '#b45309';
                            elAlBadge.style.border = '1px solid #fde68a';
                        } else {
                            elAlBadge.style.background = '#ecfdf5';
                            elAlBadge.style.color = '#059669';
                            elAlBadge.style.border = '1px solid #a7f3d0';
                        }
                    }
                }

                function renderImpositivoCharts(data) {
                    if (typeof Chart === 'undefined') return;

                    // 1. Distribución de Carga Fiscal por Alícuota y Tributo
                    const ctx1 = document.getElementById('chart-imp-carga-fiscal');
                    if (ctx1) {
                        if (chartImpCargaFiscal) chartImpCargaFiscal.destroy();
                        const cf = data.carga_fiscal_chart || { labels: [], values: [] };
                        const hasVal = (cf.values || []).some(v => v > 0);
                        chartImpCargaFiscal = new Chart(ctx1, {
                            type: 'doughnut',
                            data: {
                                labels: hasVal ? cf.labels : ['Sin datos'],
                                datasets: [{
                                    data: hasVal ? cf.values : [1],
                                    backgroundColor: hasVal
                                        ? ['#4f46e5', '#2563eb', '#0284c7', '#7c3aed', '#059669', '#f59e0b']
                                        : ['#e2e8f0'],
                                    borderColor: '#ffffff',
                                    borderWidth: 2
                                }]
                            },
                            options: {
                                responsive: true,
                                maintainAspectRatio: false,
                                cutout: '62%',
                                plugins: {
                                    legend: {
                                        position: 'right',
                                        labels: { boxWidth: 11, padding: 10, font: { weight: 'bold', family: "'Albert Sans', sans-serif", size: 11 }, color: '#334155' }
                                    },
                                    tooltip: {
                                        callbacks: {
                                            label: (ctx) => hasVal ? ` ${ctx.label}: ${formatCurrencyExact(ctx.raw)}` : 'Sin datos'
                                        }
                                    }
                                }
                            }
                        });
                    }

                    // 2. Top Proveedores por Crédito Fiscal & Percepciones (Barras Apiladas Horizontales)
                    const ctx2 = document.getElementById('chart-imp-top-proveedores');
                    if (ctx2) {
                        if (chartImpTopProveedores) chartImpTopProveedores.destroy();
                        const top = (data.top_proveedores_fiscal || []).slice(0, 8);
                        const labels = top.length ? top.map(t => truncateText(t.nombre || t.razon_social, 22)) : ['Sin datos'];
                        chartImpTopProveedores = new Chart(ctx2, {
                            type: 'bar',
                            data: {
                                labels,
                                datasets: [
                                    {
                                        label: 'IVA Crédito Fiscal',
                                        data: top.length ? top.map(t => Math.max(0, t.iva || 0)) : [0],
                                        backgroundColor: '#2563eb',
                                        borderRadius: 4
                                    },
                                    {
                                        label: 'Percepciones Recup.',
                                        data: top.length ? top.map(t => Math.max(0, t.percepciones || 0)) : [0],
                                        backgroundColor: '#059669',
                                        borderRadius: 4
                                    },
                                    {
                                        label: 'Otros Pend. Clasificar',
                                        data: top.length ? top.map(t => Math.max(0, t.otros_pendiente || 0)) : [0],
                                        backgroundColor: '#f59e0b',
                                        borderRadius: 4
                                    }
                                ]
                            },
                            options: {
                                indexAxis: 'y',
                                responsive: true,
                                maintainAspectRatio: false,
                                plugins: {
                                    legend: {
                                        position: 'bottom',
                                        labels: { boxWidth: 11, font: { weight: 'bold', family: "'Albert Sans', sans-serif", size: 11 }, color: '#334155' }
                                    },
                                    tooltip: {
                                        callbacks: {
                                            label: (ctx) => ` ${ctx.dataset.label}: ${formatCurrencyExact(ctx.raw)}`
                                        }
                                    }
                                },
                                scales: {
                                    x: {
                                        stacked: true,
                                        ticks: {
                                            callback: (val) => '$ ' + (val >= 1000000 ? (val / 1000000).toFixed(1) + 'M' : (val >= 1000 ? (val / 1000).toFixed(0) + 'k' : val))
                                        },
                                        grid: { color: 'rgba(226, 232, 240, 0.6)' }
                                    },
                                    y: { stacked: true, grid: { display: false } }
                                }
                            }
                        });
                    }
                }

                function sortImpositivoTable(key) {
                    if (impositivoSortKey === key) impositivoSortDesc = !impositivoSortDesc;
                    else {
                        impositivoSortKey = key;
                        impositivoSortDesc = true;
                    }
                    renderImpositivoTable();
                }

                function renderImpositivoTable() {
                    const tbody = document.getElementById('tbl-impositivo-body');
                    const badge = document.getElementById('imp-grid-count-badge');
                    if (!tbody) return;

                    const list = [...(impositivoData?.comprobantes || [])];
                    if (badge) badge.textContent = `${list.length} comprobantes`;

                    if (list.length === 0) {
                        tbody.innerHTML = `<tr><td colspan="9" style="text-align: center; padding: 2.2rem; color: #64748b; font-weight: 600;">No hay comprobantes para los filtros fiscales seleccionados.</td></tr>`;
                        return;
                    }

                    list.sort((a, b) => {
                        let va = a[impositivoSortKey];
                        let vb = b[impositivoSortKey];
                        if (typeof va === 'string') va = va.toLowerCase();
                        if (typeof vb === 'string') vb = vb.toLowerCase();
                        if (va < vb) return impositivoSortDesc ? 1 : -1;
                        if (va > vb) return impositivoSortDesc ? -1 : 1;
                        return 0;
                    });

                    const getEstadoPill = (x) => {
                        if (x.estado_code === 'alerta') {
                            return `<span style="background: #fef2f2; color: #dc2626; border: 1px solid #fecaca; font-size: 0.72rem; font-weight: 800; padding: 2px 8px; border-radius: 999px; white-space: nowrap;"><i class="fa-solid fa-triangle-exclamation"></i> ${escapeHtml(x.estado_badge)}</span>`;
                        }
                        if (x.estado_code === 'ocr') {
                            return `<span style="background: #ecfdf5; color: #047857; border: 1px solid #a7f3d0; font-size: 0.72rem; font-weight: 800; padding: 2px 8px; border-radius: 999px; white-space: nowrap;"><i class="fa-solid fa-circle-check"></i> Conciliado OCR</span>`;
                        }
                        if (x.estado_code === 'manual') {
                            return `<span style="background: #eff6ff; color: #1d4ed8; border: 1px solid #bfdbfe; font-size: 0.72rem; font-weight: 800; padding: 2px 8px; border-radius: 999px; white-space: nowrap;"><i class="fa-solid fa-user-check"></i> Auditado Manual</span>`;
                        }
                        if (x.estado_code === 'regla') {
                            return `<span style="background: #faf5ff; color: #6d28d9; border: 1px solid #e9d5ff; font-size: 0.72rem; font-weight: 800; padding: 2px 8px; border-radius: 999px; white-space: nowrap;"><i class="fa-solid fa-sliders"></i> Regla CUIT</span>`;
                        }
                        return `<span style="background: #f8fafc; color: #475569; border: 1px solid #cbd5e1; font-size: 0.72rem; font-weight: 700; padding: 2px 8px; border-radius: 999px; white-space: nowrap;">Solo ARCA</span>`;
                    };

                    tbody.innerHTML = list.map(x => {
                        const ncRowBg = x.has_critical_alert
                            ? 'background: #fef2f2;'
                            : (x.is_nc ? 'background: rgba(239, 68, 68, 0.035);' : '');
                        const numColor = x.is_nc ? '#dc2626' : '#0f172a';

                        // Mini resumen de alícuotas IVA en la celda
                        const ivaParts = [];
                        if (Math.abs(x.iva_21) > 0.01) ivaParts.push(`21%: ${formatCurrency(x.iva_21)}`);
                        if (Math.abs(x.iva_10_5) > 0.01) ivaParts.push(`10,5%: ${formatCurrency(x.iva_10_5)}`);
                        if (Math.abs(x.iva_27) > 0.01) ivaParts.push(`27%: ${formatCurrency(x.iva_27)}`);
                        if (Math.abs(x.iva_5) > 0.01) ivaParts.push(`5%: ${formatCurrency(x.iva_5)}`);
                        if (Math.abs(x.iva_2_5) > 0.01) ivaParts.push(`2,5%: ${formatCurrency(x.iva_2_5)}`);
                        const ivaSub = ivaParts.length > 0
                            ? `<div style="font-size: 0.68rem; color: #64748b; font-weight: 600;">${ivaParts.join(' · ')}</div>`
                            : (x.is_bc ? `<div style="font-size: 0.68rem; color: #64748b; font-weight: 600;">Comp. ${escapeHtml(x.letra)} (sin créd.)</div>` : '');

                        const netoPrimary = x.is_bc ? x.costo_neto_deducible : x.neto_gravado_total;
                        const noGravEx = (x.neto_no_gravado || 0) + (x.op_exentas || 0);
                        const netoSub = Math.abs(noGravEx) > 0.01
                            ? `<div style="font-size: 0.68rem; color: #64748b; font-weight: 600;">Ex/NG: ${formatCurrency(noGravEx)}</div>`
                            : '';

                        const percepSub = [];
                        if (Math.abs(x.percep_iva) > 0.01) percepSub.push(`IVA ${formatCurrency(x.percep_iva)}`);
                        if (Math.abs(x.percep_iibb) > 0.01) percepSub.push(`IIBB ${formatCurrency(x.percep_iibb)}`);
                        if (Math.abs(x.percep_ganancias) > 0.01) percepSub.push(`Gan ${formatCurrency(x.percep_ganancias)}`);

                        const otrosPendHtml = Math.abs(x.otros_pendiente_clasificar) > 0.05
                            ? `<div style="font-size: 0.68rem; color: #b45309; font-weight: 800;"><i class="fa-solid fa-clock"></i> Pend: ${formatCurrency(x.otros_pendiente_clasificar)}</div>`
                            : '';
                        const impIntHtml = Math.abs(x.imp_internos_no_recup) > 0.01
                            ? `<div style="font-weight: 700; color: #334155;">${formatCurrencyExact(x.imp_internos_no_recup)}</div><div style="font-size: 0.68rem; color: #64748b;">No recup.</div>`
                            : (otrosPendHtml ? '' : `<span style="color: #94a3b8;">-</span>`);

                        const warnDot = x.has_any_alert && !x.has_critical_alert
                            ? `<div style="font-size: 0.67rem; color: #b45309; font-weight: 700; margin-top: 2px;">Clasificar tributos</div>`
                            : '';

                        return `
            <tr class="fiscal-audit-row" style="${ncRowBg}" onclick="openFiscalAuditDrawer(${x.id})" title="Clic para auditar detalle ARCA vs OCR y editar Otros Tributos">
                <td style="font-family: monospace; font-size: 0.8rem; white-space: nowrap;">${escapeHtml(x.fecha_emision || '-')}</td>
                <td style="white-space: nowrap;">
                    <div style="font-weight: 800; font-size: 0.8rem; color: ${x.is_nc ? '#dc2626' : '#0f172a'};">${escapeHtml(x.tipo_label)}</div>
                    <div style="font-family: monospace; font-size: 0.72rem; color: #64748b;">${escapeHtml(x.comprobante_fmt || '-')}</div>
                </td>
                <td>
                    <div style="font-weight: 700; color: #0f172a; font-size: 0.83rem;">${escapeHtml(truncateText(x.display_name, 28))}</div>
                    <div style="font-family: monospace; font-size: 0.72rem; color: #64748b;">CUIT ${escapeHtml(x.cuit || '-')}</div>
                </td>
                <td style="text-align: right; font-weight: 700; color: ${numColor};">
                    ${formatCurrencyExact(netoPrimary)}
                    ${netoSub}
                </td>
                <td style="text-align: right; font-weight: 800; color: ${x.is_nc ? '#dc2626' : '#1d4ed8'};">
                    ${formatCurrencyExact(x.total_iva)}
                    ${ivaSub}
                </td>
                <td style="text-align: right; font-weight: 700; color: ${Math.abs(x.percep_recuperables) > 0.01 ? (x.is_nc ? '#dc2626' : '#047857') : '#94a3b8'};">
                    ${Math.abs(x.percep_recuperables) > 0.01 ? formatCurrencyExact(x.percep_recuperables) : '-'}
                    ${percepSub.length ? `<div style="font-size: 0.67rem; color: #475569; font-weight: 600;">${percepSub.join(' · ')}</div>` : ''}
                </td>
                <td style="text-align: right;">
                    ${impIntHtml}
                    ${otrosPendHtml}
                </td>
                <td style="text-align: right; font-weight: 800; font-size: 0.88rem; color: ${numColor}; white-space: nowrap;">
                    ${formatCurrencyExact(x.imp_total)}
                </td>
                <td style="text-align: center;">
                    ${getEstadoPill(x)}
                    ${warnDot}
                </td>
            </tr>
        `;
                    }).join('');
                }

                // --- Drawer Lateral de Auditoría Fiscal ---
                function openFiscalAuditDrawer(arcaId) {
                    const item = (impositivoData?.comprobantes || []).find(x => x.id === arcaId);
                    if (!item) return;
                    currentDrawerItem = item;

                    document.getElementById('drawer-arca-id').value = item.id;
                    document.getElementById('drawer-fiscal-title').textContent = `${item.tipo_label} · ${item.comprobante_fmt || '#' + item.id}`;
                    document.getElementById('drawer-fiscal-subtitle').textContent = `${item.denominacion_emisor} · CUIT ${item.cuit || '-'} · Fecha ${item.fecha_emision} · CAE ${item.cae || '-'}`;

                    const badge = document.getElementById('drawer-fiscal-badge');
                    if (badge) {
                        badge.textContent = item.estado_badge;
                        badge.style.background = item.has_critical_alert ? '#fef2f2' : (item.has_ocr_match ? '#ecfdf5' : '#eff6ff');
                        badge.style.color = item.has_critical_alert ? '#dc2626' : (item.has_ocr_match ? '#047857' : '#1d4ed8');
                        badge.style.border = `1px solid ${item.has_critical_alert ? '#fecaca' : (item.has_ocr_match ? '#a7f3d0' : '#bfdbfe')}`;
                    }

                    // Alertas y conciliación
                    const elAl = document.getElementById('drawer-fiscal-alerts');
                    if (elAl) {
                        let alHtml = '';
                        if (item.conciliacion_ok) {
                            alHtml += `<div style="background: #ecfdf5; border: 1px solid #a7f3d0; color: #047857; border-radius: 8px; padding: 0.5rem 0.8rem; font-size: 0.78rem; font-weight: 700; margin-bottom: 6px;">
                <i class="fa-solid fa-check-double"></i> Fórmula de conciliación matemática OK (tolerancia ±$0,05).${item.is_nc ? ' Nota de Crédito con signo negativo (-1) aplicado.' : ''}
            </div>`;
                        }
                        (item.alertas || []).forEach(a => {
                            const bg = a.nivel === 'error' ? '#fef2f2' : (a.nivel === 'warning' ? '#fffbeb' : '#eff6ff');
                            const brd = a.nivel === 'error' ? '#fecaca' : (a.nivel === 'warning' ? '#fde68a' : '#bfdbfe');
                            const clr = a.nivel === 'error' ? '#b91c1c' : (a.nivel === 'warning' ? '#b45309' : '#1e40af');
                            alHtml += `<div style="background: ${bg}; border: 1px solid ${brd}; color: ${clr}; border-radius: 8px; padding: 0.5rem 0.8rem; font-size: 0.78rem; font-weight: 700; margin-bottom: 6px;">
                <i class="fa-solid fa-triangle-exclamation"></i> ${escapeHtml(a.mensaje)}
            </div>`;
                        });
                        elAl.innerHTML = alHtml;
                    }

                    // Columna Izquierda: ARCA
                    const rowKv = (lbl, val, bold = false) => `
        <div style="display: flex; justify-content: space-between; padding: 3px 0; border-bottom: 1px dashed #e2e8f0;">
            <span style="color: #475569; font-weight: ${bold ? '800' : '600'};">${lbl}</span>
            <strong style="color: ${val < 0 ? '#dc2626' : '#0f172a'}; font-family: 'JetBrains Mono', monospace;">${formatCurrencyExact(val)}</strong>
        </div>
    `;
                    const elArca = document.getElementById('drawer-arca-details');
                    if (elArca) {
                        let html = '';
                        if (Math.abs(item.neto_grav_21) > 0.01 || Math.abs(item.iva_21) > 0.01) {
                            html += rowKv('Neto Grav. 21%', item.neto_grav_21) + rowKv('IVA 21%', item.iva_21);
                        }
                        if (Math.abs(item.neto_grav_10_5) > 0.01 || Math.abs(item.iva_10_5) > 0.01) {
                            html += rowKv('Neto Grav. 10,5%', item.neto_grav_10_5) + rowKv('IVA 10,5%', item.iva_10_5);
                        }
                        if (Math.abs(item.neto_grav_27) > 0.01 || Math.abs(item.iva_27) > 0.01) {
                            html += rowKv('Neto Grav. 27%', item.neto_grav_27) + rowKv('IVA 27%', item.iva_27);
                        }
                        if (Math.abs(item.neto_grav_5) > 0.01 || Math.abs(item.iva_5) > 0.01) {
                            html += rowKv('Neto Grav. 5%', item.neto_grav_5) + rowKv('IVA 5%', item.iva_5);
                        }
                        if (Math.abs(item.neto_grav_2_5) > 0.01 || Math.abs(item.iva_2_5) > 0.01) {
                            html += rowKv('Neto Grav. 2,5%', item.neto_grav_2_5) + rowKv('IVA 2,5%', item.iva_2_5);
                        }
                        if (Math.abs(item.neto_grav_0) > 0.01) html += rowKv('Neto Grav. 0%', item.neto_grav_0);
                        html += rowKv('Neto Gravado Total', item.neto_gravado_total, true);
                        if (Math.abs(item.neto_no_gravado) > 0.01) html += rowKv('Neto No Gravado', item.neto_no_gravado);
                        if (Math.abs(item.op_exentas) > 0.01) html += rowKv('Op. Exentas', item.op_exentas);
                        html += rowKv('Total IVA Crédito', item.total_iva, true);
                        html += rowKv('Otros Tributos (ARCA)', item.otros_tributos, true);
                        html += rowKv('Importe Total', item.imp_total, true);
                        elArca.innerHTML = html;
                    }

                    // Columna Derecha: OCR
                    const elOcr = document.getElementById('drawer-ocr-details');
                    if (elOcr) {
                        if (item.ocr_info) {
                            const fo = item.ocr_info.fiscal_ocr || {};
                            let html = `
                <div style="font-weight: 700; color: #0f766e; margin-bottom: 6px;">
                    <i class="fa-solid fa-file-check"></i> ${escapeHtml(item.ocr_info.filename || 'Factura procesada')}
                </div>
                <div style="font-size: 0.74rem; color: #475569; margin-bottom: 8px;">
                    Match: <strong>${escapeHtml(item.ocr_info.match_metodo || 'Automático')}</strong> · Total PDF: <strong>${formatCurrencyExact(item.ocr_info.total || 0)}</strong>
                </div>
            `;
                            if (fo && Number(fo.otros_tributos_total || 0) > 0) {
                                html += rowKv('OCR Percep. IVA', fo.percep_iva || 0);
                                html += rowKv(`OCR Percep. IIBB (${fo.percep_iibb_jurisdiccion || 'General'})`, fo.percep_iibb || 0);
                                html += rowKv('OCR Percep. Ganancias', fo.percep_ganancias || 0);
                                html += rowKv('OCR Imp. Internos', fo.imp_internos || 0);
                            } else {
                                html += `<div style="background: #ffffff; border: 1px dashed #5eead4; border-radius: 8px; padding: 0.65rem; font-size: 0.76rem; color: #134e4a; font-weight: 600;">
                    PDF vinculado correctamente. No se detectaron líneas de percepciones en texto nativo (puede tratarse de escaneo imagen o factura sin percepciones). Podés imputar manualmente abajo o crear una regla por CUIT.
                </div>`;
                            }
                            elOcr.innerHTML = html;
                        } else {
                            elOcr.innerHTML = `<div style="background: #ffffff; border: 1px dashed #cbd5e1; border-radius: 8px; padding: 0.85rem; font-size: 0.78rem; color: #475569; font-weight: 600;">
                <i class="fa-solid fa-circle-info" style="color: #64748b;"></i> Comprobante presente <strong>solo en ARCA</strong> (sin PDF procesado en OCR todavía).<br><br>
                Usá el formulario inferior para clasificar <strong>Otros Tributos</strong> manualmente o creá una <strong>Regla por CUIT</strong> reutilizable.
            </div>`;
                        }
                    }

                    // Precargar inputs del editor (valores absolutos positivos)
                    document.getElementById('drawer-otros-target-label').textContent =
                        `Otros Tributos ARCA a clasificar: ${formatCurrencyExact(item.otros_tributos_abs || 0)} · Origen actual: ${(item.otros_origen || 'ninguno').toUpperCase()}`;
                    document.getElementById('drawer-percep-iva').value = Math.abs(item.percep_iva || 0) || '';
                    document.getElementById('drawer-percep-iibb').value = Math.abs(item.percep_iibb || 0) || '';
                    document.getElementById('drawer-iibb-jur').value = item.percep_iibb_jurisdiccion || 'ARBA (Bs. As.)';
                    document.getElementById('drawer-percep-gan').value = Math.abs(item.percep_ganancias || 0) || '';
                    document.getElementById('drawer-imp-internos').value = Math.abs(item.imp_internos_no_recup || 0) || '';
                    document.getElementById('drawer-otros-notas').value = item.otros_notas || '';
                    updateDrawerOtrosBalance();

                    document.getElementById('fiscal-audit-drawer').style.display = 'flex';
                }

                function closeFiscalAuditDrawer() {
                    const d = document.getElementById('fiscal-audit-drawer');
                    if (d) d.style.display = 'none';
                    currentDrawerItem = null;
                }

                function updateDrawerOtrosBalance() {
                    const target = Number(currentDrawerItem?.otros_tributos_abs || 0);
                    const v1 = parseFloat(document.getElementById('drawer-percep-iva')?.value || 0) || 0;
                    const v2 = parseFloat(document.getElementById('drawer-percep-iibb')?.value || 0) || 0;
                    const v3 = parseFloat(document.getElementById('drawer-percep-gan')?.value || 0) || 0;
                    const v4 = parseFloat(document.getElementById('drawer-imp-internos')?.value || 0) || 0;
                    const sum = Math.round((v1 + v2 + v3 + v4) * 100) / 100;
                    const diff = Math.round((target - sum) * 100) / 100;
                    const el = document.getElementById('drawer-otros-balance');
                    if (!el) return;
                    if (Math.abs(diff) <= 0.05) {
                        el.style.background = '#ecfdf5';
                        el.style.borderColor = '#a7f3d0';
                        el.innerHTML = `<span>Imputado: <strong>${formatCurrencyExact(sum)}</strong></span><span style="color: #047857;"><i class="fa-solid fa-check-circle"></i> Cuadra exacto</span>`;
                    } else if (diff > 0.05) {
                        el.style.background = '#fffbeb';
                        el.style.borderColor = '#fde68a';
                        el.innerHTML = `<span>Imputado: <strong>${formatCurrencyExact(sum)}</strong></span><span style="color: #b45309;">Resta clasificar: ${formatCurrencyExact(diff)}</span>`;
                    } else {
                        el.style.background = '#fef2f2';
                        el.style.borderColor = '#fecaca';
                        el.innerHTML = `<span>Imputado: <strong>${formatCurrencyExact(sum)}</strong></span><span style="color: #dc2626;">Excede ARCA por ${formatCurrencyExact(Math.abs(diff))}</span>`;
                    }
                }

                async function handleSaveDrawerOtrosTributos(e) {
                    e.preventDefault();
                    const arcaId = document.getElementById('drawer-arca-id').value;
                    if (!arcaId) return;
                    const payload = {
                        percep_iva: parseFloat(document.getElementById('drawer-percep-iva').value || 0) || 0,
                        percep_iibb: parseFloat(document.getElementById('drawer-percep-iibb').value || 0) || 0,
                        percep_iibb_jurisdiccion: document.getElementById('drawer-iibb-jur').value || 'ARBA (Bs. As.)',
                        percep_ganancias: parseFloat(document.getElementById('drawer-percep-gan').value || 0) || 0,
                        imp_internos_no_recup: parseFloat(document.getElementById('drawer-imp-internos').value || 0) || 0,
                        notas: (document.getElementById('drawer-otros-notas').value || '').trim()
                    };
                    try {
                        const res = await fetch(`/api/impositivo/comprobante/${arcaId}/otros_tributos`, {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify(payload)
                        });
                        const data = await res.json();
                        if (data.success) {
                            showToast(data.message || 'Imputación fiscal guardada', 'success');
                            closeFiscalAuditDrawer();
                            await fetchImpositivoData();
                        } else {
                            showToast(data.message || 'Error guardando imputación', 'error');
                        }
                    } catch (err) {
                        showToast('Error de conexión al guardar imputación', 'error');
                    }
                }

                async function handleResetDrawerOtrosTributos() {
                    const arcaId = document.getElementById('drawer-arca-id').value;
                    if (!arcaId) return;
                    try {
                        const res = await fetch(`/api/impositivo/comprobante/${arcaId}/otros_tributos`, {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ reset: true })
                        });
                        const data = await res.json();
                        if (data.success) {
                            showToast(data.message || 'Imputación manual removida', 'info');
                            closeFiscalAuditDrawer();
                            await fetchImpositivoData();
                        }
                    } catch (err) {
                        showToast('Error limpiando imputación manual', 'error');
                    }
                }

                function openRuleModalForCurrentDrawer() {
                    const item = currentDrawerItem;
                    closeFiscalAuditDrawer();
                    openModalFiscalReglas(item?.cuit_clean || item?.cuit || '', item?.denominacion_emisor || '');
                }

                // --- Modal Reglas Fiscales por CUIT (Nivel 2) ---
                function openModalFiscalReglas(prefillCuit = '', prefillNombre = '') {
                    document.getElementById('regla-cuit').value = prefillCuit || '';
                    document.getElementById('regla-prov-nombre').value = prefillNombre || '';
                    document.getElementById('regla-notas').value = '';
                    fiscalRuleLinesState = [
                        { tipo: 'percep_iibb', modo: 'porcentaje_otros', porcentaje: 100, jurisdiccion: 'ARBA (Bs. As.)' }
                    ];
                    renderFiscalRuleLines();
                    renderFiscalReglasTable();
                    document.getElementById('modal-fiscal-reglas').style.display = 'flex';
                }

                function closeModalFiscalReglas() {
                    const m = document.getElementById('modal-fiscal-reglas');
                    if (m) m.style.display = 'none';
                }

                function addFiscalRuleLine() {
                    fiscalRuleLinesState.push({ tipo: 'percep_iva', modo: 'alicuota_neto', porcentaje: 3, jurisdiccion: 'ARBA (Bs. As.)' });
                    renderFiscalRuleLines();
                }

                function removeFiscalRuleLine(idx) {
                    if (fiscalRuleLinesState.length <= 1) return;
                    fiscalRuleLinesState.splice(idx, 1);
                    renderFiscalRuleLines();
                }

                function onFiscalRuleLineChange(idx, field, val) {
                    if (!fiscalRuleLinesState[idx]) return;
                    fiscalRuleLinesState[idx][field] = field === 'porcentaje' ? (parseFloat(val) || 0) : val;
                    if (field === 'tipo') renderFiscalRuleLines();
                }

                function renderFiscalRuleLines() {
                    const cont = document.getElementById('regla-lines-container');
                    if (!cont) return;
                    const canDel = fiscalRuleLinesState.length > 1;
                    cont.innerHTML = fiscalRuleLinesState.map((rl, idx) => `
        <div style="display: grid; grid-template-columns: 1fr 1fr 85px ${rl.tipo === 'percep_iibb' ? '130px' : ''} ${canDel ? '30px' : ''}; gap: 6px; align-items: center;">
            <select onchange="onFiscalRuleLineChange(${idx}, 'tipo', this.value)" style="padding: 0.42rem; border-radius: 7px; border: 1px solid #cbd5e1; font-weight: 700; font-size: 0.8rem; color: #0f172a; background: #ffffff;">
                <option value="percep_iibb" ${rl.tipo === 'percep_iibb' ? 'selected' : ''}>Percepción IIBB</option>
                <option value="percep_iva" ${rl.tipo === 'percep_iva' ? 'selected' : ''}>Percepción IVA</option>
                <option value="percep_ganancias" ${rl.tipo === 'percep_ganancias' ? 'selected' : ''}>Percepción Ganancias</option>
                <option value="imp_internos_no_recup" ${rl.tipo === 'imp_internos_no_recup' ? 'selected' : ''}>Imp. Internos (Costo)</option>
            </select>
            <select onchange="onFiscalRuleLineChange(${idx}, 'modo', this.value)" style="padding: 0.42rem; border-radius: 7px; border: 1px solid #cbd5e1; font-weight: 600; font-size: 0.8rem; color: #0f172a; background: #ffffff;">
                <option value="porcentaje_otros" ${rl.modo === 'porcentaje_otros' ? 'selected' : ''}>% de Otros Tributos</option>
                <option value="alicuota_neto" ${rl.modo === 'alicuota_neto' ? 'selected' : ''}>% Alícuota s/ Neto</option>
            </select>
            <input type="number" step="0.01" min="0.01" max="100" value="${rl.porcentaje}" oninput="onFiscalRuleLineChange(${idx}, 'porcentaje', this.value)" placeholder="%" style="padding: 0.42rem; border-radius: 7px; border: 1px solid #cbd5e1; font-weight: 700; font-size: 0.82rem; color: #0f172a; text-align: right; box-sizing: border-box;">
            ${rl.tipo === 'percep_iibb' ? `
                <select onchange="onFiscalRuleLineChange(${idx}, 'jurisdiccion', this.value)" style="padding: 0.42rem; border-radius: 7px; border: 1px solid #cbd5e1; font-weight: 600; font-size: 0.78rem; color: #0f172a; background: #ffffff;">
                    <option value="ARBA (Bs. As.)" ${rl.jurisdiccion === 'ARBA (Bs. As.)' ? 'selected' : ''}>ARBA</option>
                    <option value="AGIP (CABA)" ${rl.jurisdiccion === 'AGIP (CABA)' ? 'selected' : ''}>AGIP</option>
                    <option value="Convenio Multilateral" ${rl.jurisdiccion === 'Convenio Multilateral' ? 'selected' : ''}>Conv. Mult.</option>
                    <option value="IIBB General" ${rl.jurisdiccion === 'IIBB General' ? 'selected' : ''}>Otra</option>
                </select>
            ` : ''}
            ${canDel ? `<button type="button" onclick="removeFiscalRuleLine(${idx})" style="background: #fef2f2; color: #dc2626; border: 1px solid #fecaca; border-radius: 7px; height: 30px; cursor: pointer; font-weight: 800;">&times;</button>` : ''}
        </div>
    `).join('');
                }

                function renderFiscalReglasTable() {
                    const tbody = document.getElementById('tbl-fiscal-reglas-body');
                    if (!tbody) return;
                    const reglas = impositivoData?.reglas_cuit || [];
                    if (!reglas.length) {
                        tbody.innerHTML = `<tr><td colspan="4" style="text-align: center; padding: 1.2rem; color: #64748b;">No hay reglas fiscales por CUIT cargadas todavía.</td></tr>`;
                        return;
                    }
                    const labelsTipo = {
                        percep_iva: 'Percep. IVA',
                        percep_iibb: 'Percep. IIBB',
                        percep_ganancias: 'Percep. Ganancias',
                        imp_internos_no_recup: 'Imp. Internos (Costo)'
                    };
                    tbody.innerHTML = reglas.map(r => {
                        const desc = (r.reglas || []).map(x => {
                            const base = x.modo === 'alicuota_neto' ? 's/Neto' : 'de Otros Trib.';
                            const jur = x.jurisdiccion ? ` (${x.jurisdiccion})` : '';
                            return `<span style="display: inline-block; background: #f1f5f9; border: 1px solid #cbd5e1; color: #0f172a; font-size: 0.72rem; font-weight: 700; padding: 2px 6px; border-radius: 5px; margin: 2px;">${labelsTipo[x.tipo] || x.tipo}${jur}: ${x.porcentaje}% ${base}</span>`;
                        }).join('');
                        return `
            <tr>
                <td style="font-family: monospace; font-weight: 700;">${escapeHtml(r.cuit)}</td>
                <td style="font-weight: 700; color: #0f172a;">${escapeHtml(r.proveedor_nombre || '-')}</td>
                <td>${desc}</td>
                <td style="text-align: center;">
                    <button type="button" onclick="deleteFiscalRegla(${r.id})" style="background: #fef2f2; color: #dc2626; border: 1px solid #fecaca; border-radius: 6px; padding: 3px 8px; cursor: pointer;" title="Eliminar regla">
                        <i class="fa-solid fa-trash"></i>
                    </button>
                </td>
            </tr>
        `;
                    }).join('');
                }

                async function handleSaveFiscalRegla(e) {
                    e.preventDefault();
                    const cuit = (document.getElementById('regla-cuit').value || '').trim();
                    const proveedor_nombre = (document.getElementById('regla-prov-nombre').value || '').trim();
                    const notas = (document.getElementById('regla-notas').value || '').trim();
                    try {
                        const res = await fetch('/api/impositivo/reglas_cuit', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ cuit, proveedor_nombre, reglas: fiscalRuleLinesState, notas })
                        });
                        const data = await res.json();
                        if (data.success) {
                            showToast('Regla fiscal guardada y aplicada automáticamente', 'success');
                            await fetchImpositivoData();
                            renderFiscalReglasTable();
                        } else {
                            showToast(data.message || 'Error guardando regla', 'error');
                        }
                    } catch (err) {
                        showToast('Error de conexión al guardar regla CUIT', 'error');
                    }
                }

                async function deleteFiscalRegla(ruleId) {
                    try {
                        const res = await fetch(`/api/impositivo/reglas_cuit/${ruleId}`, { method: 'DELETE' });
                        const data = await res.json();
                        if (data.success) {
                            showToast('Regla eliminada', 'info');
                            await fetchImpositivoData();
                            renderFiscalReglasTable();
                        }
                    } catch (err) {
                        showToast('Error eliminando regla', 'error');
                    }
                }

                // --- Modal Asiento Contable Resumen ---
                function openModalFiscalAsiento() {
                    const as = impositivoData?.asiento_contable;
                    if (!as) {
                        showToast('Primero cargá el Apartado Impositivo', 'info');
                        return;
                    }
                    document.getElementById('asiento-subtitle').textContent = `Período: ${as.periodo} · Sucursal: ${as.sucursal}`;
                    const tbody = document.getElementById('tbl-fiscal-asiento-body');
                    if (tbody) {
                        let html = (as.lineas || []).map(l => `
            <tr>
                <td style="font-family: monospace; font-size: 0.78rem; color: #475569; font-weight: 700;">${escapeHtml(l.codigo)}</td>
                <td style="font-weight: 700; color: #0f172a;">${escapeHtml(l.cuenta)}</td>
                <td style="font-size: 0.78rem; color: #64748b;">${escapeHtml(l.detalle)}</td>
                <td style="text-align: right; font-family: 'JetBrains Mono', monospace; font-weight: 700; color: ${l.debe > 0 ? '#0f172a' : '#94a3b8'};">${l.debe > 0 ? formatCurrencyExact(l.debe) : '-'}</td>
                <td style="text-align: right; font-family: 'JetBrains Mono', monospace; font-weight: 700; color: ${l.haber > 0 ? '#1d4ed8' : '#94a3b8'};">${l.haber > 0 ? formatCurrencyExact(l.haber) : '-'}</td>
            </tr>
        `).join('');
                        html += `
            <tr style="background: #eff6ff; font-weight: 800;">
                <td colspan="3" style="text-align: right; color: #0f172a;">TOTALES ASIENTO</td>
                <td style="text-align: right; font-family: 'JetBrains Mono', monospace; color: #0f172a;">${formatCurrencyExact(as.total_debe)}</td>
                <td style="text-align: right; font-family: 'JetBrains Mono', monospace; color: #1d4ed8;">${formatCurrencyExact(as.total_haber)}</td>
            </tr>
        `;
                        tbody.innerHTML = html;
                    }
                    const badge = document.getElementById('asiento-status-badge');
                    if (badge) {
                        badge.textContent = as.cuadrado ? '✔ ASIENTO CUADRADO (DEBE = HABER)' : `⚠ DIFERENCIA: ${formatCurrencyExact(as.diferencia)}`;
                        badge.style.background = as.cuadrado ? '#ecfdf5' : '#fef2f2';
                        badge.style.color = as.cuadrado ? '#047857' : '#dc2626';
                        badge.style.border = `1px solid ${as.cuadrado ? '#a7f3d0' : '#fecaca'}`;
                    }
                    document.getElementById('modal-fiscal-asiento').style.display = 'flex';
                }

                function closeModalFiscalAsiento() {
                    const m = document.getElementById('modal-fiscal-asiento');
                    if (m) m.style.display = 'none';
                }

                function copyAsientoContable() {
                    const as = impositivoData?.asiento_contable;
                    if (!as) return;
                    const lines = [
                        `ASIENTO RESUMEN COMPRAS — ${as.periodo} (${as.sucursal})`,
                        `Código\tCuenta\tDEBE\tHABER`,
                        ...(as.lineas || []).map(l => `${l.codigo}\t${l.cuenta}\t${l.debe.toFixed(2)}\t${l.haber.toFixed(2)}`),
                        `\tTOTALES\t${as.total_debe.toFixed(2)}\t${as.total_haber.toFixed(2)}`
                    ].join('\n');
                    navigator.clipboard.writeText(lines).then(
                        () => showToast('Asiento contable copiado al portapapeles (listo para pegar en Excel)', 'success'),
                        () => showToast('No se pudo copiar al portapapeles', 'error')
                    );
                }

                // --- Acciones: Subir ARCA (.xlsx/.csv), Cruzar OCR y Exportar DDJJ ---
                function triggerImportArcaImpositivo() {
                    const inp = document.getElementById('input-impositivo-arca');
                    if (inp) {
                        inp.value = '';
                        inp.click();
                    }
                }

                async function handleImportArcaImpositivo(event) {
                    const file = event.target?.files?.[0];
                    if (!file) return;
                    const formData = new FormData();
                    formData.append('file', file);
                    showToast(`Procesando archivo ARCA (${file.name}) y ejecutando cruce OCR...`, 'info');
                    try {
                        const res = await fetch('/api/impositivo/import_arca', { method: 'POST', body: formData });
                        const data = await res.json();
                        if (data.success) {
                            showToast(data.message || 'Archivo ARCA procesado correctamente', 'success');
                            await loadMonths();
                            await fetchAllData();
                            await fetchImpositivoData();
                        } else {
                            showToast(data.message || 'Error importando archivo ARCA', 'error');
                        }
                    } catch (err) {
                        showToast('Error de conexión al subir archivo ARCA', 'error');
                    }
                }

                async function runImpositivoCruzarOcr() {
                    const btn = document.getElementById('btn-imp-cruzar-ocr');
                    if (btn) {
                        btn.disabled = true;
                        btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Cruzando...`;
                    }
                    try {
                        const res = await fetch('/api/impositivo/cruzar_ocr', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ mes: currentMonth || 'all', backfill_csv_local: true, usar_ocr_imagenes: false })
                        });
                        const data = await res.json();
                        if (data.success) {
                            showToast(data.message || 'Cruce OCR y detalle ARCA actualizado', 'success');
                            await fetchImpositivoData();
                        } else {
                            showToast(data.message || 'Error en cruce OCR', 'error');
                        }
                    } catch (err) {
                        showToast('Error de conexión ejecutando cruce OCR', 'error');
                    } finally {
                        if (btn) {
                            btn.disabled = false;
                            btn.innerHTML = `<i class="fa-solid fa-arrows-rotate"></i> Cruzar OCR / CSV`;
                        }
                    }
                }

                function exportarImpositivoExcel() {
                    const tipo = document.getElementById('imp-filter-tipo')?.value || 'all';
                    const estado = document.getElementById('imp-filter-estado')?.value || 'all';
                    const q = (document.getElementById('imp-search-input')?.value || '').trim();
                    const qs = buildPeriodSucursalQuery({ tipo, estado, q });
                    window.location.href = '/api/impositivo/export_excel' + qs;
                }

                // Exponer funciones globales para eventos inline en el HTML
                window.onSucursalChange = onSucursalChange;
                window.onSucursalSelectChange = onSucursalSelectChange;
                window.onAliasFilterCategoryChange = onAliasFilterCategoryChange;
                window.applyCurrentAliasFilter = applyCurrentAliasFilter;
                window.debounceAliasSearch = debounceAliasSearch;
                window.loadMoreAliasRows = loadMoreAliasRows;
                window.showAllAliasRows = showAllAliasRows;
                window.resetAliasFilters = resetAliasFilters;
                window.exportProveedoresExcel = exportProveedoresExcel;
                window.triggerImportProveedoresExcel = triggerImportProveedoresExcel;
                window.handleImportProveedoresFile = handleImportProveedoresFile;
                window.closeImportProveedoresModal = closeImportProveedoresModal;
                window.confirmImportProveedoresExcel = confirmImportProveedoresExcel;
                window.setArcaHealthFilter = setArcaHealthFilter;
                window.showProvHealthTooltip = showProvHealthTooltip;
                window.hideProvHealthTooltip = hideProvHealthTooltip;
                window.showContrafacturaTooltip = showContrafacturaTooltip;
                window.hideContrafacturaTooltip = hideContrafacturaTooltip;
                window.onContrafacturaToggle = onContrafacturaToggle;
                window.filterArcaBySupplierFromHealth = filterArcaBySupplierFromHealth;
                window.openModalPagoNoRegistrado = openModalPagoNoRegistrado;
                window.closeModalPagoNoRegistrado = closeModalPagoNoRegistrado;
                window.handleSavePagoNoRegistrado = handleSavePagoNoRegistrado;
                window.handleDeletePagoNoRegistrado = handleDeletePagoNoRegistrado;
                window.filterPagosNoRegistrados = filterPagosNoRegistrados;
                window.onPnrCategoryChange = onPnrCategoryChange;
                window.onPnrSubcategoryChange = onPnrSubcategoryChange;
                window.onPnrProveedorInput = onPnrProveedorInput;
                window.updateDashboardConsolidado = updateDashboardConsolidado;
                window.applyQuickNcStock = applyQuickNcStock;
                window.addPaymentSplitLine = addPaymentSplitLine;
                window.removePaymentSplitLine = removePaymentSplitLine;
                window.onPaymentSplitMethodChange = onPaymentSplitMethodChange;
                window.onPaymentSplitFechaAcredChange = onPaymentSplitFechaAcredChange;
                window.onSinglePagoMethodChange = onSinglePagoMethodChange;
                window.onPaymentSplitAmountInput = onPaymentSplitAmountInput;
                window.openModalGestionNC = openModalGestionNC;
                window.closeModalGestionNC = closeModalGestionNC;
                window.handleConfirmDescartarNC = handleConfirmDescartarNC;
                window.handleConfirmRestaurarNC = handleConfirmRestaurarNC;
                window.restaurarNcCloud = restaurarNcCloud;
                window.fetchImpositivoData = fetchImpositivoData;
                window.debounceImpositivoSearch = debounceImpositivoSearch;
                window.resetImpositivoFilters = resetImpositivoFilters;
                window.filterImpositivoByEstado = filterImpositivoByEstado;
                window.sortImpositivoTable = sortImpositivoTable;
                window.openFiscalAuditDrawer = openFiscalAuditDrawer;
                window.closeFiscalAuditDrawer = closeFiscalAuditDrawer;
                window.updateDrawerOtrosBalance = updateDrawerOtrosBalance;
                window.handleSaveDrawerOtrosTributos = handleSaveDrawerOtrosTributos;
                window.handleResetDrawerOtrosTributos = handleResetDrawerOtrosTributos;
                window.openRuleModalForCurrentDrawer = openRuleModalForCurrentDrawer;
                window.openModalFiscalReglas = openModalFiscalReglas;
                window.closeModalFiscalReglas = closeModalFiscalReglas;
                window.addFiscalRuleLine = addFiscalRuleLine;
                window.removeFiscalRuleLine = removeFiscalRuleLine;
                window.onFiscalRuleLineChange = onFiscalRuleLineChange;
                window.handleSaveFiscalRegla = handleSaveFiscalRegla;
                window.deleteFiscalRegla = deleteFiscalRegla;
                window.openModalFiscalAsiento = openModalFiscalAsiento;
                window.closeModalFiscalAsiento = closeModalFiscalAsiento;
                window.copyAsientoContable = copyAsientoContable;
                window.triggerImportArcaImpositivo = triggerImportArcaImpositivo;
                window.handleImportArcaImpositivo = handleImportArcaImpositivo;
                window.runImpositivoCruzarOcr = runImpositivoCruzarOcr;
                function openModalFiscalWiki() {
                    const m = document.getElementById('modal-fiscal-wiki');
                    if (m) m.style.display = 'flex';
                }

                function closeModalFiscalWiki() {
                    const m = document.getElementById('modal-fiscal-wiki');
                    if (m) m.style.display = 'none';
                }

                window.openModalFiscalWiki = openModalFiscalWiki;
                window.closeModalFiscalWiki = closeModalFiscalWiki;
                window.exportarImpositivoExcel = exportarImpositivoExcel;
                window.escapeHtml = escapeHtml;
                window.escapeHTML = escapeHtml;

                // Cerrar modales con clic en backdrop o tecla Escape
                document.addEventListener('DOMContentLoaded', () => {
                    const modalPnr = document.getElementById('modal-pago-no-registrado');
                    if (modalPnr) {
                        modalPnr.addEventListener('click', (e) => {
                            if (e.target === modalPnr) closeModalPagoNoRegistrado();
                        });
                    }
                    document.addEventListener('keydown', (e) => {
                        if (e.key === 'Escape') {
                            closeModalFiscalWiki();
                        }
                    });
                });

