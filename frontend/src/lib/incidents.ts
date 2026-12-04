import type { Incident } from "./types";

export function isOpenIncident(incident: Incident) {
  return incident.status === "open" || incident.status === "escalated";
}
