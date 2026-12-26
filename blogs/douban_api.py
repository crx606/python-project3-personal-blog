"""豆瓣图书 / 影视资料查询：搜索建议 + rexxar 详情接口。

仅用 Python 标准库，带超时、缓存与失败降级：
- 搜索：book.douban.com/j/subject_suggest 与 movie.douban.com/j/subject_suggest
  返回候选（id、标题、年份、作者/副标题、封面、原站链接）。
- 详情：m.douban.com/rexxar/api/v2/{book|movie}/{id} 返回评分、评分人数、
  作者/导演、简介、封面、原名、标签等（需带 Referer）。
"""

import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from django.core.cache import cache

TIMEOUT = 8
CACHE_TTL = 600
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')


def _cache_key(platform, query):
    digest = hashlib.md5(query.lower().encode('utf-8')).hexdigest()
    return f'douban-{platform}-{digest}'


def _get_json(url, referer):
    req = urllib.request.Request(url, headers={
        'User-Agent': UA,
        'Accept': 'application/json, text/plain, */*',
        'Accept-Language': 'zh-CN,zh;q=0.9',
        'Referer': referer,
    })
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read().decode('utf-8'))


def _join(value, sep='、'):
    """豆瓣字段可能是字符串或字符串列表，统一拼成文本。"""
    if isinstance(value, list):
        return sep.join(str(v) for v in value if v)
    return str(value) if value else ''


def _clean(text):
    """清理简介中的多余空白与豆瓣的 [展开/收起] 标记。"""
    if not text:
        return ''
    text = re.sub(r'\s*\n\s*', '\n', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def search_douban(kind, query, limit=8):
    """按名称搜索豆瓣书籍或影视，返回候选列表。

    kind: 'book' 或 'movie'；返回 {'ok', 'items', 'error'}。
    """
    if kind not in ('book', 'movie'):
        return {'ok': False, 'items': [], 'error': '类型仅支持 book / movie'}
    query = query.strip()
    if not query:
        return {'ok': True, 'items': [], 'error': ''}
    key = _cache_key(f'search-{kind}', query)
    cached = cache.get(key)
    if cached is not None:
        return cached
    host = 'book.douban.com' if kind == 'book' else 'movie.douban.com'
    url = f'https://{host}/j/subject_suggest?q={urllib.parse.quote(query)}'
    try:
        data = _get_json(url, f'https://{host}/')
        if not isinstance(data, list):
            data = []
        items = []
        for row in data[:limit]:
            subject_id = str(row.get('id') or '')
            if not subject_id:
                continue
            items.append({
                'id': subject_id,
                'kind': kind,
                'title': row.get('title') or '',
                'sub_title': row.get('sub_title') or row.get('author_name') or '',
                'year': row.get('year') or '',
                'cover': row.get('pic') or row.get('img') or '',
                'url': f'https://{host}/subject/{subject_id}/',
            })
        result = {'ok': True, 'items': items, 'error': ''}
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
        result = {'ok': False, 'items': [], 'error': f'豆瓣搜索暂时无法访问：{exc}'}
    cache.set(key, result, CACHE_TTL)
    return result


def get_douban_detail(kind, subject_id):
    """取得豆瓣书籍 / 影视详情：评分、评分人数、作者/导演、简介、封面、标签。"""
    if kind not in ('book', 'movie'):
        return {'ok': False, 'error': '类型仅支持 book / movie'}
    subject_id = str(subject_id).strip()
    if not subject_id:
        return {'ok': False, 'error': '缺少豆瓣条目编号'}
    key = _cache_key(f'detail-{kind}', subject_id)
    cached = cache.get(key)
    if cached is not None:
        return cached
    url = f'https://m.douban.com/rexxar/api/v2/{kind}/{subject_id}'
    referer = f'https://m.douban.com/{kind}/subject/{subject_id}/'
    try:
        d = _get_json(url, referer)
        rating = d.get('rating') or {}
        value = rating.get('value')
        score = round(float(value), 1) if value is not None else None
        votes = rating.get('count') or 0

        if kind == 'book':
            creator = _join(d.get('author'))
            if d.get('translator'):
                creator += (' / 译：' + _join(d['translator'])) if creator else \
                           ('译：' + _join(d['translator']))
            original = _join(d.get('subtitle')) or d.get('book_subtitle') or ''
            pages = _join(d.get('pages'))
            extra = [x for x in [_join(d.get('press')), _join(d.get('pubdate')),
                                 (f'{pages} 页' if pages else '')] if x]
            facts = ' · '.join(extra)
        else:
            creator = '、'.join(p.get('name', '') for p in (d.get('directors') or []) if p.get('name'))
            original = d.get('original_title') or ''
            if isinstance(d.get('aka'), list) and d['aka']:
                original = original or d['aka'][0]
            facts = ' · '.join(x for x in [
                d.get('year') or d.get('pubdate'),
                ' / '.join(d.get('countries') or []),
                ' / '.join(d.get('durations') or []),
                ' / '.join(d.get('genres') or []),
            ] if x)

        cover = d.get('cover_url') or (d.get('pic') or {}).get('large') or \
                (d.get('pic') or {}).get('normal') or ''
        tags = []
        for t in d.get('tags') or []:
            name = t.get('name') if isinstance(t, dict) else str(t)
            if name and name not in tags:
                tags.append(name)
        result = {
            'ok': True,
            'id': str(d.get('id') or subject_id),
            'kind': kind,
            'title': d.get('title') or '',
            'original': original,
            'creator': creator,
            'score': score,
            'votes': votes,
            'intro': _clean(d.get('intro') or d.get('summary') or ''),
            'cover': cover,
            'facts': facts,
            'tags': tags[:16],
            'url': f'https://{"book" if kind == "book" else "movie"}.douban.com/subject/{subject_id}/',
            'error': '',
        }
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
        result = {'ok': False, 'error': f'豆瓣详情暂时无法访问：{exc}'}
    cache.set(key, result, CACHE_TTL)
    return result
