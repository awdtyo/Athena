import { useEffect, useId, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { highlightToTokens, resolveLanguage } from '../lib/highlight';
import type { HighlightToken } from '../lib/highlight';
import { CheckIcon, CopyIcon } from './Icons';

interface CodeBlockProps {
  code: string;
  language: string | null;
}

type CopyState = 'idle' | 'copied' | 'failed';

export function CodeBlock({ code, language }: CodeBlockProps) {
  const [highlight, setHighlight] = useState<{ code: string; tokens: HighlightToken[] } | null>(null);
  const [copyState, setCopyState] = useState<CopyState>('idle');
  const timerRef = useRef<number | null>(null);
  const regionId = useId();
  const resolvedLanguage = resolveLanguage(language);

  useEffect(() => {
    if (!resolvedLanguage) {
      return;
    }
    let cancelled = false;
    void highlightToTokens(code, resolvedLanguage)
      .then((tokens) => {
        if (cancelled || !tokens) {
          return;
        }
        setHighlight({ code, tokens });
      })
      .catch(() => {
        /* Highlighting is decorative: fall back to plain text. */
      });
    return () => {
      cancelled = true;
    };
  }, [code, resolvedLanguage]);

  useEffect(
    () => () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
    },
    [],
  );

  const handleCopy = async () => {
    let next: CopyState = 'failed';
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(code.replace(/\n$/, ''));
        next = 'copied';
      }
    } catch {
      next = 'failed';
    }
    setCopyState(next);
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
    }
    timerRef.current = window.setTimeout(() => setCopyState('idle'), 1600);
  };

  const tokens = highlight && highlight.code === code ? highlight.tokens : null;
  const label = language ? language.toLowerCase() : 'code';

  const body: ReactNode = tokens
    ? tokens.map((token, index) =>
        token.className ? (
          <span key={index} className={token.className}>
            {token.text}
          </span>
        ) : (
          token.text
        ),
      )
    : code;

  const copyLabel =
    copyState === 'copied' ? 'Copied' : copyState === 'failed' ? 'Copy failed' : 'Copy code';

  return (
    <div className="code-block">
      <div className="code-block-head">
        <span className="code-block-lang">{label}</span>
        <button
          type="button"
          className={`code-copy-button ${copyState !== 'idle' ? 'is-done' : ''}`}
          onClick={() => void handleCopy()}
          aria-label={copyState === 'copied' ? 'Code copied' : 'Copy code'}
          title="Copy code"
        >
          {copyState === 'copied' ? <CheckIcon size={13} /> : <CopyIcon size={13} />}
          <span>{copyLabel}</span>
        </button>
      </div>
      <pre className="code-block-pre" tabIndex={0} aria-label={`${label} code`}>
        <code className={resolvedLanguage ? `language-${resolvedLanguage}` : undefined}>
          {body}
        </code>
      </pre>
      <span className="sr-only" id={regionId} role="status" aria-live="polite">
        {copyState === 'copied' ? 'Code copied to clipboard' : copyState === 'failed' ? 'Could not copy code' : ''}
      </span>
    </div>
  );
}
