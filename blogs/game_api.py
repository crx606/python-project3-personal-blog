"""外部游戏/角色资料查询：VNDB、Bangumi 与 NextMoe（六源对齐）。

仅使用 Python 标准库，带超时、缓存与失败降级，避免外部接口不可用影响博客页面。
- VNDB / Bangumi：提供评分、评分人数与详细资料卡。
- NextMoe·未萌 API v2：把 VNDB、Bangumi、ErogameScape（批评空间）、DLsite、
  Ci-en、Getchu 六源对齐，一次返回三源评分与票数、游戏资料卡与角色档案卡。
"""

import datetime
import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from django.core.cache import cache

# Bangumi 官方接口在中国大陆常被网络屏蔽，优先使用社区维护的只读反代，失败再回退官方。
BANGUMI_ENDPOINTS = [
    'https://bgmapi.anibt.net',   # 社区反代（携带图片反代，国内可直连）
    'https://api.bgm.tv',         # 官方接口（海外/直连环境可用）
]

TIMEOUT = 8          # 单次请求超时（秒）
CACHE_TTL = 600      # 结果缓存 10 分钟，减少外部请求
USER_AGENT = 'YaegakiBlog/1.0 (+https://github.com/crx606)'


def _cache_key(platform, query):
    """用哈希生成安全的缓存键，避免空格/冒号等字符触发警告。"""
    digest = hashlib.md5(query.lower().encode('utf-8')).hexdigest()
    return f'game-{platform}-{digest}'


def _post_json(url, payload, extra_headers=None, timeout=TIMEOUT):
    """发送 JSON POST 请求并返回解析后的 dict；失败时抛出最后一类异常。"""
    data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    headers = {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        'User-Agent': USER_AGENT,
    }
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, data=data, headers=headers, method='POST')
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode('utf-8'))


def _get_json(url, timeout=TIMEOUT):
    """发送 GET 请求并返回解析后的 dict。"""
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode('utf-8'))


