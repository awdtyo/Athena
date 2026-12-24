import type {
  SetupChecklist,
  SetupChecklistGroup,
  SetupChecklistItem,
} from '../api/types';

export const CHECKLIST_GROUP_ORDER: readonly SetupChecklistGroup[] = [
  'required',
  'recommended',
  'optional',
];

export const CHECKLIST_GROUP_LABELS: Record<SetupChecklistGroup, string> = {
  required: 'Required',
  recommended: 'Recommended',
  optional: 'Optional',
};

export function checklistActionLabel(item: SetupChecklistItem): string {
  const { kind, target } = item.action;
  if (target === 'test-provider') return 'Test provider';
  if (target === 'confirm-timezone') return 'Confirm timezone';
  if (target === 'connect-google') return 'Connect Google';
  if (target === 'tasks:new') return 'Create a task';
  if (target === 'research') return 'Open research';
  if (target === 'settings:style-notes') return 'Edit style notes';
  if (target === 'settings:notifications') return 'Review notifications';
  if (target === 'settings') return 'Open settings';
  if (kind === 'focus') return 'Review';
  return 'Open';
}

function groupRank(group: SetupChecklistGroup): number {
  const index = CHECKLIST_GROUP_ORDER.indexOf(group);
  return index === -1 ? CHECKLIST_GROUP_ORDER.length : index;
}

export function sortChecklistItems(
  items: SetupChecklistItem[],
): SetupChecklistItem[] {
  return [...items].sort(
    (a, b) => groupRank(a.group) - groupRank(b.group) || a.step - b.step,
  );
}

export function nextChecklistSteps(
  items: SetupChecklistItem[],
  limit = 3,
): SetupChecklistItem[] {
  return sortChecklistItems(items.filter((item) => !item.complete)).slice(
    0,
    limit,
  );
}

export function checklistProgressText(checklist: SetupChecklist): string {
  const { completed_count, total_count, required_remaining } = checklist;
  const completeText = `${completed_count} of ${total_count} complete`;
  if (required_remaining > 0) {
    return `${required_remaining} required ${
      required_remaining === 1 ? 'step' : 'steps'
    } left · ${completeText}`;
  }
  return completeText;
}
