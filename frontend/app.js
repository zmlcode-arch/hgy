(() => {
  'use strict';

  const API_BASE = 'http://127.0.0.1:8000';
  const modes = {
    generate: { title: '智能报价', description: '上传图纸或清单，系统将自动辅助生成 BOM 与报价结果。', taskType: 'generate_bom', prompt: '拖放图纸或清单至此处' },
    config: { title: '知识库配置', description: '上传价格字典、历史报价或图纸资料，持续更新项目知识库。', taskType: 'update_knowledge', prompt: '拖放知识库资料至此处' },
    consistency: { title: '一致性检验', description: '同时上传图纸、清单及配置说明，自动核验工程资料间的差异。', taskType: 'consistency_check', prompt: '拖放需要核验的多源文件至此处' },
    change_impact: { title: '变更影响', description: '上传新旧版本的图纸或清单，生成变更影响评估。', taskType: 'change_impact', prompt: '拖放新旧版本资料至此处' },
    interactive_crop: { title: '交互式图纸提取', description: '上传一份 PDF 或 DWG 图纸，框选需重点解析的柜体或回路区域。', prompt: '拖放一份 PDF 或 DWG 图纸至此处' }
  };
  const state = { mode: 'generate', result: null, cropper: null, editing: false };
  const $ = (selector) => document.querySelector(selector);
  const $$ = (selector) => [...document.querySelectorAll(selector)];

  function init() {
    bindEvents();
    history.replaceState({ view: 'home' }, '', `${location.pathname}${location.search}`);
    window.addEventListener('popstate', handleHistoryNavigation);
    if (window.lucide) window.lucide.createIcons();
  }

  function bindEvents() {
    $$('[data-mode]').forEach((element) => {
      element.addEventListener('click', () => openWorkspace(element.dataset.mode));
      element.addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') openWorkspace(element.dataset.mode); });
    });
    $$('[data-action="go-home"]').forEach((element) => element.addEventListener('click', goHome));
    $$('[data-dialog]').forEach((element) => element.addEventListener('click', () => showDialog(element.dataset.dialog)));
    $('[data-action="close-dialog"]').addEventListener('click', () => $('#info-dialog').close());
    $('#select-files').addEventListener('click', () => $('#file-input').click());
    $('#file-input').addEventListener('change', (event) => processFiles(event.target.files));
    $('#clear-files').addEventListener('click', clearCache);
    $('#drop-area').addEventListener('click', () => $('#file-input').click());
    $('#drop-area').addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') $('#file-input').click(); });
    ['dragenter', 'dragover'].forEach((name) => $('#drop-area').addEventListener(name, (event) => { event.preventDefault(); $('#drop-area').classList.add('drag-active'); }));
    ['dragleave', 'drop'].forEach((name) => $('#drop-area').addEventListener(name, (event) => { event.preventDefault(); $('#drop-area').classList.remove('drag-active'); }));
    $('#drop-area').addEventListener('drop', (event) => processFiles(event.dataTransfer.files));
    $('#submit-crop').addEventListener('click', submitCrop);
    $('#continue-upload').addEventListener('click', resetUpload);
    $('#export-excel').addEventListener('click', exportExcel);
    $('#export-report').addEventListener('click', exportReport);
    $('#edit-bom').addEventListener('click', toggleBomEdit);
    $('#push-rag').addEventListener('click', pushToRag);
  }

  function openWorkspace(mode, fromHistory = false) {
    state.mode = mode;
    const detail = modes[mode];
    if (!fromHistory) history.pushState({ view: 'workspace', mode }, '', `#workspace-${mode}`);
    $('#home-view').classList.add('hidden');
    $('#workspace-view').classList.remove('hidden');
    $('#page-title').textContent = detail.title;
    $('#page-desc').textContent = detail.description;
    $('#upload-prompt').textContent = detail.prompt;
    $('#knowledge-type-selector').classList.toggle('hidden', mode !== 'config');
    $('#export-report').classList.toggle('hidden', !['consistency', 'change_impact'].includes(mode));
    $('#file-input').accept = mode === 'interactive_crop' ? '.pdf,.dwg,application/pdf' : '.dwg,.pdf,.doc,.docx,.xls,.xlsx,application/pdf';
    $('#file-input').multiple = mode !== 'interactive_crop';
    resetUpload();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function goHome(event) {
    if (event) event.preventDefault();
    if (history.state?.view === 'workspace') {
      history.back();
      return;
    }
    showHome();
  }

  function handleHistoryNavigation(event) {
    if (event.state?.view === 'workspace' && modes[event.state.mode]) {
      openWorkspace(event.state.mode, true);
      return;
    }
    showHome();
  }

  function showHome() {
    destroyCropper();
    $('#workspace-view').classList.add('hidden');
    $('#home-view').classList.remove('hidden');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function showDialog(title) {
    $('#dialog-title').textContent = title;
    $('#dialog-content').innerHTML = title === '联系我们'
      ? '<div class="contact-list"><p>电话：18000126802</p><p>邮箱：1580074518@qq.com</p></div>'
      : '';
    $('#info-dialog').showModal();
  }

  function resetUpload() {
    state.result = null;
    state.editing = false;
    $('#file-input').value = '';
    $('#upload-zone').classList.remove('hidden');
    $('#workspace-zone').classList.add('hidden');
    $('#crop-zone').classList.add('hidden');
    $('#summary-dashboard-container').classList.add('hidden');
    $('#result-list').innerHTML = '';
    $('#server-response').textContent = '';
    $('#edit-bom').classList.add('hidden');
    $('#push-rag').classList.add('hidden');
    destroyCropper();
  }

  async function clearCache() {
    const button = $('#clear-files');
    const original = button.textContent;
    button.disabled = true; button.textContent = '正在清空...';
    try {
      const response = await fetch(`${API_BASE}/api/v1/clear_cache`, { method: 'POST' });
      if (!response.ok) throw new Error('清空请求失败');
      $('#file-input').value = '';
      alert('缓存文件已清空。');
    } catch (error) {
      alert('无法连接后端清空缓存，请确认后端服务已启动。');
    } finally { button.disabled = false; button.textContent = original; }
  }

  async function processFiles(files) {
    if (!files?.length) return;
    if (state.mode === 'interactive_crop') return prepareCrop(files);
    $('#upload-zone').classList.add('hidden');
    $('#workspace-zone').classList.remove('hidden');
    setStatus('正在提交任务并等待 Agent 解析...');
    const formData = new FormData();
    [...files].forEach((file) => formData.append('files', file));
    formData.append('task_type', modes[state.mode].taskType);
    formData.append('knowledge_type', $('input[name="k_type"]:checked').value);
    try {
      const response = await fetch(`${API_BASE}/api/v1/agent_task`, { method: 'POST', body: formData });
      const payload = await readJson(response);
      if (!response.ok || payload.status !== 'success') throw new Error(payload.detail || payload.message || '任务处理失败');
      const result = payload.data?.[0]?.agent_response?.data ?? payload.data?.[0]?.agent_response ?? payload.data;
      renderResults(result);
    } catch (error) { setStatus(`任务执行失败：${error.message}`); }
  }

  async function prepareCrop(files) {
    if (files.length !== 1 || !/\.(pdf|dwg)$/i.test(files[0].name)) { alert('交互式图纸提取仅支持上传单个 PDF 或 DWG 文件。'); return; }
    $('#upload-zone').classList.add('hidden');
    $('#workspace-zone').classList.remove('hidden');
    setStatus('正在将图纸转换为可交互预览...');
    const formData = new FormData(); formData.append('file', files[0]);
    try {
      const response = await fetch(`${API_BASE}/api/v1/prepare_pdf_preview`, { method: 'POST', body: formData });
      const payload = await readJson(response);
      if (!response.ok || payload.status !== 'success' || !payload.image_urls?.length) throw new Error(payload.detail || '未生成预览图像');
      initCropper(payload.image_urls[0]);
      setStatus('图纸预览已生成，请框选目标区域。');
    } catch (error) { setStatus(`图纸转换失败：${error.message}`); }
  }

  function initCropper(imageUrl) {
    const image = $('#image-to-crop');
    $('#crop-zone').classList.remove('hidden');
    image.onload = () => { destroyCropper(); state.cropper = new Cropper(image, { viewMode: 1, dragMode: 'crop', autoCropArea: .45, guides: true, center: true, background: false, responsive: true }); };
    image.src = `${API_BASE}${imageUrl}`;
  }

  function destroyCropper() { if (state.cropper) { state.cropper.destroy(); state.cropper = null; } }

  function submitCrop() {
    if (!state.cropper) return;
    $('#crop-zone').classList.add('hidden'); setStatus('正在分析选定区域...');
    state.cropper.getCroppedCanvas({ width: 1500, imageSmoothingEnabled: true, imageSmoothingQuality: 'high' }).toBlob(async (blob) => {
      const formData = new FormData(); formData.append('file', blob, 'cropped_area.png');
      try {
        const response = await fetch(`${API_BASE}/api/v1/agent_task_crop`, { method: 'POST', body: formData });
        const payload = await readJson(response);
        if (!response.ok || payload.status !== 'success') throw new Error(payload.detail || '区域解析失败');
        renderResults(payload.data?.[0]?.agent_response?.data ?? payload.data);
      } catch (error) { setStatus(`区域解析失败：${error.message}`); }
    }, 'image/png');
  }

  function renderResults(data) {
    state.result = data || {};
    setStatus('任务已完成。');
    $('#server-response').textContent = JSON.stringify(state.result, null, 2);
    const list = $('#result-list'); list.innerHTML = '';
    const generated = state.result.generated_bom;
    if (generated) {
      $('#edit-bom').classList.remove('hidden'); $('#push-rag').classList.remove('hidden');
      renderSummary(generated);
      renderBom(generated.bom_data ?? generated, list);
    } else if (state.result.inserted_items !== undefined) {
      list.innerHTML = `<div class="report-card"><strong>知识库更新完成</strong><br>已录入 ${escapeHtml(state.result.inserted_items)} 个器件或知识条目。</div>`;
    } else if (state.result.report) {
      renderReport(state.result.report, list);
    } else {
      list.innerHTML = '<div class="report-card">后端已返回结果，请在左侧解析详情中查看原始数据。</div>';
    }
  }

  function renderSummary(generated) {
    const panel = $('#summary-dashboard-container');
    const quality = $('#quality-report-text'); const risk = $('#risk-assessment-text');
    quality.textContent = generated.quality_report ? `数据质量简报：${generated.quality_report}` : '';
    risk.textContent = generated.risk_assessment ? `风险等级评估：${formatRisk(generated.risk_assessment)}` : '';
    quality.classList.toggle('hidden', !generated.quality_report); risk.classList.toggle('hidden', !generated.risk_assessment);
    panel.classList.toggle('hidden', !generated.quality_report && !generated.risk_assessment);
  }

  function formatRisk(risk) {
    if (typeof risk === 'string') return risk;
    // 建立中英文评级映射字典
    const levelMap = { 'high': '高', 'medium': '中', 'low': '低' };

    return Object.values(risk).map((item) => {
      // 提取 level 字段并生成前缀标签，例如 "[高风险] "
      const levelTag = item?.level ? `[${levelMap[item.level] || item.level}风险] ` : '';
      const desc = item?.desc || item?.description || JSON.stringify(item);

      return `${levelTag}${desc}`;
    }).join('；');
  }

  function renderBom(bom, container) {
    if (Array.isArray(bom)) { container.append(...bom.map(makeBomItem)); return; }
    if (bom && typeof bom === 'object') {
      Object.entries(bom).forEach(([cabinet, items]) => {
        const card = document.createElement('div'); card.className = 'result-card';
        card.innerHTML = `<h4>${escapeHtml(cabinet)}</h4>`;
        if (Array.isArray(items)) items.forEach((item) => card.appendChild(makeBomItem(item))); else card.appendChild(makeBomItem(items));
        container.appendChild(card);
      });
      return;
    }
    container.innerHTML = '<div class="report-card">未识别到可展示的 BOM 条目。</div>';
  }

  function makeBomItem(item) {
    const row = document.createElement('div'); row.className = 'bom-item';
    const name = item?.名称 ?? item?.name ?? item?.物料名称 ?? '未命名器件';
    const model = item?.型号 ?? item?.model ?? item?.specification ?? '-';
    const quantity = item?.数量 ?? item?.quantity ?? item?.qty ?? 0;
    const price = item?.总价 ?? item?.单价 ?? item?.price ?? '';
    row.innerHTML = `<span><strong>${escapeHtml(name)}</strong><br>${escapeHtml(model)}</span><span>数量：${escapeHtml(quantity)}${price !== '' ? `<br>价格：${escapeHtml(price)}` : ''}</span>`;
    return row;
  }

  function renderReport(report, container) {
    const changes = state.mode === 'change_impact' ? report.changes : report.discrepancies;
    container.innerHTML = `<div class="report-card"><strong>总体评价：</strong>${escapeHtml(report.summary || '暂无')}<br><strong>最终结论：</strong>${escapeHtml(report.conclusion || '暂无')}</div>`;
    if (!changes?.length) { container.innerHTML += '<div class="report-card">未发现需要重点关注的差异。</div>'; return; }
    changes.forEach((item) => { container.innerHTML += `<div class="report-card"><strong>${escapeHtml(item.type || '分析项')} ${escapeHtml(item.item || '')}</strong><br>${escapeHtml(item.description || '')}${item.impact ? `<br><strong>影响评估：</strong>${escapeHtml(item.impact)}` : ''}${item.suggestion ? `<br><strong>修复建议：</strong>${escapeHtml(item.suggestion)}` : ''}</div>`; });
  }

  function toggleBomEdit() {
    state.editing = !state.editing;
    $$('#result-list strong, #result-list .bom-item span').forEach((node) => { node.contentEditable = String(state.editing); });
    $('#edit-bom').textContent = state.editing ? '完成编辑' : '编辑 BOM';
  }

  async function pushToRag() {
    const bom = state.result?.generated_bom;
    if (!bom) { alert('当前没有可写入知识库的 BOM 数据。'); return; }
    const button = $('#push-rag'); const original = button.textContent; button.disabled = true; button.textContent = '正在写入...';
    try { const response = await fetch(`${API_BASE}/api/v1/push_to_rag`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(bom) }); const payload = await readJson(response); if (!response.ok || payload.status !== 'success') throw new Error(payload.detail || '写入失败'); alert(payload.message || '已写入知识库。'); } catch (error) { alert(`写入知识库失败：${error.message}`); } finally { button.disabled = false; button.textContent = original; }
  }

  // --- 新增：导出 Excel (CSV 格式) 功能 ---
  function exportExcel() {
    const data = getEditedBomData();
    if (data.length <= 1) { // 只有表头，没有数据
      alert('当前没有可导出的结果。');
      return;
    }

    // 使用 \uFEFF 添加 BOM 头，确保 Excel 打开时不会乱码
    const csvContent = "\uFEFF" + data.map(row => {
      // 处理内容中的逗号和双引号，确保 CSV 格式正确
      return row.map(cell => `"${String(cell).replace(/"/g, '""')}"`).join(",");
    }).join("\n");

    download(csvContent, `${modes[state.mode].title}_结果.csv`, 'text/csv;charset=utf-8');
  }

  // --- 新增：从页面 DOM 实时提取修改后的数据 ---
  function getEditedBomData() {
    const rows = [];
    // 添加 Excel 表头
    rows.push(['柜体/归属', '名称', '型号', '数量', '价格']);

    const list = $('#result-list');
    const cards = list.querySelectorAll('.result-card');

    if (cards.length > 0) {
      // 存在分类柜体的情况
      cards.forEach(card => {
        const cabinetName = card.querySelector('h4')?.textContent || '未命名柜体';
        const items = card.querySelectorAll('.bom-item');
        items.forEach(item => {
          const { name, model, quantity, price } = parseBomItemDOM(item);
          rows.push([cabinetName, name, model, quantity, price]);
        });
      });
    } else {
      // 没有分类，直接是列表的情况
      const items = list.querySelectorAll('.bom-item');
      items.forEach(item => {
        const { name, model, quantity, price } = parseBomItemDOM(item);
        rows.push(['默认归属', name, model, quantity, price]);
      });
    }
    return rows;
  }

  // --- 新增：解析单个 BOM 条目的 HTML ---
  function parseBomItemDOM(itemEl) {
    const spans = itemEl.querySelectorAll('span');
    let name = '', model = '', quantity = '', price = '';

    // 解析第一个 span：名称与型号
    if (spans.length >= 1) {
      const strong = spans[0].querySelector('strong');
      name = strong ? strong.textContent.trim() : '';

      // 型号通常在 <br> 之后
      const br = spans[0].querySelector('br');
      if (br && br.nextSibling) {
        model = br.nextSibling.textContent.trim();
      }
    }

    // 解析第二个 span：数量与价格
    if (spans.length >= 2) {
      // 考虑到用户可能编辑了内容，通过 br 分割提取
      const textContent = spans[1].innerHTML;
      const parts = textContent.split(/<br\s*\/?>/i);

      // 去除 HTML 标签和 "数量：" 前缀
      quantity = (parts[0] || '').replace(/<[^>]*>?/gm, '').replace(/数量[：:]/g, '').trim();

      // 如果存在价格，去除 HTML 标签和 "价格：" 前缀
      if (parts[1]) {
        price = parts[1].replace(/<[^>]*>?/gm, '').replace(/价格[：:]/g, '').trim();
      }
    }

    return { name, model, quantity, price };
  }
  function exportReport() { const report = state.result?.report; if (!report) { alert('当前没有可导出的报告。'); return; } const lines = [`${modes[state.mode].title}报告`, '', `总体评价：${report.summary || '暂无'}`, `最终结论：${report.conclusion || '暂无'}`]; const rows = state.mode === 'change_impact' ? report.changes : report.discrepancies; (rows || []).forEach((item, index) => lines.push('', `${index + 1}. [${item.type || '分析项'}] ${item.item || ''}`, item.description || '', item.impact ? `影响评估：${item.impact}` : item.suggestion ? `修复建议：${item.suggestion}` : '')); download(lines.join('\n'), `${modes[state.mode].title}_报告.txt`, 'text/plain;charset=utf-8'); }
  function download(content, name, type) { const blob = new Blob([content], { type }); const url = URL.createObjectURL(blob); const link = document.createElement('a'); link.href = url; link.download = name; link.click(); URL.revokeObjectURL(url); }
  function setStatus(message) { $('#status-text').textContent = message; }
  async function readJson(response) { try { return await response.json(); } catch { return {}; } }
  function escapeHtml(value) { return String(value ?? '').replace(/[&<>'"]/g, (character) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' })[character]); }

  document.addEventListener('DOMContentLoaded', init);
})();
