import { api } from "../api";

export async function downloadEvidence(sessionId) {
  const packet = await api.getEvidencePackage(sessionId);
  const url = URL.createObjectURL(new Blob([JSON.stringify(packet, null, 2)], { type: "application/json;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `${sessionId}-交付证据.json`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
