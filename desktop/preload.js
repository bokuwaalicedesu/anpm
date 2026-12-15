const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("anpmDesktop", {
  isElectron: true,
  openCortexWindow: () => ipcRenderer.invoke("anpm:open-cortex-window"),
  setAlwaysOnTop: (flag) => ipcRenderer.invoke("anpm:set-always-on-top", Boolean(flag)),
});
