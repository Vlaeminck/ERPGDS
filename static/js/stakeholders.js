// Portal de Stakeholders & Pagos a Proveedores (ERP GDS)

let currentMonth = '';
let currentSucursal = 'all';
let arcaData = [];
let aliasMap = {};
let allProveedoresList = [];
let arcaSortKey = 'fecha_emision';
let arcaSortDesc = true;

// Instancias de Chart.js
let chartEvolucion = null;
let chartCategoria = null;
let chartMetodo = null;
let chartTop = null;
let chartRubro = null;

// Categorías y Subcategorías
let categoriesTree = [];
let categoriesFlat = [];

const METODOS_PAGO = [
    { key: 'Efectivo', label: '🟩 Efectivo', bg: '#ecfdf5', color: '#047857', border: '#a7f3d0' },
    { key: 'Galicia', label: '🟧 Galicia', bg: '#fff7ed', color: '#c2410c', border: '#fed7aa' },
    { key: 'Mercado Pago', label: '🟦 Mercado Pago', bg: '#eff6ff', color: '#1d4ed8', border: '#bfdbfe' },
    { key: 'Tarjeta crédito', label: '🟪 Tarjeta crédito', bg: '#faf5ff', color: '#6d28d9', border: '#e9d5ff' }
];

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
    await Promise.all([
        fetchArcaComprasCloud(),
        fetchCuentasPagarCloud(),
        loadPagosNoRegistradosCloud(),
        fetchDashboardStats(),
        loadProveedoresAlias()
    ]);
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

        document.getElementById('kpi-count-facturas').textContent = `${resStats.total_compras || 0} comprobantes emitidos`;

        const pendienteImp = (resStats.total_importe || 0) - (resStats.pagados_total || 0);
        document.getElementById('kpi-total-pendiente').textContent = formatCurrency(pendienteImp > 0 ? pendienteImp : 0);
        document.getElementById('kpi-count-pendientes').textContent = `${resStats.pendientes || 0} facturas por pagar`;

        document.getElementById('kpi-total-pagado').textContent = formatCurrency(resStats.pagados_total || 0);
        document.getElementById('kpi-count-pagados').textContent = `${resStats.pagados || 0} facturas abonadas`;

        const ncCnt = resStats.notas_credito || 0;
        const retroCnt = resStats.retroactivas || 0;
        document.getElementById('kpi-count-nc-retro').textContent = `${ncCnt} NC / ${retroCnt} Retros`;
        const tooltipNc = `Notas de Crédito: ${ncCnt} comprobantes (-${ncStr})\nFacturas Retroactivas: ${retroCnt} comprobantes`;
        const elTooltipNc = document.getElementById('kpi-tooltip-nc-retro');
        if (elTooltipNc) elTooltipNc.setAttribute('title', tooltipNc);
        const elCardNc = document.getElementById('kpi-card-nc-retro');
        if (elCardNc) elCardNc.setAttribute('title', tooltipNc);

        // Actualizar valores de desglose de métodos
        const mObj = resStats.pagos_por_metodo || {};
        document.getElementById('metodo-val-galicia').textContent = formatCurrency(mObj['Galicia'] || 0);
        document.getElementById('metodo-val-mp').textContent = formatCurrency(mObj['Mercado Pago'] || 0);
        document.getElementById('metodo-val-efectivo').textContent = formatCurrency(mObj['Efectivo'] || 0);
        document.getElementById('metodo-val-tarjeta').textContent = formatCurrency(mObj['Tarjeta crédito'] || 0);

        // Actualizar valores de desglose de categorías
        const cObj = resStats.pagos_por_categoria || {};
        const elPin = document.getElementById('cat-val-pinamar');
        const elLel = document.getElementById('cat-val-leloir');
        const elSoc = document.getElementById('cat-val-socios');
        if (elPin) elPin.textContent = formatCurrency(cObj['Pinamar'] || 0);
        if (elLel) elLel.textContent = formatCurrency(cObj['Leloir'] || 0);
        if (elSoc) elSoc.textContent = formatCurrency(cObj['Socios'] || 0);

        renderArcaCloudTable();
    } catch (e) {
        console.error("Error cargando compras ARCA:", e);
    }
}

