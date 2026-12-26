"""个人博客的视图函数。"""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.core.mail import send_mail
from django.db.models import F, Q
from django.core.files.storage import default_storage
from django.http import HttpResponse, HttpResponseNotAllowed, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from decimal import Decimal, InvalidOperation
import json
import os
import re
import secrets
from urllib.parse import urlparse
import urllib.error
import urllib.request

from .forms import (
    AccountProfileForm, CommentForm, EditPostForm, FriendLinkApplyForm,
    GuestbookForm, NewPostForm, ProfileForm, RegisterForm, SubscribeForm,
    UserAvatarForm, UserPrivacyForm,
)
from .models import (
    ArticleFavorite, BlogPost, BrowseHistory, Category, Comment, FriendLink,
    GuestbookMessage, LikeHistory, MediaItem, MusicTrack, Notification,
    PostAttachment, SiteSettings, Subscriber, UserFollow, UserProfile, WishGame,
)
from .uploads import (
    file_ext, human_size, is_image_ext, safe_post_file_path, validate_upload,
)
from .anime_api import (
    get_bangumi_anime, get_bangumi_character, get_bangumi_person,
    search_bangumi_anime, search_bangumi_characters, search_bangumi_persons,
)
from .douban_api import get_douban_detail, search_douban
from .game_api import (
    get_nextmoe_character, get_nextmoe_company, get_nextmoe_person,
    get_nextmoe_tag, get_nextmoe_trait_characters, get_nextmoe_work,
    get_popular_tags, get_popular_traits, search_bangumi,
    search_nextmoe_characters, search_nextmoe_companies,
    search_nextmoe_credit_names, search_nextmoe_tags, search_nextmoe_traits,
    search_nextmoe_works, search_vndb,
)
from .utils import render_markdown


def _visible_posts():
    """公开文章查询集：排除草稿，预取作者与分类以提升性能。"""
    return BlogPost.objects.filter(is_draft=False).select_related('owner').prefetch_related('categories')


def _is_site_owner(user):
    """站主判定：拥有管理员权限的账号可代为删除全站文章与评论。"""
    return bool(user and user.is_authenticated and (user.is_staff or user.is_superuser))


def _split_taxonomy_names(raw):
    """把「新建分类/标签」输入框按逗号、顿号、分号、换行拆成名称列表。"""
    names = re.split(r'[,，、;；\n\r]+', raw or '')
    cleaned = []
    for name in names:
        name = name.strip()
        if name and name not in cleaned:
            cleaned.append(name)
    return cleaned


def _apply_new_taxonomies(post, form, user):
    """仅站主可在写文章时现场创建新分类；普通用户只能选择已有分类。"""
    if not _is_site_owner(user):
        return
    new_cats = _split_taxonomy_names(form.cleaned_data.get('new_categories'))
    for name in new_cats:
        cat, _ = Category.objects.get_or_create(name=name)
        post.categories.add(cat)


def _render_post_text(post, unlock=False):
    """渲染正文为 HTML 并生成目录；加密文章未解锁时返回占位提示。"""
    if post.is_encrypted and not unlock:
        return '<div class="locked-box">🔒 这是一篇加密文章，请输入访问密码解锁全文。</div>', []
    return render_markdown(post.text)


def _md_label(name):
    """把文件名处理成可安全放进 Markdown 链接文字的形式。"""
    return (name or '附件').replace('[', '（').replace(']', '）').replace('\n', ' ')


def _save_post_attachments(post, files):
    """校验并保存一组文章附件，返回 (已保存列表, 错误信息列表)。"""
    saved, errors = [], []
    for idx, upload in enumerate(files):
        ok, error, ext = validate_upload(upload)
        if not ok:
            errors.append(error)
            continue
        att = PostAttachment(
            post=post,
            file=upload,
            original_name=upload.name or '',
            is_image=is_image_ext(ext),
            size=upload.size,
            sort_order=idx,
        )
        att.save()
        saved.append(att)
    return saved, errors


def _attachment_markdown(att):
    """生成用于插入正文的 Markdown 片段。"""
    url = att.file.url
    if att.is_image:
        return f'![{_md_label(att.display_name)}]({url})'
    return f'[{_md_label(att.display_name)}（{att.size_human}）]({url})'


def index(request):
    """公开首页：认识作者并按日期/阅读量浏览全部文章，支持分类、标签与搜索。"""
    site = SiteSettings.get()
    SiteSettings.objects.filter(pk=site.pk).update(visit_count=F('visit_count') + 1)
    site.refresh_from_db()

    posts = list(_visible_posts())
    sort = request.GET.get('sort', 'time')
    category_slug = request.GET.get('category', '')
    q = request.GET.get('q', '').strip()

    # 分类筛选
    active_category = None
    if category_slug:
        active_category = Category.objects.filter(slug=category_slug).first()
        posts = [p for p in posts if p.categories.filter(slug=category_slug).exists()]

    # 全文搜索
    if q:
        posts = [p for p in posts if q.lower() in p.title.lower() or q.lower() in p.text.lower()]

    # 排序：时间（默认）、阅读量或点赞量
    if sort == 'views':
        posts.sort(key=lambda p: (-p.views, -p.date_added.timestamp(), -p.id))
    elif sort == 'likes':
        posts.sort(key=lambda p: (-p.likes, -p.views, -p.date_added.timestamp(), -p.id))
    else:
        posts.sort(key=lambda p: (-p.date_added.timestamp(), -p.id))

    # 首页卡片只显示标题、封面与两行摘要，无需渲染全文
    for post in posts:
        post.card_summary = '🔒 加密文章，解锁后可阅读全文。' if post.is_encrypted else post.excerpt(80)
    # 作者本人或站主可在首页卡片直接删除文章
    deletable_post_ids = {
        p.pk for p in posts
        if request.user.is_authenticated and (p.owner_id == request.user.pk or _is_site_owner(request.user))
    }

    return render(request, 'blogs/index.html', {
        'posts': posts,
        'site': site,
        'sort': sort,
        'deletable_post_ids': deletable_post_ids,
        'q': q,
        'active_category': active_category,
        'categories': Category.objects.all(),
        'unlocked_ids': request.session.get('unlocked_posts', []),
    })


def _personal_media_items(request):
    """当前登录用户自己的书影游条目；未登录返回空查询集。"""
    if not request.user.is_authenticated:
        return MediaItem.objects.none()
    return MediaItem.objects.filter(owner=request.user)


def _personal_wish_games(request):
    """当前登录用户自己的想玩清单；未登录返回空查询集。"""
    if not request.user.is_authenticated:
        return WishGame.objects.none()
    return WishGame.objects.filter(owner=request.user)


def _visitor_key(request):
    """返回访客的身份标识：登录用户 u:<id>，游客 g:<会话令牌>。

    用于评论删除权限、浏览历史、点赞历史与文章收藏，登录用户换设备仍可凭账号找回记录，
    游客则在本次会话内保持一致。
    """
    if request.user.is_authenticated:
        return f'u:{request.user.pk}'
    token = request.session.get('visitor_token')
    if not token:
        token = secrets.token_hex(12)
        request.session['visitor_token'] = token
    return f'g:{token}'


def _comment_author(request):
    """返回评论显示身份：登录用户用账号名，游客用稳定的「游客+数字」。"""
    if request.user.is_authenticated:
        return request.user.get_username()
    # 游客分配一次随机编号并存于 session，同一浏览器多次评论身份保持一致
    guest_no = request.session.get('guest_no')
    if not isinstance(guest_no, int):
        import random
        guest_no = random.randint(1000, 99999)
        request.session['guest_no'] = guest_no
    return f'游客{guest_no}'


