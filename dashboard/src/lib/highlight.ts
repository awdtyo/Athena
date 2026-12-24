export interface HighlightToken {
  text: string;
  className?: string;
}

const LANGUAGE_ALIASES: Record<string, string> = {
  js: 'javascript',
  jsx: 'javascript',
  javascript: 'javascript',
  mjs: 'javascript',
  cjs: 'javascript',
  ts: 'typescript',
  tsx: 'typescript',
  typescript: 'typescript',
  py: 'python',
  python: 'python',
  sh: 'bash',
  bash: 'bash',
  shell: 'bash',
  zsh: 'bash',
  console: 'bash',
  json: 'json',
  jsonc: 'json',
  css: 'css',
  html: 'xml',
  xml: 'xml',
  svg: 'xml',
  sql: 'sql',
  yml: 'yaml',
  yaml: 'yaml',
  md: 'markdown',
  markdown: 'markdown',
  diff: 'diff',
  patch: 'diff',
  rs: 'rust',
  rust: 'rust',
  go: 'go',
  golang: 'go',
};

export function resolveLanguage(language: string | null | undefined): string | null {
  if (!language) {
    return null;
  }
  return LANGUAGE_ALIASES[language.trim().toLowerCase()] ?? null;
}

type Highlighter = {
  highlight: (code: string, options: { language: string; ignoreIllegals: boolean }) => { value: string };
};

let highlighterPromise: Promise<Highlighter> | null = null;

async function loadHighlighter(): Promise<Highlighter> {
  if (!highlighterPromise) {
    highlighterPromise = (async () => {
      const [core, javascript, typescript, python, bash, json, css, xml, sql, yaml, markdown, diff, rust, go] =
        await Promise.all([
          import('highlight.js/lib/core'),
          import('highlight.js/lib/languages/javascript'),
          import('highlight.js/lib/languages/typescript'),
          import('highlight.js/lib/languages/python'),
          import('highlight.js/lib/languages/bash'),
          import('highlight.js/lib/languages/json'),
          import('highlight.js/lib/languages/css'),
          import('highlight.js/lib/languages/xml'),
          import('highlight.js/lib/languages/sql'),
          import('highlight.js/lib/languages/yaml'),
          import('highlight.js/lib/languages/markdown'),
          import('highlight.js/lib/languages/diff'),
          import('highlight.js/lib/languages/rust'),
          import('highlight.js/lib/languages/go'),
        ]);
      const hljs = core.default;
      hljs.registerLanguage('javascript', javascript.default);
      hljs.registerLanguage('typescript', typescript.default);
      hljs.registerLanguage('python', python.default);
      hljs.registerLanguage('bash', bash.default);
      hljs.registerLanguage('json', json.default);
      hljs.registerLanguage('css', css.default);
      hljs.registerLanguage('xml', xml.default);
      hljs.registerLanguage('sql', sql.default);
      hljs.registerLanguage('yaml', yaml.default);
      hljs.registerLanguage('markdown', markdown.default);
      hljs.registerLanguage('diff', diff.default);
      hljs.registerLanguage('rust', rust.default);
      hljs.registerLanguage('go', go.default);
      return hljs;
    })();
  }
  return highlighterPromise;
}

const ENTITIES: Record<string, string> = {
  '&amp;': '&',
  '&lt;': '<',
  '&gt;': '>',
  '&quot;': '"',
  '&#x27;': "'",
  '&#39;': "'",
  '&#x60;': '`',
  '&#x3D;': '=',
};

function decodeEntities(text: string): string {
  return text.replace(/&(?:amp|lt|gt|quot|#x27|#39|#x60|#x3D);/g, (match) => ENTITIES[match] ?? match);
}

/**
 * highlight.js returns escaped HTML with `<span class="hljs-...">` wrappers.
 * We never inject HTML: this turns that flat, library-generated markup into a
 * small list of plain text tokens rendered as React spans.
 */
export function parseHighlightHtml(html: string): HighlightToken[] {
  const tokens: HighlightToken[] = [];
  const stack: string[] = [];
  const pattern = /<span class="([^"]+)">|<\/span>|([^<]+)/g;
  let match: RegExpExecArray | null;
  while ((match = pattern.exec(html)) !== null) {
    if (match[1] !== undefined) {
      stack.push(match[1]);
    } else if (match[2] !== undefined) {
      tokens.push({
        text: decodeEntities(match[2]),
        className: stack.length > 0 ? stack.join(' ') : undefined,
      });
    } else if (html.startsWith('</span>', match.index)) {
      stack.pop();
    }
  }
  return tokens;
}

export async function highlightToTokens(
  code: string,
  language: string | null | undefined,
): Promise<HighlightToken[] | null> {
  const resolved = resolveLanguage(language);
  if (!resolved) {
    return null;
  }
  const hljs = await loadHighlighter();
  try {
    const { value } = hljs.highlight(code, { language: resolved, ignoreIllegals: true });
    return parseHighlightHtml(value);
  } catch {
    return null;
  }
}
