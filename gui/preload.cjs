const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("clipPipe", {
  workspaceInfo: () => ipcRenderer.invoke("workspace:info"),
  listEpisodes: () => ipcRenderer.invoke("episodes:list"),
  outputUrl: (file) => ipcRenderer.invoke("episode:outputUrl", file),
  openEntry: (page) => ipcRenderer.invoke("entry:open", page),
  onEntryNotes: (callback) => ipcRenderer.on("entry:notes", (_event, file) => callback(file)),
  stageActionSpecs: () => ipcRenderer.invoke("actions:specs"),
  decisionKinds: () => ipcRenderer.invoke("decision:kinds"),
  runStageAction: (request) => ipcRenderer.invoke("action:runStage", request),
  recordDecision: (request) => ipcRenderer.invoke("action:recordDecision", request),
  cancelAction: (runId) => ipcRenderer.invoke("action:cancel", runId),
  onActionOutput: (callback) => {
    const listener = (_event, message) => callback(message);
    ipcRenderer.on("action:output", listener);
    return () => ipcRenderer.removeListener("action:output", listener);
  },
  statusEpisode: (episodeDir) => ipcRenderer.invoke("episode:status", episodeDir),
  readPreviewPack: (episodeDir) => ipcRenderer.invoke("preview:read", episodeDir),
  setCompliance: (payload) => ipcRenderer.invoke("action:setCompliance", payload),
  registerMaterial: (payload) => ipcRenderer.invoke("action:registerMaterial", payload),
  patchThumbnail: (payload) => ipcRenderer.invoke("action:patchThumbnail", payload),
  initEditPack: (payload) => ipcRenderer.invoke("action:initEditPack", payload),
  validateEditPack: (payload) => ipcRenderer.invoke("action:validateEditPack", payload),
  addCutCandidate: (payload) => ipcRenderer.invoke("action:addCutCandidate", payload),
});
