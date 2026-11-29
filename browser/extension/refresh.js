import { rulesFromBlocked } from "./lib.js";

/** One refresh: ask the helper, then replace the rules. On any error, keep the old rules. */
export async function refresh(api) {
  let resp;
  try { resp = await api.send({ cmd: "blocked" }); } catch { return "kept"; }
  const rules = rulesFromBlocked(resp, api.pageUrl);
  if (!rules) return "kept";
  const old = await api.getRules();
  await api.setRules({ removeRuleIds: old.map((r) => r.id), addRules: rules });
  await api.save({ blocked: resp, blockedAt: Date.now() });
  return "updated";
}
