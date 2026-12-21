import type { ComponentPropsWithoutRef } from 'react';
import ReactMarkdown from 'react-markdown';
import rehypeSanitize, { defaultSchema } from 'rehype-sanitize';
import remarkGfm from 'remark-gfm';

const schema = {
  ...defaultSchema,
  attributes: {
    ...defaultSchema.attributes,
    a: [...(defaultSchema.attributes?.a ?? []), 'target', 'rel'],
    img: [...(defaultSchema.attributes?.img ?? []), 'loading', 'referrerPolicy'],
  },
};

function MarkdownLink({ href, children }: ComponentPropsWithoutRef<'a'>) {
  const external = typeof href === 'string' && /^https?:\/\//i.test(href);
  return external ? (
    <a href={href} target="_blank" rel="noreferrer noopener">
      {children}
    </a>
  ) : (
    <a href={href}>{children}</a>
  );
}

function MarkdownTable({ children }: ComponentPropsWithoutRef<'table'>) {
  return (
    <div className="markdown-table-wrap">
      <table>{children}</table>
    </div>
  );
}

function MarkdownImage({ src, alt }: ComponentPropsWithoutRef<'img'>) {
  return (
    <img
      src={src}
      alt={alt ?? ''}
      loading="lazy"
      referrerPolicy="no-referrer"
    />
  );
}

export function Markdown({ content }: { content: string }) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      rehypePlugins={[[rehypeSanitize, schema]]}
      components={{ a: MarkdownLink, table: MarkdownTable, img: MarkdownImage }}
    >
      {content}
    </ReactMarkdown>
  );
}
