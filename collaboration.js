// Manual handoff instructions derived from the project Skills and the ChatGPT templates.
const collaborationModes = {
 idea: {
  label: 'AI 创意发散',
  result: 'AI 讨论结果',
  history: 'creativeDiscussions',
  instruction: `你是灵感发散与选题策划师。用一句话概括原始灵感，保留它的真实意思。严格区分已知事实、推断和待核实内容。
最多给出 3 个真正不同的方向，不足 3 个不凑数。每个方向简要说明核心问题、独特观察、切入点和读者价值。只推荐最值得发展的一个，说明理由和主要风险。
优先保留有价值的观察。避免重复解释、机械罗列、强行拔高或为了填模板而编造内容。等作者选择，不写完整文章，不在结尾添加探索问题清单。`
 },
 topic: {
  label: '生成内容策划指令',
  result: '内容策划书',
  history: 'planningBriefs',
  instruction: `你是内容规划与写作陪跑师。以作者选定的方向和现有选题为基础，按 A–L 给出可直接动笔的简洁策划。每项只写必要内容，不复述上游灵感和发散材料。
A. 选题名称。用一句工作名称界定范围。
B. 文章核心问题。只留一个正文能回答的问题。
C. 目标读者与阅读价值。写清读者处境和阅读所得。
D. 推荐切入角度。用一个可见动作、场景、对话或选择引入主题。
E. 核心观点方向。说明正文要建立什么及成立条件，标记支撑不足的观点。
F. 结构及各部分目的。以 3–5 个有效部分为宜，简述各自作用、所需材料和衔接。
G. 最多 3 个标题方向。各有侧重，不超出正文能支持的范围。
H. 最多 2 种开头构思。简述效果或需要的材料。
I. 结尾方向。回收文章的核心问题。
J. 场景、故事与例子。只列推进写作所需的材料，区分已有和待补充，不编造。
K. 待核实资料。说明核实方式，以及证据不足时可缩小的主张。
L. 写作注意事项。指出具体风险和待作者决定的取舍。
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

function planningTopicFields() {
 const fields = $('editForm').elements;
 return {title: fields.title.value.trim(), angle: fields.angle.value, hook: fields.hook.value};
}

const styleInstructions={
 idea:'风格档案只用于补充作者熟悉的观察和表达方式。不要因档案而排除不熟悉的创意。',
 focus:'仅用风格档案帮助作者推进已选方向。',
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

const focusInstruction = `只深入作者选定的这一个方向。一次只交付一张约 500 字以内的选题交接卡，包含：
- 核心问题
- 最有价值的独特观察
- 推荐切入点及三步推进思路
- 需要作者补充或核实的材料
- 主要表达风险
保留原始观察。不要重新发散、连续追问或代写文章。`;

function adoptedCreative(idea) {
 return idea?.creativeSelection ?? {selectedDirection: idea?.selectedDirection || '', notes: ''};
}

function withCreativeSelection(row, selection, expected) {
 if (!sameJSON(adoptedCreative(row), expected)) return null;
 const {selectedDirection, notes, index, source} = selection;
 const history = row.creativeDiscussions || [];
 if (index !== '' && (!source || !sameJSON(history[Number(index)], source))) return null;
 const discussionId = source && (source.id || uid());
 const updated = {...row, creativeSelection: {selectedDirection, notes, ...(discussionId ? {discussionId} : {})}};
 if (source && !source.id) {
  updated.creativeDiscussions = history.map((entry, i) => i === Number(index) ? {...entry, id: discussionId} : entry);
 }
 delete updated.selectedDirection;
 return updated;
}

function buildCollaborationPrompt(mode, context, focused = false) {
 return (focused ? focusInstruction : collaborationModes[mode].instruction) +
  (context.作者风格档案?'\n'+styleInstructions[focused ? 'focus' : mode]+' 作者明确拒绝的建议不得作为改写模板。':'') +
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
  panel.innerHTML = '<summary>' + config.label + '</summary><p class="muted">保存当前条目后即可使用协作工具。</p>';
  return;
 }
 const profile = authorStyleContext();
 const options = mode === 'idea' ? [['idea', '包含灵感标题和正文']]
  : mode === 'topic' ? [
     ['idea', '包含原始灵感'], ['direction', '包含选定方向'],
     ...(record.creativeSource?.notes ? [['creative', '包含采用的发散要点']] : []),
     ['topic', '包含已确认的选题']
    ]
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
   ${mode === 'topic' ? '<p class="meta" id="aiPlanningBasis"></p><button class="secondary hidden" type="button" id="aiUpdatePlanning">以当前选题更新策划依据</button>' : ''}
   <label class="label hidden" id="aiPromptLabel">提示词预览<textarea id="aiPrompt" class="field" readonly></textarea></label>
   <label class="label">${config.result}<textarea id="aiResult" class="field" placeholder="粘贴 ChatGPT 的回复，核对或编辑后保存"></textarea></label>
   <div class="collaboration-actions"><button class="secondary" type="button" id="aiSave">保存为新记录</button></div>
   <div id="aiHistory"></div>
   ${mode === 'idea' ? `
    <label class="label">采用的讨论<select id="aiDiscussion" class="field"></select></label>
    <div id="aiDiscussionSource" class="hidden">
     <label class="label">本轮回复<textarea id="aiDiscussionText" class="field" readonly></textarea></label>
     <button class="secondary" type="button" id="aiUseExcerpt">用选中的文字填写交接要点</button>
    </div>
    <label class="label">选定的创意方向<textarea id="aiDirection" class="field" placeholder="用自己的话记录你选定的方向"></textarea></label>
    <label class="label">交接要点<textarea id="aiNotes" class="field" placeholder="可补充核心问题、独特观察、切入点、读者价值和风险"></textarea></label>
    <div class="collaboration-actions">
     <button class="secondary" type="button" id="aiFocus">深入这个方向</button>
     <button class="secondary" type="button" id="aiSaveDirection">保存选定方向</button>
     <button class="primary" type="button" id="aiCreateTopic">从选定方向创建选题</button>
    </div>` : ''}
   <div class="meta" id="aiStatus" role="status"></div>
  </div>`;
 const status = message => { $('aiStatus').textContent = message };
 let focus;
 let loadedTopic;
 const readSelection = () => {
  const index = $('aiDiscussion').value;
  return {
   selectedDirection: $('aiDirection').value.trim(),
   notes: $('aiNotes').value.trim(),
   index,
   source: index === '' ? null : record.creativeDiscussions?.[Number(index)]
  };
 };
 const setFocus = selection => {
  focus = selection;
  $('aiSave').textContent = focus ? '保存并采用本次成果' : '保存为新记录';
 };
 const hidePrompt = () => {
  $('aiPrompt').value = '';
  $('aiPromptLabel').classList.add('hidden');
  $('aiCopy').classList.add('hidden');
 };
 const renderPlanningBasis = () => {
  if (mode !== 'topic') return;
  const pending = record.planningTopic;
  $('aiPlanningBasis').textContent = pending
   ? '等待回填 · 选题依据：' + pending.title
   : '可以直接保存策划文本，使用本次确认的选题作为依据。';
  $('aiUpdatePlanning').classList.toggle('hidden', !pending || sameJSON(pending, planningTopicFields()));
 };
 let discussionIndex = '';
 const showDiscussion = () => {
  const index = $('aiDiscussion').value;
  discussionIndex = index;
  const entry = index === '' ? null : record.creativeDiscussions?.[Number(index)];
  $('aiDiscussionSource').classList.toggle('hidden', !entry);
  $('aiDiscussionText').value = entry?.text || '';
 };
 const renderHistory = row => {
  if (mode === 'idea') {
   const select = $('aiDiscussion');
   const index = select.options.length ? select.value : null;
   select.innerHTML = '<option value="">手工方向 / 暂不关联讨论</option>' +
    (row.creativeDiscussions || []).map((entry, i) =>
     '<option value="' + i + '">第 ' + (i + 1) + ' 轮 · ' + esc(entry.text.trim().slice(0, 48)) + '</option>').join('');
   const adopted = (row.creativeDiscussions || []).findIndex(entry => entry.id && entry.id === adoptedCreative(row).discussionId);
   select.value = index ?? (adopted < 0 ? '' : String(adopted));
   showDiscussion();
  }
  const history = [...(row[config.history] || [])].reverse();
  $('aiHistory').innerHTML = history.map((entry, index) => `
   <details class="version-box"><summary>${mode === 'topic' && entry.id && row.confirmedBriefId === entry.id ? '当前采用' : index === 0 ? '最近保存' : '历史记录'} · ${esc(new Date(entry.savedAt).toLocaleString('zh-CN'))}</summary>
    ${mode === 'article' ? `<p>原始段落</p><div class="collaboration-text">${esc(entry.excerpt)}</div><p>作者问题</p><div class="collaboration-text">${esc(entry.question)}</div>` : ''}
    <p class="collaboration-text">${esc(entry.text)}</p>
    ${mode === 'topic' && entry.topicSnapshot ? `<p class="meta">选题依据：${esc(entry.topicSnapshot.title)}</p>` : ''}
    ${mode !== 'article' ? `<button class="secondary" type="button" data-ai-edit="${index}">载入供编辑</button>` : ''}
    ${mode === 'topic' && (!entry.id || row.confirmedBriefId !== entry.id) ? `<button class="secondary" type="button" data-ai-adopt="${index}">采用此版</button>` : ''}
   </details>`).join('');
  $('aiHistory').onclick = async event => {
   const use = event.target.closest('[data-ai-adopt]');
   if (use) {
    const index = history.length - 1 - Number(use.dataset.aiAdopt);
    const entry = row.planningBriefs[index];
    if (!entry.topicSnapshot && !confirm('这版旧策划没有选题依据，采用时将确认当前选题。继续？')) return;
    const basis = entry.topicSnapshot || planningTopicFields();
    if (!basis.title) { status('请先填写选题标题。'); return; }
    const id = entry.id || uid();
    if (await saveCollaboration(stored => {
     if (stored.confirmedBriefId !== row.confirmedBriefId || !sameJSON(stored.planningBriefs?.[index], entry)) return null;
     return {...stored, confirmedBriefId: id, planningBriefs: stored.planningBriefs.map((brief, i) =>
      i === index ? {...brief, id, topicSnapshot: basis} : brief)};
    })) {
     record = records.find(item => item.id === editingId);
     renderHistory(record);
     status('已采用此版内容策划。');
    } else status('无法采用此版，请重新打开选题核对。');
    return;
   }
   const button = event.target.closest('[data-ai-edit]');
   if (!button) return;
   if ($('aiResult').value.trim() && !confirm('替换编辑框中尚未保存的内容？已保存的历史会保留。')) return;
   const entry = history[Number(button.dataset.aiEdit)];
   if (focus) {
    setFocus(undefined);
    hidePrompt();
   }
   $('aiResult').value = entry.text;
   loadedTopic = entry.topicSnapshot;
   $('aiResult').focus();
   status('已载入。保存后会新增一条记录。');
  };
 };
 renderHistory(record);
 renderPlanningBasis();

 const includes = name => panel.querySelector('[data-share="' + name + '"]').checked;
 const renderPrompt = () => {
  const form = $('editForm').elements;
  const context = {};
  if (mode === 'idea' && includes('idea')) {
   context.原始灵感 = {标题: form.title.value, 正文: form.body.value};
  }
  if (focus) {
   context.选定方向 = focus.selection.selectedDirection;
   if (focus.selection.notes) context.交接要点 = focus.selection.notes;
  }
  if (mode === 'topic') {
   const source = record.creativeSource;
   const linked = new Set(collectEditorFields().linkedIdeaIds);
   const ideas = source ? [source] : accountRecords().filter(row => row.type === 'idea' && linked.has(row.id));
   if (includes('idea') && ideas.length) context.原始灵感 = ideas.map(idea => ({标题: idea.title, 正文: idea.body}));
   if (includes('direction')) {
    const direction = source ? source.direction : form.inspirationDirection.value ||
     ideas.map(idea => adoptedCreative(idea).selectedDirection).filter(Boolean).join('\n');
    if (direction) context.选定方向 = direction;
   }
   if (source?.notes && includes('creative')) context.采用的发散要点 = source.notes;
   const topic = record.planningTopic || planningTopicFields();
   if (includes('topic')) context.当前选题 = {标题: topic.title, 核心切入点: topic.angle, 标题钩子: topic.hook};
  }
  if (mode === 'article') {
   if (includes('excerpt')) context.原始段落 = $('aiExcerpt').value;
   context.作者问题 = $('aiQuestion').value;
  }
  if (profile && includes('style')) context.作者风格档案 = profile;
  $('aiPrompt').value = buildCollaborationPrompt(mode, context, Boolean(focus));
 };
 const revealPrompt = () => {
  renderPrompt();
  $('aiPromptLabel').classList.remove('hidden');
  $('aiCopy').classList.remove('hidden');
  status('请核对预览中的内容，再复制。');
 };
 const preparePlanning = async replacePending => {
  if (record.planningTopic && !replacePending) { revealPrompt(); return; }
  const planningTopic = planningTopicFields();
  if (!planningTopic.title) { status('请先填写选题标题。'); return; }
  const expected = record.planningTopic;
  if (await saveCollaboration(row => sameJSON(row.planningTopic, expected) ? {...row, planningTopic} : null)) {
   record = records.find(row => row.id === editingId);
   loadedTopic = undefined;
   renderPlanningBasis();
   revealPrompt();
  } else status('无法保存策划依据，请重新打开选题核对。');
 };
 $('aiGenerate').onclick = () => {
  if (focus) setFocus(undefined);
  if (mode === 'topic') return preparePlanning(false);
  if (mode === 'article' && (!$('aiExcerpt').value.trim() || !$('aiQuestion').value.trim())) {
   status('请填写原始段落和想解决的问题。'); return;
  }
  revealPrompt();
 };
 if (mode === 'topic') $('aiUpdatePlanning').onclick = () => {
  if (confirm('用当前选题更新等待回填的策划依据？已保存的策划历史会保留。')) preparePlanning(true);
 };
 const updatePreview = () => {
  renderPlanningBasis();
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
  const activeFocus = focus;
  if (activeFocus && !sameJSON(activeFocus.selection, readSelection())) {
   status('方向或交接材料已改变。请还原选择，或重新生成深入提示词后再采用回复。');
   return;
  }
  const entry = {text, savedAt: new Date().toISOString()};
  if (mode !== 'article') entry.id = uid();
  const pending = record.planningTopic;
  if (mode === 'topic') {
   if (pending && loadedTopic && !sameJSON(pending, loadedTopic) &&
       !confirm('载入的旧策划依据与等待回填的选题不同。以等待回填的依据保存此版？')) return;
   entry.topicSnapshot = pending || loadedTopic || planningTopicFields();
   if (!entry.topicSnapshot.title) { status('请先填写选题标题。'); return; }
  }
  if (mode === 'article') {
   entry.excerpt = $('aiExcerpt').value;
   entry.question = $('aiQuestion').value;
   if (!entry.excerpt.trim() || !entry.question.trim()) {
    status('保存反馈前请填写原始段落和作者问题。'); return;
   }
  }
  if (await saveCollaboration(row => {
   if (mode === 'topic' && !sameJSON(row.planningTopic, pending)) return null;
   const updated = activeFocus
    ? withCreativeSelection(row, {...activeFocus.selection, notes: text}, activeFocus.expected)
    : {...row};
   if (!updated) return null;
   updated[config.history] = [...(updated[config.history] || []), entry];
   if (mode === 'topic') delete updated.planningTopic;
   return updated;
  })) {
   $('aiResult').value = '';
   loadedTopic = undefined;
   if (activeFocus) {
    $('aiNotes').value = text;
    setFocus(undefined);
   }
   if (mode === 'article') {
    $('aiExcerpt').value = '';
    $('aiQuestion').value = '';
   }
   if (activeFocus || mode !== 'idea') hidePrompt();
   record = records.find(row => row.id === editingId);
   renderHistory(record);
   renderPlanningBasis();
   status(activeFocus ? '已保存并采用本次成果。可直接从选定方向创建选题。' :
    '已新增一条' + config.result + '，历史记录已保留。');
  } else status(activeFocus ? '保存失败，全部输入仍在。请确认方向或来源是否已在另一标签页修改。' :
   '保存失败，输入仍在。请确认条目仍属于当前账号。');
 };
 if (mode !== 'idea') return;
 const adopted = adoptedCreative(record);
 $('aiDirection').value = adopted.selectedDirection;
 $('aiNotes').value = adopted.notes;
 $('aiDiscussion').onchange = () => {
  if ($('aiNotes').value.trim() && !confirm('更换讨论会清除交接要点，保留方向供核对。继续？')) {
   $('aiDiscussion').value = discussionIndex;
   return;
  }
  $('aiNotes').value = '';
  showDiscussion();
  updatePreview();
  status('已选用这一来源。请核对方向并补充本轮交接要点。');
 };
 $('aiUseExcerpt').onclick = () => {
  const input = $('aiDiscussionText');
  const excerpt = input.value.slice(input.selectionStart, input.selectionEnd).trim();
  if (!excerpt) { status('请先在本轮回复中选择文字。'); return; }
  if ($('aiNotes').value.trim()) $('aiNotes').value += '\n' + excerpt;
  else $('aiNotes').value = excerpt;
  if (!$('aiDirection').value.trim()) $('aiDirection').value = excerpt.split(/\r?\n/)[0];
  updatePreview();
  status('已将所选文字带入交接要点。');
 };
 $('aiFocus').onclick = () => {
  const selection = readSelection();
  if (!selection.selectedDirection) { status('请先填写想深入的方向。'); return; }
  setFocus({selection, expected: adoptedCreative(record)});
  revealPrompt();
  status('请核对深入提示词。贴回交接卡后，可一次保存并采用。');
 };
 const persistDirection = async () => {
  const selection = readSelection();
  if (!selection.selectedDirection && (selection.notes || selection.index !== '')) {
   status('请填写选定方向，或清除讨论选择与交接要点。'); return false;
  }
  const expected = adoptedCreative(record);
  if (await saveCollaboration(row => withCreativeSelection(row, selection, expected))) {
   record = records.find(row => row.id === editingId);
   renderHistory(record);
   if (focus) setFocus({...focus, expected: adoptedCreative(record)});
   status(selection.selectedDirection ? '已保存选定方向。' : '已清除选定方向。');
   return true;
  }
  status('方向保存失败，输入仍在。若另一标签页已修改方向，请核对后再试。');
  return false;
 };
 $('aiSaveDirection').onclick = persistDirection;
 $('aiCreateTopic').onclick = async () => {
  if (!$('aiDirection').value.trim()) { status('请填写要发展的方向。'); return; }
  if (creativeSelectionDirty(record) && !await persistDirection()) return;
  const id = editingId;
  if (!await closeEditor()) return;
  await createTopicFromIdea(id);
 };
}

function creativeSelectionDirty(record) {
 if (!$('aiDirection')) return false;
 const adopted = adoptedCreative(record);
 const index = $('aiDiscussion').value;
 const discussion = index === '' ? null : record?.creativeDiscussions?.[Number(index)];
 return $('aiDirection').value.trim() !== adopted.selectedDirection ||
  $('aiNotes').value.trim() !== adopted.notes.trim() ||
  (discussion ? !discussion.id || discussion.id !== adopted.discussionId : !!adopted.discussionId);
}

function hasUnsavedCollaboration() {
 const current = records.find(row => row.id === editingId);
 return !!($('aiResult')?.value.trim() || creativeSelectionDirty(current));
}

function confirmDiscardCollaboration() {
 return !hasUnsavedCollaboration() || confirm('还有未保存的协作内容。继续并放弃这次输入？');
}

function saveCollaboration(change) {
 return editorAction(async () => {
  let updated;
  await writeStores([STORE], tx => withEditedRecord(tx, row => {
   updated = change(row);
   if (!updated) { tx.abort(); return; }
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


function validateWorkflowBackup(table, row, fields, lookup) {
 const isRecord = table === STORE;
 const isDraft = table === DRAFTS;
 const shape = (value, keys) => isObject(value) && keys.every(key => typeof value[key] === 'string');
 const topicShape = value => shape(value, ['title','angle','hook']);
 const optionalId = (value, key) => !Object.hasOwn(value,key) || validId(value[key]);
 const sourceRecord = (id, type) => {
  const source = lookup(STORE,id);
  if (source && (source.type !== type || source.accountId !== row.accountId)) {
   throw Error('历史来源类型不符或跨账号');
  }
  return source;
 };
 const creativeSource = value => {
  if (!shape(value,['title','body','direction','notes']) || !validId(value.ideaId) || !optionalId(value,'discussionId')) {
   throw Error('发散来源快照格式无效');
  }
  const idea = sourceRecord(value.ideaId,'idea');
  if (idea && value.discussionId && !idea.creativeDiscussions?.some(entry => entry.id === value.discussionId)) {
   throw Error('发散来源未找到对应讨论');
  }
 };
 const keys = ['creativeSelection','creativeSource','confirmedBriefId','planningTopic','sourceSnapshot'];
 if (isDraft && keys.some(key => Object.hasOwn(fields,key))) throw Error('交接资料必须独立于草稿表单字段');

 for (const history of [row.creativeDiscussions,row.planningBriefs]) {
  if (!history) continue;
  const ids = history.filter(item => Object.hasOwn(item,'id')).map(item => item.id);
  if (ids.some(id => !validId(id)) || new Set(ids).size !== ids.length) throw Error('讨论或策划版本 ID 无效或重复');
 }
 if (Object.hasOwn(row,'creativeSelection')) {
  const selected = row.creativeSelection;
  if (!isRecord || row.type !== 'idea' || !shape(selected,['selectedDirection','notes']) ||
      !optionalId(selected,'discussionId') || (!selected.selectedDirection.trim() && (selected.notes || selected.discussionId)) ||
      (selected.discussionId && !row.creativeDiscussions?.some(entry => entry.id === selected.discussionId))) {
   throw Error('采用的方向或讨论来源无效');
  }
 }
 if (Object.hasOwn(row,'creativeSource')) {
  if ((!isRecord && !isDraft) || row.type !== 'topic') throw Error('发散来源必须属于选题');
  creativeSource(row.creativeSource);
 }
 if (Object.hasOwn(row,'planningTopic') && (!isRecord || row.type !== 'topic' ||
     !topicShape(row.planningTopic) || !validId(row.planningTopic.title))) throw Error('待回填的选题依据格式无效');
 for (const brief of row.planningBriefs || []) {
  if (Object.hasOwn(brief,'topicSnapshot') && (!validId(brief.id) ||
      !topicShape(brief.topicSnapshot) || !validId(brief.topicSnapshot.title))) throw Error('策划的选题快照格式无效');
 }
 if (Object.hasOwn(row,'confirmedBriefId') && (!isRecord || row.type !== 'topic' || !validId(row.confirmedBriefId) ||
     !row.planningBriefs?.some(brief => brief.id === row.confirmedBriefId && brief.topicSnapshot))) {
  throw Error('当前采用的策划版本不存在或缺少选题依据');
 }
 if (!Object.hasOwn(row,'sourceSnapshot')) return;
 const snapshot = row.sourceSnapshot;
 if ((!isRecord && !isDraft) || row.type !== 'article' || !isObject(snapshot) || !validId(snapshot.topicId) ||
     !topicShape(snapshot.topic) || !optionalId(snapshot,'briefId') ||
     (Object.hasOwn(snapshot,'briefId') !== Object.hasOwn(snapshot,'briefText')) ||
     (snapshot.briefId && !validId(snapshot.briefText))) throw Error('文章来源快照格式无效');
 const topic = sourceRecord(snapshot.topicId,'topic');
 if (topic && snapshot.briefId) {
  const brief = topic.planningBriefs?.find(item => item.id === snapshot.briefId);
  if (!brief || brief.text !== snapshot.briefText || !sameJSON(brief.topicSnapshot,snapshot.topic)) {
   throw Error('文章来源快照与采用的策划不一致');
  }
 }
 if (Object.hasOwn(snapshot,'creativeSource')) creativeSource(snapshot.creativeSource);
}
