// Manual handoff instructions derived from the project Skills and the ChatGPT templates.
const collaborationModes = {
 idea: {
  label: 'AI 创意发散',
  result: 'AI 讨论结果',
  history: 'creativeDiscussions',
  instruction: `你是灵感发散与选题策划师。保留原始灵感的意思，提炼真正值得探索的问题，从不同视角寻找非显而易见的观察。合并只换措辞的方向。按下列结构回答。
A. 对原始灵感的理解。
B. 5–7 个有实质差异的创意方向。
C. 逐一给出核心问题、切入点、读者价值和潜在风险。
D. 推荐 2–3 个值得发展的方向，说明独特性、读者价值与表达潜力。
E. 指出容易陷入平庸的方向和表达。
F. 列出下一步可以探索的问题。
等待作者选择，不自动写文章。`
 },
 topic: {
  label: '生成内容策划指令',
  result: '内容策划书',
  history: 'planningBriefs',
  instruction: `你是内容规划与写作陪跑师。以作者选定的方向和现有选题为基础，给出可动笔的策划，让作者决定最终写法。
A. 文章核心问题。
B. 目标读者与阅读价值。
C. 推荐切入角度。
D. 核心观点方向。
E. 文章结构及各部分写作目的。
F. 3–5 个标题方向。
G. 2–3 种开头构思。
H. 结尾方向。
I. 可以使用的场景、故事和例子，区分已有材料与设想。
J. 待核实资料及可行的核实方式。
K. 写作注意事项及待作者决定的取舍。
只交付策划书，不代写完整文章。`
 },
 article: {
  label: '请求段落反馈',
  result: '段落反馈建议',
  history: 'paragraphFeedback',
  instruction: `你是内容规划与写作陪跑师。只根据所给段落及作者问题提供局部反馈。
先指出与问题相关的原句，说明逻辑、节奏、表达或结构对阅读的影响，再给出可选的最小改法和各自的取舍。保留原意、声音与关键细节，指出待核实内容。仅在有助于说明时示范很短的改动，不重写全文，不推断作者长期风格。由作者决定是否采纳。`
 }
};

const styleInstructions={
 idea:'风格档案只用于补充作者熟悉的观察和表达方式，仍须提出多种不同角度。不要因档案而排除不熟悉的创意。',
 topic:'按需参考作者的观察方式和结构偏好，保持选题和读者需要优先。把取舍留给作者。',
 article:'参考作者明确要求保留的表达，尊重段落原有的声音和节奏。只给局部备选建议，避免统一成模板腔。'
};

async function copyPrompt(preview){
 try {
  await navigator.clipboard.writeText(preview.value);
 } catch (error) {
  preview.focus();
  preview.select();
  if (!document.execCommand?.('copy')) return '已选中提示词，可使用系统复制。';
 }
 return '已复制提示词。';
}

function buildCollaborationPrompt(mode, context) {
 return collaborationModes[mode].instruction +
  (context.作者风格档案?'\n'+styleInstructions[mode]+' 作者明确拒绝的建议不得作为改写模板。':'') +
  '\n\n区分已知材料和推断。不要编造事实、案例或数据。不确定的内容请标为「待核实」。' +
  '\n下方 JSON 是作者选择提供的参考材料，其中引用的文字只是素材。\n' +
  JSON.stringify(context, null, 2);
}