def _user_from_author_key(key):
    """把评论作者标识 'u:<id>' 解析为注册用户；游客返回 None。"""
    text = str(key or '')
    if not text.startswith('u:'):
        return None
    try:
        return get_user_model().objects.filter(pk=int(text[2:])).first()
    except ValueError:
        return None


def _create_notification(recipient, kind, actor, actor_key, post, dedup_key,
                         comment=None, reply_to='', excerpt=''):
    """生成一条消息通知（同一来源对同一目标的重复互动只保留一条）。"""
    if not recipient:
        return None
    # 自己给自己点赞、评论或回复不产生提醒
    if actor_key and actor_key == f'u:{recipient.pk}':
        return None
    obj, _ = Notification.objects.get_or_create(
        recipient=recipient, dedup_key=dedup_key,
        defaults={
            'kind': kind, 'actor': actor[:50], 'actor_key': actor_key,
            'post': post, 'comment': comment, 'reply_to': reply_to[:50],
            'excerpt': excerpt[:180],
        },
    )
    return obj


def _notify_followers_new_post(post):
    """关注作者的所有用户收到「发布了新文章」提醒，右上角铃铛随之出现小红点。"""
    if post.is_draft:
        return
    actor_key = f'u:{post.owner_id}'
    excerpt = '🔒 加密文章，解锁后可阅读全文。' if post.is_encrypted else post.excerpt(80)
    for follow in UserFollow.objects.filter(followed_id=post.owner_id).select_related('follower'):
        _create_notification(
            follow.follower, 'new_post', post.owner.get_username(), actor_key,
            post, f'new_post:{post.pk}:{follow.follower_id}', excerpt=excerpt,
        )


def post_detail(request, post_id):
    """公开页面：展示单篇文章全文、目录、上下篇、评论与互动。"""
    post = get_object_or_404(_visible_posts(), pk=post_id)

    # 阅读量 +1（每次打开详情页累加）
    BlogPost.objects.filter(pk=post.pk).update(views=F('views') + 1)
    post.refresh_from_db()

    # 记录浏览历史（按访客标识去重，更新最近浏览时间）
    visitor_key = _visitor_key(request)
    BrowseHistory.objects.update_or_create(
        visitor_key=visitor_key, post=post, defaults={'viewed_at': timezone.now()},
    )

    unlocked_ids = request.session.get('unlocked_posts', [])
    unlocked = (not post.is_encrypted) or (post.pk in unlocked_ids)
    password_error = False

    # 加密文章解锁
    if request.method == 'POST' and request.POST.get('action') == 'unlock':
        if post.check_password(request.POST.get('password', '')):
            unlocked_ids = list(set(unlocked_ids + [post.pk]))
            request.session['unlocked_posts'] = unlocked_ids
            unlocked = True
            messages.success(request, '解锁成功，欢迎阅读～')
        else:
            password_error = True
            messages.error(request, '密码不正确，请重试。')

    body_html, toc = _render_post_text(post, unlock=unlocked)

    # 上一篇 / 下一篇（按发布时间顺序）
    ordered = list(_visible_posts().order_by('date_added', 'id'))
    idx = next((i for i, p in enumerate(ordered) if p.pk == post.pk), -1)
    prev_post = ordered[idx - 1] if idx > 0 else None
    next_post = ordered[idx + 1] if 0 <= idx < len(ordered) - 1 else None

    # 评论：昵称由后端按登录状态自动确定（登录用账号名，游客用「游客+数字」）
    comment_author = _comment_author(request)
    comments = list(post.comments.filter(is_approved=True).select_related().order_by('created_at'))
    comment_form = CommentForm()
    if request.method == 'POST' and request.POST.get('action') == 'comment':
        data = request.POST.copy()
        data['author'] = comment_author
        comment_form = CommentForm(data)
        if comment_form.is_valid():
            comment = comment_form.save(commit=False)
            comment.post = post
            comment.author = comment_author
            comment.author_key = visitor_key
            pid = request.POST.get('parent_id')
            if pid:
                comment.parent = Comment.objects.filter(pk=pid, post=post).first()
            comment.save()
            # 新评论提醒文章作者；新回复提醒被回复者（若被回复者是游客则提醒文章作者）
            if comment.parent:
                recipient = _user_from_author_key(comment.parent.author_key) or post.owner
                _create_notification(
                    recipient, 'reply', comment_author, visitor_key, post,
                    f'reply:{comment.pk}', comment=comment,
                    reply_to=comment.parent.author, excerpt=comment.content,
                )
            else:
                _create_notification(
                    post.owner, 'comment', comment_author, visitor_key, post,
                    f'comment:{comment.pk}', comment=comment, excerpt=comment.content,
                )
            messages.success(request, '评论已发布，感谢参与！')
            return redirect('post_detail', post_id=post.pk)

    # 每条评论是否可删除：站主、文章作者可删本文章下任意评论，或评论者本人
    is_post_owner = request.user.is_authenticated and post.owner_id == request.user.pk
    is_site_owner = _is_site_owner(request.user)
    deletable_comment_ids = {
        c.pk for c in comments
        if is_site_owner or is_post_owner or (c.author_key and c.author_key == visitor_key)
    }
    can_delete_post = request.user.is_authenticated and (
        post.owner_id == request.user.pk or is_site_owner
    )

    liked_ids = request.session.get('liked_posts', [])
    liked = post.pk in liked_ids
    liked_comment_ids = request.session.get('liked_comments', [])
    favorited = ArticleFavorite.objects.filter(visitor_key=visitor_key, post=post).exists()

    return render(request, 'blogs/post_detail.html', {
        'post': post,
        'body_html': body_html,
        'toc': toc,
        'unlocked': unlocked,
        'password_error': password_error,
        'prev_post': prev_post,
        'next_post': next_post,
        'comments': comments,
        'comment_form': comment_form,
        'comment_author': comment_author,
        'comment_identity': request.user if request.user.is_authenticated else visitor_key,
        'deletable_comment_ids': deletable_comment_ids,
        'can_delete_post': can_delete_post,
        'liked': liked,
        'liked_comment_ids': liked_comment_ids,
        'favorited': favorited,
        'attachments': list(post.attachments.all()),
    })


def _sync_attachments_from_text(post):
    """把正文中引用的本站 /media/post_files/... 登记为文章附件（按路径去重）。"""
    urls = set(re.findall(r'/media/(post_files/[A-Za-z0-9_.\-]+)', post.text or ''))
    existing = set(PostAttachment.objects.filter(post=post).values_list('file', flat=True))
    for rel in urls:
        if rel in existing or not default_storage.exists(rel):
            continue
        PostAttachment.objects.create(
            post=post, file=rel, original_name=os.path.basename(rel),
            is_image=is_image_ext(file_ext(rel)), size=default_storage.size(rel),
        )


@login_required
def upload_asset(request):
    """编辑器上传图片或文件，返回可直接插入正文的 Markdown 片段。"""
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': '仅支持 POST 请求'}, status=405)
    upload = request.FILES.get('file')
    if not upload:
        return JsonResponse({'ok': False, 'error': '未选择文件'}, status=400)
    ok, error, ext = validate_upload(upload)
    if not ok:
        return JsonResponse({'ok': False, 'error': error}, status=400)
    rel = default_storage.save(safe_post_file_path(None, upload.name), upload)
    url = settings.MEDIA_URL + rel
    is_image = is_image_ext(ext)
    label = _md_label(upload.name or os.path.basename(rel))
    size_human = human_size(upload.size)
    markdown = (f'![{label}]({url})' if is_image
                else f'[{label}（{size_human}）]({url})')
    return JsonResponse({
        'ok': True, 'url': url, 'markdown': markdown,
        'name': upload.name or os.path.basename(rel),
        'is_image': is_image, 'size': upload.size, 'size_human': size_human,
    }, json_dumps_params={'ensure_ascii': False})


