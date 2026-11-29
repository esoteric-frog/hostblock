import { refresh } from "./refresh.js";

export const HOST = "io.github.esoteric_frog.hostblock";
const api = {
  pageUrl: chrome.runtime.getURL("realign.html"),
  send: (msg) => chrome.runtime.sendNativeMessage(HOST, msg),
  getRules: () => chrome.declarativeNetRequest.getDynamicRules(),
  setRules: (u) => chrome.declarativeNetRequest.updateDynamicRules(u),
  save: (o) => chrome.storage.local.set(o),
};
const run = () => refresh(api).catch(() => "kept");

chrome.runtime.onInstalled.addListener(run);
chrome.runtime.onStartup.addListener(run);
chrome.alarms.create("refresh", { periodInMinutes: 1 });
chrome.alarms.onAlarm.addListener((a) => { if (a.name === "refresh") run(); });
self.hbRefresh = run;   // lets the real-run harness trigger a refresh over CDP
