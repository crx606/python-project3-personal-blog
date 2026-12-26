"""个人博客的数据模型。"""

from decimal import Decimal

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils.text import slugify

from .uploads import safe_avatar_path, safe_cover_path, safe_post_file_path


class SiteSettings(models.Model):
    """站点全局设置（单例）：作者信息、访问次数、订阅开关等，可在后台或前台修改。"""

    author_name = models.CharField('博主名称', max_length=80, default='Yaegaki Erika')
    author_bio = models.TextField(
        '自我介绍',
        default='你好，我是 Yaegaki Erika。这里记录我把想法一步步做成作品的过程，'
                '涉及 Python、Django、前端与各种有趣的小项目。欢迎随意逛逛。',
    )
    author_avatar = models.CharField('头像文字', max_length=4, default='Y')
    avatar_image = models.ImageField(
        '头像图片', upload_to=safe_avatar_path, blank=True, null=True,
        help_text='上传后优先于「头像文字」显示在首页、关于我与导航栏',
    )
    location = models.CharField('所在地', max_length=60, blank=True, default='深圳')
    email = models.EmailField('联系邮箱', blank=True, default='')
    github = models.URLField('GitHub 链接', blank=True, default='')
    visit_count = models.PositiveIntegerField('网站访问次数', default=0)
    allow_subscribe = models.BooleanField('开放邮件订阅', default=True)

    class Meta:
        verbose_name = '站点设置'
        verbose_name_plural = '站点设置'

    def __str__(self):
        return self.author_name

    @classmethod
    def get(cls):
        """获取唯一的站点设置记录，不存在时自动创建。"""
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class Category(models.Model):
    """文章分类。"""

    name = models.CharField('分类名称', max_length=60, unique=True)
    slug = models.SlugField('URL 标识', max_length=80, unique=True, blank=True)
    description = models.CharField('分类简介', max_length=200, blank=True)

    class Meta:
        verbose_name = '分类'
        verbose_name_plural = '分类'
        ordering = ['name']

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name, allow_unicode=True) or f'cat-{self.pk}'
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class BlogPost(models.Model):
    """个人博客中的一篇文章。"""

    title = models.CharField('标题', max_length=200, blank=True, default='')
    text = models.TextField('正文', blank=True, default='')
    cover = models.ImageField(
        '封面图片', upload_to=safe_cover_path, blank=True, null=True,
        help_text='可选，展示在文章列表卡片上',
    )
    date_added = models.DateTimeField('创建时间', auto_now_add=True)
    owner = models.ForeignKey(                     # 作者：关联 Django 用户
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,                  # 删除用户时其文章一并删除
        related_name='blog_posts',
        verbose_name='作者',
    )

    # —— 扩展字段 ——
    categories = models.ManyToManyField(
        Category, blank=True, related_name='posts', verbose_name='分类',
    )
    views = models.PositiveIntegerField('阅读量', default=0)
    likes = models.PositiveIntegerField('点赞数', default=0)
    is_encrypted = models.BooleanField('加密文章', default=False,
                                       help_text='勾选后需输入密码才能查看全文')
    password_hash = models.CharField('访问密码（哈希）', max_length=128, blank=True)
    is_draft = models.BooleanField(
        '草稿', default=False,
        help_text='勾选后仅作者本人可在「草稿箱」中查看和继续编辑，不对外公开',
    )
    _plain_password = None  # 仅在保存后用于内部校验，不入库

    class Meta:
        ordering = ['-date_added', '-id']  # 首页按日期倒序（最新在前）
        verbose_name = '文章'
        verbose_name_plural = '文章'

    def __str__(self):
        return self.title or (self.excerpt(24) or '无标题文章')

    def display_title(self, length=40):
        """列表与详情页展示用标题：未填标题时回退为正文摘要。"""
        return self.title.strip() or (self.excerpt(length) or '无标题文章')

    def set_password(self, raw_password):
        """设置加密文章的访问密码（哈希存储）。"""
        self.password_hash = make_password(raw_password)

    def check_password(self, raw_password):
        """校验加密文章密码。"""
        return bool(self.password_hash) and check_password(raw_password, self.password_hash)

    def excerpt(self, length=120):
        """生成正文摘要（去掉 Markdown 标记）。"""
        import re
        plain = re.sub(r'[#*`>\-\[\]()]', '', self.text)
        plain = re.sub(r'\s+', ' ', plain).strip()
        return plain[:length] + ('…' if len(plain) > length else '')