def _clean_bbcode(text):
    """去掉 VNDB 简介中的 BBCode 标记与多余空白。"""
    if not text:
        return ''
    text = re.sub(r'\[/?[a-zA-Z0-9=*"#]+\]', '', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def _norm_title(text):
    """规范化作品标题用于去重：去空白、标点、统一大小写与常见简繁/日文差异。"""
    if not text:
        return ''
    text = re.sub(r'[\s\-_·:：!！?？、,，.。/\\()（）\[\]「」『』]+', '', str(text)).lower()
    # 常见异体/简繁归一，避免「壳之少女」与「殻ノ少女」之类被当成不同作品
    for a, b in (('殻', '壳'), ('ノ', '之'), ('_sn', ''), ('～', ''), ('~', '')):
        text = text.replace(a, b)
    return text


def _format_length(minutes):
    """把分钟数格式化为「约 X 小时 Y 分钟」。"""
    if not minutes or minutes <= 0:
        return ''
    hours, mins = divmod(int(minutes), 60)
    if hours and mins:
        return f'约 {hours} 小时 {mins} 分钟'
    if hours:
        return f'约 {hours} 小时'
    return f'约 {mins} 分钟'


def _infobox_value(infobox, keys):
    """从 Bangumi infobox 中按候选键提取纯文本值。"""
    for item in infobox or []:
        if item.get('key') in keys:
            value = item.get('value')
            if isinstance(value, str):
                return value.strip()
            if isinstance(value, list):
                parts = [v.get('v', '') if isinstance(v, dict) else str(v) for v in value]
                return '、'.join(p for p in parts if p)
    return ''


def search_vndb(query):
    """在 VNDB 搜索游戏，返回丰富的资料卡信息。

    VNDB kana API：POST https://api.vndb.org/kana/vn
    rating 为贝叶斯评分（10-100），votecount 为投票人数，length_minutes 为游玩时长（分钟）。
    """
    query = query.strip()
    if not query:
        return {'ok': True, 'items': [], 'error': ''}
    key = _cache_key('vndb', query)
    cached = cache.get(key)
    if cached is not None:
        return cached

    fields = (
        'title, alttitle, image.url, released, rating, votecount, '
        'length, length_minutes, developers.name, description, '
        'tags.name, tags.rating, tags.spoiler, '
        'relations.id, relations.title, relations.relation'
    )
    payload = {
        'filters': ['search', '=', query],
        'fields': fields,
        'sort': 'searchrank',
        'results': 8,
    }
    try:
        data = _post_json('https://api.vndb.org/kana/vn', payload)
        items = []
        for row in data.get('results', []):
            rating = row.get('rating')
            # 标签：过滤剧透等级 <=1，按热度排序取前 12 个
            tags = sorted(
                [t for t in (row.get('tags') or []) if (t.get('spoiler') or 0) <= 1],
                key=lambda t: t.get('rating') or 0,
                reverse=True,
            )[:12]
            # 关联游戏：保留标题、关系类型与原站链接
            relations = [
                {
                    'title': r.get('title') or '',
                    'relation': r.get('relation') or '',
                    'url': f"https://vndb.org/{r.get('id', '')}",
                }
                for r in (row.get('relations') or []) if r.get('title')
            ][:8]
            image = row.get('image') or {}
            cover = image.get('url') if isinstance(image, dict) else ''
            items.append({
                'title': row.get('title') or '',
                'original': row.get('alttitle') or '',
                'cover': cover or '',
                'score': round(rating / 10, 2) if rating is not None else None,
                'votes': row.get('votecount') or 0,
                'date': (row.get('released') or '')[:10],
                'length': _format_length(row.get('length_minutes')),
                'developers': [d.get('name') for d in (row.get('developers') or []) if d.get('name')],
                'description': _clean_bbcode(row.get('description'))[:500],
                'tags': [t.get('name') for t in tags if t.get('name')],
                'relations': relations,
                'url': f"https://vndb.org/{row.get('id', '')}",
            })
        result = {'ok': True, 'items': items, 'error': ''}
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
        result = {'ok': False, 'items': [], 'error': f'VNDB 暂时无法访问：{exc}'}

    cache.set(key, result, CACHE_TTL)
    return result


def _parse_bangumi_rows(rows, base):
    """把 Bangumi 条目统一解析为资料卡字典，只保留游戏（type=4）。"""
    items = []
    for row in rows:
        if row.get('type') != 4:
            continue
        rating = row.get('rating') or {}
        score = rating.get('score')
        infobox = row.get('infobox') or []
        tags = [t.get('name') for t in (row.get('tags') or []) if t.get('name')]
        images = row.get('images') or {}
        cover = row.get('image') or images.get('large') or images.get('common') or ''
        # 图片反代返回的是 http 链接，统一升级为 https 避免浏览器混合内容拦截
        if cover.startswith('http://'):
            cover = 'https://' + cover[7:]
        items.append({
            'title': row.get('name_cn') or row.get('name') or '',
            'original': row.get('name') or '',
            'cover': cover,
            'score': round(float(score), 2) if score is not None else None,
            'votes': rating.get('total') or 0,
            'date': row.get('date') or _infobox_value(infobox, ('发行日期',)),
            'length': '',
            'developers': [d for d in _infobox_value(infobox, ('开发', '开发商')).split('、') if d],
            'description': (row.get('summary') or '').strip()[:500],
            'tags': tags[:12],
            'relations': [],
            'url': f"{base.rstrip('/')}/subject/{row.get('id', '')}",
        })
    return items


def search_bangumi(query):
    """在 Bangumi 搜索游戏（type=4），返回评分、评分人数及资料卡信息。

    依次尝试社区反代与官方接口；反代的搜索端点忽略 filter.type，因此在代码中过滤 type=4。
    """
    query = query.strip()
    if not query:
        return {'ok': True, 'items': [], 'error': ''}
    key = _cache_key('bangumi', query)
    cached = cache.get(key)
    if cached is not None:
        return cached

    last_error = ''
    for base in BANGUMI_ENDPOINTS:
        try:
            # 反代不解析 filter.type，故用不带 filter 的请求并在解析时过滤；
            # 官方接口同样兼容不带 filter 的写法，逻辑保持一致。
            data = _post_json(
                f'{base}/v0/search/subjects',
                {'keyword': query, 'limit': 20, 'offset': 0},
                timeout=6,
            )
            items = _parse_bangumi_rows(data.get('data', []), 'https://bgm.tv')
            # 优先按评分人数排序，让最相关的热门游戏排在前面
            items.sort(key=lambda x: x.get('votes') or 0, reverse=True)
            result = {'ok': True, 'items': items[:8], 'error': ''}
            cache.set(key, result, CACHE_TTL)
            return result
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
            last_error = str(exc)

    result = {'ok': False, 'items': [], 'error': f'Bangumi 暂时无法访问：{last_error}'}
    cache.set(key, result, CACHE_TTL)
    return result


# ==========================================================================
# NextMoe·未萌 API v2（六源对齐：VNDB / Bangumi / ErogameScape / DLsite / Ci-en / Getchu）
# --------------------------------------------------------------------------
# 一次请求即可取得 EGS（批评空间）、VNDB、Bangumi 三源评分与票数，以及游戏资料卡、
# 角色档案卡所需的封面、原名、生日、三围、CV、标签、属性、所属作品等全部字段。
# 官方文档：https://developer.nextmoe.dev/；匿名按 IP 限流，支持 ETag 缓存。
# ==========================================================================

NEXTMOE_BASE = 'https://api.nextmoe.dev/v2'
NEXTMOE_HEADERS = {'User-Agent': USER_AGENT, 'Accept': 'application/json'}


def _nextmoe_get(path, params=None):
    """向 NextMoe v2 发送 GET 请求并返回解析后的 JSON。

    默认附带 nsfw=true，以覆盖成人向 Galgame 与角色（与示例资料卡一致）；
    失败时抛出最后一类异常，由上层统一降级。
    """
    query = {'nsfw': 'true'}
    if params:
        query.update(params)
    url = f'{NEXTMOE_BASE}{path}?{urllib.parse.urlencode(query)}'
    req = urllib.request.Request(url, headers=NEXTMOE_HEADERS)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read().decode('utf-8'))


def _zh_value(obj, fallback=''):
    """从带 localized 字段的对象中取简体中文名，缺失时回退到指定值。"""
    if not isinstance(obj, dict):
        return fallback
    localized = obj.get('localized') or {}
    zh = localized.get('zh-Hans') or {}
    value = zh.get('value') if isinstance(zh, dict) else None
    return value or obj.get('display_name') or fallback


def _intro_zh(intros):
    """从简介列表中挑选中文简介，并标注是否为机翻。

    优先简体中文，其次日文，最后英文；返回 (文本, 是否机翻)。
    """
    if not intros:
        return '', False
    for lang in ('zh-Hans', 'zh-TW', 'ja', 'en'):
        for item in intros:
            if item.get('lang') == lang and item.get('value'):
                text = re.sub(r'\s*\\\s*\n', '\n', item['value'])
                return text.strip(), bool(item.get('is_machine'))
    return '', False


