"""创建演示账号、站点设置与各类示例内容（可重复执行，幂等）。

出于安全考虑，仓库中不保存任何明文密码：
- 可通过环境变量 BLOG_DEMO_PASSWORD / BLOG_ENCRYPTED_PASSWORD 指定密码；
- 未指定时自动生成随机密码并仅在终端输出一次，不会写入源码或报告。
"""

import os
import secrets

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from blogs.models import (
    BlogPost, Category, Comment, FriendLink, GuestbookMessage, MediaItem,
    SiteSettings,
)

OWNER_USERNAME = 'Yaegaki_Erika'

# 两篇初始短文（标题、正文，支持 Markdown）
STARTER_POSTS = [
    (
        '你好，欢迎来到我的个人博客',
        '## 关于这里\n\n'
        '你好！我是 **Yaegaki Erika**，很高兴在网络的角落里与你相遇。\n\n'
        '这个博客记录我把一个个想法慢慢做成作品的过程：从 Python 脚本、Django 网站，'
        '到前端的小动画，还有一些关于读书与生活的碎碎念。\n\n'
        '> 所有文章都无需登录即可阅读，欢迎随意逛逛。\n\n'
        '## 我能在这里做什么\n\n'
        '- 按 **时间** 或 **阅读量** 浏览文章\n'
        '- 通过分类和标签快速找到感兴趣的内容\n'
        '- 在文章下留言、点赞，或去留言板坐坐\n'
        '- 切换深色 / 浅色主题，听听轻音乐\n\n'
        '希望这里能给你带来一点灵感。',
        '随笔', ['Django', '博客搭建'],
    ),
    (
        '为什么我用 Django 搭建个人博客',
        '## 从零开始\n\n'
        'Python 最打动我的地方，是能把一个念头很快变成真正跑起来的程序。'
        '用 Django 搭建博客，则让我第一次完整地接触了「模型 — 视图 — 模板」的 Web 开发思路。\n\n'
        '## 学到的几件事\n\n'
        '### 数据与权限\n\n'
        '文章用 `BlogPost` 模型存储，包含标题、正文、时间与作者。'
        '只有作者本人才能编辑自己的文章，这是通过在处理表单之前校验 `owner` 实现的。\n\n'
        '### 两个独立表单\n\n'
        '发布用 `NewPostForm`，编辑用 `EditPostForm`，职责清晰、互不干扰。\n\n'
        '## 接下来\n\n'
        '我打算继续加上全文搜索、目录自动生成、邮件订阅等功能，'
        '让这个小小的站点慢慢长成自己喜欢的样子。',
        '技术', ['Python', 'Django', 'Web开发'],
    ),
]

# 附加示例文章（含一篇加密文章，展示加密功能）
EXTRA_POSTS = [
    (
        'Markdown 写作小贴士：让长文更易读',
        '## 善用标题层级\n\n'
        '长文最怕一整块密密麻麻的文字。用 `##` 和 `###` 划分章节，'
        '右侧就会自动生成目录，读者可以随时跳转。\n\n'
        '## 代码与引用\n\n'
        '行内代码用反引号包裹，例如 `render_markdown()`；'
        '代码块用三个反引号围起来。\n\n'
        '```python\ndef hello(name):\n    return f"你好，{name}"\n```\n\n'
        '> 好的排版，是对读者时间的尊重。\n\n'
        '## 强调重点\n\n'
        '用 **粗体** 标出关键词，用 *斜体* 表达语气，'
        '还可以插入 [外部链接](https://www.djangoproject.com/)。',
        '技术', ['Markdown', '写作'],
    ),
    (
        '私人笔记：我的 2026 年度计划（加密）',
        '## 只给自己看\n\n'
        '这是一篇 **加密文章**，用来演示私人笔记功能。'
        '只有输入博主分享的访问密码才能解锁全文。\n\n'
        '### 想完成的事\n\n'
        '- 读完 12 本书\n'
        '- 独立完成 3 个小项目\n'
        '- 保持每周运动三次\n\n'
        '访问密码由初始化脚本在终端输出，或由 BLOG_ENCRYPTED_PASSWORD 环境变量指定。',
        '随笔', ['私密', '计划'],
    ),
]


