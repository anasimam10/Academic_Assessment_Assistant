"use client";

import React, { Component, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";

interface AgentMarkdownProps {
  content: string;
}

/**
 * Normalize common LLM formatting/escaping quirks outside code spans and fenced blocks:
 * - Convert CRLF/CR line endings to LF.
 * - Convert literal escaped `\n` sequences when clearly acting as prose line breaks
 *   (avoiding LaTeX commands like `\neq`, `\nu`, `\nabla`, `\notin`, `\newline`).
 * - Convert LaTeX `\[ ... \]` and `\( ... \)` delimiters into `$$...$$` and `$...$`
 *   so remark-math parses them reliably.
 * - Ensure standalone `---` / `***` / `___` thematic breaks have a preceding blank line
 *   so CommonMark does not turn the preceding paragraph into a Setext heading.
 * - Ensure `###` headings and block `$$` lines have clean spacing around them.
 */
export function normalizeAgentMarkdown(raw: string): string {
  if (!raw) return "";

  const text = raw.replace(/\r\n?/g, "\n");

  // Split by fenced code blocks (even if unclosed at EOF) and inline code spans
  // so code examples are never modified.
  const segments = text.split(/(```[\s\S]*?(?:```|$)|`[^`\n]+`)/g);

  return segments
    .map((segment, index) => {
      // Odd indices are fenced code blocks or inline code spans
      if (index % 2 === 1) {
        return segment;
      }

      let out = segment;

      // Convert literal double-escaped newlines (`\n` as two characters) when NOT followed
      // by lowercase letters that start LaTeX commands (\neq, \nu, \notin, \nabla, \newline, etc.).
      out = out.replace(/\\n(?![a-z])/g, "\n");

      // Convert LaTeX display math delimiters \[ ... \] to $$ ... $$
      out = out.replace(/\\\[([\s\S]*?)\\\]/g, (_match, expr: string) => {
        const trimmed = expr.trim();
        return `\n\n$$\n${trimmed}\n$$\n\n`;
      });

      // Convert LaTeX inline math delimiters \( ... \) to $...$
      out = out.replace(/\\\(([\s\S]*?)\\\)/g, (_match, expr: string) => {
        const trimmed = expr.trim();
        return trimmed ? `$${trimmed}$` : "";
      });

      // Prevent `paragraph\n---` from being misparsed as a Setext H2 heading.
      const lines = out.split("\n");
      const fixedLines: string[] = [];
      for (let i = 0; i < lines.length; i++) {
        const current = lines[i];
        const prev = fixedLines.length > 0 ? fixedLines[fixedLines.length - 1] : "";
        const isRule = /^\s*(?:---+|\*\*\*+|___+)\s*$/.test(current);
        const isHeading = /^\s*#{1,6}\s+/.test(current);

        if (isRule && prev.trim() !== "") {
          fixedLines.push("");
        } else if (isHeading && prev.trim() !== "" && !/^\s*#{1,6}\s+/.test(prev)) {
          fixedLines.push("");
        }

        fixedLines.push(current);
      }

      out = fixedLines.join("\n");

      // Collapse 3+ consecutive blank lines down to 2 for balanced vertical rhythm.
      out = out.replace(/\n{3,}/g, "\n\n");

      return out;
    })
    .join("");
}

const markdownComponents: Components = {
  h1: ({ children }) => (
    <h1 className="mb-3 mt-5 font-serif text-xl font-semibold leading-snug text-charcoal first:mt-0">
      {children}
    </h1>
  ),
  h2: ({ children }) => (
    <h2 className="mb-2.5 mt-5 border-b border-border/70 pb-1 font-serif text-lg font-semibold leading-snug text-charcoal first:mt-0">
      {children}
    </h2>
  ),
  h3: ({ children }) => (
    <h3 className="mb-2 mt-4 font-serif text-base font-semibold leading-snug text-charcoal first:mt-0">
      {children}
    </h3>
  ),
  h4: ({ children }) => (
    <h4 className="mb-1.5 mt-3 text-sm font-semibold leading-snug text-charcoal first:mt-0">
      {children}
    </h4>
  ),
  p: ({ children }) => (
    <p className="my-2.5 leading-relaxed text-charcoal first:mt-0 last:mb-0">
      {children}
    </p>
  ),
  ul: ({ children }) => (
    <ul className="my-2.5 list-disc space-y-1.5 pl-5 leading-relaxed text-charcoal">
      {children}
    </ul>
  ),
  ol: ({ children }) => (
    <ol className="my-2.5 list-decimal space-y-1.5 pl-5 leading-relaxed text-charcoal">
      {children}
    </ol>
  ),
  li: ({ children }) => (
    <li className="pl-0.5 leading-relaxed [&>p]:my-1 [&>ul]:my-1.5 [&>ol]:my-1.5">
      {children}
    </li>
  ),
  strong: ({ children }) => (
    <strong className="font-semibold text-charcoal">{children}</strong>
  ),
  em: ({ children }) => <em className="italic">{children}</em>,
  hr: () => <hr className="my-5 border-0 border-t border-border" />,
  blockquote: ({ children }) => (
    <blockquote className="my-3 rounded-r-sm border-l-2 border-accent bg-sidebar/70 px-4 py-2 text-charcoal/90 [&>p]:my-1">
      {children}
    </blockquote>
  ),
  a: ({ href, children }) => (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="font-medium text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
    >
      {children}
    </a>
  ),
  table: ({ children }) => (
    <div className="my-4 overflow-x-auto rounded-sm border border-border">
      <table className="w-full border-collapse text-left text-xs leading-normal">
        {children}
      </table>
    </div>
  ),
  thead: ({ children }) => (
    <thead className="border-b border-border bg-sidebar text-charcoal">
      {children}
    </thead>
  ),
  tbody: ({ children }) => <tbody className="divide-y divide-border">{children}</tbody>,
  tr: ({ children }) => <tr className="bg-surface even:bg-canvas/60">{children}</tr>,
  th: ({ children }) => (
    <th className="px-3 py-2 font-semibold text-charcoal">{children}</th>
  ),
  td: ({ children }) => <td className="px-3 py-2 align-top text-charcoal">{children}</td>,
  pre: ({ children }) => (
    <pre className="my-3 overflow-x-auto rounded-sm border border-border bg-sidebar p-3.5 font-mono text-xs leading-relaxed text-charcoal [&>code]:border-0 [&>code]:bg-transparent [&>code]:p-0 [&>code]:text-inherit">
      {children}
    </pre>
  ),
  code: ({ className, children }) => {
    const isBlock = Boolean(className && className.includes("language-"));
    if (isBlock) {
      return <code className={className}>{children}</code>;
    }
    return (
      <code className="rounded-sm border border-border/70 bg-sidebar px-1.5 py-0.5 font-mono text-[0.85em] text-charcoal">
        {children}
      </code>
    );
  },
};

interface ErrorBoundaryState {
  hasError: boolean;
}

class MarkdownErrorBoundary extends Component<
  { fallback: string; children: ReactNode },
  ErrorBoundaryState
> {
  constructor(props: { fallback: string; children: ReactNode }) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { hasError: true };
  }

  componentDidUpdate(prevProps: { fallback: string }) {
    if (prevProps.fallback !== this.props.fallback && this.state.hasError) {
      this.setState({ hasError: false });
    }
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="whitespace-pre-wrap text-sm leading-relaxed text-charcoal">
          {this.props.fallback}
        </div>
      );
    }
    return this.props.children;
  }
}

export function AgentMarkdown({ content }: AgentMarkdownProps) {
  const normalized = normalizeAgentMarkdown(content);

  return (
    <MarkdownErrorBoundary fallback={content}>
      <div className="agent-markdown max-w-none text-sm text-charcoal">
        <ReactMarkdown
          remarkPlugins={[remarkGfm, remarkMath]}
          rehypePlugins={[[rehypeKatex, { throwOnError: false, strict: "ignore" }]]}
          components={markdownComponents}
        >
          {normalized}
        </ReactMarkdown>
      </div>
    </MarkdownErrorBoundary>
  );
}
