"""Bangumi 动画 / 动画角色资料查询：基于 v0 公开接口，带重试、缓存与失败降级。

仅使用 Python 标准库，并通过社区维护的只读反代（bgmapi.anibt.net）在国内直连，
失败时回退官方 api.bgm.tv。反代偶发超时，关系类端点采用「尝试 + 降级」策略，
保证主资料卡始终可用：
- 搜索动画：POST /v0/search/subjects，filter.type=[2] 只取动画；
- 动画详情：GET /v0/subjects/{id}（含 infobox、rating、collection、summary、tags）；
- 动画角色 / 制作人员 / 关联作品：GET /v0/subjects/{id}/characters|persons|subjects；
- 角色搜索：POST /v0/search/characters；角色详情：GET /v0/characters/{id}；
- 角色所属作品：GET /v0/characters/{id}/subjects（失败时降级为按角色名搜动画）。
"""

import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from django.core.cache import cache

BANGUMI_ENDPOINTS = [
    'https://bgmapi.anibt.net',   # 社区反代（国内可直连，携带图片反代）
    'https://api.bgm.tv',         # 官方接口（海外/直连环境可用）
]
TIMEOUT = 6
CACHE_TTL = 600
FAIL_TTL = 30          # 失败结果只缓存 30 秒，避免反代偶发抖动后长时间卡住
USER_AGENT = 'YaegakiBlog/1.0 (+https://github.com/crx606)'


def _cache_key(platform, query):
    digest = hashlib.md5(str(query).lower().encode('utf-8')).hexdigest()
    return f'anime-{platform}-{digest}'


def _request(url, payload=None, timeout=TIMEOUT):
    """发送 GET 或 JSON POST 请求，返回解析后的 JSON。"""
    headers = {'User-Agent': USER_AGENT, 'Accept': 'application/json'}
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method='POST' if data is not None else 'GET')
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode('utf-8'))


def _try_endpoints(path, payload=None, retries=4, timeout=TIMEOUT):
    """依次尝试各 Bangumi 反代端点，并对偶发超时做多次重试；全部失败返回 None。

    反代（Cloudflare Worker）偶发超时，故优先反复重试反代，最后一次再尝试官方接口。
    """
    for attempt in range(retries):
        base = BANGUMI_ENDPOINTS[1] if attempt == retries - 1 else BANGUMI_ENDPOINTS[0]
        try:
            return _request(f'{base}{path}', payload, timeout=timeout)
        except (urllib.error.URLError, TimeoutError, ValueError,
                KeyError, OSError, json.JSONDecodeError):
            continue
    return None


def _clean(text):
    """清理 Bangumi 简介中的多余空白与换行。"""
    if not text:
        return ''
    text = re.sub(r'\r\n?', '\n', str(text))
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def _image(images, key='large'):
    """从 Bangumi images 字典取图片，并把 http 升级为 https。"""
    if not isinstance(images, dict):
        return ''
    url = images.get(key) or images.get('large') or images.get('common') or \
          images.get('medium') or images.get('small') or ''
    if url.startswith('http://'):
        url = 'https://' + url[7:]
    return url


def _infobox_value(infobox, keys):
    """从 Bangumi infobox 中按候选键提取纯文本值。"""
    for item in infobox or []:
        if item.get('key') in keys:
            value = item.get('value')
            if isinstance(value, str):
                return value.strip()
            if isinstance(value, list):
                parts = []
                for v in value:
                    if isinstance(v, dict):
                        parts.append(str(v.get('v') or v.get('value') or ''))
                    else:
                        parts.append(str(v))
                return '、'.join(p for p in parts if p)
    return ''


def _score(row):
    """提取 Bangumi 评分与评分人数。"""
    rating = row.get('rating') or {}
    score = rating.get('score')
    votes = rating.get('total') or 0
    return (round(float(score), 2) if score is not None else None), votes


def _cover(row):
    """兼容扁平条目（image 字符串）与完整条目（images 字典）的封面提取。"""
    if isinstance(row.get('images'), dict):
        return _image(row['images'])
    img = row.get('image') or ''
    if img.startswith('http://'):
        img = 'https://' + img[7:]
    return img


def _subject_brief(row):
    """把 Bangumi 条目压缩为候选列表用的简要字典。"""
    score, votes = _score(row)
    return {
        'id': row.get('id'),
        'title': row.get('name_cn') or row.get('name') or '',
        'original': row.get('name') or '',
        'cover': _cover(row),
        'score': score,
        'votes': votes,
        'date': row.get('date') or '',
        'platform': row.get('platform') or '',
        'kind': 'anime',
    }


