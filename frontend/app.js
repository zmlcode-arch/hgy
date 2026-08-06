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
    $('[data-action="close-dialog"]').addEventListener('click', closeDialog);
    $('#dialog-content').addEventListener('click', (event) => {
      if (event.target.closest('[data-action="return-home"]')) {
        closeDialog();
        return;
      }
      const sectionButton = event.target.closest('[data-doc-section]');
      if (sectionButton) renderDocument(sectionButton.dataset.docSection);
    });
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

  const documentSections = {
    '背景信息': `
      <p class="document-lead">本系统面向低压电气成套设备的图纸驱动智能报价场景，帮助报价工程师把分散的工程资料转化为可核查、可编辑、可追溯的 BOM 与报价依据。</p>
      <h3>行业场景</h3>
      <p>低压电气成套设备广泛应用于数据中心、医院、学校、工业厂房、市政设施和商业建筑。一个项目通常包含低压柜、中压柜、变频柜、MCC 柜、配电箱等设备，报价人员需结合图纸、技术规范、配置说明、设备清单和主元器件清单，逐柜形成 BOM 与报价清单。</p>
      <h3>业务痛点</h3>
      <div class="document-grid">
        <p><strong>资料异构</strong><span>DWG、PDF、Excel、Word 与图片混合输入，解析入口分散。</span></p>
        <p><strong>模板不一</strong><span>不同客户、项目和工程师的清单字段存在差异，难以直接复用。</span></p>
        <p><strong>信息分散</strong><span>柜号、柜型、额定电流、品牌约束等关键条件散落在多份资料中。</span></p>
        <p><strong>经验依赖</strong><span>柜型规则、接地方式和辅材配置需要工程经验进行判断与补全。</span></p>
        <p><strong>变更频繁</strong><span>资料更新后，需要迅速识别受影响的柜体、物料与成本。</span></p>
        <p><strong>校验复杂</strong><span>缺项、重复项、数量异常与品牌冲突等问题容易遗漏。</span></p>
      </div>
      <h3>系统目标</h3>
      <p>系统以图纸为核心驱动，融合 OCR、NLP、大语言模型和 RAG 技术，对多源工程资料进行解析和归纳，结构化输出 BOM；并提供一致性校验、变更影响分析、知识沉淀和人工确认闭环，让报价流程更加智能、标准且可追溯。</p>
      <h3>面向角色与典型任务</h3>
      <ul class="document-list">
        <li><strong>报价工程师：</strong>上传新项目图纸和清单，快速生成初始 BOM 与报价。</li>
        <li><strong>项目经理与技术助理：</strong>审核多源资料的一致性，识别关键差异与风险。</li>
        <li><strong>企业知识管理员：</strong>将价格字典、历史 BOM 和已确认结果持续沉淀为可检索知识。</li>
      </ul>
    `,
    '模型介绍': `
      <p class="document-lead">系统采用由 QuoteAgent 编排的 RAG + LLM 工作流：先解析文件并提纯信息，再检索企业知识库，最后结合工程约束生成结构化 BOM、质量结论和风险提示。</p>
      <h3>核心模型与引擎</h3>
      <div class="model-cards">
        <section><span class="model-tag">文字识别</span><h4>PaddleOCR</h4><p>从 PDF 或图纸图片中识别中文及工程文本，为分区解析提供文字输入。</p></section>
        <section><span class="model-tag">向量表征</span><h4>m3e-base</h4><p>将价格字典、历史 BOM 等知识转为语义向量，支持中文物料的相似检索。</p></section>
        <section><span class="model-tag">向量检索</span><h4>FAISS</h4><p>存储并快速召回相关规格、品牌与价格参考，构成企业知识库的检索底座。</p></section>
        <section><span class="model-tag">推理生成</span><h4>DeepSeek LLM</h4><p>在 QuoteAgent 调度下完成物料归一、BOM 推演、一致性分析与风险评估。</p></section>
      </div>
      <h3>QuoteAgent 推理流程</h3>
      <ol class="model-flow">
        <li><strong>文件解析与特征提纯</strong><span>解析 DWG、PDF、Word 和 Excel，提取柜体、元器件及文本特征，并以标准名词典完成去重与规范化。</span></li>
        <li><strong>技术约束抽取</strong><span>从全部资料中识别品牌要求、防护等级、接地方式等全局工程约束，形成结构化 JSON。</span></li>
        <li><strong>RAG 知识检索</strong><span>以规范化后的元器件为查询，在 FAISS 知识库中检索相关价格、规格与历史经验。</span></li>
        <li><strong>增强生成与质量输出</strong><span>将原始特征、技术约束和检索结果交给 DeepSeek LLM，生成 BOM、质量报告和风险评估。</span></li>
      </ol>
      <h3>结果与可解释性</h3>
      <div class="output-strip"><span><b>BOM 数据</b>按柜体输出的物料、型号、品牌、数量与价格</span><span><b>质量报告</b>提示缺项、重复、数量异常与资料差异</span><span><b>风险评估</b>标注长交期、品牌冲突等项目风险</span></div>
      <p class="document-note">系统遵循“人工确认优先”：生成的 BOM 可在前端编辑，确认后的结果可写入知识库，为后续项目提供可复用的依据。</p>
    `,
    '使用指南': `
      <section class="guide-overview">
        <p class="document-lead">低压电气智能报价系统面向图纸、清单与技术规范等工程资料，通过解析、检索、推演和人工审核，形成可追溯的 BOM 与报价依据。</p>
        <div class="guide-system-map" aria-label="系统工作流">
          <section class="guide-map-stage guide-map-input"><i data-lucide="files"></i><h4>工程资料</h4><span>DWG 图纸、PDF、Word、Excel</span></section>
          <i class="guide-map-arrow" data-lucide="arrow-right"></i>
          <section class="guide-map-stage guide-map-ai"><i data-lucide="brain-circuit"></i><h4>智能解析</h4><span>OCR、资料提取、RAG 检索与 LLM 推演</span></section>
          <i class="guide-map-arrow" data-lucide="arrow-right"></i>
          <section class="guide-map-stage guide-map-result"><i data-lucide="clipboard-check"></i><h4>工程结果</h4><span>BOM、质量报告、风险评估与人工确认</span></section>
        </div>
      </section>
      <h3>功能概览</h3>
      <div class="guide-feature-grid">
        <section><i data-lucide="file-spreadsheet"></i><div><h4>智能报价</h4><p>上传主图纸或清单，生成柜体 BOM、质量简报与风险提示。</p></div></section>
        <section><i data-lucide="database-zap"></i><div><h4>知识库配置</h4><p>沉淀价格字典、历史 BOM 和确认后的物料经验。</p></div></section>
        <section><i data-lucide="shield-check"></i><div><h4>一致性检验</h4><p>交叉核对图纸、清单和技术规范中的数量、型号与品牌要求。</p></div></section>
        <section><i data-lucide="git-compare-arrows"></i><div><h4>变更影响</h4><p>比较新旧资料，识别物料增删改及其成本与工程量影响。</p></div></section>
        <section><i data-lucide="scan-search"></i><div><h4>交互式图纸提取</h4><p>框选单个柜体或回路区域，对复杂局部进行重点解析。</p></div></section>
      </div>
      <h3>标准使用流程</h3>
      <ol class="guide-steps">
        <li><strong>选择任务</strong><span>根据目标选择智能报价、知识库配置、一致性检验、变更影响或交互式图纸提取。</span></li>
        <li><strong>准备并上传资料</strong><span>上传 DWG、PDF、Word 或 Excel。变更分析请使用清晰的新旧版本文件名；一致性检验请同时提供图纸、清单和规范。</span></li>
        <li><strong>等待系统推演</strong><span>系统依次完成文件解析、元器件归一、知识库检索和智能推演，任务状态会在工作区显示。</span></li>
        <li><strong>审核结果</strong><span>核对柜号、型号、数量、品牌、单价以及质量报告中的异常项，必要时回到原始资料复核。</span></li>
        <li><strong>导出或沉淀经验</strong><span>确认结果后导出 JSON 或分析报告；经过审核的 BOM 可写入知识库，供后续项目参考。</span></li>
      </ol>
      <h3>按功能操作</h3>
      <div class="guide-operation-list">
        <section><h4>智能报价</h4><p>进入“智能报价”，上传一份主图纸或主清单。结果页展示柜体物料、质量简报和风险提示，可导出 JSON 结果。</p></section>
        <section><h4>知识库配置</h4><p>选择“器件价格字典”或“历史报价结果”，上传经过整理的 Excel 或 DWG 资料。建议统一物料名称、型号、品牌和单位。</p></section>
        <section><h4>一致性检验</h4><p>同时上传图纸、Excel 清单和技术规范，重点检查数量偏差、型号不符、品牌冲突以及图纸和清单的漏报、多报问题。</p></section>
        <section><h4>变更影响</h4><p>上传新旧版本资料，文件名建议包含“旧版 / 新版”或“V1 / V2”。系统将输出新增、删除、修改项及影响评估。</p></section>
        <section><h4>交互式图纸提取</h4><p>上传一份 PDF 或 DWG，等待预览生成后框选柜体或回路。框选区域应尽量包含柜号、文字标注和元器件符号。</p></section>
      </div>
      <h3>审核要点</h3>
      <ul class="guide-check-list">
        <li>柜体名称、柜号与项目图纸是否对应。</li>
        <li>主要元器件的型号、极数、电流等级和品牌是否满足规范。</li>
        <li>数量、单价与总价是否存在明显异常。</li>
        <li>风险评估中的长交期、品牌冲突和数量异常是否已人工确认。</li>
      </ul>
      <p class="document-note">系统用于辅助工程决策。最终报价、品牌替代和关键设备选型应由具备资质的工程人员复核确认。</p>
    `
  };

  const dialogContents = {
    '联系我们': '<div class="contact-list"><p>电话：18000126802</p><p>邮箱：1580074518@qq.com</p></div>'
  };

  function renderDocument(activeSection) {
    const navItems = Object.keys(documentSections).map((section) => `<button type="button" class="${section === activeSection ? 'active' : ''}" data-doc-section="${section}">${section}</button>`).join('');
    $('#dialog-title').textContent = activeSection;
    $('#dialog-content').innerHTML = `<div class="document-layout"><aside class="document-nav"><button class="document-back" type="button" data-action="return-home" aria-label="返回主页" title="返回主页"><i data-lucide="arrow-left"></i></button><p>系统文档</p>${navItems}</aside><article class="document-body"><p class="eyebrow"><span></span> SYSTEM DOCUMENTATION</p><h2>${activeSection}</h2>${documentSections[activeSection]}</article></div>`;
    $('#info-dialog').classList.add('document-dialog');
    if (window.lucide) window.lucide.createIcons();
  }

  function closeDialog() {
    const dialog = $('#info-dialog');
    const isDocument = dialog.classList.contains('document-dialog');
    dialog.close();
    if (isDocument) {
      showHome();
      history.replaceState({ view: 'home' }, '', location.pathname);
    }
  }

  function showDialog(title) {
    if (documentSections[title]) {
      renderDocument(title);
    } else {
      $('#info-dialog').classList.remove('document-dialog');
      $('#dialog-title').textContent = title;
      $('#dialog-content').innerHTML = dialogContents[title] || '';
    }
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
