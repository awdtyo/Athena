import type { NextStep } from '../lib/nextSteps';

interface NextStepsProps {
  steps: NextStep[];
  onSelect: (prompt: string) => void;
  disabled?: boolean;
}

export function NextSteps({ steps, onSelect, disabled = false }: NextStepsProps) {
  if (steps.length === 0) {
    return null;
  }
  return (
    <div className="next-steps" role="group" aria-label="Suggested next steps">
      <span className="next-steps-label">Next</span>
      <div className="next-steps-list">
        {steps.map((step) => (
          <button
            key={step.id}
            type="button"
            className="next-step-chip"
            onClick={() => onSelect(step.prompt)}
            disabled={disabled}
          >
            {step.label}
          </button>
        ))}
      </div>
    </div>
  );
}
