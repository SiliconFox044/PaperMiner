const { contextBridge } = require("electron");

contextBridge.exposeInMainWorld("paperMinerDesktop", {
  platform: process.platform,
});
