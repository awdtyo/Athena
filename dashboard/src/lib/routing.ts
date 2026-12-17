import type { ModelInfo } from '../api/types';

export const TASK_CATEGORY_LABELS: Readonly<Record<string, string>> = {
  everyday_conversation: 'Everyday conversation',
  reasoning: 'Reasoning',
  coding: 'Coding',
  research_analysis: 'Research & analysis',
  summarization: 'Summarization',
  tool_action_planning: 'Tool & action planning',
};

export function formatTaskCategory(category: string | null | undefined): string {
  if (!category) {
    return 'General';
  }
  return TASK_CATEGORY_LABELS[category] ?? category.replace(/_/g, ' ');
}

export function formatRouteMode(mode: string | null | undefined): string {
  switch (mode) {
    case 'auto':
      return 'Auto';
    case 'manual':
      return 'Manual';
    case 'temporary_override':
      return 'One-message override';
    case 'conversation_override':
      return 'Conversation override';
    default:
      return mode ? mode.replace(/_/g, ' ') : 'Unknown mode';
  }
}

export function formatHealthStatus(status: string | null | undefined): string {
  switch (status) {
    case 'healthy':
      return 'Healthy';
    case 'degraded':
      return 'Degraded';
    case 'cooldown':
      return 'Cooling down';
    case 'unknown':
    default:
      return 'unknown';
  }
}

export function formatAvailabilityReason(reason: string | null | undefined): string {
  switch (reason) {
    case 'model_disabled':
      return 'Model is disabled in the registry';
    case 'provider_disabled':
      return 'Provider is disabled in the registry';
    case 'missing_credentials':
      return 'Provider credentials are not configured';
    case 'cooldown':
      return 'Cooling down after a recent failure';
    case 'task_not_supported':
      return 'Does not support this task category';
    case 'missing_capability':
      return 'Missing required capabilities for this task';
    case 'model_not_found':
      return 'Model key was not found in the registry';
    case null:
    case undefined:
      return 'Available';
    default:
      return reason.replace(/_/g, ' ');
  }
}

export function formatCapability(capability: string): string {
  return capability.replace(/_/g, ' ');
}

export function modelShortLabel(
  models: ModelInfo[] | undefined,
  modelKey: string | null | undefined,
): string | null {
  if (!modelKey) {
    return null;
  }
  return models?.find((item) => item.key === modelKey)?.label ?? modelKey;
}

export function modelLabelFromIntelligence(
  models: ModelInfo[] | undefined,
  modelKey: string | null | undefined,
): string | null {
  if (!modelKey) {
    return null;
  }
  const model = models?.find((item) => item.key === modelKey);
  if (model) {
    return `${model.label} (${model.provider} / ${model.model_id})`;
  }
  return modelKey;
}

export function quotaLabel(quota: string | null | undefined): string {
  return quota && quota.trim() ? quota : 'unknown';
}
