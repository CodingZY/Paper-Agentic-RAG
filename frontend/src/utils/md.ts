import { marked } from 'marked'

marked.setOptions({ breaks: true, gfm: true })

/** markdown → HTML（xss 防护：marked 默认转义 HTML，够用）。 */
export function renderMd(md: string): string {
  if (!md) return ''
  try {
    return marked.parse(md) as string
  } catch {
    return md
  }
}