def _relation_subject(item):
    """从关系端点返回的扁平条目（或嵌套 subject）中取主体条目字典。"""
    if isinstance(item, dict) and isinstance(item.get('subject'), dict):
        return item['subject'], item
    return item, item


def _dedup_titles(items):
    """按标题去重，避免 Bangumi 同一作品不同条目重复展示。"""
    seen, out = set(), []
    for it in items:
        key = it.get('title') or it.get('name') or ''
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        out.append(it)
    return out


def search_bangumi_anime(query, limit=8):
    """按关键词搜索 Bangumi 动画（type=2），返回评分、票数、封面与简介。"""
    query = query.strip()
    if not query:
        return {'ok': True, 'items': [], 'error': ''}
    key = _cache_key('search-anime', query)
    cached = cache.get(key)
    if cached is not None:
        return cached
    # 反代的搜索端点解析 filter 较慢且易超时，改为不带 filter 请求并在本地过滤 type=2
    data = _try_endpoints(
        '/v0/search/subjects',
        {'keyword': query, 'limit': 24, 'offset': 0},
        retries=5,
    )
    if data is None:
        result = {'ok': False, 'items': [], 'error': 'Bangumi 动画搜索暂时无法访问'}
    else:
        rows = [r for r in data.get('data', []) if r.get('type') == 2]
        items = []
        for row in rows:
            brief = _subject_brief(row)
            brief['summary'] = _clean(row.get('summary'))[:300]
            items.append(brief)
        items.sort(key=lambda x: x.get('votes') or 0, reverse=True)
        result = {'ok': True, 'items': items[:limit], 'error': ''}
    cache.set(key, result, FAIL_TTL if not result['ok'] else CACHE_TTL)
    return result


def get_bangumi_anime(subject_id):
    """取得动画完整资料卡：评分、票数、简介、标签、制作信息、角色与关联作品。"""
    subject_id = str(subject_id).strip()
    if not subject_id:
        return {'ok': False, 'error': '缺少动画条目编号'}
    key = _cache_key('anime-detail', subject_id)
    cached = cache.get(key)
    if cached is not None:
        return cached
    row = _try_endpoints(f'/v0/subjects/{subject_id}')
    if not row:
        result = {'ok': False, 'error': 'Bangumi 动画详情暂时无法访问'}
        cache.set(key, result, FAIL_TTL)
        return result

    infobox = row.get('infobox') or []
    score, votes = _score(row)
    tags = [t.get('name') for t in (row.get('tags') or []) if t.get('name')]

    # 角色列表（关系端点为扁平条目，偶发超时则降级为空，不影响主卡）
    chars = []
    ch_data = _try_endpoints(
        f'/v0/subjects/{subject_id}/characters?limit=30&offset=0', retries=2, timeout=6)
    if isinstance(ch_data, list):
        for c in ch_data:
            name = c.get('name_cn') or c.get('name') or \
                   _infobox_value(c.get('infobox'), ('简体中文名', '中文名'))
            if c.get('id') and name:
                chars.append({
                    'id': c.get('id'),
                    'name': name,
                    'role': c.get('relation') or c.get('role') or '',
                    'image': _cover(c),
                })

    # 制作人员（监督 / 声优等，可点击查 Bangumi 人物）
    people = []
    ps_data = _try_endpoints(
        f'/v0/subjects/{subject_id}/persons?limit=25&offset=0', retries=2, timeout=6)
    if isinstance(ps_data, list):
        for p in ps_data:
            name = p.get('name_cn') or p.get('name') or \
                   _infobox_value(p.get('infobox'), ('简体中文名', '中文名'))
            if p.get('id') and name:
                people.append({
                    'id': p.get('id'),
                    'name': name,
                    'role': p.get('relation') or p.get('role') or '',
                })

    # 关联作品（扁平条目直接含 id / name_cn / relation）
    relations = []
    rel_data = _try_endpoints(
        f'/v0/subjects/{subject_id}/subjects', retries=2, timeout=6)
    if isinstance(rel_data, list):
        for r in rel_data:
            rb, raw = _relation_subject(r)
            if rb.get('id') and rb.get('type') in (1, 2, 3, 4, 6):
                relations.append({
                    'id': rb.get('id'),
                    'title': rb.get('name_cn') or rb.get('name') or '',
                    'type': rb.get('type'),
                    'relation': raw.get('relation') or '',
                })

    facts = []
    for label, keys in (
        ('话数', ('话数',)), ('放送开始', ('放送开始', '发行日期')),
        ('放送星期', ('放送星期',)), ('动画制作', ('动画制作',)),
        ('导演', ('导演', '监督')), ('原作', ('原作',)),
        ('系列构成', ('系列构成',)), ('人物设定', ('人物设定', '角色设计')),
        ('音乐', ('音乐',)), ('播放电视台', ('播放电视台',)),
    ):
        val = _infobox_value(infobox, keys)
        if val:
            facts.append({'label': label, 'value': val})

    result = {
        'ok': True,
        'id': row.get('id'),
        'kind': 'anime',
        'title': row.get('name_cn') or row.get('name') or '',
        'original': row.get('name') or '',
        'cover': _image(row.get('images') or {}),
        'score': score,
        'votes': votes,
        'date': row.get('date') or _infobox_value(infobox, ('放送开始',)),
        'platform': row.get('platform') or '',
        'summary': _clean(row.get('summary')),
        'tags': tags[:20],
        'facts': facts,
        'characters': chars,
        'people': people,
        'relations': _dedup_titles(relations)[:12],
        'url': f'https://bgm.tv/subject/{subject_id}',
        'error': '',
    }
    cache.set(key, result, FAIL_TTL if not result['ok'] else CACHE_TTL)
    return result