def _external_id(refs, source, prefix=''):
    """从 refs 列表中提取指定来源的外部编号，如 vndb 的 v56633 / c24596。"""
    for ref in refs or []:
        if ref.get('source') == source:
            ext = str(ref.get('external_id') or '')
            if not prefix or ext.startswith(prefix):
                return ext
    return ''


def _zodiac(month, day):
    """根据月日计算星座中文名。"""
    if not month or not day:
        return ''
    borders = [
        (1, 20, '水瓶座'), (2, 19, '双鱼座'), (3, 21, '白羊座'),
        (4, 20, '金牛座'), (5, 21, '双子座'), (6, 22, '巨蟹座'),
        (7, 23, '狮子座'), (8, 23, '处女座'), (9, 23, '天秤座'),
        (10, 24, '天蝎座'), (11, 23, '射手座'), (12, 22, '摩羯座'),
    ]
    name = '摩羯座'
    for m, d, zodiac in borders:
        if (month, day) >= (m, d):
            name = zodiac
    return name


def _days_to_birthday(birthday):
    """计算从今天到下一个生日的天数；birthday 形如 '10-01'。"""
    try:
        month, day = (int(x) for x in birthday.split('-'))
        today = datetime.date.today()
        next_bday = datetime.date(today.year, month, day)
        if next_bday < today:
            next_bday = datetime.date(today.year + 1, month, day)
        return (next_bday - today).days
    except (ValueError, AttributeError):
        return None


def _vndb_length(vndb_id):
    """按 VNDB 作品编号补查游玩时长（分钟）；NextMoe 本身不提供时长字段。"""
    if not vndb_id or not vndb_id.startswith('v'):
        return ''
    key = _cache_key('vndb-length', vndb_id)
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        payload = {
            'filters': ['id', '=', vndb_id],
            'fields': 'length_minutes',
            'results': 1,
        }
        data = _post_json('https://api.vndb.org/kana/vn', payload, timeout=5)
        rows = data.get('results') or []
        length = _format_length(rows[0].get('length_minutes')) if rows else ''
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError, IndexError):
        length = ''
    cache.set(key, length, CACHE_TTL)
    return length


def _egs_url(raw_url, refs=None):
    """把 NextMoe 返回的批评空间链接规范化到 erogamescape.org 主域名。

    NextMoe 的 links 常给出已失效的 erogamescape.dyndns.org 旧域名，
    这里提取 game=<编号> 并改写成 erogamescape.org 的现行游戏页地址。
    """
    gid = ''
    if raw_url:
        m = re.search(r'[?&]game=(\d+)', raw_url)
        if m:
            gid = m.group(1)
    if not gid:
        gid = _external_id(refs, 'erogamescape')
    if gid:
        return f'https://erogamescape.org/~ap2/ero/toukei_kaiseki/game.php?game={gid}'
    return raw_url or ''


def _nextmoe_ratings(ratings):
    """把 NextMoe 多源评分整理为 EGS / VNDB / Bangumi 三源快照。"""
    scores = {r.get('source'): r for r in (ratings or []) if r.get('source')}

    def pick(source, scale=10):
        row = scores.get(source) or {}
        score = row.get('score')
        votes = row.get('vote_count') or 0
        # EGS 为百分制，这里保留原始分值用于展示；VNDB/Bangumi 为 10 分制
        value = round(float(score), 2) if score is not None else None
        return {'score': value, 'votes': votes, 'scale': scale}

    return {
        'egs': pick('erogamescape', 100),
        'vndb': pick('vndb', 10),
        'bangumi': pick('bangumi', 10),
    }


def search_nextmoe_works(query, limit=6):
    """按名称搜索 NextMoe 作品，返回候选列表（含 id、中文名、原名、封面与三源评分）。"""
    query = query.strip()
    if not query:
        return {'ok': True, 'items': [], 'error': ''}
    key = _cache_key('nextmoe-works', query)
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        data = _nextmoe_get(
            '/catalog/works',
            {'q': query, 'limit': limit, 'view': 'full'},
        )
        items = []
        for row in data.get('items', []):
            ids = _nextmoe_ratings(row.get('ratings'))
            cover = (row.get('cover') or {}).get('url') or ''
            items.append({
                'id': row.get('id'),
                'title': _zh_value(row) or row.get('display_name') or '',
                'original': row.get('display_name') or '',
                'cover': cover,
                'date': row.get('release_date') or '',
                'vndb_id': _external_id(row.get('refs'), 'vndb', 'v'),
                'ratings': ids,
            })
        result = {'ok': True, 'items': items, 'error': ''}
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
        result = {'ok': False, 'items': [], 'error': f'NextMoe 暂时无法访问：{exc}'}
    cache.set(key, result, CACHE_TTL)
    return result