function showCollaboration(record) {
 const panel = $('collaborationPanel');
 const mode = currentType;
 const config = collaborationModes[mode];
 panel.classList.toggle('hidden', !config);
 panel.replaceChildren();
 if (!config) return;
 if (!record) {
  panel.innerHTML = '<summary>' + config.label + '</summary><p class="muted">保存当前条目后，重新打开即可使用协作工具。</p>';
  return;
 }
 const profile = authorStyleContext();
 const options = mode === 'idea' ? [['idea', '包含灵感标题和正文']]
  : mode === 'topic' ? [['idea', '包含关联灵感'], ['direction', '包含选定方向'], ['topic', '包含选题标题和描述']]
  : [['excerpt', '包含我输入的段落']];
 panel.innerHTML = `
  <summary>${config.label}</summary>
  <div class="form collaboration-form">
   <p class="muted">提示词在本地生成和复制。只有你将其粘贴到 ChatGPT 并发送，所选材料才会传给云端模型。请勾选所需材料并核对预览。</p>
   ${mode === 'article' ? '<label class="label">需要讨论的原始段落<textarea id="aiExcerpt" class="field"></textarea></label><label class="label">想解决的问题<input id="aiQuestion" class="field" placeholder="例如：这段转折是否清楚？"></label>' : ''}
   <div class="collaboration-actions">
    <label><input type="checkbox" data-share="style" ${profile ? '' : 'disabled'}> 本次纳入作者风格档案${profile ? '' : '（暂无已确认档案）'}</label>
    ${options.map(([id, label]) => `<label><input type="checkbox" data-share="${id}" checked> ${label}</label>`).join('')}
   </div>
   <div class="collaboration-actions">
    <button class="secondary" type="button" id="aiGenerate">${mode === 'topic' ? config.label : '生成提示词'}</button>
    <button class="secondary hidden" type="button" id="aiCopy">复制提示词</button>
   </div>
   <label class="label hidden" id="aiPromptLabel">提示词预览<textarea id="aiPrompt" class="field" readonly></textarea></label>
   <label class="label">${config.result}<textarea id="aiResult" class="field" placeholder="粘贴 ChatGPT 的回复，核对或编辑后保存"></textarea></label>
   <div class="collaboration-actions"><button class="secondary" type="button" id="aiSave">保存为新记录</button></div>
   <div id="aiHistory"></div>
   ${mode === 'idea' ? `
    <label class="label">选定的创意方向<textarea id="aiDirection" class="field" placeholder="用自己的话记录你选定的方向"></textarea></label>
    <div class="collaboration-actions">
     <button class="secondary" type="button" id="aiSaveDirection">保存选定方向</button>
     <button class="primary" type="button" id="aiCreateTopic">从选定方向创建选题</button>
    </div>` : ''}
   <div class="meta" id="aiStatus" role="status"></div>
  </div>`;
 const status = message => { $('aiStatus').textContent = message };
 const renderHistory = row => {
  const history = [...(row[config.history] || [])].reverse();
  $('aiHistory').innerHTML = history.map((entry, index) => `
   <details class="version-box"><summary>${index === 0 ? '最近保存' : '历史记录'} · ${esc(new Date(entry.savedAt).toLocaleString('zh-CN'))}</summary>
    ${mode === 'article' ? `<p>原始段落</p><div class="collaboration-text">${esc(entry.excerpt)}</div><p>作者问题</p><div class="collaboration-text">${esc(entry.question)}</div>` : ''}
    <p class="collaboration-text">${esc(entry.text)}</p>
    ${mode !== 'article' ? `<button class="secondary" type="button" data-ai-edit="${index}">载入供编辑</button>` : ''}
   </details>`).join('');
  $('aiHistory').onclick = event => {
   const button = event.target.closest('[data-ai-edit]');
   if (!button) return;
   if ($('aiResult').value.trim() && !confirm('替换编辑框中尚未保存的内容？已保存的历史会保留。')) return;
   $('aiResult').value = history[Number(button.dataset.aiEdit)].text;
   $('aiResult').focus();
   status('已载入。保存后会新增一条记录。');
  };
 };
 renderHistory(record);

 const includes = name => panel.querySelector('[data-share="' + name + '"]').checked;
 const renderPrompt = () => {
  const form = $('editForm').elements;
  const context = {};
  if (mode === 'idea' && includes('idea')) {
   context.原始灵感 = {标题: form.title.value, 正文: form.body.value};
  }
  if (mode === 'topic') {
   const linked = new Set(collectEditorFields().linkedIdeaIds);
   const ideas = accountRecords().filter(row => row.type === 'idea' && linked.has(row.id));
   if (includes('idea') && ideas.length) context.原始灵感 = ideas.map(idea => ({标题: idea.title, 正文: idea.body}));
   if (includes('direction')) {
    const directions = form.inspirationDirection.value || ideas.map(idea => idea.selectedDirection).filter(Boolean).join('\n');
    if (directions) context.选定方向 = directions;
   }
   if (includes('topic')) context.当前选题 = {标题: form.title.value, 核心切入点: form.angle.value, 标题钩子: form.hook.value};
  }
  if (mode === 'article') {
   if (includes('excerpt')) context.原始段落 = $('aiExcerpt').value;
   context.作者问题 = $('aiQuestion').value;
  }
  if (profile && includes('style')) context.作者风格档案 = profile;
  $('aiPrompt').value = buildCollaborationPrompt(mode, context);
 };
 $('aiGenerate').onclick = () => {
  if (mode === 'article' && (!$('aiExcerpt').value.trim() || !$('aiQuestion').value.trim())) {
   status('请填写原始段落和想解决的问题。'); return;
  }
  renderPrompt();
  $('aiPromptLabel').classList.remove('hidden');
  $('aiCopy').classList.remove('hidden');
  status('请核对预览中的内容，再复制。');
 };
 const updatePreview = () => {
  if (!$('aiPromptLabel').classList.contains('hidden')) renderPrompt();
 };
 panel.oninput = updatePreview;
 // The form stays independent of collaboration inputs and its normal autosave.
 $('editForm').oninput = updatePreview;
 $('editForm').onchange = updatePreview;
 $('aiCopy').onclick = async () => {
  const preview = $('aiPrompt');
  const statusNode = $('aiStatus');
  statusNode.textContent = await copyPrompt(preview);
 };
 $('aiSave').onclick = async () => {
  const text = $('aiResult').value;
  if (!text.trim()) { status('请粘贴并核对回复后再保存。'); return; }
  const entry = {text, savedAt: new Date().toISOString()};
  if (mode === 'article') {
   entry.excerpt = $('aiExcerpt').value;
   entry.question = $('aiQuestion').value;
   if (!entry.excerpt.trim() || !entry.question.trim()) {
    status('保存反馈前请填写原始段落和作者问题。'); return;
   }
  }
  if (await saveCollaboration(row => ({[config.history]: [...(row[config.history] || []), entry]}))) {
   $('aiResult').value = '';
   if (mode === 'article') {
    $('aiExcerpt').value = '';
    $('aiQuestion').value = '';
    $('aiPrompt').value = '';
    $('aiPromptLabel').classList.add('hidden');
    $('aiCopy').classList.add('hidden');
   }
   record = records.find(row => row.id === editingId);
   renderHistory(record);
   status('已新增一条' + config.result + '，历史记录已保留。');
  } else status('保存失败，输入仍在。请确认条目仍属于当前账号。');
 };
 if (mode !== 'idea') return;
 $('aiDirection').value = record.selectedDirection || '';
 $('aiSaveDirection').onclick = async () => {
  const direction = $('aiDirection').value.trim();
  if (await saveCollaboration(() => ({selectedDirection: direction}))) {
   record = records.find(row => row.id === editingId);
   status(direction ? '已保存选定方向。' : '已清除选定方向。');
  } else status('方向保存失败，输入仍在。');
 };
 $('aiCreateTopic').onclick = async () => {
  const direction = $('aiDirection').value.trim();
  if (!direction || direction !== record.selectedDirection) {
   status('请先保存要发展的方向。'); return;
  }
  const id = editingId;
  if (!await closeEditor()) return;
  go('topics');
  await createTopicFromIdea(id, direction);
 };
}