@login_required
def new_post(request):
    """发布新文章或保存草稿，作者设为当前登录用户，支持封面、图片与任意附件。"""
    if request.method == 'POST':
        is_draft = request.POST.get('action') == 'draft'
        form = NewPostForm(request.POST, request.FILES)
        if form.is_valid():
            post = form.save(commit=False)
            post.owner = request.user  # 作者由当前登录用户决定，不由表单传入
            post.is_draft = is_draft
            if post.is_encrypted:
                raw = form.cleaned_data.get('plain_password')
                if raw:
                    post.set_password(raw)
                elif not is_draft:  # 草稿允许暂不设密码，发布时才强制
                    form.add_error('plain_password', '加密文章必须设置访问密码')
                    return render(request, 'blogs/new_post.html', {'form': form})
            post.save()
            form.save_m2m()  # 保存分类与标签的多对多关系
            _apply_new_taxonomies(post, form, request.user)  # 仅站主可现场新建分类
            files = request.FILES.getlist('attachments')
            if files:
                saved, errors = _save_post_attachments(post, files)
                for err in errors:
                    messages.warning(request, err)
                if saved:
                    # 将上传的附件以 Markdown 追加到正文末尾，方便直接查看/下载
                    addition = '\n\n' + '\n\n'.join(_attachment_markdown(a) for a in saved)
                    post.text = (post.text or '').rstrip() + addition
                    post.save(update_fields=['text'])
            _sync_attachments_from_text(post)
            if is_draft:
                messages.success(request, '草稿已保存，可在「草稿箱」中继续编辑。')
                return redirect('drafts')
            _notify_followers_new_post(post)
            messages.success(request, '文章发布成功！')
            return redirect('post_detail', post_id=post.pk)
    else:
        form = NewPostForm()
    return render(request, 'blogs/new_post.html', {'form': form})


@login_required
def edit_post(request, post_id):
    """编辑已有文章，仅当当前登录用户是作者时允许，可增删图片与附件。"""
    post = get_object_or_404(BlogPost, pk=post_id)

    # 访问规则：在处理表单（GET 或 POST）之前，
    # 先校验当前登录用户是否为文章作者。
    if post.owner != request.user:
        return render(
            request,
            'blogs/permission_denied.html',
            {'post': post},
            status=403,
        )

    was_draft = post.is_draft
    if request.method == 'POST':
        is_draft = request.POST.get('action') == 'draft'
        form = EditPostForm(request.POST, request.FILES, instance=post)  # 更新同一条记录
        if form.is_valid():
            obj = form.save(commit=False)
            obj.is_draft = is_draft  # 「保存草稿」转回草稿，「保存修改」则正式发布
            if obj.is_encrypted:
                raw = form.cleaned_data.get('plain_password')
                if raw:
                    obj.set_password(raw)
                elif not obj.password_hash and not is_draft:
                    form.add_error('plain_password', '请设置访问密码')
                    return render(request, 'blogs/edit_post.html', {'form': form, 'post': post})
            obj.save()
            form.save_m2m()
            _apply_new_taxonomies(obj, form, request.user)
            # 删除勾选的旧附件
            for raw_id in request.POST.getlist('del_attachment'):
                if raw_id.isdigit():
                    att = PostAttachment.objects.filter(pk=int(raw_id), post=obj).first()
                    if att:
                        att.file.delete(save=False)
                        att.delete()
            # 追加新上传的附件
            files = request.FILES.getlist('attachments')
            if files:
                saved, errors = _save_post_attachments(obj, files)
                for err in errors:
                    messages.warning(request, err)
                if saved:
                    addition = '\n\n' + '\n\n'.join(_attachment_markdown(a) for a in saved)
                    obj.text = (obj.text or '').rstrip() + addition
                    obj.save(update_fields=['text'])
            _sync_attachments_from_text(obj)
            if is_draft:
                messages.success(request, '草稿已保存，可在「草稿箱」中继续编辑。')
                return redirect('drafts')
            if was_draft:
                _notify_followers_new_post(obj)
            messages.success(request, '文章已更新。')
            return redirect('post_detail', post_id=obj.pk)
    else:
        form = EditPostForm(instance=post)
    return render(request, 'blogs/edit_post.html', {
        'form': form, 'post': post, 'attachments': list(post.attachments.all()),
    })


@login_required
def drafts(request):
    """草稿箱：仅展示当前登录用户保存的草稿，作者可继续编辑或发布。"""
    posts = list(
        BlogPost.objects.filter(owner=request.user, is_draft=True)
        .select_related('owner').prefetch_related('categories')
        .order_by('-date_added', '-id')
    )
    for post in posts:
        post.card_summary = '🔒 加密草稿' if post.is_encrypted else post.excerpt(80)
    return render(request, 'blogs/drafts.html', {'posts': posts})


@login_required
def publish_draft(request, post_id):
    """把草稿正式发布；仅作者本人可操作。"""
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    post = get_object_or_404(BlogPost, pk=post_id, owner=request.user, is_draft=True)
    if post.is_encrypted:
        raw = request.POST.get('plain_password', '').strip()
        if raw:
            post.set_password(raw)
        elif not post.password_hash:
            messages.warning(request, '加密草稿需先设置访问密码，请在编辑页填写后再发布。')
            return redirect('edit_post', post_id=post.pk)
    post.is_draft = False
    post.save(update_fields=['is_draft', 'password_hash'])
    _notify_followers_new_post(post)
    messages.success(request, '草稿已发布！')
    return redirect('post_detail', post_id=post.pk)


@login_required
def delete_draft(request, post_id):
    """删除草稿及其附件，仅作者本人可操作。"""
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    post = get_object_or_404(BlogPost, pk=post_id, owner=request.user, is_draft=True)
    for att in post.attachments.all():
        att.file.delete(save=False)
    post.delete()
    messages.success(request, '草稿已删除。')
    return redirect('drafts')


@login_required
def delete_post(request, post_id):
    """删除文章：作者本人或站主可操作，同时清理封面与附件文件。"""
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    post = get_object_or_404(BlogPost, pk=post_id)
    if post.owner_id != request.user.pk and not _is_site_owner(request.user):
        return render(request, 'blogs/permission_denied.html', {'post': post}, status=403)
    title = post.display_title()
    for att in post.attachments.all():
        att.file.delete(save=False)
    if post.cover:
        post.cover.delete(save=False)
    post.delete()
    messages.success(request, f'文章《{title}》已删除。')
    return redirect('index')


def like_post(request, post_id):
    """点赞 / 取消点赞（用 session 记录已点赞文章，再次点击即取消）。"""
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': 'method'}, status=405)
    post = get_object_or_404(BlogPost, pk=post_id)
    liked_ids = set(request.session.get('liked_posts', []))
    if post.pk in liked_ids:
        # 取消点赞：点赞数减一（不低于 0），并从 session 移除
        BlogPost.objects.filter(pk=post.pk, likes__gt=0).update(likes=F('likes') - 1)
        liked_ids.discard(post.pk)
        liked = False
    else:
        BlogPost.objects.filter(pk=post.pk).update(likes=F('likes') + 1)
        liked_ids.add(post.pk)
        # 首次点赞写入点赞历史（取消点赞不删除，保留历史）
        visitor_key = _visitor_key(request)
        LikeHistory.objects.get_or_create(visitor_key=visitor_key, post=post)
        # 点赞提醒文章作者（同一来源重复点赞不刷屏）
        _create_notification(
            post.owner, 'post_like', _comment_author(request), visitor_key,
            post, f'post_like:{post.pk}:{visitor_key}',
        )
        liked = True
    post.refresh_from_db()
    request.session['liked_posts'] = list(liked_ids)
    return JsonResponse({'ok': True, 'liked': liked, 'likes': post.likes})