function checkIsNC(c) {
    if (!c) return false;
    if (c.is_nc) return true;
    const t = String(c.tipo_comprobante || '').trim().toLowerCase();
    const codes = ['3', '8', '13', '15', '53', '03', '08', '003', '008', '013', '053'];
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

function renderArcaCloudTable() {
    const tbody = document.getElementById('tbl-arca-cloud-body');
    if (!tbody) return;

    const filterVal = document.getElementById('arca-cloud-filter') ? document.getElementById('arca-cloud-filter').value : 'all';
    const searchInput = document.getElementById('arca-cloud-search-provider');
    const searchTerm = normalizeSearchText(searchInput ? searchInput.value : '');

    let filtered = [...arcaData];

    if (filterVal === 'recibida') filtered = filtered.filter(c => c.factura_recibida);
    if (filterVal === 'no_recibida') filtered = filtered.filter(c => !c.factura_recibida);
    if (filterVal === 'pendiente') filtered = filtered.filter(c => c.estado !== 'Pagado');
    if (filterVal === 'pagado') filtered = filtered.filter(c => c.estado === 'Pagado');
    if (filterVal === 'nc') filtered = filtered.filter(c => checkIsNC(c));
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
            const cuit = normalizeSearchText(c.numero_documento_emisor);
            const tipoComp = normalizeSearchText(c.tipo_comprobante);
            const nroComp = normalizeSearchText(c.numero_desde || c.comprobante);
            const cat = normalizeSearchText(c.categoria_pago);
            const fecha = normalizeSearchText(c.fecha_emision);
            const imp = normalizeSearchText(c.imp_total);
            const estado = normalizeSearchText(c.estado);

            return raw.includes(searchTerm) ||
                   alias.includes(searchTerm) ||
                   cuit.includes(searchTerm) ||
                   tipoComp.includes(searchTerm) ||
                   nroComp.includes(searchTerm) ||
                   cat.includes(searchTerm) ||
                   fecha.includes(searchTerm) ||
                   imp.includes(searchTerm) ||
                   estado.includes(searchTerm);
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

        const ncTag = esNC ? ` <span class="badge" style="background: rgba(239, 68, 68, 0.15); color: #dc2626; border: 1px solid rgba(239, 68, 68, 0.3); font-weight: 700; font-size: 0.68rem; padding: 2px 5px;"><i class="fa-solid fa-file-invoice-dollar"></i> NC</span>` : '';
        const retroTag = esRetro ? ` <span class="badge" style="background: rgba(245, 158, 11, 0.15); color: #d97706; border: 1px solid rgba(245, 158, 11, 0.3); font-weight: 700; font-size: 0.68rem; padding: 2px 5px;"><i class="fa-solid fa-clock-rotate-left"></i> Retro</span>` : '';

        const recibida = c.factura_recibida
            ? `<span title="Factura física recibida" style="color: #059669; font-size: 1.1rem;"><i class="fa-solid fa-circle-check"></i></span>`
            : `<button class="btn btn-sm" style="font-size: 0.72rem; padding: 2px 7px; background: #f1f5f9; border: 1px solid #cbd5e1; cursor: pointer;" onclick="marcarRecibidaCloud(${c.id})" title="Marcar recibida"><i class="fa-solid fa-qrcode"></i> Recibir</button>`;

        const estadoBadge = c.estado === 'Pagado'
            ? `<span style="color: #059669; font-weight: 700; font-size: 0.8rem;"><i class="fa-solid fa-check"></i> Pagado</span>`
            : `<span style="color: #d97706; font-weight: 600; font-size: 0.8rem;"><i class="fa-solid fa-clock"></i> Pendiente</span>`;

        let accionColContent = '';
        if (c.estado !== 'Pagado') {
            accionColContent = `
                <button class="btn btn-sm" style="background: var(--primary-accent); color: #ffffff; border: none; font-weight: 700; border-radius: 8px; padding: 4px 12px; font-size: 0.8rem; cursor: pointer;" onclick="openModalPagarArca(${c.id}, '${escapeHtml(c.denominacion_emisor || '')}', ${c.imp_total})">
                    <i class="fa-solid fa-dollar-sign"></i> Pagar...
                </button>
            `;
        } else {
            let mObj = METODOS_PAGO.find(m => m.key.toLowerCase() === (c.metodo_pago || '').toLowerCase());
            if (!mObj) {
                if (c.metodo_pago === 'Efectivo' || c.metodo_pago === 'M1') mObj = METODOS_PAGO[0];
                else if (c.metodo_pago === 'Galicia') mObj = METODOS_PAGO[1];
                else if (c.metodo_pago === 'Mercado Pago' || c.metodo_pago === 'M2') mObj = METODOS_PAGO[2];
                else mObj = METODOS_PAGO[3];
            }

            accionColContent = `
                <div style="display: flex; align-items: center; justify-content: center; gap: 6px;">
                    <span class="badge" style="background: ${mObj.bg}; color: ${mObj.color}; border: 1px solid ${mObj.border}; font-weight: 700; font-size: 0.76rem; padding: 3px 8px; border-radius: 6px;">
                        ${escapeHtml(mObj.label)}
                    </span>
                    <button class="btn btn-sm" style="font-size: 0.72rem; padding: 3px 7px; background: #f8fafc; border: 1px solid #cbd5e1; cursor: pointer;" onclick="despagarArcaCloud(${c.id})" title="Deshacer Pago">
                        <i class="fa-solid fa-rotate-left"></i>
                    </button>
                </div>
            `;
        }

        const supplierHtml = formatSupplierCell(c.denominacion_emisor);
        const catBadge = getCategoryBadge(c.categoria_pago);
        const rowBg = esNC ? 'background: rgba(239, 68, 68, 0.04);' : (c.estado === 'Pagado' ? 'background: rgba(5, 150, 105, 0.03);' : '');

        return `
            <tr style="${rowBg}">
                <td style="font-family: monospace; font-size: 0.82rem;">${escapeHtml(c.fecha_emision || '-')}${retroTag}</td>
                <td>${supplierHtml}${ncTag}</td>
                <td style="text-align: right; color: ${esNC ? '#dc2626' : '#d97706'}; font-weight: 600;">${formatCurrency(c.total_iva)}</td>
                <td style="text-align: right; font-weight: 800; font-size: 0.9rem; color: ${esNC ? '#dc2626' : '#0f172a'};">${formatCurrency(c.imp_total)}</td>
                <td style="text-align: center;">${catBadge}</td>
                <td style="text-align: center;">${recibida}</td>
                <td style="text-align: center;">${estadoBadge}</td>
                <td style="text-align: center; white-space: nowrap;">${accionColContent}</td>
            </tr>
        `;
    }).join('');
}