def search_bangumi_characters(query, limit=8):
    """按名称搜索 Bangumi 角色，返回头像、简介、声优（infobox）与中文名。"""
    query = query.strip()
    if not query:
        return {'ok': True, 'items': [], 'error': ''}
    key = _cache_key('search-characters', query)
    cached = cache.get(key)
    if cached is not None:
        return cached
    data = _try_endpoints(
        '/v0/search/characters', {'keyword': query, 'limit': limit, 'offset': 0})
    if data is None:
        result = {'ok': False, 'items': [], 'error': 'Bangumi 角色搜索暂时无法访问'}
    else:
        items = []
        for row in data.get('data', [])[:limit]:
            name = row.get('name') or _infobox_value(
                row.get('infobox'), ('简体中文名', '中文名')) or ''
            items.append({
                'id': row.get('id'),
                'name': name,
                'original': row.get('name') or '',
                'image': _image(row.get('images') or {}),
                'summary': _clean(row.get('summary'))[:200],
                'kind': 'anime_char',
            })
        result = {'ok': True, 'items': items, 'error': ''}
    cache.set(key, result, FAIL_TTL if not result['ok'] else CACHE_TTL)
    return result


def get_bangumi_character(char_id):
    """取得 Bangumi 角色档案：头像、简介、声优、性别生日血型及所属作品。"""
    char_id = str(char_id).strip()
    if not char_id:
        return {'ok': False, 'error': '缺少角色编号'}
    key = _cache_key('character-detail', char_id)
    cached = cache.get(key)
    if cached is not None:
        return cached
    row = _try_endpoints(f'/v0/characters/{char_id}')
    if not row:
        result = {'ok': False, 'error': 'Bangumi 角色档案暂时无法访问'}
        cache.set(key, result, FAIL_TTL)
        return result

    infobox = row.get('infobox') or []
    facts = []
    for label, keys in (
        ('简体中文名', ('简体中文名', '中文名')),
        ('别名', ('别名',)),
        ('性别', ('性别',)),
        ('生日', ('生日',)),
        ('血型', ('血型',)),
        ('身高', ('身高',)),
        ('声优', ('声优', 'CV', '配音')),
    ):
        val = _infobox_value(infobox, keys)
        if val:
            facts.append({'label': label, 'value': val})

    # 所属作品：关系端点为扁平条目（id / name_cn / image / type / staff），失败则按角色名搜动画降级
    works = []
    w_data = _try_endpoints(
        f'/v0/characters/{char_id}/subjects', retries=2, timeout=6)
    if isinstance(w_data, list):
        for w in w_data:
            sb, raw = _relation_subject(w)
            if sb.get('id') and sb.get('type') in (1, 2, 3, 4, 6):
                brief = _subject_brief(sb)
                if raw.get('staff'):
                    brief['role'] = raw.get('staff')
                works.append(brief)
    cn_name = _infobox_value(infobox, ('简体中文名', '中文名'))
    if not works and cn_name:
        fallback = search_bangumi_anime(cn_name, limit=6)
        works = fallback['items']

    # 声优（角色的关联人物，可点击查人物档案）
    cvs = []
    cv_data = _try_endpoints(
        f'/v0/characters/{char_id}/persons', retries=2, timeout=6)
    if isinstance(cv_data, list):
        for p in cv_data:
            pb = p.get('person') if isinstance(p.get('person'), dict) else p
            name = pb.get('name_cn') or pb.get('name') or ''
            if pb.get('id') and name:
                cvs.append({'id': pb.get('id'), 'name': name,
                            'role': p.get('relation') or ''})

    result = {
        'ok': True,
        'id': row.get('id'),
        'name': cn_name or row.get('name') or '',
        'original': row.get('name') or '',
        'image': _image(row.get('images') or {}),
        'summary': _clean(row.get('summary')),
        'facts': facts,
        'works': _dedup_titles(works)[:12],
        'cvs': cvs,
        'url': f'https://bgm.tv/character/{char_id}',
        'error': '',
    }
    cache.set(key, result, FAIL_TTL if not result['ok'] else CACHE_TTL)
    return result