def get_nextmoe_work(work_id):
    """取得单部作品的完整资料卡，字段对齐「游戏资料卡」排版。"""
    key = _cache_key('nextmoe-work', str(work_id))
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        w = _nextmoe_get(f'/catalog/works/{work_id}', {'view': 'full'})
        links = _nextmoe_get(f'/catalog/works/{work_id}/links')
        characters = _nextmoe_get(f'/catalog/works/{work_id}/characters', {'limit': 100})
        credits = _nextmoe_get(f'/catalog/works/{work_id}/credits', {'limit': 100})

        # 中文副标题与原名
        title = _zh_value(w) or w.get('display_name') or ''
        original = w.get('display_name') or ''
        zh_alt = (w.get('localized') or {}).get('zh-Hans') or {}

        # 三站原站链接与 VNDB 编号
        link_map = {ln.get('source'): ln.get('url') for ln in links.get('items', [])}
        vndb_id = _external_id(w.get('refs'), 'vndb', 'v')

        # 公司：区分开发 / 发行商，并保留 NextMoe 公司 ID 以便点击查公司档案
        developers, publishers = [], []
        developer_items, publisher_items = [], []
        seen_dev, seen_pub = set(), set()
        for comp in w.get('companies') or []:
            name = _zh_value(comp) or comp.get('display_name') or ''
            if not name:
                continue
            cid = str(comp.get('id') or '')
            if comp.get('company_kind') == 'publisher' and name not in seen_pub:
                seen_pub.add(name)
                publishers.append(name)
                publisher_items.append({'id': cid, 'name': name})
            if comp.get('attribution_role') == 'developer' and name not in seen_dev:
                seen_dev.add(name)
                developers.append(name)
                developer_items.append({'id': cid, 'name': name})
        if not developers:
            developers = [c['display_name'] for g in (credits.get('items') or [])
                          if g.get('role_key') == 'developer'
                          for c in g.get('credits', []) if c.get('display_name')]
            developer_items = [{'id': '', 'name': n} for n in developers]

        # 平台与版本日期范围
        releases = w.get('releases') or []
        platform_map = {'win': 'Windows', 'ps4': 'PS4', 'ps5': 'PS5', 'swi': 'Switch',
                        'xb1': 'Xbox One', 'mac': 'macOS', 'android': 'Android', 'ios': 'iOS'}
        platforms = []
        for rel in releases:
            for p in rel.get('platforms') or ([rel['platform']] if rel.get('platform') else []):
                label = platform_map.get(p, p)
                if label and label not in platforms:
                    platforms.append(label)
        rel_dates = sorted(r.get('date') for r in releases if r.get('date'))
        version_count = len(releases)
        version_span = ''
        if rel_dates:
            version_span = f'{version_count} 版 · {rel_dates[0]}'
            if len(rel_dates) > 1 and rel_dates[-1] != rel_dates[0]:
                version_span += f' ~ {rel_dates[-1]}'

        # 分级、引擎、语言、发售状态
        rating_map = {'r18': 'PC 18+', 'sensitive': 'PC 15+', 'all_ages': '全年龄'}
        age_rating = rating_map.get(w.get('content_rating'), '')
        status = {'released': '已发售', 'upcoming': '即将发售', 'unknown': '待定'}.get(
            w.get('release_status'), '')
        engines = [e.get('display_name') for e in (w.get('engines') or []) if e.get('display_name')]
        lang_map = {'ja': '日语', 'en': '英语', 'zh-Hans': '简体中文', 'zh-TW': '繁体中文'}
        olang = lang_map.get(w.get('olang'), w.get('olang') or '')

        # 简介（中文优先）
        intro, intro_machine = _intro_zh(w.get('intros'))

        # 标签：只保留规范的内容标签（tag_kind=content），过滤元标签、年份与人名等自由条目
        # 同时保留字符串列表 tags（兼容旧接口）与带 id 的 tag_items（可点击查标签档案）
        tags = []
        tag_items = []
        seen_tags = set()
        for t in w.get('tags') or []:
            if t.get('tag_kind') != 'content' or not t.get('id'):
                continue
            if (t.get('spoiler') or 'none') != 'none' or t.get('is_sexual'):
                continue
            name = _zh_value(t)
            if name and name not in seen_tags:
                seen_tags.add(name)
                tags.append(name)
                tag_items.append({'id': str(t.get('id')), 'name': name})
            if len(tags) >= 16:
                break

        # 角色（可点进角色档案）
        chars = []
        for c in characters.get('items', []):
            chars.append({
                'id': c.get('id'),
                'name': _zh_value(c) or c.get('display_name') or '',
                'role': {'main': '主角', 'primary': '主要角色'}.get(c.get('roster_role'), ''),
            })

        # STAFF 分组与声优（按署名去重，保留 credit-name id 以便点击查人物档案）
        staff_groups = []
        voices = []
        voice_items = []

        def _credit_people(group):
            """把一组 credits 去重为 [{'id', 'name'}]，保留原顺序。"""
            seen, people = set(), []
            for c in group.get('credits', []):
                name = c.get('display_name')
                cid = str(c.get('id') or '')
                if not name or not cid or cid in seen:
                    continue
                seen.add(cid)
                people.append({'id': cid, 'name': name})
            return people

        for group in credits.get('items', []):
            key_name = group.get('role_key')
            people = _credit_people(group)
            names = [p['name'] for p in people]
            if key_name == 'voice-actor':
                voices = names
                voice_items = people
            elif names and key_name not in ('developer',):
                staff_groups.append({
                    'role': group.get('role_name') or key_name,
                    'names': names,
                    'people': people,
                })

        # 关联游戏（点击可跳转到本搜索页查询对应作品），按规范化标题去重
        relations = []
        seen_rel = set()
        for rel in w.get('relations') or []:
            rw = rel.get('work') or {}
            rtitle = _zh_value(rw) or rw.get('display_name') or ''
            rkey = _norm_title(rw.get('display_name') or '') or _norm_title(rtitle)
            if rkey and rkey in seen_rel:
                continue
            if rkey:
                seen_rel.add(rkey)
            relations.append({
                'id': rw.get('id'),
                'title': rtitle,
                'phrase': rel.get('phrase') or rel.get('relation_type') or '',
            })

        cover = (w.get('cover') or {}).get('url') or ''
        result = {
            'ok': True,
            'id': w.get('id'),
            'title': title,
            'subtitle': zh_alt.get('value') if title != original else '',
            'original': original,
            'cover': cover,
            'vndb_id': vndb_id,
            'code': vndb_id or (f"EGS {_external_id(w.get('refs'), 'erogamescape')}"
                                if _external_id(w.get('refs'), 'erogamescape') else ''),
            'ratings': _nextmoe_ratings(w.get('ratings')),
            'date': w.get('release_date') or '',
            'developers': developers,
            'publishers': publishers,
            'developer_items': developer_items,
            'publisher_items': publisher_items,
            'platforms': platforms,
            'status': status,
            'engines': engines,
            'age_rating': age_rating,
            'olang': olang,
            'intro': intro,
            'intro_machine': intro_machine,
            'tags': tags,
            'tag_items': tag_items,
            'characters': chars,
            'staff': staff_groups,
            'voices': voices,
            'voice_items': voice_items,
            'version_span': version_span,
            'length': _vndb_length(vndb_id),
            'relations': relations,
            # 三站原站链接：批评空间统一到 erogamescape.org 主域名（NextMoe 返回的 dyndns.org 旧域名已失效）
            'links': {
                'egs': _egs_url(link_map.get('erogamescape', ''), w.get('refs')),
                'vndb': link_map.get('vndb', ''),
                'bangumi': link_map.get('bangumi', ''),
            },
            'error': '',
        }
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
        result = {'ok': False, 'error': f'NextMoe 资料卡暂时无法访问：{exc}'}
    cache.set(key, result, CACHE_TTL)
    return result


