import type { ClarifyingQuestion as ClarifyingQuestionData } from '../lib/questions';
import { OrbIndicator } from './OrbIndicator';

interface ClarifyingQuestionProps {
  question: ClarifyingQuestionData;
  onSelectOption?: (option: string) => void;
}

/** Option buttons only fill the composer; they never send or write anything. */
export function ClarifyingQuestion({
  question,
  onSelectOption,
}: ClarifyingQuestionProps) {
  return (
    <div className="clarifying-question" role="group" aria-label="Clarifying question">
      <p className="clarifying-question-text">
        <span className="orb-inline">
          <OrbIndicator activity="waiting" size={16} />
        </span>
        {question.question}
      </p>
      <div className="clarifying-question-options">
        {question.options.map((option) => (
          <button
            key={option}
            type="button"
            className="clarifying-question-option"
            onClick={() => onSelectOption?.(option)}
          >
            {option}
          </button>
        ))}
      </div>
      <p className="clarifying-question-hint">Adds your choice to the message box — nothing is sent yet.</p>
    </div>
  );
}
