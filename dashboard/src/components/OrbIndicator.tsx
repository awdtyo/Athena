import { Orb, type OrbState } from '@yogesharc/thinking-orbs';

/**
 * Athena-facing activity names. Components describe what is happening in their own terms; this
 * wrapper owns the mapping to Thinking Orbs states so the look can change in one place.
 */
export type OrbActivity =
  | 'thinking'
  | 'generating'
  | 'searching'
  | 'reading'
  | 'waiting'
  | 'transcribing'
  | 'idle';

const ORB_STATE_BY_ACTIVITY: Record<OrbActivity, OrbState> = {
  thinking: 'reasoning',
  generating: 'working',
  searching: 'searching',
  reading: 'working',
  waiting: 'waiting',
  transcribing: 'working',
  idle: 'idle',
};

export interface OrbIndicatorProps {
  activity: OrbActivity;
  /** Width and height in px; the orb is tuned to read at 20. */
  size?: number;
  /**
   * Accessible name. Omit it when adjacent visible text already announces the state (for example
   * "Thinking…" or "Generating"), so screen readers hear the status once.
   */
  label?: string;
  className?: string;
  paused?: boolean;
}

/** Tinted by the surrounding text color; reduced motion is handled by the orb itself. */
export function OrbIndicator({
  activity,
  size = 20,
  label,
  className,
  paused = false,
}: OrbIndicatorProps) {
  return (
    <Orb
      state={ORB_STATE_BY_ACTIVITY[activity]}
      size={size}
      label={label}
      paused={paused}
      className={className ? `orb-indicator ${className}` : 'orb-indicator'}
    />
  );
}