def search_nextmoe_characters(query, limit=6):
    """按名称搜索 NextMoe 角色，返回候选列表（含 id、中文名、罗马名、头像）。"""
    query = query.strip()
    if not query:
        return {'ok': True, 'items': [], 'error': ''}
    key = _cache_key('nextmoe-chars', query)
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        data = _nextmoe_get('/catalog/characters', {'q': query, 'limit': limit})
        items = []
        for row in data.get('items', []):
            zh = (row.get('localized') or {}).get('zh-Hans') or {}
            ja = (row.get('localized') or {}).get('ja') or {}
            items.append({
                'id': row.get('id'),
                'name': _zh_value(row) or row.get('display_name') or '',
                'latin': ja.get('value') or row.get('latin') or '',
                'image': (row.get('image') or {}).get('url') or '',
            })
        result = {'ok': True, 'items': items, 'error': ''}
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
        result = {'ok': False, 'items': [], 'error': f'NextMoe 暂时无法访问：{exc}'}
    cache.set(key, result, CACHE_TTL)
    return result


def get_nextmoe_character(char_id):
    """取得单个角色的完整档案卡，字段对齐「人物档案」排版。"""
    key = _cache_key('nextmoe-char', str(char_id))
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        c = _nextmoe_get(f'/catalog/characters/{char_id}', {'view': 'full'})
        appearances = _nextmoe_get(
            f'/catalog/characters/{char_id}/appearances', {'limit': 100},
        )

        name = _zh_value(c) or c.get('display_name') or ''
        latin = ((c.get('localized') or {}).get('ja') or {}).get('value') or c.get('latin') or ''
        for alias in c.get('aliases') or []:
            if alias.get('lang') == 'ja' and alias.get('value') and not latin:
                latin = alias['value']

        # 生日、星座与距生日天数
        birthday = c.get('birthday') or ''
        b_month = b_day = None
        if birthday and '-' in birthday:
            try:
                b_month, b_day = (int(x) for x in birthday.split('-')[:2])
            except ValueError:
                pass
        birthday_cn = f'{b_month} 月 {b_day} 日' if b_month and b_day else birthday
        gender_map = {'female': '女性', 'male': '男性', 'other': '其他'}
        gender = gender_map.get(c.get('gender'), '')
        measure = c.get('measurements') or {}
        tri = '/'.join(str(measure.get(k)) for k in ('bust_cm', 'waist_cm', 'hip_cm')
                       if measure.get(k))

        # 人物简介（中文优先）
        intro, intro_machine = _intro_zh(c.get('intros'))

        # CV（从所属作品的配音表提取）
        voices = []
        for app in appearances.get('items', []):
            for v in app.get('voices') or []:
                vname = _zh_value(v) or v.get('display_name') or ''
                if vname and vname not in voices:
                    voices.append(vname)

        # 所属作品（每项可点击跳转到该作品的游戏资料卡）
        # NextMoe 可能把同一作品的不同发行/译名条目同时列出（如「壳之少女」与「殻ノ少女」），
        # 这里按规范化原名/标题去重，避免角色档案出现重复作品。
        works = []
        seen_work_keys = set()
        for app in appearances.get('items', []):
            w = app.get('work') or {}
            title = _zh_value(w) or w.get('display_name') or ''
            original = w.get('display_name') or ''
            keys = [_norm_title(original), _norm_title(title)]
            keys = [k for k in keys if k]
            if any(k in seen_work_keys for k in keys):
                continue
            seen_work_keys.update(keys)
            works.append({
                'id': w.get('id'),
                'title': title,
                'original': original,
                'cover': (w.get('cover') or {}).get('url') or '',
                'role': {'main': '主角', 'primary': '主要角色'}.get(app.get('roster_role'), ''),
            })

        # 角色属性：过滤剧透与成人向条目，中文优先；保留 id 以便点击查同属性角色
        traits = []
        trait_items = []
        seen_traits = set()
        for t in c.get('traits') or []:
            if t.get('spoiler') not in (None, 'none') or t.get('is_sexual'):
                continue
            tname = _zh_value(t)
            tid = str(t.get('id') or '')
            if tname and tname not in seen_traits:
                seen_traits.add(tname)
                traits.append(tname)
                trait_items.append({'id': tid, 'name': tname,
                                    'group': _zh_value({'localized': t.get('group_localized') or {}})
                                    or t.get('group') or ''})

        result = {
            'ok': True,
            'id': c.get('id'),
            'name': name,
            'latin': latin,
            'code': _external_id(c.get('refs'), 'vndb', 'c')
                    or (f"EGS {_external_id(c.get('refs'), 'erogamescape')}"
                        if _external_id(c.get('refs'), 'erogamescape') else ''),
            'image': (c.get('image') or {}).get('url') or '',
            'birthday': birthday_cn,
            'zodiac': _zodiac(b_month, b_day),
            'days_to_birthday': _days_to_birthday(birthday),
            'gender': gender,
            'height': f'{c.get("height_cm")}cm' if c.get('height_cm') else '',
            'measurements': tri,
            'blood_type': (c.get('blood_type') or '').upper(),
            'voices': voices,
            'intro': intro,
            'intro_machine': intro_machine,
            'works': works,
            'traits': traits,
            'trait_items': trait_items,
            'links': {
                'egs': _egs_url(
                    next((ln.get('url') for ln in c.get('links') or []
                          if ln.get('source') == 'erogamescape'), ''),
                    c.get('refs'),
                ),
                'vndb': next((ln.get('url') for ln in c.get('links') or []
                              if ln.get('source') == 'vndb'), ''),
                'bangumi': next((ln.get('url') for ln in c.get('links') or []
                                 if ln.get('source') == 'bangumi'), ''),
            },
            'error': '',
        }
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
        result = {'ok': False, 'error': f'NextMoe 角色档案暂时无法访问：{exc}'}
    cache.set(key, result, CACHE_TTL)
    return result