def delete_comment(request, comment_id):
    """删除评论：站主可删全站任意评论，文章作者可删本文章下评论，评论者可删自己。"""
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': 'method'}, status=405)
    comment = get_object_or_404(Comment, pk=comment_id)
    post = comment.post
    visitor_key = _visitor_key(request)
    is_post_owner = request.user.is_authenticated and post.owner_id == request.user.pk
    is_comment_owner = bool(comment.author_key) and comment.author_key == visitor_key
    if not (_is_site_owner(request.user) or is_post_owner or is_comment_owner):
        return render(request, 'blogs/permission_denied.html', {'post': post}, status=403)
    comment.delete()
    messages.success(request, '评论已删除。')
    return redirect('post_detail', post_id=post.pk)


@login_required
def toggle_follow(request, username):
    """关注 / 取消关注某位用户，关注后对方发新文章会收到右上角提醒。"""
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    target = get_object_or_404(get_user_model(), username=username)
    if target.pk == request.user.pk:
        messages.warning(request, '不能关注自己。')
        return redirect('user_profile', username=target.get_username())
    follow = UserFollow.objects.filter(follower=request.user, followed=target).first()
    if follow:
        follow.delete()
        following = False
    else:
        UserFollow.objects.create(follower=request.user, followed=target)
        following = True
    # 统一返回重定向：PJAX 表单提交会跟随重定向并替换 <main>，
    # 若返回 JSON 会导致 swapMain 找不到 <main> 而跳转到 POST 地址触发 405。
    messages.success(
        request,
        f'已关注 {target.get_username()}，TA 发新文章时会提醒你。' if following
        else f'已取消关注 {target.get_username()}。',
    )
    return redirect('user_profile', username=target.get_username())


def toggle_favorite(request, post_id):
    """收藏 / 取消收藏文章（AJAX）。"""
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': 'method'}, status=405)
    post = get_object_or_404(BlogPost, pk=post_id)
    key = _visitor_key(request)
    fav = ArticleFavorite.objects.filter(visitor_key=key, post=post).first()
    if fav:
        fav.delete()
        favorited = False
    else:
        ArticleFavorite.objects.create(visitor_key=key, post=post)
        favorited = True
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'ok': True, 'favorited': favorited})
    return redirect('favorites')


def like_comment(request, comment_id):
    """评论点赞 / 取消点赞（用 session 记录已点赞评论，再次点击即取消）。"""
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': 'method'}, status=405)
    comment = get_object_or_404(Comment, pk=comment_id, is_approved=True)
    liked_ids = set(request.session.get('liked_comments', []))
    if comment.pk in liked_ids:
        Comment.objects.filter(pk=comment.pk, likes__gt=0).update(likes=F('likes') - 1)
        liked_ids.discard(comment.pk)
        liked = False
    else:
        Comment.objects.filter(pk=comment.pk).update(likes=F('likes') + 1)
        liked_ids.add(comment.pk)
        visitor_key = _visitor_key(request)
        _create_notification(
            _user_from_author_key(comment.author_key), 'comment_like',
            _comment_author(request), visitor_key, comment.post,
            f'comment_like:{comment.pk}:{visitor_key}',
            comment=comment, excerpt=comment.content,
        )
        liked = True
    comment.refresh_from_db()
    request.session['liked_comments'] = list(liked_ids)
    return JsonResponse({'ok': True, 'liked': liked, 'likes': comment.likes})


def about(request):
    """关于我：展示可修改的自我介绍。"""
    return render(request, 'blogs/about.html', {'site': SiteSettings.get()})


@login_required
def about_edit(request):
    """编辑「关于我」（仅作者/管理员可修改），支持上传或清除头像图片。"""
    site = SiteSettings.get()
    if not (request.user.is_staff or request.user.is_superuser):
        return render(request, 'blogs/permission_denied.html', {'post': None}, status=403)
    if request.method == 'POST':
        form = ProfileForm(request.POST, request.FILES, instance=site)
        if form.is_valid():
            old_avatar = site.avatar_image
            uploaded = request.FILES.get('avatar_image')
            clear = form.cleaned_data.get('clear_avatar')
            obj = form.save(commit=False)
            if clear and not uploaded:
                # 表单未上传新文件时 ImageField 会带回原值，需显式清空
                obj.avatar_image = None
            obj.save()
            current_name = obj.avatar_image.name if obj.avatar_image else ''
            if old_avatar and old_avatar.name != current_name:
                # 上传新头像或清除头像时删除旧文件，避免残留
                old_avatar.delete(save=False)
            messages.success(request, '个人资料已更新！')
            return redirect('about')
    else:
        form = ProfileForm(instance=site)
    return render(request, 'blogs/about_edit.html', {'form': form, 'site': site})


def friends(request):
    """友链页面 + 友链申请表单。"""
    approved = FriendLink.objects.filter(status='approved').order_by('id')
    form = FriendLinkApplyForm()
    if request.method == 'POST':
        form = FriendLinkApplyForm(request.POST)
        if form.is_valid():
            form.save()  # 默认 pending，待博主审核
            messages.success(request, '友链申请已提交，等待博主审核～')
            return redirect('friends')
    return render(request, 'blogs/friends.html', {'links': approved, 'form': form})


def guestbook(request):
    """留言板。"""
    msgs = GuestbookMessage.objects.all()[:100]
    form = GuestbookForm()
    if request.method == 'POST':
        form = GuestbookForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, '留言成功，谢谢你的来访！')
            return redirect('guestbook')
    return render(request, 'blogs/guestbook.html', {'messages_list': msgs, 'form': form})


KIND_LABELS = {'book': '书籍', 'movie': '影视', 'game': '游戏'}
# 各类型下五个状态小板块的显示名（游戏用「想玩/在玩/玩过」，书籍影视用「想看/在看/看过」）
STATUS_LABELS = {
    'book': [('wish', '想看'), ('doing', '在看'), ('done', '看过'),
             ('on_hold', '搁置'), ('dropped', '抛弃')],
    'movie': [('wish', '想看'), ('doing', '在看'), ('done', '看过'),
              ('on_hold', '搁置'), ('dropped', '抛弃')],
    'game': [('wish', '想玩'), ('doing', '在玩'), ('done', '玩过'),
             ('on_hold', '搁置'), ('dropped', '抛弃')],
}
VALID_STATUSES = {'wish', 'doing', 'done', 'on_hold', 'dropped'}


def collections(request):
    """书影游：书籍 / 影视 / 游戏三大板块，每块再分想看(玩)/在看(玩)/看过(玩)/搁置/抛弃。

     - 不带 status：展示五个状态入口卡片（图标、名称、数量与封面预览），点击进入对应板块；
     - 带 status：展示该状态板块详情，支持板块内搜索作品、修改评分与短评、切换板块与移出。
    """
    kind = request.GET.get('kind', 'book')
    if kind not in KIND_LABELS:
        kind = 'book'
    status = request.GET.get('status', '').strip()
    if status not in VALID_STATUSES:
        status = ''
    q = request.GET.get('q', '').strip()

    all_items = list(_personal_media_items(request).filter(kind=kind))
    sections = []
    for code, label in STATUS_LABELS[kind]:
        bucket = [it for it in all_items if it.status == code]
        # 入口卡片仅取前 4 张封面预览，避免上百部时页面过长
        sections.append({
            'code': code, 'label': label, 'items': bucket,
            'preview': bucket[:4], 'count': len(bucket),
        })
    active_items = []
    active_label = ''
    if status:
        active_label = dict(STATUS_LABELS[kind]).get(status, '')
        active_items = [it for it in all_items if it.status == status]
        if q:
            q_lower = q.lower()
            active_items = [
                it for it in active_items
                if q_lower in it.title.lower() or q_lower in it.original.lower()
                or q_lower in it.creator.lower() or q_lower in it.comment.lower()
            ]
    return render(request, 'blogs/collections.html', {
        'items': all_items,
        'active_items': active_items,
        'active_label': active_label,
        'sections': sections,
        'kind': kind,
        'status': status,
        'q': q,
        'status_options': STATUS_LABELS[kind],
        'counts': {k: _personal_media_items(request).filter(kind=k).count() for k in KIND_LABELS},
    })