def get_bangumi_person(person_id):
    """取得 Bangumi 人物（声优 / 监督 / 制作人员）档案与参与作品。"""
    person_id = str(person_id).strip()
    if not person_id:
        return {'ok': False, 'error': '缺少人物编号'}
    key = _cache_key('person-detail', person_id)
    cached = cache.get(key)
    if cached is not None:
        return cached
    row = _try_endpoints(f'/v0/persons/{person_id}')
    if not row:
        result = {'ok': False, 'error': 'Bangumi 人物档案暂时无法访问'}
        cache.set(key, result, FAIL_TTL)
        return result
    infobox = row.get('infobox') or []
    facts = []
    for label, keys in (
        ('简体中文名', ('简体中文名', '中文名')),
        ('别名', ('别名',)), ('性别', ('性别',)), ('生日', ('生日',)),
        ('血型', ('血型',)), ('职业', ('职业',)),
    ):
        val = _infobox_value(infobox, keys)
        if val:
            facts.append({'label': label, 'value': val})
    works = []
    w_data = _try_endpoints(
        f'/v0/persons/{person_id}/subjects', retries=2, timeout=6)
    if isinstance(w_data, list):
        for w in w_data:
            sb, raw = _relation_subject(w)
            if sb.get('id') and sb.get('type') in (1, 2, 3, 4, 6):
                brief = _subject_brief(sb)
                relation = raw.get('relation') or ''
                if relation:
                    brief['role'] = relation
                works.append(brief)
    result = {
        'ok': True,
        'id': row.get('id'),
        'name': row.get('name') or _infobox_value(infobox, ('简体中文名', '中文名')) or '',
        'original': row.get('name') or '',
        'image': _image(row.get('images') or {}),
        'summary': _clean(row.get('summary')),
        'facts': facts,
        'works': _dedup_titles(works)[:15],
        'url': f'https://bgm.tv/person/{person_id}',
        'error': '',
    }
    cache.set(key, result, FAIL_TTL if not result['ok'] else CACHE_TTL)
    return result


def search_bangumi_persons(query, limit=8):
    """按名称搜索 Bangumi 人物（声优 / 监督 / 动画师等）。"""
    query = query.strip()
    if not query:
        return {'ok': True, 'items': [], 'error': ''}
    key = _cache_key('search-persons', query)
    cached = cache.get(key)
    if cached is not None:
        return cached
    data = _try_endpoints(
        '/v0/search/persons', {'keyword': query, 'limit': limit, 'offset': 0})
    if data is None:
        result = {'ok': False, 'items': [], 'error': 'Bangumi 人物搜索暂时无法访问'}
    else:
        items = []
        for row in data.get('data', [])[:limit]:
            name = row.get('name') or _infobox_value(
                row.get('infobox'), ('简体中文名', '中文名')) or ''
            items.append({
                'id': row.get('id'),
                'name': name,
                'original': row.get('name') or '',
                'image': _image(row.get('images') or {}),
                'kind': 'anime_person',
            })
        result = {'ok': True, 'items': items, 'error': ''}
    cache.set(key, result, FAIL_TTL if not result['ok'] else CACHE_TTL)
    return result