# ---------------------------------------------------------------------------
# 标签档案与制作人员档案（从游戏资料卡的标签 / 脚本 / 声优 / 画师点击直达）
# ---------------------------------------------------------------------------

def _nextmoe_work_brief(item):
    """把作品列表条目压缩为档案卡里的小作品项（标题、封面、三源评分）。"""
    return {
        'id': str(item.get('id') or ''),
        'title': _zh_value(item) or item.get('display_name') or '',
        'original': item.get('display_name') or '',
        'cover': (item.get('cover') or {}).get('url') or '',
        'ratings': _nextmoe_ratings(item.get('ratings')),
        'date': item.get('release_date') or '',
    }


def get_nextmoe_tag(tag_id, limit=24):
    """取得标签档案：名称、作品数、简介、父/子标签，以及带该标签的代表作品。"""
    key = _cache_key('nextmoe-tag', str(tag_id))
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        tag = _nextmoe_get(f'/catalog/tags/{tag_id}', {'view': 'full'})
        works_data = _nextmoe_get('/catalog/works', {
            'tag_id': str(tag_id), 'limit': limit, 'view': 'full', 'nsfw': 'true',
        })
        intro, _ = _intro_zh(tag.get('intros'))
        works = [_nextmoe_work_brief(it) for it in works_data.get('items', [])]
        result = {
            'ok': True,
            'id': str(tag.get('id') or tag_id),
            'name': _zh_value(tag) or tag.get('display_name') or '',
            'work_count': tag.get('work_count') or 0,
            'intro': intro,
            'parents': [{'id': str(p.get('id')), 'name': _zh_value(p) or p.get('display_name') or ''}
                        for p in tag.get('parents') or [] if p.get('id')],
            'children': [{'id': str(c.get('id')), 'name': _zh_value(c) or c.get('display_name') or ''}
                         for c in tag.get('children') or [] if c.get('id')],
            'works': works,
            'error': '',
        }
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
        result = {'ok': False, 'error': f'NextMoe 标签档案暂时无法访问：{exc}'}
    cache.set(key, result, CACHE_TTL)
    return result


def search_nextmoe_credit_names(query, limit=8):
    """按名称搜索制作人员署名（脚本 / 画师 / 声优等），返回候选列表。"""
    query = query.strip()
    if not query:
        return {'ok': True, 'items': [], 'error': ''}
    key = _cache_key('nextmoe-credits', query)
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        data = _nextmoe_get('/catalog/credit-names', {
            'q': query, 'limit': limit, 'nsfw': 'true',
        })
        items = []
        for c in data.get('items', []):
            items.append({
                'id': str(c.get('id') or ''),
                'name': _zh_value(c) or c.get('display_name') or '',
                'latin': c.get('latin') or '',
            })
        result = {'ok': True, 'items': items, 'error': ''}
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
        result = {'ok': False, 'items': [], 'error': f'NextMoe 制作人员搜索暂时无法访问：{exc}'}
    cache.set(key, result, CACHE_TTL)
    return result