// ==========================================
// MODAL UNIVERSAL DE PAGO (CATEGORÍA OBLIGATORIA)
// ==========================================

function openModalPagarArca(id, denom, total) {
    const comp = (arcaData || []).find(x => x.id === id);
    const suggestedCat = (comp && (comp.proveedor_sucursal === 'Pinamar' || comp.proveedor_sucursal === 'Leloir'))
        ? comp.proveedor_sucursal
        : ((currentSucursal === 'Pinamar' || currentSucursal === 'Leloir') ? currentSucursal : '');
    document.getElementById('modal-pago-type').value = 'arca';
    document.getElementById('modal-pago-id').value = id;
    document.getElementById('modal-pago-title').textContent = 'Registrar Pago de Compra';
    document.getElementById('modal-pago-desc').textContent = `Proveedor: ${denom}`;
    document.getElementById('modal-pago-monto').textContent = `Monto a Pagar: ${formatCurrency(total)}`;
    document.getElementById('modal-pago-categoria').value = suggestedCat;
    document.getElementById('modal-pago-metodo').value = 'Galicia';
    document.getElementById('modal-pago-fecha').value = new Date().toISOString().split('T')[0];
    document.getElementById('modal-pago-general').style.display = 'flex';
}

function openModalPagarMes() {
    const targetMonth = currentMonth && currentMonth !== 'all' ? currentMonth : '';
    if (!targetMonth) {
        showToast('Seleccione un mes específico en la barra superior para pagar el lote completo', 'error');
        return;
    }

    const pendientes = arcaData.filter(c => c.estado !== 'Pagado');
    const totalPendiente = pendientes.reduce((acc, c) => acc + (c.imp_total || 0), 0);

    if (pendientes.length === 0) {
        showToast('No hay compras pendientes para el mes seleccionado', 'info');
        return;
    }

    const sucScope = (currentSucursal === 'Pinamar' || currentSucursal === 'Leloir') ? currentSucursal : '';
    const sucSuffix = sucScope ? ` · ${sucScope}` : '';
    document.getElementById('modal-pago-type').value = 'arca_mes';
    document.getElementById('modal-pago-id').value = targetMonth;
    document.getElementById('modal-pago-title').textContent = `Pagar Mes Completo (${targetMonth}${sucSuffix})`;
    document.getElementById('modal-pago-desc').textContent = `Se marcarán como pagadas ${pendientes.length} facturas pendientes de ${targetMonth}${sucSuffix}`;
    document.getElementById('modal-pago-monto').textContent = `Total del Lote: ${formatCurrency(totalPendiente)}`;
    document.getElementById('modal-pago-categoria').value = sucScope;
    document.getElementById('modal-pago-metodo').value = 'Galicia';
    document.getElementById('modal-pago-fecha').value = new Date().toISOString().split('T')[0];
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
    document.getElementById('modal-pago-general').style.display = 'flex';
}

function closeModalPagoGeneral() {
    document.getElementById('modal-pago-general').style.display = 'none';
}