class PostAttachment(models.Model):
    """文章附件：图片、文档、压缩包等任意可下载文件。"""

    IMAGE_EXTS = {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.svg'}

    post = models.ForeignKey(
        BlogPost, on_delete=models.CASCADE, related_name='attachments',
        verbose_name='所属文章',
    )
    file = models.FileField('附件文件', upload_to=safe_post_file_path)
    original_name = models.CharField('原始文件名', max_length=255, blank=True)
    is_image = models.BooleanField('是否图片', default=False)
    size = models.PositiveIntegerField('文件大小（字节）', default=0)
    sort_order = models.PositiveIntegerField('排序', default=0)
    uploaded_at = models.DateTimeField('上传时间', auto_now_add=True)

    class Meta:
        ordering = ['sort_order', 'id']
        verbose_name = '文章附件'
        verbose_name_plural = '文章附件'

    def __str__(self):
        return self.display_name

    @property
    def display_name(self):
        return self.original_name or self.file.name.rsplit('/', 1)[-1]

    @property
    def size_human(self):
        """返回易读的文件大小，例如 1.2 MB。"""
        from .uploads import human_size
        return human_size(self.size)


class Comment(models.Model):
    """文章评论。"""

    post = models.ForeignKey(BlogPost, on_delete=models.CASCADE, related_name='comments',
                             verbose_name='文章')
    author = models.CharField('昵称', max_length=50)
    content = models.TextField('评论内容')
    created_at = models.DateTimeField('发表时间', auto_now_add=True)
    parent = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True,
                               related_name='replies', verbose_name='回复对象')
    likes = models.PositiveIntegerField('点赞数', default=0)
    author_key = models.CharField(
        '作者标识', max_length=64, blank=True, db_index=True,
        help_text='登录用户为 u:<id>，游客为 g:<会话令牌>，用于判定评论删除权限',
    )
    is_approved = models.BooleanField('已审核', default=True)

    class Meta:
        ordering = ['created_at']
        verbose_name = '评论'
        verbose_name_plural = '评论'

    def __str__(self):
        return f'{self.author} 评《{self.post.title}》'


