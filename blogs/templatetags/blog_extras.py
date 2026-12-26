"""头像显示相关的自定义模板过滤器。"""

from django import template
from django.contrib.auth import get_user_model

from blogs.models import SiteSettings, UserProfile

register = template.Library()

User = get_user_model()


def _resolve_user(identity):
    """把 User 对象或 'u:<id>' 标识解析成用户对象，游客返回 None。"""
    if isinstance(identity, User):
        return identity
    text = str(identity or '')
    if text.startswith('u:'):
        try:
            return User.objects.filter(pk=int(text[2:])).first()
        except ValueError:
            return None
    return None


@register.filter(name='avatar_username')
def avatar_username(identity):
    """返回可点击个人主页的用户名；游客返回空串。"""
    user = _resolve_user(identity)
    return user.get_username() if user else ''


@register.filter(name='avatar_url')
def avatar_url(identity, display_name=''):
    """返回头像图片地址；未上传时站主回退到站点头像，普通用户返回空串。"""
    user = _resolve_user(identity)
    if user:
        profile = UserProfile.objects.filter(user=user).exclude(avatar='').first()
        if profile and profile.avatar:
            return profile.avatar.url
        if user.is_staff or user.is_superuser:
            site = SiteSettings.get()
            if site.avatar_image:
                return site.avatar_image.url
    elif str(display_name or '').strip() == SiteSettings.get().author_name:
        # 兼容早期没有 author_key 的站主评论
        site = SiteSettings.get()
        if site.avatar_image:
            return site.avatar_image.url
    return ''


@register.filter(name='avatar_initial')
def avatar_initial(display_name):
    """文字头像：取昵称首字，游客统一显示「游」。"""
    name = str(display_name or '').strip()
    if not name or name.startswith('游客'):
        return '游'
    return name[0].upper()


@register.filter(name='avatar_tone')
def avatar_tone(display_name):
    """按昵称生成稳定的配色类，让不同用户的文字头像易于区分。"""
    name = str(display_name or '').strip()
    total = sum(ord(ch) for ch in name)
    return f'tone-{total % 6}'