class Command(BaseCommand):
    help = '创建演示账号、站点设置与各类示例内容。'

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset',
            action='store_true',
            help='创建示例内容前，先清空所有文章、评论与留言。',
        )

    def handle(self, *args, **options):
        User = get_user_model()
        # 密码只来自环境变量或本次随机生成，绝不写入仓库
        demo_password = os.environ.get('BLOG_DEMO_PASSWORD', '').strip() or secrets.token_urlsafe(12)
        encrypted_password = os.environ.get('BLOG_ENCRYPTED_PASSWORD', '').strip() or secrets.token_urlsafe(10)

        if options['reset']:
            for model in (BlogPost, Comment, GuestbookMessage, FriendLink):
                model.objects.all().delete()
            self.stdout.write('已清空原有文章与互动数据。')

        # 站点设置（作者 Yaegaki Erika）
        site = SiteSettings.get()
        site.author_name = 'Yaegaki Erika'
        site.author_avatar = 'Y'
        site.author_bio = (
            '你好，我是 Yaegaki Erika。这里记录我把想法一步步做成作品的过程，'
            '涉及 Python、Django、前端与各种有趣的小项目。欢迎随意逛逛。'
        )
        site.location = '深圳'
        site.email = '1192846369@qq.com'
        site.github = 'https://github.com/crx606'
        site.save()

        # 超级用户 / 博客作者 Yaegaki_Erika
        owner, created = User.objects.get_or_create(
            username=OWNER_USERNAME,
            defaults={'email': '1192846369@qq.com', 'is_staff': True, 'is_superuser': True},
        )
        owner.set_password(demo_password)
        owner.is_staff = True
        owner.is_superuser = True
        owner.save()
        if created:
            self.stdout.write(f'已创建超级用户：{OWNER_USERNAME}')

        # 第二个账号 kai（用于权限测试）
        kai, created = User.objects.get_or_create(
            username='kai',
            defaults={'email': 'kai@example.com'},
        )
        kai.set_password(demo_password)
        kai.save()
        if created:
            self.stdout.write('已创建用户：kai')

        # 分类与标签
        cats = {}
        for name, desc in [('技术', '编程与开发笔记'), ('随笔', '生活与想法'), ('阅读', '读书观影记录')]:
            c, _ = Category.objects.get_or_create(name=name, defaults={'description': desc})
            cats[name] = c
        # 初始文章与附加文章（第 4 项为历史标签占位，当前模型使用多分类）
        all_posts = [(p, False) for p in STARTER_POSTS] + [(p, True) for p in EXTRA_POSTS]
        for (title, text, cat_name, _legacy_tags), is_extra in all_posts:
            if BlogPost.objects.filter(title=title, owner=owner).exists():
                continue
            post = BlogPost.objects.create(
                title=title, text=text, owner=owner,
                views=42 if title.startswith('你好') else 18,
            )
            post.categories.add(cats[cat_name])
            if title.endswith('（加密）'):
                post.is_encrypted = True
                post.set_password(encrypted_password)
                post.save()
            self.stdout.write(f'已创建文章：{title}')

        # 友链
        for name, url, desc in [
            ('Django 官方网站', 'https://www.djangoproject.com/', 'Web 框架，快速开发高质量网站'),
            ('Python 官方网站', 'https://www.python.org/', '优雅而强大的编程语言'),
            ('MDN Web Docs', 'https://developer.mozilla.org/', 'Web 开发者的权威参考文档'),
        ]:
            FriendLink.objects.get_or_create(
                name=name, defaults={'url': url, 'description': desc, 'status': 'approved'},
            )

        # 书影游清单
        media = [
            ('book', '流畅的 Python', 'Luciano Ramalho', 5, 'done', '深入理解 Python 设计的必读之作。'),
            ('book', '深入理解计算机系统', 'Randal E. Bryant', 5, 'doing', '慢慢啃，每章都有新收获。'),
            ('movie', '千与千寻', '宫崎骏', 5, 'done', '每次重看都依然动人。'),
            ('movie', '心灵奇旅', '彼特·道格特', 4, 'done', '关于生活本身的一封温柔情书。'),
            ('game', '星露谷物语', 'ConcernedApe', 5, 'doing', '种田养老，治愈系天花板。'),
            ('game', '塞尔达传说：旷野之息', 'Nintendo', 5, 'done', '自由探索的极致体验。'),
        ]
        owner = get_user_model().objects.filter(username=OWNER_USERNAME).first()
        for kind, title, creator, rating, status, comment in media:
            MediaItem.objects.get_or_create(
                kind=kind, title=title, owner=owner,
                defaults={'creator': creator, 'rating': rating, 'status': status, 'comment': comment},
            )

        # 留言板示例
        if not GuestbookMessage.objects.exists():
            GuestbookMessage.objects.create(author='路过的访客', content='博客好漂亮，主题切换很喜欢！')
            GuestbookMessage.objects.create(author='小陈', content='期待更多 Django 相关的文章～')

        self.stdout.write(self.style.SUCCESS(
            f'演示数据就绪 —— 博主：{site.author_name}，'
            f'账号 {OWNER_USERNAME} / kai，共 {BlogPost.objects.count()} 篇文章。'
        ))
        self.stdout.write(self.style.WARNING(
            f'演示账号密码（仅本次输出，未写入仓库）：{demo_password}'
        ))
        self.stdout.write(self.style.WARNING(
            f'加密文章访问密码（仅本次输出，未写入仓库）：{encrypted_password}'
        ))
