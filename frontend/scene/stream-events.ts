import type { components } from "../../shared/api";

type Api = components["schemas"];
export type SceneEvent =
  | Api["AgentCallStarted"] | Api["ToolCalled"] | Api["AgentMessage"]
  | Api["ValidationResult"] | Api["FallbackUsed"] | Api["EngineApplied"]
  | Api["DayAdvanced"] | Api["DecisionRequired"] | Api["DecisionApplied"]
  | Api["ReportProgress"] | Api["StreamError"];

export const streamEventNames = [
  "agent_call_started", "tool_called", "agent_message", "validation_result", "fallback_used",
  "engine_applied", "day_advanced", "decision_required", "decision_applied", "report_progress", "error",
] as const;

export type SceneRoom = "Business Floor" | "Ledger Room" | "Market Room" | "Mentor Office";

export function eventRoom(event: SceneEvent): SceneRoom {
  if ("agent" in event) return event.agent === "world" ? "Market Room" : "Mentor Office";
  switch (event.type) {
    case "decision_required": return "Market Room";
    case "report_progress": return "Mentor Office";
    case "day_advanced": return "Business Floor";
    default: return "Ledger Room";
  }
}

export function eventOwner(event: SceneEvent): string {
  if ("agent" in event) return event.agent === "world" ? "World" : "Coach";
  if (event.type === "decision_required") return "World";
  if (event.type === "report_progress") return "Coach";
  return "Munshi";
}