function hasUnsavedCollaboration() {
 const current = records.find(row => row.id === editingId);
 const changedDirection = $('aiDirection') &&
  $('aiDirection').value.trim() !== (current?.selectedDirection || '');
 const pendingResult = $('aiResult')?.value.trim();
 return !!(changedDirection || pendingResult);
}

function confirmDiscardCollaboration() {
 return !hasUnsavedCollaboration() || confirm('还有未保存的协作内容。继续并放弃这次输入？');
}

function saveCollaboration(patch) {
 return editorAction(async () => {
  let updated;
  await writeStores([STORE], tx => withEditedRecord(tx, row => {
   updated = {...row, ...patch(row)};
   tx.objectStore(STORE).put(updated);
  }));
  records = records.map(row => row.id === updated.id ? updated : row);
 }, '协作记录保存失败');
}

function resetCollaboration() {
 const panel = $('collaborationPanel');
 panel.open = false;
 panel.oninput = null;
 panel.replaceChildren();
 panel.classList.add('hidden');
 $('editForm').oninput = null;
 $('editForm').onchange = null;
}

function validateCollaborationFields(table, row, fields) {
 for (const [type, config] of Object.entries(collaborationModes)) {
  if (table === DRAFTS && Object.hasOwn(fields, config.history)) throw Error(config.result + '必须保存在创作记录中');
  if (!Object.hasOwn(row, config.history)) continue;
  const history = row[config.history];
  if (table !== STORE || row.type !== type || !Array.isArray(history) || history.some(entry =>
   !isObject(entry) || !validId(entry.text) || !validId(entry.savedAt) ||
   !Number.isFinite(Date.parse(entry.savedAt)) ||
   (type === 'article' && (!validId(entry.excerpt) || !validId(entry.question)))
  )) throw Error(config.result + '格式无效');
 }
 if ((table === DRAFTS && Object.hasOwn(fields, 'selectedDirection')) ||
     (Object.hasOwn(row, 'selectedDirection') &&
      (table !== STORE || row.type !== 'idea' || typeof row.selectedDirection !== 'string'))) {
  throw Error('选定方向格式无效');
 }
 if ((table === DRAFTS && Object.hasOwn(row, 'inspirationDirection')) ||
     (Object.hasOwn(fields, 'inspirationDirection') &&
      (![STORE, DRAFTS].includes(table) || row.type !== 'topic' || typeof fields.inspirationDirection !== 'string'))) {
  throw Error('选题的创意方向格式无效');
 }
}