class GuestbookMessage(models.Model):
    """留言板留言。"""

    author = models.CharField('昵称', max_length=50)
    content = models.TextField('留言内容')
    created_at = models.DateTimeField('留言时间', auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = '留言'
        verbose_name_plural = '留言板'

    def __str__(self):
        return f'{self.author}：{self.content[:20]}'


class FriendLink(models.Model):
    """友情链接及申请记录。"""

    STATUS_CHOICES = [
        ('approved', '已通过'),
        ('pending', '待审核'),
    ]
    name = models.CharField('站点名称', max_length=80)
    url = models.URLField('站点地址')
    description = models.CharField('站点简介', max_length=200, blank=True)
    status = models.CharField('状态', max_length=10, choices=STATUS_CHOICES, default='pending')
    created_at = models.DateTimeField('提交时间', auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = '友链'
        verbose_name_plural = '友链'

    def __str__(self):
        return self.name


class MediaItem(models.Model):
    """书影游清单条目：分为书籍 / 影视 / 游戏三类，各自有五档进度。

    每个登录用户拥有独立的清单与评分，互不可见也不可修改。
    """

    KIND_CHOICES = [
        ('book', '书籍'),
        ('movie', '影视'),
        ('game', '游戏'),
    ]
    STATUS_CHOICES = [
        ('wish', '想看/想玩'),
        ('doing', '在看/在玩'),
        ('done', '看过/玩过'),
        ('on_hold', '搁置'),
        ('dropped', '抛弃'),
    ]
    kind = models.CharField('类型', max_length=10, choices=KIND_CHOICES, default='book')
    external_id = models.CharField(
        '外部编号', max_length=40, blank=True, db_index=True,
        help_text='NextMoe 作品 ID 或豆瓣条目 ID，用于去重与回链',
    )
    source = models.CharField('资料来源', max_length=20, blank=True, default='')
    title = models.CharField('名称', max_length=200)
    original = models.CharField('原名', max_length=200, blank=True)
    creator = models.CharField('作者/导演/开发商', max_length=120, blank=True)
    cover = models.URLField('封面地址', max_length=500, blank=True)
    rating = models.DecimalField(
        '评分（0-10）', max_digits=3, decimal_places=1, default=Decimal('0.0'),
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('10'))],
        help_text='0 到 10 分之间，可输入一位小数，例如 8.5',
    )
    status = models.CharField('进度', max_length=10, choices=STATUS_CHOICES, default='wish')
    comment = models.TextField('短评', blank=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True,
        related_name='media_items', verbose_name='所属用户',
    )
    created_at = models.DateTimeField('添加时间', auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = '书影游条目'
        verbose_name_plural = '书影游清单'

    def __str__(self):
        return self.title


class Subscriber(models.Model):
    """邮件订阅者。"""

    email = models.EmailField('邮箱', unique=True)
    created_at = models.DateTimeField('订阅时间', auto_now_add=True)
    is_active = models.BooleanField('有效', default=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = '订阅者'
        verbose_name_plural = '邮件订阅'

    def __str__(self):
        return self.email


class MusicTrack(models.Model):
    """后台上传的音频曲目，供全站浮动播放器读取与播放。"""

    title = models.CharField('曲名', max_length=120)
    artist = models.CharField('歌手', max_length=80, blank=True)
    audio = models.FileField('音频文件', upload_to='music/')
    sort_order = models.PositiveIntegerField('排序', default=0)
    is_active = models.BooleanField('启用', default=True)
    created_at = models.DateTimeField('添加时间', auto_now_add=True)

    class Meta:
        ordering = ['sort_order', 'id']
        verbose_name = '音乐曲目'
        verbose_name_plural = '音乐曲目'

    def __str__(self):
        return self.title


class WishGame(models.Model):
    """「想玩清单」：从资料卡收藏的感兴趣游戏，每个用户各自独立。"""

    work_id = models.CharField('作品编号', max_length=20, db_index=True)
    title = models.CharField('游戏名', max_length=200)
    original = models.CharField('原名', max_length=200, blank=True)
    cover = models.URLField('封面地址', max_length=500, blank=True)
    developer = models.CharField('制作商', max_length=120, blank=True)
    score_egs = models.CharField('批评空间评分', max_length=10, blank=True)
    score_vndb = models.CharField('VNDB 评分', max_length=10, blank=True)
    score_bgm = models.CharField('Bangumi 评分', max_length=10, blank=True)
    note = models.TextField('备注', blank=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True,
        related_name='wish_games', verbose_name='所属用户',
    )
    created_at = models.DateTimeField('加入时间', auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = '想玩游戏'
        verbose_name_plural = '想玩清单'

    def __str__(self):
        return self.title


class ArticleFavorite(models.Model):
    """文章收藏：按访客标识（登录用户 u:<id> / 游客 g:<token>）去重。"""

    visitor_key = models.CharField('访客标识', max_length=64, db_index=True)
    post = models.ForeignKey(
        BlogPost, on_delete=models.CASCADE, related_name='favorites', verbose_name='文章',
    )
    created_at = models.DateTimeField('收藏时间', auto_now_add=True)

    class Meta:
        unique_together = [('visitor_key', 'post')]
        ordering = ['-created_at']
        verbose_name = '文章收藏'
        verbose_name_plural = '文章收藏'

    def __str__(self):
        return f'{self.visitor_key} 收藏《{self.post.title}》'


class BrowseHistory(models.Model):
    """浏览历史：每篇文章对每个访客保留一条，记录最近浏览时间。"""

    visitor_key = models.CharField('访客标识', max_length=64, db_index=True)
    post = models.ForeignKey(
        BlogPost, on_delete=models.CASCADE, related_name='browse_histories', verbose_name='文章',
    )
    viewed_at = models.DateTimeField('最近浏览时间', auto_now=True)

    class Meta:
        unique_together = [('visitor_key', 'post')]
        ordering = ['-viewed_at']
        verbose_name = '浏览历史'
        verbose_name_plural = '浏览历史'

    def __str__(self):
        return f'{self.visitor_key} 浏览《{self.post.title}》'


class LikeHistory(models.Model):
    """点赞历史：记录曾点赞过的文章（取消点赞后仍保留历史）。"""

    visitor_key = models.CharField('访客标识', max_length=64, db_index=True)
    post = models.ForeignKey(
        BlogPost, on_delete=models.CASCADE, related_name='like_histories', verbose_name='文章',
    )
    created_at = models.DateTimeField('首次点赞时间', auto_now_add=True)

    class Meta:
        unique_together = [('visitor_key', 'post')]
        ordering = ['-created_at']
        verbose_name = '点赞历史'
        verbose_name_plural = '点赞历史'

    def __str__(self):
        return f'{self.visitor_key} 点赞《{self.post.title}》'


class UserProfile(models.Model):
    """用户个人资料：保存每个注册用户自行上传的头像。

    未上传头像的用户在文章与评论处显示昵称首字头像；站主还会回退到站点头像。
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='profile', verbose_name='用户',
    )
    avatar = models.ImageField(
        '个人头像', upload_to=safe_avatar_path, blank=True, null=True,
        help_text='支持 JPG/PNG/GIF/WebP 等图片，最大 2 MB；上传后显示在文章与评论旁',
    )
    show_posts = models.BooleanField(
        '公开文章列表', default=True,
        help_text='关闭后，其他用户访问你的个人主页时看不到你发布的文章',
    )
    show_collections = models.BooleanField(
        '公开书影游评价', default=True,
        help_text='关闭后，其他用户访问你的个人主页时看不到你的书影游评分与短评',
    )
    show_following = models.BooleanField(
        '公开关注列表', default=True,
        help_text='关闭后，其他用户访问你的个人主页时看不到你关注了哪些用户',
    )
    show_followers = models.BooleanField(
        '公开粉丝列表', default=True,
        help_text='关闭后，其他用户访问你的个人主页时看不到关注你的用户',
    )

    class Meta:
        verbose_name = '用户资料'
        verbose_name_plural = '用户资料'

    def __str__(self):
        return f'{self.user.username} 的资料'


class UserFollow(models.Model):
    """用户关注关系：记录谁关注了谁，用于个人主页关注列表与发文提醒。"""

    follower = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='following', verbose_name='关注者',
    )
    followed = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='followers', verbose_name='被关注者',
    )
    created_at = models.DateTimeField('关注时间', auto_now_add=True)

    class Meta:
        unique_together = [('follower', 'followed')]
        ordering = ['-created_at', '-id']
        verbose_name = '用户关注'
        verbose_name_plural = '用户关注'
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(follower=models.F('followed')),
                name='no_self_follow',
            ),
        ]

    def __str__(self):
        return f'{self.follower} 关注 {self.followed}'


class Notification(models.Model):
    """消息通知：记录用户收到的新点赞、新评论、新回复与关注用户的新文章。"""

    KIND_CHOICES = [
        ('post_like', '文章点赞'),
        ('comment_like', '评论点赞'),
        ('comment', '新评论'),
        ('reply', '新回复'),
        ('new_post', '关注发文'),
    ]

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='notifications', verbose_name='接收人',
    )
    kind = models.CharField('通知类型', max_length=16, choices=KIND_CHOICES)
    actor = models.CharField('来源昵称', max_length=50)
    actor_key = models.CharField('来源标识', max_length=64, blank=True, db_index=True)
    post = models.ForeignKey(
        BlogPost, on_delete=models.CASCADE,
        related_name='notifications', verbose_name='相关文章',
    )
    comment = models.ForeignKey(
        Comment, on_delete=models.CASCADE, null=True, blank=True,
        related_name='notifications', verbose_name='相关评论',
    )
    reply_to = models.CharField('回复对象', max_length=50, blank=True)
    excerpt = models.CharField('内容摘要', max_length=180, blank=True)
    dedup_key = models.CharField('去重键', max_length=160, db_index=True)
    is_read = models.BooleanField('已读', default=False)
    created_at = models.DateTimeField('产生时间', auto_now_add=True)

    class Meta:
        unique_together = [('recipient', 'dedup_key')]
        ordering = ['-created_at', '-id']
        verbose_name = '消息通知'
        verbose_name_plural = '消息通知'

    def __str__(self):
        return f'{self.actor} {self.get_kind_display()} → {self.recipient}'

    @property
    def target_url(self):
        """点击通知后跳转的地址（评论/回复定位到对应评论）。"""
        url = reverse('post_detail', args=[self.post_id])
        return f'{url}#comment-{self.comment_id}' if self.comment_id else url

    @property
    def description(self):
        """通知正文描述，用于列表展示。"""
        title = self.post.display_title(28)
        if self.kind == 'post_like':
            return f'赞了你的文章《{title}》'
        if self.kind == 'comment_like':
            return f'赞了你在《{title}》下的评论'
        if self.kind == 'reply':
            target = f' @{self.reply_to}' if self.reply_to else ''
            return f'在《{title}》下回复了{target}的评论'
        if self.kind == 'new_post':
            return f'发布了新文章《{title}》'
        return f'评论了你的文章《{title}》'
