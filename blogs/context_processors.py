"""模板上下文处理器：让所有页面共享站点信息、访问次数与分类。"""

from .models import Category, MediaItem, Notification, SiteSettings


def blog_context(request):
    # 书影游清单按登录用户隔离，侧边栏数量也只统计当前用户自己的条目
    mine = (MediaItem.objects.filter(owner=request.user)
            if request.user.is_authenticated else MediaItem.objects.none())
    unread = (Notification.objects.filter(recipient=request.user, is_read=False).count()
              if request.user.is_authenticated else 0)
    return {
        'site': SiteSettings.get(),
        'all_categories': Category.objects.all(),
        # 侧边栏「书影游」悬停菜单显示各板块条目数量
        'collection_counts': {
            kind: mine.filter(kind=kind).count()
            for kind in ('book', 'movie', 'game')
        },
        # 右上角消息提醒铃铛的未读小红点
        'notification_unread': unread,
        # 站主可删除全站文章与评论
        'is_site_owner': bool(request.user.is_authenticated and (request.user.is_staff or request.user.is_superuser)),
    }
