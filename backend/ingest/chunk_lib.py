# -*- coding: utf-8 -*-
"""面包屑 + 父子分块库（复用自 AAA_zy/src/chunk，仅做包化与分隔符适配）。

来源：src/chunk/{models,hierarchy,recursive_splitter,heading_splitter,strategy}.py
适配点：
- 改为包内相对导入；
- 面包屑输出格式由 "\\n" 改为 " / "（与 README/TEST_PLAN 的 `# 一级 / ## 二级` 一致）。

对外主要 API：
- HeadingHierarchy：按 `#{1,6}` 标题维护层级栈，产出面包屑。
- split_by_headings(text, max_size)：按标题切块，超长回退递归切分。
- split_parent_child(text, parent_size, child_size)：两级父子分块。
"""
import re
from dataclasses import dataclass
from typing import List, Tuple


@dataclass
class Chunk:
    content: str
    context_header: str
    start: int
    end: int


@dataclass
class ChildChunk(Chunk):
    parent_index: int


class HeadingHierarchy:
    """按 markdown 标题层级维护面包屑栈（1~6 级）。"""

    def __init__(self):
        self.stack = [""] * 6
        self.depth = 0
        self.pattern = re.compile(r'^(#{1,6})\s+(.+)$')

    def observe(self, line: str):
        match = self.pattern.match(line)
        if not match:
            return 0, ""
        level = len(match.group(1))
        heading = match.group(2).strip()
        self.stack[level - 1] = heading
        for i in range(level, 6):
            self.stack[i] = ""
        self._recompute_depth()
        return level, heading

    def _recompute_depth(self):
        self.depth = 0
        for i in range(6):
            if self.stack[i]:
                self.depth = i + 1

    def get_breadcrumb_with_hashes(self) -> str:
        """返回 `# H1 / ## H2` 形式（用 " / " 分隔）。"""
        if self.depth == 0:
            return ""
        parts = []
        for i in range(self.depth):
            if self.stack[i]:
                parts.append(f"{'#' * (i + 1)} {self.stack[i]}")
        return " / ".join(parts)


def split_text(text: str, max_size: int, start_offset: int = 0) -> List[Chunk]:
    """递归分隔符切分：按段落→换行→句末标点逐级降级，尽量不截断语义。"""
    if not text:
        return []
    separators = ['\n\n', '\n', '. ', '。', '.', '！', '!', '？', '?']
    return _split_recursively(text, max_size, separators, start_offset)


def _split_recursively(text: str, max_size: int, separators: List[str], start_offset: int) -> List[Chunk]:
    if len(text) <= max_size:
        return [Chunk(content=text, context_header="", start=start_offset, end=start_offset + len(text))]
    if not separators:
        chunks = []
        curr = 0
        while curr < len(text):
            end = min(curr + max_size, len(text))
            chunks.append(Chunk(content=text[curr:end], context_header="",
                                start=start_offset + curr, end=start_offset + end))
            curr = end
        return chunks

    sep = separators[0]
    next_seps = separators[1:]
    if sep in text:
        parts = []
        curr_idx = 0
        while curr_idx < len(text):
            found_idx = text.find(sep, curr_idx)
            if found_idx == -1:
                parts.append((text[curr_idx:], curr_idx))
                break
            end_idx = found_idx + len(sep)
            parts.append((text[curr_idx:end_idx], curr_idx))
            curr_idx = end_idx

        out = []
        curr_buf = ""
        curr_start = 0
        for part_text, part_offset in parts:
            if len(curr_buf) + len(part_text) > max_size and curr_buf:
                if len(curr_buf) > max_size:
                    out.extend(_split_recursively(curr_buf, max_size, next_seps, start_offset + curr_start))
                else:
                    out.append(Chunk(content=curr_buf, context_header="",
                                     start=start_offset + curr_start, end=start_offset + curr_start + len(curr_buf)))
                curr_buf = part_text
                curr_start = part_offset
            else:
                if not curr_buf:
                    curr_start = part_offset
                curr_buf += part_text
        if curr_buf:
            if len(curr_buf) > max_size:
                out.extend(_split_recursively(curr_buf, max_size, next_seps, start_offset + curr_start))
            else:
                out.append(Chunk(content=curr_buf, context_header="",
                                 start=start_offset + curr_start, end=start_offset + curr_start + len(curr_buf)))
        return out
    else:
        return _split_recursively(text, max_size, next_seps, start_offset)


def split_by_headings(text: str, max_size: int, start_offset: int = 0) -> List[Chunk]:
    """按 `#{1,6}` 标题切块并附面包屑；超长段回退递归切分（子块继承面包屑）。"""
    if not text:
        return []
    heading_pattern = re.compile(r'^(#{1,6})\s+(.+)$', re.MULTILINE)
    matches = list(heading_pattern.finditer(text))
    if not matches:
        return split_text(text, max_size, start_offset)

    bounds = [(0, "")]
    for m in matches:
        bounds.append((m.start(), m.group(0)))
    bounds.append((len(text), ""))

    hierarchy = HeadingHierarchy()
    out = []
    for i in range(len(bounds) - 1):
        start_idx, line = bounds[i]
        end_idx, _ = bounds[i + 1]
        if line:
            hierarchy.observe(line)
        breadcrumb = hierarchy.get_breadcrumb_with_hashes()
        section_text = text[start_idx:end_idx]
        if not section_text:
            continue
        if len(breadcrumb) + 2 + len(section_text) <= max_size:
            out.append(Chunk(content=section_text, context_header=breadcrumb,
                             start=start_offset + start_idx, end=start_offset + end_idx))
        else:
            for sub in split_text(section_text, max_size, start_offset + start_idx):
                sub.context_header = breadcrumb
                out.append(sub)
    return out


def merge_breadcrumbs(parent: str, child: str) -> str:
    """合并父子面包屑，去重复交集。"""
    if not parent:
        return child
    if not child:
        return parent
    parent_parts = parent.split(" / ")
    child_parts = child.split(" / ")
    if parent_parts and child_parts and parent_parts[-1] == child_parts[0]:
        return " / ".join(parent_parts[:-1] + child_parts)
    return parent + " / " + child


def split_parent_child(text: str, parent_size: int = 4096, child_size: int = 384) -> Tuple[List[Chunk], List[ChildChunk]]:
    """两级分块：先按标题切成 parent，再切成 child；child 继承合并后的面包屑。"""
    parents = split_by_headings(text, parent_size)
    new_parents = []
    children = []
    for p_chunk in parents:
        subs = split_by_headings(p_chunk.content, child_size, p_chunk.start)
        parent_index = -1
        if len(subs) > 1 or (len(subs) == 1 and subs[0].content != p_chunk.content):
            parent_index = len(new_parents)
            new_parents.append(p_chunk)
        for sub in subs:
            merged = merge_breadcrumbs(p_chunk.context_header, sub.context_header)
            children.append(ChildChunk(content=sub.content, context_header=merged,
                                       start=sub.start, end=sub.end, parent_index=parent_index))
    return new_parents, children
