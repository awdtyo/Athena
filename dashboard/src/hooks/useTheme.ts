import { useCallback, useEffect, useState } from 'react';

export type Theme = 'light' | 'dark' | 'auto';
export type ResolvedTheme = 'light' | 'dark';

const THEME_KEY = 'athena.theme';
const THEME_COLORS: Record<ResolvedTheme, string> = {
  dark: '#0c1211',
  light: '#f4f3ee',
};

function readStoredTheme(): Theme {
  try {
    const stored = window.localStorage.getItem(THEME_KEY);
    if (stored === 'light' || stored === 'dark' || stored === 'auto') {
      return stored;
    }
  } catch {
    // Ignore unavailable storage.
  }
  return 'dark';
}

function systemTheme(): ResolvedTheme {
  if (
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-color-scheme: light)').matches
  ) {
    return 'light';
  }
  return 'dark';
}

function resolve(theme: Theme): ResolvedTheme {
  return theme === 'auto' ? systemTheme() : theme;
}

export function useTheme(): {
  theme: Theme;
  resolvedTheme: ResolvedTheme;
  setTheme: (theme: Theme) => void;
  toggleTheme: () => void;
} {
  const [theme, setThemeState] = useState<Theme>(readStoredTheme);
  const [resolvedTheme, setResolvedTheme] = useState<ResolvedTheme>(() =>
    resolve(readStoredTheme()),
  );

  useEffect(() => {
    const apply = () => {
      const next = resolve(theme);
      setResolvedTheme(next);
      document.documentElement.dataset.theme = theme;
      const metas = document.querySelectorAll<HTMLMetaElement>(
        'meta[name="theme-color"]',
      );
      metas.forEach((meta, index) => {
        if (index === 0) {
          meta.removeAttribute('media');
          meta.setAttribute('content', THEME_COLORS[next]);
        } else {
          meta.remove();
        }
      });
    };
    apply();
    try {
      window.localStorage.setItem(THEME_KEY, theme);
    } catch {
      // Theme still applies for this visit even if storage is blocked.
    }
    if (theme !== 'auto' || typeof window.matchMedia !== 'function') {
      return;
    }
    const query = window.matchMedia('(prefers-color-scheme: light)');
    query.addEventListener('change', apply);
    return () => query.removeEventListener('change', apply);
  }, [theme]);

  const setTheme = useCallback((next: Theme) => {
    setThemeState(next);
  }, []);

  const toggleTheme = useCallback(() => {
    setThemeState((current) => {
      const currentResolved = resolve(current);
      return currentResolved === 'dark' ? 'light' : 'dark';
    });
  }, []);

  return { theme, resolvedTheme, setTheme, toggleTheme };
}
