"""在真实运行的网站上复现作业访问规则与扩展功能。

用法：
    python manage.py runserver 127.0.0.1:8000
    # 通过环境变量传入 seed_demo 输出的演示账号密码（仓库不保存明文密码）
    BLOG_DEMO_PASSWORD=<你的密码> python evidence/verify_demo.py

仅依赖 Python 标准库。
"""

import http.cookiejar
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

BASE = 'http://127.0.0.1:8000'
PASSWORD = os.environ.get('BLOG_DEMO_PASSWORD', '').strip()
OWNER = 'Yaegaki_Erika'
if not PASSWORD:
    raise SystemExit(
        '请先设置环境变量 BLOG_DEMO_PASSWORD（与 seed_demo 输出的密码一致）：\n'
        '  Windows PowerShell: $env:BLOG_DEMO_PASSWORD="你的密码"; python evidence/verify_demo.py\n'
        '  Linux/macOS:        BLOG_DEMO_PASSWORD=你的密码 python evidence/verify_demo.py'
    )


class Browser:
    """用 CookieJar 模拟一个独立的浏览器会话。"""

    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar),
            NoRedirect(),  # 不自动跟随重定向，以便检查 302 的 Location
        )

    def request(self, method, path, data=None):
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        req = urllib.request.Request(BASE + path, data=body, method=method)
        try:
            resp = self.opener.open(req)
        except urllib.error.HTTPError as exc:
            resp = exc  # 403 等错误响应也作为正常结果返回
        html = resp.read().decode('utf-8', errors='replace')
        return resp.status, dict(resp.headers), html

    def get(self, path):
        return self.request('GET', path)

    def post(self, path, data):
        return self.request('POST', path, data)

    def csrf(self, path):
        """从页面中提取 CSRF 令牌。"""
        _, _, html = self.get(path)
        match = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', html)
        return match.group(1) if match else ''

    def login(self, username):
        """提交登录表单并返回状态码与跳转地址。"""
        token = self.csrf('/accounts/login/')
        status, headers, _ = self.post(
            '/accounts/login/',
            {'csrfmiddlewaretoken': token, 'username': username, 'password': PASSWORD},
        )
        assert status == 302, f'登录失败：{username}：{status}'
        return status, headers['Location']


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """禁止自动重定向，方便读取 302 响应头。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def strip_tags(html):
    """去掉 HTML 标签与脚本/样式内容，得到纯文本。"""
    text = re.sub(r'<script[\s\S]*?</script>|<style[\s\S]*?</style>', '', html)
    text = re.sub(r'<[^>]+>', ' ', text)
    return re.sub(r'\s+', ' ', text).strip()


def main():
    guest = Browser()  # 游客会话
    mina = Browser()   # 作者 Yaegaki_Erika 会话
    kai = Browser()    # 另一账号 Kai 会话

    print('=== 场景 1：游客打开首页并阅读文章 ===')
    status, _, html = guest.get('/')
    body = strip_tags(html)
    print(f'GET / -> {status}')
    print('存在作者介绍 Yaegaki Erika：', 'Yaegaki Erika' in body)
    print('存在初始文章 1：', '你好，欢迎来到我的个人博客' in body)
    print('存在初始文章 2：', '为什么我用 Django 搭建个人博客' in body)
    print('存在全文与导航：', '所有文章都无需登录' in body and '关于我' in body)
    assert status == 200 and 'Yaegaki Erika' in body and '你好，欢迎来到我的个人博客' in body

    print('\n=== 场景 2：游客尝试发布或编辑 ===')
    status, headers, _ = guest.get('/posts/new/')
    print(f'GET /posts/new/ -> {status} Location: {headers.get("Location")}')
    assert status == 302 and '/accounts/login/' in headers['Location']
    _, _, api_body = guest.get('/api/posts/')
    sample_id = json.loads(api_body)['posts'][0]['id']
    status, headers, _ = guest.get(f'/posts/{sample_id}/edit/')
    print(f'GET /posts/{sample_id}/edit/ -> {status} Location: {headers.get("Location")}')
    assert status == 302 and '/accounts/login/' in headers['Location']

    print('\n=== 场景 3：Yaegaki_Erika 发布文章并修改其标题 ===')
    print(f'{OWNER} 登录 ->', mina.login(OWNER))
    token = mina.csrf('/posts/new/')
    status, headers, _ = mina.post(
        '/posts/new/',
        {'csrfmiddlewaretoken': token, 'title': '现场验证草稿', 'text': '## 小标题\n\n正文内容。'},
    )
    print(f'POST /posts/new/ -> {status} Location: {headers.get("Location")}')
    assert status == 302
    post_path = headers['Location']
    post_id = post_path.rstrip('/').rsplit('/', 1)[-1]

    status, _, html = mina.get(post_path)
    print(f'GET {post_path} -> {status}，包含原始标题：', '现场验证草稿' in html)
    print('目录自动生成：', '文章目录' in html)
    token = mina.csrf(f'/posts/{post_id}/edit/')
    status, headers, _ = mina.post(
        f'/posts/{post_id}/edit/',
        {'csrfmiddlewaretoken': token, 'title': '现场验证已编辑标题', 'text': '## 小标题\n\n正文内容。'},
    )
    print(f'POST /posts/{post_id}/edit/ -> {status} Location: {headers.get("Location")}')
    status, _, html = guest.get(post_path)
    print(f'游客 GET {post_path} -> {status}，显示新标题：', '现场验证已编辑标题' in html)
    assert status == 200 and '现场验证已编辑标题' in html

    print('\n=== 场景 4：Kai 尝试编辑 Yaegaki_Erika 的文章 ===')
    print('Kai 登录 ->', kai.login('kai'))
    token = kai.csrf(f'/posts/{post_id}/edit/')
    status, _, html = kai.post(
        f'/posts/{post_id}/edit/',
        {'csrfmiddlewaretoken': token, 'title': '未授权篡改', 'text': '不应被保存'},
    )
    print(f'POST /posts/{post_id}/edit/ -> {status}')
    print('显示拒绝提示：', 'Change refused' in html)
    edit_status = status
    status, _, html = guest.get(post_path)
    print('标题仍为 Yaegaki_Erika 编辑后的标题：', '现场验证已编辑标题' in html)
    print('未授权标题不存在：', '未授权篡改' not in html)
    assert edit_status == 403 and '现场验证已编辑标题' in html

    print('\n=== 场景 5：扩展功能抽查 ===')
    status, _, html = guest.get('/?sort=views')
    print('按阅读量排序：', status == 200 and '按阅读量' in html)
    status, _, html = guest.get('/?q=Django')
    print('全文搜索：', status == 200 and '搜索结果' in html)
    status, _, html = guest.get('/api/posts/')
    print('文章 API：', status == 200 and '"posts"' in html)
    status, _, html = guest.get('/collections/?kind=book')
    print('书单：', status == 200 and '书单' in html)
    status, _, html = guest.get('/friends/')
    print('友链与申请：', status == 200 and '友链申请' in html)
    status, _, html = guest.get('/guestbook/')
    print('留言板：', status == 200 and '留言板' in html)
    assert status == 200

    print('\n全部场景通过')


if __name__ == '__main__':
    main()