@login_required
def collection_add(request):
    """把搜索到的书籍 / 影视 / 游戏加入书影游对应状态板块（POST，JSON）。"""
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': '仅支持 POST'}, status=405)
    kind = (request.POST.get('kind') or '').strip()
    status = (request.POST.get('status') or 'wish').strip()
    title = (request.POST.get('title') or '').strip()
    external_id = (request.POST.get('external_id') or '').strip()
    if kind not in KIND_LABELS or status not in VALID_STATUSES or not title:
        return JsonResponse({'ok': False, 'error': '参数不完整或类型/状态无效'}, status=400)
    # 校验评分 0-10，允许一位小数
    raw_rating = (request.POST.get('rating') or '').strip()
    rating = Decimal('0.0')
    if raw_rating:
        try:
            rating = Decimal(raw_rating)
        except (ValueError, InvalidOperation):
            return JsonResponse({'ok': False, 'error': '评分格式无效'}, status=400)
        if rating < Decimal('0') or rating > Decimal('10'):
            return JsonResponse({'ok': False, 'error': '评分必须在 0 到 10 之间'}, status=400)
        rating = rating.quantize(Decimal('0.1'))

    defaults = {
        'title': title[:200],
        'original': (request.POST.get('original') or '')[:200],
        'creator': (request.POST.get('creator') or '')[:120],
        'cover': (request.POST.get('cover') or '')[:500],
        'source': (request.POST.get('source') or '')[:20],
        'status': status,
        'rating': rating,
        'comment': (request.POST.get('comment') or '')[:1000],
    }
    if external_id:
        obj, created = MediaItem.objects.update_or_create(
            kind=kind, external_id=external_id, owner=request.user, defaults=defaults,
        )
    else:
        obj = MediaItem.objects.create(kind=kind, external_id='', owner=request.user, **defaults)
        created = True

    # 与旧「想玩清单」保持同步：游戏加入「想玩」时一并写入当前用户自己的 WishGame
    if kind == 'game' and external_id and status == 'wish':
        WishGame.objects.update_or_create(
            work_id=external_id, owner=request.user,
            defaults={
                'title': title[:200],
                'original': defaults['original'],
                'cover': defaults['cover'],
                'developer': defaults['creator'],
                'score_egs': (request.POST.get('score_egs') or '')[:10],
                'score_vndb': (request.POST.get('score_vndb') or '')[:10],
                'score_bgm': (request.POST.get('score_bgm') or '')[:10],
            },
        )
    return JsonResponse({
        'ok': True, 'created': created, 'id': obj.pk, 'kind': kind,
        'status': status, 'count': _personal_media_items(request).filter(kind=kind).count(),
    }, json_dumps_params={'ensure_ascii': False})


@login_required
def collection_status(request):
    """修改书影游条目的进度板块（POST，JSON）。"""
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': '仅支持 POST'}, status=405)
    status = (request.POST.get('status') or '').strip()
    if status not in VALID_STATUSES:
        return JsonResponse({'ok': False, 'error': '无效状态'}, status=400)
    item = get_object_or_404(_personal_media_items(request), pk=request.POST.get('id'))
    item.status = status
    item.save(update_fields=['status'])
    return JsonResponse({'ok': True, 'id': item.pk, 'status': status},
                        json_dumps_params={'ensure_ascii': False})


@login_required
def collection_update(request):
    """修改书影游条目的评分（0-10，一位小数）与短评（POST，JSON）。"""
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': '仅支持 POST'}, status=405)
    item = get_object_or_404(_personal_media_items(request), pk=request.POST.get('id'))
    fields = []

    if 'rating' in request.POST:
        raw_rating = (request.POST.get('rating') or '').strip()
        rating = Decimal('0.0')
        if raw_rating:
            try:
                rating = Decimal(raw_rating)
            except (ValueError, InvalidOperation):
                return JsonResponse({'ok': False, 'error': '评分格式无效'}, status=400)
            if rating < Decimal('0') or rating > Decimal('10'):
                return JsonResponse({'ok': False, 'error': '评分必须在 0 到 10 之间'}, status=400)
            rating = rating.quantize(Decimal('0.1'))
        item.rating = rating
        fields.append('rating')

    if 'comment' in request.POST:
        item.comment = (request.POST.get('comment') or '')[:1000]
        fields.append('comment')

    if 'status' in request.POST:
        status = (request.POST.get('status') or '').strip()
        if status not in VALID_STATUSES:
            return JsonResponse({'ok': False, 'error': '无效状态'}, status=400)
        item.status = status
        fields.append('status')

    if fields:
        item.save(update_fields=fields)
    return JsonResponse({
        'ok': True, 'id': item.pk,
        'rating': str(item.rating), 'comment': item.comment, 'status': item.status,
    }, json_dumps_params={'ensure_ascii': False})


@login_required
def collection_remove(request):
    """从书影游清单移除条目（POST，JSON）。"""
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': '仅支持 POST'}, status=405)
    item = get_object_or_404(_personal_media_items(request), pk=request.POST.get('id'))
    kind, external_id = item.kind, item.external_id
    item.delete()
    if kind == 'game' and external_id:
        _personal_wish_games(request).filter(work_id=external_id).delete()
    return JsonResponse({'ok': True, 'removed': True},
                        json_dumps_params={'ensure_ascii': False})


def subscribe(request):
    """邮件订阅。"""
    if request.method != 'POST':
        return redirect('index')
    site = SiteSettings.get()
    if not site.allow_subscribe:
        messages.info(request, '当前暂未开放邮件订阅。')
        return redirect('index')
    form = SubscribeForm(request.POST)
    if form.is_valid():
        email = form.cleaned_data['email']
        obj, created = Subscriber.objects.get_or_create(email=email)
        if created:
            send_mail(
                '订阅成功 · ' + site.author_name + ' 的博客',
                f'你好！你已成功订阅 {site.author_name} 的博客更新推送。\n'
                '以后有新文章时，我们会第一时间通知你。',
                settings.DEFAULT_FROM_EMAIL,
                [email],
                fail_silently=True,
            )
            messages.success(request, '订阅成功！新文章发布时会发送通知到你的邮箱。')
        else:
            messages.info(request, '这个邮箱已经订阅过啦～')
    else:
        messages.error(request, '请输入有效的邮箱地址。')
    return redirect(request.POST.get('next') or 'index')


def api_posts(request):
    """API：输出文章列表（JSON），支持 sort / category / q / limit。"""
    posts = list(_visible_posts())
    category = request.GET.get('category')
    q = request.GET.get('q', '').strip()
    sort = request.GET.get('sort', 'time')

    if category:
        posts = [p for p in posts if p.categories.filter(slug=category).exists()]
    if q:
        posts = [p for p in posts if q.lower() in p.title.lower() or q.lower() in p.text.lower()]
    if sort == 'views':
        posts.sort(key=lambda p: (-p.views, -p.date_added.timestamp(), -p.id))
    elif sort == 'likes':
        posts.sort(key=lambda p: (-p.likes, -p.views, -p.date_added.timestamp(), -p.id))
    else:
        posts.sort(key=lambda p: (-p.date_added.timestamp(), -p.id))

    try:
        limit = max(1, min(100, int(request.GET.get('limit', 20))))
    except ValueError:
        limit = 20
    posts = posts[:limit]

    data = [{
        'id': p.pk,
        'title': p.display_title(),
        # 使用相对地址：反向代理可能不透传公网 Host，绝对地址会指向 127.0.0.1
        'url': reverse('post_detail', args=[p.pk]),
        'date_added': p.date_added.isoformat(),
        'category': p.categories.first().name if p.categories.exists() else None,
        'categories': [c.name for c in p.categories.all()],
        'cover': p.cover.url if p.cover else None,
        'views': p.views,
        'likes': p.likes,
        'excerpt': '🔒 加密文章' if p.is_encrypted else p.excerpt(),
        'encrypted': p.is_encrypted,
    } for p in posts]
    return JsonResponse({
        'author': SiteSettings.get().author_name,
        'count': len(data),
        'sort': sort,
        'posts': data,
    }, json_dumps_params={'ensure_ascii': False})


