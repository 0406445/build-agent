import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

/**
 * Build Chat 的助手消息：按 Markdown 渲染（GFM 表格/列表/代码块）。
 * 默认不启用原始 HTML，避免 XSS。
 */
export function BuildMarkdown({ content }: { content: string }) {
  return (
    <div className="build-markdown max-w-none break-words text-xs leading-5 text-neutral-800 dark:text-neutral-200">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          p: ({ children }) => <p className="my-1.5 break-words">{children}</p>,
          strong: ({ children }) => (
            <strong className="font-semibold text-neutral-900 dark:text-neutral-100">{children}</strong>
          ),
          em: ({ children }) => <em className="italic">{children}</em>,
          del: ({ children }) => <del className="line-through opacity-70">{children}</del>,
          h1: ({ children }) => (
            <h1 className="mb-1.5 mt-2 text-sm font-semibold text-neutral-900 dark:text-neutral-100">{children}</h1>
          ),
          h2: ({ children }) => (
            <h2 className="mb-1.5 mt-2 text-[13px] font-semibold text-neutral-900 dark:text-neutral-100">{children}</h2>
          ),
          h3: ({ children }) => (
            <h3 className="mb-1 mt-2 text-xs font-semibold text-neutral-900 dark:text-neutral-100">{children}</h3>
          ),
          ul: ({ children }) => <ul className="my-1.5 list-disc space-y-1 pl-4">{children}</ul>,
          ol: ({ children }) => <ol className="my-1.5 list-decimal space-y-1 pl-4">{children}</ol>,
          li: ({ children }) => <li className="break-words">{children}</li>,
          blockquote: ({ children }) => (
            <blockquote className="my-1.5 border-l-2 border-emerald-300 pl-2.5 text-neutral-600 dark:border-emerald-800 dark:text-neutral-400">
              {children}
            </blockquote>
          ),
          code: ({ className, children }) => {
            const block = Boolean(className) || String(children).includes("\n")
            if (block) {
              return (
                <code className="block whitespace-pre-wrap break-words font-mono text-[11px] leading-5">
                  {children}
                </code>
              )
            }
            return (
              <code className="rounded bg-neutral-100 px-1 py-0.5 font-mono text-[11px] text-emerald-800 dark:bg-neutral-800 dark:text-emerald-300">
                {children}
              </code>
            )
          },
          pre: ({ children }) => (
            <pre className="my-1.5 max-h-64 overflow-auto rounded-lg border border-neutral-200 bg-neutral-50 p-2.5 font-mono text-[11px] leading-5 text-neutral-700 dark:border-neutral-800 dark:bg-neutral-900/70 dark:text-neutral-300">
              {children}
            </pre>
          ),
          a: ({ href, children }) => (
            <a
              href={href}
              target="_blank"
              rel="noreferrer"
              className="text-emerald-700 underline underline-offset-2 hover:text-emerald-600 dark:text-emerald-300"
            >
              {children}
            </a>
          ),
          table: ({ children }) => (
            <div className="my-2 max-w-full overflow-auto">
              <table className="w-full border-collapse text-left text-[11px]">{children}</table>
            </div>
          ),
          th: ({ children }) => (
            <th className="border border-neutral-200 bg-neutral-50 px-2 py-1 font-medium dark:border-neutral-800 dark:bg-neutral-900">
              {children}
            </th>
          ),
          td: ({ children }) => (
            <td className="border border-neutral-200 px-2 py-1 align-top dark:border-neutral-800">{children}</td>
          ),
          hr: () => <hr className="my-2 border-neutral-200 dark:border-neutral-800" />,
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  )
}
