(function () {
  'use strict';

  const $ = (id) => document.getElementById(id);
  if (!$('fileInput')) return; // 非工作台页面不加载交互

  const fileInput = $('fileInput');
  const dropZone = $('dropZone');
  const uploadBtn = $('uploadBtn');
  const analyzeBtn = $('analyzeBtn');

  let selectedFile = null;
  let savedName = '';
  let filename = '';

  function setStep(n) {
    document.querySelectorAll('#steps .step').forEach((el) => {
      const step = Number(el.dataset.step);
      el.classList.toggle('active', step === n);
      el.classList.toggle('done', step < n);
    });
    $('step1').hidden = n !== 1;
    $('step2').hidden = n !== 2;
    $('step3').hidden = n !== 3;
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function showError(id, message) {
    const el = $(id);
    el.textContent = message;
    el.hidden = false;
  }

  function clearError(id) {
    const el = $(id);
    el.textContent = '';
    el.hidden = true;
  }

  function setLoading(on, text) {
    $('loading').hidden = !on;
    if (text) $('loadingText').textContent = text;
    uploadBtn.disabled = on || !selectedFile;
    analyzeBtn.disabled = on;
  }

  function setSelectedFile(file) {
    if (!file) return;
    const name = file.name.toLowerCase();
    if (!name.endsWith('.txt') && !name.endsWith('.pdf') && !name.endsWith('.docx')) {
      showError('uploadError', '只支持 .txt、.pdf 或 .docx 文件。');
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      showError('uploadError', '文件不能超过 5MB。');
      return;
    }
    selectedFile = file;
    savedName = '';
    filename = file.name;
    const ext = name.split('.').pop();
    const badge = $('fileType');
    badge.textContent = ext.toUpperCase();
    badge.className = 'file-type ' + (ext === 'pdf' ? 'pdf' : ext === 'docx' ? 'docx' : 'txt');
    $('fileName').textContent = file.name;
    $('fileMeta').textContent = ext.toUpperCase() + ' 文档 · ' + (file.size / 1024).toFixed(1) + ' KB';
    $('uploadEmpty').hidden = true;
    $('fileCard').hidden = false;
    uploadBtn.disabled = false;
    clearError('uploadError');
  }

  function clearSelectedFile() {
    selectedFile = null;
    savedName = '';
    filename = '';
    fileInput.value = '';
    $('uploadEmpty').hidden = false;
    $('fileCard').hidden = true;
    uploadBtn.disabled = true;
  }

  function fillList(id, items) {
    const ul = $(id);
    ul.innerHTML = '';
    (items || []).forEach((text) => {
      const li = document.createElement('li');
      li.textContent = text;
      ul.appendChild(li);
    });
  }

  function renderResult(result) {
    const score = Number(result.score) || 0;
    $('scoreValue').textContent = score;
    $('scoreRing').style.setProperty('--score', score);
    $('summaryText').textContent = result.summary || '';
    fillList('strengthsList', result.strengths);
    fillList('weaknessesList', result.weaknesses);
    fillList('suggestionsList', result.suggestions);
    $('modeBadge').hidden = result.mode !== 'mock';
  }

  async function readJson(res) {
    try {
      return await res.json();
    } catch (_e) {
      throw new Error('服务器返回了无法识别的内容。');
    }
  }

  $('pickBtn').addEventListener('click', () => fileInput.click());
  $('removeBtn').addEventListener('click', (e) => {
    e.stopPropagation();
    clearSelectedFile();
    clearError('uploadError');
  });
  dropZone.addEventListener('click', (e) => {
    if (e.target !== $('pickBtn') && e.target !== $('removeBtn')) fileInput.click();
  });
  fileInput.addEventListener('change', () => setSelectedFile(fileInput.files[0]));

  ['dragenter', 'dragover'].forEach((type) => {
    dropZone.addEventListener(type, (e) => {
      e.preventDefault();
      dropZone.classList.add('dragover');
    });
  });
  ['dragleave', 'drop'].forEach((type) => {
    dropZone.addEventListener(type, (e) => {
      e.preventDefault();
      dropZone.classList.remove('dragover');
    });
  });
  dropZone.addEventListener('drop', (e) => {
    const file = e.dataTransfer.files[0];
    if (file) {
      fileInput.files = e.dataTransfer.files;
      setSelectedFile(file);
    }
  });

  uploadBtn.addEventListener('click', async () => {
    if (!selectedFile) return;
    clearError('uploadError');
    $('uploadHint').textContent = '正在读取文字…';
    setLoading(true, '正在读取简历文字…');
    try {
      const form = new FormData();
      form.append('resume', selectedFile);
      const res = await fetch('/api/extract', { method: 'POST', body: form });
      const data = await readJson(res);
      if (!res.ok || !data.ok) throw new Error(data.error || '提取失败');
      savedName = data.saved_name;
      filename = data.filename;
      $('resumeText').value = data.text;
      setStep(2);
    } catch (err) {
      showError('uploadError', err.message);
    } finally {
      $('uploadHint').textContent = '';
      setLoading(false);
    }
  });

  analyzeBtn.addEventListener('click', async () => {
    const resumeText = $('resumeText').value.trim();
    if (!resumeText) {
      showError('analyzeError', '简历正文不能为空。');
      return;
    }
    if (!savedName) {
      showError('analyzeError', '请先上传简历文件。');
      return;
    }
    clearError('analyzeError');
    $('analyzeHint').textContent = '分析中…';
    setLoading(true, '大模型正在分析，请稍候…');
    try {
      const res = await fetch('/api/analyze', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          resume_text: resumeText,
          job_description: $('jobDescription').value,
          filename: filename,
          saved_name: savedName,
        }),
      });
      const data = await readJson(res);
      if (!res.ok || !data.ok) throw new Error(data.error || '分析失败');
      renderResult(data.result);
      const code = new URLSearchParams(window.location.search).get('sharecode') || '';
      $('detailLink').href = '/history/' + data.analysis_id + (code ? '?sharecode=' + encodeURIComponent(code) : '');
      setStep(3);
    } catch (err) {
      showError('analyzeError', err.message);
    } finally {
      $('analyzeHint').textContent = '';
      setLoading(false);
    }
  });

  $('againBtn').addEventListener('click', () => {
    clearSelectedFile();
    $('resumeText').value = '';
    $('jobDescription').value = '';
    clearError('uploadError');
    clearError('analyzeError');
    setStep(1);
  });
})();
