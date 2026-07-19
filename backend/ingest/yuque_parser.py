# -*- coding: utf-8 -*-
"""yuque_parser.py：语雀 Lake HTML → 带 # 标题的 markdown。

语雀 Lake 富文本：板块标题不是 <h> 标签，而是 <p class="ne-p"><strong><span>...</span></strong></p>
（整段只有加粗文本的段落）。纯结构规则识别为 # 标题（不靠关键词），尊重笔记实际写法。
下游复用 parser._md_txt_to_blocks 按 # 切 section。
"""
from typing import List
from bs4 import BeautifulSoup, NavigableString, Tag


def _all_text_in_strong(p: Tag) -> bool:
    """段落里所有非空文本节点是否都在 <strong> 内（=整段只有加粗文本）。"""
    found_strong_text = False
    for node in p.descendants:
        if not (isinstance(node, NavigableString) and str(node).strip()):
            continue
        # 向上找祖先是否在 <strong>（且 <strong> 在本 p 内）
        parent = node.parent
        in_strong = False
        while parent is not None and parent is not p:
            if parent.name == "strong":
                in_strong = True
                break
            parent = parent.parent
        if not in_strong:
            return False
        found_strong_text = True
    return found_strong_text


def _paragraph_to_md(p: Tag) -> str:
    """单个 ne-p 段落 → md：纯加粗独占 → # 标题；含图 → ![]()；否则纯文本（保留链接/加粗）。"""
    if _all_text_in_strong(p):
        text = p.get_text(strip=True)
        if text:
            return f"\n# {text}\n"
    imgs = p.find_all("img")
    if imgs:
        out = []
        for img in imgs:
            src = img.get("src") or img.get("data-src") or ""
            alt = img.get("alt") or ""
            out.append(f"![{alt}]({src})")
        return "\n\n".join(out)
    # 普通段落：手工保留链接 + 加粗
    return _inline_to_md(p)


def _inline_to_md(el: Tag) -> str:
    """把内联节点转 md（保留 [text](href) 和 **bold**）。"""
    parts: List[str] = []
    for node in el.children:
        if isinstance(node, NavigableString):
            parts.append(str(node))
        elif isinstance(node, Tag):
            if node.name == "a":
                href = node.get("href") or ""
                txt = node.get_text(strip=True)
                parts.append(f"[{txt}]({href})")
            elif node.name == "strong" or node.name == "b":
                parts.append(f"**{node.get_text(strip=True)}**")
            elif node.name == "br":
                parts.append("\n")
            elif node.name == "img":
                src = node.get("src") or ""
                alt = node.get("alt") or ""
                parts.append(f"![{alt}]({src})")
            elif node.name == "span":
                parts.append(_inline_to_md(node))
            else:
                parts.append(node.get_text(strip=True))
    return "".join(parts).strip()


def _list_to_md(el: Tag) -> str:
    lines: List[str] = []
    items = el.find_all("li", recursive=False)
    for i, li in enumerate(items):
        txt = li.get_text(strip=True)
        prefix = "- " if el.name == "ul" else f"{i + 1}. "
        lines.append(f"{prefix}{txt}")
    return "\n".join(lines)


def _table_to_md(el: Tag) -> str:
    rows = el.find_all("tr")
    if not rows:
        return ""
    md: List[str] = []
    for ri, tr in enumerate(rows):
        cells = [c.get_text(strip=True) for c in tr.find_all(["td", "th"])]
        md.append("| " + " | ".join(cells) + " |")
        if ri == 0:
            md.append("| " + " | ".join(["---"] * len(cells)) + " |")
    return "\n".join(md)


def html_to_md(body_html: str) -> str:
    """Lake HTML → 带 # 标题的 md 字符串。空输入返回空。"""
    if not body_html or not body_html.strip():
        return ""
    soup = BeautifulSoup(body_html, "html.parser")
    root = soup.find("div", class_="lake-content") or soup
    md_lines: List[str] = []
    for el in root.children:
        if isinstance(el, NavigableString):
            s = str(el).strip()
            if s:
                md_lines.append(s)
            continue
        if not isinstance(el, Tag):
            continue
        name = el.name
        cls = el.get("class") or []
        if name == "p" and "ne-p" in cls:
            txt = _paragraph_to_md(el)
            if txt:
                md_lines.append(txt)
        elif name in ("ul", "ol"):
            lst = _list_to_md(el)
            if lst:
                md_lines.append(lst)
        elif name == "blockquote":
            t = el.get_text(strip=True)
            if t:
                md_lines.append("> " + t.replace("\n", "\n> "))
        elif name == "table":
            tbl = _table_to_md(el)
            if tbl:
                md_lines.append(tbl)
        elif name == "p":
            # ne-p 外的普通 p（兜底）
            t = el.get_text(strip=True)
            if t:
                md_lines.append(t)
        else:
            t = el.get_text(strip=True)
            if t:
                md_lines.append(t)
    return "\n\n".join(md_lines)
