"""Blog 项目的 URL 路由配置。"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from blogs import views

urlpatterns = [
    path('', views.index, name='index'),                                # 公开首页
    path('posts/<int:post_id>/', views.post_detail, name='post_detail'),  # 文章详情
    path('posts/new/', views.new_post, name='new_post'),                # 发布文章（需登录）
    path('posts/upload-asset/', views.upload_asset, name='upload_asset'),  # 编辑器上传图片/附件
    path('posts/<int:post_id>/edit/', views.edit_post, name='edit_post'),  # 编辑文章（仅作者）
    path('posts/<int:post_id>/delete/', views.delete_post, name='delete_post'),  # 删除文章（作者或站主）
    path('drafts/', views.drafts, name='drafts'),                          # 草稿箱（需登录）
    path('drafts/<int:post_id>/publish/', views.publish_draft, name='publish_draft'),  # 发布草稿
    path('drafts/<int:post_id>/delete/', views.delete_draft, name='delete_draft'),    # 删除草稿
    path('posts/<int:post_id>/like/', views.like_post, name='like_post'),  # 点赞 / 取消点赞
    path('posts/<int:post_id>/comment/', views.post_detail, name='comment_post'),  # 评论由详情页处理
    path('comments/<int:comment_id>/like/', views.like_comment, name='like_comment'),  # 评论点赞 / 取消
    path('comments/<int:comment_id>/delete/', views.delete_comment, name='delete_comment'),  # 删除评论
    path('posts/<int:post_id>/favorite/', views.toggle_favorite, name='toggle_favorite'),  # 收藏 / 取消收藏
    path('history/', views.my_history, name='my_history'),                    # 浏览/点赞/评论历史
    path('favorites/', views.favorites, name='favorites'),                    # 收藏列表
    path('notifications/', views.notifications, name='notifications'),        # 消息提醒中心
    path('api/notifications/', views.api_notifications, name='api_notifications'),  # 未读消息数 API
    path('users/<str:username>/', views.user_profile, name='user_profile'),  # 用户个人主页
    path('users/<str:username>/follow/', views.toggle_follow, name='toggle_follow'),  # 关注 / 取消关注
    path('users/<str:username>/delete/', views.delete_account, name='delete_user_account'),  # 站主注销他人账号
    path('about/', views.about, name='about'),                          # 关于我
    path('about/edit/', views.about_edit, name='about_edit'),           # 编辑关于我
    path('friends/', views.friends, name='friends'),                    # 友链 + 申请
    path('guestbook/', views.guestbook, name='guestbook'),              # 留言板
    path('collections/', views.collections, name='collections'),        # 书影游清单
    path('collections/add/', views.collection_add, name='collection_add'),        # 加入书影游板块
    path('collections/status/', views.collection_status, name='collection_status'),  # 切换板块进度
    path('collections/update/', views.collection_update, name='collection_update'),  # 修改评分与短评
    path('collections/remove/', views.collection_remove, name='collection_remove'),  # 移出书影游
    path('wishlist/', views.wishlist, name='wishlist'),                 # 想玩清单
    path('wishlist/add/', views.wishlist_add, name='wishlist_add'),     # 加入想玩清单
    path('wishlist/remove/', views.wishlist_remove, name='wishlist_remove'),  # 移出想玩清单
    path('games/', views.game_scores, name='game_scores'),              # 游戏评分搜索（VNDB + Bangumi + EGS）
    path('api/games/', views.api_game_scores, name='api_game_scores'),  # 游戏评分 API
    path('codex/', views.codex, name='codex'),                          # 游戏 / 角色资料卡查询
    path('api/codex/', views.api_codex, name='api_codex'),              # 资料卡查询 API
    path('game-cover/', views.game_cover, name='game_cover'),           # 游戏封面图代理
    path('subscribe/', views.subscribe, name='subscribe'),              # 邮件订阅
    path('api/posts/', views.api_posts, name='api_posts'),              # API 文章列表
    path(
        'accounts/login/',
        LoginView.as_view(template_name='registration/login.html'),
        name='login',
    ),
    path('accounts/register/', views.register, name='register'),              # 注册新账号
    path('accounts/settings/', views.account_settings, name='account_settings'),  # 修改昵称与密码
    path('accounts/delete/', views.delete_account, name='delete_account'),        # 注销本人账号
    path(
        'accounts/logout/',
        LogoutView.as_view(next_page='index'),
        name='logout',
    ),
    path('api/music/', views.api_music, name='api_music'),              # 后台音乐列表 API
    path('music/', views.music_list, name='music_list'),                # 音乐列表页
    path('admin/', admin.site.urls),  # Django 后台管理
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
