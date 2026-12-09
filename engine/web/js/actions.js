import { saveUnitReview } from './api.js';
import { postWorkshop } from './api.js';
import { views } from './bindings.js';
import {
  openCompareModal,
  openFastReview,
  openZoomEl,
  refreshFastReviewIfOpen,
  selectFastReviewVer,
  showHandoff,
  toggleSafeZone,
} from './modals.js';
import { openScribble } from './scribble.js';
import { byId, chooseVersion, copyText, getCachedAnalysis, session } from './store.js';
import {
  applyReferenceDirection,
  captureReplicaDraft,
  chooseReferenceRoute,
  createReplicaFromBreakdown,
  saveReplicaConfig,
  selectReferenceFile,
  updateDecisionField,
} from './views/adaptation.js';
import {
  confirmMediaDelete,
  dragLeave,
  dragOver,
  dropImage,
  dropReferenceVideo,
  requestTreatmentRematchUi,
  selectTreatmentProposal,
  uploadImage,
  uploadMarkup,
  uploadReferenceVideo,
} from './views/assets.js';
import { confirmOutlineUi, createBlankOutline } from './views/blueprint.js';
import {
  confirmBreakdownFactsUi,
  jumpToShotInBreakdown,
  saveBreakdownInlineEdits,
  saveBreakdownMarkdownEdit,
  seekReferenceVideo,
  toggleBdSection,
} from './views/breakdown-editor.js';
import {
  openUnitInspector,
  renderDirector,
  renderInspector,
  selectDirectorUnit,
  selectDirectorVersion,
  batchApproveGreenShotsUi,
  deleteUnitMarkupUi,
  selectInspectorVersion,
  toggleUnitMarkupUi,
} from './views/director.js';
import { copyUnitPromptCn } from './views/ledger.js';
import {
  openMakingTools,
  readLatest,
  readerCompare,
  readerConfirm,
  readerHistory,
  readerReferences,
} from './views/reader.js';
import { assembleEpisodeUi, batchApproveGreenVideosUi, copyVideoSummary, runVideoLint, selectVideoAct, submitVideoReview, syncClipFeedbackUi } from './views/videos.js';
import { renderScriptRoom } from './views/workshop.js';
import {
  addOutlineBeat,
  addOutlineRow,
  collectBriefFromDom,
  collectOutlineFromDom,
  dialogueHelp,
  lockProjectScript,
  openVersionDiff,
  readScriptVersion,
  removeOutlineItem,
  saveProjectScript,
  toggleScriptEdit,
} from './views/workshop-editor.js';

