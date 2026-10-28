'use strict';
const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('teaDesktop', Object.freeze({
  getInfo: () => ipcRenderer.invoke('tea:info'),
  openExternal: key => ipcRenderer.invoke('tea:open-external', key),
}));
