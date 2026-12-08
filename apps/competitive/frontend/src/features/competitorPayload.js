import {
  normalizeParameterText,
  parameterItems,
} from "./competitorParameters.js";

export function competitorDraft(detail) {
  return {
    id: detail?.competitor?.id || "",
    versionId: detail?.selectedVersion?.id || "",
    brand: detail?.competitor?.brand || "",
    name: detail?.competitor?.name || "",
    model: detail?.competitor?.model || "",
    price: detail?.competitor?.price || "",
    dealer: detail?.competitor?.dealer || "",
    advantage: detail?.advantage || "",
    weakness: detail?.weakness || "",
    tactic: detail?.tactic || "",
    expires: detail?.competitor?.expires || "",
    competitorParameterText: parameterItems(detail?.parameters || []),
  };
}

export function competitorUpdatePayload(draft) {
  const payload = {
    versionId: String(draft?.versionId || ""),
    brand: String(draft?.brand || "").trim(),
    name: String(draft?.name || "").trim(),
    model: String(draft?.model || ""),
    price: String(draft?.price || ""),
    dealer: String(draft?.dealer || ""),
    advantage: String(draft?.advantage || ""),
    weakness: String(draft?.weakness || ""),
    tactic: String(draft?.tactic || ""),
    expires: String(draft?.expires || ""),
  };
  if (Array.isArray(draft?.competitorParameterText)) {
    payload.parameters = parameterItems(draft.competitorParameterText);
  } else {
    payload.competitorParameterText = normalizeParameterText(draft?.competitorParameterText);
  }
  return payload;
}

export function competitorPayloadKey(draft) {
  return JSON.stringify(competitorUpdatePayload(draft));
}

export function applyCompetitorUpdate(detail, result) {
  return {
    ...detail,
    competitor: result.competitor,
    advantage: result.advantage,
    weakness: result.weakness,
    tactic: result.tactic,
    parameters: result.parameters || [],
    selectedVersion: result.release || detail?.selectedVersion || null,
    history: result.version
      ? [result.version, ...(detail?.history || []).filter((item) => item.id !== result.version.id)]
      : detail?.history || [],
  };
}
