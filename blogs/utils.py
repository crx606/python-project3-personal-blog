"""轻量 Markdown 渲染与目录（TOC）自动生成工具。

不依赖第三方库，支持标题、粗体、斜体、行内代码、代码块、列表、引用、链接，
并在渲染标题时自动添加锚点 id，方便生成长文目录。
"""

import html
import re


def _slug(text, index):
    """为标题生成稳定的锚点 id。"""
    clean = re.sub(r'[^\w\u4e00-\u9fff\- ]', '', text).strip().lower()
    clean = re.sub(r'\s+', '-', clean)
    return f'{clean or "sec"}-{index}'


def _inline(text):
    """渲染行内 Markdown（先转义，防止 XSS）。"""
    s = html.escape(text)
    # 行内代码
    s = re.sub(r'`([^`]+)`', r'<code>\1</code>', s)
    # 图片（支持 http/https 外链与本站 /media/ 上传图片）
    s = re.sub(r'!\[([^\]]*)\]\(((?:https?://|/media/)[^)\s]+)\)',
               r'<img src="\2" alt="\1" loading="lazy">', s)
    # 链接（仅允许 http/https 或本站 /media/ 上传附件）
    s = re.sub(r'\[([^\]]+)\]\(((?:https?://|/media/)[^)\s]+)\)',
               r'<a href="\2" target="_blank" rel="noopener">\1</a>', s)
    # 粗体、斜体
    s = re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', s)
    s = re.sub(r'\*([^*]+)\*', r'<em>\1</em>', s)
    return s


def render_markdown(text):
    """把 Markdown 文本渲染为 (html, toc)。

    toc 为 [(level, anchor_id, title_text), ...]，level 为 2 或 3。
    """
    lines = (text or '').replace('\r\n', '\n').split('\n')
    out = []
    toc = []
    heading_no = 0
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]

        # 代码块
        if line.strip().startswith('```'):
            lang = line.strip()[3:].strip()
            code = []
            i += 1
            while i < n and not lines[i].strip().startswith('```'):
                code.append(html.escape(lines[i]))
                i += 1
            i += 1
            cls = f' class="language-{html.escape(lang)}"' if lang else ''
            out.append(f'<pre><code{cls}>' + '\n'.join(code) + '</code></pre>')
            continue

        # 标题
        m = re.match(r'^(#{1,4})\s+(.*)$', line)
        if m:
            level = len(m.group(1))
            title = m.group(2).strip()
            heading_no += 1
            anchor = _slug(title, heading_no)
            if level in (2, 3):
                toc.append((level, anchor, title))
            out.append(f'<h{level} id="{anchor}">{_inline(title)}</h{level}>')
            i += 1
            continue

        # 引用
        if line.strip().startswith('>'):
            quote = []
            while i < n and lines[i].strip().startswith('>'):
                quote.append(lines[i].strip().lstrip('>').strip())
                i += 1
            out.append('<blockquote>' + _inline(' '.join(quote)) + '</blockquote>')
            continue

        # 无序列表
        if re.match(r'^\s*[-*+]\s+', line):
            items = []
            while i < n and re.match(r'^\s*[-*+]\s+', lines[i]):
                items.append('<li>' + _inline(re.sub(r'^\s*[-*+]\s+', '', lines[i])) + '</li>')
                i += 1
            out.append('<ul>' + ''.join(items) + '</ul>')
            continue

        # 有序列表
        if re.match(r'^\s*\d+\.\s+', line):
            items = []
            while i < n and re.match(r'^\s*\d+\.\s+', lines[i]):
                items.append('<li>' + _inline(re.sub(r'^\s*\d+\.\s+', '', lines[i])) + '</li>')
                i += 1
            out.append('<ol>' + ''.join(items) + '</ol>')
            continue

        # 分隔线
        if re.match(r'^\s*([-*_])\1{2,}\s*$', line):
            out.append('<hr>')
            i += 1
            continue

        # 空行
        if not line.strip():
            i += 1
            continue

        # 普通段落（合并连续非空行）
        para = [line.strip()]
        i += 1
        while i < n and lines[i].strip():
            if (re.match(r'^(#{1,4})\s+', lines[i]) or lines[i].strip().startswith('```')
                    or lines[i].strip().startswith('>') or re.match(r'^\s*[-*+]\s+', lines[i])):
                break
            para.append(lines[i].strip())
            i += 1
        out.append('<p>' + _inline(' '.join(para)) + '</p>')

    return '\n'.join(out), toc


def article_stats(posts):
    """统计文章总数、总阅读量、总点赞数。"""
    return {
        'count': len(posts),
        'views': sum(p.views for p in posts),
        'likes': sum(p.likes for p in posts),
    }
