import { memo } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';
import { Copy } from 'lucide-react';
import 'katex/dist/katex.min.css';

export const ChatMarkdown = memo(function ChatMarkdown({ text, streaming }: { text: string; streaming: boolean }) {
  if (streaming) return <div className="streaming-text">{text}<span className="typing" aria-label="Generating"/></div>;

  return <ReactMarkdown
    remarkPlugins={[remarkGfm, remarkMath]}
    rehypePlugins={[[rehypeKatex, { trust: false }]]}
    components={{
      a: ({ children }) => <span>{children}</span>,
      img: () => null,
      pre: ({ children }) => <div className="code-block">
        <div className="code-label">Code<button title="Copy code" onClick={event => {
          const code = event.currentTarget.closest('.code-block')?.querySelector('pre');
          if (code) void navigator.clipboard.writeText(code.textContent ?? '');
        }}><Copy size={13}/>Copy</button></div>
        <pre>{children}</pre>
      </div>,
    }}
  >{text || ' '}</ReactMarkdown>;
});