def get_nextmoe_person(person_id, limit=60):
    """取得制作人员档案：姓名、别名、简介、原站链接，以及参与的作品与担任职责。"""
    key = _cache_key('nextmoe-person', str(person_id))
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        person = _nextmoe_get(f'/catalog/credit-names/{person_id}', {'view': 'full'})
        credits = _nextmoe_get(f'/catalog/credit-names/{person_id}/credits', {
            'limit': limit, 'nsfw': 'true',
        })
        intro, intro_machine = _intro_zh(person.get('intros'))
        links = {ln.get('source'): ln.get('url') for ln in person.get('links') or []}
        # 按作品去重，聚合该人在每部作品中的职责
        works_map = {}
        for nc in credits.get('items', []):
            wk = nc.get('work') or {}
            wid = str(wk.get('id') or '')
            if not wid or wid in works_map:
                continue
            roles = []
            for r in nc.get('roles') or []:
                label = r.get('role_name') or r.get('role_key') or ''
                ch = r.get('character_name')
                if label and ch:
                    label = f'{label}（{ch}）'
                if label and label not in roles:
                    roles.append(label)
            brief = _nextmoe_work_brief(wk)
            brief['roles'] = roles
            works_map[wid] = brief
        result = {
            'ok': True,
            'id': str(person.get('id') or person_id),
            'name': _zh_value(person) or person.get('display_name') or '',
            'latin': person.get('latin') or '',
            'aliases': [a.get('display_name') or a.get('value') for a in person.get('aliases') or []
                        if isinstance(a, dict) and (a.get('display_name') or a.get('value'))],
            'intro': intro,
            'intro_machine': intro_machine,
            'works': list(works_map.values()),
            'links': {
                'egs': _egs_url(links.get('erogamescape', ''), person.get('refs')),
                'vndb': links.get('vndb', ''),
                'bangumi': links.get('bangumi', ''),
            },
            'error': '',
        }
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
        result = {'ok': False, 'error': f'NextMoe 制作人员档案暂时无法访问：{exc}'}
    cache.set(key, result, CACHE_TTL)
    return result


# ---------------------------------------------------------------------------
# 游戏标签搜索：按标签名找标签，再进入标签档案查看带该标签的游戏
# ---------------------------------------------------------------------------

def get_popular_tags(limit=30):
    """取得热门内容标签（按作品数排序），用于标签搜索页的默认推荐。"""
    key = _cache_key('nextmoe-popular-tags', str(limit))
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        data = _nextmoe_get('/catalog/tags', {
            'limit': max(limit * 3, 60), 'sort': 'work_count', 'nsfw': 'true',
        })
        tags = []
        for t in data.get('items', []):
            if t.get('is_sexual') or t.get('tag_kind') != 'content':
                continue
            name = _zh_value(t) or t.get('display_name') or ''
            if name and t.get('id'):
                tags.append({'id': str(t['id']), 'name': name,
                             'work_count': t.get('work_count') or 0})
            if len(tags) >= limit:
                break
        result = {'ok': True, 'items': tags, 'error': ''}
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
        result = {'ok': False, 'items': [], 'error': f'NextMoe 热门标签暂时无法访问：{exc}'}
    cache.set(key, result, CACHE_TTL * 6)
    return result


# 高频通用标签（与具体题材无关），搜索结果中默认降权，除非用户直接搜索该词
_GENERIC_TAG_IDS = {
    '4', '120', '728', '872', '552', '1000', '1026', '1333', '731', '32',
    '1587', '38', '582', '669', '96', '800', '1202', '4',
}


def search_nextmoe_tags(query, limit=12):
    """按标签关键词搜索标签：合并热门标签模糊匹配与语义搜作品后的高频标签。"""
    query = query.strip()
    if not query:
        return {'ok': True, 'items': [], 'error': ''}
    key = _cache_key('nextmoe-tag-search', query)
    cached = cache.get(key)
    if cached is not None:
        return cached
    found = {}
    try:
        # 1) 热门标签中按名称包含匹配
        popular = get_popular_tags(200)
        for t in popular.get('items', []):
            if query.lower() in t['name'].lower():
                found[t['id']] = t
        # 2) 用语义搜索找相关作品，聚合其标签（可覆盖未进入热门榜的标签，如「温泉」）
        works = _nextmoe_get('/catalog/works', {
            'q': query, 'search_mode': 'hybrid', 'limit': 20,
            'view': 'full', 'nsfw': 'true',
        })
        counter, names = {}, {}
        for w in works.get('items', []):
            for t in w.get('tags') or []:
                tid = str(t.get('id') or '')
                if not tid or t.get('is_sexual') or (t.get('spoiler') or 'none') != 'none':
                    continue
                if tid in _GENERIC_TAG_IDS:
                    continue
                nm = _zh_value(t) or t.get('display_name') or ''
                if not nm:
                    continue
                counter[tid] = counter.get(tid, 0) + 1
                names[tid] = nm
        # 优先展示名称命中关键词的标签，其余按出现频次排序
        for tid, cnt in sorted(counter.items(), key=lambda kv: -kv[1]):
            if tid not in found:
                found[tid] = {'id': tid, 'name': names[tid], 'work_count': cnt}
        items = sorted(
            found.values(),
            key=lambda x: (0 if query.lower() in x['name'].lower() else 1,
                           -x['work_count']),
        )[:limit]
        result = {'ok': True, 'items': items, 'error': ''}
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
        result = {'ok': False, 'items': [], 'error': f'NextMoe 标签搜索暂时无法访问：{exc}'}
    cache.set(key, result, CACHE_TTL)
    return result


# ---------------------------------------------------------------------------
# 角色属性搜索与按属性查角色（角色卡的属性胶囊点击直达）
# ---------------------------------------------------------------------------

import os as _os

_TRAIT_INDEX_PATH = _os.path.join(_os.path.dirname(__file__), 'trait_index.json')
_TRAIT_INDEX_CACHE_KEY = 'game-nextmoe-trait-index'


def _load_trait_index():
    """载入本地属性索引（一次生成，免联网、瞬时匹配）。"""
    cached = cache.get(_TRAIT_INDEX_CACHE_KEY)
    if cached is not None:
        return cached
    try:
        with open(_TRAIT_INDEX_PATH, encoding='utf-8') as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = []
    cache.set(_TRAIT_INDEX_CACHE_KEY, data, CACHE_TTL * 72)
    return data