const actions = {
  openZoomEl: (element) => openZoomEl(element),
  selectFastReviewVer: (element) => selectFastReviewVer(element.dataset.version),
  openUnitInspector: (element) => openUnitInspector(element.dataset.unit),
  copyReplicaHandoff: () => copyText(session.projectData.reference_replica?.handoff_prompt || '', '已复制原片改编/复刻指令给对话中的 AI 助手'),
  chooseReferenceRoute: () => chooseReferenceRoute('free'),
  captureReplicaDraft: () => captureReplicaDraft(),
  saveReplicaConfig: () => saveReplicaConfig(session.selectedRefFile, { confirm: false }),
  createReplicaFromBreakdown: () => createReplicaFromBreakdown(session.selectedRefFile),
  jumpToShotInBreakdown: (element) => jumpToShotInBreakdown(element.dataset.shotId),
  selectReferenceFile: (element) => selectReferenceFile(element.dataset.reference),
  showHandoff: () => showHandoff(getCachedAnalysis(session.selectedRefFile)?.handoff_prompt || views.computeNextStep().prompt),
  saveBreakdownInlineEdits: () => saveBreakdownInlineEdits(session.selectedRefFile),
  copyReport: () => copyText(getCachedAnalysis(session.selectedRefFile)?.report || '', '已复制完整 Markdown 拉片报告'),
  saveBreakdownMarkdownEdit: () => saveBreakdownMarkdownEdit(session.selectedRefFile),
  confirmBreakdownFactsUi: () => confirmBreakdownFactsUi(session.selectedRefFile),
  seekReferenceVideo: (element) => seekReferenceVideo(Number(element.dataset.seconds)),
  save_brief: () => postWorkshop({action:'save_brief',brief:collectBriefFromDom()},'创作简报已保存'),
  async handoffBrief() {
    const result = await postWorkshop({action: 'save_brief', brief: collectBriefFromDom()});
    if (result) await copyText(result.handoff_prompts.outline, '已保存简报并复制指令，粘贴给对话中的 AI 助手 即可生成大纲');
  },
  createBlankOutline: () => createBlankOutline(),
  copyOutlineHandoff: () => copyText(session.projectData.script_workshop.handoff_prompts.outline,'已复制给对话中的 AI 助手 的蓝图起草指令'),
  confirmOutlineUi: () => confirmOutlineUi(),
  addOutlineBeat: (element) => addOutlineBeat(Number(element.dataset.actIndex)),
  save_outline: () => postWorkshop({action:'save_outline',outline:collectOutlineFromDom()},'故事蓝图已保存'),
  async handoffOutline() {
    const result = await postWorkshop({action: 'save_outline', outline: collectOutlineFromDom()});
    if (result) await copyText(result.handoff_prompts.script, '已保存蓝图并复制指令，发给对话中的 AI 助手 即可生成完整拍摄剧本');
  },
  toggleScriptEdit: () => toggleScriptEdit(),
  accept_candidate: (element) => postWorkshop({action:'accept_candidate',draft_id:element.dataset.draftId},'已采用这版剧本，请审阅后锁本'),
  copyDraft: () => copyText(session.projectData.script_workshop.pending_draft?.content || session.projectData.script_workshop.saved_draft?.content, '已复制剧本全文'),
  copyRevisionRequest: () => copyText(session.projectData.script_workshop.handoff_prompts.script + '\n本次局部修改范围：' + (byId('wsReviseScope')?.value||'full') + '\n修改意见：' + (byId('wsReviseNote')?.value||''),'已复制定向改稿指令给对话中的 AI 助手'),
  openVersionDiff: () => openVersionDiff(),
  readScriptVersion: () => readScriptVersion(),
  restore_version: () => postWorkshop({action:'restore_version',version_id:byId('wsDiffLeft').value},'已回退到所选历史版本'),
  saveProjectScript: () => saveProjectScript(),
  openReferenceImport: () => byId('refImportDialog').showModal(),
  lockProjectScript: () => lockProjectScript(),
  copyScript: () => copyText(session.projectData.script_pack?.content || '', '已复制完整剧本原文'),
  toggleSafeZone: () => toggleSafeZone(),
  runVideoLint: () => runVideoLint(),
  copyVideoSummary: () => copyVideoSummary(),
  copyUnitPromptCn: (element) => copyUnitPromptCn(element.closest('[data-unit]').dataset.unit),
  selectInspectorVersion: (element) => selectInspectorVersion(element.dataset.version),
  dragOver: (element, event) => dragOver(event,element),
  dragLeave: (element) => dragLeave(element),
  dropImage: (element, event) => dropImage(event,element.closest('[data-unit]').dataset.unit,element),
  uploadImage: (element) => uploadImage(element.closest('[data-unit]').dataset.unit,element.files[0]),
  uploadMarkup: (element) => uploadMarkup(element.closest('[data-unit]').dataset.unit,element.files[0]),
  selectDirectorVersion: (element) => selectDirectorVersion(element.dataset.version),
  openUnitInspectorCurrent: () => openUnitInspector(session.directorUnit),
  openScribble: () => openScribble(session.directorUnit,chooseVersion(session.projectData.manifest.units[session.directorUnit], session.directorVersion)?.file),
  openCompareModal: () => openCompareModal(session.directorUnit),
  openFastReview: () => openFastReview(session.directorUnit),
  selectDirectorUnit: (element) => selectDirectorUnit(element.dataset.shot),
  confirmMediaDelete: (element) => confirmMediaDelete(element.dataset.file),
  readerReferences: () => readerReferences(),
  readerHistory: () => readerHistory(),
  readLatest: () => readLatest(),
  readerCompare: () => readerCompare(),
  readerConfirm: () => readerConfirm(),
  openMakingTools: () => openMakingTools(),
  dropReferenceVideo: (element, event) => dropReferenceVideo(event,element),
  uploadReferenceVideo(element) {
    uploadReferenceVideo(element.files[0]);
    element.value = '';
  },
  setWorkshopStep(element) {
    return postWorkshop({action: "set_step", step: Number(element.dataset.step)});
  },
  addOutlineRow: (element) => addOutlineRow(element.dataset.rowKind),
  removeOutlineRow: (element) => removeOutlineItem(element.dataset.rowKind, Number(element.dataset.index)),
  toggleBreakdownSection: (element) => toggleBdSection(element.dataset.section, element.open),
  reviewVideo(element) {
    return submitVideoReview(element, element.dataset.verdict);
  },
  applyReferenceDirection(element) {
    return applyReferenceDirection(element.dataset.directionId, element.dataset.overwrite === "true");
  },
  editDecision(element) {
    const field = element.dataset.field;
    updateDecisionField(element.dataset.decisionId, field, element.value, field === "action");
  },
  closeDialog: (element) => element.closest("dialog").close(),
  showCandidateTab(element) {
    session.workshopCandidateTab = element.dataset.tab;
    renderScriptRoom();
  },
  toggleFactConfirmation() {
    session.bdFactFormOpen = !session.bdFactFormOpen;
    if (!session.bdFactFormOpen) session.bdFactDirty = false;
    renderScriptRoom();
  },
  closeFactConfirmation() {
    session.bdFactFormOpen = false;
    session.bdFactDirty = false;
    renderScriptRoom();
  },
  markFactsEdited: () => session.bdFactDirty = true,
  toggleStructuredEditor() {
    session.breakdownMdMode = false;
    session.breakdownEditMode = !session.breakdownEditMode;
    if (session.breakdownEditMode) {
      session.bdSectionOpen.t1 = true;
      session.bdSectionOpen.t2 = true;
    }
    renderScriptRoom();
  },
  toggleMarkdownEditor() {
    session.breakdownEditMode = false;
    session.breakdownMdMode = !session.breakdownMdMode;
    renderScriptRoom();
  },
  closeMarkdownEditor() {
    session.breakdownMdMode = false;
    renderScriptRoom();
  },
  dismissDirectionNotice() {
    session.preservedCustomNotice = null;
    renderScriptRoom();
  },
  updateDialogueHelp(element) {
    captureReplicaDraft();
    byId('repDialogueHelp').textContent = dialogueHelp[element.value];
  },
  closeReferenceDrawer() {
    session.refDrawerOpen = false;
    renderScriptRoom();
  },
  toggleReferenceDrawer() {
    session.refDrawerOpen = !session.refDrawerOpen;
    renderScriptRoom();
  },
  selectBriefReference(element) {
    session.projectData.script_workshop.brief.reference_file=element.value;
    renderScriptRoom();
  },
  toggleDirectorComparison() {
    session.directorReplicaCompare = !session.directorReplicaCompare;
    renderDirector();
  },
  selectComparisonShot(element) {
    session.directorReplicaRefId = element.value;
    renderDirector();
    if (session.inspectedUnit) renderInspector();
  },
  readAppendDraft: () => readLatest(true),
  reviewAllShots: () => openFastReview(),
  inspectHero: () => openUnitInspector('HERO-LOOKDEV'),
  closeVersionDiff() {
    session.workshopVersionDiff = null;
    renderScriptRoom();
  },
  editFormalScript: () => toggleScriptEdit(true),
  confirmReplicaConfig: () => saveReplicaConfig(session.selectedRefFile, { confirm: true, goWorkshop: true }),
  selectReferenceRoute: (element) => chooseReferenceRoute(element.dataset.route),
  openScriptMode: (element) => {
    const mode = element.dataset.scriptMode || 'reading';
    if (mode === 'reading') { session.makingTools = false; views.renderScriptRoom(); }
    else { views.scriptPage(mode === 'breakdown' ? 'breakdown' : 'workshop'); }
  },
  selectTreatment: (element) => selectTreatmentProposal(element.dataset.proposalId),
  requestTreatmentRematch: () => requestTreatmentRematchUi(),
  copyTreatmentRematchHandoff: () => copyText(session.projectData?.manifest?.treatments?.rematch_handoff_prompt || '', '已复制第 2 轮混搭样片重出指令'),
  toggleUnitMarkup: (element) => toggleUnitMarkupUi(element.dataset.unit, element.dataset.file),
  deleteUnitMarkup: (element) => deleteUnitMarkupUi(element.dataset.unit, element.dataset.file),
  batchApproveGreenShots: () => batchApproveGreenShotsUi(),
  selectVideoAct: (element) => selectVideoAct(element.value),
  batchApproveGreenVideos: () => batchApproveGreenVideosUi(),
  syncClipFeedback: (element) => syncClipFeedbackUi(element),
  quickApproveCandidate: async (element) => {
    const uid = element.dataset.unit;
    const u = session.projectData?.manifest?.units?.[uid];
    const preservedNote = document.getElementById('note-' + uid)?.value ?? document.getElementById('frNote')?.value ?? u?.review_note ?? '';
    const ok = await saveUnitReview(uid, 'approved', element.dataset.version, preservedNote, null);
    if (ok) refreshFastReviewIfOpen();
  },
  assembleEpisode: () => assembleEpisodeUi(),
  openBreakdown: () => views.scriptPage('breakdown'),
  removeOutlineBeat: (element) => removeOutlineItem('beat',Number(element.dataset.actIndex),Number(element.dataset.beatIndex)),
};

export function bindActions() {
  for (const type of ['click','change','input','toggle','drop','dragover','dragleave']) {
    const attribute = type === 'click' ? 'data-action' : 'data-' + type + '-action';
    document.addEventListener(type, event => {
      const element = event.target.closest?.('[' + attribute + ']');
      if (!element || (type === 'toggle' && element !== event.target)) return;
      const name = element.getAttribute(attribute);
      if (Object.hasOwn(actions, name)) actions[name](element, event);
    }, type === 'toggle');
  }
}
