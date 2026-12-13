import Markdown, { defaultUrlTransform } from "react-markdown";
import { cn } from "@/lib/utils";

function safeMarkdownUrl(url: string): string {
  const cleaned = defaultUrlTransform(url).trim();
  if (!cleaned) {
    return "";
  }
  if (cleaned.startsWith("#")) {
    return cleaned;
  }
  try {
    const parsed = new URL(cleaned, "https://example.invalid");
    if (
      parsed.protocol === "http:" ||
      parsed.protocol === "https:" ||
      parsed.protocol === "mailto:"
    ) {
      return cleaned;
    }
  } catch {
    return "";
  }
  return "";
}

/**
 * Renders untrusted brief, report, and usage Markdown without raw HTML plugins.
 * HTML nodes inside Markdown are ignored/escaped by react-markdown by default,
 * and unsafe URI schemes (such as javascript: or data:) are stripped.
 */
export function SafeMarkdown({
  content,
  className,
}: {
  content: string;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "space-y-2.5 text-xs leading-relaxed text-text-primary [&_code]:rounded [&_code]:border [&_code]:border-border [&_code]:bg-surface-secondary [&_code]:px-1 [&_code]:py-0.5 [&_code]:font-mono [&_code]:text-[11px] [&_h1]:text-sm [&_h1]:font-medium [&_h1]:text-text-primary [&_h2]:mt-4 [&_h2]:border-b [&_h2]:border-border [&_h2]:pb-1 [&_h2]:text-xs [&_h2]:font-medium [&_h3]:text-xs [&_h3]:font-medium [&_li]:ml-4 [&_li]:list-disc [&_p]:text-text-secondary [&_strong]:font-medium [&_strong]:text-text-primary [&_table]:w-full [&_table]:border-collapse [&_table]:text-xs [&_td]:border [&_td]:border-border [&_td]:px-2.5 [&_td]:py-1.5 [&_th]:border [&_th]:border-border [&_th]:bg-surface-secondary [&_th]:px-2.5 [&_th]:py-1.5 [&_th]:text-left",
        className,
      )}
    >
      <Markdown
        skipHtml
        urlTransform={safeMarkdownUrl}
        components={{
          a: ({ href, children, ...props }) =>
            href ? (
              <a
                {...props}
                href={href}
                target="_blank"
                rel="noopener noreferrer"
                className="underline underline-offset-2 hover:text-text-primary"
              >
                {children}
              </a>
            ) : (
              <span>{children}</span>
            ),
        }}
      >
        {content}
      </Markdown>
    </div>
  );
}