def search_nextmoe_traits(query, limit=12):
    """按关键词搜索角色属性，返回可点击的属性候选（id、中文名、分组）。"""
    query = query.strip()
    if not query:
        return {'ok': True, 'items': [], 'error': ''}
    index = _load_trait_index()
    q = query.lower()
    hits = []
    for t in index:
        name = t['name'] or ''
        latin = t.get('latin') or ''
        exact = name.lower() == q or latin.lower() == q
        zh_hit = q in name.lower()
        en_hit = q in latin.lower()
        if exact or zh_hit or en_hit:
            score = (0 if exact else (1 if zh_hit else 2), len(name))
            hits.append((score, t))
    hits.sort(key=lambda x: x[0])
    return {'ok': True, 'items': [t for _, t in hits[:limit]], 'error': ''}


def get_popular_traits(limit=20):
    """返回常用角色属性（按分组顺序抽样），供属性搜索页默认展示。"""
    index = _load_trait_index()
    # 优先展示短名称的通用属性（发色、眼镜、性格等），避免一次性列出过长条目
    picks = [t for t in index if 2 <= len(t['name']) <= 6]
    picks.sort(key=lambda t: (len(t['name']), int(t['id'])))
    return {'ok': True, 'items': picks[:limit], 'error': ''}


def get_nextmoe_trait_characters(trait_id, limit=24):
    """取得带某属性的角色档案列表（点击角色可进入角色档案卡）。"""
    trait_id = str(trait_id).strip()
    if not trait_id:
        return {'ok': False, 'trait': None, 'items': [], 'error': '缺少属性编号'}
    key = _cache_key('nextmoe-trait-chars', trait_id)
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        trait = _nextmoe_get(f'/catalog/traits/{trait_id}', {'view': 'full'})
        data = _nextmoe_get('/catalog/characters', {
            'trait_id': trait_id, 'limit': limit, 'view': 'full',
        })
        items = []
        for row in data.get('items', []):
            items.append({
                'id': str(row.get('id') or ''),
                'name': _zh_value(row) or row.get('display_name') or '',
                'latin': row.get('latin') or '',
                'image': (row.get('image') or {}).get('url') or '',
                'code': _external_id(row.get('refs'), 'vndb', 'c')
                        or (f"EGS {_external_id(row.get('refs'), 'erogamescape')}"
                            if _external_id(row.get('refs'), 'erogamescape') else ''),
            })
        result = {
            'ok': True,
            'trait': {
                'id': str(trait.get('id') or trait_id),
                'name': _zh_value(trait) or trait.get('display_name') or '',
                'group': _zh_value({'localized': trait.get('group_localized') or {}})
                         or trait.get('group') or '',
                'url': trait.get('url') or '',
            },
            'items': items,
            'error': '',
        }
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
        result = {'ok': False, 'trait': None, 'items': [],
                  'error': f'NextMoe 属性角色暂时无法访问：{exc}'}
    cache.set(key, result, CACHE_TTL)
    return result


# ==========================================================================
# 制作公司档案（NextMoe /catalog/companies）
# ==========================================================================

def search_nextmoe_companies(query, limit=12):
    """按名称搜索制作公司，返回候选列表（含 id、名称、作品数）。"""
    query = query.strip()
    if not query:
        return {'ok': True, 'items': [], 'error': ''}
    key = _cache_key('nextmoe-companies-search', query)
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        data = _nextmoe_get('/catalog/companies', {'q': query, 'limit': limit})
        items = []
        for comp in data.get('items', []):
            name = _zh_value(comp) or comp.get('display_name') or ''
            if comp.get('id') and name:
                items.append({
                    'id': str(comp.get('id')),
                    'name': name,
                    'work_count': comp.get('work_count') or 0,
                    'kind': 'company',
                })
        result = {'ok': True, 'items': items, 'error': ''}
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
        result = {'ok': False, 'items': [], 'error': f'NextMoe 公司搜索暂时无法访问：{exc}'}
    cache.set(key, result, CACHE_TTL)
    return result


def get_nextmoe_company(company_id, limit=24):
    """取得公司档案及旗下代表作品（点击作品可进入游戏资料卡）。"""
    company_id = str(company_id).strip()
    if not company_id:
        return {'ok': False, 'error': '缺少公司编号'}
    key = _cache_key('nextmoe-company', company_id)
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        comp = _nextmoe_get(f'/catalog/companies/{company_id}')
        # NextMoe v2 按公司筛作品的正确参数是 company_id（company 会被忽略）
        works_data = _nextmoe_get('/catalog/works', {
            'company_id': company_id, 'limit': limit, 'view': 'full',
        })
        works = []
        for row in works_data.get('items', []):
            title = _zh_value(row) or row.get('display_name') or ''
            if not row.get('id') or not title:
                continue
            works.append({
                'id': str(row.get('id')),
                'title': title,
                'original': row.get('display_name') or '',
                'cover': (row.get('cover') or {}).get('url') or '',
                'date': row.get('release_date') or '',
            })
        kind_map = {'publisher': '发行商 / 制作公司', 'developer': '开发公司'}
        result = {
            'ok': True,
            'id': str(comp.get('id') or company_id),
            'name': _zh_value(comp) or comp.get('display_name') or '',
            'latin': comp.get('latin') or '',
            'kind': 'company',
            'company_kind': kind_map.get(comp.get('company_kind'), comp.get('company_kind') or ''),
            'work_count': comp.get('work_count') or len(works),
            'follower_count': comp.get('follower_count') or 0,
            'logo': (comp.get('logo') or {}).get('url') or '',
            'works': works,
            'error': '',
        }
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
        result = {'ok': False, 'error': f'NextMoe 公司档案暂时无法访问：{exc}'}
    cache.set(key, result, CACHE_TTL)
    return result