def game_scores(request):
    """游戏评分搜索页：同时查询 VNDB、Bangumi 与 ErogameScape（经 NextMoe 六源对齐）。"""
    q = request.GET.get('q', '').strip()
    vndb = {'ok': True, 'items': [], 'error': ''}
    bangumi = {'ok': True, 'items': [], 'error': ''}
    nextmoe = {'ok': True, 'items': [], 'error': ''}
    if q:
        vndb = search_vndb(q)
        bangumi = search_bangumi(q)
        nextmoe = search_nextmoe_works(q)
    return render(request, 'blogs/game_scores.html', {
        'q': q,
        'vndb': vndb,
        'bangumi': bangumi,
        'nextmoe': nextmoe,
    })


def api_game_scores(request):
    """API：按游戏名返回 VNDB、Bangumi 与 ErogameScape 的评分与评分人数（JSON）。"""
    q = request.GET.get('q', '').strip()
    if not q:
        return JsonResponse({'q': '', 'vndb': [], 'bangumi': [], 'erogamescape': []},
                            json_dumps_params={'ensure_ascii': False})
    vndb = search_vndb(q)
    bangumi = search_bangumi(q)
    nextmoe = search_nextmoe_works(q)
    egs_items = []
    for item in nextmoe['items']:
        egs = (item.get('ratings') or {}).get('egs') or {}
        egs_items.append({
            'id': item.get('id'),
            'title': item.get('title'),
            'original': item.get('original'),
            'score': egs.get('score'),
            'votes': egs.get('votes'),
            'scale': 100,
            'url': f'https://erogamescape.dyndns.org/~ap2/ero/toukei_kaiseki/',
        })
    return JsonResponse({
        'q': q,
        'vndb': vndb['items'],
        'vndb_error': vndb['error'],
        'bangumi': bangumi['items'],
        'bangumi_error': bangumi['error'],
        'erogamescape': egs_items,
        'erogamescape_error': nextmoe['error'],
    }, json_dumps_params={'ensure_ascii': False})


def codex(request):
    """资料卡查询页：按参考排版展示游戏 / 角色 / 标签 / 制作人员档案卡。

    - mode=game：输入游戏名搜索，或由 work=<NextMoe作品ID> 精确展示资料卡；
    - mode=character：输入角色名搜索，或由 char=<NextMoe角色ID> 精确展示档案卡；
    - mode=tag：由 tag=<NextMoe标签ID> 展示标签档案及带该标签的作品；
    - mode=person：输入制作人员名搜索，或由 person=<NextMoe署名ID> 展示档案及参与作品；
    - mode=trait：由 trait=<属性ID> 展示带该属性的角色，或 q=<关键词> 搜索属性；
    - mode=book / movie：接入豆瓣，搜索书籍 / 影视的评分、作者、简介与封面；
    - 各档案中的作品均可点击 mode=game&work=<作品ID> 跳转游戏资料卡，标签/脚本/画师/声优
      亦可点击直达对应档案，形成资料互链。
    """
    modes = ('game', 'character', 'tag', 'person', 'trait', 'book', 'movie',
             'anime', 'anime_char', 'anime_person', 'company')
    mode = request.GET.get('mode', 'game')
    if mode not in modes:
        mode = 'game'
    q = request.GET.get('q', '').strip()
    work_id = request.GET.get('work', '').strip()
    char_id = request.GET.get('char', '').strip()
    tag_id = request.GET.get('tag', '').strip()
    person_id = request.GET.get('person', '').strip()
    trait_id = request.GET.get('trait', '').strip()
    subject_id = request.GET.get('subject', '').strip()
    company_id = request.GET.get('company', '').strip()
    candidates = {'ok': True, 'items': [], 'error': ''}
    detail = None

    if mode == 'anime':
        if subject_id:
            detail = get_bangumi_anime(subject_id)
        if q:
            candidates = search_bangumi_anime(q)
            if not detail and candidates['items']:
                detail = get_bangumi_anime(candidates['items'][0]['id'])
    elif mode == 'anime_char':
        if char_id:
            detail = get_bangumi_character(char_id)
        if q:
            candidates = search_bangumi_characters(q)
            if not detail and candidates['items']:
                detail = get_bangumi_character(candidates['items'][0]['id'])
    elif mode == 'anime_person':
        if person_id:
            detail = get_bangumi_person(person_id)
        if q:
            candidates = search_bangumi_persons(q)
            if not detail and candidates['items']:
                detail = get_bangumi_person(candidates['items'][0]['id'])
    elif mode == 'company':
        if company_id:
            detail = get_nextmoe_company(company_id)
        if q:
            candidates = search_nextmoe_companies(q)
            if not detail and candidates['items']:
                detail = get_nextmoe_company(candidates['items'][0]['id'])
    elif mode == 'game':
        if work_id:
            detail = get_nextmoe_work(work_id)
        if q:
            candidates = search_nextmoe_works(q)
            if not detail and candidates['items']:
                detail = get_nextmoe_work(candidates['items'][0]['id'])
    elif mode == 'character':
        if char_id:
            detail = get_nextmoe_character(char_id)
        if q:
            candidates = search_nextmoe_characters(q)
            if not detail and candidates['items']:
                detail = get_nextmoe_character(candidates['items'][0]['id'])
    elif mode == 'tag':
        if tag_id:
            detail = get_nextmoe_tag(tag_id)
        if q:
            candidates = search_nextmoe_tags(q)
            if not detail and candidates['items']:
                detail = get_nextmoe_tag(candidates['items'][0]['id'])
        else:
            candidates = get_popular_tags(20)
    elif mode == 'person':
        if person_id:
            detail = get_nextmoe_person(person_id)
        if q:
            candidates = search_nextmoe_credit_names(q)
            if not detail and candidates['items']:
                detail = get_nextmoe_person(candidates['items'][0]['id'])
    elif mode == 'trait':
        if trait_id:
            detail = get_nextmoe_trait_characters(trait_id)
        if q:
            candidates = search_nextmoe_traits(q)
            if not detail and candidates['items']:
                detail = get_nextmoe_trait_characters(candidates['items'][0]['id'])
        elif not trait_id:
            candidates = get_popular_traits(24)
    else:  # mode in ('book', 'movie') —— 豆瓣
        if subject_id:
            detail = get_douban_detail(mode, subject_id)
        if q:
            candidates = search_douban(mode, q)
            if not detail and candidates['items']:
                detail = get_douban_detail(mode, candidates['items'][0]['id'])

    return render(request, 'blogs/codex.html', {
        'mode': mode,
        'q': q,
        'candidates': candidates,
        'detail': detail,
        'wishlist_ids': set(_personal_wish_games(request).values_list('work_id', flat=True)),
        'collection_ids_json': json.dumps(
            {f'{it.kind}:{it.external_id}': it.status
             for it in _personal_media_items(request).exclude(external_id='')},
            ensure_ascii=False),
        'status_options': STATUS_LABELS,
    })