async function handleConfirmarPagoGeneral(e) {
    e.preventDefault();
    const tipo = document.getElementById('modal-pago-type').value;
    const id = document.getElementById('modal-pago-id').value;
    const categoria = document.getElementById('modal-pago-categoria').value;
    const metodo = document.getElementById('modal-pago-metodo').value;
    const fecha = document.getElementById('modal-pago-fecha').value;
    const btn = document.getElementById('btn-confirmar-pago-gen');

    if (!categoria) {
        showToast('Debe seleccionar obligatoriamente una Categoría para Pago (Pinamar, Leloir o Socios)', 'error');
        document.getElementById('modal-pago-categoria').focus();
        return;
    }

    btn.disabled = true;
    btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Registrando...`;

    try {
        if (tipo === 'arca') {
            const res = await fetch(`/api/arca_compras/${id}/marcar_pago`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ metodo_pago: metodo, categoria_pago: categoria, fecha_pago: fecha })
            });
            const data = await res.json();
            if (data.success) {
                showToast(`Pago registrado (${categoria} - ${metodo})`, 'success');
                closeModalPagoGeneral();
                fetchAllData();
            } else {
                showToast(data.message || 'Error al registrar pago', 'error');
            }
        } else if (tipo === 'arca_mes') {
            const sucScope = (currentSucursal === 'Pinamar' || currentSucursal === 'Leloir') ? currentSucursal : '';
            const res = await fetch('/api/test/marcar_mes_pagado', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ mes: id, metodo_pago: metodo, categoria_pago: categoria, sucursal: sucScope })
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
                body: JSON.stringify({ id: id, medio_pago: metodo, categoria_pago: categoria, fecha_pago: fecha })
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
        await fetch(`/api/arca_compras/${id}/desmarcar_pago`, { method: 'POST' });
        showToast('Pago desmarcado', 'info');
        fetchAllData();
    } catch (e) {
        showToast('Error al desmarcar pago', 'error');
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

        const actionBtn = isPagado
            ? `<span style="color: #64748b; font-size: 0.8rem;">${escapeHtml(r.medio_pago || 'Abonado')}</span>`
            : `<button class="btn btn-sm" style="background: var(--primary-accent); color: #ffffff; border: none; font-weight: 700; border-radius: 6px; padding: 3px 10px; cursor: pointer;" onclick="openModalPagarCuenta(${r.id}, '${escapeHtml(r.proveedor_nombre || '')}', ${r.monto_total})"><i class="fa-solid fa-dollar-sign"></i> Pagar...</button>`;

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

    fetchDashboardStats();
}

function setRubroViewMode(mode) {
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
        if (titleEl) titleEl.textContent = 'Gastos por Rubro Principal';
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
        if (titleEl) titleEl.textContent = 'Gastos por Subcategoría';
    }

    if (dashboardRawData) {
        renderRubroChart(dashboardRawData);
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
                            label: function(context) {
                                return context.dataset.label + ': ' + formatCurrency(context.raw);
                            }
                        }
                    }
                },
                scales: {
                    y: {
                        ticks: {
                            callback: val => '$ ' + (val >= 1000000 ? (val/1000000).toFixed(1) + 'M' : (val >= 1000 ? (val/1000).toFixed(0) + 'k' : val))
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
                            label: function(context) {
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

        chartMetodo = new Chart(ctxMetodo, {
            type: 'doughnut',
            data: {
                labels: metLabels.length ? metLabels : ['Sin Pagos'],
                datasets: [{
                    data: metValues.length ? metValues : [0],
                    backgroundColor: ['#ea580c', '#2563eb', '#059669', '#7c3aed', '#64748b'],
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
                            label: function(context) {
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
                            title: function(items) {
                                const idx = items[0].dataIndex;
                                return topList[idx] ? topList[idx].razon_social : '';
                            },
                            label: function(context) {
                                return 'Importe: ' + formatCurrency(context.raw);
                            }
                        }
                    }
                },
                scales: {
                    x: {
                        ticks: {
                            callback: val => '$ ' + (val >= 1000000 ? (val/1000000).toFixed(1) + 'M' : (val >= 1000 ? (val/1000).toFixed(0) + 'k' : val))
                        },
                        grid: { color: 'rgba(226, 232, 240, 0.6)' }
                    },
                    y: { grid: { display: false } }
                }
            }
        });
    }

    // 5. Gráfico por Rubro / Subcategoría
    renderRubroChart(data);
}

function renderRubroChart(data) {
    const ctxRubro = document.getElementById('chart-rubro');
    if (!ctxRubro || typeof Chart === 'undefined') return;
    if (chartRubro) chartRubro.destroy();

    const isSub = (dashboardRubroViewMode === 'subcategoria');
    const rubroObj = isSub ? (data.gastos_subrubro || {}) : (data.gastos_rubro || {});
    const rubroLabels = Object.keys(rubroObj);
    const rubroValues = Object.values(rubroObj);

    const palette = [
        '#e11d48', '#059669', '#2563eb', '#d97706',
        '#7c3aed', '#0891b2', '#ea580c', '#4b5563',
        '#84cc16', '#ec4899', '#6366f1', '#14b8a6',
        '#f59e0b', '#10b981', '#3b82f6', '#8b5cf6'
    ];

    chartRubro = new Chart(ctxRubro, {
        type: 'doughnut',
        data: {
            labels: rubroLabels.length ? rubroLabels : ['Sin Datos'],
            datasets: [{
                data: rubroValues.length ? rubroValues : [0],
                backgroundColor: palette.slice(0, Math.max(rubroLabels.length, 1)),
                borderWidth: 2,
                borderColor: '#ffffff'
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            onClick: (evt, elements) => {
                if (elements && elements.length > 0) {
                    const idx = elements[0].index;
                    const clickedLabel = rubroLabels[idx];
                    if (!clickedLabel || clickedLabel === 'Sin Datos') return;

                    if (isSub && clickedLabel.includes('>')) {
                        const parts = clickedLabel.split('>').map(s => s.trim());
                        const parentCat = parts[0];
                        const subCat = parts[1];
                        const catSelect = document.getElementById('dash-filter-cat');
                        if (catSelect) {
                            catSelect.value = parentCat;
                            onDashboardCategoryChange();
                            setTimeout(() => {
                                const subSelect = document.getElementById('dash-filter-subcat');
                                if (subSelect) {
                                    subSelect.value = subCat;
                                    fetchDashboardStats();
                                }
                            }, 100);
                        }
                        showToast(`Filtrando por subcategoría: ${clickedLabel}`, 'info');
                    } else {
                        const catSelect = document.getElementById('dash-filter-cat');
                        if (catSelect) {
                            catSelect.value = clickedLabel;
                            onDashboardCategoryChange();
                            showToast(`Filtrando ranking por rubro: ${clickedLabel}`, 'info');
                        }
                    }
                }
            },
            plugins: {
                legend: {
                    position: 'bottom',
                    labels: {
                        font: { weight: 'bold', family: 'Albert Sans' },
                        boxWidth: 14,
                        padding: 12
                    }
                },
                tooltip: {
                    callbacks: {
                        label: function(context) {
                            return context.label + ': ' + formatCurrency(context.raw);
                        }
                    }
                }
            }
        }
    });
}

function renderRankingTable() {
    const tbody = document.getElementById('tbl-ranking-body');
    if (!tbody) return;

    const searchInput = document.getElementById('input-search-ranking');
    const searchTerm = normalizeSearchText(searchInput ? searchInput.value : '');
    const limitVal = document.getElementById('select-ranking-limit')?.value || '25';

    let list = [...currentRankingList];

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

// ==========================================
// TAB 5: GESTIÓN DE ALIAS Y CATEGORÍAS DE PROVEEDORES
// ==========================================

const dirtyAliasIds = new Set();
const supplierSaveQueues = new Map();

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
        allProveedoresList.forEach(p => {
            if (p.alias) aliasMap[p.nombre] = p.alias;
        });
        populateAliasFilterCategories();

        const activeEl = document.activeElement;
        const tbody = document.getElementById('tbl-alias-body');
        const isEditingTable = tbody && activeEl && tbody.contains(activeEl);
        if (!forceRender && (dirtyAliasIds.size > 0 || supplierSaveQueues.size > 0 || isEditingTable)) {
            return;
        }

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
                normalizeSearchText(pSuc || 'sin asignar').includes(term);
            if (!matchText) return false;
        }

        return true;
    });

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
    const seenSubcatNames = new Set();
    const catClean = String(catName || '').trim().toLowerCase();
    const selClean = String(selectedSubcat || '').trim();

    const matchedCat = (categoriesTree || []).find(c => (c.nombre || '').toLowerCase().trim() === catClean);
    if (matchedCat && matchedCat.subcategorias) {
        matchedCat.subcategorias.forEach(s => {
            const sNom = (s.nombre || '').trim();
            const subLower = sNom.toLowerCase();
            if (subLower && !seenSubcatNames.has(subLower)) {
                seenSubcatNames.add(subLower);
                const isSelSub = (subLower === selClean.toLowerCase()) ? 'selected' : '';
                subcatOptions += `<option value="${escapeHtml(sNom)}" ${isSelSub}>${escapeHtml(sNom)}</option>`;
            }
        });
    }
    if (selClean && !seenSubcatNames.has(selClean.toLowerCase())) {
        subcatOptions += `<option value="${escapeHtml(selClean)}" selected>${escapeHtml(selClean)}</option>`;
    }
    return subcatOptions;
}

function renderAliasTable(list) {
    const tbody = document.getElementById('tbl-alias-body');
    if (!tbody) return;

    if (!list || list.length === 0) {
        tbody.innerHTML = `<tr><td colspan="7" style="text-align:center; color: #64748b; padding: 2rem;">No se encontraron proveedores coincidentes con los filtros aplicados.</td></tr>`;
        return;
    }

    tbody.innerHTML = list.map((p, idx) => {
        const pId = Number(p.id || idx);
        const inputId = `alias-input-${pId}`;
        const btnId = `alias-btn-${pId}`;
        const sucSelectId = `suc-select-${pId}`;
        const catSelectId = `cat-select-${pId}`;
        const subcatSelectId = `subcat-select-${pId}`;
        const safeNombre = escapeHtml(p.nombre || '');
        const currentAlias = escapeHtml(p.alias || '');
        const currentSuc = (p.sucursal && String(p.sucursal).trim()) ? String(p.sucursal).trim() : '';
        const currentCat = (p.categoria && String(p.categoria).trim()) ? String(p.categoria).trim() : 'General';
        const currentSubcat = (p.subcategoria && String(p.subcategoria).trim()) ? String(p.subcategoria).trim() : '';

        const sucStyle = getSucursalSelectStyle(currentSuc);

        let catOptions = '';
        const seenCatNames = new Set();
        (categoriesTree || []).forEach(c => {
            const cNom = (c.nombre || '').trim();
            const catLower = cNom.toLowerCase();
            if (catLower && !seenCatNames.has(catLower)) {
                seenCatNames.add(catLower);
                const isSel = (catLower === currentCat.toLowerCase()) ? 'selected' : '';
                catOptions += `<option value="${escapeHtml(cNom)}" ${isSel}>${escapeHtml(cNom)}</option>`;
            }
        });
        if (!seenCatNames.has('general')) {
            const isSelGen = (currentCat.toLowerCase() === 'general') ? 'selected' : '';
            catOptions += `<option value="General" ${isSelGen}>General</option>`;
            seenCatNames.add('general');
        }
        if (currentCat && !seenCatNames.has(currentCat.toLowerCase())) {
            catOptions += `<option value="${escapeHtml(currentCat)}" selected>${escapeHtml(currentCat)}</option>`;
        }

        const subcatOptions = buildSubcategoryOptionsHtml(currentCat, currentSubcat);
        const isCategorized = currentCat.toLowerCase() !== 'general';
        const catSelectBorder = isCategorized ? '#93c5fd' : '#cbd5e1';
        const catSelectBg = isCategorized ? '#f8fbff' : '#ffffff';

        return `
            <tr data-prov-id="${pId}">
                <td style="font-weight: 700; color: #0f172a;" title="${safeNombre}">${truncateText(p.nombre || '', 32)}</td>
                <td>
                    <select id="${sucSelectId}" class="form-control" style="font-size: 0.82rem; font-weight: 700; color: ${sucStyle.color}; background: ${sucStyle.bg}; padding: 0.25rem 0.5rem; border-radius: 6px; border: 1px solid ${sucStyle.border}; width: 100%; min-width: 125px;" onchange="onSucursalSelectChange(${pId})">
                        <option value="" ${!currentSuc ? 'selected' : ''}>-- Sin asignar --</option>
                        <option value="Pinamar" ${currentSuc === 'Pinamar' ? 'selected' : ''}>🏖️ Pinamar</option>
                        <option value="Leloir" ${currentSuc === 'Leloir' ? 'selected' : ''}>🌳 Leloir</option>
                    </select>
                </td>
                <td style="font-family: monospace; color: #64748b; font-size: 0.82rem; white-space: nowrap;">${escapeHtml(p.cuit || '-')}</td>
                <td>
                    <select id="${catSelectId}" class="form-control" style="font-size: 0.82rem; font-weight: 700; color: #0f172a; background: ${catSelectBg}; padding: 0.25rem 0.5rem; border-radius: 6px; border: 1px solid ${catSelectBorder}; width: 100%; min-width: 130px;" onchange="onCategorySelectChange(${pId})">
                        ${catOptions}
                    </select>
                </td>
                <td>
                    <select id="${subcatSelectId}" class="form-control" style="font-size: 0.82rem; font-weight: 600; color: #0f172a; padding: 0.25rem 0.5rem; border-radius: 6px; border: 1px solid #cbd5e1; width: 100%; min-width: 120px;" onchange="onSubcategorySelectChange(${pId})">
                        ${subcatOptions}
                    </select>
                </td>
                <td>
                    <input type="text" id="${inputId}" class="form-control" placeholder="Ej: PEPE CONGELADOS" value="${currentAlias}" style="width: 100%; padding: 0.35rem 0.6rem; font-size: 0.85rem; font-weight: 700; color: #0f172a; border-radius: 6px; border: 1px solid #cbd5e1;" oninput="markAliasRowDirty(${pId})" onkeydown="if(event.key==='Enter'){ event.preventDefault(); saveProveedorAlias(${pId}); }">
                </td>
                <td style="text-align: center;">
                    <button id="${btnId}" class="btn btn-sm" style="background: var(--primary-accent); color: #ffffff; border: none; font-weight: 700; border-radius: 6px; padding: 5px 12px; cursor: pointer;" onclick="saveProveedorAlias(${pId})">
                        <i class="fa-solid fa-floppy-disk"></i> Guardar
                    </button>
                </td>
            </tr>
        `;
    }).join('');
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

    saveProveedorAlias(pId, { autoSave: true, categoryExplicitChange: true });
}

function onSubcategorySelectChange(provId) {
    const pId = Number(provId);
    saveProveedorAlias(pId, { autoSave: true, categoryExplicitChange: false });
}

function saveProveedorAlias(provIdOrName, optionsOrInputId = {}) {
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

    const runSave = prevQueue.catch(() => {}).then(() => _executeSaveProveedorAlias(pId, opts));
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

    const newAlias = input ? input.value.trim() : (provObj.alias || '');
    const selectedSuc = sucSelect ? sucSelect.value.trim() : (provObj.sucursal || '');
    const selectedCat = catSelect ? (catSelect.value.trim() || 'General') : (provObj.categoria || 'General');
    const selectedSubcat = subcatSelect ? subcatSelect.value.trim() : (provObj.subcategoria || '');
    const prevCat = (provObj.categoria || 'General').trim();
    const prevSuc = (provObj.sucursal || '').trim();

    const allowResetCategoria = Boolean(
        selectedCat.toLowerCase() === 'general' &&
        !selectedSubcat &&
        (opts.categoryExplicitChange || !opts.autoSave) &&
        prevCat.toLowerCase() !== 'general'
    );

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
                allow_reset_categoria: allowResetCategoria,
                allow_reset_sucursal: allowResetSucursal
            })
        });
        const data = await res.json();
        if (data.success) {
            const saved = data.proveedor || {
                alias: newAlias,
                categoria: selectedCat,
                subcategoria: selectedSubcat,
                sucursal: selectedSuc
            };
            dirtyAliasIds.delete(pId);
            aliasMap[provObj.nombre] = saved.alias || '';
            provObj.alias = saved.alias || '';
            provObj.categoria = saved.categoria || 'General';
            provObj.subcategoria = saved.subcategoria || '';
            provObj.sucursal = saved.sucursal || '';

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

            if (opts.sucursalExplicitChange) {
                showToast(provObj.sucursal ? `Sucursal guardada: ${provObj.sucursal}` : `Sucursal quitada (Sin asignar)`, 'success');
            } else if (opts.autoSave) {
                showToast(`Rubro guardado: ${provObj.categoria}${provObj.subcategoria ? ' > ' + provObj.subcategoria : ''}`, 'success');
            } else {
                showToast(`Datos guardados para ${provObj.nombre}`, 'success');
            }

            if (opts.sucursalExplicitChange || (currentSucursal && currentSucursal !== 'all')) {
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
    if (tabId === 'tab-metodos') document.getElementById('btn-tab-metodos').classList.add('active');
    if (tabId === 'tab-dashboard') {
        document.getElementById('btn-tab-dashboard').classList.add('active');
        fetchDashboardStats();
    }
    if (tabId === 'tab-alias') {
        document.getElementById('btn-tab-alias').classList.add('active');
        loadProveedoresAlias();
    }
}

async function triggerManualSync(silent = false) {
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
        const res = await fetch('/api/firebase/sync_now', { method: 'POST' });
        const data = await res.json();
        await fetchAllData();
        if (!silent) {
            showToast('Información sincronizada y actualizada al instante', 'success');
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
    } catch (e) {}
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

function onPnrProveedorInput(val) {
    if (!val || !val.trim()) return;
    const clean = val.trim().toLowerCase();
    const match = (allProveedoresList || []).find(p =>
        (p.nombre && p.nombre.toLowerCase().trim() === clean) ||
        (p.alias && p.alias.toLowerCase().trim() === clean)
    );
    if (match && match.sucursal) {
        const sucSelect = document.getElementById('pnr-sucursal');
        if (sucSelect && !sucSelect.value) {
            sucSelect.value = match.sucursal;
        }
    }
}

function populatePnrProveedoresDatalist() {
    const datalist = document.getElementById('list-pnr-proveedores');
    if (!datalist) return;

    const namesSet = new Set();
    (allProveedoresList || []).forEach(p => {
        if (p.nombre && String(p.nombre).trim()) namesSet.add(String(p.nombre).trim());
        if (p.alias && String(p.alias).trim()) namesSet.add(String(p.alias).trim());
    });
    Object.values(aliasMap || {}).forEach(al => {
        if (al && String(al).trim()) namesSet.add(String(al).trim());
    });
    (arcaData || []).forEach(c => {
        if (c.denominacion_emisor && String(c.denominacion_emisor).trim()) {
            namesSet.add(String(c.denominacion_emisor).trim());
        }
    });
    (pagosNoRegistradosData || []).forEach(p => {
        if (p.proveedor && String(p.proveedor).trim()) {
            namesSet.add(String(p.proveedor).trim());
        }
    });

    datalist.innerHTML = Array.from(namesSet)
        .sort((a, b) => a.localeCompare(b))
        .map(n => `<option value="${escapeHtml(n)}">`)
        .join('');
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
        const suc = normalizeSearchText(p.sucursal_efectiva || p.sucursal || '');
        const fec = normalizeSearchText(p.fecha || '');
        return prov.includes(term) || mot.includes(term) || suc.includes(term) || fec.includes(term);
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
        const sucVal = p.sucursal_efectiva || p.sucursal || '';
        const sucBadge = sucVal ? `<div style="margin-top: 3px;">${getCategoryBadge(sucVal)}</div>` : '';
        return `
        <tr style="border-bottom: 1px solid #f1f5f9; transition: background 0.15s ease;">
            <td style="padding: 0.75rem 1rem; font-weight: 600; color: #334155; font-size: 0.85rem; white-space: nowrap;">
                <i class="fa-solid fa-calendar-day" style="color: #94a3b8; font-size: 0.75rem; margin-right: 4px;"></i> ${escapeHtml(p.fecha || '-')}
            </td>
            <td style="padding: 0.75rem 1rem; font-weight: 700; color: #0f172a; font-size: 0.88rem;">
                <div>${escapeHtml(p.proveedor || '-')}</div>
                ${sucBadge}
            </td>
            <td style="padding: 0.75rem 1rem; font-size: 0.84rem; color: #64748b; font-weight: 500;">
                ${p.motivo ? escapeHtml(p.motivo) : '<em style="color: #94a3b8;">Sin motivo detallado</em>'}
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
        if (elMotivo) elMotivo.value = item.motivo || '';
    } else {
        if (title) title.innerHTML = `<i class="fa-solid fa-hand-holding-dollar" style="color: #2563eb;"></i> Nuevo Pago No Registrado`;
        form.reset();
        const elId = document.getElementById('pnr-id');
        const elFecha = document.getElementById('pnr-fecha');
        const elSuc = document.getElementById('pnr-sucursal');
        if (elId) elId.value = '';
        if (elFecha) elFecha.value = todayLocal;
        if (elSuc) elSuc.value = (currentSucursal === 'Pinamar' || currentSucursal === 'Leloir') ? currentSucursal : '';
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
    const sucursal = document.getElementById('pnr-sucursal')?.value?.trim() || '';
    const motivo = document.getElementById('pnr-motivo').value.trim();

    if (!proveedor) {
        showToast('El nombre del proveedor es obligatorio', 'error');
        return;
    }
    if (isNaN(monto) || monto <= 0) {
        showToast('Ingrese un monto válido mayor a 0', 'error');
        return;
    }

    const payload = { fecha, proveedor, monto, motivo, sucursal };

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

// Exponer funciones globales para eventos inline en el HTML
window.onSucursalChange = onSucursalChange;
window.onSucursalSelectChange = onSucursalSelectChange;
window.onAliasFilterCategoryChange = onAliasFilterCategoryChange;
window.applyCurrentAliasFilter = applyCurrentAliasFilter;
window.resetAliasFilters = resetAliasFilters;
window.onPnrProveedorInput = onPnrProveedorInput;
window.openModalPagoNoRegistrado = openModalPagoNoRegistrado;
window.closeModalPagoNoRegistrado = closeModalPagoNoRegistrado;
window.handleSavePagoNoRegistrado = handleSavePagoNoRegistrado;
window.handleDeletePagoNoRegistrado = handleDeletePagoNoRegistrado;
window.filterPagosNoRegistrados = filterPagosNoRegistrados;
window.escapeHtml = escapeHtml;
window.escapeHTML = escapeHtml;

// Cerrar modal al hacer clic en el backdrop oscuro
document.addEventListener('DOMContentLoaded', () => {
    const modalPnr = document.getElementById('modal-pago-no-registrado');
    if (modalPnr) {
        modalPnr.addEventListener('click', (e) => {
            if (e.target === modalPnr) closeModalPagoNoRegistrado();
        });
    }
});

