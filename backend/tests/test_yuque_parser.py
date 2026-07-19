# -*- coding: utf-8 -*-
"""yuque_parser：Lake HTML → md 纯函数测试（不依赖外部）。"""
from backend.ingest.yuque_parser import html_to_md


def _wrap(inner):
    return f'<div class="lake-content">{inner}</div>'


def test_bold_only_paragraph_becomes_heading():
    # 整段只有加粗文本 → # 标题
    html = _wrap('<p class="ne-p"><strong><span class="ne-text">思想方法</span></strong></p>'
                 '<p class="ne-p"><span class="ne-text">正文内容</span></p>')
    md = html_to_md(html)
    assert "# 思想方法" in md
    assert "正文内容" in md


def test_bold_with_non_bold_text_not_heading():
    # 段落含非加粗文本 → 不是标题（普通段落）；加粗部分保留为 **bold**
    html = _wrap('<p class="ne-p"><strong>加粗</strong><span class="ne-text">和普通</span></p>')
    md = html_to_md(html)
    assert "# 加粗和普通" not in md
    assert "加粗" in md and "和普通" in md
    assert "**加粗**" in md   # 加粗保留为 markdown


def test_image_to_md():
    html = _wrap('<p class="ne-p"><img src="https://cdn.nlark.com/x.png" alt="图1"></p>')
    md = html_to_md(html)
    assert "![图1](https://cdn.nlark.com/x.png)" in md


def test_list_to_md():
    html = _wrap('<ul class="ne-ul"><li>条目1</li><li>条目2</li></ul>'
                 '<ol class="ne-ol"><li>一</li><li>二</li></ol>')
    md = html_to_md(html)
    assert "- 条目1" in md and "- 条目2" in md
    assert "1. 一" in md and "2. 二" in md


def test_link_in_paragraph():
    html = _wrap('<p class="ne-p"><a href="https://github.com/x"><span class="ne-text">代码</span></a></p>')
    md = html_to_md(html)
    assert "[代码](https://github.com/x)" in md


def test_empty_body_returns_empty():
    assert html_to_md("") == ""
    assert html_to_md("<div class='lake-content'></div>") == ""


def test_no_lake_content_uses_root():
    # 无 lake-content 包裹 → 用 soup 根兜底
    html = '<p class="ne-p"><strong>标题</strong></p>'
    md = html_to_md(html)
    assert "# 标题" in md