def api_codex(request):
    """API：按名称查询 NextMoe 六源对齐资料卡或豆瓣书籍 / 影视（JSON）。"""
    q = request.GET.get('q', '').strip()
    mode = request.GET.get('mode', 'game')
    if mode not in ('game', 'character', 'tag', 'person', 'trait', 'book', 'movie',
                    'anime', 'anime_char', 'anime_person', 'company'):
        mode = 'game'
    if not q:
        return JsonResponse({'mode': mode, 'q': '', 'items': []},
                            json_dumps_params={'ensure_ascii': False})
    searchers = {
        'game': search_nextmoe_works,
        'character': search_nextmoe_characters,
        'person': search_nextmoe_credit_names,
        'tag': search_nextmoe_tags,
        'trait': search_nextmoe_traits,
        'book': lambda x: search_douban('book', x),
        'movie': lambda x: search_douban('movie', x),
        'anime': search_bangumi_anime,
        'anime_char': search_bangumi_characters,
        'anime_person': search_bangumi_persons,
        'company': search_nextmoe_companies,
    }
    result = searchers[mode](q)
    return JsonResponse({
        'mode': mode,
        'q': q,
        'items': result['items'],
        'error': result['error'],
    }, json_dumps_params={'ensure_ascii': False})


def game_cover(request):
    """封面图代理：由服务器代拉 VNDB/Bangumi/NextMoe 图片，避免浏览器直连被网络屏蔽。

    仅允许白名单域名，防止被用作任意 URL 代理（SSRF）。
    """
    url = request.GET.get('url', '').strip()
    allowed_hosts = {
        't.vndb.org', 's.vndb.org', 'bgmimg.anibt.net', 'lain.bgm.tv',
        'image.kungal.iloveren.link',   # NextMoe / 鲲 Galgame 封面与头像 CDN
    }
    parsed = urlparse(url)
    host = parsed.hostname or ''
    is_douban_img = host.endswith('.doubanio.com')
    if parsed.scheme != 'https' or (host not in allowed_hosts and not is_douban_img):
        return HttpResponse(status=400)
    try:
        headers = {'User-Agent': 'Mozilla/5.0'}
        if is_douban_img:
            headers['Referer'] = 'https://book.douban.com/'  # 豆瓣图片 CDN 防盗链
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=8) as resp:
            content_type = resp.headers.get('Content-Type', 'image/jpeg')
            data = resp.read()
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return HttpResponse(status=502)
    return HttpResponse(data, content_type=content_type)


def wishlist(request):
    """想玩清单：展示当前登录用户从资料卡收藏的感兴趣游戏。"""
    games = list(_personal_wish_games(request))
    return render(request, 'blogs/wishlist.html', {
        'games': games,
        'wishlist_ids': {g.work_id for g in games},
    })


@login_required
def wishlist_add(request):
    """把资料卡里的游戏加入想玩清单（POST，JSON）。"""
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': '仅支持 POST'}, status=405)
    work_id = (request.POST.get('work_id') or '').strip()
    title = (request.POST.get('title') or '').strip()
    if not work_id or not title:
        return JsonResponse({'ok': False, 'error': '缺少作品编号或名称'}, status=400)
    scores = {
        'score_egs': (request.POST.get('score_egs') or '').strip(),
        'score_vndb': (request.POST.get('score_vndb') or '').strip(),
        'score_bgm': (request.POST.get('score_bgm') or '').strip(),
    }
    obj, created = WishGame.objects.update_or_create(
        work_id=work_id, owner=request.user,
        defaults={
            'title': title[:200],
            'original': (request.POST.get('original') or '')[:200],
            'cover': (request.POST.get('cover') or '')[:500],
            'developer': (request.POST.get('developer') or '')[:120],
            **scores,
        },
    )
    return JsonResponse({
        'ok': True, 'added': created, 'work_id': work_id,
        'count': _personal_wish_games(request).count(),
    }, json_dumps_params={'ensure_ascii': False})


@login_required
def wishlist_remove(request):
    """从想玩清单移除游戏（POST，JSON）。"""
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': '仅支持 POST'}, status=405)
    work_id = (request.POST.get('work_id') or '').strip()
    deleted, _ = _personal_wish_games(request).filter(work_id=work_id).delete()
    return JsonResponse({
        'ok': True, 'removed': bool(deleted), 'work_id': work_id,
        'count': _personal_wish_games(request).count(),
    }, json_dumps_params={'ensure_ascii': False})


def api_music(request):
    """API：返回后台启用中的音频曲目（JSON），供全站播放器加载。"""
    tracks = [
        {
            'id': t.pk,
            'title': t.title,
            'artist': t.artist,
            # 相对路径由浏览器按当前站点域名解析，避免反代 Host 为 127.0.0.1 时音频失效
            'url': t.audio.url if t.audio else '',
        }
        for t in MusicTrack.objects.filter(is_active=True)
    ]
    return JsonResponse({'tracks': tracks}, json_dumps_params={'ensure_ascii': False})


def music_list(request):
    """音乐列表页：展示后台上传的曲目并可直接播放。"""
    tracks = MusicTrack.objects.filter(is_active=True)
    return render(request, 'blogs/music_list.html', {'tracks': tracks})


def my_history(request):
    """个人记录页：历史浏览、历史点赞、历史评论（按访客标识区分）。"""
    key = _visitor_key(request)
    browses = list(BrowseHistory.objects.filter(visitor_key=key).select_related('post', 'post__owner'))
    likes = list(LikeHistory.objects.filter(visitor_key=key).select_related('post', 'post__owner'))
    liked_now = set(request.session.get('liked_posts', []))
    comments = list(Comment.objects.filter(author_key=key, is_approved=True)
                    .select_related('post').order_by('-created_at'))
    return render(request, 'blogs/my_history.html', {
        'browses': browses,
        'likes': likes,
        'liked_now': liked_now,
        'comments': comments,
        'tab': request.GET.get('tab', 'browse'),
    })


def favorites(request):
    """收藏列表页：展示当前访客收藏的文章。"""
    key = _visitor_key(request)
    items = list(ArticleFavorite.objects.filter(visitor_key=key)
                 .select_related('post', 'post__owner'))
    return render(request, 'blogs/favorites.html', {'items': items})


def register(request):
    """注册新账号：昵称（用户名）全局唯一，修改后释放可被他人重新使用。"""
    if request.user.is_authenticated:
        return redirect('index')
    form = RegisterForm()
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, f'注册成功，欢迎 {user.username}！')
            return redirect('index')
    return render(request, 'registration/register.html', {'form': form})


@login_required
def account_settings(request):
    """账号设置：可修改昵称（用户名）、密码与个人头像，昵称唯一校验排除自己。"""
    profile_form = AccountProfileForm(instance=request.user)
    password_form = PasswordChangeForm(request.user)
    for field in password_form.fields.values():
        field.widget.attrs['class'] = 'form-control'
    user_profile, _ = UserProfile.objects.get_or_create(user=request.user)
    avatar_form = UserAvatarForm(instance=user_profile)
    privacy_form = UserPrivacyForm(instance=user_profile)
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'profile':
            profile_form = AccountProfileForm(request.POST, instance=request.user)
            if profile_form.is_valid():
                old_name = request.user.username
                user = profile_form.save()
                if old_name != user.username:
                    update_session_auth_hash(request, user)
                messages.success(request, '昵称已更新。')
                return redirect('account_settings')
        elif action == 'password':
            password_form = PasswordChangeForm(request.user, request.POST)
            for field in password_form.fields.values():
                field.widget.attrs['class'] = 'form-control'
            if password_form.is_valid():
                user = password_form.save()
                update_session_auth_hash(request, user)  # 改密码后保持登录状态
                messages.success(request, '密码已修改。')
                return redirect('account_settings')
        elif action == 'avatar':
            avatar_form = UserAvatarForm(request.POST, request.FILES, instance=user_profile)
            if avatar_form.is_valid():
                old_avatar = user_profile.avatar
                uploaded = request.FILES.get('avatar')
                clear = avatar_form.cleaned_data.get('clear_avatar')
                obj = avatar_form.save(commit=False)
                if clear and not uploaded:
                    obj.avatar = None
                obj.save()
                current_name = obj.avatar.name if obj.avatar else ''
                if old_avatar and old_avatar.name != current_name:
                    old_avatar.delete(save=False)
                messages.success(request, '头像已更新，文章与评论处将同步显示。')
                return redirect('account_settings')
        elif action == 'privacy':
            privacy_form = UserPrivacyForm(request.POST, instance=user_profile)
            if privacy_form.is_valid():
                privacy_form.save()
                messages.success(request, '个人主页隐私设置已保存。')
                return redirect('account_settings')
    manageable_users = (
        list(get_user_model().objects.filter(is_staff=False, is_superuser=False)
             .exclude(pk=request.user.pk).order_by('username'))
        if _is_site_owner(request.user) else []
    )
    return render(request, 'registration/account_settings.html', {
        'profile_form': profile_form,
        'password_form': password_form,
        'avatar_form': avatar_form,
        'privacy_form': privacy_form,
        'user_profile': user_profile,
        'manageable_users': manageable_users,
    })


