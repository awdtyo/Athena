import { isValidElement } from 'react';
import type { ComponentPropsWithoutRef, ReactNode } from 'react';
import ReactMarkdown from 'react-markdown';
import rehypeSanitize, { defaultSchema } from 'rehype-sanitize';
import remarkGfm from 'remark-gfm';
import { CodeBlock } from './CodeBlock';

const schema = {
  ...defaultSchema,
  protocols: {
    ...(defaultSchema.protocols ?? {}),
    href: ['http', 'https', 'mailto'],
  },
  attributes: {
    ...defaultSchema.attributes,
    a: [...(defaultSchema.attributes?.a ?? []), 'target', 'rel'],
  },
};

const SAFE_LINK = /^(https?:\/\/|mailto:)/i;
const SAFE_IMAGE = /^https?:\/\//i;

function MarkdownLink({ href, children }: ComponentPropsWithoutRef<'a'>) {
  if (typeof href === 'string' && SAFE_LINK.test(href)) {
    return (
      <a href={href} target="_blank" rel="noopener noreferrer">
        {children}
      </a>
    );
  }
  return <span className="markdown-link-disabled">{children}</span>;
}

function MarkdownTable({ children }: ComponentPropsWithoutRef<'table'>) {
  return (
    <div className="markdown-table-wrap">
      <table>{children}</table>
    </div>
  );
}

/** Remote images are never fetched; they are offered as safe plain links instead. */
function MarkdownImage({ src, alt }: ComponentPropsWithoutRef<'img'>) {
  const label = alt?.trim() || 'Image';
  if (typeof src === 'string' && SAFE_IMAGE.test(src)) {
    return (
      <a
        href={src}
        target="_blank"
        rel="noopener noreferrer"
        className="markdown-image-link"
      >
        {label}
      </a>
    );
  }
  return <span className="markdown-image-fallback">{label}</span>;
}

function extractCode(children: ReactNode): { code: string; language: string | null } | null {
  if (!isValidElement<{ className?: string; children?: ReactNode }>(children)) {
    return null;
  }
  if (children.type !== 'code') {
    return null;
  }
  const className = children.props.className ?? '';
  const language = /language-([\w+-]+)/.exec(className)?.[1] ?? null;
  const raw = children.props.children;
  const code =
    typeof raw === 'string'
      ? raw
      : Array.isArray(raw)
        ? raw.map((part) => (typeof part === 'string' ? part : '')).join('')
        : '';
  return { code, language };
}

function MarkdownPre({ children }: ComponentPropsWithoutRef<'pre'>) {
  const extracted = extractCode(children);
  if (extracted) {
    return <CodeBlock code={extracted.code} language={extracted.language} />;
  }
  return <pre>{children}</pre>;
}

export function Markdown({ content }: { content: string }) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      rehypePlugins={[[rehypeSanitize, schema]]}
      components={{
        a: MarkdownLink,
        table: MarkdownTable,
        img: MarkdownImage,
        pre: MarkdownPre,
      }}
    >
      {content}
    </ReactMarkdown>
  );
}
