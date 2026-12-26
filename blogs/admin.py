"""在 Django 后台注册所有模型。"""

from django import forms
from django.contrib import admin

from .models import (
    BlogPost, Category, Comment, FriendLink, GuestbookMessage,
    MediaItem, MusicTrack, Notification, PostAttachment, SiteSettings,
    Subscriber, UserFollow, UserProfile, WishGame,
)


class BlogPostAdminForm(forms.ModelForm):
    """后台文章表单，新增「访问密码」明文输入项（保存时转为哈希）。"""

    plain_password = forms.CharField(
        label='访问密码', required=False,
        help_text='勾选「加密文章」后填写；留空则保留原密码',
    )

    class Meta:
        model = BlogPost
        fields = '__all__'


class PostAttachmentInline(admin.TabularInline):
    """后台文章页内嵌附件列表。"""
    model = PostAttachment
    extra = 0
    fields = ('file', 'original_name', 'is_image', 'size', 'sort_order')


@admin.register(BlogPost)
class BlogPostAdmin(admin.ModelAdmin):
    form = BlogPostAdminForm
    list_display = ('title', 'owner', 'categories_display', 'views', 'likes', 'is_encrypted', 'is_draft', 'date_added')
    list_filter = ('categories', 'is_encrypted', 'is_draft', 'owner', 'date_added')
    search_fields = ('title', 'text')
    date_hierarchy = 'date_added'
    readonly_fields = ('date_added', 'views', 'likes', 'password_hash')
    filter_horizontal = ('categories',)

    @admin.display(description='分类')
    def categories_display(self, obj):
        return '、'.join(c.name for c in obj.categories.all()) or '—'
    inlines = (PostAttachmentInline,)

    def save_model(self, request, obj, form, change):
        # 超级用户通过后台新增文章时，默认把作者设为当前登录管理员
        # （仍可在后台表单中手动修改）
        if not change and obj.owner_id is None:
            obj.owner = request.user
        raw = form.cleaned_data.get('plain_password')
        if obj.is_encrypted and raw:
            obj.set_password(raw)
        super().save_model(request, obj, form, change)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'description')
    prepopulated_fields = {'slug': ('name',)}


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ('author', 'post', 'created_at', 'is_approved')
    list_filter = ('is_approved', 'created_at')
    search_fields = ('author', 'content')


@admin.register(GuestbookMessage)
class GuestbookMessageAdmin(admin.ModelAdmin):
    list_display = ('author', 'created_at')
    search_fields = ('author', 'content')


@admin.register(FriendLink)
class FriendLinkAdmin(admin.ModelAdmin):
    list_display = ('name', 'url', 'status', 'created_at')
    list_filter = ('status',)


@admin.register(MediaItem)
class MediaItemAdmin(admin.ModelAdmin):
    list_display = ('title', 'owner', 'kind', 'creator', 'rating', 'status', 'source', 'created_at')
    list_filter = ('kind', 'status', 'source', 'owner')
    search_fields = ('title', 'original', 'creator', 'comment', 'external_id')
    fields = ('owner', 'kind', 'status', 'title', 'original', 'creator', 'cover',
              'rating', 'comment', 'source', 'external_id')


@admin.register(MusicTrack)
class MusicTrackAdmin(admin.ModelAdmin):
    list_display = ('title', 'artist', 'sort_order', 'is_active', 'created_at')
    list_filter = ('is_active',)
    list_editable = ('sort_order', 'is_active')
    search_fields = ('title', 'artist')


@admin.register(Subscriber)
class SubscriberAdmin(admin.ModelAdmin):
    list_display = ('email', 'created_at', 'is_active')
    list_filter = ('is_active',)


@admin.register(PostAttachment)
class PostAttachmentAdmin(admin.ModelAdmin):
    list_display = ('display_name', 'post', 'is_image', 'size_human', 'uploaded_at')
    list_filter = ('is_image',)
    search_fields = ('original_name', 'post__title')


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    list_display = ('author_name', 'location', 'visit_count', 'allow_subscribe')


@admin.register(WishGame)
class WishGameAdmin(admin.ModelAdmin):
    list_display = ('title', 'owner', 'work_id', 'score_egs', 'score_vndb', 'score_bgm', 'created_at')
    list_filter = ('owner',)
    search_fields = ('title', 'original', 'developer', 'note')


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'avatar', 'show_posts', 'show_collections', 'show_following', 'show_followers')
    list_filter = ('show_posts', 'show_collections', 'show_following', 'show_followers')
    search_fields = ('user__username',)


@admin.register(UserFollow)
class UserFollowAdmin(admin.ModelAdmin):
    list_display = ('follower', 'followed', 'created_at')
    list_filter = ('follower', 'followed')
    search_fields = ('follower__username', 'followed__username')


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('recipient', 'kind', 'actor', 'post', 'is_read', 'created_at')
    list_filter = ('kind', 'is_read', 'created_at')
    search_fields = ('actor', 'excerpt', 'recipient__username')