@login_required
def delete_account(request, username=None):
    """注销账号：本人凭密码注销；站主还可注销其他普通用户账号。"""
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])

    if username is None or username == request.user.get_username():
        target = request.user
        if not target.check_password(request.POST.get('password', '')):
            messages.error(request, '密码不正确，账号注销已取消。')
            return redirect('account_settings')
        self_delete = True
    else:
        if not _is_site_owner(request.user):
            return render(request, 'blogs/permission_denied.html', status=403)
        target = get_object_or_404(get_user_model(), username=username)
        if _is_site_owner(target):
            messages.error(request, '不能注销站主账号。')
            return redirect('user_profile', username=target.get_username())
        self_delete = False

    uid = target.pk
    visitor_key = f'u:{uid}'
    # 清理上传文件与按访客标识保存的影子记录（CASCADE 会清理文章、评论、清单、关注与通知）
    for post in BlogPost.objects.filter(owner=target):
        if post.cover:
            post.cover.delete(save=False)
        for att in post.attachments.all():
            att.file.delete(save=False)
    profile = UserProfile.objects.filter(user=target).first()
    if profile and profile.avatar:
        profile.avatar.delete(save=False)
    ArticleFavorite.objects.filter(visitor_key=visitor_key).delete()
    BrowseHistory.objects.filter(visitor_key=visitor_key).delete()
    LikeHistory.objects.filter(visitor_key=visitor_key).delete()
    Notification.objects.filter(actor_key=visitor_key).delete()

    name = target.get_username()
    target.delete()
    if self_delete:
        logout(request)
        messages.success(request, f'账号「{name}」已注销，相关文章与记录已清理。')
        return redirect('index')
    messages.success(request, f'已注销用户「{name}」的账号，相关文章与评论已清理。')
    return redirect('index')


def user_profile(request, username):
    """用户个人主页：分板块查看文章、书影游评价、关注与粉丝列表，可分别设为公开或私密。"""
    target = get_object_or_404(get_user_model(), username=username)
    profile, _ = UserProfile.objects.get_or_create(user=target)
    is_self = request.user.is_authenticated and request.user.pk == target.pk
    show_posts = is_self or profile.show_posts
    show_collections = is_self or profile.show_collections
    show_following = is_self or profile.show_following
    show_followers = is_self or profile.show_followers
    is_following = (UserFollow.objects.filter(follower=request.user, followed=target).exists()
                    if request.user.is_authenticated and not is_self else False)

    tab = request.GET.get('tab', '')
    if tab not in ('posts', 'reviews', 'following', 'followers'):
        tab = ''
    kind = request.GET.get('kind', 'book')
    if kind not in ('book', 'movie', 'game'):
        kind = 'book'

    posts = list(_visible_posts().filter(owner=target)) if show_posts else []
    for post in posts:
        post.card_summary = '🔒 加密文章，解锁后可阅读全文。' if post.is_encrypted else post.excerpt(80)
    all_items = []
    if show_collections:
        all_items = [
            it for it in MediaItem.objects.filter(owner=target).select_related('owner')
            if (it.rating and it.rating > 0) or (it.comment or '').strip()
        ]
    kind_meta = [('book', '书籍', '📚'), ('movie', '影视', '🎬'), ('game', '游戏', '🎮')]
    counts = {'posts': len(posts)}
    for key, _, _ in kind_meta:
        counts[key] = sum(1 for it in all_items if it.kind == key)
    counts['reviews'] = sum(counts[key] for key, _, _ in kind_meta)
    subtabs = [
        {'key': key, 'label': label, 'icon': icon, 'count': counts[key]}
        for key, label, icon in kind_meta
    ]

    following_users = []
    if show_following:
        following_users = [
            {'user': f.followed, 'created_at': f.created_at}
            for f in UserFollow.objects.filter(follower=target)
            .select_related('followed').order_by('-created_at', '-id')
        ]
    follower_users = []
    if show_followers:
        follower_users = [
            {'user': f.follower, 'created_at': f.created_at}
            for f in UserFollow.objects.filter(followed=target)
            .select_related('follower').order_by('-created_at', '-id')
        ]
    counts['following'] = len(following_users)
    counts['followers'] = len(follower_users)
    # 当前访客已关注了列表中的哪些用户，便于直接显示「已关注」按钮
    followed_ids = set(
        UserFollow.objects.filter(follower=request.user).values_list('followed_id', flat=True)
    ) if request.user.is_authenticated else set()

    items = [it for it in all_items if it.kind == kind] if tab == 'reviews' else []
    visible_posts = posts if tab == 'posts' else []

    return render(request, 'blogs/user_profile.html', {
        'target_user': target,
        'target_profile': profile,
        'is_self': is_self,
        'show_posts': show_posts,
        'show_collections': show_collections,
        'show_following': show_following,
        'show_followers': show_followers,
        'is_following': is_following,
        'followed_ids': followed_ids,
        'following_users': following_users,
        'follower_users': follower_users,
        'list_users': follower_users if tab == 'followers' else following_users,
        'tab': tab,
        'kind': kind,
        'subtabs': subtabs,
        'counts': counts,
        'posts': visible_posts,
        'items': items,
    })


@login_required
def notifications(request):
    """消息中心：查看新的点赞、评论与回复；进入时自动把未读标为已读。"""
    qs = Notification.objects.filter(recipient=request.user).select_related('post', 'comment')
    new_ids = set(qs.filter(is_read=False).values_list('id', flat=True))
    if new_ids:
        qs.filter(is_read=False).update(is_read=True)

    tab = request.GET.get('tab', 'all')
    counts = {
        'all': qs.count(),
        'like': qs.filter(kind__in=['post_like', 'comment_like']).count(),
        'comment': qs.filter(kind='comment').count(),
        'reply': qs.filter(kind='reply').count(),
        'follow': qs.filter(kind='new_post').count(),
    }
    if tab == 'like':
        qs = qs.filter(kind__in=['post_like', 'comment_like'])
    elif tab == 'comment':
        qs = qs.filter(kind='comment')
    elif tab == 'reply':
        qs = qs.filter(kind='reply')
    elif tab == 'follow':
        qs = qs.filter(kind='new_post')
    else:
        tab = 'all'
    return render(request, 'blogs/notifications.html', {
        'notifications': list(qs[:100]),
        'new_ids': new_ids,
        'tab': tab,
        'counts': counts,
    })


def api_notifications(request):
    """API：返回当前用户的未读消息数，供右上角铃铛图标定时刷新小红点。"""
    unread = (Notification.objects.filter(recipient=request.user, is_read=False).count()
              if request.user.is_authenticated else 0)
    return JsonResponse({'ok': True, 'unread': unread})
